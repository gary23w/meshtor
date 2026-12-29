//! What a room is, who is in it, what was said, and how it looks.
//!
//! Pure: no sockets, no threads, no clock of its own. `chat` owns all of those and hands this
//! module whole lines and a wall time. Everything here is a function of what it has been told,
//! which is what makes a screen an assertable value rather than something to eyeball.
//!
//! The layout follows one rule that is worth stating plainly, because the whole client rests on
//! it: THE HOST NEVER DRAWS THE LAST ROW. `render` blanks it and stops. The client owns that row
//! and draws the input line into it locally, so a keystroke costs no round trip and there is
//! nothing to reconcile. Any host-side arithmetic that reaches row `h-1` breaks that silently,
//! so the region is computed once, here, and every writer is bounded by it.

use std::collections::{BTreeMap, VecDeque};

use crate::listing::People;
use crate::term::{Screen, Style, BOLD, CYAN, DIM, GREEN, MAGENTA, PLAIN, RED, WHITE, YELLOW};

/// Below this a frame would be cropped rather than small, so a client is refused instead.
pub const MIN_COLS: usize = 60;
pub const MIN_ROWS: usize = 16;
/// Above this one member's very large terminal would cost every frame a lot of cells for no
/// readability, and a hostile client could ask for an enormous allocation.
pub const MAX_COLS: usize = 200;
pub const MAX_ROWS: usize = 60;
/// Wide enough that a roster column costs nothing anyone was reading.
pub const SIDEBAR_AT: usize = 100;
pub const SIDEBAR_W: usize = 18;

/// Rows the chrome takes: title, rule, rule, status, input.
const CHROME_ROWS: usize = 5;

pub type SeatId = u64;

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Kind {
    Say,
    System,
    Action,
}

#[derive(Clone, Debug)]
pub struct Line {
    pub seq: u64,
    pub kind: Kind,
    pub who: String,
    pub text: String,
    pub at: u64,
    /// A reply only one seat should see: help, command output, refusals. Kept in the one
    /// transcript so it lands in the right place in time rather than in a separate pane.
    pub private_to: Option<SeatId>,
}

#[derive(Clone, Debug)]
pub struct Seat {
    pub nick: String,
    pub op: bool,
    pub muted: bool,
    pub cols: usize,
    pub rows: usize,
    pub colour: Style,
    /// The oldest line this seat may see, which is how `replay` bounds what a newcomer inherits.
    pub from_seq: u64,
}

/// How full a room is, without saying exactly. Exact numbers are membership information; a
/// bucket answers the question anyone actually has, which is whether it is worth walking in.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Occupancy {
    Empty,
    Few,
    Busy,
    Full,
}

impl Occupancy {
    pub fn of(n: usize, capacity: usize) -> Occupancy {
        if n == 0 {
            Occupancy::Empty
        } else if n >= capacity {
            Occupancy::Full
        } else if n <= 3 {
            Occupancy::Few
        } else {
            Occupancy::Busy
        }
    }

    pub fn word(self) -> &'static str {
        match self {
            Occupancy::Empty => "empty",
            Occupancy::Few => "a few here",
            Occupancy::Busy => "busy",
            Occupancy::Full => "full",
        }
    }
}

// ---- configuration ---------------------------------------------------------------------------

/// Every knob, with the one-line help the room prints for it. Also the list `/set` iterates, so
/// a setting that is not named here does not exist -- there is no second place to look.
pub const SETTINGS: &[(&str, &str)] = &[
    ("name", "what the room is called"),
    ("topic", "the line under the name"),
    ("greeting", "a line shown to each arrival; `-` clears the lot"),
    ("capacity", "how many may be seated at once"),
    ("history", "lines kept before the oldest is forgotten"),
    ("replay", "how much of that history an arrival inherits"),
    ("max-line", "longest line accepted, in characters"),
    ("slow-ms", "shortest gap between one speaker's lines"),
    ("idle-secs", "how long a silent seat is held before it is freed"),
    ("timestamps", "show the clock column"),
    ("colours", "colour nicknames"),
    ("announce", "say when someone arrives or leaves"),
    ("counts", "publish the exact head count, or a bucket"),
    ("locked", "refuse arrivals, keep whoever is already here"),
    ("op-token", "the secret `/op` takes; never shown once set"),
    // Discovery. Every one of these is inert unless the room was started with --publish. Setting
    // a tag does not list a room; only --publish does, and without it these are notes to nobody.
    ("tags", "self-declared words a searcher could find this by; `-` clears"),
    ("category", "one word for the coarse bucket this sits in"),
    ("listed", "keep the listing refreshed, or take it down now"),
    ("listed-password", "put the password in the listing, so people can walk in"),
    ("listed-people", "publish how many are here: exact, bucket or off"),
];

#[derive(Clone, PartialEq, Eq)]
pub struct Config {
    pub name: String,
    pub topic: String,
    pub greeting: Vec<String>,
    pub capacity: usize,
    pub history: usize,
    pub replay: usize,
    pub max_line: usize,
    pub slow_ms: u64,
    pub idle_secs: u64,
    pub timestamps: bool,
    pub colours: bool,
    pub announce: bool,
    pub counts: bool,
    pub locked: bool,
    pub op_token: String,
    /// Self-declared, never verified, never measured. `berlin` is stored, compared and drawn by
    /// exactly the code that stores, compares and draws `rust`; nothing anywhere knows that one
    /// of them names a place, and nothing must start to.
    pub tags: Vec<String>,
    pub category: String,
    /// The live switch on the listing. Turning it off takes the room out of the directory on the
    /// next refresh; it does not, and cannot, take it out of anybody's screenshot.
    pub listed: bool,
    pub listed_password: bool,
    pub listed_people: People,
}

impl std::fmt::Debug for Config {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("Config")
            .field("op_token", &"[redacted]")
            .field("listed_password", &self.listed_password)
            .finish_non_exhaustive()
    }
}

impl Default for Config {
    fn default() -> Config {
        Config {
            name: "#room".into(),
            topic: String::new(),
            greeting: Vec::new(),
            capacity: 32,
            history: 500,
            replay: 40,
            max_line: 400,
            // A round trip is 350-600 ms, so anything under this is not someone typing.
            slow_ms: 700,
            idle_secs: 900,
            timestamps: true,
            colours: true,
            announce: true,
            counts: true,
            locked: false,
            op_token: String::new(),
            tags: Vec::new(),
            category: String::new(),
            listed: true,
            listed_password: false,
            // A bucket by default. An exact head count watched over time says who came and went,
            // and that is a bigger disclosure than the person typing --publish is asking for.
            listed_people: People::Bucket,
        }
    }
}

fn flag(v: &str) -> Result<bool, String> {
    match v.trim().to_ascii_lowercase().as_str() {
        "on" | "true" | "yes" | "1" => Ok(true),
        "off" | "false" | "no" | "0" => Ok(false),
        other => Err(format!("{other:?} is not on or off")),
    }
}

fn num(v: &str, lo: u64, hi: u64) -> Result<u64, String> {
    match v.trim().parse::<u64>() {
        Ok(n) if (lo..=hi).contains(&n) => Ok(n),
        Ok(n) => Err(format!("{n} is outside {lo}..{hi}")),
        Err(_) => Err(format!("{v:?} is not a number")),
    }
}

