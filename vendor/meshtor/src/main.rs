//! meshtor CLI.

use std::io::{self, BufRead, IsTerminal};
use std::time::Duration;
use zeroize::Zeroizing;

use meshtor::capability::{self, ProbeConfig};

fn main() {
    let mut args: Vec<String> = std::env::args().collect();
    if args.get(1).is_some_and(|v| v == "fast") {
        if !args.get(2).is_some_and(|op| tfc_network(op)) {
            eprintln!("Use meshtor fast followed by a network command.");
            std::process::exit(2);
        }
        eprintln!("Offering fast cover for one minute from the first connection. Each consenting link can use 60 MB plus overhead, even idle.");
        meshtor::tfc::offer_on_first_link();
        args.remove(1);
    }
    if args.get(1).is_some_and(|v| v == "tfc") {
        match tfc_command(&args[2..]) {
            Ok(true) => {
                meshtor::tfc::set_cover(true);
                args.remove(1);
            }
            Ok(false) => return,
            Err(e) => {
                eprintln!("TFC: {e}");
                std::process::exit(2);
            }
        }
    }
    match args.get(1).map(String::as_str).unwrap_or("help") {
        "status" => cmd_status(),
        "serve" => cmd_serve(&args),
        "connect" => cmd_connect(&args),
        "socks" => cmd_socks(&args),
        "keygen" => cmd_keygen(),
        "bench" => cmd_bench(),
        "host" => cmd_host(&args),
        "play" => cmd_play(&args),
        "room" => cmd_room(&args),
        "chat" => cmd_chat(&args),
        "directory" => cmd_directory(&args),
        "find" => cmd_find(&args),
        _ => usage(),
    }
}

// Offline roles never require a Tor build. Only the framing check and opaque
// copy are available to the relay. Key passwords never enter argv.
fn tfc_network(op: &str) -> bool {
    matches!(
        op,
        "serve" | "connect" | "room" | "chat" | "host" | "play" | "directory" | "find"
    )
}

#[cfg(any(target_os = "linux", test))]
fn tfc_allowed(boot: &str, mesh_os: bool, op: &str) -> bool {
    let has = |v| boot.split_ascii_whitespace().any(|arg| arg == v);
    match (has("meshtor.source"), has("meshtor.destination")) {
        (true, true) => false,
        (true, false) => matches!(op, "keygen" | "fingerprint" | "seal" | "emit"),
        (false, true) => matches!(op, "fingerprint" | "open" | "collect"),
        (false, false) => !mesh_os || tfc_network(op) || matches!(op, "relay" | "emit" | "collect"),
    }
}

#[test]
fn tfc_boot_roles_keep_key_operations_off_the_relay() {
    for op in ["open", "seal", "keygen", "fingerprint"] {
        assert!(tfc_allowed("quiet", false, op));
        for boot in ["boot=live", "meshtor.private", "meshtor.offline", ""] {
            assert!(!tfc_allowed(boot, true, op));
        }
    }
    for op in ["serve", "connect", "relay"] {
        assert!(tfc_allowed("boot=live", true, op));
        assert!(!tfc_allowed("meshtor.source", true, op));
        assert!(!tfc_allowed("meshtor.destination", true, op));
    }
    for op in ["open", "collect"] {
        assert!(!tfc_allowed("meshtor.source", true, op));
        assert!(tfc_allowed("meshtor.destination", true, op));
    }
    for op in ["seal", "emit"] {
        assert!(tfc_allowed("meshtor.source", true, op));
        assert!(!tfc_allowed("meshtor.destination", true, op));
    }
}

fn tfc_command(args: &[String]) -> io::Result<bool> {
    use meshtor::{crypto::NetworkKey, handoff};
    use std::path::Path;
    let op = args.first().map(String::as_str).unwrap_or("help");
    if matches!(op, "help" | "--help") {
        eprintln!("MeshTor offline file transfer (independent of Tinfoil Chat)");
        eprintln!("  meshtor tfc keygen KEY             create a protected shared key");
        eprintln!("  meshtor tfc fingerprint KEY        compare over an independent channel");
        eprintln!("  meshtor tfc seal KEY INPUT PACKET  prepare an opaque file offline");
        eprintln!("  meshtor tfc relay PACKET COPY      copy without a key or authentication");
        eprintln!("  meshtor tfc emit PACKET            write one packet to a binary pipe");
        eprintln!("  meshtor tfc collect PACKET         read one packet from a binary pipe");
        eprintln!("  meshtor tfc open KEY PACKET OUT    verify and save once, offline");
        eprintln!(
            "Use meshtor tfc COMMAND for fixed outgoing cover. Allow 22.41 MB/hour per outgoing link plus overhead."
        );
        return Ok(false);
    }
    #[cfg(target_os = "linux")]
    if !tfc_allowed(
        &std::fs::read_to_string("/proc/cmdline")?,
        Path::new("/etc/meshtor-version").try_exists()?,
        op,
    ) {
        return Err(io::Error::new(
            io::ErrorKind::PermissionDenied,
            "command unavailable in this boot role",
        ));
    }
    // This prefix requests fixed outgoing cover for this network command.
    if tfc_network(op) {
        return Ok(true);
    }
    let usage = || io::Error::other("use meshtor tfc help");
    if op == "emit" && args.len() == 2 && !io::stdout().is_terminal() {
        let wire = handoff::read(Path::new(&args[1]), handoff::MAX_WIRE)?;
        handoff::emit(io::stdout().lock(), &wire)?;
        return Ok(false);
    }
    if op == "collect" && args.len() == 2 && !io::stdin().is_terminal() {
        let wire = handoff::collect(io::stdin().lock())?;
        handoff::save(Path::new(&args[1]), &wire)?;
        return Ok(false);
    }
    if op == "relay" && args.len() == 3 {
        let wire = handoff::read(Path::new(&args[1]), handoff::MAX_WIRE)?;
        handoff::check_packet(&wire)?;
        handoff::save(Path::new(&args[2]), &wire)?;
        return Ok(false);
    }
    match (op, args.len()) {
        ("keygen" | "fingerprint", 2) | ("seal" | "open", 4) => (),
        _ => return Err(usage()),
    }
    let path = Path::new(&args[1]);
    let password = Zeroizing::new(credential("-", "TFC key password"));
    if op == "keygen" {
        let again = Zeroizing::new(credential("-", "Confirm password"));
        if *password != *again {
            return Err(io::Error::other("passwords do not match"));
        }
        let key = NetworkKey::random();
        handoff::save(path, &handoff::protect_key(&key, &password)?)?;
        println!("{}", handoff::fingerprint(&key));
        return Ok(false);
    }
    let key = handoff::unlock(&handoff::read(path, 80)?, &password)?;
    match op {
        "fingerprint" => println!("{}", handoff::fingerprint(&key)),
        "seal" => {
            let bytes = handoff::read(Path::new(&args[2]), handoff::MAX_INPUT)?;
            handoff::save(Path::new(&args[3]), &handoff::seal(&key, &bytes)?)?;
        }
        "open" => {
            let wire = handoff::read(Path::new(&args[2]), handoff::MAX_WIRE)?;
            handoff::deliver(&key, path, &wire, Path::new(&args[3]))?;
        }
        _ => return Err(usage()),
    }
    Ok(false)
}

