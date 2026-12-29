//! What a room says about itself, and how a person searches a pile of those.
//!
//! Pure: no sockets, no threads, no clock of its own. `directory` owns all of those. Everything
//! here is a function of what it has been told, which is what makes a search result an assertable
//! value rather than something to eyeball.
//!
//! Two things are deliberately absent, and their absence is the design.
//!
//! There is NO LOCATION FIELD. A room that revealed where its host was would defeat the point of
//! running over Tor, and a searcher who sent coordinates would give away their own. `berlin`,
//! `pacific` and `uk-late-night` are ordinary self-declared tags, indistinguishable here from
//! `rust` or `chess`: never measured, never verified, never checked against anything. Nothing in
//! this module knows that one of them names a place.
//!
//! There is NO RADIUS. Without a position it means nothing. What a person actually wants from one
//! is to widen a search that came back thin, and that is [`Index::related`]: the tags that keep
//! turning up beside the ones already asked for, counted over the rooms in hand.
//!
//! Everything a listing carries was typed by the room's owner. Treat it as a claim, not a fact.

use std::collections::BTreeMap;

use crate::room::{clean_text, Occupancy};

pub const MAX_TAGS: usize = 8;
pub const MAX_TAG_LEN: usize = 24;
pub const MAX_NAME: usize = 32;
pub const MAX_TOPIC: usize = 160;
pub const MAX_ID: usize = 128;
pub const MAX_PASSWORD: usize = 96;
/// A whole snapshot, capped because the far end is a stranger. Without this a hostile directory
/// makes a finder allocate until it dies, which is a one-packet denial of service.
pub const MAX_INDEX_BYTES: usize = 512 * 1024;
pub const MAX_ROOMS: usize = 2048;

// ---- how much of the room's population to publish ---------------------------------------------

/// What an owner is willing to say about how many people are in the room.
///
/// An exact head count is membership information: watched over time it says who came and went and
/// how big the group really is. A bucket answers the question anyone actually has -- is it worth
/// walking in -- and `Off` refuses the question entirely, which has to remain possible or the
/// choice is not the owner's.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum People {
    Exact,
    Bucket,
    Off,
}

impl People {
    pub fn parse(s: &str) -> Result<People, String> {
        match s.trim().to_ascii_lowercase().as_str() {
            "exact" | "count" => Ok(People::Exact),
            "bucket" | "rough" => Ok(People::Bucket),
            "off" | "no" | "none" => Ok(People::Off),
            other => Err(format!("{other:?} is not exact, bucket or off")),
        }
    }

    pub fn word(self) -> &'static str {
        match self {
            People::Exact => "exact",
            People::Bucket => "bucket",
            People::Off => "off",
        }
    }
}

/// How full a listed room claimed to be when it last refreshed.
#[derive(Clone, Copy, PartialEq, Eq, Debug, Default)]
pub enum Crowd {
    /// The owner declined to say, which is a setting and not a failure. It is also the default:
    /// a listing that says nothing about its population must not be read as an empty room.
    #[default]
    Hidden,
    Bucket(Occupancy),
    Exact(usize),
}

impl Crowd {
    /// What the room published, given the setting and the head count.
    pub fn of(people: People, n: usize, capacity: usize) -> Crowd {
        match people {
            People::Off => Crowd::Hidden,
            People::Bucket => Crowd::Bucket(Occupancy::of(n, capacity)),
            People::Exact => Crowd::Exact(n),
        }
    }

    pub fn word(self) -> String {
        match self {
            Crowd::Hidden => "not published".into(),
            Crowd::Bucket(o) => o.word().into(),
            Crowd::Exact(0) => "nobody here".into(),
            Crowd::Exact(1) => "1 here".into(),
            Crowd::Exact(n) => format!("{n} here"),
        }
    }

    /// A short cell for a list row, where the column is narrow.
    pub fn short(self) -> String {
        match self {
            Crowd::Hidden => "-".into(),
            Crowd::Bucket(Occupancy::Empty) => "empty".into(),
            Crowd::Bucket(Occupancy::Few) => "a few".into(),
            Crowd::Bucket(Occupancy::Busy) => "busy".into(),
            Crowd::Bucket(Occupancy::Full) => "full".into(),
            Crowd::Exact(n) => format!("{n}"),
        }
    }

    pub fn busy(self) -> bool {
        matches!(
            self,
            Crowd::Bucket(Occupancy::Busy) | Crowd::Bucket(Occupancy::Full)
        ) || matches!(self, Crowd::Exact(n) if n > 3)
    }

    pub fn quiet(self) -> bool {
        matches!(
            self,
            Crowd::Bucket(Occupancy::Empty) | Crowd::Bucket(Occupancy::Few)
        ) || matches!(self, Crowd::Exact(n) if n <= 3)
    }

    pub fn full(self) -> bool {
        matches!(self, Crowd::Bucket(Occupancy::Full))
    }

