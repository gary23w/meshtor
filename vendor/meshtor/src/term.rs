//! A terminal the host draws into, and ships as a diff.
//!
//! Repainting a whole 78x26 frame costs several kilobytes of escape sequences. Over a six-hop
//! rendezvous circuit that is the difference between a game and a slideshow, so the host keeps
//! the last frame it sent and emits only the cells that changed. A step through a corridor is
//! then tens of bytes rather than thousands.
//!
//! The diff is stateful, which means it assumes the far end received every byte in order. The
//! mesh delivers a stream in order, but the host cannot prove a frame arrived, and one lost
//! frame would desynchronise the display for good. Two escapes bound that: a full repaint every
//! `REPAINT_INTERVAL` frames, and ^L to force one immediately.

/// Colour in the low nibble, attributes above it. One byte per cell keeps a frame's worth of
/// style comparisons cheap and the diff exact.
pub type Style = u8;

pub const PLAIN: Style = 0;
pub const RED: Style = 1;
pub const GREEN: Style = 2;
pub const YELLOW: Style = 3;
pub const BLUE: Style = 4;
pub const MAGENTA: Style = 5;
pub const CYAN: Style = 6;
pub const WHITE: Style = 7;
pub const BOLD: Style = 1 << 4;
pub const DIM: Style = 1 << 5;
/// Swap foreground and background. The alternate screen hides the hardware cursor, so a client
/// that draws its own input line has to draw its own caret too, and a reversed cell is the only
/// way to show one that does not hide the character underneath it.
pub const REVERSE: Style = 1 << 6;

const COLOUR: Style = 0x0f;

/// How often the host repaints everything regardless of the diff. Bounds how long a display can
/// stay corrupted if a frame is ever lost, at the cost of one full frame every few seconds.
const REPAINT_INTERVAL: u32 = 60;

fn sgr(style: Style, out: &mut Vec<u8>) {
    // Always rebuilt from a reset, so a run's appearance never depends on what preceded it.
    out.extend_from_slice(b"\x1b[0");
    if style & BOLD != 0 {
        out.extend_from_slice(b";1");
    }
    if style & DIM != 0 {
        out.extend_from_slice(b";2");
    }
    if style & REVERSE != 0 {
        out.extend_from_slice(b";7");
    }
    let c = style & COLOUR;
    if c != 0 {
        out.extend_from_slice(b";3");
        out.push(b'0' + c);
    }
    out.push(b'm');
}

fn goto(x: usize, y: usize, out: &mut Vec<u8>) {
    out.extend_from_slice(b"\x1b[");
    out.extend_from_slice((y + 1).to_string().as_bytes());
    out.push(b';');
    out.extend_from_slice((x + 1).to_string().as_bytes());
    out.push(b'H');
}

#[derive(Clone, PartialEq, Eq)]
pub struct Screen {
    pub w: usize,
    pub h: usize,
    cells: Vec<(char, Style)>,
}

impl Screen {
    pub fn new(w: usize, h: usize) -> Screen {
        Screen { w, h, cells: vec![(' ', PLAIN); w * h] }
    }

    pub fn get(&self, x: usize, y: usize) -> (char, Style) {
        self.cells[y * self.w + x]
    }

    pub fn put(&mut self, x: usize, y: usize, ch: char, style: Style) {
        if x < self.w && y < self.h {
            self.cells[y * self.w + x] = (ch, style);
        }
    }

    /// Lay a string out from `x`, honouring any SGR sequences inside it so callers can keep
    /// formatting text the natural way. Anything that is not `ESC [ ... m` is dropped rather
    /// than printed: a name arriving from the network must never reach the screen as a control
    /// sequence.
    pub fn write(&mut self, x: usize, y: usize, s: &str, base: Style) -> usize {
        let mut cx = x;
        let mut style = base;
        let mut it = s.chars().peekable();
        while let Some(c) = it.next() {
            if c == '\x1b' {
                if it.peek() == Some(&'[') {
                    it.next();
                    let mut code = String::new();
                    let mut done = false;
                    for c2 in it.by_ref() {
                        if c2.is_ascii_digit() || c2 == ';' {
                            code.push(c2);
                        } else {
                            done = c2 == 'm';
                            break;
                        }
                    }
                    if done {
                        style = apply_sgr(style, base, &code);
                    }
                }
                continue;
            }
            if c.is_control() || cx >= self.w {
                continue;
            }
            self.put(cx, y, c, style);
            cx += 1;
        }
        cx - x
    }

