//! Rotating network identity: the onion address is a function of a seed and the clock.
//!
//! Today the network id *is* the onion address, so it is permanent: if it leaks, the network is
//! locatable forever and cannot be renamed without every member learning a new address by hand.
//! Here the shared secret is a 32-byte seed instead, and the address for a given period falls out
//! of it. Every member computes the same address from the same seed, so there is still nothing to
//! look up and no directory to trust -- the property the whole design rests on.
//!
//! What this buys, exactly: an address that escapes -- in a screenshot, a scrollback, a log, a bug
//! report -- stops working within two rotation periods, and the network is re-found by every
//! member without anyone learning a new credential.
//!
//! What it does not buy: anything at all against someone holding the seed. A member, current or
//! former, computes every address the network will ever have, offline, forever. **Rotation is not
//! revocation.** Removing a member means minting a new seed and handing it out, exactly as it
//! means minting a new network today. It is also not forward secrecy: the seed is long-lived and
//! recovers every past epoch as easily as every future one.

use rand_core::{OsRng, RngCore};

/// Seconds per epoch.
///
/// A floor, not a preference: an onion descriptor takes tens of seconds to publish and propagate,
/// so a period short enough to matter for exposure would spend a visible fraction of itself
/// unreachable, and would multiply the number of services a host has to keep alive at once.
///
/// Deliberately not configurable. A network with an unusual period is distinguishable from every
/// other meshtor network by that fact alone.
pub const ROTATION_PERIOD: u64 = 86_400;

pub const SEED_LEN: usize = 32;

/// Epochs either side of its own that a joiner is willing to dial. `1` is what makes any clock
/// skew under one full period provably survivable: `|floor(a/P) - floor(b/P)| <= 1` whenever
/// `|a - b| < P`.
pub const DIAL_WINDOW: u64 = 1;

/// Epochs behind the current one that a host keeps published, so a member who has not yet crossed
/// the boundary still finds the network.
pub const HOST_BACK: u64 = 1;

/// Epochs ahead of the current one that a host publishes early. Publishing a descriptor is not
/// instant, so the next address has to be reachable *before* anyone starts asking for it.
pub const HOST_AHEAD: u64 = 1;

/// `1` is not in the RFC4648 base32 alphabet, so this prefix can never begin an onion address and
/// can never be confused with the token body.
pub const TOKEN_PREFIX: &str = "mtn1";

pub type Seed = [u8; SEED_LEN];

#[derive(Debug, PartialEq, Eq)]
pub enum TokenError {
    NotAToken,
    BadEncoding,
    BadLength,
    BadChecksum,
}

impl std::fmt::Display for TokenError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            TokenError::NotAToken => write!(f, "not a meshtor network id (expected mtn1...)"),
            TokenError::BadEncoding => {
                write!(f, "network id contains characters that are not base32")
            }
            TokenError::BadLength => write!(f, "network id is the wrong length"),
            TokenError::BadChecksum => write!(f, "network id checksum failed -- it is mistyped"),
        }
    }
}

impl std::error::Error for TokenError {}

pub fn generate_seed() -> Seed {
    let mut s = [0u8; SEED_LEN];
    OsRng.fill_bytes(&mut s);
    s
}

// ---------------------------------------------------------------------------------------------
// The clock
// ---------------------------------------------------------------------------------------------

/// Where inside the period this network's boundary falls, in seconds.
///
/// Not an optimisation and not optional. Without it every rotating meshtor network on earth turns
/// over at 00:00 UTC: a periodic, globally synchronised, network-wide event that does not exist
/// today and that the feature would have manufactured. With it, two networks rotate at unrelated
/// moments. It does not hide the periodicity itself -- the period is still exactly one day for
/// everybody -- only the fact that everybody does it together.
pub fn epoch_phase(seed: &Seed) -> u64 {
    let mut b = [0u8; 8];
    blake3::Hasher::new_derive_key("meshtor epoch phase v1")
        .update(seed)
        .finalize_xof()
        .fill(&mut b);
    u64::from_le_bytes(b) % ROTATION_PERIOD
}

