//! Mesh links over Tor, with Tor embedded as a library.

use std::time::{Duration, Instant};

use anyhow::{Context, Result};
use arti_client::{TorClient, TorClientConfig};
use futures::io::{AsyncReadExt, AsyncWriteExt};
use futures::StreamExt;
use safelog::DisplayRedacted;

use crate::crypto::{Handshake, Session};
use crate::identity::Identity;
use crate::packet::{build_ipv6, decode_frame, encode_frame, FrameType};
use crate::tfc;

pub const MESH_PORT: u16 = 9001;
const MAX_FRAME: usize = 65535;

/// Async twin of `link::Link` for arti's `DataStream`. Shares the sync path's crypto.
pub struct AsyncLink<S> {
    reader: AsyncLinkReader<futures::io::ReadHalf<S>>,
    writer: AsyncLinkWriter<futures::io::WriteHalf<S>>,
}

impl<S: AsyncReadExt + AsyncWriteExt + Unpin> AsyncLink<S> {
    async fn write_msg(stream: &mut S, msg: &[u8]) -> Result<()> {
        anyhow::ensure!(msg.len() <= MAX_FRAME, "message too large");
        // Handshake messages sit on the connection-setup critical path, which is already
        // the slowest thing here; do not spend an extra write on a 2-byte header.
        let mut framed = Vec::with_capacity(2 + msg.len());
        framed.extend_from_slice(&(msg.len() as u16).to_be_bytes());
        framed.extend_from_slice(msg);
        stream.write_all(&framed).await?;
        stream.flush().await?;
        Ok(())
    }

    async fn read_msg(stream: &mut S) -> Result<Vec<u8>> {
        let mut len = [0u8; 2];
        stream.read_exact(&mut len).await?;
        let n = u16::from_be_bytes(len) as usize;
        anyhow::ensure!(n > 0, "empty message");
        let mut buf = vec![0u8; n];
        stream.read_exact(&mut buf).await?;
        Ok(buf)
    }

    pub async fn handshake(
        stream: S,
        id: &Identity,
        initiator: bool,
        psk: &[u8; 32],
    ) -> Result<Self> {
        // Preserve the v3 API for borrowed streams. A strict process may
        // never silently use this legacy path.
        anyhow::ensure!(!tfc::required(), "TFC requires a paced link");
        let (stream, session, peer_addr) =
            Self::exchange(stream, id, initiator, psk, false).await?;
        Ok(Self::start(stream, session, peer_addr, |w, _| {
            Output::Direct(w)
        }))
    }

    /// Service and CLI entry point. A paced writer must own its stream.
    pub async fn configured(
        stream: S,
        id: &Identity,
        initiator: bool,
        psk: &[u8; 32],
    ) -> Result<Self>
    where
        S: Send + 'static,
    {
        if tfc::required() {
            Self::masked(stream, id, initiator, psk).await
        } else {
            Self::handshake(stream, id, initiator, psk).await
        }
    }

    pub async fn masked(stream: S, id: &Identity, initiator: bool, psk: &[u8; 32]) -> Result<Self>
    where
        S: Send + 'static,
    {
        let (stream, session, peer_addr) = Self::exchange(stream, id, initiator, psk, true).await?;
        let permit = tfc::reserve()?;
        Ok(Self::start(stream, session, peer_addr, |w, session| {
            Output::Masked(tfc::Sender::start(w, session, permit))
        }))
    }

    async fn exchange(
        mut stream: S,
        id: &Identity,
        initiator: bool,
        psk: &[u8; 32],
        masked: bool,
    ) -> Result<(S, Session, [u8; 16])> {
        tokio::time::timeout(Duration::from_secs(60), async move {
            let mut hs = if masked {
                Handshake::with_prologue(&id.secret_bytes(), psk, initiator, tfc::PROLOGUE)?
            } else {
                Handshake::new(&id.secret_bytes(), psk, initiator)?
            };

            if initiator {
                Self::write_msg(&mut stream, &hs.write_message()?).await?;
                hs.read_message(&Self::read_msg(&mut stream).await?)?;
                Self::write_msg(&mut stream, &hs.write_message()?).await?;
            } else {
                hs.read_message(&Self::read_msg(&mut stream).await?)?;
                Self::write_msg(&mut stream, &hs.write_message()?).await?;
                hs.read_message(&Self::read_msg(&mut stream).await?)?;
            }

            let peer_static = hs.remote_static().context("peer sent no static key")?;
            let peer_addr = crate::identity::derive_addr(&peer_static, psk);
            let mut session = hs.into_session()?;
            if initiator {
                session.verify_confirmation(&Self::read_msg(&mut stream).await?)?;
            } else {
                Self::write_msg(&mut stream, &session.confirm()?).await?;
            }
            Ok((stream, session, peer_addr))
        })
        .await
        .context("mesh handshake timed out")?
    }

