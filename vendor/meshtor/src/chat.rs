//! The chatroom as a mesh service: whole lines in, rendered frames out.
//!
//!   [IPv6 header][CHAT][op: u8][bytes...]
//!
//! The host owns the room in one thread and hands sessions frames, exactly as `dungeon` does.
//! What is different, and what makes this the simpler of the two, is that the client sends WHOLE
//! LINES rather than keystrokes.
//!
//! At 350-600 ms a chat where every keystroke round-trips is unusable, and the dungeon pays for
//! that with speculative guesses and a reconciliation pass. A chatroom does not have to: the
//! screen is partitioned by owner. The host draws rows 0..h-2 and blanks row h-1; the client
//! draws row h-1 and nothing else. They never write the same cell, so typing echoes instantly
//! with nothing to reconcile, and a keystroke costs zero bytes on the wire.
//!
//! Three things could break that partition, and all three are closed here rather than hoped
//! about:
//!
//! * A host full repaint clears the whole screen. It never reaches the terminal: `Display` owns
//!   its writer privately and the only write in this file is the diff of `shown()`, which is the
//!   host's frame composed with the client's own row.
//! * A transcript line long enough to reach the input row. `room::Room::render` wraps inside its
//!   own region and blanks row h-1, under a fuzz test.
//! * A resize. A frame built for the old size, arriving after the client rebuilt its mirror,
//!   would paint garbage. Every frame therefore carries the size it was drawn for, and the
//!   client drops the ones that no longer apply.
//!
//! What is left is not echo but acknowledgement: at half a second, a line that vanishes from the
//! input row with no feedback reads as broken. Each line carries a sequence number, the host
//! answers it, and until then the client shows the line as pending -- inside row h-1, so the
//! partition still holds.

use std::collections::HashMap;
use std::io::{self, Read, Write};
use std::sync::atomic::{AtomicU32, Ordering};
use std::sync::mpsc::{Receiver, RecvTimeoutError};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use crate::node::MeshNode;
use crate::packet::{build_ipv6, parse_ipv6, CHAT, IPV6_HEADER_LEN};
use crate::room::{self, Config, Outcome, Refusal, Room, SeatId};
use crate::term::{self, Painter, Screen, Style, CYAN, DIM, PLAIN, RED, REVERSE};
use crate::Addr;

/// Bumped only for a change no old client could survive. There is exactly one version so far.
pub const PROTO: u8 = 1;

/// C->H  proto:u8 cols:u16 rows:u16 nicklen:u8 nick[..]
pub const OP_HELLO: u8 = 0;
/// C->H  seq:u32 text[..]
pub const OP_LINE: u8 = 1;
/// C->H  cols:u16 rows:u16
pub const OP_SIZE: u8 = 2;
/// C->H  (empty) -- the ^L the player pressed
pub const OP_REDRAW: u8 = 3;
/// both  code:u8 text[..]
pub const OP_BYE: u8 = 4;
/// H->C  cols:u16 rows:u16 painter bytes
pub const OP_FRAME: u8 = 5;
/// H->C  seq:u32 verdict:u8
pub const OP_ACK: u8 = 6;
/// H->C  nicklen:u8 nick[..] flags:u8
pub const OP_SEATED: u8 = 7;

pub const ACK_OK: u8 = 0;
pub const ACK_TOO_LONG: u8 = 1;
pub const ACK_TOO_FAST: u8 = 2;
pub const ACK_MUTED: u8 = 3;

pub const BYE_NORMAL: u8 = 0;
pub const BYE_FULL: u8 = 1;
pub const BYE_CLOSED: u8 = 2;
pub const BYE_KICKED: u8 = 3;
pub const BYE_IDLE: u8 = 4;
pub const BYE_TOO_SMALL: u8 = 5;
pub const BYE_PROTO: u8 = 6;

/// Under the 1280-byte link MTU with room for both headers, so a frame never needs fragmenting.
const CHUNK: usize = 1024;
const HDR: usize = 2;
/// cols and rows, carried on every frame chunk.
const SIZE_HDR: usize = 4;

/// How often the host looks at the clock and at its sessions. Nothing is rendered unless the room
/// changed, so this costs a lock and a comparison per member.
pub const TICK: Duration = Duration::from_millis(400);

/// How often a client wakes with nothing to do: to notice a resize, and to age a line the host
/// has not answered.
const IDLE: Duration = Duration::from_millis(250);

/// How long a line may sit unacknowledged before the client says so. Two round trips at the worst
/// latency this transport produces.
const ACK_WARN: Duration = Duration::from_secs(3);

pub fn encode(op: u8, data: &[u8]) -> Vec<u8> {
    let mut v = Vec::with_capacity(HDR + data.len());
    v.push(CHAT);
    v.push(op);
    v.extend_from_slice(data);
    v
}

pub fn decode(body: &[u8]) -> Option<(u8, &[u8])> {
    if body.len() < HDR || body[0] != CHAT {
        return None;
    }
    Some((body[1], &body[HDR..]))
}

fn be16(b: &[u8]) -> usize {
    u16::from_be_bytes([b[0], b[1]]) as usize
}

/// Why a session ended, in words a person can act on.
pub fn reason(code: u8, text: &str) -> String {
    if !text.is_empty() {
        return text.to_string();
    }
    match code {
        BYE_FULL => "the room is full".into(),
        BYE_CLOSED => "the room is not letting anyone in".into(),
        BYE_KICKED => "you were removed from the room".into(),
        BYE_IDLE => "your seat was freed after a long silence".into(),
        BYE_TOO_SMALL => {
            format!("this room needs {}x{}", room::MIN_COLS, room::MIN_ROWS)
        }
        BYE_PROTO => "this build speaks a different version of the protocol".into(),
        _ => String::new(),
    }
}

// ---- host --------------------------------------------------------------------------------

struct Session {
    seat: SeatId,
    painter: Painter,
    last: Instant,
    last_line: Instant,
    /// The room epoch this session has already been drawn at, so an unchanged room is skipped
    /// without rendering it to discover that nothing moved.
    drawn: u64,
}

pub struct Host {
    node: Arc<MeshNode>,
    room: Mutex<Room>,
    sessions: Mutex<HashMap<Addr, Session>>,
}

impl Host {
    pub fn new(node: Arc<MeshNode>, cfg: Config) -> Arc<Host> {
        Arc::new(Host {
            node,
            room: Mutex::new(Room::new(cfg)),
            sessions: Mutex::new(HashMap::new()),
        })
    }

    pub fn here(&self) -> usize {
        self.sessions.lock().unwrap().len()
    }

