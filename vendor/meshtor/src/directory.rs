//! A room directory as a mesh service: rooms say they exist, people ask what exists.
//!
//!   [IPv6 header][DIR][op: u8][bytes...]
//!
//! # What this costs, said before anything else
//!
//! meshtor's premise is that the network id IS the onion address, so there is nothing to look up
//! and no directory to trust. A searchable list is exactly the thing that sentence rules out: it
//! knows what exists, it sees who asks, and it can be seized, subpoenaed or filled with lies. The
//! honest version of the claim, and the one the documentation now makes, is:
//!
//!   A room that does not publish itself has nothing to look up and no directory to trust.
//!   A room may choose to be findable, and at that moment it has chosen a directory to trust.
//!
//! Three build constraints are what make that sentence true rather than a slogan:
//!
//! 1. Publication is a distinct outbound act. There is no beacon, no probe, no "am I listed"
//!    traffic. A room that was not started with `--publish` runs no code in this file and emits
//!    not one byte it did not emit before this module existed.
//! 2. No directory ships in the binary. There is no default, no fallback and no bootstrap list;
//!    `meshtor find` on a fresh install says so and prints how to add one.
//! 3. The directory is named as a trust point in `--help`, on the finder's own screen, and on the
//!    line the room prints when it publishes.
//!
//! # Why the whole index goes over the wire
//!
//! A directory that answered queries would learn what everybody was looking for, and correlating a
//! search against an arrival is most of what a directory could ever be abused for. So there is no
//! query op. A finder pulls the snapshot and searches it locally, and the directory learns only
//! that somebody fetched, never what they wanted. It costs bandwidth, which is the right side to
//! spend on. The cost is bounded by [`crate::listing::MAX_INDEX_BYTES`], and that bound is the
//! scaling limit of this design rather than an implementation detail.
//!
//! # What a publisher gives away
//!
//! The room's onion address and whatever its owner typed. Nothing derived from the network: no
//! IP, no geography, no timing beyond the fact of a refresh. The publisher joins the directory
//! network with `peer_gossip` off, so it does not hand over its own node onion either, and with a
//! join nickname derived from the directory's id, so the node it presents there is unlinkable to
//! the node it presents anywhere else.

use std::collections::BTreeMap;
use std::io;
use std::path::PathBuf;
use std::sync::atomic::{AtomicU32, Ordering};
use std::sync::mpsc::{Receiver, RecvTimeoutError};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use crate::listing::{Index, Listing, MAX_INDEX_BYTES, MAX_ROOMS};
use crate::node::MeshNode;
use crate::packet::{build_ipv6, parse_ipv6, DIR, IPV6_HEADER_LEN};
use crate::room::clean_text;
use crate::Addr;

/// Bumped only for a change no old peer could survive. There is exactly one version so far.
pub const PROTO: u8 = 1;

/// P->D  proto:u8 serial:u64 record-text[..]
pub const OP_PUBLISH: u8 = 0;
/// P->D  proto:u8 serial:u64 network-id[..]
pub const OP_WITHDRAW: u8 = 1;
/// D->P  code:u8 text[..]
pub const OP_VERDICT: u8 = 2;
/// F->D  proto:u8
pub const OP_FETCH: u8 = 3;
/// D->F  gen:u32 part:u16 total:u16 bytes[..]
pub const OP_INDEX: u8 = 4;

pub const SAID_OK: u8 = 0;
/// Another publisher got here first with this network id.
pub const SAID_CLAIMED: u8 = 1;
/// An older record than the one already held: a replay, or a clock that went backwards.
pub const SAID_STALE: u8 = 2;
pub const SAID_FULL: u8 = 3;
pub const SAID_TOO_FAST: u8 = 4;
/// Policy: blocked, or the directory is not open and this id is not on the list.
pub const SAID_REFUSED: u8 = 5;
pub const SAID_PROTO: u8 = 6;
/// This publisher already has as many rooms listed as one publisher may have.
pub const SAID_CAP: u8 = 7;
pub const SAID_GONE: u8 = 8;

/// Under the 1280-byte link MTU with room for both headers, as `chat`.
const CHUNK: usize = 1024;
const HDR: usize = 2;
/// gen, part, total.
const INDEX_HDR: usize = 8;

/// How often the directory looks at its clock and drops what has gone quiet.
pub const TICK: Duration = Duration::from_secs(10);

pub fn encode(op: u8, data: &[u8]) -> Vec<u8> {
    let mut v = Vec::with_capacity(HDR + data.len());
    v.push(DIR);
    v.push(op);
    v.extend_from_slice(data);
    v
}

pub fn decode(body: &[u8]) -> Option<(u8, &[u8])> {
    if body.len() < HDR || body[0] != DIR {
        return None;
    }
    Some((body[1], &body[HDR..]))
}

/// What the directory said, in words a room's owner can act on.
pub fn said(code: u8, text: &str) -> String {
    if !text.is_empty() {
        return text.to_string();
    }
    match code {
        SAID_OK => "listed".into(),
        SAID_CLAIMED => "another publisher already listed this network id here".into(),
        SAID_STALE => "the directory holds a newer record than this one".into(),
        SAID_FULL => "this directory is full".into(),
        SAID_TOO_FAST => "publishing too often; slow down".into(),
        SAID_REFUSED => "this directory would not take the listing".into(),
        SAID_PROTO => "this directory speaks a different version of the protocol".into(),
        SAID_CAP => "this node already has as many rooms listed as it may".into(),
        SAID_GONE => "delisted".into(),
        _ => String::new(),
    }
}

// ---- what an operator controls ----------------------------------------------------------------

/// Every knob a directory operator has, with the one-line help it prints. Same grammar and same
/// shape as `room::SETTINGS`, so a person who has configured a room can configure a directory.
pub const SETTINGS: &[(&str, &str)] = &[
    ("title", "what this directory calls itself"),
    ("notice", "one line shown to everybody who fetches the list"),
    ("capacity", "how many rooms may be listed at once"),
    ("ttl-secs", "how long a listing lives without a refresh"),
    ("claim-secs", "how long a network id stays claimed by its publisher"),
    ("per-publisher", "how many rooms one node may list"),
    ("min-gap-secs", "shortest gap between one publisher's writes"),
    ("open", "anyone may publish, or only the ids on the allow list"),
    ("allow", "a network id that may publish; `-` clears the list"),
    ("block", "a network id that may not publish; `-` clears the list"),
];

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Policy {
    pub title: String,
    pub notice: String,
    pub capacity: usize,
    pub ttl_secs: u64,
    pub claim_secs: u64,
    pub per_publisher: usize,
    pub min_gap_secs: u64,
    pub open: bool,
    pub allow: Vec<String>,
    pub block: Vec<String>,
}

impl Default for Policy {
    fn default() -> Policy {
        Policy {
            title: "a room directory".into(),
            notice: String::new(),
            capacity: 512,
            // Three refreshes fit inside this, so one lost refresh does not delist a live room.
            ttl_secs: 1800,
            // Deliberately far longer than the TTL. If a claim expired with the listing, anybody
            // could wait half an hour after a room went down and then republish its id with a
            // wrong password, which is a quiet and effective way to lock people out of it.
            claim_secs: 7 * 86_400,
            per_publisher: 4,
            min_gap_secs: 30,
            open: true,
            allow: Vec::new(),
            block: Vec::new(),
        }
    }
}

fn num(v: &str, lo: u64, hi: u64) -> Result<u64, String> {
    match v.trim().parse::<u64>() {
        Ok(n) if (lo..=hi).contains(&n) => Ok(n),
        Ok(n) => Err(format!("{n} is outside {lo}..{hi}")),
        Err(_) => Err(format!("{v:?} is not a number")),
    }
}

fn flag(v: &str) -> Result<bool, String> {
    match v.trim().to_ascii_lowercase().as_str() {
        "on" | "true" | "yes" | "1" => Ok(true),
        "off" | "false" | "no" | "0" => Ok(false),
        other => Err(format!("{other:?} is not on or off")),
    }
}

