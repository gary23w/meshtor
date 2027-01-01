//! Link session crypto: Noise XXpsk3 over 25519 + ChaCha20-Poly1305 + BLAKE2s.
//!
//! Uses the `snow` implementation rather than a hand-rolled construction. An earlier hand-rolled
//! triple-DH here computed only one of the two ephemeral-static cross terms and the two peers
//! derived different keys.
//!
//! The network-scoped Argon2id key is mixed at position 3. The initiator also needs an
//! authenticated response under the resulting transport keys before it can use the link.

use argon2::{Algorithm, Argon2, Block, Params, Version};
use snow::{Builder, HandshakeState, TransportState};
use zeroize::Zeroizing;

pub const KEY_LEN: usize = 32;
pub const TAG_LEN: usize = 16;
pub const MAX_NOISE_MSG: usize = 65535;

/// Noise transport messages cap at 65535 bytes including the 16-byte tag.
pub const MAX_PLAINTEXT: usize = MAX_NOISE_MSG - TAG_LEN;

const PATTERN: &str = "Noise_XXpsk3_25519_ChaChaPoly_BLAKE2s";
const PROLOGUE: &[u8] = b"meshtor link v6 selectable";
const CONFIRMATION: &[u8] = b"meshtor link v6 ready";

#[derive(Debug)]
pub enum CryptoError {
    InvalidNetwork,
    EmptyPassword,
    KeyDerivation,
    Handshake(String),
    Aead,
    TooLarge,
    Malformed,
}

impl std::fmt::Display for CryptoError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            CryptoError::InvalidNetwork => write!(f, "expected a v3 .onion network id"),
            CryptoError::EmptyPassword => write!(f, "network password cannot be blank"),
            CryptoError::KeyDerivation => write!(f, "could not derive the network key"),
            CryptoError::Handshake(e) => write!(f, "handshake: {e}"),
            CryptoError::Aead => write!(f, "frame failed to authenticate"),
            CryptoError::TooLarge => write!(f, "message exceeds Noise maximum"),
            CryptoError::Malformed => write!(f, "malformed frame"),
        }
    }
}

impl std::error::Error for CryptoError {}

/// Check the host syntax before dialing or deriving. Tor verifies the onion identity.
pub(crate) fn onion_host(id: &str) -> Result<String, CryptoError> {
    let host = id.trim().trim_end_matches('/').to_ascii_lowercase();
    let name = host
        .strip_suffix(".onion")
        .ok_or(CryptoError::InvalidNetwork)?;
    if name.len() != 56
        || !name
            .bytes()
            .all(|b| b.is_ascii_lowercase() || (b'2'..=b'7').contains(&b))
    {
        return Err(CryptoError::InvalidNetwork);
    }
    Ok(host)
}

/// An opaque key shared by this network's links. Clones share one allocation, wiped on
/// final drop. Deliberately no Debug or Display implementation for the bytes.
#[derive(Clone)]
pub struct NetworkKey(std::sync::Arc<Zeroizing<[u8; KEY_LEN]>>);

impl NetworkKey {
    pub fn random() -> Self {
        use rand_core::{OsRng, RngCore};
        let mut raw = Zeroizing::new([0; KEY_LEN]);
        OsRng.fill_bytes(&mut raw[..]);
        Self::from_bytes(&raw)
    }

    pub(crate) fn from_bytes(bytes: &[u8; KEY_LEN]) -> Self {
        Self(std::sync::Arc::new(Zeroizing::new(*bytes)))
    }

    pub fn as_bytes(&self) -> &[u8; KEY_LEN] {
        &self.0
    }
}

/// Fixed networks use their original host's canonical address, including on direct links
/// between members. Neither a particular circuit nor a member's own onion identifies the mesh.
pub fn network_psk(network_id: &str, password: &str) -> Result<NetworkKey, CryptoError> {
    let host = onion_host(network_id)?;
    if password.trim().is_empty() {
        return Err(CryptoError::EmptyPassword);
    }
    derive_psk("meshtor fixed salt v2", host.as_bytes(), password)
}

