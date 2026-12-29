//! The dungeon as a mesh service: keystrokes in, rendered frames out.
//!
//! This is the piece that settles the contradiction the VPS deployment had. There, players
//! reached the game by `ssh dungeon@<public ip>`, so the host learned every player's address --
//! an anonymous game served over a channel that identifies everyone who plays it. Here the
//! transport is the mesh, so a player is a 16-byte mesh address derived from an ephemeral key
//! and nothing else, and the host has no IP to learn.
//!
//! The host owns the world in one thread. Sessions do not share it behind a lock; they hand it
//! keystrokes over a channel and get frames back, which is what keeps the game loop free of
//! anything that could block on the network.
//!
//!   [IPv6 header][GAME][op: u8][bytes...]
//!
//! The host is still the only authority on the world. What the client does with the frames it is
//! sent is its own business, and since meshtor ships both halves it can do more than a terminal:
//! it keeps the host's frame in a `Mirror` and paints its own terminal from a copy with the
//! player's own step already taken, so a keystroke shows in milliseconds instead of a round trip.
//! See `Display`.
//!
//! Nothing is written to disk at either end. A name and a class last exactly as long as the
//! session that chose them.

use std::collections::HashMap;
use std::io::{self, Read, Write};
use std::sync::mpsc::{channel, Receiver, RecvTimeoutError, Sender};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use crate::game::{Class, World, SCREEN_H, SCREEN_W};
use crate::node::MeshNode;
use crate::packet::{build_ipv6, parse_ipv6, GAME, IPV6_HEADER_LEN};
use crate::term::{self, Painter};
use crate::Addr;

/// Client asking to be seated: `name\0class`.
pub const OP_JOIN: u8 = 0;
/// Client keystrokes, verbatim.
pub const OP_KEYS: u8 = 1;
/// Host frame bytes: escape sequences, already diffed.
pub const OP_FRAME: u8 = 2;
/// Either side hanging up.
pub const OP_BYE: u8 = 3;

/// Stays under the 1280-byte link MTU so a frame never depends on fragmentation. A full repaint
/// is larger than this and is simply sent as several packets, in order.
const CHUNK: usize = 1024;
const HDR: usize = 2;

/// How often the world takes its own turn. Slow on purpose: a round trip over a rendezvous
/// circuit is ~300-500 ms, and a faster world would resolve turns the player never saw coming.
pub const TICK: Duration = Duration::from_millis(700);

fn encode(op: u8, data: &[u8]) -> Vec<u8> {
    let mut v = Vec::with_capacity(HDR + data.len());
    v.push(GAME);
    v.push(op);
    v.extend_from_slice(data);
    v
}

fn decode(body: &[u8]) -> Option<(u8, &[u8])> {
    if body.len() < HDR || body[0] != GAME {
        return None;
    }
    Some((body[1], &body[HDR..]))
}

// ---- host ------------------------------------------------------------------------------------

struct Session {
    player: u64,
    painter: Painter,
    keys: Vec<u8>,
    last: Instant,
}

pub struct Host {
    node: Arc<MeshNode>,
    world: Mutex<World>,
    sessions: Mutex<HashMap<Addr, Session>>,
}

impl Host {
    pub fn new(node: Arc<MeshNode>, seed: u64) -> Arc<Host> {
        Arc::new(Host {
            node,
            world: Mutex::new(World::new(seed)),
            sessions: Mutex::new(HashMap::new()),
        })
    }

    pub fn players(&self) -> usize {
        self.sessions.lock().unwrap().len()
    }

    fn send(&self, peer: Addr, op: u8, data: &[u8]) {
        for part in data.chunks(CHUNK).take(64) {
            let pkt = build_ipv6(self.node.addr(), peer, &encode(op, part));
            if self.node.send_to(peer, pkt).is_err() {
                return;
            }
        }
        if data.is_empty() {
            let pkt = build_ipv6(self.node.addr(), peer, &encode(op, &[]));
            let _ = self.node.send_to(peer, pkt);
        }
    }

