//! Public API: create a network, or join one.

use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use anyhow::{Context, Result};
use arti_client::{TorClient, TorClientConfig};
use futures::StreamExt;
use safelog::DisplayRedacted;
use tokio::sync::mpsc;
use zeroize::Zeroizing;

use crate::capability::{self, Capabilities, Tier};
use crate::identity::Identity;
use crate::node::{Delivery, MeshNode, PeerSink};
use crate::packet::FrameType;
use crate::rotate::{self, Rotation};
use crate::tor_transport::AsyncLink;
use crate::Addr;

use crate::multipath::{Leg, MultiPath};

/// Both the measurement probes and a TUN interface read the node's local-delivery channel,
/// and only one of them can have it.
const TUN_TOOK_INBOX: &str = "this node's packets are being routed to a TUN interface, \nwhich reads the same channel as ping and throughput";

/// Every circuit currently open to each peer.
pub type PathTable = Arc<Mutex<std::collections::HashMap<Addr, Arc<MultiPath>>>>;

/// Inbound rendezvous requests for one onion service.
///
/// Boxed because a rotating epoch can be launched by either of two arti calls, and their
/// `impl Stream` return types are distinct opaque types that no `match` can unify.
type RendRequests =
    std::pin::Pin<Box<dyn futures::Stream<Item = tor_hsservice::RendRequest> + Send>>;

/// Wire one circuit into the routing core as a leg of that peer's multipath.
///
/// The first leg to a peer registers the `MultiPath` with the router; later legs join the
/// existing one, so the router keeps seeing a single sink per peer while the traffic is
/// spread across however many circuits are open.
#[allow(clippy::too_many_arguments)]
fn attach_leg<S>(
    node: Arc<MeshNode>,
    link: AsyncLink<S>,
    events: mpsc::UnboundedSender<MeshEvent>,
    peers: Arc<Mutex<Vec<Addr>>>,
    frames: Arc<AtomicU64>,
    bytes: Arc<AtomicU64>,
    paths: PathTable,
) -> Addr
where
    S: futures::io::AsyncRead + futures::io::AsyncWrite + Unpin + Send + 'static,
{
    let addr = link.peer_addr();
    let (mut reader, mut writer) = link.split();
    let (tx, mut rx) = mpsc::unbounded_channel::<(FrameType, Vec<u8>)>();
    let outstanding = Arc::new(std::sync::atomic::AtomicUsize::new(0));
    let leg = Arc::new(Leg::new(tx, Arc::clone(&outstanding)));

    // The writer owns no strong reference to its own sender. Removing the
    // last leg can therefore terminate it and the periodic health check.
    let drain = Arc::downgrade(&leg);
    tokio::spawn(async move {
        let mut scheduled = crate::multipath::Schedule::default();
        loop {
            if scheduled.queue.is_empty() {
                let Some(frame) = rx.recv().await else { break };
                scheduled.queue.push_back(frame);
            }
            while scheduled.queue.len() < 32 {
                let Ok(frame) = rx.try_recv() else { break };
                scheduled.queue.push_back(frame);
            }
            let start = Instant::now();
            let (mut count, mut size) = (0, 0);
            let mut batch = Vec::new();
            while let Some((kind, data)) = scheduled.pop() {
                count += 1;
                size += data.len();
                batch.push((kind, data));
                if size >= 8 * 1024 { break; }
            }
            if writer.send_many(batch).await.is_err() { return; }
            if let Some(leg) = drain.upgrade() {
                leg.drained(count, size, start.elapsed());
            }
        }
    });

    let (path, first_leg) = {
        let mut table = paths.lock().unwrap();
        let entry = table
            .entry(addr)
            .or_insert_with(|| Arc::new(MultiPath::new()));
        let path = Arc::clone(entry);
        let n = path.add_leg(Arc::clone(&leg));
        (path, n == 1)
    };

    if first_leg {
        node.attach_sink(addr, Arc::clone(&path) as Arc<dyn PeerSink>);
        peers.lock().unwrap().push(addr);
        let _ = events.send(MeshEvent::PeerJoined { addr });
        node.announce();
    } else {
        let _ = events.send(MeshEvent::LegAdded {
            addr,
            legs: path.leg_count(),
        });
    }

    // A nonce and its echo belong to this authenticated circuit alone.
    // No onion lookup, wall-clock timestamp or application data is involved.
    let probe = Arc::downgrade(&leg);
    tokio::spawn(async move {
        loop {
            {
                let Some(leg) = probe.upgrade() else { break };
                leg.probe();
            }
            tokio::time::sleep(Duration::from_secs(15)).await;
        }
    });

    tokio::spawn(async move {
        let (mut f, mut b) = (0u64, 0u64);
        while let Ok((t, payload)) = reader.recv().await {
            f += 1;
            b += payload.len() as u64;
            frames.fetch_add(1, Ordering::Relaxed);
            bytes.fetch_add(payload.len() as u64, Ordering::Relaxed);
            if t == FrameType::Keepalive {
                if leg.control(&payload) {
                    node.note_link_cost(addr, path.cost());
                }
                continue;
            }
            // Propagate pressure on an overloaded onward circuit back through
            // Tor's stream flow control. Only the public routing header is needed.
            if t == FrameType::Routed {
                if let Some(h) = crate::endpoint::Header::parse(&payload) {
                    if h.dst != node.addr() && h.kind == crate::endpoint::PACKET {
                        while node.stream_backlogged(h.dst) {
                            tokio::time::sleep(Duration::from_millis(5)).await;
                        }
                    }
                }
            }
            if let Some((from, bytes)) = node.route_inbound(addr, t, payload) {
                let _ = events.send(MeshEvent::Data { from, bytes });
            }
        }
        // The peer is only gone once its last circuit closes.
        // Remove the final leg and its route together. A simultaneous reconnect
        // must not be removed by an old reader that is finishing late.
        let mut table = paths.lock().unwrap();
        if table.get(&addr).is_some_and(|p| Arc::ptr_eq(p, &path) && p.remove_leg(&leg) == 0) {
            table.remove(&addr);
            node.detach(&addr);
            peers.lock().unwrap().retain(|p| p != &addr);
            drop(table);
            node.announce();
            let _ = events.send(MeshEvent::PeerLeft {
                addr,
                frames: f,
                bytes: b,
            });
        }
    });
    addr
}

#[derive(Debug, Clone)]
pub struct JoinOptions {
    /// `None` derives one from the network id with `per_network_nickname`, so this node's onion
    /// address is stable within a network and unrelated across networks. `Some` pins it, which
    /// is worth doing only when the same address is wanted on purpose.
    pub nickname: Option<String>,
    /// Circuits raced when dialing a peer. 1 disables racing.
    pub circuit_race: usize,
    /// Circuits striped per peer. 1 disables multipath.
    pub paths_per_peer: usize,
    /// Relay the onion directory. See `MeshNode::set_gossip`.
    pub peer_gossip: bool,
}

impl Default for JoinOptions {
    fn default() -> Self {
        JoinOptions {
            nickname: None,
            circuit_race: CIRCUIT_RACE,
            paths_per_peer: 1,
            peer_gossip: true,
        }
    }
}

/// Circuits opened in parallel when dialing a peer; the first to complete wins.
///
/// Defaults to 1, i.e. OFF. A controlled A/B on the live network (two spokes joining the same
/// hub six seconds apart, 20 pings each) showed no benefit from racing three circuits: p50 was
/// 497/474 ms with racing off and 600/449 ms with it on, and setup was no faster either.
/// Racing costs a multiple of the setup load on volunteer relays, so it stays off until
/// someone demonstrates it actually helps. `--race N` remains for experimenting.
pub const CIRCUIT_RACE: usize = 1;

/// How long to wait for Tor before giving up and saying so.
pub const DEFAULT_TRANSPORT_DEADLINE: Duration = Duration::from_secs(120);

#[derive(Clone)]
pub struct ServeOptions {
    /// Omit to generate a readable one.
    pub password: Option<String>,
    /// Onion service nickname; also the on-disk key directory name.
    pub nickname: String,
    /// Hard deadline for bringing up the transport.
    pub transport_deadline: Duration,
    /// Refuse to start if the environment cannot reach this protection level.
    pub minimum_tier: Tier,
    /// Circuits striped per peer. 1 disables multipath.
    pub paths_per_peer: usize,
    /// Opt in to a rotating address. `None` -- the default -- keeps the permanent onion address
    /// that arti generates and stores, so every existing network is untouched.
    ///
    /// The password is resolved from `Rotation::password` first and `ServeOptions::password`
    /// second, so a credential handed over whole cannot be half-overridden.
    pub rotation: Option<Rotation>,
    /// Relay the onion directory to members, and accept one from them. On by default, so every
    /// existing network is unchanged. A star-shaped service turns it off: see
    /// `MeshNode::set_gossip`.
    pub peer_gossip: bool,
}

