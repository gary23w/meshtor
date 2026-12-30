//! Local UI protocol. A room lives exactly as long as its Unix socket.
//! The public directory never receives private peer addresses or traffic.
use super::*;
use data_encoding::{BASE32_NOPAD, HEXLOWER};
use tokio::{
    io::{AsyncReadExt, AsyncWriteExt},
    net::UnixStream,
    task::JoinSet,
};
use zeroize::Zeroizing;

pub(super) const MAX_LINE: usize = 48 * 1024;
pub(super) fn valid(body: &str, private: bool) -> bool {
    if !private {
        return clean(body);
    }
    !body.is_empty() && body.len() <= MAX_LINE && body.bytes().all(|b| (32..127).contains(&b))
}
fn addr(a: &Addr) -> String {
    HEXLOWER.encode(a)
}
fn code(raw: &[u8; 16]) -> String {
    let mut b = raw.to_vec();
    b.extend_from_slice(&blake3::hash(raw).as_bytes()[..2]);
    BASE32_NOPAD
        .encode(&b)
        .as_bytes()
        .chunks(5)
        .map(|s| std::str::from_utf8(s).unwrap())
        .collect::<Vec<_>>()
        .join("-")
}
fn decode(token: &str) -> Result<[u8; 16]> {
    let s = token.replace(['-', ' '], "").to_ascii_uppercase();
    let data = BASE32_NOPAD.decode(s.as_bytes())?;
    ensure!(data.len() == 18);
    let mut raw = [0; 16];
    raw.copy_from_slice(&data[..16]);
    ensure!(code(&raw).replace('-', "") == s);
    Ok(raw)
}

// Dropping this future aborts all handshakes and links. In particular no
// background peer can remain in a private room after its window closes.
pub(super) async fn connections(
    n: Arc<Network>,
    mut hints: mpsc::Receiver<(Option<Addr>, String)>,
    requests: impl futures::Stream<Item = tor_hsservice::RendRequest> + Send,
) -> Result<()> {
    let mut streams = Box::pin(tor_hsservice::handle_rend_requests(requests));
    let mut jobs = JoinSet::new();
    let mut dialing = std::collections::HashSet::new();
    let mut recent = HashMap::new();
    let mut next_dial = tokio::time::Instant::now();
    loop {
        tokio::select! {
            Some(result)=jobs.join_next(),if !jobs.is_empty()=>{
                if let Ok(Some(name))=result{dialing.remove(&name);}
            }
            Some((expected,o))=async {
                tokio::time::sleep_until(next_dial).await;
                hints.recv().await
            }, if jobs.len().saturating_sub(n.count())<3 => {
                let now=tokio::time::Instant::now();
                recent.retain(|_,until| *until>now);
                if !n.seeking() || !onion(&o) || o==n.onion || recent.contains_key(&o)
                    || n.peers.lock().unwrap().values().any(|p|p.onion==o)
                    || !dialing.insert(o.clone()){continue}
                // Untrusted suggestions are bounded by the queue, the shared
                // semaphore, the launch rate and a per-address cooldown.
                next_dial=now+Duration::from_millis(750);
                recent.insert(o.clone(),now+Duration::from_secs(6));
                let node=n.clone();
                jobs.spawn(async move{let _=node.dial(expected,o.clone()).await;Some(o)});
            }
            next=streams.next()=>{
                let Some(req)=next else{anyhow::bail!("onion service stopped")};
                let Ok(permit)=n.permits.clone().try_acquire_owned() else {continue};
                let node=n.clone();
                jobs.spawn(async move{
                    let _permit=permit;
                    let s=timeout(WAIT,req.accept(tor_cell::relaycell::msg::Connected::new_empty())).await.ok()?.ok()?;
                    let l=timeout(WAIT,AsyncLink::handshake(s,&node.id,false,node.id.network())).await.ok()?.ok()?;
                    let _=node.attach(l,None,false).await;
                    None
                });
            }
        }
    }
}

