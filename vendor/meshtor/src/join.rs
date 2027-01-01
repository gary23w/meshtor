//! Joining a mesh through an external Tor SOCKS proxy.
//!
//! Requires no embedded Tor, so it builds and runs on every platform including targets where
//! arti cannot bootstrap. The proxy may be a system `tor`, or another meshtor running
//! `meshtor socks`.

use std::io;
use std::net::TcpStream;
use std::time::{Duration, Instant};

use crate::identity::Identity;
use crate::link::Link;
use crate::packet::{build_ipv6, FrameType, IPV6_HEADER_LEN, PING, PONG};
use crate::transport::dial_onion;
use crate::Addr;

pub const MESH_PORT: u16 = 9001;

pub struct SocksJoin {
    pub network_id: String,
    pub identity: Identity,
    pub peer: Addr,
    pub connect_ms: f64,
    pub handshake_ms: f64,
    link: Link<TcpStream>,
}

impl SocksJoin {
    pub fn send(&mut self, payload: &[u8]) -> io::Result<()> {
        self.link.send(FrameType::Data, payload)
    }

    pub fn recv(&mut self) -> io::Result<Vec<u8>> {
        // A normal host sends route and peer announcements as soon as we join.
        // Bound the work even if the peer only ever sends control messages.
        for _ in 0..64 {
            let (kind, data) = self.link.recv()?;
            if kind == FrameType::Data {
                return Ok(data);
            }
        }
        Err(io::Error::new(
            io::ErrorKind::InvalidData,
            "too many control frames without data",
        ))
    }

    /// Round-trip `rounds` packets; returns sorted RTTs in milliseconds.
    pub fn measure_rtt(&mut self, payload: usize, rounds: usize) -> io::Result<Vec<f64>> {
        if payload > crate::crypto::MAX_PLAINTEXT - IPV6_HEADER_LEN - 1 {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "probe too large",
            ));
        }
        let mut body = vec![0x5au8; payload.max(1)];
        let mut rtt = Vec::with_capacity(rounds);
        for round in 0..rounds {
            // Match the direct host's PingReply packet, including both addresses and
            // the round number. A reflected request or stale reply is not a pong.
            for (byte, tag) in body[1..].iter_mut().zip(round.to_le_bytes()) {
                *byte = tag;
            }
            body[0] = PING;
            let pkt = build_ipv6(self.identity.addr(), self.peer, &body);
            body[0] = PONG;
            let expected = build_ipv6(self.peer, self.identity.addr(), &body);
            let t = Instant::now();
            self.link.send(FrameType::Data, &pkt)?;
            if self.recv()? != expected {
                return Err(io::Error::new(
                    io::ErrorKind::InvalidData,
                    "unexpected ping response",
                ));
            }
            rtt.push(t.elapsed().as_secs_f64() * 1000.0);
        }
        rtt.sort_by(|a, b| a.partial_cmp(b).unwrap());
        Ok(rtt)
    }
}