impl Config {
    /// Apply one `key value` setting. The same call backs the config file and `/set`, so the two
    /// cannot drift into different grammars with different bugs.
    pub fn set(&mut self, key: &str, value: &str) -> Result<String, String> {
        let v = clean_text(value);
        match key.trim().to_ascii_lowercase().as_str() {
            "name" => {
                self.name = v.chars().take(32).collect();
                Ok(format!("name is now {:?}", self.name))
            }
            "topic" => {
                self.topic = v.chars().take(160).collect();
                Ok(format!("topic is now {:?}", self.topic))
            }
            "greeting" => {
                if v == "-" {
                    self.greeting.clear();
                    Ok("greeting cleared".into())
                } else {
                    self.greeting.push(v.chars().take(160).collect());
                    Ok(format!("greeting is now {} line(s)", self.greeting.len()))
                }
            }
            "capacity" => {
                self.capacity = num(&v, 1, 512)? as usize;
                Ok(format!("capacity is now {}", self.capacity))
            }
            "history" => {
                self.history = num(&v, 0, 5000)? as usize;
                Ok(format!("history is now {} lines", self.history))
            }
            "replay" => {
                self.replay = num(&v, 0, 5000)? as usize;
                Ok(format!("replay is now {} lines", self.replay))
            }
            "max-line" => {
                self.max_line = num(&v, 1, 1000)? as usize;
                Ok(format!("max-line is now {}", self.max_line))
            }
            "slow-ms" => {
                self.slow_ms = num(&v, 0, 60_000)?;
                Ok(format!("slow-ms is now {}", self.slow_ms))
            }
            "idle-secs" => {
                self.idle_secs = num(&v, 30, 86_400)?;
                Ok(format!("idle-secs is now {}", self.idle_secs))
            }
            "timestamps" => {
                self.timestamps = flag(&v)?;
                Ok(format!("timestamps {}", onoff(self.timestamps)))
            }
            "colours" | "colors" => {
                self.colours = flag(&v)?;
                Ok(format!("colours {}", onoff(self.colours)))
            }
            "announce" => {
                self.announce = flag(&v)?;
                Ok(format!("announce {}", onoff(self.announce)))
            }
            "counts" => {
                self.counts = flag(&v)?;
                Ok(format!("counts {}", onoff(self.counts)))
            }
            "locked" => {
                self.locked = flag(&v)?;
                Ok(format!("locked {}", onoff(self.locked)))
            }
            "op-token" => {
                self.op_token = v;
                Ok("op token set".into())
            }
            "tags" => {
                // Replaces rather than appends, unlike `greeting`: a tag list is one statement
                // about what a room is, and an owner correcting it means the new list.
                if v == "-" {
                    self.tags.clear();
                } else {
                    self.tags = crate::listing::split_tags(&v);
                }
                if self.tags.is_empty() {
                    Ok("tags cleared".into())
                } else {
                    Ok(format!("tags are now {}", self.tags.join(" ")))
                }
            }
            "category" => {
                self.category = crate::listing::clean_tag(&v);
                Ok(format!("category is now {:?}", self.category))
            }
            "listed" => {
                self.listed = flag(&v)?;
                Ok(format!("listed {}", onoff(self.listed)))
            }
            "listed-password" => {
                self.listed_password = flag(&v)?;
                Ok(format!("listed-password {}", onoff(self.listed_password)))
            }
            "listed-people" => {
                self.listed_people = People::parse(&v)?;
                Ok(format!("listed-people is now {}", self.listed_people.word()))
            }
            other => Err(format!("no such setting: {other:?}")),
        }
    }

    /// Every setting and its current value, for `/set` with no arguments. The op token is a
    /// secret that grants control of the room, so it is reported as set or unset and never shown.
    pub fn describe(&self) -> Vec<(String, String)> {
        SETTINGS
            .iter()
            .map(|(k, _)| {
                let v = match *k {
                    "name" => self.name.clone(),
                    "topic" => self.topic.clone(),
                    "greeting" => format!("{} line(s)", self.greeting.len()),
                    "capacity" => self.capacity.to_string(),
                    "history" => self.history.to_string(),
                    "replay" => self.replay.to_string(),
                    "max-line" => self.max_line.to_string(),
                    "slow-ms" => self.slow_ms.to_string(),
                    "idle-secs" => self.idle_secs.to_string(),
                    "timestamps" => onoff(self.timestamps).into(),
                    "colours" => onoff(self.colours).into(),
                    "announce" => onoff(self.announce).into(),
                    "counts" => onoff(self.counts).into(),
                    "locked" => onoff(self.locked).into(),
                    "op-token" => {
                        if self.op_token.is_empty() { "unset" } else { "set" }.into()
                    }
                    "tags" => {
                        if self.tags.is_empty() {
                            "none".into()
                        } else {
                            self.tags.join(" ")
                        }
                    }
                    "category" => {
                        if self.category.is_empty() {
                            "none".into()
                        } else {
                            self.category.clone()
                        }
                    }
                    "listed" => onoff(self.listed).into(),
                    "listed-password" => onoff(self.listed_password).into(),
                    "listed-people" => self.listed_people.word().into(),
                    _ => String::new(),
                };
                ((*k).to_string(), v)
            })
            .collect()
    }

    /// Read a config file: `key = value`, blank lines ignored, and a whole line beginning `#` is
    /// a comment. Only a whole line: rooms are conventionally called `#something`, so a trailing
    /// comment rule would quietly turn `name = #dusk` into a room with no name.
    ///
    /// Returns whatever it understood plus a complaint per line it did not, because a silently
    /// ignored setting is a room that does not behave the way its owner wrote it down.
    pub fn parse(text: &str) -> (Config, Vec<String>) {
        let mut cfg = Config::default();
        let mut problems = Vec::new();
        for (n, raw) in text.lines().enumerate() {
            let line = raw.trim();
            if line.is_empty() || line.starts_with('#') {
                continue;
            }
            match line.split_once('=') {
                Some((k, v)) => {
                    if let Err(e) = cfg.set(k.trim(), v.trim()) {
                        problems.push(format!("line {}: {e}", n + 1));
                    }
                }
                None => problems.push(format!("line {}: want `key = value`", n + 1)),
            }
        }
        (cfg, problems)
    }
}

fn onoff(b: bool) -> &'static str {
    if b {
        "on"
    } else {
        "off"
    }
}

// ---- text hygiene ----------------------------------------------------------------------------

/// Reduce text to printable ASCII.
///
/// `Screen::write` drops control characters, but `Screen::put` does not and `Painter` emits a
/// cell's char verbatim, so a control byte placed in a cell reaches the terminal as a control
/// byte. This is the gate, and it is deliberately narrower than "not a control character":
/// one `char` occupies one cell here, so a double-width glyph would shift the real terminal
/// without shifting the model and every later diff on that row would land a column off.
pub fn clean_text(s: &str) -> String {
    s.chars()
        .filter(|c| (' '..='~').contains(c))
        .collect::<String>()
        .trim()
        .to_string()
}