    pub fn fill(&mut self, y: usize, ch: char, style: Style) {
        for x in 0..self.w {
            self.put(x, y, ch, style);
        }
    }

    pub fn clear(&mut self) {
        for c in self.cells.iter_mut() {
            *c = (' ', PLAIN);
        }
    }

    pub fn row(&self, y: usize) -> String {
        (0..self.w).map(|x| self.get(x, y).0).collect()
    }
}

/// Rows as text. A failed comparison between two frames is unreadable as a cell vector and
/// obvious as a picture.
impl std::fmt::Debug for Screen {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        writeln!(f, "{}x{}", self.w, self.h)?;
        for y in 0..self.h {
            writeln!(f, "|{}|", self.row(y))?;
        }
        Ok(())
    }
}

fn apply_sgr(mut style: Style, base: Style, code: &str) -> Style {
    for part in code.split(';') {
        match part.parse::<u8>() {
            Ok(0) => style = base,
            Ok(1) => style |= BOLD,
            Ok(2) => style |= DIM,
            Ok(7) => style |= REVERSE,
            Ok(n @ 31..=37) => style = (style & !COLOUR) | (n - 30),
            _ => {}
        }
    }
    style
}

/// Holds the frame the far end is believed to be showing.
pub struct Painter {
    last: Option<Screen>,
    frames: u32,
    periodic: bool,
}

impl Default for Painter {
    fn default() -> Self {
        Painter::new()
    }
}

impl Painter {
    pub fn new() -> Painter {
        Painter { last: None, frames: 0, periodic: true }
    }

    /// A painter whose far end is a file descriptor rather than a mesh. The periodic repaint
    /// exists to bound how long a *lost* frame can corrupt a display; nothing is lost on the way
    /// to a local terminal, so paying for it there would only make the screen blink.
    pub fn local() -> Painter {
        Painter { last: None, frames: 0, periodic: false }
    }

    /// Bytes that turn the far end's display into `next`. Empty when nothing changed, which is
    /// the common case on a tick where no player did anything.
    pub fn frame(&mut self, next: &Screen, force: bool) -> Vec<u8> {
        let stale = match &self.last {
            Some(p) => p.w != next.w || p.h != next.h,
            None => true,
        };
        let full = force || stale || (self.periodic && self.frames % REPAINT_INTERVAL == 0);
        self.frames = self.frames.wrapping_add(1);

        let mut out = Vec::new();
        if full {
            out.extend_from_slice(b"\x1b[0m\x1b[2J");
        }
        // Nothing has been positioned or styled yet, so the first cell always emits both.
        let mut cursor: Option<(usize, usize)> = None;
        let mut style: Option<Style> = None;

        for y in 0..next.h {
            for x in 0..next.w {
                let cell = next.get(x, y);
                if !full {
                    if let Some(prev) = &self.last {
                        if prev.get(x, y) == cell {
                            continue;
                        }
                    }
                }
                if full && cell == (' ', PLAIN) {
                    continue; // the clear already produced this
                }
                if cursor != Some((x, y)) {
                    goto(x, y, &mut out);
                }
                if style != Some(cell.1) {
                    sgr(cell.1, &mut out);
                    style = Some(cell.1);
                }
                let mut buf = [0u8; 4];
                out.extend_from_slice(cell.0.encode_utf8(&mut buf).as_bytes());
                // Whether a terminal wraps after the last column is not worth betting on.
                cursor = if x + 1 < next.w { Some((x + 1, y)) } else { None };
            }
        }
        if !out.is_empty() {
            out.extend_from_slice(b"\x1b[0m");
        }
        self.last = Some(next.clone());
        out
    }

    /// Forget what the far end is showing, so the next frame is sent whole.
    pub fn reset(&mut self) {
        self.last = None;
    }
}