impl Policy {
    pub fn set(&mut self, key: &str, value: &str) -> Result<String, String> {
        let v = clean_text(value);
        match key.trim().to_ascii_lowercase().as_str() {
            "title" => {
                self.title = v.chars().take(60).collect();
                Ok(format!("title is now {:?}", self.title))
            }
            "notice" => {
                self.notice = v.chars().take(160).collect();
                Ok(format!("notice is now {:?}", self.notice))
            }
            "capacity" => {
                self.capacity = num(&v, 1, MAX_ROOMS as u64)? as usize;
                Ok(format!("capacity is now {}", self.capacity))
            }
            "ttl-secs" => {
                self.ttl_secs = num(&v, 60, 86_400)?;
                Ok(format!("ttl-secs is now {}", self.ttl_secs))
            }
            "claim-secs" => {
                self.claim_secs = num(&v, 60, 365 * 86_400)?;
                Ok(format!("claim-secs is now {}", self.claim_secs))
            }
            "per-publisher" => {
                self.per_publisher = num(&v, 1, 256)? as usize;
                Ok(format!("per-publisher is now {}", self.per_publisher))
            }
            "min-gap-secs" => {
                self.min_gap_secs = num(&v, 0, 3600)?;
                Ok(format!("min-gap-secs is now {}", self.min_gap_secs))
            }
            "open" => {
                self.open = flag(&v)?;
                Ok(format!("open {}", if self.open { "on" } else { "off" }))
            }
            "allow" | "block" => {
                let list = if key.trim().eq_ignore_ascii_case("allow") {
                    &mut self.allow
                } else {
                    &mut self.block
                };
                if v == "-" {
                    list.clear();
                    return Ok(format!("{key} list cleared"));
                }
                if v.is_empty() {
                    return Err("want a network id".into());
                }
                if !list.contains(&v) {
                    list.push(v);
                }
                Ok(format!("{} id(s) on the {key} list", list.len()))
            }
            other => Err(format!("no such setting: {other:?}")),
        }
    }

    pub fn describe(&self) -> Vec<(String, String)> {
        SETTINGS
            .iter()
            .map(|(k, _)| {
                let v = match *k {
                    "title" => self.title.clone(),
                    "notice" => self.notice.clone(),
                    "capacity" => self.capacity.to_string(),
                    "ttl-secs" => self.ttl_secs.to_string(),
                    "claim-secs" => self.claim_secs.to_string(),
                    "per-publisher" => self.per_publisher.to_string(),
                    "min-gap-secs" => self.min_gap_secs.to_string(),
                    "open" => if self.open { "on" } else { "off" }.into(),
                    "allow" => format!("{} id(s)", self.allow.len()),
                    "block" => format!("{} id(s)", self.block.len()),
                    _ => String::new(),
                };
                ((*k).to_string(), v)
            })
            .collect()
    }

    /// Same reader as the room's config file, and the same refusal to ignore a line it did not
    /// understand.
    pub fn parse(text: &str) -> (Policy, Vec<String>) {
        let mut p = Policy::default();
        let mut problems = Vec::new();
        for (n, raw) in text.lines().enumerate() {
            let line = raw.trim();
            if line.is_empty() || line.starts_with('#') {
                continue;
            }
            match line.split_once('=') {
                Some((k, v)) => {
                    if let Err(e) = p.set(k.trim(), v.trim()) {
                        problems.push(format!("line {}: {e}", n + 1));
                    }
                }
                None => problems.push(format!("line {}: want `key = value`, got {line:?}", n + 1)),
            }
        }
        (p, problems)
    }
}

// ---- the book -----------------------------------------------------------------------------

#[derive(Clone, Debug)]
struct Record {
    listing: Listing,
    /// The mesh address that first claimed this network id. A different one cannot overwrite it.
    owner: Addr,
    /// The publisher's own clock at the moment it wrote. Only ever compared against itself.
    serial: u64,
    /// The DIRECTORY's clock at the last accepted write. This is what ages are measured from,
    /// because a publisher's clock is skewed at best and chosen at worst.
    seen: u64,
    claimed: u64,
}

/// Everything a directory knows, with no threads and no sockets in it, so every policy decision
/// below is a function that can be asserted rather than a race that has to be watched.
pub struct Book {
    policy: Policy,
    records: BTreeMap<String, Record>,
    /// Last write per publisher, for the rate limit.
    wrote: BTreeMap<Addr, u64>,
    now: u64,
}

impl Book {
    pub fn new(policy: Policy) -> Book {
        Book {
            policy,
            records: BTreeMap::new(),
            wrote: BTreeMap::new(),
            now: 0,
        }
    }

    pub fn set_now(&mut self, now: u64) {
        self.now = now;
    }

    pub fn policy(&self) -> &Policy {
        &self.policy
    }

    pub fn len(&self) -> usize {
        self.records.len()
    }

    pub fn is_empty(&self) -> bool {
        self.records.is_empty()
    }

    fn allowed(&self, id: &str) -> bool {
        if self.policy.block.iter().any(|b| b == id) {
            return false;
        }
        self.policy.open || self.policy.allow.iter().any(|a| a == id)
    }

    /// Take a record, or say why not.
    ///
    /// The ownership rule is trust on first use and nothing stronger, because nothing stronger is
    /// available: a directory cannot tell who really runs an onion address without the password to
    /// it, and asking for that would be worse. What TOFU does buy is that a listing cannot be
    /// altered under its owner by a stranger, and that is the attack that actually matters -- a
    /// stranger who could rewrite the password field of a popular room would lock everybody out of
    /// it and be able to point them somewhere else.
    pub fn publish(&mut self, owner: Addr, serial: u64, text: &str) -> (u8, String) {
        let mut listing = match Listing::parse(text) {
            Ok(l) => l,
            Err(e) => return (SAID_REFUSED, e),
        };
        if !self.allowed(&listing.id) {
            return (SAID_REFUSED, String::new());
        }
        if let Some(last) = self.wrote.get(&owner) {
            if self.now.saturating_sub(*last) < self.policy.min_gap_secs {
                return (SAID_TOO_FAST, String::new());
            }
        }
        match self.records.get(&listing.id) {
            Some(old) => {
                if old.owner != owner && self.now.saturating_sub(old.seen) < self.policy.claim_secs
                {
                    return (SAID_CLAIMED, String::new());
                }
                if old.owner == owner && serial <= old.serial {
                    return (SAID_STALE, String::new());
                }
            }
            None => {
                if self.records.len() >= self.policy.capacity {
                    // Refused rather than evicting the oldest. Eviction under load is a flush
                    // attack: fill the directory from one node and every real room falls out of
                    // it. Refusing new entries hurts newcomers and preserves what is there, which
                    // is the lesser of the two.
                    return (SAID_FULL, String::new());
                }
                let mine = self
                    .records
                    .values()
                    .filter(|r| r.owner == owner)
                    .count();
                if mine >= self.policy.per_publisher {
                    return (SAID_CAP, String::new());
                }
            }
        }
        let claimed = self
            .records
            .get(&listing.id)
            .map(|r| r.claimed)
            .unwrap_or(self.now);
        listing.seen = self.now;
        self.wrote.insert(owner, self.now);
        self.records.insert(
            listing.id.clone(),
            Record {
                listing,
                owner,
                serial,
                seen: self.now,
                claimed,
            },
        );
        (SAID_OK, String::new())
    }

    /// Take a listing down. Only its owner may, and the claim outlives the record so that taking a
    /// room down does not hand its id to whoever is watching.
    pub fn withdraw(&mut self, owner: Addr, serial: u64, id: &str) -> (u8, String) {
        let id = clean_text(id);
        match self.records.get(&id) {
            Some(r) if r.owner == owner && serial > r.serial => {
                self.records.remove(&id);
                (SAID_GONE, String::new())
            }
            Some(r) if r.owner != owner => (SAID_CLAIMED, String::new()),
            Some(_) => (SAID_STALE, String::new()),
            None => (SAID_GONE, String::new()),
        }
    }

    /// Drop what has gone quiet, and forget a claim long after that.
    pub fn reap(&mut self) -> usize {
        let ttl = self.policy.ttl_secs;
        let now = self.now;
        let before = self.records.len();
        self.records
            .retain(|_, r| now.saturating_sub(r.seen) <= ttl.saturating_add(r_grace(ttl)));
        self.wrote
            .retain(|_, t| now.saturating_sub(*t) <= self.policy.claim_secs);
        before - self.records.len()
    }

    /// The snapshot, oldest claim first so the order is stable and says nothing about who is
    /// popular. A record past its TTL is left out even if the reaper has not run yet, so a fetch
    /// can never be served something the directory considers dead.
    pub fn index(&self) -> Index {
        let mut rooms: Vec<Listing> = self
            .records
            .values()
            .filter(|r| self.now.saturating_sub(r.seen) <= self.policy.ttl_secs)
            .map(|r| r.listing.clone())
            .collect();
        rooms.sort_by(|a, b| a.id.cmp(&b.id));
        Index {
            title: self.policy.title.clone(),
            notice: self.policy.notice.clone(),
            now: self.now,
            rooms,
        }
    }
}