    /// Serve the dungeon until the inbox closes. Consumes the local-delivery channel, the same
    /// way a TUN or a port forward would.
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
                me.handle(hdr.src, op, data);
            }
        });
        let me = Arc::clone(self);
        std::thread::spawn(move || loop {
            std::thread::sleep(TICK);
            me.world.lock().unwrap().tick();
            me.flush(false);
            me.reap();
        });
    }

    fn handle(self: &Arc<Self>, peer: Addr, op: u8, data: &[u8]) {
        match op {
            OP_JOIN => {
                let text = String::from_utf8_lossy(data);
                let (name, class) = text.split_once('\0').unwrap_or((text.as_ref(), "warrior"));
                let class = Class::parse(class).unwrap_or(Class::Warrior);
                let id = self.world.lock().unwrap().join(name, class);
                self.sessions.lock().unwrap().insert(
                    peer,
                    Session { player: id, painter: Painter::new(), keys: Vec::new(), last: Instant::now() },
                );
                self.flush(true);
            }
            OP_KEYS => {
                let mut alive = true;
                let mut redraw = false;
                {
                    let mut sessions = self.sessions.lock().unwrap();
                    let Some(s) = sessions.get_mut(&peer) else { return };
                    s.last = Instant::now();
                    s.keys.extend_from_slice(data);
                    let keys = term::parse(&mut s.keys);
                    let id = s.player;
                    let mut world = self.world.lock().unwrap();
                    for k in keys {
                        if k == term::Key::Redraw {
                            s.painter.reset();
                            redraw = true;
                            continue;
                        }
                        if !world.act(id, k) {
                            alive = false;
                            break;
                        }
                    }
                }
                if alive {
                    self.flush(redraw);
                } else {
                    self.drop_peer(peer);
                }
            }
            OP_BYE => self.drop_peer(peer),
            _ => {}
        }
    }

    /// Send every session whatever it has not seen. Rendering is per-player because each has
    /// their own camera, but the diff means an idle player costs nothing.
    fn flush(self: &Arc<Self>, force: bool) {
        let mut sessions = self.sessions.lock().unwrap();
        let mut world = self.world.lock().unwrap();
        let mut out: Vec<(Addr, Vec<u8>)> = Vec::new();
        for (peer, s) in sessions.iter_mut() {
            if !world.take_dirty(s.player) && !force {
                continue;
            }
            let screen = world.render(s.player);
            let bytes = s.painter.frame(&screen, false);
            if !bytes.is_empty() {
                out.push((*peer, bytes));
            }
        }
        drop(world);
        drop(sessions);
        for (peer, bytes) in out {
            self.send(peer, OP_FRAME, &bytes);
        }
    }

    fn drop_peer(self: &Arc<Self>, peer: Addr) {
        let gone = self.sessions.lock().unwrap().remove(&peer);
        if let Some(s) = gone {
            self.world.lock().unwrap().leave(s.player);
            self.send(peer, OP_BYE, &[]);
            self.flush(false);
        }
    }

    /// A player whose circuit died stops sending keys but never says goodbye, so the world would
    /// keep a body standing in it forever.
    fn reap(self: &Arc<Self>) {
        let stale: Vec<Addr> = self
            .sessions
            .lock()
            .unwrap()
            .iter()
            .filter(|(_, s)| s.last.elapsed() > Duration::from_secs(300))
            .map(|(a, _)| *a)
            .collect();
        for peer in stale {
            self.drop_peer(peer);
        }
    }
}

// ---- client ----------------------------------------------------------------------------------

/// How long a guess may stand unanswered. A keystroke lost in flight is never contradicted, and
/// a glyph left one cell from the truth for the rest of the session is worse than no guess at
/// all; past this the display falls back to what the host last said.
const GUESS_TTL: Duration = Duration::from_secs(2);

/// How far ahead of the host the guess may run. A player mashing a direction gets a few cells of
/// response; past that the host is plainly not answering and running further is guessing at a
/// guess.
const GUESS_DEPTH: usize = 4;

/// How often the drawing loop wakes with nothing to do, to retire a guess nobody answered.
const IDLE: Duration = Duration::from_millis(250);

/// The terminal, and everything needed to draw on it without lying to the host.
///
/// Three screens are in play. `mirror` is the host's frame, rebuilt byte for byte, and is
/// identical to the `Painter::last` the host is diffing against -- nothing but host bytes ever
/// touches it. `guesses` are the steps the client has shown but the host has not yet confirmed.
/// What the terminal shows is the two composed, painted by a local `Painter` of the client's own.
///
/// That split is the whole trick. The host's diff assumes it knows what the client is showing;
/// the client shows something else on purpose; the assumption survives because what the host
/// believes and what is on the glass are no longer the same object.
pub struct Display<W> {
    out: W,
    mirror: term::Mirror,
    painter: Painter,
    guesses: Vec<((usize, usize), (usize, usize))>,
    /// When the oldest unanswered guess was made.
    since: Instant,
    /// Set by any key whose effect on the screen the client cannot read -- chat, a skill, the
    /// stairs. Cleared when the host's next frame says what actually happened.
    blind: bool,
    keys: Vec<u8>,
}