fn usage() {
    eprintln!("meshtor — private mesh networking over Tor");
    eprintln!();
    eprintln!("  Use - for a private prompt in place of a password or network id.");
    eprintln!("  For example, meshtor connect - - or meshtor serve --password -");
    eprintln!("  A pipe supplies one line per prompt, network id first if both are read.");
    eprintln!("  Hosts show generated credentials on a terminal only. --show-secrets");
    eprintln!("  explicitly reveals all host credentials, even in redirected output.");
    eprintln!();
    eprintln!("  meshtor serve [--name N] [--password P] [--rotate | --network ID]");
    eprintln!("                                   start a network");
    eprintln!("  meshtor connect <ID> <PASSWORD> [--socks HOST:PORT] [--settle S] [--hold S]");
    eprintln!("                                   join a network (ID is .onion or mtn1...)");
    eprintln!("  --no-gossip on serve or connect disables onion sharing and automatic direct upgrades.");
    eprintln!("  --web-forward LOCAL:PEER:REMOTE    loopback read-only HTTP, per-connection cache");
    eprintln!("  meshtor socks [--listen ADDR] [--allow-clearnet]");
    eprintln!("                                   expose the embedded Tor as a SOCKS5 proxy");
    eprintln!("  meshtor status                   what this machine can actually do");
    eprintln!("  meshtor keygen                   derive a node address from a fresh key");
    eprintln!("  meshtor fast COMMAND ...         offer a faster minute to consenting peers (60 MB per link plus overhead)");
    eprintln!("  meshtor tfc help                 offline file transfer and link protection");
    eprintln!("  meshtor bench                    local performance measurements");
    eprintln!("  meshtor host [--name N] [--password P] [--rotate | --network ID] [--seed W]");
    eprintln!("                                   start a network and serve the dungeon on it");
    eprintln!("  meshtor play <ID> <PASSWORD> [--as NAME] [--class C]");
    eprintln!("                                   join that network and play");
    eprintln!("  meshtor room [--room NAME] [--topic T] [--config FILE] [--set KEY=VALUE]");
    eprintln!("               [--name N] [--password P] [--rotate | --network ID]");
    eprintln!("               [--publish DIR] [--tag T]... [--category C]");
    eprintln!("                                   start a network and open a chatroom on it");
    eprintln!("  meshtor chat <ID> <PASSWORD> [--nick NAME]");
    eprintln!("                                   join that network and sit in the room");
    eprintln!("  meshtor find [WORDS] [--directory NAME|ID:PASSWORD] [--list] [--raw] [--go]");
    eprintln!("               [--nick NAME] [--as-node NAME]");
    eprintln!("                                   search a directory somebody gave you");
    eprintln!("  meshtor directory [--title T] [--config FILE] [--set KEY=VALUE]");
    eprintln!("                                   run a directory of your own");
    eprintln!();
    eprintln!("host, play, room and chat need nothing else installed: no ssh, no python, no");
    eprintln!("terminal multiplexer. They ride the mesh, so a host never learns anyone's IP.");
    eprintln!();
    eprintln!("A ROOM AND WHO CONTROLS IT");
    eprintln!();
    eprintln!("  Whoever runs `meshtor room` owns it. Every setting can be written in a file,");
    eprintln!("  given on the command line, or changed from inside the room while people are");
    eprintln!("  in it. `meshtor room --print-config` lists the lot with one line of help each.");
    eprintln!();
    eprintln!("    meshtor room --room '#nightshift' --topic 'what are you building tonight'");
    eprintln!("    meshtor room --config nightshift.conf --set capacity=8");
    eprintln!();
    eprintln!(
        "  On a terminal, a room shows a new op token. Type `/op TOKEN` inside the room and the"
    );
    eprintln!("  controls are yours: /topic, /set, /kick, /mute, /lock. It is a second secret,");
    eprintln!("  separate from the password, so being able to walk in is not the same as being");
    eprintln!("  able to run the place.");
    eprintln!();
    eprintln!("  A room contacts a directory only with --publish. Arti keeps local Tor state.");
    eprintln!();
    eprintln!("BEING FOUND, WHICH COSTS SOMETHING (opt-in, --publish)");
    eprintln!();
    eprintln!("  A room that does not publish itself has nothing to look up and no directory to");
    eprintln!("  trust. A room may choose to be findable, and at that moment it has chosen a");
    eprintln!("  directory to trust. That is a real cost and it is worth saying plainly:");
    eprintln!();
    eprintln!("    A directory knows what exists, sees who asks, and can be seized, subpoenaed");
    eprintln!("    or filled with rooms that were never there. It cannot be audited. Nothing");
    eprintln!("    you get from one is evidence of anything until you have joined the room.");
    eprintln!();
    eprintln!("  So: no directory ships in this binary, there is no default and no fallback,");
    eprintln!("  and anybody can run one. Somebody has to hand you a directory exactly as");
    eprintln!("  somebody hands you a room.");
    eprintln!();
    eprintln!("    meshtor room --publish friends --tag rust --tag berlin --category dev");
    eprintln!("    meshtor find rust                     search the one you have configured");
    eprintln!("    meshtor find tag:chess is:busy        narrow it");
    eprintln!("    meshtor find --list rust | grep ...   the same answer, for a pipe");
    eprintln!();
    eprintln!("  Searching sends no search. The whole list is fetched and filtered on this");
    eprintln!("  machine, so the directory learns that somebody asked and never what for, and");
    eprintln!("  every keystroke is instant. Each search presents a fresh node to limit");
    eprintln!("  linkability. --as-node NAME pins a reusable onion identity instead.");
    eprintln!();
    eprintln!("  A listing includes the fixed network id and room details. A rotating seed");
    eprintln!("  cannot be listed. Only --set listed-password=on shares admission with every");
    eprintln!("  reader. Use a unique password for a public room. The listing includes no");
    eprintln!("  IP, no location, and nothing measured about anybody in the room. `listed-people`");
    eprintln!("  chooses between a head count, a rough bucket and saying nothing at all.");
    eprintln!();
    eprintln!("  There is no geography here and there will not be. Either the room would reveal");
    eprintln!("  where its host is, which is the thing Tor exists to hide, or the searcher would");
    eprintln!("  reveal where they are. `berlin` and `pacific` are self-declared tags exactly");
    eprintln!("  like `rust` and `chess`: never measured, never verified, never checked.");
    eprintln!("  \"Radius\" means nothing without a position, so what widens a thin search is the");
    eprintln!("  tags that keep turning up beside the ones you typed. Press tab to take one.");
    eprintln!();
    eprintln!("  `/set listed off` inside a room takes it out of the directory on the next");
    eprintln!("  refresh. It does not take it out of anybody's screenshot.");
    eprintln!();
    eprintln!("By default the network id IS the onion address: it names the network and locates");
    eprintln!("it, so a room that keeps to itself has nothing to look up. It is also");
    eprintln!("permanent -- derived from the stored network key, so the same --name always");
    eprintln!("yields the same id across restarts, reboots and IP changes. Back up the key");
    eprintln!("directory and the network survives losing the machine entirely.");
    eprintln!();
    eprintln!("--socks joins through an external Tor instead of the embedded one. It needs no");
    eprintln!("embedded Tor at all, so it works on targets where arti cannot bootstrap.");
    eprintln!();
    eprintln!("ROTATING IDS (opt-in, --rotate)");
    eprintln!();
    eprintln!("  A permanent address is permanently locatable: if it turns up in a screenshot,");
    eprintln!("  a scrollback or a bug report, whoever saw it can find the network forever, and");
    eprintln!("  the only cure is a new network and a new address for everybody.");
    eprintln!();
    eprintln!("  --rotate replaces the id with a 32-byte seed, printed as mtn1... . The onion");
    eprintln!("  address is derived from that seed and the day, so every member computes today's");
    eprintln!("  address for themselves -- still nothing to look up. The seed does not expire;");
    eprintln!("  the address does. An address that escapes burns a day, not the network.");
    eprintln!();
    eprintln!("    meshtor serve --rotate                 mint one and start serving");
    eprintln!("    meshtor serve --network - --password -  bring the same network back");
    eprintln!("    meshtor serve --network - --show-address  resolve an id offline");
    eprintln!();
    eprintln!("  Rotating is NOT revoking. Anyone who ever held the seed computes every address");
    eprintln!("  the network will ever have, offline, forever. Removing a member still means");
    eprintln!("  minting a new seed and handing it out.");
}

fn cmd_status() {
    let caps = capability::probe(&ProbeConfig::default());
    print!("{}", caps.report());
    println!("Mesh link v6 uses encrypted padded records and key updates. Standard sends on demand.");
    println!("Use meshtor tfc COMMAND for fixed outgoing cover or meshtor fast COMMAND for a mutual fast minute.");
}

fn cmd_keygen() {
    let id = meshtor::Identity::generate();
    println!("node address: {}", id.addr_string());
    println!();
    println!("This example uses an unbound key. A live mesh address depends on both");
    println!("the node public key and the network key. Peers can link uses of the same address.");
}

#[cfg(feature = "tor")]
fn stamp() -> String {
    let now = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .unwrap_or_default()
        .as_secs();
    format!(
        "{:02}:{:02}:{:02}",
        (now / 3600) % 24,
        (now / 60) % 60,
        now % 60
    )
}

fn arg_value(args: &[String], key: &str) -> Option<String> {
    args.iter()
        .position(|a| a == key)
        .and_then(|i| args.get(i + 1))
        .cloned()
}

// Keep credentials out of process listings and shell history. Do not put the result
// back into the argument list, where a password could be mistaken for another flag.
fn read_secret_line(reader: impl BufRead) -> io::Result<String> {
    let mut line = Zeroizing::new(String::new());
    reader.take(4098).read_line(&mut line)?;
    if line.ends_with('\n') {
        line.pop();
        if line.ends_with('\r') {
            line.pop();
        }
    }
    if line.len() > 4096 || line.trim().is_empty() {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "missing or oversized credential",
        ));
    }
    Ok(std::mem::take(&mut line))
}

fn credential(value: &str, label: &str) -> String {
    let input = if value != "-" {
        Ok(value.to_owned())
    } else if io::stdin().is_terminal() {
        rpassword::prompt_password(format!("{label}: "))
    } else {
        read_secret_line(io::stdin().lock())
    };
    match input {
        Ok(s) if !s.trim().is_empty() && s.len() <= 4096 => s,
        _ => {
            eprintln!("Could not read {label}. Supply a nonempty value up to 4096 bytes.");
            std::process::exit(2);
        }
    }
}

#[cfg(feature = "tor")]
fn host_password(args: &[String]) -> Option<String> {
    args.iter().position(|a| a == "--password").map(|i| {
        let value = args.get(i + 1).filter(|v| !v.starts_with("--"));
        credential(value.map(String::as_str).unwrap_or(""), "network password")
    })
}

#[cfg(feature = "tor")]
fn visible_secret<'a>(value: &'a str, generated: bool, tty: bool, reveal: bool) -> &'a str {
    if reveal || (generated && tty) {
        value
    } else {
        "[hidden]"
    }
}