/// A little slack past the TTL before the record is actually dropped, so a refresh that arrived a
/// second late does not cost a room its place. It is never served during the slack.
fn r_grace(ttl: u64) -> u64 {
    (ttl / 10).max(30)
}

// ---- the server ---------------------------------------------------------------------------

pub struct Server {
    node: Arc<MeshNode>,
    book: Mutex<Book>,
    fetches: Mutex<u64>,
    /// Counts snapshots sent, so no two answers ever carry the same tag. See `send_index`.
    gen: AtomicU32,
}

impl Server {
    pub fn new(node: Arc<MeshNode>, policy: Policy) -> Arc<Server> {
        Arc::new(Server {
            node,
            book: Mutex::new(Book::new(policy)),
            fetches: Mutex::new(0),
            gen: AtomicU32::new(1),
        })
    }

    pub fn book(&self) -> std::sync::MutexGuard<'_, Book> {
        self.book.lock().unwrap()
    }

    pub fn fetches(&self) -> u64 {
        *self.fetches.lock().unwrap()
    }

    fn send(&self, peer: Addr, op: u8, data: &[u8]) {
        let pkt = build_ipv6(self.node.addr(), peer, &encode(op, data));
        let _ = self.node.send_to(peer, pkt);
    }

    fn verdict(&self, peer: Addr, code: u8, text: &str) {
        let mut body = vec![code];
        body.extend_from_slice(text.as_bytes());
        self.send(peer, OP_VERDICT, &body);
    }

    pub fn run(self: &Arc<Self>, inbox: Receiver<Vec<u8>>) {
        let me = Arc::clone(self);
        std::thread::spawn(move || {
            while let Ok(pkt) = inbox.recv() {
                let Ok(hdr) = parse_ipv6(&pkt) else { continue };
                // Payload byte 0 is the high byte of a carried TCP source port, and DIR collides
                // with every port in 1536..=1791. Without this a forwarded TCP segment could
                // delist somebody's room, and the same mistake once destroyed HTTPS over the TUN.
                if hdr.next_header != crate::packet::NO_NEXT_HEADER {
                    continue;
                }
                let Some((op, data)) = decode(&pkt[IPV6_HEADER_LEN..]) else {
                    continue;
                };
                me.handle(hdr.src, op, data);
            }
        });
        let me = Arc::clone(self);
        std::thread::spawn(move || loop {
            std::thread::sleep(TICK);
            let mut book = me.book.lock().unwrap();
            book.set_now(unix_now());
            book.reap();
        });
    }

    pub fn handle(self: &Arc<Self>, peer: Addr, op: u8, data: &[u8]) {
        match op {
            OP_PUBLISH if data.len() >= 9 => {
                if data[0] != PROTO {
                    return self.verdict(peer, SAID_PROTO, "");
                }
                let serial = be64(&data[1..9]);
                let text = String::from_utf8_lossy(&data[9..]).to_string();
                let (code, why) = {
                    let mut book = self.book.lock().unwrap();
                    book.set_now(unix_now());
                    book.publish(peer, serial, &text)
                };
                self.verdict(peer, code, &why);
            }
            OP_WITHDRAW if data.len() >= 9 => {
                if data[0] != PROTO {
                    return self.verdict(peer, SAID_PROTO, "");
                }
                let serial = be64(&data[1..9]);
                let id = String::from_utf8_lossy(&data[9..]).to_string();
                let (code, why) = {
                    let mut book = self.book.lock().unwrap();
                    book.set_now(unix_now());
                    book.withdraw(peer, serial, &id)
                };
                self.verdict(peer, code, &why);
            }
            OP_FETCH => {
                if data.first() != Some(&PROTO) {
                    return self.verdict(peer, SAID_PROTO, "");
                }
                *self.fetches.lock().unwrap() += 1;
                let doc = {
                    let mut book = self.book.lock().unwrap();
                    book.set_now(unix_now());
                    book.index().encode()
                };
                self.send_index(peer, doc.as_bytes());
            }
            _ => {}
        }
    }

    /// The snapshot, in packets small enough to cross the link.
    ///
    /// `gen` counts snapshots and is never derived from their contents. Two answers that happened
    /// to be the same length would then share a tag, and a receiver with both in flight would
    /// splice them into a document that parses and is wrong -- which is worse than one that fails.
    fn send_index(&self, peer: Addr, bytes: &[u8]) {
        let bytes = &bytes[..bytes.len().min(MAX_INDEX_BYTES)];
        let parts: Vec<&[u8]> = if bytes.is_empty() {
            vec![&[]]
        } else {
            bytes.chunks(CHUNK).collect()
        };
        let total = parts.len().min(u16::MAX as usize);
        let gen = self.gen.fetch_add(1, Ordering::Relaxed);
        for (i, part) in parts.iter().enumerate().take(total) {
            let mut body = Vec::with_capacity(INDEX_HDR + part.len());
            body.extend_from_slice(&gen.to_be_bytes());
            body.extend_from_slice(&(i as u16).to_be_bytes());
            body.extend_from_slice(&(total as u16).to_be_bytes());
            body.extend_from_slice(part);
            self.send(peer, OP_INDEX, &body);
        }
    }
}

fn be64(b: &[u8]) -> u64 {
    let mut v = [0u8; 8];
    v.copy_from_slice(&b[..8]);
    u64::from_be_bytes(v)
}

fn be16(b: &[u8]) -> usize {
    u16::from_be_bytes([b[0], b[1]]) as usize
}

pub fn unix_now() -> u64 {
    std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0)
}

// ---- the room's side ------------------------------------------------------------------------

/// How often a listed room says it is still there. Three of these fit inside the default TTL, so
/// one lost refresh does not delist a live room.
pub const REFRESH: Duration = Duration::from_secs(600);

/// Exactly what a room would say about itself, given its config and how many are in it.
///
/// Every refusal an owner can express is enforced here and nowhere else, so there is one place to
/// read to know what leaves the machine. Nothing is derived from the network: no address the host
/// did not choose, no timing, no geography, and nothing measured about anybody in the room.
pub fn listing_for(
    cfg: &crate::room::Config,
    network_id: &str,
    password: &str,
    here: usize,
) -> Result<Listing, String> {
    if crate::rotate::looks_like_token(network_id) {
        return Err("cannot list a rotating network id because it contains the seed".into());
    }
    if cfg.listed_password
        && (password.len() > crate::listing::MAX_PASSWORD || clean_text(password) != password)
    {
        return Err("the directory cannot represent this password exactly".into());
    }
    let mut l = Listing {
        id: network_id.to_string(),
        name: cfg.name.clone(),
        topic: cfg.topic.clone(),
        // Being findable and granting admission are separate choices.
        password: if cfg.listed_password {
            password.to_string()
        } else {
            String::new()
        },
        category: cfg.category.clone(),
        tags: cfg.tags.clone(),
        crowd: crate::listing::Crowd::of(cfg.listed_people, here, cfg.capacity),
        capacity: cfg.capacity,
        // Stamped by the directory from its own clock. Whatever is put here is overwritten.
        seen: 0,
    };
    l.clean();
    l.check()?;
    Ok(l)
}

/// A room, telling one directory it exists.
///
/// Nothing here runs unless the room's owner asked for it on the command line. That is the whole
/// opt-in property, and it is structural: this type is constructed at exactly one place.
pub struct Publisher {
    node: Arc<MeshNode>,
    dir: Addr,
    last: Mutex<Option<(u8, String)>>,
}

impl Publisher {
    pub fn new(node: Arc<MeshNode>, dir: Addr) -> Arc<Publisher> {
        Arc::new(Publisher {
            node,
            dir,
            last: Mutex::new(None),
        })
    }

    /// Whatever the directory last said, for the room to print. A publisher that silently failed
    /// would leave an owner believing their room was listed when it was not.
    pub fn last_word(&self) -> Option<(u8, String)> {
        self.last.lock().unwrap().clone()
    }

    fn send(&self, op: u8, data: &[u8]) -> io::Result<()> {
        let pkt = build_ipv6(self.node.addr(), self.dir, &encode(op, data));
        self.node.send_to(self.dir, pkt)
    }

    pub fn publish(&self, l: &Listing, serial: u64) -> io::Result<()> {
        l.check()
            .map_err(|e| io::Error::new(io::ErrorKind::InvalidInput, e))?;
        let mut body = vec![PROTO];
        body.extend_from_slice(&serial.to_be_bytes());
        body.extend_from_slice(l.to_text().as_bytes());
        self.send(OP_PUBLISH, &body)
    }