    /// A nudge, not a verdict: a room with people in it is a better answer than an empty one, all
    /// else equal, but never enough to outrank an actual match.
    fn nudge(self) -> i64 {
        match self {
            Crowd::Hidden => 2,
            Crowd::Bucket(Occupancy::Empty) => 0,
            Crowd::Bucket(Occupancy::Few) => 8,
            Crowd::Bucket(Occupancy::Busy) => 12,
            Crowd::Bucket(Occupancy::Full) => 4,
            Crowd::Exact(0) => 0,
            Crowd::Exact(n) if n <= 3 => 8,
            Crowd::Exact(_) => 12,
        }
    }

    fn to_text(self) -> String {
        match self {
            Crowd::Hidden => "off".into(),
            Crowd::Bucket(Occupancy::Empty) => "bucket:empty".into(),
            Crowd::Bucket(Occupancy::Few) => "bucket:few".into(),
            Crowd::Bucket(Occupancy::Busy) => "bucket:busy".into(),
            Crowd::Bucket(Occupancy::Full) => "bucket:full".into(),
            Crowd::Exact(n) => format!("exact:{n}"),
        }
    }

    fn parse(s: &str) -> Crowd {
        match s.trim().to_ascii_lowercase().split_once(':') {
            Some(("bucket", "empty")) => Crowd::Bucket(Occupancy::Empty),
            Some(("bucket", "few")) => Crowd::Bucket(Occupancy::Few),
            Some(("bucket", "busy")) => Crowd::Bucket(Occupancy::Busy),
            Some(("bucket", "full")) => Crowd::Bucket(Occupancy::Full),
            // A count from a stranger, so it is clamped rather than believed.
            Some(("exact", n)) => Crowd::Exact(n.parse::<usize>().unwrap_or(0).min(100_000)),
            _ => Crowd::Hidden,
        }
    }
}

// ---- tag hygiene ------------------------------------------------------------------------------

/// One tag, reduced to something that can be compared, counted and drawn.
///
/// Lowercase because `Rust` and `rust` are the same tag and a search that treated them as two
/// would split every result set. Narrow because a tag is drawn into a cell of a fixed-width
/// screen: one `char` per cell, so anything wider than a column would shift a row under the
/// diff. Bounded because it arrives from a stranger.
pub fn clean_tag(s: &str) -> String {
    let mut out = String::new();
    for c in s.trim().to_ascii_lowercase().chars() {
        if c.is_ascii_alphanumeric() {
            out.push(c);
        } else if (c == '-' || c == '_' || c == ' ') && !out.ends_with('-') && !out.is_empty() {
            out.push('-');
        }
        if out.chars().count() >= MAX_TAG_LEN {
            break;
        }
    }
    out.trim_matches('-').to_string()
}

/// Split a written tag list on either separator, so `rust, chess` and `rust chess` both work.
pub fn split_tags(s: &str) -> Vec<String> {
    s.split([',', ' ', '\t'])
        .map(clean_tag)
        .filter(|t| !t.is_empty())
        .collect()
}

/// Deduplicate and cap. The cap is the whole anti-stuffing measure: without it one room declares
/// forty tags and turns up in every search anybody runs.
pub fn cap_tags(tags: &[String]) -> Vec<String> {
    let mut out: Vec<String> = Vec::new();
    for t in tags {
        let t = clean_tag(t);
        if !t.is_empty() && !out.contains(&t) {
            out.push(t);
        }
        if out.len() >= MAX_TAGS {
            break;
        }
    }
    out
}

// ---- a listing --------------------------------------------------------------------------------

/// One room, as its owner described it.
///
/// Every field except `seen` was typed by a stranger. `seen` is stamped by the directory from its
/// own clock, because a publisher's clock is both skewed and forgeable and an age is the one thing
/// here a person will actually act on.
#[derive(Clone, PartialEq, Eq, Default)]
pub struct Listing {
    /// Only a fixed address can be advertised. A rotating id would disclose the seed.
    pub id: String,
    pub name: String,
    pub topic: String,
    /// Empty means the owner listed the room without its password: found, but not walked into.
    pub password: String,
    pub category: String,
    pub tags: Vec<String>,
    pub crowd: Crowd,
    pub capacity: usize,
    /// Directory clock at the last accepted refresh.
    pub seen: u64,
}

impl std::fmt::Debug for Listing {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("Listing")
            .field("has_password", &!self.password.is_empty())
            .finish_non_exhaustive()
    }
}

impl Listing {
    pub fn clean(&mut self) {
        self.id = clean_text(&self.id).chars().take(MAX_ID).collect();
        self.name = clean_text(&self.name).chars().take(MAX_NAME).collect();
        self.topic = clean_text(&self.topic).chars().take(MAX_TOPIC).collect();
        self.password = clean_text(&self.password)
            .chars()
            .take(MAX_PASSWORD)
            .collect();
        self.category = clean_tag(&self.category);
        self.tags = cap_tags(&self.tags);
        self.capacity = self.capacity.min(100_000);
    }