#[cfg(feature = "tor")]
fn print_credentials(args: &[String], mesh: &meshtor::Mesh, operator: Option<(&str, bool)>) {
    let tty = io::stdout().is_terminal();
    let reveal = args.iter().any(|s| s == "--show-secrets");
    let generated = !args.iter().any(|s| s == "--password");
    let id = if mesh.next_rotation_in().is_some() {
        visible_secret(
            mesh.network_id(),
            !args.iter().any(|s| s == "--network"),
            tty,
            reveal,
        )
    } else {
        mesh.network_id()
    };
    println!("  network id : {id}");
    if let Some(left) = mesh.next_rotation_in() {
        println!(
            "  address    : {}   (rotates in {})",
            mesh.current_address(),
            countdown(left.as_secs())
        );
    }
    println!(
        "  password   : {}",
        visible_secret(mesh.password(), generated, tty, reveal)
    );
    if let Some((token, fresh)) = operator {
        println!(
            "  op token   : {}",
            visible_secret(token, fresh, tty, reveal)
        );
    }
    if !tty
        && !reveal
        && (generated
            || args.iter().any(|s| s == "--rotate")
            || matches!(operator, Some((_, true))))
    {
        eprintln!(
            "Generated secrets hidden. Use a private terminal or supply credentials explicitly."
        );
    }
}

fn public_id(id: &str) -> &str {
    if meshtor::rotate::looks_like_token(id) {
        "[rotating network]"
    } else {
        id
    }
}

#[cfg(test)]
mod credential_tests {
    use super::*;

    #[test]
    fn piped_secrets_preserve_spaces_and_stop_at_each_line() {
        let mut lines = io::Cursor::new(b"first\r\n second \n");
        assert_eq!(read_secret_line(&mut lines).unwrap(), "first");
        assert_eq!(read_secret_line(&mut lines).unwrap(), " second ");
        assert!(read_secret_line(&mut lines).is_err());
        assert!(read_secret_line(io::Cursor::new(b" \n")).is_err());
        assert!(read_secret_line(io::Cursor::new(vec![b'a'; 4097])).is_err());
        assert_eq!(public_id("Mtn1private"), "[rotating network]");
    }

    #[cfg(feature = "tor")]
    #[test]
    fn only_generated_credentials_appear_on_a_terminal_without_opt_in() {
        for generated in [false, true] {
            for tty in [false, true] {
                assert_eq!(
                    visible_secret("example", generated, tty, false) == "example",
                    generated && tty
                );
                assert_eq!(visible_secret("example", generated, tty, true), "example");
            }
        }
    }
}

/// Every occurrence of a repeatable flag, in the order they were written.
#[cfg(feature = "tor")]
fn arg_values(args: &[String], key: &str) -> Vec<String> {
    args.iter()
        .enumerate()
        .filter(|(_, a)| a.as_str() == key)
        .filter_map(|(i, _)| args.get(i + 1).cloned())
        .collect()
}

#[cfg(all(feature = "tor", target_os = "linux"))]
const TUN_NAME: &str = "meshtor0";
#[cfg(all(feature = "tor", target_os = "linux"))]
const TUN_MTU: u16 = 1280;

#[cfg(feature = "tor")]
fn countdown(secs: u64) -> String {
    format!("{}h {:02}m", secs / 3600, (secs % 3600) / 60)
}

/// An arti service nickname for a room, derived from the room's own name.
///
/// Arti's nickname grammar is strict and its on-disk state is locked per nickname, so this has
/// to be both legal and distinct per room. Falls back to a fixed suffix when a name survives
/// sanitising as nothing at all, which is no worse than the constant it replaces.
#[cfg(feature = "tor")]
fn nickname_for_room(room: &str) -> String {
    let tag: String = room
        .chars()
        .filter(|c| c.is_ascii_alphanumeric())
        .take(24)
        .collect::<String>()
        .to_ascii_lowercase();
    if tag.is_empty() {
        "meshtor-room".into()
    } else {
        format!("meshtor-room-{tag}")
    }
}

/// Resolve the rotation options, or `None` for a fixed-address network.
///
/// `--network` carries the seed, so it implies rotation on its own; `--rotate` mints a fresh one.
/// Note this is deliberately not `--seed`, which `meshtor host` already uses for the dungeon's
/// world and which is a `u64` rather than a secret.
///
/// A mistyped id is caught here, before the two minutes of bootstrap, because the alternative is
/// telling the user their network is unreachable when what happened is that they dropped a
/// character.
#[cfg(feature = "tor")]
fn rotation_from_args(args: &[String]) -> Option<meshtor::rotate::Rotation> {
    use meshtor::rotate::Rotation;
    if args.iter().any(|a| a == "--network")
        && (arg_value(args, "--network").is_none() || args.iter().any(|a| a == "--rotate"))
    {
        eprintln!("Use --rotate for a new network or --network ID for an existing network.");
        std::process::exit(2);
    }
    match arg_value(args, "--network") {
        Some(token) => {
            match meshtor::rotate::decode_token(&Zeroizing::new(credential(&token, "network id"))) {
                Ok(seed) => Some(Rotation::new(seed, None)),
                Err(e) => {
                    eprintln!("--network: {e}");
                    std::process::exit(2);
                }
            }
        }
        None if args.iter().any(|a| a == "--rotate") => Some(Rotation::generate(None)),
        None => None,
    }
}

/// Print what a rotating id resolves to right now, without touching the network. Useful for
/// checking a pasted id, and for confirming two members agree before either of them starts.
#[cfg(feature = "tor")]
fn show_address(rotation: &meshtor::rotate::Rotation, args: &[String]) -> ! {
    use meshtor::rotate;
    let now = rotate::unix_now();
    if !args.iter().any(|s| s == "--network") {
        let reveal = args.iter().any(|s| s == "--show-secrets");
        println!(
            "  network id : {}",
            visible_secret(&rotation.token(), true, io::stdout().is_terminal(), reveal)
        );
    }
    println!(
        "  address    : {}   (rotates in {})",
        rotate::epoch_address(&rotation.seed, rotate::epoch_at(&rotation.seed, now)),
        countdown(rotation.next_rotation_in())
    );
    println!("\n  a host publishes these at once, so a member whose clock is off by up to a");
    println!("  day still finds the network:");
    for e in rotate::host_epochs(&rotation.seed, now) {
        println!("    {}", rotate::epoch_address(&rotation.seed, e));
    }
    std::process::exit(0);
}

#[cfg(feature = "tor")]
fn cmd_serve(args: &[String]) {
    use meshtor::{Mesh, MeshEvent, ServeOptions};

    let rotation = rotation_from_args(args);
    if args.iter().any(|a| a == "--show-address") {
        match &rotation {
            Some(r) => show_address(r, args),
            None => {
                eprintln!("--show-address needs a rotating network: add --rotate or --network ID");
                std::process::exit(2);
            }
        }
    }
    // Without rotation the nickname selects the stored key, and the key is the address.
    let opts = ServeOptions {
        password: host_password(args),
        nickname: arg_value(args, "--name").unwrap_or_else(|| "meshtor".into()),
        rotation,
        peer_gossip: !args.iter().any(|arg| arg == "--no-gossip"),
        ..Default::default()
    };
    let rt = tokio::runtime::Runtime::new().expect("tokio runtime");
    let code = rt.block_on(async move {
        println!("meshtor serve\n=============\n");
        let mesh = match Mesh::serve(opts).await {
            Ok(m) => m,
            Err(e) => {
                eprintln!("could not start: {e:#}");
                return 1;
            }
        };
        print!("{}", mesh.capabilities().report());
        println!();
        print_credentials(args, &mesh, None);
        println!("  this node  : {}", mesh.node_addr_string());
        // A TUN needs CAP_NET_ADMIN, so this is opt-in rather than automatic: a node that
        // cannot get it should still serve, not refuse to start.
        if args.iter().any(|a| a == "--tun") {
            #[cfg(target_os = "linux")]
            match mesh.attach_tun(TUN_NAME, TUN_MTU) {
                Ok(iface) => println!(
                    "  routing    : {} is up on {}/8 — fd00::/8 now goes over the mesh",
                    iface,
                    mesh.node_addr_string()
                ),
                Err(e) => eprintln!("  routing    : TUN not attached: {e:#}"),
            }
            #[cfg(not(target_os = "linux"))]
            eprintln!("  routing    : --tun is Linux-only");
        }

        let allow: Vec<u16> = args
            .iter()
            .enumerate()
            .filter(|(_, a)| a.as_str() == "--allow-forward")
            .filter_map(|(i, _)| args.get(i + 1))
            .filter_map(|p| p.parse().ok())
            .collect();
        if !allow.is_empty() {
            match mesh.attach_forward(&[], allow.clone()) {
                Ok(_) => println!("  serving    : peers may reach 127.0.0.1 ports {allow:?}"),
                Err(e) => eprintln!("  serving    : forward not attached: {e:#}"),
            }
        }

        println!("\n  Join privately with: meshtor connect - -");
        if mesh.next_rotation_in().is_some() {
            println!("\n  That id is the seed, not the address. It never expires; the address it");
            println!("  names changes every day, so an address that escapes burns one day rather");
            println!("  than the network. Anyone holding the id still computes every address the");
            println!("  network will ever have -- rotating is not the same as revoking.");
        }
        println!("\n[{}] waiting for peers (ctrl-c to stop)", stamp());

        let mut events = mesh.events().expect("event stream");
        while let Some(ev) = events.recv().await {
            match ev {
                MeshEvent::PeerJoined { addr } => {
                    println!("[{}] peer joined: {}", stamp(), meshtor::format_addr(&addr))
                }
                MeshEvent::PeerLeft {
                    addr,
                    frames,
                    bytes,
                } => println!(
                    "[{}] peer left: {} ({frames} frames, {bytes} B, {} sealed packets relayed in total)",
                    stamp(),
                    meshtor::format_addr(&addr),
                    mesh.relayed_packets()
                ),
                MeshEvent::PeerRejected => {
                    println!("[{}] peer rejected (bad password or handshake)", stamp())
                }
                MeshEvent::Data { from, bytes } => {
                    let (f, b) = mesh.stats();
                    if f % 50 == 0 {
                        println!(
                            "[{}] {} -> {} B (total {f} frames, {b} B)",
                            stamp(),
                            meshtor::format_addr(&from),
                            bytes
                        );
                    }
                }
                MeshEvent::TransportDegraded { reason } => {
                    println!("[{}] TRANSPORT DEGRADED: {reason}", stamp())
                }
                MeshEvent::LegAdded { addr, legs } => println!(
                    "[{}] leg added: {} ({legs} circuits striped)",
                    stamp(),
                    meshtor::format_addr(&addr)
                ),
                MeshEvent::DirectLinkUp { addr } => println!(
                    "[{}] direct link up: {} (was relayed, now 1 circuit)",
                    stamp(),
                    meshtor::format_addr(&addr)
                ),
            }
        }
        0
    });
    std::process::exit(code);
}