impl std::fmt::Debug for ServeOptions {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("ServeOptions")
            .field("password", &self.password.as_ref().map(|_| "[redacted]"))
            .field("rotation", &self.rotation)
            .field("peer_gossip", &self.peer_gossip)
            .finish_non_exhaustive()
    }
}

impl Default for ServeOptions {
    fn default() -> Self {
        ServeOptions {
            password: None,
            nickname: "meshtor".into(),
            transport_deadline: DEFAULT_TRANSPORT_DEADLINE,
            // Below Proxy there is no anonymising transport at all.
            minimum_tier: Tier::Proxy,
            paths_per_peer: 1,
            rotation: None,
            peer_gossip: true,
        }
    }
}

/// Something worth telling the application about.
#[derive(Debug, Clone)]
pub enum MeshEvent {
    PeerJoined {
        addr: Addr,
    },
    PeerLeft {
        addr: Addr,
        frames: u64,
        bytes: u64,
    },
    /// Handshake failed, usually a wrong password. Carries no detail: distinguishing causes
    /// would be an oracle.
    PeerRejected,
    /// Metadata for a packet authenticated and delivered locally. Never contains payloads.
    Data {
        from: Addr,
        bytes: usize,
    },
    TransportDegraded {
        reason: String,
    },
    /// A path that previously went through a relay is now a single direct circuit.
    DirectLinkUp {
        addr: Addr,
    },
    /// An extra circuit was striped in for an existing peer.
    LegAdded {
        addr: Addr,
        legs: usize,
    },
}

/// Which half of a dial failed.
///
/// Attached as typed `anyhow` context rather than folded into the message, so a caller can ask
/// which stage broke without parsing text. The distinction is the whole diagnosis: a rendezvous
/// failure means the descriptor was not found or the service did not answer, a handshake failure
/// means it answered and the link key did not match.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum DialStage {
    Rendezvous,
    Handshake,
}

impl std::fmt::Display for DialStage {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            DialStage::Rendezvous => write!(f, "rendezvous failed (never reached the service)"),
            DialStage::Handshake => {
                write!(f, "handshake failed (service answered, link key rejected)")
            }
        }
    }
}

fn stage_of(e: &anyhow::Error) -> &'static str {
    match e.downcast_ref::<DialStage>() {
        Some(DialStage::Rendezvous) => "rendezvous",
        Some(DialStage::Handshake) => "handshake",
        None => "unknown",
    }
}

/// Open `k` rendezvous circuits to the same onion at once and keep the first that completes.
///
/// Tor circuit quality varies enormously — measured RTT to the same peer over different
/// circuits ranged from 531 ms to over 4 s. Racing several and taking the winner samples that
/// distribution instead of accepting whatever the first attempt happened to draw, and it also
/// removes the slowest setups from the join path.
///
/// Costs `k` circuits during setup and one afterwards: the losers are dropped.
async fn dial_racing(
    client: &Arc<TorClient<tor_rtcompat::PreferredRuntime>>,
    onion: &str,
    id: &Identity,
    k: usize,
) -> Result<(AsyncLink<arti_client::DataStream>, f64, usize)> {
    let (tx, mut rx) = mpsc::unbounded_channel();
    let mut handles = Vec::with_capacity(k);

    for circuit in 0..k.max(1) {
        let client = Arc::clone(client);
        let onion = onion.to_string();
        let id = id.clone();
        let tx = tx.clone();
        handles.push(tokio::spawn(async move {
            let t = Instant::now();
            let stream = match client
                .connect((onion.as_str(), crate::tor_transport::MESH_PORT))
                .await
            {
                Ok(s) => s,
                Err(e) => {
                    // Keep the arti error itself as the source; `{e}` alone drops everything
                    // under it, which is where the reason actually lives.
                    let e = anyhow::Error::new(e).context(DialStage::Rendezvous);
                    if crate::diag::enabled() {
                        crate::diag!(
                            "  circuit {circuit}: stage=rendezvous after {:.0} ms",
                            t.elapsed().as_secs_f64() * 1000.0
                        );
                    }
                    let _ = tx.send(Err(e));
                    return;
                }
            };
            match AsyncLink::handshake(stream, &id, true, id.network()).await {
                Ok(l) => {
                    crate::diag!(
                        "  circuit {circuit}: stage=handshake OK after {:.0} ms",
                        t.elapsed().as_secs_f64() * 1000.0
                    );
                    let _ = tx.send(Ok((l, t.elapsed().as_secs_f64() * 1000.0)));
                }
                Err(e) => {
                    let e = e.context(DialStage::Handshake);
                    if crate::diag::enabled() {
                        crate::diag!(
                            "  circuit {circuit}: stage=handshake after {:.0} ms",
                            t.elapsed().as_secs_f64() * 1000.0
                        );
                    }
                    let _ = tx.send(Err(e));
                }
            }
        }));
    }
    drop(tx);

    let mut last_err = None;
    let mut attempts = 0usize;
    while let Some(msg) = rx.recv().await {
        attempts += 1;
        match msg {
            Ok((link, ms)) => {
                // Abandon the stragglers; their circuits close when dropped.
                for h in &handles {
                    h.abort();
                }
                return Ok((link, ms, attempts));
            }
            Err(e) => last_err = Some(e),
        }
    }
    Err(last_err.unwrap_or_else(|| anyhow::anyhow!("no circuit completed")))
}

/// Open `k` circuits to the same onion and keep every one that succeeds.
///
/// Unlike `dial_racing`, which keeps the winner and discards the rest, all of these become
/// legs of one striped link.
async fn dial_legs(
    client: &Arc<TorClient<tor_rtcompat::PreferredRuntime>>,
    onion: &str,
    id: &Identity,
    k: usize,
) -> Vec<AsyncLink<arti_client::DataStream>> {
    let mut tasks = Vec::with_capacity(k);
    for leg in 0..k.max(1) {
        let client = Arc::clone(client);
        let onion = onion.to_string();
        let id = id.clone();
        tasks.push(tokio::spawn(async move {
            let stream = client
                .connect((onion.as_str(), crate::tor_transport::MESH_PORT))
                .await
                .map_err(|e| anyhow::Error::new(e).context(DialStage::Rendezvous))?;
            AsyncLink::handshake(stream, &id, true, id.network())
                .await
                .map_err(|e| e.context(DialStage::Handshake))
                .map(|l| (leg, l))
        }));
    }
    let mut out = Vec::new();
    for t in tasks {
        match t.await {
            Ok(Ok((leg, link))) => {
                crate::diag!("  leg {leg}: OK");
                out.push(link);
            }
            Ok(Err(e)) => {
                if crate::diag::enabled() {
                    crate::diag!("  leg: stage={}", stage_of(&e));
                }
            }
            Err(_) => crate::diag!("  leg: dial task did not finish"),
        }
    }
    out
}

/// Launch an onion service and return it with its address.
///
/// Every node runs one, not just the node that created the network. That is what lets two
/// peers dial each other directly instead of relaying through a third forever.
async fn launch_onion(
    client: &Arc<TorClient<tor_rtcompat::PreferredRuntime>>,
    nickname: &str,
) -> Result<(
    Arc<tor_hsservice::RunningOnionService>,
    String,
    impl futures::Stream<Item = tor_hsservice::RendRequest>,
)> {
    let cfg = tor_hsservice::config::OnionServiceConfigBuilder::default()
        .nickname(nickname.parse().context("invalid nickname")?)
        .build()
        .context("onion service config")?;
    let (service, requests) = client
        .launch_onion_service(cfg)
        .context("launch onion service")?
        .context("onion service disabled in configuration")?;
    let onion = loop {
        if let Some(a) = service.onion_address() {
            break a;
        }
        tokio::time::sleep(Duration::from_millis(250)).await;
    };
    let addr = onion.display_unredacted().to_string();
    Ok((service, addr, requests))
}