/// A nickname: printable ASCII, no spaces, nothing that could be read as a command.
pub fn clean_nick(s: &str) -> String {
    let n: String = s
        .chars()
        .filter(|c| c.is_ascii_alphanumeric() || "_-[]{}^|".contains(*c))
        .take(16)
        .collect();
    if n.is_empty() {
        "anon".into()
    } else {
        n
    }
}

fn nick_colour(nick: &str) -> Style {
    const P: [Style; 6] = [CYAN, GREEN, YELLOW, MAGENTA, BLUE_ISH, RED];
    let mut h: u32 = 2166136261;
    for b in nick.as_bytes() {
        h ^= *b as u32;
        h = h.wrapping_mul(16777619);
    }
    P[(h % P.len() as u32) as usize]
}

/// Blue on a dark terminal is often barely legible, so the palette uses bright blue via BOLD.
const BLUE_ISH: Style = crate::term::BLUE | BOLD;

/// Break `text` into lines of at most `width` columns, cutting a word that could never fit.
fn wrap(text: &str, width: usize) -> Vec<String> {
    let width = width.max(1);
    let mut out: Vec<String> = Vec::new();
    let mut cur: Vec<char> = Vec::new();
    for word in text.split_whitespace() {
        let mut w: Vec<char> = word.chars().collect();
        while w.len() > width {
            if !cur.is_empty() {
                out.push(cur.iter().collect());
                cur.clear();
            }
            out.push(w[..width].iter().collect());
            w = w[width..].to_vec();
        }
        if cur.is_empty() {
            cur = w;
        } else if cur.len() + 1 + w.len() <= width {
            cur.push(' ');
            cur.extend(w);
        } else {
            out.push(cur.iter().collect());
            cur = w;
        }
    }
    if !cur.is_empty() || out.is_empty() {
        out.push(cur.iter().collect());
    }
    out
}

fn hhmm(at: u64) -> String {
    format!("{:02}:{:02}", (at / 3600) % 24, (at / 60) % 60)
}

// ---- the room --------------------------------------------------------------------------------

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Refusal {
    Full,
    Locked,
}

/// What became of a submitted line, which is what the sender is acknowledged with.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Outcome {
    Accepted,
    TooLong,
    Muted,
    Quit,
}

pub struct Room {
    cfg: Config,
    seats: BTreeMap<SeatId, Seat>,
    lines: VecDeque<Line>,
    next_seat: SeatId,
    next_seq: u64,
    now: u64,
    epoch: u64,
    kicked: Vec<SeatId>,
}

impl Room {
    pub fn new(cfg: Config) -> Room {
        Room {
            cfg,
            seats: BTreeMap::new(),
            lines: VecDeque::new(),
            next_seat: 1,
            next_seq: 1,
            now: 0,
            epoch: 1,
            kicked: Vec::new(),
        }
    }

    pub fn config(&self) -> &Config {
        &self.cfg
    }

    /// Bumped by anything that changes what a screen would show, so a session that has already
    /// drawn this epoch can be skipped without rendering it to find out.
    pub fn epoch(&self) -> u64 {
        self.epoch
    }

    pub fn set_now(&mut self, now: u64) {
        self.now = now;
    }

    pub fn count(&self) -> usize {
        self.seats.len()
    }

    pub fn occupancy(&self) -> Occupancy {
        Occupancy::of(self.seats.len(), self.cfg.capacity)
    }

    pub fn seat(&self, id: SeatId) -> Option<&Seat> {
        self.seats.get(&id)
    }

    pub fn nicks(&self) -> Vec<String> {
        self.seats.values().map(|s| s.nick.clone()).collect()
    }

    /// Seats an op has thrown out since this was last called.
    pub fn take_kicked(&mut self) -> Vec<SeatId> {
        std::mem::take(&mut self.kicked)
    }

    fn bump(&mut self) {
        self.epoch = self.epoch.wrapping_add(1);
    }

    fn push(&mut self, kind: Kind, who: &str, text: &str, private_to: Option<SeatId>) {
        let seq = self.next_seq;
        self.next_seq += 1;
        self.lines.push_back(Line {
            seq,
            kind,
            who: who.to_string(),
            text: clean_text(text),
            at: self.now,
            private_to,
        });
        while self.lines.len() > self.cfg.history {
            self.lines.pop_front();
        }
        self.bump();
    }

    pub fn system(&mut self, text: &str) {
        self.push(Kind::System, "-", text, None);
    }

    fn note(&mut self, to: SeatId, text: &str) {
        self.push(Kind::System, "-", text, Some(to));
    }

    fn unique_nick(&self, want: &str) -> String {
        let base = clean_nick(want);
        if !self.seats.values().any(|s| s.nick == base) {
            return base;
        }
        for n in 2..1000 {
            let cand = format!("{}{}", base.chars().take(13).collect::<String>(), n);
            if !self.seats.values().any(|s| s.nick == cand) {
                return cand;
            }
        }
        base
    }

    /// The seq a newcomer starts reading from, so `replay` bounds what they inherit.
    fn replay_floor(&self) -> u64 {
        let public: Vec<u64> = self
            .lines
            .iter()
            .filter(|l| l.private_to.is_none())
            .map(|l| l.seq)
            .collect();
        if public.len() <= self.cfg.replay {
            return 0;
        }
        public[public.len() - self.cfg.replay]
    }

    pub fn join(&mut self, nick: &str, cols: usize, rows: usize) -> Result<SeatId, Refusal> {
        if self.cfg.locked {
            return Err(Refusal::Locked);
        }
        if self.seats.len() >= self.cfg.capacity {
            return Err(Refusal::Full);
        }
        let nick = self.unique_nick(nick);
        let id = self.next_seat;
        self.next_seat += 1;
        let from_seq = self.replay_floor();
        self.seats.insert(
            id,
            Seat {
                colour: nick_colour(&nick),
                nick: nick.clone(),
                op: false,
                muted: false,
                cols: cols.clamp(MIN_COLS, MAX_COLS),
                rows: rows.clamp(MIN_ROWS, MAX_ROWS),
                from_seq,
            },
        );
        for g in self.cfg.greeting.clone() {
            self.note(id, &g);
        }
        self.note(id, "-- you joined. /help lists what you can do --");
        if self.cfg.announce {
            self.push(Kind::System, "-", &format!("{nick} joined"), None);
        }
        self.bump();
        Ok(id)
    }

    pub fn leave(&mut self, id: SeatId) {
        let Some(seat) = self.seats.remove(&id) else {
            return;
        };
        // A departed seat's private replies are addressed to nobody now, and would otherwise sit
        // in the transcript pushing real lines out of it.
        self.lines.retain(|l| l.private_to != Some(id));
        if self.cfg.announce {
            self.push(Kind::System, "-", &format!("{} left", seat.nick), None);
        }
        self.bump();
    }

    pub fn resize(&mut self, id: SeatId, cols: usize, rows: usize) {
        if let Some(s) = self.seats.get_mut(&id) {
            s.cols = cols.clamp(MIN_COLS, MAX_COLS);
            s.rows = rows.clamp(MIN_ROWS, MAX_ROWS);
            self.bump();
        }
    }

    fn find_nick(&self, nick: &str) -> Option<SeatId> {
        let want = nick.trim().to_ascii_lowercase();
        self.seats
            .iter()
            .find(|(_, s)| s.nick.to_ascii_lowercase() == want)
            .map(|(id, _)| *id)
    }