    /// Refuse what cannot be acted on. A listing with no id is not a room, it is a rumour.
    pub fn check(&self) -> Result<(), String> {
        if crate::rotate::looks_like_token(&self.id) {
            return Err("a rotating network id is a secret and cannot be listed".into());
        }
        if self.id.is_empty() {
            return Err("a listing with no network id names nothing".into());
        }
        if self.id.chars().any(|c| c.is_ascii_whitespace()) {
            return Err("a network id has no spaces in it".into());
        }
        if self.name.is_empty() {
            return Err("a listing needs a name".into());
        }
        Ok(())
    }

    /// The category first, because it is the coarse bucket a browser starts from.
    pub fn every_tag(&self) -> Vec<String> {
        let mut v = Vec::with_capacity(self.tags.len() + 1);
        if !self.category.is_empty() {
            v.push(self.category.clone());
        }
        for t in &self.tags {
            if !v.contains(t) {
                v.push(t.clone());
            }
        }
        v
    }

    pub fn has_tag(&self, t: &str) -> bool {
        self.category == t || self.tags.iter().any(|x| x == t)
    }

    /// The same `key = value` grammar the room config file uses, so there is one grammar in this
    /// codebase and not two that drift into different bugs.
    pub fn to_text(&self) -> String {
        let mut s = String::new();
        s.push_str(&format!("id = {}\n", self.id));
        s.push_str(&format!("name = {}\n", self.name));
        if !self.topic.is_empty() {
            s.push_str(&format!("topic = {}\n", self.topic));
        }
        if !self.password.is_empty() {
            s.push_str(&format!("password = {}\n", self.password));
        }
        if !self.category.is_empty() {
            s.push_str(&format!("category = {}\n", self.category));
        }
        if !self.tags.is_empty() {
            s.push_str(&format!("tags = {}\n", self.tags.join(", ")));
        }
        s.push_str(&format!("people = {}\n", self.crowd.to_text()));
        if self.capacity > 0 {
            s.push_str(&format!("capacity = {}\n", self.capacity));
        }
        if self.seen > 0 {
            s.push_str(&format!("seen = {}\n", self.seen));
        }
        s
    }

    /// A key it has never heard of is ignored rather than refused, so an older finder can read a
    /// newer directory's index instead of showing nothing at all.
    pub fn parse(text: &str) -> Result<Listing, String> {
        let mut l = Listing::default();
        for raw in text.lines() {
            let line = raw.trim();
            if line.is_empty() || line.starts_with('#') {
                continue;
            }
            let Some((k, v)) = line.split_once('=') else {
                continue;
            };
            let (k, v) = (k.trim().to_ascii_lowercase(), v.trim());
            match k.as_str() {
                "id" => l.id = v.to_string(),
                "name" => l.name = v.to_string(),
                "topic" => l.topic = v.to_string(),
                "password" => l.password = v.to_string(),
                "category" => l.category = v.to_string(),
                "tags" => l.tags = split_tags(v),
                "people" => l.crowd = Crowd::parse(v),
                "capacity" => l.capacity = v.parse().unwrap_or(0),
                "seen" => l.seen = v.parse().unwrap_or(0),
                _ => {}
            }
        }
        l.clean();
        l.check()?;
        Ok(l)
    }
}

// ---- the index --------------------------------------------------------------------------------

/// A directory's whole answer: what it calls itself, what it wants said about it, its clock, and
/// every room it is willing to admit to.
///
/// The whole thing is fetched at once and searched locally. That is not an optimisation, it is the
/// privacy property: a directory that answered queries would learn what everybody was looking for,
/// and correlating a search with an arrival is most of what a directory could be used for.
#[derive(Clone, Debug, Default)]
pub struct Index {
    pub title: String,
    pub notice: String,
    /// The directory's own clock at the moment the snapshot was made. Ages are relative to this,
    /// never to the reader's clock, which is a different clock.
    pub now: u64,
    pub rooms: Vec<Listing>,
}

/// Records are separated by a line that is exactly this. A value can never produce one: a value
/// always arrives as `key = value`, so its line has an `=` in it.
const SEP: &str = "--";

impl Index {
    pub fn encode(&self) -> String {
        let mut s = String::new();
        s.push_str(&format!("directory = {}\n", self.title));
        if !self.notice.is_empty() {
            s.push_str(&format!("notice = {}\n", self.notice));
        }
        s.push_str(&format!("now = {}\n", self.now));
        s.push_str(&format!("rooms = {}\n", self.rooms.len()));
        for r in &self.rooms {
            s.push_str(SEP);
            s.push('\n');
            s.push_str(&r.to_text());
        }
        s
    }

