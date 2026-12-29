//! The Sunless Reach: a shared dungeon, compiled into the binary.
//!
//! Ported from the Python prototype so a player needs nothing but meshtor -- no python, no ssh
//! client, no torsocks. The transport is the mesh, which means the host never learns a player's
//! address: the anonymity the game is premised on comes from the same binary that serves it.
//!
//! The server owns the whole world and ships rendered frames; a client holds no state and cannot
//! be modified into seeing through a wall. Movement is discrete and the world ticks on a timer,
//! because a round trip here is ~300-500 ms and anything needing a tight feedback loop would feel
//! terrible.

use std::collections::HashMap;

use crate::term::{self, Key, Screen};

/// The frame every player is sent. Fixed, so the host never has to reflow for a client it
/// cannot see; anything smaller shows a cropped window rather than a broken one.
pub const SCREEN_W: usize = 78;
pub const SCREEN_H: usize = 26;

pub const MAP_W: usize = 78;
pub const MAP_H: usize = 36;
pub const VIEW_W: usize = 56;
pub const VIEW_H: usize = 17;
/// The camera holds still until the player comes this close to an edge. Centring it on the
/// player pins the glyph to one cell and scrolls the world instead, which on a map without
/// landmarks is indistinguishable from nothing happening.
const EDGE_X: i32 = 16;
const EDGE_Y: i32 = 5;
const CHAT_LINES: usize = 6;

/// The bottom line while walking. The client reads it back off the frame it is holding to tell
/// walk mode from chat mode, so it is one constant rather than a literal in the renderer.
pub const WALK_PROMPT: &str = "move arrows/wdsa  1 2 3 skill  g take  > descend  t talk  q quit";

pub const WALL: u8 = b'#';
pub const FLOOR: u8 = b'.';
pub const DOOR: u8 = b'+';
pub const SHOP: u8 = b'$';
pub const BOARD: u8 = b'?';
pub const STAIRS: u8 = b'>';
pub const TOWN: u8 = b',';

const RESET: &str = "\x1b[0m";
const DIM: &str = "\x1b[2m";
const RED: &str = "\x1b[31m";
const GRN: &str = "\x1b[32m";
const YEL: &str = "\x1b[33m";
const MAG: &str = "\x1b[35m";
const CYN: &str = "\x1b[36m";

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Class {
    Warrior,
    Mage,
    Warlock,
    Healer,
}

impl Class {
    pub fn parse(s: &str) -> Option<Class> {
        match s.trim().to_ascii_lowercase().as_str() {
            "warrior" | "w" => Some(Class::Warrior),
            "mage" | "m" => Some(Class::Mage),
            "warlock" | "l" => Some(Class::Warlock),
            "healer" | "h" => Some(Class::Healer),
            _ => None,
        }
    }
    pub fn hp(self) -> i32 {
        match self {
            Class::Warrior => 140,
            Class::Mage => 90,
            Class::Warlock => 105,
            Class::Healer => 115,
        }
    }
    pub fn colour(self) -> &'static str {
        match self {
            Class::Warrior => RED,
            Class::Mage => CYN,
            Class::Warlock => MAG,
            Class::Healer => GRN,
        }
    }
    pub fn name(self) -> &'static str {
        match self {
            Class::Warrior => "warrior",
            Class::Mage => "mage",
            Class::Warlock => "warlock",
            Class::Healer => "healer",
        }
    }
    pub fn style(self) -> term::Style {
        match self {
            Class::Warrior => term::RED,
            Class::Mage => term::CYAN,
            Class::Warlock => term::MAGENTA,
            Class::Healer => term::GREEN,
        }
    }
    /// (name, power, kind). The healer's third slot heals instead of striking.
    pub fn skills(self) -> [(&'static str, i32, Skill); 3] {
        match self {
            Class::Warrior => [
                ("Cleave", 26, Skill::Attack),
                ("Shield Bash", 18, Skill::Attack),
                ("Execute", 38, Skill::Attack),
            ],
            Class::Mage => [
                ("Firebolt", 30, Skill::Attack),
                ("Frost Nova", 22, Skill::Attack),
                ("Arcane Blast", 41, Skill::Attack),
            ],
            Class::Warlock => [
                ("Shadow Bolt", 29, Skill::Attack),
                ("Drain Life", 24, Skill::Drain),
                ("Curse of Ruin", 36, Skill::Attack),
            ],
            Class::Healer => [
                ("Smite", 21, Skill::Attack),
                ("Holy Fire", 27, Skill::Attack),
                ("Heal", 34, Skill::Heal),
            ],
        }
    }
}

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Skill {
    Attack,
    Drain,
    Heal,
}

#[derive(Clone)]
pub struct Monster {
    pub name: &'static str,
    pub glyph: u8,
    pub hp: i32,
    pub gold: i32,
    pub dmg: i32,
    pub colour: &'static str,
}

const MONSTERS: [(&str, u8, i32, i32, i32, &str); 4] = [
    ("rat", b'r', 18, 5, 3, DIM),
    ("ghoul", b'g', 38, 10, 9, YEL),
    ("wraith", b'w', 55, 15, 16, MAG),
    ("warden", b'W', 120, 40, 26, RED),
];

#[derive(Clone, Copy)]
pub struct Item {
    pub name: &'static str,
    pub kind: ItemKind,
    pub value: i32,
    pub cost: i32,
}

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum ItemKind {
    Weapon,
    Armor,
    Potion,
}

const ITEMS: [Item; 5] = [
    Item { name: "rusted blade", kind: ItemKind::Weapon, value: 4, cost: 15 },
    Item { name: "keen sword", kind: ItemKind::Weapon, value: 9, cost: 45 },
    Item { name: "oak shield", kind: ItemKind::Armor, value: 3, cost: 20 },
    Item { name: "iron plate", kind: ItemKind::Armor, value: 7, cost: 55 },
    Item { name: "healing salve", kind: ItemKind::Potion, value: 35, cost: 12 },
];

/// Deterministic per-world PRNG. Avoids a rand dependency and keeps floors reproducible from a
/// seed, which makes a generated map testable.
pub struct Rng(u64);

impl Rng {
    pub fn new(seed: u64) -> Rng {
        Rng(seed | 1)
    }
    pub fn next(&mut self) -> u64 {
        // xorshift64*
        let mut x = self.0;
        x ^= x >> 12;
        x ^= x << 25;
        x ^= x >> 27;
        self.0 = x;
        x.wrapping_mul(0x2545_F491_4F6C_DD1D)
    }
    pub fn below(&mut self, n: i32) -> i32 {
        if n <= 0 {
            return 0;
        }
        (self.next() % n as u64) as i32
    }
    pub fn range(&mut self, lo: i32, hi: i32) -> i32 {
        lo + self.below(hi - lo + 1)
    }
}

pub struct Floor {
    pub depth: u32,
    pub grid: Vec<u8>,
    pub monsters: HashMap<(i32, i32), Monster>,
    pub ground: HashMap<(i32, i32), Item>,
    pub rooms: Vec<(i32, i32, i32, i32)>,
}

impl Floor {
    pub fn new(depth: u32, rng: &mut Rng) -> Floor {
        let mut f = Floor {
            depth,
            grid: vec![WALL; MAP_W * MAP_H],
            monsters: HashMap::new(),
            ground: HashMap::new(),
            rooms: Vec::new(),
        };
        if depth == 0 {
            f.town();
        } else {
            f.dungeon(rng);
        }
        f
    }

