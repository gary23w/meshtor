//! Offline file handoff. Only the two endpoints need a password-protected
//! random key. The relay moves an opaque packet and never extracts a path,
//! content type, command, application, key identifier, or original length.
use crate::crypto::{derive_psk, NetworkKey};
use chacha20poly1305::{
    aead::{AeadInPlace, KeyInit},
    XChaCha20Poly1305, XNonce,
};
use rand_core::{OsRng, RngCore};
use std::fs::{File, OpenOptions};
use std::io::{self, Read, Write};
use std::path::Path;
use zeroize::Zeroizing;

const KEY: &[u8; 8] = b"MTK1\0\0\0\0";
const PACKET: &[u8; 8] = b"MTP1\0\0\0\0";
const PREFIX: usize = 8 + 24;
const TAG: usize = 16;
const BLOCK: usize = 64 * 1024;
pub const MAX_WIRE: usize = 16 * 1024 * 1024;
pub const MAX_INPUT: usize = MAX_WIRE - PREFIX - TAG - 4;

fn invalid() -> io::Error {
    io::Error::new(
        io::ErrorKind::InvalidData,
        "invalid TFC handoff, key or password",
    )
}

fn header(kind: &[u8; 8]) -> [u8; PREFIX] {
    let mut bytes = [0; PREFIX];
    bytes[..8].copy_from_slice(kind);
    OsRng.fill_bytes(&mut bytes[8..]);
    bytes
}

fn encrypt(
    key: &NetworkKey,
    head: &[u8; PREFIX],
    mut body: Zeroizing<Vec<u8>>,
) -> io::Result<Vec<u8>> {
    XChaCha20Poly1305::new(key.as_bytes().into())
        .encrypt_in_place(XNonce::from_slice(&head[8..]), head, &mut *body)
        .map_err(|_| invalid())?;
    let mut wire = Vec::with_capacity(PREFIX + body.len());
    wire.extend_from_slice(head);
    wire.extend_from_slice(&body);
    Ok(wire)
}

fn decrypt(key: &NetworkKey, wire: &[u8]) -> io::Result<Zeroizing<Vec<u8>>> {
    let (head, rest) = wire.split_at(PREFIX);
    let mut body = Zeroizing::new(rest.to_vec());
    XChaCha20Poly1305::new(key.as_bytes().into())
        .decrypt_in_place(XNonce::from_slice(&head[8..]), head, &mut *body)
        .map_err(|_| invalid())?;
    Ok(body)
}

/// Argon2id uses the same fixed, bounded cost as private networks, with a
/// separate domain and fresh salt per key. Neither cost nor role is peer-set.
pub fn protect_key(key: &NetworkKey, password: &str) -> io::Result<Vec<u8>> {
    if password.trim().is_empty() {
        return Err(invalid());
    }
    let head = header(KEY);
    let wrap = derive_psk("meshtor tfc offline key v1", &head, password).map_err(|_| invalid())?;
    let mut body = Zeroizing::new(Vec::with_capacity(32 + TAG));
    body.extend_from_slice(key.as_bytes());
    encrypt(&wrap, &head, body)
}

pub fn unlock(wire: &[u8], password: &str) -> io::Result<NetworkKey> {
    if !wire.starts_with(KEY) || wire.len() != PREFIX + 32 + TAG {
        return Err(invalid());
    }
    let wrap = derive_psk("meshtor tfc offline key v1", &wire[..PREFIX], password)
        .map_err(|_| invalid())?;
    let body = decrypt(&wrap, wire)?;
    Ok(NetworkKey::from_bytes(
        body[..].try_into().map_err(|_| invalid())?,
    ))
}

pub fn fingerprint(key: &NetworkKey) -> String {
    let id = blake3::derive_key("meshtor tfc key fingerprint v1", key.as_bytes());
    data_encoding::HEXUPPER
        .encode(&id[..20])
        .as_bytes()
        .chunks(4)
        .map(|v| std::str::from_utf8(v).unwrap())
        .collect::<Vec<_>>()
        .join(" ")
}

