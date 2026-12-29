//! Prefer short authenticated paths. Sample the complete round trip to an
//! explicit web destination before choosing between equal-hop alternatives.
//! Path costs, outstanding tokens and queue estimates never leave this node.
use std::collections::HashMap;
use std::time::{Duration, Instant};
pub const ADDR_LEN: usize = 16;
pub type Addr = [u8; ADDR_LEN];

#[derive(Debug, Clone)]
pub struct Route {
    pub next_hop: Addr,
    pub metric: u16,
    pub learned: Instant,
}

const IDLE: Duration = Duration::from_secs(15);
const MAX_PATHS: usize = 8;

const SAMPLE_TTL: Duration = Duration::from_secs(60);
const PROBE_TIMEOUT: Duration = Duration::from_secs(12);
const RESAMPLE: Duration = Duration::from_secs(30);

#[derive(Default)]
struct PathTime {
    pending: Option<([u8; 16], Instant)>,
    measured: Option<(u64, Instant)>,
    last: Option<Instant>,
}

pub struct RoutingTable {
    times: HashMap<(Addr, Addr), PathTime>,
    routes: HashMap<Addr, Vec<Route>>,
    cost: HashMap<Addr, (u64, Instant)>,
    active: HashMap<Addr, (Addr, Instant)>,
    ttl: Duration,
}

impl RoutingTable {
    pub fn new(ttl: Duration) -> Self {
        Self {
            routes: HashMap::new(),
            cost: HashMap::new(),
            times: HashMap::new(),
            active: HashMap::new(),
            ttl,
        }
    }

    pub fn update(&mut self, dest: Addr, next_hop: Addr, metric: u16) -> bool {
        let ttl = self.ttl;
        let choices = self.routes.entry(dest).or_default();
        choices.retain(|r| r.learned.elapsed() < ttl);
        let new = Route {
            next_hop,
            metric,
            learned: Instant::now(),
        };
        if let Some(r) = choices.iter_mut().find(|r| r.next_hop == next_hop) {
            *r = new;
            return true;
        }
        if choices.len() >= MAX_PATHS {
            let worst = choices.iter_mut().max_by_key(|r| r.metric).unwrap();
            if worst.metric <= metric {
                return false;
            }
            self.times.remove(&(dest, worst.next_hop));
            *worst = new;
        } else {
            choices.push(new)
        }
        self.next_hop(&dest) == Some(next_hop)
    }

    #[cfg(any(feature = "tor", test))]
    pub(crate) fn note_cost(&mut self, peer: Addr, millis: u64) {
        self.cost
            .insert(peer, (millis.clamp(1, 60000), Instant::now()));
    }

    // Only existing, shortest, authenticated paths to a requested destination.
    // One fresh random echo per candidate, never a timestamp or an HTTP identifier.
    pub(crate) fn begin_samples(&mut self, dest: Addr) -> Vec<(Addr, [u8; 16])> {
        use rand_core::{OsRng, RngCore};
        let Some(best) = self.lookup(&dest).cloned() else {
            return Vec::new();
        };
        if best.next_hop == dest {
            return Vec::new();
        }
        let mut hops: Vec<_> = self.routes[&dest]
            .iter()
            .filter(|r| r.metric == best.metric && r.learned.elapsed() < self.ttl)
            .map(|r| r.next_hop)
            .collect();
        hops.sort_by_key(|hop| {
            (
                *hop != best.next_hop,
                self.cost.get(hop).map_or(1500, |v| v.0),
            )
        });
        self.times
            .retain(|_, t| t.last.is_some_and(|at| at.elapsed() < SAMPLE_TTL));
        let mut samples = Vec::new();
        for hop in hops.into_iter().take(3) {
            if self.times.len() >= 512 && !self.times.contains_key(&(dest, hop)) {
                break;
            }
            let t = self.times.entry((dest, hop)).or_default();
            if t.last.is_some_and(|at| at.elapsed() < RESAMPLE) {
                continue;
            }
            let mut token = [0u8; 16];
            OsRng.fill_bytes(&mut token);
            let now = Instant::now();
            t.last = Some(now);
            t.pending = Some((token, now));
            samples.push((hop, token));
        }
        samples
    }

    // The encrypted reply may take a different return route. Attribute the
    // measured round trip to the outbound choice, never the incoming link.
    pub(crate) fn finish_sample(&mut self, dest: Addr, token: &[u8]) -> bool {
        let Some(paths) = self.routes.get(&dest) else {
            return false;
        };
        for hop in paths {
            if hop.learned.elapsed() >= self.ttl {
                continue;
            }
            let Some(t) = self.times.get_mut(&(dest, hop.next_hop)) else {
                continue;
            };
            let Some((expected, started)) = t.pending else {
                continue;
            };
            if expected != token {
                continue;
            }
            t.pending = None;
            let elapsed = started.elapsed();
            if elapsed >= PROBE_TIMEOUT {
                return false;
            }
            let ms = (elapsed.as_millis() as u64).max(1);
            let smoothed = t
                .measured
                .filter(|(_, at)| at.elapsed() < SAMPLE_TTL)
                .map_or(ms, |(old, _)| (old + 2 * ms) / 3);
            t.measured = Some((smoothed, Instant::now()));
            return true;
        }
        false
    }

