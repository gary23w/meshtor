//! Link-local measurements for negotiated Global connections only.
//! Neither endpoint supplies a clock, a score or information about other peers.
use rand_core::{OsRng, RngCore};
use std::time::Duration;
use tokio::time::Instant;

pub(super) const INTERVAL: Duration = Duration::from_secs(6);
const IDLE: Duration = Duration::from_secs(24);
const DEAD: Duration = Duration::from_secs(18);
pub(super) const HELLO: &[u8] = b"\0Q1";
pub(super) const PING: u8 = 1;
pub(super) const PONG: u8 = 2;

pub(super) enum Control {
    Ready,
    Echo([u8; 8]),
}

#[derive(Default)]
pub(super) struct Link {
    pending: Option<([u8; 8], Instant)>,
    next_idle: Option<Instant>,
    rtt_ms: Option<u32>,
    pub(super) weak: bool,
}

impl Link {
    // A link is ordered and reliable. Leave a slow reply a chance to arrive
    // instead of replacing its nonce or piling probes up behind it.
    pub(super) fn probe(&mut self, now: Instant, active: bool) -> anyhow::Result<Option<[u8; 8]>> {
        if let Some((_, start)) = self.pending {
            let elapsed = now.saturating_duration_since(start);
            anyhow::ensure!(elapsed < DEAD);
            if elapsed >= INTERVAL {
                self.weak = true;
            }
            return Ok(None);
        }
        if !active && self.next_idle.is_some_and(|due| now < due) {
            return Ok(None);
        }
        let token = OsRng.next_u64().to_be_bytes();
        self.pending = Some((token, now));
        self.next_idle = Some(now + IDLE);
        Ok(Some(token))
    }

    pub(super) fn reply(&mut self, token: [u8; 8], now: Instant) {
        let Some((expected, start)) = self.pending else {
            return;
        };
        if token != expected {
            return;
        }
        self.pending = None;
        let ms = now
            .saturating_duration_since(start)
            .as_millis()
            .clamp(1, 6000) as u32;
        // React to a single slow measurement in the ranking, but only look
        // for a spare after repeated slowness. Recover below a lower threshold.
        if ms < 2000 {
            self.weak = false;
        } else if ms >= 3000 && self.rtt_ms.is_some_and(|old| old >= 3000) {
            self.weak = true;
        }
        self.rtt_ms = Some(self.rtt_ms.map_or(ms, |old| (old + ms) / 2));
    }

    // FIND reports positive costs in milliseconds. Zero means the link
    // stalled or can't accept bulk traffic. Omit unmeasured, idle peers.
    pub(super) fn cost(&self, now: Instant, queued: usize, room: bool) -> Option<u32> {
        let rtt = self.rtt_ms.unwrap_or(1500);
        let overdue = Duration::from_millis(u64::from((2 * rtt).clamp(1500, 6000)));
        if !room
            || self
                .pending
                .is_some_and(|(_, start)| now.saturating_duration_since(start) >= overdue)
        {
            return Some(0);
        }
        if queued == 0 {
            return self.rtt_ms;
        }
        Some(rtt + queued as u32 * (rtt / 4).max(50))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_the_outstanding_nonce_updates_the_local_cost() {
        let now = Instant::now();
        let mut link = Link::default();
        assert_eq!(link.cost(now, 0, true), None);
        let token = link.probe(now, false).unwrap().unwrap();
        let mut wrong = token;
        wrong[0] ^= 1;
        link.reply(wrong, now);
        assert_eq!(link.cost(now, 0, true), None);
        link.reply(token, now + Duration::from_millis(200));
        link.reply(token, now + Duration::from_secs(2));
        assert_eq!(link.cost(now, 0, true), Some(200));
        assert!(link.cost(now, 5, true).unwrap() > 200);
        assert_eq!(link.cost(now, 0, false), Some(0));
        assert_eq!(link.probe(now + INTERVAL, false).unwrap(), None);
        let next = link.probe(now + IDLE, false).unwrap().unwrap();
        link.reply(next, now + IDLE + Duration::from_millis(600));
        assert_eq!(link.cost(now + IDLE, 0, true), Some(400));
    }

    #[test]
    fn stall_demotes_before_discovery_and_allows_recovery() {
        let mut link = Link::default();
        let start = Instant::now();
        let initial = link.probe(start, false).unwrap().unwrap();
        link.reply(initial, start + Duration::from_millis(100));
        let now = start + INTERVAL;
        let token = link.probe(now, true).unwrap().unwrap();
        assert_eq!(link.cost(now + Duration::from_secs(1), 0, true), Some(100));
        assert_eq!(
            link.cost(now + Duration::from_millis(1500), 0, true),
            Some(0)
        );
        assert!(!link.weak);
        assert_eq!(link.probe(now + INTERVAL, true).unwrap(), None);
        assert!(link.weak);
        link.reply(token, now + INTERVAL);
        assert!(link.cost(now + INTERVAL, 0, true).unwrap() > 100);
        let t = now + INTERVAL * 2;
        let fresh = link.probe(t, true).unwrap().unwrap();
        link.reply(fresh, t + Duration::from_millis(120));
        assert!(!link.weak);
        let t = t + INTERVAL;
        assert!(link.probe(t, true).unwrap().is_some());
        assert!(link.probe(t + DEAD, true).is_err());
    }
}