impl<W: Write> Display<W> {
    pub fn new(out: W) -> Display<W> {
        Display {
            out,
            mirror: term::Mirror::new(SCREEN_W, SCREEN_H),
            painter: Painter::local(),
            guesses: Vec::new(),
            since: Instant::now(),
            blind: false,
            keys: Vec::new(),
        }
    }

    /// The host's frame, exactly as the host believes the client is showing it.
    pub fn model(&self) -> &term::Screen {
        self.mirror.screen()
    }

    /// What the terminal is showing: the host's frame with the unanswered guesses laid over it.
    pub fn shown(&self) -> term::Screen {
        let mut s = self.mirror.screen().clone();
        for &(from, to) in &self.guesses {
            crate::game::apply_guess(&mut s, from, to);
        }
        s
    }

    pub fn guessing(&self) -> usize {
        self.guesses.len()
    }

    /// Take the host's word for it. Whatever the client guessed, this is the truth, and any
    /// guess it did not confirm stops being shown.
    pub fn host_frame(&mut self, bytes: &[u8]) -> io::Result<()> {
        let repainted = self.mirror.feed(bytes);
        self.reconcile();
        // A frame that leaves the glyph where the chain began is not an answer, and a busy world
        // sends those faster than the idle path wakes. Age them here too or a lost keystroke on a
        // crowded floor would never be forgotten.
        self.retire();
        self.blind = false;
        // A repaint is the host resynchronising; the local terminal may as well be put beyond
        // doubt at the same moment, since it costs nothing but a write to a file descriptor.
        self.paint(repainted)
    }

    /// Retire the guesses the host's new frame has answered.
    ///
    /// Guesses are a chain, each starting where the last ended. If the glyph now stands at the
    /// end of one of them, that guess and everything before it happened; if it stands where the
    /// chain began, none of them have arrived yet; anywhere else the host did something the
    /// client did not predict and every guess is dropped.
    fn reconcile(&mut self) {
        if self.guesses.is_empty() {
            return;
        }
        let was = self.guesses.len();
        match crate::game::glyph_at(self.mirror.screen()) {
            Some(at) => match self.guesses.iter().position(|(_, to)| *to == at) {
                Some(i) => {
                    self.guesses.drain(..=i);
                }
                None if self.guesses[0].0 == at => {}
                None => self.guesses.clear(),
            },
            None => self.guesses.clear(),
        }
        if self.guesses.len() != was {
            self.since = Instant::now();
        }
    }

    /// Keystrokes as the player typed them, already on their way to the host.
    pub fn echo(&mut self, bytes: &[u8]) -> io::Result<()> {
        self.keys.extend_from_slice(bytes);
        let keys = term::parse(&mut self.keys);
        let mut moved = false;
        for k in keys {
            if k == term::Key::Redraw {
                // The player is telling the terminal it is wrong. Drop the guesses rather than
                // redraw them, and rewrite every cell.
                self.guesses.clear();
                self.blind = true;
                return self.paint(true);
            }
            if self.blind || !self.mirror.sure() {
                continue;
            }
            match crate::game::guess(&self.shown(), k) {
                crate::game::Guess::Step { from, to } => {
                    if self.guesses.len() >= GUESS_DEPTH {
                        continue;
                    }
                    if self.guesses.is_empty() {
                        self.since = Instant::now();
                    }
                    self.guesses.push((from, to));
                    moved = true;
                }
                crate::game::Guess::Decline => {}
                crate::game::Guess::Blind => self.blind = true,
            }
        }
        if moved {
            self.paint(false)
        } else {
            Ok(())
        }
    }

    /// Drop a guess the host never answered, and say whether anything went.
    fn retire(&mut self) -> bool {
        if self.guesses.is_empty() || self.since.elapsed() < GUESS_TTL {
            return false;
        }
        self.guesses.clear();
        true
    }

    /// Retire and redraw. Called from the drawing loop's idle path, for the session where the
    /// host has gone quiet and no frame is coming to carry the correction.
    pub fn expire(&mut self) -> io::Result<()> {
        if !self.retire() {
            return Ok(());
        }
        self.paint(false)
    }

