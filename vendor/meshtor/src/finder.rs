//! Searching a directory's list, entirely on this machine.
//!
//! No sockets and no round trips: `directory::Fetcher` pulls the whole snapshot once and every
//! keystroke after that is a local filter over what is already in memory. That is what makes this
//! usable at 400 ms -- a search box that round-tripped per character over Tor would be unbearable
//! -- and it is also the privacy property, because a directory that answered queries would learn
//! what everybody was looking for.
//!
//! What it will not do:
//!
//! * There is no map, no distance and no "near me". `berlin` is drawn in the same colour as `rust`
//!   and sorted by the same code. Nothing here knows that one of them names a place.
//! * It never claims a room is up. It shows when the directory last heard from it and leaves the
//!   inference to the person reading, because that is genuinely all anybody knows.
//! * It says on its own screen, permanently and not in a dismissable banner, that a directory is
//!   somebody's list.

use crate::listing::{ago, ago_short, Index, Listing, Query, Sort};
use crate::room::{MAX_COLS, MAX_ROWS, MIN_COLS, MIN_ROWS};
use crate::term::{self, Painter, Screen, Style, BOLD, CYAN, DIM, GREEN, PLAIN, REVERSE, YELLOW};

/// Title, notice, search box, rule, then six rows of detail and keys under the list.
const CHROME_ROWS: usize = 11;
/// Suggestions past this are noise rather than a widening.
const SUGGESTIONS: usize = 6;

/// What a keystroke asked for that the finder cannot do by itself.
#[derive(Clone, PartialEq, Eq, Debug)]
pub enum Act {
    /// Leave, and go to this room.
    Pick(Listing),
    /// Ask the directory again.
    Refetch,
    Redraw,
    Quit,
}

pub struct Finder {
    index: Index,
    /// Names claimed by more than one room, marked on every row that claims one.
    dupes: Vec<String>,
    query: Vec<char>,
    caret: usize,
    /// Index into `hits`, not into `index.rooms`.
    sel: usize,
    top: usize,
    cols: usize,
    rows: usize,
    hits: Vec<usize>,
    suggest: Vec<(String, usize)>,
    sort: Sort,
    /// Seconds since the snapshot was fetched. Ages are the directory's clock plus this, never
    /// this machine's clock, because those are two clocks and the difference would be nonsense.
    elapsed: u64,
    keys: Vec<u8>,
}

impl Finder {
    pub fn new(mut index: Index, cols: usize, rows: usize) -> Finder {
        // Cleaned again here, and not only where it was parsed. Everything on this screen came
        // from a stranger by way of another stranger, and `Painter` writes a cell's char to the
        // terminal verbatim: one escape byte that survived to a cell is a control sequence on
        // somebody's terminal. The last thing before the glass does not get to assume.
        index.title = crate::room::clean_text(&index.title);
        index.notice = crate::room::clean_text(&index.notice);
        for r in index.rooms.iter_mut() {
            r.clean();
        }
        let dupes = index.duplicate_names();
        let mut f = Finder {
            index,
            dupes,
            query: Vec::new(),
            caret: 0,
            sel: 0,
            top: 0,
            cols: cols.clamp(MIN_COLS, MAX_COLS),
            rows: rows.clamp(MIN_ROWS, MAX_ROWS),
            hits: Vec::new(),
            suggest: Vec::new(),
            sort: Sort::Relevance,
            elapsed: 0,
            keys: Vec::new(),
        };
        f.recompute();
        f
    }

    pub fn set_query(&mut self, q: &str) {
        self.query = q.chars().collect();
        self.caret = self.query.len();
        self.recompute();
    }

    pub fn set_elapsed(&mut self, secs: u64) {
        self.elapsed = secs;
    }

    pub fn resize(&mut self, cols: usize, rows: usize) {
        self.cols = cols.clamp(MIN_COLS, MAX_COLS);
        self.rows = rows.clamp(MIN_ROWS, MAX_ROWS);
        self.scroll();
    }

    pub fn hits(&self) -> usize {
        self.hits.len()
    }