fn join_args(args: &[String]) -> (Zeroizing<String>, Zeroizing<String>) {
    match (args.get(2), args.get(3)) {
        (Some(i), Some(p)) if !i.starts_with("--") && !p.starts_with("--") => (
            Zeroizing::new(credential(i, "network id")),
            Zeroizing::new(credential(p, "network password")),
        ),
        _ => {
            eprintln!(
                "usage: meshtor {} <NETWORK-ID> <PASSWORD> (use - for a private prompt)",
                args[1]
            );
            std::process::exit(2);
        }
    }
}

/// Join through an external Tor SOCKS proxy. Available on every build.
fn connect_via_socks(args: &[String], proxy: &str) -> ! {
    if args.iter().any(|arg| arg == "--web-forward") {
        eprintln!("--web-forward needs the full Tor build. Use Linux or WSL without --socks.");
        std::process::exit(2);
    }
    let (id, password) = join_args(args);
    println!("meshtor connect (via SOCKS {proxy})\n");
    let mut joined = match meshtor::join_via_socks(proxy, &id, &password, Duration::from_secs(180))
    {
        Ok(j) => j,
        Err(e) => {
            eprintln!("could not join: {e}");
            std::process::exit(1);
        }
    };
    println!("  network id  : {}", public_id(&joined.network_id));
    println!("  this node   : {}", joined.identity.addr_string());
    println!("  peer        : {}", meshtor::format_addr(&joined.peer));
    println!("  socks connect: {:.0} ms", joined.connect_ms);
    println!("  handshake   : {:.0} ms", joined.handshake_ms);
    match joined.measure_rtt(1280, 10) {
        Ok(rtt) => {
            println!("\n  MEASURED link RTT over a real 6-relay rendezvous path:");
            println!(
                "    p50 {:.0} ms   min {:.0} ms   max {:.0} ms",
                rtt[rtt.len() / 2],
                rtt[0],
                rtt[rtt.len() - 1]
            );
            std::process::exit(0);
        }
        Err(e) => {
            eprintln!("\n  rtt measurement failed: {e}");
            std::process::exit(1);
        }
    }
}

#[cfg(feature = "tor")]
fn cmd_socks(args: &[String]) {
    let listen: std::net::SocketAddr = arg_value(args, "--listen")
        .unwrap_or_else(|| "127.0.0.1:9150".into())
        .parse()
        .unwrap_or_else(|e| {
            eprintln!("bad --listen address: {e}");
            std::process::exit(2);
        });
    // Off by default. Onion-only never touches an exit relay, so there is no plaintext for an
    // exit to read; turning this on accepts that in exchange for reaching the ordinary web.
    let allow_clearnet = args.iter().any(|a| a == "--allow-clearnet");
    let rt = tokio::runtime::Runtime::new().expect("tokio runtime");
    let code = rt.block_on(async move {
        println!("meshtor socks\n=============\n");
        match meshtor::tor_transport::bootstrap(Duration::from_secs(120)).await {
            Ok(client) => {
                if let Err(e) = meshtor::socks_bridge::run(client, listen, allow_clearnet).await {
                    eprintln!("socks bridge failed: {e:#}");
                    return 1;
                }
                0
            }
            Err(e) => {
                eprintln!("could not start Tor: {e:#}");
                1
            }
        }
    });
    std::process::exit(code);
}

#[cfg(not(feature = "tor"))]
fn cmd_socks(_args: &[String]) {
    eprintln!("`socks` needs the embedded Tor: rebuild with --features tor");
    std::process::exit(2);
}