pub(crate) fn derive_psk(
    domain: &'static str,
    network: &[u8],
    password: &str,
) -> Result<NetworkKey, CryptoError> {
    // RFC 9106 section 4, second profile's memory, passes and lanes. Use a full 32-byte
    // domain-separated salt so seed-only networks retain all 256 bits of input width.
    // No negotiation or peer-selected costs. Only serve/join invoke this, never accept.
    const MEMORY_KIB: u32 = 64 * 1024;
    let params =
        Params::new(MEMORY_KIB, 3, 4, Some(KEY_LEN)).map_err(|_| CryptoError::KeyDerivation)?;
    let kdf = Argon2::new(Algorithm::Argon2id, Version::V0x13, params);
    let salt = Zeroizing::new(blake3::derive_key(domain, network));

    // Concurrent local joins (including directory clients) share a 64 MiB working-set
    // budget. Wipe the caller-owned scratch blocks on every return path.
    static SLOT: std::sync::Mutex<()> = std::sync::Mutex::new(());
    let _slot = SLOT.lock().map_err(|_| CryptoError::KeyDerivation)?;
    let mut memory = Zeroizing::new(Vec::<Block>::new());
    memory
        .try_reserve_exact(MEMORY_KIB as usize)
        .map_err(|_| CryptoError::KeyDerivation)?;
    memory.resize(MEMORY_KIB as usize, Block::default());
    let mut out = Zeroizing::new([0; KEY_LEN]);
    kdf.hash_password_into_with_memory(
        password.as_bytes(),
        &salt[..],
        &mut out[..],
        &mut memory[..],
    )
    .map_err(|_| CryptoError::KeyDerivation)?;
    Ok(NetworkKey::from_bytes(&out))
}

/// One side of a Noise XXpsk3 handshake.
///
/// XX is three messages: `-> e`, `<- e ee s es`, `-> s se psk`. Both peers learn each other's
/// static key, which is what the mesh address is derived from.
pub struct Handshake {
    state: HandshakeState,
    initiator: bool,
}

impl Handshake {
    pub fn new(
        local_static: &[u8; KEY_LEN],
        psk: &[u8; KEY_LEN],
        initiator: bool,
    ) -> Result<Self, CryptoError> {
        let params = PATTERN
            .parse()
            .map_err(|e| CryptoError::Handshake(format!("{e:?}")))?;
        let builder = Builder::new(params)
            .prologue(PROLOGUE)
            .map_err(|e| CryptoError::Handshake(format!("{e:?}")))?
            .local_private_key(local_static)
            .map_err(|e| CryptoError::Handshake(format!("{e:?}")))?
            .psk(3, psk)
            .map_err(|e| CryptoError::Handshake(format!("{e:?}")))?;
        let state = if initiator {
            builder.build_initiator()
        } else {
            builder.build_responder()
        }
        .map_err(|e| CryptoError::Handshake(format!("{e:?}")))?;
        Ok(Handshake { state, initiator })
    }

    pub fn is_initiator(&self) -> bool {
        self.initiator
    }

    pub fn is_finished(&self) -> bool {
        self.state.is_handshake_finished()
    }

    pub fn write_message(&mut self) -> Result<Vec<u8>, CryptoError> {
        let mut buf = vec![0u8; MAX_NOISE_MSG];
        let n = self
            .state
            .write_message(&[], &mut buf)
            .map_err(|e| CryptoError::Handshake(format!("{e:?}")))?;
        buf.truncate(n);
        Ok(buf)
    }

    pub fn read_message(&mut self, msg: &[u8]) -> Result<(), CryptoError> {
        let mut buf = vec![0u8; MAX_NOISE_MSG];
        let n = self
            .state
            .read_message(msg, &mut buf)
            .map_err(|e| CryptoError::Handshake(format!("{e:?}")))?;
        if n != 0 {
            return Err(CryptoError::Malformed);
        }
        Ok(())
    }

    /// The peer's static public key. Must be read before entering transport mode.
    pub fn remote_static(&self) -> Option<[u8; KEY_LEN]> {
        self.state
            .get_remote_static()
            .and_then(|k| k.try_into().ok())
    }

