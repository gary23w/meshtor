//! Fixed-size authenticated records. Standard sends on demand. TFC sends on
//! a local clock independent of the queue, with two offers for faster cover.

use crate::crypto::{Session, MAX_PLAINTEXT, TAG_LEN};
use std::collections::VecDeque;
use std::io::{self, ErrorKind};
#[cfg(test)]
use std::sync::atomic::AtomicBool;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};
use zeroize::Zeroizing;

// One Tor relay payload per normal tick. In a mutually approved fast minute
// send 40 records every 40 ms, including the same cover when the queue is empty.
pub const CELL: usize = 498;
pub const PERIOD: Duration = Duration::from_millis(80);
const FAST_PERIOD: Duration = Duration::from_millis(40);
const FAST_CELLS: usize = 40;
const HEARTBEAT: Duration = Duration::from_secs(15);
const STANDARD: u8 = 2;
const UNKNOWN: u8 = 3;
const MAX_PACKED: usize = 32;
const BODY: usize = CELL - TAG_LEN;
#[cfg(test)]
pub(crate) const DATA: usize = BODY - 3;
pub(crate) type Shared = Arc<Mutex<Session>>;
pub const MAX_LINKS: usize = 16;
static LINKS: AtomicUsize = AtomicUsize::new(0);
static POLICY: Mutex<Policy> = Mutex::new(Policy {
    cover: false,
    offer: Offer::Steady,
});
static FAST_LINKS: AtomicUsize = AtomicUsize::new(0);
static REPORTING: AtomicUsize = AtomicUsize::new(0);
static COVERED: AtomicUsize = AtomicUsize::new(0);

struct Policy {
    cover: bool,
    offer: Offer,
}

/// Only the local operator selects outgoing cover. Switching it off revokes
/// all fast offers, including for connections that have yet to open.
pub fn set_cover(enable: bool) {
    let mut policy = POLICY.lock().unwrap();
    policy.cover = enable;
    if !enable {
        policy.offer = Offer::Steady;
    }
}

pub fn cover_status() -> (bool, usize, usize) {
    let reporting = REPORTING.load(Ordering::Relaxed);
    (
        POLICY.lock().unwrap().cover,
        COVERED.load(Ordering::Relaxed).min(reporting),
        reporting,
    )
}

#[derive(Clone, Copy)]
enum Offer {
    Steady,
    FirstLink,
    Until(Instant),
}

impl Offer {
    fn start(now: Instant) -> Self {
        Self::Until(now + Duration::from_secs(60))
    }

    fn connected(&mut self, now: Instant) {
        if matches!(self, Self::FirstLink) {
            *self = Self::start(now);
        }
    }

    fn remaining(self, now: Instant) -> Duration {
        match self {
            Self::Until(end) => end.saturating_duration_since(now),
            _ => Duration::ZERO,
        }
    }
}

/// The standalone command can spend longer bootstrapping than the offer.
/// Start its single minute on the first authenticated connection.
pub fn offer_on_first_link() {
    *POLICY.lock().unwrap() = Policy {
        cover: true,
        offer: Offer::FirstLink,
    };
}

/// Local policy only. Expiration is monotonic. A peer cannot arm or renew it.
pub fn offer_fast(enable: bool) {
    let mut policy = POLICY.lock().unwrap();
    policy.offer = if enable && policy.cover {
        Offer::start(Instant::now())
    } else {
        Offer::Steady
    };
}

pub fn rate_status() -> (u64, usize) {
    let left = POLICY.lock().unwrap().offer.remaining(Instant::now());
    (
        left.as_millis().div_ceil(1000) as u64,
        FAST_LINKS.load(Ordering::Relaxed),
    )
}

struct Remote(std::sync::atomic::AtomicU8);

impl Default for Remote {
    fn default() -> Self {
        Self(std::sync::atomic::AtomicU8::new(UNKNOWN))
    }
}

