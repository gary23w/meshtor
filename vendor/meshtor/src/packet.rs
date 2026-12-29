//! IPv6 inspection and the on-wire mesh frame.
//!
//! Only the fields needed to route are parsed; a forwarding node should not become an attack
//! surface by parsing more than it needs.

pub const IPV6_HEADER_LEN: usize = 40;
pub const ADDR_LEN: usize = 16;

#[derive(Debug, PartialEq)]
pub enum ParseError {
    TooShort,
    NotIpv6,
    LengthMismatch,
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Ipv6Header {
    pub src: [u8; ADDR_LEN],
    pub dst: [u8; ADDR_LEN],
    pub payload_len: u16,
    pub next_header: u8,
    pub hop_limit: u8,
}

pub fn parse_ipv6(buf: &[u8]) -> Result<Ipv6Header, ParseError> {
    if buf.len() < IPV6_HEADER_LEN {
        return Err(ParseError::TooShort);
    }
    if buf[0] >> 4 != 6 {
        return Err(ParseError::NotIpv6);
    }
    let payload_len = u16::from_be_bytes([buf[4], buf[5]]);
    if buf.len() < IPV6_HEADER_LEN + payload_len as usize {
        return Err(ParseError::LengthMismatch);
    }
    let mut src = [0u8; ADDR_LEN];
    let mut dst = [0u8; ADDR_LEN];
    src.copy_from_slice(&buf[8..24]);
    dst.copy_from_slice(&buf[24..40]);
    Ok(Ipv6Header {
        src,
        dst,
        payload_len,
        next_header: buf[6],
        hop_limit: buf[7],
    })
}

/// Returns false when the packet must be dropped. Terminates routing loops.
pub fn decrement_hop_limit(buf: &mut [u8]) -> bool {
    if buf.len() < IPV6_HEADER_LEN {
        return false;
    }
    if buf[7] <= 1 {
        return false;
    }
    buf[7] -= 1;
    true
}

/// Build a minimal IPv6 packet.
pub fn build_ipv6(src: [u8; ADDR_LEN], dst: [u8; ADDR_LEN], payload: &[u8]) -> Vec<u8> {
    let mut p = Vec::with_capacity(IPV6_HEADER_LEN + payload.len());
    p.push(0x60);
    p.extend_from_slice(&[0, 0, 0]);
    p.extend_from_slice(&(payload.len() as u16).to_be_bytes());
    p.push(59); // IPv6-NoNxt
    p.push(64); // hop limit
    p.extend_from_slice(&src);
    p.extend_from_slice(&dst);
    p.extend_from_slice(payload);
    p
}

/// Encode `(mesh addr, onion address)` pairs for a `PeerDirectory` frame.
pub fn encode_directory(entries: &[([u8; ADDR_LEN], String)]) -> Vec<u8> {
    let mut v = Vec::new();
    for (addr, onion) in entries {
        if onion.len() > u8::MAX as usize {
            continue;
        }
        v.extend_from_slice(addr);
        v.push(onion.len() as u8);
        v.extend_from_slice(onion.as_bytes());
    }
    v
}

/// Inverse of `encode_directory`. Malformed tails are ignored rather than failing the frame.
pub fn decode_directory(buf: &[u8]) -> Vec<([u8; ADDR_LEN], String)> {
    let mut out = Vec::new();
    let mut i = 0;
    while i + ADDR_LEN < buf.len() {
        let mut addr = [0u8; ADDR_LEN];
        addr.copy_from_slice(&buf[i..i + ADDR_LEN]);
        i += ADDR_LEN;
        let n = buf[i] as usize;
        i += 1;
        if i + n > buf.len() {
            break;
        }
        if let Ok(s) = std::str::from_utf8(&buf[i..i + n]) {
            out.push((addr, s.to_string()));
        }
        i += n;
    }
    out
}

/// `next_header` on every packet meshtor mints itself, and on none that the kernel hands up a
/// TUN. The markers below live at payload byte 0, which on a real TCP segment is the high byte
/// of the source port -- so 443, 993 and friends collide with them. This is what tells a
/// synthetic payload from a forwarded one, and every marker check must gate on it.
pub const NO_NEXT_HEADER: u8 = 59;

/// First payload byte of a reachability probe. A marker rather than reflexive echo, because
/// two nodes that both echo anything addressed to them would bounce a packet forever.
pub const PING: u8 = 0x01;
/// First payload byte of the reply to a `PING`.
pub const PONG: u8 = 0x02;
/// First payload byte of a forwarded TCP stream. Sits beside PING so a forwarded
/// connection is an ordinary data packet to every node that relays it.
pub const STREAM: u8 = 0x03;
/// First payload byte of a dungeon session. Keystrokes one way, rendered frames the other;
/// indistinguishable from any other data packet to a node relaying it.
pub const GAME: u8 = 0x04;
/// First payload byte of a chatroom session. Whole lines one way, rendered frames the other.
/// Collides with every TCP source port in 1280..=1535, so `NO_NEXT_HEADER` is what tells the
/// two apart -- see the note above, and the test that proves it.
pub const CHAT: u8 = 0x05;
/// First payload byte of a room directory session: a room saying it exists, or somebody asking
/// what exists. Collides with every TCP source port in 1536..=1791, so `NO_NEXT_HEADER` is again
/// the only thing separating a payload meshtor minted from one it is carrying.
pub const DIR: u8 = 0x06;

#[derive(Debug, Clone, Copy, PartialEq)]
#[repr(u8)]
pub enum FrameType {
    Data = 1,
    Keepalive = 2,
    RouteAnnounce = 3,
    /// Mesh address -> onion address pairs, so peers can dial each other directly instead of
    /// paying a relay hop forever.
    PeerDirectory = 4,
    /// End-to-end Noise handshake or ciphertext. Only this type may be relayed.
    Routed = 5,
}

impl FrameType {
    pub fn from_u8(v: u8) -> Option<FrameType> {
        match v {
            1 => Some(FrameType::Data),
            2 => Some(FrameType::Keepalive),
            3 => Some(FrameType::RouteAnnounce),
            4 => Some(FrameType::PeerDirectory),
            5 => Some(FrameType::Routed),
            _ => None,
        }
    }
}

pub fn encode_frame(t: FrameType, payload: &[u8]) -> Vec<u8> {
    let mut v = Vec::with_capacity(1 + payload.len());
    v.push(t as u8);
    v.extend_from_slice(payload);
    v
}

pub fn decode_frame(buf: &[u8]) -> Option<(FrameType, &[u8])> {
    let (first, rest) = buf.split_first()?;
    Some((FrameType::from_u8(*first)?, rest))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn roundtrip_ipv6() {
        let src = [0xfd; 16];
        let mut dst = [0u8; 16];
        dst[0] = 0xfd;
        dst[15] = 9;
        let pkt = build_ipv6(src, dst, b"hello mesh");
        let h = parse_ipv6(&pkt).unwrap();
        assert_eq!(h.src, src);
        assert_eq!(h.dst, dst);
        assert_eq!(h.payload_len as usize, b"hello mesh".len());
        assert_eq!(h.hop_limit, 64);
    }

    #[test]
    fn rejects_ipv4_and_runts() {
        assert_eq!(parse_ipv6(&[0x45; 40]).unwrap_err(), ParseError::NotIpv6);
        assert_eq!(parse_ipv6(&[0x60; 10]).unwrap_err(), ParseError::TooShort);
    }

    #[test]
    fn truncated_payload_is_rejected() {
        let mut pkt = build_ipv6([0xfd; 16], [0xfd; 16], b"12345678");
        pkt.truncate(IPV6_HEADER_LEN + 3);
        assert_eq!(parse_ipv6(&pkt).unwrap_err(), ParseError::LengthMismatch);
    }

    #[test]
    fn hop_limit_stops_loops() {
        let mut pkt = build_ipv6([0xfd; 16], [0xfd; 16], b"x");
        pkt[7] = 2;
        assert!(decrement_hop_limit(&mut pkt));
        assert_eq!(pkt[7], 1);
        assert!(
            !decrement_hop_limit(&mut pkt),
            "must refuse to forward at hop limit 1"
        );
    }

    #[test]
    fn frame_roundtrip() {
        let f = encode_frame(FrameType::Data, b"abc");
        let (t, p) = decode_frame(&f).unwrap();
        assert_eq!(t, FrameType::Data);
        assert_eq!(p, b"abc");
        assert!(
            decode_frame(&[99, 1, 2]).is_none(),
            "unknown frame type must not parse"
        );
        assert!(decode_frame(&[]).is_none());
    }
}