    pub fn into_session(self) -> Result<Session, CryptoError> {
        let state = self
            .state
            .into_transport_mode()
            .map_err(|e| CryptoError::Handshake(format!("{e:?}")))?;
        Ok(Session { state })
    }
}

/// Post-handshake transport state.
///
/// Nonces are sequential and enforced by Noise. The mesh always runs over a reliable ordered
/// stream (TCP, or a Tor stream, which is also reliable and ordered), so a frame arriving out
/// of order is tampering rather than normal reordering.
pub struct Session {
    state: TransportState,
}

impl Session {
    // XXpsk3 mixes the key only in the last flight. Consume responder nonce zero here,
    // before either implementation publishes peer state or sends application frames.
    pub(crate) fn confirm(&mut self) -> Result<Vec<u8>, CryptoError> {
        self.seal(CONFIRMATION)
    }

    pub(crate) fn verify_confirmation(&mut self, frame: &[u8]) -> Result<(), CryptoError> {
        if frame.len() != CONFIRMATION.len() + TAG_LEN || self.open(frame)? != CONFIRMATION {
            return Err(CryptoError::Aead);
        }
        Ok(())
    }

    pub fn seal(&mut self, plaintext: &[u8]) -> Result<Vec<u8>, CryptoError> {
        if plaintext.len() > MAX_PLAINTEXT {
            return Err(CryptoError::TooLarge);
        }
        let mut out = vec![0u8; plaintext.len() + TAG_LEN];
        let n = self
            .state
            .write_message(plaintext, &mut out)
            .map_err(|_| CryptoError::Aead)?;
        out.truncate(n);
        Ok(out)
    }

    pub fn open(&mut self, frame: &[u8]) -> Result<Vec<u8>, CryptoError> {
        if frame.len() < TAG_LEN || frame.len() > MAX_NOISE_MSG {
            return Err(CryptoError::Malformed);
        }
        let mut out = vec![0u8; frame.len()];
        let n = self
            .state
            .read_message(frame, &mut out)
            .map_err(|_| CryptoError::Aead)?;
        out.truncate(n);
        Ok(out)
    }

    // Noise section 11.3. Advance only the successful direction, including
    // cover. Noise continues its sequential nonce counter.
    pub(crate) fn seal_cell(&mut self, body: &[u8]) -> Result<Vec<u8>, CryptoError> {
        let sealed = self.seal(body)?;
        self.state.rekey_outgoing();
        Ok(sealed)
    }

    pub(crate) fn open_cell(&mut self, wire: &[u8]) -> Result<Vec<u8>, CryptoError> {
        let plain = self.open(wire)?;
        self.state.rekey_incoming();
        Ok(plain)
    }

    /// Split for a forwarding node, which reads from one peer and writes to another
    /// concurrently. `snow` keeps one state, so the halves share it behind the caller's lock.
    pub fn into_state(self) -> TransportState {
        self.state
    }
}

