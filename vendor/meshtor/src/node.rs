//! Forwarding mesh node.
//!
//! Packets transit nodes that are neither source nor destination. Each mesh hop is an
//! independent link, so over Tor an A -> B -> C path costs two rendezvous circuits in series.

use std::collections::HashMap;
use std::io;
use std::net::TcpStream;
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::mpsc::{channel, Receiver, Sender};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use crate::endpoint::{Endpoints, Header, PACKET};
use crate::identity::Identity;
use crate::link::{Link, LinkWriter};
use crate::packet::{parse_ipv6, FrameType, ADDR_LEN};
use crate::routing::RoutingTable;

pub type Addr = [u8; ADDR_LEN];

/// Somewhere a frame can be written to reach one peer.
///
/// Routing is transport-agnostic: the sync TCP path hands over a `LinkWriter`, the Tor path
/// hands over a queue drained by an async task. `send_frame` must not block, or one slow peer
/// stalls forwarding for every other.
pub trait PeerSink: Send + Sync {
    fn send_frame(&self, t: FrameType, payload: &[u8]) -> io::Result<()>;

    /// Only the originating endpoint can schedule by stream. Flow metadata is
    /// local to the sender, never serialized into a relay-visible header.
    fn send_stream(
        &self,
        t: FrameType,
        payload: &[u8],
        _dest: Addr,
        _id: u32,
        _close: bool,
    ) -> io::Result<()> {
        self.send_frame(t, payload)
    }
    fn flow_backlogged(&self, _dest: Addr, _id: u32) -> bool {
        self.stream_backlogged()
    }

    /// Bulk producers can pause outside the router while a circuit drains.
    fn stream_backlogged(&self) -> bool {
        false
    }
}

impl PeerSink for Mutex<LinkWriter> {
    fn send_frame(&self, t: FrameType, payload: &[u8]) -> io::Result<()> {
        self.lock().unwrap().send(t, payload)
    }
}

/// What a node does with a packet addressed to itself.
pub enum Delivery {
    /// Hand it to the local channel (a TUN device would go here in production).
    Local,
    /// Swap source and destination and send it back. Used to measure round trips.
    Echo,
    /// Answer `PING` payloads with `PONG`, deliver everything else locally. This is what mesh
    /// nodes use: unlike `Echo` it cannot loop, because a reply is not itself a request.
    PingReply,
}

pub struct MeshNode {
    pub id: Identity,
    routes: Mutex<RoutingTable>,
    endpoints: Mutex<Endpoints>,
    peers: Mutex<HashMap<Addr, Arc<dyn PeerSink>>>,
    /// Onion address of each mesh node we have heard about, including ones we only reach
    /// through a relay. Dialing one of these directly collapses a two-circuit path to one.
    onions: Mutex<HashMap<Addr, String>>,
    own_onion: Mutex<Option<String>>,
    /// When each peer was first seen as reachable only through a relay.
    relayed_since: Mutex<HashMap<Addr, Instant>>,
    /// How long a peer may stay relayed before the non-preferred side also dials.
    relay_fallback: Duration,
    inbox: Sender<Vec<u8>>,
    delivery: Delivery,
    /// Whether this node relays the onion directory. On by default, so every existing network
    /// behaves exactly as it did.
    gossip: AtomicBool,
    pub forwarded: AtomicU64,
    pub delivered: AtomicU64,
    pub dropped_no_route: AtomicU64,
    pub dropped_hop_limit: AtomicU64,
    pub dropped_spoofed: AtomicU64,
}

impl MeshNode {
    pub fn new(id: Identity, delivery: Delivery) -> (Arc<Self>, Receiver<Vec<u8>>) {
        let (tx, rx) = channel();
        let node = Arc::new(MeshNode {
            id,
            endpoints: Mutex::new(Endpoints::default()),
            routes: Mutex::new(RoutingTable::new(Duration::from_secs(300))),
            peers: Mutex::new(HashMap::new()),
            onions: Mutex::new(HashMap::new()),
            own_onion: Mutex::new(None),
            relayed_since: Mutex::new(HashMap::new()),
            relay_fallback: Duration::from_secs(60),
            inbox: tx,
            delivery,
            gossip: AtomicBool::new(true),
            forwarded: AtomicU64::new(0),
            delivered: AtomicU64::new(0),
            dropped_no_route: AtomicU64::new(0),
            dropped_hop_limit: AtomicU64::new(0),
            dropped_spoofed: AtomicU64::new(0),
        });
        (node, rx)
    }

    pub fn addr(&self) -> Addr {
        self.id.addr()
    }

    /// Register the link, install a direct route, and spawn its reader thread.
    pub fn attach(self: &Arc<Self>, link: Link<TcpStream>) -> io::Result<Addr> {
        let peer = link.peer_addr();
        let (mut reader, writer) = link.split()?;
        self.attach_sink(peer, Arc::new(Mutex::new(writer)));

        // An idle reader must not keep the node and its cover writer alive.
        let owner = Arc::downgrade(self);
        std::thread::spawn(move || loop {
            let frame = reader.recv();
            let Some(node) = owner.upgrade() else { break };
            match frame {
                Ok((t, payload)) => node.handle_inbound(peer, t, payload),
                Err(_) => {
                    node.peer_down(&peer);
                    break;
                }
            }
        });
        Ok(peer)
    }

    /// Register a peer reachable through `sink`, and install the direct route to it.
    ///
    /// The caller owns the read side and must drive `handle_inbound`. This is the seam the
    /// Tor path uses, where reads and writes live in async tasks rather than threads.
    pub fn attach_sink(&self, peer: Addr, sink: Arc<dyn PeerSink>) {
        self.peers.lock().unwrap().insert(peer, sink);
        self.routes.lock().unwrap().update(peer, peer, 1);
    }