#[cfg(feature = "tor")]
fn cmd_connect(args: &[String]) {
    use meshtor::Mesh;

    if let Some(proxy) = arg_value(args, "--socks") {
        connect_via_socks(args, &proxy);
    }

    let (id, password) = join_args(args);
    let paths: usize = arg_value(args, "--paths")
        .and_then(|v| v.parse().ok())
        .unwrap_or(1);
    let race: usize = arg_value(args, "--race")
        .and_then(|v| v.parse().ok())
        .unwrap_or(meshtor::CIRCUIT_RACE);
    let tp_frames: usize = arg_value(args, "--tp-frames")
        .and_then(|v| v.parse().ok())
        .unwrap_or(800);
    let rounds: usize = arg_value(args, "--rounds")
        .and_then(|v| v.parse().ok())
        .unwrap_or(20);
    // Unset by default: the onion identity is then derived from the network id, so joining two
    // networks does not present both of them the same address.
    let nickname = arg_value(args, "--as-node");
    let settle: u64 = arg_value(args, "--settle")
        .and_then(|v| v.parse().ok())
        .unwrap_or(12);
    let hold: u64 = arg_value(args, "--hold")
        .and_then(|v| v.parse().ok())
        .unwrap_or(0);

    let rt = tokio::runtime::Runtime::new().expect("tokio runtime");
    let code = rt.block_on(async move {
        println!("meshtor connect\n===============\n");
        let joined = match Mesh::join_with(
            &id,
            &password,
            meshtor::JoinOptions {
                nickname: nickname.clone(),
                circuit_race: race,
                paths_per_peer: paths,
                peer_gossip: !args.iter().any(|arg| arg == "--no-gossip"),
            },
        )
        .await
        {
            Ok(j) => j,
            Err(e) => {
                eprintln!("could not join: {e:#}");
                return 1;
            }
        };
        // This CLI reports from the counters below. Drop the unused event receiver
        // so long transfers don't retain one metadata event per delivered packet.
        drop(joined.events());
        print!("{}", joined.caps.report());
        println!("\n  network id  : {}", public_id(&joined.network_id));
        println!("  this node   : {}", joined.identity.addr_string());
        println!("  joined via  : {}", meshtor::format_addr(&joined.peer));
        println!("  rendezvous  : {:.0} ms", joined.rendezvous_ms);
        println!("  handshake   : {:.0} ms", joined.handshake_ms);
        if args.iter().any(|a| a == "--tun") {
            #[cfg(target_os = "linux")]
            match joined.attach_tun(TUN_NAME, TUN_MTU) {
                Ok(iface) => println!(
                    "  routing     : {} up on {}/8 — fd00::/8 now goes over the mesh",
                    iface,
                    joined.identity.addr_string()
                ),
                Err(e) => eprintln!("  routing     : TUN not attached: {e:#}"),
            }
            #[cfg(not(target_os = "linux"))]
            eprintln!("  routing     : --tun is Linux-only");
        }

        // Needs no privilege, so this is the path when CAP_NET_ADMIN is not available.
        let fwd_specs: Vec<String> = args
            .iter()
            .enumerate()
            .filter(|(_, a)| a.as_str() == "--forward")
            .filter_map(|(i, _)| args.get(i + 1).cloned())
            .collect();
        let allow: Vec<u16> = args
            .iter()
            .enumerate()
            .filter(|(_, a)| a.as_str() == "--allow-forward")
            .filter_map(|(i, _)| args.get(i + 1))
            .filter_map(|p| p.parse().ok())
            .collect();
        let mut web = Vec::new();
        for (i, _) in args.iter().enumerate().filter(|(_, a)| a.as_str() == "--web-forward") {
            let Some(spec) = args.get(i + 1) else {
                eprintln!("--web-forward requires LOCAL:PEER:REMOTE");
                return 2;
            };
            web.push(spec.clone());
        }
        let forwarding = !fwd_specs.is_empty() || !allow.is_empty() || !web.is_empty();
        if forwarding {
            match joined.attach_forwards(&fwd_specs, &web, allow.clone()) {
                Ok(open) => {
                    for line in open {
                        println!("  forward     : {line}");
                    }
                    if !allow.is_empty() {
                        println!("  serving     : peers may reach 127.0.0.1 ports {allow:?}");
                    }
                }
                Err(e) => {
                    eprintln!("  forward     : not attached: {e:#}");
                    return 1;
                }
            }
        }

        // Routes arrive by announcement, so let the mesh converge before asking what it knows.
        println!("\n  waiting {settle}s for route announcements ...");
        tokio::time::sleep(Duration::from_secs(settle)).await;

        // A forward owns the inbox. Keep its authenticated sessions open without
        // trying to run the CLI's round-trip and throughput probes in the background.
        if forwarding {
            println!("  {} mesh address(es) reachable", joined.reachable().len());
            if hold > 0 {
                tokio::time::sleep(Duration::from_secs(hold)).await;
            } else {
                println!("  forwarding until stopped (ctrl-c)");
                std::future::pending::<()>().await;
            }
            return 0;
        }

        let probe = |label: &str| {
            let reachable = joined.reachable();
            println!(
                "
  --- {label} ---"
            );
            println!("  {} mesh address(es) reachable:", reachable.len());
            for a in &reachable {
                let direct = joined.is_direct(a);
                match joined.ping(*a, 1280, rounds) {
                    Ok(rtt) => println!(
                        "    {}  {:<8}  p50 {:.0} ms  min {:.0}  max {:.0}",
                        meshtor::format_addr(a),
                        if direct { "DIRECT" } else { "relayed" },
                        rtt[rtt.len() / 2],
                        rtt[0],
                        rtt[rtt.len() - 1]
                    ),
                    Err(e) => println!(
                        "    {}  {:<8}  no reply: {e}",
                        meshtor::format_addr(a),
                        if direct { "DIRECT" } else { "relayed" }
                    ),
                }
            }
        };

        probe("before direct-link upgrade");

        // The maintenance loop dials peers we can currently only reach through a relay.
        println!(
            "
  waiting 45s for direct links to come up ..."
        );
        tokio::time::sleep(Duration::from_secs(45)).await;

        probe("after direct-link upgrade");

        if tp_frames > 0 {
            println!("
  --- throughput ({tp_frames} x 1280 B, pipelined, --paths {paths}) ---");
            for a in joined.reachable() {
                match joined.throughput(a, 1280, tp_frames) {
                    Ok(t) => println!(
                        "    {}  {:<8}  {}  {:.2} Mbit/s round-trip ({:.2} one way), {}/{} frames in {:.1}s",
                        meshtor::format_addr(&a),
                        if joined.is_direct(&a) { "DIRECT" } else { "relayed" },
                        if joined.is_direct(&a) {
                            format!("{} leg(s) {:?}", joined.legs(&a), joined.leg_balance(&a))
                        } else {
                            "via relay".to_string()
                        },
                        t.mbit_s,
                        t.one_way_mbit_s,
                        t.received,
                        t.sent,
                        t.elapsed_s
                    ),
                    Err(e) => println!("    {}  throughput failed: {e}", meshtor::format_addr(&a)),
                }
            }
        }

        // Staying resident keeps this node in the mesh so others can route through it.
        if hold > 0 {
            println!(
                "
  holding the link open for {hold}s (relaying for other peers)"
            );
            tokio::time::sleep(Duration::from_secs(hold)).await;
            let reachable = joined.reachable();
            println!("  final reachable set: {} address(es)", reachable.len());
            for a in &reachable {
                println!("    {}", meshtor::format_addr(a));
            }
        }
        0
    });
    std::process::exit(code);
}

#[cfg(not(feature = "tor"))]
fn cmd_serve(_args: &[String]) {
    eprintln!("this binary was built without the `tor` feature — rebuild with:");
    eprintln!("    cargo build --release --features tor");
    eprintln!();
    eprintln!("what this machine can currently do:");
    cmd_status();
    std::process::exit(2);
}

#[cfg(not(feature = "tor"))]
fn cmd_connect(args: &[String]) {
    // Without embedded Tor, --socks is the only way in -- and it is enough.
    match arg_value(args, "--socks") {
        Some(proxy) => connect_via_socks(args, &proxy),
        None => {
            eprintln!("this build has no embedded Tor, so it needs an external one:");
            eprintln!("    meshtor connect <ID> <PASSWORD> --socks 127.0.0.1:9050");
            eprintln!();
            eprintln!("Point --socks at a system Tor, or at another machine running");
            eprintln!("`meshtor socks --listen 0.0.0.0:9150`.");
            std::process::exit(2);
        }
    }
}

/// Start a network and serve the dungeon on it. One command, one binary, no daemon.
#[cfg(feature = "tor")]
fn cmd_host(args: &[String]) {
    use meshtor::{Mesh, ServeOptions};

    let nickname = arg_value(args, "--name").unwrap_or_else(|| "sunless-reach".into());
    let rotation = rotation_from_args(args);
    // A world is generated from a seed, so the same --seed always yields the same dungeon. This
    // is the world's seed and nothing to do with `--network`, which is the network's.
    let seed: u64 = arg_value(args, "--seed")
        .and_then(|v| v.parse().ok())
        .unwrap_or_else(|| {
            use std::time::{SystemTime, UNIX_EPOCH};
            SystemTime::now()
                .duration_since(UNIX_EPOCH)
                .map(|d| d.as_nanos() as u64)
                .unwrap_or(1)
        });

    let rt = tokio::runtime::Runtime::new().expect("tokio runtime");
    let code = rt.block_on(async move {
        println!("the sunless reach\n=================\n");
        let mesh = match Mesh::serve(ServeOptions {
            nickname,
            password: host_password(args),
            rotation,
            ..Default::default()
        })
        .await
        {
            Ok(m) => m,
            Err(e) => {
                eprintln!("could not start the network: {e:#}");
                return 1;
            }
        };
        let host = match mesh.attach_dungeon(seed) {
            Ok(h) => h,
            Err(e) => {
                eprintln!("could not serve the dungeon: {e:#}");
                return 1;
            }
        };
        print_credentials(args, &mesh, None);
        println!("  world seed : {seed}");
        println!("\n  Join privately with: meshtor play - -\n");
        println!("Names and classes last for the session. Arti stores Tor state on disk.\n");
        loop {
            std::thread::sleep(Duration::from_secs(30));
            let (frames, bytes) = mesh.stats();
            println!(
                "  {} in the Reach | {frames} frames, {bytes} bytes",
                host.players()
            );
        }
    });
    std::process::exit(code);
}

/// Join a network and play. The mesh is the transport, so there is no ssh here and no port.
#[cfg(feature = "tor")]
fn cmd_play(args: &[String]) {
    use meshtor::game::Class;
    use meshtor::{JoinOptions, Mesh};

    let (id, password) = join_args(args);
    let name = arg_value(args, "--as").unwrap_or_else(|| "wanderer".into());
    let class_arg = arg_value(args, "--class").unwrap_or_else(|| "warrior".into());
    let Some(class) = Class::parse(&class_arg) else {
        eprintln!("no such class: {class_arg:?}. pick warrior, mage, warlock or healer.");
        std::process::exit(2);
    };

    let rt = tokio::runtime::Runtime::new().expect("tokio runtime");
    let code = rt.block_on(async move {
        eprintln!("reaching the Reach over Tor, this takes a moment...");
        let joined = match Mesh::join_with(
            &id,
            &password,
            JoinOptions::default(),
        )
        .await
        {
            Ok(j) => j,
            Err(e) => {
                eprintln!("could not join: {e:#}");
                return 1;
            }
        };
        // The node that published the network is the one running the game.
        let host = joined.peer;
        let (player, inbox) = match joined.attach_player(host) {
            Ok(p) => p,
            Err(e) => {
                eprintln!("could not attach: {e:#}");
                return 1;
            }
        };

        // Raw mode is taken before joining is announced, so the first frame lands on a terminal
        // that is already listening for it.
        let Some(_raw) = meshtor::tty::Raw::enter() else {
            eprintln!("meshtor play needs a terminal; it cannot run under a pipe.");
            return 2;
        };
        if player.join(&name, class).is_err() {
            eprintln!("could not reach the host");
            return 1;
        }
        let player = std::sync::Arc::new(player);
        // Both loops draw: the drawing one when the host speaks, the key one when it shows the
        // player's own step ahead of the answer. One terminal, so one lock over it.
        let screen = std::sync::Arc::new(std::sync::Mutex::new(meshtor::dungeon::Display::new(
            std::io::stdout(),
        )));
        // Keys are read on a background thread and frames drawn on this one, so the session ends
        // when the host says goodbye. The other way round would leave the main thread parked in
        // a stdin read that nothing can interrupt, and the terminal never restored.
        let keys = std::sync::Arc::clone(&player);
        let typing = std::sync::Arc::clone(&screen);
        std::thread::spawn(move || {
            let _ = keys.key_loop(std::io::stdin(), &typing);
        });
        let _ = player.draw_loop(inbox, &screen);
        0
    });
    std::process::exit(code);
}

/// Resolve the room's settings: a file, then any `--set`, then the two shorthands.
///
/// Later wins, so a `--set` on the command line overrides the file it was given, which is the
/// order anyone would expect and the order that makes a config file worth keeping.
#[cfg(feature = "tor")]
fn room_config(args: &[String]) -> meshtor::RoomConfig {
    let mut cfg = match arg_value(args, "--config") {
        Some(path) => match std::fs::read_to_string(&path) {
            Ok(text) => {
                let (cfg, problems) = meshtor::RoomConfig::parse(&text);
                for p in &problems {
                    eprintln!("  {path}: {p}");
                }
                if !problems.is_empty() {
                    eprintln!("\n  a room that ignores what its owner wrote down is worse than");
                    eprintln!("  one that refuses to start. fix the file, or drop --config.");
                    std::process::exit(2);
                }
                cfg
            }
            Err(e) => {
                eprintln!("--config {path}: {e}");
                std::process::exit(2);
            }
        },
        None => meshtor::RoomConfig::default(),
    };
    for kv in arg_values(args, "--set") {
        let Some((k, v)) = kv.split_once('=') else {
            eprintln!("--set wants KEY=VALUE");
            std::process::exit(2);
        };
        if let Err(e) = cfg.set(k, v) {
            eprintln!("--set: {e}");
            std::process::exit(2);
        }
    }
    if let Some(n) = arg_value(args, "--room") {
        let _ = cfg.set("name", &n);
    }
    if let Some(t) = arg_value(args, "--topic") {
        let _ = cfg.set("topic", &t);
    }
    let tags = arg_values(args, "--tag");
    if !tags.is_empty() {
        if let Err(e) = cfg.set("tags", &tags.join(" ")) {
            eprintln!("--tag: {e}");
            std::process::exit(2);
        }
    }
    if let Some(c) = arg_value(args, "--category") {
        let _ = cfg.set("category", &c);
    }
    cfg
}

/// Start a network and serve a chatroom on it. One command, one binary, no daemon.
#[cfg(feature = "tor")]
fn cmd_room(args: &[String]) {
    use meshtor::{Mesh, ServeOptions};

    let mut cfg = room_config(args);
    if args.iter().any(|a| a == "--print-config") {
        println!("the room as configured (this is a listing, not a config file)\n");
        for (k, v) in cfg.describe() {
            let help = meshtor::room::SETTINGS
                .iter()
                .find(|(s, _)| *s == k)
                .map(|(_, h)| *h)
                .unwrap_or("");
            println!("  {k:<16} = {v:<24} {help}");
        }
        println!("\nchange any of them with --set KEY=VALUE, in a --config file, or from");
        println!("inside the room with /set KEY VALUE once you have used /op.");
        std::process::exit(0);
    }

    // Resolved before Tor is touched, because "no directory configured" two minutes into a
    // bootstrap is a worse way to learn it than immediately.
    if args.iter().any(|s| s == "--publish")
        && args.iter().any(|s| s == "--network" || s == "--rotate")
    {
        eprintln!(
            "Cannot list a rotating room. Publishing its network id would disclose its seed."
        );
        std::process::exit(2);
    }
    let publish = match arg_value(args, "--publish") {
        None => None,
        Some(want) => {
            let (known, problems) = meshtor::directory::load_known();
            for p in &problems {
                eprintln!("  {}: {p}", meshtor::directory::directories_path().display());
            }
            let want = Zeroizing::new(credential(&want, "directory name or ID:PASSWORD"));
            match meshtor::directory::resolve(&known, Some(&want)) {
                Ok(d) => Some(d),
                Err(e) => {
                    eprintln!("--publish: {e}");
                    std::process::exit(2);
                }
            }
        }
    };

    let rotation = rotation_from_args(args);
    let fresh_token = cfg.op_token.is_empty();
    if fresh_token {
        cfg.op_token = meshtor::generate_password();
    }
    let token = Zeroizing::new(cfg.op_token.clone());
    let name = cfg.name.clone();
    let opts = ServeOptions {
        password: host_password(args),
        // Derived from the room's own name rather than a constant. Arti locks its on-disk state
        // by nickname, so a fixed default meant the second room started on a machine died with
        // "State already locked": two rooms on one host was impossible. Deriving it also keeps a
        // room's id stable across restarts, which the constant gave and a random name would take.
        nickname: arg_value(args, "--name").unwrap_or_else(|| nickname_for_room(&name)),
        rotation,
        // A room is a star: the host talks to everyone and nobody talks to anybody else. Leaving
        // the directory on would hand every member every other member's onion address for a
        // direct link none of them will ever open.
        peer_gossip: false,
        ..Default::default()
    };

    let rt = tokio::runtime::Runtime::new().expect("tokio runtime");
    let code = rt.block_on(async move {
        println!("{name}\n{}\n", "=".repeat(name.chars().count()));
        let mesh = match Mesh::serve(opts).await {
            Ok(m) => m,
            Err(e) => {
                eprintln!("could not start the network: {e:#}");
                return 1;
            }
        };
        let host = match mesh.attach_room(cfg) {
            Ok(h) => h,
            Err(e) => {
                eprintln!("could not open the room: {e:#}");
                return 1;
            }
        };
        print_credentials(args, &mesh, Some((&token, fresh_token)));
        drop(token);
        println!("\n  Join privately with: meshtor chat - -\n");
        println!("  Keep the op token private. Type /op TOKEN inside the room and");
        println!("  every setting is editable from inside it. Hand it to nobody you would not");
        println!("  hand the room to.");
        // The one branch discovery exists in. Without --publish nothing below runs, no directory
        // is contacted, and this room emits exactly the bytes it emitted before directories were
        // a thing that meshtor had.
        let listing = match publish {
            None => {
                println!("\n  This room is private. No directory has been contacted.\n");
                None
            }
            Some(dir) => {
                let now = host.room().config().clone();
                let l = match meshtor::directory::listing_for(
                    &now,
                    mesh.network_id(),
                    mesh.password(),
                    0,
                ) {
                    Ok(listing) => listing,
                    Err(e) => {
                        eprintln!("Cannot publish this room. {e}");
                        return 2;
                    }
                };
                println!("\n  LISTING THIS ROOM IN A DIRECTORY");
                println!();
                println!("    directory  : {}", public_id(&dir.name));
                println!("    as         : {}  {}", l.name, l.every_tag().join(" "));
                println!(
                    "    password   : {}",
                    if l.password.is_empty() {
                        "not published; people will have to ask you".to_string()
                    } else {
                        "published, so anyone reading that list can walk in".to_string()
                    }
                );
                println!("    people     : {}", l.crowd.word());
                println!();
                println!("  That directory is a trust point. It can hide this room, invent rooms");
                println!("  that do not exist, and it sees every node that asks it for the list.");
                println!("  It receives the room's fixed onion address and the listed details.");
                println!("  `/set listed off` inside the room takes it down again.\n");
                Some((dir, l))
            }
        };
        if let Some((dir, _)) = listing {
            spawn_publish(
                dir,
                std::sync::Arc::clone(&host),
                mesh.network_id().to_string(),
                Zeroizing::new(mesh.password().to_string()),
            );
        }
        loop {
            std::thread::sleep(Duration::from_secs(30));
            let (frames, bytes) = mesh.stats();
            let occ = host.room().occupancy().word();
            println!(
                "[{}] {} seated ({occ}) | {frames} frames, {bytes} bytes",
                stamp(),
                host.here()
            );
        }
    });
    std::process::exit(code);
}

/// Keep one directory told that this room exists, for as long as its owner wants it told.
///
/// The ONE call site of this is in `cmd_room`, inside the branch that saw `--publish`. That is the
/// whole opt-in property, and `directory.rs` has a test that counts the occurrences of this name
/// in this file so that a second one cannot appear quietly.
///
/// It joins the directory's network as an ordinary member, with the peer directory off so it does
/// not hand over its own onion address, and with a join nickname derived from the directory's id
/// so the node it presents there is unlinkable to the node it presents anywhere else.
/// Longest wait between attempts to reach a directory that is not answering.
#[cfg(feature = "tor")]
const PUBLISH_BACKOFF_MAX: Duration = Duration::from_secs(300);

#[cfg(feature = "tor")]
fn spawn_publish(
    dir: meshtor::directory::Known,
    host: std::sync::Arc<meshtor::chat::Host>,
    network_id: String,
    password: Zeroizing<String>,
) {
    tokio::spawn(async move {
        let mut wait = Duration::from_secs(30);
        let mut said = String::new();
        loop {
            // Retried rather than given up on, and this was a live finding: a room started while
            // its directory was still publishing its descriptor got one refusal and stayed unlisted
            // forever, with nothing but a line of scrollback to say so. A directory being down is a
            // normal condition, not a permanent verdict on the room.
            let why = publish_until_it_breaks(&dir, &host, &network_id, &password, &mut said).await;
            if why != said {
                println!("[{}] directory: {why}", stamp());
                println!("       the room is running and is simply not listed; still trying.");
                said = why;
            }
            tokio::time::sleep(wait).await;
            wait = (wait * 2).min(PUBLISH_BACKOFF_MAX);
        }
    });
}

/// One connection to a directory, used until it stops working. Returns why it stopped.
#[cfg(feature = "tor")]
async fn publish_until_it_breaks(
    dir: &meshtor::directory::Known,
    host: &std::sync::Arc<meshtor::chat::Host>,
    network_id: &str,
    password: &str,
    said: &mut String,
) -> String {
    use meshtor::{JoinOptions, Mesh};

    let joined = match Mesh::join_with(
        &dir.id,
        &dir.password,
        JoinOptions {
            // Named for the pair, not for the directory: two rooms on this machine listing in this
            // directory must not contend for one arti keystore lock. See `publisher_nickname`.
            nickname: Some(meshtor::publisher_nickname(&dir.id, network_id)),
            peer_gossip: false,
            ..Default::default()
        },
    )
    .await
    {
        Ok(j) => j,
        Err(e) => return format!("could not reach it: {e:#}"),
    };
    let (publisher, inbox) = match joined.attach_publisher(joined.peer) {
        Ok(p) => p,
        Err(e) => return format!("could not talk to it: {e:#}"),
    };
    publisher.run(inbox);

    let mut listed = false;
    // The link can die under us without anything saying so, and a publisher that then refreshed
    // into a closed socket every ten minutes would quietly stop being listed. Three in a row is a
    // dead link rather than a blip, and rejoining is the only cure.
    let mut misses = 0;
    loop {
        let (cfg, here) = {
            let room = host.room();
            (room.config().clone(), room.count())
        };
        let sent = if cfg.listed {
            let l = match meshtor::directory::listing_for(&cfg, network_id, password, here) {
                Ok(listing) => listing,
                Err(e) => return e,
            };
            listed = true;
            publisher.publish(&l, meshtor::directory::unix_now())
        } else if listed {
            // The owner said take it down, so it comes down now rather than at the TTL.
            listed = false;
            publisher.withdraw(network_id, meshtor::directory::unix_now())
        } else {
            Ok(())
        };
        match sent {
            Ok(()) => misses = 0,
            Err(e) => {
                misses += 1;
                if misses >= 3 {
                    return format!("the link to it stopped working: {e}");
                }
            }
        }
        // Long enough for an answer to have come back, short enough that nobody is watching.
        tokio::time::sleep(Duration::from_millis(1500)).await;
        // Printed only when it changes: a line every ten minutes saying the same thing is a line
        // nobody reads, and the one that matters is the one saying it stopped working.
        if let Some((_, words)) = publisher.last_word() {
            if words != *said {
                println!("[{}] directory: {words}", stamp());
                *said = words;
            }
        }
        tokio::time::sleep(meshtor::directory::REFRESH).await;
    }
}

/// Run a room directory. Anyone may; nobody has to use anybody else's.
#[cfg(feature = "tor")]
fn cmd_directory(args: &[String]) {
    use meshtor::directory::{Policy, SETTINGS};
    use meshtor::{Mesh, ServeOptions};

    let mut policy = match arg_value(args, "--config") {
        Some(path) => match std::fs::read_to_string(&path) {
            Ok(text) => {
                let (p, problems) = Policy::parse(&text);
                for e in &problems {
                    eprintln!("  {path}: {e}");
                }
                if !problems.is_empty() {
                    eprintln!("\n  a directory that ignores what its operator wrote down is worse");
                    eprintln!("  than one that refuses to start. fix the file, or drop --config.");
                    std::process::exit(2);
                }
                p
            }
            Err(e) => {
                eprintln!("--config {path}: {e}");
                std::process::exit(2);
            }
        },
        None => Policy::default(),
    };
    for kv in arg_values(args, "--set") {
        let Some((k, v)) = kv.split_once('=') else {
            eprintln!("--set wants KEY=VALUE");
            std::process::exit(2);
        };
        if let Err(e) = policy.set(k, v) {
            eprintln!("--set: {e}");
            std::process::exit(2);
        }
    }
    if let Some(t) = arg_value(args, "--title") {
        let _ = policy.set("title", &t);
    }
    if args.iter().any(|a| a == "--print-config") {
        println!("the directory as configured (this is a listing, not a config file)\n");
        for (k, v) in policy.describe() {
            let help = SETTINGS
                .iter()
                .find(|(s, _)| *s == k)
                .map(|(_, h)| *h)
                .unwrap_or("");
            println!("  {k:<14} = {v:<20} {help}");
        }
        std::process::exit(0);
    }

    let rotation = rotation_from_args(args);
    let title = policy.title.clone();
    let opts = ServeOptions {
        password: host_password(args),
        nickname: arg_value(args, "--name").unwrap_or_else(|| "meshtor-directory".into()),
        rotation,
        // A directory is a star as much as a room is: publishers and searchers have no business
        // with each other, and gossip would introduce them.
        peer_gossip: false,
        ..Default::default()
    };

    let rt = tokio::runtime::Runtime::new().expect("tokio runtime");
    let code = rt.block_on(async move {
        println!("{title}\n{}\n", "=".repeat(title.chars().count()));
        let mesh = match Mesh::serve(opts).await {
            Ok(m) => m,
            Err(e) => {
                eprintln!("could not start the network: {e:#}");
                return 1;
            }
        };
        let server = match mesh.attach_directory(policy) {
            Ok(s) => s,
            Err(e) => {
                eprintln!("could not open the directory: {e:#}");
                return 1;
            }
        };
        print_credentials(args, &mesh, None);
        println!(
            "\n  Share the id and password privately. Members can use a local directory alias."
        );
        println!("  You are a trust point now. Everybody who uses this list is taking your word");
        println!("  for what exists, you can see every node that publishes or asks, and nothing");
        println!("  in the protocol stops you lying to them. Say so where you hand it out.\n");
        loop {
            std::thread::sleep(Duration::from_secs(60));
            let listed = server.book().len();
            println!(
                "[{}] {listed} room(s) listed | {} fetch(es) served",
                stamp(),
                server.fetches()
            );
        }
    });
    std::process::exit(code);
}

/// Fetch a directory's list and search it, here, on this machine.
#[cfg(feature = "tor")]
fn cmd_find(args: &[String]) {
    use meshtor::directory::{load_known, resolve};
    use meshtor::finder::{self, Act, Finder};
    use meshtor::room::{MIN_COLS, MIN_ROWS};
    use meshtor::{JoinOptions, Mesh};

    // Only the flags that take a value; naming `--list` here would swallow the search terms.
    let query = finder::words_from_args(&args[2..], &["--directory", "--nick"]);

    let (known, problems) = load_known();
    for p in &problems {
        eprintln!("  {}: {p}", meshtor::directory::directories_path().display());
    }
    let directory = arg_value(args, "--directory")
        .map(|value| Zeroizing::new(credential(&value, "directory name or ID:PASSWORD")));
    let dir = match resolve(&known, directory.as_ref().map(|s| s.as_str())) {
        Ok(d) => d,
        Err(e) => {
            eprintln!("{e}");
            std::process::exit(2);
        }
    };

    let want_plain = args.iter().any(|a| a == "--list");
    let want_raw = args.iter().any(|a| a == "--raw");
    let go = args.iter().any(|a| a == "--go");
    let nick = arg_value(args, "--nick").unwrap_or_else(|| "anon".into());

    let rt = tokio::runtime::Runtime::new().expect("tokio runtime");
    let picked = rt.block_on(async move {
        eprintln!(
            "reaching {} over Tor, this takes a moment...",
            public_id(&dir.name)
        );
        let joined = match Mesh::join_with(
            &dir.id,
            &dir.password,
            JoinOptions {
                // A fresh identity per search: a directory must not be able to count returning
                // visitors, and the derived per-network name collides with the one this machine's
                // own publisher holds. See `one_shot_nickname`.
                nickname: Some(
                    arg_value(args, "--as-node")
                        .unwrap_or_else(meshtor::one_shot_nickname),
                ),
                // Nobody looking at a list needs a direct link to anybody, and offering one would
                // hand the directory an address it has no use for.
                peer_gossip: false,
                ..Default::default()
            },
        )
        .await
        {
            Ok(j) => j,
            Err(e) => {
                eprintln!("could not reach that directory: {e:#}");
                return Err(1);
            }
        };
        let (fetcher, inbox) = match joined.attach_finder(joined.peer) {
            Ok(f) => f,
            Err(e) => {
                eprintln!("could not ask: {e:#}");
                return Err(1);
            }
        };
        // Started before the fetch, not after it: over Tor the fetch itself can take a while, and
        // an age that pretended the snapshot arrived the instant the screen was drawn would be
        // wrong by exactly that much.
        let fetched = std::time::Instant::now();
        let index = match fetcher.fetch(&inbox, Duration::from_secs(60)) {
            Ok(i) => i,
            Err(e) => {
                eprintln!("{e}");
                return Err(1);
            }
        };

        if want_raw {
            print!("{}", index.encode());
            return Ok(None);
        }
        let (cols, rows) = meshtor::tty::size().unwrap_or((0, 0));
        // A pipe, or a terminal too small to draw in. Printing the answer beats refusing it.
        if want_plain || cols < MIN_COLS || rows < MIN_ROWS {
            print!("{}", finder::plain(&index, &query, 0));
            return Ok(None);
        }

        let mut f = Finder::new(index, cols, rows);
        if !query.is_empty() {
            f.set_query(&query);
        }
        let Some(_raw) = meshtor::tty::Raw::enter() else {
            print!("{}", finder::plain(&f.take_index(), &query, 0));
            return Ok(None);
        };
        // One pass. Refetching would mean a second fetch inside the raw-mode loop, and the honest
        // version of that is a second run of the command; ^R says so rather than pretending.
        f.set_elapsed(fetched.elapsed().as_secs());
        let act = finder::run(&mut f, std::io::stdin(), &mut std::io::stdout());
        drop(_raw);
        match act {
            Ok(Some(Act::Pick(l))) => Ok(Some(l)),
            Ok(Some(Act::Refetch)) => {
                eprintln!("run `meshtor find` again for a fresh list.");
                Ok(None)
            }
            _ => Ok(None),
        }
    });

    let code = match picked {
        Err(c) => c,
        Ok(None) => 0,
        Ok(Some(l)) => {
            println!("\n{}   {}", l.name, l.every_tag().join(" "));
            if !l.topic.is_empty() {
                println!("{}", l.topic);
            }
            if l.password.is_empty() {
                println!("\nthat room did not publish a password. ask whoever runs it, then:\n");
                println!("    meshtor chat {} - --nick {nick}\n", l.id);
                0
            } else {
                if go {
                    // The directory supplied both values. Never spawn a process with a
                    // password in argv or parse these values as command-line switches.
                    drop(rt);
                    run_chat(&l.id, &l.password, nick, None);
                }
                println!("\n    meshtor chat {} - --nick {nick}\n", l.id);
                0
            }
        }
    };
    std::process::exit(code);
}

/// Join a network and sit in its room.
#[cfg(feature = "tor")]
fn cmd_chat(args: &[String]) {
    let (id, password) = join_args(args);
    let nick = arg_value(args, "--nick").unwrap_or_else(|| "anon".into());

    run_chat(&id, &password, nick, arg_value(args, "--as-node"));
}

#[cfg(feature = "tor")]
fn run_chat(id: &str, password: &str, nick: String, nickname: Option<String>) -> ! {
    use meshtor::room::{MIN_COLS, MIN_ROWS};
    use meshtor::{JoinOptions, Mesh};

    // Checked before two minutes of bootstrap rather than after them. The host checks again,
    // because it cannot take a client's word for anything.
    let (cols, rows) = meshtor::tty::size().unwrap_or((80, 24));
    if cols < MIN_COLS || rows < MIN_ROWS {
        eprintln!("this room needs {MIN_COLS}x{MIN_ROWS}; your terminal is {cols}x{rows}");
        std::process::exit(2);
    }

    let rt = tokio::runtime::Runtime::new().expect("tokio runtime");
    let code = rt.block_on(async move {
        eprintln!("reaching the room over Tor, this takes a moment...");
        let joined = match Mesh::join_with(
            id,
            password,
            JoinOptions {
                nickname,
                // Nobody in a room needs a direct link to anybody but the host, and publishing
                // one would hand out an address the design has no reason to reveal.
                peer_gossip: false,
                ..Default::default()
            },
        )
        .await
        {
            Ok(j) => j,
            Err(e) => {
                eprintln!("could not join: {e:#}");
                return 1;
            }
        };
        // The node that published the network is the one hosting the room.
        let host = joined.peer;
        let (client, inbox) = match joined.attach_chat(host) {
            Ok(c) => c,
            Err(e) => {
                eprintln!("could not attach: {e:#}");
                return 1;
            }
        };

        // Raw mode is taken before the hello, so the first frame lands on a terminal that is
        // already listening for it.
        let Some(_raw) = meshtor::tty::Raw::enter() else {
            eprintln!("meshtor chat needs a terminal; it cannot run under a pipe.");
            return 2;
        };
        if client.hello(&nick, cols, rows).is_err() {
            eprintln!("could not reach the host");
            return 1;
        }
        let client = std::sync::Arc::new(client);
        let screen = std::sync::Arc::new(std::sync::Mutex::new(meshtor::chat::Display::new(
            std::io::stdout(),
            cols,
            rows,
        )));
        // Keys are read on a background thread and frames drawn on this one, so the session ends
        // when the host says goodbye. The other way round would leave the main thread parked in a
        // stdin read that nothing can interrupt, and the terminal never restored.
        let keys = std::sync::Arc::clone(&client);
        let typing = std::sync::Arc::clone(&screen);
        std::thread::spawn(move || {
            let _ = keys.key_loop(std::io::stdin(), &typing);
        });
        let why = client.draw_loop(inbox, &screen).unwrap_or_default();
        drop(_raw);
        if !why.is_empty() {
            eprintln!("{why}");
        }
        0
    });
    std::process::exit(code);
}

#[cfg(not(feature = "tor"))]
fn cmd_room(_args: &[String]) {
    eprintln!("this binary was built without the `tor` feature — rebuild with:");
    eprintln!("    cargo build --release --features tor");
    std::process::exit(2);
}

#[cfg(not(feature = "tor"))]
fn cmd_chat(_args: &[String]) {
    eprintln!("this binary was built without the `tor` feature — rebuild with:");
    eprintln!("    cargo build --release --features tor");
    std::process::exit(2);
}

#[cfg(not(feature = "tor"))]
fn cmd_directory(_args: &[String]) {
    eprintln!("this binary was built without the `tor` feature — rebuild with:");
    eprintln!("    cargo build --release --features tor");
    std::process::exit(2);
}

#[cfg(not(feature = "tor"))]
fn cmd_find(_args: &[String]) {
    eprintln!("this binary was built without the `tor` feature — rebuild with:");
    eprintln!("    cargo build --release --features tor");
    std::process::exit(2);
}

#[cfg(not(feature = "tor"))]
fn cmd_host(_args: &[String]) {
    eprintln!("this binary was built without the `tor` feature — rebuild with:");
    eprintln!("    cargo build --release --features tor");
    std::process::exit(2);
}

#[cfg(not(feature = "tor"))]
fn cmd_play(_args: &[String]) {
    eprintln!("this binary was built without the `tor` feature — rebuild with:");
    eprintln!("    cargo build --release --features tor");
    std::process::exit(2);
}

/// Local measurements. The headline is that packets really transit intermediate nodes, and
/// that the cost of doing so is negligible next to the circuit it would ride over.
fn cmd_bench() {
    use meshtor::node::{connect_nodes, Delivery, MeshNode};
    use meshtor::Identity;
    use std::sync::atomic::Ordering;
    use std::sync::Arc;

    println!("meshtor bench");
    println!("=============\n");
    println!(
        "host: {}/{}\n",
        std::env::consts::OS,
        std::env::consts::ARCH
    );
    println!("multi-hop forwarding (real sockets, real crypto, packets TRANSIT relays)");
    println!(
        "  {:<26} {:>10} {:>10} {:>12}",
        "path", "p50 ms", "p99 ms", "relayed"
    );
    println!("  {}", "-".repeat(62));

    for n in 2..=5 {
        let mut nodes: Vec<Arc<MeshNode>> = Vec::new();
        let mut rxs = Vec::new();
        for i in 0..n {
            let delivery = if i == n - 1 {
                Delivery::Echo
            } else {
                Delivery::Local
            };
            let (node, rx) = MeshNode::new(Identity::from_seed([(i + 40) as u8; 32]), delivery);
            nodes.push(node);
            rxs.push(rx);
        }
        for i in 0..n - 1 {
            connect_nodes(&nodes[i], &nodes[i + 1]).unwrap();
        }
        for i in 0..n {
            for j in 0..n {
                if i == j {
                    continue;
                }
                let next = if j > i {
                    nodes[i + 1].addr()
                } else {
                    nodes[i - 1].addr()
                };
                nodes[i].install_route(
                    nodes[j].addr(),
                    next,
                    (j as i32 - i as i32).unsigned_abs() as u16,
                );
            }
        }
        let dst = nodes[n - 1].addr();
        let pkt = meshtor::packet::build_ipv6(nodes[0].addr(), dst, &vec![0x5au8; 1280]);
        for _ in 0..5 {
            nodes[0].send_to(dst, pkt.clone()).unwrap();
            rxs[0].recv_timeout(Duration::from_secs(5)).unwrap();
        }
        let mut rtt = Vec::new();
        for _ in 0..400 {
            let t = std::time::Instant::now();
            nodes[0].send_to(dst, pkt.clone()).unwrap();
            rxs[0].recv_timeout(Duration::from_secs(5)).unwrap();
            rtt.push(t.elapsed().as_secs_f64() * 1000.0);
        }
        rtt.sort_by(|a, b| a.partial_cmp(b).unwrap());
        let relayed: u64 = nodes[1..n - 1]
            .iter()
            .map(|nd| nd.forwarded.load(Ordering::Relaxed))
            .sum();
        println!(
            "  {:<26} {:>10.3} {:>10.3} {:>12}",
            format!("{} hops ({} relays)", n - 1, n - 2),
            rtt[rtt.len() / 2],
            rtt[(rtt.len() as f64 * 0.99) as usize],
            relayed
        );
    }
    println!("\n  Relayed traffic uses end-to-end Noise. Each encrypted hop is its own");
    println!("  rendezvous circuit, so end-to-end latency multiplies with hop count.");
}