    /// Make the outstanding guesses as old as the TTL, so a test can reach the expiry without
    /// sleeping through it.
    #[cfg(test)]
    fn age(&mut self) {
        self.since = Instant::now() - GUESS_TTL;
    }

    fn paint(&mut self, force: bool) -> io::Result<()> {
        let s = self.shown();
        let bytes = self.painter.frame(&s, force);
        if bytes.is_empty() {
            return Ok(());
        }
        self.out.write_all(&bytes)?;
        self.out.flush()
    }
}

/// Everything the client holds. The world is still entirely the host's: what is kept here is the
/// last frame the host sent and at most a few cells of it moved early, so there is no local state
/// to patch into seeing through a wall.
pub struct Player {
    node: Arc<MeshNode>,
    host: Addr,
}

impl Player {
    pub fn new(node: Arc<MeshNode>, host: Addr) -> Player {
        Player { node, host }
    }

    fn send(&self, op: u8, data: &[u8]) -> io::Result<()> {
        let pkt = build_ipv6(self.node.addr(), self.host, &encode(op, data));
        self.node.send_to(self.host, pkt)
    }

    pub fn join(&self, name: &str, class: Class) -> io::Result<()> {
        let mut payload = name.as_bytes().to_vec();
        payload.push(0);
        payload.extend_from_slice(class.name().as_bytes());
        self.send(OP_JOIN, &payload)
    }

    /// Paint frames onto `screen` until the host says goodbye. Returns when the session ends.
    ///
    /// The wait is bounded so a guess nobody ever answered can be retired; the host sends nothing
    /// on an idle session, so without that the loop would sit in `recv` holding a stale glyph.
    pub fn draw_loop<W: Write>(
        &self,
        inbox: Receiver<Vec<u8>>,
        screen: &Mutex<Display<W>>,
    ) -> io::Result<()> {
        loop {
            let pkt = match inbox.recv_timeout(IDLE) {
                Ok(p) => p,
                Err(RecvTimeoutError::Timeout) => {
                    screen.lock().unwrap().expire()?;
                    continue;
                }
                Err(RecvTimeoutError::Disconnected) => break,
            };
            if pkt.len() < IPV6_HEADER_LEN {
                continue;
            }
            let Some((op, data)) = decode(&pkt[IPV6_HEADER_LEN..]) else {
                continue;
            };
            match op {
                OP_FRAME => screen.lock().unwrap().host_frame(data)?,
                OP_BYE => break,
                _ => {}
            }
        }
        Ok(())
    }

    /// Ship keystrokes as they arrive. No batching: a keystroke already waits a full round trip
    /// and holding it back to fill a packet would be the wrong trade. The wire goes first and the
    /// local echo second, so drawing never delays the thing the drawing is standing in for.
    pub fn key_loop<W: Write>(
        &self,
        mut input: impl Read,
        screen: &Mutex<Display<W>>,
    ) -> io::Result<()> {
        let mut buf = [0u8; 64];
        loop {
            match input.read(&mut buf) {
                Ok(0) => break,
                Ok(n) => {
                    self.send(OP_KEYS, &buf[..n])?;
                    let _ = screen.lock().unwrap().echo(&buf[..n]);
                }
                Err(e) if e.kind() == io::ErrorKind::Interrupted => continue,
                Err(e) => return Err(e),
            }
        }
        let _ = self.send(OP_BYE, &[]);
        Ok(())
    }
}

/// Split a local-delivery inbox so the caller can own one half. The node hands out a single
/// receiver, but a client wants frames while something else may want ping replies.
pub fn tee(inbox: Receiver<Vec<u8>>) -> (Receiver<Vec<u8>>, Sender<Vec<u8>>) {
    let (tx, rx) = channel();
    let out = tx.clone();
    std::thread::spawn(move || {
        while let Ok(pkt) = inbox.recv() {
            if tx.send(pkt).is_err() {
                break;
            }
        }
    });
    (rx, out)
}

/// Terminal size the game needs. A client smaller than this shows a cropped frame, which is
/// worth saying out loud rather than letting someone conclude the game is broken.
pub const MIN_COLS: usize = SCREEN_W;
pub const MIN_ROWS: usize = SCREEN_H;

#[cfg(test)]
mod tests {
    use super::*;
    use crate::identity::Identity;
    use crate::node::{connect_nodes, Delivery};

