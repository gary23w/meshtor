//! MeshTor Live. All user traffic uses individual Noise links, with a
//! separate, untrusted peer discovery channel. Public membership is open.
//! Private rooms use distinct identities, invitation keys and contact lists.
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
mod circuits;
mod gateway;
mod local;
mod quality;
mod social;
type Client = Arc<TorClient<tor_rtcompat::PreferredRuntime>>;
const MAX: usize = 8;
// Stop seeking more Global neighbors early. Keep room for inbound joins.
const TARGET: usize = 4;
// Arti 0.44 stops maintaining spare exit circuits at 12 open tunnels.
// Allow room for the bounded Global neighborhood. Keep Arti's minimum
// unchanged and predict only HTTPS on startup. No host is contacted.
const GLOBAL_PREEMPTIVE_LIMIT: usize = 12 + MAX;
const HANDOFF: usize = 3;
// One chance to try the other direction before the seven-second directory
// refresh. The normal dial queue still enforces its rate and identity checks.
const REVERSE_AFTER: Duration = Duration::from_millis(3800);
const WAIT: Duration = Duration::from_secs(40);
const GREETING: &[u8] = b"mt-live-1\n";
const PORT: u16 = 9002;

fn data_frame(src: Addr, dst: Addr, private: bool, direct: bool, line: &str) -> Option<Vec<u8>> {
    let content = match (private && direct).then(|| social::pack_private(line)).flatten() {
        Some(bytes) => std::borrow::Cow::Owned(bytes),
        None => social::wire_message(line)?,
    };
    let mut body = Vec::with_capacity(content.len() + 3);
    body.push(packet::CHAT);
    if direct {
        body.extend([0, b'D']);
    }
    body.extend_from_slice(&content);
    Some(packet::build_ipv6(src, dst, &body))
}

// Drain only frames already waiting for this peer. Bound each burst so a
// busy download yields to probes and directory updates. Never wait for a batch.
fn queued_data(
    rx: &mut mpsc::Receiver<(bool, String)>,
    src: Addr,
    dst: Addr,
    private: bool,
    first: usize,
) -> impl Iterator<Item = Vec<u8>> + '_ {
    let (mut bytes, mut slots) = (first, 3);
    std::iter::from_fn(move || {
        while slots > 0 && bytes < 8 * 1024 {
            slots -= 1;
            let (direct, line) = rx.try_recv().ok()?;
            if let Some(data) = data_frame(src, dst, private, direct, &line) {
                bytes += data.len();
                return Some(data);
            }
        }
        None
    })
}

