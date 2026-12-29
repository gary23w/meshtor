//! Select live authenticated circuits and keep ordered traffic on a stable leg.
//! Timing and queue state stay local. Relayed frames are always opaque.

use crate::node::PeerSink;
use crate::packet::{FrameType, IPV6_HEADER_LEN, NO_NEXT_HEADER, STREAM};
use std::collections::{HashMap, VecDeque};
use std::io;
use std::sync::atomic::{AtomicU64, AtomicUsize, Ordering};
use std::sync::{Arc, Mutex, Weak};
use std::time::{Duration, Instant};

const STREAM_HIGH_WATER: usize = 64;
const FLOOR: usize = 32 * 1024;
const CEILING: usize = 512 * 1024;
const HARD_LIMIT: usize = 4 * 1024 * 1024;
const UNKNOWN: u64 = 1500;

#[derive(Default)]
struct Timing {
    sample: Option<([u8; 8], Instant)>,
    rtt: u64,
    best: u64,
    // Bytes per second, inferred from completed batches including flush time.
    pace: u64,
}
impl Timing {
    fn update(&mut self, ms: u64) {
        let ms = ms.clamp(1, 60000);
        self.best = if self.best == 0 {
            ms
        } else {
            self.best.min(ms)
        };
        self.rtt = if self.rtt == 0 {
            ms
        } else {
            (3 * self.rtt + ms) / 4
        };
    }
    fn target(&self) -> usize {
        let base = if self.best == 0 { 500 } else { self.best };
        let window = if self.pace == 0 {
            128 * 1024
        } else {
            self.pace * base / 1000
        };
        // Falling drain rate and rising RTT both reduce how much can wait ahead
        // of a small response. Leave room for at least two full stream frames.
        let cap = window.clamp(FLOOR as u64, CEILING as u64);
        (cap * base / self.rtt.max(base)).max(FLOOR as u64) as usize
    }
}

pub struct Leg {
    tx: tokio::sync::mpsc::UnboundedSender<(FrameType, Vec<u8>)>,
    outstanding: Arc<AtomicUsize>,
    queued: AtomicUsize,
    timing: Mutex<Timing>,
    pub sent: AtomicU64,
}
impl Leg {
    pub fn new(
        tx: tokio::sync::mpsc::UnboundedSender<(FrameType, Vec<u8>)>,
        outstanding: Arc<AtomicUsize>,
    ) -> Self {
        Self {
            tx,
            outstanding,
            queued: AtomicUsize::new(0),
            timing: Mutex::new(Timing::default()),
            sent: AtomicU64::new(0),
        }
    }
    fn depth(&self) -> usize {
        self.outstanding.load(Ordering::Relaxed)
    }
    fn healthy(&self) -> bool {
        !self.tx.is_closed()
    }
    fn cost(&self) -> u64 {
        let t = self.timing.lock().unwrap();
        let latency = if t.rtt == 0 { UNKNOWN } else { t.rtt };
        latency
            + self.queued.load(Ordering::Relaxed) as u64 * 1000 / t.pace.max(32768)
            + self.depth() as u64
    }
    fn busy(&self) -> bool {
        self.depth() >= STREAM_HIGH_WATER
            || self.queued.load(Ordering::Relaxed) >= self.timing.lock().unwrap().target()
    }
    pub(crate) fn drained(&self, n: usize, bytes: usize, elapsed: Duration) {
        self.outstanding.fetch_sub(n, Ordering::Relaxed);
        self.queued.fetch_sub(bytes, Ordering::Relaxed);
        if bytes >= 8192 {
            let rate = bytes as u64 * 1000 / (elapsed.as_millis() as u64).max(1);
            let mut t = self.timing.lock().unwrap();
            // A write into an empty runtime buffer is not a speed measurement.
            if elapsed >= Duration::from_millis(2) {
                t.pace = if t.pace == 0 {
                    rate
                } else {
                    (t.pace * 3 + rate) / 4
                };
            }
        }
    }
    pub(crate) fn probe(&self) {
        use rand_core::{OsRng, RngCore};
        let token = OsRng.next_u64().to_be_bytes();
        let mut t = self.timing.lock().unwrap();
        if t.sample.is_some() && t.rtt != 0 {
            t.rtt = (t.rtt * 2).min(60000);
        }
        t.sample = Some((token, Instant::now()));
        drop(t);
        let mut buf = [0; 9];
        buf[0] = 1;
        buf[1..].copy_from_slice(&token);
        let _ = self.push(FrameType::Keepalive, &buf);
    }
    pub(crate) fn control(&self, buf: &[u8]) -> bool {
        if buf.len() != 9 {
            return false;
        }
        match buf[0] {
            1 => {
                let mut ack = [0; 9];
                ack[0] = 2;
                ack[1..].copy_from_slice(&buf[1..]);
                let _ = self.push(FrameType::Keepalive, &ack);
                false
            }
            2 => {
                let mut t = self.timing.lock().unwrap();
                if let Some((nonce, start)) = t.sample {
                    if nonce == buf[1..] {
                        t.sample = None;
                        t.update(start.elapsed().as_millis() as u64);
                        return true;
                    }
                }
                false
            }
            _ => false,
        }
    }
    fn push(&self, t: FrameType, payload: &[u8]) -> io::Result<()> {
        // Reserve before copying. Do not await or block a router lock.
        let full = || io::Error::new(io::ErrorKind::WouldBlock, "circuit send queue full");
        self.outstanding
            .fetch_update(Ordering::Relaxed, Ordering::Relaxed, |n| {
                (n < 2048).then_some(n + 1)
            })
            .map_err(|_| full())?;
        if self
            .queued
            .fetch_update(Ordering::Relaxed, Ordering::Relaxed, |b| {
                b.checked_add(payload.len()).filter(|n| *n <= HARD_LIMIT)
            })
            .is_err()
        {
            self.outstanding.fetch_sub(1, Ordering::Relaxed);
            return Err(full());
        }
        if self.tx.send((t, payload.to_vec())).is_err() {
            self.outstanding.fetch_sub(1, Ordering::Relaxed);
            self.queued.fetch_sub(payload.len(), Ordering::Relaxed);
            return Err(io::Error::new(
                io::ErrorKind::NotConnected,
                "leg writer gone",
            ));
        }
        self.sent.fetch_add(1, Ordering::Relaxed);
        Ok(())
    }
}