    /// Feed one decrypted frame that arrived from `peer` into the routing core.
    pub fn handle_inbound(&self, peer: Addr, t: FrameType, payload: Vec<u8>) {
        self.route_inbound(peer, t, payload);
    }

    // Only authenticated, locally delivered packets produce application events.
    pub(crate) fn route_inbound(
        &self,
        peer: Addr,
        t: FrameType,
        payload: Vec<u8>,
    ) -> Option<(Addr, usize)> {
        match t {
            FrameType::Data => return self.handle_data(peer, payload),
            FrameType::Routed => return self.handle_routed(peer, payload),
            FrameType::RouteAnnounce => self.handle_announce(peer, &payload),
            FrameType::PeerDirectory => self.handle_directory(&payload),
            FrameType::Keepalive => {}
        }
        None
    }

    /// Whether to relay the onion directory to peers, and to accept one from them.
    ///
    /// A star-shaped service — one host, many members who have no business dialing each other —
    /// hands every member every other member's onion address by leaving this on. Turning it off
    /// costs the direct-link upgrade, which a star does not use anyway.
    pub fn set_gossip(&self, on: bool) {
        self.gossip.store(on, Ordering::Relaxed);
    }

    pub fn gossip(&self) -> bool {
        self.gossip.load(Ordering::Relaxed)
    }

    /// Publish this node's own onion address so peers can dial it directly.
    pub fn set_own_onion(&self, onion: String) {
        *self.own_onion.lock().unwrap() = Some(onion);
    }

    fn handle_directory(&self, payload: &[u8]) {
        if !self.gossip() {
            return;
        }
        let me = self.addr();
        let mut onions = self.onions.lock().unwrap();
        for (addr, onion) in crate::packet::decode_directory(payload) {
            if addr != me {
                onions.insert(addr, onion);
            }
        }
    }

    /// Everything we know, including ourselves, for gossiping onward.
    pub fn directory(&self) -> Vec<(Addr, String)> {
        let mut out: Vec<(Addr, String)> = self
            .onions
            .lock()
            .unwrap()
            .iter()
            .map(|(a, o)| (*a, o.clone()))
            .collect();
        if let Some(mine) = self.own_onion.lock().unwrap().clone() {
            out.push((self.addr(), mine));
        }
        out
    }

    pub fn broadcast_directory(&self) {
        if !self.gossip() {
            return;
        }
        let entries = self.directory();
        if entries.is_empty() {
            return;
        }
        let payload = crate::packet::encode_directory(&entries);
        let peers: Vec<_> = self.peers.lock().unwrap().values().cloned().collect();
        for p in peers {
            let _ = p.send_frame(FrameType::PeerDirectory, &payload);
        }
    }

    pub fn onion_for(&self, addr: &Addr) -> Option<String> {
        self.onions.lock().unwrap().get(addr).cloned()
    }

    pub fn is_direct_peer(&self, addr: &Addr) -> bool {
        self.peers.lock().unwrap().contains_key(addr)
    }

    pub fn detach(&self, peer: &Addr) {
        self.peer_down(peer);
    }

    pub fn peer_count(&self) -> usize {
        self.peers.lock().unwrap().len()
    }

    /// Addresses this node currently has a route to, excluding itself.
    pub fn reachable(&self) -> Vec<Addr> {
        let me = self.addr();
        self.routes
            .lock()
            .unwrap()
            .announcements()
            .into_iter()
            .map(|(a, _)| a)
            .filter(|a| *a != me)
            .collect()
    }

    /// Nodes we can currently only reach through a relay, but whose onion address we know.
    ///
    /// The lower address dials first, so two peers do not open redundant circuits at the same
    /// moment. That alone is not enough: if the preferred side's dials keep failing — a peer
    /// whose onion descriptor has not published yet, say — the pair stays relayed forever,
    /// because nobody else is allowed to try. After `relay_fallback` the other side dials too.
    /// A simultaneous dial is harmless now that both links become legs of one multipath.
    pub fn direct_link_candidates(&self) -> Vec<(Addr, String)> {
        let me = self.addr();
        let peers = self.peers.lock().unwrap();
        let routes = self.routes.lock().unwrap();
        let onions = self.onions.lock().unwrap();
        let mut since = self.relayed_since.lock().unwrap();
        let now = Instant::now();

        let mut out = Vec::new();
        for (addr, onion) in onions.iter() {
            if *addr == me || peers.contains_key(addr) {
                since.remove(addr);
                continue;
            }
            let relayed = routes.lookup(addr).map(|r| r.metric > 1).unwrap_or(false);
            if !relayed {
                since.remove(addr);
                continue;
            }
            let first_seen = *since.entry(*addr).or_insert(now);
            let preferred = me[..] < addr[..];
            if preferred || now.duration_since(first_seen) >= self.relay_fallback {
                out.push((*addr, onion.clone()));
            }
        }
        out
    }

    #[cfg(test)]
    fn set_relay_fallback(&mut self, d: Duration) {
        self.relay_fallback = d;
    }

    pub fn install_route(&self, dest: Addr, next_hop: Addr, metric: u16) -> bool {
        self.routes.lock().unwrap().update(dest, next_hop, metric)
    }

    pub fn route_count(&self) -> usize {
        self.routes.lock().unwrap().len()
    }

    #[cfg(feature = "tor")]
    pub(crate) fn note_link_cost(&self, peer: Addr, millis: u64) {
        self.routes.lock().unwrap().note_cost(peer, millis);
    }

    #[cfg(feature = "tor")]
    pub(crate) fn has_route(&self, dest: &Addr) -> bool {
        self.routes.lock().unwrap().next_hop(dest).is_some()
    }