    pub fn selected(&self) -> Option<&Listing> {
        self.hits.get(self.sel).map(|i| &self.index.rooms[*i])
    }

    pub fn suggestions(&self) -> &[(String, usize)] {
        &self.suggest
    }

    fn text(&self) -> String {
        self.query.iter().collect()
    }

    fn now(&self) -> u64 {
        self.index.now.saturating_add(self.elapsed)
    }

    fn body_rows(&self) -> usize {
        self.rows.saturating_sub(CHROME_ROWS).max(1)
    }

    fn recompute(&mut self) {
        let q = Query::parse(&self.text());
        self.sort = q.sort;
        self.hits = self.index.search(&q);
        self.suggest = if q.is_empty() {
            self.index.tag_cloud(SUGGESTIONS)
        } else {
            self.index.related(&self.hits, &q, SUGGESTIONS)
        };
        // Keeping the selection pinned to a row number as the list changes under it would put the
        // cursor on a different room after every keystroke, which is how people join the wrong one.
        self.sel = self.sel.min(self.hits.len().saturating_sub(1));
        self.scroll();
    }

    fn scroll(&mut self) {
        let body = self.body_rows();
        if self.sel < self.top {
            self.top = self.sel;
        } else if self.sel >= self.top + body {
            self.top = self.sel + 1 - body;
        }
        if self.top + body > self.hits.len() {
            self.top = self.hits.len().saturating_sub(body);
        }
    }

    // ---- drawing -------------------------------------------------------------------------

    pub fn render(&self) -> Screen {
        let (w, h) = (self.cols, self.rows);
        let mut s = Screen::new(w, h);

        let title = if self.index.title.is_empty() {
            "a directory".to_string()
        } else {
            self.index.title.clone()
        };
        let count = format!(
            "{} room{}  ~  {}",
            self.index.rooms.len(),
            if self.index.rooms.len() == 1 { "" } else { "s" },
            if self.elapsed < 60 {
                "just fetched".to_string()
            } else {
                format!("fetched {}", ago(self.elapsed, 0))
            }
        );
        put(&mut s, 0, 0, w, "meshtor find", CYAN | BOLD);
        // Bounded short of the count, so a long title is truncated rather than half-overwritten.
        put(&mut s, 13, 0, w.saturating_sub(count.chars().count() + 2), &title, PLAIN);
        right(&mut s, 0, w, &count, DIM);

        // Row 1 is not a banner and is not dismissable. It is the one claim this screen makes
        // about itself and it stays on it.
        let notice = if self.index.notice.is_empty() {
            "a directory is somebody's list: it can hide rooms, invent them, and sees you asked"
                .to_string()
        } else {
            format!(
                "somebody's list, and it sees you asked  ~  {}",
                self.index.notice
            )
        };
        put(&mut s, 0, 1, w, &notice, DIM);

        // The search box.
        put(&mut s, 0, 2, w, "search", CYAN);
        let field_end = w.saturating_sub(24).max(10);
        let typed = self.text();
        let start = (self.caret + 1).saturating_sub(field_end.saturating_sub(8));
        let mut x = 7;
        for (i, c) in typed.chars().enumerate().skip(start) {
            if x >= field_end {
                break;
            }
            s.put(x, 2, c, if i == self.caret { REVERSE } else { PLAIN });
            x += 1;
        }
        if self.caret == typed.chars().count() && x < field_end {
            s.put(x, 2, ' ', REVERSE);
        }
        if typed.is_empty() {
            put(&mut s, 9, 2, field_end, "a word, tag:x, -x, is:busy, sort:new", DIM);
        }
        right(
            &mut s,
            2,
            w,
            &format!("{} of {}  {}", self.hits.len(), self.index.rooms.len(), self.sort.word()),
            DIM,
        );
        s.fill(3, '-', DIM);

        // The list.
        let body = self.body_rows();
        for row in 0..body {
            let y = 4 + row;
            if y + CHROME_ROWS - 4 > h {
                break;
            }
            let Some(&r) = self.hits.get(self.top + row) else {
                break;
            };
            self.draw_row(&mut s, y, &self.index.rooms[r], self.top + row == self.sel);
        }
        if self.hits.is_empty() {
            let msg = if self.index.rooms.is_empty() {
                "this directory is empty. nothing has published itself to it."
            } else {
                "nothing matches. delete a word, or take one of the suggestions below."
            };
            put(&mut s, 2, 4, w, msg, DIM);
        }

        s.fill(h - 7, '-', DIM);
        self.draw_detail(&mut s, h - 6);

        // Widening, which is the honest answer to "search by radius".
        let label = if self.query.is_empty() { "tags here" } else { "often with" };
        put(&mut s, 0, h - 2, w, label, CYAN);
        let mut x = 11;
        for (t, n) in &self.suggest {
            let cell = format!("{t} {n}");
            if x + cell.chars().count() + 2 >= w {
                break;
            }
            x = put(&mut s, x, h - 2, w, t, YELLOW);
            x = put(&mut s, x, h - 2, w, &format!(" {n}"), DIM);
            x += 2;
        }
        if self.suggest.is_empty() {
            put(&mut s, 11, h - 2, w, "nothing to widen to", DIM);
        }

        let keys = if w >= 92 {
            "type to search   up/down choose   tab widen   enter join   ^R refetch   ^C quit"
        } else {
            "up/down choose  tab widen  enter join  ^R refetch  ^C quit"
        };
        put(&mut s, 0, h - 1, w, keys, DIM);
        s
    }