fn deliver(n: &Network, to: &str, body: &str, ads: bool) -> (usize, usize) {
    if !valid(body, n.private) || (ads && (n.private || to != "*")) {
        return (0, 0);
    }
    let peers = n.peers.lock().unwrap();
    let mut eligible = 0;
    let mut sent = 0;
    for (id, p) in peers.iter() {
        if to != "*" && (addr(id) != to || !p.modern) {
            continue;
        }
        eligible += 1;
        if p.tx
            .try_send((
                to != "*",
                if ads {
                    format!("\0W{body}")
                } else {
                    body.to_owned()
                },
            ))
            .is_ok()
        {
            sent += 1;
        }
    }
    (sent, eligible)
}

pub(super) async fn desktop(
    n: Arc<Network>,
    sock: UnixStream,
    invite: &str,
    ads: bool,
) -> Result<()> {
    let (mut input, mut output) = sock.into_split();
    let mut inbox = if ads {
        n.directory.subscribe()
    } else {
        n.inbox.subscribe()
    };
    let mut tick = tokio::time::interval(Duration::from_millis(900));
    let mut last = None;
    let mut line = Vec::new();
    let mut chunk = [0; 8192];
    timeout(
        WAIT,
        output.write_all(format!("READY\t{}\t{invite}\n", addr(&n.id.addr())).as_bytes()),
    )
    .await??;
    loop {
        let response = tokio::select! {
            _=tick.tick()=>{
                let mut peers=n.peers.lock().unwrap().iter().map(|(id,p)|format!("{}:{}",addr(id),p.modern as u8)).collect::<Vec<_>>();
                peers.sort();
                if last.as_ref()==Some(&peers){continue}
                let out=format!("PEERS\t{}\n",peers.join(" "));
                last=Some(peers);
                out
            }
            data=inbox.recv()=>match data{
                Ok((id,dm,body))=>format!("IN\t{}\t{}\t{}\n",addr(&id),dm as u8,body),
                Err(broadcast::error::RecvError::Lagged(_))=>"BUSY\n".into(),
                Err(_)=>return Ok(()),
            },
            read=input.read(&mut chunk)=>{
                let len=read?;
                if len==0{return Ok(())}
                let mut results=String::new();
                for &b in &chunk[..len]{
                    if b!=b'\n'{ensure!(line.len()<MAX_LINE+96);line.push(b);continue}
                    let cmd=std::str::from_utf8(&line)?;
                    let mut fields=cmd.splitn(3,'\t');
                    let tag=fields.next().unwrap_or("");
                    ensure!(tag.len()<=16 && tag.bytes().all(|v|v.is_ascii_digit()));
                    let destination=fields.next().unwrap_or("");
                    let payload=fields.next().unwrap_or("");
                    let (sent,all)=deliver(&n,destination,payload,ads);
                    results.push_str(&format!("TX\t{tag}\t{sent}\t{all}\n"));
                    line.clear();
                }
                results
            },
        };
        if !response.is_empty() {
            timeout(WAIT, output.write_all(response.as_bytes())).await??;
        }
    }
}

pub(super) async fn command(sock: &mut UnixStream) -> Result<Zeroizing<Vec<u8>>> {
    let command = timeout(Duration::from_secs(10), async {
        let mut line = Zeroizing::new(Vec::new());
        while line.len() < 70 {
            let b = sock.read_u8().await?;
            if b == b'\n' {
                return Ok::<_, anyhow::Error>(line);
            }
            line.push(b);
        }
        anyhow::bail!("room command too long")
    })
    .await??;
    Ok(command)
}

// The hint queue already deduplicates in-flight dials and enforces a
// six-second per-address cooldown. Back off once the cold start has passed.
fn host_delay(round: u8, jitter: u32) -> Duration {
    let (base, spread) = match round {
        0..=2 => (6500, 1600),
        3..=5 => (12000, 3500),
        _ => (20000, 8000),
    };
    Duration::from_millis(u64::from(base + jitter % spread))
}

