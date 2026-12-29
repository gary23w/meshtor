//! Peer link transports.
//!
//! `TcpTransport` dials a real IP and the peer learns it. `Socks5Transport` dials a .onion and
//! the peer learns nothing about location. The mesh layer above is identical either way.

use std::io::{self, Read, Write};
use std::net::{SocketAddr, TcpStream, ToSocketAddrs};
use std::time::Duration;

pub trait PeerLink: Read + Write + Send {
    fn describe(&self) -> String;
}

impl PeerLink for TcpStream {
    fn describe(&self) -> String {
        match self.peer_addr() {
            Ok(a) => format!("tcp://{a}"),
            Err(_) => "tcp://<closed>".into(),
        }
    }
}

pub fn dial_tcp(addr: &str, timeout: Duration) -> io::Result<TcpStream> {
    let sa: SocketAddr = addr
        .to_socket_addrs()?
        .next()
        .ok_or_else(|| io::Error::new(io::ErrorKind::InvalidInput, "no address"))?;
    let s = TcpStream::connect_timeout(&sa, timeout)?;
    s.set_nodelay(true)?;
    Ok(s)
}

// SOCKS5 (RFC 1928) with hostname addressing (ATYP=0x03). Hostname addressing is mandatory:
// resolving a .onion locally would emit a DNS query that leaks the destination.

const SOCKS5_VERSION: u8 = 0x05;
const CMD_CONNECT: u8 = 0x01;
const ATYP_IPV4: u8 = 0x01;
const ATYP_DOMAIN: u8 = 0x03;
const ATYP_IPV6: u8 = 0x04;

#[derive(Debug)]
pub enum Socks5Error {
    Io(io::Error),
    Version(u8),
    AuthRejected,
    Reply(u8),
    BadAddressType(u8),
    HostTooLong,
}

impl std::fmt::Display for Socks5Error {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Socks5Error::Io(e) => write!(f, "io: {e}"),
            Socks5Error::Version(v) => write!(f, "bad socks version {v:#x}"),
            Socks5Error::AuthRejected => write!(f, "proxy rejected no-auth"),
            Socks5Error::Reply(c) => write!(f, "socks connect failed: {}", reply_str(*c)),
            Socks5Error::BadAddressType(t) => write!(f, "bad bind addr type {t:#x}"),
            Socks5Error::HostTooLong => write!(f, "hostname exceeds 255 bytes"),
        }
    }
}

impl From<io::Error> for Socks5Error {
    fn from(e: io::Error) -> Self {
        Socks5Error::Io(e)
    }
}

pub fn reply_str(code: u8) -> &'static str {
    match code {
        0x00 => "succeeded",
        0x01 => "general failure",
        0x02 => "connection not allowed",
        0x03 => "network unreachable",
        0x04 => "host unreachable",
        0x05 => "connection refused",
        0x06 => "TTL expired",
        0x07 => "command not supported",
        0x08 => "address type not supported",
        _ => "unknown",
    }
}

/// SOCKS5 CONNECT over an already-open stream to the proxy.
pub fn socks5_connect<S: Read + Write>(
    stream: &mut S,
    host: &str,
    port: u16,
) -> Result<(), Socks5Error> {
    if host.len() > 255 {
        return Err(Socks5Error::HostTooLong);
    }

    // greeting: VER=5, one method, 0x00 = no authentication
    stream.write_all(&[SOCKS5_VERSION, 0x01, 0x00])?;
    stream.flush()?;

    let mut resp = [0u8; 2];
    stream.read_exact(&mut resp)?;
    if resp[0] != SOCKS5_VERSION {
        return Err(Socks5Error::Version(resp[0]));
    }
    if resp[1] != 0x00 {
        return Err(Socks5Error::AuthRejected);
    }

    // request: VER, CMD=CONNECT, RSV, ATYP=DOMAIN, LEN, host, port
    let mut req = Vec::with_capacity(7 + host.len());
    req.extend_from_slice(&[SOCKS5_VERSION, CMD_CONNECT, 0x00, ATYP_DOMAIN]);
    req.push(host.len() as u8);
    req.extend_from_slice(host.as_bytes());
    req.extend_from_slice(&port.to_be_bytes());
    stream.write_all(&req)?;
    stream.flush()?;

    let mut head = [0u8; 4];
    stream.read_exact(&mut head)?;
    if head[0] != SOCKS5_VERSION {
        return Err(Socks5Error::Version(head[0]));
    }
    if head[1] != 0x00 {
        return Err(Socks5Error::Reply(head[1]));
    }
    // drain BND.ADDR/BND.PORT so the stream is positioned at application data
    match head[3] {
        ATYP_IPV4 => {
            let mut b = [0u8; 4 + 2];
            stream.read_exact(&mut b)?;
        }
        ATYP_IPV6 => {
            let mut b = [0u8; 16 + 2];
            stream.read_exact(&mut b)?;
        }
        ATYP_DOMAIN => {
            let mut l = [0u8; 1];
            stream.read_exact(&mut l)?;
            let mut b = vec![0u8; l[0] as usize + 2];
            stream.read_exact(&mut b)?;
        }
        other => return Err(Socks5Error::BadAddressType(other)),
    }
    Ok(())
}

