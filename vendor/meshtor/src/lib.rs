//! Private mesh networking over Tor.
//!
//! Tor is linked in via `arti-client`; no daemon is required. The network id is the onion
//! address, so a network that keeps to itself has no directory to look up. A network-scoped Argon2id key
//! authenticates the Noise link. Both ends require key confirmation before admitting traffic.
//!
//! [`directory`] is the one exception, and it is opt-in: a room that does not publish itself has
//! nothing to look up and no directory to trust, and a room may choose to be findable, at which
//! moment it has chosen a directory to trust. Read that module's header before changing anything
//! in it -- the constraints stated there are what make the sentence above true rather than a
//! slogan.
//!
//! This adds no anonymity of its own: Tor provides the IP-masking, meshtor provides routing.
//! Node addresses are stable pseudonyms for a given node key and network key.
//! See Security in the README.

pub mod capability;
pub mod chat;
pub mod crypto;
pub mod datalink;
/// Opt-in join/serve diagnostics. Silent unless `MESHTOR_DIAG` or a `meshtor` `RUST_LOG` filter.
pub mod diag;
pub mod directory;
pub mod dungeon;
mod endpoint;
pub mod finder;
pub mod forward;
pub mod game;
pub mod identity;
pub mod handoff;
pub mod join;
pub mod link;
pub mod listing;
/// Striping across circuits. Needs the async runtime, so it rides with `tor`.
#[cfg(feature = "tor")]
pub mod multipath;
pub mod node;
pub mod packet;
/// Seed-and-epoch derived onion identity. Opt-in; a `.onion` network id is unaffected.
pub mod rotate;
pub mod room;
pub mod routing;
pub mod term;
pub mod transport;
pub mod tty;

// A real kernel TUN. Linux only: macOS utun differs and Windows ships no kernel TUN at all.
#[cfg(target_os = "linux")]
pub mod tundev;

#[cfg(feature = "tor")]
pub mod socks_bridge;
#[cfg(feature = "tor")]
pub mod tor_transport;
#[cfg(feature = "tor")]
pub mod tfc;
#[cfg(feature = "tor")]
mod web;

#[cfg(feature = "tor")]
mod api;

#[cfg(feature = "tor")]
pub use api::{JoinOptions, Mesh, MeshEvent, ServeOptions, Throughput, CIRCUIT_RACE};
#[cfg(feature = "tor")]
pub use multipath::MultiPath;

pub use capability::{Capabilities, Confidential, Tier, Transport};
pub use listing::{Crowd, Index, Listing, People, Query};
pub use room::{Config as RoomConfig, Occupancy};
pub use identity::{format_addr, Identity, ADDR_LEN};
pub use join::{join_via_socks, SocksJoin};
pub use node::{Delivery, MeshNode};
pub use packet::FrameType;

/// A node's address on the mesh: 16 bytes, derived from its long-term public key.
pub type Addr = [u8; ADDR_LEN];

/// A join nickname that is stable for one network and unrelated to any other.
///
/// Arti keys the persisted onion service identity by nickname, so a constant one -- and the
/// default was the constant `"meshtor-node"` -- presents the same onion address to every network
/// the same person joins. Two rooms then have a shared identifier linking their members, which
/// nothing else in the design would have given them. Deriving it from the network id keeps the
/// address stable where that is useful (rejoining the same room) and unlinkable where it is not.
///
/// Lives here rather than beside `JoinOptions` so it compiles, and is tested, without the `tor`
/// feature.
pub fn per_network_nickname(network_id: &str) -> String {
    let mut k = [0u8; 8];
    blake3::Hasher::new_derive_key("meshtor join nickname v1")
        .update(network_id.trim().as_bytes())
        .finalize_xof()
        .fill(&mut k);
    let mut s = String::from("mt-");
    for b in k {
        s.push_str(&format!("{b:02x}"));
    }
    s
}