/// Launch the onion service for one epoch of a rotating network.
///
/// The address is derived rather than read back, because `HsIdKeypair` is move-only and is
/// consumed by the launch, so the public half is expanded separately.
///
/// It is read back anyway, and checked against the derivation. Deriving an address means the
/// code can compute one Tor is not serving: if the injected key does not take effect, the host
/// prints a confident address for a network nobody can reach and nothing notices. Skipping the
/// poll also meant not waiting for the service to come up, so a joiner could be handed an
/// address before there was anything behind it.
async fn launch_onion_epoch(
    client: &Arc<TorClient<tor_rtcompat::PreferredRuntime>>,
    base_nickname: &str,
    seed: &rotate::Seed,
    epoch: u64,
) -> Result<(
    Arc<tor_hsservice::RunningOnionService>,
    String,
    RendRequests,
)> {
    // Arti keys both the stored identity and the on-disk instance state by nickname, so the
    // epochs a host publishes at once must not share one. It stays stable across restarts:
    // descriptor publication is part of that per-nickname on-disk state, and a host that
    // renames itself every start begins publishing from scratch every start.
    let nickname = rotate::slot_for(base_nickname, seed, epoch);
    let cfg = tor_hsservice::config::OnionServiceConfigBuilder::default()
        .nickname(nickname.parse().context("invalid nickname")?)
        .build()
        .context("onion service config")?;
    // `launch_onion_service_with_hsid` files the key with `overwrite: false`, so the second
    // start of an epoch is refused -- the host's own key from the first start is already there.
    // Launching on the filed key is then the correct move, not a workaround: the filed key is
    // this key, both being BLAKE3(seed, epoch), and if it somehow were not, the
    // published-vs-derived check below refuses to serve rather than serving an address no
    // member computes.
    //
    // Two arms, two opaque return types, so the stream is boxed to name one type.
    let (service, requests): (_, RendRequests) = match client
        .launch_onion_service_with_hsid(cfg.clone(), rotate::epoch_keypair(seed, epoch))
    {
        Ok(launched) => {
            let (service, requests) =
                launched.context("onion service disabled in configuration")?;
            (service, Box::pin(requests))
        }
        Err(refused) => {
            let (service, requests) = client
                .launch_onion_service(cfg)
                .with_context(|| {
                    format!(
                        "launch rotating onion service on the already-filed key, after: {refused}"
                    )
                })?
                .context("onion service disabled in configuration")?;
            (service, Box::pin(requests))
        }
    };
    let derived = rotate::epoch_address(seed, epoch);
    let deadline = std::time::Instant::now() + Duration::from_secs(60);
    let published = loop {
        if let Some(a) = service.onion_address() {
            break a.display_unredacted().to_string();
        }
        if std::time::Instant::now() >= deadline {
            anyhow::bail!("rotating onion service for epoch {epoch} never reported an address");
        }
        tokio::time::sleep(Duration::from_millis(250)).await;
    };
    if published != derived {
        anyhow::bail!(
            "Tor published an unexpected rotating address. Refusing to serve this network."
        );
    }
    Ok((service, derived, requests))
}

/// Tor client configuration for a host whose identity keys are derived rather than stored.
///
/// It pins the on-disk keystore. The stated reason is that the keystore holds more than the
/// identity key: arti also files the per-time-period descriptor signing keys there, so an
/// in-memory one would leave the service holding the right identity with no descriptor
/// reaching the HSDirs, looking healthy while being unreachable.
///
/// Treat that as a plausible rationale, not a measured result. The A/B that appeared to
/// establish it was confounded by the keystore SLOT sharing bug fixed in `2015fc7`, and the
/// ephemeral case has never been retested since. See WHAT WE GOT WRONG in the README. Nothing
/// argues against the on-disk store; the evidence for it is what does not hold.
///
/// Kept as a separate seam from `TorClientConfig::default()` because the two paths have
/// genuinely different key requirements, and the rotating one has already needed to diverge
/// once. Anything set here must never leak into the fixed-address default, whose identity is
/// *only* the stored key.
/// Give this process its own arti state and cache directories, keyed by `nickname`.
///
/// Arti locks its whole state directory per PROCESS, not per service. Two meshtor processes
/// sharing one directory means the second is told "Another process has the lock on our state
/// files. We'll proceed in read-only mode", after which it cannot persist guards and every
/// circuit it builds dies at the first hop with CREATE2 answered by DESTROY. The symptom is a
/// node that starts, prints an address, and can reach nothing at all.
///
/// That made two rooms, or a room and a search, impossible on one machine. Keyed by nickname
/// rather than randomly, so a restart reuses its own directory and keeps its guards.
fn isolate_storage(b: &mut arti_client::config::TorClientConfigBuilder, nickname: &str) {
    let tag: String = nickname
        .chars()
        .filter(|c| c.is_ascii_alphanumeric() || *c == '-')
        .take(32)
        .collect();
    if tag.is_empty() {
        return;
    }
    use arti_client::config::CfgPath;
    b.storage()
        .state_dir(CfgPath::new(format!("${{ARTI_LOCAL_DATA}}/{tag}")))
        .cache_dir(CfgPath::new(format!("${{ARTI_CACHE}}/{tag}")));
}

fn rotating_client_config() -> Result<TorClientConfig> {
    let mut b = TorClientConfig::builder();
    // Named explicitly rather than left to the default, so this path cannot drift when arti's
    // default does. See the doc comment for why the surviving-the-process argument is a
    // rationale rather than a finding.
    b.storage()
        .keystore()
        .primary()
        .kind(tor_config::ExplicitOrAuto::Explicit(
            tor_keymgr::config::ArtiKeystoreKind::Native,
        ));
    b.build().context("rotating tor client configuration")
}

/// Accept inbound rendezvous connections and wire each into the routing core.
#[allow(clippy::too_many_arguments)]
fn spawn_accept_loop<R>(
    node: Arc<MeshNode>,
    requests: R,
    id: Identity,
    events: mpsc::UnboundedSender<MeshEvent>,
    peers: Arc<Mutex<Vec<Addr>>>,
    frames: Arc<AtomicU64>,
    bytes: Arc<AtomicU64>,
    paths: PathTable,
) where
    R: futures::Stream<Item = tor_hsservice::RendRequest> + Send + 'static,
{
    tokio::spawn(async move {
        let mut streams = Box::pin(tor_hsservice::handle_rend_requests(requests));
        while let Some(req) = streams.next().await {
            let (node, id, events, peers, frames, bytes, paths) = (
                Arc::clone(&node),
                id.clone(),
                events.clone(),
                Arc::clone(&peers),
                Arc::clone(&frames),
                Arc::clone(&bytes),
                Arc::clone(&paths),
            );
            tokio::spawn(async move {
                let ds = match req
                    .accept(tor_cell::relaycell::msg::Connected::new_empty())
                    .await
                {
                    Ok(s) => s,
                    Err(_) => {
                        crate::diag!("accept: rendezvous request refused");
                        let _ = events.send(MeshEvent::PeerRejected);
                        return;
                    }
                };
                crate::diag!("accept: inbound rendezvous, starting handshake");
                let link = match AsyncLink::handshake(ds, &id, false, id.network()).await {
                    Ok(l) => l,
                    Err(_) => {
                        crate::diag!("accept: inbound handshake rejected");
                        let _ = events.send(MeshEvent::PeerRejected);
                        return;
                    }
                };
                crate::diag!("accept: inbound handshake OK");
                attach_leg(node, link, events, peers, frames, bytes, paths);
            });
        }
    });
}

/// Gossip routes and the onion directory, and upgrade relayed paths to direct links.
///
/// A relayed path costs one rendezvous circuit per mesh hop, so an A -> B -> C route is two
/// circuits in series. Dialing C directly collapses that to one, which is the single largest
/// latency win available to this design.
#[allow(clippy::too_many_arguments)]
fn spawn_maintenance(
    node: Arc<MeshNode>,
    client: Arc<TorClient<tor_rtcompat::PreferredRuntime>>,
    id: Identity,
    events: mpsc::UnboundedSender<MeshEvent>,
    peers: Arc<Mutex<Vec<Addr>>>,
    frames: Arc<AtomicU64>,
    bytes: Arc<AtomicU64>,
    race: usize,
    legs: usize,
    paths: PathTable,
) {
    {
        let node = Arc::clone(&node);
        tokio::spawn(async move {
            loop {
                tokio::time::sleep(Duration::from_secs(5)).await;
                node.announce();
                node.broadcast_directory();
            }
        });
    }

    tokio::spawn(async move {
        loop {
            tokio::time::sleep(Duration::from_secs(5)).await;
            for (addr, onion) in node.direct_link_candidates() {
                let opened = if legs > 1 {
                    dial_legs(&client, &onion, &id, legs).await
                } else {
                    match dial_racing(&client, &onion, &id, race).await {
                        Ok((l, _, _)) => vec![l],
                        Err(_) => Vec::new(),
                    }
                };
                // Self-certifying: keep a circuit only if the key on the far end is the node we
                // meant to reach, otherwise we would file a stranger under someone else's
                // address.
                let opened: Vec<_> = opened
                    .into_iter()
                    .filter(|l| l.peer_addr() == addr)
                    .collect();
                if opened.is_empty() {
                    continue;
                }
                let _ = events.send(MeshEvent::DirectLinkUp { addr });
                for link in opened {
                    attach_leg(
                        Arc::clone(&node),
                        link,
                        events.clone(),
                        Arc::clone(&peers),
                        Arc::clone(&frames),
                        Arc::clone(&bytes),
                        Arc::clone(&paths),
                    );
                }
                node.announce();
                node.broadcast_directory();
            }
        }
    });
}

/// Onion services a host is currently publishing, by epoch. A fixed-address network holds
/// exactly one, filed under epoch 0, which nothing ever looks up.
type Services = Arc<Mutex<Vec<(u64, Arc<tor_hsservice::RunningOnionService>)>>>;