/// The epoch a given wall-clock second belongs to.
///
/// The phase is a translation, so all the skew arithmetic below is untouched by it.
pub fn epoch_at(seed: &Seed, unix_secs: u64) -> u64 {
    unix_secs.saturating_sub(epoch_phase(seed)) / ROTATION_PERIOD
}

pub fn epoch_now(seed: &Seed) -> u64 {
    epoch_at(seed, unix_now())
}

/// Unix second at which `epoch` begins.
pub fn epoch_start(seed: &Seed, epoch: u64) -> u64 {
    epoch
        .saturating_mul(ROTATION_PERIOD)
        .saturating_add(epoch_phase(seed))
}

/// Seconds until the address changes. For telling a user when their id expires.
pub fn next_rotation_in(seed: &Seed, unix_secs: u64) -> u64 {
    epoch_start(seed, epoch_at(seed, unix_secs).saturating_add(1)).saturating_sub(unix_secs)
}

/// Epochs a host publishes at once: one behind, the current one, one ahead. Both neighbours are
/// load-bearing -- behind for the member whose clock has not crossed yet, ahead because a fresh
/// descriptor is not reachable the instant it is launched.
pub fn host_epochs(seed: &Seed, unix_secs: u64) -> Vec<u64> {
    let e = epoch_at(seed, unix_secs);
    (e.saturating_sub(HOST_BACK)..=e.saturating_add(HOST_AHEAD)).collect()
}

/// Epochs a joiner will try, current first. Order beyond that is fixed rather than clever:
/// neither neighbour is more likely than the other, and a stable order makes a failed join
/// reproducible.
pub fn dial_epochs(seed: &Seed, unix_secs: u64) -> Vec<u64> {
    let e = epoch_at(seed, unix_secs);
    let mut v = vec![e];
    for d in 1..=DIAL_WINDOW {
        v.push(e.saturating_add(d));
        if e >= d {
            v.push(e - d);
        }
    }
    v
}

pub fn unix_now() -> u64 {
    std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0)
}

// ---------------------------------------------------------------------------------------------
// The derivations
// ---------------------------------------------------------------------------------------------

/// The 32 bytes an epoch's ed25519 identity key is built from.
///
/// Separate from the keypair construction so the security property -- that one epoch's bytes say
/// nothing about any other -- is testable without the `tor` feature and its ed25519 stack.
///
/// The epoch is big-endian and fixed width, so no separator is needed and no two `(seed, epoch)`
/// pairs can collide through the concatenation.
pub fn epoch_key_bytes(seed: &Seed, epoch: u64) -> [u8; 32] {
    let mut out = [0u8; 32];
    blake3::Hasher::new_derive_key("meshtor onion identity v1")
        .update(seed)
        .update(&epoch.to_be_bytes())
        .finalize_xof()
        .fill(&mut out);
    out
}

/// The Noise PSK for a rotating network.
///
/// The epoch is deliberately absent. The mesh `Addr` of every node is derived from the PSK
/// (`identity::Identity::in_network`), so an epoch-dependent PSK would rename every node in the
/// network once a day and break every `Addr`-keyed table in `routing`; worse, a member one epoch
/// out would fail the handshake rather than merely dial a stale address. The address rotates.
/// The network key does not.
///
/// Use a separate salt domain from fixed networks. A seed is a credential, including
/// when a library user deliberately relies on the randomly generated seed alone.
pub fn rotating_psk(
    seed: &Seed,
    password: &str,
) -> Result<crate::crypto::NetworkKey, crate::crypto::CryptoError> {
    crate::crypto::derive_psk("meshtor rotating salt v2", seed, password)
}

/// Arti keys a service's stored identity and its on-disk state by nickname, so concurrent epochs
/// need distinct ones. A leading `-` is rejected by arti's slug syntax; a base name plus
/// `-<epoch>` is not.
pub fn nickname_for(base: &str, epoch: u64) -> String {
    format!("{base}-{epoch}")
}