/// The frame a `Painter`'s bytes produce, rebuilt at the far end.
///
/// The host's diff is computed against what it believes the client is showing. A client that
/// blits those bytes to its terminal and then draws one cell of its own has broken that belief:
/// the next diff will not mention the cell, so the client's own mark survives until the periodic
/// repaint. Keeping the host's frame here instead, and painting the terminal from a separate
/// local `Painter`, means the host's belief stays exactly right however much the client draws.
///
/// Only the language `Painter` emits is modelled -- absolute positioning, a reset-and-rebuild
/// SGR, a clear, and printable text. Anything else sets `sure` false, which is the signal to
/// stop trusting the mirror until the next full repaint restores it.
pub struct Mirror {
    screen: Screen,
    /// A frame is split across packets at any byte, so an escape sequence or a multi-byte
    /// character can arrive in halves.
    tail: Vec<u8>,
    x: usize,
    y: usize,
    style: Style,
    sure: bool,
}

/// Past this a sequence is not one of ours and the leading ESC is junk worth dropping, the same
/// bound `parse` puts on input.
const MAX_CSI: usize = 16;

enum Csi {
    Need,
    Junk,
    Seq { params: String, end: u8, len: usize },
}

fn csi(s: &[u8]) -> Csi {
    if s.len() < 2 {
        return Csi::Need;
    }
    if s[1] != b'[' {
        return Csi::Junk;
    }
    let mut p = String::new();
    for (k, &c) in s.iter().enumerate().skip(2) {
        if c.is_ascii_digit() || c == b';' {
            if p.len() >= MAX_CSI {
                return Csi::Junk;
            }
            p.push(c as char);
            continue;
        }
        if c.is_ascii_alphabetic() {
            return Csi::Seq { params: p, end: c, len: k + 1 };
        }
        return Csi::Junk;
    }
    if s.len() > MAX_CSI {
        Csi::Junk
    } else {
        Csi::Need
    }
}

fn utf8_len(b: u8) -> usize {
    match b {
        0x00..=0x7f => 1,
        0xc0..=0xdf => 2,
        0xe0..=0xef => 3,
        0xf0..=0xf7 => 4,
        _ => 0,
    }
}

impl Mirror {
    pub fn new(w: usize, h: usize) -> Mirror {
        Mirror { screen: Screen::new(w, h), tail: Vec::new(), x: 0, y: 0, style: PLAIN, sure: false }
    }

    pub fn screen(&self) -> &Screen {
        &self.screen
    }

    /// False when the stream held something this parser does not model, so the mirror may differ
    /// from the far end until a full repaint puts it right.
    pub fn sure(&self) -> bool {
        self.sure
    }

