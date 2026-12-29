//! Node identity and the mesh address derived from it.
//!
//! The address is a pure function of the public key *and of the network it is used on*. Within
//! one network it is stable, which is what routing needs; across networks the same node presents
//! different addresses. Peers also learn the public key during the Noise exchange. Use a
//! separate keypair for each network to avoid linking those addresses via that public key.
//!
//! This does not make a node anonymous. Inside a single network the address remains a stable
//! pseudonym for as long as the node keeps its key, and none of Tor's own weaknesses are touched.

use crate::crypto::NetworkKey;
use rand_core::OsRng;
use x25519_dalek::{PublicKey, StaticSecret};

pub const ADDR_LEN: usize = 16;

/// The binding used before a node has joined a network. Every real path calls
/// [`Identity::in_network`] with the network PSK before the address reaches the wire.
pub const UNBOUND_NETWORK: [u8; 32] = [0u8; 32];

#[derive(Clone)]
pub struct Identity {
    secret: StaticSecret,
    public: PublicKey,
    network: NetworkKey,
    addr: [u8; ADDR_LEN],
}

impl Identity {
    pub fn generate() -> Self {
        Self::from_secret(StaticSecret::random_from_rng(OsRng))
    }

    pub fn from_seed(seed: [u8; 32]) -> Self {
        Self::from_secret(StaticSecret::from(seed))
    }

    fn from_secret(secret: StaticSecret) -> Self {
        let public = PublicKey::from(&secret);
        let addr = derive_addr(public.as_bytes(), &UNBOUND_NETWORK);
        Identity {
            secret,
            public,
            network: NetworkKey::from_bytes(&UNBOUND_NETWORK),
            addr,
        }
    }

    /// Bind this identity to one network, recomputing the address. The key is unchanged; only
    /// the name the node answers to is, and it is unrelated to its name on any other network.
    pub fn in_network(mut self, network: &NetworkKey) -> Self {
        self.network = network.clone();
        self.addr = derive_addr(self.public.as_bytes(), network.as_bytes());
        self
    }

    pub fn network(&self) -> &[u8; 32] {
        self.network.as_bytes()
    }

    pub fn public(&self) -> &PublicKey {
        &self.public
    }

    pub fn secret(&self) -> &StaticSecret {
        &self.secret
    }

    /// Raw private scalar, for Noise.
    pub fn secret_bytes(&self) -> zeroize::Zeroizing<[u8; 32]> {
        zeroize::Zeroizing::new(self.secret.to_bytes())
    }

    pub fn addr(&self) -> [u8; ADDR_LEN] {
        self.addr
    }

    pub fn addr_string(&self) -> String {
        format_addr(&self.addr)
    }
}

/// fd00::/8 prefix plus 120 bits of BLAKE3(domain, network, pubkey).
///
/// Mixing the network in is what stops one node carrying the same name onto every mesh it
/// joins. Both sides can compute it: a peer's address falls out of the static key the Noise
/// handshake authenticates plus the network PSK they already share.
pub fn derive_addr(pubkey: &[u8; 32], network: &[u8; 32]) -> [u8; ADDR_LEN] {
    let mut h = blake3::Hasher::new();
    h.update(b"meshtor mesh address v2");
    h.update(network);
    h.update(pubkey);
    let digest = h.finalize();
    let hb = digest.as_bytes();
    let mut addr = [0u8; ADDR_LEN];
    addr[0] = 0xfd;
    addr[1..].copy_from_slice(&hb[..ADDR_LEN - 1]);
    addr
}

pub fn format_addr(addr: &[u8; ADDR_LEN]) -> String {
    let mut groups = Vec::with_capacity(8);
    for i in 0..8 {
        groups.push(format!(
            "{:x}",
            u16::from_be_bytes([addr[i * 2], addr[i * 2 + 1]])
        ));
    }
    groups.join(":")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn addr_is_deterministic_from_key() {
        let id1 = Identity::from_seed([7u8; 32]);
        let id2 = Identity::from_seed([7u8; 32]);
        assert_eq!(id1.addr(), id2.addr(), "same key must yield same address");
        assert_eq!(id1.addr()[0], 0xfd, "must sit in the fd00::/8 ULA range");
    }

    #[test]
    fn distinct_keys_give_distinct_addrs() {
        let a = Identity::from_seed([1u8; 32]);
        let b = Identity::from_seed([2u8; 32]);
        assert_ne!(a.addr(), b.addr());
    }

    /// Routing needs this: within one network the address must not move under it.
    #[test]
    fn addr_survives_restart() {
        let seed = [42u8; 32];
        let net = NetworkKey::from_bytes(&[1; 32]);
        let before = Identity::from_seed(seed).in_network(&net).addr_string();
        let after = Identity::from_seed(seed).in_network(&net).addr_string();
        assert_eq!(before, after);
    }

    #[test]
    fn one_node_is_unlinkable_across_networks() {
        // The property that matters: joining two meshes must not hand both operators the same
        // name to compare. Same key, two networks, two unrelated addresses.
        let seed = [42u8; 32];
        let a = Identity::from_seed(seed).in_network(&NetworkKey::from_bytes(&[2; 32]));
        let b = Identity::from_seed(seed).in_network(&NetworkKey::from_bytes(&[3; 32]));
        assert_ne!(
            a.addr(),
            b.addr(),
            "the same node must not answer to one address on every mesh it joins"
        );
        assert_eq!(
            a.public().as_bytes(),
            b.public().as_bytes(),
            "the key itself is unchanged; only the derived name differs"
        );
        assert_eq!(a.addr()[0], 0xfd);
        assert_eq!(b.addr()[0], 0xfd);
    }

    #[test]
    fn peers_derive_the_same_address_we_do() {
        // A peer computes our address from our static key plus the shared PSK. If that ever
        // disagreed with our own view, routing would silently break.
        let net = NetworkKey::from_bytes(&[4; 32]);
        let me = Identity::from_seed([5u8; 32]).in_network(&net);
        assert_eq!(
            me.addr(),
            derive_addr(me.public().as_bytes(), net.as_bytes())
        );
    }
}