    fn pair(a: u8, b: u8) -> (Arc<MeshNode>, Receiver<Vec<u8>>, Arc<MeshNode>, Receiver<Vec<u8>>) {
        let (x, xi) = MeshNode::new(Identity::from_seed([a; 32]), Delivery::Local);
        let (y, yi) = MeshNode::new(Identity::from_seed([b; 32]), Delivery::Local);
        connect_nodes(&x, &y).unwrap();
        (x, xi, y, yi)
    }

    #[test]
    fn frames_round_trip() {
        let f = encode(OP_KEYS, b"\x1b[A");
        assert_eq!(decode(&f), Some((OP_KEYS, &b"\x1b[A"[..])));
        assert!(decode(b"\x03stream").is_none(), "a forwarded stream must not decode as a game");
    }

    #[test]
    fn a_player_joins_over_the_mesh_and_is_sent_a_frame() {
        // The whole point: no socket, no ssh, no listener. Two mesh nodes and a game.
        let (h, h_in, c, c_in) = pair(60, 61);
        let host = Host::new(Arc::clone(&h), 1);
        host.run(h_in);

        let me = Player::new(Arc::clone(&c), h.addr());
        me.join("ghost", Class::Mage).unwrap();

        let mut painted = Vec::new();
        let deadline = Instant::now() + Duration::from_secs(10);
        while Instant::now() < deadline {
            match c_in.recv_timeout(Duration::from_millis(200)) {
                Ok(pkt) => {
                    if let Some((OP_FRAME, data)) = decode(&pkt[IPV6_HEADER_LEN..]) {
                        painted.extend_from_slice(data);
                    }
                }
                Err(_) => {
                    if !painted.is_empty() {
                        break;
                    }
                }
            }
        }
        assert!(!painted.is_empty(), "the host never painted anything");
        let text = String::from_utf8_lossy(&painted);
        assert!(text.contains("ghost"), "the frame must name the player: {text:?}");
        assert_eq!(host.players(), 1);
    }

    #[test]
    fn a_keystroke_moves_the_player_the_host_holds() {
        let (h, h_in, c, _c_in) = pair(62, 63);
        let host = Host::new(Arc::clone(&h), 2);
        host.run(h_in);
        let me = Player::new(Arc::clone(&c), h.addr());
        me.join("mover", Class::Warrior).unwrap();
        std::thread::sleep(Duration::from_millis(300));

        let before = {
            let w = host.world.lock().unwrap();
            let id = *w.players.keys().next().unwrap();
            (id, w.players[&id].x, w.players[&id].y)
        };
        // One direction at a time and checked in between: sending all four in a batch walks
        // the player back to where they started and proves nothing.
        let mut moved = None;
        for seq in [&b"\x1b[A"[..], b"\x1b[B", b"\x1b[C", b"\x1b[D"] {
            me.send(OP_KEYS, seq).unwrap();
            std::thread::sleep(Duration::from_millis(300));
            let after = {
                let w = host.world.lock().unwrap();
                (w.players[&before.0].x, w.players[&before.0].y)
            };
            if after != (before.1, before.2) {
                moved = Some(after);
                break;
            }
        }
        assert!(moved.is_some(), "no keystroke ever reached the world");
    }

    #[test]
    fn hanging_up_removes_the_body_from_the_world() {
        let (h, h_in, c, _c_in) = pair(64, 65);
        let host = Host::new(Arc::clone(&h), 3);
        host.run(h_in);
        let me = Player::new(Arc::clone(&c), h.addr());
        me.join("brief", Class::Healer).unwrap();
        std::thread::sleep(Duration::from_millis(300));
        assert_eq!(host.players(), 1);

        me.send(OP_BYE, &[]).unwrap();
        std::thread::sleep(Duration::from_millis(300));
        assert_eq!(host.players(), 0);
        assert!(host.world.lock().unwrap().players.is_empty(), "the world must let go too");
    }