    fn start(
        stream: S,
        session: Session,
        peer_addr: [u8; 16],
        output: impl FnOnce(futures::io::WriteHalf<S>, Shared) -> Output<futures::io::WriteHalf<S>>,
    ) -> Self {
        let session = std::sync::Arc::new(std::sync::Mutex::new(session));
        let (r, w) = stream.split();
        let stream = output(w, session.clone());
        Self {
            reader: AsyncLinkReader {
                stream: r,
                session: session.clone(),
                peer_addr,
                masked: matches!(stream, Output::Masked(_)).then(tfc::Receiver::new),
            },
            writer: AsyncLinkWriter {
                stream,
                session,
                peer_addr,
                scratch: Vec::new(),
            },
        }
    }

    pub fn peer_addr(&self) -> [u8; 16] {
        self.reader.peer_addr
    }

    pub async fn send(&mut self, t: FrameType, payload: &[u8]) -> Result<()> {
        self.writer.send(t, payload).await
    }

    pub async fn recv(&mut self) -> Result<(FrameType, Vec<u8>)> {
        self.reader.recv().await
    }

    pub fn split(
        self,
    ) -> (
        AsyncLinkReader<futures::io::ReadHalf<S>>,
        AsyncLinkWriter<futures::io::WriteHalf<S>>,
    ) {
        (self.reader, self.writer)
    }
}

type Shared = std::sync::Arc<std::sync::Mutex<Session>>;
enum Output<W> {
    Direct(W),
    Masked(tfc::Sender),
}

pub struct AsyncLinkReader<R> {
    stream: R,
    masked: Option<tfc::Receiver>,
    session: Shared,
    peer_addr: [u8; 16],
}

pub struct AsyncLinkWriter<W> {
    stream: Output<W>,
    session: Shared,
    peer_addr: [u8; 16],
    scratch: Vec<u8>,
}

impl<R: AsyncReadExt + Unpin> AsyncLinkReader<R> {
    pub fn peer_addr(&self) -> [u8; 16] {
        self.peer_addr
    }

    pub async fn recv(&mut self) -> Result<(FrameType, Vec<u8>)> {
        if let Some(rx) = &mut self.masked {
            let plain = rx.receive(&mut self.stream, &self.session).await?;
            let (t, p) = decode_frame(&plain).context("decode TFC frame")?;
            return Ok((t, p.to_vec()));
        }
        let mut len = [0u8; 2];
        self.stream.read_exact(&mut len).await?;
        let n = u16::from_be_bytes(len) as usize;
        anyhow::ensure!(n > 0 && n <= MAX_FRAME, "bad frame length {n}");
        let mut buf = vec![0u8; n];
        self.stream.read_exact(&mut buf).await?;
        let plain = {
            let mut sess = self.session.lock().unwrap();
            sess.open(&buf).map_err(|e| anyhow::anyhow!("{e}"))?
        };
        let (t, p) = decode_frame(&plain).context("decode frame")?;
        Ok((t, p.to_vec()))
    }
}

impl<W: AsyncWriteExt + Unpin> AsyncLinkWriter<W> {
    pub fn peer_addr(&self) -> [u8; 16] {
        self.peer_addr
    }

