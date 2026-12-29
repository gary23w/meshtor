//! End-to-end sessions for paths with a mesh relay. The relay sees the outer addresses,
//! hop budget and framing. Only the two address owners can authenticate the Noise XX
//! exchange. No application data is sent in a handshake.
//!
//! A direct link already authenticates the two endpoints. A Data frame on such a link
//! is never forwarded. The only type permitted to cross another member is Routed.

use crate::crypto::{MAX_PLAINTEXT, TAG_LEN};
use crate::identity::{derive_addr, Identity};
use crate::packet::{parse_ipv6, IPV6_HEADER_LEN};
use crate::Addr;
use rand_core::{OsRng, RngCore};
use snow::{Builder, HandshakeState, StatelessTransportState};
use std::collections::HashMap;
use std::io;
use std::time::{Duration, Instant};
use zeroize::Zeroizing;

const PATTERN: &str = "Noise_XX_25519_ChaChaPoly_BLAKE2s";
const DOMAIN: &[u8] = b"meshtor routed IPv6 v1";
const READY: &[u8] = b"meshtor route ready";
const HELLO: u8 = 1;
const REPLY: u8 = 2;
const FINISH: u8 = 3;
const ACK: u8 = 4;
pub(super) const PACKET: u8 = 5;
const TIMEOUT: Duration = Duration::from_secs(45);
const IDLE: Duration = Duration::from_secs(1800);
const MAX_PENDING: usize = 128;
const MAX_SESSIONS: usize = 512;
const MAX_PEER_QUEUE: usize = 2 * 1024 * 1024;
const MAX_QUEUE: usize = 8 * 1024 * 1024;
const WINDOW: usize = 1024;
const HOPS: usize = 32;
const HEADER: usize = 50; // source, destination, hops, kind, random 16-byte session id
const COUNTER: usize = 8;
pub(super) const MAX_PACKET: usize = MAX_PLAINTEXT - 1 - HEADER - COUNTER - TAG_LEN;
type Id = [u8; 16];

fn invalid() -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, "invalid endpoint frame")
}

fn full() -> io::Error {
    io::Error::new(
        io::ErrorKind::WouldBlock,
        "endpoint session capacity reached",
    )
}

pub(super) struct Header {
    pub src: Addr,
    pub dst: Addr,
    pub hops: u8,
    pub kind: u8,
    id: Id,
}

impl Header {
    pub fn parse(bytes: &[u8]) -> Option<Self> {
        let header = bytes.get(..HEADER)?;
        let len = bytes.len() - HEADER;
        let valid = match header[33] {
            HELLO => len == 32,
            REPLY => len == 96,
            FINISH => len == 64,
            ACK => len == READY.len() + TAG_LEN,
            PACKET => (IPV6_HEADER_LEN + COUNTER + TAG_LEN..=MAX_PACKET + COUNTER + TAG_LEN)
                .contains(&len),
            _ => false,
        };
        if !valid || header[HOPS] == 0 {
            return None;
        }
        Some(Self {
            src: header[..16].try_into().ok()?,
            dst: header[16..32].try_into().ok()?,
            hops: header[HOPS],
            kind: header[33],
            id: header[34..].try_into().ok()?,
        })
    }

    pub fn forward(&self, bytes: &mut [u8]) -> bool {
        if self.hops <= 1 {
            return false;
        }
        bytes[HOPS] = self.hops - 1;
        true
    }
}

fn header(src: Addr, dst: Addr, id: Id, kind: u8, hops: u8, len: usize) -> Vec<u8> {
    let mut out = Vec::with_capacity(HEADER + len);
    out.extend_from_slice(&src);
    out.extend_from_slice(&dst);
    out.extend_from_slice(&[hops, kind]);
    out.extend_from_slice(&id);
    out
}

fn handshake(me: &Identity, peer: Addr, id: Id, initiating: bool) -> io::Result<HandshakeState> {
    let (a, b) = if initiating {
        (me.addr(), peer)
    } else {
        (peer, me.addr())
    };
    let prologue = [DOMAIN, &a, &b, &id].concat();
    let secret = me.secret_bytes();
    let builder = Builder::new(PATTERN.parse().map_err(|_| invalid())?)
        .local_private_key(&secret[..])
        .map_err(|_| invalid())?
        .prologue(&prologue)
        .map_err(|_| invalid())?;
    if initiating {
        builder.build_initiator()
    } else {
        builder.build_responder()
    }
    .map_err(|_| invalid())
}

