//! TCP port forwarding over the mesh, for hosts that cannot open a TUN.
//!
//! Creating a TUN needs CAP_NET_ADMIN. Joining the mesh does not. This carries a TCP stream
//! inside ordinary mesh packets instead, the way `ssh -L` does, so an unprivileged user can
//! reach a service on a peer with no interface, no route, and no setcap.
//!
//! The stream marker and data are inside the encrypted endpoint packet. An intermediate
//! node sees only a routed envelope.
//!
//!   [IPv6 header][STREAM][stream id: u32][op: u8][bytes...]
//!
//! Stream ids are chosen by whichever side opens, and keyed by (peer, id) on both, so two peers
//! picking the same number cannot collide.

use std::collections::HashMap;
use std::io::{self, Read, Write};
use std::net::{Ipv6Addr, Shutdown, SocketAddr, TcpListener, TcpStream};
use std::sync::atomic::{AtomicU32, Ordering};
use std::sync::mpsc::{sync_channel, Receiver, SyncSender};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use crate::node::MeshNode;
use crate::packet::{build_ipv6, parse_ipv6, IPV6_HEADER_LEN, STREAM};
use crate::Addr;

pub const OP_OPEN: u8 = 0;
pub const OP_DATA: u8 = 1;
pub const OP_CLOSE: u8 = 2;

/// This userspace stream never traverses the TUN. Bound the largest read by the
/// encrypted frame size, and forward short reads immediately without waiting to fill it.
const CHUNK: usize = 16 * 1024;
const HDR: usize = 6; // STREAM + u32 id + op
const _: () = assert!(IPV6_HEADER_LEN + HDR + CHUNK <= crate::endpoint::MAX_PACKET);

// Both hops need a whole authenticated frame before they can process it.
// Let a receiver open the first KiB without waiting for a full bulk frame.
// "idle" measures time already spent reading. This never delays a write.
fn split_read(data: &[u8], first: bool, idle: Duration) -> (&[u8], &[u8]) {
    let head = if first || idle >= Duration::from_millis(80) {
        data.len().min(1024)
    } else {
        data.len()
    };
    data.split_at(head)
}

fn encode(id: u32, op: u8, data: &[u8]) -> Vec<u8> {
    let mut v = Vec::with_capacity(HDR + data.len());
    v.push(STREAM);
    v.extend_from_slice(&id.to_be_bytes());
    v.push(op);
    v.extend_from_slice(data);
    v
}

fn decode(body: &[u8]) -> Option<(u32, u8, &[u8])> {
    if body.len() < HDR || body[0] != STREAM {
        return None;
    }
    let id = u32::from_be_bytes(body[1..5].try_into().ok()?);
    Some((id, body[5], &body[HDR..]))
}

pub(crate) fn flow(body: &[u8]) -> Option<(u32, bool)> {
    let (id, op, _) = decode(body)?;
    matches!(op, OP_OPEN | OP_DATA | OP_CLOSE).then_some((id, op == OP_CLOSE))
}

// The common inbox never connects to a service or blocks on a socket write.
// A resource keeps its own FIFO. Slow readers cannot stall HTML or styles on
// other streams. The live worker count includes already-closing connections.
const MAX_WORKERS: u32 = 96;
const DEPTH: usize = 256;
const PENDING_BYTES: u32 = 32 * 1024 * 1024;
struct Block(Vec<u8>, Arc<AtomicU32>);
impl Block {
    fn reserve(data: &[u8], used: &Arc<AtomicU32>) -> Option<Self> {
        if data.len() > CHUNK {
            return None;
        }
        used.fetch_update(Ordering::Relaxed, Ordering::Relaxed, |n| {
            n.checked_add(data.len() as u32)
                .filter(|&v| v <= PENDING_BYTES)
        })
        .ok()?;
        Some(Self(data.to_vec(), used.clone()))
    }
}
impl Drop for Block {
    fn drop(&mut self) {
        self.1.fetch_sub(self.0.len() as u32, Ordering::Relaxed);
    }
}