    fn is_op(&self, id: SeatId) -> bool {
        self.seats.get(&id).map(|s| s.op).unwrap_or(false)
    }

    /// One line from one seat. `/`-prefixed lines are commands; everything else is speech.
    pub fn submit(&mut self, id: SeatId, raw: &str) -> Outcome {
        if !self.seats.contains_key(&id) {
            return Outcome::Accepted;
        }
        let text = clean_text(raw);
        if text.is_empty() {
            return Outcome::Accepted;
        }
        // A room may allow very short messages. Its generated token must still work.
        // Only the operator command gets an allowance, bounded by the configured token.
        let operator_login = text
            .split_once(' ')
            .is_some_and(|(cmd, _)| cmd.eq_ignore_ascii_case("/op"))
            && text.len() <= 4 + self.cfg.op_token.len();
        if text.chars().count() > self.cfg.max_line && !operator_login {
            // Refused whole rather than truncated: half a sentence attributed to someone is worse
            // than no sentence, and they still have what they typed.
            return Outcome::TooLong;
        }
        if let Some(rest) = text.strip_prefix('/') {
            return self.command(id, rest);
        }
        if self.seats[&id].muted {
            return Outcome::Muted;
        }
        let who = self.seats[&id].nick.clone();
        self.push(Kind::Say, &who, &text, None);
        Outcome::Accepted
    }

    fn command(&mut self, id: SeatId, rest: &str) -> Outcome {
        let (cmd, arg) = match rest.split_once(' ') {
            Some((c, a)) => (c.to_ascii_lowercase(), a.trim().to_string()),
            None => (rest.to_ascii_lowercase(), String::new()),
        };
        let me = self.seats[&id].nick.clone();
        let op = self.is_op(id);
        match cmd.as_str() {
            "help" | "?" => {
                self.note(id, "/me ACTION   /nick NAME   /who   /motd   /quit");
                if op {
                    self.note(id, "op: /topic TEXT   /set [KEY [VALUE]]   /lock   /unlock");
                    self.note(id, "op: /kick NICK   /mute NICK   /unmute NICK   /deop");
                } else {
                    self.note(id, "/op TOKEN grants the room controls, if the owner set one");
                }
                Outcome::Accepted
            }
            "me" if !arg.is_empty() => {
                if self.seats[&id].muted {
                    return Outcome::Muted;
                }
                self.push(Kind::Action, &me, &arg, None);
                Outcome::Accepted
            }
            "who" => {
                let who = self.nicks().join(" ");
                self.note(id, &format!("here: {who}"));
                Outcome::Accepted
            }
            "motd" => {
                for g in self.cfg.greeting.clone() {
                    self.note(id, &g);
                }
                Outcome::Accepted
            }
            "nick" if !arg.is_empty() => {
                let want = self.unique_nick(&arg);
                if want == me {
                    return Outcome::Accepted;
                }
                if let Some(s) = self.seats.get_mut(&id) {
                    s.nick = want.clone();
                    s.colour = nick_colour(&want);
                }
                if self.cfg.announce {
                    self.push(Kind::System, "-", &format!("{me} is now {want}"), None);
                }
                self.bump();
                Outcome::Accepted
            }
            "quit" => Outcome::Quit,
            "op" => {
                use subtle::ConstantTimeEq;
                if self.cfg.op_token.is_empty()
                    || !bool::from(self.cfg.op_token.as_bytes().ct_eq(arg.as_bytes()))
                {
                    self.note(id, "that is not the token for this room");
                } else {
                    if let Some(s) = self.seats.get_mut(&id) {
                        s.op = true;
                    }
                    self.note(id, "you have the room controls. /help lists them");
                    self.bump();
                }
                Outcome::Accepted
            }
            "deop" => {
                if let Some(s) = self.seats.get_mut(&id) {
                    s.op = false;
                }
                self.bump();
                Outcome::Accepted
            }
            // -- everything below needs the token -------------------------------------------
            "topic" | "set" | "lock" | "unlock" | "kick" | "mute" | "unmute" if !op => {
                self.note(id, &format!("/{cmd} is for the room's owner. /op TOKEN first"));
                Outcome::Accepted
            }
            "topic" => {
                let _ = self.cfg.set("topic", &arg);
                let t = self.cfg.topic.clone();
                self.push(Kind::System, "-", &format!("{me} set the topic: {t}"), None);
                Outcome::Accepted
            }
            "lock" | "unlock" => {
                self.cfg.locked = cmd == "lock";
                let what = if self.cfg.locked { "locked" } else { "unlocked" };
                self.push(Kind::System, "-", &format!("{me} {what} the room"), None);
                Outcome::Accepted
            }
            "set" => {
                if arg.is_empty() {
                    for (k, v) in self.cfg.describe() {
                        self.note(id, &format!("{k} = {v}"));
                    }
                    return Outcome::Accepted;
                }
                match arg.split_once(' ') {
                    None => {
                        let key = arg.to_ascii_lowercase();
                        match self.cfg.describe().into_iter().find(|(k, _)| *k == key) {
                            Some((k, v)) => {
                                let help = SETTINGS
                                    .iter()
                                    .find(|(s, _)| *s == k)
                                    .map(|(_, h)| *h)
                                    .unwrap_or("");
                                self.note(id, &format!("{k} = {v}   ({help})"));
                            }
                            None => self.note(id, &format!("no such setting: {key:?}")),
                        }
                    }
                    Some((k, v)) => match self.cfg.set(k, v) {
                        Ok(msg) => {
                            self.push(Kind::System, "-", &format!("{me}: {msg}"), None);
                        }
                        Err(e) => self.note(id, &e),
                    },
                }
                self.bump();
                Outcome::Accepted
            }
            "kick" | "mute" | "unmute" => {
                let Some(target) = self.find_nick(&arg) else {
                    self.note(id, &format!("nobody here is called {arg:?}"));
                    return Outcome::Accepted;
                };
                let their = self.seats[&target].nick.clone();
                match cmd.as_str() {
                    "kick" => {
                        self.kicked.push(target);
                        self.push(Kind::System, "-", &format!("{me} removed {their}"), None);
                    }
                    _ => {
                        let muted = cmd == "mute";
                        if let Some(s) = self.seats.get_mut(&target) {
                            s.muted = muted;
                        }
                        let what = if muted { "muted" } else { "unmuted" };
                        self.push(Kind::System, "-", &format!("{me} {what} {their}"), None);
                    }
                }
                self.bump();
                Outcome::Accepted
            }
            other => {
                self.note(id, &format!("no such command: /{other}   (try /help)"));
                Outcome::Accepted
            }
        }
    }

    // ---- rendering ---------------------------------------------------------------------------

    /// The transcript region, in rows. Everything that draws a message is bounded by this, and
    /// row `h-1` is deliberately not in it.
    fn region(h: usize) -> (usize, usize) {
        (2, h - CHROME_ROWS)
    }