/// A nickname for a join that asks one question and leaves.
///
/// [`per_network_nickname`] is right for anything that comes back to the same network as the same
/// member: a room, a game, a peering. It is wrong for a searcher, twice over.
///
/// It is wrong for privacy, because a stable node address handed to a directory lets it count
/// returning visitors and tell them apart, which is most of what a directory could be abused for
/// and is not something a person asking for a list is offering.
///
/// It is also wrong mechanically, and this was found live rather than reasoned about: arti locks
/// its keystore per nickname, so a room publishing to a directory and a search of that same
/// directory from the same machine derived the SAME nickname and the second one failed with
/// `State already locked`. A fresh identity per run has no such thing to contend for.
///
/// The cost is a keystore entry per run. `--as-node` pins one for anybody who would rather not.
pub fn one_shot_nickname() -> String {
    use rand_core::{OsRng, RngCore};
    let mut b = [0u8; 6];
    OsRng.fill_bytes(&mut b);
    let mut s = String::from("mt1-");
    for x in b {
        s.push_str(&format!("{x:02x}"));
    }
    s
}

/// The nickname a room's publisher presents to one directory.
///
/// Derived from the directory AND the room, never the directory alone. Deriving it from the
/// directory alone is the collision [`one_shot_nickname`] documents, one pair over, and it was
/// found the same way: two rooms hosted on one machine and listed in one directory computed the
/// same nickname, arti locks its keystore per nickname, and the second room lost the race and
/// never listed. It said so once in scrollback and went on serving, so the room looked healthy
/// and was simply absent from the list. `per-publisher` is worded "how many rooms one node may
/// list", so several rooms behind one machine is a case the design invites rather than an abuse.
///
/// Derived rather than random, unlike a searcher's: a directory holds a network id's claim for
/// the publisher that made it, so a room that came back under a fresh identity would be told the
/// id was already claimed and could never update its own listing again.
///
/// The consequence to be honest about: one operator's rooms are no longer one publisher, so
/// `per-publisher` now bounds each room rather than the machine. It bounded nothing before, since
/// only one room per machine could ever list; and the flooding it guards against was never
/// expensive to mount, because onion identities are free to mint.
pub fn publisher_nickname(directory_id: &str, network_id: &str) -> String {
    let mut k = [0u8; 8];
    blake3::Hasher::new_derive_key("meshtor publisher nickname v1")
        .update(directory_id.trim().as_bytes())
        // Length-prefixed, so a directory and a room cannot be slid across the boundary between
        // them to make two different pairs hash the same.
        .update(&[0u8])
        .update(network_id.trim().as_bytes())
        .finalize_xof()
        .fill(&mut k);
    let mut s = String::from("mtp-");
    for b in k {
        s.push_str(&format!("{b:02x}"));
    }
    s
}

/// The onion nickname a join should use. Pinning one is deliberate; the default is derived.
pub fn join_nickname(pinned: Option<&str>, network_id: &str) -> String {
    match pinned {
        Some(n) if !n.trim().is_empty() => n.trim().to_string(),
        _ => per_network_nickname(network_id),
    }
}

/// 256 independent random bits, encoded without padding or shell metacharacters. The same
/// generator supplies room operator tokens. Neither secret relies on the onion remaining private.
pub fn generate_password() -> String {
    use rand_core::{OsRng, RngCore};
    let mut raw = zeroize::Zeroizing::new([0u8; 32]);
    OsRng.fill_bytes(&mut raw[..]);
    let mut password = data_encoding::BASE32_NOPAD.encode(&raw[..]);
    password.make_ascii_lowercase();
    password
}

#[cfg(test)]
mod lib_tests {
    #[test]
    fn passwords_are_readable_and_distinct() {
        let a = super::generate_password();
        let b = super::generate_password();
        assert_eq!(a.len(), 52);
        assert_eq!(
            data_encoding::BASE32_NOPAD
                .decode(a.to_ascii_uppercase().as_bytes())
                .unwrap()
                .len(),
            32
        );
        assert!(a.len() <= crate::listing::MAX_PASSWORD);
        assert_ne!(a, b, "two generated passwords must differ");
        assert!(a
            .chars()
            .all(|c| c.is_ascii_lowercase() || ('2'..='7').contains(&c)));
    }