/// Dial a .onion through a local Tor SOCKS port. The embedded-Arti path in `tor_transport`
/// supersedes this; kept for interoperating with an existing system Tor.
pub fn dial_onion(
    proxy: &str,
    onion_host: &str,
    onion_port: u16,
    timeout: Duration,
) -> Result<TcpStream, Socks5Error> {
    let mut s = dial_tcp(proxy, timeout)?;
    s.set_read_timeout(Some(timeout))?;
    s.set_write_timeout(Some(timeout))?;
    socks5_connect(&mut s, onion_host, onion_port)?;
    // Nagle off: mesh frames are small and latency-sensitive.
    s.set_nodelay(true)?;
    Ok(s)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Cursor;

    struct MockProxy {
        to_client: Cursor<Vec<u8>>,
        from_client: Vec<u8>,
    }

    impl MockProxy {
        fn new(script: Vec<u8>) -> Self {
            MockProxy {
                to_client: Cursor::new(script),
                from_client: Vec::new(),
            }
        }
    }

    impl Read for MockProxy {
        fn read(&mut self, buf: &mut [u8]) -> io::Result<usize> {
            self.to_client.read(buf)
        }
    }

    impl Write for MockProxy {
        fn write(&mut self, buf: &[u8]) -> io::Result<usize> {
            self.from_client.extend_from_slice(buf);
            Ok(buf.len())
        }
        fn flush(&mut self) -> io::Result<()> {
            Ok(())
        }
    }

    fn ok_script() -> Vec<u8> {
        vec![0x05, 0x00, 0x05, 0x00, 0x00, 0x01, 0, 0, 0, 0, 0, 0]
    }

    #[test]
    fn sends_hostname_not_a_resolved_ip() {
        let onion = "abcdefghijklmnopqrstuvwxyz234567abcdefghijklmnopqrstuvwxyz234567abcd.onion";
        let mut p = MockProxy::new(ok_script());
        socks5_connect(&mut p, onion, 9001).unwrap();

        let w = &p.from_client;
        assert_eq!(&w[..3], &[0x05, 0x01, 0x00], "greeting");
        assert_eq!(w[3], 0x05);
        assert_eq!(w[4], 0x01, "CONNECT");
        assert_eq!(
            w[6], ATYP_DOMAIN,
            "must use hostname addressing so the .onion is never resolved locally"
        );
        let hlen = w[7] as usize;
        assert_eq!(&w[8..8 + hlen], onion.as_bytes());
        assert_eq!(&w[8 + hlen..8 + hlen + 2], &9001u16.to_be_bytes());
    }

    #[test]
    fn surfaces_proxy_refusal() {
        let mut p = MockProxy::new(vec![0x05, 0x00, 0x05, 0x04, 0x00, 0x01, 0, 0, 0, 0, 0, 0]);
        let e = socks5_connect(&mut p, "x.onion", 1).unwrap_err();
        match e {
            Socks5Error::Reply(0x04) => {}
            other => panic!("expected reply 0x04, got {other}"),
        }
    }

    #[test]
    fn rejects_non_socks5_proxy() {
        let mut p = MockProxy::new(vec![0x04, 0x00]);
        assert!(matches!(
            socks5_connect(&mut p, "x.onion", 1).unwrap_err(),
            Socks5Error::Version(0x04)
        ));
    }

    #[test]
    fn rejects_auth_demand() {
        let mut p = MockProxy::new(vec![0x05, 0x02]);
        assert!(matches!(
            socks5_connect(&mut p, "x.onion", 1).unwrap_err(),
            Socks5Error::AuthRejected
        ));
    }

    #[test]
    fn drains_domain_bind_address() {
        let mut script = vec![0x05, 0x00, 0x05, 0x00, 0x00, ATYP_DOMAIN, 0x03];
        script.extend_from_slice(b"abc");
        script.extend_from_slice(&[0x00, 0x50]);
        script.extend_from_slice(b"APPDATA");
        let mut p = MockProxy::new(script);
        socks5_connect(&mut p, "x.onion", 80).unwrap();
        let mut rest = Vec::new();
        p.read_to_end(&mut rest).unwrap();
        assert_eq!(
            &rest, b"APPDATA",
            "stream must be positioned at application data"
        );
    }

    #[test]
    fn rejects_overlong_hostname() {
        let mut p = MockProxy::new(ok_script());
        let long = "a".repeat(256);
        assert!(matches!(
            socks5_connect(&mut p, &long, 1).unwrap_err(),
            Socks5Error::HostTooLong
        ));
    }
}