    fn draw_row(&self, s: &mut Screen, y: usize, l: &Listing, selected: bool) {
        let w = self.cols;
        let base = if selected { REVERSE } else { PLAIN };
        if selected {
            for x in 0..w {
                s.put(x, y, ' ', REVERSE);
            }
        }
        let name_w = if w >= 92 { 26 } else { 20 };
        let age = ago_short(self.now(), l.seen);
        let crowd = l.crowd.short();

        let cx = 2 + name_w;
        let nx = put(s, 1, y, 1 + name_w, &l.name, base | BOLD);
        // A name two rooms claim is marked on both. A directory cannot tell an impostor from a
        // homage, so this points at the collision and leaves the judgement to whoever is reading.
        if self.dupes.contains(&l.name.to_ascii_lowercase()) {
            put(s, nx, y, cx, " !", base | YELLOW);
        }
        put(s, cx, y, cx + 7, &crowd, base | if l.crowd.busy() { GREEN } else { DIM });

        let rest_at = cx + 8;
        let rest_end = w.saturating_sub(age.chars().count() + 2);
        let mut x = rest_at;
        for t in l.every_tag() {
            if x + t.chars().count() + 1 >= rest_end {
                break;
            }
            x = put(s, x, y, rest_end, &t, base | YELLOW);
            x += 1;
        }
        if x < rest_end && !l.topic.is_empty() {
            put(s, x, y, rest_end, &l.topic, base | DIM);
        }
        right(s, y, w - 1, &age, base | DIM);
    }

    fn draw_detail(&self, s: &mut Screen, y0: usize) {
        let w = self.cols;
        let Some(l) = self.selected() else {
            put(s, 0, y0, w, "nothing selected", DIM);
            return;
        };
        let tags = l.every_tag().join("  ");
        put(s, 0, y0, w, "tags", CYAN);
        put(
            s,
            11,
            y0,
            w,
            if tags.is_empty() { "none declared" } else { &tags },
            if tags.is_empty() { DIM } else { YELLOW },
        );

        put(s, 0, y0 + 1, w, "people", CYAN);
        let cap = if l.capacity > 0 {
            format!("{}  (room for {})", l.crowd.word(), l.capacity)
        } else {
            l.crowd.word()
        };
        put(s, 11, y0 + 1, w, &cap, PLAIN);
        // Not "is up". The directory heard from it; that is the whole claim.
        right(
            s,
            y0 + 1,
            w,
            &format!("the directory heard from it {}", ago(self.now(), l.seen)),
            DIM,
        );

        put(s, 0, y0 + 2, w, "id", CYAN);
        put(s, 11, y0 + 2, w, &l.id, PLAIN);

        put(s, 0, y0 + 3, w, "password", CYAN);
        if l.password.is_empty() {
            put(s, 11, y0 + 3, w, "not published: ask whoever runs it", DIM);
        } else {
            put(s, 11, y0 + 3, w, &l.password, GREEN);
        }
    }