    /// Seal and write one frame, leaving it in the stream's buffer.
    ///
    /// A Tor relay cell carries 498 bytes, so flushing per frame ships a partly filled
    /// cell every time. Callers with a queue write the whole queue and flush once.
    pub async fn send_buffered(&mut self, t: FrameType, payload: &[u8]) -> Result<()> {
        let stream = match &mut self.stream {
            Output::Masked(tx) => {
                anyhow::ensure!(
                    payload.len() < crate::crypto::MAX_PLAINTEXT,
                    "frame too large"
                );
                return tx.send(encode_frame(t, payload)).await;
            }
            Output::Direct(stream) => stream,
        };
        let sealed = {
            let mut sess = self.session.lock().unwrap();
            sess.seal(&encode_frame(t, payload))
                .map_err(|e| anyhow::anyhow!("{e}"))?
        };
        anyhow::ensure!(sealed.len() <= MAX_FRAME, "message too large");
        // One write, not two: a 2-byte header written on its own is a second syscall on
        // TCP and can land in its own cell over Tor.
        self.scratch.clear();
        self.scratch.reserve(2 + sealed.len());
        self.scratch
            .extend_from_slice(&(sealed.len() as u16).to_be_bytes());
        self.scratch.extend_from_slice(&sealed);
        stream.write_all(&self.scratch).await?;
        Ok(())
    }

    pub async fn flush(&mut self) -> Result<()> {
        if let Output::Direct(stream) = &mut self.stream {
            stream.flush().await?;
        }
        Ok(())
    }

    pub async fn send(&mut self, t: FrameType, payload: &[u8]) -> Result<()> {
        self.send_buffered(t, payload).await?;
        self.flush().await
    }
}

fn pctl(v: &[f64], p: f64) -> f64 {
    if v.is_empty() {
        return f64::NAN;
    }
    v[((v.len() - 1) as f64 * p).round() as usize]
}

/// Bootstrap Tor under a hard deadline, returning the client.
pub async fn bootstrap(
    deadline: Duration,
) -> Result<std::sync::Arc<TorClient<tor_rtcompat::PreferredRuntime>>> {
    let _ = rustls::crypto::ring::default_provider().install_default();
    let t0 = Instant::now();
    let boot = tokio::spawn(TorClient::create_bootstrapped(TorClientConfig::default()));
    let client = tokio::time::timeout(deadline, boot)
        .await
        .map_err(|_| anyhow::anyhow!("Tor did not become ready within {}s", deadline.as_secs()))?
        .context("bootstrap task failed")?
        .context("Tor bootstrap failed")?;
    println!("  Tor ready in {:.1}s", t0.elapsed().as_secs_f64());
    Ok(client)
}

/// Bootstrap Tor under a hard deadline. Returns milliseconds on success.
pub fn probe_bootstrap(deadline: Duration) -> Result<u64, String> {
    crate::capability::with_deadline("tor-bootstrap", deadline, move || -> Result<u64, String> {
        let _ = rustls::crypto::ring::default_provider().install_default();
        let rt = tokio::runtime::Runtime::new().map_err(|e| e.to_string())?;
        rt.block_on(async {
            let t0 = Instant::now();
            TorClient::create_bootstrapped(TorClientConfig::default())
                .await
                .map_err(|e| format!("{e}"))?;
            Ok(t0.elapsed().as_millis() as u64)
        })
    })?
}