    fn peer_down(&self, peer: &Addr) {
        self.peers.lock().unwrap().remove(peer);
        self.routes.lock().unwrap().withdraw_via(peer);
    }

    // A plain Data frame is valid only on the direct authenticated link between its
    // two endpoints. A route announcement never authorizes plaintext on another hop.
    fn handle_data(&self, peer: Addr, pkt: Vec<u8>) -> Option<(Addr, usize)> {
        let hdr = parse_ipv6(&pkt).ok()?;
        if hdr.src != peer
            || hdr.dst != self.addr()
            || pkt.len() != crate::packet::IPV6_HEADER_LEN + hdr.payload_len as usize
        {
            self.dropped_spoofed.fetch_add(1, Ordering::Relaxed);
            return None;
        }
        let body = crate::packet::IPV6_HEADER_LEN;
        if hdr.next_header == crate::packet::NO_NEXT_HEADER
            && pkt.len() == body + 17
            && pkt[body] == crate::packet::PONG
            && self
                .routes
                .lock()
                .unwrap()
                .finish_sample(peer, &pkt[body + 1..])
        {
            return None;
        }
        let delivered = (peer, pkt.len());
        self.delivered.fetch_add(1, Ordering::Relaxed);
        match self.delivery {
            Delivery::Local => {
                let _ = self.inbox.send(pkt);
            }
            Delivery::PingReply => {
                let body = crate::packet::IPV6_HEADER_LEN;
                // The next_header gate is load-bearing. Without it this also matches any TCP
                // segment whose source port has high byte 0x01 -- 443 among them -- and
                // reflects the SYN-ACK instead of delivering it, so HTTPS over a TUN can
                // never connect.
                if hdr.next_header == crate::packet::NO_NEXT_HEADER
                    && pkt.len() > body
                    && pkt[body] == crate::packet::PING
                {
                    let mut reply = pkt;
                    reply[8..24].copy_from_slice(&hdr.dst);
                    reply[24..40].copy_from_slice(&hdr.src);
                    reply[7] = 64;
                    reply[body] = crate::packet::PONG;
                    let _ = self.send_to(hdr.src, reply);
                } else {
                    let _ = self.inbox.send(pkt);
                }
            }
            Delivery::Echo => {
                // reflect back to the sender
                let mut reply = pkt;
                reply[8..24].copy_from_slice(&hdr.dst);
                reply[24..40].copy_from_slice(&hdr.src);
                reply[7] = 64; // restore hop limit for the return trip
                let _ = self.send_to(hdr.src, reply);
            }
        }
        Some(delivered)
    }

    fn handle_routed(&self, peer: Addr, mut frame: Vec<u8>) -> Option<(Addr, usize)> {
        let h = Header::parse(&frame)?;
        if h.src == self.addr()
            || h.dst == h.src
            || (peer != h.src && !self.routes.lock().unwrap().valid_reverse(&h.src, peer))
        {
            self.dropped_spoofed.fetch_add(1, Ordering::Relaxed);
            return None;
        }
        if h.dst != self.addr() {
            if !h.forward(&mut frame) {
                self.dropped_hop_limit.fetch_add(1, Ordering::Relaxed);
                return None;
            }
            // This path never opens or re-encodes the inner packet.
            match self
                .writer(h.dst)
                .and_then(|(_, w)| w.send_frame(FrameType::Routed, &frame))
            {
                Ok(()) if h.kind == PACKET => {
                    self.forwarded.fetch_add(1, Ordering::Relaxed);
                }
                Ok(()) => {}
                Err(_) => {
                    self.dropped_no_route.fetch_add(1, Ordering::Relaxed);
                }
            }
            return None;
        }
        let outcome = self.endpoints.lock().unwrap().receive(&self.id, &h, &frame);
        let Ok(outcome) = outcome else {
            self.dropped_spoofed.fetch_add(1, Ordering::Relaxed);
            return None;
        };
        // Never call a sink with a route or encryption lock held. A local test sink
        // can synchronously return the next leg of the handshake.
        for bytes in outcome.send {
            self.select_writer(
                h.src,
                Header::parse(&bytes).is_some_and(|h| h.kind == PACKET),
            )
            .ok()?
            .1
            .send_frame(FrameType::Routed, &bytes)
            .ok()?;
        }
        outcome.deliver.and_then(|pkt| self.handle_data(h.src, pkt))
    }

    fn writer(&self, dest: Addr) -> io::Result<(Addr, Arc<dyn PeerSink>)> {
        self.select_writer(dest, true)
    }

    fn select_writer(&self, dest: Addr, pin: bool) -> io::Result<(Addr, Arc<dyn PeerSink>)> {
        let next = {
            let mut routes = self.routes.lock().unwrap();
            if pin {
                routes.egress(&dest)
            } else {
                routes.next_hop(&dest)
            }
        }
        .ok_or_else(|| io::Error::new(io::ErrorKind::NotFound, "no route"))?;
        let sink = self
            .peers
            .lock()
            .unwrap()
            .get(&next)
            .cloned()
            .ok_or_else(|| io::Error::new(io::ErrorKind::NotConnected, "peer gone"))?;
        Ok((next, sink))
    }

    /// Authenticate the selected port-forward destination during listener setup.
    /// No application packet or port number is sent until a socket actually connects.
    pub(crate) fn prepare_stream(&self, dest: Addr) -> io::Result<bool> {
        let (next, writer) = self.select_writer(dest, false)?;
        if next == dest {
            return Ok(true);
        }
        let (ready, hello) = self.endpoints.lock().unwrap().prepare(&self.id, dest)?;
        if let Some(frame) = hello {
            writer.send_frame(FrameType::Routed, &frame)?;
        }
        Ok(ready)
    }