    #[test]
    fn two_players_see_each_other() {
        let (h, h_in, a, a_in) = pair(66, 67);
        let (b, b_in) = MeshNode::new(Identity::from_seed([68u8; 32]), Delivery::Local);
        connect_nodes(&h, &b).unwrap();
        let host = Host::new(Arc::clone(&h), 4);
        host.run(h_in);

        Player::new(Arc::clone(&a), h.addr()).join("alpha", Class::Mage).unwrap();
        std::thread::sleep(Duration::from_millis(200));
        Player::new(Arc::clone(&b), h.addr()).join("bravo", Class::Warlock).unwrap();

        let mut seen = String::new();
        let deadline = Instant::now() + Duration::from_secs(10);
        while Instant::now() < deadline && !seen.contains("bravo") {
            if let Ok(pkt) = a_in.recv_timeout(Duration::from_millis(300)) {
                if let Some((OP_FRAME, data)) = decode(&pkt[IPV6_HEADER_LEN..]) {
                    seen.push_str(&String::from_utf8_lossy(data));
                }
            }
        }
        let _ = b_in;
        assert!(seen.contains("bravo"), "alpha was never told bravo arrived: {seen:?}");
        assert_eq!(host.players(), 2);
    }

    /// Collects what the client paints, so a test can read the screen the way a player would.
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

    #[test]
    fn a_whole_session_runs_through_the_loops_the_cli_uses() {
        // The tests above drive the host directly. This one goes through draw_loop and key_loop,
        // which is the code `meshtor play` actually runs, so the plumbing is covered too.
        let (h, h_in, c, c_in) = pair(71, 72);
        let host = Host::new(Arc::clone(&h), 6);
        host.run(h_in);

        let me = Arc::new(Player::new(Arc::clone(&c), h.addr()));
        let paper = Paper::default();
        let seen = Arc::clone(&paper.0);
        let screen = Arc::new(Mutex::new(Display::new(paper)));
        let drawer = Arc::clone(&me);
        let drawn = Arc::clone(&screen);
        let drawing = std::thread::spawn(move || drawer.draw_loop(c_in, &drawn));

        me.join("scribe", Class::Warlock).unwrap();
        // Keystrokes as a terminal would deliver them: one read, several bytes.
        let (keys_tx, keys_rx) = std::sync::mpsc::channel::<Vec<u8>>();
        let keyer = Arc::clone(&me);
        let typing = Arc::clone(&screen);
        std::thread::spawn(move || {
            let _ = keyer.key_loop(ChunkReader(keys_rx), &typing);
        });
        std::thread::sleep(Duration::from_millis(300));
        keys_tx.send(b"t".to_vec()).unwrap();
        keys_tx.send(b"hello reach".to_vec()).unwrap();
        keys_tx.send(b"\r".to_vec()).unwrap();

        let deadline = Instant::now() + Duration::from_secs(10);
        while Instant::now() < deadline {
            if String::from_utf8_lossy(&seen.lock().unwrap()).contains("hello reach") {
                break;
            }
            std::thread::sleep(Duration::from_millis(100));
        }
        let text = String::from_utf8_lossy(&seen.lock().unwrap()).to_string();
        assert!(text.contains("scribe"), "the client never drew the player: {text:?}");
        assert!(text.contains("hello reach"), "chat never came back down: {text:?}");

        // Quitting must tear the session down from the host's side too.
        keys_tx.send(b"q".to_vec()).unwrap();
        let ended = drawing.join().unwrap();
        assert!(ended.is_ok(), "the draw loop must end cleanly on goodbye");
        assert_eq!(host.players(), 0);
    }

    /// A `Read` that hands over one queued chunk per call, the way a terminal hands over one
    /// keystroke per read rather than a stream that can be sliced anywhere.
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

    /// A host and a client wired together by hand, so a test decides exactly which frames and
    /// which keystrokes cross and in which order -- including the orders a network produces and
    /// a happy path never does.
    struct Wire {
        world: crate::game::World,
        id: u64,
        painter: Painter,
        /// The frame the host last handed its painter: by definition what it believes the client
        /// is showing.
        sent: term::Screen,
        client: Display<Paper>,
        /// Everything the client wrote to its terminal, replayed. This is the actual glass.
        glass: term::Mirror,
        ink: Arc<Mutex<Vec<u8>>>,
        /// Everything drained into `glass`, kept so a test can also weigh what was written.
        wrote: Vec<u8>,
    }

    impl Wire {
        fn new() -> Wire {
            let (world, id) = crate::game::arena();
            let paper = Paper::default();
            let ink = Arc::clone(&paper.0);
            let mut w = Wire {
                world,
                id,
                painter: Painter::new(),
                sent: term::Screen::new(SCREEN_W, SCREEN_H),
                client: Display::new(paper),
                glass: term::Mirror::new(SCREEN_W, SCREEN_H),
                ink,
                wrote: Vec::new(),
            };
            w.frame();
            w
        }

