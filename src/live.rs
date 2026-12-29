//! MeshTor Live. All user traffic uses individual Noise links, with a
//! separate, untrusted peer discovery channel. Public membership is open.
//! No shared room secret, private site forwarding, TUN or internet exit.
use anyhow::{ensure, Result};
use arti_client::TorClient;
use futures::{AsyncReadExt as Fr, AsyncWriteExt as Fw, StreamExt};
use meshtor::{
    packet, rotate,
    tor_transport::{self, AsyncLink, MESH_PORT},
    Addr, FrameType, Identity,
};
use rand_core::{OsRng, RngCore};
use safelog::DisplayRedacted;
use std::{
    collections::HashMap,
    os::unix::fs::PermissionsExt,
    sync::{Arc, Mutex},
    time::Duration,
};
use tokio::{
    net::UnixListener,
    sync::{broadcast, mpsc, Semaphore},
    time::{sleep, timeout},
};
mod gateway;
type Client = Arc<TorClient<tor_rtcompat::PreferredRuntime>>;
type Link = AsyncLink<arti_client::DataStream>;
const MAX: usize = 8;
const WAIT: Duration = Duration::from_secs(40);
const GREETING: &[u8] = b"mt-live-1\n";
const PORT: u16 = 9002;
type Peers = HashMap<Addr, (String, mpsc::Sender<String>)>;
struct Network {
    c: Client,
    id: Identity,
    onion: String,
    peers: Mutex<Peers>,
    inbox: broadcast::Sender<String>,
    hints: mpsc::Sender<(Option<Addr>, String)>,
    permits: Arc<Semaphore>,
}
fn onion(s: &str) -> bool {
    s.len() == 62
        && s.ends_with(".onion")
        && s.as_bytes()[..56]
            .iter()
            .all(|b| b.is_ascii_lowercase() || (b'2'..=b'7').contains(b))
}
fn clean(s: &str) -> bool {
    !s.trim().is_empty()
        && s.len() <= 480
        && !s
            .chars()
            .any(|c| c.is_control() || matches!(c,'\u{202a}'..='\u{202e}'|'\u{2066}'..='\u{2069}'))
}
fn short(a: Addr) -> String {
    a[1..6].iter().map(|b| format!("{b:02x}")).collect()
}
impl Network {
    fn count(&self) -> usize {
        self.peers.lock().unwrap().len()
    }
    fn list(&self) -> Vec<(Addr, String)> {
        let mut entries = vec![(self.id.addr(), self.onion.clone())];
        entries.extend(
            self.peers
                .lock()
                .unwrap()
                .iter()
                .map(|(a, (o, _))| (*a, o.clone())),
        );
        entries
    }
    async fn attach(self: Arc<Self>, mut link: Link, expected: Option<Addr>) -> Result<()> {
        let peer = link.peer_addr();
        ensure!(peer != self.id.addr() && expected.is_none_or(|a| a == peer));
        let entries = packet::encode_directory(&[(self.id.addr(), self.onion.clone())]);
        timeout(WAIT, link.send(FrameType::PeerDirectory, &entries)).await??;
        let (t, payload) = timeout(WAIT, link.recv()).await??;
        ensure!(t == FrameType::PeerDirectory && payload.len() < 140);
        let intro = packet::decode_directory(&payload);
        ensure!(intro.len() == 1 && intro[0].0 == peer && onion(&intro[0].1));
        let (tx, mut rx) = mpsc::channel::<String>(16);
        {
            let mut peers = self.peers.lock().unwrap();
            ensure!(peers.len() < MAX && !peers.contains_key(&peer));
            peers.insert(peer, (intro[0].1.clone(), tx));
        }
        let (mut read, mut write) = link.split();
        let me = self.clone();
        let writer = async move {
            let mut tick = tokio::time::interval(Duration::from_secs(45));
            loop {
                let (t, data) = tokio::select! {
                    _=tick.tick()=>(FrameType::PeerDirectory,packet::encode_directory(&me.list())),
                    line=rx.recv()=> {
                        let Some(line)=line else{break};
                        let mut b=vec![packet::CHAT];b.extend(line.as_bytes());
                        (FrameType::Data,packet::build_ipv6(me.id.addr(),peer,&b))
                    }
                };
                if !matches!(timeout(WAIT, write.send(t, &data)).await, Ok(Ok(()))) {
                    break;
                }
            }
        };
        let reader = async {
            let mut budget = 16;
            let mut since = std::time::Instant::now();
            loop {
                let Ok(Ok((t, b))) = timeout(Duration::from_secs(115), read.recv()).await else {
                    break;
                };
                if since.elapsed() >= Duration::from_secs(5) {
                    budget = 16;
                    since = std::time::Instant::now();
                }
                if budget == 0 {
                    break;
                }
                budget -= 1;
                match t {
                    FrameType::PeerDirectory if b.len() <= 1024 => {
                        for (a, o) in packet::decode_directory(&b).into_iter().take(MAX + 1) {
                            if onion(&o)
                                && a != self.id.addr()
                                && o != self.onion
                                && a != peer
                                && self.id.addr() < a
                                && !self.peers.lock().unwrap().contains_key(&a)
                            {
                                let _ = self.hints.try_send((Some(a), o));
                            }
                        }
                    }
                    FrameType::Data if (42..=521).contains(&b.len()) => {
                        let Ok(h) = packet::parse_ipv6(&b) else { break };
                        if h.src != peer
                            || h.dst != self.id.addr()
                            || h.next_header != packet::NO_NEXT_HEADER
                            || h.payload_len as usize + 40 != b.len()
                            || b[40] != packet::CHAT
                        {
                            break;
                        }
                        let Ok(line) = std::str::from_utf8(&b[41..]) else {
                            break;
                        };
                        if clean(line) {
                            let _ = self.inbox.send(format!("{}  {}\n", short(peer), line));
                        }
                    }
                    _ => break,
                }
            }
        };
        tokio::select! {_=writer=>(),_=reader=>()}
        self.peers.lock().unwrap().remove(&peer);
        Ok(())
    }
    async fn dial(self: Arc<Self>, expected: Option<Addr>, o: String) -> Result<()> {
        ensure!(onion(&o) && o != self.onion && self.count() < MAX);
        if let Some(a) = expected {
            ensure!(!self.peers.lock().unwrap().contains_key(&a));
        }
        let permit = self.permits.clone().try_acquire_owned()?;
        let stream = timeout(WAIT, self.c.connect((o.as_str(), MESH_PORT))).await??;
        let link = timeout(
            WAIT,
            AsyncLink::handshake(stream, &self.id, true, self.id.network()),
        )
        .await??;
        let me = self.clone();
        tokio::spawn(async move {
            let _permit = permit;
            let _ = me.attach(link, expected).await;
        });
        Ok(())
    }
}
async fn control(n: Arc<Network>, socket: &str) -> Result<()> {
    use tokio::io::{AsyncReadExt, AsyncWriteExt};
    let path = std::path::Path::new(socket);
    if path.exists() {
        std::fs::remove_file(path)?;
    }
    let listener = UnixListener::bind(path)?;
    std::fs::set_permissions(path, std::fs::Permissions::from_mode(0o660))?;
    let bound = Arc::new(Semaphore::new(16));
    loop {
        let (mut sock, _) = listener.accept().await?;
        let Ok(permit) = bound.clone().try_acquire_owned() else {
            continue;
        };
        let n = n.clone();
        tokio::spawn(async move {
            let _permit = permit;
            let mut msg = [0u8; 5];
            if !matches!(
                timeout(Duration::from_secs(3), sock.read_exact(&mut msg)).await,
                Ok(Ok(_))
            ) {
                return;
            }
            if &msg == b"INFO\n" {
                let _ = sock
                    .write_all(format!("{} {}\n", n.count(), short(n.id.addr())).as_bytes())
                    .await;
                return;
            }
            if &msg != b"CHAT\n" {
                return;
            }
            let mut inbox = n.inbox.subscribe();
            let (mut input, mut output) = sock.into_split();
            let up = async {
                let mut line = Vec::new();
                while let Ok(b) = input.read_u8().await {
                    if b == b'\n' {
                        if let Ok(s) = std::str::from_utf8(&line) {
                            if clean(s) {
                                for (_, tx) in n.peers.lock().unwrap().values() {
                                    let _ = tx.try_send(s.to_string());
                                }
                            }
                        }
                        line.clear();
                    } else if line.len() < 480 {
                        line.push(b)
                    } else {
                        break;
                    }
                }
            };
            let down = async {
                while let Ok(line) = inbox.recv().await {
                    if output.write_all(line.as_bytes()).await.is_err() {
                        break;
                    }
                }
            };
            tokio::select! {_=up=>(),_=down=>()}
        });
    }
}
// Daily discovery slots are PUBLIC, unauthenticated and disposable. Each
// returns only one ephemeral onion address. Anyone can replace a hint.
// No invitation, payload or key is sent through a slot. Never pin its owner.
async fn hint(c: &Client, slot: &str) -> Result<String> {
    let mut s = c.connect((slot, PORT)).await?;
    Fw::write_all(&mut s, GREETING).await?;
    Fw::flush(&mut s).await?;
    let mut buf = [0; 62];
    Fr::read_exact(&mut s, &mut buf).await?;
    let out = String::from_utf8(buf.into())?;
    ensure!(onion(&out));
    Ok(out)
}
async fn volunteer(c: &Client, seed: [u8; 32], epoch: u64, own: String) -> Result<()> {
    let nick = format!("intro{}{}", seed[0], epoch);
    let cfg = tor_hsservice::config::OnionServiceConfigBuilder::default()
        .nickname(nick.parse()?)
        .build()?;
    let (svc, requests) =
        match c.launch_onion_service_with_hsid(cfg.clone(), rotate::epoch_keypair(&seed, epoch)) {
            Ok(Some(v)) => v,
            _ => return Err(anyhow::anyhow!("discovery slot unavailable")),
        };
    let _keep = svc;
    let mut streams = Box::pin(tor_hsservice::handle_rend_requests(requests));
    let slots = Arc::new(Semaphore::new(4));
    while epoch == rotate::epoch_now(&seed) {
        let Ok(next) = timeout(Duration::from_secs(60), streams.next()).await else {
            continue;
        };
        let Some(req) = next else { break };
        let Ok(permit) = slots.clone().try_acquire_owned() else {
            continue;
        };
        let own = own.clone();
        tokio::spawn(async move {
            let _permit = permit;
            let _ = timeout(Duration::from_secs(12), async {
                let Ok(mut s) = req
                    .accept(tor_cell::relaycell::msg::Connected::new_empty())
                    .await
                else {
                    return;
                };
                let mut buf = [0; 10];
                if Fr::read_exact(&mut s, &mut buf).await.is_ok() && buf == GREETING {
                    let _ = Fw::write_all(&mut s, own.as_bytes()).await;
                    let _ = Fw::flush(&mut s).await;
                }
            })
            .await;
        });
    }
    Ok(())
}
async fn discover(n: Arc<Network>, label: &str) {
    let seeds: [[u8; 32]; 2] = std::array::from_fn(|i| {
        *blake3::hash(format!("MeshTor public discovery v1 {label} {i}").as_bytes()).as_bytes()
    });
    let mut offered = None;
    let first = (OsRng.next_u32() % 2) as usize;
    sleep(Duration::from_secs(4 + OsRng.next_u32() as u64 % 10)).await;
    loop {
        for i in [first, 1 - first] {
            let seed = seeds[i];
            let epoch = rotate::epoch_now(&seed);
            let name = rotate::epoch_address(&seed, epoch);
            let known = timeout(WAIT, hint(&n.c, &name)).await;
            if let Ok(Ok(o)) = known {
                if o != n.onion
                    && n.count() < MAX
                    && !n.peers.lock().unwrap().values().any(|v| v.0 == o)
                {
                    let _ = n.hints.try_send((None, o));
                }
            } else if (offered.is_none()
                || offered != Some((first, rotate::epoch_now(&seeds[first]))))
                && i == first
            {
                offered = Some((i, epoch));
                let node = n.clone();
                tokio::spawn(async move {
                    let _ = volunteer(&node.c, seed, epoch, node.onion.clone()).await;
                });
            }
        }
        let delay = if n.count() == 0 { 32 } else { 210 };
        sleep(Duration::from_secs(delay + (OsRng.next_u32() % 20) as u64)).await;
    }
}
async fn serve() -> Result<()> {
    let lab = std::env::var("MT_LAB").ok();
    let label = lab.as_deref().unwrap_or("official-v1");
    let (dns, socks, http, path) = if lab.is_none() {
        (53, 9150, 8118, "/run/meshtor/control".to_owned())
    } else {
        let offset = std::env::var("MT_OFFSET")?.parse::<u16>()?;
        ensure!((10000..=50000).contains(&offset));
        (offset, offset + 1, offset + 2, "control".into())
    };
    let c = tor_transport::bootstrap(Duration::from_secs(180)).await?;
    let cfg = tor_hsservice::config::OnionServiceConfigBuilder::default()
        .nickname("live".parse()?)
        .build()?;
    let (service, requests) = c
        .launch_onion_service(cfg)?
        .ok_or_else(|| anyhow::anyhow!("no onion service"))?;
    let onion = service
        .onion_address()
        .ok_or_else(|| anyhow::anyhow!("address unavailable"))?
        .display_unredacted()
        .to_string();
    let scope =
        *blake3::hash(format!("MeshTor Live public network v1 {label}").as_bytes()).as_bytes();
    let key = rotate::rotating_psk(&scope, "")?;
    let id = Identity::generate().in_network(&key);
    let (tx, mut rx) = mpsc::channel(20);
    let n = Arc::new(Network {
        c: c.clone(),
        id,
        onion,
        peers: Mutex::new(HashMap::new()),
        hints: tx,
        inbox: broadcast::channel(32).0,
        permits: Arc::new(Semaphore::new(MAX + 2)),
    });
    gateway::run(&c, dns, socks, http).await?;
    let dial = n.clone();
    tokio::spawn(async move {
        while let Some((a, o)) = rx.recv().await {
            let _ = dial.clone().dial(a, o).await;
            sleep(Duration::from_secs(3)).await;
        }
    });
    let accepting = n.clone();
    let mut streams = Box::pin(tor_hsservice::handle_rend_requests(requests));
    let accept = async move {
        let _keep = service;
        while let Some(req) = streams.next().await {
            let Ok(permit) = accepting.permits.clone().try_acquire_owned() else {
                continue;
            };
            let node = accepting.clone();
            tokio::spawn(async move {
                let _permit = permit;
                let Ok(Ok(s)) = timeout(
                    WAIT,
                    req.accept(tor_cell::relaycell::msg::Connected::new_empty()),
                )
                .await
                else {
                    return;
                };
                let Ok(Ok(l)) = timeout(
                    WAIT,
                    AsyncLink::handshake(s, &node.id, false, node.id.network()),
                )
                .await
                else {
                    return;
                };
                let _ = node.attach(l, None).await;
            });
        }
    };
    tokio::select! {_=accept=>(),_=discover(n.clone(),label)=>(),r=control(n.clone(),&path)=>r?}
    anyhow::bail!("service ended")
}
#[tokio::main(worker_threads = 3)]
async fn main() -> Result<()> {
    serve().await
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn hints_and_text() {
        assert!(onion(&format!("{}.onion", "b".repeat(56))));
        assert!(!onion("example.org"));
        assert!(!onion("127.0.0.1"));
        assert!(!clean("\x1b[2J"));
        assert!(!clean("a\nb"));
        assert!(clean("hello"));
    }
}