    pub fn lookup(&self, dest: &Addr) -> Option<&Route> {
        let pinned = self
            .active
            .get(dest)
            .filter(|(_, at)| at.elapsed() < IDLE)
            .map(|(p, _)| *p);
        self.routes
            .get(dest)?
            .iter()
            .filter(|r| r.learned.elapsed() < self.ttl)
            .min_by_key(|r| {
                let cost = self
                    .cost
                    .get(&r.next_hop)
                    .filter(|(_, when)| when.elapsed() < Duration::from_secs(50))
                    .map(|(c, _)| *c)
                    .unwrap_or(1500);
                let timing = self.times.get(&(*dest, r.next_hop));
                let measured = timing
                    .and_then(|t| t.measured)
                    .filter(|(_, at)| at.elapsed() < SAMPLE_TTL);
                let expired = timing
                    .and_then(|t| t.pending)
                    .is_some_and(|(_, at)| (PROBE_TIMEOUT..SAMPLE_TTL).contains(&at.elapsed()));
                // A first-hop sample alone underestimates a two-hop trip.
                // Completed end-to-end estimates win ties over unknown paths.
                let score = measured.map_or(cost, |(rtt, _)| rtt + cost / 8);
                (
                    r.metric,
                    pinned != Some(r.next_hop),
                    expired,
                    measured.is_none(),
                    score,
                )
            })
    }

    pub fn next_hop(&self, dest: &Addr) -> Option<Addr> {
        self.lookup(dest).map(|r| r.next_hop)
    }
    pub(crate) fn egress(&mut self, dest: &Addr) -> Option<Addr> {
        let peer = self.next_hop(dest)?;
        self.active.insert(*dest, (peer, Instant::now()));
        Some(peer)
    }
    // Independently selected equal-cost routes can be asymmetric. Require a
    // live advertised path and keep the endpoint's cryptographic source check.
    pub(crate) fn valid_reverse(&self, src: &Addr, peer: Addr) -> bool {
        let Some(best) = self.lookup(src) else {
            return false;
        };
        self.routes[src].iter().any(|r| {
            r.next_hop == peer && r.metric == best.metric && r.learned.elapsed() < self.ttl
        })
    }

    fn prune(&mut self, keep: impl Fn(&Addr, &Route) -> bool) -> usize {
        let n = self.routes.len();
        self.routes.retain(|d, set| {
            set.retain(|r| keep(d, r));
            !set.is_empty()
        });
        self.times.retain(|(dest, hop), _| {
            self.routes
                .get(dest)
                .is_some_and(|paths| paths.iter().any(|r| r.next_hop == *hop))
        });
        self.active
            .retain(|k, (_, at)| self.routes.contains_key(k) && at.elapsed() < IDLE);
        n - self.routes.len()
    }
    pub(crate) fn reconcile(&mut self, from: Addr, seen: &std::collections::HashSet<Addr>) {
        self.prune(|dest, r| r.next_hop != from || *dest == from || seen.contains(dest));
    }