        /// The host renders and ships whatever changed, exactly as `flush` does.
        fn frame(&mut self) {
            let screen = self.world.render(self.id);
            let bytes = self.painter.frame(&screen, false);
            self.sent = screen;
            if !bytes.is_empty() {
                self.client.host_frame(&bytes).unwrap();
            }
            self.check();
        }

        /// The player types. The bytes reach the client's echo; whether they reach the host is
        /// the caller's business, which is how a lost keystroke is staged.
        fn press(&mut self, bytes: &[u8]) {
            self.client.echo(bytes).unwrap();
            self.check();
        }

        /// The host receives those same bytes.
        fn deliver(&mut self, bytes: &[u8]) {
            let mut buf = bytes.to_vec();
            for k in term::parse(&mut buf) {
                self.world.act(self.id, k);
            }
        }

        fn typed(&mut self, bytes: &[u8]) {
            self.press(bytes);
            self.deliver(bytes);
        }

        fn shown(&mut self) -> term::Screen {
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
            assert_eq!(self.shown(), want, "the terminal is not showing what the client composed");
        }

        fn glyph(&self) -> (usize, usize) {
            crate::game::glyph_at(&self.sent).unwrap()
        }
    }

    #[test]
    fn the_client_may_draw_all_it_likes_without_desynchronising_the_host_diff() {
        // THE crux. The host's diff is computed against a frame it assumes the client is
        // showing; the client shows something else on purpose. `check` asserts after every event
        // that the host's belief still matches the client's mirror, and that the glass matches
        // the client's own composition -- so both halves stay exact while they disagree.
        let mut w = Wire::new();
        for step in 0..6 {
            w.press(b"\x1b[C"); // guessed, unanswered
            w.press(b"\x1b[C"); // and a second one stacked on it
            w.deliver(b"\x1b[C\x1b[C");
            w.frame();
            assert_eq!(w.client.guessing(), 0, "step {step} left a guess outstanding");
        }
        // And a repaint in the middle of an outstanding guess, which is the other way the two
        // could have drifted apart.
        w.press(b"\x1b[C");
        let screen = w.world.render(w.id);
        let bytes = w.painter.frame(&screen, true);
        w.sent = screen;
        w.client.host_frame(&bytes).unwrap();
        w.check();
    }

    #[test]
    fn a_step_reaches_the_glass_before_the_host_has_heard_of_it() {
        // The point of the exercise: the glyph moves now, not in a round trip.
        let mut w = Wire::new();
        let (x, y) = w.glyph();
        w.press(b"\x1b[C");
        assert_eq!(w.client.guessing(), 1);
        let glass = w.shown();
        assert_eq!(crate::game::glyph_at(&glass), Some((x + 1, y)), "the glass did not move");
        assert_eq!(
            crate::game::glyph_at(w.client.model()),
            Some((x, y)),
            "and the host has not been told anything"
        );
    }

    #[test]
    fn showing_a_step_early_costs_a_handful_of_bytes() {
        // A local repaint per keystroke would trade one latency problem for a slower one.
        let mut w = Wire::new();
        w.wrote.clear();
        w.press(b"\x1b[C");
        let n = w.wrote.len();
        assert!(n > 0 && n < 40, "an echoed step wrote {n} bytes");
    }

    #[test]
    fn a_confirmed_step_leaves_no_ghost_behind() {
        let mut w = Wire::new();
        w.press(b"\x1b[C");
        w.deliver(b"\x1b[C");
        w.frame();
        assert_eq!(w.client.guessing(), 0, "the guess was never retired");
        let want = w.client.model().clone();
        assert_eq!(w.shown(), want, "the glass kept a mark the host never sent");
    }

    #[test]
    fn the_host_wins_when_the_client_guessed_wrong() {
        // The client is not wrong about walls -- it reads those off the frame -- but it can be
        // overtaken: something moves the player while a guess is in flight. The authoritative
        // frame must land whole, with the guess dropped rather than composed on top of it.
        let mut w = Wire::new();
        w.press(b"\x1b[C");
        assert_eq!(w.client.guessing(), 1);
        {
            let p = w.world.players.get_mut(&w.id).unwrap();
            p.y += 2; // a shove the client had no way to predict
        }
        w.frame();
        assert_eq!(w.client.guessing(), 0, "a contradicted guess must not survive");
        let want = w.client.model().clone();
        assert_eq!(w.shown(), want, "the glass must be the host's frame exactly");
    }