/// Keep a rotating host inside its own window for as long as the process lives.
///
/// Without this a rotating network works for between one and two periods and then stops
/// answering at the address every member is independently computing -- with no error anywhere,
/// because from the host's side nothing failed.
#[allow(clippy::too_many_arguments)]
fn spawn_rotation(
    node: Arc<MeshNode>,
    client: Arc<TorClient<tor_rtcompat::PreferredRuntime>>,
    seed: rotate::Seed,
    base_nickname: String,
    identity: Identity,
    events: mpsc::UnboundedSender<MeshEvent>,
    peers: Arc<Mutex<Vec<Addr>>>,
    frames: Arc<AtomicU64>,
    bytes: Arc<AtomicU64>,
    paths: PathTable,
    services: Services,
) {
    tokio::spawn(async move {
        loop {
            // Wake on the boundary rather than on a fixed tick, so a host launched at any moment
            // publishes the next epoch as soon as it exists rather than up to a tick late.
            let wait = rotate::next_rotation_in(&seed, rotate::unix_now()).max(1);
            tokio::time::sleep(Duration::from_secs(wait)).await;

            let want = rotate::host_epochs(&seed, rotate::unix_now());
            for epoch in &want {
                if services.lock().unwrap().iter().any(|(e, _)| e == epoch) {
                    continue;
                }
                match launch_onion_epoch(&client, &base_nickname, &seed, *epoch).await {
                    Ok((service, _addr, requests)) => {
                        services.lock().unwrap().push((*epoch, service));
                        spawn_accept_loop(
                            Arc::clone(&node),
                            requests,
                            identity.clone(),
                            events.clone(),
                            Arc::clone(&peers),
                            Arc::clone(&frames),
                            Arc::clone(&bytes),
                            Arc::clone(&paths),
                        );
                    }
                    // Losing an epoch is survivable -- the window still holds two others -- but it
                    // is exactly the sort of quiet degradation this event exists for.
                    Err(e) => {
                        let _ = events.send(MeshEvent::TransportDegraded {
                            reason: format!("could not publish the next address: {e:#}"),
                        });
                    }
                }
            }
            // Peers dial each other at the address gossiped in the directory, so this has to
            // follow the epoch or every direct-link upgrade starts aiming at a dead address.
            node.set_own_onion(rotate::epoch_address(
                &seed,
                rotate::epoch_at(&seed, rotate::unix_now()),
            ));
            node.broadcast_directory();
            // An address stops answering one period after it stopped being the current one.
            services.lock().unwrap().retain(|(e, _)| want.contains(e));
        }
    });
}

/// A password supplied with a rotating credential takes precedence over a loose one.
fn resolve_password(opts: &mut ServeOptions) -> Zeroizing<String> {
    let carried = opts.rotation.as_mut().and_then(|r| r.password.take());
    let loose = opts.password.take().map(Zeroizing::new);
    carried
        .map(Zeroizing::new)
        .or(loose)
        .unwrap_or_else(|| Zeroizing::new(crate::generate_password()))
}

/// Run the memory-hard step once per local network, off the async executor. The resulting
/// identity shares its key across incoming peers, dial attempts, paths and address rotations.
async fn network_identity(network_id: &str, password: &str) -> Result<Identity> {
    let network_id = Zeroizing::new(network_id.to_owned());
    let password = Zeroizing::new(password.to_owned());
    tokio::task::spawn_blocking(move || -> Result<Identity> {
        let key = if rotate::looks_like_token(&network_id) {
            let seed = Zeroizing::new(rotate::decode_token(&network_id)?);
            rotate::rotating_psk(&seed, &password)?
        } else {
            crate::crypto::network_psk(&network_id, &password)?
        };
        Ok(Identity::generate().in_network(&key))
    })
    .await
    .context("network key derivation task failed")?
}

/// A live mesh network — either one you created or one you joined.
pub struct Mesh {
    network_id: String,
    password: Zeroizing<String>,
    identity: Identity,
    caps: Capabilities,
    events: Mutex<Option<mpsc::UnboundedReceiver<MeshEvent>>>,
    peers: Arc<Mutex<Vec<Addr>>>,
    frames: Arc<AtomicU64>,
    bytes: Arc<AtomicU64>,
    node: Arc<MeshNode>,
    inbox: Mutex<Option<std::sync::mpsc::Receiver<Vec<u8>>>>,
    rotation: Option<Rotation>,
    _services: Services,
}

impl Mesh {
    /// The onion address, which both names and locates the network.
    pub fn network_id(&self) -> &str {
        &self.network_id
    }

    /// Admission password. Share alongside the network id over a trusted channel.
    pub fn password(&self) -> &str {
        &self.password
    }

    /// Permanent, and identical on every link this node forms.
    pub fn node_addr(&self) -> Addr {
        self.identity.addr()
    }

    pub fn node_addr_string(&self) -> String {
        self.identity.addr_string()
    }

    /// Capabilities measured at startup.
    pub fn capabilities(&self) -> &Capabilities {
        &self.caps
    }

    pub fn peers(&self) -> Vec<Addr> {
        self.peers.lock().unwrap().clone()
    }

    /// Encrypted transit packets forwarded, excluding handshakes and local traffic.
    pub fn relayed_packets(&self) -> u64 {
        self.node.forwarded.load(Ordering::Relaxed)
    }

    pub fn stats(&self) -> (u64, u64) {
        (
            self.frames.load(Ordering::Relaxed),
            self.bytes.load(Ordering::Relaxed),
        )
    }

    /// Take the event stream. Returns `None` if it has already been taken.
    pub fn events(&self) -> Option<mpsc::UnboundedReceiver<MeshEvent>> {
        self.events.lock().unwrap().take()
    }

    /// The address peers dial right now. For a fixed network that is the network id; for a
    /// rotating one it is this epoch's derived address, and it expires.
    pub fn current_address(&self) -> String {
        match &self.rotation {
            Some(r) => rotate::epoch_address(&r.seed, r.epoch_now()),
            None => self.network_id.clone(),
        }
    }

    /// How long the current address stays current. `None` for a fixed network, which is the
    /// whole problem rotation exists to solve.
    pub fn next_rotation_in(&self) -> Option<Duration> {
        self.rotation
            .as_ref()
            .map(|r| Duration::from_secs(r.next_rotation_in()))
    }

    /// Create a network and start accepting peers.
    pub async fn serve(mut opts: ServeOptions) -> Result<Mesh> {
        let password = resolve_password(&mut opts);
        let rotation = opts.rotation.take();
        if rotation.is_none() && password.trim().is_empty() {
            return Err(crate::crypto::CryptoError::EmptyPassword.into());
        }

        let cfg = match &rotation {
            Some(_) => rotating_client_config()?,
            None => {
                let mut b = TorClientConfig::builder();
                isolate_storage(&mut b, &opts.nickname);
                b.build().context("tor client configuration")?
            }
        };
        let (client, caps) = bring_up(opts.transport_deadline, opts.minimum_tier, cfg).await?;

        // A fixed network's salt depends on its actual persisted onion. Launch exactly once
        // and hold requests until the key is ready. A rotating network uses its stable seed.
        let (network_id, fixed) = match &rotation {
            None => {
                let (service, addr, requests) = launch_onion(&client, &opts.nickname).await?;
                (addr, Some((service, requests)))
            }
            Some(r) => (r.token(), None),
        };
        let identity = network_identity(&network_id, &password).await?;
        crate::diag!("serve: link=v5 rotating={}", rotation.is_some());
        let (tx, rx) = mpsc::unbounded_channel();
        let peers = Arc::new(Mutex::new(Vec::new()));
        let frames = Arc::new(AtomicU64::new(0));
        let bytes = Arc::new(AtomicU64::new(0));
        let (node, inbox) = MeshNode::new(identity.clone(), Delivery::PingReply);
        node.set_gossip(opts.peer_gossip);
        let legs = opts.paths_per_peer.max(1);
        let paths: PathTable = Arc::new(Mutex::new(std::collections::HashMap::new()));
        let services: Services = Arc::new(Mutex::new(Vec::new()));

        if let Some((service, requests)) = fixed {
            node.set_own_onion(network_id.clone());
            services.lock().unwrap().push((0, service));
            spawn_accept_loop(
                Arc::clone(&node),
                requests,
                identity.clone(),
                tx.clone(),
                Arc::clone(&peers),
                Arc::clone(&frames),
                Arc::clone(&bytes),
                Arc::clone(&paths),
            );
        } else if let Some(r) = &rotation {
            let now = rotate::unix_now();
            let current = rotate::epoch_at(&r.seed, now);
            // Three at once, not one: the epoch behind for a member whose clock has not
            // crossed the boundary yet, and the one ahead because a descriptor is not
            // reachable the instant it is launched.
            crate::diag!(
                "serve: unix_now={now} epoch={current} rotates_in={}s",
                rotate::next_rotation_in(&r.seed, now)
            );
            for epoch in rotate::host_epochs(&r.seed, now) {
                let (service, addr, requests) =
                    launch_onion_epoch(&client, &opts.nickname, &r.seed, epoch).await?;
                crate::diag!(
                    "serve: published epoch={epoch}{}",
                    if epoch == current { " (current)" } else { "" }
                );
                if epoch == current {
                    node.set_own_onion(addr);
                }
                services.lock().unwrap().push((epoch, service));
                spawn_accept_loop(
                    Arc::clone(&node),
                    requests,
                    identity.clone(),
                    tx.clone(),
                    Arc::clone(&peers),
                    Arc::clone(&frames),
                    Arc::clone(&bytes),
                    Arc::clone(&paths),
                );
            }
            spawn_rotation(
                Arc::clone(&node),
                Arc::clone(&client),
                r.seed,
                opts.nickname.clone(),
                identity.clone(),
                tx.clone(),
                Arc::clone(&peers),
                Arc::clone(&frames),
                Arc::clone(&bytes),
                Arc::clone(&paths),
                Arc::clone(&services),
            );
        }

        spawn_maintenance(
            Arc::clone(&node),
            Arc::clone(&client),
            identity.clone(),
            tx,
            Arc::clone(&peers),
            Arc::clone(&frames),
            Arc::clone(&bytes),
            CIRCUIT_RACE,
            legs,
            Arc::clone(&paths),
        );

        Ok(Mesh {
            network_id,
            password,
            identity,
            caps,
            events: Mutex::new(Some(rx)),
            peers,
            frames,
            bytes,
            node,
            inbox: Mutex::new(Some(inbox)),
            rotation,
            _services: services,
        })
    }