    pub fn withdraw_via(&mut self, failed_next_hop: &Addr) -> usize {
        self.cost.remove(failed_next_hop);
        self.prune(|_, r| &r.next_hop != failed_next_hop)
    }
    pub fn expire(&mut self) -> usize {
        let ttl = self.ttl;
        self.prune(|_, r| r.learned.elapsed() < ttl)
    }
    pub fn len(&self) -> usize {
        self.routes.len()
    }
    pub fn is_empty(&self) -> bool {
        self.routes.is_empty()
    }
    pub fn announcements(&self) -> Vec<(Addr, u16)> {
        self.routes
            .keys()
            .filter_map(|d| self.lookup(d).map(|r| (*d, r.metric.saturating_add(1))))
            .collect()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn a(n: u8) -> Addr {
        let mut x = [0u8; ADDR_LEN];
        x[0] = 0xfd;
        x[15] = n;
        x
    }

    #[test]
    fn chooses_low_latency_among_equal_hops_and_preserves_active_flows() {
        let mut t = RoutingTable::new(Duration::from_secs(40));
        t.update(a(7), a(1), 2);
        t.update(a(7), a(2), 2);
        t.note_cost(a(1), 700);
        t.note_cost(a(2), 200);
        assert_eq!(t.egress(&a(7)), Some(a(2)));
        assert!(t.valid_reverse(&a(7), a(1)));
        assert!(!t.valid_reverse(&a(7), a(3)));
        t.note_cost(a(2), 1100);
        assert_eq!(t.next_hop(&a(7)), Some(a(2)));
        t.active.get_mut(&a(7)).unwrap().1 -= IDLE;
        assert_eq!(t.egress(&a(7)), Some(a(1)));
        t.withdraw_via(&a(1));
        assert_eq!(t.next_hop(&a(7)), Some(a(2)));
        t.update(a(7), a(7), 1);
        assert_eq!(t.next_hop(&a(7)), Some(a(7)));
        assert!(!t.valid_reverse(&a(7), a(2)));
    }

    #[test]
    fn measured_round_trips_are_local_single_use_and_do_not_move_active_flows() {
        let mut t = RoutingTable::new(Duration::from_secs(120));
        for n in 2..=6 {
            t.update(a(1), a(n), 2);
        }
        t.note_cost(a(2), 30);
        t.note_cost(a(3), 80);
        let probes = t.begin_samples(a(1));
        assert_eq!(probes.len(), 3);
        assert!(t.begin_samples(a(1)).is_empty());
        let [(p, x), (q, y), (r, z)] = probes[..] else {
            unreachable!()
        };
        assert_eq!(p, a(2));
        assert!(!t.finish_sample(a(9), &x));
        assert!(!t.finish_sample(a(1), &[0; 15]));
        t.times
            .get_mut(&(a(1), p))
            .unwrap()
            .pending
            .as_mut()
            .unwrap()
            .1 -= Duration::from_millis(950);
        assert!(t.finish_sample(a(1), &x));
        assert!(!t.finish_sample(a(1), &x));
        assert_eq!(t.egress(&a(1)), Some(p));
        assert!(t.finish_sample(a(1), &y));
        assert_eq!(t.next_hop(&a(1)), Some(p));
        t.active.clear();
        assert_eq!(t.next_hop(&a(1)), Some(q));
        t.times
            .get_mut(&(a(1), r))
            .unwrap()
            .pending
            .as_mut()
            .unwrap()
            .1 -= PROBE_TIMEOUT;
        assert!(!t.finish_sample(a(1), &z));
        t.withdraw_via(&q);
        assert!(!t.times.contains_key(&(a(1), q)));
        assert_eq!(t.next_hop(&a(1)), Some(p));
        t.update(a(1), a(1), 1);
        assert!(t.begin_samples(a(1)).is_empty());
    }

    #[test]
    fn installs_and_finds_a_route() {
        let mut t = RoutingTable::new(Duration::from_secs(60));
        assert!(t.update(a(2), a(3), 1));
        assert_eq!(t.lookup(&a(2)).unwrap().next_hop, a(3));
        assert!(t.lookup(&a(9)).is_none());
    }

    #[test]
    fn prefers_shorter_path_and_rejects_worse() {
        let mut t = RoutingTable::new(Duration::from_secs(60));
        assert!(t.update(a(2), a(3), 5));
        assert!(t.update(a(2), a(4), 2), "shorter path must win");
        assert_eq!(t.lookup(&a(2)).unwrap().next_hop, a(4));
        assert!(
            !t.update(a(2), a(5), 7),
            "longer path via a different hop must be rejected"
        );
        assert_eq!(t.lookup(&a(2)).unwrap().metric, 2);
    }

    #[test]
    fn refresh_via_same_next_hop_is_accepted() {
        let mut t = RoutingTable::new(Duration::from_secs(60));
        t.update(a(2), a(3), 2);
        assert!(
            t.update(a(2), a(3), 2),
            "steady-state refresh must not be rejected"
        );
    }

    #[test]
    fn failover_after_peer_loss() {
        let mut t = RoutingTable::new(Duration::from_secs(60));
        t.update(a(7), a(3), 1);
        t.update(a(8), a(3), 2);
        t.update(a(9), a(4), 1);
        assert_eq!(
            t.withdraw_via(&a(3)),
            2,
            "both routes via the dead peer must go"
        );
        assert!(t.lookup(&a(7)).is_none());
        assert!(
            t.lookup(&a(9)).is_some(),
            "routes via a live peer must survive"
        );
        assert!(t.update(a(7), a(4), 3));
        assert_eq!(t.lookup(&a(7)).unwrap().next_hop, a(4));
    }

    #[test]
    fn routes_expire() {
        let mut t = RoutingTable::new(Duration::from_millis(30));
        t.update(a(2), a(3), 1);
        std::thread::sleep(Duration::from_millis(60));
        assert!(
            t.lookup(&a(2)).is_none(),
            "stale route must not be returned"
        );
        assert_eq!(t.expire(), 1);
    }

    #[test]
    fn announcements_increment_metric() {
        let mut t = RoutingTable::new(Duration::from_secs(60));
        t.update(a(2), a(3), 1);
        assert_eq!(t.announcements(), vec![(a(2), 2)]);
    }
}