    // Use the existing endpoint session only. Echoes never open a circuit,
    // contain a URL or hold up the first request. The reply is authenticated
    // before its one-use random token is checked in handle_data.
    pub(crate) fn sample_paths(&self, dest: Addr) {
        let probes = self.routes.lock().unwrap().begin_samples(dest);
        for (hop, token) in probes {
            let sink = self.peers.lock().unwrap().get(&hop).cloned();
            let Some(sink) = sink else { continue };
            let mut body = [crate::packet::PING; 17];
            body[1..].copy_from_slice(&token);
            let packet = crate::packet::build_ipv6(self.addr(), dest, &body);
            let frame = self
                .endpoints
                .lock()
                .unwrap()
                .seal_active(self.addr(), dest, &packet);
            if let Ok(frame) = frame {
                let _ = sink.send_frame(FrameType::Routed, &frame);
            }
        }
    }

    pub(crate) fn flow_backlogged(&self, dest: Addr, id: u32) -> bool {
        self.select_writer(dest, false)
            .is_ok_and(|(_, sink)| sink.flow_backlogged(dest, id))
    }

    #[cfg(feature = "tor")]
    pub(crate) fn stream_backlogged(&self, dest: Addr) -> bool {
        self.writer(dest)
            .is_ok_and(|(_, sink)| sink.stream_backlogged())
    }

    /// Submit a locally originated packet. A new indirect route queues bounded traffic
    /// while the endpoints authenticate. Success means accepted, not delivered.
    pub fn send_to(&self, dest: Addr, pkt: Vec<u8>) -> io::Result<()> {
        let hdr = parse_ipv6(&pkt)
            .map_err(|_| io::Error::new(io::ErrorKind::InvalidInput, "invalid IPv6 packet"))?;
        if hdr.src != self.addr()
            || hdr.dst != dest
            || hdr.hop_limit == 0
            || pkt.len() != crate::packet::IPV6_HEADER_LEN + hdr.payload_len as usize
        {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "invalid mesh endpoints",
            ));
        }
        let (next, writer) = self.writer(dest)?;
        let flow = if hdr.next_header == crate::packet::NO_NEXT_HEADER {
            crate::forward::flow(&pkt[crate::packet::IPV6_HEADER_LEN..])
        } else {
            None
        };
        let dispatch = |kind, bytes: &[u8]| match flow {
            Some((id, close)) => writer.send_stream(kind, bytes, dest, id, close),
            None => writer.send_frame(kind, bytes),
        };
        if next == dest {
            return dispatch(FrameType::Data, &pkt);
        }
        let frames = self.endpoints.lock().unwrap().send(&self.id, dest, pkt)?;
        for frame in frames {
            if Header::parse(&frame).is_some_and(|h| h.kind == PACKET) {
                dispatch(FrameType::Routed, &frame)?;
            } else {
                writer.send_frame(FrameType::Routed, &frame)?;
            }
        }
        Ok(())
    }

    /// Distance-vector announcements: a list of (destination, metric) pairs.
    fn handle_announce(&self, from: Addr, payload: &[u8]) {
        const WIDTH: usize = ADDR_LEN + 2;
        // A real announcement begins with the sender's own distance-one entry.
        // Never withdraw routes on an empty or truncated snapshot.
        if payload.len() < WIDTH
            || payload.len() % WIDTH != 0
            || payload[..ADDR_LEN] != from
            || payload[ADDR_LEN..WIDTH] != 1u16.to_be_bytes()
        {
            return;
        }
        let mut routes = self.routes.lock().unwrap();
        let mut seen = std::collections::HashSet::new();
        for chunk in payload.chunks_exact(WIDTH) {
            let mut dest = [0u8; ADDR_LEN];
            dest.copy_from_slice(&chunk[..ADDR_LEN]);
            let metric = u16::from_be_bytes([chunk[ADDR_LEN], chunk[ADDR_LEN + 1]]);
            if dest == self.addr() || metric == 0 || (metric == 1) != (dest == from) {
                continue; // never route to ourselves through a peer
            }
            routes.update(dest, from, metric);
            seen.insert(dest);
        }
        routes.reconcile(from, &seen);
    }

    /// Send our routing table to every peer, metrics incremented.
    pub fn announce(&self) {
        self.endpoints.lock().unwrap().expire();
        let announced: Vec<_> = {
            let mut routes = self.routes.lock().unwrap();
            routes.expire();
            routes
                .announcements()
                .into_iter()
                .map(|(dest, metric)| (dest, metric, routes.next_hop(&dest)))
                .collect()
        };
        let peers: Vec<_> = self
            .peers
            .lock()
            .unwrap()
            .iter()
            .map(|(peer, sink)| (*peer, sink.clone()))
            .collect();
        for (peer, p) in peers {
            let mut payload = Vec::new();
            payload.extend_from_slice(&self.addr());
            payload.extend_from_slice(&1u16.to_be_bytes());
            for (dest, metric, next) in &announced {
                // Don't reflect an advertised route back to the peer we learned it from.
                if *next != Some(peer) {
                    payload.extend_from_slice(dest);
                    payload.extend_from_slice(&metric.to_be_bytes());
                }
            }
            let _ = p.send_frame(FrameType::RouteAnnounce, &payload);
        }
    }
}

/// Connect two nodes over a real TCP socket with a real handshake.
pub fn connect_nodes(a: &Arc<MeshNode>, b: &Arc<MeshNode>) -> io::Result<()> {
    connect_loopback(a, b, |_| {})
}

#[cfg(test)]
pub(crate) fn connect_nodes_fast(a: &Arc<MeshNode>, b: &Arc<MeshNode>) -> io::Result<()> {
    connect_loopback(a, b, Link::approve_fast_in_lab)
}

