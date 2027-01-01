//! Passive, per-browser-lease Global HTTPS routing. No destination, payload,
//! circuit identifier or individual measurement leaves this module.
use std::{
    pin::Pin,
    sync::{Arc, Mutex},
    task::{Context, Poll},
    time::Duration,
};
use tokio::{
    io::{self, AsyncRead, AsyncWrite, ReadBuf},
    time::Instant,
};

const QUIET: Duration = Duration::from_secs(20);
const FIRST_REPLY: Duration = Duration::from_secs(3);
const SECOND: Duration = Duration::from_secs(1);
const KIB: usize = 1024;
const BULK: usize = 64 * KIB;
const MAX_SETUP_RETRIES: usize = 6;

// Only these two short-lived flags are shared across leases in one Global
// zone. Losing the zone drops both, even if a copy is still winding down.
#[derive(Default)]
pub(super) struct Load {
    web_until: Mutex<Option<Instant>>,
    mesh_until: Mutex<Option<Instant>>,
}

impl Load {
    pub(super) fn snapshot(&self, total: usize, slow: usize, now: Instant) -> bool {
        // One peer cannot delay a change. Expire even if FIND disappears.
        if slow >= 2 && 2 * slow >= total {
            *self.mesh_until.lock().unwrap() = Some(now + 3 * SECOND);
        }
        self.web_until
            .lock()
            .unwrap()
            .is_some_and(|until| now < until)
    }

    fn reserve(&self, now: Instant) {
        *self.web_until.lock().unwrap() = Some(now + 5 * SECOND);
    }

    // Onion services keep their existing circuit and retry budget. They only
    // signal competing mesh downloads, without running HTTPS route selection.
    pub(super) async fn relay_onion<B, R>(
        &self,
        browser: &mut B,
        remote: R,
        down: usize,
    ) -> io::Result<()>
    where
        B: AsyncRead + AsyncWrite + Unpin,
        R: AsyncRead + AsyncWrite + Unpin,
    {
        let mut meter = Meter {
            inner: remote,
            stats: None,
            load: self,
            pending: 0,
        };
        io::copy_bidirectional_with_sizes(browser, &mut meter, 8192, down).await?;
        Ok(())
    }

    fn crowded(&self, now: Instant) -> bool {
        self.mesh_until
            .lock()
            .unwrap()
            .is_some_and(|until| now < until)
    }
}

#[derive(Clone, Copy)]
enum Reason {
    Failed,
    Reply(Duration),
    Rate(usize),
}

// Epoch parity selects one of two Arti isolation groups. An old stream can
// keep delivering but cannot steer a later visit to the same group.
#[derive(Default)]
struct Choice {
    epoch: usize,
    changed: Option<Instant>,
    trial: Option<Reason>,
    followers: usize,
}

impl Choice {
    fn available(&self, now: Instant) -> bool {
        self.changed
            .is_none_or(|t| now.saturating_duration_since(t) >= QUIET)
    }

    fn switch(&mut self, trial: Option<Reason>, now: Instant) {
        self.epoch += 1;
        self.followers = 0;
        self.trial = trial;
        self.changed = Some(now);
    }

    fn observe(&mut self, epoch: usize, sample: Reason, slow: bool, now: Instant) {
        if epoch != self.epoch {
            return;
        }
        if self.available(now) {
            if slow {
                self.switch(Some(sample), now);
            }
            return;
        }
        // Compare like measurements. A noticeably worse trial goes back
        // to the last working group once, even during the quiet period.
        let worse = match (self.trial, sample) {
            (Some(Reason::Rate(old)), Reason::Rate(new)) => new < old * 4 / 5,
            (Some(Reason::Reply(old)), Reason::Reply(new)) => new > old + old / 4,
            (Some(Reason::Rate(_) | Reason::Reply(_)), Reason::Failed) => true,
            _ => return,
        };
        if worse {
            self.switch(None, now);
        } else {
            self.trial = None;
        }
    }

    fn failed(&mut self, epoch: usize, now: Instant) -> bool {
        let retry = epoch == self.epoch && self.available(now);
        self.observe(epoch, Reason::Failed, true, now);
        retry
    }
}