    /// Route this host's fd00::/8 traffic over the mesh through a real TUN interface.
    ///
    /// Takes the local-delivery channel, so `ping` and `throughput` stop working on this
    /// handle -- they read the same channel. Needs CAP_NET_ADMIN.
    #[cfg(target_os = "linux")]
    pub fn attach_tun(&self, name: &str, mtu: u16) -> Result<String> {
        let inbox = self
            .inbox
            .lock()
            .unwrap()
            .take()
            .context("a TUN interface is already attached to this node")?;
        crate::tundev::attach(Arc::clone(&self.node), inbox, name, mtu)
            .map_err(|e| anyhow::anyhow!("{e}"))
    }

    /// Forward local TCP ports over the mesh, `ssh -L` style.
    ///
    /// Needs no privilege at all -- no TUN, no route, no setcap -- so this is the path for a
    /// host that cannot be given CAP_NET_ADMIN. `allow` lists the ports a peer may reach on
    /// THIS host, and is empty by default: joining a mesh must not expose loopback to everyone
    /// on it. Takes the local-delivery channel, so it and a TUN are mutually exclusive.
    pub fn attach_forward(&self, specs: &[String], allow: Vec<u16>) -> Result<Vec<String>> {
        let inbox = self
            .inbox
            .lock()
            .unwrap()
            .take()
            .context("the local-delivery channel is already attached")?;
        let fwd = crate::forward::Forwarder::new(Arc::clone(&self.node), allow);
        fwd.run(inbox);
        let mut opened = Vec::new();
        for spec in specs {
            let (lp, peer, rp) = crate::forward::parse_spec(spec)
                .with_context(|| format!("bad forward {spec:?}; want LOCALPORT:PEER:REMOTEPORT"))?;
            fwd.listen(
                std::net::SocketAddr::from((std::net::Ipv4Addr::LOCALHOST, lp)),
                peer,
                rp,
            )?;
            opened.push(format!("127.0.0.1:{lp} -> [{}]:{rp}", crate::format_addr(&peer)));
        }
        Ok(opened)
    }

    /// Serve the dungeon to everyone on this network. Takes the local-delivery channel, so it
    /// is mutually exclusive with a TUN and a port forward.
    pub fn attach_dungeon(&self, seed: u64) -> Result<Arc<crate::dungeon::Host>> {
        let inbox = self
            .inbox
            .lock()
            .unwrap()
            .take()
            .context("the local-delivery channel is already attached")?;
        let host = crate::dungeon::Host::new(Arc::clone(&self.node), seed);
        host.run(inbox);
        Ok(host)
    }

    /// Serve a chatroom to everyone on this network. Takes the local-delivery channel, so it is
    /// mutually exclusive with a TUN, a port forward and the dungeon.
    pub fn attach_room(&self, cfg: crate::room::Config) -> Result<Arc<crate::chat::Host>> {
        let inbox = self
            .inbox
            .lock()
            .unwrap()
            .take()
            .context("the local-delivery channel is already attached")?;
        let host = crate::chat::Host::new(Arc::clone(&self.node), cfg);
        host.run(inbox);
        Ok(host)
    }

    /// Serve a room directory to everyone on this network. Takes the local-delivery channel, so it
    /// is mutually exclusive with a TUN, a port forward, the dungeon and a room.
    ///
    /// Anyone may run one, which is why it lives here rather than at an address compiled into the
    /// binary. A directory everybody had to use would be one list to seize.
    pub fn attach_directory(
        &self,
        policy: crate::directory::Policy,
    ) -> Result<Arc<crate::directory::Server>> {
        let inbox = self
            .inbox
            .lock()
            .unwrap()
            .take()
            .context("the local-delivery channel is already attached")?;
        let server = crate::directory::Server::new(Arc::clone(&self.node), policy);
        server.run(inbox);
        Ok(server)
    }

    /// Mesh addresses this node currently has a route to.
    pub fn reachable(&self) -> Vec<Addr> {
        self.node.reachable()
    }

    /// Send an IP packet into the mesh, routed by destination address.
    pub fn send_packet(&self, dest: Addr, pkt: Vec<u8>) -> std::io::Result<()> {
        self.node.send_to(dest, pkt)
    }

    /// Join an existing network. `network_id` is its `.onion` address.
    ///
    /// The joining node launches its own onion service too, so other members can dial it
    /// directly rather than relaying through the node that introduced them.
    pub async fn join(network_id: &str, password: &str) -> Result<JoinedMesh> {
        Mesh::join_with(network_id, password, JoinOptions::default()).await
    }

    pub async fn join_as(network_id: &str, password: &str, nickname: &str) -> Result<JoinedMesh> {
        Mesh::join_with(
            network_id,
            password,
            JoinOptions {
                nickname: Some(nickname.to_string()),
                ..Default::default()
            },
        )
        .await
    }

    pub async fn join_with(
        network_id: &str,
        password: &str,
        opts: JoinOptions,
    ) -> Result<JoinedMesh> {
        // A total discriminator: `1` is not in the base32 alphabet, so no `.onion` address can
        // begin with `mtn1` and the fixed-address path below is unreachable by mistake.
        if rotate::looks_like_token(network_id) {
            let seed = rotate::decode_token(network_id).map_err(|e| anyhow::anyhow!("{e}"))?;
            return Mesh::join_rotating(&Rotation::new(seed, Some(password.to_string())), opts)
                .await;
        }

        let host = crate::crypto::onion_host(network_id)?;
        Mesh::join_candidates(vec![(None, host.clone())], host, password, opts).await
    }

    /// Join a rotating network, given the seed every member shares.
    ///
    /// The address is computed here, not looked up anywhere: still nothing to look up and no
    /// directory to trust, which is the property the design rests on.
    pub async fn join_rotating(rotation: &Rotation, opts: JoinOptions) -> Result<JoinedMesh> {
        let now = rotate::unix_now();
        let candidates: Vec<(Option<u64>, String)> = rotate::dial_epochs(&rotation.seed, now)
            .into_iter()
            .map(|e| (Some(e), rotate::epoch_address(&rotation.seed, e)))
            .collect();
        crate::diag!(
            "join: rotating network, unix_now={now} epoch={} rotates_in={}s",
            rotate::epoch_at(&rotation.seed, now),
            rotate::next_rotation_in(&rotation.seed, now)
        );
        Mesh::join_candidates(
            candidates,
            rotation.token(),
            rotation.password.as_deref().unwrap_or(""),
            opts,
        )
        .await
    }