#[derive(Default)]
pub struct MultiPath {
    legs: Mutex<Vec<Arc<Leg>>>,
    ordered: Mutex<Option<(Weak<Leg>, Instant)>>,
    // Keyed only at the endpoint, before encryption. A relay always uses
    // the opaque ordered path and cannot learn a stream ID from this table.
    flows: Mutex<HashMap<(crate::Addr, u32), Weak<Leg>>>,
}
impl MultiPath {
    pub fn new() -> Self {
        Self::default()
    }
    pub fn add_leg(&self, leg: Arc<Leg>) -> usize {
        let mut legs = self.legs.lock().unwrap();
        legs.push(leg);
        legs.len()
    }
    pub fn remove_leg(&self, leg: &Arc<Leg>) -> usize {
        let mut legs = self.legs.lock().unwrap();
        legs.retain(|l| !Arc::ptr_eq(l, leg));
        legs.len()
    }
    pub fn leg_count(&self) -> usize {
        self.legs.lock().unwrap().len()
    }
    pub fn per_leg_sent(&self) -> Vec<u64> {
        self.legs
            .lock()
            .unwrap()
            .iter()
            .map(|l| l.sent.load(Ordering::Relaxed))
            .collect()
    }
    pub(crate) fn cost(&self) -> u64 {
        self.choose(false, false).map(|l| l.cost()).unwrap_or(60000)
    }
    fn choose(&self, ordered: bool, commit: bool) -> Option<Arc<Leg>> {
        let legs = self.legs.lock().unwrap();
        let live = || legs.iter().filter(|l| l.healthy());
        // Prefer a leg with room for a new flow over an already saturated one,
        // even when the slower leg has not returned its first measurement yet.
        let best = || live().min_by_key(|l| (l.busy(), l.cost())).cloned();
        if !ordered {
            return best();
        }
        let mut pinned = self.ordered.lock().unwrap();
        let existing = pinned.as_ref().and_then(|(leg, t)| {
            let old = leg.upgrade()?;
            (old.healthy()
                && live().any(|l| Arc::ptr_eq(l, &old))
                && (t.elapsed() < Duration::from_secs(15) || old.depth() > 0))
                .then_some(old)
        });
        let selected = existing.or_else(best)?;
        if commit {
            *pinned = Some((Arc::downgrade(&selected), Instant::now()));
        }
        Some(selected)
    }
}
fn stream(p: &[u8]) -> bool {
    p.get(6) == Some(&NO_NEXT_HEADER)
        && p.get(IPV6_HEADER_LEN) == Some(&STREAM)
        && p.len() >= IPV6_HEADER_LEN + 6
}
impl PeerSink for MultiPath {
    fn flow_backlogged(&self, dest: crate::Addr, id: u32) -> bool {
        let leg = self
            .flows
            .lock()
            .unwrap()
            .get(&(dest, id))
            .and_then(Weak::upgrade);
        leg.map_or_else(
            || self.choose(false, false).is_some_and(|l| l.busy()),
            |l| l.busy(),
        )
    }