/// The keystore slot for one network's epoch.
///
/// The seed has to be in here. Arti files the identity key under the nickname and refuses to
/// overwrite it, so a name built from base and epoch alone hands every rotating network on a
/// host the same slot: the first network to run leaves its key there, and the next is either
/// refused outright or -- worse -- launches on the previous network's key and serves an address
/// nobody derives. Keying by seed means a slot only ever holds its own network's key, which is
/// what makes reusing an already-filed key on restart correct rather than merely convenient.
///
/// Hashed, and only five letters of it, so a slot name on disk carries nothing about the secret.
pub fn slot_for(base: &str, seed: &Seed, epoch: u64) -> String {
    let tag = blake3::Hasher::new_derive_key("meshtor keystore slot v1")
        .update(seed)
        .finalize();
    let tag: String = tag.as_bytes()[..5]
        .iter()
        .map(|b| (b'a' + (b % 26)) as char)
        .collect();
    format!("{}-{tag}", nickname_for(base, epoch))
}

/// A rotating network's credential: everything a member needs, and nothing about the clock.
#[derive(Clone)]
pub struct Rotation {
    pub seed: Seed,
    pub password: Option<String>,
}

impl Drop for Rotation {
    fn drop(&mut self) {
        use zeroize::Zeroize;
        self.seed.zeroize();
        self.password.zeroize();
    }
}

// Hand-written so a stray `{:?}` in an error path cannot print the one secret that locates the
// network. This is the exact accident rotation exists to survive; no need to court it.
impl std::fmt::Debug for Rotation {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("Rotation")
            .field("seed", &"[redacted]")
            .field("password", &self.password.as_ref().map(|_| "[redacted]"))
            .finish()
    }
}

impl Rotation {
    pub fn new(seed: Seed, password: Option<String>) -> Self {
        Rotation { seed, password }
    }

    pub fn generate(password: Option<String>) -> Self {
        Rotation::new(generate_seed(), password)
    }

    pub fn psk(&self) -> Result<crate::crypto::NetworkKey, crate::crypto::CryptoError> {
        rotating_psk(&self.seed, self.password.as_deref().unwrap_or(""))
    }

    pub fn token(&self) -> String {
        encode_token(&self.seed)
    }

    pub fn epoch_now(&self) -> u64 {
        epoch_now(&self.seed)
    }

    pub fn next_rotation_in(&self) -> u64 {
        next_rotation_in(&self.seed, unix_now())
    }
}

// ---------------------------------------------------------------------------------------------
// The token
// ---------------------------------------------------------------------------------------------

fn token_checksum(seed: &Seed) -> [u8; 2] {
    let mut out = [0u8; 2];
    blake3::Hasher::new_derive_key("meshtor network token checksum v1")
        .update(seed)
        .finalize_xof()
        .fill(&mut out);
    out
}

/// `mtn1` + base32(seed || checksum). 59 characters, versus the 62 of the onion address it
/// replaces, in the same alphabet -- so nothing about how a user copies and pastes an id changes.
pub fn encode_token(seed: &Seed) -> String {
    let mut body = [0u8; SEED_LEN + 2];
    body[..SEED_LEN].copy_from_slice(seed);
    body[SEED_LEN..].copy_from_slice(&token_checksum(seed));
    let mut b32 = data_encoding::BASE32_NOPAD.encode(&body);
    b32.make_ascii_lowercase();
    format!("{TOKEN_PREFIX}{b32}")
}