    /// Dial `candidates` in order and keep the first that answers.
    ///
    /// A fixed-address network passes exactly one, so its behaviour is what it always was.
    /// A rotating one passes its own epoch first and then its neighbours, which is what makes
    /// clock skew under one full period survivable.
    async fn join_candidates(
        candidates: Vec<(Option<u64>, String)>,
        network_id: String,
        password: &str,
        opts: JoinOptions,
    ) -> Result<JoinedMesh> {
        let identity = network_identity(&network_id, password).await?;
        // Derived from the network id when unpinned, so joining two rooms does not present the
        // same onion address to both of them.
        let nickname = crate::join_nickname(opts.nickname.as_deref(), &network_id);
        let nickname = nickname.as_str();
        let race = opts.circuit_race.max(1);
        let legs = opts.paths_per_peer.max(1);
        let paths: PathTable = Arc::new(Mutex::new(std::collections::HashMap::new()));

        crate::diag!(
            "join: link=v5 race={race} legs={legs} candidates={}",
            candidates.len()
        );

        // The join path needs its own storage as much as the serve path does, and more often:
        // a room's publisher JOINS the directory, so a host that isolated its own state was
        // still running its publisher read-only and silently failing to publish.
        let cfg = {
            let mut b = TorClientConfig::builder();
            isolate_storage(&mut b, nickname);
            b.build().context("tor client configuration")?
        };
        let (client, caps) = bring_up(DEFAULT_TRANSPORT_DEADLINE, Tier::Proxy, cfg).await?;

        let (node, inbox) = MeshNode::new(identity.clone(), Delivery::PingReply);
        node.set_gossip(opts.peer_gossip);
        let (events_tx, events_rx) = mpsc::unbounded_channel();
        let peers = Arc::new(Mutex::new(Vec::new()));
        let frames = Arc::new(AtomicU64::new(0));
        let bytes = Arc::new(AtomicU64::new(0));

        let (service, own_onion, requests) = launch_onion(&client, nickname).await?;
        node.set_own_onion(own_onion.clone());
        spawn_accept_loop(
            Arc::clone(&node),
            requests,
            identity.clone(),
            events_tx.clone(),
            Arc::clone(&peers),
            Arc::clone(&frames),
            Arc::clone(&bytes),
            Arc::clone(&paths),
        );

        crate::diag!("join: onion ready, dialing candidates in order");

        let t0 = Instant::now();
        let mut opened = Vec::new();
        for (i, (epoch, host)) in candidates.iter().enumerate() {
            let t = Instant::now();
            crate::diag!(
                "join: dialing candidate {}/{} epoch={}",
                i + 1,
                candidates.len(),
                epoch.map(|e| e.to_string()).unwrap_or_else(|| "-".into())
            );
            opened = if legs > 1 {
                dial_legs(&client, host, &identity, legs).await
            } else {
                match dial_racing(&client, host, &identity, race).await {
                    Ok((l, _, _)) => vec![l],
                    Err(e) => {
                        if crate::diag::enabled() {
                            crate::diag!(
                                "join: candidate {} FAILED after {:.0} ms, last stage={}",
                                i + 1,
                                t.elapsed().as_secs_f64() * 1000.0,
                                stage_of(&e)
                            );
                        }
                        Vec::new()
                    }
                }
            };
            if !opened.is_empty() {
                crate::diag!(
                    "join: candidate {} OPENED {} link(s) in {:.0} ms",
                    i + 1,
                    opened.len(),
                    t.elapsed().as_secs_f64() * 1000.0
                );
                break;
            }
            if legs > 1 {
                crate::diag!(
                    "join: candidate {} FAILED after {:.0} ms (no leg survived)",
                    i + 1,
                    t.elapsed().as_secs_f64() * 1000.0
                );
            }
        }
        anyhow::ensure!(
            !opened.is_empty(),
            "could not join the network. Check availability, the invitation and that all peers use link v5."
        );
        let first = opened.remove(0);
        let extra = opened;
        let rendezvous_ms = t0.elapsed().as_secs_f64() * 1000.0;
        let handshake_ms = 0.0;

        let peer = attach_leg(
            Arc::clone(&node),
            first,
            events_tx.clone(),
            Arc::clone(&peers),
            Arc::clone(&frames),
            Arc::clone(&bytes),
            Arc::clone(&paths),
        );
        for link in extra {
            attach_leg(
                Arc::clone(&node),
                link,
                events_tx.clone(),
                Arc::clone(&peers),
                Arc::clone(&frames),
                Arc::clone(&bytes),
                Arc::clone(&paths),
            );
        }
        node.broadcast_directory();

        spawn_maintenance(
            Arc::clone(&node),
            Arc::clone(&client),
            identity.clone(),
            events_tx,
            Arc::clone(&peers),
            Arc::clone(&frames),
            Arc::clone(&bytes),
            race,
            legs,
            Arc::clone(&paths),
        );

        Ok(JoinedMesh {
            network_id,
            own_onion,
            identity,
            caps,
            peer,
            node,
            paths: Arc::clone(&paths),
            inbox: Mutex::new(Some(inbox)),
            events: Mutex::new(Some(events_rx)),
            rendezvous_ms,
            handshake_ms,
            _service: service,
        })
    }
}

pub struct JoinedMesh {
    pub network_id: String,
    /// This node's own onion address; other members dial it to make a direct link.
    pub own_onion: String,
    pub identity: Identity,
    pub caps: Capabilities,
    /// The peer on the other end of the link used to join.
    pub peer: Addr,
    pub rendezvous_ms: f64,
    pub handshake_ms: f64,
    node: Arc<MeshNode>,
    paths: PathTable,
    inbox: Mutex<Option<std::sync::mpsc::Receiver<Vec<u8>>>>,
    events: Mutex<Option<mpsc::UnboundedReceiver<MeshEvent>>>,
    _service: Arc<tor_hsservice::RunningOnionService>,
}

// A briefly attached diagnostic client can leave during another peer's probe.
// Stop waiting as soon as its route is withdrawn. Traffic from another peer
// must not count towards the timing or throughput of this destination.
fn await_probe(
    node: &MeshNode,
    inbox: &std::sync::mpsc::Receiver<Vec<u8>>,
    dest: Addr,
    length: usize,
    deadline: Instant,
) -> Result<()> {
    use std::sync::mpsc::RecvTimeoutError;
    use crate::packet::{parse_ipv6, IPV6_HEADER_LEN, NO_NEXT_HEADER, PONG};
    loop {
        let remaining = deadline.saturating_duration_since(Instant::now());
        anyhow::ensure!(!remaining.is_zero(), "no reply before probe deadline");
        anyhow::ensure!(node.has_route(&dest), "peer route withdrawn");
        match inbox.recv_timeout(remaining.min(Duration::from_millis(250))) {
            Ok(packet) => {
                if packet.len() == length && packet.get(IPV6_HEADER_LEN) == Some(&PONG)
                    && parse_ipv6(&packet).is_ok_and(|ip|
                        ip.src == dest && ip.dst == node.addr() && ip.next_header == NO_NEXT_HEADER)
                {
                    return Ok(());
                }
            }
            Err(RecvTimeoutError::Timeout) => continue,
            Err(RecvTimeoutError::Disconnected) => anyhow::bail!("inbox closed"),
        }
    }
}

impl JoinedMesh {
    pub fn node_addr(&self) -> Addr {
        self.identity.addr()
    }

    /// Every mesh address this node has a route to, direct or via a relay.
    pub fn reachable(&self) -> Vec<Addr> {
        self.node.reachable()
    }

    /// True when this address is one circuit away rather than relayed.
    /// Route this host's fd00::/8 traffic over the mesh through a real TUN interface.
    ///
    /// Takes the local-delivery channel, so `ping` and `throughput` stop working on this
    /// handle -- they read the same channel. Needs CAP_NET_ADMIN.
    #[cfg(target_os = "linux")]
    pub fn attach_tun(&self, name: &str, mtu: u16) -> Result<String> {
        let inbox = self
            .inbox
            .lock()
            .unwrap()
            .take()
            .context("a TUN interface is already attached to this node")?;
        crate::tundev::attach(Arc::clone(&self.node), inbox, name, mtu)
            .map_err(|e| anyhow::anyhow!("{e}"))
    }

    /// Forward local TCP ports over the mesh, `ssh -L` style.
    ///
    /// Needs no privilege at all -- no TUN, no route, no setcap -- so this is the path for a
    /// host that cannot be given CAP_NET_ADMIN. `allow` lists the ports a peer may reach on
    /// THIS host, and is empty by default: joining a mesh must not expose loopback to everyone
    /// on it. Takes the local-delivery channel, so it and a TUN are mutually exclusive.
    pub fn attach_forward(&self, specs: &[String], allow: Vec<u16>) -> Result<Vec<String>> {
        self.attach_forwards(specs, &[], allow)
    }