    #[test]
    fn two_networks_give_the_same_person_two_unrelated_join_nicknames() {
        let a = super::per_network_nickname("abc.onion");
        let b = super::per_network_nickname("def.onion");
        assert_ne!(a, b, "one nickname across networks is one identifier across networks");
        assert_eq!(a, super::per_network_nickname("  abc.onion "), "and it must be stable");
        // Arti parses this into an HsNickname, which is alphanumeric plus - and _.
        assert!(a.starts_with("mt-") && a.len() == 19);
        assert!(a.chars().all(|c| c.is_ascii_alphanumeric() || c == '-'));
    }

    #[test]
    fn a_search_presents_a_different_node_to_a_directory_every_time() {
        // Two reasons, one of which was a live failure. A directory must not be able to count
        // returning visitors, and arti locks its keystore per nickname -- so a room publishing to
        // a directory and a search of that same directory from the same machine collided on the
        // derived nickname and the search failed outright.
        let a = super::one_shot_nickname();
        let b = super::one_shot_nickname();
        assert_ne!(a, b, "a searcher that reused an identity would be a countable visitor");
        assert!(a.starts_with("mt1-") && a.len() == 16);
        assert!(a.chars().all(|c| c.is_ascii_alphanumeric() || c == '-'));
        assert_ne!(
            a,
            super::per_network_nickname("abc.onion"),
            "and it must not land on the name a member of that network would use"
        );
    }

    #[test]
    fn two_rooms_on_one_machine_list_in_one_directory_under_different_names() {
        // The live failure this exists for: both rooms derived their publisher name from the
        // directory alone, arti locks its keystore per nickname, and the room that lost the race
        // reported `State already locked` and stayed unlisted while looking perfectly healthy.
        let dir = "zoifazqcwy45c4koz37hjqenndnwemuz24fgvubam5jx2lwjceiuhrad.onion";
        let a = super::publisher_nickname(dir, "wgqjbihaxwkkbbey6vyab5v4cwjirqmjybm4euo2a2ujthvf2ju2aryd.onion");
        let b = super::publisher_nickname(dir, "lifrd2mw5cgj5lea5fkzlxjwcpyajqeuneawxlfbk6l6k3hxetpgkoid.onion");
        assert_ne!(a, b, "two rooms in one directory must not contend for one keystore lock");
        assert!(a.starts_with("mtp-") && a.len() == 20);
        assert!(a.chars().all(|c| c.is_ascii_alphanumeric() || c == '-'));
    }

    #[test]
    fn a_room_publishes_under_one_name_for_as_long_as_it_lives() {
        // A directory keeps a network id claimed for whoever published it. A room that came back
        // under a fresh name would be refused as an impostor on its own listing, so this one is
        // derived where a searcher's is random.
        let dir = "dir.onion";
        assert_eq!(
            super::publisher_nickname(dir, "room.onion"),
            super::publisher_nickname("  dir.onion ", "  room.onion "),
        );
        assert_ne!(
            super::publisher_nickname(dir, "room.onion"),
            super::one_shot_nickname(),
        );
    }

    #[test]
    fn a_publisher_name_reveals_neither_the_room_it_speaks_for_nor_the_list_it_speaks_to() {
        // It must not equal the name this machine uses as an ordinary member of either network,
        // or the directory could tie the publisher to a member it already knows.
        let (dir, room) = ("dir.onion", "room.onion");
        let p = super::publisher_nickname(dir, room);
        assert_ne!(p, super::per_network_nickname(dir));
        assert_ne!(p, super::per_network_nickname(room));
        assert!(!p.contains("dir") && !p.contains("room"));
        // The pair is fed in length-delimited, so no two different pairs can be slid into the
        // same hash by moving the boundary between them.
        assert_ne!(
            super::publisher_nickname("ab", "c"),
            super::publisher_nickname("a", "bc"),
        );
    }

    #[test]
    fn a_pinned_join_nickname_is_used_verbatim() {
        assert_eq!(super::join_nickname(Some("scribe"), "abc.onion"), "scribe");
        assert_eq!(
            super::join_nickname(None, "abc.onion"),
            super::per_network_nickname("abc.onion")
        );
        assert_eq!(
            super::join_nickname(Some("  "), "abc.onion"),
            super::per_network_nickname("abc.onion"),
            "an empty pin is not a pin"
        );
    }
}
