//! Encrypted peer link over any byte stream.
//!
//! Generic over the stream so the same code runs over TCP, over a SOCKS5 connection to a
//! .onion, or over a delay-injecting wrapper for measurement.

use std::io::{self, Read, Write};
use std::sync::{Arc, Mutex};

use crate::crypto::{Handshake, Session};
use crate::identity::Identity;
use crate::packet::{decode_frame, encode_frame, FrameType};

/// Cap on a length prefix, so a hostile peer cannot induce an unbounded allocation.
pub const MAX_FRAME: usize = 65535;

fn write_msg<S: Write>(s: &mut S, msg: &[u8]) -> io::Result<()> {
    if msg.len() > MAX_FRAME {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "message too large",
        ));
    }
    s.write_all(&(msg.len() as u16).to_be_bytes())?;
    s.write_all(msg)?;
    s.flush()
}

fn read_msg<S: Read>(s: &mut S) -> io::Result<Vec<u8>> {
    let mut len = [0u8; 2];
    s.read_exact(&mut len)?;
    let n = u16::from_be_bytes(len) as usize;
    if n == 0 {
        return Err(io::Error::new(io::ErrorKind::InvalidData, "empty message"));
    }
    let mut buf = vec![0u8; n];
    s.read_exact(&mut buf)?;
    Ok(buf)
}

fn hs_err(e: crate::crypto::CryptoError) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, e.to_string())
}

pub struct Link<S: Read + Write> {
    stream: S,
    session: Arc<Mutex<Session>>,
    peer_static: [u8; 32],
    peer_addr: [u8; 16],
}

impl<S: Read + Write> Link<S> {
    /// Dialing side: `-> e`, `<- e ee s es`, `-> s se psk`.
    pub fn initiate(mut stream: S, id: &Identity, psk: &[u8; 32]) -> io::Result<Self> {
        #[cfg(feature = "tor")]
        if crate::tfc::required() {
            return Err(io::Error::other("TFC requires the paced async transport"));
        }
        let mut hs = Handshake::new(&id.secret_bytes(), psk, true).map_err(hs_err)?;
        write_msg(&mut stream, &hs.write_message().map_err(hs_err)?)?;
        hs.read_message(&read_msg(&mut stream)?).map_err(hs_err)?;
        write_msg(&mut stream, &hs.write_message().map_err(hs_err)?)?;
        Self::finish(stream, hs, psk)
    }

    /// Accepting side.
    pub fn accept(mut stream: S, id: &Identity, psk: &[u8; 32]) -> io::Result<Self> {
        #[cfg(feature = "tor")]
        if crate::tfc::required() {
            return Err(io::Error::other("TFC requires the paced async transport"));
        }
        let mut hs = Handshake::new(&id.secret_bytes(), psk, false).map_err(hs_err)?;
        hs.read_message(&read_msg(&mut stream)?).map_err(hs_err)?;
        write_msg(&mut stream, &hs.write_message().map_err(hs_err)?)?;
        hs.read_message(&read_msg(&mut stream)?).map_err(hs_err)?;
        Self::finish(stream, hs, psk)
    }

    fn finish(mut stream: S, hs: Handshake, psk: &[u8; 32]) -> io::Result<Self> {
        let peer_static = hs
            .remote_static()
            .ok_or_else(|| io::Error::new(io::ErrorKind::InvalidData, "peer sent no static key"))?;
        let peer_addr = crate::identity::derive_addr(&peer_static, psk);
        let initiator = hs.is_initiator();
        let mut session = hs.into_session().map_err(hs_err)?;
        if initiator {
            session
                .verify_confirmation(&read_msg(&mut stream)?)
                .map_err(hs_err)?;
        } else {
            write_msg(&mut stream, &session.confirm().map_err(hs_err)?)?;
        }
        Ok(Link {
            stream,
            session: Arc::new(Mutex::new(session)),
            peer_static,
            peer_addr,
        })
    }

    /// Peer address, derived from the static key it presented.
    pub fn peer_addr(&self) -> [u8; 16] {
        self.peer_addr
    }

    pub fn peer_static(&self) -> &[u8; 32] {
        &self.peer_static
    }

    pub fn send(&mut self, t: FrameType, payload: &[u8]) -> io::Result<()> {
        let sealed = self
            .session
            .lock()
            .unwrap()
            .seal(&encode_frame(t, payload))
            .map_err(|e| io::Error::other(e.to_string()))?;
        write_msg(&mut self.stream, &sealed)
    }

    pub fn recv(&mut self) -> io::Result<(FrameType, Vec<u8>)> {
        let buf = read_msg(&mut self.stream)?;
        let plain = self
            .session
            .lock()
            .unwrap()
            .open(&buf)
            .map_err(|e| io::Error::new(io::ErrorKind::InvalidData, e.to_string()))?;
        let (t, payload) = decode_frame(&plain)
            .ok_or_else(|| io::Error::new(io::ErrorKind::InvalidData, "frame"))?;
        Ok((t, payload.to_vec()))
    }

    pub fn into_inner(self) -> S {
        self.stream
    }
}

impl Link<std::net::TcpStream> {
    /// Split into independently-owned read and write halves, so a relay is not half-duplex.
    ///
    /// Noise keeps a single transport state, so both halves share it behind one lock. The lock
    /// is held only for the AEAD call, never across I/O.
    pub fn split(
        self,
    ) -> io::Result<(
        LinkReader<std::net::TcpStream>,
        LinkWriter<std::net::TcpStream>,
    )> {
        let read_half = self.stream.try_clone()?;
        let write_half = self.stream;
        Ok((
            LinkReader {
                stream: read_half,
                session: Arc::clone(&self.session),
                peer_addr: self.peer_addr,
            },
            LinkWriter {
                stream: write_half,
                session: self.session,
                peer_addr: self.peer_addr,
            },
        ))
    }
}