impl Remote {
    fn report(&self, flag: u8) {
        let old = self.0.swap(flag, Ordering::Relaxed);
        if old == UNKNOWN {
            REPORTING.fetch_add(1, Ordering::Relaxed);
        }
        if old < STANDARD && flag >= STANDARD {
            COVERED.fetch_sub(1, Ordering::Relaxed);
        } else if old >= STANDARD && flag < STANDARD {
            COVERED.fetch_add(1, Ordering::Relaxed);
        }
    }
}

impl Drop for Remote {
    fn drop(&mut self) {
        let old = *self.0.get_mut();
        if old < STANDARD {
            COVERED.fetch_sub(1, Ordering::Relaxed);
        }
        if old != UNKNOWN {
            REPORTING.fetch_sub(1, Ordering::Relaxed);
        }
    }
}

#[derive(Clone, Default)]
pub(crate) struct Pace {
    peer: Arc<Remote>,
    #[cfg(test)]
    forced_cover: Arc<AtomicBool>,
    #[cfg(test)]
    consent: Arc<AtomicBool>,
}

impl Pace {
    pub(crate) fn connected() -> Self {
        POLICY.lock().unwrap().offer.connected(Instant::now());
        Self::default()
    }

    #[cfg(test)]
    pub(crate) fn in_lab(choice: Arc<AtomicBool>) -> Self {
        Self {
            forced_cover: Arc::new(AtomicBool::new(true)),
            consent: choice,
            ..Self::default()
        }
    }

    fn flag(&self) -> u8 {
        #[cfg(test)]
        if self.forced_cover.load(Ordering::Relaxed) {
            return self.consent.load(Ordering::Relaxed) as u8;
        }
        let policy = POLICY.lock().unwrap();
        if policy.cover {
            (!policy.offer.remaining(Instant::now()).is_zero()) as u8
        } else {
            STANDARD
        }
    }

    fn fast(&self, flag: u8) -> bool {
        flag == 1 && self.peer.0.load(Ordering::Relaxed) == 1
    }

    #[cfg(test)]
    fn period(&self) -> Duration {
        if self.fast(self.flag()) {
            FAST_PERIOD
        } else {
            PERIOD
        }
    }
}

// Anchor writes to the previous scheduled instant. Encoding an occupied
// slot must not advance or permanently shift the clock. Skip a missed slot.
pub(crate) fn next_slot(previous: Instant, now: Instant, period: Duration) -> Instant {
    let next = previous + period;
    if next <= now {
        now + period
    } else {
        next
    }
}

#[derive(Default)]
pub(crate) struct Transmitter {
    fast: bool,
    slot: Option<Instant>,
    last_standard: Option<Instant>,
    pub(crate) wire: Vec<u8>,
}

impl Drop for Transmitter {
    fn drop(&mut self) {
        self.set_fast(false);
    }
}

impl Transmitter {
    fn set_fast(&mut self, fast: bool) {
        if fast != self.fast {
            self.fast = fast;
            if fast {
                FAST_LINKS.fetch_add(1, Ordering::Relaxed);
            } else {
                FAST_LINKS.fetch_sub(1, Ordering::Relaxed);
            }
        }
    }

    // A waiting Standard sender can wake on a message. A protected sender
    // always waits until its scheduled instant, including on a mode change.
    pub(crate) fn wait(&mut self, pace: &Pace, busy: bool) -> Duration {
        if pace.flag() == STANDARD {
            self.slot = None;
            return if busy { Duration::ZERO } else { PERIOD };
        }
        let now = Instant::now();
        self.slot
            .get_or_insert(now + PERIOD)
            .saturating_duration_since(now)
    }

    pub(crate) fn remaining(&self) -> Duration {
        self.slot.map_or(Duration::ZERO, |s| {
            s.saturating_duration_since(Instant::now())
        })
    }

    pub(crate) fn written(&mut self) {
        if let Some(slot) = self.slot {
            let period = if self.fast { FAST_PERIOD } else { PERIOD };
            self.slot = Some(next_slot(slot, Instant::now(), period));
        }
    }