    #[test]
    fn a_keystroke_lost_in_flight_is_forgotten_on_an_idle_session() {
        // Nothing ever contradicts a key the host never received, so only the clock retires it.
        let mut w = Wire::new();
        w.press(b"\x1b[C");
        let truth = w.client.model().clone();
        w.client.expire().unwrap();
        assert_eq!(w.client.guessing(), 1, "a fresh guess must not be thrown away");
        w.client.age();
        w.client.expire().unwrap();
        assert_eq!(w.client.guessing(), 0);
        assert_eq!(w.shown(), truth, "the glass must fall back to what the host last said");
    }

    #[test]
    fn a_lost_keystroke_is_forgotten_even_while_frames_keep_arriving() {
        // The idle path never runs on a busy floor: frames arrive faster than it wakes. The
        // ageing has to happen on the frame path too or a crowded room would hold a stale glyph
        // for the rest of the session.
        let mut w = Wire::new();
        w.press(b"\x1b[C");
        w.client.age();
        // A frame that changes something else and leaves the glyph exactly where it was, which
        // is indistinguishable from the keystroke still being in flight.
        w.world.players.get_mut(&w.id).unwrap().hp -= 1;
        w.frame();
        assert_eq!(w.client.guessing(), 0, "the frame path never aged the guess");
        let want = w.client.model().clone();
        assert_eq!(w.shown(), want);
    }

    #[test]
    fn chat_is_typed_and_never_walked() {
        // 'd' walks east in the dungeon and types a letter in chat, and only the host's own
        // prompt says which mode the player is in.
        let mut w = Wire::new();
        w.typed(b"t");
        w.frame();
        assert!(w.world.players[&w.id].chatting, "the host must have opened chat");
        w.press(b"dawn");
        assert_eq!(w.client.guessing(), 0, "chat letters must never move the glyph");
        let want = w.client.model().clone();
        assert_eq!(w.shown(), want);
    }

    #[test]
    fn nothing_is_guessed_before_the_host_has_said_anything() {
        // An empty mirror is not a frame, and guessing against it would invent a dungeon.
        let paper = Paper::default();
        let ink = Arc::clone(&paper.0);
        let mut d = Display::new(paper);
        d.echo(b"\x1b[C").unwrap();
        assert_eq!(d.guessing(), 0);
        assert!(ink.lock().unwrap().is_empty(), "nothing may be painted before the first frame");
    }

    #[test]
    fn the_guess_will_not_run_far_ahead_of_the_host() {
        // A player mashing a direction against a dead link must not walk the glyph off across a
        // map the host has never agreed to.
        let mut w = Wire::new();
        w.press(b"\x1b[C\x1b[C\x1b[C\x1b[C\x1b[C\x1b[C\x1b[C\x1b[C");
        assert_eq!(w.client.guessing(), GUESS_DEPTH, "the chain must stop at its depth");
    }

    #[test]
    fn a_redraw_drops_the_guesses_and_rewrites_the_screen() {
        // ^L is the player saying the terminal is wrong. Redrawing a guess would be answering
        // that with the same guess.
        let mut w = Wire::new();
        w.press(b"\x1b[C");
        w.wrote.clear();
        w.press(b"\x0c");
        assert_eq!(w.client.guessing(), 0);
        assert!(w.wrote.starts_with(b"\x1b[0m\x1b[2J"), "^L must clear and rewrite, not diff");
        let want = w.client.model().clone();
        assert_eq!(w.shown(), want);
    }

    #[test]
    fn an_idle_session_costs_no_bytes() {
        // A tick with nobody doing anything must not repaint, or the mesh carries a frame every
        // 700 ms per player for nothing.
        let (h, h_in, c, c_in) = pair(69, 70);
        let host = Host::new(Arc::clone(&h), 5);
        host.run(h_in);
        Player::new(Arc::clone(&c), h.addr()).join("statue", Class::Warrior).unwrap();
        while c_in.recv_timeout(Duration::from_millis(900)).is_ok() {}

        let mut bytes = 0usize;
        let deadline = Instant::now() + TICK * 3;
        while Instant::now() < deadline {
            if let Ok(pkt) = c_in.recv_timeout(Duration::from_millis(200)) {
                if let Some((OP_FRAME, data)) = decode(&pkt[IPV6_HEADER_LEN..]) {
                    bytes += data.len();
                }
            }
        }
        assert_eq!(bytes, 0, "an idle player was sent {bytes} bytes over three ticks");
    }
}