struct Peer {
    onion: String,
    tx: mpsc::Sender<(bool, String)>,
    modern: bool,
    bulletins: bool,
    relay: bool,
    degree: usize,
    quality: quality::Link,
    requested: Mutex<social::RequestedBlocks>,
}
impl Peer {
    fn new(onion: String, tx: mpsc::Sender<(bool, String)>, modern: bool) -> Self {
        Self {
            onion,
            tx,
            modern,
            bulletins: false,
            relay: false,
            degree: TARGET,
            quality: quality::Link::default(),
            requested: Mutex::default(),
        }
    }
}
type Peers = HashMap<Addr, Peer>;
struct Network {
    c: Option<Client>,
    id: Identity,
    onion: String,
    peers: Mutex<Peers>,
    changes: tokio::sync::watch::Sender<usize>,
    capabilities: tokio::sync::watch::Sender<()>,
    directory: broadcast::Sender<(Addr, bool, String)>,
    inbox: broadcast::Sender<(Addr, bool, String)>,
    private: bool,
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
                .map(|(a, peer)| (*a, peer.onion.clone())),
        );
        entries
    }
    // At the normal Global target, make room for one more outbound
    // introduction if a link degrades. Keep the old link for addressed
    // traffic and still reserve the other slots for inbound peers.
    fn discovery_count(&self, peers: &Peers) -> usize {
        if !self.private && peers.len() == TARGET && peers.values().any(|p| p.quality.weak) {
            TARGET - 1
        } else {
            peers.len()
        }
    }
    fn seeking(&self) -> bool {
        self.discovery_count(&self.peers.lock().unwrap()) < if self.private { MAX } else { TARGET }
    }
    fn measure<T>(&self, id: Addr, update: impl FnOnce(&mut quality::Link) -> T) -> T {
        let mut peers = self.peers.lock().unwrap();
        // Only the owning attach task updates a link, until it removes it.
        let quality = &mut peers.get_mut(&id).unwrap().quality;
        let weak = quality.weak;
        let result = update(quality);
        if weak != quality.weak {
            self.changes.send_if_modified(|count| {
                let next = self.discovery_count(&peers);
                let changed = *count != next;
                *count = next;
                changed
            });
        }
        result
    }
    fn reverse_hints(&self, hints: Vec<(Addr, String)>) {
        if self.private || !self.seeking() {
            return;
        }
        for (id, name) in hints.into_iter().take(HANDOFF) {
            if id != self.id.addr()
                && name != self.onion
                && onion(&name)
                && !self.redundant_dial(Some(id), &name)
            {
                let _ = self.hints.try_send((Some(id), name));
            }
        }
    }
    // Only a Noise-authenticated Global link can receive this shortlist.
    // Never give a public discovery slot a neighbor list or a room address.
    fn handoff(&self, recipient: Addr) -> Option<Vec<u8>> {
        if self.private {
            return None;
        }
        let peers = self.peers.lock().unwrap();
        if peers.len() < MAX || peers.contains_key(&recipient) {
            return None;
        }
        let mut candidates: Vec<_> = peers.iter().filter(|(_, p)| p.degree < MAX).collect();
        if candidates.is_empty() {
            return None;
        }
        let pivot = OsRng.next_u32() as usize % candidates.len();
        candidates.rotate_left(pivot);
        candidates.sort_by_key(|(_, p)| (p.quality.weak, p.degree));
        let mut entries = vec![(self.id.addr(), self.onion.clone())];
        entries.extend(
            candidates
                .into_iter()
                .take(HANDOFF)
                .map(|(a, p)| (*a, p.onion.clone())),
        );
        Some(packet::encode_directory(&entries))
    }
    fn follow_handoff(&self, peer: Addr, payload: &[u8]) -> Result<()> {
        ensure!(!self.private && self.seeking());
        let intro = packet::decode_directory(payload);
        ensure!(
            (2..=HANDOFF + 1).contains(&intro.len())
                && intro[0].0 == peer
                && packet::encode_directory(&intro) == payload
                && intro.iter().all(|(_, o)| onion(o))
        );
        for (a, o) in intro.into_iter().skip(1) {
            if a != self.id.addr()
                && a != peer
                && o != self.onion
                && !self.peers.lock().unwrap().contains_key(&a)
            {
                let _ = self.hints.try_send((Some(a), o));
            }
        }
        Ok(())
    }
    async fn attach<S: futures::AsyncRead + futures::AsyncWrite + Unpin + Send + 'static>(
        self: Arc<Self>,
        mut link: AsyncLink<S>,
        expected: Option<Addr>,
        outbound: bool,
    ) -> Result<()> {
        let peer = link.peer_addr();
        ensure!(peer != self.id.addr() && expected.is_none_or(|a| a == peer));
        if !outbound {
            if let Some(contacts) = self.handoff(peer) {
                timeout(WAIT, link.send(FrameType::PeerDirectory, &contacts)).await??;
                return Ok(());
            }
        }
        let mut changed = self.changes.subscribe();
        if self.private {
            // A room can outlive the other service. Withhold the introduction
            // while its old link still owns this identity. Otherwise the
            // returning peer can show a connection and send the first line
            // just before we reject it as a duplicate. Never evict a live
            // link. Bound the wait and recheck ownership at insertion.
            let deadline = tokio::time::Instant::now() + Duration::from_secs(12);
            while self.peers.lock().unwrap().contains_key(&peer) {
                tokio::time::timeout_at(deadline, changed.changed()).await??;
            }
        }
        let entries = packet::encode_directory(&[(self.id.addr(), self.onion.clone())]);
        // The lower address selects exactly one of any crossed
        // dials. It withholds its introduction until the remote introduction
        // checks out and the link owns the peer entry. The other endpoint
        // never exposes a losing link to a local sender. Old clients already
        // send their introduction immediately in either direction.
        let acknowledge = self.id.addr() < peer;
        if !acknowledge {
            timeout(WAIT, link.send(FrameType::PeerDirectory, &entries)).await??;
        }
        let (t, payload) = timeout(WAIT, link.recv()).await??;
        ensure!(t == FrameType::PeerDirectory && payload.len() <= 320);
        if payload.len() >= 140 {
            // One hop only, in response to our own public discovery dial.
            // The ordinary bounded dialing queue checks each expected address.
            ensure!(outbound && expected.is_none());
            return self.follow_handoff(peer, &payload);
        }
        let intro = packet::decode_directory(&payload);
        ensure!(
            intro.len() == 1
                && intro[0].0 == peer
                && if self.c.is_none() {
                    intro[0].1.is_empty()
                } else {
                    onion(&intro[0].1)
                }
        );
        let (tx, mut rx) = mpsc::channel::<(bool, String)>(24);
        let (control, mut signals) = mpsc::channel(2);
        {
            let mut peers = self.peers.lock().unwrap();
            ensure!(peers.len() < MAX && !peers.contains_key(&peer));
            peers.insert(peer, Peer::new(intro[0].1.clone(), tx, self.private));
            self.changes.send_replace(self.discovery_count(&peers));
            changed.borrow_and_update();
        }
        let (mut read, mut write) = link.split();
        let me = self.clone();
        let writer = async move {
            // Announce all capabilities together. The directory, when owed,
            // is first so the remote side can finish attaching immediately.
            let mut initial = Vec::new();
            if acknowledge {
                initial.push((FrameType::PeerDirectory, entries));
            }
            let share_directory = !me.private && me.c.is_some();
            let mut followup = false;
            if !me.private {
                for capability in [&b"\x002"[..], b"\x00M2", b"\x00G2", quality::HELLO] {
                    let mut body = vec![packet::CHAT];
                    body.extend(capability);
                    initial.push((FrameType::Data, packet::build_ipv6(me.id.addr(), peer, &body)));
                }
            }
            if share_directory {
                // Use the existing first directory tick in the authenticated
                // introduction batch. A lone neighbor already knows both ends.
                let directory = me.list();
                if directory.len() > 2 {
                    initial.push((FrameType::PeerDirectory, packet::encode_directory(&directory)));
                    followup = true;
                }
            }
            if !initial.is_empty() && !matches!(timeout(WAIT, write.send_many(initial)).await, Ok(Ok(()))) {
                return;
            }
            let mut tick = tokio::time::interval(Duration::from_secs(45));
            tick.set_missed_tick_behavior(tokio::time::MissedTickBehavior::Delay);
            let mut probes = tokio::time::interval(quality::INTERVAL);
            let mut probing = false;
            let mut active = false;
            // Coalesce bursts of new peers. A fresh authenticated directory
            // reaches existing neighbors without delaying chat or the heartbeat.
            let mut update = None;
            if share_directory {
                tick.reset_after(Duration::from_secs(if followup { 7 } else { 45 }));
            }
            loop {
                let (t, data) = tokio::select! {
                    Some(signal) = signals.recv(), if !me.private => {
                        match signal {
                            quality::Control::Ready => {
                                probing = true;
                                continue;
                            }
                            quality::Control::Echo(token) => {
                                let mut frame = vec![quality::PONG];
                                frame.extend(token);
                                (FrameType::Keepalive,frame)
                            }
                        }
                    }
                    _ = probes.tick(), if probing => {
                        let result = me.measure(peer, |link| link.probe(tokio::time::Instant::now(), active));
                        // Start the next interval from the actual send time.
                        // A late wakeup must not shorten the next interval.
                        probes.reset();
                        active = false;
                        let token = match result {
                            Ok(Some(token)) => token,
                            Ok(None) => continue,
                            Err(_) => break,
                        };
                        let mut frame = vec![quality::PING];
                        frame.extend(token);
                        (FrameType::Keepalive,frame)
                    }
                    _=changed.changed(), if me.c.is_some() && update.is_none() => {
                        update = Some(tokio::time::Instant::now()+Duration::from_millis(250));
                        followup = false;
                        continue
                    }
                    _=tokio::time::sleep_until(update.unwrap_or_else(tokio::time::Instant::now)), if update.is_some() => {
                        update = None;
                        if me.count()>=2 {
                            // A just-started peer may still be publishing its
                            // service. Give a failed hint one early retry.
                            tick.reset_after(Duration::from_secs(7));
                            followup=true;
                        }
                        changed.borrow_and_update();
                        (FrameType::PeerDirectory,packet::encode_directory(&me.list()))
                    }
                    _=tick.tick()=>{
                        if me.c.is_some() && !followup && me.count()>=2 {
                            tick.reset_after(Duration::from_secs(7));
                            followup=true;
                        }
                        (FrameType::PeerDirectory,packet::encode_directory(&me.list()))
                    },
                    line=rx.recv()=> {
                        let Some((direct,line))=line else{break};
                        let Some(data) = data_frame(me.id.addr(), peer, me.private, direct, &line) else {continue};
                        active = true;
                        (FrameType::Data,data)
                    }
                };
                let send = async {
                    if t != FrameType::Data {
                        return write.send(t, &data).await;
                    }
                    let size = data.len();
                    let mut batch = vec![(t, data)];
                    batch.extend(queued_data(&mut rx, me.id.addr(), peer, me.private, size)
                        .map(|next| (FrameType::Data, next)));
                    write.send_many(batch).await
                };
                if !matches!(timeout(WAIT, send).await, Ok(Ok(()))) {
                    break;
                }
            }
        };
        let reader = async {
            let joined = std::time::Instant::now();
            let reverse_at = tokio::time::Instant::now() + REVERSE_AFTER;
            let mut reverse = Vec::new();
            let mut tried_reverse = false;
            let burst = if self.private { 128 } else { 16 };
            let mut budget = burst;
            let mut requested = social::REQUESTED_BURST;
            let mut negotiated = false;
            let mut controls = 6;
            let mut bulk = social::BULK_BURST;
            let mut relays = social::RELAY_BURST;
            let mut since = std::time::Instant::now();
            loop {
                // Preserve a partially read frame across the timer. A cancelled
                // recv could otherwise lose part of the encrypted stream.
                let incoming = timeout(Duration::from_secs(115), read.recv());
                tokio::pin!(incoming);
                let frame = tokio::select! {
                    biased;
                    _ = tokio::time::sleep_until(reverse_at), if !reverse.is_empty() => {
                        tried_reverse = true;
                        self.reverse_hints(std::mem::take(&mut reverse));
                        incoming.await
                    }
                    frame = &mut incoming => frame,
                };
                let Ok(Ok((t, b))) = frame else {
                    break;
                };
                if since.elapsed() >= Duration::from_secs(5) {
                    budget = burst;
                    requested = social::REQUESTED_BURST;
                    controls = 6;
                    bulk = social::BULK_BURST;
                    relays = social::RELAY_BURST;
                    since = std::time::Instant::now();
                }
                let bulletin = !self.private
                    && t == FrameType::Data
                    && (b.get(41..44) == Some(b"\x00G[") || b.get(41..43) == Some(b"\x00P"));
                // A busy file transfer must not spend the public feed's
                // allowance, or vice versa. The hub applies tighter limits.
                let relay = bulletin && b[43..].starts_with(social::RELAY_PREFIX);
                // Only consume an extra block allowance on this same link, once,
                // for an exact file and offset requested by the local desktop.
                let solicited = self.private && requested != 0 && t == FrameType::Data
                    && b.get(40..45) == Some(&[packet::CHAT, 0, b'D', 0, b'B'])
                    && self.peers.lock().unwrap().get(&peer).is_some_and(|p|
                        p.requested.lock().unwrap().consume(&b[45..], std::time::Instant::now()));
                let remaining = if solicited {
                    &mut requested
                } else if !self.private
                    && (t == FrameType::Keepalive
                        || (t == FrameType::Data && b.get(41..) == Some(quality::HELLO)))
                {
                    &mut controls
                } else if relay {
                    &mut relays
                } else if bulletin {
                    &mut bulk
                } else {
                    &mut budget
                };
                if *remaining == 0 {
                    break;
                }
                *remaining -= 1;
                match t {
                    FrameType::Keepalive if negotiated && b.len() == 9 => {
                        let token = b[1..].try_into().unwrap();
                        match b[0] {
                            quality::PING => {
                                let _ = control.try_send(quality::Control::Echo(token));
                            }
                            quality::PONG => {
                                self.measure(peer, |link| {
                                    link.reply(token, tokio::time::Instant::now())
                                });
                            }
                            _ => break,
                        }
                    }
                    FrameType::PeerDirectory if b.len() <= 1024 => {
                        let directory = packet::decode_directory(&b);
                        if !self.private {
                            if let Some(p) = self.peers.lock().unwrap().get_mut(&peer) {
                                p.degree = directory.len().saturating_sub(1).min(MAX);
                            }
                        }
                        if !self.seeking() {
                            continue;
                        }
                        for (a, o) in directory.into_iter().take(MAX + 1) {
                            if self.c.is_some()
                                && onion(&o)
                                && a != self.id.addr()
                                && o != self.onion
                                && a != peer
                                && !self.peers.lock().unwrap().contains_key(&a)
                            {
                                if self.id.addr() < a || joined.elapsed() >= Duration::from_secs(6)
                                {
                                    let _ = self.hints.try_send((Some(a), o));
                                } else if !self.private
                                    && !tried_reverse
                                    && reverse.len() < HANDOFF
                                    && !reverse.iter().any(|(id, name)| *id == a || *name == o)
                                {
                                    reverse.push((a, o));
                                }
                            }
                        }
                    }
                    FrameType::Data
                        if (42..=if self.private {
                            social::MAX_LINE + 43
                        } else if bulletin {
                            social::BULK_LINE + 43
                        } else {
                            523
                        })
                            .contains(&b.len()) =>
                    {
                        let Ok(h) = packet::parse_ipv6(&b) else { break };
                        if h.src != peer
                            || h.dst != self.id.addr()
                            || h.next_header != packet::NO_NEXT_HEADER
                            || h.payload_len as usize + 40 != b.len()
                            || b[40] != packet::CHAT
                        {
                            break;
                        }
                        if !self.private && &b[41..] == quality::HELLO {
                            if !negotiated {
                                negotiated = true;
                                let _ = control.try_send(quality::Control::Ready);
                            }
                            continue;
                        }
                        if !self.private && &b[41..] == b"\x002" {
                            if let Some(p) = self.peers.lock().unwrap().get_mut(&peer) {
                                if !p.modern {
                                    p.modern = true;
                                    self.capabilities.send_replace(());
                                }
                            }
                            continue;
                        }
                        if !self.private && &b[41..] == b"\x00M2" {
                            if let Some(p) = self.peers.lock().unwrap().get_mut(&peer) {
                                if !p.relay {
                                    p.relay = true;
                                    self.capabilities.send_replace(());
                                }
                            }
                            continue;
                        }
                        if !self.private && &b[41..] == b"\x00G2" {
                            if let Some(p) = self.peers.lock().unwrap().get_mut(&peer) {
                                if !p.bulletins {
                                    p.bulletins = true;
                                    self.capabilities.send_replace(());
                                }
                            }
                            continue;
                        }
                        if bulletin {
                            if !self
                                .peers
                                .lock()
                                .unwrap()
                                .get(&peer)
                                .is_some_and(|p| p.bulletins && (!relay || p.relay))
                            {
                                continue;
                            }
                            if b[42] == b'P' {
                                if let Some(line) = social::unpack_piece(&b[41..]) {
                                    let _ = self.directory.send((peer, true, line));
                                }
                            } else if let Ok(line) = std::str::from_utf8(&b[43..]) {
                                if social::bulletin_line(line) {
                                    let _ = self.directory.send((peer, true, line.into()));
                                }
                            }
                            continue;
                        }
                        if !self.private && b[41..].starts_with(b"\x00W") {
                            if let Ok(line) = std::str::from_utf8(&b[43..]) {
                                if clean(line) {
                                    let _ = self.directory.send((peer, false, line.into()));
                                }
                            }
                            continue;
                        }
                        let direct = b[41..].starts_with(b"\x00D");
                        if self.private && direct && b[43..].starts_with(b"\0B") {
                            let Some(line) = social::unpack_private(&b[43..]) else { break };
                            let _ = self.inbox.send((peer, true, line));
                            continue;
                        }
                        let Ok(line) = std::str::from_utf8(&b[if direct { 43 } else { 41 }..])
                        else {
                            break;
                        };
                        if social::valid(line, self.private) {
                            let _ = self.inbox.send((peer, direct, line.into()));
                        }
                    }
                    _ => break,
                }
            }
        };
        tokio::select! {_=writer=>(),_=reader=>()}
        let mut peers = self.peers.lock().unwrap();
        peers.remove(&peer);
        self.changes.send_replace(self.discovery_count(&peers));
        Ok(())
    }
    fn redundant_dial(&self, expected: Option<Addr>, name: &str) -> bool {
        let peers = self.peers.lock().unwrap();
        self.discovery_count(&peers) >= TARGET
            || expected.is_some_and(|id| peers.contains_key(&id))
            || peers.values().any(|peer| peer.onion == name)
    }

    async fn dial(self: Arc<Self>, expected: Option<Addr>, o: String, client: Client) -> Result<()> {
        ensure!(onion(&o) && o != self.onion && self.count() < MAX);
        if let Some(a) = expected {
            ensure!(!self.peers.lock().unwrap().contains_key(&a));
        }
        let permit = self.permits.clone().try_acquire_owned()?;
        let mut changes = self.changes.subscribe();
        let connect = timeout(WAIT, client.connect((o.as_str(), MESH_PORT)));
        tokio::pin!(connect);
        // A connection arriving from the other direction can finish while
        // this circuit is still building. Cancel only unclaimed Global
        // dials. Never interrupt a handshake or an established link.
        let stream = loop {
            if !self.private && self.redundant_dial(expected, &o) {
                return Ok(());
            }
            tokio::select! {
                _ = changes.changed(), if !self.private => continue,
                stream = &mut connect => break stream??,
            }
        };
        let link = timeout(
            WAIT,
            AsyncLink::handshake(stream, &self.id, true, self.id.network()),
        )
        .await??;
        let _permit = permit;
        self.clone().attach(link, expected, true).await
    }
}
fn mode_file(lab: bool) -> &'static std::path::Path {
    std::path::Path::new(if lab { "link-mode" } else { "/var/lib/meshtor-link/mode" })
}