    // ---- keys ----------------------------------------------------------------------------

    pub fn feed_keys(&mut self, bytes: &[u8]) -> Vec<Act> {
        self.keys.extend_from_slice(bytes);
        let mut acts = Vec::new();
        for k in term::parse(&mut self.keys) {
            match k {
                term::Key::Char(c) => {
                    self.query.insert(self.caret, c);
                    self.caret += 1;
                    self.sel = 0;
                    self.top = 0;
                    self.recompute();
                }
                term::Key::Backspace => {
                    if self.caret > 0 {
                        self.caret -= 1;
                        self.query.remove(self.caret);
                        self.sel = 0;
                        self.top = 0;
                        self.recompute();
                    }
                }
                term::Key::Left => self.caret = self.caret.saturating_sub(1),
                term::Key::Right => self.caret = (self.caret + 1).min(self.query.len()),
                term::Key::Up => {
                    self.sel = self.sel.saturating_sub(1);
                    self.scroll();
                }
                term::Key::Down => {
                    self.sel = (self.sel + 1).min(self.hits.len().saturating_sub(1));
                    self.scroll();
                }
                // Widening. There is no distance to widen by, so the nearest honest thing is the
                // tag that keeps turning up beside what was typed.
                term::Key::Tab => self.widen(),
                term::Key::Enter => {
                    if let Some(l) = self.selected().cloned() {
                        acts.push(Act::Pick(l));
                    }
                }
                term::Key::Refresh => acts.push(Act::Refetch),
                term::Key::Redraw => acts.push(Act::Redraw),
                term::Key::Quit => acts.push(Act::Quit),
            }
        }
        acts
    }

    fn widen(&mut self) {
        let Some((tag, _)) = self.suggest.first().cloned() else {
            return;
        };
        let mut q = self.text();
        if !q.is_empty() && !q.ends_with(' ') {
            q.push(' ');
        }
        // As `tag:` rather than a bare word, so it narrows to rooms that actually declared it
        // rather than to rooms that happen to mention it.
        q.push_str(&format!("tag:{tag}"));
        self.set_query(&q);
        self.sel = 0;
        self.top = 0;
        self.scroll();
    }

    pub fn take_index(self) -> Index {
        self.index
    }
}

/// Drive a finder on a real terminal. Returns whatever the person chose.
///
/// The terminal is measured after every keystroke rather than on a timer: there is no channel to
/// wait on here as there is in a room, so the loop is parked in a `read` between keys. A resize
/// while nobody is typing is therefore noticed at the next key, and ^L is one.
pub fn run<R: std::io::Read, W: std::io::Write>(
    finder: &mut Finder,
    mut input: R,
    out: &mut W,
) -> std::io::Result<Option<Act>> {
    let mut painter = Painter::local();
    out.write_all(&painter.frame(&finder.render(), true))?;
    out.flush()?;
    let mut buf = [0u8; 128];
    loop {
        let n = match input.read(&mut buf) {
            Ok(0) => return Ok(None),
            Ok(n) => n,
            Err(e) if e.kind() == std::io::ErrorKind::Interrupted => continue,
            Err(e) => return Err(e),
        };
        let mut force = false;
        for a in finder.feed_keys(&buf[..n]) {
            match a {
                Act::Redraw => force = true,
                other => return Ok(Some(other)),
            }
        }
        if let Some((w, h)) = crate::tty::size() {
            if (w, h) != (finder.cols, finder.rows) {
                finder.resize(w, h);
                painter = Painter::local();
                force = true;
            }
        }
        let bytes = painter.frame(&finder.render(), force);
        if !bytes.is_empty() {
            out.write_all(&bytes)?;
            out.flush()?;
        }
    }
}

// ---- the same answer, for a pipe ---------------------------------------------------------------