#[cfg(test)]
pub(crate) const TEST_ONION: &str =
    "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaad.onion";

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn fixed_kdf_matches_an_independent_vector_and_scopes_reused_passwords() {
        // Python blake3 + argon2-cffi, with the v2 domains and RFC 9106 parameters.
        // Pin a digest of the synthetic output instead of embedding a key.
        let key = network_psk(TEST_ONION, "example").unwrap();
        assert_eq!(
            blake3::hash(key.as_bytes()).to_hex().as_str(),
            "cc29d488d308ce6b3ee75e074ad6c6716560e0a13036e6b43b04f2cabe361a0f"
        );
        let canonical = format!("  {}/ ", TEST_ONION.to_ascii_uppercase());
        assert!(key.as_bytes() == network_psk(&canonical, "example").unwrap().as_bytes());
        let other = TEST_ONION.replacen('a', "b", 1);
        assert!(key.as_bytes() != network_psk(&other, "example").unwrap().as_bytes());
        assert!(key.as_bytes() != network_psk(TEST_ONION, "example ").unwrap().as_bytes());
    }

    #[test]
    fn invalid_network_and_empty_fixed_password_fail_without_echoing_inputs() {
        for id in [
            "",
            "bad.onion",
            "mtn1private.onion",
            "private.example",
            "private/secret.onion",
        ] {
            assert!(matches!(
                network_psk(id, "example"),
                Err(CryptoError::InvalidNetwork)
            ));
        }
        for pw in ["", "    ", "\t"] {
            assert!(matches!(
                network_psk(TEST_ONION, pw),
                Err(CryptoError::EmptyPassword)
            ));
        }
    }

    #[test]
    fn old_links_are_rejected_even_with_the_same_psk() {
        for prologue in [
            b"meshtor link v2".as_slice(),
            b"meshtor link v3",
            b"meshtor link v4 1992/80",
            b"meshtor link v5 498 packed",
            b"meshtor tfc link v1 1992/80",
        ] {
            let mut old = Builder::new(PATTERN.parse().unwrap())
                .prologue(prologue)
                .unwrap()
                .local_private_key(&[1; KEY_LEN])
                .unwrap()
                .psk(3, &[2; KEY_LEN])
                .unwrap()
                .build_initiator()
                .unwrap();
            let mut buf = [0; 128];
            let n = old.write_message(&[], &mut buf).unwrap();
            let mut new = Handshake::new(&[3; KEY_LEN], &[2; KEY_LEN], false).unwrap();
            assert!(new.read_message(&buf[..n]).is_err());
        }
    }

    #[test]
    fn confirmation_is_mandatory_session_specific_and_single_use() {
        let (mut a, mut b) = run_handshake([5; KEY_LEN], [5; KEY_LEN]).unwrap();
        let (mut other, _) = run_handshake([5; KEY_LEN], [5; KEY_LEN]).unwrap();
        let reply = b.confirm().unwrap();
        assert!(other.verify_confirmation(&reply).is_err());
        assert!(a.verify_confirmation(&reply[..reply.len() - 1]).is_err());
        a.verify_confirmation(&reply).unwrap();
        assert!(a.verify_confirmation(&reply).is_err());
        let (mut a, mut b) = run_handshake([5; KEY_LEN], [5; KEY_LEN]).unwrap();
        let wrong = b.seal(&[0; CONFIRMATION.len()]).unwrap();
        assert!(a.verify_confirmation(&wrong).is_err());
    }

    fn run_handshake(psk_a: [u8; 32], psk_b: [u8; 32]) -> Result<(Session, Session), CryptoError> {
        let a_static = [1u8; 32];
        let b_static = [2u8; 32];
        let mut a = Handshake::new(&a_static, &psk_a, true)?;
        let mut b = Handshake::new(&b_static, &psk_b, false)?;

        let m1 = a.write_message()?;
        b.read_message(&m1)?;
        let m2 = b.write_message()?;
        a.read_message(&m2)?;
        let m3 = a.write_message()?;
        b.read_message(&m3)?;

        Ok((a.into_session()?, b.into_session()?))
    }

    #[test]
    fn traffic_keys_advance_for_cover_and_data_in_each_direction() {
        let (mut a, mut b) = run_handshake([5; KEY_LEN], [5; KEY_LEN]).unwrap();
        a.verify_confirmation(&b.confirm().unwrap()).unwrap();
        let cover = crate::tfc::cell(&[]);
        let data = crate::tfc::cell(b"hello");
        for record in [&cover, &data, &cover] {
            let to_b = a.seal_cell(&record[..]).unwrap();
            let to_a = b.seal_cell(&record[..]).unwrap();
            assert_eq!(to_b.len(), crate::tfc::CELL);
            assert_eq!(to_a.len(), crate::tfc::CELL);
            assert_eq!(a.open_cell(&to_a).unwrap(), record[..]);
            assert_eq!(b.open_cell(&to_b).unwrap(), record[..]);
            assert!(a.open_cell(&to_a).is_err());
            assert!(b.open_cell(&to_b).is_err());
        }
        // A receiver that opened a valid cell without advancing its
        // incoming key cannot accept the next record at the next nonce.
        let first = a.seal_cell(&cover[..]).unwrap();
        b.open(&first).unwrap();
        assert!(b.open_cell(&a.seal_cell(&data[..]).unwrap()).is_err());
    }

    #[test]
    fn handshake_completes_and_carries_traffic() {
        let psk = [5; KEY_LEN];
        let (mut a, mut b) = run_handshake(psk, psk).unwrap();
        let frame = a.seal(b"the quick brown fox").unwrap();
        assert_eq!(b.open(&frame).unwrap(), b"the quick brown fox");
        let back = b.seal(b"reply").unwrap();
        assert_eq!(a.open(&back).unwrap(), b"reply");
    }

    #[test]
    fn wrong_network_password_fails_the_handshake() {
        let e = run_handshake([6; KEY_LEN], [7; KEY_LEN]);
        assert!(
            e.is_err(),
            "a mismatched PSK must abort the handshake itself"
        );
    }

    #[test]
    fn each_peer_learns_the_others_static_key() {
        let psk = [5; KEY_LEN];
        let a_static = [1u8; 32];
        let b_static = [2u8; 32];
        let mut a = Handshake::new(&a_static, &psk, true).unwrap();
        let mut b = Handshake::new(&b_static, &psk, false).unwrap();

        let m1 = a.write_message().unwrap();
        b.read_message(&m1).unwrap();
        let m2 = b.write_message().unwrap();
        a.read_message(&m2).unwrap();
        let m3 = a.write_message().unwrap();
        b.read_message(&m3).unwrap();

        let a_sees = a
            .remote_static()
            .expect("initiator learns responder static");
        let b_sees = b
            .remote_static()
            .expect("responder learns initiator static");
        assert_ne!(a_sees, b_sees);
        assert_eq!(a_sees, x25519_public(&b_static));
        assert_eq!(b_sees, x25519_public(&a_static));
    }

    fn x25519_public(priv_key: &[u8; 32]) -> [u8; 32] {
        let s = x25519_dalek::StaticSecret::from(*priv_key);
        *x25519_dalek::PublicKey::from(&s).as_bytes()
    }

    #[test]
    fn tampered_frame_is_rejected() {
        let psk = [5; KEY_LEN];
        let (mut a, mut b) = run_handshake(psk, psk).unwrap();
        let mut frame = a.seal(b"payload").unwrap();
        let last = frame.len() - 1;
        frame[last] ^= 0x01;
        assert!(b.open(&frame).is_err());
    }

    #[test]
    fn replayed_frame_is_rejected() {
        let psk = [5; KEY_LEN];
        let (mut a, mut b) = run_handshake(psk, psk).unwrap();
        let f = a.seal(b"once").unwrap();
        assert!(b.open(&f).is_ok());
        assert!(
            b.open(&f).is_err(),
            "sequential nonces must reject a replay"
        );
    }

    #[test]
    fn out_of_order_frames_are_rejected() {
        // Over a reliable ordered stream, reordering means tampering.
        let psk = [5; KEY_LEN];
        let (mut a, mut b) = run_handshake(psk, psk).unwrap();
        let f1 = a.seal(b"one").unwrap();
        let f2 = a.seal(b"two").unwrap();
        assert!(b.open(&f2).is_err(), "skipping a frame must fail");
        let _ = f1;
    }

    #[test]
    fn distinct_sessions_use_distinct_keys() {
        let psk = [5; KEY_LEN];
        let (mut a1, _) = run_handshake(psk, psk).unwrap();
        let (_, mut b2) = run_handshake(psk, psk).unwrap();
        let frame = a1.seal(b"cross-session").unwrap();
        assert!(
            b2.open(&frame).is_err(),
            "a frame must not open in another session"
        );
    }

    #[test]
    fn oversized_plaintext_is_refused() {
        let psk = [5; KEY_LEN];
        let (mut a, _) = run_handshake(psk, psk).unwrap();
        assert!(a.seal(&vec![0u8; MAX_PLAINTEXT + 1]).is_err());
    }
}