    pub fn at(&self, x: i32, y: i32) -> u8 {
        if x < 0 || y < 0 || x >= MAP_W as i32 || y >= MAP_H as i32 {
            return WALL;
        }
        self.grid[y as usize * MAP_W + x as usize]
    }

    fn put(&mut self, x: i32, y: i32, t: u8) {
        if x > 0 && y > 0 && x < MAP_W as i32 - 1 && y < MAP_H as i32 - 1 {
            self.grid[y as usize * MAP_W + x as usize] = t;
        }
    }

    fn carve(&mut self, x: i32, y: i32, w: i32, h: i32, t: u8) {
        for j in y..y + h {
            for i in x..x + w {
                self.put(i, j, t);
            }
        }
        self.rooms.push((x, y, w, h));
    }

    /// Walled town with buildings and a crossroads. Landmarks are what make position legible;
    /// an unbroken field of one tile gives a player no way to tell they moved.
    fn town(&mut self) {
        self.carve(4, 3, MAP_W as i32 - 9, MAP_H as i32 - 8, TOWN);
        for x in 4..MAP_W as i32 - 5 {
            self.put(x, 3, WALL);
            self.put(x, MAP_H as i32 - 6, WALL);
        }
        for y in 3..MAP_H as i32 - 5 {
            self.put(4, y, WALL);
            self.put(MAP_W as i32 - 6, y, WALL);
        }
        let (cx, cy) = (MAP_W as i32 / 2, MAP_H as i32 / 2);
        for x in 5..MAP_W as i32 - 6 {
            self.put(x, cy, FLOOR);
        }
        for y in 4..MAP_H as i32 - 6 {
            self.put(cx, y, FLOOR);
        }
        self.building(cx - 20, cy - 9, 11, 6, cx - 15, SHOP);
        self.building(cx + 10, cy - 9, 11, 6, cx + 15, BOARD);
        self.building(cx - 6, cy + 4, 13, 7, cx, STAIRS);
    }

    fn building(&mut self, bx: i32, by: i32, bw: i32, bh: i32, door_x: i32, marker: u8) {
        for j in by..by + bh {
            for i in bx..bx + bw {
                let edge = j == by || j == by + bh - 1 || i == bx || i == bx + bw - 1;
                self.put(i, j, if edge { WALL } else { FLOOR });
            }
        }
        self.put(door_x, by + bh - 1, DOOR);
        self.put(bx + bw / 2, by + bh / 2, marker);
    }

    fn dungeon(&mut self, rng: &mut Rng) {
        let n = rng.range(6, 9);
        for _ in 0..n {
            let (w, h) = (rng.range(7, 14), rng.range(5, 9));
            let x = rng.range(1, MAP_W as i32 - w - 2);
            let y = rng.range(1, MAP_H as i32 - h - 2);
            self.carve(x, y, w, h, FLOOR);
        }
        // Corridors join room centres in sequence, so every room is reachable.
        for k in 1..self.rooms.len() {
            let a = self.rooms[k - 1];
            let b = self.rooms[k];
            let (ax, ay) = (a.0 + a.2 / 2, a.1 + a.3 / 2);
            let (bx, by) = (b.0 + b.2 / 2, b.1 + b.3 / 2);
            for x in ax.min(bx)..=ax.max(bx) {
                self.put(x, ay, FLOOR);
            }
            for y in ay.min(by)..=ay.max(by) {
                self.put(bx, y, FLOOR);
            }
        }
        if let Some(last) = self.rooms.last().copied() {
            self.put(last.0 + 1, last.1 + 1, STAIRS);
        }
        for _ in 0..6 + self.depth * 2 {
            self.spawn(rng);
        }
        for _ in 0..2 + self.depth {
            let (x, y) = self.free_tile(rng);
            let it = ITEMS[rng.below(ITEMS.len() as i32) as usize];
            self.ground.insert((x, y), it);
        }
    }

    pub fn walkable(&self, x: i32, y: i32) -> bool {
        self.at(x, y) != WALL
    }

    pub fn free_tile(&self, rng: &mut Rng) -> (i32, i32) {
        for _ in 0..500 {
            let x = rng.below(MAP_W as i32);
            let y = rng.below(MAP_H as i32);
            if self.walkable(x, y) && !self.monsters.contains_key(&(x, y)) {
                return (x, y);
            }
        }
        (1, 1)
    }

    pub fn spawn(&mut self, rng: &mut Rng) {
        let tier = ((self.depth as i32 - 1 + rng.range(-1, 1)).max(0) as usize)
            .min(MONSTERS.len() - 1);
        let (name, glyph, hp, gold, dmg, colour) = MONSTERS[tier];
        let (x, y) = self.free_tile(rng);
        self.monsters.insert(
            (x, y),
            Monster { name, glyph, hp, gold, dmg, colour },
        );
    }
}

pub struct Player {
    pub name: String,
    pub class: Class,
    pub hp: i32,
    pub max: i32,
    pub x: i32,
    pub y: i32,
    pub depth: u32,
    pub gold: i32,
    pub weapon: i32,
    pub armor: i32,
    pub potions: i32,
    pub kills: i32,
    pub guard: bool,
    pub quest: Option<(&'static str, i32, i32, i32)>, // target, need, have, reward
    pub log: Vec<String>,
    pub camx: i32,
    pub camy: i32,
    pub alive: bool,
    /// Typing a chat line takes the keyboard away from movement, so it is a mode rather than a
    /// modifier: there is no chord a terminal can send reliably that movement would not eat.
    pub chatting: bool,
    pub input: String,
    /// Set by anything the player would want to see immediately. The host redraws on it rather
    /// than waiting for the next tick -- a round trip is already ~400 ms and quantising input on
    /// top of that is what makes a game over Tor feel broken.
    pub dirty: bool,
}

fn push_log(log: &mut Vec<String>, line: String) {
    log.push(line);
    let n = log.len();
    if n > 40 {
        log.drain(..n - 40);
    }
}

pub struct World {
    pub floors: HashMap<u32, Floor>,
    pub players: HashMap<u64, Player>,
    pub chat: Vec<String>,
    pub rng: Rng,
    next_id: u64,
}

impl World {
    pub fn new(seed: u64) -> World {
        let mut rng = Rng::new(seed);
        let mut floors = HashMap::new();
        floors.insert(0, Floor::new(0, &mut rng));
        World { floors, players: HashMap::new(), chat: Vec::new(), rng, next_id: 1 }
    }

    pub fn floor_mut(&mut self, depth: u32) -> &mut Floor {
        if !self.floors.contains_key(&depth) {
            let f = Floor::new(depth, &mut self.rng);
            self.floors.insert(depth, f);
        }
        self.floors.get_mut(&depth).unwrap()
    }

    /// Something everyone sees. Copied into each player's own log rather than rendered from a
    /// second list, so one pane shows chat and combat interleaved in the order they happened.
    pub fn say(&mut self, line: String) {
        self.chat.push(line.clone());
        let n = self.chat.len();
        if n > 40 {
            self.chat.drain(..n - 40);
        }
        for p in self.players.values_mut() {
            push_log(&mut p.log, line.clone());
        }
    }

    fn tell(&mut self, id: u64, line: String) {
        if let Some(p) = self.players.get_mut(&id) {
            push_log(&mut p.log, line);
        }
    }