    /// Returns whatever it understood plus a complaint per record it did not. A directory that
    /// serves one malformed record must not cost a finder the other forty.
    pub fn parse(text: &str) -> (Index, Vec<String>) {
        let mut idx = Index::default();
        let mut problems = Vec::new();
        let mut blocks: Vec<Vec<&str>> = vec![Vec::new()];
        // `trim_end_matches('\r')`: a directory operator editing an index on Windows produces CRLF,
        // and a separator line of "--\r" would then never be recognised.
        for line in text.split('\n').map(|l| l.trim_end_matches('\r')) {
            if line.trim() == SEP {
                blocks.push(Vec::new());
            } else {
                blocks.last_mut().unwrap().push(line);
            }
        }
        for line in &blocks[0] {
            let Some((k, v)) = line.split_once('=') else {
                continue;
            };
            match k.trim().to_ascii_lowercase().as_str() {
                "directory" => idx.title = clean_text(v).chars().take(MAX_TOPIC).collect(),
                "notice" => idx.notice = clean_text(v).chars().take(MAX_TOPIC).collect(),
                "now" => idx.now = v.trim().parse().unwrap_or(0),
                _ => {}
            }
        }
        for (n, block) in blocks.iter().enumerate().skip(1) {
            if idx.rooms.len() >= MAX_ROOMS {
                problems.push(format!("stopped at {MAX_ROOMS} rooms; the rest was dropped"));
                break;
            }
            match Listing::parse(&block.join("\n")) {
                Ok(l) => idx.rooms.push(l),
                Err(e) => problems.push(format!("record {n}: {e}")),
            }
        }
        (idx, problems)
    }

    /// Every tag anybody declared, most used first. This is what an empty search shows: somebody
    /// who has just arrived does not know what to type, and a list of words that actually occur is
    /// a better start than a blank screen.
    pub fn tag_cloud(&self, limit: usize) -> Vec<(String, usize)> {
        let mut counts: BTreeMap<String, usize> = BTreeMap::new();
        for r in &self.rooms {
            for t in r.every_tag() {
                *counts.entry(t).or_insert(0) += 1;
            }
        }
        rank_counts(counts, limit)
    }

    /// Rooms matching `q`, best first. Ties break on name and then id, so the same index and the
    /// same query always produce the same order: a list that reshuffled under the cursor would be
    /// unusable.
    pub fn search(&self, q: &Query) -> Vec<usize> {
        let mut hits: Vec<(i64, usize)> = self
            .rooms
            .iter()
            .enumerate()
            .filter_map(|(i, r)| q.score(r, self.now).map(|s| (s, i)))
            .collect();
        match q.sort {
            Sort::Relevance => hits.sort_by(|a, b| {
                b.0.cmp(&a.0)
                    .then_with(|| self.rooms[a.1].name.cmp(&self.rooms[b.1].name))
                    .then_with(|| self.rooms[a.1].id.cmp(&self.rooms[b.1].id))
            }),
            Sort::Busiest => hits.sort_by(|a, b| {
                self.rooms[b.1]
                    .crowd
                    .nudge()
                    .cmp(&self.rooms[a.1].crowd.nudge())
                    .then_with(|| b.0.cmp(&a.0))
                    .then_with(|| self.rooms[a.1].name.cmp(&self.rooms[b.1].name))
            }),
            Sort::Newest => hits.sort_by(|a, b| {
                self.rooms[b.1]
                    .seen
                    .cmp(&self.rooms[a.1].seen)
                    .then_with(|| self.rooms[a.1].name.cmp(&self.rooms[b.1].name))
            }),
            Sort::Name => hits.sort_by(|a, b| {
                self.rooms[a.1]
                    .name
                    .to_ascii_lowercase()
                    .cmp(&self.rooms[b.1].name.to_ascii_lowercase())
                    .then_with(|| self.rooms[a.1].id.cmp(&self.rooms[b.1].id))
            }),
        }
        hits.into_iter().map(|(_, i)| i).collect()
    }

    /// The tags that keep turning up beside what was asked for.
    ///
    /// This is the honest answer to "search by radius". There is no position here to be near, so
    /// there is no distance to widen by; what a person wants when a search comes back thin is a
    /// nudge toward the neighbouring words, and co-occurrence over the rooms already in hand gives
    /// exactly that without asking anybody where they are.
    pub fn related(&self, hits: &[usize], q: &Query, limit: usize) -> Vec<(String, usize)> {
        let mut counts: BTreeMap<String, usize> = BTreeMap::new();
        for &i in hits {
            for t in self.rooms[i].every_tag() {
                // Suggesting back what was just typed is noise, not a suggestion.
                if q.tags.contains(&t) || q.words.iter().any(|w| *w == t) {
                    continue;
                }
                *counts.entry(t).or_insert(0) += 1;
            }
        }
        rank_counts(counts, limit)
    }