fn connect_loopback(
    a: &Arc<MeshNode>,
    b: &Arc<MeshNode>,
    configure: fn(&Link<TcpStream>),
) -> io::Result<()> {
    use std::net::TcpListener;
    let listener = TcpListener::bind("127.0.0.1:0")?;
    let addr = listener.local_addr()?;

    let b2 = Arc::clone(b);
    let accepting = std::thread::spawn(move || -> io::Result<()> {
        let (sock, _) = listener.accept()?;
        sock.set_nodelay(true)?;
        let link = Link::accept(sock, &b2.id, b2.id.network())?;
        configure(&link);
        b2.attach(link)?;
        Ok(())
    });

    let sock = TcpStream::connect(addr)?;
    sock.set_nodelay(true)?;
    let link = Link::initiate(sock, &a.id, a.id.network())?;
    configure(&link);
    a.attach(link)?;
    accepting
        .join()
        .map_err(|_| io::Error::other("accept panicked"))??;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::packet::build_ipv6;

    /// A -- B -- C where B relays but is neither source nor destination.
    /// Delivers straight into the target node, standing in for a link without any I/O.
    struct DirectSink {
        target: Mutex<Option<Arc<MeshNode>>>,
        from: Addr,
    }

    impl PeerSink for DirectSink {
        fn send_frame(&self, t: FrameType, payload: &[u8]) -> io::Result<()> {
            let target = self.target.lock().unwrap().clone();
            match target {
                Some(n) => {
                    n.handle_inbound(self.from, t, payload.to_vec());
                    Ok(())
                }
                None => Err(io::Error::new(io::ErrorKind::NotConnected, "no target")),
            }
        }
    }

    fn wire(a: &Arc<MeshNode>, b: &Arc<MeshNode>) {
        a.attach_sink(
            b.addr(),
            Arc::new(DirectSink {
                target: Mutex::new(Some(Arc::clone(b))),
                from: a.addr(),
            }),
        );
        b.attach_sink(
            a.addr(),
            Arc::new(DirectSink {
                target: Mutex::new(Some(Arc::clone(a))),
                from: b.addr(),
            }),
        );
    }

    /// The seam the Tor path uses: peers registered as sinks, frames delivered by
    /// `handle_inbound`, and a ping routed across a relay that is neither end.
    #[test]
    fn sink_attached_nodes_route_a_ping_across_a_relay() {
        let (a, a_rx) = MeshNode::new(Identity::from_seed([61u8; 32]), Delivery::PingReply);
        let (b, _b_rx) = MeshNode::new(Identity::from_seed([62u8; 32]), Delivery::PingReply);
        let (c, _c_rx) = MeshNode::new(Identity::from_seed([63u8; 32]), Delivery::PingReply);

        wire(&a, &b);
        wire(&b, &c);

        // B tells its peers what it can reach, so A learns C via B and C learns A via B.
        b.announce();

        assert!(
            a.reachable().contains(&c.addr()),
            "A should have learned a route to C from B's announcement"
        );

        let mut body = vec![0u8; 64];
        body[0] = crate::packet::PING;
        let pkt = crate::packet::build_ipv6(a.addr(), c.addr(), &body);
        a.send_to(c.addr(), pkt).expect("A can route to C");

        let reply = a_rx
            .recv_timeout(Duration::from_secs(2))
            .expect("A must receive C's pong");
        assert_eq!(
            reply[crate::packet::IPV6_HEADER_LEN],
            crate::packet::PONG,
            "reply must be a pong"
        );
        assert!(
            b.forwarded.load(Ordering::Relaxed) >= 2,
            "B must have relayed both directions, saw {}",
            b.forwarded.load(Ordering::Relaxed)
        );
        assert_eq!(
            b.delivered.load(Ordering::Relaxed),
            0,
            "B is never the destination"
        );
    }

    #[test]
    fn encrypted_route_samples_do_not_reach_application_inboxes() {
        let (a, rx) = MeshNode::new(Identity::from_seed([44; 32]), Delivery::PingReply);
        let (b, rb) = MeshNode::new(Identity::from_seed([45; 32]), Delivery::PingReply);
        let (c, rc) = MeshNode::new(Identity::from_seed([46; 32]), Delivery::PingReply);
        wire(&a, &b);
        wire(&b, &c);
        b.announce();
        a.set_gossip(false);
        a.prepare_stream(c.addr()).unwrap();
        assert!(a.prepare_stream(c.addr()).unwrap());
        a.sample_paths(c.addr());
        a.sample_paths(c.addr());
        assert_eq!(b.forwarded.load(Ordering::Relaxed), 2);
        assert!(rx.try_recv().is_err() && rb.try_recv().is_err() && rc.try_recv().is_err());
        assert!(a.directory().is_empty());
    }

    #[test]
    fn ping_reply_does_not_answer_ordinary_traffic() {
        let (a, _ax) = MeshNode::new(Identity::from_seed([64u8; 32]), Delivery::PingReply);
        let (b, b_rx) = MeshNode::new(Identity::from_seed([65u8; 32]), Delivery::PingReply);
        wire(&a, &b);

        // No PING marker, so B must deliver locally rather than bounce it back.
        let pkt = crate::packet::build_ipv6(a.addr(), b.addr(), b"ordinary payload");
        a.send_to(b.addr(), pkt).unwrap();

        let got = b_rx
            .recv_timeout(Duration::from_secs(2))
            .expect("B delivers non-ping traffic locally");
        assert_eq!(&got[crate::packet::IPV6_HEADER_LEN..], b"ordinary payload");
        assert_eq!(
            a.delivered.load(Ordering::Relaxed),
            0,
            "A must not receive a reply it never asked for"
        );
    }

    #[test]
    fn packet_transits_an_intermediate_node() {
        let (a, a_rx) = MeshNode::new(Identity::from_seed([1u8; 32]), Delivery::Local);
        let (b, _b_rx) = MeshNode::new(Identity::from_seed([2u8; 32]), Delivery::Local);
        let (c, c_rx) = MeshNode::new(Identity::from_seed([3u8; 32]), Delivery::Local);

        connect_nodes(&a, &b).unwrap();
        connect_nodes(&b, &c).unwrap();

        // A can only reach C through B.
        assert!(a.install_route(c.addr(), b.addr(), 2));
        assert!(c.install_route(a.addr(), b.addr(), 2));

        let pkt = build_ipv6(a.addr(), c.addr(), b"through the middle");
        a.send_to(c.addr(), pkt.clone()).unwrap();

        let got = c_rx
            .recv_timeout(Duration::from_secs(5))
            .expect("C must receive via B");
        assert_eq!(&got[40..], b"through the middle");
        // C can receive the packet before B returns from sending it and
        // records the successful forward. Still require exactly one relay.
        let deadline = Instant::now() + Duration::from_secs(2);
        while b.forwarded.load(Ordering::Relaxed) == 0 && Instant::now() < deadline {
            std::thread::sleep(Duration::from_millis(5));
        }
        assert_eq!(
            b.forwarded.load(Ordering::Relaxed),
            1,
            "B must have relayed exactly one packet"
        );
        assert_eq!(
            b.delivered.load(Ordering::Relaxed),
            0,
            "B is not the destination"
        );
        // hop limit must have been decremented in transit
        assert_eq!(got[7], 63, "relay must decrement the hop limit");
        drop(a_rx);
    }

    #[test]
    fn relay_drops_packet_with_no_route() {
        let (a, _ax) = MeshNode::new(Identity::from_seed([4u8; 32]), Delivery::Local);
        let (b, _bx) = MeshNode::new(Identity::from_seed([5u8; 32]), Delivery::Local);
        connect_nodes(&a, &b).unwrap();

        let unknown = [0xfdu8; ADDR_LEN];
        a.install_route(unknown, b.addr(), 2);
        let pkt = build_ipv6(a.addr(), unknown, b"nowhere");
        a.send_to(unknown, pkt).unwrap();

        std::thread::sleep(Duration::from_millis(300));
        assert_eq!(
            b.dropped_no_route.load(Ordering::Relaxed),
            1,
            "B has no route onward"
        );
        assert_eq!(b.forwarded.load(Ordering::Relaxed), 0);
    }

    #[test]
    fn hop_limit_stops_a_routing_loop() {
        // Two relays pointing at each other for the same destination.
        let (a, _ax) = MeshNode::new(Identity::from_seed([6u8; 32]), Delivery::Local);
        let (b, _bx) = MeshNode::new(Identity::from_seed([7u8; 32]), Delivery::Local);
        connect_nodes(&a, &b).unwrap();

        let ghost = [0xfeu8; ADDR_LEN];
        a.install_route(ghost, b.addr(), 2);
        b.install_route(ghost, a.addr(), 2);
        // The source has to be a third party each relay believes it reaches through the other,
        // or the source check ends the loop on the first bounce -- a packet claiming to come
        // from A is refused by A -- and the hop limit is never what stops it.
        let origin = [0xf1u8; ADDR_LEN];
        a.install_route(origin, b.addr(), 2);
        b.install_route(origin, a.addr(), 2);

        // Inject an opaque transit frame as a relay would receive it. Local send_to
        // must reject a forged source even when a route happens to point at that peer.
        let mut frame = vec![0u8; 50 + 8 + 40 + 16];
        frame[..16].copy_from_slice(&origin);
        frame[16..32].copy_from_slice(&ghost);
        frame[32] = 8;
        frame[33] = PACKET;
        a.handle_inbound(b.addr(), FrameType::Routed, frame);

        // Each relay now waits for its next protected transmission slot.
        let deadline = std::time::Instant::now() + Duration::from_secs(3);
        while a.dropped_hop_limit.load(Ordering::Relaxed) == 0
            && b.dropped_hop_limit.load(Ordering::Relaxed) == 0
            && std::time::Instant::now() < deadline
        {
            std::thread::sleep(Duration::from_millis(10));
        }
        let total_dropped = a.dropped_hop_limit.load(Ordering::Relaxed)
            + b.dropped_hop_limit.load(Ordering::Relaxed);
        assert_eq!(total_dropped, 1, "exactly one node must finally drop it");
        let hops = a.forwarded.load(Ordering::Relaxed) + b.forwarded.load(Ordering::Relaxed);
        assert!(
            hops <= 8,
            "loop must terminate within the hop limit, saw {hops}"
        );
    }

    /// The lower address dials first, so the higher one must not open a redundant circuit
    /// immediately -- but it must stop deferring if the preferred side never succeeds.
    #[test]
    fn the_non_preferred_side_takes_over_a_stalled_upgrade() {
        let low = [0x01u8; ADDR_LEN];
        let high = [0xf0u8; ADDR_LEN];

        // This node is the HIGHER address, so it defers to `low`.
        let mut id_seed = [0u8; 32];
        id_seed[0] = 9;
        let (node, _rx) = MeshNode::new(Identity::from_seed(id_seed), Delivery::Local);
        let mut node = Arc::try_unwrap(node).ok().expect("sole owner");
        node.set_relay_fallback(Duration::from_millis(120));
        let node = Arc::new(node);

        let me = node.addr();
        assert!(
            me[..] > low[..],
            "test needs this node to be the non-preferred side"
        );

        // Known onion, reachable only via a relay.
        node.handle_directory(&crate::packet::encode_directory(&[(
            low,
            "aaa.onion".into(),
        )]));
        node.install_route(low, high, 2);

        assert!(
            node.direct_link_candidates().is_empty(),
            "must defer to the lower address at first"
        );

        std::thread::sleep(Duration::from_millis(200));
        let after: Vec<_> = node
            .direct_link_candidates()
            .into_iter()
            .map(|(a, _)| a)
            .collect();
        assert_eq!(
            after,
            vec![low],
            "must take over once the preferred side has had its chance"
        );
    }

    #[test]
    fn a_direct_peer_is_never_a_candidate() {
        let (node, _rx) = MeshNode::new(Identity::from_seed([7u8; 32]), Delivery::Local);
        let peer = [0xffu8; ADDR_LEN];
        node.handle_directory(&crate::packet::encode_directory(&[(
            peer,
            "b.onion".into(),
        )]));
        node.install_route(peer, peer, 1); // metric 1 == already direct
        assert!(
            node.direct_link_candidates().is_empty(),
            "a direct peer must not be dialled again"
        );
    }

    #[test]
    fn a_full_snapshot_withdraws_only_the_departed_route_and_preserves_alternates() {
        let (a, _) = MeshNode::new(Identity::from_seed([1; 32]), Delivery::Local);
        let (hub, _) = MeshNode::new(Identity::from_seed([2; 32]), Delivery::Local);
        let (b, _) = MeshNode::new(Identity::from_seed([3; 32]), Delivery::Local);
        wire(&a, &hub);
        wire(&hub, &b);
        hub.announce();
        assert!(a.reachable().contains(&b.addr()));
        a.handle_announce(hub.addr(), &hub.addr());
        assert!(a.reachable().contains(&b.addr()));
        let spare = [71; 16];
        let remote = [72; 16];
        a.install_route(remote, hub.addr(), 2);
        a.install_route(remote, spare, 2);
        hub.detach(&b.addr());
        hub.announce();
        assert!(!a.reachable().contains(&b.addr()));
        assert!(a.reachable().contains(&hub.addr()));
        assert_eq!(a.routes.lock().unwrap().next_hop(&remote), Some(spare));
    }

    #[test]
    fn routes_propagate_by_announcement() {
        let (a, _ax) = MeshNode::new(Identity::from_seed([8u8; 32]), Delivery::Local);
        let (b, _bx) = MeshNode::new(Identity::from_seed([9u8; 32]), Delivery::Local);
        let (c, _cx) = MeshNode::new(Identity::from_seed([10u8; 32]), Delivery::Local);
        connect_nodes(&a, &b).unwrap();
        connect_nodes(&b, &c).unwrap();

        // A starts knowing only B. After B announces, A must learn C via B.
        assert!(a.routes.lock().unwrap().lookup(&c.addr()).is_none());
        b.announce();
        std::thread::sleep(Duration::from_millis(300));

        let r = a.routes.lock().unwrap().lookup(&c.addr()).cloned();
        let r = r.expect("A should have learned a route to C from B's announcement");
        assert_eq!(r.next_hop, b.addr(), "route to C must point at B");
    }

    /// A forwarded TCP segment must reach the host even when its source port happens to begin
    /// with a byte that means something to meshtor.
    ///
    /// Payload byte 0 is the marker slot for PING/STREAM/GAME, but on a real TCP segment it is
    /// the HIGH BYTE OF THE SOURCE PORT. Port 443 is 0x01BB, so an inbound HTTPS SYN-ACK used to
    /// be read as a PING and reflected to the sender instead of delivered -- HTTPS over a TUN
    /// could never establish. `next_header` is what separates a minted payload from a carried
    /// one, and every marker check has to consult it.
    #[test]
    fn a_tcp_segment_is_never_mistaken_for_a_mesh_marker() {
        use crate::packet::{NO_NEXT_HEADER, PING, PONG};

        let (node, inbox) = MeshNode::new(Identity::from_seed([91u8; 32]), Delivery::PingReply);
        let peer: crate::Addr = [0x0au8; 16];

        // 443, 993 (IMAPS -> STREAM) and 1024 (-> GAME): every marker byte a real port reaches.
        for port in [443u16, 993, 1024] {
            let mut seg = vec![0u8; 20];
            seg[..2].copy_from_slice(&port.to_be_bytes());
            let mut pkt = crate::packet::build_ipv6(peer, node.addr(), &seg);
            pkt[6] = 6; // TCP, as the kernel would set it
            assert_eq!(
                pkt[crate::packet::IPV6_HEADER_LEN],
                (port >> 8) as u8,
                "the test is only meaningful if byte 40 really is the marker slot"
            );

            node.handle_data(peer, pkt);
            let got = inbox
                .recv_timeout(std::time::Duration::from_secs(2))
                .unwrap_or_else(|_| panic!("a TCP segment from port {port} was swallowed"));
            assert_eq!(
                &got[crate::packet::IPV6_HEADER_LEN..crate::packet::IPV6_HEADER_LEN + 2],
                &port.to_be_bytes(),
                "port {port} was rewritten in flight"
            );
        }

        // The genuine article still works, or the gate has simply broken ping.
        let mut probe = crate::packet::build_ipv6(peer, node.addr(), &[PING, 0, 0, 0]);
        probe[6] = NO_NEXT_HEADER;
        node.handle_data(peer, probe);
        assert!(
            inbox
                .recv_timeout(std::time::Duration::from_millis(300))
                .is_err(),
            "a real PING must be answered, not delivered to the host"
        );
        let _ = PONG;
    }

    #[test]
    fn a_peer_cannot_speak_as_a_mesh_address_it_did_not_authenticate_as() {
        // Every service on top of the mesh decides whose session a payload belongs to by reading
        // the source address out of the header. Nothing else authenticates it, so without this
        // gate one member of a room can put words in another member's mouth.
        let (a, _ax) = MeshNode::new(Identity::from_seed([80u8; 32]), Delivery::Local);
        let (b, b_rx) = MeshNode::new(Identity::from_seed([81u8; 32]), Delivery::Local);
        wire(&a, &b);

        let stranger = [0x7eu8; ADDR_LEN];
        let forged = build_ipv6(stranger, b.addr(), b"i am somebody else");
        // Delivered as if it came off A's link, which is exactly what A can do.
        b.handle_inbound(a.addr(), FrameType::Data, forged);
        assert!(
            b_rx.recv_timeout(Duration::from_millis(300)).is_err(),
            "a forged source must not be delivered"
        );

        let honest = build_ipv6(a.addr(), b.addr(), b"i am myself");
        b.handle_inbound(a.addr(), FrameType::Data, honest);
        let got = b_rx
            .recv_timeout(Duration::from_secs(2))
            .expect("an honest packet must still arrive");
        assert_eq!(&got[crate::packet::IPV6_HEADER_LEN..], b"i am myself");
    }

    #[test]
    fn a_relay_may_still_forward_a_third_partys_packet() {
        // The gate must not break routing: a relay legitimately hands on packets whose source is
        // neither itself nor the relay that passed them along.
        let (a, _ax) = MeshNode::new(Identity::from_seed([82u8; 32]), Delivery::Local);
        let (b, _bx) = MeshNode::new(Identity::from_seed([83u8; 32]), Delivery::Local);
        let (c, c_rx) = MeshNode::new(Identity::from_seed([84u8; 32]), Delivery::Local);
        wire(&a, &b);
        wire(&b, &c);
        // C learns that A is reached through B, which is what makes B a plausible bearer of A's
        // packets.
        b.announce();

        // Even the currently selected next hop cannot inject bare transit data.
        let plain = build_ipv6(a.addr(), c.addr(), b"forged");
        assert!(b
            .route_inbound(a.addr(), FrameType::Data, plain.clone())
            .is_none());
        assert!(c
            .route_inbound(b.addr(), FrameType::Data, plain.clone())
            .is_none());
        assert!(b.send_to(c.addr(), plain).is_err());
        assert!(c_rx.try_recv().is_err());
        assert_eq!(b.forwarded.load(Ordering::Relaxed), 0);
        assert_eq!(b.delivered.load(Ordering::Relaxed), 0);
        let pkt = build_ipv6(a.addr(), c.addr(), b"through the middle");
        a.send_to(c.addr(), pkt).unwrap();
        let got = c_rx
            .recv_timeout(Duration::from_secs(2))
            .expect("a relayed packet must survive the source check");
        assert_eq!(
            &got[crate::packet::IPV6_HEADER_LEN..],
            b"through the middle"
        );
        assert_eq!(c.dropped_spoofed.load(Ordering::Relaxed), 1);
        assert_eq!(b.forwarded.load(Ordering::Relaxed), 1);
        assert_eq!(b.delivered.load(Ordering::Relaxed), 0);
    }

    #[test]
    fn a_spoofed_packet_is_counted_rather_than_silently_vanishing() {
        let (a, _ax) = MeshNode::new(Identity::from_seed([85u8; 32]), Delivery::Local);
        let (b, _bx) = MeshNode::new(Identity::from_seed([86u8; 32]), Delivery::Local);
        wire(&a, &b);
        for n in 1..=3u8 {
            let forged = build_ipv6([n; ADDR_LEN], b.addr(), b"x");
            b.handle_inbound(a.addr(), FrameType::Data, forged);
        }
        assert_eq!(
            b.dropped_spoofed.load(Ordering::Relaxed),
            3,
            "a drop nobody can see is a drop nobody can debug"
        );
    }

    #[test]
    fn gossip_off_means_a_member_learns_no_other_members_onion_address() {
        let (a, _ax) = MeshNode::new(Identity::from_seed([87u8; 32]), Delivery::Local);
        let (b, _bx) = MeshNode::new(Identity::from_seed([88u8; 32]), Delivery::Local);
        wire(&a, &b);
        a.set_own_onion("hub.onion".into());
        a.handle_directory(&crate::packet::encode_directory(&[(
            [0x22u8; ADDR_LEN],
            "someone-else.onion".into(),
        )]));
        a.set_gossip(false);
        a.broadcast_directory();
        assert!(
            b.onion_for(&[0x22u8; ADDR_LEN]).is_none() && b.onion_for(&a.addr()).is_none(),
            "a host with gossip off must publish nothing at all"
        );
    }

    #[test]
    fn gossip_off_also_refuses_a_directory_frame_it_did_not_ask_for() {
        // Half a gate is no gate: a node that stops sending but keeps filing away what arrives
        // still accumulates a map of the network.
        let (a, _ax) = MeshNode::new(Identity::from_seed([89u8; 32]), Delivery::Local);
        a.set_gossip(false);
        a.handle_directory(&crate::packet::encode_directory(&[(
            [0x33u8; ADDR_LEN],
            "unsolicited.onion".into(),
        )]));
        assert!(a.onion_for(&[0x33u8; ADDR_LEN]).is_none());
    }

    #[test]
    fn gossip_defaults_on_so_existing_networks_are_untouched() {
        let (a, _ax) = MeshNode::new(Identity::from_seed([90u8; 32]), Delivery::Local);
        let (b, _bx) = MeshNode::new(Identity::from_seed([92u8; 32]), Delivery::Local);
        wire(&a, &b);
        assert!(
            a.gossip(),
            "the directory must stay on unless someone turns it off"
        );
        a.set_own_onion("hub.onion".into());
        a.broadcast_directory();
        assert_eq!(b.onion_for(&a.addr()).as_deref(), Some("hub.onion"));
    }
}