    /// The frame this seat should be shown.
    pub fn render(&self, viewer: SeatId) -> Screen {
        let (w, h) = self
            .seats
            .get(&viewer)
            .map(|s| (s.cols, s.rows))
            .unwrap_or((80, 24));
        let w = w.clamp(MIN_COLS, MAX_COLS);
        let h = h.clamp(MIN_ROWS, MAX_ROWS);
        let mut s = Screen::new(w, h);
        let wide = w >= SIDEBAR_AT;
        let t = if wide { w - SIDEBAR_W } else { w };
        let (top, rows) = Self::region(h);

        self.title(&mut s, t);
        s.fill(1, '-', DIM);
        self.transcript(&mut s, viewer, t, top, rows);
        if wide {
            self.sidebar(&mut s, t, top, rows);
        }
        s.fill(h - 3, '-', DIM);
        if !wide {
            self.presence(&mut s, h - 3, w);
        }
        self.status(&mut s, viewer, h - 2, t);
        // The client draws here. Blanking it is what makes the two halves disjoint: the host's
        // diff will never mention a cell in this row, so whatever the client puts there survives.
        s.fill(h - 1, ' ', PLAIN);
        s
    }

    fn title(&self, s: &mut Screen, t: usize) {
        let right = {
            let head = if self.cfg.counts {
                format!("{} here", self.seats.len())
            } else {
                self.occupancy().word().to_string()
            };
            if self.cfg.locked {
                format!("{head} - locked")
            } else {
                head
            }
        };
        let rx = t.saturating_sub(right.chars().count() + 1);
        put_str(s, rx, 0, t, &right, DIM);

        let mut x = put_str(s, 1, 0, t, &self.cfg.name, CYAN | BOLD);
        if !self.cfg.topic.is_empty() && x + 3 < rx {
            x = put_str(s, x + 2, 0, rx.saturating_sub(1), "- ", DIM);
            put_str(s, x, 0, rx.saturating_sub(1), &self.cfg.topic, PLAIN);
        }
    }

    fn transcript(&self, s: &mut Screen, viewer: SeatId, t: usize, top: usize, rows: usize) {
        let nick_w = if t >= 76 { 10 } else { 8 };
        let clock_w = if self.cfg.timestamps { 6 } else { 0 };
        let nick_x = 2 + clock_w;
        let text_x = nick_x + nick_w + 1;
        let avail = t.saturating_sub(text_x).max(1);
        let me = self.seats.get(&viewer).map(|q| q.nick.clone());
        let floor = self.seats.get(&viewer).map(|q| q.from_seq).unwrap_or(0);

        // Newest first until the region is full, so the bottom of the screen is the present and
        // a line too long to fit is cut at the top rather than the bottom.
        let mut picked: Vec<(&Line, String, bool)> = Vec::new();
        for l in self.lines.iter().rev() {
            if l.seq < floor {
                break;
            }
            if l.private_to.is_some() && l.private_to != Some(viewer) {
                continue;
            }
            let segs = wrap(&l.text, avail);
            for (k, seg) in segs.iter().enumerate().rev() {
                picked.push((l, seg.clone(), k == 0));
                if picked.len() >= rows {
                    break;
                }
            }
            if picked.len() >= rows {
                break;
            }
        }
        picked.reverse();

        let mut last_stamp: Option<String> = None;
        for (i, (l, seg, first)) in picked.iter().enumerate() {
            let y = top + i;
            let mentioned = matches!(l.kind, Kind::Say)
                && me
                    .as_deref()
                    .map(|n| mentions(&l.text, n) && l.who != n)
                    .unwrap_or(false);
            if *first {
                // Column 0 sits eight columns left of where the text begins. A marker that far
                // from the thing it marks reads as a rendering fault rather than a signal, so
                // only the two that earn the distance keep it: an action, and a line naming you.
                // A system line is already dim and already wrapped in dashes.
                let gutter = match l.kind {
                    Kind::Action => ('*', MAGENTA),
                    Kind::Say if mentioned => ('!', YELLOW | BOLD),
                    Kind::System | Kind::Say => (' ', PLAIN),
                };
                s.put(0, y, gutter.0, gutter.1);

                // A system line carries no clock: joins and parts are noise enough already.
                if self.cfg.timestamps && l.kind != Kind::System {
                    let stamp = hhmm(l.at);
                    if last_stamp.as_deref() != Some(stamp.as_str()) {
                        put_str(s, 2, y, t, &stamp, DIM);
                        last_stamp = Some(stamp);
                    }
                }

                let (label, style) = match l.kind {
                    Kind::System => ("-".to_string(), DIM),
                    _ => (
                        l.who.chars().take(nick_w).collect::<String>(),
                        self.style_for(&l.who),
                    ),
                };
                let pad = nick_w.saturating_sub(label.chars().count());
                put_str(s, nick_x + pad, y, nick_x + nick_w, &label, style);
            }
            let body = match l.kind {
                Kind::System => DIM,
                Kind::Action => self.style_for(&l.who),
                Kind::Say => PLAIN,
            };
            put_str(s, text_x, y, t, seg, body);
        }
    }

    fn style_for(&self, nick: &str) -> Style {
        if self.cfg.colours {
            nick_colour(nick)
        } else {
            WHITE
        }
    }

    fn sidebar(&self, s: &mut Screen, t: usize, top: usize, rows: usize) {
        for y in top..top + rows {
            s.put(t, y, '|', DIM);
        }
        let x = t + 2;
        let head = if self.cfg.counts {
            format!("here ({})", self.seats.len())
        } else {
            self.occupancy().word().to_string()
        };
        put_str(s, x, top, s.w, &head, DIM);
        for (i, seat) in self.seats.values().enumerate() {
            if top + 2 + i >= top + rows {
                break;
            }
            let label = if seat.op {
                format!("@{}", seat.nick)
            } else {
                seat.nick.clone()
            };
            put_str(s, x, top + 2 + i, s.w, &label, self.style_for(&seat.nick));
        }
    }

    fn presence(&self, s: &mut Screen, y: usize, w: usize) {
        if self.seats.is_empty() {
            return;
        }
        let mut x = 2;
        let limit = w.saturating_sub(2);
        s.put(1, y, ' ', PLAIN);
        for (i, seat) in self.seats.values().enumerate() {
            let need = seat.nick.chars().count() + 1;
            if x + need >= limit {
                let more = format!("+{}", self.seats.len() - i);
                x = put_str(s, x, y, limit, &more, DIM);
                break;
            }
            x = put_str(s, x, y, limit, &seat.nick, self.style_for(&seat.nick));
            x += 1;
        }
        s.put(x.min(limit), y, ' ', PLAIN);
    }

    fn status(&self, s: &mut Screen, viewer: SeatId, y: usize, t: usize) {
        let Some(seat) = self.seats.get(&viewer) else {
            return;
        };
        let (text, style) = if seat.muted {
            ("you are muted here", RED)
        } else if self.cfg.locked && seat.op {
            ("the room is locked. /unlock to let people in", YELLOW)
        } else if seat.op {
            ("you have the room controls. /help lists them", DIM)
        } else {
            return;
        };
        put_str(s, 2, y, t, text, style);
    }
}

/// Whether `text` names `nick`, as a word rather than as a substring: `sam` must not light up
/// for `same`.
fn mentions(text: &str, nick: &str) -> bool {
    if nick.is_empty() {
        return false;
    }
    let hay = text.to_ascii_lowercase();
    let needle = nick.to_ascii_lowercase();
    let bounded = |c: Option<char>| c.map(|c| !c.is_ascii_alphanumeric()).unwrap_or(true);
    let mut from = 0;
    while let Some(k) = hay[from..].find(&needle) {
        let a = from + k;
        let b = a + needle.len();
        if bounded(hay[..a].chars().next_back()) && bounded(hay[b..].chars().next()) {
            return true;
        }
        from = a + 1;
    }
    false
}