pub async fn selftest(rounds: usize, payload: usize) -> Result<()> {
    println!("meshtor over the live Tor network");
    println!("=================================");
    println!("Tor is embedded (arti-client); no daemon, no SOCKS port, no external process.\n");

    tracing_subscriber::fmt()
        .with_env_filter(
            tracing_subscriber::EnvFilter::try_from_default_env().unwrap_or_else(|_| "info".into()),
        )
        .with_target(false)
        .init();

    // rustls 0.23 will not choose a backend on its own; without this arti panics on the
    // first TLS handshake.
    let _ = rustls::crypto::ring::default_provider().install_default();

    let t_boot = Instant::now();
    println!("[1] bootstrapping Tor ...");
    let config = TorClientConfig::default();
    let client = TorClient::create_bootstrapped(config)
        .await
        .context("bootstrap failed")?;
    println!("    bootstrapped in {:.1}s", t_boot.elapsed().as_secs_f64());

    println!("\n[2] launching onion service ...");
    let t_svc = Instant::now();
    let svc_cfg = tor_hsservice::config::OnionServiceConfigBuilder::default()
        .nickname("meshtor-selftest".parse().context("bad nickname")?)
        .build()
        .context("build onion service config")?;
    let (service, rend_requests) = client
        .launch_onion_service(svc_cfg)
        .context("launch onion service")?
        .context("onion service disabled in config")?;

    let onion = loop {
        if let Some(a) = service.onion_address() {
            break a;
        }
        tokio::time::sleep(Duration::from_millis(250)).await;
    };
    println!("    address: {}", onion.display_unredacted());

    // Serve: accept rendezvous requests, then the streams inside them, and echo mesh frames.
    let network = crate::crypto::NetworkKey::random();
    let server_id = Identity::generate().in_network(&network);
    println!("    service mesh addr: {}", server_id.addr_string());
    tokio::spawn(async move {
        let mut streams = Box::pin(tor_hsservice::handle_rend_requests(rend_requests));
        while let Some(req) = streams.next().await {
            let id = server_id.clone();
            tokio::spawn(async move {
                let ds = match req
                    .accept(tor_cell::relaycell::msg::Connected::new_empty())
                    .await
                {
                    Ok(s) => s,
                    Err(e) => {
                        eprintln!("    accept failed: {e}");
                        return;
                    }
                };
                let mut link = match AsyncLink::handshake(ds, &id, false, id.network()).await {
                    Ok(l) => l,
                    Err(e) => {
                        eprintln!("    server handshake failed: {e}");
                        return;
                    }
                };
                while let Ok((t, payload)) = link.recv().await {
                    if t == FrameType::Keepalive {
                        break;
                    }
                    if link.send(FrameType::Data, &payload).await.is_err() {
                        break;
                    }
                }
            });
        }
    });

    println!("    waiting for descriptor publication ...");
    tokio::time::sleep(Duration::from_secs(20)).await;
    println!("    service up after {:.1}s", t_svc.elapsed().as_secs_f64());

    println!("\n[3] connecting to our own onion over a real rendezvous circuit ...");
    let t_conn = Instant::now();
    let onion_host = onion.display_unredacted().to_string();
    let stream = client
        .connect((onion_host.as_str(), MESH_PORT))
        .await
        .context("onion connect failed")?;
    let connect_ms = t_conn.elapsed().as_secs_f64() * 1000.0;
    println!("    SOCKS-equivalent connect: {connect_ms:.0} ms");

    let client_id = Identity::generate().in_network(&network);
    let t_hs = Instant::now();
    let mut link = AsyncLink::handshake(stream, &client_id, true, client_id.network())
        .await
        .context("mesh handshake over Tor failed")?;
    let hs_ms = t_hs.elapsed().as_secs_f64() * 1000.0;
    println!("    mesh X25519 handshake over the circuit: {hs_ms:.0} ms");
    println!(
        "    peer mesh addr as seen over Tor: {}",
        crate::identity::format_addr(&link.peer_addr())
    );

    println!("\n[4] measuring {rounds} round trips, {payload} B payload ...");
    let body = vec![0x5au8; payload];
    let pkt = build_ipv6(client_id.addr(), link.peer_addr(), &body);

    let mut rtt = Vec::with_capacity(rounds);
    for i in 0..rounds {
        let t = Instant::now();
        link.send(FrameType::Data, &pkt).await?;
        let (_, echoed) = link.recv().await?;
        let ms = t.elapsed().as_secs_f64() * 1000.0;
        rtt.push(ms);
        anyhow::ensure!(echoed.len() == pkt.len(), "echo length mismatch");
        println!("    rtt[{i}] = {ms:.0} ms");
    }
    let _ = link.send(FrameType::Keepalive, b"").await;

    let mut sorted = rtt.clone();
    sorted.sort_by(|a, b| a.partial_cmp(b).unwrap());
    let mean = rtt.iter().sum::<f64>() / rtt.len() as f64;

    println!("\n===== MEASURED OVER THE LIVE TOR NETWORK =====");
    println!("  onion connect       : {connect_ms:>8.0} ms");
    println!("  mesh handshake      : {hs_ms:>8.0} ms  (1 extra round trip)");
    println!("  data RTT p50        : {:>8.0} ms", pctl(&sorted, 0.50));
    println!("  data RTT p90        : {:>8.0} ms", pctl(&sorted, 0.90));
    println!(
        "  data RTT min / max  : {:>8.0} / {:.0} ms",
        sorted[0],
        sorted[sorted.len() - 1]
    );
    println!("  data RTT mean       : {mean:>8.0} ms");
    println!(
        "  jitter (max-min)    : {:>8.0} ms",
        sorted[sorted.len() - 1] - sorted[0]
    );
    println!(
        "  goodput @ 1 in flight: {:>7.1} kbit/s",
        (pkt.len() * 8) as f64 / (pctl(&sorted, 0.50) / 1000.0) / 1000.0
    );
    println!("\n  Path: client -> G -> L2 -> RP <- L2' <- G' <- service   (6 relays, no exit)");
    println!("  Every byte above crossed that path twice per round trip.");

    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::pin::Pin;
    use std::task::{Context as TaskContext, Poll};
    use tokio_util::compat::TokioAsyncReadCompatExt;

    #[tokio::test]
    async fn both_ends_reject_mismatched_keys_before_returning_async_links() {
        let a = Identity::generate().in_network(&crate::crypto::NetworkKey::random());
        let b = Identity::generate().in_network(&crate::crypto::NetworkKey::random());
        let (client, server) = tokio::io::duplex(2048);
        let (initiator, responder) = tokio::join!(
            AsyncLink::handshake(client.compat(), &a, true, a.network()),
            AsyncLink::handshake(server.compat(), &b, false, b.network()),
        );
        assert!(initiator.is_err() && responder.is_err());
    }

    #[tokio::test]
    async fn socks_client_and_async_host_agree_on_confirmation_and_first_data_nonces() {
        use crate::link::Link;
        use std::net::TcpStream;

        let key = crate::crypto::NetworkKey::random();
        let server = Identity::generate().in_network(&key);
        let client = Identity::generate().in_network(&key);
        let expected_client = client.addr();
        let expected_server = server.addr();
        let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
        let address = listener.local_addr().unwrap();
        let dial = tokio::task::spawn_blocking(move || {
            let stream = TcpStream::connect(address).unwrap();
            stream
                .set_read_timeout(Some(Duration::from_secs(5)))
                .unwrap();
            let mut link = Link::initiate(stream, &client, client.network()).unwrap();
            assert_eq!(link.peer_addr(), expected_server);
            link.send(FrameType::Data, b"request").unwrap();
            assert_eq!(link.recv().unwrap().1, b"reply");
        });
        let (stream, _) = listener.accept().await.unwrap();
        let mut link = AsyncLink::handshake(stream.compat(), &server, false, server.network())
            .await
            .unwrap();
        assert_eq!(link.peer_addr(), expected_client);
        assert_eq!(link.recv().await.unwrap().1, b"request");
        link.send(FrameType::Data, b"reply").await.unwrap();
        dial.await.unwrap();
    }

    #[tokio::test]
    async fn tfc_and_v3_never_negotiate_down() {
        for dial_masked in [true, false] {
            let key = crate::crypto::NetworkKey::random();
            let a = Identity::generate().in_network(&key);
            let b = Identity::generate().in_network(&key);
            let (x, y) = tokio::io::duplex(4096);
            let (masked, plain) = tokio::join!(
                AsyncLink::masked(x.compat(), &a, dial_masked, a.network()),
                AsyncLink::handshake(y.compat(), &b, !dial_masked, b.network())
            );
            assert!(masked.is_err() && plain.is_err());
        }
    }

    #[tokio::test]
    async fn tfc_carries_every_frame_without_exposing_cover() {
        let key = crate::crypto::NetworkKey::random();
        let a = Identity::generate().in_network(&key);
        let b = Identity::generate().in_network(&key);
        let (x, y) = tokio::io::duplex(4096);
        let (left, right) = tokio::join!(
            AsyncLink::masked(x.compat(), &a, true, a.network()),
            AsyncLink::masked(y.compat(), &b, false, b.network())
        );
        let (mut left, mut right) = (left.unwrap(), right.unwrap());
        assert_eq!(left.peer_addr(), b.addr());
        assert_eq!(right.peer_addr(), a.addr());
        tokio::time::sleep(tfc::PERIOD * 2).await;
        left.send(FrameType::Keepalive, &[]).await.unwrap();
        assert_eq!(right.recv().await.unwrap(), (FrameType::Keepalive, vec![]));
        let (mut lr, mut lw) = left.split();
        let (mut rr, mut rw) = right.split();
        for (kind, len) in [
            (FrameType::Data, 8192),
            (FrameType::PeerDirectory, 79),
            (FrameType::Routed, 2048),
            (FrameType::RouteAnnounce, 33),
        ] {
            let payload = vec![42; len];
            let (s1, s2, r1, r2) = tokio::join!(
                lw.send_buffered(kind, &payload),
                rw.send(FrameType::Data, b"reply"),
                lr.recv(),
                rr.recv()
            );
            s1.unwrap();
            s2.unwrap();
            assert_eq!(r1.unwrap(), (FrameType::Data, b"reply".to_vec()));
            assert_eq!(r2.unwrap(), (kind, payload));
        }
        assert!(lw
            .send(FrameType::Data, &vec![0; crate::crypto::MAX_PLAINTEXT])
            .await
            .is_err());
    }

    #[tokio::test]
    async fn tfc_wire_is_paced_even_when_idle_and_stops_on_drop() {
        let (a, mut b) = session_pair();
        let (x, mut y) = tokio::io::duplex(4 * tfc::CELL);
        let tx = tfc::Sender::start(
            x.compat(),
            std::sync::Arc::new(std::sync::Mutex::new(a)),
            tfc::reserve().unwrap(),
        );
        let mut wire = [0; tfc::CELL];
        let start = Instant::now();
        tokio::io::AsyncReadExt::read_exact(&mut y, &mut wire)
            .await
            .unwrap();
        assert!(start.elapsed() >= tfc::PERIOD);
        assert!(b.open_cell(&wire).unwrap().iter().all(|v| *v == 0));
        let idle = wire;
        tx.send(vec![1, 2, 3]).await.unwrap();
        tokio::io::AsyncReadExt::read_exact(&mut y, &mut wire)
            .await
            .unwrap();
        assert!(start.elapsed() >= tfc::PERIOD * 2);
        assert_ne!(idle, wire);
        let mut corrupt = wire;
        corrupt[5] ^= 1;
        assert!(b.open_cell(&corrupt).is_err());
        assert_eq!(&b.open_cell(&wire).unwrap()[..5], &[0, 3, 1, 2, 3]);
        assert!(b.open_cell(&wire).is_err());
        drop(tx);
        let mut tail = vec![];
        tokio::time::timeout(
            Duration::from_secs(1),
            tokio::io::AsyncReadExt::read_to_end(&mut y, &mut tail),
        )
        .await
        .unwrap()
        .unwrap();
        assert_eq!(tail.len() % tfc::CELL, 0);
    }

    /// A sink that records how many times it was written to and flushed.
    ///
    /// Counting syscalls is the point: a wall-clock benchmark over a Tor circuit cannot
    /// resolve a change this size, but the number of writes per frame is exact.
    #[derive(Default)]
    struct CountingSink {
        buf: Vec<u8>,
        writes: usize,
        flushes: usize,
    }

    impl futures::io::AsyncWrite for CountingSink {
        fn poll_write(
            mut self: Pin<&mut Self>,
            _cx: &mut TaskContext<'_>,
            buf: &[u8],
        ) -> Poll<std::io::Result<usize>> {
            self.writes += 1;
            self.buf.extend_from_slice(buf);
            Poll::Ready(Ok(buf.len()))
        }
        fn poll_flush(
            mut self: Pin<&mut Self>,
            _cx: &mut TaskContext<'_>,
        ) -> Poll<std::io::Result<()>> {
            self.flushes += 1;
            Poll::Ready(Ok(()))
        }
        fn poll_close(
            self: Pin<&mut Self>,
            _cx: &mut TaskContext<'_>,
        ) -> Poll<std::io::Result<()>> {
            Poll::Ready(Ok(()))
        }
    }

    impl futures::io::AsyncRead for CountingSink {
        fn poll_read(
            self: Pin<&mut Self>,
            _cx: &mut TaskContext<'_>,
            _buf: &mut [u8],
        ) -> Poll<std::io::Result<usize>> {
            Poll::Ready(Ok(0))
        }
    }

    fn session_pair() -> (Session, Session) {
        let psk = [3; 32];
        let mut a = Handshake::new(&[7u8; 32], &psk, true).unwrap();
        let mut b = Handshake::new(&[9u8; 32], &psk, false).unwrap();
        let m1 = a.write_message().unwrap();
        b.read_message(&m1).unwrap();
        let m2 = b.write_message().unwrap();
        a.read_message(&m2).unwrap();
        let m3 = a.write_message().unwrap();
        b.read_message(&m3).unwrap();
        (a.into_session().unwrap(), b.into_session().unwrap())
    }

    fn raw(w: &mut AsyncLinkWriter<CountingSink>) -> &mut CountingSink {
        let Output::Direct(ref mut stream) = w.stream else {
            panic!("expected v3 writer")
        };
        stream
    }

    fn writer_over(sink: CountingSink, sess: Session) -> AsyncLinkWriter<CountingSink> {
        AsyncLinkWriter {
            stream: Output::Direct(sink),
            session: std::sync::Arc::new(std::sync::Mutex::new(sess)),
            peer_addr: [0u8; 16],
            scratch: Vec::new(),
        }
    }

    #[tokio::test]
    async fn a_frame_costs_exactly_one_write() {
        let (a, _b) = session_pair();
        let mut w = writer_over(CountingSink::default(), a);
        w.send_buffered(FrameType::Data, &[0u8; 1280])
            .await
            .unwrap();
        assert_eq!(
            raw(&mut w).writes,
            1,
            "length prefix and payload must go out in one write, not two"
        );
        assert_eq!(raw(&mut w).flushes, 0, "send_buffered must not flush");
    }

    #[tokio::test]
    async fn a_queue_of_frames_costs_exactly_one_flush() {
        // This is the property the writer loop relies on: N frames already queued cost N
        // writes and a single flush, so Tor cells go out packed instead of part-filled.
        let (a, _b) = session_pair();
        let mut w = writer_over(CountingSink::default(), a);
        for _ in 0..64 {
            w.send_buffered(FrameType::Data, &[1u8; 1280])
                .await
                .unwrap();
        }
        w.flush().await.unwrap();
        assert_eq!(raw(&mut w).writes, 64);
        assert_eq!(
            raw(&mut w).flushes,
            1,
            "64 queued frames must cost one flush, not 64"
        );
    }

    #[tokio::test]
    async fn send_still_flushes_for_callers_without_a_queue() {
        let (a, _b) = session_pair();
        let mut w = writer_over(CountingSink::default(), a);
        w.send(FrameType::Data, b"solo").await.unwrap();
        assert_eq!(raw(&mut w).writes, 1);
        assert_eq!(
            raw(&mut w).flushes,
            1,
            "a lone send must still reach the wire"
        );
    }

    #[tokio::test]
    async fn batched_frames_still_decode_in_order() {
        // Coalescing must not corrupt framing: read the batch back through the real reader.
        let (a, b) = session_pair();
        let mut w = writer_over(CountingSink::default(), a);
        for i in 0..16u8 {
            w.send_buffered(FrameType::Data, &[i; 32]).await.unwrap();
        }
        w.flush().await.unwrap();

        let wire = std::mem::take(&mut raw(&mut w).buf);
        let mut r = AsyncLinkReader {
            stream: futures::io::Cursor::new(wire),
            masked: None,
            session: std::sync::Arc::new(std::sync::Mutex::new(b)),
            peer_addr: [0u8; 16],
        };
        for i in 0..16u8 {
            let (t, p) = r.recv().await.unwrap();
            assert_eq!(t, FrameType::Data);
            assert_eq!(p, vec![i; 32], "frame {i} came back wrong");
        }
    }

    #[tokio::test]
    async fn handshake_message_is_one_write() {
        let mut sink = CountingSink::default();
        AsyncLink::<CountingSink>::write_msg(&mut sink, &[3u8; 96])
            .await
            .unwrap();
        assert_eq!(
            sink.writes, 1,
            "handshake messages are on the connection-setup path; do not split them"
        );
    }
}