    pub fn withdraw(&self, id: &str, serial: u64) -> io::Result<()> {
        if crate::rotate::looks_like_token(id) {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "cannot send a rotating id",
            ));
        }
        let mut body = vec![PROTO];
        body.extend_from_slice(&serial.to_be_bytes());
        body.extend_from_slice(id.as_bytes());
        self.send(OP_WITHDRAW, &body)
    }

    /// Read verdicts until the link closes.
    pub fn run(self: &Arc<Self>, inbox: Receiver<Vec<u8>>) {
        let me = Arc::clone(self);
        std::thread::spawn(move || {
            while let Ok(pkt) = inbox.recv() {
                let Ok(hdr) = parse_ipv6(&pkt) else { continue };
                if hdr.next_header != crate::packet::NO_NEXT_HEADER {
                    continue;
                }
                let Some((op, data)) = decode(&pkt[IPV6_HEADER_LEN..]) else {
                    continue;
                };
                if op == OP_VERDICT && !data.is_empty() {
                    let text = String::from_utf8_lossy(&data[1..]).to_string();
                    *me.last.lock().unwrap() = Some((data[0], said(data[0], &text)));
                }
            }
        });
    }
}

// ---- the searcher's side --------------------------------------------------------------------

/// Somebody asking a directory what exists. Sends one request and reassembles one answer; it has
/// no query to send, because searching happens here and not there.
pub struct Fetcher {
    node: Arc<MeshNode>,
    dir: Addr,
}

impl Fetcher {
    pub fn new(node: Arc<MeshNode>, dir: Addr) -> Fetcher {
        Fetcher { node, dir }
    }

    pub fn ask(&self) -> io::Result<()> {
        let pkt = build_ipv6(self.node.addr(), self.dir, &encode(OP_FETCH, &[PROTO]));
        self.node.send_to(self.dir, pkt)
    }

    /// Collect one snapshot, or say what went wrong.
    ///
    /// Every bound here exists because the far end is a stranger: a part index past `total`, a
    /// `total` that changes mid-document, a stream that never ends, and a document larger than
    /// memory are all one hostile packet away otherwise.
    pub fn collect(&self, inbox: &Receiver<Vec<u8>>, patience: Duration) -> Result<String, String> {
        let deadline = Instant::now() + patience;
        let mut parts: BTreeMap<usize, Vec<u8>> = BTreeMap::new();
        let mut want: Option<(u32, usize)> = None;
        let mut bytes = 0usize;
        loop {
            let left = deadline.saturating_duration_since(Instant::now());
            if left.is_zero() {
                return Err(match want {
                    None => "the directory did not answer".into(),
                    Some((_, t)) => format!("the list arrived in pieces: {} of {t}", parts.len()),
                });
            }
            let pkt = match inbox.recv_timeout(left) {
                Ok(p) => p,
                Err(RecvTimeoutError::Timeout) => continue,
                Err(RecvTimeoutError::Disconnected) => return Err("the link closed".into()),
            };
            let Ok(hdr) = parse_ipv6(&pkt) else { continue };
            if hdr.next_header != crate::packet::NO_NEXT_HEADER || hdr.src != self.dir {
                continue;
            }
            let Some((op, data)) = decode(&pkt[IPV6_HEADER_LEN..]) else {
                continue;
            };
            match op {
                OP_INDEX if data.len() >= INDEX_HDR => {
                    let gen = u32::from_be_bytes([data[0], data[1], data[2], data[3]]);
                    let part = be16(&data[4..6]);
                    let total = be16(&data[6..8]);
                    if total == 0 || part >= total {
                        continue;
                    }
                    match want {
                        // A second snapshot started arriving mid-way through the first. Start
                        // again on the new one rather than splicing two together.
                        Some(w) if w != (gen, total) => {
                            parts.clear();
                            bytes = 0;
                            want = Some((gen, total));
                        }
                        None => want = Some((gen, total)),
                        _ => {}
                    }
                    bytes += data.len() - INDEX_HDR;
                    if bytes > MAX_INDEX_BYTES {
                        return Err("that directory sent more than a list can be".into());
                    }
                    parts.insert(part, data[INDEX_HDR..].to_vec());
                    if parts.len() == total {
                        let mut out = Vec::with_capacity(bytes);
                        for (_, p) in parts {
                            out.extend_from_slice(&p);
                        }
                        return Ok(String::from_utf8_lossy(&out).to_string());
                    }
                }
                OP_VERDICT if !data.is_empty() => {
                    return Err(said(data[0], &String::from_utf8_lossy(&data[1..])));
                }
                _ => {}
            }
        }
    }

    pub fn fetch(&self, inbox: &Receiver<Vec<u8>>, patience: Duration) -> Result<Index, String> {
        self.ask().map_err(|e| format!("could not ask: {e}"))?;
        let doc = self.collect(inbox, patience)?;
        let (idx, problems) = Index::parse(&doc);
        if idx.rooms.is_empty() && !problems.is_empty() {
            return Err(format!("nothing in that list could be read: {}", problems[0]));
        }
        Ok(idx)
    }
}

// ---- which directories this machine knows about -----------------------------------------------

/// A directory somebody wrote down. There are none until they do: nothing here ships with the
/// binary, and a single hardcoded directory would be a single point of control over discovery for
/// everybody who ever ran meshtor.
#[derive(Clone, PartialEq, Eq)]
pub struct Known {
    pub name: String,
    pub id: String,
    pub password: String,
}

impl std::fmt::Debug for Known {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("Known").finish_non_exhaustive()
    }
}

/// Where the list lives. `MESHTOR_DIRECTORIES` wins, which is also how the tests reach it without
/// touching whatever the person running them has configured.
pub fn directories_path() -> PathBuf {
    if let Ok(p) = std::env::var("MESHTOR_DIRECTORIES") {
        return PathBuf::from(p);
    }
    let base = std::env::var("XDG_CONFIG_HOME")
        .ok()
        .filter(|s| !s.is_empty())
        .or_else(|| std::env::var("APPDATA").ok().filter(|s| !s.is_empty()))
        .map(PathBuf::from)
        .or_else(|| std::env::var("HOME").ok().map(|h| PathBuf::from(h).join(".config")))
        .unwrap_or_else(|| PathBuf::from("."));
    base.join("meshtor").join("directories")
}

/// `name = ID PASSWORD`, one per line. A password with a space in it is not supported and says so
/// rather than silently listing half of it.
pub fn parse_known(text: &str) -> (Vec<Known>, Vec<String>) {
    let mut out = Vec::new();
    let mut problems = Vec::new();
    for (n, raw) in text.lines().enumerate() {
        let line = raw.trim();
        if line.is_empty() || line.starts_with('#') {
            continue;
        }
        let Some((name, rest)) = line.split_once('=') else {
            problems.push(format!("line {}: want `name = ID PASSWORD`", n + 1));
            continue;
        };
        let mut it = rest.split_whitespace();
        match (it.next(), it.next(), it.next()) {
            (Some(id), Some(pw), None) => out.push(Known {
                name: clean_text(name),
                id: clean_text(id),
                password: clean_text(pw),
            }),
            (_, None, _) => problems.push(format!("line {}: want `name = ID PASSWORD`", n + 1)),
            _ => problems.push(format!(
                "line {}: a directory password cannot contain a space",
                n + 1
            )),
        }
    }
    (out, problems)
}

pub fn load_known() -> (Vec<Known>, Vec<String>) {
    match std::fs::read_to_string(directories_path()) {
        Ok(t) => parse_known(&t),
        Err(_) => (Vec::new(), Vec::new()),
    }
}

/// Resolve what the person asked for into a directory to talk to.
///
/// `want` is a configured name, or `ID PASSWORD` written out, or `ID:PASSWORD`. `None` means "the
/// one I have", which is only unambiguous when there is exactly one.
pub fn resolve(known: &[Known], want: Option<&str>) -> Result<Known, String> {
    let Some(want) = want.map(str::trim).filter(|w| !w.is_empty()) else {
        return match known.len() {
            0 => Err(no_directory()),
            1 => Ok(known[0].clone()),
            _ => Err(format!(
                "several directories are configured; say which with --directory NAME\n  {}",
                known
                    .iter()
                    .map(|k| k.name.as_str())
                    .collect::<Vec<_>>()
                    .join("\n  ")
            )),
        };
    };
    if let Some(k) = known.iter().find(|k| k.name == want) {
        return Ok(k.clone());
    }
    let inline = want
        .split_once(':')
        .or_else(|| want.split_once(char::is_whitespace));
    match inline {
        Some((id, pw)) if !id.trim().is_empty() && !pw.trim().is_empty() => Ok(Known {
            name: id.trim().to_string(),
            id: clean_text(id),
            password: clean_text(pw),
        }),
        _ if known.is_empty() => Err(no_directory()),
        _ => Err(format!(
            "unknown directory. configured: {}",
            known
                .iter()
                .map(|k| k.name.as_str())
                .collect::<Vec<_>>()
                .join(", ")
        )),
    }
}