    /// Names claimed by more than one room. A directory cannot tell an impostor from a homage, so
    /// the finder marks the collision and leaves the judgement to the person reading it.
    pub fn duplicate_names(&self) -> Vec<String> {
        let mut counts: BTreeMap<String, usize> = BTreeMap::new();
        for r in &self.rooms {
            *counts.entry(r.name.to_ascii_lowercase()).or_insert(0) += 1;
        }
        counts
            .into_iter()
            .filter(|(_, n)| *n > 1)
            .map(|(k, _)| k)
            .collect()
    }
}

fn rank_counts(counts: BTreeMap<String, usize>, limit: usize) -> Vec<(String, usize)> {
    let mut v: Vec<(String, usize)> = counts.into_iter().collect();
    v.sort_by(|a, b| b.1.cmp(&a.1).then_with(|| a.0.cmp(&b.0)));
    v.truncate(limit);
    v
}

// ---- searching --------------------------------------------------------------------------------

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Sort {
    Relevance,
    Busiest,
    Newest,
    Name,
}

impl Sort {
    pub fn word(self) -> &'static str {
        match self {
            Sort::Relevance => "best match",
            Sort::Busiest => "busiest",
            Sort::Newest => "seen most recently",
            Sort::Name => "by name",
        }
    }
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Is {
    Busy,
    Quiet,
    /// A password was published, so this is a room you can actually walk into.
    Open,
}

/// A written search, taken apart.
///
/// The grammar is four things and no more, because a search box nobody can guess the rules of is
/// a search box people type one word into forever:
///
/// * a bare word matches a name, a topic or a tag
/// * `tag:x` demands the tag
/// * `-x` and `-tag:x` exclude
/// * `is:busy`, `is:quiet`, `is:open` and `sort:...` narrow and order
#[derive(Clone, Debug, Default)]
pub struct Query {
    pub words: Vec<String>,
    pub tags: Vec<String>,
    pub not_words: Vec<String>,
    pub not_tags: Vec<String>,
    pub is: Vec<Is>,
    pub sort: Sort,
}

impl Default for Sort {
    fn default() -> Sort {
        Sort::Relevance
    }
}

impl Query {
    pub fn parse(s: &str) -> Query {
        let mut q = Query::default();
        for tok in s.split_whitespace() {
            let (neg, tok) = match tok.strip_prefix('-') {
                Some(rest) if !rest.is_empty() => (true, rest),
                _ => (false, tok),
            };
            let low = tok.to_ascii_lowercase();
            match low.split_once(':') {
                Some(("tag", t)) => {
                    let t = clean_tag(t);
                    if t.is_empty() {
                        continue;
                    }
                    if neg {
                        q.not_tags.push(t);
                    } else {
                        q.tags.push(t);
                    }
                }
                Some(("is", "busy")) => q.is.push(Is::Busy),
                Some(("is", "quiet")) => q.is.push(Is::Quiet),
                Some(("is", "open")) => q.is.push(Is::Open),
                Some(("sort", w)) => {
                    q.sort = match w {
                        "busy" | "busiest" | "people" => Sort::Busiest,
                        "new" | "newest" | "seen" | "fresh" => Sort::Newest,
                        "name" | "az" => Sort::Name,
                        _ => Sort::Relevance,
                    }
                }
                // A colon in a word people actually type (a topic, a url) is not a operator.
                _ => {
                    let w: String = low.chars().filter(|c| !c.is_ascii_whitespace()).collect();
                    if w.is_empty() {
                        continue;
                    }
                    if neg {
                        q.not_words.push(w);
                    } else {
                        q.words.push(w);
                    }
                }
            }
        }
        q
    }

    pub fn is_empty(&self) -> bool {
        self.words.is_empty()
            && self.tags.is_empty()
            && self.not_words.is_empty()
            && self.not_tags.is_empty()
            && self.is.is_empty()
    }

    /// `None` when the room is not an answer at all. A score otherwise, and a bigger one is a
    /// better answer.
    pub fn score(&self, l: &Listing, now: u64) -> Option<i64> {
        for t in &self.not_tags {
            if l.has_tag(t) {
                return None;
            }
        }
        for w in &self.not_words {
            if word_score(l, w) > 0 {
                return None;
            }
        }
        for t in &self.tags {
            if !l.has_tag(t) {
                return None;
            }
        }
        for i in &self.is {
            let ok = match i {
                Is::Busy => l.crowd.busy(),
                Is::Quiet => l.crowd.quiet(),
                Is::Open => !l.password.is_empty() && !l.crowd.full(),
            };
            if !ok {
                return None;
            }
        }
        let mut score = 0i64;
        for w in &self.words {
            let s = word_score(l, w);
            if s == 0 {
                return None;
            }
            score += s;
        }
        // A demanded tag is a match too, or a pure `tag:rust` search would score every room zero
        // and fall back to alphabetical, which reads as broken.
        score += 40 * self.tags.len() as i64;
        score += l.crowd.nudge();
        score += freshness(now, l.seen);
        Some(score)
    }
}