    pub fn join(&mut self, name: &str, class: Class) -> u64 {
        let id = self.next_id;
        self.next_id += 1;
        let name: String = name
            .chars()
            .filter(|c| c.is_ascii_alphanumeric() || *c == '_' || *c == '-')
            .take(16)
            .collect();
        let p = Player {
            name: if name.is_empty() { "wanderer".into() } else { name },
            class,
            hp: class.hp(),
            max: class.hp(),
            x: MAP_W as i32 / 2,
            y: MAP_H as i32 / 2,
            depth: 0,
            gold: 25,
            weapon: 0,
            armor: 0,
            potions: 1,
            kills: 0,
            guard: false,
            quest: None,
            log: Vec::new(),
            camx: 0,
            camy: 0,
            alive: true,
            chatting: false,
            input: String::new(),
            dirty: true,
        };
        let line = format!("{}{}{} the {} arrives in town.", class.colour(), p.name, RESET, class.name());
        self.players.insert(id, p);
        self.say(line);
        id
    }

    pub fn leave(&mut self, id: u64) {
        if let Some(p) = self.players.remove(&id) {
            self.say(format!("{DIM}*** {} leaves the Reach. ***{RESET}", p.name));
        }
    }
}

fn tile_style(t: u8) -> term::Style {
    match t {
        WALL => term::DIM,
        TOWN => term::GREEN | term::DIM,
        DOOR => term::YELLOW,
        SHOP => term::YELLOW | term::BOLD,
        BOARD => term::CYAN | term::BOLD,
        STAIRS => term::MAGENTA | term::BOLD,
        _ => term::DIM,
    }
}

fn bar(cur: i32, max: i32, width: usize) -> String {
    let filled = if max <= 0 { 0 } else { (cur.max(0) as usize * width) / max as usize };
    let mut s = String::from("[");
    for i in 0..width {
        s.push(if i < filled { '#' } else { '-' });
    }
    s.push(']');
    s
}

// ---- rendering -------------------------------------------------------------------------------

impl World {
    /// The frame this player should be looking at. Composed from scratch each time; the diff in
    /// `term` is what keeps that from costing anything on the wire.
    pub fn render(&mut self, id: u64) -> Screen {
        let mut s = Screen::new(SCREEN_W, SCREEN_H);
        self.recentre(id);
        let Some(p) = self.players.get(&id) else {
            s.write(2, 2, "you are not in this world", term::RED);
            return s;
        };
        let floor = &self.floors[&p.depth];

        // --- status line
        let hp = format!(
            "{} {}  {}{}/{}  {YEL}{}g{RESET}  {}",
            p.name,
            p.class.name(),
            bar(p.hp, p.max, 12),
            p.hp,
            p.max,
            p.gold,
            if p.depth == 0 { "town".into() } else { format!("depth {}", p.depth) }
        );
        s.write(1, 0, &hp, p.class.style() | term::BOLD);

        // --- map
        for vy in 0..VIEW_H {
            for vx in 0..VIEW_W {
                let (wx, wy) = (p.camx + vx as i32, p.camy + vy as i32);
                let t = floor.at(wx, wy);
                s.put(vx, vy + 1, t as char, tile_style(t));
            }
        }
        let draw = |s: &mut Screen, wx: i32, wy: i32, ch: char, st: term::Style| {
            let (vx, vy) = (wx - p.camx, wy - p.camy);
            if vx >= 0 && vy >= 0 && (vx as usize) < VIEW_W && (vy as usize) < VIEW_H {
                s.put(vx as usize, vy as usize + 1, ch, st);
            }
        };
        for (&(x, y), it) in &floor.ground {
            draw(&mut s, x, y, item_glyph(it.kind), term::YELLOW);
        }
        for (&(x, y), m) in &floor.monsters {
            draw(&mut s, x, y, m.glyph as char, monster_style(m));
        }
        for (oid, o) in &self.players {
            if o.depth == p.depth && *oid != id {
                draw(&mut s, o.x, o.y, o.class.name().as_bytes()[0] as char, o.class.style());
            }
        }
        draw(&mut s, p.x, p.y, '@', p.class.style() | term::BOLD);

        self.side_panel(&mut s, p, floor);

        // --- log
        for x in 0..SCREEN_W {
            s.put(x, VIEW_H + 1, '-', term::DIM);
        }
        let start = p.log.len().saturating_sub(CHAT_LINES);
        for (i, line) in p.log[start..].iter().enumerate() {
            s.write(1, VIEW_H + 2 + i, line, term::PLAIN);
        }

        // --- prompt
        let row = SCREEN_H - 1;
        if p.chatting {
            s.write(1, row, &format!("say: {}_", p.input), term::CYAN | term::BOLD);
        } else {
            s.write(1, row, WALK_PROMPT, term::DIM);
        }
        s
    }

    fn side_panel(&self, s: &mut Screen, p: &Player, floor: &Floor) {
        let x = VIEW_W + 1;
        for y in 1..=VIEW_H {
            s.put(VIEW_W, y, '|', term::DIM);
        }
        let mut y = 1;
        let line = |s: &mut Screen, y: &mut usize, t: &str, st: term::Style| {
            s.write(x, *y, t, st);
            *y += 1;
        };
        line(s, &mut y, "-- skills --", term::BOLD);
        for (i, (name, power, kind)) in p.class.skills().iter().enumerate() {
            let tag = match kind {
                Skill::Heal => "heal",
                Skill::Drain => "drain",
                Skill::Attack => "dmg",
            };
            line(s, &mut y, &format!("{} {name} {power}{tag}", i + 1), term::PLAIN);
        }
        y += 1;
        line(s, &mut y, "-- kit --", term::BOLD);
        line(s, &mut y, &format!("weapon +{}", p.weapon), term::PLAIN);
        line(s, &mut y, &format!("armor  +{}", p.armor), term::PLAIN);
        line(s, &mut y, &format!("salves  {}", p.potions), term::PLAIN);
        line(s, &mut y, &format!("kills   {}", p.kills), term::PLAIN);
        y += 1;
        if let Some((target, need, have, reward)) = p.quest {
            line(s, &mut y, "-- contract --", term::BOLD);
            line(s, &mut y, &format!("{have}/{need} {target}"), term::CYAN);
            line(s, &mut y, &format!("pays {reward}g", ), term::YELLOW);
        } else if p.depth == 0 {
            line(s, &mut y, "-- town --", term::BOLD);
            line(s, &mut y, "$ shop", term::YELLOW);
            line(s, &mut y, "? board", term::CYAN);
            line(s, &mut y, "> the reach", term::MAGENTA);
        }
        // Whatever is adjacent, so a player is never guessing what they are standing next to.
        let mut near: Vec<&Monster> = Vec::new();
        for dy in -1..=1 {
            for dx in -1..=1 {
                if let Some(m) = floor.monsters.get(&(p.x + dx, p.y + dy)) {
                    near.push(m);
                }
            }
        }
        if !near.is_empty() {
            y = VIEW_H.saturating_sub(near.len() + 1);
            line(s, &mut y, "-- adjacent --", term::BOLD | term::RED);
            for m in near {
                s.write(x, y, &format!("{} {}hp", m.name, m.hp), monster_style(m));
                y += 1;
            }
        }
    }