    /// Apply `bytes`. Returns true when they contained a full repaint, which makes the mirror
    /// exact whatever came before it.
    pub fn feed(&mut self, bytes: &[u8]) -> bool {
        self.tail.extend_from_slice(bytes);
        let buf = std::mem::take(&mut self.tail);
        let mut i = 0;
        let mut cleared = false;
        while i < buf.len() {
            let b = buf[i];
            if b == 0x1b {
                match csi(&buf[i..]) {
                    Csi::Need => break,
                    Csi::Junk => {
                        self.sure = false;
                        i += 1;
                    }
                    Csi::Seq { params, end, len } => {
                        match end {
                            b'H' => {
                                let mut it = params.split(';');
                                let row = it.next().and_then(|v| v.parse::<usize>().ok());
                                let col = it.next().and_then(|v| v.parse::<usize>().ok());
                                self.y = row.unwrap_or(1).saturating_sub(1);
                                self.x = col.unwrap_or(1).saturating_sub(1);
                            }
                            b'm' => self.style = apply_sgr(PLAIN, PLAIN, &params),
                            b'J' if params == "2" => {
                                self.screen.clear();
                                self.sure = true;
                                cleared = true;
                            }
                            _ => self.sure = false,
                        }
                        i += len;
                    }
                }
                continue;
            }
            let n = utf8_len(b);
            if n == 0 {
                self.sure = false;
                i += 1;
                continue;
            }
            if i + n > buf.len() {
                break;
            }
            match std::str::from_utf8(&buf[i..i + n]).ok().and_then(|s| s.chars().next()) {
                Some(c) if !c.is_control() => {
                    self.screen.put(self.x, self.y, c, self.style);
                    // No wrap: `Painter` re-positions after the last column rather than betting
                    // on what a terminal does there.
                    self.x = (self.x + 1).min(self.screen.w);
                }
                _ => self.sure = false,
            }
            i += n;
        }
        self.tail = buf[i..].to_vec();
        cleared
    }
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Key {
    Up,
    Down,
    Left,
    Right,
    Enter,
    Backspace,
    Tab,
    Redraw,
    /// ^R. `Redraw` says "the terminal is wrong"; this says "what you are showing me is stale".
    Refresh,
    Quit,
    Char(char),
}

/// Longest sequence worth waiting for. Past this the leading ESC is junk and dropping it lets
/// the stream resynchronise instead of swallowing everything after it.
const MAX_SEQ: usize = 8;

/// Pull whatever complete keys are in `buf`, leaving a partial escape sequence for the next
/// read. A sequence split across two mesh packets is normal, not an error.
pub fn parse(buf: &mut Vec<u8>) -> Vec<Key> {
    let mut keys = Vec::new();
    let mut i = 0;
    while i < buf.len() {
        let b = buf[i];
        if b == 0x1b {
            let rest = &buf[i..];
            if rest.len() < 2 {
                break;
            }
            if rest[1] != b'[' && rest[1] != b'O' {
                i += 1; // a bare ESC, not the start of anything we read
                continue;
            }
            let mut end = None;
            for (k, &c) in rest.iter().enumerate().skip(2) {
                if c.is_ascii_alphabetic() || c == b'~' {
                    end = Some(k);
                    break;
                }
                if k >= MAX_SEQ {
                    break;
                }
            }
            let Some(end) = end else {
                if rest.len() > MAX_SEQ {
                    i += 1;
                    continue;
                }
                break;
            };
            match rest[end] {
                b'A' => keys.push(Key::Up),
                b'B' => keys.push(Key::Down),
                b'C' => keys.push(Key::Right),
                b'D' => keys.push(Key::Left),
                _ => {}
            }
            i += end + 1;
            continue;
        }
        match b {
            b'\r' | b'\n' => keys.push(Key::Enter),
            0x7f | 0x08 => keys.push(Key::Backspace),
            b'\t' => keys.push(Key::Tab),
            0x0c => keys.push(Key::Redraw),
            0x12 => keys.push(Key::Refresh),
            0x03 | 0x04 => keys.push(Key::Quit),
            0x20..=0x7e => keys.push(Key::Char(b as char)),
            _ => {}
        }
        i += 1;
    }
    buf.drain(..i);
    keys
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn an_unchanged_frame_costs_nothing() {
        let mut p = Painter::new();
        let s = Screen::new(20, 4);
        assert!(!p.frame(&s, false).is_empty(), "the first frame must paint");
        assert!(p.frame(&s, false).is_empty(), "an identical frame must send zero bytes");
    }

    #[test]
    fn one_moved_glyph_costs_a_handful_of_bytes() {
        // The whole reason this module exists: a step must not cost a repaint. Measured against
        // a map-shaped frame, since a blank one is cheap to repaint anyway.
        let mut p = Painter::new();
        let mut s = Screen::new(78, 26);
        for y in 0..26 {
            for x in 0..78 {
                s.put(x, y, if (x + y) % 7 == 0 { '#' } else { '.' }, PLAIN);
            }
        }
        s.put(10, 10, '@', PLAIN);
        let repaint = p.frame(&s, false);

        s.put(10, 10, '.', PLAIN);
        s.put(11, 10, '@', PLAIN);
        let step = p.frame(&s, false);

        assert!(step.len() < 40, "a step cost {} bytes: {:?}", step.len(), step);
        assert!(
            step.len() * 20 < repaint.len(),
            "a step ({} bytes) must be far cheaper than a repaint ({} bytes)",
            step.len(),
            repaint.len()
        );
    }

    #[test]
    fn a_forced_frame_repaints_everything() {
        let mut p = Painter::new();
        let mut s = Screen::new(30, 5);
        s.put(1, 1, 'x', RED);
        p.frame(&s, false);
        let forced = p.frame(&s, true);
        assert!(forced.starts_with(b"\x1b[0m\x1b[2J"), "a forced frame must clear first");
        assert!(forced.windows(1).any(|w| w == b"x"), "and redraw the content");
    }

    #[test]
    fn the_periodic_repaint_bounds_how_long_corruption_lasts() {
        // A dropped frame desynchronises a diff permanently, so it must not be permanent.
        let mut p = Painter::new();
        let mut s = Screen::new(20, 4);
        s.put(0, 0, 'a', PLAIN);
        let mut repaints = 0;
        for i in 0..REPAINT_INTERVAL * 2 {
            s.put(1, 0, if i % 2 == 0 { 'b' } else { 'c' }, PLAIN);
            if p.frame(&s, false).starts_with(b"\x1b[0m\x1b[2J") {
                repaints += 1;
            }
        }
        assert_eq!(repaints, 2, "one repaint per interval, no more and no fewer");
    }

    #[test]
    fn styles_are_emitted_once_per_run() {
        let mut p = Painter::new();
        let mut s = Screen::new(10, 1);
        for x in 0..5 {
            s.put(x, 0, '#', RED);
        }
        let out = p.frame(&s, false);
        let n = out.windows(5).filter(|w| *w == b"\x1b[0;3").count();
        assert_eq!(n, 1, "five same-styled cells must not restate the colour five times");
    }

    #[test]
    fn a_hostile_string_cannot_reach_the_screen_as_control_bytes() {
        // Names and chat come from other players, so this is the boundary that matters.
        let mut s = Screen::new(40, 1);
        s.write(0, 0, "ok\x1b[2J\x07\x1b]0;title\x07bad", PLAIN);
        let shown: String = (0..40).map(|x| s.get(x, 0).0).collect();
        assert!(!shown.contains('\x1b') && !shown.contains('\x07'));
        assert!(shown.starts_with("ok"), "printable text survives, got {shown:?}");
    }

    #[test]
    fn write_honours_its_own_colours() {
        let mut s = Screen::new(20, 1);
        s.write(0, 0, "a\x1b[31mb\x1b[0mc", PLAIN);
        assert_eq!(s.get(0, 0), ('a', PLAIN));
        assert_eq!(s.get(1, 0), ('b', RED));
        assert_eq!(s.get(2, 0), ('c', PLAIN));
    }

    /// A frame with enough shape to exercise positioning, styles and long runs.
    fn scene(step: usize) -> Screen {
        let mut s = Screen::new(78, 26);
        for y in 0..26 {
            for x in 0..78 {
                let wall = (x + y * 3 + step) % 11 == 0;
                s.put(x, y, if wall { '#' } else { '.' }, if wall { DIM } else { PLAIN });
            }
        }
        s.write(1, 0, "ryn warrior \x1b[33m120g\x1b[0m depth 3", CYAN | BOLD);
        s.put(10 + step % 30, 12, '@', MAGENTA | BOLD);
        s.write(1, 25, "say: hello there_", CYAN);
        s
    }

    #[test]
    fn a_mirror_rebuilds_exactly_what_the_painter_drew() {
        // The client's guesses are only safe if its copy of the host's frame is exact, so this
        // is the load-bearing property under the whole optimistic echo.
        let mut p = Painter::new();
        let mut m = Mirror::new(78, 26);
        for step in 0..80 {
            let s = scene(step);
            let bytes = p.frame(&s, step == 40);
            m.feed(&bytes);
            assert!(m.sure(), "step {step} left the mirror unsure");
            assert_eq!(m.screen(), &s, "step {step} diverged");
        }
    }

    #[test]
    fn a_mirror_survives_a_stream_split_anywhere() {
        // Frames larger than the link MTU are sent as several packets, and a packet boundary can
        // land inside an escape sequence.
        let mut p = Painter::new();
        let mut m = Mirror::new(78, 26);
        for step in 0..6 {
            let s = scene(step);
            let bytes = p.frame(&s, false);
            for chunk in bytes.chunks(1) {
                m.feed(chunk);
            }
            assert_eq!(m.screen(), &s, "byte-at-a-time delivery diverged at step {step}");
        }
        let mut m2 = Mirror::new(78, 26);
        let mut p2 = Painter::new();
        for step in 0..6 {
            let s = scene(step);
            let bytes = p2.frame(&s, false);
            let cut = bytes.len() / 3;
            m2.feed(&bytes[..cut]);
            m2.feed(&bytes[cut..]);
            assert_eq!(m2.screen(), &s, "a two-packet frame diverged at step {step}");
        }
    }

    #[test]
    fn a_mirror_admits_when_it_stopped_understanding_and_recovers() {
        let mut m = Mirror::new(20, 3);
        m.feed(b"\x1b[0m\x1b[2J\x1b[1;1Hab");
        assert!(m.sure());
        m.feed(b"\x1b[5A");
        assert!(!m.sure(), "an unmodelled sequence must not be reported as understood");
        // The host repaints on a schedule and on ^L, which is what puts a mirror right again.
        let mut p = Painter::new();
        let mut s = Screen::new(20, 3);
        s.write(0, 1, "recovered", RED);
        let bytes = p.frame(&s, true);
        assert!(m.feed(&bytes), "a full repaint must be reported as one");
        assert!(m.sure());
        assert_eq!(m.screen(), &s);
    }

    #[test]
    fn a_local_painter_does_not_repaint_on_a_schedule() {
        // Nothing is lost between the client and its own terminal, so the periodic clear would
        // buy nothing and cost a blink.
        let mut p = Painter::local();
        let mut s = Screen::new(20, 4);
        let mut clears = 0;
        for i in 0..REPAINT_INTERVAL * 3 {
            s.put(1, 0, if i % 2 == 0 { 'b' } else { 'c' }, PLAIN);
            if p.frame(&s, false).starts_with(b"\x1b[0m\x1b[2J") {
                clears += 1;
            }
        }
        assert_eq!(clears, 1, "only the first frame may clear, got {clears}");
        assert!(p.frame(&s, true).starts_with(b"\x1b[0m\x1b[2J"), "but a forced one still must");
    }

    #[test]
    fn reverse_video_survives_a_round_trip_through_the_mirror() {
        // A caret drawn as a reversed cell is only visible if the style reaches the terminal,
        // and only exact if the mirror models it as well as the painter emits it.
        let mut p = Painter::new();
        let mut m = Mirror::new(12, 1);
        let mut s = Screen::new(12, 1);
        s.put(3, 0, 'x', REVERSE);
        let bytes = p.frame(&s, false);
        assert!(
            bytes.windows(2).any(|w| w == b";7"),
            "reverse must reach the wire: {:?}",
            String::from_utf8_lossy(&bytes)
        );
        m.feed(&bytes);
        assert!(m.sure());
        assert_eq!(m.screen(), &s);
    }

    #[test]
    fn keys_decode() {
        let mut b = b"hi\x1b[A\x1b[B\x1b[C\x1b[D\r\x7f\x0c\x03".to_vec();
        assert_eq!(
            parse(&mut b),
            vec![
                Key::Char('h'),
                Key::Char('i'),
                Key::Up,
                Key::Down,
                Key::Right,
                Key::Left,
                Key::Enter,
                Key::Backspace,
                Key::Redraw,
                Key::Quit,
            ]
        );
        assert!(b.is_empty());
    }

    #[test]
    fn a_sequence_split_across_packets_is_not_lost() {
        // Arrow keys arrive in three bytes and the mesh is free to split them anywhere.
        let mut b = b"a\x1b".to_vec();
        assert_eq!(parse(&mut b), vec![Key::Char('a')]);
        assert_eq!(b, b"\x1b", "the incomplete prefix must be kept");
        b.extend_from_slice(b"[C");
        assert_eq!(parse(&mut b), vec![Key::Right]);
        assert!(b.is_empty());
    }

    #[test]
    fn junk_after_an_escape_does_not_wedge_the_stream() {
        let mut b = b"\x1b".to_vec();
        b.extend(std::iter::repeat_n(b'9', MAX_SEQ * 2));
        b.push(b'k');
        let keys = parse(&mut b);
        assert!(keys.contains(&Key::Char('k')), "input must resynchronise, got {keys:?}");
        assert!(b.is_empty());
    }
}
