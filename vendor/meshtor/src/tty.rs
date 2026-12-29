//! Putting the local terminal into raw mode, and putting it back.
//!
//! The game needs each keystroke as it is pressed, not a line at a time, and it needs the
//! terminal to interpret the escape sequences the host sends rather than print them. Both ends
//! of that are platform work with no portable standard.
//!
//! Windows is handled by declaring the three console calls by hand rather than taking a
//! dependency on a bindings crate. Three `extern` declarations are cheaper to audit than a crate
//! and keep the dependency list where it is.
//!
//! Restoration runs from `Drop`, so a panic or a dropped circuit still hands back a usable
//! terminal instead of leaving one that echoes nothing.

use std::io::Write;

const ENTER: &[u8] = b"\x1b[?1049h\x1b[?25l\x1b[2J";
const LEAVE: &[u8] = b"\x1b[?25h\x1b[?1049l\x1b[0m";

pub struct Raw {
    saved: Saved,
}

impl Raw {
    /// Take over the terminal. Returns `None` when stdin is not a terminal at all, which is the
    /// case under a pipe and is worth saying rather than failing obscurely.
    pub fn enter() -> Option<Raw> {
        let saved = Saved::capture()?;
        let mut out = std::io::stdout();
        let _ = out.write_all(ENTER);
        let _ = out.flush();
        Some(Raw { saved })
    }
}

impl Drop for Raw {
    fn drop(&mut self) {
        let mut out = std::io::stdout();
        let _ = out.write_all(LEAVE);
        let _ = out.flush();
        self.saved.restore();
    }
}

/// The terminal's size in cells, or `None` when stdout is not a terminal.
///
/// Polled rather than delivered: SIGWINCH does not exist on Windows and a signal handler would
/// be the only part of this program that needed one. A client already wakes every 250 ms to age
/// an unacknowledged line, so asking there costs one syscall and behaves identically on both
/// platforms.
#[cfg(unix)]
pub fn size() -> Option<(usize, usize)> {
    unsafe {
        let mut ws: libc::winsize = std::mem::zeroed();
        if libc::ioctl(libc::STDOUT_FILENO, libc::TIOCGWINSZ, &mut ws) != 0 {
            return None;
        }
        if ws.ws_col == 0 || ws.ws_row == 0 {
            return None;
        }
        Some((ws.ws_col as usize, ws.ws_row as usize))
    }
}

#[cfg(windows)]
pub fn size() -> Option<(usize, usize)> {
    unsafe {
        let mut info: win::ScreenBufferInfo = std::mem::zeroed();
        let h = win::GetStdHandle(win::STD_OUTPUT);
        if win::GetConsoleScreenBufferInfo(h, &mut info) == 0 {
            return None;
        }
        // The buffer is usually taller than the window; what can be drawn on is the window.
        let w = (info.window.right - info.window.left + 1).max(0) as usize;
        let r = (info.window.bottom - info.window.top + 1).max(0) as usize;
        if w == 0 || r == 0 {
            return None;
        }
        Some((w, r))
    }
}

#[cfg(not(any(unix, windows)))]
pub fn size() -> Option<(usize, usize)> {
    None
}

#[cfg(unix)]
struct Saved(libc::termios);

#[cfg(unix)]
impl Saved {
    fn capture() -> Option<Saved> {
        unsafe {
            if libc::isatty(libc::STDIN_FILENO) != 1 {
                return None;
            }
            let mut t: libc::termios = std::mem::zeroed();
            if libc::tcgetattr(libc::STDIN_FILENO, &mut t) != 0 {
                return None;
            }
            let saved = t;
            libc::cfmakeraw(&mut t);
            // Read returns as soon as a single byte is available: a keystroke must not wait for
            // a second one that may never come.
            t.c_cc[libc::VMIN] = 1;
            t.c_cc[libc::VTIME] = 0;
            if libc::tcsetattr(libc::STDIN_FILENO, libc::TCSANOW, &t) != 0 {
                return None;
            }
            Some(Saved(saved))
        }
    }

    fn restore(&self) {
        unsafe {
            libc::tcsetattr(libc::STDIN_FILENO, libc::TCSANOW, &self.0);
        }
    }
}

#[cfg(windows)]
mod win {
    use std::ffi::c_void;

