//! A real kernel TUN interface, and the pump that moves packets between it and the mesh.
//!
//! Opened directly rather than through the `tun` crate, because that crate's `Configuration`
//! only accepts an `Ipv4Addr` with a v4 netmask and a mesh address is IPv6 `fd00::/8` — it
//! cannot express this interface at all. TUNSETIFF is a single ioctl and the capability probe
//! already performs it.

use std::fs::File;
use std::io::{self, Read, Write};
use std::net::Ipv6Addr;
use std::os::fd::AsRawFd;
use std::sync::mpsc::Receiver;
use std::sync::Arc;

use crate::datalink::Datalink;
use crate::node::MeshNode;
use crate::packet::parse_ipv6;

const TUNSETIFF: libc::c_ulong = 0x400454ca;
const IFF_TUN: libc::c_short = 0x0001;
const IFF_NO_PI: libc::c_short = 0x1000;

#[repr(C)]
struct Ifreq {
    name: [libc::c_char; 16],
    flags: libc::c_short,
    _pad: [u8; 22],
}

pub struct Tun {
    dev: File,
    name: String,
    mtu: usize,
}

impl Tun {
    pub fn open(name: &str, mtu: u16) -> io::Result<Self> {
        if name.len() >= 16 {
            return Err(io::Error::new(io::ErrorKind::InvalidInput, "name too long"));
        }
        let dev = File::options()
            .read(true)
            .write(true)
            .open("/dev/net/tun")?;

        let mut req = Ifreq {
            name: [0; 16],
            // IFF_NO_PI, or the kernel prefixes every packet with 4 bytes of flags and protocol
            // and the IPv6 parse fails on the first byte.
            flags: IFF_TUN | IFF_NO_PI,
            _pad: [0; 22],
        };
        for (i, b) in name.as_bytes().iter().enumerate() {
            req.name[i] = *b as libc::c_char;
        }
        // SAFETY: req outlives the call and matches the kernel's struct ifreq layout.
        let rc = unsafe { libc::ioctl(dev.as_raw_fd(), TUNSETIFF, &mut req) };
        if rc < 0 {
            let e = io::Error::last_os_error();
            return Err(if e.raw_os_error() == Some(libc::EPERM) {
                io::Error::new(
                    io::ErrorKind::PermissionDenied,
                    "creating a TUN interface needs CAP_NET_ADMIN (run as root, or \
                     setcap cap_net_admin+ep on the binary)",
                )
            } else {
                e
            });
        }
        Ok(Tun {
            dev,
            name: name.to_string(),
            mtu: mtu as usize,
        })
    }

    /// A second handle on the same interface, so the read and write pumps can run on separate
    /// threads without sharing a lock across a blocking read.
    pub fn try_clone(&self) -> io::Result<Tun> {
        Ok(Tun {
            dev: self.dev.try_clone()?,
            name: self.name.clone(),
            mtu: self.mtu,
        })
    }

    /// Bring the interface up and give it the node's mesh address.
    ///
    /// Done with ioctls in this process rather than by running `ip`. A child process does not
    /// inherit file capabilities, so `setcap cap_net_admin+ep` on this binary lets TUNSETIFF
    /// succeed and then leaves `ip link set ... up` failing with EPERM — the interface exists
    /// and is unusable. Configuring in-process means the grant covers the whole job, and an
    /// unprivileged user needs setcap rather than root.
    ///
    /// The prefix length is what does the routing work: assigning `addr/8` installs a connected
    /// route for the whole of `fd00::/8`, so every mesh-addressed packet the host generates is
    /// handed to this interface. No explicit route is needed, and nothing outside `fd00::/8` is
    /// touched — this is the mesh-only tier, not a default-route capture.
    pub fn configure(&self, addr: Ipv6Addr, prefix: u8) -> io::Result<()> {
        let sock = unsafe { libc::socket(libc::AF_INET6, libc::SOCK_DGRAM, 0) };
        if sock < 0 {
            return Err(io::Error::last_os_error());
        }
        let out = self.configure_on(sock, addr, prefix);
        unsafe { libc::close(sock) };
        out
    }

    fn configure_on(&self, sock: libc::c_int, addr: Ipv6Addr, prefix: u8) -> io::Result<()> {
        let mut req = Ifreq2::new(&self.name);

        // Interface index, needed to name the interface in the IPv6 address request.
        call(sock, SIOCGIFINDEX, &mut req, "SIOCGIFINDEX")?;
        let ifindex = i32::from_ne_bytes(req.u[..4].try_into().unwrap());

        req.u = [0; 24];
        req.u[..4].copy_from_slice(&(self.mtu as i32).to_ne_bytes());
        call(sock, SIOCSIFMTU, &mut req, "SIOCSIFMTU")?;

        req.u = [0; 24];
        call(sock, SIOCGIFFLAGS, &mut req, "SIOCGIFFLAGS")?;
        let flags = i16::from_ne_bytes(req.u[..2].try_into().unwrap());
        req.u[..2].copy_from_slice(&(flags | IFF_UP | IFF_RUNNING).to_ne_bytes());
        call(sock, SIOCSIFFLAGS, &mut req, "SIOCSIFFLAGS")?;

        // Linux takes an IPv6 address through SIOCSIFADDR on an AF_INET6 socket, with this
        // struct rather than the ifreq the v4 path uses.
        #[repr(C)]
        struct In6Ifreq {
            addr: [u8; 16],
            prefixlen: u32,
            ifindex: i32,
        }
        let mut a6 = In6Ifreq {
            addr: addr.octets(),
            prefixlen: prefix as u32,
            ifindex,
        };
        // SAFETY: a6 outlives the call and matches the kernel's struct in6_ifreq.
        let rc = unsafe { libc::ioctl(sock, SIOCSIFADDR, &mut a6) };
        if rc < 0 {
            let e = io::Error::last_os_error();
            // Re-attaching to an interface that already carries the address is not a failure.
            if e.raw_os_error() != Some(libc::EEXIST) {
                return Err(describe(e, "SIOCSIFADDR"));
            }
        }
        Ok(())
    }
}