    /// Scroll only when the player nears an edge. A camera locked to the player pins the glyph
    /// to one cell and slides the world under it, which reads as nothing happening.
    fn recentre(&mut self, id: u64) {
        let Some(p) = self.players.get_mut(&id) else { return };
        let maxx = MAP_W as i32 - VIEW_W as i32;
        let maxy = MAP_H as i32 - VIEW_H as i32;
        if p.x - p.camx < EDGE_X {
            p.camx = p.x - EDGE_X;
        }
        if p.x - p.camx >= VIEW_W as i32 - EDGE_X {
            p.camx = p.x - VIEW_W as i32 + EDGE_X + 1;
        }
        if p.y - p.camy < EDGE_Y {
            p.camy = p.y - EDGE_Y;
        }
        if p.y - p.camy >= VIEW_H as i32 - EDGE_Y {
            p.camy = p.y - VIEW_H as i32 + EDGE_Y + 1;
        }
        p.camx = p.camx.clamp(0, maxx.max(0));
        p.camy = p.camy.clamp(0, maxy.max(0));
    }
}

fn item_glyph(k: ItemKind) -> char {
    match k {
        ItemKind::Weapon => '/',
        ItemKind::Armor => ']',
        ItemKind::Potion => '!',
    }
}

fn monster_style(m: &Monster) -> term::Style {
    match m.colour {
        RED => term::RED,
        YEL => term::YELLOW,
        MAG => term::MAGENTA,
        _ => term::DIM,
    }
}

// ---- what the client may show before the host answers ----------------------------------------

/// The outcome of reading a keystroke against the frame already on screen.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Guess {
    /// Safe to show now: swap these two cells and the frame becomes what the host will send.
    Step { from: (usize, usize), to: (usize, usize) },
    /// A movement key whose outcome we can read and choose not to draw -- a wall, a monster, or
    /// a step the camera answers by scrolling. The mode is unchanged, so the next key may still
    /// be guessed.
    Decline,
    /// We cannot tell what this key does to the screen. Stop guessing until the host speaks.
    Blind,
}

/// Glyphs a player ends a step standing on. Everything else in the map pane is a creature, a
/// wall, or something this list has not heard of, and a step into it either attacks or does
/// something unreadable -- so the list is what is allowed, never what is forbidden.
const STANDABLE: [u8; 9] = [FLOOR, TOWN, DOOR, SHOP, BOARD, STAIRS, b'/', b']', b'!'];

fn standable(c: char) -> bool {
    (c as u32) < 128 && STANDABLE.contains(&(c as u8))
}

/// Whether the host will move the glyph rather than scroll the world under it.
///
/// `o` and `d` are the glyph's view coordinate on this axis before and after the step. Inside the
/// dead band neither branch of `recentre` fires. Outside it the frame in hand is itself the
/// proof that the camera is pinned to the map edge: `recentre` runs before every render, so a
/// rendered glyph nearer the edge than `edge` can only mean the camera clamped rather than
/// scrolled, and one more step in the same direction clamps again.
fn camera_holds(o: i32, d: i32, edge: i32, span: i32) -> bool {
    let (lo, hi) = (edge, span - edge);
    (d >= lo && d < hi) || (d < lo && o < lo) || (d >= hi && o >= hi)
}

/// The one '@' in the map pane. The status line and the log belong to other players' text, and
/// chat may contain anything, so the search is confined to the map and demands a single hit.
fn sole_player(s: &Screen) -> Option<(usize, usize)> {
    let mut found = None;
    for y in 1..=VIEW_H {
        for x in 0..VIEW_W {
            if s.get(x, y).0 == '@' {
                if found.is_some() {
                    return None;
                }
                found = Some((x, y));
            }
        }
    }
    found
}

/// Read a keystroke against the frame the client is already showing.
///
/// Everything this consults is on that frame: no map, no world, no knowledge the player has not
/// been sent. A `Step` is not a prediction the host may overrule at leisure -- it is a claim that
/// the host's next frame will agree, and every case where that cannot be proven from the frame
/// alone returns `Decline` or `Blind` instead.
pub fn guess(s: &Screen, key: Key) -> Guess {
    let (dx, dy) = match key {
        Key::Up | Key::Char('w') | Key::Char('k') => (0, -1),
        Key::Down | Key::Char('s') | Key::Char('j') => (0, 1),
        Key::Left | Key::Char('a') | Key::Char('h') => (-1, 0),
        Key::Right | Key::Char('d') | Key::Char('l') => (1, 0),
        _ => return Guess::Blind,
    };
    // In chat those same letters type rather than walk. The prompt is the host's own statement
    // of which mode it has the player in, and anything that is not plainly the walk prompt --
    // chat, or a screen this client is too old to know about -- stops the guess.
    if !s.row(SCREEN_H - 1).contains(WALK_PROMPT) {
        return Guess::Blind;
    }
    let Some((fx, fy)) = sole_player(s) else {
        return Guess::Blind;
    };
    let (tx, ty) = (fx as i32 + dx, fy as i32 + dy);
    // The map pane occupies rows 1..=VIEW_H; the status line, side panel and log are not ours
    // to rearrange.
    if tx < 0 || tx >= VIEW_W as i32 || ty < 1 || ty > VIEW_H as i32 {
        return Guess::Decline;
    }
    let (ox, oy) = (fx as i32, fy as i32 - 1);
    let (vx, vy) = (tx, ty - 1);
    if !camera_holds(ox, vx, EDGE_X, VIEW_W as i32)
        || !camera_holds(oy, vy, EDGE_Y, VIEW_H as i32)
    {
        return Guess::Decline;
    }
    if !standable(s.get(tx as usize, ty as usize).0) {
        return Guess::Decline;
    }
    Guess::Step { from: (fx, fy), to: (tx as usize, ty as usize) }
}

/// Show a guess: exchange the two cells.
///
/// A swap rather than a redraw, so the client never invents a glyph. What it leaves behind is
/// the tile it is stepping onto, which is the tile it was standing on everywhere the ground is
/// uniform -- and where it is not, the host's next frame corrects one cell.
pub fn apply_guess(s: &mut Screen, from: (usize, usize), to: (usize, usize)) {
    let a = s.get(from.0, from.1);
    let b = s.get(to.0, to.1);
    s.put(from.0, from.1, b.0, b.1);
    s.put(to.0, to.1, a.0, a.1);
}

/// Where the glyph is in a frame, for reconciling guesses against the host's answer.
pub fn glyph_at(s: &Screen) -> Option<(usize, usize)> {
    sole_player(s)
}

/// A hand-carved open floor with the player seated where the camera is not about to scroll, so a
/// movement test measures movement rather than whatever generation happened to put underfoot.
/// Shared with the client's tests, which need the same ground to stand on.
#[cfg(test)]
pub fn arena() -> (World, u64) {
    let mut w = World::new(4242);
    let id = w.join("tester", Class::Warrior);
    {
        let f = w.floor_mut(1);
        f.monsters.clear();
        f.ground.clear();
        for y in 2..16 {
            for x in 1..MAP_W - 1 {
                f.grid[y * MAP_W + x] = FLOOR;
            }
        }
    }
    let p = w.players.get_mut(&id).unwrap();
    p.depth = 1;
    // With the camera at the origin these land the glyph at view (25, 8), the middle of the
    // band in which `recentre` leaves it alone.
    p.x = 25;
    p.y = 8;
    p.camx = 0;
    p.camy = 0;
    (w, id)
}

// ---- actions ---------------------------------------------------------------------------------