/// Where a word landed. An exact tag beats a name beats a topic, because somebody who typed
/// `chess` meant the chess room before they meant a room that mentioned chess in passing.
fn word_score(l: &Listing, w: &str) -> i64 {
    let mut best = 0i64;
    for t in l.every_tag() {
        if t == w {
            best = best.max(100);
        } else if t.starts_with(w) {
            best = best.max(70);
        } else if t.contains(w) {
            best = best.max(45);
        }
    }
    let name = l.name.to_ascii_lowercase();
    if name == w {
        best = best.max(90);
    } else if name.trim_start_matches(['#', '&']).starts_with(w) {
        best = best.max(60);
    } else if name.contains(w) {
        best = best.max(40);
    }
    if l.topic.to_ascii_lowercase().contains(w) {
        best = best.max(20);
    }
    if l.id.to_ascii_lowercase().starts_with(w) {
        best = best.max(80);
    }
    best
}

/// Recency, as a nudge. A room the directory heard from a minute ago is more likely to still be
/// there than one it last heard from twenty minutes ago, and that is worth something but not much:
/// it is evidence about the host, not about the room being any good.
fn freshness(now: u64, seen: u64) -> i64 {
    match now.saturating_sub(seen) {
        0..=300 => 10,
        301..=900 => 5,
        _ => 0,
    }
}

/// How long ago, in words. Deliberately coarse: a directory's clock and a reader's clock are two
/// clocks, and rendering "seen 63 seconds ago" from a difference of two skewed numbers claims a
/// precision that is not there.
pub fn ago(now: u64, then: u64) -> String {
    let d = now.saturating_sub(then);
    match d {
        0..=59 => "just now".into(),
        60..=3599 => format!("{}m ago", d / 60),
        3600..=86_399 => format!("{}h ago", d / 3600),
        _ => format!("{}d ago", d / 86_400),
    }
}