    pub fn room(&self) -> std::sync::MutexGuard<'_, Room> {
        self.room.lock().unwrap()
    }

    fn send(&self, peer: Addr, op: u8, data: &[u8]) {
        let pkt = build_ipv6(self.node.addr(), peer, &encode(op, data));
        let _ = self.node.send_to(peer, pkt);
    }

    /// A frame, in packets small enough to cross the link, each one saying what size it was drawn
    /// for. That tag is what makes a resize safe: a chunk built for a size the client has already
    /// left is dropped rather than painted at the wrong coordinates.
    fn send_frame(&self, peer: Addr, w: usize, h: usize, bytes: &[u8]) {
        for part in bytes.chunks(CHUNK).take(64) {
            let mut body = Vec::with_capacity(SIZE_HDR + part.len());
            body.extend_from_slice(&(w as u16).to_be_bytes());
            body.extend_from_slice(&(h as u16).to_be_bytes());
            body.extend_from_slice(part);
            self.send(peer, OP_FRAME, &body);
        }
    }

    /// Serve the room until the inbox closes. Consumes the local-delivery channel, the same way
    /// a TUN or a port forward would.
    pub fn run(self: &Arc<Self>, inbox: Receiver<Vec<u8>>) {
        let me = Arc::clone(self);
        std::thread::spawn(move || {
            while let Ok(pkt) = inbox.recv() {
                let Ok(hdr) = parse_ipv6(&pkt) else { continue };
                // Payload byte 0 is the high byte of a carried TCP source port, and CHAT collides
                // with every port in 1280..=1535. This is what separates a payload meshtor minted
                // from one it is carrying, and dropping it once destroyed HTTPS over the TUN.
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
            me.room.lock().unwrap().set_now(unix_now());
            me.flush(false);
            me.reap();
        });
    }

    fn handle(self: &Arc<Self>, peer: Addr, op: u8, data: &[u8]) {
        match op {
            OP_HELLO => self.hello(peer, data),
            OP_LINE if data.len() >= 4 => {
                let seq = u32::from_be_bytes([data[0], data[1], data[2], data[3]]);
                self.line(peer, seq, &String::from_utf8_lossy(&data[4..]));
            }
            OP_SIZE if data.len() >= 4 => {
                let (w, h) = (be16(&data[0..2]), be16(&data[2..4]));
                self.resize(peer, w, h);
            }
            OP_REDRAW => {
                if let Some(s) = self.sessions.lock().unwrap().get_mut(&peer) {
                    s.painter.reset();
                    s.drawn = 0;
                }
                self.flush(true);
            }
            OP_BYE => self.drop_peer(peer, BYE_NORMAL, ""),
            _ => {}
        }
    }

    fn hello(self: &Arc<Self>, peer: Addr, data: &[u8]) {
        if data.len() < 6 || data[0] != PROTO {
            self.send(peer, OP_BYE, &[BYE_PROTO]);
            return;
        }
        // One seat per authenticated peer. A second hello is a stale retry, not a second person.
        if self.sessions.lock().unwrap().contains_key(&peer) {
            return;
        }
        let (w, h) = (be16(&data[1..3]), be16(&data[3..5]));
        if w < room::MIN_COLS || h < room::MIN_ROWS {
            // Better to say the terminal is too small than to send a frame that is cropped and
            // let someone conclude the room is broken.
            let msg = format!(
                "this room needs {}x{}; your terminal is {w}x{h}",
                room::MIN_COLS,
                room::MIN_ROWS
            );
            let mut body = vec![BYE_TOO_SMALL];
            body.extend_from_slice(msg.as_bytes());
            self.send(peer, OP_BYE, &body);
            return;
        }
        let n = data[5] as usize;
        let nick = String::from_utf8_lossy(&data[6..(6 + n).min(data.len())]).to_string();

        let mut room = self.room.lock().unwrap();
        room.set_now(unix_now());
        let seat = match room.join(&nick, w, h) {
            Ok(id) => id,
            Err(why) => {
                drop(room);
                let code = match why {
                    Refusal::Full => BYE_FULL,
                    Refusal::Locked => BYE_CLOSED,
                };
                self.send(peer, OP_BYE, &[code]);
                return;
            }
        };
        let seated = room.seat(seat).cloned();
        drop(room);

        if let Some(s) = seated {
            let mut body = vec![s.nick.len() as u8];
            body.extend_from_slice(s.nick.as_bytes());
            body.push(u8::from(s.op));
            self.send(peer, OP_SEATED, &body);
        }
        let now = Instant::now();
        self.sessions.lock().unwrap().insert(
            peer,
            Session {
                seat,
                painter: Painter::new(),
                last: now,
                // A seat starts able to speak at once rather than a slow-ms behind.
                last_line: now - Duration::from_secs(3600),
                drawn: 0,
            },
        );
        self.flush(true);
    }

    fn line(self: &Arc<Self>, peer: Addr, seq: u32, text: &str) {
        let (seat, too_fast) = {
            let mut sessions = self.sessions.lock().unwrap();
            let Some(s) = sessions.get_mut(&peer) else { return };
            s.last = Instant::now();
            let slow = Duration::from_millis(self.room.lock().unwrap().config().slow_ms);
            let too_fast = s.last_line.elapsed() < slow;
            if !too_fast {
                s.last_line = Instant::now();
            }
            (s.seat, too_fast)
        };
        if too_fast {
            self.ack(peer, seq, ACK_TOO_FAST);
            return;
        }

        let outcome = {
            let mut room = self.room.lock().unwrap();
            room.set_now(unix_now());
            room.submit(seat, text)
        };
        let verdict = match outcome {
            Outcome::Accepted => ACK_OK,
            Outcome::TooLong => ACK_TOO_LONG,
            Outcome::Muted => ACK_MUTED,
            Outcome::Quit => {
                self.ack(peer, seq, ACK_OK);
                self.drop_peer(peer, BYE_NORMAL, "");
                return;
            }
        };
        self.ack(peer, seq, verdict);
        // A nickname may have changed, so tell the seat what it is now.
        if let Some(s) = self.room.lock().unwrap().seat(seat).cloned() {
            let mut body = vec![s.nick.len() as u8];
            body.extend_from_slice(s.nick.as_bytes());
            body.push(u8::from(s.op));
            self.send(peer, OP_SEATED, &body);
        }
        self.evict();
        self.flush(false);
    }

    fn ack(&self, peer: Addr, seq: u32, verdict: u8) {
        let mut body = seq.to_be_bytes().to_vec();
        body.push(verdict);
        self.send(peer, OP_ACK, &body);
    }

    fn resize(self: &Arc<Self>, peer: Addr, w: usize, h: usize) {
        let seat = {
            let mut sessions = self.sessions.lock().unwrap();
            let Some(s) = sessions.get_mut(&peer) else { return };
            s.last = Instant::now();
            // Forgetting what the far end shows makes the next frame whole, which is what ends
            // the client's blind window.
            s.painter.reset();
            s.drawn = 0;
            s.seat
        };
        self.room.lock().unwrap().resize(seat, w, h);
        self.flush(true);
    }

    /// Send every session whatever it has not seen.
    fn flush(self: &Arc<Self>, force: bool) {
        let mut sessions = self.sessions.lock().unwrap();
        let room = self.room.lock().unwrap();
        let epoch = room.epoch();
        let mut out: Vec<(Addr, usize, usize, Vec<u8>)> = Vec::new();
        for (peer, s) in sessions.iter_mut() {
            if s.drawn == epoch && !force {
                continue;
            }
            s.drawn = epoch;
            let screen = room.render(s.seat);
            let bytes = s.painter.frame(&screen, false);
            if !bytes.is_empty() {
                out.push((*peer, screen.w, screen.h, bytes));
            }
        }
        drop(room);
        drop(sessions);
        for (peer, w, h, bytes) in out {
            self.send_frame(peer, w, h, &bytes);
        }
    }

    /// Carry out whatever an op decided.
    fn evict(self: &Arc<Self>) {
        let kicked = self.room.lock().unwrap().take_kicked();
        for seat in kicked {
            let peer = self
                .sessions
                .lock()
                .unwrap()
                .iter()
                .find(|(_, s)| s.seat == seat)
                .map(|(a, _)| *a);
            if let Some(peer) = peer {
                self.drop_peer(peer, BYE_KICKED, "");
            }
        }
    }

    fn drop_peer(self: &Arc<Self>, peer: Addr, code: u8, text: &str) {
        let gone = self.sessions.lock().unwrap().remove(&peer);
        if let Some(s) = gone {
            self.room.lock().unwrap().leave(s.seat);
            let mut body = vec![code];
            body.extend_from_slice(text.as_bytes());
            self.send(peer, OP_BYE, &body);
            self.flush(false);
        }
    }

    /// A member whose circuit died stops sending and never says goodbye, so the seat would be
    /// held forever and a small room would fill with ghosts.
    fn reap(self: &Arc<Self>) {
        let idle = Duration::from_secs(self.room.lock().unwrap().config().idle_secs);
        let stale: Vec<Addr> = self
            .sessions
            .lock()
            .unwrap()
            .iter()
            .filter(|(_, s)| s.last.elapsed() > idle)
            .map(|(a, _)| *a)
            .collect();
        for peer in stale {
            self.drop_peer(peer, BYE_IDLE, "");
        }
    }
}