pub fn seal(key: &NetworkKey, input: &[u8]) -> io::Result<Vec<u8>> {
    if input.len() > MAX_INPUT {
        return Err(invalid());
    }
    let size = (PREFIX + TAG + 4 + input.len()).next_multiple_of(BLOCK);
    let mut body = Zeroizing::new(Vec::with_capacity(size - PREFIX));
    body.extend_from_slice(&(input.len() as u32).to_be_bytes());
    body.extend_from_slice(input);
    body.resize(size - PREFIX - TAG, 0);
    encrypt(key, &header(PACKET), body)
}

/// Only a framing check. A networked relay can never authenticate content.
pub fn check_packet(wire: &[u8]) -> io::Result<()> {
    if !wire.starts_with(PACKET) || wire.len() > MAX_WIRE || wire.len() % BLOCK != 0 {
        return Err(invalid());
    }
    Ok(())
}

/// Exactly one length-delimited packet per invocation. No reverse path,
/// acknowledgements, file names or executable commands. Use binary pipes.
pub fn emit(mut stream: impl Write, wire: &[u8]) -> io::Result<()> {
    check_packet(wire)?;
    stream.write_all(&(wire.len() as u32).to_be_bytes())?;
    stream.write_all(wire)?;
    stream.flush()
}

pub fn collect(mut stream: impl Read) -> io::Result<Vec<u8>> {
    let mut size = [0; 4];
    stream.read_exact(&mut size)?;
    let size = u32::from_be_bytes(size) as usize;
    if !(BLOCK..=MAX_WIRE).contains(&size) || size % BLOCK != 0 {
        return Err(invalid());
    }
    let mut wire = vec![0; size];
    stream.read_exact(&mut wire)?;
    check_packet(&wire)?;
    Ok(wire)
}

fn open(key: &NetworkKey, wire: &[u8]) -> io::Result<Zeroizing<Vec<u8>>> {
    check_packet(wire)?;
    let body = decrypt(key, wire)?;
    let n = u32::from_be_bytes(body[..4].try_into().unwrap()) as usize;
    if n > body.len() - 4 || body.len() - 4 - n >= BLOCK || body[4 + n..].iter().any(|&b| b != 0) {
        return Err(invalid());
    }
    Ok(Zeroizing::new(body[4..4 + n].to_vec()))
}

pub fn read(path: &Path, limit: usize) -> io::Result<Zeroizing<Vec<u8>>> {
    let mut opts = OpenOptions::new();
    opts.read(true);
    #[cfg(unix)]
    {
        use std::os::unix::fs::OpenOptionsExt;
        opts.custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK);
    }
    let file = opts.open(path)?;
    let meta = file.metadata()?;
    if !meta.is_file() || meta.len() > limit as u64 {
        return Err(invalid());
    }
    let mut data = Zeroizing::new(Vec::with_capacity(meta.len() as usize + 1));
    file.take(limit as u64 + 1).read_to_end(&mut data)?;
    if data.len() as u64 != meta.len() {
        return Err(invalid());
    }
    Ok(data)
}

fn create(path: &Path) -> io::Result<File> {
    let mut opts = OpenOptions::new();
    opts.write(true).create_new(true);
    #[cfg(unix)]
    {
        use std::os::unix::fs::OpenOptionsExt;
        opts.mode(0o600);
    }
    opts.open(path)
}

pub fn save(path: &Path, bytes: &[u8]) -> io::Result<()> {
    let mut file = create(path)?;
    file.write_all(bytes)?;
    file.sync_all()
}