    // Sample policy once per flush. Never use queue occupancy to select
    // protected timing, cover volume or fast mode.
    pub(crate) fn prepare(
        &mut self,
        pace: &Pace,
        keys: &Shared,
        mut batch: Option<&mut Batch>,
    ) -> io::Result<()> {
        self.wire.clear();
        let flag = pace.flag();
        self.set_fast(pace.fast(flag));
        if flag == STANDARD {
            self.slot = None;
            if batch.is_none() && self.last_standard.is_some_and(|t| t.elapsed() < HEARTBEAT) {
                return Ok(());
            }
            self.last_standard = Some(Instant::now());
        } else {
            self.last_standard = None;
            if self.slot.is_none() {
                self.slot = Some(Instant::now() + PERIOD);
                return Ok(());
            }
        }
        let count = if self.fast || flag == STANDARD {
            FAST_CELLS
        } else {
            1
        };
        self.wire.reserve(count * CELL);
        for _ in 0..count {
            let mut body = Zeroizing::new([0; BODY]);
            body[0] = flag;
            if let Some(b) = batch.as_deref_mut() {
                b.pack(&mut body[1..]);
            }
            let encrypted = keys
                .lock()
                .unwrap()
                .seal_cell(&body[..])
                .map_err(io::Error::other)?;
            self.wire.extend_from_slice(&encrypted);
            if flag == STANDARD && batch.as_ref().is_none_or(|b| b.done()) {
                break;
            }
        }
        Ok(())
    }
}

pub(crate) struct Permit(());
pub(crate) fn reserve() -> io::Result<Permit> {
    LINKS
        .fetch_update(Ordering::Relaxed, Ordering::Relaxed, |n| {
            (n < MAX_LINKS).then_some(n + 1)
        })
        .map_err(|_| io::Error::other("mesh link budget reached"))?;
    Ok(Permit(()))
}

impl Drop for Permit {
    fn drop(&mut self) {
        LINKS.fetch_sub(1, Ordering::Relaxed);
    }
}

fn check(valid: bool, reason: &'static str) -> io::Result<()> {
    if valid {
        Ok(())
    } else {
        Err(io::Error::new(ErrorKind::InvalidData, reason))
    }
}

/// Each length includes this fragment and all that remain of this frame.
/// Several whole frames and the beginning of another can share one record.
pub(crate) struct Batch {
    frames: VecDeque<Zeroizing<Vec<u8>>>,
    offset: usize,
}

impl Batch {
    pub(crate) fn new(frames: Vec<Vec<u8>>) -> io::Result<Self> {
        check(
            (1..=MAX_PACKED).contains(&frames.len()),
            "invalid frame count",
        )?;
        check(
            frames
                .iter()
                .all(|f| (1..=MAX_PLAINTEXT).contains(&f.len())),
            "invalid frame size",
        )?;
        check(
            frames.iter().map(Vec::len).sum::<usize>() <= 128 * 1024,
            "oversize batch",
        )?;
        Ok(Self {
            frames: frames.into_iter().map(Zeroizing::new).collect(),
            offset: 0,
        })
    }

    pub(crate) fn done(&self) -> bool {
        self.frames.is_empty()
    }

    fn pack(&mut self, mut dest: &mut [u8]) {
        while dest.len() > 2 {
            let Some(frame) = self.frames.front() else {
                break;
            };
            let rest = &frame[self.offset..];
            let n = (dest.len() - 2).min(rest.len());
            dest[..2].copy_from_slice(&(rest.len() as u16).to_be_bytes());
            dest[2..2 + n].copy_from_slice(&rest[..n]);
            if n < rest.len() {
                self.offset += n;
                break;
            }
            self.frames.pop_front();
            self.offset = 0;
            dest = &mut dest[2 + n..];
        }
    }
}

/// One reader per direction. Validate a complete record before publishing
/// any of its frames. Retain partial frames across subsequent reads.
pub(crate) struct Assembly {
    pace: Pace,
    remaining: usize,
    bytes: Zeroizing<Vec<u8>>,
    ready: VecDeque<Zeroizing<Vec<u8>>>,
    next: Instant,
    drain_until: Instant,
}