fn unix_now() -> u64 {
    std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0)
}

// ---- client ------------------------------------------------------------------------------

/// What a keystroke asked for that the client cannot do by itself.
#[derive(Clone, PartialEq, Eq)]
pub enum Act {
    Send(String),
    Redraw,
    Quit,
}

impl std::fmt::Debug for Act {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(match self {
            Act::Send(_) => "Send([redacted])",
            Act::Redraw => "Redraw",
            Act::Quit => "Quit",
        })
    }
}

// Match the room's case-insensitive command grammar, including extra spaces.
fn contains_operator_secret(line: &str) -> bool {
    let mut words = line.split_ascii_whitespace();
    match words.next() {
        Some(cmd) if cmd.eq_ignore_ascii_case("/op") => true,
        Some(cmd) if cmd.eq_ignore_ascii_case("/set") => words
            .next()
            .is_some_and(|key| key.eq_ignore_ascii_case("op-token")),
        _ => false,
    }
}

struct Pending {
    seq: u32,
    text: String,
    since: Instant,
    warned: bool,
}

/// The terminal, and everything needed to draw on it without lying to the host.
///
/// Two screens are in play. `mirror` is the host's frame, rebuilt byte for byte, and is identical
/// to the `Painter::last` the host is diffing against: nothing but host bytes ever touches it.
/// What the terminal shows is that frame with the client's own input row laid over it, painted by
/// a local `Painter`.
///
/// `out` is private and the only write to it is the diff of `shown()`. That is not a style
/// preference: blitting a host frame straight to the terminal would put the host's full repaint
/// on the glass, erasing the line being typed, and would be the one optimisation that silently
/// destroys the design.
pub struct Display<W> {
    out: W,
    mirror: term::Mirror,
    painter: Painter,
    cols: usize,
    rows: usize,
    input: Vec<char>,
    caret: usize,
    pending: Option<Pending>,
    /// Set when the host refused a line, cleared by the next keystroke.
    refused: Option<&'static str>,
    /// True between asking for a new size and being sent a frame drawn at it. The transcript is
    /// not shown while it holds, because what is in the mirror was drawn for a screen that no
    /// longer exists -- but the input row keeps working throughout, so typing never stops.
    blind: bool,
    keys: Vec<u8>,
    history: Vec<String>,
    recall: Option<usize>,
    nick: Option<String>,
}

impl<W: Write> Display<W> {
    pub fn new(out: W, cols: usize, rows: usize) -> Display<W> {
        let cols = cols.clamp(room::MIN_COLS, room::MAX_COLS);
        let rows = rows.clamp(room::MIN_ROWS, room::MAX_ROWS);
        Display {
            out,
            mirror: term::Mirror::new(cols, rows),
            painter: Painter::local(),
            cols,
            rows,
            input: Vec::new(),
            caret: 0,
            pending: None,
            refused: None,
            blind: false,
            keys: Vec::new(),
            history: Vec::new(),
            recall: None,
            nick: None,
        }
    }

    /// The host's frame, exactly as the host believes the client is showing it.
    pub fn model(&self) -> &Screen {
        self.mirror.screen()
    }

    pub fn size(&self) -> (usize, usize) {
        (self.cols, self.rows)
    }

    pub fn nick(&self) -> Option<&str> {
        self.nick.as_deref()
    }

    pub fn pending(&self) -> Option<&str> {
        self.pending.as_ref().map(|p| p.text.as_str())
    }

    /// What the terminal is showing: the host's frame with the client's own row over it.
    pub fn shown(&self) -> Screen {
        let mut s = if self.blind {
            Screen::new(self.cols, self.rows)
        } else {
            self.mirror.screen().clone()
        };
        let y = self.rows - 1;
        for x in 0..self.cols {
            s.put(x, y, ' ', PLAIN);
        }
        put(&mut s, 0, y, self.cols, "> ", CYAN);

        // The pending marker gets the last column when there is also something being typed, so
        // the two never contend for a cell.
        let marked = self.pending.is_some() && !self.input.is_empty();
        let end = if marked { self.cols - 1 } else { self.cols };

        if self.input.is_empty() {
            if let Some(p) = &self.pending {
                let style = if p.warned { RED } else { DIM };
                let label = if p.text.is_empty() {
                    "[private command]"
                } else {
                    &p.text
                };
                let x = put(&mut s, 2, y, end, label, style);
                if p.warned {
                    put(&mut s, x, y, end, " (not delivered)", RED);
                }
                return s;
            }
            if let Some(why) = self.refused {
                put(&mut s, 2, y, end, why, RED);
                return s;
            }
            s.put(2, y, ' ', REVERSE);
            return s;
        }

        if self.input.iter().find(|c| !c.is_ascii_whitespace()) == Some(&'/')
            && contains_operator_secret(&zeroize::Zeroizing::new(
                self.input.iter().collect::<String>(),
            ))
        {
            put(&mut s, 2, y, end, "[private command]", DIM);
            return s;
        }
        // Scroll horizontally so the caret is always on screen, however long the line grows.
        let field = end - 2;
        let start = (self.caret + 1).saturating_sub(field);
        let mut x = 2;
        for (i, c) in self.input.iter().enumerate().skip(start) {
            if x >= end {
                break;
            }
            let style = if i == self.caret { REVERSE } else { PLAIN };
            s.put(x, y, *c, style);
            x += 1;
        }
        if self.caret == self.input.len() && x < end {
            s.put(x, y, ' ', REVERSE);
        }
        if marked {
            let p = self.pending.as_ref().unwrap();
            let (c, style) = if p.warned { ('!', RED) } else { ('~', DIM) };
            s.put(self.cols - 1, y, c, style);
        }
        s
    }

    /// Take the host's word for what is above the input row.
    pub fn host_frame(&mut self, w: usize, h: usize, bytes: &[u8]) -> io::Result<()> {
        if (w, h) != (self.cols, self.rows) {
            // Drawn for a screen this terminal no longer has. Feeding it would move the mirror's
            // cursor to coordinates that mean something else and corrupt every later diff.
            return Ok(());
        }
        let repainted = self.mirror.feed(bytes);
        if repainted {
            self.blind = false;
        }
        // A repaint is the host resynchronising; putting the local terminal beyond doubt at the
        // same moment costs one write to a file descriptor.
        self.paint(repainted)
    }

    pub fn seated(&mut self, nick: String) {
        self.nick = Some(nick);
    }

    /// The terminal changed size. The mirror is rebuilt and the transcript hidden until a frame
    /// drawn at the new size arrives.
    pub fn resize(&mut self, cols: usize, rows: usize) -> io::Result<()> {
        let cols = cols.clamp(room::MIN_COLS, room::MAX_COLS);
        let rows = rows.clamp(room::MIN_ROWS, room::MAX_ROWS);
        if (cols, rows) == (self.cols, self.rows) {
            return Ok(());
        }
        self.cols = cols;
        self.rows = rows;
        self.mirror = term::Mirror::new(cols, rows);
        self.blind = true;
        self.painter = Painter::local();
        self.paint(true)
    }

    /// A line has gone to the host and is waiting to be acknowledged.
    pub fn sent(&mut self, seq: u32, mut text: String) {
        if contains_operator_secret(&text) {
            use zeroize::Zeroize;
            text.zeroize();
        }
        self.pending = Some(Pending {
            seq,
            text,
            since: Instant::now(),
            warned: false,
        });
    }