    fn send_stream(
        &self,
        kind: FrameType,
        payload: &[u8],
        dest: crate::Addr,
        id: u32,
        close: bool,
    ) -> io::Result<()> {
        let key = (dest, id);
        let legs = self.legs.lock().unwrap();
        let mut flows = self.flows.lock().unwrap();
        let pin = flows.get(&key).and_then(Weak::upgrade);
        let Some(leg) = pin
            .filter(|l| l.healthy() && legs.iter().any(|s| Arc::ptr_eq(s, l)))
            .or_else(|| {
                legs.iter()
                    .filter(|l| l.healthy())
                    .min_by_key(|l| {
                        // Spread independent resources over comparable circuits; do
                        // not force every second request onto a very slow leg.
                        let count = flows
                            .values()
                            .filter(|p| std::ptr::eq(p.as_ptr(), Arc::as_ptr(l)))
                            .count() as u64;
                        let cost = l.cost();
                        (
                            l.busy(),
                            cost.saturating_add(cost.saturating_mul(count.min(8)) / 3),
                        )
                    })
                    .cloned()
            })
        else {
            return Err(io::Error::new(
                io::ErrorKind::NotConnected,
                "no live leg to peer",
            ));
        };
        if close {
            flows.remove(&key);
        } else if flows.contains_key(&key) || flows.len() < 1024 {
            flows.insert(key, Arc::downgrade(&leg));
        } else {
            return Err(io::Error::new(
                io::ErrorKind::WouldBlock,
                "too many active streams",
            ));
        }
        let result = leg.push(kind, payload);
        if result.is_err() {
            flows.remove(&key);
        }
        result
    }

    fn stream_backlogged(&self) -> bool {
        self.choose(true, false).is_some_and(|l| l.busy())
    }
    fn send_frame(&self, t: FrameType, payload: &[u8]) -> io::Result<()> {
        self.choose(
            t == FrameType::Routed || (t == FrameType::Data && stream(payload)),
            true,
        )
        .ok_or_else(|| io::Error::new(io::ErrorKind::NotConnected, "no live leg to peer"))?
        .push(t, payload)
    }
}

pub(crate) type Frame = (FrameType, Vec<u8>);
// Same-stream frames are indivisible in order. A router can only group by
// the public address pair, never by an encrypted port, URL or stream id.
fn related(a: &Frame, b: &Frame) -> bool {
    if a.0 != b.0 {
        return false;
    }
    match a.0 {
        FrameType::Routed => a.1.get(..32) == b.1.get(..32),
        FrameType::RouteAnnounce => true,
        FrameType::Data if stream(&a.1) && stream(&b.1) => {
            a.1[8..40] == b.1[8..40] && a.1[41..45] == b.1[41..45]
        }
        FrameType::Data => true,
        _ => false,
    }
}
#[derive(Default)]
pub(crate) struct Schedule {
    pub queue: VecDeque<Frame>,
    fast: usize,
}
impl Schedule {
    pub fn pop(&mut self) -> Option<Frame> {
        let at = if self.fast >= 4 {
            0
        } else {
            self.queue
                .iter()
                .take(32)
                .enumerate()
                .find(|(i, f)| {
                    f.1.len() <= 1536 && !self.queue.iter().take(*i).any(|old| related(old, f))
                })
                .map(|(i, _)| i)
                .unwrap_or(0)
        };
        self.fast = if at == 0 { 0 } else { self.fast + 1 };
        self.queue.remove(at)
    }
}
#[cfg(test)]
mod tests {
    use super::*;

    fn leg_with_depth(
        depth: usize,
    ) -> (
        Arc<Leg>,
        tokio::sync::mpsc::UnboundedReceiver<(FrameType, Vec<u8>)>,
    ) {
        let (tx, rx) = tokio::sync::mpsc::unbounded_channel();
        let counter = Arc::new(AtomicUsize::new(depth));
        (Arc::new(Leg::new(tx, counter)), rx)
    }