impl Assembly {
    pub(crate) fn new(pace: Pace) -> Self {
        let now = Instant::now();
        Self {
            pace,
            remaining: 0,
            bytes: Zeroizing::default(),
            ready: VecDeque::new(),
            next: now,
            drain_until: now,
        }
    }

    #[cfg(test)]
    pub(crate) fn approve_fast_in_lab(&self) {
        self.pace.forced_cover.store(true, Ordering::Relaxed);
        self.pace.consent.store(true, Ordering::Relaxed);
    }

    pub(crate) fn take(&mut self) -> Option<Zeroizing<Vec<u8>>> {
        self.ready.pop_front()
    }

    // A peer cannot force unlimited cover decoding. Allow jitter, and a
    // bounded drain for fast records already in flight on a congested path.
    fn timing(&self, now: Instant) -> (Duration, Duration) {
        if self.pace.peer.0.load(Ordering::Relaxed) == STANDARD {
            // Bound decoding even for a peer that sends continuous empty records.
            (Duration::from_micros(100), Duration::from_millis(20))
        } else if now < self.drain_until {
            (FAST_PERIOD / FAST_CELLS as u32, FAST_PERIOD * 4)
        } else {
            (PERIOD, PERIOD * 8)
        }
    }

    pub(crate) fn delay(&self) -> Duration {
        let now = Instant::now();
        let (_, burst) = self.timing(now);
        self.next.saturating_duration_since(now + burst)
    }

    pub(crate) fn push(&mut self, body: &[u8]) -> io::Result<()> {
        check(body.len() == BODY && body[0] <= STANDARD, "bad record")?;
        let mut rest = &body[1..];
        let mut complete = VecDeque::new();
        while rest.len() > 2 {
            let left = u16::from_be_bytes([rest[0], rest[1]]) as usize;
            if left == 0 {
                break;
            }
            check(left <= MAX_PLAINTEXT, "oversized frame")?;
            check(
                self.remaining == 0 || left == self.remaining,
                "bad continuation",
            )?;
            let n = left.min(rest.len() - 2);
            self.bytes.extend_from_slice(&rest[2..2 + n]);
            self.remaining = left - n;
            rest = &rest[2 + n..];
            if self.remaining == 0 {
                check(complete.len() < MAX_PACKED, "too many frames")?;
                complete.push_back(std::mem::take(&mut self.bytes));
            }
        }
        check(
            self.remaining == 0 || rest.is_empty(),
            "missing continuation",
        )?;
        check(rest.iter().all(|b| *b == 0), "bad padding")?;
        check(self.ready.is_empty(), "undrained frames")?;
        self.ready = complete;
        self.pace.peer.report(body[0]);
        let now = Instant::now();
        if self.pace.fast(self.pace.flag()) {
            self.drain_until = now + Duration::from_secs(3);
        }
        let (cost, _) = self.timing(now);
        self.next = self.next.max(now) + cost;
        Ok(())
    }
}

#[cfg(test)]
pub(crate) fn cell(remaining: &[u8]) -> Zeroizing<[u8; BODY]> {
    let mut body = Zeroizing::new([0; BODY]);
    let n = DATA.min(remaining.len());
    body[1..3].copy_from_slice(&(remaining.len() as u16).to_be_bytes());
    body[3..3 + n].copy_from_slice(&remaining[..n]);
    body
}

#[cfg(feature = "tor")]
pub(crate) use paced::{Receiver, Sender};

#[cfg(feature = "tor")]
mod paced {
    use super::*;
    use anyhow::{Context, Result};
    use futures::io::{AsyncReadExt, AsyncWriteExt};
    use tokio::sync::{mpsc, oneshot};

    struct Pending {
        batch: Batch,
        sent: oneshot::Sender<()>,
    }

    pub(crate) struct Sender {
        tx: mpsc::Sender<Pending>,
        task: tokio::task::JoinHandle<()>,
    }