    /// Start ordinary TCP and optional read-only loopback HTTP forwards.
    /// Only the explicitly selected HTTP listeners parse application messages.
    pub fn attach_forwards(
        &self,
        specs: &[String],
        web: &[String],
        allow: Vec<u16>,
    ) -> Result<Vec<String>> {
        for spec in specs.iter().chain(web) {
            anyhow::ensure!(
                crate::forward::parse_spec(spec).is_some(),
                "expected LOCALPORT:PEER:REMOTEPORT"
            );
        }
        let inbox = self
            .inbox
            .lock()
            .unwrap()
            .take()
            .context("the local-delivery channel is already attached")?;
        let fwd = crate::forward::Forwarder::new(Arc::clone(&self.node), allow);
        fwd.run(inbox);
        let mut opened = Vec::new();
        for spec in specs {
            let (lp, peer, rp) = crate::forward::parse_spec(spec)
                .with_context(|| format!("bad forward {spec:?}; want LOCALPORT:PEER:REMOTEPORT"))?;
            fwd.listen(
                std::net::SocketAddr::from((std::net::Ipv4Addr::LOCALHOST, lp)),
                peer,
                rp,
            )?;
            opened.push(format!("127.0.0.1:{lp} -> [{}]:{rp}", crate::format_addr(&peer)));
        }
        for spec in web {
            let (lp, peer, rp) = crate::forward::parse_spec(spec).context("invalid HTTP forward")?;
            let address = crate::web::listen(Arc::clone(&fwd), lp, peer, rp)?;
            opened.push(format!("{address} -> [{}]:{rp} (HTTP GET/HEAD, connection-local cache)", crate::format_addr(&peer)));
        }
        Ok(opened)
    }

    /// Take the local-delivery channel to play the dungeon hosted by `host`. Returns the client
    /// and the channel its frames arrive on.
    pub fn attach_player(
        &self,
        host: Addr,
    ) -> Result<(crate::dungeon::Player, std::sync::mpsc::Receiver<Vec<u8>>)> {
        let inbox = self
            .inbox
            .lock()
            .unwrap()
            .take()
            .context("the local-delivery channel is already attached")?;
        Ok((crate::dungeon::Player::new(Arc::clone(&self.node), host), inbox))
    }

    /// Take the local-delivery channel to sit in the room hosted by `host`. Returns the client
    /// and the channel its frames arrive on.
    pub fn attach_chat(
        &self,
        host: Addr,
    ) -> Result<(crate::chat::Client, std::sync::mpsc::Receiver<Vec<u8>>)> {
        let inbox = self
            .inbox
            .lock()
            .unwrap()
            .take()
            .context("the local-delivery channel is already attached")?;
        Ok((crate::chat::Client::new(Arc::clone(&self.node), host), inbox))
    }

    /// Take the local-delivery channel to tell the directory at `dir` that a room exists.
    ///
    /// This is the one outbound act discovery consists of. Nothing calls it on a room's behalf:
    /// the room's owner asks for it on the command line, or it never runs.
    pub fn attach_publisher(
        &self,
        dir: Addr,
    ) -> Result<(Arc<crate::directory::Publisher>, std::sync::mpsc::Receiver<Vec<u8>>)> {
        let inbox = self
            .inbox
            .lock()
            .unwrap()
            .take()
            .context("the local-delivery channel is already attached")?;
        Ok((
            crate::directory::Publisher::new(Arc::clone(&self.node), dir),
            inbox,
        ))
    }

    /// Take the local-delivery channel to ask the directory at `dir` what it knows.
    ///
    /// One request and one answer. There is no query to send: the whole list comes back and the
    /// searching happens locally, so the directory learns that somebody asked and never what for.
    pub fn attach_finder(
        &self,
        dir: Addr,
    ) -> Result<(crate::directory::Fetcher, std::sync::mpsc::Receiver<Vec<u8>>)> {
        let inbox = self
            .inbox
            .lock()
            .unwrap()
            .take()
            .context("the local-delivery channel is already attached")?;
        Ok((
            crate::directory::Fetcher::new(Arc::clone(&self.node), dir),
            inbox,
        ))
    }

    pub fn is_direct(&self, addr: &Addr) -> bool {
        self.node.is_direct_peer(addr)
    }

    /// How many circuits are currently striped to `addr`.
    pub fn legs(&self, addr: &Addr) -> usize {
        self.paths
            .lock()
            .unwrap()
            .get(addr)
            .map(|p| p.leg_count())
            .unwrap_or(0)
    }

    /// Frames written per leg, showing how the stripe balanced in practice.
    pub fn leg_balance(&self, addr: &Addr) -> Vec<u64> {
        self.paths
            .lock()
            .unwrap()
            .get(addr)
            .map(|p| p.per_leg_sent())
            .unwrap_or_default()
    }

    pub fn events(&self) -> Option<mpsc::UnboundedReceiver<MeshEvent>> {
        self.events.lock().unwrap().take()
    }

    pub fn send_packet(&self, dest: Addr, pkt: Vec<u8>) -> Result<()> {
        self.node.send_to(dest, pkt).map_err(Into::into)
    }

    /// Round-trip `rounds` ping packets to `dest` and return sorted RTTs in ms.
    ///
    /// `dest` need not be a direct peer: the packet is routed, so a reply proves the whole
    /// path worked, relays included.
    pub fn ping(&self, dest: Addr, payload: usize, rounds: usize) -> Result<Vec<f64>> {
        let mut body = vec![0x5au8; payload.max(1)];
        body[0] = crate::packet::PING;
        let pkt = crate::packet::build_ipv6(self.identity.addr(), dest, &body);

        let mut rtt = Vec::with_capacity(rounds);
        let guard = self.inbox.lock().unwrap();
        let inbox = guard.as_ref().context(TUN_TOOK_INBOX)?;
        for _ in 0..rounds {
            let t = Instant::now();
            self.node.send_to(dest, pkt.clone())?;
            await_probe(&self.node, inbox, dest, pkt.len(), t + Duration::from_secs(60))?;
            rtt.push(t.elapsed().as_secs_f64() * 1000.0);
        }
        rtt.sort_by(|a, b| a.partial_cmp(b).unwrap());
        Ok(rtt)
    }

    /// Ping the peer this node joined through.
    pub fn measure_rtt(&self, payload: usize, rounds: usize) -> Result<Vec<f64>> {
        self.ping(self.peer, payload, rounds)
    }

    /// Sustained throughput to `dest`, in Mbit/s counting both directions.
    ///
    /// `ping` is stop-and-wait, so dividing its payload by its RTT measures the round-trip
    /// limit, not the link. This pushes `count` frames without waiting for any of them and
    /// then drains the replies, so what it measures is how much the circuit will actually
    /// carry.
    pub fn throughput(&self, dest: Addr, payload: usize, count: usize) -> Result<Throughput> {
        let mut body = vec![0x5au8; payload.max(1)];
        body[0] = crate::packet::PING;
        let pkt = crate::packet::build_ipv6(self.identity.addr(), dest, &body);

        let guard = self.inbox.lock().unwrap();
        let inbox = guard.as_ref().context(TUN_TOOK_INBOX)?;
        while inbox.try_recv().is_ok() {} // discard anything left over from a previous probe

        let t = Instant::now();
        for _ in 0..count {
            self.node.send_to(dest, pkt.clone())?;
        }
        let sent_at = t.elapsed().as_secs_f64();

        let mut received = 0usize;
        while received < count {
            match await_probe(&self.node, inbox, dest, pkt.len(), t + Duration::from_secs(120)) {
                Ok(_) => received += 1,
                Err(_) => break,
            }
        }
        let elapsed = t.elapsed().as_secs_f64().max(1e-9);
        let bytes_each_way = pkt.len() * received;
        Ok(Throughput {
            mbit_s: (bytes_each_way * 2 * 8) as f64 / elapsed / 1e6,
            one_way_mbit_s: (bytes_each_way * 8) as f64 / elapsed / 1e6,
            bytes_each_way,
            elapsed_s: elapsed,
            enqueue_s: sent_at,
            sent: count,
            received,
        })
    }
}

#[derive(Debug, Clone)]
pub struct Throughput {
    /// Counting both directions, since every frame is echoed.
    pub mbit_s: f64,
    pub one_way_mbit_s: f64,
    pub bytes_each_way: usize,
    pub elapsed_s: f64,
    /// How long it took to hand every frame to the writer; a small value relative to
    /// `elapsed_s` means the circuit, not this code, is the limit.
    pub enqueue_s: f64,
    pub sent: usize,
    pub received: usize,
}

/// Probe the environment, then bring up Tor under a hard deadline.
///
/// `cfg` is a parameter rather than a `default()` inside because a rotating host needs a
/// different keystore, and a client built from the wrong config fails at launch time -- long
/// after the two minutes of bootstrap have been spent.
/// Let arti's own logging out, when asked for and only then.
///
/// Arti reports bootstrap progress, descriptor publication and their failures through `tracing`.
/// Without a subscriber every one of those is discarded, so a service that comes up and never
/// publishes looks identical to one that works -- which is exactly the wall this hit. Gated on
/// `RUST_LOG` so ordinary output stays clean, and idempotent because both halves of a
/// serve-and-join in one process would otherwise race to install it.
fn install_tracing() {
    static ONCE: std::sync::Once = std::sync::Once::new();
    if std::env::var_os("RUST_LOG").is_none() {
        return;
    }
    ONCE.call_once(|| {
        let _ = tracing_subscriber::fmt()
            .with_env_filter(tracing_subscriber::EnvFilter::from_default_env())
            .with_target(true)
            .with_writer(std::io::stderr)
            .try_init();
    });
}