type Queue = Arc<SyncSender<Block>>;
type Streams = Mutex<HashMap<(Addr, u32), Queue>>;
struct Slot(Arc<AtomicU32>);
impl Drop for Slot {
    fn drop(&mut self) {
        self.0.fetch_sub(1, Ordering::Relaxed);
    }
}
struct Lane {
    owner: std::sync::Weak<SyncSender<Block>>,
    rx: Receiver<Block>,
    slot: Arc<Slot>,
}

pub struct Forwarder {
    node: Arc<MeshNode>,
    streams: Streams,
    workers: Arc<AtomicU32>,
    pending: Arc<AtomicU32>,
    next_id: AtomicU32,
    /// Ports a peer is permitted to reach on this host. Empty means none, which is the default:
    /// joining a mesh must not hand every member the loopback interface.
    allowed: Vec<u16>,
}

impl Forwarder {
    pub fn new(node: Arc<MeshNode>, allowed: Vec<u16>) -> Arc<Self> {
        Arc::new(Forwarder {
            node,
            streams: Mutex::new(HashMap::new()),
            workers: Arc::new(AtomicU32::new(0)),
            pending: Arc::new(AtomicU32::new(0)),
            next_id: AtomicU32::new(1),
            allowed,
        })
    }

    fn send(&self, peer: Addr, id: u32, op: u8, data: &[u8]) -> io::Result<()> {
        let pkt = build_ipv6(self.node.addr(), peer, &encode(id, op, data));
        self.node.send_to(peer, pkt)
    }

    // The listener holds no routing locks while waiting for confirmation.
    pub(crate) fn ready(&self, peer: Addr) -> bool {
        let start = Instant::now();
        while start.elapsed() < Duration::from_secs(45) {
            match self.node.prepare_stream(peer) {
                Ok(true) => return true,
                Ok(false) => {}
                Err(e) if e.kind() == io::ErrorKind::NotFound => {}
                Err(_) => return false,
            }
            std::thread::sleep(Duration::from_millis(25));
        }
        false
    }

    pub(crate) fn warm(&self, peer: Addr) {
        if self.ready(peer) {
            self.node.sample_paths(peer);
        }
    }

    fn reserve(&self, peer: Addr, id: u32) -> io::Result<Lane> {
        let mut streams = self.streams.lock().unwrap();
        if streams.contains_key(&(peer, id)) {
            return Err(io::Error::new(
                io::ErrorKind::AlreadyExists,
                "duplicate stream",
            ));
        }
        self.workers
            .fetch_update(Ordering::Relaxed, Ordering::Relaxed, |n| {
                (n < MAX_WORKERS).then_some(n + 1)
            })
            .map_err(|_| io::Error::new(io::ErrorKind::WouldBlock, "stream limit"))?;
        let (tx, rx) = sync_channel(DEPTH);
        let tx = Arc::new(tx);
        let owner = Arc::downgrade(&tx);
        streams.insert((peer, id), tx);
        Ok(Lane {
            owner,
            rx,
            slot: Arc::new(Slot(self.workers.clone())),
        })
    }

    fn finished(&self, peer: Addr, id: u32, owner: &std::sync::Weak<SyncSender<Block>>) {
        let mut streams = self.streams.lock().unwrap();
        if streams
            .get(&(peer, id))
            .is_some_and(|q| std::ptr::eq(Arc::as_ptr(q), owner.as_ptr()))
        {
            streams.remove(&(peer, id));
        }
    }

