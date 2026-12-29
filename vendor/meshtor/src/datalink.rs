//! Where IP packets enter and leave the node.
//!
//! Behind a trait for portability: Linux has /dev/net/tun and macOS has utun, but Windows has
//! no kernel TUN and a driver must be shipped with the application.

use std::collections::VecDeque;
use std::io;
use std::sync::{Arc, Condvar, Mutex};

pub trait Datalink: Send {
    /// Read one IP packet from the host stack. Blocks.
    fn recv(&mut self, buf: &mut [u8]) -> io::Result<usize>;
    /// Inject one IP packet into the host stack.
    fn send(&mut self, buf: &[u8]) -> io::Result<usize>;
    fn mtu(&self) -> usize;
    fn name(&self) -> String;
}

/// In-process datalink for tests and benchmarks. Real packets through the real crypto and
/// routing path; only the kernel boundary is replaced.
#[derive(Clone)]
pub struct LoopbackDatalink {
    inbound: Arc<(Mutex<VecDeque<Vec<u8>>>, Condvar)>,
    outbound: Arc<(Mutex<VecDeque<Vec<u8>>>, Condvar)>,
    mtu: usize,
    label: String,
}

impl LoopbackDatalink {
    /// Two ends wired to each other.
    pub fn pair(mtu: usize) -> (LoopbackDatalink, LoopbackDatalink) {
        let a = Arc::new((Mutex::new(VecDeque::new()), Condvar::new()));
        let b = Arc::new((Mutex::new(VecDeque::new()), Condvar::new()));
        (
            LoopbackDatalink {
                inbound: a.clone(),
                outbound: b.clone(),
                mtu,
                label: "lo-a".into(),
            },
            LoopbackDatalink {
                inbound: b,
                outbound: a,
                mtu,
                label: "lo-b".into(),
            },
        )
    }

    pub fn try_recv(&self) -> Option<Vec<u8>> {
        self.inbound.0.lock().unwrap().pop_front()
    }

    pub fn pending(&self) -> usize {
        self.inbound.0.lock().unwrap().len()
    }
}

impl Datalink for LoopbackDatalink {
    fn recv(&mut self, buf: &mut [u8]) -> io::Result<usize> {
        let (lock, cv) = &*self.inbound;
        let mut q = lock.lock().unwrap();
        loop {
            if let Some(pkt) = q.pop_front() {
                let n = pkt.len().min(buf.len());
                buf[..n].copy_from_slice(&pkt[..n]);
                return Ok(n);
            }
            let (g, timeout) = cv
                .wait_timeout(q, std::time::Duration::from_millis(200))
                .unwrap();
            q = g;
            if timeout.timed_out() && q.is_empty() {
                return Err(io::Error::new(io::ErrorKind::WouldBlock, "no packet"));
            }
        }
    }

    fn send(&mut self, buf: &[u8]) -> io::Result<usize> {
        let (lock, cv) = &*self.outbound;
        lock.lock().unwrap().push_back(buf.to_vec());
        cv.notify_one();
        Ok(buf.len())
    }

    fn mtu(&self) -> usize {
        self.mtu
    }

    fn name(&self) -> String {
        self.label.clone()
    }
}

/// Kernel virtual NIC, behind `--features tundev`. Type-checked but not exercised in CI.
#[cfg(feature = "tundev")]
pub mod real {
    use super::{io, Datalink};

    pub struct TunDatalink {
        dev: tun::platform::Device,
        mtu: usize,
        name: String,
    }

    impl TunDatalink {
        pub fn open(name: &str, addr: std::net::Ipv4Addr, mtu: u16) -> io::Result<Self> {
            let mut cfg = tun::Configuration::default();
            cfg.name(name)
                .address(addr)
                .netmask((255, 255, 255, 0))
                .mtu(mtu as i32)
                .up();
            let dev = tun::create(&cfg).map_err(|e| io::Error::other(format!("tun open: {e}")))?;
            Ok(TunDatalink {
                dev,
                mtu: mtu as usize,
                name: name.to_string(),
            })
        }
    }

    impl Datalink for TunDatalink {
        fn recv(&mut self, buf: &mut [u8]) -> io::Result<usize> {
            use std::io::Read;
            self.dev.read(buf)
        }
        fn send(&mut self, buf: &[u8]) -> io::Result<usize> {
            use std::io::Write;
            self.dev.write(buf)
        }
        fn mtu(&self) -> usize {
            self.mtu
        }
        fn name(&self) -> String {
            self.name.clone()
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::packet::build_ipv6;

    #[test]
    fn loopback_carries_a_real_ip_packet() {
        let (mut a, mut b) = LoopbackDatalink::pair(1400);
        let pkt = build_ipv6([0xfd; 16], [0xfe; 16], b"payload");
        a.send(&pkt).unwrap();
        let mut buf = [0u8; 2048];
        let n = b.recv(&mut buf).unwrap();
        assert_eq!(&buf[..n], &pkt[..]);
    }

    #[test]
    fn recv_times_out_rather_than_hanging() {
        let (_a, mut b) = LoopbackDatalink::pair(1400);
        let mut buf = [0u8; 64];
        assert!(b.recv(&mut buf).is_err());
    }
}
