use meshtor::{
    game::{Class, World},
    term::{self, Key, Painter},
    tty,
};
use std::{
    io::{self, Read, Write},
    sync::mpsc,
    time::Duration,
};
fn main() {
    let Some(_raw) = tty::Raw::enter() else {
        eprintln!("Open games in a terminal.");
        return;
    };
    let mut w = World::new(rand_core::RngCore::next_u64(&mut rand_core::OsRng));
    let id = w.join("Traveler", Class::Warrior);
    let (tx, rx) = mpsc::sync_channel(12);
    std::thread::spawn(move || {
        let mut input = std::io::stdin().lock();
        let mut buf = [0u8; 64];
        let mut pending = Vec::new();
        while let Ok(n) = input.read(&mut buf) {
            if n == 0 {
                break;
            }
            pending.extend(&buf[..n]);
            for key in term::parse(&mut pending) {
                if tx.send(key).is_err() {
                    return;
                }
            }
        }
    });
    let mut paint = Painter::local();
    let mut out = io::stdout().lock();
    let _ = out.write_all(b"\x1b[?1049h\x1b[?25l\x1b[2J");
    let mut last = std::time::Instant::now();
    loop {
        if last.elapsed() >= Duration::from_millis(300) {
            w.tick();
            last = std::time::Instant::now();
        }
        let frame = paint.frame(&w.render(id), false);
        if out.write_all(&frame).and_then(|_| out.flush()).is_err() {
            break;
        }
        match rx.recv_timeout(Duration::from_millis(90)) {
            Ok(Key::Quit | Key::Char('q')) | Err(mpsc::RecvTimeoutError::Disconnected) => break,
            Ok(k) => {
                w.act(id, k);
            }
            _ => {}
        }
    }
    let _ = out.write_all(b"\x1b[0m\x1b[?25h\x1b[?1049l");
}