    fn start(
        self: &Arc<Self>,
        peer: Addr,
        id: u32,
        lane: Lane,
        local: Option<TcpStream>,
        port: u16,
    ) {
        let me = Arc::clone(self);
        std::thread::spawn(move || {
            let Lane { owner, rx, slot } = lane;
            let open = || -> io::Result<TcpStream> {
                if let Some(sock) = local {
                    return Ok(sock);
                }
                let limit = Duration::from_secs(3);
                // Try the advertised IPv4 loopback first. On Windows a
                // refused IPv6 attempt can otherwise stall an entire upload.
                TcpStream::connect_timeout(&SocketAddr::from(([127, 0, 0, 1], port)), limit)
                    .or_else(|_| {
                        TcpStream::connect_timeout(
                            &SocketAddr::from((Ipv6Addr::LOCALHOST, port)),
                            limit,
                        )
                    })
            };
            let Ok(mut socket) = open() else {
                me.finished(peer, id, &owner);
                let _ = me.send(peer, id, OP_CLOSE, &[]);
                return;
            };
            let _ = socket.set_nodelay(true);
            let _ = socket.set_write_timeout(Some(Duration::from_secs(30)));
            let Ok(read) = socket.try_clone() else {
                me.finished(peer, id, &owner);
                let _ = me.send(peer, id, OP_CLOSE, &[]);
                return;
            };
            me.pump_socket(read, peer, id, owner, slot.clone());
            // On an orderly OP_CLOSE the sender disappears. Finish the queued
            // bytes before shutdown so a short page is never truncated.
            for bytes in rx {
                if socket.write_all(&bytes.0).is_err() {
                    break;
                }
            }
            let _ = socket.shutdown(Shutdown::Both);
        });
    }

    fn pump_socket(
        self: &Arc<Self>,
        mut sock: TcpStream,
        peer: Addr,
        id: u32,
        owner: std::sync::Weak<SyncSender<Block>>,
        slot: Arc<Slot>,
    ) {
        let me = Arc::clone(self);
        std::thread::spawn(move || {
            let _slot = slot;
            let mut buf = [0u8; CHUNK];
            let mut first = true;
            'pump: loop {
                let reading = Instant::now();
                match sock.read(&mut buf) {
                    Ok(0) => break,
                    Ok(n) => {
                        let (head, tail) = split_read(&buf[..n], first, reading.elapsed());
                        first = false;
                        for part in [head, tail] {
                            if part.is_empty() {
                                continue;
                            }
                            while me.node.flow_backlogged(peer, id) {
                                if owner.strong_count() == 0 {
                                    break 'pump;
                                }
                                std::thread::sleep(Duration::from_millis(5));
                            }
                            if me.send(peer, id, OP_DATA, part).is_err() {
                                break 'pump;
                            }
                        }
                    }
                    Err(e) if e.kind() == io::ErrorKind::Interrupted => continue,
                    Err(_) => break,
                }
            }
            me.finished(peer, id, &owner);
            let _ = me.send(peer, id, OP_CLOSE, &[]);
        });
    }

    fn open(self: &Arc<Self>, sock: TcpStream, peer: Addr, port: u16) -> io::Result<()> {
        // Reserve opposite halves of the ID space for simultaneous opens.
        let id = (self.next_id.fetch_add(1, Ordering::Relaxed) & 0x7fff_ffff)
            | (u32::from(self.node.addr() > peer) << 31);
        if !self.ready(peer) {
            return Err(io::Error::new(
                io::ErrorKind::TimedOut,
                "endpoint unavailable",
            ));
        }
        let lane = self.reserve(peer, id)?;
        if let Err(e) = self.send(peer, id, OP_OPEN, &port.to_be_bytes()) {
            self.streams.lock().unwrap().remove(&(peer, id));
            return Err(e);
        }
        self.start(peer, id, lane, Some(sock), port);
        // A listener can outlive its original measurement. Refresh on use,
        // after dispatch, with a shared cooldown and no idle polling.
        self.node.sample_paths(peer);
        Ok(())
    }

    /// The HTTP client talks only to an in-process forward, never a URL-derived
    /// network destination. Verify both ends before handing over either socket.
    #[cfg(feature = "tor")]
    pub(crate) fn web_stream(self: &Arc<Self>, peer: Addr, port: u16) -> io::Result<TcpStream> {
        let listener = TcpListener::bind((std::net::Ipv4Addr::LOCALHOST, 0))?;
        let socket = TcpStream::connect(listener.local_addr()?)?;
        let (bridge, address) = listener.accept()?;
        drop(listener);
        if address != socket.local_addr()? || socket.peer_addr()? != bridge.local_addr()? {
            return Err(io::Error::new(
                io::ErrorKind::PermissionDenied,
                "unexpected local peer",
            ));
        }
        socket.set_nodelay(true)?;
        self.open(bridge, peer, port)?;
        socket.set_nonblocking(true)?;
        Ok(socket)
    }

    /// Listen locally and tunnel every connection to `port` on `peer`.
    pub fn listen(self: &Arc<Self>, local: SocketAddr, peer: Addr, port: u16) -> io::Result<()> {
        let listener = TcpListener::bind(local)?;
        // Start at most one exchange for this target. The listener below joins
        // that exchange if a client arrives early and applies its own deadline.
        let warm = Arc::clone(self);
        std::thread::spawn(move || warm.warm(peer));
        let me = Arc::clone(self);
        std::thread::spawn(move || {
            for sock in listener.incoming().flatten() {
                let _ = me.open(sock, peer, port);
            }
        });
        Ok(())
    }

    /// Demux mesh packets into the sockets they belong to. Consumes the local-delivery channel.
    pub fn run(self: &Arc<Self>, inbox: Receiver<Vec<u8>>) {
        let me = Arc::clone(self);
        std::thread::spawn(move || {
            while let Ok(pkt) = inbox.recv() {
                let Ok(hdr) = parse_ipv6(&pkt) else { continue };
                // Only payloads meshtor minted itself may be read as stream framing; a real TCP
                // segment from port 993 begins with the same 0x03 byte.
                if hdr.next_header != crate::packet::NO_NEXT_HEADER {
                    continue;
                }
                let Some((id, op, data)) = decode(&pkt[IPV6_HEADER_LEN..]) else {
                    continue;
                };
                me.handle(hdr.src, id, op, data);
            }
        });
    }

    fn handle(self: &Arc<Self>, peer: Addr, id: u32, op: u8, data: &[u8]) {
        match op {
            OP_OPEN => {
                let port = match data.get(..2) {
                    Some(b) => u16::from_be_bytes([b[0], b[1]]),
                    None => return,
                };
                if !self.allowed.contains(&port) {
                    // Refused rather than ignored, so the far end fails fast instead of hanging.
                    let _ = self.send(peer, id, OP_CLOSE, &[]);
                    return;
                }
                match self.reserve(peer, id) {
                    Ok(lane) => self.start(peer, id, lane, None, port),
                    Err(_) => {
                        let _ = self.send(peer, id, OP_CLOSE, &[]);
                    }
                }
            }
            OP_DATA => {
                let mut streams = self.streams.lock().unwrap();
                if let Some(q) = streams.get(&(peer, id)) {
                    if !Block::reserve(data, &self.pending)
                        .is_some_and(|block| q.try_send(block).is_ok())
                    {
                        // A slow or invalid stream is closed, never resumed with a gap.
                        streams.remove(&(peer, id));
                        drop(streams);
                        let _ = self.send(peer, id, OP_CLOSE, &[]);
                    }
                }
            }
            OP_CLOSE => {
                self.streams.lock().unwrap().remove(&(peer, id));
            }
            _ => {}
        }
    }
}