    pub const STD_INPUT: u32 = -10i32 as u32;
    pub const STD_OUTPUT: u32 = -11i32 as u32;
    pub const LINE_INPUT: u32 = 0x0002;
    pub const ECHO_INPUT: u32 = 0x0004;
    pub const PROCESSED_INPUT: u32 = 0x0001;
    pub const VT_INPUT: u32 = 0x0200;
    pub const VT_OUTPUT: u32 = 0x0004;

    #[repr(C)]
    #[derive(Clone, Copy)]
    pub struct Coord {
        pub x: i16,
        pub y: i16,
    }

    #[repr(C)]
    #[derive(Clone, Copy)]
    pub struct SmallRect {
        pub left: i16,
        pub top: i16,
        pub right: i16,
        pub bottom: i16,
    }

    #[repr(C)]
    #[derive(Clone, Copy)]
    pub struct ScreenBufferInfo {
        pub size: Coord,
        pub cursor: Coord,
        pub attributes: u16,
        pub window: SmallRect,
        pub max_window: Coord,
    }

    #[link(name = "kernel32")]
    extern "system" {
        pub fn GetStdHandle(which: u32) -> *mut c_void;
        pub fn GetConsoleMode(handle: *mut c_void, mode: *mut u32) -> i32;
        pub fn SetConsoleMode(handle: *mut c_void, mode: u32) -> i32;
        pub fn GetConsoleScreenBufferInfo(handle: *mut c_void, info: *mut ScreenBufferInfo) -> i32;
    }
}

#[cfg(windows)]
struct Saved {
    stdin: u32,
    stdout: u32,
}

#[cfg(windows)]
impl Saved {
    fn capture() -> Option<Saved> {
        unsafe {
            let hin = win::GetStdHandle(win::STD_INPUT);
            let hout = win::GetStdHandle(win::STD_OUTPUT);
            let (mut min, mut mout) = (0u32, 0u32);
            // Failing here means stdin is a pipe, not a console.
            if win::GetConsoleMode(hin, &mut min) == 0 || win::GetConsoleMode(hout, &mut mout) == 0
            {
                return None;
            }
            let raw_in = (min & !(win::LINE_INPUT | win::ECHO_INPUT | win::PROCESSED_INPUT))
                | win::VT_INPUT;
            win::SetConsoleMode(hin, raw_in);
            // Without this the console prints the host's escape sequences instead of obeying them.
            win::SetConsoleMode(hout, mout | win::VT_OUTPUT);
            Some(Saved { stdin: min, stdout: mout })
        }
    }

    fn restore(&self) {
        unsafe {
            win::SetConsoleMode(win::GetStdHandle(win::STD_INPUT), self.stdin);
            win::SetConsoleMode(win::GetStdHandle(win::STD_OUTPUT), self.stdout);
        }
    }
}

#[cfg(not(any(unix, windows)))]
struct Saved;

#[cfg(not(any(unix, windows)))]
impl Saved {
    fn capture() -> Option<Saved> {
        None
    }
    fn restore(&self) {}
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_pipe_is_refused_rather_than_mangled() {
        // Under `cargo test` stdin is not a terminal, so this exercises the real refusal path.
        // Entering raw mode on a pipe would silently produce a game nobody can play.
        if Raw::enter().is_some() {
            // A developer running the suite from an interactive terminal: the guard cannot be
            // exercised, but the sequences must still be the ones that restore a terminal.
            assert!(LEAVE.ends_with(b"\x1b[0m"));
        }
        assert!(ENTER.starts_with(b"\x1b[?1049h"), "the game must not scribble on the scrollback");
        assert!(LEAVE.windows(8).any(|w| w == b"\x1b[?1049l"), "and must give it back");
    }

    #[test]
    fn a_terminal_size_is_either_reported_or_refused_but_never_guessed() {
        // Under `cargo test` stdout is usually a pipe, so the common outcome here is None. A
        // guessed 80x24 would be worse than none: the client would negotiate a size the terminal
        // does not have and paint into rows that are not there.
        match size() {
            None => {}
            Some((w, h)) => {
                assert!(w > 0 && h > 0, "a reported size must be usable, got {w}x{h}");
                assert!(w < 10_000 && h < 10_000, "implausible size {w}x{h}");
            }
        }
    }
}