pub(super) struct Monitor {
    load: Arc<Load>,
    choice: Mutex<Choice>,
    // Only one in-progress setup per site can take the short deadline.
    pub(super) recovery: tokio::sync::Mutex<()>,
}

impl Monitor {
    pub(super) fn new(load: Arc<Load>) -> Self {
        Self {
            load,
            choice: Mutex::default(),
            recovery: tokio::sync::Mutex::new(()),
        }
    }

    pub(super) fn current(&self) -> (usize, bool) {
        let choice = self.choice.lock().unwrap();
        (choice.epoch, choice.available(Instant::now()))
    }

    fn failed(&self, epoch: usize, now: Instant) -> bool {
        self.choice.lock().unwrap().failed(epoch, now)
    }

    // A page can have several resource connections in setup on one failed
    // path. Only the first failure changes the path. Allow one replacement
    // per socket before handoff, with a shared cap for the whole group.
    pub(super) fn setup_failed(&self, epoch: usize, now: Instant) -> bool {
        let mut choice = self.choice.lock().unwrap();
        if epoch == choice.epoch {
            if choice.failed(epoch, now) {
                choice.followers = MAX_SETUP_RETRIES - 1;
                return true;
            }
        } else if epoch + 1 == choice.epoch && choice.followers > 0 && !choice.available(now) {
            choice.followers -= 1;
            return true;
        }
        false
    }

    pub(super) async fn relay<B, R>(
        &self,
        epoch: usize,
        browser: &mut B,
        remote: R,
        down: usize,
    ) -> io::Result<()>
    where
        B: AsyncRead + AsyncWrite + Unpin,
        R: AsyncRead + AsyncWrite + Unpin,
    {
        let stats = Mutex::new(Stats::default());
        let mut meter = Meter {
            inner: remote,
            stats: Some(&stats),
            load: &self.load,
            pending: 0,
        };
        let mut progress = Progress::new(Instant::now());
        let copy = io::copy_bidirectional_with_sizes(browser, &mut meter, 8192, down);
        tokio::pin!(copy);
        let mut tick = tokio::time::interval_at(Instant::now() + SECOND, SECOND);
        tick.set_missed_tick_behavior(tokio::time::MissedTickBehavior::Skip);
        loop {
            let done = tokio::select! {
                result = &mut copy => Some(result),
                _ = tick.tick() => None,
            };
            let now = Instant::now();
            let stats = *stats.lock().unwrap();
            progress.sample(self, epoch, &stats, now);
            if let Some(result) = done {
                // Optimistic TLS can discover a collapse after SOCKS success.
                // Steer future sockets only. Never retry browser bytes.
                if stats.sent.is_some() && stats.reply.is_none() && result.is_err() {
                    self.failed(epoch, now);
                }
                return result.map(|_| ());
            }
        }
    }
}

#[derive(Clone, Copy, Default)]
struct Stats {
    sent: Option<Instant>,
    reply: Option<Instant>,
    waiting: Option<Instant>,
    bytes: usize,
}

impl Stats {
    fn wrote(&mut self, n: usize, now: Instant) {
        self.sent.get_or_insert(now);
        // The first bytes back are often just the TLS handshake. Also
        // notice silence after a later substantial client write, ignoring
        // small control records and giving active uploads time to finish.
        if self.reply.is_some() && n >= 256 {
            self.waiting = Some(now);
        }
    }

    fn read(&mut self, n: usize, now: Instant) {
        self.reply.get_or_insert(now);
        self.waiting = None;
        self.bytes += n;
    }
}

struct Progress {
    since: Instant,
    last: usize,
    peak: usize,
    previous: Option<usize>,
    slow: usize,
    checked: bool,
    noticed_wait: Option<Instant>,
}

impl Progress {
    fn new(since: Instant) -> Self {
        Self {
            since,
            last: 0,
            peak: 0,
            previous: None,
            slow: 0,
            checked: false,
            noticed_wait: None,
        }
    }