fn write_handshake(
    hs: &mut HandshakeState,
    src: Addr,
    dst: Addr,
    id: Id,
    kind: u8,
) -> io::Result<Vec<u8>> {
    let mut out = header(src, dst, id, kind, 64, 128);
    out.resize(HEADER + 128, 0);
    let n = hs
        .write_message(&[], &mut out[HEADER..])
        .map_err(|_| invalid())?;
    out.truncate(HEADER + n);
    Ok(out)
}

fn read_handshake(hs: &mut HandshakeState, bytes: &[u8]) -> io::Result<()> {
    let mut empty = [0u8; 128];
    if hs.read_message(bytes, &mut empty).map_err(|_| invalid())? != 0 {
        return Err(invalid());
    }
    Ok(())
}

fn authenticate(hs: &HandshakeState, me: &Identity, peer: Addr) -> io::Result<()> {
    let key = hs
        .get_remote_static()
        .ok_or_else(invalid)?
        .try_into()
        .map_err(|_| invalid())?;
    if derive_addr(key, me.network()) != peer {
        return Err(invalid());
    }
    Ok(())
}

struct Tunnel {
    id: Id,
    noise: StatelessTransportState,
    tx: u64,
    highest: u64,
    received: Box<[u64; WINDOW]>,
    used: Instant,
}

impl Tunnel {
    fn new(id: Id, hs: HandshakeState) -> io::Result<Self> {
        let noise = hs.into_stateless_transport_mode().map_err(|_| invalid())?;
        Ok(Self {
            id,
            noise,
            tx: 1,
            highest: 0,
            received: Box::new([0; WINDOW]),
            used: Instant::now(),
        })
    }

    fn ack(&self, src: Addr, dst: Addr) -> io::Result<Vec<u8>> {
        let mut out = header(src, dst, self.id, ACK, 64, READY.len() + TAG_LEN);
        out.resize(HEADER + READY.len() + TAG_LEN, 0);
        self.noise
            .write_message(0, READY, &mut out[HEADER..])
            .map_err(|_| invalid())?;
        Ok(out)
    }

    fn confirm(&self, msg: &[u8]) -> io::Result<()> {
        let mut buf = [0; READY.len() + TAG_LEN];
        let n = self
            .noise
            .read_message(0, msg, &mut buf)
            .map_err(|_| invalid())?;
        if &buf[..n] != READY {
            return Err(invalid());
        }
        Ok(())
    }

    fn seal(&mut self, src: Addr, dst: Addr, pkt: &[u8]) -> io::Result<Vec<u8>> {
        let nonce = self.tx;
        self.tx = nonce.checked_add(1).ok_or_else(invalid)?;
        let mut out = header(
            src,
            dst,
            self.id,
            PACKET,
            pkt[7],
            COUNTER + pkt.len() + TAG_LEN,
        );
        out.extend_from_slice(&nonce.to_be_bytes());
        out.resize(HEADER + COUNTER + pkt.len() + TAG_LEN, 0);
        self.noise
            .write_message(nonce, pkt, &mut out[HEADER + COUNTER..])
            .map_err(|_| invalid())?;
        self.used = Instant::now();
        Ok(out)
    }

    fn open(&mut self, h: &Header, bytes: &[u8]) -> io::Result<Vec<u8>> {
        let (seq, body) = bytes.split_at(COUNTER);
        let nonce = u64::from_be_bytes(seq.try_into().map_err(|_| invalid())?);
        let slot = nonce as usize % WINDOW;
        if nonce == 0
            || nonce <= self.highest.saturating_sub(WINDOW as u64)
            || self.received[slot] == nonce
        {
            return Err(invalid());
        }
        let mut packet = vec![0; body.len()];
        let n = self
            .noise
            .read_message(nonce, body, &mut packet)
            .map_err(|_| invalid())?;
        packet.truncate(n);
        let inner = parse_ipv6(&packet).map_err(|_| invalid())?;
        if inner.src != h.src
            || inner.dst != h.dst
            || h.hops > inner.hop_limit
            || n != IPV6_HEADER_LEN + inner.payload_len as usize
        {
            return Err(invalid());
        }
        // An unauthenticated sequence number must never advance the replay window.
        self.highest = self.highest.max(nonce);
        self.received[slot] = nonce;
        packet[7] = h.hops;
        self.used = Instant::now();
        Ok(packet)
    }
}