impl World {
    /// Apply one keystroke. Returns false when the player asked to leave.
    pub fn act(&mut self, id: u64, key: Key) -> bool {
        if !self.players.contains_key(&id) {
            return false;
        }
        self.players.get_mut(&id).unwrap().dirty = true;
        if self.players[&id].chatting {
            return self.type_chat(id, key);
        }
        match key {
            Key::Quit => return false,
            Key::Char('q') => return false,
            Key::Char('t') | Key::Enter => {
                let p = self.players.get_mut(&id).unwrap();
                p.chatting = true;
                p.input.clear();
            }
            Key::Up | Key::Char('w') | Key::Char('k') => self.step(id, 0, -1),
            Key::Down | Key::Char('s') | Key::Char('j') => self.step(id, 0, 1),
            Key::Left | Key::Char('a') | Key::Char('h') => self.step(id, -1, 0),
            Key::Right | Key::Char('d') | Key::Char('l') => self.step(id, 1, 0),
            Key::Char('1') => self.use_skill(id, 0),
            Key::Char('2') => self.use_skill(id, 1),
            Key::Char('3') => self.use_skill(id, 2),
            Key::Char('g') => self.take(id),
            Key::Char('>') | Key::Char('.') => self.descend(id),
            Key::Char('p') => self.quaff(id),
            _ => {}
        }
        true
    }

    fn type_chat(&mut self, id: u64, key: Key) -> bool {
        let p = self.players.get_mut(&id).unwrap();
        match key {
            Key::Enter => {
                let text: String = p.input.drain(..).filter(|c| !c.is_control()).take(80).collect();
                p.chatting = false;
                if !text.is_empty() {
                    let (name, style) = (p.name.clone(), p.class.colour());
                    self.say(format!("{style}{name}{RESET}: {text}"));
                }
            }
            Key::Backspace => {
                p.input.pop();
            }
            Key::Quit => {
                p.chatting = false;
            }
            Key::Char(c) if p.input.len() < 80 => p.input.push(c),
            _ => {}
        }
        true
    }

    fn step(&mut self, id: u64, dx: i32, dy: i32) {
        let (x, y, depth) = {
            let p = &self.players[&id];
            (p.x + dx, p.y + dy, p.depth)
        };
        // Walking into something is how you attack it, so a player never has to aim.
        if self.floors[&depth].monsters.contains_key(&(x, y)) {
            self.use_skill(id, 0);
            return;
        }
        if !self.floors[&depth].walkable(x, y) {
            return;
        }
        let p = self.players.get_mut(&id).unwrap();
        p.x = x;
        p.y = y;
        p.guard = false;
        match self.floors[&depth].at(x, y) {
            SHOP => self.shop(id),
            BOARD => self.board(id),
            _ => {}
        }
        if self.floors[&depth].ground.contains_key(&(x, y)) {
            self.tell(id, format!("{DIM}something lies here. g to take it.{RESET}"));
        }
    }

    fn use_skill(&mut self, id: u64, slot: usize) {
        let (px, py, depth, class, weapon) = {
            let p = &self.players[&id];
            (p.x, p.y, p.depth, p.class, p.weapon)
        };
        let (name, power, kind) = class.skills()[slot];
        if kind == Skill::Heal {
            self.heal(id, power);
            return;
        }
        let mut target = None;
        'find: for dy in -1..=1 {
            for dx in -1..=1 {
                if self.floors[&depth].monsters.contains_key(&(px + dx, py + dy)) {
                    target = Some((px + dx, py + dy));
                    break 'find;
                }
            }
        }
        let Some(at) = target else {
            self.tell(id, format!("{DIM}{name} finds nothing to strike.{RESET}"));
            return;
        };
        let roll = self.rng.range(-3, 3);
        let dmg = (power + weapon + roll).max(1);
        let floor = self.floors.get_mut(&depth).unwrap();
        let m = floor.monsters.get_mut(&at).unwrap();
        m.hp -= dmg;
        let (mname, mhp, gold) = (m.name, m.hp, m.gold);
        if mhp > 0 {
            self.tell(id, format!("{name} hits the {mname} for {RED}{dmg}{RESET}."));
            if kind == Skill::Drain {
                self.heal_self(id, dmg / 2);
            }
            return;
        }
        floor.monsters.remove(&at);
        let pname = {
            let p = self.players.get_mut(&id).unwrap();
            p.gold += gold;
            p.kills += 1;
            if let Some((target, need, have, reward)) = p.quest {
                if target == mname && have + 1 >= need {
                    p.gold += reward;
                    p.quest = None;
                    push_log(
                        &mut p.log,
                        format!("{GRN}contract complete: {reward} gold.{RESET}"),
                    );
                } else if target == mname {
                    p.quest = Some((target, need, have + 1, reward));
                }
            }
            p.name.clone()
        };
        self.say(format!("{pname} slays a {mname}. {YEL}+{gold}g{RESET}"));
        if kind == Skill::Drain {
            self.heal_self(id, dmg / 2);
        }
        // The floor stays dangerous, so clearing it is never a way to farm in safety.
        let mut rng = Rng::new(self.rng.next());
        if depth > 0 {
            self.floors.get_mut(&depth).unwrap().spawn(&mut rng);
        }
    }

    /// The healer's reason to exist: mends whoever nearby needs it most, self included.
    fn heal(&mut self, id: u64, power: i32) {
        let (px, py, depth) = {
            let p = &self.players[&id];
            (p.x, p.y, p.depth)
        };
        let mut best: Option<(u64, i32)> = None;
        for (oid, o) in &self.players {
            let close = o.depth == depth && (o.x - px).abs() <= 3 && (o.y - py).abs() <= 3;
            let hurt = o.max - o.hp;
            if close && hurt > 0 && best.map(|(_, b)| hurt > b).unwrap_or(true) {
                best = Some((*oid, hurt));
            }
        }
        let Some((tid, _)) = best else {
            self.tell(id, format!("{DIM}nobody nearby is wounded.{RESET}"));
            return;
        };
        let amount = power + self.rng.range(0, 6);
        let healer = self.players[&id].name.clone();
        let p = self.players.get_mut(&tid).unwrap();
        p.hp = (p.hp + amount).min(p.max);
        p.dirty = true;
        let target = p.name.clone();
        if tid == id {
            self.tell(id, format!("{GRN}you mend {amount}.{RESET}"));
        } else {
            self.say(format!("{GRN}{healer} mends {target} for {amount}.{RESET}"));
        }
    }

    fn heal_self(&mut self, id: u64, amount: i32) {
        if let Some(p) = self.players.get_mut(&id) {
            p.hp = (p.hp + amount).min(p.max);
        }
    }

    fn quaff(&mut self, id: u64) {
        let p = self.players.get_mut(&id).unwrap();
        if p.potions <= 0 {
            push_log(&mut p.log, format!("{DIM}no salves left.{RESET}"));
            return;
        }
        p.potions -= 1;
        p.hp = (p.hp + 35).min(p.max);
        push_log(&mut p.log, format!("{GRN}the salve knits your wounds.{RESET}"));
    }

    fn take(&mut self, id: u64) {
        let (x, y, depth) = {
            let p = &self.players[&id];
            (p.x, p.y, p.depth)
        };
        let Some(it) = self.floors.get_mut(&depth).unwrap().ground.remove(&(x, y)) else {
            self.tell(id, format!("{DIM}nothing here.{RESET}"));
            return;
        };
        self.equip(id, it);
    }

    fn equip(&mut self, id: u64, it: Item) {
        let p = self.players.get_mut(&id).unwrap();
        let msg = match it.kind {
            ItemKind::Weapon if it.value > p.weapon => {
                p.weapon = it.value;
                format!("{YEL}you take up the {}.{RESET}", it.name)
            }
            ItemKind::Armor if it.value > p.armor => {
                p.armor = it.value;
                format!("{YEL}you strap on the {}.{RESET}", it.name)
            }
            ItemKind::Potion => {
                p.potions += 1;
                format!("{YEL}a {} goes in your pack.{RESET}", it.name)
            }
            // Worse than what you carry, so it becomes coin rather than clutter.
            _ => {
                p.gold += it.cost / 3;
                format!("{DIM}you sell the {} for {}g.{RESET}", it.name, it.cost / 3)
            }
        };
        push_log(&mut p.log, msg);
    }

    fn shop(&mut self, id: u64) {
        let gold = self.players[&id].gold;
        // Buys the best thing affordable, so trading never needs a second screen.
        let mut pick: Option<Item> = None;
        for it in ITEMS {
            let useful = match it.kind {
                ItemKind::Weapon => it.value > self.players[&id].weapon,
                ItemKind::Armor => it.value > self.players[&id].armor,
                ItemKind::Potion => true,
            };
            if useful && it.cost <= gold && pick.map(|b| it.cost > b.cost).unwrap_or(true) {
                pick = Some(it);
            }
        }
        match pick {
            Some(it) => {
                self.players.get_mut(&id).unwrap().gold -= it.cost;
                self.tell(id, format!("{YEL}the trader takes {}g.{RESET}", it.cost));
                self.equip(id, it);
            }
            None => self.tell(id, format!("{DIM}the trader has nothing you can afford.{RESET}")),
        }
    }

    fn board(&mut self, id: u64) {
        if self.players[&id].quest.is_some() {
            self.tell(id, format!("{DIM}you already carry a contract.{RESET}"));
            return;
        }
        let i = self.rng.below(MONSTERS.len() as i32) as usize;
        let need = self.rng.range(3, 6);
        let (name, _, _, gold, _, _) = MONSTERS[i];
        let reward = gold * need * 2;
        self.players.get_mut(&id).unwrap().quest = Some((name, need, 0, reward));
        self.tell(id, format!("{CYN}contract: slay {need} {name}. pays {reward}g.{RESET}"));
    }

    fn descend(&mut self, id: u64) {
        let (x, y, depth) = {
            let p = &self.players[&id];
            (p.x, p.y, p.depth)
        };
        if self.floors[&depth].at(x, y) != STAIRS {
            self.tell(id, format!("{DIM}no way down here.{RESET}"));
            return;
        }
        let next = depth + 1;
        let f = self.floor_mut(next);
        let (sx, sy) = f.rooms.first().map(|r| (r.0 + 1, r.1 + 1)).unwrap_or((1, 1));
        let name = {
            let p = self.players.get_mut(&id).unwrap();
            p.depth = next;
            p.x = sx;
            p.y = sy;
            p.name.clone()
        };
        self.say(format!("{MAG}{name} descends to depth {next}.{RESET}"));
    }
}