    fn sample(&mut self, monitor: &Monitor, epoch: usize, stats: &Stats, now: Instant) {
        let Some(start) = stats.sent else {
            return;
        };
        let crowded = monitor.load.crowded(now);
        let limit = FIRST_REPLY + if crowded { SECOND } else { Duration::ZERO };
        if !self.checked {
            let elapsed = stats.reply.unwrap_or(now).saturating_duration_since(start);
            let slow = elapsed >= limit;
            if slow || stats.reply.is_some() {
                self.checked = true;
                if slow {
                    monitor.load.reserve(now);
                }
                monitor
                    .choice
                    .lock()
                    .unwrap()
                    .observe(epoch, Reason::Reply(elapsed), slow, now);
            }
        }
        if let Some(wait) = stats.waiting {
            let elapsed = now.saturating_duration_since(wait);
            if elapsed >= limit && self.noticed_wait != Some(wait) {
                self.noticed_wait = Some(wait);
                monitor.load.reserve(now);
                monitor
                    .choice
                    .lock()
                    .unwrap()
                    .observe(epoch, Reason::Reply(elapsed), true, now);
            }
        }
        let total = stats.bytes;
        let bytes = total - self.last;
        if bytes > 0 && total >= BULK {
            monitor.load.reserve(now);
        }
        let elapsed = now.saturating_duration_since(self.since);
        // Interval ticks follow the scheduled clock. A late wake-up can
        // leave 998 ms until the next tick. Keep those samples separate
        // and use the actual elapsed time to normalize the rate.
        if elapsed < Duration::from_millis(900) {
            return;
        }
        self.since = now;
        self.last = total;
        // Skip idle keep-alives, player pauses and incomplete intervals.
        // Compare consecutive active seconds, ignoring a single burst/dip.
        if bytes == 0 || total < 32 * KIB || elapsed > 2 * SECOND {
            self.previous = None;
            self.slow = 0;
            return;
        }
        let rate = bytes * 1000 / elapsed.as_millis() as usize;
        let threshold = (self.peak * 2 / 5).clamp(64 * KIB, 512 * KIB);
        if rate < threshold {
            self.slow += 1;
            monitor.load.reserve(now);
        } else {
            self.slow = 0;
        }
        if let Some(last) = self.previous {
            self.peak = self.peak.max(last.min(rate));
            monitor.choice.lock().unwrap().observe(
                epoch,
                Reason::Rate((rate + last) / 2),
                self.slow >= if crowded { 3 } else { 2 },
                now,
            );
        }
        self.previous = Some(rate);
    }
}

// Count only bytes accepted by the transport. Keep Tokio's normal
// bidirectional copy, flush, flow control and half-close semantics.
struct Meter<'a, R> {
    inner: R,
    stats: Option<&'a Mutex<Stats>>,
    load: &'a Load,
    pending: usize,
}

impl<R: AsyncRead + Unpin> AsyncRead for Meter<'_, R> {
    fn poll_read(
        mut self: Pin<&mut Self>,
        cx: &mut Context<'_>,
        buf: &mut ReadBuf<'_>,
    ) -> Poll<io::Result<()>> {
        let before = buf.filled().len();
        let result = Pin::new(&mut self.inner).poll_read(cx, buf);
        let received = buf.filled().len() - before;
        if received > 0 {
            if let Some(stats) = self.stats {
                stats.lock().unwrap().read(received, Instant::now());
            }
            // A fast transfer can finish before the first one-second tick.
            self.pending += received;
            if self.pending >= BULK {
                self.pending %= BULK;
                self.load.reserve(Instant::now());
            }
        }
        result
    }
}