struct Pending<T> {
    id: Id,
    at: Instant,
    state: T,
}

enum Initiator {
    Waiting(HandshakeState),
    Confirming(Tunnel),
}

#[derive(Default)]
struct Queue {
    packets: Vec<Zeroizing<Vec<u8>>>,
    size: usize,
    since: Option<Instant>,
}

#[derive(Default)]
pub(super) struct Endpoints {
    active: HashMap<Addr, Tunnel>,
    outgoing: HashMap<Addr, Pending<Initiator>>,
    incoming: HashMap<Addr, Pending<HandshakeState>>,
    queues: HashMap<Addr, Queue>,
    queued: usize,
}

#[derive(Default)]
pub(super) struct Outcome {
    pub send: Vec<Vec<u8>>,
    pub deliver: Option<Vec<u8>>,
}

impl Endpoints {
    pub fn expire(&mut self) {
        self.active.retain(|_, s| s.used.elapsed() < IDLE);
        self.incoming.retain(|_, s| s.at.elapsed() < TIMEOUT);
        self.outgoing.retain(|_, s| s.at.elapsed() < TIMEOUT);
        self.queues.retain(|_, q| {
            if q.since.is_some_and(|s| s.elapsed() >= TIMEOUT) {
                self.queued -= q.size;
                false
            } else {
                true
            }
        });
    }

    /// Start at most one authentication exchange. This never queues application
    /// bytes or refreshes an idle session. Called only for an explicit destination.
    pub fn prepare(&mut self, me: &Identity, dst: Addr) -> io::Result<(bool, Option<Vec<u8>>)> {
        if self
            .active
            .get(&dst)
            .is_some_and(|s| s.used.elapsed() < IDLE)
        {
            return Ok((true, None));
        }
        self.expire();
        if self.outgoing.contains_key(&dst) || self.incoming.contains_key(&dst) {
            return Ok((false, None));
        }
        if self.outgoing.len() >= MAX_PENDING || self.active.len() >= MAX_SESSIONS {
            return Err(full());
        }
        let mut id = [0; 16];
        OsRng.fill_bytes(&mut id);
        let mut hs = handshake(me, dst, id, true)?;
        let hello = write_handshake(&mut hs, me.addr(), dst, id, HELLO)?;
        self.outgoing.insert(
            dst,
            Pending {
                id,
                at: Instant::now(),
                state: Initiator::Waiting(hs),
            },
        );
        Ok((false, Some(hello)))
    }

    pub fn seal_active(&mut self, src: Addr, dst: Addr, packet: &[u8]) -> io::Result<Vec<u8>> {
        self.active
            .get_mut(&dst)
            .filter(|s| s.used.elapsed() < IDLE)
            .ok_or_else(invalid)?
            .seal(src, dst, packet)
    }

    pub fn send(&mut self, me: &Identity, dst: Addr, packet: Vec<u8>) -> io::Result<Vec<Vec<u8>>> {
        if packet.len() > MAX_PACKET {
            return Err(invalid());
        }
        if let Some(s) = self.active.get_mut(&dst) {
            if s.used.elapsed() < IDLE {
                return Ok(vec![s.seal(me.addr(), dst, &packet)?]);
            }
        }
        self.expire();
        if self.queued + packet.len() > MAX_QUEUE
            || self
                .queues
                .get(&dst)
                .is_some_and(|q| q.size + packet.len() > MAX_PEER_QUEUE || q.packets.len() >= 2048)
        {
            return Err(full());
        }
        let (_, hello) = self.prepare(me, dst)?;
        let q = self.queues.entry(dst).or_default();
        q.since.get_or_insert_with(Instant::now);
        q.size += packet.len();
        self.queued += packet.len();
        q.packets.push(Zeroizing::new(packet));
        Ok(hello.into_iter().collect())
    }