/// Write `text` from `x` on row `y`, stopping at `limit`. Returns the column after the last cell
/// written. `Screen::write` would honour SGR inside the text and would stop at the screen edge
/// rather than at the edge of a region, and both of those are wrong here.
fn put_str(s: &mut Screen, x: usize, y: usize, limit: usize, text: &str, style: Style) -> usize {
    let mut cx = x;
    for c in text.chars() {
        if cx >= limit.min(s.w) {
            break;
        }
        s.put(cx, y, c, style);
        cx += 1;
    }
    cx
}

#[cfg(test)]
mod tests {
    use super::*;

    fn room() -> Room {
        let mut r = Room::new(Config {
            name: "#nightshift".into(),
            topic: "what are you building tonight".into(),
            op_token: "hunter2".into(),
            ..Default::default()
        });
        r.set_now(75_780); // 21:03
        r
    }

    fn seat(r: &mut Room, nick: &str) -> SeatId {
        r.join(nick, 80, 24).unwrap()
    }

    fn rows(s: &Screen) -> Vec<String> {
        (0..s.h).map(|y| s.row(y)).collect()
    }

    #[test]
    fn a_room_seats_a_joiner_and_names_them_in_the_roster() {
        let mut r = room();
        let a = seat(&mut r, "alice");
        r.submit(a, "did the resize handshake ever land");
        let screen = r.render(a);
        let text = rows(&screen).join("\n");
        assert!(text.contains("#nightshift"), "{text}");
        assert!(text.contains("alice"), "{text}");
        assert!(text.contains("did the resize handshake ever land"), "{text}");
        assert!(text.contains("1 here"), "{text}");
    }

    #[test]
    fn two_people_with_the_same_nick_are_told_apart() {
        let mut r = room();
        seat(&mut r, "alice");
        let b = seat(&mut r, "alice");
        assert_eq!(r.seat(b).unwrap().nick, "alice2");
        assert_eq!(r.nicks().len(), 2);
    }

    #[test]
    fn the_transcript_wraps_inside_its_own_region_and_never_reaches_the_input_row() {
        // The single property the whole client design rests on. Fuzzed over every size the host
        // will accept, with lines chosen to land exactly on and around the wrap boundary.
        let mut seed = 0x9e3779b9u32;
        let mut rng = move || {
            seed ^= seed << 13;
            seed ^= seed >> 17;
            seed ^= seed << 5;
            seed
        };
        for w in [MIN_COLS, 61, 76, 79, 80, 99, 100, 101, 140, MAX_COLS] {
            for h in [MIN_ROWS, 17, 24, 40, MAX_ROWS] {
                let mut r = room();
                let a = r.join("fuzz", w, h).unwrap();
                for _ in 0..40 {
                    let n = (rng() % 900) as usize;
                    let word = (rng() % 60) as usize + 1;
                    let mut line = String::new();
                    while line.len() < n {
                        for _ in 0..word {
                            line.push((b'a' + (rng() % 26) as u8) as char);
                        }
                        line.push(' ');
                    }
                    r.submit(a, &line);
                }
                let s = r.render(a);
                assert_eq!((s.w, s.h), (w, h));
                assert_eq!(
                    s.row(h - 1),
                    " ".repeat(w),
                    "{w}x{h}: the host wrote into the client's row"
                );
                for y in 0..h {
                    for x in 0..w {
                        assert!(!s.get(x, y).0.is_control(), "{w}x{h}: control char at {x},{y}");
                    }
                }
                if w >= SIDEBAR_AT {
                    let (top, n) = Room::region(h);
                    for y in top..top + n {
                        assert_eq!(s.get(w - SIDEBAR_W, y).0, '|', "{w}x{h}: divider row {y}");
                    }
                }
            }
        }
    }

    #[test]
    fn a_long_word_with_no_spaces_still_wraps() {
        let mut r = room();
        let a = r.join("a", 60, 16).unwrap();
        r.submit(a, &"z".repeat(300));
        let s = r.render(a);
        let zs: usize = (0..s.h)
            .map(|y| (0..s.w).filter(|x| s.get(*x, y).0 == 'z').count())
            .sum();
        assert!(zs > 100, "a wall of z should fill the region, saw {zs}");
        assert_eq!(s.row(s.h - 1), " ".repeat(60));
    }

    #[test]
    fn hostile_text_cannot_reach_the_screen_as_control_bytes() {
        // Screen::put does NOT filter, and Painter emits a cell verbatim, so this is the gate.
        let mut r = room();
        let a = seat(&mut r, "alice");
        r.submit(a, "ok\x1b[2J\x07 \u{202e}gnimoc \u{1f600} done");
        let s = r.render(a);
        for y in 0..s.h {
            for x in 0..s.w {
                let c = s.get(x, y).0;
                assert!(
                    (' '..='~').contains(&c),
                    "non-ascii {c:?} reached the screen at {x},{y}"
                );
            }
        }
        assert!(rows(&s).join("\n").contains("done"), "printable text must survive");
    }

    #[test]
    fn a_nickname_cannot_be_a_control_sequence_or_a_command() {
        // The bracket survives -- IRC nicks use them -- but the escape that made it dangerous
        // does not, and that is the whole job.
        assert_eq!(clean_nick("\x1b[31mred"), "[31mred");
        assert_eq!(clean_nick("/topic"), "topic");
        assert_eq!(clean_nick("a b"), "ab");
        assert_eq!(clean_nick(""), "anon");
        assert_eq!(clean_nick(&"x".repeat(40)).len(), 16);
    }

    #[test]
    fn the_clock_is_printed_once_per_minute_not_once_per_line() {
        let mut r = room();
        let a = seat(&mut r, "alice");
        r.submit(a, "one");
        r.submit(a, "two");
        r.set_now(75_780 + 120);
        r.submit(a, "three");
        let s = r.render(a);
        let stamps: Vec<String> = (0..s.h)
            .map(|y| s.row(y))
            .filter(|row| row.contains("21:03") || row.contains("21:05"))
            .collect();
        assert_eq!(stamps.len(), 2, "one stamp per minute, got {stamps:?}");
    }

    #[test]
    fn a_mention_of_your_own_nick_is_marked_only_on_your_screen() {
        let mut r = room();
        let a = seat(&mut r, "alice");
        let b = seat(&mut r, "bob");
        r.submit(a, "bob what do you think");
        r.submit(a, "bobsleigh is not a mention");
        let mine = rows(&r.render(b));
        let theirs = rows(&r.render(a));
        assert!(
            mine.iter().any(|row| row.starts_with('!')),
            "bob was never told he was named: {mine:?}"
        );
        assert!(
            !theirs.iter().any(|row| row.starts_with('!')),
            "alice must not see her own line marked: {theirs:?}"
        );
        assert_eq!(
            mine.iter().filter(|row| row.starts_with('!')).count(),
            1,
            "bobsleigh is not bob"
        );
    }