/// Refuse a second delivery under the same local key directory. Authenticate
/// before creating either file. The tombstone is claimed atomically and synced
/// before any plaintext is released. A write error may consume a delivery.
pub fn deliver(key: &NetworkKey, key_path: &Path, wire: &[u8], target: &Path) -> io::Result<()> {
    let plain = open(key, wire)?;
    let id = blake3::keyed_hash(key.as_bytes(), &wire[..PREFIX]);
    let receipt = key_path.with_file_name(format!(".mt-received-{}", id.to_hex()));
    if target.try_exists()? {
        return Err(io::Error::new(
            io::ErrorKind::AlreadyExists,
            "choose a new output path",
        ));
    }
    let marker = create(&receipt).map_err(|e| {
        if e.kind() == io::ErrorKind::AlreadyExists {
            io::Error::new(e.kind(), "packet already received")
        } else {
            e
        }
    })?;
    marker.sync_all()?;
    #[cfg(unix)]
    File::open(
        receipt
            .parent()
            .filter(|p| !p.as_os_str().is_empty())
            .unwrap_or(Path::new(".")),
    )?
    .sync_all()?;
    save(target, &plain)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn opaque_handoff_authenticates_before_release() {
        let key = NetworkKey::random();
        let protected = protect_key(&key, "test password").unwrap();
        let other = unlock(&protected, "test password").unwrap();
        assert_eq!(fingerprint(&key), fingerprint(&other));
        assert!(unlock(&protected, "wrong").is_err());
        assert!(check_packet(&protected).is_err());
        let input = b"arbitrary payload\0\xff";
        let mut wire = seal(&key, input).unwrap();
        assert_eq!(wire.len(), BLOCK);
        assert_ne!(wire, seal(&key, input).unwrap());
        assert_eq!(&*open(&other, &wire).unwrap(), input);
        assert!(open(&NetworkKey::random(), &wire).is_err());
        assert!(open(&key, &wire[1..]).is_err());
        for i in [0, 8, PREFIX, BLOCK - 1] {
            wire[i] ^= 1;
            assert!(open(&key, &wire).is_err());
            wire[i] ^= 1;
        }
        assert_eq!(seal(&key, &vec![0; BLOCK]).unwrap().len(), BLOCK * 2);
        assert!(seal(&key, &vec![0; MAX_INPUT + 1]).is_err());
    }

    #[test]
    fn one_way_frames_cannot_request_unbounded_allocations() {
        let packet = seal(&NetworkKey::random(), b"data").unwrap();
        let mut pipe = vec![];
        emit(&mut pipe, &packet).unwrap();
        assert_eq!(collect(&pipe[..]).unwrap(), packet);
        assert!(collect(&pipe[..pipe.len() - 1]).is_err());
        assert!(collect(&[0xff; 4][..]).is_err());
        assert!(collect(&[0; 4][..]).is_err());
        assert!(emit(&mut pipe, b"unsealed").is_err());
    }

    #[test]
    fn receipt_is_local_and_never_written_for_a_forgery() {
        let key = NetworkKey::random();
        let dir = std::env::temp_dir().join(format!("mesh-transfer-{:016x}", OsRng.next_u64()));
        std::fs::create_dir(&dir).unwrap();
        let path = dir.join("private.key");
        let target = dir.join("result");
        let mut wire = seal(&key, b"intact").unwrap();
        wire[PREFIX] ^= 1;
        assert!(deliver(&key, &path, &wire, &target).is_err());
        assert!(!target.exists());
        wire[PREFIX] ^= 1;
        deliver(&key, &path, &wire, &target).unwrap();
        assert!(deliver(&key, &path, &wire, &dir.join("copy")).is_err());
        assert!(save(&target, b"replacement").is_err());
        assert_eq!(std::fs::read(&target).unwrap(), b"intact");
        std::fs::remove_file(target).unwrap();
        let receipt = path.with_file_name(format!(
            ".mt-received-{}",
            blake3::keyed_hash(key.as_bytes(), &wire[..PREFIX]).to_hex()
        ));
        std::fs::remove_file(receipt).unwrap();
        std::fs::remove_dir(dir).unwrap();
    }
}