// ---- the world's own turn --------------------------------------------------------------------

impl World {
    /// One turn for everything that is not a player. Runs on a timer, so standing still is a
    /// decision rather than a pause.
    pub fn tick(&mut self) {
        let occupied: Vec<(u32, i32, i32, u64)> =
            self.players.values().zip(self.players.keys()).map(|(p, id)| (p.depth, p.x, p.y, *id)).collect();
        let depths: Vec<u32> = self.floors.keys().copied().collect();
        let mut hits: Vec<(u64, i32, &'static str)> = Vec::new();

        for d in depths {
            if d == 0 {
                continue; // town is safe, and needs to be for a new player to find their feet
            }
            let here: Vec<(i32, i32, u64)> = occupied
                .iter()
                .filter(|(pd, _, _, _)| *pd == d)
                .map(|(_, x, y, id)| (*x, *y, *id))
                .collect();
            if here.is_empty() {
                continue;
            }
            let floor = self.floors.get_mut(&d).unwrap();
            let mut moves: Vec<((i32, i32), (i32, i32))> = Vec::new();
            for (&(mx, my), m) in floor.monsters.iter() {
                let Some(&(px, py, pid)) = here
                    .iter()
                    .min_by_key(|(x, y, _)| (x - mx).abs().max((y - my).abs()))
                else {
                    continue;
                };
                let dist = (px - mx).abs().max((py - my).abs());
                if dist <= 1 {
                    hits.push((pid, m.dmg, m.name));
                } else if dist <= 6 {
                    let step = ((mx + (px - mx).signum()), (my + (py - my).signum()));
                    moves.push(((mx, my), step));
                }
            }
            for (from, to) in moves {
                let blocked = floor.monsters.contains_key(&to)
                    || !floor.walkable(to.0, to.1)
                    || here.iter().any(|(x, y, _)| (*x, *y) == to);
                if blocked {
                    continue;
                }
                if let Some(m) = floor.monsters.remove(&from) {
                    floor.monsters.insert(to, m);
                }
            }
        }

        for (pid, dmg, mname) in hits {
            let Some(p) = self.players.get_mut(&pid) else { continue };
            let taken = (dmg - p.armor).max(1);
            p.hp -= taken;
            p.dirty = true;
            push_log(&mut p.log, format!("the {mname} hits you for {RED}{taken}{RESET}."));
            if p.hp <= 0 {
                self.kill(pid);
            }
        }
    }

    /// Death sends you back to town lighter, not out of the world. Nothing is written to disk
    /// either way: a session is all there is.
    fn kill(&mut self, id: u64) {
        let (name, lost) = {
            let p = self.players.get_mut(&id).unwrap();
            let lost = p.gold / 2;
            p.gold -= lost;
            p.hp = p.max;
            p.depth = 0;
            p.x = MAP_W as i32 / 2;
            p.y = MAP_H as i32 / 2;
            p.quest = None;
            (p.name.clone(), lost)
        };
        self.say(format!("{RED}{name} falls in the dark, and wakes in town {lost}g poorer.{RESET}"));
    }

    /// Whether this player has anything new to look at.
    pub fn take_dirty(&mut self, id: u64) -> bool {
        self.players.get_mut(&id).map(|p| std::mem::take(&mut p.dirty)).unwrap_or(false)
    }

    pub fn dirty_all(&mut self) {
        for p in self.players.values_mut() {
            p.dirty = true;
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn town_has_its_landmarks() {
        let mut rng = Rng::new(7);
        let f = Floor::new(0, &mut rng);
        let mut shop = 0;
        let mut board = 0;
        let mut stairs = 0;
        let mut doors = 0;
        for &t in &f.grid {
            match t {
                SHOP => shop += 1,
                BOARD => board += 1,
                STAIRS => stairs += 1,
                DOOR => doors += 1,
                _ => {}
            }
        }
        assert_eq!((shop, board, stairs), (1, 1, 1), "one of each landmark");
        assert_eq!(doors, 3, "every building needs a way in");
    }

    #[test]
    fn a_dungeon_floor_is_connected_enough_to_play() {
        // Rooms are joined in sequence, so every room centre must be reachable from the first.
        let mut rng = Rng::new(99);
        let f = Floor::new(3, &mut rng);
        assert!(f.rooms.len() >= 6);
        let start = f.rooms[0];
        let mut seen = vec![false; MAP_W * MAP_H];
        let mut stack = vec![(start.0 + start.2 / 2, start.1 + start.3 / 2)];
        while let Some((x, y)) = stack.pop() {
            if !f.walkable(x, y) {
                continue;
            }
            let i = y as usize * MAP_W + x as usize;
            if seen[i] {
                continue;
            }
            seen[i] = true;
            stack.push((x + 1, y));
            stack.push((x - 1, y));
            stack.push((x, y + 1));
            stack.push((x, y - 1));
        }
        for r in &f.rooms {
            let (cx, cy) = (r.0 + r.2 / 2, r.1 + r.3 / 2);
            assert!(seen[cy as usize * MAP_W + cx as usize], "room at {cx},{cy} is walled off");
        }
    }

    #[test]
    fn floors_are_reproducible_from_a_seed() {
        let a = Floor::new(2, &mut Rng::new(1234)).grid;
        let b = Floor::new(2, &mut Rng::new(1234)).grid;
        assert_eq!(a, b, "same seed must generate the same floor");
    }

    #[test]
    fn joining_sanitises_the_name_and_seats_the_player() {
        let mut w = World::new(5);
        let id = w.join("Ryn\x1b[31m;rm -rf", Class::Warrior);
        let p = &w.players[&id];
        // The property that matters is that no escape sequence survives to be rendered on
        // someone else's terminal -- not that the leftover digits look tidy.
        assert!(
            !p.name.chars().any(|c| c.is_control() || c == '['),
            "no control byte may reach another player's screen, got {:?}",
            p.name
        );
        assert!(p.name.chars().all(|c| c.is_ascii_alphanumeric() || c == '_' || c == '-'));
        assert_eq!(p.hp, 140);
        assert!(w.chat.iter().any(|l| l.contains("arrives in town")));
    }

    /// Put a player on a known floor tile, so movement and combat tests do not depend on where
    /// generation happened to seat them.
    fn seated(depth: u32) -> (World, u64) {
        let mut w = World::new(4242);
        let id = w.join("tester", Class::Warrior);
        let (x, y) = {
            let f = w.floor_mut(depth);
            f.monsters.clear();
            f.ground.clear();
            f.rooms.first().map(|r| (r.0 + 2, r.1 + 2)).unwrap_or((MAP_W as i32 / 2, MAP_H as i32 / 2))
        };
        let p = w.players.get_mut(&id).unwrap();
        p.depth = depth;
        p.x = x;
        p.y = y;
        (w, id)
    }

    #[test]
    fn the_player_can_move_on_every_axis() {
        // The prototype shipped able to go left and right only, and it took measuring the
        // rendered frame to see it, so this asserts against the frame rather than the position.
        let (mut w, id) = seated(1);
        let glyph_at = |w: &mut World| -> (usize, usize) {
            let s = w.render(id);
            for y in 0..SCREEN_H {
                for x in 0..SCREEN_W {
                    if s.get(x, y).0 == '@' {
                        return (x, y);
                    }
                }
            }
            panic!("the player is not on screen at all");
        };
        let mut seen = Vec::new();
        for (key, axis) in [(Key::Up, 1), (Key::Down, 1), (Key::Left, 0), (Key::Right, 0)] {
            let before = glyph_at(&mut w);
            let (bx, by) = (w.players[&id].x, w.players[&id].y);
            w.act(id, key);
            if (bx, by) == (w.players[&id].x, w.players[&id].y) {
                continue; // walked into a wall; the next direction still gets its turn
            }
            let after = glyph_at(&mut w);
            assert_ne!(before, after, "{key:?} moved the player but not the glyph");
            let moved = if axis == 0 { after.0 != before.0 } else { after.1 != before.1 };
            assert!(moved, "{key:?} moved the glyph along the wrong axis");
            seen.push(axis);
        }
        // Without this the test passes when every direction happens to face a wall, which is
        // exactly the shape of the bug it exists to catch.
        assert!(seen.contains(&0), "no horizontal move was ever exercised");
        assert!(seen.contains(&1), "no vertical move was ever exercised");
    }

    #[test]
    fn walking_into_a_monster_attacks_it() {
        let (mut w, id) = seated(1);
        let (x, y) = (w.players[&id].x, w.players[&id].y);
        let f = w.floors.get_mut(&1).unwrap();
        f.put(x + 1, y, FLOOR);
        f.monsters.insert(
            (x + 1, y),
            Monster { name: "rat", glyph: b'r', hp: 999, gold: 5, dmg: 3, colour: DIM },
        );
        w.act(id, Key::Right);
        assert_eq!((w.players[&id].x, w.players[&id].y), (x, y), "you do not walk through it");
        assert!(w.floors[&1].monsters[&(x + 1, y)].hp < 999, "and you hit it");
    }

    #[test]
    fn a_healer_mends_the_worst_hurt_nearby_not_only_itself() {
        // The whole reason the class exists; if it only healed itself it would be a bad mage.
        let mut w = World::new(9);
        let healer = w.join("mercy", Class::Healer);
        let hurt = w.join("victim", Class::Warrior);
        for id in [healer, hurt] {
            let p = w.players.get_mut(&id).unwrap();
            p.depth = 1;
            p.x = 10;
            p.y = 10;
        }
        w.floor_mut(1);
        w.players.get_mut(&hurt).unwrap().hp = 20;
        w.act(healer, Key::Char('3'));
        assert!(w.players[&hurt].hp > 20, "the wounded ally must be the target");
        assert_eq!(w.players[&healer].hp, w.players[&healer].max);
    }

    #[test]
    fn town_is_safe_and_the_dark_is_not() {
        let mut w = World::new(77);
        let id = w.join("greenhorn", Class::Mage);
        let (x, y) = (w.players[&id].x, w.players[&id].y);
        w.floor_mut(0).monsters.insert(
            (x + 1, y),
            Monster { name: "rat", glyph: b'r', hp: 10, gold: 1, dmg: 500, colour: DIM },
        );
        w.tick();
        assert_eq!(w.players[&id].hp, w.players[&id].max, "nothing may attack in town");

        w.players.get_mut(&id).unwrap().depth = 1;
        let (px, py) = (w.players[&id].x, w.players[&id].y);
        w.floor_mut(1).monsters.insert(
            (px + 1, py),
            Monster { name: "ghoul", glyph: b'g', hp: 10, gold: 1, dmg: 9, colour: YEL },
        );
        w.tick();
        assert!(w.players[&id].hp < w.players[&id].max, "the dungeon must bite");
    }

    #[test]
    fn death_returns_you_to_town_rather_than_ending_the_session() {
        let mut w = World::new(3);
        let id = w.join("doomed", Class::Mage);
        {
            let p = w.players.get_mut(&id).unwrap();
            p.depth = 2;
            p.hp = 1;
            p.gold = 100;
            p.x = 5;
            p.y = 5;
        }
        w.floor_mut(2).monsters.insert(
            (6, 5),
            Monster { name: "warden", glyph: b'W', hp: 50, gold: 1, dmg: 99, colour: RED },
        );
        w.tick();
        let p = &w.players[&id];
        assert_eq!(p.depth, 0, "death is a setback, not a disconnect");
        assert_eq!(p.hp, p.max);
        assert_eq!(p.gold, 50, "half the purse stays in the dark");
    }

    #[test]
    fn chat_is_a_mode_and_reaches_everyone() {
        let mut w = World::new(11);
        let a = w.join("ayla", Class::Mage);
        let b = w.join("bran", Class::Warrior);
        w.act(a, Key::Char('t'));
        assert!(w.players[&a].chatting);
        for c in "hi all".chars() {
            w.act(a, Key::Char(c));
        }
        // While chatting, letters must type rather than walk.
        let before = (w.players[&a].x, w.players[&a].y);
        w.act(a, Key::Enter);
        assert_eq!((w.players[&a].x, w.players[&a].y), before);
        assert!(!w.players[&a].chatting);
        assert!(
            w.players[&b].log.iter().any(|l| l.contains("hi all")),
            "everyone in the Reach hears it"
        );
    }

    #[test]
    fn a_frame_fits_the_screen_and_says_who_you_are() {
        let (mut w, id) = seated(0);
        let s = w.render(id);
        assert_eq!((s.w, s.h), (SCREEN_W, SCREEN_H));
        let top: String = (0..SCREEN_W).map(|x| s.get(x, 0).0).collect();
        assert!(top.contains("tester") && top.contains("warrior"), "status line reads {top:?}");
        let prompt: String = (0..SCREEN_W).map(|x| s.get(x, SCREEN_H - 1).0).collect();
        assert!(prompt.contains("quit"), "a player must be told how to leave: {prompt:?}");
    }

    /// The map pane only. The status line, side panel and log answer to the host on their own
    /// schedule, and a guess is a claim about the map and nothing else.
    fn pane(s: &Screen) -> Vec<(char, term::Style)> {
        let mut v = Vec::new();
        for y in 1..=VIEW_H {
            for x in 0..VIEW_W {
                v.push(s.get(x, y));
            }
        }
        v
    }

    /// The property the whole optimistic echo rests on: where the client says it may show a
    /// step, the host's own next frame agrees, cell for cell.
    fn the_host_agrees(w: &mut World, id: u64, key: Key) {
        let before = w.render(id);
        let Guess::Step { from, to } = guess(&before, key) else {
            panic!("{key:?} was declined at {:?}", glyph_at(&before));
        };
        let mut shown = before.clone();
        apply_guess(&mut shown, from, to);
        w.act(id, key);
        let after = w.render(id);
        assert_eq!(
            pane(&shown),
            pane(&after),
            "the client showed a step the host did not make: guessed {from:?} -> {to:?}"
        );
    }

    #[test]
    fn a_guessed_step_is_the_step_the_host_makes() {
        let (mut w, id) = arena();
        for key in [Key::Right, Key::Left, Key::Up, Key::Down, Key::Char('d'), Key::Char('w')] {
            the_host_agrees(&mut w, id, key);
        }
    }

    #[test]
    fn a_guess_stops_at_a_wall() {
        let (mut w, id) = arena();
        let (x, y) = (w.players[&id].x, w.players[&id].y);
        w.floors.get_mut(&1).unwrap().grid[y as usize * MAP_W + (x + 1) as usize] = WALL;
        let s = w.render(id);
        assert_eq!(guess(&s, Key::Right), Guess::Decline);
        // And declining is not the same as going blind: the other three directions still work.
        assert!(matches!(guess(&s, Key::Left), Guess::Step { .. }));
    }

    #[test]
    fn a_guess_never_steps_into_a_monster() {
        // Walking into one attacks it and the player does not move, so showing the step would be
        // a lie the host corrects a round trip later.
        let (mut w, id) = arena();
        let (x, y) = (w.players[&id].x, w.players[&id].y);
        w.floors.get_mut(&1).unwrap().monsters.insert(
            (x + 1, y),
            Monster { name: "rat", glyph: b'r', hp: 18, gold: 5, dmg: 3, colour: DIM },
        );
        let s = w.render(id);
        assert_eq!(guess(&s, Key::Right), Guess::Decline);
        let before = (w.players[&id].x, w.players[&id].y);
        w.act(id, Key::Right);
        assert_eq!((w.players[&id].x, w.players[&id].y), before, "the host did not move either");
    }

    #[test]
    fn a_guess_never_steps_onto_another_player() {
        let (mut w, id) = arena();
        let other = w.join("stranger", Class::Mage);
        let (x, y) = (w.players[&id].x, w.players[&id].y);
        {
            let p = w.players.get_mut(&other).unwrap();
            p.depth = 1;
            p.x = x + 1;
            p.y = y;
        }
        let s = w.render(id);
        assert_eq!(guess(&s, Key::Right), Guess::Decline, "an unknown glyph is never stepped on");
    }

    #[test]
    fn a_guess_declines_the_step_the_host_answers_by_scrolling() {
        // The camera holds still until the player nears an edge and then slides the world
        // instead of the glyph. The client cannot see the camera, so it must decline exactly
        // there -- and this checks the host really does keep the glyph where it was.
        let (mut w, id) = arena();
        w.players.get_mut(&id).unwrap().x = 39;
        let s = w.render(id);
        let at = glyph_at(&s).unwrap();
        assert_eq!(at.0, 39, "the glyph must be sitting on the band's edge for this to test it");
        assert_eq!(guess(&s, Key::Right), Guess::Decline);
        w.act(id, Key::Right);
        let after = w.render(id);
        assert_eq!(glyph_at(&after), Some(at), "the world scrolled and the glyph stayed put");
    }

    #[test]
    fn a_guess_still_steps_where_the_camera_is_pinned_to_the_map_edge() {
        // Outside the band the frame itself proves the camera is clamped: `recentre` would have
        // pulled the glyph back otherwise. Refusing here would give up most of the map.
        let (mut w, id) = arena();
        w.players.get_mut(&id).unwrap().x = 3;
        let s = w.render(id);
        assert_eq!(glyph_at(&s).unwrap().0, 3, "the camera is against the west wall");
        the_host_agrees(&mut w, id, Key::Left);
    }

    #[test]
    fn chat_mode_is_never_guessed() {
        // The same letters that walk are the letters that type, and the prompt is the host's own
        // statement of which it is doing.
        let (mut w, id) = arena();
        w.act(id, Key::Char('t'));
        let s = w.render(id);
        assert!(w.players[&id].chatting);
        for key in [Key::Char('d'), Key::Char('w'), Key::Right, Key::Up] {
            assert_eq!(guess(&s, key), Guess::Blind, "{key:?} typed a letter, it did not walk");
        }
    }

    #[test]
    fn anything_but_a_step_stops_the_guessing() {
        // These change the screen in ways the client cannot read -- a skill kills and respawns,
        // the stairs move the whole map, `t` changes what the next letter means -- so each must
        // be reported as blind rather than merely declined.
        let (mut w, id) = arena();
        let s = w.render(id);
        for key in [
            Key::Char('1'),
            Key::Char('g'),
            Key::Char('>'),
            Key::Char('t'),
            Key::Enter,
            Key::Redraw,
            Key::Char('p'),
        ] {
            assert_eq!(guess(&s, key), Guess::Blind, "{key:?} must stop the guessing");
        }
    }

    #[test]
    fn every_glyph_a_player_can_stand_on_is_one_it_may_step_onto() {
        // The list is the allowed set, so a new tile or item added to the game and forgotten
        // here costs a guess, never a wrong one.
        for k in [ItemKind::Weapon, ItemKind::Armor, ItemKind::Potion] {
            assert!(standable(item_glyph(k)), "{:?} lies on walkable ground", item_glyph(k));
        }
        for t in [FLOOR, TOWN, DOOR, SHOP, BOARD, STAIRS] {
            assert!(standable(t as char), "{} is walkable", t as char);
        }
        assert!(!standable(WALL as char));
        assert!(!standable('@'), "the glyph is never its own destination");
        for m in MONSTERS {
            assert!(!standable(m.1 as char), "{} is a monster, not a floor", m.1 as char);
        }
    }

    #[test]
    fn quitting_is_reported_to_the_caller() {
        let (mut w, id) = seated(0);
        assert!(w.act(id, Key::Char('w')));
        assert!(!w.act(id, Key::Char('q')));
        assert!(!w.act(id, Key::Quit));
    }
}