    #[test]
    fn a_private_reply_is_shown_to_one_seat_only() {
        let mut r = room();
        let a = seat(&mut r, "alice");
        let b = seat(&mut r, "bob");
        r.submit(a, "/who");
        assert!(rows(&r.render(a)).join("\n").contains("here:"));
        assert!(!rows(&r.render(b)).join("\n").contains("here:"));
    }

    // -- the owner's control surface ------------------------------------------------------------

    #[test]
    fn the_owner_can_change_every_setting_that_is_listed() {
        // A knob that is advertised and does not work is worse than one that is not advertised.
        let sample: &[(&str, &str)] = &[
            ("name", "#other"),
            ("topic", "quiet please"),
            ("greeting", "welcome"),
            ("capacity", "9"),
            ("history", "50"),
            ("replay", "5"),
            ("max-line", "120"),
            ("slow-ms", "1500"),
            ("idle-secs", "60"),
            ("timestamps", "off"),
            ("colours", "off"),
            ("announce", "off"),
            ("counts", "off"),
            ("locked", "on"),
            ("op-token", "swordfish"),
            ("tags", "rust, berlin"),
            ("category", "dev"),
            ("listed", "off"),
            ("listed-password", "off"),
            ("listed-people", "exact"),
        ];
        assert_eq!(sample.len(), SETTINGS.len(), "a setting was added without a test");
        let mut cfg = Config::default();
        for (k, v) in sample {
            assert!(SETTINGS.iter().any(|(s, _)| s == k), "{k} is not listed");
            cfg.set(k, v).unwrap_or_else(|e| panic!("{k}: {e}"));
        }
        assert_eq!(cfg.name, "#other");
        assert_eq!(cfg.capacity, 9);
        assert_eq!(cfg.slow_ms, 1500);
        assert!(cfg.locked && !cfg.timestamps && !cfg.colours && !cfg.announce && !cfg.counts);
        assert_eq!(cfg.op_token, "swordfish");
        assert_eq!(cfg.tags, vec!["rust".to_string(), "berlin".to_string()]);
        assert_eq!(cfg.category, "dev");
        assert!(!cfg.listed && !cfg.listed_password);
        assert_eq!(cfg.listed_people, People::Exact);
    }

    #[test]
    fn a_fresh_room_declares_no_tags_and_belongs_to_no_directory() {
        // Discovery is opt-in, and this is the default it is opting in from. A room that arrived
        // with tags already set would be one `--publish` away from being listed by accident.
        let cfg = Config::default();
        assert!(cfg.tags.is_empty());
        assert!(!cfg.listed_password);
        assert!(cfg.category.is_empty());
        assert_eq!(cfg.listed_people, People::Bucket, "a bucket, not a head count");
    }

    #[test]
    fn a_tag_list_is_replaced_by_the_next_one_and_cleared_by_a_dash() {
        let mut cfg = Config::default();
        // A space separates tags, so a tag with a space in it is two tags. Write it with a hyphen.
        cfg.set("tags", "Rust, late-night berlin").unwrap();
        assert_eq!(
            cfg.tags,
            vec!["rust".to_string(), "late-night".to_string(), "berlin".to_string()]
        );
        cfg.set("tags", "chess").unwrap();
        assert_eq!(cfg.tags, vec!["chess".to_string()], "a correction means the new list");
        cfg.set("tags", "-").unwrap();
        assert!(cfg.tags.is_empty());
    }

    #[test]
    fn the_owner_can_take_the_room_out_of_the_directory_from_inside_it() {
        // The one control that has to work while people are in the room and the owner has changed
        // their mind. It goes through the same `/set` path as everything else.
        let mut room = Room::new(Config { op_token: "t".into(), ..Default::default() });
        let seat = room.join("owner", 80, 24).unwrap();
        room.submit(seat, "/op t");
        assert!(room.config().listed);
        room.submit(seat, "/set listed off");
        assert!(!room.config().listed);
    }

    #[test]
    fn a_listing_setting_nobody_defined_is_refused_like_any_other() {
        let mut cfg = Config::default();
        assert!(cfg.set("listed-people", "sometimes").is_err());
        assert!(cfg.set("location", "berlin").is_err(), "there is no location setting");
        assert!(cfg.set("radius", "50").is_err(), "nor a radius");
    }

    #[test]
    fn a_config_file_and_a_live_set_command_share_one_grammar() {
        let (cfg, problems) = Config::parse(
            "# a room, and a name that starts with the comment character\nname = #dusk\n\
             capacity = 4\n\ngreeting = be kind\n\
             greeting = nothing is written down\ntimestamps = off\n",
        );
        assert!(problems.is_empty(), "{problems:?}");
        assert_eq!(cfg.name, "#dusk");
        assert_eq!(cfg.capacity, 4);
        assert_eq!(cfg.greeting.len(), 2);
        assert!(!cfg.timestamps);

        let mut live = Config::default();
        live.set("name", "#dusk").unwrap();
        live.set("capacity", "4").unwrap();
        live.set("greeting", "be kind").unwrap();
        live.set("greeting", "nothing is written down").unwrap();
        live.set("timestamps", "off").unwrap();
        assert_eq!(live, cfg, "the file and /set must reach the same room");
    }

    #[test]
    fn a_setting_nobody_defined_is_refused_rather_than_ignored() {
        let mut cfg = Config::default();
        assert!(cfg.set("colour-scheme", "solarized").is_err());
        assert!(cfg.set("capacity", "many").is_err());
        assert!(cfg.set("capacity", "99999").is_err(), "clamps are part of the contract");
        assert!(cfg.set("timestamps", "maybe").is_err());
        let (_, problems) = Config::parse("capacity\nnope = 1\n");
        assert_eq!(problems.len(), 2, "{problems:?}");
    }

    #[test]
    fn only_an_op_may_change_the_room() {
        let mut r = room();
        let a = seat(&mut r, "alice");
        r.submit(a, "/topic i am in charge");
        assert_eq!(r.config().topic, "what are you building tonight");
        r.submit(a, "/op wrong");
        r.submit(a, "/topic still not");
        assert_eq!(r.config().topic, "what are you building tonight");
        r.submit(a, "/op hunter2");
        assert!(r.seat(a).unwrap().op);
        r.submit(a, "/topic now then");
        assert_eq!(r.config().topic, "now then");
    }

    #[test]
    fn short_message_limits_still_allow_generated_operator_tokens() {
        let token = crate::generate_password();
        let mut room = Room::new(Config {
            op_token: token.clone(),
            max_line: 12,
            ..Default::default()
        });
        let seat = room.join("owner", 80, 24).unwrap();
        assert_eq!(
            room.submit(seat, &format!("/op {token}")),
            Outcome::Accepted
        );
        assert!(room.is_op(seat));
        assert_eq!(room.submit(seat, &"x".repeat(13)), Outcome::TooLong);
    }

    #[test]
    fn the_op_token_is_never_rendered_anywhere() {
        let mut r = room();
        let a = seat(&mut r, "alice");
        r.submit(a, "/op hunter2");
        r.submit(a, "/set");
        r.submit(a, "/set op-token");
        let text = rows(&r.render(a)).join("\n");
        assert!(!text.contains("hunter2"), "the token leaked into a frame:\n{text}");
        assert!(text.contains("op-token = set"), "but its state must be visible:\n{text}");
    }