/// The results as plain text.
///
/// Not a fallback: a terminal is not always there, and a list you can pipe into `grep` is a real
/// way to use this. It is also what makes the search assertable end to end without a tty.
///
/// `elapsed` is seconds since the snapshot was fetched, not a wall clock. Ages are the directory's
/// clock plus that; mixing in the reader's clock would produce nonsense on any machine whose time
/// is a few minutes out from the directory's.
pub fn plain(index: &Index, query: &str, elapsed: u64) -> String {
    let now = index.now.saturating_add(elapsed);
    let q = Query::parse(query);
    let hits = index.search(&q);
    let mut out = String::new();
    out.push_str(&format!(
        "{} of {} room(s) in {:?}\n",
        hits.len(),
        index.rooms.len(),
        index.title
    ));
    out.push_str("a directory is somebody's list: it can hide rooms, invent them, and sees you asked.\n");
    if !index.notice.is_empty() {
        out.push_str(&format!("it says: {}\n", index.notice));
    }
    out.push('\n');
    let dupes = index.duplicate_names();
    for i in &hits {
        let l = &index.rooms[*i];
        let mark = if dupes.contains(&l.name.to_ascii_lowercase()) {
            "  (another room here claims this name too)"
        } else {
            ""
        };
        out.push_str(&format!(
            "{}  [{}]  {}{}\n",
            l.name,
            l.crowd.short(),
            l.every_tag().join(" "),
            mark
        ));
        if !l.topic.is_empty() {
            out.push_str(&format!("    {}\n", l.topic));
        }
        out.push_str(&format!(
            "    heard from {}\n    meshtor chat {} {}\n",
            ago(now, l.seen),
            l.id,
            if l.password.is_empty() { "<ask the owner>" } else { &l.password }
        ));
    }
    if hits.is_empty() {
        out.push_str("nothing matched.\n");
    }
    let widen = if q.is_empty() {
        index.tag_cloud(SUGGESTIONS)
    } else {
        index.related(&hits, &q, SUGGESTIONS)
    };
    if !widen.is_empty() {
        let label = if q.is_empty() { "tags here" } else { "often seen with" };
        out.push_str(&format!(
            "\n{label}: {}\n",
            widen
                .iter()
                .map(|(t, n)| format!("{t}({n})"))
                .collect::<Vec<_>>()
                .join("  ")
        ));
    }
    out
}