    #[test]
    fn probes_are_leg_local_and_accept_one_matching_reply() {
        let (a, mut ar) = leg_with_depth(0);
        let (b, mut br) = leg_with_depth(0);
        a.probe();
        let (_, request) = ar.try_recv().unwrap();
        assert!(!b.control(&request));
        let (_, reply) = br.try_recv().unwrap();
        let mut bad = reply.clone();
        bad[8] ^= 1;
        assert!(!a.control(&bad));
        assert!(!a.control(&bad[..5]));
        assert!(a.control(&reply));
        assert!(!a.control(&reply));
        assert!(a.timing.lock().unwrap().rtt > 0);
    }

    #[test]
    fn lower_latency_wins_until_an_ordered_leg_is_busy() {
        let (a, mut ar) = leg_with_depth(0);
        let (b, mut br) = leg_with_depth(0);
        let mp = MultiPath::new();
        a.timing.lock().unwrap().update(900);
        b.timing.lock().unwrap().update(200);
        mp.add_leg(a.clone());
        mp.add_leg(b.clone());
        mp.send_frame(FrameType::Routed, b"one").unwrap();
        assert_eq!(br.try_recv().unwrap().1, b"one");
        b.timing.lock().unwrap().update(12000);
        mp.send_frame(FrameType::Routed, b"two").unwrap();
        assert_eq!(br.try_recv().unwrap().1, b"two");
        mp.send_frame(FrameType::Data, b"ping").unwrap();
        assert_eq!(ar.try_recv().unwrap().1, b"ping");
    }

    #[test]
    fn congested_circuits_adapt_and_queues_are_bounded() {
        let (leg, _rx) = leg_with_depth(0);
        leg.timing.lock().unwrap().update(200);
        let initial = leg.timing.lock().unwrap().target();
        leg.push(FrameType::Data, &[0; 16384]).unwrap();
        leg.drained(1, 16384, Duration::from_millis(100));
        let smaller = leg.timing.lock().unwrap().target();
        assert!(smaller < initial && smaller >= FLOOR);
        leg.queued.store(HARD_LIMIT, Ordering::Relaxed);
        assert!(leg.busy());
        assert_eq!(
            leg.push(FrameType::Data, b"x").unwrap_err().kind(),
            io::ErrorKind::WouldBlock
        );
        assert_eq!(leg.depth(), 0);
        leg.queued.store(0, Ordering::Relaxed);
        assert!(!leg.busy());
    }

    #[test]
    fn interactive_frames_can_pass_unrelated_bulk_but_never_overtake_their_stream() {
        let mut q = Schedule::default();
        q.queue.push_back((FrameType::Routed, vec![1; 8192]));
        q.queue.push_back((FrameType::Routed, vec![1; 105]));
        for _ in 0..6 {
            q.queue.push_back((FrameType::Routed, vec![2; 90]))
        }
        for _ in 0..4 {
            assert_eq!(q.pop().unwrap().1.len(), 90);
        }
        assert_eq!(q.pop().unwrap().1.len(), 8192);
        assert_eq!(q.pop().unwrap().1.len(), 105);
        let mut q = Schedule::default();
        for (id, n) in [(1, 4096), (1, 0), (2, 1)] {
            let mut data = vec![STREAM, 0, 0, 0, id, 1];
            data.resize(6 + n, 1);
            q.queue.push_back((
                FrameType::Data,
                crate::packet::build_ipv6([1; 16], [2; 16], &data),
            ));
        }
        assert_eq!(q.pop().unwrap().1[44], 2);
        assert!(q.pop().unwrap().1.len() > 4096);
        assert_eq!(q.pop().unwrap().1.len(), 46);
    }