    pub fn ack(&mut self, seq: u32, verdict: u8) -> io::Result<()> {
        match &self.pending {
            Some(p) if p.seq == seq => {}
            _ => return Ok(()),
        }
        let p = self.pending.take().unwrap();
        if verdict != ACK_OK {
            self.refused = Some(match verdict {
                ACK_TOO_LONG => "that line is too long for this room",
                ACK_TOO_FAST => "slow down a moment",
                _ => "you are muted here",
            });
            // Give the words back rather than swallowing them, unless something else is already
            // being typed.
            if self.input.is_empty() {
                self.input = p.text.chars().collect();
                self.caret = self.input.len();
            }
        }
        self.paint(false)
    }

    /// Wake with nothing to do: age a line the host has not answered.
    pub fn tick(&mut self) -> io::Result<()> {
        let warn = match &mut self.pending {
            Some(p) if !p.warned && p.since.elapsed() >= ACK_WARN => {
                p.warned = true;
                true
            }
            _ => false,
        };
        if warn {
            return self.paint(false);
        }
        Ok(())
    }

    /// Keystrokes as the person typed them. Returns whatever needs to reach the host.
    pub fn feed_keys(&mut self, bytes: &[u8]) -> Vec<Act> {
        self.keys.extend_from_slice(bytes);
        let mut acts = Vec::new();
        for k in term::parse(&mut self.keys) {
            self.refused = None;
            match k {
                term::Key::Char(c) => {
                    self.input.insert(self.caret, c);
                    self.caret += 1;
                    self.recall = None;
                }
                term::Key::Backspace => {
                    if self.caret > 0 {
                        self.caret -= 1;
                        self.input.remove(self.caret);
                    }
                }
                term::Key::Left => self.caret = self.caret.saturating_sub(1),
                term::Key::Right => self.caret = (self.caret + 1).min(self.input.len()),
                term::Key::Up | term::Key::Down => self.step_history(k == term::Key::Up),
                term::Key::Enter => {
                    if !self.input.is_empty() {
                        let text: String = self.input.drain(..).collect();
                        self.caret = 0;
                        self.recall = None;
                        if !contains_operator_secret(&text)
                            && self.history.last().map(String::as_str) != Some(text.as_str())
                        {
                            self.history.push(text.clone());
                        }
                        acts.push(Act::Send(text));
                    }
                }
                // ^L and ^R both mean "what I am looking at is wrong", and in a room the host is
                // the only thing that can settle it, so they are the same request.
                term::Key::Redraw | term::Key::Refresh => acts.push(Act::Redraw),
                term::Key::Quit => acts.push(Act::Quit),
                term::Key::Tab => {}
            }
        }
        acts
    }

    fn step_history(&mut self, back: bool) {
        if self.history.is_empty() {
            return;
        }
        let next = match (self.recall, back) {
            (None, true) => Some(self.history.len() - 1),
            (None, false) => None,
            (Some(0), true) => Some(0),
            (Some(i), true) => Some(i - 1),
            (Some(i), false) if i + 1 < self.history.len() => Some(i + 1),
            (Some(_), false) => None,
        };
        self.recall = next;
        self.input = next.map(|i| self.history[i].chars().collect()).unwrap_or_default();
        self.caret = self.input.len();
    }

    /// ^L: the person is saying the terminal is wrong, so rewrite every cell of it.
    pub fn force_repaint(&mut self) -> io::Result<()> {
        self.paint(true)
    }

    pub fn paint(&mut self, force: bool) -> io::Result<()> {
        let s = self.shown();
        let bytes = self.painter.frame(&s, force);
        if bytes.is_empty() {
            return Ok(());
        }
        self.out.write_all(&bytes)?;
        self.out.flush()
    }

    #[cfg(test)]
    fn age_pending(&mut self) {
        if let Some(p) = &mut self.pending {
            p.since = Instant::now() - ACK_WARN;
        }
    }
}