async fn bring_up(
    deadline: Duration,
    minimum: Tier,
    cfg: TorClientConfig,
) -> Result<(Arc<TorClient<tor_rtcompat::PreferredRuntime>>, Capabilities)> {
    install_tracing();
    let _ = rustls::crypto::ring::default_provider().install_default();

    // Cheap, local checks first — no point spending two minutes on Tor to then discover we
    // lack the privileges to do anything with it.
    let caps = capability::probe(&capability::ProbeConfig {
        try_embedded: false,
        ..Default::default()
    });

    // Time out on the JoinHandle, not on the future: `timeout(d, fut)` polls `fut` on the
    // current task, so a future that never yields never reaches the timeout branch. Spawning
    // puts it on another worker. The wedged worker is still lost for the process lifetime;
    // a daemon needs a supervised child process.
    let t_boot = Instant::now();
    let boot = tokio::spawn(TorClient::create_bootstrapped(cfg));
    let client = tokio::time::timeout(deadline, boot)
        .await
        .map_err(|_| {
            anyhow::anyhow!(
                "Tor did not become ready within {}s.\n\n\
             meshtor will not carry traffic without an anonymising transport, so it is \
             stopping rather than silently sending your packets in the clear.\n\n\
             Run `meshtor status` to see what this machine can currently do.",
                deadline.as_secs()
            )
        })?
        .context("bootstrap task failed")?
        .context("Tor bootstrap failed")?;

    // Re-derive tier and warnings together.
    let mut caps = caps;
    caps.transport_up(capability::Transport::Embedded {
        bootstrap_ms: t_boot.elapsed().as_millis() as u64,
    });
    caps.require(minimum).map_err(|e| anyhow::anyhow!(e))?;

    Ok((client, caps))
}

#[cfg(test)]
mod tests {
    #[test]
    fn probe_excludes_other_peers_and_ends_on_route_withdrawal() {
        use crate::packet::{build_ipv6, PONG};
        let (node, _) = MeshNode::new(Identity::from_seed([72;32]), Delivery::Local);
        let dest = [73;16];
        node.install_route(dest, dest, 1);
        let (tx,rx) = std::sync::mpsc::channel();
        let other = build_ipv6([74;16], node.addr(), &[PONG]);
        let reply = build_ipv6(dest, node.addr(), &[PONG]);
        tx.send(other).unwrap();
        tx.send(reply.clone()).unwrap();
        let deadline = Instant::now()+Duration::from_secs(1);
        await_probe(&node, &rx, dest, reply.len(), deadline).unwrap();
        assert!(rx.try_recv().is_err());
        node.detach(&dest);
        assert!(await_probe(&node, &rx, dest, reply.len(), deadline)
            .unwrap_err().to_string().contains("withdrawn"));
    }
    use super::*;
    use crate::rotate::{self, Rotation};
    use tor_keymgr::config::ArtiKeystoreKind;

    const SEED: rotate::Seed = [4u8; rotate::SEED_LEN];
    const ONION: &str = "vww6ybal4bd7szmgncyruucpgfkqahzddi37ktceo3ah7ngmcopnpyyd.onion";

    // -- rotation stays opt-in --------------------------------------------------------------

    #[test]
    fn a_network_does_not_rotate_unless_it_is_asked_to() {
        assert!(ServeOptions::default().rotation.is_none());
    }

    #[test]
    fn a_fixed_network_still_gets_the_keystore_it_has_always_had() {
        // The rotating path switches this deliberately. If the switch ever leaked into the
        // default, every existing network would lose its stored identity key -- and therefore
        // its address -- on its next restart.
        assert_eq!(
            TorClientConfig::default().keystore().primary_kind(),
            Some(ArtiKeystoreKind::Native)
        );
    }

    #[test]
    fn a_rotating_host_keeps_its_keys_on_disk() {
        // Pinned so the rotating path cannot silently change keystore under a release. The
        // argument against an in-memory store is unproven (WHAT WE GOT WRONG, README); this test
        // asserts the choice the code makes, not the reason once given for it.
        assert_eq!(
            rotating_client_config().unwrap().keystore().primary_kind(),
            Some(ArtiKeystoreKind::Native)
        );
    }

    #[test]
    fn an_onion_id_can_never_reach_the_rotating_path() {
        // The discriminator has to be total, in both directions, or one id shape silently
        // acquires the other's semantics.
        for id in [ONION, &format!("  {ONION}/ "), "", "not an id"] {
            assert!(!rotate::looks_like_token(id), "{id:?}");
        }
        assert!(rotate::looks_like_token(&rotate::encode_token(&SEED)));
    }

    // -- what the CLI and the API agree the password is -------------------------------------

    #[test]
    fn a_rotating_credential_keeps_its_own_password() {
        let mut opts = ServeOptions {
            password: Some("loose".into()),
            rotation: Some(Rotation::new(SEED, Some("carried".into()))),
            ..Default::default()
        };
        assert_eq!(resolve_password(&mut opts).as_str(), "carried");
    }

    #[test]
    fn a_seed_without_a_password_takes_the_one_that_was_given_separately() {
        let mut opts = ServeOptions {
            password: Some("loose".into()),
            rotation: Some(Rotation::new(SEED, None)),
            ..Default::default()
        };
        assert_eq!(resolve_password(&mut opts).as_str(), "loose");
    }

    #[test]
    fn a_network_with_no_password_at_all_still_gets_one() {
        let mut opts = ServeOptions::default();
        assert_eq!(resolve_password(&mut opts).len(), 52);
    }

    #[tokio::test]
    async fn serve_and_join_use_the_same_keys_as_socks_and_rotation() {
        let password = crate::generate_password();
        let fixed = network_identity(ONION, &password).await.unwrap();
        assert!(
            fixed.network()
                == crate::crypto::network_psk(ONION, &password)
                    .unwrap()
                    .as_bytes()
        );
        let rotation = Rotation::generate(Some(password.clone()));
        let rotating = network_identity(&rotation.token(), &password)
            .await
            .unwrap();
        assert!(rotating.network() == rotation.psk().unwrap().as_bytes());
        assert!(fixed.network() != rotating.network());
        let opts = ServeOptions {
            rotation: Some(rotation.clone()),
            password: Some(password.clone()),
            ..Default::default()
        };
        let debug = format!("{opts:?}");
        assert!(!debug.contains(&password) && !debug.contains(&rotation.token()));
    }

    // -- a bad id costs nothing -------------------------------------------------------------

    #[test]
    fn a_mistyped_rotating_id_is_refused_before_tor_is_started() {
        // Bootstrap costs up to two minutes. A dropped character must not cost them, and must
        // not be reported as "the network is unreachable" either.
        let rt = tokio::runtime::Runtime::new().unwrap();
        let t = Instant::now();
        let err = match rt.block_on(Mesh::join_with(
            "mtn1nonsense",
            "pw",
            JoinOptions::default(),
        )) {
            Ok(_) => panic!("a mistyped id must not be dialled"),
            Err(e) => e,
        };
        assert!(
            t.elapsed() < Duration::from_secs(5),
            "took {:?}",
            t.elapsed()
        );
        assert!(format!("{err}").contains("network id"), "{err}");
    }

    #[test]
    fn an_id_of_neither_shape_is_still_refused_the_way_it_always_was() {
        let rt = tokio::runtime::Runtime::new().unwrap();
        let err = match rt.block_on(Mesh::join_with("example.com", "pw", JoinOptions::default())) {
            Ok(_) => panic!("only a .onion or a token can be a network id"),
            Err(e) => e,
        };
        assert!(format!("{err}").contains(".onion"), "{err}");
    }

    // -- the two sides agree on where to look -----------------------------------------------

    #[test]
    fn every_address_a_joiner_dials_is_one_the_host_published() {
        // The wiring's half of the property `rotate` proves arithmetically: what the host
        // launches and what the joiner dials have to be the same strings.
        let now = rotate::unix_now();
        let published: std::collections::HashSet<String> = rotate::host_epochs(&SEED, now)
            .into_iter()
            .map(|e| rotate::epoch_address(&SEED, e))
            .collect();
        let dialled: Vec<String> = rotate::dial_epochs(&SEED, now)
            .into_iter()
            .map(|e| rotate::epoch_address(&SEED, e))
            .collect();
        assert!(dialled.iter().any(|a| published.contains(a)));
        assert_eq!(
            dialled[0],
            rotate::epoch_address(&SEED, rotate::epoch_at(&SEED, now))
        );
    }

    #[test]
    fn a_rotating_network_is_named_by_its_seed_and_not_by_any_address() {
        // What `Mesh::network_id` returns for a rotating network, and what a member pastes.
        let r = Rotation::new(SEED, Some("pw".into()));
        assert_eq!(rotate::decode_token(&r.token()), Ok(SEED));
        assert!(!r.token().ends_with(".onion"));
    }
}