pub struct LinkReader<R: Read> {
    stream: R,
    session: Arc<Mutex<Session>>,
    peer_addr: [u8; 16],
}

pub struct LinkWriter<W: Write> {
    stream: W,
    session: Arc<Mutex<Session>>,
    peer_addr: [u8; 16],
}

impl<R: Read> LinkReader<R> {
    pub fn peer_addr(&self) -> [u8; 16] {
        self.peer_addr
    }

    pub fn recv(&mut self) -> io::Result<(FrameType, Vec<u8>)> {
        let buf = read_msg(&mut self.stream)?;
        let plain = self
            .session
            .lock()
            .unwrap()
            .open(&buf)
            .map_err(|e| io::Error::new(io::ErrorKind::InvalidData, e.to_string()))?;
        let (t, payload) = decode_frame(&plain)
            .ok_or_else(|| io::Error::new(io::ErrorKind::InvalidData, "frame"))?;
        Ok((t, payload.to_vec()))
    }
}

impl<W: Write> LinkWriter<W> {
    pub fn peer_addr(&self) -> [u8; 16] {
        self.peer_addr
    }

    pub fn send(&mut self, t: FrameType, payload: &[u8]) -> io::Result<()> {
        let sealed = self
            .session
            .lock()
            .unwrap()
            .seal(&encode_frame(t, payload))
            .map_err(|e| io::Error::other(e.to_string()))?;
        write_msg(&mut self.stream, &sealed)
    }
}

/// Injects a fixed one-way read delay. Reproduces propagation delay only, not queueing,
/// congestion control, jitter or loss.
pub struct DelayedStream<S> {
    inner: S,
    one_way: std::time::Duration,
}

impl<S> DelayedStream<S> {
    pub fn new(inner: S, one_way: std::time::Duration) -> Self {
        DelayedStream { inner, one_way }
    }
}

impl<S: Read> Read for DelayedStream<S> {
    fn read(&mut self, buf: &mut [u8]) -> io::Result<usize> {
        std::thread::sleep(self.one_way);
        self.inner.read(buf)
    }
}

impl<S: Write> Write for DelayedStream<S> {
    fn write(&mut self, buf: &[u8]) -> io::Result<usize> {
        self.inner.write(buf)
    }
    fn flush(&mut self) -> io::Result<()> {
        self.inner.flush()
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::identity::Identity;
    use std::net::{TcpListener, TcpStream};
    use std::thread;

    #[test]
    fn end_to_end_over_real_socket() {
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let addr = listener.local_addr().unwrap();
        // Addresses are network-scoped, so both ends must be bound to the same network
        // before their addresses mean anything to each other.
        let psk = crate::crypto::network_psk(crate::crypto::TEST_ONION, "net").unwrap();
        let server_id = Identity::from_seed([11u8; 32]).in_network(&psk);
        let client_id = Identity::from_seed([22u8; 32]).in_network(&psk);
        let server_pub_addr = server_id.addr();
        let client_pub_addr = client_id.addr();

        let h = thread::spawn(move || {
            let (sock, _) = listener.accept().unwrap();
            let mut link = Link::accept(sock, &server_id, server_id.network()).unwrap();
            assert_eq!(link.peer_addr(), client_pub_addr);
            let (t, payload) = link.recv().unwrap();
            link.send(t, &payload).unwrap();
        });

        let sock = TcpStream::connect(addr).unwrap();
        let mut link = Link::initiate(sock, &client_id, client_id.network()).unwrap();
        assert_eq!(link.peer_addr(), server_pub_addr);

        let pkt =
            crate::packet::build_ipv6(client_id.addr(), server_pub_addr, b"ping through mesh");
        link.send(FrameType::Data, &pkt).unwrap();
        let (t, echoed) = link.recv().unwrap();
        assert_eq!(t, FrameType::Data);
        assert_eq!(echoed, pkt);
        h.join().unwrap();
    }

    #[test]
    fn wrong_password_aborts_the_handshake() {
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let addr = listener.local_addr().unwrap();
        let server_id = Identity::from_seed([31u8; 32]);
        let right = [1; 32];

        let h = thread::spawn(move || {
            let (sock, _) = listener.accept().unwrap();
            Link::accept(sock, &server_id, &right).is_ok()
        });

        let client_id = Identity::from_seed([32u8; 32]);
        let sock = TcpStream::connect(addr).unwrap();
        let wrong = [2; 32];
        let client_ok = Link::initiate(sock, &client_id, &wrong).is_ok();
        let server_ok = h.join().unwrap();
        assert!(
            !client_ok && !server_ok,
            "a mismatched password must not establish a link"
        );
    }

    #[test]
    fn oversized_length_prefix_is_refused() {
        use std::io::Cursor;
        struct Rw(Cursor<Vec<u8>>);
        impl Read for Rw {
            fn read(&mut self, b: &mut [u8]) -> io::Result<usize> {
                self.0.read(b)
            }
        }
        impl Write for Rw {
            fn write(&mut self, b: &[u8]) -> io::Result<usize> {
                Ok(b.len())
            }
            fn flush(&mut self) -> io::Result<()> {
                Ok(())
            }
        }
        // Announces 65535 bytes but supplies none: read_exact must fail rather than allocate
        // and block forever.
        let mut framed = Vec::new();
        framed.extend_from_slice(&u16::MAX.to_be_bytes());
        let mut rw = Rw(Cursor::new(framed));
        assert!(read_msg(&mut rw).is_err());
    }
}
