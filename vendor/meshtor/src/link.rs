//! Encrypted peer link over a full-duplex byte stream.
//!
//! Generic over the stream so the same code runs over TCP, over a SOCKS5 connection to a
//! .onion, or over a delay-injecting wrapper for measurement.

#[cfg(test)]
use crate::tfc::DATA;
use crate::tfc::{self, Assembly, Batch, Pace, Shared, Transmitter, CELL};
use std::io::{self, Read, Write};
use std::sync::{mpsc, Arc, Mutex};
use std::time::{Duration, Instant};
use zeroize::Zeroizing;

use crate::crypto::{Handshake, MAX_PLAINTEXT};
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

/// A clone must refer to the same connection. Blocking links need an
/// independent writer so cover continues even while the reader is idle.
pub trait LinkStream: Read + Write + Send + Sized + 'static {
    fn writer(&self) -> io::Result<Self>;
    fn read_limit(&self) -> io::Result<Option<Duration>>;
    fn shutdown_link(&self);
}

impl LinkStream for std::net::TcpStream {
    fn writer(&self) -> io::Result<Self> {
        let writer = self.try_clone()?;
        if writer.write_timeout()?.is_none() {
            writer.set_write_timeout(Some(Duration::from_secs(30)))?;
        }
        Ok(writer)
    }

    fn read_limit(&self) -> io::Result<Option<Duration>> {
        self.read_timeout()
    }

    fn shutdown_link(&self) {
        let _ = self.shutdown(std::net::Shutdown::Both);
    }
}

pub struct Link<S: LinkStream> {
    reader: LinkReader<S>,
    writer: LinkWriter,
    peer_static: [u8; 32],
}

impl<S: LinkStream> Link<S> {
    /// Dialing side: `-> e`, `<- e ee s es`, `-> s se psk`.
    pub fn initiate(mut stream: S, id: &Identity, psk: &[u8; 32]) -> io::Result<Self> {
        let mut hs = Handshake::new(&id.secret_bytes(), psk, true).map_err(hs_err)?;
        write_msg(&mut stream, &hs.write_message().map_err(hs_err)?)?;
        hs.read_message(&read_msg(&mut stream)?).map_err(hs_err)?;
        write_msg(&mut stream, &hs.write_message().map_err(hs_err)?)?;
        Self::finish(stream, hs, psk)
    }

    /// Accepting side.
    pub fn accept(mut stream: S, id: &Identity, psk: &[u8; 32]) -> io::Result<Self> {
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
        let permit = tfc::reserve()?;
        let output = stream.writer()?;
        let limit = stream.read_limit()?;
        if initiator {
            session
                .verify_confirmation(&read_msg(&mut stream)?)
                .map_err(hs_err)?;
        } else {
            write_msg(&mut stream, &session.confirm().map_err(hs_err)?)?;
        }
        let session = Arc::new(Mutex::new(session));
        let (tx, rx) = mpsc::sync_channel(1);
        let keys = Arc::clone(&session);
        let pace = Pace::connected();
        let send_pace = pace.clone();
        std::thread::Builder::new()
            .name("mesh-writer".into())
            .spawn(move || {
                let _permit = permit;
                let mut output = output;
                let _ = write_records(&mut output, keys, rx, send_pace);
                output.shutdown_link();
            })?;
        Ok(Link {
            reader: LinkReader {
                stream,
                session,
                peer_addr,
                limit,
                records: Assembly::new(pace),
            },
            writer: LinkWriter { tx, peer_addr },
            peer_static,
        })
    }

    pub fn peer_addr(&self) -> [u8; 16] {
        self.reader.peer_addr
    }

    pub fn peer_static(&self) -> &[u8; 32] {
        &self.peer_static
    }

    pub fn send(&mut self, t: FrameType, payload: &[u8]) -> io::Result<()> {
        self.writer.send(t, payload)
    }

    pub fn recv(&mut self) -> io::Result<(FrameType, Vec<u8>)> {
        self.reader.recv()
    }

    #[cfg(test)]
    pub(crate) fn approve_fast_in_lab(&self) {
        self.reader.records.approve_fast_in_lab();
    }

    pub fn split(self) -> io::Result<(LinkReader<S>, LinkWriter)> {
        Ok((self.reader, self.writer))
    }
}

pub struct LinkReader<R: Read> {
    stream: R,
    session: Shared,
    peer_addr: [u8; 16],
    limit: Option<Duration>,
    records: Assembly,
}

struct Pending {
    batch: Batch,
    done: mpsc::Sender<()>,
}

pub struct LinkWriter {
    tx: mpsc::SyncSender<Pending>,
    peer_addr: [u8; 16],
}

impl<R: Read> LinkReader<R> {
    pub fn peer_addr(&self) -> [u8; 16] {
        self.peer_addr
    }