    fn install(
        &mut self,
        src: Addr,
        peer: Addr,
        mut tunnel: Tunnel,
        out: &mut Outcome,
    ) -> io::Result<()> {
        if !self.active.contains_key(&peer) && self.active.len() >= MAX_SESSIONS {
            return Err(full());
        }
        self.outgoing.remove(&peer);
        self.incoming.remove(&peer);
        if let Some(q) = self.queues.remove(&peer) {
            self.queued -= q.size;
            for packet in q.packets {
                out.send.push(tunnel.seal(src, peer, &packet)?);
            }
        }
        self.active.insert(peer, tunnel);
        Ok(())
    }

    pub fn receive(&mut self, me: &Identity, h: &Header, frame: &[u8]) -> io::Result<Outcome> {
        let msg = &frame[HEADER..];
        let peer = h.src;
        let local = me.addr();
        let mut out = Outcome::default();
        if h.kind == PACKET {
            let active = self
                .active
                .get_mut(&peer)
                .filter(|s| s.id == h.id)
                .ok_or_else(invalid)?;
            out.deliver = Some(active.open(h, msg)?);
            return Ok(out);
        }
        self.expire();
        match h.kind {
            HELLO => {
                // Simultaneous opens converge on the lower address's handshake. Never
                // evict a working channel on the strength of an unauthenticated hello.
                if local < peer && self.outgoing.contains_key(&peer) {
                    return Ok(out);
                }
                if self.incoming.len() >= MAX_PENDING || self.incoming.contains_key(&peer) {
                    return Err(full());
                }
                let mut hs = handshake(me, peer, h.id, false)?;
                read_handshake(&mut hs, msg)?;
                out.send
                    .push(write_handshake(&mut hs, local, peer, h.id, REPLY)?);
                self.incoming.insert(
                    peer,
                    Pending {
                        id: h.id,
                        at: Instant::now(),
                        state: hs,
                    },
                );
            }
            REPLY => {
                let p = self
                    .outgoing
                    .get_mut(&peer)
                    .filter(|p| p.id == h.id)
                    .ok_or_else(invalid)?;
                let Initiator::Waiting(hs) = &mut p.state else {
                    return Err(invalid());
                };
                read_handshake(hs, msg)?;
                authenticate(hs, me, peer)?;
                let finish = write_handshake(hs, local, peer, h.id, FINISH)?;
                let Some(Pending {
                    state: Initiator::Waiting(done),
                    ..
                }) = self.outgoing.remove(&peer)
                else {
                    return Err(invalid());
                };
                let tunnel = Tunnel::new(h.id, done)?;
                self.outgoing.insert(
                    peer,
                    Pending {
                        id: h.id,
                        at: Instant::now(),
                        state: Initiator::Confirming(tunnel),
                    },
                );
                out.send.push(finish);
            }
            FINISH => {
                let p = self
                    .incoming
                    .get_mut(&peer)
                    .filter(|p| p.id == h.id)
                    .ok_or_else(invalid)?;
                read_handshake(&mut p.state, msg)?;
                authenticate(&p.state, me, peer)?;
                let hs = self.incoming.remove(&peer).ok_or_else(invalid)?.state;
                let s = Tunnel::new(h.id, hs)?;
                out.send.push(s.ack(local, peer)?);
                self.install(local, peer, s, &mut out)?;
            }
            ACK => {
                let p = self
                    .outgoing
                    .get(&peer)
                    .filter(|p| p.id == h.id)
                    .ok_or_else(invalid)?;
                let Initiator::Confirming(s) = &p.state else {
                    return Err(invalid());
                };
                s.confirm(msg)?;
                let Some(Pending {
                    state: Initiator::Confirming(s),
                    ..
                }) = self.outgoing.remove(&peer)
                else {
                    return Err(invalid());
                };
                self.install(local, peer, s, &mut out)?;
            }
            _ => return Err(invalid()),
        }
        Ok(out)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::crypto::NetworkKey;
    use crate::packet::build_ipv6;

    const MARKER: &[u8] = b"private mesh test message that must never appear at the relay";

    fn receive(state: &mut Endpoints, who: &Identity, frame: &[u8]) -> io::Result<Outcome> {
        assert!(!frame.windows(MARKER.len()).any(|w| w == MARKER));
        let h = Header::parse(frame).ok_or_else(invalid)?;
        assert_eq!(h.dst, who.addr());
        state.receive(who, &h, frame)
    }

    fn pair() -> (Identity, Identity) {
        let net = NetworkKey::random();
        (
            Identity::generate().in_network(&net),
            Identity::generate().in_network(&net),
        )
    }

    fn connect(a: &Identity, b: &Identity, left: &mut Endpoints, right: &mut Endpoints) -> Vec<u8> {
        let packet = build_ipv6(a.addr(), b.addr(), MARKER);
        let start = left.send(a, b.addr(), packet).unwrap().remove(0);
        let answer = receive(right, b, &start).unwrap().send.remove(0);
        let finish = receive(left, a, &answer).unwrap().send.remove(0);
        let ready = receive(right, b, &finish).unwrap().send.remove(0);
        assert!(left.active.is_empty());
        let mut damaged = ready.clone();
        *damaged.last_mut().unwrap() ^= 1;
        assert!(receive(left, a, &damaged).is_err());
        let data = receive(left, a, &ready).unwrap().send.remove(0);
        assert!(receive(left, a, &ready).is_err());
        assert!(receive(right, b, &finish).is_err());
        data
    }

    #[test]
    fn preparing_a_forward_only_authenticates_once_and_never_queues_data() {
        let (a, b) = pair();
        let (mut left, mut right) = (Endpoints::default(), Endpoints::default());
        let (ready, hello) = left.prepare(&a, b.addr()).unwrap();
        assert!(!ready);
        assert_eq!(left.prepare(&a, b.addr()).unwrap(), (false, None));
        let answer = receive(&mut right, &b, &hello.unwrap())
            .unwrap()
            .send
            .remove(0);
        let finish = receive(&mut left, &a, &answer).unwrap().send.remove(0);
        let ack = receive(&mut right, &b, &finish).unwrap().send.remove(0);
        assert_eq!(left.prepare(&a, b.addr()).unwrap(), (false, None));
        let result = receive(&mut left, &a, &ack).unwrap();
        assert!(result.deliver.is_none() && result.send.is_empty());
        assert_eq!(left.prepare(&a, b.addr()).unwrap(), (true, None));
        assert!(left.queues.is_empty() && right.queues.is_empty());
        let packet = build_ipv6(a.addr(), b.addr(), MARKER);
        let frame = left.send(&a, b.addr(), packet.clone()).unwrap().remove(0);
        assert_eq!(
            receive(&mut right, &b, &frame).unwrap().deliver.unwrap(),
            packet
        );
    }

    #[test]
    fn transit_is_opaque_authenticated_and_replay_safe_across_reordering() {
        let (a, b) = pair();
        let (mut left, mut right) = (Endpoints::default(), Endpoints::default());
        let mut first = connect(&a, &b, &mut left, &mut right);
        let packet = build_ipv6(a.addr(), b.addr(), MARKER);
        let second = left.send(&a, b.addr(), packet.clone()).unwrap().remove(0);
        for pos in [0, 34, HEADER, HEADER + COUNTER, first.len() - 1] {
            let mut bad = first.clone();
            bad[pos] ^= 1;
            assert!(receive(&mut right, &b, &bad).is_err());
        }
        let mut overshoot = first.clone();
        overshoot[HOPS] += 1;
        assert!(receive(&mut right, &b, &overshoot).is_err());
        assert_eq!(
            receive(&mut right, &b, &second).unwrap().deliver.unwrap(),
            packet
        );
        assert!(Header::parse(&first).unwrap().forward(&mut first));
        let received = receive(&mut right, &b, &first).unwrap().deliver.unwrap();
        assert_eq!(&received[40..], MARKER);
        assert_eq!(received[7], 63);
        assert!(receive(&mut right, &b, &first).is_err());
        assert!(receive(&mut right, &b, &second).is_err());
        let tunnel = left.active.get_mut(&b.addr()).unwrap();
        tunnel.tx = WINDOW as u64 + 2;
        let advanced = tunnel.seal(a.addr(), b.addr(), &packet).unwrap();
        assert!(receive(&mut right, &b, &advanced).is_ok());
        assert!(receive(&mut right, &b, &second).is_err());
        tunnel.tx = u64::MAX;
        assert!(tunnel.seal(a.addr(), b.addr(), &packet).is_err());
    }

    #[test]
    fn a_member_with_the_admission_key_cannot_substitute_its_own_static_key() {
        let (a, b) = pair();
        let relay = Identity::generate().in_network(&NetworkKey::from_bytes(a.network()));
        let mut endpoints = Endpoints::default();
        let start = endpoints
            .send(&a, b.addr(), build_ipv6(a.addr(), b.addr(), MARKER))
            .unwrap()
            .remove(0);
        let id = Header::parse(&start).unwrap().id;
        // Same prologue, network and claimed addresses as an honest response.
        let prologue = [DOMAIN, &a.addr(), &b.addr(), &id].concat();
        let mut wrong = Builder::new(PATTERN.parse().unwrap())
            .local_private_key(&relay.secret_bytes()[..])
            .unwrap()
            .prologue(&prologue)
            .unwrap()
            .build_responder()
            .unwrap();
        read_handshake(&mut wrong, &start[HEADER..]).unwrap();
        let answer = write_handshake(&mut wrong, b.addr(), a.addr(), id, REPLY).unwrap();
        assert!(receive(&mut endpoints, &a, &answer).is_err());
        assert!(endpoints.active.is_empty());
        assert!(endpoints.queued > 0);
    }

    #[test]
    fn simultaneous_opens_release_both_queues_once() {
        let (a, b) = pair();
        let (a, b) = if a.addr() < b.addr() { (a, b) } else { (b, a) };
        let (mut l, mut r) = (Endpoints::default(), Endpoints::default());
        let f = l
            .send(&a, b.addr(), build_ipv6(a.addr(), b.addr(), MARKER))
            .unwrap()
            .remove(0);
        let g = r
            .send(&b, a.addr(), build_ipv6(b.addr(), a.addr(), MARKER))
            .unwrap()
            .remove(0);
        assert!(receive(&mut l, &a, &g).unwrap().send.is_empty());
        let resp = receive(&mut r, &b, &f).unwrap().send.remove(0);
        let finish = receive(&mut l, &a, &resp).unwrap().send.remove(0);
        let results = receive(&mut r, &b, &finish).unwrap().send;
        assert_eq!(results.len(), 2);
        let single = receive(&mut l, &a, &results[0]).unwrap().send;
        assert_eq!(single.len(), 1);
        assert_eq!(
            &receive(&mut r, &b, &single[0]).unwrap().deliver.unwrap()[40..],
            MARKER
        );
        assert_eq!(
            &receive(&mut l, &a, &results[1]).unwrap().deliver.unwrap()[40..],
            MARKER
        );
        assert_eq!(l.queued + r.queued, 0);
    }

    #[test]
    fn queues_expire_without_plaintext_fallback_and_frames_are_bounded() {
        let (a, b) = pair();
        let mut l = Endpoints::default();
        let packet = build_ipv6(a.addr(), b.addr(), &vec![1; 64000]);
        let hello = l.send(&a, b.addr(), packet.clone()).unwrap().remove(0);
        for i in 0..hello.len() {
            assert!(Header::parse(&hello[..i]).is_none());
        }
        for _ in 0..31 {
            assert!(l.send(&a, b.addr(), packet.clone()).unwrap().is_empty());
        }
        assert_eq!(
            l.send(&a, b.addr(), packet.clone()).unwrap_err().kind(),
            io::ErrorKind::WouldBlock
        );
        let before = Instant::now() - TIMEOUT;
        l.queues.get_mut(&b.addr()).unwrap().since = Some(before);
        l.outgoing.get_mut(&b.addr()).unwrap().at = before;
        l.expire();
        assert_eq!(l.queued, 0);
        assert!(l.queues.is_empty() && l.outgoing.is_empty());
        assert_ne!(l.send(&a, b.addr(), packet).unwrap()[0], hello);
        assert!(l.send(&a, b.addr(), vec![0; MAX_PACKET + 1]).is_err());
    }
}