    #[test]
    fn streams_and_opaque_frames_stay_on_one_leg_and_apply_backpressure() {
        let mp = MultiPath::new();
        let (first, mut rx) = leg_with_depth(STREAM_HIGH_WATER - 1);
        let (other, mut spare) = leg_with_depth(0);
        first.timing.lock().unwrap().update(70);
        mp.add_leg(Arc::clone(&first));
        mp.add_leg(other);
        assert!(!mp.stream_backlogged());
        let mut data = crate::packet::build_ipv6([1; 16], [2; 16], &[STREAM, 0, 0, 0, 5, 1]);
        mp.send_frame(FrameType::Data, &data).unwrap();
        assert!(mp.stream_backlogged());
        mp.send_frame(FrameType::Routed, b"opaque").unwrap();
        assert_eq!(rx.try_recv().unwrap().0, FrameType::Data);
        assert_eq!(rx.try_recv().unwrap().0, FrameType::Routed);
        assert!(spare.try_recv().is_err());
        data[6] = 6; // real TCP, even if the source port starts with STREAM
        mp.send_frame(FrameType::Data, &data).unwrap();
        assert_eq!(spare.try_recv().unwrap().1, data);
        first.outstanding.store(0, Ordering::Relaxed);
        assert!(!mp.stream_backlogged());
        drop(rx);
        mp.send_frame(FrameType::Routed, b"failover").unwrap();
        assert_eq!(spare.try_recv().unwrap().1, b"failover");
    }

    #[test]
    fn independent_resources_share_live_legs_without_reordering_or_tagging_ciphertext() {
        let mp = MultiPath::new();
        let (a, mut ra) = leg_with_depth(0);
        let (b, mut rb) = leg_with_depth(0);
        a.timing.lock().unwrap().update(300);
        b.timing.lock().unwrap().update(320);
        mp.add_leg(a.clone());
        mp.add_leg(b);
        for (dest, id, bytes, close) in [
            (1, 7, 1, false),
            (1, 8, 2, false),
            (1, 7, 3, false),
            (1, 8, 4, true),
            (1, 7, 5, true),
        ] {
            mp.send_stream(FrameType::Routed, &[bytes; 16], [dest; 16], id, close)
                .unwrap();
        }
        for x in [1, 3, 5] {
            assert_eq!(ra.try_recv().unwrap().1, [x; 16]);
        }
        for x in [2, 4] {
            assert_eq!(rb.try_recv().unwrap().1, [x; 16]);
        }
        assert!(mp.flows.lock().unwrap().is_empty());
    }

    #[test]
    fn picks_the_shortest_queue() {
        let mp = MultiPath::new();
        let (busy, _rb) = leg_with_depth(10);
        let (idle, mut ri) = leg_with_depth(0);
        mp.add_leg(Arc::clone(&busy));
        mp.add_leg(Arc::clone(&idle));

        mp.send_frame(FrameType::Data, b"x").unwrap();
        assert_eq!(
            idle.sent.load(Ordering::Relaxed),
            1,
            "idle leg must be used"
        );
        assert_eq!(
            busy.sent.load(Ordering::Relaxed),
            0,
            "busy leg must be skipped"
        );
        assert!(ri.try_recv().is_ok());
    }

    #[test]
    fn spreads_across_legs_as_queues_even_out() {
        // Both start empty, and each send raises the chosen leg's depth, so traffic should
        // alternate rather than pile onto one circuit.
        let mp = MultiPath::new();
        let (a, _ra) = leg_with_depth(0);
        let (b, _rb) = leg_with_depth(0);
        mp.add_leg(Arc::clone(&a));
        mp.add_leg(Arc::clone(&b));

        for _ in 0..10 {
            mp.send_frame(FrameType::Data, b"x").unwrap();
        }
        let (sa, sb) = (
            a.sent.load(Ordering::Relaxed),
            b.sent.load(Ordering::Relaxed),
        );
        assert_eq!(sa + sb, 10);
        assert!(
            sa > 0 && sb > 0,
            "both legs must carry traffic, got {sa}/{sb}"
        );
    }

    #[test]
    fn a_dead_leg_is_skipped_then_removed() {
        let mp = MultiPath::new();
        let (live, _rl) = leg_with_depth(0);
        let (dead, rd) = leg_with_depth(0);
        mp.add_leg(Arc::clone(&dead));
        mp.add_leg(Arc::clone(&live));
        drop(rd); // closes the dead leg's channel

        mp.send_frame(FrameType::Data, b"x").unwrap();
        assert_eq!(
            live.sent.load(Ordering::Relaxed),
            1,
            "must route around the dead leg"
        );

        assert_eq!(mp.remove_leg(&dead), 1);
        assert_eq!(mp.leg_count(), 1);
    }

    #[test]
    fn losing_every_leg_reports_disconnection() {
        let mp = MultiPath::new();
        let (only, ro) = leg_with_depth(0);
        mp.add_leg(Arc::clone(&only));
        assert_eq!(mp.remove_leg(&only), 0);
        assert!(mp.send_frame(FrameType::Data, b"x").is_err());
        drop(ro);
    }
}