    impl Drop for Sender {
        fn drop(&mut self) {
            self.task.abort();
        }
    }

    impl Sender {
        pub(crate) fn start<W: AsyncWriteExt + Unpin + Send + 'static>(
            stream: W,
            session: Shared,
            permit: Permit,
            pace: Pace,
        ) -> Self {
            let (tx, rx) = mpsc::channel(1);
            let task = tokio::spawn(async move {
                let _permit = permit;
                let _ = pump(stream, session, rx, pace).await;
            });
            Self { tx, task }
        }

        pub(crate) async fn send(&self, frame: Vec<u8>) -> Result<()> {
            self.send_many(vec![frame]).await
        }

        pub(crate) async fn send_many(&self, frames: Vec<Vec<u8>>) -> Result<()> {
            let batch = Batch::new(frames)?;
            let (sent, done) = oneshot::channel();
            self.tx
                .send(Pending { batch, sent })
                .await
                .map_err(|_| anyhow::anyhow!("link closed"))?;
            done.await.context("mesh write failed")
        }
    }

    async fn pump<W: AsyncWriteExt + Unpin>(
        mut stream: W,
        session: Shared,
        mut rx: mpsc::Receiver<Pending>,
        pace: Pace,
    ) -> Result<()> {
        let mut pending: Option<Pending> = None;
        let mut output = Transmitter::default();
        loop {
            let wait = output.wait(&pace, pending.is_some());
            if pending.is_none() {
                match tokio::time::timeout(wait, rx.recv()).await {
                    Ok(Some(p)) => pending = Some(p),
                    Ok(None) => return Ok(()),
                    Err(_) => (),
                }
            }
            let remaining = output.remaining();
            if !remaining.is_zero() {
                tokio::time::sleep(remaining).await;
            }
            output.prepare(&pace, &session, pending.as_mut().map(|p| &mut p.batch))?;
            if output.wire.is_empty() {
                continue;
            }
            tokio::time::timeout(Duration::from_secs(30), async {
                stream.write_all(&output.wire).await?;
                stream.flush().await
            })
            .await
            .context("stalled mesh writer")??;
            output.written();
            if pending.as_ref().is_some_and(|p| p.batch.done()) {
                let _ = pending.take().unwrap().sent.send(());
            }
        }
    }

    pub(crate) struct Receiver(Assembly);
    impl Receiver {
        pub(crate) fn new(pace: Pace) -> Self {
            Self(Assembly::new(pace))
        }

        pub(crate) async fn receive<R: AsyncReadExt + Unpin>(
            &mut self,
            stream: &mut R,
            session: &Shared,
        ) -> Result<Zeroizing<Vec<u8>>> {
            let mut wire = [0; CELL];
            loop {
                if let Some(frame) = self.0.take() {
                    return Ok(frame);
                }
                let delay = self.0.delay();
                if !delay.is_zero() {
                    tokio::time::sleep(delay).await;
                }
                tokio::time::timeout(Duration::from_secs(45), stream.read_exact(&mut wire))
                    .await
                    .context("stalled mesh reader")??;
                let plain = Zeroizing::new(session.lock().unwrap().open_cell(&wire)?);
                self.0.push(&plain)?;
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn assemble() -> Assembly {
        Assembly::new(Pace::default())
    }

    #[test]
    fn only_canonical_bounded_fragments_reassemble() {
        for n in [1, DATA - 1, DATA, DATA + 1, MAX_PLAINTEXT] {
            let bytes: Vec<u8> = (0..n).map(|v| v as u8).collect();
            let mut rx = assemble();
            rx.push(&cell(&[])[..]).unwrap();
            assert!(rx.take().is_none());
            for pos in (0..n).step_by(DATA) {
                rx.push(&cell(&bytes[pos..])[..]).unwrap();
                if pos + DATA < n {
                    assert!(rx.take().is_none());
                }
            }
            assert_eq!(*rx.take().unwrap(), bytes);
        }
        let mut rx = assemble();
        assert!(rx.push(&[0; 10]).is_err());
        let mut bad = cell(&[]);
        bad[BODY - 1] = 7;
        assert!(rx.push(&bad[..]).is_err());
        assert!(rx.push(&cell(&vec![0; MAX_PLAINTEXT + 1])[..]).is_err());
        rx.push(&cell(&[0; DATA + 1])[..]).unwrap();
        assert!(rx.push(&cell(&[])[..]).is_err());
        assert!(rx.push(&cell(&[7; 2])[..]).is_err());
    }

    #[test]
    fn packed_frames_span_records_and_reject_malformed_tails() {
        let frames = vec![
            vec![3; 1],
            vec![2; 32],
            vec![7; DATA * 2],
            vec![1; DATA - 45],
            vec![4; 12],
        ];
        let mut batch = Batch::new(frames.clone()).unwrap();
        let mut rx = assemble();
        let mut observed = Vec::new();
        let mut slots = 0;
        while !batch.done() {
            let mut body = [0; BODY];
            batch.pack(&mut body[1..]);
            rx.push(&body).unwrap();
            while let Some(frame) = rx.take() {
                observed.push(frame.to_vec());
            }
            slots += 1;
        }
        assert_eq!(observed, frames);
        assert_eq!(slots, 4);
        let mut corrupt = cell(&[8; 14]);
        corrupt[BODY - 1] = 1;
        assert!(rx.push(&corrupt[..]).is_err());
        assert!(rx.take().is_none());
        assert!(Batch::new(vec![vec![1]; 33]).is_err());
        assert!(Batch::new(vec![vec![1; MAX_PLAINTEXT]; 3]).is_err());
    }

    #[test]
    fn clock_skips_overruns_and_keeps_its_phase_under_load() {
        let slot = Instant::now();
        for period in [PERIOD, FAST_PERIOD] {
            assert_eq!(next_slot(slot, slot, period), slot + period);
            assert_eq!(next_slot(slot, slot + period / 2, period), slot + period);
            let late = slot + period * 3;
            assert_eq!(next_slot(slot, late, period), late + period);
        }
    }

    #[test]
    fn offers_wait_for_authentication_and_never_renew_on_reconnect() {
        let now = Instant::now();
        let mut offer = Offer::FirstLink;
        let joined = now + Duration::from_secs(210);
        assert!(offer.remaining(joined).is_zero());
        offer.connected(joined);
        assert_eq!(offer.remaining(joined), Duration::from_secs(60));
        offer.connected(joined + Duration::from_secs(58));
        assert_eq!(
            offer.remaining(joined + Duration::from_secs(59)),
            Duration::from_secs(1)
        );
        assert!(offer.remaining(joined + Duration::from_secs(60)).is_zero());
        offer.connected(joined + Duration::from_secs(65));
        assert!(offer.remaining(joined + Duration::from_secs(65)).is_zero());
    }

    #[test]
    fn fast_needs_both_choices_and_ignores_data() {
        let consent = Arc::new(AtomicBool::new(false));
        let pace = Pace::in_lab(consent.clone());
        let mut rx = Assembly::new(pace.clone());
        let mut offer = cell(&[]);
        offer[0] = 1;
        rx.push(&offer[..]).unwrap();
        assert_eq!(pace.period(), PERIOD);
        consent.store(true, Ordering::Relaxed);
        assert_eq!(pace.period(), FAST_PERIOD);
        let mut data = cell(&[8; 30]);
        data[0] = 1;
        rx.push(&data[..]).unwrap();
        assert_eq!(pace.period(), FAST_PERIOD);
        rx.take().unwrap();
        rx.push(&cell(&[])[..]).unwrap();
        assert_eq!(pace.period(), PERIOD);
        offer[0] = STANDARD;
        rx.push(&offer[..]).unwrap();
        assert_eq!(pace.flag(), 1);
        assert_eq!(pace.period(), PERIOD);
        offer[0] = UNKNOWN;
        assert!(rx.push(&offer[..]).is_err());
    }
}