/// The same, in a couple of columns, for a list row.
pub fn ago_short(now: u64, then: u64) -> String {
    let d = now.saturating_sub(then);
    match d {
        0..=59 => "now".into(),
        60..=3599 => format!("{}m", d / 60),
        3600..=86_399 => format!("{}h", d / 3600),
        _ => format!("{}d", d / 86_400),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn room(name: &str, tags: &[&str], topic: &str) -> Listing {
        let mut l = Listing {
            id: format!("{name}.onion"),
            name: name.into(),
            topic: topic.into(),
            password: "amber-brick".into(),
            category: String::new(),
            tags: tags.iter().map(|t| (*t).to_string()).collect(),
            crowd: Crowd::Bucket(Occupancy::Few),
            capacity: 32,
            seen: 1000,
        };
        l.clean();
        l
    }

    fn index(rooms: Vec<Listing>) -> Index {
        Index {
            title: "a list".into(),
            notice: String::new(),
            now: 1000,
            rooms,
        }
    }

    #[test]
    fn a_tag_is_lowercased_bounded_and_stripped_of_anything_that_is_not_a_tag() {
        assert_eq!(clean_tag("  Rust  "), "rust");
        assert_eq!(clean_tag("Late Night"), "late-night");
        assert_eq!(clean_tag("c++"), "c");
        assert_eq!(clean_tag("--berlin--"), "berlin");
        assert_eq!(clean_tag(""), "");
        assert_eq!(clean_tag("!!!"), "");
        assert_eq!(clean_tag(&"a".repeat(80)).chars().count(), MAX_TAG_LEN);
        // One char per cell is what the whole screen model rests on.
        assert!(clean_tag("caf\u{e9}\u{1f600}")
            .chars()
            .all(|c| c.is_ascii_alphanumeric() || c == '-'));
    }

    #[test]
    fn a_room_cannot_stuff_the_index_with_forty_tags() {
        let many: Vec<String> = (0..40).map(|i| format!("tag{i}")).collect();
        assert_eq!(cap_tags(&many).len(), MAX_TAGS);
        // And the same tag twice is one tag, so the cap cannot be padded past.
        let dupes = vec!["rust".to_string(); 20];
        assert_eq!(cap_tags(&dupes), vec!["rust".to_string()]);
    }

    #[test]
    fn a_listing_survives_a_round_trip_through_the_wire_text() {
        let mut l = room("#nightshift", &["rust", "berlin"], "what are you building");
        l.category = "dev".into();
        l.crowd = Crowd::Exact(7);
        let back = Listing::parse(&l.to_text()).unwrap();
        assert_eq!(back, l);
    }

    #[test]
    fn a_listing_with_no_id_is_a_rumour_and_is_refused() {
        assert!(Listing::parse("name = #ghost\n").is_err());
        assert!(Listing::parse("id = a.onion\n").is_err(), "nor one with no name");
        assert!(Listing::parse("id = a b\nname = x\n").is_err(), "nor an id with a space");
    }

    #[test]
    fn a_key_the_finder_has_never_heard_of_is_ignored_rather_than_fatal() {
        // A newer directory adding a field must not blank an older finder's screen.
        let l = Listing::parse("id = a.onion\nname = #x\nquantum-flavour = strange\n").unwrap();
        assert_eq!(l.name, "#x");
    }

    #[test]
    fn one_bad_record_does_not_cost_the_reader_the_others() {
        let doc = "directory = d\nnow = 5\n--\nid = a.onion\nname = #a\n--\nname = #broken\n\
                   --\nid = c.onion\nname = #c\n";
        let (idx, problems) = Index::parse(doc);
        assert_eq!(idx.rooms.len(), 2);
        assert_eq!(problems.len(), 1);
        assert_eq!(idx.now, 5);
    }

    #[test]
    fn a_record_separator_cannot_be_smuggled_through_a_value() {
        // Every value arrives as `key = value`, so its line always carries an `=` and can never be
        // the bare separator. A topic of `--` must not split one room into two.
        let mut l = room("#x", &[], "--");
        l.topic = "--".into();
        let idx = index(vec![l]);
        let (back, problems) = Index::parse(&idx.encode());
        assert!(problems.is_empty(), "{problems:?}");
        assert_eq!(back.rooms.len(), 1, "a value split a record in two");
        assert_eq!(back.rooms[0].topic, "--");
    }

    #[test]
    fn a_search_ranks_a_tag_above_a_name_above_a_passing_mention() {
        let idx = index(vec![
            room("#general", &[], "we sometimes discuss chess"),
            room("#chess-club", &[], "come and play"),
            room("#thursday", &["chess"], "weekly"),
        ]);
        let hits = idx.search(&Query::parse("chess"));
        let names: Vec<&str> = hits.iter().map(|i| idx.rooms[*i].name.as_str()).collect();
        assert_eq!(names, vec!["#thursday", "#chess-club", "#general"]);
    }

    #[test]
    fn every_word_typed_must_land_somewhere_or_the_room_is_not_an_answer() {
        let idx = index(vec![
            room("#rust-game", &["rust", "gamedev"], "godot"),
            room("#rust-web", &["rust"], "axum"),
        ]);
        assert_eq!(idx.search(&Query::parse("rust game")).len(), 1);
        assert_eq!(idx.search(&Query::parse("rust")).len(), 2);
        assert_eq!(idx.search(&Query::parse("rust knitting")).len(), 0);
    }

    #[test]
    fn a_search_can_demand_a_tag_and_refuse_a_word() {
        let idx = index(vec![
            room("#a", &["rust", "beginners"], ""),
            room("#b", &["rust"], "experts only"),
        ]);
        assert_eq!(idx.search(&Query::parse("tag:rust")).len(), 2);
        assert_eq!(idx.search(&Query::parse("tag:rust -beginners")).len(), 1);
        assert_eq!(idx.search(&Query::parse("tag:rust -tag:beginners")).len(), 1);
        assert_eq!(idx.search(&Query::parse("-tag:rust")).len(), 0);
    }

    #[test]
    fn a_place_name_is_an_ordinary_tag_and_nothing_here_knows_otherwise() {
        // The whole location story: `berlin` is handled by exactly the code that handles `rust`.
        // If this ever stops being true, something has started measuring where people are.
        let idx = index(vec![
            room("#a", &["berlin"], ""),
            room("#b", &["rust"], ""),
        ]);
        let by_place = idx.search(&Query::parse("tag:berlin"));
        let by_topic = idx.search(&Query::parse("tag:rust"));
        assert_eq!(by_place.len(), 1);
        assert_eq!(by_topic.len(), 1);
        assert_eq!(
            idx.rooms[by_place[0]].every_tag(),
            vec!["berlin".to_string()],
            "a place tag must carry no extra structure of any kind"
        );
    }

    #[test]
    fn widening_a_thin_search_suggests_the_tags_that_sit_beside_it() {
        let idx = index(vec![
            room("#a", &["rust", "godot", "gamedev"], ""),
            room("#b", &["rust", "godot"], ""),
            room("#c", &["rust", "embedded"], ""),
            room("#d", &["knitting"], ""),
        ]);
        let q = Query::parse("tag:rust");
        let hits = idx.search(&q);
        let rel = idx.related(&hits, &q, 4);
        assert_eq!(rel[0], ("godot".to_string(), 2));
        assert!(!rel.iter().any(|(t, _)| t == "rust"), "it must not suggest what was typed");
        assert!(!rel.iter().any(|(t, _)| t == "knitting"), "nor a tag off the result set");
    }

    #[test]
    fn a_busy_room_outranks_an_empty_one_but_never_outranks_a_better_match() {
        let mut empty_exact = room("#chess", &["chess"], "");
        empty_exact.crowd = Crowd::Bucket(Occupancy::Empty);
        let mut busy_vague = room("#general", &[], "chess sometimes");
        busy_vague.crowd = Crowd::Bucket(Occupancy::Busy);
        let idx = index(vec![busy_vague, empty_exact]);
        let hits = idx.search(&Query::parse("chess"));
        assert_eq!(idx.rooms[hits[0]].name, "#chess", "liveness must not beat relevance");

        let mut a = room("#one", &["chess"], "");
        a.crowd = Crowd::Bucket(Occupancy::Empty);
        let mut b = room("#two", &["chess"], "");
        b.crowd = Crowd::Bucket(Occupancy::Busy);
        let idx = index(vec![a, b]);
        let hits = idx.search(&Query::parse("chess"));
        assert_eq!(idx.rooms[hits[0]].name, "#two", "all else equal, the busy one first");
    }

    #[test]
    fn the_same_index_and_query_always_produce_the_same_order() {
        // A list that reshuffled under the cursor between keystrokes would be unusable, and every
        // score here is reachable by two rooms at once.
        let idx = index(vec![
            room("#b", &["x"], ""),
            room("#a", &["x"], ""),
            room("#c", &["x"], ""),
        ]);
        let q = Query::parse("tag:x");
        let first = idx.search(&q);
        for _ in 0..20 {
            assert_eq!(idx.search(&q), first);
        }
        let names: Vec<&str> = first.iter().map(|i| idx.rooms[*i].name.as_str()).collect();
        assert_eq!(names, vec!["#a", "#b", "#c"]);
    }

    #[test]
    fn an_owner_who_publishes_nothing_about_the_crowd_publishes_nothing() {
        assert_eq!(Crowd::of(People::Off, 12, 32), Crowd::Hidden);
        assert_eq!(Crowd::of(People::Bucket, 12, 32), Crowd::Bucket(Occupancy::Busy));
        assert_eq!(Crowd::of(People::Exact, 12, 32), Crowd::Exact(12));
        // And what is hidden must survive the wire as hidden, not as zero people.
        let mut l = room("#x", &[], "");
        l.crowd = Crowd::Hidden;
        assert_eq!(Listing::parse(&l.to_text()).unwrap().crowd, Crowd::Hidden);
    }

    #[test]
    fn is_open_means_a_password_was_published_and_there_is_room() {
        let listed = room("#a", &[], "");
        let mut secret = room("#b", &[], "");
        secret.password = String::new();
        let mut full = room("#c", &[], "");
        full.crowd = Crowd::Bucket(Occupancy::Full);
        let idx = index(vec![listed.clone(), secret, full]);
        let hits = idx.search(&Query::parse("is:open"));
        assert_eq!(hits.len(), 1);
        assert_eq!(idx.rooms[hits[0]].name, "#a");
    }

    #[test]
    fn an_empty_search_offers_the_words_that_actually_occur() {
        let idx = index(vec![
            room("#a", &["rust", "chess"], ""),
            room("#b", &["rust"], ""),
        ]);
        assert_eq!(idx.tag_cloud(5), vec![("rust".into(), 2), ("chess".into(), 1)]);
        assert_eq!(idx.search(&Query::parse("")).len(), 2, "an empty query hides nothing");
    }

    #[test]
    fn two_rooms_claiming_one_name_are_both_flagged() {
        let mut a = room("#bank", &[], "");
        a.id = "aaa.onion".into();
        let mut b = room("#Bank", &[], "");
        b.id = "bbb.onion".into();
        let idx = index(vec![a, b, room("#other", &[], "")]);
        assert_eq!(idx.duplicate_names(), vec!["#bank".to_string()]);
    }

    #[test]
    fn an_index_from_a_stranger_cannot_make_the_reader_allocate_without_bound() {
        let mut doc = String::from("directory = flood\nnow = 1\n");
        for i in 0..(MAX_ROOMS + 200) {
            doc.push_str(&format!("--\nid = r{i}.onion\nname = #r{i}\n"));
        }
        let (idx, problems) = Index::parse(&doc);
        assert_eq!(idx.rooms.len(), MAX_ROOMS);
        assert!(problems.iter().any(|p| p.contains("dropped")));
    }

    #[test]
    fn ages_read_as_a_person_would_say_them() {
        assert_eq!(ago(1000, 1000), "just now");
        assert_eq!(ago(1000, 700), "5m ago");
        assert_eq!(ago(10_000, 1000), "2h ago");
        // A publisher's clock ahead of the directory's must not underflow into a huge age.
        assert_eq!(ago(1000, 5000), "just now");
        assert_eq!(ago_short(1000, 700), "5m");
    }
}