/// The checksum is not decoration. Without it a one-character typo is a perfectly valid seed for
/// a network that does not exist, and the user waits out a full bootstrap to be told the network
/// is unreachable. Decode before bootstrapping, never after.
pub fn decode_token(token: &str) -> Result<Seed, TokenError> {
    let t = token.trim();
    let body = match t.get(..TOKEN_PREFIX.len()) {
        Some(p) if p.eq_ignore_ascii_case(TOKEN_PREFIX) => &t[TOKEN_PREFIX.len()..],
        _ => return Err(TokenError::NotAToken),
    };
    let raw = data_encoding::BASE32_NOPAD
        .decode(body.to_ascii_uppercase().as_bytes())
        .map_err(|_| TokenError::BadEncoding)?;
    if raw.len() != SEED_LEN + 2 {
        return Err(TokenError::BadLength);
    }
    let mut seed = [0u8; SEED_LEN];
    seed.copy_from_slice(&raw[..SEED_LEN]);
    if raw[SEED_LEN..] != token_checksum(&seed) {
        return Err(TokenError::BadChecksum);
    }
    Ok(seed)
}

/// Cheap discriminator for the id argument, so a `.onion` id keeps its existing meaning and the
/// legacy path is untouched by construction.
pub fn looks_like_token(s: &str) -> bool {
    let t = s.trim();
    matches!(t.get(..TOKEN_PREFIX.len()), Some(p) if p.eq_ignore_ascii_case(TOKEN_PREFIX))
}

// ---------------------------------------------------------------------------------------------
// The ed25519 identity itself. Arti types only; the maths above stays testable without `tor`.
// ---------------------------------------------------------------------------------------------

#[cfg(feature = "tor")]
mod hs {
    use super::{epoch_key_bytes, Seed};
    use safelog::DisplayRedacted;
    use tor_hscrypto::pk::{HsId, HsIdKey, HsIdKeypair};
    use tor_llcrypto::pk::ed25519;

    /// SHA-512-and-clamp, the expansion any RFC 8032 implementation performs, so the address for
    /// a seed and epoch is reproducible in twenty lines of Python by anyone who has the seed.
    /// The unclamped `from_secret_key_bytes` path would not be.
    fn signing_key(seed: &Seed, epoch: u64) -> ed25519::Keypair {
        ed25519::Keypair::from_bytes(&epoch_key_bytes(seed, epoch))
    }

    /// `HsIdKeypair` is move-only and is consumed by the launch call, so the address is derived
    /// from the public half separately rather than read back off the running service.
    pub fn epoch_keypair(seed: &Seed, epoch: u64) -> HsIdKeypair {
        HsIdKeypair::from(ed25519::ExpandedKeypair::from(&signing_key(seed, epoch)))
    }

    pub fn epoch_hsid(seed: &Seed, epoch: u64) -> HsId {
        HsIdKey::from(signing_key(seed, epoch).verifying_key()).id()
    }

    /// The `.onion` address for this seed and epoch, known before anything is launched.
    pub fn epoch_address(seed: &Seed, epoch: u64) -> String {
        epoch_hsid(seed, epoch).display_unredacted().to_string()
    }
}