pub fn join_via_socks(
    proxy: &str,
    network_id: &str,
    password: &str,
    timeout: Duration,
) -> io::Result<SocksJoin> {
    let host = crate::crypto::onion_host(network_id)
        .map_err(|e| io::Error::new(io::ErrorKind::InvalidInput, e))?;
    let psk = crate::crypto::network_psk(&host, password)
        .map_err(|e| io::Error::new(io::ErrorKind::InvalidInput, e))?;

    let t0 = Instant::now();
    let sock = dial_onion(proxy, &host, MESH_PORT, timeout)
        .map_err(|e| io::Error::other(format!("socks: {e}")))?;
    let connect_ms = t0.elapsed().as_secs_f64() * 1000.0;

    // A rendezvous circuit is slow enough that the default socket timeout would fire during a
    // normal handshake.
    sock.set_read_timeout(Some(timeout))?;
    sock.set_write_timeout(Some(timeout))?;

    let identity = Identity::generate().in_network(&psk);
    let t1 = Instant::now();
    let link = Link::initiate(sock, &identity, identity.network())?;
    let handshake_ms = t1.elapsed().as_secs_f64() * 1000.0;

    Ok(SocksJoin {
        network_id: host,
        peer: link.peer_addr(),
        identity,
        connect_ms,
        handshake_ms,
        link,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rejects_non_onion_ids() {
        let r = join_via_socks(
            "127.0.0.1:9050",
            "example.com",
            "pw",
            Duration::from_millis(200),
        );
        let e = match r {
            Err(e) => e,
            Ok(_) => panic!("a clearnet name must be refused"),
        };
        assert_eq!(e.kind(), io::ErrorKind::InvalidInput);
    }

    #[test]
    fn surfaces_a_dead_proxy_rather_than_hanging() {
        let r = join_via_socks(
            "127.0.0.1:1",
            crate::crypto::TEST_ONION,
            "pw",
            Duration::from_millis(300),
        );
        let e = match r {
            Err(e) => e,
            Ok(_) => panic!("a dead proxy must not appear to succeed"),
        };
        assert!(format!("{e}").contains("socks"), "got: {e}");
    }

    /// End-to-end through a real SOCKS5 handshake and a real mesh handshake, with a stub proxy
    /// that connects the client straight to a local mesh listener.
    #[test]
    fn joins_through_a_socks_proxy() {
        use std::io::{Read, Write};
        use std::net::TcpListener;

        let mesh = TcpListener::bind("127.0.0.1:0").unwrap();
        let mesh_addr = mesh.local_addr().unwrap();
        let psk = crate::crypto::network_psk(crate::crypto::TEST_ONION, "shared-pw").unwrap();
        let server_id = Identity::from_seed([77u8; 32]).in_network(&psk);
        let server_addr = server_id.addr();
        let (keep_host, shutdown) = std::sync::mpsc::channel::<()>();

        std::thread::spawn(move || {
            let (sock, _) = mesh.accept().unwrap();
            let mut link = Link::accept(sock, &server_id, psk.as_bytes()).unwrap();
            link.send(FrameType::RouteAnnounce, &[]).unwrap();
            link.send(FrameType::Keepalive, &[]).unwrap();
            link.send(FrameType::PeerDirectory, &[]).unwrap();
            let (node, _inbox) =
                crate::node::MeshNode::new(server_id, crate::node::Delivery::PingReply);
            node.attach(link).unwrap();
            let _ = shutdown.recv();
        });

        let proxy = TcpListener::bind("127.0.0.1:0").unwrap();
        let proxy_addr = proxy.local_addr().unwrap();
        std::thread::spawn(move || {
            let (mut c, _) = proxy.accept().unwrap();
            let mut g = [0u8; 3];
            c.read_exact(&mut g).unwrap();
            c.write_all(&[0x05, 0x00]).unwrap();

            let mut head = [0u8; 4];
            c.read_exact(&mut head).unwrap();
            let mut l = [0u8; 1];
            c.read_exact(&mut l).unwrap();
            let mut host = vec![0u8; l[0] as usize];
            c.read_exact(&mut host).unwrap();
            let mut port = [0u8; 2];
            c.read_exact(&mut port).unwrap();
            assert!(String::from_utf8_lossy(&host).ends_with(".onion"));
            c.write_all(&[0x05, 0x00, 0x00, 0x01, 0, 0, 0, 0, 0, 0])
                .unwrap();

            let upstream = TcpStream::connect(mesh_addr).unwrap();
            let (mut cr, mut cw) = (c.try_clone().unwrap(), c);
            let (mut ur, mut uw) = (upstream.try_clone().unwrap(), upstream);
            std::thread::spawn(move || std::io::copy(&mut cr, &mut uw));
            let _ = std::io::copy(&mut ur, &mut cw);
            let _ = cw.shutdown(std::net::Shutdown::Write);
        });

        let mut joined = join_via_socks(
            &proxy_addr.to_string(),
            crate::crypto::TEST_ONION,
            "shared-pw",
            Duration::from_secs(10),
        )
        .expect("join through proxy");

        assert_eq!(
            joined.peer, server_addr,
            "must learn the server's mesh address"
        );
        let rtt = joined.measure_rtt(256, 3).unwrap();
        assert_eq!(rtt.len(), 3);
        assert_eq!(joined.measure_rtt(0, 1).unwrap().len(), 1);
        drop(keep_host);
        assert_eq!(
            joined.measure_rtt(usize::MAX, 1).unwrap_err().kind(),
            io::ErrorKind::InvalidInput
        );
    }

    #[test]
    fn reflected_request_is_not_a_valid_pong() {
        let listener = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
        let stream = TcpStream::connect(listener.local_addr().unwrap()).unwrap();
        stream
            .set_read_timeout(Some(Duration::from_secs(5)))
            .unwrap();
        let key = crate::crypto::NetworkKey::random();
        let identity = Identity::generate().in_network(&key);
        let server_id = Identity::generate().in_network(&key);
        let server = std::thread::spawn(move || {
            let (stream, _) = listener.accept().unwrap();
            let mut link = Link::accept(stream, &server_id, server_id.network()).unwrap();
            let (kind, msg) = link.recv().unwrap();
            link.send(kind, &msg).unwrap();
        });
        let link = Link::initiate(stream, &identity, identity.network()).unwrap();
        let mut joined = SocksJoin {
            network_id: crate::crypto::TEST_ONION.into(),
            peer: link.peer_addr(),
            identity,
            connect_ms: 0.0,
            handshake_ms: 0.0,
            link,
        };
        let error = joined.measure_rtt(1280, 1).unwrap_err();
        assert_eq!(error.kind(), io::ErrorKind::InvalidData);
        server.join().unwrap();
    }

    #[test]
    fn wrong_password_fails_the_join() {
        use std::io::{Read, Write};
        use std::net::TcpListener;

        let mesh = TcpListener::bind("127.0.0.1:0").unwrap();
        let mesh_addr = mesh.local_addr().unwrap();
        let server_id = Identity::from_seed([78u8; 32]);
        let right = crate::crypto::network_psk(crate::crypto::TEST_ONION, "correct").unwrap();

        std::thread::spawn(move || {
            let (sock, _) = mesh.accept().unwrap();
            if let Ok(mut link) = Link::accept(sock, &server_id, right.as_bytes()) {
                while let Ok((t, p)) = link.recv() {
                    if link.send(t, &p).is_err() {
                        break;
                    }
                }
            }
        });

        let proxy = TcpListener::bind("127.0.0.1:0").unwrap();
        let proxy_addr = proxy.local_addr().unwrap();
        std::thread::spawn(move || {
            let (mut c, _) = proxy.accept().unwrap();
            let mut g = [0u8; 3];
            c.read_exact(&mut g).unwrap();
            c.write_all(&[0x05, 0x00]).unwrap();
            let mut head = [0u8; 4];
            c.read_exact(&mut head).unwrap();
            let mut l = [0u8; 1];
            c.read_exact(&mut l).unwrap();
            let mut host = vec![0u8; l[0] as usize];
            c.read_exact(&mut host).unwrap();
            let mut port = [0u8; 2];
            c.read_exact(&mut port).unwrap();
            c.write_all(&[0x05, 0x00, 0x00, 0x01, 0, 0, 0, 0, 0, 0])
                .unwrap();
            let upstream = TcpStream::connect(mesh_addr).unwrap();
            let (mut cr, mut cw) = (c.try_clone().unwrap(), c);
            let (mut ur, mut uw) = (upstream.try_clone().unwrap(), upstream);
            std::thread::spawn(move || std::io::copy(&mut cr, &mut uw));
            let _ = std::io::copy(&mut ur, &mut cw);
            let _ = cw.shutdown(std::net::Shutdown::Write);
        });

        let result = join_via_socks(
            &proxy_addr.to_string(),
            crate::crypto::TEST_ONION,
            "wrong",
            Duration::from_secs(10),
        );
        let error = result.err().expect("wrong password returned a link");
        assert_eq!(error.kind(), io::ErrorKind::UnexpectedEof);
    }
}