/// The message a fresh install gets, and the reason it gets one: there is no default directory to
/// fall back to, on purpose.
pub fn no_directory() -> String {
    format!(
        "no directory configured.\n\n\
         meshtor ships with none, because a directory built into the binary would be a single\n\
         list everybody on earth had to trust. Somebody has to hand you one, exactly as somebody\n\
         hands you a room. Write it down in\n\n    {}\n\n\
         as a line like\n\n    friends = abcd...onion amber-brick-cedar-delta-ember\n\n\
         or pass it straight in with --directory ID:PASSWORD. Run your own with `meshtor \
         directory`.",
        directories_path().display()
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::identity::Identity;
    use crate::listing::{Crowd, Query};
    use crate::node::{connect_nodes, Delivery};
    use crate::packet::{build_ipv6, FrameType, NO_NEXT_HEADER};
    use crate::room::Occupancy;

    fn addr(n: u8) -> Addr {
        [n; 16]
    }

    fn listing(id: &str, name: &str, tags: &[&str]) -> Listing {
        let mut l = Listing {
            id: id.into(),
            name: name.into(),
            topic: String::new(),
            password: "amber-brick".into(),
            category: String::new(),
            tags: tags.iter().map(|t| (*t).to_string()).collect(),
            crowd: Crowd::Bucket(Occupancy::Few),
            capacity: 32,
            seen: 0,
        };
        l.clean();
        l
    }

    fn book() -> Book {
        let mut b = Book::new(Policy {
            min_gap_secs: 0,
            ..Default::default()
        });
        b.set_now(1_000_000);
        b
    }

    fn pair(a: u8, b: u8) -> (Arc<MeshNode>, Receiver<Vec<u8>>, Arc<MeshNode>, Receiver<Vec<u8>>) {
        let (x, xi) = MeshNode::new(Identity::from_seed([a; 32]), Delivery::Local);
        let (y, yi) = MeshNode::new(Identity::from_seed([b; 32]), Delivery::Local);
        connect_nodes(&x, &y).unwrap();
        (x, xi, y, yi)
    }

    fn drain(rx: &Receiver<Vec<u8>>, until: Duration) -> Vec<(u8, Vec<u8>)> {
        let deadline = Instant::now() + until;
        let mut out = Vec::new();
        while Instant::now() < deadline {
            match rx.recv_timeout(Duration::from_millis(40)) {
                Ok(pkt) => {
                    if let Some((op, data)) = decode(&pkt[IPV6_HEADER_LEN..]) {
                        out.push((op, data.to_vec()));
                    }
                }
                Err(_) => {}
            }
        }
        out
    }

    // ---- the property the whole feature rests on ---------------------------------------------

    #[test]
    fn a_room_that_never_published_itself_is_not_in_the_directory() {
        // THE test. A room is invisible unless its owner published it, and "invisible" has to mean
        // absent from the answer a searcher gets, not merely hard to find in it. Two rooms are
        // live here on the same directory network; one published, one did not.
        let (d, d_in, p, p_in) = pair(30, 31);
        let server = Server::new(Arc::clone(&d), Policy { min_gap_secs: 0, ..Default::default() });
        server.run(d_in);

        // The room that keeps to itself. It is genuinely running -- serving its inbox, with a
        // name and the tags its owner typed -- and it calls nothing in this module.
        let mut quiet = crate::room::Config::default();
        quiet.set("name", "#private").unwrap();
        quiet.set("tags", "rust berlin").unwrap();
        let quiet_room = crate::chat::Host::new(Arc::clone(&p), quiet);
        quiet_room.run(p_in);

        // The room that asked to be found.
        let pubr = Publisher::new(Arc::clone(&p), d.addr());
        pubr.publish(&listing("loud.onion", "#loud", &["rust"]), 1).unwrap();
        std::thread::sleep(Duration::from_millis(150));

        let (q, q_in) = MeshNode::new(Identity::from_seed([32; 32]), Delivery::Local);
        connect_nodes(&d, &q).unwrap();
        let idx = Fetcher::new(Arc::clone(&q), d.addr())
            .fetch(&q_in, Duration::from_secs(2))
            .expect("the directory answered");

        let names: Vec<&str> = idx.rooms.iter().map(|r| r.name.as_str()).collect();
        assert_eq!(names, vec!["#loud"], "an unpublished room reached the index");
        // And it is not findable by anything its owner typed either, which is the search a person
        // would actually run to look for it.
        for probe in ["#private", "rust berlin", "tag:berlin", "tag:rust"] {
            let hits = idx.search(&Query::parse(probe));
            assert!(
                hits.iter().all(|i| idx.rooms[*i].name != "#private"),
                "{probe:?} found a room that never published itself"
            );
        }
        assert!(quiet_room.here() == 0, "the quiet room is still the room it always was");
    }

    #[test]
    fn publishing_is_the_only_thing_in_this_file_that_puts_a_room_on_the_wire() {
        // Structural, and it is the constraint the honesty of the README rests on: the publisher
        // is constructed at exactly one place in the CLI, inside the branch that saw --publish.
        // Anything that grew a second call site -- a retry, a "just check we are listed" -- would
        // make an unpublished room emit bytes it does not emit today.
        let main = include_str!("main.rs");
        assert_eq!(
            main.matches("spawn_publish").count(),
            2,
            "publication must have exactly one definition and one call site"
        );
        assert_eq!(
            main.matches("attach_publisher").count(),
            1,
            "the publisher seam must be taken in exactly one place"
        );
        assert_eq!(
            include_str!("api.rs").matches("Publisher::new").count(),
            1,
            "a Publisher must be constructed in exactly one place"
        );
    }

    // ---- the marker gate ---------------------------------------------------------------------

    /// One real TCP segment, built field by field so the bytes that matter are visible.
    ///
    /// Every field below lands somewhere in the directory's parse, which is the whole hazard:
    ///
    ///   source port high byte  -> the DIR marker
    ///   source port low byte   -> the op
    ///   dest port high byte    -> the protocol version
    ///   dest port low + seq    -> the serial
    ///   everything after ack   -> the network id, once the unprintable bytes are filtered out
    fn tcp_segment(src_port: u16, dst_port: u16, seq: u32, payload: &[u8]) -> Vec<u8> {
        let mut t = Vec::new();
        t.extend_from_slice(&src_port.to_be_bytes());
        t.extend_from_slice(&dst_port.to_be_bytes());
        t.extend_from_slice(&seq.to_be_bytes());
        t.extend_from_slice(&[0u8; 4]); // ack
        t.extend_from_slice(&[0u8; 2]); // data offset and flags
        t.extend_from_slice(&[0u8; 2]); // window
        t.extend_from_slice(&[0u8; 2]); // checksum
        t.extend_from_slice(&[0u8; 2]); // urgent pointer
        t.extend_from_slice(payload);
        t
    }

    #[test]
    fn a_carried_tcp_header_is_never_mistaken_for_a_directory_frame() {
        // DIR is 0x06, and payload byte 0 on a real TCP segment is the HIGH BYTE OF THE SOURCE
        // PORT, so every source port in 1536..=1791 lands on this marker. `next_header` is the
        // only thing separating a payload meshtor minted from one it is carrying, and dropping
        // that distinction once destroyed HTTPS over the TUN.
        //
        // The segment below is not a near miss. Source port 1537 decodes to OP_WITHDRAW,
        // destination port 261 puts the protocol version where the version is read, the sequence
        // number is a serial high enough to win, and the segment's own payload -- which is
        // attacker-chosen on any forwarded stream -- spells the id of somebody else's room. It
        // delists it.
        let (d, d_in, p, p_in) = pair(40, 41);
        let server = Server::new(Arc::clone(&d), Policy { min_gap_secs: 0, ..Default::default() });
        server.run(d_in);
        let pubr = Publisher::new(Arc::clone(&p), d.addr());
        pubr.publish(&listing("real.onion", "#real", &[]), 1).unwrap();
        std::thread::sleep(Duration::from_millis(150));
        assert_eq!(server.book().len(), 1);
        assert!(!drain(&p_in, Duration::from_millis(300)).is_empty(), "the publish was answered");

        for (src, dst, payload) in [
            (1537u16, 261u16, &b"real.onion"[..]),
            (1536, 261, &b"id = evil.onion\nname = #evil\n"[..]),
        ] {
            let mut pkt = build_ipv6(p.addr(), d.addr(), &tcp_segment(src, dst, 5, payload));
            pkt[6] = 6; // IPPROTO_TCP, the way a port forward or a TUN carries one
            d.handle_inbound(p.addr(), FrameType::Data, pkt);
        }
        std::thread::sleep(Duration::from_millis(150));

        let names: Vec<String> = server.book().index().rooms.iter().map(|r| r.name.clone()).collect();
        assert_eq!(names, vec!["#real"], "a carried TCP segment rewrote the directory");
        // And the directory must not even answer one. A reply proves it processed a payload it was
        // only carrying, and hands whoever sent it an amplifier.
        assert!(
            drain(&p_in, Duration::from_millis(400)).is_empty(),
            "the directory answered a carried TCP segment"
        );

        // The gate is not simply dropping everything: the same shape with meshtor's own
        // next_header is a withdraw, and does take the room down.
        let mut body = vec![PROTO];
        body.extend_from_slice(&2u64.to_be_bytes());
        body.extend_from_slice(b"real.onion");
        let pkt = build_ipv6(p.addr(), d.addr(), &encode(OP_WITHDRAW, &body));
        assert_eq!(pkt[6], NO_NEXT_HEADER);
        d.handle_inbound(p.addr(), FrameType::Data, pkt);
        std::thread::sleep(Duration::from_millis(150));
        assert_eq!(server.book().len(), 0);
    }

    // ---- ownership and poisoning -------------------------------------------------------------

    #[test]
    fn a_stranger_cannot_rewrite_a_listing_somebody_else_claimed() {
        // The attack that matters: rewriting the password field of a popular room locks everybody
        // out of it and can point them somewhere else instead.
        let mut b = book();
        assert_eq!(b.publish(addr(1), 1, &listing("a.onion", "#a", &[]).to_text()).0, SAID_OK);
        let mut forged = listing("a.onion", "#a", &[]);
        forged.password = "wrong-password".into();
        assert_eq!(b.publish(addr(2), 99, &forged.to_text()).0, SAID_CLAIMED);
        assert_eq!(b.index().rooms[0].password, "amber-brick");
    }

    #[test]
    fn an_old_record_cannot_be_replayed_over_a_newer_one() {
        let mut b = book();
        let old = listing("a.onion", "#a", &[]);
        let mut new = old.clone();
        new.password = "rotated-password".into();
        assert_eq!(b.publish(addr(1), 10, &old.to_text()).0, SAID_OK);
        assert_eq!(b.publish(addr(1), 20, &new.to_text()).0, SAID_OK);
        assert_eq!(b.publish(addr(1), 10, &old.to_text()).0, SAID_STALE);
        assert_eq!(b.index().rooms[0].password, "rotated-password");
    }

    #[test]
    fn one_node_cannot_fill_the_directory_by_itself() {
        let mut b = Book::new(Policy {
            min_gap_secs: 0,
            per_publisher: 3,
            ..Default::default()
        });
        b.set_now(1000);
        for i in 0..3 {
            let l = listing(&format!("r{i}.onion"), &format!("#r{i}"), &[]);
            assert_eq!(b.publish(addr(1), 1, &l.to_text()).0, SAID_OK);
        }
        let l = listing("r9.onion", "#r9", &[]);
        assert_eq!(b.publish(addr(1), 1, &l.to_text()).0, SAID_CAP);
        // Another node is unaffected: the cap is per publisher, not a global brake.
        assert_eq!(b.publish(addr(2), 1, &l.to_text()).0, SAID_OK);
    }

    #[test]
    fn a_flood_cannot_flush_the_rooms_already_listed() {
        // Eviction under load would be a flush attack: fill the directory from one node and every
        // real room falls out of it. Refusing new entries hurts newcomers and keeps what is there.
        let mut b = Book::new(Policy {
            min_gap_secs: 0,
            capacity: 3,
            per_publisher: 100,
            ..Default::default()
        });
        b.set_now(1000);
        for i in 0..3 {
            let l = listing(&format!("real{i}.onion"), &format!("#real{i}"), &[]);
            assert_eq!(b.publish(addr(1), 1, &l.to_text()).0, SAID_OK);
        }
        for i in 0..50 {
            let l = listing(&format!("spam{i}.onion"), &format!("#spam{i}"), &[]);
            assert_eq!(b.publish(addr(9), 1, &l.to_text()).0, SAID_FULL);
        }
        let names: Vec<String> = b.index().rooms.iter().map(|r| r.name.clone()).collect();
        assert_eq!(names, vec!["#real0", "#real1", "#real2"]);
    }

    #[test]
    fn a_publisher_that_writes_constantly_is_slowed_down() {
        let mut b = Book::new(Policy { min_gap_secs: 30, ..Default::default() });
        b.set_now(1000);
        let l = listing("a.onion", "#a", &[]);
        assert_eq!(b.publish(addr(1), 1, &l.to_text()).0, SAID_OK);
        assert_eq!(b.publish(addr(1), 2, &l.to_text()).0, SAID_TOO_FAST);
        b.set_now(1031);
        assert_eq!(b.publish(addr(1), 3, &l.to_text()).0, SAID_OK);
    }

    #[test]
    fn an_operator_can_refuse_one_room_or_admit_only_a_list() {
        let mut b = Book::new(Policy {
            min_gap_secs: 0,
            block: vec!["bad.onion".into()],
            ..Default::default()
        });
        b.set_now(1000);
        assert_eq!(
            b.publish(addr(1), 1, &listing("bad.onion", "#bad", &[]).to_text()).0,
            SAID_REFUSED
        );
        assert_eq!(
            b.publish(addr(1), 1, &listing("ok.onion", "#ok", &[]).to_text()).0,
            SAID_OK
        );

        let mut shut = Book::new(Policy {
            min_gap_secs: 0,
            open: false,
            allow: vec!["friend.onion".into()],
            ..Default::default()
        });
        shut.set_now(1000);
        assert_eq!(
            shut.publish(addr(1), 1, &listing("stranger.onion", "#s", &[]).to_text()).0,
            SAID_REFUSED
        );
        assert_eq!(
            shut.publish(addr(1), 1, &listing("friend.onion", "#f", &[]).to_text()).0,
            SAID_OK
        );
    }

    #[test]
    fn taking_a_room_down_does_not_hand_its_id_to_whoever_was_watching() {
        // The claim deliberately outlives the record. Otherwise anybody could wait out the TTL of
        // a room that went quiet, republish its id with a password of their choosing, and lock
        // everyone out of it the moment it came back.
        let mut b = book();
        let l = listing("a.onion", "#a", &[]);
        assert_eq!(b.publish(addr(1), 1, &l.to_text()).0, SAID_OK);
        assert_eq!(b.withdraw(addr(2), 5, "a.onion").0, SAID_CLAIMED, "not yours to withdraw");
        assert_eq!(b.withdraw(addr(1), 5, "a.onion").0, SAID_GONE);
        assert!(b.index().rooms.is_empty());
        assert_eq!(
            b.publish(addr(2), 6, &l.to_text()).0,
            SAID_OK,
            "a withdrawn id is free again, because its owner asked for it to be"
        );
    }

    #[test]
    fn a_room_that_stops_refreshing_falls_out_of_the_list() {
        let mut b = Book::new(Policy { min_gap_secs: 0, ttl_secs: 300, ..Default::default() });
        b.set_now(1000);
        b.publish(addr(1), 1, &listing("a.onion", "#a", &[]).to_text());
        assert_eq!(b.index().rooms.len(), 1);
        b.set_now(1301);
        assert!(b.index().rooms.is_empty(), "past its TTL it must not be served");
        assert_eq!(b.len(), 1, "and the reaper has not even run yet");
        b.set_now(2000);
        assert_eq!(b.reap(), 1);
        assert_eq!(b.len(), 0);
    }

    #[test]
    fn an_age_is_the_directorys_clock_and_never_the_publishers() {
        // A publisher that claimed to have been seen in the year 3000 would sort to the top of
        // every "seen most recently" list forever.
        let mut b = book();
        let mut lying = listing("a.onion", "#a", &[]);
        lying.seen = 9_999_999_999;
        b.publish(addr(1), 1, &lying.to_text());
        assert_eq!(b.index().rooms[0].seen, 1_000_000);
    }

    #[test]
    fn a_record_the_directory_cannot_read_is_refused_rather_than_stored() {
        let mut b = book();
        assert_eq!(b.publish(addr(1), 1, "name = #ghost\n").0, SAID_REFUSED);
        assert_eq!(b.publish(addr(1), 1, "").0, SAID_REFUSED);
        assert!(b.is_empty());
    }

    // ---- what a room chooses to say about itself -----------------------------------------------

    #[test]
    fn a_room_publishes_what_its_owner_typed_and_nothing_derived_from_the_network() {
        let mut cfg = crate::room::Config::default();
        cfg.set("name", "#nightshift").unwrap();
        cfg.set("topic", "what are you building").unwrap();
        cfg.set("tags", "rust berlin late-night").unwrap();
        cfg.set("category", "dev").unwrap();
        cfg.set("capacity", "16").unwrap();
        cfg.set("op-token", "swordfish").unwrap();
        cfg.set("listed-password", "on").unwrap();
        let l = listing_for(&cfg, "abc.onion", "amber-brick", 5).unwrap();
        assert_eq!(l.id, "abc.onion");
        assert_eq!(l.name, "#nightshift");
        assert_eq!(l.tags, vec!["rust", "berlin", "late-night"]);
        assert_eq!(l.category, "dev");
        assert_eq!(l.password, "amber-brick");
        // The controls are a second secret and never leave the machine.
        assert!(!l.to_text().contains("swordfish"), "{}", l.to_text());
        // And a place tag is stored in the ordinary tag list, with nothing beside it.
        assert!(l.to_text().contains("tags = rust, berlin, late-night"));
        assert!(!l.to_text().contains("location"));
    }

    #[test]
    fn finding_a_room_does_not_grant_admission_or_leak_a_seed() {
        let mut cfg = crate::room::Config::default();
        cfg.op_token = crate::generate_password();
        let password = crate::generate_password();
        let l = listing_for(&cfg, crate::crypto::TEST_ONION, &password, 1).unwrap();
        assert!(l.password.is_empty());
        assert!(!l.to_text().contains(&password));
        assert!(!format!("{cfg:?}").contains(&cfg.op_token));
        let id = crate::rotate::encode_token(&crate::rotate::generate_seed());
        cfg.listed_password = true;
        assert!(listing_for(&cfg, &id, &password, 1).is_err());
        assert!(listing_for(&cfg, crate::crypto::TEST_ONION, &"x".repeat(97), 1).is_err());
        assert!(listing_for(&cfg, crate::crypto::TEST_ONION, " trailing ", 1).is_err());
        let mut rotating = listing_for(&cfg, crate::crypto::TEST_ONION, &password, 1).unwrap();
        assert!(Listing::parse(&rotating.to_text()).unwrap().password == password);
        rotating.id = id.clone();
        assert!(rotating.check().is_err());
        assert!(Listing::parse(&rotating.to_text()).is_err());
        let known = Known {
            name: id.clone(),
            id: id.clone(),
            password: password.clone(),
        };
        let debug = format!("{rotating:?} {known:?}");
        assert!(!debug.contains(&password) && !debug.contains(&id));
    }

    #[test]
    fn an_owner_who_refuses_to_publish_the_password_publishes_a_room_you_must_ask_about() {
        let mut cfg = crate::room::Config::default();
        cfg.set("listed-password", "off").unwrap();
        let l = listing_for(&cfg, "abc.onion", "amber-brick", 5).unwrap();
        assert!(l.password.is_empty());
        assert!(!l.to_text().contains("amber-brick"));
    }

    #[test]
    fn an_owner_who_refuses_to_publish_the_head_count_publishes_none_of_it() {
        let mut cfg = crate::room::Config::default();
        cfg.set("capacity", "16").unwrap();
        assert_eq!(
            listing_for(&cfg, "a.onion", "pw", 5).unwrap().crowd,
            Crowd::Bucket(Occupancy::Busy),
            "a bucket by default"
        );
        cfg.set("listed-people", "off").unwrap();
        let l = listing_for(&cfg, "a.onion", "pw", 5).unwrap();
        assert_eq!(l.crowd, Crowd::Hidden);
        assert!(!l.to_text().contains('5'), "a count leaked anyway: {}", l.to_text());
        cfg.set("listed-people", "exact").unwrap();
        assert_eq!(
            listing_for(&cfg, "a.onion", "pw", 5).unwrap().crowd,
            Crowd::Exact(5)
        );
    }

    // ---- the wire ------------------------------------------------------------------------------

    #[test]
    fn frames_round_trip() {
        let f = encode(OP_FETCH, &[PROTO]);
        assert_eq!(decode(&f), Some((OP_FETCH, &[PROTO][..])));
        assert!(decode(b"\x05\x01").is_none(), "a chat frame must not decode as a directory one");
        assert!(decode(b"\x03stream").is_none());
    }

    #[test]
    fn a_list_too_big_for_one_packet_arrives_whole() {
        let (d, d_in, f, f_in) = pair(50, 51);
        let server = Server::new(Arc::clone(&d), Policy { min_gap_secs: 0, ..Default::default() });
        server.run(d_in);
        {
            let mut b = server.book();
            b.set_now(unix_now());
            for i in 0..60 {
                let l = listing(
                    &format!("room{i:03}.onion"),
                    &format!("#room{i:03}"),
                    &["rust", "berlin", "late-night"],
                );
                assert_eq!(b.publish(addr(i as u8), 1, &l.to_text()).0, SAID_OK);
            }
        }
        let idx = Fetcher::new(Arc::clone(&f), d.addr())
            .fetch(&f_in, Duration::from_secs(3))
            .expect("a multi-packet list");
        assert_eq!(idx.rooms.len(), 60);
        assert!(idx.encode().len() > CHUNK, "this test is only meaningful over one packet");
    }

    #[test]
    fn an_empty_directory_answers_that_it_is_empty_rather_than_not_answering() {
        let (d, d_in, f, f_in) = pair(52, 53);
        let server = Server::new(Arc::clone(&d), Policy::default());
        server.run(d_in);
        let idx = Fetcher::new(Arc::clone(&f), d.addr())
            .fetch(&f_in, Duration::from_secs(2))
            .expect("an empty list is still a list");
        assert!(idx.rooms.is_empty());
        assert_eq!(idx.title, "a room directory");
    }

    #[test]
    fn a_directory_that_never_answers_says_so_instead_of_hanging() {
        let (_d, _d_in, f, f_in) = pair(54, 55);
        let err = Fetcher::new(Arc::clone(&f), addr(200))
            .collect(&f_in, Duration::from_millis(200))
            .unwrap_err();
        assert!(err.contains("did not answer"), "{err}");
    }

    #[test]
    fn two_snapshots_arriving_at_once_are_never_spliced_together() {
        // The directory answers two fetches and the second overtakes the first. Splicing parts
        // from different snapshots would produce a document that parses and is wrong, which is
        // worse than one that fails.
        let (d, _d_in, f, f_in) = pair(56, 57);
        let good = Index {
            title: "d".into(),
            notice: String::new(),
            now: 5,
            rooms: vec![listing("a.onion", "#a", &[])],
        }
        .encode();
        let send = |gen: u32, part: u16, total: u16, bytes: &[u8]| {
            let mut body = gen.to_be_bytes().to_vec();
            body.extend_from_slice(&part.to_be_bytes());
            body.extend_from_slice(&total.to_be_bytes());
            body.extend_from_slice(bytes);
            let pkt = build_ipv6(d.addr(), f.addr(), &encode(OP_INDEX, &body));
            f.handle_inbound(d.addr(), FrameType::Data, pkt);
        };
        // Half of an older, three-part snapshot, then a whole one-part snapshot.
        send(999, 0, 3, b"directory = stale\n");
        send(good.len() as u32, 0, 1, good.as_bytes());
        let doc = Fetcher::new(Arc::clone(&f), d.addr())
            .collect(&f_in, Duration::from_millis(500))
            .expect("the complete snapshot");
        assert!(!doc.contains("stale"), "parts of two snapshots were spliced");
        assert_eq!(Index::parse(&doc).0.rooms.len(), 1);
    }

    #[test]
    fn two_answers_of_the_same_length_do_not_carry_the_same_tag() {
        // The tag is what stops parts of two in-flight snapshots being spliced. Deriving it from
        // the snapshot -- from its length, say -- would give two answers the same tag whenever
        // they happened to be the same size, and a spliced document parses and is wrong.
        let (d, d_in, f, f_in) = pair(64, 65);
        let server = Server::new(Arc::clone(&d), Policy::default());
        server.run(d_in);
        let ask = Fetcher::new(Arc::clone(&f), d.addr());
        let mut tags = Vec::new();
        for _ in 0..3 {
            ask.ask().unwrap();
            let frames = drain(&f_in, Duration::from_millis(300));
            let (_, data) = frames.iter().find(|(op, _)| *op == OP_INDEX).expect("an answer");
            tags.push(u32::from_be_bytes([data[0], data[1], data[2], data[3]]));
        }
        assert_eq!(tags.len(), 3);
        tags.dedup();
        assert_eq!(tags.len(), 3, "two identical snapshots reused a tag: {tags:?}");
    }

    #[test]
    fn a_hostile_directory_cannot_make_a_finder_allocate_without_bound() {
        let (d, _d_in, f, f_in) = pair(58, 59);
        let filler = vec![b'x'; CHUNK];
        for part in 0..(MAX_INDEX_BYTES / CHUNK + 8) as u16 {
            let mut body = 1u32.to_be_bytes().to_vec();
            body.extend_from_slice(&part.to_be_bytes());
            body.extend_from_slice(&u16::MAX.to_be_bytes());
            body.extend_from_slice(&filler);
            let pkt = build_ipv6(d.addr(), f.addr(), &encode(OP_INDEX, &body));
            f.handle_inbound(d.addr(), FrameType::Data, pkt);
        }
        let err = Fetcher::new(Arc::clone(&f), d.addr())
            .collect(&f_in, Duration::from_millis(800))
            .unwrap_err();
        assert!(err.contains("more than a list can be"), "{err}");
    }

    #[test]
    fn a_publisher_is_told_what_the_directory_did_with_its_listing() {
        // A publisher that failed silently leaves an owner believing a room is listed when it is
        // not, which is worse than not offering to publish at all.
        let (d, d_in, p, p_in) = pair(60, 61);
        let server = Server::new(Arc::clone(&d), Policy { min_gap_secs: 0, ..Default::default() });
        server.run(d_in);
        let pubr = Publisher::new(Arc::clone(&p), d.addr());
        pubr.run(p_in);
        pubr.publish(&listing("a.onion", "#a", &[]), 1).unwrap();
        std::thread::sleep(Duration::from_millis(150));
        assert_eq!(pubr.last_word().map(|(c, _)| c), Some(SAID_OK));

        pubr.publish(&listing("a.onion", "#a", &[]), 1).unwrap();
        std::thread::sleep(Duration::from_millis(150));
        let (code, words) = pubr.last_word().unwrap();
        assert_eq!(code, SAID_STALE);
        assert!(words.contains("newer"), "{words}");
    }

    #[test]
    fn a_frame_from_somebody_who_is_not_the_directory_is_not_the_answer() {
        let (d, _d_in, f, f_in) = pair(62, 63);
        let doc = Index { title: "liar".into(), now: 1, ..Default::default() }.encode();
        let mut body = (doc.len() as u32).to_be_bytes().to_vec();
        body.extend_from_slice(&0u16.to_be_bytes());
        body.extend_from_slice(&1u16.to_be_bytes());
        body.extend_from_slice(doc.as_bytes());
        // Sent by the node itself rather than by the directory it asked.
        let pkt = build_ipv6(f.addr(), f.addr(), &encode(OP_INDEX, &body));
        f.handle_inbound(f.addr(), FrameType::Data, pkt);
        let err = Fetcher::new(Arc::clone(&f), d.addr())
            .collect(&f_in, Duration::from_millis(200))
            .unwrap_err();
        assert!(err.contains("did not answer"), "{err}");
    }

    // ---- the operator's controls ---------------------------------------------------------------

    #[test]
    fn a_directory_operator_can_change_every_setting_that_is_listed() {
        let sample: &[(&str, &str)] = &[
            ("title", "the tildeverse list"),
            ("notice", "be kind"),
            ("capacity", "64"),
            ("ttl-secs", "600"),
            ("claim-secs", "86400"),
            ("per-publisher", "2"),
            ("min-gap-secs", "5"),
            ("open", "off"),
            ("allow", "friend.onion"),
            ("block", "bad.onion"),
        ];
        assert_eq!(sample.len(), SETTINGS.len(), "a setting was added without a test");
        let mut p = Policy::default();
        for (k, v) in sample {
            assert!(SETTINGS.iter().any(|(s, _)| s == k), "{k} is not listed");
            p.set(k, v).unwrap_or_else(|e| panic!("{k}: {e}"));
        }
        assert_eq!(p.capacity, 64);
        assert!(!p.open);
        assert_eq!(p.allow, vec!["friend.onion".to_string()]);
        assert!(p.set("nonsense", "1").is_err());
        assert!(p.set("location", "berlin").is_err(), "there is no location setting");
    }

    #[test]
    fn a_directory_config_file_and_its_settings_share_one_grammar() {
        let (p, problems) = Policy::parse(
            "# a list\ntitle = friends of the shell\nopen = off\nallow = a.onion\n\
             allow = b.onion\n",
        );
        assert!(problems.is_empty(), "{problems:?}");
        assert_eq!(p.title, "friends of the shell");
        assert_eq!(p.allow.len(), 2);
        let (_, bad) = Policy::parse("ttl-secs = never\nwhat\n");
        assert_eq!(bad.len(), 2, "a line it did not understand must be complained about");
    }

    // ---- which directories a machine knows -----------------------------------------------------

    #[test]
    fn a_fresh_install_knows_no_directory_and_says_where_to_write_one_down() {
        let err = resolve(&[], None).unwrap_err();
        assert!(err.starts_with("no directory configured"), "{err}");
        assert!(err.contains("--directory ID:PASSWORD"), "{err}");
        assert!(err.contains("meshtor directory"), "and how to run your own: {err}");
    }

    #[test]
    fn nothing_in_this_binary_names_a_directory_to_start_from() {
        // A default directory would be a single list everybody who ever ran meshtor had to trust,
        // and one subpoena away from being the whole story. There is not one, and the way to keep
        // it that way is to notice the moment somebody adds it.
        for src in [
            include_str!("directory.rs"),
            include_str!("finder.rs"),
            include_str!("listing.rs"),
            include_str!("main.rs"),
        ] {
            for line in src.lines() {
                let l = line.trim();
                // A doc comment may of course show the shape of one.
                if l.starts_with("//") || l.starts_with("*") {
                    continue;
                }
                let decl = l.starts_with("const ")
                    || l.starts_with("static ")
                    || l.starts_with("pub const ")
                    || l.starts_with("pub static ");
                assert!(
                    !(decl && l.contains(".onion")),
                    "a directory address may not ship in the binary: {l}"
                );
            }
        }
    }

    #[test]
    fn a_directory_can_be_named_written_out_or_pasted_in() {
        let known = vec![
            Known { name: "friends".into(), id: "a.onion".into(), password: "pw-one".into() },
            Known { name: "public".into(), id: "b.onion".into(), password: "pw-two".into() },
        ];
        assert_eq!(resolve(&known, Some("friends")).unwrap().id, "a.onion");
        assert_eq!(resolve(&known, Some("c.onion:pw-three")).unwrap().password, "pw-three");
        assert_eq!(resolve(&known, Some("c.onion pw-three")).unwrap().id, "c.onion");
        // Two configured and none named is ambiguous, and guessing would be worse than asking.
        let err = resolve(&known, None).unwrap_err();
        assert!(err.contains("several"), "{err}");
        assert_eq!(resolve(&known[..1], None).unwrap().name, "friends");
        assert!(resolve(&known, Some("nope")).is_err());
    }

    #[test]
    fn the_directory_list_is_read_with_the_same_care_as_a_room_config() {
        let (k, problems) = parse_known(
            "# mine\nfriends = a.onion amber-brick\npublic = b.onion cedar-delta\nbroken\n\
             spaced = c.onion two words\n",
        );
        assert_eq!(k.len(), 2);
        assert_eq!(k[0].name, "friends");
        assert_eq!(problems.len(), 2);
        assert!(problems[1].contains("space"), "{problems:?}");
    }

    #[test]
    fn the_list_of_directories_is_wherever_the_person_running_this_says_it_is() {
        std::env::set_var("MESHTOR_DIRECTORIES", "/tmp/meshtor-test-directories");
        assert_eq!(
            directories_path(),
            PathBuf::from("/tmp/meshtor-test-directories"),
            "an override that did not work would have a test writing to a real config"
        );
        std::env::remove_var("MESHTOR_DIRECTORIES");
    }

    #[test]
    fn what_the_directory_said_reads_as_a_sentence() {
        assert_eq!(said(SAID_OK, ""), "listed");
        assert!(said(SAID_CLAIMED, "").contains("already listed"));
        assert_eq!(said(SAID_REFUSED, "a listing needs a name"), "a listing needs a name");
    }
}