    pub fn recv(&mut self) -> io::Result<(FrameType, Vec<u8>)> {
        let start = Instant::now();
        let mut wire = [0; CELL];
        loop {
            if let Some(frame) = self.records.take() {
                let (kind, data) = decode_frame(&frame)
                    .ok_or_else(|| io::Error::new(io::ErrorKind::InvalidData, "mesh frame"))?;
                return Ok((kind, data.to_vec()));
            }
            // Cover is traffic on the socket, but it cannot keep a SOCKS
            // probe waiting for an application response indefinitely.
            if self.limit.is_some_and(|limit| start.elapsed() >= limit) {
                return Err(io::Error::new(
                    io::ErrorKind::TimedOut,
                    "mesh frame timeout",
                ));
            }
            let delay = self.records.delay();
            if !delay.is_zero() {
                std::thread::sleep(delay);
            }
            self.stream.read_exact(&mut wire)?;
            let plain = Zeroizing::new(
                self.session
                    .lock()
                    .unwrap()
                    .open_cell(&wire)
                    .map_err(hs_err)?,
            );
            self.records.push(&plain)?;
        }
    }
}

impl LinkWriter {
    pub fn peer_addr(&self) -> [u8; 16] {
        self.peer_addr
    }

    pub fn send(&mut self, t: FrameType, payload: &[u8]) -> io::Result<()> {
        if payload.len() >= MAX_PLAINTEXT {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "frame too large",
            ));
        }
        let (done, ack) = mpsc::channel();
        let closed = || io::Error::new(io::ErrorKind::BrokenPipe, "mesh writer stopped");
        self.tx
            .send(Pending {
                batch: Batch::new(vec![encode_frame(t, payload)])?,
                done,
            })
            .map_err(|_| closed())?;
        ack.recv().map_err(|_| closed())
    }
}

fn write_records<W: Write>(
    stream: &mut W,
    keys: Shared,
    rx: mpsc::Receiver<Pending>,
    pace: Pace,
) -> io::Result<()> {
    let mut pending = None;
    let mut output = Transmitter::default();
    loop {
        let wait = output.wait(&pace, pending.is_some());
        if pending.is_none() {
            match rx.recv_timeout(wait) {
                Ok(frame) => pending = Some(frame),
                Err(mpsc::RecvTimeoutError::Timeout) => (),
                Err(mpsc::RecvTimeoutError::Disconnected) => return Ok(()),
            }
        }
        let remaining = output.remaining();
        if !remaining.is_zero() {
            std::thread::sleep(remaining);
        }
        output.prepare(&pace, &keys, pending.as_mut().map(|p| &mut p.batch))?;
        if output.wire.is_empty() {
            continue;
        }
        stream.write_all(&output.wire)?;
        stream.flush()?;
        output.written();
        if pending.as_ref().is_some_and(|p| p.batch.done()) {
            let _ = pending.take().unwrap().done.send(());
        }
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

impl<S: LinkStream> LinkStream for DelayedStream<S> {
    fn writer(&self) -> io::Result<Self> {
        Ok(Self::new(self.inner.writer()?, self.one_way))
    }
    fn read_limit(&self) -> io::Result<Option<Duration>> {
        self.inner.read_limit()
    }
    fn shutdown_link(&self) {
        self.inner.shutdown_link();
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
    fn blocking_links_signal_standard_and_handle_fragmented_frames() {
        let server = TcpListener::bind("127.0.0.1:0").unwrap();
        let addr = server.local_addr().unwrap();
        let key = crate::crypto::NetworkKey::random();
        let a = Identity::generate().in_network(&key);
        let b = Identity::generate().in_network(&key);
        let peer = thread::spawn(move || {
            let (stream, _) = server.accept().unwrap();
            stream
                .set_read_timeout(Some(Duration::from_secs(5)))
                .unwrap();
            let mut link = Link::accept(stream, &b, b.network()).unwrap();
            let (t, bytes) = link.recv().unwrap();
            assert_eq!((t, bytes.len()), (FrameType::Data, DATA * 3));
            link.send(FrameType::Routed, &bytes).unwrap();
        });
        let socket = TcpStream::connect(addr).unwrap();
        socket
            .set_read_timeout(Some(Duration::from_secs(5)))
            .unwrap();
        let copy = socket.try_clone().unwrap();
        let mut link = Link::initiate(socket, &a, a.network()).unwrap();
        let mut cover = [0; CELL];
        // Peek without consuming the authenticated record.
        assert!(copy.peek(&mut cover).unwrap() > 0);
        assert!(link.send(FrameType::Data, &vec![0; MAX_PLAINTEXT]).is_err());
        let bytes = vec![27; DATA * 3];
        link.send(FrameType::Data, &bytes).unwrap();
        assert_eq!(link.recv().unwrap(), (FrameType::Routed, bytes));
        peer.join().unwrap();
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