const SIOCGIFFLAGS: libc::c_ulong = 0x8913;
const SIOCSIFFLAGS: libc::c_ulong = 0x8914;
const SIOCSIFADDR: libc::c_ulong = 0x8916;
const SIOCSIFMTU: libc::c_ulong = 0x8922;
const SIOCGIFINDEX: libc::c_ulong = 0x8933;
const IFF_UP: i16 = 0x1;
const IFF_RUNNING: i16 = 0x40;

#[repr(C)]
struct Ifreq2 {
    name: [libc::c_char; 16],
    u: [u8; 24],
}

impl Ifreq2 {
    fn new(name: &str) -> Self {
        let mut r = Ifreq2 {
            name: [0; 16],
            u: [0; 24],
        };
        for (i, b) in name.as_bytes().iter().take(15).enumerate() {
            r.name[i] = *b as libc::c_char;
        }
        r
    }
}

fn call(sock: libc::c_int, op: libc::c_ulong, req: &mut Ifreq2, what: &str) -> io::Result<()> {
    // SAFETY: req outlives the call and matches the kernel's struct ifreq.
    if unsafe { libc::ioctl(sock, op, req) } < 0 {
        return Err(describe(io::Error::last_os_error(), what));
    }
    Ok(())
}

fn describe(e: io::Error, what: &str) -> io::Error {
    if e.raw_os_error() == Some(libc::EPERM) {
        return io::Error::new(
            io::ErrorKind::PermissionDenied,
            format!(
                "{what} needs CAP_NET_ADMIN (run as root, or \
                 setcap cap_net_admin+ep on the binary)"
            ),
        );
    }
    io::Error::other(format!("{what}: {e}"))
}

impl Datalink for Tun {
    fn recv(&mut self, buf: &mut [u8]) -> io::Result<usize> {
        self.dev.read(buf)
    }
    fn send(&mut self, buf: &[u8]) -> io::Result<usize> {
        self.dev.write(buf)
    }
    fn mtu(&self) -> usize {
        self.mtu
    }
    fn name(&self) -> String {
        self.name.clone()
    }
}

/// Open the interface, address it, and pump packets both ways until the node goes away.
///
/// Returns the interface name. Both directions run on their own thread because a TUN read
/// blocks until the kernel has a packet.
pub fn attach(
    node: Arc<MeshNode>,
    inbox: Receiver<Vec<u8>>,
    name: &str,
    mtu: u16,
) -> io::Result<String> {
    let tun = Tun::open(name, mtu)?;
    let addr = Ipv6Addr::from(node.addr());
    tun.configure(addr, 8)?;
    let ifname = tun.name();

    let mut reader = tun.try_clone()?;
    let mut injector = tun.try_clone()?;
    let mut writer = tun;

    // Host -> mesh.
    let router = Arc::clone(&node);
    std::thread::spawn(move || {
        let mut buf = vec![0u8; mtu as usize + 64];
        loop {
            let n = match reader.recv(&mut buf) {
                Ok(0) => break,
                Ok(n) => n,
                Err(e) if e.kind() == io::ErrorKind::Interrupted => continue,
                Err(_) => break,
            };
            let hdr = match parse_ipv6(&buf[..n]) {
                Ok(h) => h,
                // The kernel emits IPv6 multicast (router/neighbour solicitation) on any new
                // interface. None of it is routable here, and dropping it is correct.
                Err(_) => continue,
            };
            if hdr.dst == router.addr() {
                let _ = writer.send(&buf[..n]);
                continue;
            }
            // No route is the normal case for a mesh that has not converged yet, or for an
            // address nobody is holding. Drop it the way a router would.
            let _ = router.send_to(hdr.dst, buf[..n].to_vec());
        }
    });

    // Mesh -> host. `Delivery::PingReply` hands everything that is not a PING to this channel.
    //
    // A write failure must not end this loop. Returning drops the receiver, so every later
    // delivery fails inside the node with no counter and no log: the node goes on counting
    // packets as delivered while delivering none, permanently and silently. One transient
    // ENOBUFS was enough to do that.
    std::thread::spawn(move || {
        let mut failures: u64 = 0;
        while let Ok(pkt) = inbox.recv() {
            if let Err(e) = injector.send(&pkt) {
                failures += 1;
                if failures == 1 || failures.is_multiple_of(1000) {
                    eprintln!("meshtor: TUN write failed ({failures} so far): {e}");
                }
            }
        }
    });

    Ok(ifname)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rejects_an_oversized_interface_name() {
        // IFNAMSIZ is 16 including the NUL, and a longer name would silently truncate into a
        // different interface than the one we then try to address.
        match Tun::open("meshtor-far-too-long", 1400) {
            Err(e) => assert_eq!(e.kind(), io::ErrorKind::InvalidInput),
            Ok(_) => panic!("a name longer than IFNAMSIZ must be refused, not truncated"),
        }
    }

    #[test]
    fn reports_missing_privilege_as_such() {
        // Unprivileged CI is the normal case, and the message has to say what to do about it.
        match Tun::open("mtr-test0", 1400) {
            Err(e) if e.kind() == io::ErrorKind::PermissionDenied => {
                assert!(
                    e.to_string().contains("CAP_NET_ADMIN"),
                    "must name the capability, got: {e}"
                );
            }
            // Root, or no /dev/net/tun at all. Both are fine; the failure mode above is the one
            // worth pinning.
            _ => {}
        }
    }
}