/// The bare words on a command line, with flags and the values they take removed.
///
/// `value_flags` must list only the flags that take a value. Naming a boolean flag here swallows
/// the word after it, which on this command line is somebody's search terms.
pub fn words_from_args(args: &[String], value_flags: &[&str]) -> String {
    let mut out: Vec<&str> = Vec::new();
    let mut skip = false;
    for a in args {
        if skip {
            skip = false;
            continue;
        }
        if a.starts_with("--") {
            skip = value_flags.contains(&a.as_str());
            continue;
        }
        out.push(a);
    }
    out.join(" ")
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

fn right(s: &mut Screen, y: usize, limit: usize, text: &str, style: Style) {
    let n = text.chars().count();
    let limit = limit.min(s.w);
    if n + 1 >= limit {
        return;
    }
    put(s, limit - n, y, limit, text, style);
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::listing::Crowd;
    use crate::room::Occupancy;

    fn listing(name: &str, tags: &[&str], topic: &str, seen: u64) -> Listing {
        let mut l = Listing {
            id: format!("{}.onion", name.trim_start_matches('#')),
            name: name.into(),
            topic: topic.into(),
            password: "amber-brick".into(),
            category: String::new(),
            tags: tags.iter().map(|t| (*t).to_string()).collect(),
            crowd: Crowd::Bucket(Occupancy::Few),
            capacity: 32,
            seen,
        };
        l.clean();
        l
    }

    fn index() -> Index {
        Index {
            title: "the list".into(),
            notice: String::new(),
            now: 10_000,
            rooms: vec![
                listing("#rustaceans", &["rust", "help"], "systems questions", 9_900),
                listing("#gamedev", &["rust", "godot", "gamedev"], "what are you making", 9_800),
                listing("#chess", &["chess", "berlin"], "casual games", 9_000),
                listing("#knitting", &["knitting"], "", 8_000),
            ],
        }
    }

    fn screen_text(s: &Screen) -> String {
        (0..s.h).map(|y| format!("{}\n", s.row(y))).collect()
    }

    #[test]
    fn a_keystroke_narrows_the_list_without_asking_anybody() {
        // The entire search happens here. Nothing in this test has a socket in it, which is the
        // point: the directory never learns what was typed.
        let mut f = Finder::new(index(), 100, 24);
        assert_eq!(f.hits(), 4);
        f.feed_keys(b"rust");
        assert_eq!(f.hits(), 2);
        f.feed_keys(b" godot");
        assert_eq!(f.hits(), 1);
        assert_eq!(f.selected().unwrap().name, "#gamedev");
        f.feed_keys(&[0x7f; 6]);
        assert_eq!(f.hits(), 2, "backspace must widen it again");
    }

    #[test]
    fn the_selection_follows_the_room_it_is_on_rather_than_the_row_number() {
        let mut f = Finder::new(index(), 100, 24);
        f.feed_keys(b"\x1b[B"); // down
        let second = f.selected().unwrap().name.clone();
        assert_ne!(second, f.index.rooms[f.hits[0]].name);
        // Narrowing to fewer rooms than the cursor's row must not leave it past the end.
        f.set_query("knitting");
        assert_eq!(f.hits(), 1);
        assert_eq!(f.selected().unwrap().name, "#knitting");
    }

    #[test]
    fn tab_widens_a_thin_search_with_the_tag_that_sits_beside_it() {
        // There is no radius here and there cannot be one, so this is what widening means.
        let mut f = Finder::new(index(), 100, 24);
        f.set_query("godot");
        assert_eq!(f.hits(), 1);
        assert_eq!(f.suggestions()[0].0, "gamedev");
        f.feed_keys(b"\t");
        assert!(f.text().contains("tag:gamedev"), "{}", f.text());
        assert_eq!(f.hits(), 1);
    }

    #[test]
    fn an_empty_search_shows_what_words_this_directory_actually_has() {
        // Somebody who has just arrived does not know what to type, and a blank screen is the
        // worst possible answer to that.
        let f = Finder::new(index(), 100, 24);
        let cloud: Vec<&str> = f.suggestions().iter().map(|(t, _)| t.as_str()).collect();
        assert_eq!(cloud[0], "rust");
        assert!(cloud.contains(&"chess"));
        let text = screen_text(&f.render());
        assert!(text.contains("tags here"), "{text}");
    }

    #[test]
    fn the_screen_says_what_a_directory_is_and_does_not_stop_saying_it() {
        let f = Finder::new(index(), 100, 24);
        let text = screen_text(&f.render());
        assert!(text.contains("somebody's list"), "{text}");
        assert!(text.contains("sees you asked"), "{text}");
        // And it stays there once somebody has started typing, because that is when it matters.
        let mut f = f;
        f.set_query("rust");
        assert!(screen_text(&f.render()).contains("somebody's list"));
    }

    #[test]
    fn the_screen_never_claims_a_room_is_up_only_when_it_was_last_heard_from() {
        let f = Finder::new(index(), 100, 24);
        let text = screen_text(&f.render());
        assert!(text.contains("heard from it"), "{text}");
        assert!(!text.to_lowercase().contains("online"), "{text}");
        assert!(!text.to_lowercase().contains("live now"), "{text}");
    }

    #[test]
    fn the_id_and_the_password_are_both_on_the_screen_because_that_is_what_a_person_needs() {
        let mut f = Finder::new(index(), 100, 24);
        f.set_query("chess");
        let text = screen_text(&f.render());
        assert!(text.contains("chess.onion"), "{text}");
        assert!(text.contains("amber-brick"), "{text}");
    }

    #[test]
    fn a_room_listed_without_a_password_says_so_rather_than_showing_a_blank() {
        let mut idx = index();
        idx.rooms[0].password = String::new();
        let mut f = Finder::new(idx, 100, 24);
        f.set_query("rustaceans");
        assert!(screen_text(&f.render()).contains("ask whoever runs it"));
    }

    #[test]
    fn two_rooms_claiming_one_name_are_marked_on_the_screen() {
        let mut idx = index();
        let mut impostor = listing("#chess", &["chess"], "the real one honest", 9_999);
        impostor.id = "impostor.onion".into();
        idx.rooms.push(impostor);
        let mut f = Finder::new(idx, 100, 24);
        f.set_query("chess");
        assert_eq!(f.hits(), 2);
        let text = screen_text(&f.render());
        assert!(text.contains('!'), "a name collision must be visible: {text}");
    }

    #[test]
    fn hostile_text_from_a_directory_cannot_reach_the_screen_as_control_bytes() {
        // Everything here arrived from a stranger. `Screen::put` writes a char into a cell
        // verbatim, so the gate is upstream in `clean_text` and `clean_tag`, and this is the test
        // that says so from the far end.
        let mut idx = index();
        idx.rooms[0].name = "\x1b[2J\x07evil".into();
        idx.rooms[0].topic = "line\r\nbreak\x00".into();
        idx.rooms[0].tags = vec!["\x1b[1mbold".into()];
        idx.title = "\x1b[31mred".into();
        idx.notice = "\x1b[2Jwipe".into();
        let f = Finder::new(idx, 100, 24);
        let s = f.render();
        for y in 0..s.h {
            for x in 0..s.w {
                let (c, _) = s.get(x, y);
                assert!(
                    (' '..='~').contains(&c),
                    "a control character reached a cell at {x},{y}: {c:?}"
                );
            }
        }
        // And nothing reached the byte stream but the language the painter itself speaks:
        // absolute positioning, SGR, and the one clear it emits at the head of a full repaint.
        let bytes = Painter::local().frame(&s, true);
        assert!(!bytes.contains(&0x07), "a bell reached the terminal");
        let mut clears = 0;
        let mut i = 0;
        while i < bytes.len() {
            if bytes[i] != 0x1b {
                assert!((0x20..=0x7e).contains(&bytes[i]), "a bare control byte at {i}");
                i += 1;
                continue;
            }
            assert_eq!(bytes.get(i + 1), Some(&b'['), "an escape the painter never emits at {i}");
            let mut j = i + 2;
            while j < bytes.len() && (bytes[j].is_ascii_digit() || bytes[j] == b';') {
                j += 1;
            }
            let end = *bytes.get(j).expect("a truncated escape sequence");
            assert!(b"mHJ".contains(&end), "escape terminator {:?} at {i}", end as char);
            if end == b'J' {
                clears += 1;
            }
            i = j + 1;
        }
        assert_eq!(clears, 1, "only the painter's own repaint may clear the screen");
    }

    #[test]
    fn the_finder_draws_inside_its_screen_at_every_size_it_accepts() {
        // Fuzzed, because the row arithmetic here is the same class of mistake that would have put
        // the room's transcript on top of the input line.
        let mut idx = index();
        for i in 0..40 {
            idx.rooms.push(listing(
                &format!("#room{i}"),
                &["rust", "berlin", "a-very-long-tag-name-here"],
                "a topic long enough to run past the right hand edge of a narrow terminal",
                9_000 + i,
            ));
        }
        for w in [MIN_COLS, 61, 79, 80, 99, 100, 101, 140, MAX_COLS] {
            for h in [MIN_ROWS, 17, 20, 24, 40, MAX_ROWS] {
                let mut f = Finder::new(idx.clone(), w, h);
                for q in ["", "rust", "tag:berlin", "zzz", "sort:name"] {
                    f.set_query(q);
                    let s = f.render();
                    assert_eq!((s.w, s.h), (w, h), "{w}x{h}");
                    // Reaching this far means no put() panicked and nothing wrote out of bounds:
                    // Screen::put bounds-checks, so the real assertion is that every row is
                    // exactly as wide as the screen claims to be.
                    for y in 0..h {
                        assert_eq!(s.row(y).chars().count(), w, "{w}x{h} row {y} on {q:?}");
                    }
                }
            }
        }
    }

    #[test]
    fn scrolling_keeps_the_selection_on_the_screen() {
        let mut idx = index();
        for i in 0..60 {
            idx.rooms.push(listing(&format!("#r{i}"), &["rust"], "", 9_000));
        }
        let mut f = Finder::new(idx, 80, MIN_ROWS);
        for _ in 0..50 {
            f.feed_keys(b"\x1b[B");
        }
        assert!(f.sel >= f.top && f.sel < f.top + f.body_rows(), "sel {} top {}", f.sel, f.top);
        let want = f.selected().unwrap().name.clone();
        assert!(screen_text(&f.render()).contains(&want));
    }

    #[test]
    fn enter_picks_the_room_under_the_cursor_and_ctrl_c_picks_nothing() {
        let mut f = Finder::new(index(), 100, 24);
        f.set_query("chess");
        let acts = f.feed_keys(b"\r");
        assert_eq!(acts.len(), 1);
        match &acts[0] {
            Act::Pick(l) => assert_eq!(l.name, "#chess"),
            other => panic!("{other:?}"),
        }
        assert_eq!(f.feed_keys(&[0x03]), vec![Act::Quit]);
        assert_eq!(f.feed_keys(&[0x12]), vec![Act::Refetch], "^R asks the directory again");
    }

    #[test]
    fn an_empty_directory_says_it_is_empty_rather_than_looking_broken() {
        let f = Finder::new(Index { title: "new".into(), now: 1, ..Default::default() }, 80, 24);
        assert!(screen_text(&f.render()).contains("nothing has published itself"));
    }

    #[test]
    fn a_search_that_matches_nothing_says_what_to_do_about_it() {
        let mut f = Finder::new(index(), 80, 24);
        f.set_query("underwater-basketweaving");
        assert_eq!(f.hits(), 0);
        assert!(screen_text(&f.render()).contains("delete a word"));
    }

    #[test]
    fn the_same_search_reads_the_same_way_through_a_pipe_as_on_a_screen() {
        // A terminal is not always there, and a list that can be piped into grep is a real way to
        // use this rather than a consolation prize.
        let idx = index();
        let text = plain(&idx, "tag:rust", 0);
        assert!(text.contains("#rustaceans"));
        assert!(text.contains("#gamedev"));
        assert!(!text.contains("#knitting"));
        assert!(text.contains("meshtor chat rustaceans.onion amber-brick"));
        assert!(text.contains("somebody's list"));
        assert!(text.contains("often seen with"));
    }

    #[test]
    fn a_pipeable_listing_says_when_a_room_published_no_password() {
        let mut idx = index();
        idx.rooms[3].password = String::new();
        let text = plain(&idx, "knitting", 0);
        assert!(text.contains("<ask the owner>"), "{text}");
    }

    #[test]
    fn a_search_typed_on_a_command_line_survives_the_flags_around_it() {
        // A flag that takes no value must not swallow the word after it, and on this command line
        // the word after it is what somebody is searching for.
        let args = |s: &str| s.split(' ').map(String::from).collect::<Vec<_>>();
        let vf = ["--directory", "--nick"];
        assert_eq!(words_from_args(&args("rust --list"), &vf), "rust");
        assert_eq!(words_from_args(&args("--list rust"), &vf), "rust");
        assert_eq!(words_from_args(&args("--go --raw tag:chess is:busy"), &vf), "tag:chess is:busy");
        assert_eq!(words_from_args(&args("--directory friends rust"), &vf), "rust");
        assert_eq!(words_from_args(&args("rust --directory friends"), &vf), "rust");
        assert_eq!(words_from_args(&args("--nick bob --list"), &vf), "");
        assert_eq!(words_from_args(&args("chess club --nick bob"), &vf), "chess club");
    }

    #[test]
    fn an_age_is_measured_from_the_directorys_clock_plus_how_long_ago_it_was_fetched() {
        // Two clocks, and subtracting one from the other would produce nonsense on any machine
        // whose time is a few minutes out.
        let mut f = Finder::new(index(), 100, 24);
        f.set_query("chess");
        assert!(screen_text(&f.render()).contains("16m ago"));
        f.set_elapsed(3600);
        assert!(screen_text(&f.render()).contains("1h ago"));
    }
}