/// Parse `LOCALPORT:PEER:REMOTEPORT`, the same shape as `ssh -L`.
pub fn parse_spec(s: &str) -> Option<(u16, Addr, u16)> {
    let (lp, rest) = s.split_once(':')?;
    let (peer, rp) = rest.rsplit_once(':')?;
    let addr: Ipv6Addr = peer.parse().ok()?;
    Some((lp.parse().ok()?, addr.octets(), rp.parse().ok()?))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::identity::Identity;
    use crate::node::{connect_nodes, Delivery};

    #[test]
    fn a_backed_up_resource_does_not_stop_parallel_streams() {
        let (a, _) = MeshNode::new(Identity::from_seed([64; 32]), Delivery::Local);
        let f = Forwarder::new(a, vec![]);
        let peer = [4; 16];
        let blocked = f.reserve(peer, 1).unwrap();
        assert!(f.reserve(peer, 1).is_err());
        let other = f.reserve(peer, 2).unwrap();
        for _ in 0..DEPTH {
            f.handle(peer, 1, OP_DATA, b"bulk");
        }
        f.handle(peer, 2, OP_DATA, b"style");
        f.handle(peer, 1, OP_DATA, b"overflow");
        f.handle(peer, 2, OP_DATA, b"script");
        f.handle(peer, 2, OP_CLOSE, &[]);
        assert_eq!(
            other
                .rx
                .into_iter()
                .map(|b| b.0.clone())
                .collect::<Vec<_>>(),
            [b"style".to_vec(), b"script".to_vec()]
        );
        assert_eq!(blocked.rx.into_iter().count(), DEPTH);
        assert_eq!(f.pending.load(Ordering::Relaxed), 0);
        let max = Arc::new(AtomicU32::new(PENDING_BYTES));
        assert!(Block::reserve(b"full", &max).is_none());
        assert!(Block::reserve(&[0; CHUNK + 1], &f.pending).is_none());
        assert!(f.streams.lock().unwrap().is_empty());
    }

    #[test]
    fn spec_round_trips() {
        let (l, a, r) = parse_spec("7777:fd00::1:9000").unwrap();
        assert_eq!((l, r), (7777, 9000));
        assert_eq!(a[0], 0xfd);
        assert!(parse_spec("nonsense").is_none());
        assert!(parse_spec("7777:not-an-address:9000").is_none());
    }

    #[test]
    fn frames_survive_a_round_trip() {
        let f = encode(0xdeadbeef, OP_DATA, b"payload");
        let (id, op, data) = decode(&f).unwrap();
        assert_eq!((id, op, data), (0xdeadbeef, OP_DATA, &b"payload"[..]));
        assert!(
            decode(b"\x01short").is_none(),
            "a PING must not decode as a stream"
        );
    }

    #[test]
    fn a_tcp_stream_crosses_the_mesh() {
        // Two nodes, a real socket at each end, and no TUN anywhere: the whole point is that
        // this path needs no privilege.
        let (a, a_inbox) = MeshNode::new(Identity::from_seed([21u8; 32]), Delivery::Local);
        let (b, b_inbox) = MeshNode::new(Identity::from_seed([22u8; 32]), Delivery::Local);
        connect_nodes(&a, &b).unwrap();

        // The service the far side is exposing: an echo server on loopback.
        let service = TcpListener::bind("127.0.0.1:0").unwrap();
        let port = service.local_addr().unwrap().port();
        std::thread::spawn(move || {
            for mut s in service.incoming().flatten() {
                let mut buf = [0u8; 256];
                while let Ok(n) = s.read(&mut buf) {
                    if n == 0 || s.write_all(&buf[..n]).is_err() {
                        break;
                    }
                }
            }
        });

        let fb = Forwarder::new(Arc::clone(&b), vec![port]);
        fb.run(b_inbox);
        let fa = Forwarder::new(Arc::clone(&a), vec![]);
        fa.run(a_inbox);

        let local = TcpListener::bind("127.0.0.1:0")
            .unwrap()
            .local_addr()
            .unwrap();
        fa.listen(local, b.addr(), port).unwrap();
        std::thread::sleep(std::time::Duration::from_millis(200));

        let mut c = TcpStream::connect(local).unwrap();
        c.set_read_timeout(Some(std::time::Duration::from_secs(10)))
            .unwrap();
        c.write_all(b"over the mesh").unwrap();
        let mut got = [0u8; 13];
        c.read_exact(&mut got).unwrap();
        assert_eq!(&got, b"over the mesh");
    }

    #[test]
    fn burst_heads_are_prompt_and_continuous_bulk_uses_whole_frames() {
        let block = [73; CHUNK];
        for (first, ms, expected) in [(true, 0, 1024), (false, 100, 1024), (false, 1, CHUNK)] {
            let (head, tail) = split_read(&block, first, Duration::from_millis(ms));
            assert_eq!(head.len(), expected);
            assert_eq!([head, tail].concat(), block);
        }
        let small = b"request";
        assert_eq!(
            split_read(small, true, Duration::ZERO),
            (&small[..], &[][..])
        );
    }

    #[test]
    fn immediate_bulk_upload_through_a_relay_stays_in_order_and_uses_large_frames() {
        let (a, a_inbox) = MeshNode::new(Identity::from_seed([41; 32]), Delivery::Local);
        let (hub, hub_inbox) = MeshNode::new(Identity::from_seed([42; 32]), Delivery::Local);
        let (b, b_inbox) = MeshNode::new(Identity::from_seed([43; 32]), Delivery::Local);
        // Both ends of each test leg explicitly select the bulk clock.
        crate::node::connect_nodes_fast(&a, &hub).unwrap();
        crate::node::connect_nodes_fast(&hub, &b).unwrap();
        let service = TcpListener::bind("127.0.0.1:0").unwrap();
        let port = service.local_addr().unwrap().port();
        let local = TcpListener::bind("127.0.0.1:0")
            .unwrap()
            .local_addr()
            .unwrap();
        Forwarder::new(Arc::clone(&b), vec![port]).run(b_inbox);
        let client = Forwarder::new(Arc::clone(&a), vec![]);
        client.run(a_inbox);
        client.listen(local, b.addr(), port).unwrap();
        // A client can connect before the first route announcement. Even a transfer
        // larger than the entire per-peer pending allowance must arrive byte for byte.
        let mut c = TcpStream::connect(local).unwrap();
        let deadline = Some(Duration::from_secs(25));
        c.set_write_timeout(deadline).unwrap();
        c.set_read_timeout(deadline).unwrap();
        let data: Vec<u8> = (0..3 * 1024 * 1024 + 17).map(|i| (i % 251) as u8).collect();
        let n = data.len();
        service.set_nonblocking(true).unwrap();
        let receiver = std::thread::spawn(move || {
            let start = Instant::now();
            let mut socket = loop {
                if let Ok((s, _)) = service.accept() {
                    break s;
                }
                assert!(start.elapsed() < Duration::from_secs(20));
                std::thread::sleep(Duration::from_millis(10));
            };
            // Windows inherits the listener's nonblocking flag on accept.
            socket.set_nonblocking(false).unwrap();
            socket.set_read_timeout(deadline).unwrap();
            let mut got = vec![0; n];
            socket.read_exact(&mut got).unwrap();
            socket.write_all(b"ok").unwrap();
            got
        });
        hub.announce();
        c.write_all(&data).unwrap();
        // The 25 s socket timeout bounds stalls, including the final reply.
        // A 3 MiB stream needs over two minutes of paced records even on LAN.
        assert!(receiver.join().unwrap() == data);
        let mut ack = [0; 2];
        c.read_exact(&mut ack).unwrap();
        assert_eq!(&ack, b"ok");
        assert!(hub_inbox.try_recv().is_err());
        let count = hub.forwarded.load(Ordering::Relaxed);
        assert!(count > 1 && count < (n / 4096) as u64, "{count} frames");
        assert_eq!(hub.dropped_spoofed.load(Ordering::Relaxed), 0);
    }

    #[test]
    fn a_port_that_was_not_allowed_is_refused() {
        let (a, a_inbox) = MeshNode::new(Identity::from_seed([31u8; 32]), Delivery::Local);
        let (b, b_inbox) = MeshNode::new(Identity::from_seed([32u8; 32]), Delivery::Local);
        connect_nodes(&a, &b).unwrap();

        let service = TcpListener::bind("127.0.0.1:0").unwrap();
        let port = service.local_addr().unwrap().port();

        // b allows nothing, so joining a mesh must not expose this port to a.
        let fb = Forwarder::new(Arc::clone(&b), vec![]);
        fb.run(b_inbox);
        let fa = Forwarder::new(Arc::clone(&a), vec![]);
        fa.run(a_inbox);

        let local = TcpListener::bind("127.0.0.1:0")
            .unwrap()
            .local_addr()
            .unwrap();
        fa.listen(local, b.addr(), port).unwrap();
        std::thread::sleep(std::time::Duration::from_millis(200));

        let mut c = TcpStream::connect(local).unwrap();
        c.set_read_timeout(Some(std::time::Duration::from_secs(5)))
            .unwrap();
        let _ = c.write_all(b"knock");
        let mut buf = [0u8; 16];
        // The far end refuses, so the tunnel closes and the read ends rather than returning data.
        assert!(
            matches!(c.read(&mut buf), Ok(0) | Err(_)),
            "an unlisted port must not be reachable"
        );
    }
}