fn load_mode(path: &std::path::Path) -> Result<bool> {
    match std::fs::read(path) {
        Ok(v) if v == b"tfc\n" => Ok(true),
        Ok(v) if v == b"standard\n" => Ok(false),
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(false),
        _ => anyhow::bail!("unable to read peer timing preference"),
    }
}

#[test]
fn timing_preference_restores_but_never_guesses_at_a_broken_file() {
    let folder = std::env::temp_dir().join(format!("mt-mode-{}", rand_core::OsRng.next_u64()));
    std::fs::create_dir(&folder).unwrap();
    let path = folder.join("mode");
    assert!(!load_mode(&path).unwrap());
    for enabled in [true, false, true] {
        save_mode(&path, enabled).unwrap();
        assert_eq!(load_mode(&path).unwrap(), enabled);
    }
    std::fs::write(&path, b"?").unwrap();
    assert!(load_mode(&path).is_err());
    std::fs::remove_file(path).unwrap();
    std::fs::remove_dir(folder).unwrap();
}

fn save_mode(path: &std::path::Path, enabled: bool) -> Result<()> {
    use std::io::Write;
    use std::os::unix::fs::OpenOptionsExt;
    let tmp = path.with_extension("next");
    let mut f = std::fs::OpenOptions::new().create(true).truncate(true).write(true)
        .mode(0o600).custom_flags(libc::O_NOFOLLOW).open(&tmp)?;
    f.write_all(if enabled { b"tfc\n" } else { b"standard\n" })?;
    f.sync_all()?;
    std::fs::rename(tmp, path)?;
    Ok(())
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
    let rooms = Arc::new(Semaphore::new(4));
    let changes = Arc::new(tokio::sync::Mutex::new(()));
    let lab = socket == "control";
    loop {
        let (mut sock, _) = listener.accept().await?;
        let Ok(permit) = bound.clone().try_acquire_owned() else {
            continue;
        };
        let n = n.clone();
        let rooms = rooms.clone();
        let changes = changes.clone();
        tokio::spawn(async move {
            let _permit = permit;
            let mut msg = [0u8; 5];
            if !matches!(
                timeout(Duration::from_secs(3), sock.read_exact(&mut msg)).await,
                Ok(Ok(_))
            ) {
                return;
            }
            // Never accept timing choices from room messages or the web gateway.
            if matches!(&msg, b"MODE\n" | b"TFC1\n" | b"TFC0\n" | b"RATE\n" | b"FAST\n" | b"SLOW\n") {
                let _change = changes.lock().await;
                if !matches!(&msg, b"MODE\n" | b"RATE\n") && !lab
                    && !sock.peer_cred().is_ok_and(|p| matches!(p.uid(), 0 | 1000)) {
                    let _ = sock.write_all(b"DENIED\n").await;
                    return;
                }
                if matches!(&msg, b"TFC1\n" | b"TFC0\n") {
                    let enable = &msg == b"TFC1\n";
                    if !matches!(tokio::task::spawn_blocking(move || save_mode(mode_file(lab), enable)).await, Ok(Ok(()))) {
                        let _ = sock.write_all(b"ERROR\n").await;
                        return;
                    }
                    meshtor::tfc::set_cover(enable);
                } else if matches!(&msg, b"FAST\n" | b"SLOW\n") {
                    meshtor::tfc::offer_fast(&msg == b"FAST\n");
                }
                let (left, fast) = meshtor::tfc::rate_status();
                let reply = if matches!(&msg, b"MODE\n" | b"TFC1\n" | b"TFC0\n") {
                    let (cover, incoming, reporting) = meshtor::tfc::cover_status();
                    format!("{} {left} {fast} {incoming} {reporting}\n", cover as u8)
                } else {
                    format!("{left} {fast}\n")
                };
                drop(_change);
                let _ = sock.write_all(reply.as_bytes()).await;
                return;
            }
            if &msg == b"INFO\n" {
                let _ = sock
                    .write_all(format!("{} {}\n", n.count(), short(n.id.addr())).as_bytes())
                    .await;
                return;
            }
            if &msg == b"WEBX\n" {
                drop(_permit);
                let _ = gateway::browser(sock).await;
                return;
            }
            if &msg == b"ZONE\n" {
                let _ = gateway::register(sock, &n).await;
                return;
            }
            if n.onion.is_empty() && &msg != b"ROOM\n" {
                let _ = sock.write_all(b"PRIVATE\n").await;
                return;
            }
            if &msg == b"DESK\n" || &msg == b"FIND\n" {
                let _ = social::desktop(n, sock, "", &msg == b"FIND\n").await;
                return;
            }
            if &msg == b"ROOM\n" {
                if let Ok(_limit) = rooms.try_acquire_owned() {
                    if let Some(c) = &n.c {
                        let _ = social::room(c.clone(), sock).await;
                    } else {
                        let _ = local::room(sock).await;
                    }
                }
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
                                social::deliver(&n, "*", s, false);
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
                while let Ok((addr, direct, body)) = inbox.recv().await {
                    if direct {
                        continue;
                    }
                    let line = if body.starts_with("\0R") {
                        format!("{} via mesh  {}\n", short(addr), &body[18..])
                    } else {
                        format!("{}  {}\n", short(addr), body)
                    };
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
const SLOT_WAIT: Duration = Duration::from_secs(18);

async fn volunteer(c: &Client, seed: [u8; 32], mut epoch: u64, own: String) -> Result<()> {
    loop {
        serve_slot(c, seed, epoch, &own).await?;
        // A healthy neighborhood stops looking up public slots. Let only
        // the outgoing volunteer check the next day, so that connected
        // participants remain reachable without waking the whole mesh.
        let next = rotate::epoch_now(&seed);
        if next <= epoch {
            return Ok(());
        }
        sleep(Duration::from_millis(
            200 + u64::from(OsRng.next_u32() % 3800),
        ))
        .await;
        let name = rotate::epoch_address(&seed, next);
        let occupied = matches!(timeout(SLOT_WAIT, hint(c, &name)).await, Ok(Ok(_)));
        if !renew_slot(epoch, next, rotate::epoch_now(&seed), occupied) {
            return Ok(());
        }
        epoch = next;
    }
}

fn renew_slot(previous: u64, next: u64, now: u64, occupied: bool) -> bool {
    next > previous && next == now && !occupied
}

async fn serve_slot(c: &Client, seed: [u8; 32], epoch: u64, own: &str) -> Result<()> {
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
        let own = own.to_owned();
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
// Back off even when an introduction answers only with our own address.
// A single slow slot cannot set the pace for its sibling.
fn retry_delay(peers: usize, rounds: u8, jitter: u32) -> Duration {
    let (base, spread) = match (peers, rounds) {
        (0, 0..=1) => (1, 3),
        (0, 2..=3) => (4, 4),
        (0, 4..=5) => (10, 7),
        (0, _) => (18, 16),
        (1, 0..=2) => (5, 6),
        (1, 3) => (8, 8),
        (1, _) => (60, 21),
        _ => (210, 16),
    };
    Duration::from_secs(base + u64::from(jitter % spread))
}

// Leave the second lookup its full Tor budget. Only the first cold lookup
// of the volunteering slot gets a short deadline. That slot can miss a
// newly published descriptor while its first rendezvous is still pending.
fn lookup_budget(alternate: bool, peers: usize, rounds: u8) -> Duration {
    if !alternate && peers == 0 && rounds == 0 {
        Duration::from_secs(10)
    } else {
        SLOT_WAIT
    }
}

// A collision can leave everyone answering the same slot. An isolated
// node can hand its single volunteer role to the other missing slot once.
// Keep the decision in memory. A working second slot is never displaced.
struct Volunteer {
    task: Option<tokio::task::JoinHandle<()>>,
    slot: Option<bool>,
    switched: bool,
    first_contact: Option<tokio::time::Instant>,
}
impl Volunteer {
    // Prefer the slot whose lookup actually failed first. The other slot
    // can still be completing a healthy (but slower) rendezvous.
    fn select_slot(&mut self, alternate: bool, may_switch: bool) -> bool {
        if let Some(current) = self.slot {
            if current != alternate {
                if self.switched || !may_switch {
                    return false;
                }
                if let Some(task) = self.task.take() {
                    task.abort();
                }
                self.switched = true;
            }
        }
        self.slot = Some(alternate);
        self.task.as_ref().is_none_or(|task| task.is_finished())
    }

    // A late joiner can hear from the other slot while its first slot is
    // still loading. Give that dial a short chance before publishing a
    // competing descriptor. An untrusted hint cannot renew this grace.
    fn waiting_for_link(&self, now: tokio::time::Instant) -> bool {
        self.task.is_none()
            && self
                .first_contact
                .is_some_and(|at| now.saturating_duration_since(at) < Duration::from_secs(5))
    }
}

impl Drop for Volunteer {
    fn drop(&mut self) {
        if let Some(task) = self.task.take() {
            task.abort();
        }
    }
}

fn slot_target(alternate: bool) -> usize {
    // Two direct links can exchange fresh directories. Keep the primary
    // lookup available for partitions, but retire the redundant rendezvous.
    if alternate {
        2
    } else {
        TARGET
    }
}

// A volunteer can otherwise tear down its only descriptor as the other
// slot times out, just as a new peer is dialing it. Give the first publication
// a full lookup and dial head start. Still change sides once on collision.
fn volunteer_fallback(jitter: u32) -> Duration {
    SLOT_WAIT + Duration::from_secs(10 + u64::from(jitter % 10))
}

async fn discover_slot(n: Arc<Network>, seed: [u8; 32], alternate: bool, role: &Mutex<Volunteer>) {
    let Some(client) = &n.c else { return };
    let target = slot_target(alternate);
    let mut changes = n.changes.subscribe();
    let fallback = volunteer_fallback(OsRng.next_u32());
    let mut alone_since = tokio::time::Instant::now();
    let mut fresh = None;
    let mut rounds = 0u8;
    sleep(Duration::from_millis(50 + OsRng.next_u32() as u64 % 450)).await;
    loop {
        // A healthy mesh needs no recurring public lookups. Retain any
        // existing volunteer until it expires and wake on membership loss.
        while *changes.borrow_and_update() >= target {
            if changes.changed().await.is_err() {
                return;
            }
        }
        let epoch = rotate::epoch_now(&seed);
        let name = rotate::epoch_address(&seed, epoch);
        // Bound an unanswered discovery slot without cutting the budget
        // for an authenticated peer connection or a user's web request.
        // Cancel a redundant lookup as soon as introductions succeed.
        // Use an independent receiver so the retry loop sees membership
        // loss too. The lookup schedule never depends on browser activity.
        let mut joined = changes.clone();
        let budget = lookup_budget(alternate, n.count(), rounds);
        // A cached meeting point can repeatedly return our own onion, or
        // the same unreachable volunteer. Spend one scheduled retry on a
        // separate Tor isolation group, only during the initial search.
        // Hold onto that group for subsequent attempts on this slot.
        if rounds == 2 && n.count() == 0 && fresh.is_none() {
            fresh = Some(client.isolated_client());
        }
        let reader = fresh.as_ref().unwrap_or(client);
        let lookup = async {
            tokio::select! {
                biased;
                _ = joined.wait_for(|count| *count >= target) => None,
                result = timeout(budget, hint(reader, &name)) => Some(result)
            }
        };
        let publish = |switch: bool| {
            let mut host = role.lock().unwrap();
            if host.waiting_for_link(tokio::time::Instant::now()) {
                return;
            }
            if !host.select_slot(alternate, switch && n.count() == 0) {
                return;
            }
            let c = client.clone();
            let own = n.onion.clone();
            host.task = Some(tokio::spawn(async move {
                let _ = volunteer(&c, seed, epoch, own).await;
            }));
        };
        // A short speculative timer made simultaneous joiners overwrite
        // the same still-live slot before its first response arrived.
        // Both bounded lookups are already running. Wait for a result.
        let result = lookup.await;
        let Some(result) = result else {
            rounds = 0;
            alone_since = tokio::time::Instant::now();
            continue;
        };
        if let Ok(Ok(o)) = result {
            if o != n.onion
                && n.seeking()
                && !n.peers.lock().unwrap().values().any(|p| p.onion == o)
            {
                if n.hints.try_send((None, o)).is_ok() && n.count() == 0 {
                    role.lock()
                        .unwrap()
                        .first_contact
                        .get_or_insert_with(tokio::time::Instant::now);
                }
            }
        } else if n.count() < 2 {
            publish(alone_since.elapsed() >= fallback);
        }
        let peers = *changes.borrow_and_update();
        if peers >= target {
            rounds = 0;
            continue;
        }
        if peers > 0 {
            alone_since = tokio::time::Instant::now();
        }
        let delay = retry_delay(peers, rounds, OsRng.next_u32());
        rounds = rounds.saturating_add(1);
        let wake = sleep(delay);
        tokio::pin!(wake);
        loop {
            tokio::select! {
                _=&mut wake => break,
                _=changes.changed() => {
                    let now = *changes.borrow_and_update();
                    if now >= target { break; }
                    if now < peers && now < 2 {
                        alone_since=tokio::time::Instant::now();
                        rounds = 0;
                        sleep(retry_delay(0,0,OsRng.next_u32())).await;
                        break;
                    }
                }
            }
        }
    }
}

async fn discover(n: Arc<Network>, label: &str, returning: Contacts) {
    let seeds: [[u8; 32]; 2] = std::array::from_fn(|i| {
        *blake3::hash(format!("MeshTor public discovery v1 {label} {i}").as_bytes()).as_bytes()
    });
    let first = (OsRng.next_u32() % 2) as usize;
    let role = Mutex::new(Volunteer {
        task: None,
        slot: None,
        switched: false,
        first_contact: None,
    });
    tokio::join!(
        return_to_neighbors(n.clone(), returning),
        discover_slot(n.clone(), seeds[first], false, &role),
        discover_slot(n, seeds[1 - first], true, &role)
    );
}
// meshtor.bridge=address:port,fingerprint on the kernel command line, once per bridge.
fn boot_bridges(boot: &str) -> Vec<String> {
    boot.split_ascii_whitespace()
        .filter_map(|v| v.strip_prefix("meshtor.bridge="))
        .map(|v| v.replace(',', " "))
        .collect()
}

fn global_config(bridges: &[String]) -> Result<arti_client::TorClientConfig> {
    let mut cfg = arti_client::TorClientConfig::builder();
    tor_transport::use_bridges(&mut cfg, bridges)?;
    cfg.preemptive_circuits()
        .disable_at_threshold(GLOBAL_PREEMPTIVE_LIMIT)
        .set_initial_predicted_ports(vec![443]);
    Ok(cfg.build()?)
}

async fn global_transport(bridges: &[String]) -> Result<Client> {
    let _ = rustls::crypto::ring::default_provider().install_default();
    let config = global_config(bridges)?;
    Ok(timeout(
        Duration::from_secs(180),
        TorClient::create_bootstrapped(config),
    )
    .await??)
}

// A fresh process drops Arti's stale circuits, gateway pools and onion
// services together. Keep the public session identity only in systemd's
// per-boot, service-private tmpfs so delayed posts keep their original IDs.
fn session_identity(path: &std::path::Path) -> Result<Identity> {
    use std::io::{Read, Write};
    use std::os::unix::fs::OpenOptionsExt;
    let mut seed = zeroize::Zeroizing::new([0u8; 32]);
    match std::fs::OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW)
        .open(path)
    {
        Ok(mut file) => {
            ensure!(file.metadata()?.len() == 32);
            file.read_exact(&mut *seed)?;
        }
        Err(err) if err.kind() == std::io::ErrorKind::NotFound => {
            OsRng.fill_bytes(&mut *seed);
            let tmp = path.with_extension("next");
            let mut file = std::fs::OpenOptions::new()
                .write(true)
                .create(true)
                .truncate(true)
                .mode(0o600)
                .custom_flags(libc::O_NOFOLLOW)
                .open(&tmp)?;
            file.write_all(&*seed)?;
            std::fs::rename(tmp, path)?;
        }
        Err(err) => return Err(err.into()),
    }
    Ok(Identity::from_seed(*seed))
}

fn default_route(table: &str) -> Option<String> {
    table
        .lines()
        .filter_map(|line| {
            let mut fields = line.split_whitespace();
            let interface = fields.next()?;
            if interface == "lo" || fields.next()? != "00000000" {
                return None;
            }
            let gateway = fields.next()?;
            let flags = u32::from_str_radix(fields.next()?, 16).ok()?;
            if flags & 1 == 0 {
                return None;
            }
            let metric = fields.nth(2)?.parse::<u32>().ok()?;
            Some((metric, format!("{interface}/{gateway}")))
        })
        .min()
        .map(|(_, route)| route)
}

#[derive(Default)]
struct Uplink {
    previous: Option<String>,
    down: bool,
    candidate: Option<String>,
}

impl Uplink {
    // Ignore initial DHCP, but rebuild after an interrupted connection
    // even when the router gives us exactly the same address again.
    fn restored(&mut self, route: Option<String>) -> bool {
        let Some(current) = route else {
            self.down = self.previous.is_some();
            self.candidate = None;
            return false;
        };
        let initial = self.previous.get_or_insert_with(|| current.clone());
        if !self.down && *initial == current {
            self.candidate = None;
            return false;
        }
        if self.candidate.as_ref() == Some(&current) {
            return true;
        }
        self.candidate = Some(current);
        false
    }
}

// Global membership is already public to participants. Carry a *single*
// snapshot through an automatic service restart, inside the existing
// service-only per-boot directory. Never write on an idle link change.
// Read and unlink before bootstrapping Tor, even if startup later fails.
const RETURN_LIMIT: usize = 2;
const RETURN_TTL: Duration = Duration::from_secs(30);
type Contacts = Vec<(Addr, String)>;
type Active = std::sync::OnceLock<Arc<Network>>;

fn remember(path: &std::path::Path, owner: Addr, contacts: &[(Addr, String)]) -> std::io::Result<()> {
    use std::{io::Write, os::unix::fs::OpenOptionsExt};
    if contacts.is_empty() || contacts.len() > RETURN_LIMIT {
        return Ok(());
    }
    let mut file = std::fs::OpenOptions::new()
        .create_new(true)
        .write(true)
        .mode(0o600)
        .open(path)?;
    let mut bytes = owner.to_vec();
    bytes.extend(packet::encode_directory(contacts));
    file.write_all(&bytes)
}

fn take_contacts(path: &std::path::Path, owner: Addr) -> Option<Contacts> {
    use std::{io::Read, os::unix::fs::OpenOptionsExt};
    let file = std::fs::OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK)
        .open(path)
        .ok()?;
    std::fs::remove_file(path).ok()?;
    let meta = file.metadata().ok()?;
    if !meta.is_file() || meta.permissions().mode() & 0o077 != 0
        || meta.modified().ok()?.elapsed().ok()? > RETURN_TTL
    {
        return None;
    }
    let mut buf = Vec::new();
    file.take(256).read_to_end(&mut buf).ok()?;
    let data = buf.strip_prefix(owner.as_slice())?;
    let contacts = packet::decode_directory(data);
    if contacts.len() > RETURN_LIMIT || packet::encode_directory(&contacts) != data
        || contacts.iter().any(|(id, name)| *id == owner || !onion(name))
    {
        return None;
    }
    Some(contacts)
}

fn snapshots(n: &Network) -> Contacts {
    if n.private {
        return Vec::new();
    }
    let peers = n.peers.lock().unwrap();
    let mut live: Vec<_> = peers.iter()
        .filter(|(_, p)| p.modern && onion(&p.onion) && p.onion != n.onion)
        .collect();
    live.sort_by_key(|(_, p)| p.quality.weak);
    live.into_iter().take(RETURN_LIMIT).map(|(id, p)| (*id, p.onion.clone())).collect()
}

async fn uplink_returned(active: &Active, lab: bool) -> Contacts {
    let mut uplink = Uplink::default();
    let mut last = Vec::new();
    let mut seen = tokio::time::Instant::now();
    loop {
        // The opt-in lab supplies only its own simulated route table. Never
        // touch the host adapter or use the OS service directory from a lab.
        let source = if lab { "lab-route" } else { "/proc/net/route" };
        if let Ok(table) = std::fs::read_to_string(source) {
            let route = default_route(&table).filter(|route| {
                let nic = route.split('/').next().unwrap_or_default();
                lab || std::fs::read_to_string(format!("/sys/class/net/{nic}/carrier"))
                    .map_or(true, |s| s.trim() != "0")
            });
            if uplink.restored(route) {
                return last;
            }
            // Freeze the last live snapshot during the outage. A socket can
            // disappear a tick before the OS announces loss of carrier.
            if !uplink.down && uplink.candidate.is_none() {
                if let Some(node) = active.get() {
                    let current = snapshots(node);
                    if !current.is_empty() || seen.elapsed() >= Duration::from_secs(3) {
                        last = current;
                        seen = tokio::time::Instant::now();
                    }
                }
            }
        }
        sleep(Duration::from_secs(1)).await;
    }
}

async fn return_to_neighbors(n: Arc<Network>, contacts: Contacts) {
    if n.private || contacts.is_empty() {
        return;
    }
    // Queue up to two known addresses. These are hints, never permission
    // to skip the handshake. The existing dialer checks both the onion and
    // expected Noise identity and enforces the normal shared limits.
    n.reverse_hints(contacts.clone());
    // Both sides can have lost the uplink together. Allow time for onion
    // publication, then give a still isolated service just one more pass.
    sleep(SLOT_WAIT).await;
    if n.count() == 0 {
        n.reverse_hints(contacts);
    }
}

async fn serve(active: &Active, runtime: Option<&std::path::Path>) -> Result<()> {
    let lab = std::env::var("MT_LAB").ok();
    let boot = std::fs::read_to_string("/proc/cmdline")?;
    let has = |flag| boot.split_ascii_whitespace().any(|v| v == flag);
    ensure!(!has("meshtor.source") && !has("meshtor.destination"), "offline TFC endpoint");
    // Restore before the first connection, including after automatic uplink recovery.
    meshtor::tfc::set_cover(load_mode(mode_file(lab.is_some()))?);
    let label = lab.as_deref().unwrap_or("official-v1");
    let (dns, socks, http, path) = if lab.is_none() {
        (53, 9150, 8118, "/run/meshtor/control".to_owned())
    } else {
        let offset = std::env::var("MT_OFFSET")?.parse::<u16>()?;
        ensure!((10000..=50000).contains(&offset));
        (offset, offset + 1, offset + 2, "control".into())
    };
    let offline = has("meshtor.offline")
        || (lab.is_some() && std::env::var_os("MT_OFFLINE").is_some());
    if offline {
        gateway::run(false, dns, socks, http).await?;
        return control(local::network(Identity::generate()), &path).await;
    }
    let cfg = tor_hsservice::config::OnionServiceConfigBuilder::default()
        .nickname("live".parse()?)
        .build()?;
    // Decide before creating an onion service or requesting a public hint.
    let private_only = has("meshtor.private")
        || std::env::var_os("MT_PRIVATE_ONLY").is_some();
    let scope =
        *blake3::hash(format!("MeshTor Live public network v1 {label}").as_bytes()).as_bytes();
    let key = rotate::rotating_psk(&scope, "")?;
    let (id, returning) = match runtime.filter(|_| !private_only) {
        Some(dir) => {
            let id = session_identity(&dir.join("global-session"))?.in_network(&key);
            let returning = take_contacts(&dir.join("global-return"), id.addr()).unwrap_or_default();
            (id, returning)
        }
        None => (Identity::generate().in_network(&key), Vec::new()),
    };
    let bridges = boot_bridges(&boot);
    let c = if private_only {
        let mut config = arti_client::TorClientConfig::builder();
        tor_transport::use_bridges(&mut config, &bridges)?;
        tor_transport::bootstrap_with(config.build()?, Duration::from_secs(180)).await?
    } else {
        global_transport(&bridges).await?
    };
    let global = if private_only {
        None
    } else {
        Some(
            c.launch_onion_service(cfg)?
                .ok_or_else(|| anyhow::anyhow!("no onion service"))?,
        )
    };
    let onion = if let Some((service, _)) = &global {
        service
            .onion_address()
            .ok_or_else(|| anyhow::anyhow!("address unavailable"))?
            .display_unredacted()
            .to_string()
    } else {
        String::new()
    };
    let (tx, rx) = mpsc::channel(20);
    let n = Arc::new(Network {
        c: Some(c.clone()),
        id,
        onion,
        peers: Mutex::new(HashMap::new()),
        changes: tokio::sync::watch::channel(0).0,
        capabilities: tokio::sync::watch::channel(()).0,
        hints: tx,
        directory: broadcast::channel(32).0,
        inbox: broadcast::channel(64).0,
        private: false,
        permits: Arc::new(Semaphore::new(MAX + 2)),
    });
    gateway::run(true, dns, socks, http).await?;
    let Some((_keep, requests)) = global else {
        return control(n, &path).await;
    };
    let _ = active.set(n.clone());
    tokio::select! {
        r=social::connections(n.clone(),rx,requests,None)=>r?,
        _=discover(n.clone(),label,returning)=>(),
        r=control(n.clone(),&path)=>r?
    }
    anyhow::bail!("service ended")
}
#[cfg(test)]
mod discovery_tests {
    use super::*;

    #[test]
    fn restart_only_on_confirmed_link_recovery() {
        let mut up = Uplink::default();
        let link = || Some("eth0/gw".to_string());
        for event in [None, None, link(), link(), None, link(), None, link()] {
            assert!(!up.restored(event));
        }
        assert!(up.restored(link()));
        let mut changed = Uplink::default();
        assert!(!changed.restored(link()));
        assert!(!changed.restored(Some("wifi/gw".into())));
        assert!(changed.restored(Some("wifi/gw".into())));
        let table = "eth1 00000000 A 0003 0 0 200\neth0 00000000 B 0003 0 0 20\n";
        assert_eq!(default_route(table).as_deref(), Some("eth0/B"));
        assert_eq!(default_route("eth0 00000000 A 0000 0 0 100"), None);
    }

    #[test]
    fn return_contacts_are_one_shot_private_and_bound_to_this_session() {
        use std::fs::{self, File, Permissions};
        let dir = std::env::temp_dir().join(format!("mt-return-{}", OsRng.next_u64()));
        fs::create_dir(&dir).unwrap();
        let path = dir.join("global-return");
        let list = vec![([1; 16], format!("{}.onion", "a".repeat(56)))];
        let me = [2; 16];
        let write = || remember(&path, me, &list).unwrap();
        write();
        assert_eq!(fs::metadata(&path).unwrap().permissions().mode() & 0o777, 0o600);
        assert!(remember(&path, me, &list).is_err());
        assert_eq!(take_contacts(&path, me).unwrap(), list);
        assert!(take_contacts(&path, me).is_none());
        write();
        assert!(take_contacts(&path, [3; 16]).is_none());
        write();
        File::open(&path).unwrap().set_modified(std::time::UNIX_EPOCH).unwrap();
        assert!(take_contacts(&path, me).is_none());
        write();
        fs::set_permissions(&path, Permissions::from_mode(0o644)).unwrap();
        assert!(take_contacts(&path, me).is_none());
        write();
        File::options().write(true).open(&path).unwrap().set_len(40).unwrap();
        assert!(take_contacts(&path, me).is_none());
        for invalid in [(me, list[0].1.clone()), ([1; 16], "127.0.0.1".into())] {
            remember(&path, me, &[invalid]).unwrap();
            assert!(take_contacts(&path, me).is_none());
        }
        remember(&path, me, &[]).unwrap();
        remember(&path, me, &vec![list[0].clone(); RETURN_LIMIT + 1]).unwrap();
        assert!(!path.exists());
        fs::remove_dir(dir).unwrap();
    }

    #[test]
    fn only_active_global_peers_can_be_return_contacts() {
        let mut n = local::network(Identity::generate());
        let node = Arc::get_mut(&mut n).unwrap();
        for i in 1..=5 {
            let name = format!("{}.onion", ((b'a' + i) as char).to_string().repeat(56));
            let mut peer = Peer::new(name, mpsc::channel(24).0, i != 5);
            peer.quality.weak = i <= 2;
            node.peers.lock().unwrap().insert([i; 16], peer);
        }
        assert!(snapshots(node).is_empty());
        node.private = false;
        let contacts = snapshots(node);
        assert_eq!(contacts.len(), RETURN_LIMIT);
        assert!(contacts.iter().all(|(id, _)| (3..=4).contains(&id[0])));
    }

    #[test]
    fn late_joiner_grace_is_bounded() {
        let now = tokio::time::Instant::now();
        let mut role = Volunteer {
            task: None,
            slot: None,
            switched: false,
            first_contact: None,
        };
        assert!(!role.waiting_for_link(now));
        role.first_contact.get_or_insert(now);
        assert!(role.waiting_for_link(now + Duration::from_secs(4)));
        role.first_contact
            .get_or_insert(now + Duration::from_secs(4));
        assert!(!role.waiting_for_link(now + Duration::from_secs(5)));
    }

    #[test]
    fn reverse_pass_is_bounded_and_global_only() {
        let mut n = local::network(Identity::generate());
        let (tx, mut rx) = mpsc::channel(12);
        let node = Arc::get_mut(&mut n).unwrap();
        node.hints = tx;
        let make = || {
            (1..=6)
                .map(|i| {
                    (
                        [i; 16],
                        format!("{}.onion", ((b'a' + i) as char).to_string().repeat(56)),
                    )
                })
                .collect()
        };
        node.private = true;
        node.reverse_hints(make());
        assert!(rx.try_recv().is_err());
        node.private = false;
        node.reverse_hints(vec![
            (node.id.addr(), format!("{}.onion", "a".repeat(56))),
            ([7; 16], "localhost".into()),
        ]);
        assert!(rx.try_recv().is_err());
        node.reverse_hints(make());
        for i in 1..=HANDOFF {
            assert_eq!(rx.try_recv().unwrap().0, Some([i as u8; 16]));
        }
        assert!(rx.try_recv().is_err());
    }

    #[test]
    fn bridges_come_from_the_boot_line() {
        let line = "quiet meshtor.bridge=192.0.2.7:443,4352E58420E68F5E40BF7C74FADDCCD9D1349413 console=tty0";
        let bridges = boot_bridges(line);
        assert_eq!(bridges, ["192.0.2.7:443 4352E58420E68F5E40BF7C74FADDCCD9D1349413"]);
        global_config(&bridges).unwrap();
        assert!(boot_bridges("quiet console=tty0").is_empty());
        assert!(global_config(&["not a bridge".to_owned()]).is_err());
    }

    #[test]
    fn spare_routes_and_lookup_policy_are_bounded() {
        global_config(&[]).unwrap();
        assert_eq!(GLOBAL_PREEMPTIVE_LIMIT, 20);
        assert_eq!(slot_target(false), TARGET);
        assert_eq!(slot_target(true), 2);
        assert!(slot_target(true) < slot_target(false));
    }

    #[tokio::test]
    async fn restarting_private_peer_is_not_shown_until_previous_link_ends() {
        use tokio_util::compat::TokioAsyncReadCompatExt;
        for larger_host in [true, false] {
            let mut host = local::network(Identity::generate());
            let mut guest = local::network(Identity::generate());
            if (host.id.addr() > guest.id.addr()) != larger_host {
                std::mem::swap(&mut host, &mut guest);
            }
            let key = guest.id.addr();
            let (old, mut stuck) = mpsc::channel(24);
            host.peers.lock().unwrap().insert(key, Peer::new(String::new(), old, true));
            host.changes.send_replace(1);
            let mut state = guest.changes.subscribe();
            let mut inbox = host.inbox.subscribe();
            let (x, y) = tokio::io::duplex(8192);
            let (a, b) = tokio::join!(
                AsyncLink::handshake(x.compat(), &guest.id, true, guest.id.network()),
                AsyncLink::handshake(y.compat(), &host.id, false, host.id.network())
            );
            let mut jobs = tokio::task::JoinSet::new();
            jobs.spawn(guest.clone().attach(a.unwrap(), None, true));
            jobs.spawn(host.clone().attach(b.unwrap(), None, false));
            // The host can still have the old half-open link after the
            // joiner's service has restarted with the same identity.
            assert!(timeout(Duration::from_millis(80), state.changed()).await.is_err());
            assert_eq!((guest.count(), host.count()), (0, 1));
            assert!(jobs.try_join_next().is_none());
            assert!(!stuck.is_closed());
            host.peers.lock().unwrap().remove(&key);
            host.changes.send_replace(0);
            timeout(Duration::from_secs(2), async {
                state.changed().await.unwrap();
                assert_eq!(guest.count(), 1);
                let dest = data_encoding::HEXLOWER.encode(&host.id.addr());
                assert_eq!(social::deliver(&guest, &dest, "first", false), (1, 1));
                assert_eq!(inbox.recv().await.unwrap(), (key, true, "first".to_string()));
                assert!(stuck.recv().await.is_none());
            }).await.unwrap();
        }
    }

    #[tokio::test]
    async fn crossing_dials_keep_one_link_and_first_chat_lines() {
        for private in [false, true] {
            crossed_links(private).await;
        }
    }
    async fn crossed_links(private: bool) {
        use tokio_util::compat::TokioAsyncReadCompatExt;
        let make = || {
            let mut n = local::network(Identity::generate());
            Arc::get_mut(&mut n).unwrap().private = private;
            n
        };
        let a = make();
        let b = make();
        let mut jobs = tokio::task::JoinSet::new();
        let mut left = a.inbox.subscribe();
        let mut right = b.inbox.subscribe();
        // Two authenticated connections, deliberately scheduled in reverse
        // order at opposite endpoints. No real sockets or Tor requests.
        let mut pairs = Vec::new();
        for dial in [true, false] {
            let (x, y) = tokio::io::duplex(8192);
            let (p, q) = tokio::join!(
                AsyncLink::handshake(x.compat(), &a.id, dial, a.id.network()),
                AsyncLink::handshake(y.compat(), &b.id, !dial, b.id.network())
            );
            pairs.push((p.unwrap(), q.unwrap()));
        }
        let (x1, y1) = pairs.pop().unwrap();
        let (x2, y2) = pairs.pop().unwrap();
        jobs.spawn(a.clone().attach(x1, None, true));
        jobs.spawn(b.clone().attach(y2, None, false));
        tokio::task::yield_now().await;
        jobs.spawn(a.clone().attach(x2, None, true));
        jobs.spawn(b.clone().attach(y1, None, false));
        timeout(Duration::from_secs(3), async {
            while a.count() != 1 || b.count() != 1 {
                tokio::task::yield_now().await;
            }
            for (node, key, line) in [(&a, b.id.addr(), "from a"), (&b, a.id.addr(), "from b")] {
                node.peers.lock().unwrap()[&key]
                    .tx
                    .try_send((false, line.into()))
                    .unwrap();
            }
            assert_eq!(left.recv().await.unwrap().2, "from b");
            assert_eq!(right.recv().await.unwrap().2, "from a");
            assert_eq!((a.count(), b.count()), (1, 1));
            let measured = |node: &Network, key| {
                node.peers.lock().unwrap()[&key]
                    .quality
                    .cost(tokio::time::Instant::now(), 0, true)
                    .is_some_and(|ms| ms > 0)
            };
            if private {
                assert!(!measured(&a, b.id.addr()) && !measured(&b, a.id.addr()));
            } else {
                while !measured(&a, b.id.addr()) || !measured(&b, a.id.addr()) {
                    tokio::task::yield_now().await;
                }
            }
            assert!(left.try_recv().is_err() && right.try_recv().is_err());
        })
        .await
        .unwrap();
    }

    #[test]
    fn poor_global_link_wakes_discovery_for_one_spare_without_dropping_peers() {
        let mut n = local::network(Identity::generate());
        Arc::get_mut(&mut n).unwrap().private = false;
        let add = |i| {
            n.peers.lock().unwrap().insert(
                [i as u8; 16],
                Peer::new(format!("{i}.onion"), mpsc::channel(24).0, true),
            );
        };
        for i in 1..=TARGET {
            add(i);
        }
        n.changes.send_replace(TARGET);
        let mut changes = n.changes.subscribe();
        let now = tokio::time::Instant::now();
        let sample = |i, t, duration| {
            n.measure([i; 16], |link| {
                let token = link.probe(t, true).unwrap().unwrap();
                link.reply(token, t + Duration::from_millis(duration));
            })
        };
        sample(1, now, 3300);
        assert!(!n.seeking() && !changes.has_changed().unwrap());
        sample(1, now + quality::INTERVAL, 3200);
        assert!(changes.has_changed().unwrap() && *changes.borrow_and_update() < TARGET);
        assert!(n.seeking() && !n.redundant_dial(None, "new.onion"));
        assert!(n.redundant_dial(Some([1; 16]), "new.onion"));
        assert!(n.redundant_dial(None, "1.onion"));
        assert_eq!(n.count(), TARGET);
        sample(1, now + quality::INTERVAL * 2, 400);
        assert_eq!(*changes.borrow_and_update(), TARGET);
        assert!(!n.seeking());
        n.measure([2; 16], |link| link.weak = true);
        add(TARGET + 1);
        assert_eq!(n.count(), TARGET + 1);
        assert!(!n.seeking() && n.redundant_dial(None, "new.onion"));
    }

    #[test]
    fn completed_introductions_retire_only_unneeded_dials() {
        let n = local::network(Identity::generate());
        assert!(!n.redundant_dial(Some([1; 16]), "new.onion"));
        for i in 1..=TARGET {
            let (tx, _) = mpsc::channel(1);
            n.peers
                .lock()
                .unwrap()
                .insert([i as u8; 16], Peer::new(format!("{i}.onion"), tx, true));
            assert!(n.redundant_dial(Some([1; 16]), "other.onion"));
            assert!(n.redundant_dial(None, "1.onion"));
            assert_eq!(n.redundant_dial(None, "new.onion"), i == TARGET);
        }
        n.peers.lock().unwrap().remove(&[1; 16]);
        assert!(!n.redundant_dial(Some([1; 16]), "1.onion"));
    }

    #[test]
    fn full_global_node_offers_only_a_bounded_public_shortlist() {
        let mut node = local::network(Identity::generate());
        let n = Arc::get_mut(&mut node).unwrap();
        n.onion = format!("{}.onion", "z".repeat(56));
        for i in 0..MAX {
            let (tx, _) = mpsc::channel(1);
            let name = format!(
                "{}.onion",
                ((b'a' + i as u8) as char).to_string().repeat(56)
            );
            let mut peer = Peer::new(name, tx, true);
            peer.degree = i + 1;
            n.peers.lock().unwrap().insert([i as u8; 16], peer);
        }
        assert!(n.handoff([255; 16]).is_none());
        n.private = false;
        assert!(!n.seeking());
        let packet = n.handoff([255; 16]).unwrap();
        assert!(n.handoff([1; 16]).is_none());
        let mut joining = local::network(Identity::generate());
        let j = Arc::get_mut(&mut joining).unwrap();
        let (tx, mut rx) = mpsc::channel(20);
        j.hints = tx;
        assert!(j.follow_handoff(n.id.addr(), &packet).is_err());
        j.private = false;
        assert!(j.follow_handoff([255; 16], &packet).is_err());
        assert!(j
            .follow_handoff(n.id.addr(), &packet[..packet.len() - 1])
            .is_err());
        j.follow_handoff(n.id.addr(), &packet).unwrap();
        for i in 0..HANDOFF {
            assert_eq!(rx.try_recv().unwrap().0, Some([i as u8; 16]));
        }
        assert!(rx.try_recv().is_err());
        // Saturate the recipient's queue without draining a single entry.
        // Untrusted arrivals cannot allocate peers or grow retained work.
        for i in 1..=10_000u128 {
            let response = n.handoff(i.to_be_bytes()).unwrap();
            assert!(response.len() <= 320);
            j.follow_handoff(n.id.addr(), &response).unwrap();
        }
        assert_eq!(rx.len(), 20);
        for p in n.peers.lock().unwrap().values_mut() {
            p.degree = MAX;
        }
        assert!(n.handoff([255; 16]).is_none());
        assert_eq!(j.count(), 0);
        assert_eq!(n.count(), MAX);
    }

    #[test]
    fn volunteer_only_renews_a_vacant_current_epoch() {
        assert!(renew_slot(9, 10, 10, false));
        assert!(!renew_slot(9, 10, 10, true));
        assert!(!renew_slot(9, 9, 9, false));
        assert!(!renew_slot(9, 8, 8, false));
        assert!(!renew_slot(9, 10, 11, false));
    }

    #[test]
    fn first_failed_lookup_wins_and_only_one_switch_is_allowed() {
        for first in [false, true] {
            let mut role = Volunteer {
                task: None,
                slot: None,
                switched: false,
                first_contact: None,
            };
            assert!(role.select_slot(first, false));
            assert!(!role.select_slot(!first, false));
            assert_eq!(role.slot, Some(first));
            assert!(role.select_slot(!first, true));
            assert!(!role.select_slot(first, true));
            assert_eq!(role.slot, Some(!first));
        }
    }

    #[test]
    fn isolated_volunteer_survives_the_first_sibling_timeout() {
        for jitter in 0..100 {
            let delay = volunteer_fallback(jitter);
            assert!(delay >= SLOT_WAIT + Duration::from_secs(10));
            assert!(delay < WAIT);
        }
    }

    #[test]
    fn sparse_mesh_retries_are_bounded() {
        assert!(lookup_budget(false, 0, 0) < SLOT_WAIT);
        assert_eq!(lookup_budget(true, 0, 0), SLOT_WAIT);
        assert_eq!(lookup_budget(false, 1, 0), SLOT_WAIT);
        assert_eq!(lookup_budget(false, 0, 1), SLOT_WAIT);
        for jitter in [0, 1, 15, u32::MAX] {
            assert!((1..=3).contains(&retry_delay(0, 0, jitter).as_secs()));
            assert!(retry_delay(0, 2, jitter) > retry_delay(0, 1, jitter));
            assert!(retry_delay(0, 4, jitter) > retry_delay(0, 3, jitter));
            assert!((18..=33).contains(&retry_delay(0, 255, jitter).as_secs()));
            assert!(retry_delay(1, 0, jitter) < retry_delay(1, 12, jitter));
            assert!(retry_delay(1, 12, jitter) < retry_delay(2, 0, jitter));
            assert!(retry_delay(MAX, 0, jitter).as_secs() >= 210);
        }
    }
}
#[tokio::main(worker_threads = 3)]
async fn main() -> Result<()> {
    let active = Active::new();
    let lab = std::env::var_os("MT_LAB").is_some();
    if std::env::var_os("MT_LIVE_SESSION").is_none()
        || std::env::var_os("MT_OFFLINE").is_some() && lab
        || std::fs::read_to_string("/proc/cmdline")
            .unwrap_or_default()
            .split_ascii_whitespace()
            .any(|flag| flag == "meshtor.offline")
    {
        return serve(&active, None).await;
    }
    let dir = std::path::Path::new(if lab { "." } else { "/run/meshtor/private" });
    tokio::select! {
        result = serve(&active, Some(dir)) => result,
        contacts = uplink_returned(&active, lab) => {
            if let Some(n) = active.get() {
                let _ = remember(&dir.join("global-return"), n.id.addr(), &contacts);
            }
            Ok(()) // Restart=always, no external probe.
        }
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn file_encoding_is_scoped_to_private_direct_messages() {
        let line = format!("{{\"t\":\"data\",\"body\":\"{}\"}}", "AAAA".repeat(42));
        for (private, direct) in [(false, true), (true, false), (true, true)] {
            let frame = data_frame([7;16], [9;16], private, direct, &line).unwrap();
            let message = &frame[if direct { 43 } else { 41 }..];
            if private && direct {
                assert_eq!(social::unpack_private(message).unwrap(), line);
            } else {
                assert_eq!(message, line.as_bytes());
            }
        }
    }

    #[test]
    fn queued_frames_preserve_order_direct_flags_and_control_opportunities() {
        let (tx, mut rx) = mpsc::channel(8);
        let (src, dst) = ([7; 16], [9; 16]);
        assert!(queued_data(&mut rx, src, dst, false, 0).next().is_none());
        for (i, line) in ["one", "two", "three", "four"].iter().enumerate() {
            tx.try_send((i == 1, line.to_string())).unwrap();
        }
        let frames: Vec<_> = queued_data(&mut rx, src, dst, false, 42).collect();
        assert_eq!(frames.len(), 3);
        assert_eq!(&frames[0][41..], b"one");
        assert_eq!(&frames[1][41..], b"\x00Dtwo");
        assert_eq!(&frames[2][41..], b"three");
        assert_eq!(queued_data(&mut rx, src, dst, false, 48 * 1024).count(), 0);
        assert_eq!(rx.try_recv().unwrap().1, "four");
        tx.try_send((true, "\0G[\"global1\",\"piece\",bad]".into()))
            .unwrap();
        tx.try_send((false, "valid".into())).unwrap();
        assert_eq!(
            &queued_data(&mut rx, src, dst, false, 1).next().unwrap()[41..],
            b"valid"
        );
    }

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