    #[test]
    fn a_kicked_speaker_is_evicted_and_everyone_is_told() {
        let mut r = room();
        let a = seat(&mut r, "alice");
        let b = seat(&mut r, "bob");
        r.submit(a, "/op hunter2");
        r.submit(a, "/kick bob");
        assert_eq!(r.take_kicked(), vec![b]);
        assert!(r.take_kicked().is_empty(), "an eviction must be reported once");
        assert!(rows(&r.render(a)).join("\n").contains("alice removed bob"));
    }

    #[test]
    fn a_muted_speaker_is_told_so_and_the_room_is_not() {
        let mut r = room();
        let a = seat(&mut r, "alice");
        let b = seat(&mut r, "bob");
        r.submit(a, "/op hunter2");
        r.submit(a, "/mute bob");
        assert_eq!(r.submit(b, "can anyone hear me"), Outcome::Muted);
        assert_eq!(r.submit(b, "/me waves"), Outcome::Muted);
        assert!(!rows(&r.render(a)).join("\n").contains("can anyone hear me"));
        assert!(rows(&r.render(b)).join("\n").contains("you are muted here"));
        r.submit(a, "/unmute bob");
        assert_eq!(r.submit(b, "thanks"), Outcome::Accepted);
    }

    #[test]
    fn a_line_longer_than_the_limit_is_refused_whole() {
        let mut r = room();
        let a = seat(&mut r, "alice");
        assert_eq!(r.submit(a, &"x".repeat(401)), Outcome::TooLong);
        assert!(!rows(&r.render(a)).join("\n").contains("xxxx"), "nothing may be kept");
        assert_eq!(r.submit(a, &"x".repeat(400)), Outcome::Accepted);
    }

    #[test]
    fn a_locked_room_refuses_new_arrivals_and_keeps_the_ones_it_has() {
        let mut r = room();
        let a = seat(&mut r, "alice");
        r.submit(a, "/op hunter2");
        r.submit(a, "/lock");
        assert_eq!(r.join("bob", 80, 24), Err(Refusal::Locked));
        assert_eq!(r.submit(a, "still here"), Outcome::Accepted);
        r.submit(a, "/unlock");
        assert!(r.join("bob", 80, 24).is_ok());
    }

    #[test]
    fn a_full_room_refuses_the_next_arrival() {
        let mut r = Room::new(Config { capacity: 2, ..Default::default() });
        seat(&mut r, "a");
        seat(&mut r, "b");
        assert_eq!(r.join("c", 80, 24), Err(Refusal::Full));
        assert_eq!(r.occupancy(), Occupancy::Full);
    }

    #[test]
    fn history_older_than_the_limit_is_forgotten() {
        let mut r = Room::new(Config { history: 10, ..Default::default() });
        let a = seat(&mut r, "alice");
        for i in 0..50 {
            r.submit(a, &format!("line{i}"));
        }
        let text = rows(&r.render(a)).join("\n");
        assert!(text.contains("line49"), "{text}");
        assert!(!text.contains("line10"), "old lines must actually be dropped:\n{text}");
    }

    #[test]
    fn a_joiner_is_shown_the_replay_and_no_more() {
        let mut r = Room::new(Config { replay: 3, ..Default::default() });
        let a = seat(&mut r, "alice");
        for i in 0..20 {
            r.submit(a, &format!("old{i}"));
        }
        let b = seat(&mut r, "bob");
        let text = rows(&r.render(b)).join("\n");
        assert!(text.contains("old19") && text.contains("old17"), "{text}");
        assert!(!text.contains("old16"), "bob inherited more than replay allows:\n{text}");
        assert!(
            rows(&r.render(a)).join("\n").contains("old5"),
            "and alice must keep what she was already reading"
        );
    }

    #[test]
    fn the_wide_layout_moves_the_roster_into_a_column_without_moving_anything_else() {
        let mut r = room();
        let a = r.join("alice", SIDEBAR_AT, 24).unwrap();
        r.join("bob", 80, 24).unwrap();
        r.submit(a, "a line of speech");
        let s = r.render(a);
        let text = rows(&s).join("\n");
        assert!(text.contains("here (2)"), "{text}");
        let (top, n) = Room::region(24);
        for y in top..top + n {
            assert_eq!(s.get(SIDEBAR_AT - SIDEBAR_W, y).0, '|');
        }
        // The speech must stay left of the divider whatever else happens.
        for y in top..top + n {
            for x in SIDEBAR_AT - SIDEBAR_W + 1..SIDEBAR_AT {
                let c = s.get(x, y).0;
                assert!(
                    c == ' ' || r.nicks().iter().any(|nk| nk.contains(c)) || c == '(' || c == ')'
                        || c.is_ascii_digit() || c == 'h' || c == 'e' || c == 'r' || c == '@',
                    "transcript text {c:?} leaked into the roster column at {x},{y}"
                );
            }
        }
    }

    #[test]
    fn occupancy_is_a_bucket_when_exact_counts_are_off() {
        let mut r = Room::new(Config { counts: false, capacity: 5, ..Default::default() });
        let a = seat(&mut r, "alice");
        assert!(rows(&r.render(a)).join("\n").contains("a few here"));
        for n in 0..4 {
            r.join(&format!("x{n}"), 80, 24).unwrap();
        }
        let text = rows(&r.render(a)).join("\n");
        assert!(text.contains("full"), "{text}");
        assert!(!text.contains("5 here"), "an exact count leaked:\n{text}");
    }

    #[test]
    fn leaving_frees_the_seat_and_takes_the_private_replies_with_it() {
        let mut r = room();
        let a = seat(&mut r, "alice");
        let b = seat(&mut r, "bob");
        r.submit(b, "/who");
        r.leave(b);
        assert_eq!(r.count(), 1);
        assert!(rows(&r.render(a)).join("\n").contains("bob left"));
        assert!(!r.lines.iter().any(|l| l.private_to == Some(b)));
    }

    #[test]
    fn a_renamed_speaker_keeps_one_seat_and_the_room_is_told() {
        let mut r = room();
        let a = seat(&mut r, "alice");
        r.submit(a, "/nick ally");
        assert_eq!(r.seat(a).unwrap().nick, "ally");
        assert_eq!(r.count(), 1);
        assert!(rows(&r.render(a)).join("\n").contains("alice is now ally"));
    }

    #[test]
    fn an_unknown_command_is_answered_rather_than_spoken() {
        let mut r = room();
        let a = seat(&mut r, "alice");
        let b = seat(&mut r, "bob");
        r.submit(a, "/summon");
        assert!(rows(&r.render(a)).join("\n").contains("no such command"));
        assert!(!rows(&r.render(b)).join("\n").contains("summon"), "and not into the room");
    }

    #[test]
    fn a_quiet_room_renders_the_same_frame_twice() {
        // The whole idle-costs-nothing property downstream depends on render being a function of
        // state alone. A clock in the status line, say, would break it and cost every member a
        // packet a second forever.
        let mut r = room();
        let a = seat(&mut r, "alice");
        r.submit(a, "hello");
        let first = r.render(a);
        r.set_now(r.now + 90);
        assert_eq!(r.render(a), first);
        assert_eq!(r.epoch(), r.epoch());
    }
}