fn put(s: &mut Screen, x: usize, y: usize, limit: usize, text: &str, style: Style) -> usize {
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

/// Everything the client holds. The room is entirely the host's; what is kept here is the last
/// frame it sent and the line currently being typed.
pub struct Client {
    node: Arc<MeshNode>,
    host: Addr,
    seq: AtomicU32,
}

impl Client {
    pub fn new(node: Arc<MeshNode>, host: Addr) -> Client {
        Client { node, host, seq: AtomicU32::new(1) }
    }

    fn send(&self, op: u8, data: &[u8]) -> io::Result<()> {
        let pkt = build_ipv6(self.node.addr(), self.host, &encode(op, data));
        self.node.send_to(self.host, pkt)
    }

    pub fn hello(&self, nick: &str, cols: usize, rows: usize) -> io::Result<()> {
        let nick: String = nick.chars().take(16).collect();
        let mut body = vec![PROTO];
        body.extend_from_slice(&(cols as u16).to_be_bytes());
        body.extend_from_slice(&(rows as u16).to_be_bytes());
        body.push(nick.len() as u8);
        body.extend_from_slice(nick.as_bytes());
        self.send(OP_HELLO, &body)
    }

    /// Ship one line and return the sequence number the host will answer with.
    pub fn line(&self, text: &str) -> io::Result<u32> {
        let seq = self.seq.fetch_add(1, Ordering::Relaxed);
        let mut body = seq.to_be_bytes().to_vec();
        body.extend_from_slice(text.as_bytes());
        self.send(OP_LINE, &body)?;
        Ok(seq)
    }

    pub fn resized(&self, cols: usize, rows: usize) -> io::Result<()> {
        let mut body = (cols as u16).to_be_bytes().to_vec();
        body.extend_from_slice(&(rows as u16).to_be_bytes());
        self.send(OP_SIZE, &body)
    }

    pub fn redraw(&self) -> io::Result<()> {
        self.send(OP_REDRAW, &[])
    }

    pub fn bye(&self) -> io::Result<()> {
        self.send(OP_BYE, &[BYE_NORMAL])
    }

    /// Paint frames until the host says goodbye. Returns why it ended, empty for an ordinary one.
    ///
    /// The wait is bounded so the terminal can be measured and an unanswered line aged; the host
    /// sends nothing to an idle room, so without that the loop would sit in `recv` forever.
    pub fn draw_loop<W: Write>(
        &self,
        inbox: Receiver<Vec<u8>>,
        screen: &Mutex<Display<W>>,
    ) -> io::Result<String> {
        loop {
            let pkt = match inbox.recv_timeout(IDLE) {
                Ok(p) => p,
                Err(RecvTimeoutError::Timeout) => {
                    if let Some((w, h)) = crate::tty::size() {
                        let changed = {
                            let mut d = screen.lock().unwrap();
                            if (w, h) == d.size() {
                                false
                            } else {
                                d.resize(w, h)?;
                                true
                            }
                        };
                        if changed {
                            let _ = self.resized(w, h);
                        }
                    }
                    screen.lock().unwrap().tick()?;
                    continue;
                }
                Err(RecvTimeoutError::Disconnected) => break,
            };
            let Ok(hdr) = parse_ipv6(&pkt) else { continue };
            if hdr.next_header != crate::packet::NO_NEXT_HEADER {
                continue;
            }
            let Some((op, data)) = decode(&pkt[IPV6_HEADER_LEN..]) else {
                continue;
            };
            match op {
                OP_FRAME if data.len() >= SIZE_HDR => {
                    let (w, h) = (be16(&data[0..2]), be16(&data[2..4]));
                    screen.lock().unwrap().host_frame(w, h, &data[SIZE_HDR..])?;
                }
                OP_ACK if data.len() >= 5 => {
                    let seq = u32::from_be_bytes([data[0], data[1], data[2], data[3]]);
                    screen.lock().unwrap().ack(seq, data[4])?;
                }
                OP_SEATED if !data.is_empty() => {
                    let n = data[0] as usize;
                    let nick = String::from_utf8_lossy(&data[1..(1 + n).min(data.len())]);
                    screen.lock().unwrap().seated(nick.to_string());
                }
                OP_BYE => {
                    let code = data.first().copied().unwrap_or(BYE_NORMAL);
                    let text = String::from_utf8_lossy(data.get(1..).unwrap_or(&[])).to_string();
                    return Ok(reason(code, &text));
                }
                _ => {}
            }
        }
        Ok(String::new())
    }

    /// Read the terminal and act on it. A keystroke never leaves this machine; a line does.
    pub fn key_loop<W: Write>(
        &self,
        mut input: impl Read,
        screen: &Mutex<Display<W>>,
    ) -> io::Result<()> {
        let mut buf = [0u8; 128];
        loop {
            let n = match input.read(&mut buf) {
                Ok(0) => break,
                Ok(n) => n,
                Err(e) if e.kind() == io::ErrorKind::Interrupted => continue,
                Err(e) => return Err(e),
            };
            let acts = screen.lock().unwrap().feed_keys(&buf[..n]);
            let mut quit = false;
            for a in acts {
                match a {
                    Act::Send(text) => {
                        let seq = self.line(&text)?;
                        screen.lock().unwrap().sent(seq, text);
                    }
                    Act::Redraw => {
                        let _ = self.redraw();
                        screen.lock().unwrap().force_repaint()?;
                    }
                    Act::Quit => quit = true,
                }
            }
            screen.lock().unwrap().paint(false)?;
            if quit {
                break;
            }
        }
        let _ = self.bye();
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::identity::Identity;
    use crate::node::{connect_nodes, Delivery};
    use crate::packet::{FrameType, NO_NEXT_HEADER};

    fn cfg() -> Config {
        Config {
            name: "#nightshift".into(),
            topic: "what are you building tonight".into(),
            op_token: "hunter2".into(),
            // Tests type faster than a person does.
            slow_ms: 0,
            ..Default::default()
        }
    }

    fn pair(a: u8, b: u8) -> (Arc<MeshNode>, Receiver<Vec<u8>>, Arc<MeshNode>, Receiver<Vec<u8>>) {
        let (x, xi) = MeshNode::new(Identity::from_seed([a; 32]), Delivery::Local);
        let (y, yi) = MeshNode::new(Identity::from_seed([b; 32]), Delivery::Local);
        connect_nodes(&x, &y).unwrap();
        (x, xi, y, yi)
    }

    /// Everything a client painted, replayed onto a screen so a test reads what a person would.
    #[derive(Clone, Default)]
    struct Paper(Arc<Mutex<Vec<u8>>>);

    impl Write for Paper {
        fn write(&mut self, b: &[u8]) -> io::Result<usize> {
            self.0.lock().unwrap().extend_from_slice(b);
            Ok(b.len())
        }
        fn flush(&mut self) -> io::Result<()> {
            Ok(())
        }
    }

    fn drain(rx: &Receiver<Vec<u8>>, until: Duration) -> Vec<(u8, Vec<u8>)> {
        let deadline = Instant::now() + until;
        let mut out = Vec::new();
        while Instant::now() < deadline {
            match rx.recv_timeout(Duration::from_millis(100)) {
                Ok(pkt) => {
                    if let Some((op, data)) = decode(&pkt[IPV6_HEADER_LEN..]) {
                        out.push((op, data.to_vec()));
                    }
                }
                Err(_) => {
                    if !out.is_empty() {
                        break;
                    }
                }
            }
        }
        out
    }

    /// The screen those frames produce, as text. Reading the wire bytes directly would not do:
    /// the diff positions the cursor between words it did not have to redraw, so a phrase on the
    /// screen is not a phrase in the stream.
    struct Glass(term::Mirror);

    impl Glass {
        fn new(w: usize, h: usize) -> Glass {
            Glass(term::Mirror::new(w, h))
        }
        fn feed(&mut self, frames: &[(u8, Vec<u8>)]) -> String {
            for (op, data) in frames {
                if *op == OP_FRAME && data.len() >= SIZE_HDR {
                    self.0.feed(&data[SIZE_HDR..]);
                }
            }
            (0..self.0.screen().h).map(|y| self.0.screen().row(y)).collect()
        }
    }

    #[test]
    fn frames_round_trip() {
        let f = encode(OP_LINE, b"hello");
        assert_eq!(decode(&f), Some((OP_LINE, &b"hello"[..])));
        assert!(decode(b"\x03stream").is_none(), "a forwarded stream must not decode as chat");
        assert!(decode(b"\x04\x01").is_none(), "nor must a dungeon frame");
    }

    #[test]
    fn a_carried_tcp_header_is_never_mistaken_for_a_chat_frame() {
        // CHAT is 0x05, and payload byte 0 on a real TCP segment is the HIGH BYTE OF THE SOURCE
        // PORT -- so every source port in 1280..=1535 lands on this marker. Reading one as a chat
        // op would corrupt somebody's session with a stranger's traffic. `next_header` is the only
        // thing separating a payload meshtor minted from one it is carrying, and the same mistake
        // once destroyed HTTPS over the TUN.
        let (h, h_in, c, _c_in) = pair(120, 121);
        let host = Host::new(Arc::clone(&h), cfg());
        host.run(h_in);
        let me = Client::new(Arc::clone(&c), h.addr());
        me.hello("real", 80, 24).unwrap();
        std::thread::sleep(Duration::from_millis(400));
        assert_eq!(host.here(), 1);

        // The low byte of the source port lands in the op slot, so the port chooses the damage:
        // 1284 is OP_BYE and would tear the session down, 1281 is OP_LINE and would put a
        // stranger's bytes in the transcript over somebody's name.
        for port in [1284u16, 1281] {
            let mut seg = vec![0u8; 20];
            seg[..2].copy_from_slice(&port.to_be_bytes());
            seg[2..4].copy_from_slice(&443u16.to_be_bytes());
            seg.extend_from_slice(b"GET /secret HTTP/1.1");
            let mut pkt = build_ipv6(c.addr(), h.addr(), &seg);
            pkt[6] = 6; // TCP, as a kernel would set it
            assert_eq!(pkt[IPV6_HEADER_LEN], CHAT, "port {port} must reach the marker slot");
            assert_eq!(pkt[IPV6_HEADER_LEN + 1], (port & 0xff) as u8, "and its op slot");
            // Straight into the host's inbox, which is where a forwarded segment arrives.
            h.handle_inbound(c.addr(), FrameType::Data, pkt);
            std::thread::sleep(Duration::from_millis(200));
        }
        assert_eq!(host.here(), 1, "a carried TCP header hung up somebody's session");
        assert_eq!(host.room().count(), 1);
        let seen: String = {
            let room = host.room();
            let s = room.render(1);
            (0..s.h).map(|y| s.row(y)).collect()
        };
        assert!(
            !seen.contains("HTTP"),
            "a carried TCP segment was spoken into the room:\n{seen}"
        );

        // And the genuine article still works, or the gate has simply broken chat.
        let mut pkt = build_ipv6(c.addr(), h.addr(), &encode(OP_LINE, &{
            let mut b = 99u32.to_be_bytes().to_vec();
            b.extend_from_slice(b"still here");
            b
        }));
        pkt[6] = NO_NEXT_HEADER;
        h.handle_inbound(c.addr(), FrameType::Data, pkt);
        std::thread::sleep(Duration::from_millis(400));
        let seen: String = {
            let room = host.room();
            let s = room.render(1);
            (0..s.h).map(|y| s.row(y)).collect()
        };
        assert!(seen.contains("still here"), "{seen}");
    }

    #[test]
    fn someone_joins_over_the_mesh_and_is_sent_a_frame() {
        let (h, h_in, c, c_in) = pair(122, 123);
        let host = Host::new(Arc::clone(&h), cfg());
        host.run(h_in);
        Client::new(Arc::clone(&c), h.addr()).hello("ghost", 80, 24).unwrap();

        let frames = drain(&c_in, Duration::from_secs(5));
        let text = Glass::new(80, 24).feed(&frames);
        assert!(text.contains("#nightshift"), "the room never named itself: {text:?}");
        assert!(text.contains("ghost"), "the roster never showed the arrival: {text:?}");
        assert!(
            frames.iter().any(|(op, _)| *op == OP_SEATED),
            "a joiner must be told the nickname it actually got"
        );
        assert_eq!(host.here(), 1);
    }

    #[test]
    fn a_line_typed_by_one_member_reaches_the_others() {
        let (h, h_in, a, a_in) = pair(124, 125);
        let (b, _b_in) = MeshNode::new(Identity::from_seed([126u8; 32]), Delivery::Local);
        connect_nodes(&h, &b).unwrap();
        let host = Host::new(Arc::clone(&h), cfg());
        host.run(h_in);

        Client::new(Arc::clone(&a), h.addr()).hello("alpha", 80, 24).unwrap();
        std::thread::sleep(Duration::from_millis(300));
        let bravo = Client::new(Arc::clone(&b), h.addr());
        bravo.hello("bravo", 80, 24).unwrap();
        std::thread::sleep(Duration::from_millis(300));
        bravo.line("the descriptor took three minutes").unwrap();

        let mut glass = Glass::new(80, 24);
        let mut seen = String::new();
        let deadline = Instant::now() + Duration::from_secs(10);
        while Instant::now() < deadline && !seen.contains("three minutes") {
            seen = glass.feed(&drain(&a_in, Duration::from_millis(500)));
        }
        assert!(seen.contains("the descriptor took three minutes"), "{seen:?}");
        assert!(seen.contains("bravo"), "the line must be attributed: {seen:?}");
        assert_eq!(host.here(), 2);
    }

    #[test]
    fn three_forged_sources_from_one_link_seat_at_most_one_session() {
        // Attribution is the whole product here: a transcript line says who said it, and the only
        // evidence for that is the source address on the packet. One peer trying to be four
        // people must end up as one.
        let (h, h_in, c, _c_in) = pair(127, 128);
        let host = Host::new(Arc::clone(&h), cfg());
        host.run(h_in);

        let honest = build_ipv6(c.addr(), h.addr(), &{
            let mut b = vec![PROTO];
            b.extend_from_slice(&80u16.to_be_bytes());
            b.extend_from_slice(&24u16.to_be_bytes());
            b.push(6);
            b.extend_from_slice(b"honest");
            encode(OP_HELLO, &b)
        });
        h.handle_inbound(c.addr(), FrameType::Data, honest);

        for n in 1..=3u8 {
            let forged = build_ipv6([n; 16], h.addr(), &{
                let mut b = vec![PROTO];
                b.extend_from_slice(&80u16.to_be_bytes());
                b.extend_from_slice(&24u16.to_be_bytes());
                b.push(5);
                b.extend_from_slice(b"ghost");
                encode(OP_HELLO, &b)
            });
            // Delivered as if it arrived on the link the honest peer authenticated on.
            h.handle_inbound(c.addr(), FrameType::Data, forged);
        }
        std::thread::sleep(Duration::from_millis(500));
        assert_eq!(host.here(), 1, "one link seated {} sessions", host.here());
        assert_eq!(host.room().nicks(), vec!["honest".to_string()]);
        assert_eq!(h.dropped_spoofed.load(Ordering::Relaxed), 3);
    }

    #[test]
    fn hanging_up_frees_the_seat() {
        let (h, h_in, c, _c_in) = pair(129, 130);
        let host = Host::new(Arc::clone(&h), cfg());
        host.run(h_in);
        let me = Client::new(Arc::clone(&c), h.addr());
        me.hello("brief", 80, 24).unwrap();
        std::thread::sleep(Duration::from_millis(400));
        assert_eq!(host.here(), 1);
        me.bye().unwrap();
        std::thread::sleep(Duration::from_millis(400));
        assert_eq!(host.here(), 0);
        assert_eq!(host.room().count(), 0, "the room must let go too");
    }

    #[test]
    fn an_idle_session_is_reaped() {
        let (h, h_in, c, c_in) = pair(131, 132);
        let host = Host::new(
            Arc::clone(&h),
            Config { idle_secs: 30, slow_ms: 0, ..Default::default() },
        );
        host.run(h_in);
        Client::new(Arc::clone(&c), h.addr()).hello("statue", 80, 24).unwrap();
        std::thread::sleep(Duration::from_millis(400));
        assert_eq!(host.here(), 1);

        // Reach past the clock rather than sleeping for half a minute.
        host.sessions.lock().unwrap().values_mut().for_each(|s| {
            s.last = Instant::now() - Duration::from_secs(31);
        });
        std::thread::sleep(TICK * 3);
        assert_eq!(host.here(), 0);
        let byes: Vec<_> = drain(&c_in, Duration::from_millis(300))
            .into_iter()
            .filter(|(op, _)| *op == OP_BYE)
            .collect();
        assert!(
            byes.iter().any(|(_, d)| d.first() == Some(&BYE_IDLE)),
            "a freed seat must be explained, not just dropped"
        );
    }

    #[test]
    fn a_terminal_below_the_floor_is_refused_with_a_reason() {
        let (h, h_in, c, c_in) = pair(133, 134);
        let host = Host::new(Arc::clone(&h), cfg());
        host.run(h_in);
        Client::new(Arc::clone(&c), h.addr()).hello("cramped", 52, 14).unwrap();
        let frames = drain(&c_in, Duration::from_secs(3));
        let bye = frames
            .iter()
            .find(|(op, _)| *op == OP_BYE)
            .expect("a terminal that cannot show the room must be told so");
        assert_eq!(bye.1[0], BYE_TOO_SMALL);
        let text = String::from_utf8_lossy(&bye.1[1..]);
        assert!(text.contains("60x16") && text.contains("52x14"), "{text}");
        assert_eq!(host.here(), 0);
        assert!(
            !frames.iter().any(|(op, _)| *op == OP_FRAME),
            "and must not be sent a cropped frame first"
        );
    }

    #[test]
    fn an_idle_room_costs_no_bytes() {
        // Nobody is typing, so the mesh must carry nothing at all. A clock anywhere in the frame
        // would break this and cost every member a packet every tick, forever.
        let (h, h_in, c, c_in) = pair(135, 136);
        let host = Host::new(Arc::clone(&h), cfg());
        host.run(h_in);
        Client::new(Arc::clone(&c), h.addr()).hello("statue", 80, 24).unwrap();
        while c_in.recv_timeout(Duration::from_millis(900)).is_ok() {}

        let mut bytes = 0usize;
        let deadline = Instant::now() + TICK * 6;
        while Instant::now() < deadline {
            if let Ok(pkt) = c_in.recv_timeout(Duration::from_millis(200)) {
                bytes += pkt.len() - IPV6_HEADER_LEN;
            }
        }
        assert_eq!(bytes, 0, "an idle room sent {bytes} bytes over six ticks");
    }

    #[test]
    fn a_whole_session_runs_through_the_loops_the_cli_uses() {
        // The tests above drive the host directly. This one goes through draw_loop and key_loop,
        // which is the code `meshtor chat` actually runs.
        let (h, h_in, c, c_in) = pair(137, 138);
        let host = Host::new(Arc::clone(&h), cfg());
        host.run(h_in);

        let me = Arc::new(Client::new(Arc::clone(&c), h.addr()));
        let paper = Paper::default();
        let ink = Arc::clone(&paper.0);
        let screen = Arc::new(Mutex::new(Display::new(paper, 80, 24)));
        me.hello("scribe", 80, 24).unwrap();

        let drawer = Arc::clone(&me);
        let drawn = Arc::clone(&screen);
        let drawing = std::thread::spawn(move || drawer.draw_loop(c_in, &drawn));

        let (keys_tx, keys_rx) = std::sync::mpsc::channel::<Vec<u8>>();
        let keyer = Arc::clone(&me);
        let typing = Arc::clone(&screen);
        std::thread::spawn(move || {
            let _ = keyer.key_loop(ChunkReader(keys_rx), &typing);
        });
        std::thread::sleep(Duration::from_millis(400));
        keys_tx.send(b"the descriptor".to_vec()).unwrap();
        keys_tx.send(b" took ages".to_vec()).unwrap();
        keys_tx.send(b"\r".to_vec()).unwrap();

        let deadline = Instant::now() + Duration::from_secs(10);
        let mut glass = term::Mirror::new(80, 24);
        loop {
            glass.feed(&std::mem::take(&mut *ink.lock().unwrap()));
            let text: String = (0..24).map(|y| glass.screen().row(y)).collect();
            if text.contains("the descriptor took ages") || Instant::now() > deadline {
                assert!(text.contains("scribe"), "the roster never appeared:\n{text}");
                assert!(text.contains("the descriptor took ages"), "no round trip:\n{text}");
                break;
            }
            std::thread::sleep(Duration::from_millis(100));
        }
        assert_eq!(screen.lock().unwrap().nick(), Some("scribe"));

        keys_tx.send(vec![0x03]).unwrap(); // ^C
        let ended = drawing.join().unwrap();
        assert!(ended.is_ok(), "the draw loop must end cleanly");
        std::thread::sleep(Duration::from_millis(400));
        assert_eq!(host.here(), 0, "quitting must tear the seat down host-side too");
    }

    /// A `Read` that hands over one queued chunk per call, the way a terminal hands over one
    /// keystroke per read rather than a stream a test may slice anywhere.
    struct ChunkReader(std::sync::mpsc::Receiver<Vec<u8>>);

    impl Read for ChunkReader {
        fn read(&mut self, buf: &mut [u8]) -> io::Result<usize> {
            match self.0.recv() {
                Ok(v) => {
                    let n = v.len().min(buf.len());
                    buf[..n].copy_from_slice(&v[..n]);
                    Ok(n)
                }
                Err(_) => Ok(0),
            }
        }
    }

    // ---- the partition ----------------------------------------------------------------------

    /// A host and a client wired together by hand, so a test decides exactly which frames and
    /// which lines cross and in which order -- including the orders a network produces and a
    /// happy path never does.
    struct Wire {
        room: Room,
        seat: SeatId,
        painter: Painter,
        /// The frame the host last handed its painter: by definition what it believes the client
        /// is showing.
        sent: Screen,
        client: Display<Paper>,
        /// Everything the client wrote to its terminal, replayed. This is the actual glass.
        glass: term::Mirror,
        ink: Arc<Mutex<Vec<u8>>>,
        wrote: Vec<u8>,
        seq: u32,
    }

    impl Wire {
        fn new(w: usize, h: usize) -> Wire {
            let mut room = Room::new(cfg());
            room.set_now(75_780);
            let seat = room.join("alice", w, h).unwrap();
            let paper = Paper::default();
            let ink = Arc::clone(&paper.0);
            let mut wire = Wire {
                room,
                seat,
                painter: Painter::new(),
                sent: Screen::new(w, h),
                client: Display::new(paper, w, h),
                glass: term::Mirror::new(w, h),
                ink,
                wrote: Vec::new(),
                seq: 1,
            };
            wire.frame();
            wire
        }

        /// The host renders and ships whatever changed, exactly as `flush` does.
        fn frame(&mut self) {
            self.frame_forced(false)
        }

        fn frame_forced(&mut self, force: bool) {
            let screen = self.room.render(self.seat);
            let bytes = self.painter.frame(&screen, force);
            let (w, h) = (screen.w, screen.h);
            self.sent = screen;
            if !bytes.is_empty() {
                self.client.host_frame(w, h, &bytes).unwrap();
            }
            self.check();
        }

        /// Someone types. Whether the line reaches the host is the caller's business, which is
        /// how a lost line is staged.
        fn press(&mut self, bytes: &[u8]) -> Vec<Act> {
            let acts = self.client.feed_keys(bytes);
            self.client.paint(false).unwrap();
            self.check();
            acts
        }

        /// Type a line and let it land, acknowledged, with the host's answer painted.
        fn say(&mut self, text: &str) {
            let mut keys = text.as_bytes().to_vec();
            keys.push(b'\r');
            for act in self.press(&keys) {
                if let Act::Send(t) = act {
                    let seq = self.seq;
                    self.seq += 1;
                    self.client.sent(seq, t.clone());
                    self.client.paint(false).unwrap();
                    self.check();
                    let verdict = match self.room.submit(self.seat, &t) {
                        Outcome::Accepted => ACK_OK,
                        Outcome::TooLong => ACK_TOO_LONG,
                        Outcome::Muted => ACK_MUTED,
                        Outcome::Quit => ACK_OK,
                    };
                    self.client.ack(seq, verdict).unwrap();
                    self.check();
                }
            }
            self.frame();
        }

        fn glass_now(&mut self) -> Screen {
            let ink = std::mem::take(&mut *self.ink.lock().unwrap());
            self.glass.feed(&ink);
            self.wrote.extend_from_slice(&ink);
            self.glass.screen().clone()
        }

        /// The two invariants the whole scheme stands on, checked after every single event.
        fn check(&mut self) {
            assert_eq!(
                self.client.model(),
                &self.sent,
                "the host's diff and the client's mirror disagree about what the host sent"
            );
            let want = self.client.shown();
            assert_eq!(
                self.glass_now(),
                want,
                "the terminal is not showing what the client composed"
            );
        }
    }

    #[test]
    fn the_client_may_type_all_it_likes_without_desynchronising_the_host_diff() {
        // THE crux. The host's diff is computed against a frame it assumes the client is showing;
        // the client is showing something else on purpose, because it owns the last row. `check`
        // asserts after every event that the host's belief still matches the client's mirror, and
        // that the glass matches the client's own composition -- both exact while they differ.
        let mut w = Wire::new(80, 24);
        for i in 0..8 {
            w.press(b"half a thought");
            w.say(&format!("line number {i}"));
            w.press(b"\x7f\x7f");
            w.press(b"\x1b[D\x1b[D");
        }
        // And a full repaint while a line is half typed, which is the other way the two could
        // have drifted apart.
        w.press(b"mid sentence");
        w.frame_forced(true);
        assert!(!w.client.shown().row(23).trim().is_empty(), "the typing must survive it");
    }

    #[test]
    fn a_host_repaint_does_not_disturb_the_line_being_typed() {
        // The host's full repaint begins with a clear of the whole screen. If those bytes ever
        // reached the terminal directly the input row would be wiped, which is exactly what
        // owning the writer privately prevents.
        let mut w = Wire::new(80, 24);
        w.press(b"a sentence i am still writing");
        let before = w.client.shown().row(23);
        w.frame_forced(true);
        assert_eq!(w.client.shown().row(23), before);
        let glass = w.glass_now();
        assert!(glass.row(23).contains("a sentence i am still writing"), "{:?}", glass.row(23));
    }

    #[test]
    fn a_transcript_line_long_enough_to_reach_the_input_row_never_does() {
        let mut w = Wire::new(60, 16);
        w.press(b"typing");
        for _ in 0..6 {
            let long = "wall ".repeat(200);
            w.room.submit(w.seat, &long);
            w.frame();
        }
        let glass = w.glass_now();
        assert!(
            glass.row(15).starts_with("> typing"),
            "the transcript reached the input row: {:?}",
            glass.row(15)
        );
    }

    #[test]
    fn a_keystroke_shows_on_the_glass_before_the_host_has_heard_of_it() {
        // The point of the exercise: the character is on the terminal now, not in a round trip.
        let mut w = Wire::new(80, 24);
        let host_before = w.sent.clone();
        w.press(b"hi");
        let glass = w.glass_now();
        assert!(glass.row(23).starts_with("> hi"), "{:?}", glass.row(23));
        assert_eq!(&w.sent, &host_before, "and the host has not been told anything");
        assert_eq!(w.client.model(), &host_before);
    }

    #[test]
    fn editing_the_input_line_costs_a_handful_of_bytes() {
        // A local repaint per keystroke would trade one latency problem for a slower one.
        let mut w = Wire::new(80, 24);
        w.press(b"typing along");
        w.glass_now();
        w.wrote.clear();
        w.press(b"x");
        let n = w.wrote.len();
        assert!(n > 0 && n < 40, "one keystroke wrote {n} bytes");
    }

    #[test]
    fn a_resize_never_paints_a_frame_built_for_the_old_size() {
        // The real leak in the partition. A frame already in flight when the terminal changed
        // size is drawn for a screen that no longer exists; painting it puts text in the wrong
        // rows and can reach the input row. Every frame carries its size for exactly this.
        let mut w = Wire::new(80, 24);
        w.room.submit(w.seat, "a line from before the resize");
        w.frame();
        w.press(b"still typing");

        // The client learns of the new size first, as it does in life: it polls, the host is told
        // afterwards, and a frame for 80x24 is still on the wire.
        let stale_screen = w.room.render(w.seat);
        let stale = w.painter.frame(&stale_screen, true);
        w.client.resize(100, 30).unwrap();
        w.glass = term::Mirror::new(100, 30);
        w.client.host_frame(80, 24, &stale).unwrap();

        assert_eq!(
            w.client.model(),
            &Screen::new(100, 30),
            "a frame drawn for a size this terminal has left must be dropped whole, not absorbed \
             at coordinates that now mean something else"
        );
        let glass = w.glass_now();
        assert_eq!((glass.w, glass.h), (100, 30));
        let text: String = (0..30).map(|y| glass.row(y)).collect();
        assert!(
            !text.contains("a line from before the resize"),
            "stale content reached the glass:\n{text}"
        );
        assert!(
            glass.row(29).starts_with("> still typing"),
            "and typing must carry on through the blind window: {:?}",
            glass.row(29)
        );
        assert_eq!(
            w.client.shown(),
            glass,
            "the terminal and the client's composition must still agree"
        );

        // Now the host catches up, and the transcript comes back.
        w.room.resize(w.seat, 100, 30);
        w.painter.reset();
        w.frame();
        let glass = w.glass_now();
        let text: String = (0..30).map(|y| glass.row(y)).collect();
        assert!(text.contains("a line from before the resize"), "{text}");
        assert!(glass.row(29).starts_with("> still typing"), "{:?}", glass.row(29));
    }

    #[test]
    fn a_line_that_is_never_acknowledged_is_marked_undelivered() {
        // At half a second a line that just vanishes reads as broken. Nothing ever contradicts a
        // line the host never received, so only the clock can say so.
        let mut w = Wire::new(80, 24);
        w.press(b"into the void\r");
        w.client.sent(7, "into the void".into());
        w.client.paint(false).unwrap();
        w.check();
        assert!(w.glass_now().row(23).contains("into the void"), "it must still be visible");
        assert!(!w.glass_now().row(23).contains("not delivered"), "and not condemned yet");

        w.client.age_pending();
        w.client.tick().unwrap();
        w.check();
        assert!(
            w.glass_now().row(23).contains("(not delivered)"),
            "{:?}",
            w.glass_now().row(23)
        );
    }

    #[test]
    fn operator_credentials_are_never_painted_queued_for_display_or_recalled() {
        for prefix in ["/op ", " /OP   ", "/set op-token ", "/SeT  OP-TOKEN  "] {
            let mut display = Display::new(Vec::new(), 80, 24);
            let token = crate::generate_password();
            let line = format!("{prefix}{token}");
            display.feed_keys(line.as_bytes());
            assert!(!display.shown().row(23).contains(&token));
            let actions = display.feed_keys(b"\r");
            assert_eq!(actions, vec![Act::Send(line.clone())]);
            assert!(!format!("{actions:?}").contains(&token));
            display.sent(7, line);
            assert!(!display.shown().row(23).contains(&token));
            display.ack(7, ACK_TOO_LONG).unwrap();
            display.step_history(true);
            assert!(display.input.is_empty() && display.history.is_empty());
        }
    }

    #[test]
    fn an_acknowledged_line_stops_being_shown_as_pending() {
        let mut w = Wire::new(80, 24);
        w.say("a line that lands");
        assert!(w.client.pending().is_none());
        let glass = w.glass_now();
        assert_eq!(glass.row(23).trim(), ">", "the input row must be clear again");
        let text: String = (0..24).map(|y| glass.row(y)).collect();
        assert!(text.contains("a line that lands"), "and the transcript must have it");
    }

    #[test]
    fn a_refused_line_is_handed_back_rather_than_swallowed() {
        let mut w = Wire::new(80, 24);
        let long = "z".repeat(500);
        w.press(long.as_bytes());
        w.press(b"\r");
        w.client.sent(11, long.clone());
        w.client.ack(11, ACK_TOO_LONG).unwrap();
        w.check();
        assert!(
            w.glass_now().row(23).contains("zzz"),
            "the words must come back so they can be shortened"
        );
    }

    #[test]
    fn control_l_repaints_the_glass_and_asks_the_host_to_start_over() {
        let mut w = Wire::new(80, 24);
        w.press(b"typing");
        w.wrote.clear();
        let acts = w.press(b"\x0c");
        assert_eq!(acts, vec![Act::Redraw]);
        w.client.force_repaint().unwrap();
        w.check();
        assert!(
            w.wrote.starts_with(b"\x1b[0m\x1b[2J"),
            "^L must clear and rewrite, not diff"
        );
        assert!(w.glass_now().row(23).starts_with("> typing"), "and keep the line being typed");
    }

    #[test]
    fn a_line_recalled_from_history_can_be_sent_again() {
        let mut w = Wire::new(80, 24);
        w.say("first thing");
        w.say("second thing");
        w.press(b"\x1b[A");
        assert!(w.glass_now().row(23).contains("second thing"));
        w.press(b"\x1b[A");
        assert!(w.glass_now().row(23).contains("first thing"));
        w.press(b"\x1b[B");
        assert!(w.glass_now().row(23).contains("second thing"));
    }

    #[test]
    fn a_line_longer_than_the_terminal_scrolls_under_the_caret() {
        let mut w = Wire::new(60, 16);
        w.press(&vec![b'q'; 200]);
        let glass = w.glass_now();
        let row = glass.row(15);
        assert!(row.starts_with("> "), "{row:?}");
        assert!(row.ends_with('q') || row.ends_with(' '), "{row:?}");
        // The caret must be on screen or the typist cannot see where they are.
        assert!(
            (0..60).any(|x| glass.get(x, 15).1 & REVERSE != 0),
            "the caret left the screen"
        );
    }

    #[test]
    fn quitting_is_a_local_decision_the_host_is_told_about() {
        let mut w = Wire::new(80, 24);
        assert_eq!(w.press(&[0x03]), vec![Act::Quit]);
        assert_eq!(w.press(&[0x04]), vec![Act::Quit]);
    }
}