pub(super) async fn room(c: Client, mut sock: UnixStream) -> Result<()> {
    let command = command(&mut sock).await?;
    let input = std::str::from_utf8(&command)?;
    let page = input
        .strip_prefix("PUBLISH ")
        .or_else(|| input.strip_prefix("VISIT "));
    let host = input == "NEW" || input.starts_with("HOST ") || input.starts_with("PUBLISH ");
    let mut key = Zeroizing::new([0u8; 16]);
    if let Some(token) = page {
        ensure!(token.len() == 32);
        HEXLOWER
            .decode_mut(token.as_bytes(), &mut *key)
            .map_err(|_| anyhow::anyhow!("invalid key"))?;
    } else if input == "NEW" {
        OsRng.fill_bytes(&mut *key)
    } else {
        let token = input
            .strip_prefix("JOIN ")
            .or_else(|| input.strip_prefix("HOST "))
            .unwrap_or_default();
        let Ok(raw) = decode(token) else {
            sock.write_all(b"INVALID\n").await?;
            return Ok(());
        };
        *key = raw;
    }
    // The code is a membership credential. Its holders can also re-host.
    let intro = Zeroizing::new(blake3::derive_key(
        if page.is_some() {
            "MeshTor Internet rendezvous v1"
        } else {
            "MeshTor private group rendezvous v1"
        },
        &*key,
    ));
    let scope = Zeroizing::new(blake3::derive_key(
        if page.is_some() {
            "MeshTor Internet links v1"
        } else {
            "MeshTor private group links v1"
        },
        &*key,
    ));
    let psk = tokio::task::spawn_blocking(move || rotate::rotating_psk(&scope, "")).await??;
    let target = rotate::epoch_address(&intro, 0);
    let c = c.isolated_client();
    let nick = format!("group{:016x}", OsRng.next_u64());
    let cfg = tor_hsservice::config::OnionServiceConfigBuilder::default()
        .nickname(nick.parse()?)
        .build()?;
    let own = if host {
        rotate::epoch_keypair(&intro, 0)
    } else {
        rotate::epoch_keypair(&rotate::generate_seed(), 0)
    };
    let (service, requests) = c
        .launch_onion_service_with_hsid(cfg, own)?
        .ok_or_else(|| anyhow::anyhow!("room unavailable"))?;
    let onion = service
        .onion_address()
        .ok_or_else(|| anyhow::anyhow!("missing contact"))?
        .display_unredacted()
        .to_string();
    let (tx, rx) = mpsc::channel(20);
    let n = Arc::new(Network {
        c: Some(c),
        id: Identity::generate().in_network(&psk),
        onion,
        peers: Mutex::new(HashMap::new()),
        changes: tokio::sync::watch::channel(0).0,
        directory: broadcast::channel(1).0,
        inbox: broadcast::channel(64).0,
        private: true,
        hints: tx,
        permits: Arc::new(Semaphore::new(MAX + 2)),
    });
    let invitation = Zeroizing::new(code(&key));
    let connect = async {
        let mut events = n.changes.subscribe();
        let mut round = 0u8;
        loop {
            events.borrow_and_update();
            if host
                || n.count() >= MAX
                || n.peers.lock().unwrap().values().any(|p| p.onion == target)
            {
                round = 0;
                let _ = events.changed().await;
                continue;
            }
            let _ = n.hints.try_send((None, target.clone()));
            sleep(host_delay(round, OsRng.next_u32())).await;
            round = round.saturating_add(1);
        }
    };
    let _keep = service;
    tokio::select! {
        r=desktop(n.clone(),sock,if page.is_some(){""}else{&invitation},false)=>r,
        r=connections(n.clone(),rx,requests)=>r,
        _=connect=>Ok(()),
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn host_retry_respects_cooldown_and_backs_off() {
        for jitter in [0, 1, u32::MAX] {
            assert!(host_delay(0, jitter) > Duration::from_secs(6));
            assert!(host_delay(0, jitter) < Duration::from_secs(9));
            assert!(host_delay(1, jitter) < host_delay(4, jitter));
            assert!(host_delay(4, jitter) < host_delay(u8::MAX, jitter));
        }
    }
    #[test]
    fn membership_code_rejects_typos() {
        let raw = [0x6a; 16];
        let text = code(&raw);
        assert_eq!(decode(&text.to_lowercase()).unwrap(), raw);
        assert!(decode(&format!("A{}", &text[1..])).is_err());
        assert!(decode("lunch").is_err());
    }
    #[test]
    fn ui_fields_are_bounded() {
        assert!(valid("hi", false));
        assert!(!valid("bad\tfield", true));
        assert!(!valid("x\ny", false));
        assert!(!valid(&"a".repeat(481), false));
        assert!(valid(&"a".repeat(4096), true));
        assert!(!valid(&"a".repeat(MAX_LINE + 1), true));
    }
}