impl<R: AsyncWrite + Unpin> AsyncWrite for Meter<'_, R> {
    fn poll_write(
        mut self: Pin<&mut Self>,
        cx: &mut Context<'_>,
        buf: &[u8],
    ) -> Poll<io::Result<usize>> {
        let result = Pin::new(&mut self.inner).poll_write(cx, buf);
        if let (Some(stats), Poll::Ready(Ok(n @ 1..))) = (self.stats, &result) {
            stats.lock().unwrap().wrote(*n, Instant::now());
        }
        result
    }
    fn poll_flush(mut self: Pin<&mut Self>, cx: &mut Context<'_>) -> Poll<io::Result<()>> {
        Pin::new(&mut self.inner).poll_flush(cx)
    }
    fn poll_shutdown(mut self: Pin<&mut Self>, cx: &mut Context<'_>) -> Poll<io::Result<()>> {
        Pin::new(&mut self.inner).poll_shutdown(cx)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use tokio::io::{AsyncReadExt, AsyncWriteExt};

    fn transfer(monitor: &Monitor, epoch: usize, start: Instant, kib: &[usize]) {
        let mut stats = Stats::default();
        stats.wrote(512, start);
        stats.read(1, start + Duration::from_millis(250));
        let mut progress = Progress::new(start);
        for (i, n) in kib.iter().enumerate() {
            let t = start + (i as u32 + 1) * SECOND;
            if *n > 0 {
                stats.read(n * KIB, t);
            }
            progress.sample(monitor, epoch, &stats, t);
        }
    }

    #[test]
    fn timer_jitter_does_not_merge_a_fast_second_with_a_slow_one() {
        let m = Monitor::new(Arc::default());
        let start = Instant::now();
        let mut p = Progress::new(start);
        let mut stats = Stats::default();
        stats.wrote(512, start);
        stats.read(1, start + Duration::from_millis(60));
        for (ms, kib) in [(1003, 1024), (2001, 1024), (3002, 200), (4001, 200)] {
            let now = start + Duration::from_millis(ms);
            stats.read(kib * KIB, now);
            p.sample(&m, 0, &stats, now);
            assert_eq!(m.current().0, usize::from(ms == 4001));
        }
    }

    #[test]
    fn setup_recovery_expires_and_does_not_cross_another_switch() {
        let m = Monitor::new(Arc::default());
        let now = Instant::now();
        assert!(m.setup_failed(0, now));
        assert!(!m.setup_failed(1, now));
        assert!(m.setup_failed(0, now));
        assert!(!m.setup_failed(0, now + QUIET));
        assert!(m.setup_failed(1, now + QUIET));
        assert!(!m.setup_failed(0, now + QUIET));
        for _ in 1..MAX_SETUP_RETRIES {
            assert!(m.setup_failed(1, now + QUIET));
        }
        assert!(!m.setup_failed(1, now + QUIET));
        assert_eq!(m.current().0, 2);
    }

    #[test]
    fn steady_slowdown_switches_once_and_ignores_old_samples() {
        let m = Monitor::new(Arc::default());
        let now = Instant::now();
        transfer(&m, 0, now, &[1200, 1200, 320, 250]);
        assert_eq!(m.current().0, 1);
        transfer(&m, 1, now + 5 * SECOND, &[800, 930, 930]);
        transfer(&m, 0, now + 30 * SECOND, &[40, 33, 32]);
        assert_eq!(m.current().0, 1);
        assert!(!m.failed(0, now + 40 * SECOND));
        assert!(m.failed(1, now + 40 * SECOND));
        assert_eq!(m.current().0, 2);
    }

    #[test]
    fn worse_trial_restores_working_circuit_without_bouncing() {
        let m = Monitor::new(Arc::default());
        let now = Instant::now();
        transfer(&m, 0, now, &[51, 55, 50]);
        transfer(&m, 1, now + 3 * SECOND, &[34, 34, 34]);
        assert_eq!(m.current().0, 2);
        transfer(&m, 2, now + 6 * SECOND, &[51, 55, 50]);
        assert_eq!(m.current().0, 2);
        assert!(!m.failed(0, now + 48 * SECOND));
    }

    #[test]
    fn bulky_downloads_reserve_capacity_but_pauses_and_small_pages_do_not_rotate() {
        let m = Monitor::new(Arc::default());
        let now = Instant::now();
        transfer(&m, 0, now, &[5, 2, 1, 3]);
        assert!(!m.load.snapshot(0, 0, now + 4 * SECOND));
        transfer(
            &m,
            0,
            now + 4 * SECOND,
            &[1000, 1000, 43, 800, 0, 0, 0, 0, 15, 900],
        );
        assert!(m.load.snapshot(0, 0, now + 14 * SECOND));
        assert!(!m.load.snapshot(0, 0, now + 19 * SECOND));
        assert_eq!(m.current().0, 0);
    }

    #[test]
    fn widespread_peer_pressure_allows_extra_time_and_expires() {
        let load = Arc::new(Load::default());
        let now = Instant::now();
        load.snapshot(1, 1, now);
        assert!(!load.crowded(now));
        load.snapshot(5, 2, now);
        assert!(!load.crowded(now));
        load.snapshot(4, 2, now);
        assert!(load.crowded(now));
        let m = Monitor::new(load.clone());
        transfer(&m, 0, now, &[48, 48]);
        assert_eq!(m.current().0, 0);
        assert!(!load.crowded(now + 3 * SECOND));
        transfer(&m, 0, now + 3 * SECOND, &[48, 48]);
        assert_eq!(m.current().0, 1);
        assert_eq!(Monitor::new(load).current().0, 0);
    }

    #[test]
    fn stall_timer_starts_on_client_data_and_covers_later_requests() {
        for after_handshake in [false, true] {
            let m = Monitor::new(Arc::default());
            let now = Instant::now();
            let mut p = Progress::new(now);
            let mut stats = Stats::default();
            p.sample(&m, 0, &stats, now + 8 * SECOND);
            stats.wrote(512, now + 8 * SECOND);
            if after_handshake {
                stats.read(4096, now + 9 * SECOND);
                stats.wrote(32, now + 10 * SECOND);
                p.sample(&m, 0, &stats, now + 14 * SECOND);
                stats.wrote(1024, now + 14 * SECOND);
            }
            let sent = now + if after_handshake { 14 } else { 8 } * SECOND;
            p.sample(&m, 0, &stats, sent + 2 * SECOND);
            assert_eq!(m.current().0, 0);
            p.sample(&m, 0, &stats, sent + 3 * SECOND);
            assert_eq!(m.current().0, 1);
            assert!(m.load.snapshot(0, 0, sent + 4 * SECOND));
            p.sample(&m, 0, &stats, sent + 10 * SECOND);
            assert!(!m.load.snapshot(0, 0, sent + 10 * SECOND));
        }
    }

    #[tokio::test]
    async fn onion_priority_starts_at_bulk_before_eof_and_expires() {
        let load = Arc::new(Load::default());
        let (mut browser, mut local) = io::duplex(BULK);
        let (mut server, remote) = io::duplex(BULK);
        let lease = load.clone();
        let copy = tokio::spawn(async move { lease.relay_onion(&mut local, remote, 32768).await });
        browser.write_all(b"query").await.unwrap();
        browser.shutdown().await.unwrap();
        let mut request = Vec::new();
        server.read_to_end(&mut request).await.unwrap();
        assert_eq!(request, b"query");
        for n in [1, BULK - 2, 1, BULK] {
            let data = vec![0x35; n];
            server.write_all(&data).await.unwrap();
            let mut read = vec![0; n];
            browser.read_exact(&mut read).await.unwrap();
            assert_eq!(read, data);
            if n == BULK - 2 {
                assert!(!load.snapshot(0, 0, Instant::now()));
            }
        }
        assert!(load.snapshot(0, 0, Instant::now()));
        assert!(!load.snapshot(0, 0, Instant::now() + 6 * SECOND));
        server.shutdown().await.unwrap();
        copy.await.unwrap().unwrap();
    }

    #[tokio::test]
    async fn a_switch_never_duplicates_browser_bytes_or_interrupts_the_old_download() {
        let m = Arc::new(Monitor::new(Arc::default()));
        let (mut browser, mut local) = io::duplex(1024);
        let (mut server, remote) = io::duplex(1024);
        let lease = m.clone();
        let copy = tokio::spawn(async move { lease.relay(0, &mut local, remote, 32768).await });
        browser.write_all(b"one submission").await.unwrap();
        browser.shutdown().await.unwrap();
        let mut request = Vec::new();
        server.read_to_end(&mut request).await.unwrap();
        assert_eq!(request, b"one submission");
        server.write_all(b"first").await.unwrap();
        let mut partial = [0; 5];
        browser.read_exact(&mut partial).await.unwrap();
        assert_eq!(&partial, b"first");
        assert!(m.failed(0, Instant::now()));
        assert_eq!(m.current().0, 1);
        server.write_all(b"last").await.unwrap();
        server.shutdown().await.unwrap();
        let mut tail = Vec::new();
        browser.read_to_end(&mut tail).await.unwrap();
        assert_eq!(tail, b"last");
        copy.await.unwrap().unwrap();
    }
}