#[cfg(feature = "tor")]
pub use hs::{epoch_address, epoch_hsid, epoch_keypair};

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::HashSet;

    const ZERO: Seed = [0u8; SEED_LEN];
    const SEVEN: Seed = [7u8; SEED_LEN];

    fn hex(b: &[u8]) -> String {
        b.iter().map(|x| format!("{x:02x}")).collect()
    }

    // -- the key derivation ---------------------------------------------------------------

    #[test]
    fn a_leaked_epoch_does_not_reveal_the_next() {
        let a = epoch_key_bytes(&SEVEN, 20_000);
        let b = epoch_key_bytes(&SEVEN, 20_001);
        assert_ne!(a, b);
        // Not a proof of independence, only that no adjacent-epoch relation was left in by
        // accident. The real guarantee is BLAKE3's.
        let shared = a.iter().zip(b.iter()).filter(|(x, y)| x == y).count();
        assert!(shared < 8, "adjacent epochs share {shared} of 32 bytes");
    }

    #[test]
    fn the_same_seed_and_epoch_always_give_the_same_key() {
        assert_eq!(
            epoch_key_bytes(&[3u8; SEED_LEN], 42),
            epoch_key_bytes(&[3u8; SEED_LEN], 42)
        );
    }

    #[test]
    fn two_seeds_never_collide_on_one_epoch() {
        assert_ne!(
            epoch_key_bytes(&[1u8; SEED_LEN], 99),
            epoch_key_bytes(&[2u8; SEED_LEN], 99)
        );
    }

    #[test]
    fn a_years_worth_of_epochs_are_all_distinct() {
        let keys: HashSet<[u8; 32]> = (0..400).map(|e| epoch_key_bytes(&SEVEN, e)).collect();
        assert_eq!(keys.len(), 400);
    }

    #[test]
    fn the_seed_and_the_epoch_cannot_be_confused_for_one_another() {
        // Both inputs are fixed width, so a byte cannot migrate from one field to the other.
        // Pinning it: two pairs whose naive concatenations would otherwise be neighbours.
        let mut s = ZERO;
        s[SEED_LEN - 1] = 1;
        assert_ne!(epoch_key_bytes(&s, 0), epoch_key_bytes(&ZERO, 1 << 56));
    }

    #[test]
    fn the_pinned_key_bytes_never_change() {
        // A refactor that silently changes these renames every network in existence.
        assert_eq!(
            hex(&epoch_key_bytes(&ZERO, 0)),
            "1308d4ef86791160c09e3002c45421e1838e29a0046ea8cc8908578e6511ec76"
        );
    }

    // -- the phase ------------------------------------------------------------------------

    #[test]
    fn a_phase_always_falls_inside_one_period() {
        for i in 0..64u8 {
            assert!(epoch_phase(&[i; SEED_LEN]) < ROTATION_PERIOD);
        }
    }

    #[test]
    fn two_networks_do_not_rotate_at_the_same_moment() {
        // The point of the phase: no globally synchronised, network-wide daily event.
        let phases: HashSet<u64> = (0..64u8).map(|i| epoch_phase(&[i; SEED_LEN])).collect();
        assert!(
            phases.len() > 60,
            "only {} distinct phases in 64 seeds",
            phases.len()
        );
        assert_ne!(epoch_phase(&ZERO), epoch_phase(&SEVEN));
    }

    #[test]
    fn the_pinned_phases_never_change() {
        assert_eq!(epoch_phase(&ZERO), 54_926);
        assert_eq!(epoch_phase(&SEVEN), 81_782);
    }

    #[test]
    fn the_phase_moves_the_boundary_without_changing_the_period() {
        let t = 1_770_000_000u64;
        assert_eq!(
            epoch_at(&SEVEN, t + ROTATION_PERIOD),
            epoch_at(&SEVEN, t) + 1
        );
        assert_eq!(
            epoch_at(&SEVEN, t + ROTATION_PERIOD * 30),
            epoch_at(&SEVEN, t) + 30
        );
    }

    #[test]
    fn an_epoch_begins_at_its_own_start_and_not_a_second_earlier() {
        for seed in [ZERO, SEVEN] {
            for e in [1u64, 20_315, 30_000] {
                let start = epoch_start(&seed, e);
                assert_eq!(epoch_at(&seed, start), e);
                assert_eq!(epoch_at(&seed, start - 1), e - 1);
                assert_eq!(epoch_at(&seed, start + ROTATION_PERIOD - 1), e);
            }
        }
    }

    #[test]
    fn the_countdown_runs_out_exactly_when_the_address_changes() {
        let t = 1_770_000_123u64;
        let left = next_rotation_in(&SEVEN, t);
        assert!(left > 0 && left <= ROTATION_PERIOD);
        assert_eq!(epoch_at(&SEVEN, t + left), epoch_at(&SEVEN, t) + 1);
        assert_eq!(epoch_at(&SEVEN, t + left - 1), epoch_at(&SEVEN, t));
    }

    // -- the skew window ------------------------------------------------------------------

    #[test]
    fn any_skew_under_one_period_keeps_the_epochs_within_the_dial_window() {
        // The property the whole clock-skew story rests on, checked with a phase in place.
        let base = 1_770_000_000u64;
        for seed in [ZERO, SEVEN, [200u8; SEED_LEN]] {
            for offset in [0, 1, 3600, ROTATION_PERIOD - 1] {
                for anchor in [base, base + ROTATION_PERIOD - 1, base - 12_345] {
                    let moved = epoch_at(&seed, anchor + offset).abs_diff(epoch_at(&seed, anchor));
                    assert!(
                        moved <= DIAL_WINDOW,
                        "skew {offset}s at {anchor} moved by {moved}"
                    );
                }
            }
        }
    }

    #[test]
    fn a_full_period_of_skew_can_escape_the_dial_window() {
        // Documents the limit rather than hiding it: one period is the honest tolerance.
        let t = 1_770_000_000u64;
        assert_eq!(
            epoch_at(&SEVEN, t + ROTATION_PERIOD * 2).abs_diff(epoch_at(&SEVEN, t)),
            2
        );
    }

    #[test]
    fn a_host_and_a_skewed_joiner_always_share_an_epoch() {
        // What the two windows are *for*. Any skew strictly under one period must leave at least
        // one address both sides agree on, or the join fails for a reason no user can diagnose.
        let host_time = 1_770_050_000u64;
        for seed in [ZERO, SEVEN] {
            let hosted: HashSet<u64> = host_epochs(&seed, host_time).into_iter().collect();
            for skew in [0i64, 1, -1, 3_600, -3_600, 86_399, -86_399] {
                let joiner_time = (host_time as i64 + skew) as u64;
                let tried = dial_epochs(&seed, joiner_time);
                assert!(
                    tried.iter().any(|e| hosted.contains(e)),
                    "skew {skew}s: joiner tried {tried:?}, host published {hosted:?}"
                );
            }
        }
    }

    #[test]
    fn the_first_epoch_is_hosted_without_underflowing_past_it() {
        let e = host_epochs(&ZERO, 0);
        assert_eq!(e, vec![0, 1]);
        assert_eq!(dial_epochs(&ZERO, 0), vec![0, 1]);
    }

    #[test]
    fn a_joiner_tries_its_own_epoch_first() {
        let t = 1_770_000_000u64;
        assert_eq!(dial_epochs(&SEVEN, t)[0], epoch_at(&SEVEN, t));
    }

    // -- the network key ------------------------------------------------------------------

    #[test]
    fn the_network_key_does_not_change_when_the_address_does() {
        // If this ever fails, every node's mesh Addr changes daily and routing dies with it.
        let r = Rotation::new(SEVEN, Some("hunter2".into()));
        let early = epoch_at(&r.seed, 1_700_000_000);
        let late = epoch_at(&r.seed, 1_900_000_000);
        assert_ne!(
            early, late,
            "the epochs must actually differ for this to mean anything"
        );
        assert_ne!(
            epoch_key_bytes(&r.seed, early),
            epoch_key_bytes(&r.seed, late)
        );
        assert!(
            r.psk().unwrap().as_bytes() == rotating_psk(&r.seed, "hunter2").unwrap().as_bytes()
        );
    }

    #[test]
    fn the_password_still_changes_the_network_key() {
        assert!(
            rotating_psk(&SEVEN, "a").unwrap().as_bytes()
                != rotating_psk(&SEVEN, "b").unwrap().as_bytes()
        );
        assert!(
            rotating_psk(&SEVEN, "").unwrap().as_bytes()
                != rotating_psk(&SEVEN, "a").unwrap().as_bytes()
        );
    }

    #[test]
    fn a_seed_alone_is_a_usable_network_key() {
        let r = Rotation::new(ZERO, None);
        assert!(r.psk().unwrap().as_bytes() == rotating_psk(&ZERO, "").unwrap().as_bytes());
        assert!(r.psk().unwrap().as_bytes() != &ZERO);
    }

    #[test]
    fn the_seed_and_the_password_cannot_be_confused_for_one_another() {
        let mut s = ZERO;
        s[SEED_LEN - 1] = b'x';
        assert!(
            rotating_psk(&s, "").unwrap().as_bytes()
                != rotating_psk(&ZERO, "x").unwrap().as_bytes()
        );
    }

    #[test]
    fn a_rotating_network_key_is_unrelated_to_a_fixed_one() {
        // Separate derive_key contexts: the same password on both paths must not agree.
        assert!(
            rotating_psk(&ZERO, "shared").unwrap().as_bytes()
                != crate::crypto::network_psk(crate::crypto::TEST_ONION, "shared")
                    .unwrap()
                    .as_bytes()
        );
    }

    #[test]
    fn rotating_keys_match_independent_v2_vectors() {
        assert_eq!(
            blake3::hash(rotating_psk(&ZERO, "").unwrap().as_bytes())
                .to_hex()
                .as_str(),
            "33cae337ca65d106362361ca368bb668cca972bcb303caa5c395a3272d1ddf15"
        );
        assert_eq!(
            blake3::hash(rotating_psk(&[7; 32], "example").unwrap().as_bytes())
                .to_hex()
                .as_str(),
            "3476deec769c9340257903ef53488fbd97e6eb1ca02f51fcd7156c1deb51ee35"
        );
    }

    // -- the token ------------------------------------------------------------------------

    #[test]
    fn a_token_round_trips() {
        let seed = generate_seed();
        assert_eq!(decode_token(&encode_token(&seed)).unwrap(), seed);
    }

    #[test]
    fn a_mistyped_token_is_rejected_rather_than_silently_wrong() {
        // Every single-character substitution, on fixed seeds so the case analysis cannot drift.
        // The last character carries only three significant bits, so a typo there is caught as
        // bad encoding rather than a bad checksum -- both are refusals, which is the property.
        for seed in [ZERO, SEVEN] {
            let token = encode_token(&seed);
            for i in TOKEN_PREFIX.len()..token.len() {
                for sub in ['a', 'b', 'q', '7'] {
                    let mut chars: Vec<char> = token.chars().collect();
                    if chars[i] == sub {
                        continue;
                    }
                    chars[i] = sub;
                    let broken: String = chars.into_iter().collect();
                    assert!(
                        decode_token(&broken).is_err(),
                        "a typo at {i} ({sub}) was accepted as a network id"
                    );
                }
            }
        }
    }

    #[test]
    fn a_typo_in_the_body_is_reported_as_a_typo() {
        // The user has to be told the id is mistyped, not that the network is unreachable.
        let mut chars: Vec<char> = encode_token(&ZERO).chars().collect();
        chars[TOKEN_PREFIX.len() + 5] = 'b';
        let broken: String = chars.into_iter().collect();
        assert_eq!(decode_token(&broken), Err(TokenError::BadChecksum));
    }

    #[test]
    fn a_truncated_token_is_rejected() {
        let token = encode_token(&ZERO);
        for cut in 1..=6 {
            assert!(
                decode_token(&token[..token.len() - cut]).is_err(),
                "a token {cut} characters short was accepted"
            );
        }
        assert_eq!(decode_token(TOKEN_PREFIX), Err(TokenError::BadLength));
    }

    #[test]
    fn a_token_survives_the_whitespace_and_shouting_a_paste_adds() {
        let seed = generate_seed();
        let token = encode_token(&seed);
        assert_eq!(decode_token(&format!("  {token}\n")).unwrap(), seed);
        assert_eq!(decode_token(&token.to_uppercase()).unwrap(), seed);
        assert!(looks_like_token(&format!(" {} ", token.to_uppercase())));
    }

    #[test]
    fn an_onion_address_is_not_mistaken_for_a_token() {
        let onion = "vww6ybal4bd7szmgncyruucpgfkqahzddi37ktceo3ah7ngmcopnpyyd.onion";
        assert!(!looks_like_token(onion));
        assert_eq!(decode_token(onion), Err(TokenError::NotAToken));
        assert!(!looks_like_token(""));
        assert!(!looks_like_token("mtn"));
    }

    #[test]
    fn a_token_is_no_longer_to_paste_than_the_onion_address_it_replaces() {
        assert_eq!(encode_token(&generate_seed()).len(), 59);
    }

    #[test]
    fn the_pinned_token_never_changes() {
        assert_eq!(
            encode_token(&ZERO),
            "mtn1aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaalaeq"
        );
        assert_eq!(
            decode_token("mtn1aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaalaeq"),
            Ok(ZERO)
        );
    }

    // -- the rest -------------------------------------------------------------------------

    #[test]
    fn concurrent_epochs_get_distinct_nicknames() {
        assert_ne!(
            nickname_for("meshtor", 20_315),
            nickname_for("meshtor", 20_316)
        );
    }

    #[test]
    fn a_rotation_never_prints_its_seed_or_its_password() {
        let r = Rotation::new(SEVEN, Some("hunter2".into()));
        let shown = format!("{r:?}");
        assert!(!shown.contains("hunter2"), "{shown}");
        assert!(!shown.contains('7'), "{shown}");
        assert!(shown.contains("redacted"), "{shown}");
    }

    #[test]
    fn two_generated_seeds_differ() {
        assert_ne!(generate_seed(), generate_seed());
    }

    #[cfg(feature = "tor")]
    #[test]
    fn a_per_epoch_nickname_is_accepted_by_arti() {
        // Arti's slug syntax rejects a leading '-'. A base name plus '-<epoch>' must not trip it,
        // or every rotating host fails at launch instead of at review.
        for base in ["meshtor", "a", "my_net-2"] {
            for epoch in [0u64, 20_315, u64::MAX] {
                let n = nickname_for(base, epoch);
                assert!(
                    n.parse::<tor_hsservice::HsNickname>().is_ok(),
                    "arti rejected nickname {n:?}"
                );
            }
        }
    }

    #[cfg(feature = "tor")]
    #[test]
    fn an_epoch_address_is_a_valid_onion_address_and_is_stable() {
        let seed = [9u8; SEED_LEN];
        let a = epoch_address(&seed, 20_315);
        assert!(a.ends_with(".onion"), "got {a}");
        assert_eq!(a.len(), 62, "v3 onion addresses are 62 characters");
        assert_eq!(a, epoch_address(&seed, 20_315));
        assert_ne!(a, epoch_address(&seed, 20_316));
    }

    #[cfg(feature = "tor")]
    #[test]
    fn the_address_parses_back_to_the_key_it_was_derived_from() {
        let seed = [11u8; SEED_LEN];
        let addr = epoch_address(&seed, 777);
        let parsed: tor_hscrypto::pk::HsId = addr.parse().expect("derived address must parse");
        assert_eq!(parsed, epoch_hsid(&seed, 777));
    }

    #[cfg(feature = "tor")]
    #[test]
    fn the_keypair_handed_to_arti_is_the_key_the_address_names() {
        // The whole feature rests on this: publish under one key, print another, and every member
        // dials a service that does not exist.
        use tor_hscrypto::pk::{HsId, HsIdKey};
        let seed = [13u8; SEED_LEN];
        let from_keypair: HsId = HsIdKey::from(&epoch_keypair(&seed, 5)).id();
        assert_eq!(from_keypair, epoch_hsid(&seed, 5));
    }

    #[cfg(feature = "tor")]
    #[test]
    fn the_pinned_addresses_never_change() {
        assert_eq!(
            epoch_address(&ZERO, 0),
            "lvd3holiprlxx26joxobzx5msxcwg76kmmovjjfmstlenrumtjrcmcad.onion"
        );
        assert_eq!(
            epoch_address(&ZERO, 1),
            "6ns3sj6v3n7r4okjbamdda6a33mkf3le2mknj34ryr6hnxrhekkzkzid.onion"
        );
        assert_eq!(
            epoch_address(&ZERO, 20_315),
            "nye3wq5qcgqyqrcoqz2vmtrmfhsernp6th32na3nu4eayfr4dovkugyd.onion"
        );
        assert_eq!(
            epoch_address(&SEVEN, 20_315),
            "hffffa5zq64j3ef7b4wvgezcxzhy2l5jtxggezfsjm6dtfdobrmkqcid.onion"
        );
    }
}
