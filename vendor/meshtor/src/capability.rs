//! Environment probing with hard deadlines.
//!
//! Probes must never block indefinitely, and failures are reported rather than silently
//! downgraded. `Tier` is the minimum across all layers.

use std::fmt;
use std::io::{Read, Write};
use std::net::{Shutdown, TcpStream};
use std::sync::mpsc;
use std::thread;
use std::time::{Duration, Instant};

/// What the daemon can actually do here, in increasing order of protection.
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub enum Tier {
    /// No anonymising transport reachable. Carrying user traffic would be a lie.
    None = 0,
    /// Transport works, but only applications that explicitly opt in are protected.
    Proxy = 1,
    /// Virtual NIC up, routes installed for the mesh prefix only. Normal traffic untouched.
    MeshOnly = 2,
    /// Default route captured plus a kill switch. Everything goes through the tunnel.
    FullTunnel = 3,
}

impl Tier {
    pub fn describes(&self) -> &'static str {
        match self {
            Tier::None => "no anonymising transport — refusing to carry traffic",
            Tier::Proxy => "opt-in proxy only — system traffic is NOT protected",
            Tier::MeshOnly => "mesh network only — your normal internet is untouched",
            Tier::FullTunnel => "full tunnel with kill switch",
        }
    }
}

impl fmt::Display for Tier {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        let s = match self {
            Tier::None => "none",
            Tier::Proxy => "proxy",
            Tier::MeshOnly => "mesh-only",
            Tier::FullTunnel => "full-tunnel",
        };
        write!(f, "{s}")
    }
}

#[derive(Debug, Clone)]
pub enum Transport {
    /// Tor linked into this binary. No daemon required.
    Embedded { bootstrap_ms: u64 },
    /// A separately-running Tor exposing a SOCKS port.
    SystemTor { addr: String, probe_ms: u64 },
    /// Nothing usable. `reason` is shown to the user verbatim.
    Unavailable { reason: String },
}

impl Transport {
    pub fn usable(&self) -> bool {
        !matches!(self, Transport::Unavailable { .. })
    }
}

/// Whether the host encrypts this node's memory against the machine's owner.
///
/// Relevant because a node holds its onion service key -- which *is* the network id -- and its
/// Noise static key -- which *is* its mesh address -- in memory. On rented hardware the
/// operator can read both out of RAM. Memory encryption raises that cost; it does not make it
/// impossible, and both families have a real history of side-channel breaks.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Confidential {
    /// Ordinary hardware: the host can read this process's memory.
    None,
    /// AMD SEV-SNP guest, memory encrypted and integrity-protected.
    SevSnp,
    /// Older AMD SEV/SEV-ES guest, encrypted without SNP's integrity guarantees.
    Sev,
    /// Intel TDX trust domain.
    Tdx,
    /// Intel SGX enclave support present on the host.
    Sgx,
}

impl Confidential {
    pub fn describes(&self) -> &'static str {
        match self {
            Confidential::None => "none — the host can read this node's keys out of memory",
            Confidential::SevSnp => "AMD SEV-SNP — memory encrypted and integrity-protected",
            Confidential::Sev => "AMD SEV — memory encrypted, no SNP integrity guarantee",
            Confidential::Tdx => "Intel TDX trust domain",
            Confidential::Sgx => "Intel SGX available on this host",
        }
    }
}

/// Detect a confidential-computing guest.
///
/// Reports what is *present*, never that it is *attested*. Proving a node runs unmodified code
/// in a genuine enclave needs a signed attestation report checked against the vendor's cert
/// chain, which this does not do.
pub fn probe_confidential() -> Confidential {
    #[cfg(target_os = "linux")]
    {
        for (path, kind) in [
            ("/dev/sev-guest", Confidential::SevSnp),
            ("/dev/tdx_guest", Confidential::Tdx),
            ("/dev/sev", Confidential::Sev),
            ("/dev/sgx_enclave", Confidential::Sgx),
        ] {
            if std::path::Path::new(path).exists() {
                return kind;
            }
        }
        if let Ok(info) = std::fs::read_to_string("/proc/cpuinfo") {
            let flags = info
                .lines()
                .find(|l| l.starts_with("flags"))
                .unwrap_or_default();
            for (flag, kind) in [
                ("sev_snp", Confidential::SevSnp),
                ("tdx_guest", Confidential::Tdx),
                ("sev", Confidential::Sev),
                ("sgx", Confidential::Sgx),
            ] {
                if flags.split_whitespace().any(|f| f == flag) {
                    return kind;
                }
            }
        }
    }
    Confidential::None
}

#[derive(Debug, Clone)]
pub struct Capabilities {
    pub tier: Tier,
    pub transport: Transport,
    pub privileged: bool,
    pub tun_available: bool,
    pub tun_reason: String,
    pub filtering_available: bool,
    /// Whether the host encrypts this node's memory against its operator.
    pub confidential: Confidential,
    /// Always derived by `recompute`, never appended ad hoc.
    pub warnings: Vec<String>,
    /// Raw diagnostics from probing: which ports answered, what failed and why.
    pub probe_notes: Vec<String>,
    pub probe_ms: u64,
}

impl Capabilities {
    /// Derive tier and warnings from current state. Everything callers act on is computed
    /// here and nowhere else, so no field can go stale relative to another.
    pub fn recompute(&mut self) {
        // Minimum across every layer.
        self.tier = if !self.transport.usable() {
            Tier::None
        } else if !self.tun_available || !self.privileged {
            Tier::Proxy
        } else if self.filtering_available {
            Tier::FullTunnel
        } else {
            Tier::MeshOnly
        };

        let mut w = self.probe_notes.clone();
        match self.tier {
            Tier::None => w.push(
                "REFUSING to carry traffic: no anonymising transport is available".to_string(),
            ),
            Tier::Proxy => w.push(
                "only applications explicitly pointed at meshtor are protected; system traffic bypasses it entirely".to_string(),
            ),
            Tier::MeshOnly => w.push(
                "only mesh-destined traffic is tunnelled; normal internet traffic is not".to_string(),
            ),
            Tier::FullTunnel => {}
        }
        if !self.privileged {
            w.push("not privileged: cannot create a virtual NIC or change routes".to_string());
        }
        self.warnings = w;
    }

    /// Record that the transport came up, and re-derive everything that depends on it.
    pub fn transport_up(&mut self, transport: Transport) {
        self.transport = transport;
        self.recompute();
    }

    /// Refuse work the environment cannot actually support.
    pub fn require(&self, needed: Tier) -> Result<(), String> {
        if self.tier >= needed {
            Ok(())
        } else {
            Err(format!(
                "requires tier '{needed}' ({}), but this environment only supports '{}' ({})",
                needed.describes(),
                self.tier,
                self.tier.describes()
            ))
        }
    }

    pub fn report(&self) -> String {
        let mut s = String::new();
        s.push_str(&format!(
            "capability tier : {} — {}\n",
            self.tier,
            self.tier.describes()
        ));
        s.push_str(&format!(
            "transport       : {}\n",
            match &self.transport {
                Transport::Embedded { bootstrap_ms } =>
                    format!("embedded Tor (bootstrapped in {bootstrap_ms} ms)"),
                Transport::SystemTor { addr, probe_ms } =>
                    format!("system Tor at {addr} ({probe_ms} ms)"),
                Transport::Unavailable { reason } => format!("UNAVAILABLE — {reason}"),
            }
        ));
        s.push_str(&format!("privileged      : {}\n", self.privileged));
        s.push_str(&format!("virtual NIC     : {}\n", self.tun_reason));
        s.push_str(&format!(
            "memory privacy  : {}\n",
            self.confidential.describes()
        ));
        s.push_str(&format!(
            "packet filtering: {}\n",
            if self.filtering_available {
                "available"
            } else {
                "unavailable"
            }
        ));
        s.push_str(&format!("probe took      : {} ms\n", self.probe_ms));
        if !self.warnings.is_empty() {
            s.push_str("\nlimitations:\n");
            for w in &self.warnings {
                s.push_str(&format!("  ! {w}\n"));
            }
        }
        s
    }
}

/// Run `f` with a hard deadline.
///
/// A thread stuck in a compute loop cannot be cancelled: on timeout the wait ends but the
/// worker leaks. Acceptable for a one-shot probe, not for a daemon, which needs a supervised
/// child process instead.
pub fn with_deadline<T, F>(label: &str, deadline: Duration, f: F) -> Result<T, String>
where
    T: Send + 'static,
    F: FnOnce() -> T + Send + 'static,
{
    let (tx, rx) = mpsc::channel();
    let handle = thread::Builder::new()
        .name(format!("probe-{label}"))
        .spawn(move || {
            let _ = tx.send(f());
        })
        .map_err(|e| format!("could not spawn probe thread: {e}"))?;
    match rx.recv_timeout(deadline) {
        Ok(v) => {
            let _ = handle.join();
            Ok(v)
        }
        Err(mpsc::RecvTimeoutError::Timeout) => Err(format!(
            "'{label}' exceeded its {} ms deadline (worker thread leaked, see with_deadline docs)",
            deadline.as_millis()
        )),
        Err(mpsc::RecvTimeoutError::Disconnected) => Err(format!("'{label}' panicked")),
    }
}

/// Is a SOCKS5 proxy answering here? Cheap, bounded, no data sent beyond a greeting.
pub fn probe_socks5(addr: &str, timeout: Duration) -> Result<u64, String> {
    let t0 = Instant::now();
    let sa = addr
        .parse()
        .map_err(|_| format!("'{addr}' is not a socket address"))?;
    let mut s = TcpStream::connect_timeout(&sa, timeout).map_err(|e| format!("connect: {e}"))?;
    s.set_read_timeout(Some(timeout))
        .map_err(|e| e.to_string())?;
    s.set_write_timeout(Some(timeout))
        .map_err(|e| e.to_string())?;
    s.write_all(&[0x05, 0x01, 0x00])
        .map_err(|e| format!("write: {e}"))?;
    let mut resp = [0u8; 2];
    s.read_exact(&mut resp).map_err(|e| format!("read: {e}"))?;
    let _ = s.shutdown(Shutdown::Both);
    if resp[0] != 0x05 {
        return Err(format!("not SOCKS5 (version byte {:#x})", resp[0]));
    }
    Ok(t0.elapsed().as_millis() as u64)
}

fn is_privileged() -> bool {
    #[cfg(windows)]
    {
        // Probe by writing somewhere only administrators can.
        std::fs::OpenOptions::new()
            .write(true)
            .create(true)
            .truncate(true)
            .open(r"C:\Windows\meshtor_privcheck.tmp")
            .map(|_| {
                let _ = std::fs::remove_file(r"C:\Windows\meshtor_privcheck.tmp");
                true
            })
            .unwrap_or(false)
    }
    #[cfg(not(windows))]
    {
        std::fs::metadata("/proc/1/environ").is_ok()
    }
}

fn probe_tun() -> (bool, String) {
    #[cfg(windows)]
    {
        // Windows has no kernel TUN. A driver must be shipped with the application.
        let has_wintun = ["wintun.dll", r"C:\Windows\System32\wintun.dll"]
            .iter()
            .any(|p| std::path::Path::new(p).exists());
        if has_wintun {
            (true, "wintun.dll present".to_string())
        } else {
            (
                false,
                "unavailable — Windows ships no kernel TUN and wintun.dll is not present \
                 (production build embeds it)"
                    .to_string(),
            )
        }
    }
    #[cfg(target_os = "linux")]
    {
        use std::os::fd::AsRawFd;

        // /dev/net/tun is world read-write, but creating an interface needs CAP_NET_ADMIN,
        // so the open alone proves nothing.
        const TUNSETIFF: libc::c_ulong = 0x400454ca;
        const IFF_TUN: libc::c_short = 0x0001;
        const IFF_NO_PI: libc::c_short = 0x1000;

        #[repr(C)]
        struct Ifreq {
            name: [libc::c_char; 16],
            flags: libc::c_short,
            _pad: [u8; 22],
        }

        let f = match std::fs::OpenOptions::new()
            .read(true)
            .write(true)
            .open("/dev/net/tun")
        {
            Ok(f) => f,
            Err(e) => return (false, format!("/dev/net/tun not openable: {e}")),
        };
        let mut req = Ifreq {
            name: [0; 16],
            flags: IFF_TUN | IFF_NO_PI,
            _pad: [0; 22],
        };
        for (i, b) in b"meshtorprobe".iter().enumerate() {
            req.name[i] = *b as libc::c_char;
        }
        let rc = unsafe { libc::ioctl(f.as_raw_fd(), TUNSETIFF, &mut req as *mut Ifreq) };
        if rc == 0 {
            // Closing the fd removes the non-persistent interface.
            (
                true,
                "TUN interface creation verified via TUNSETIFF".to_string(),
            )
        } else {
            (
                false,
                format!(
                    "/dev/net/tun opens but TUNSETIFF fails ({}) — needs CAP_NET_ADMIN                      (run as root or grant cap_net_admin)",
                    std::io::Error::last_os_error()
                ),
            )
        }
    }
    #[cfg(all(not(windows), not(target_os = "linux")))]
    {
        (
            false,
            "TUN probe not implemented for this platform".to_string(),
        )
    }
}

pub struct ProbeConfig {
    pub socks_addrs: Vec<String>,
    pub socks_timeout: Duration,
    /// Deadline for embedded-Tor bootstrap.
    pub embedded_deadline: Duration,
    pub try_embedded: bool,
}

impl Default for ProbeConfig {
    fn default() -> Self {
        ProbeConfig {
            socks_addrs: vec!["127.0.0.1:9050".into(), "127.0.0.1:9150".into()],
            socks_timeout: Duration::from_millis(1500),
            embedded_deadline: Duration::from_secs(90),
            try_embedded: true,
        }
    }
}

/// Probe the environment and report what is actually available.
pub fn probe(cfg: &ProbeConfig) -> Capabilities {
    let t0 = Instant::now();
    let mut probe_notes = Vec::new();

    let privileged = is_privileged();
    let (tun_available, tun_reason) = probe_tun();

    // Transport: prefer embedded, fall back to a system Tor, otherwise refuse.
    let mut transport = Transport::Unavailable {
        reason: "no transport probed".into(),
    };

    #[cfg(feature = "tor")]
    if cfg.try_embedded {
        match crate::tor_transport::probe_bootstrap(cfg.embedded_deadline) {
            Ok(ms) => transport = Transport::Embedded { bootstrap_ms: ms },
            Err(e) => probe_notes.push(format!("embedded Tor unavailable: {e}")),
        }
    }
    #[cfg(not(feature = "tor"))]
    {
        let _ = cfg.try_embedded;
        probe_notes
            .push("built without the `tor` feature; embedded transport not compiled in".into());
    }

    if !transport.usable() {
        for addr in &cfg.socks_addrs {
            match probe_socks5(addr, cfg.socks_timeout) {
                Ok(ms) => {
                    transport = Transport::SystemTor {
                        addr: addr.clone(),
                        probe_ms: ms,
                    };
                    break;
                }
                Err(e) => probe_notes.push(format!("no SOCKS5 at {addr}: {e}")),
            }
        }
    }

    if !transport.usable() {
        transport = Transport::Unavailable {
            reason: "embedded Tor did not become ready and no system Tor SOCKS port answered"
                .into(),
        };
    }

    let filtering_available = privileged && cfg!(any(windows, target_os = "linux"));

    let mut caps = Capabilities {
        tier: Tier::None,
        transport,
        privileged,
        tun_available,
        tun_reason,
        filtering_available,
        confidential: probe_confidential(),
        warnings: Vec::new(),
        probe_notes,
        probe_ms: t0.elapsed().as_millis() as u64,
    };
    caps.recompute();
    caps
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn deadline_returns_value_when_fast() {
        let v = with_deadline("fast", Duration::from_millis(500), || 41 + 1).unwrap();
        assert_eq!(v, 42);
    }

    #[test]
    fn deadline_gives_up_on_a_spinning_worker() {
        // Models the exact arti failure: a worker pinning a core that never finishes.
        // `black_box` is required — without it the optimiser deletes the whole loop in release
        // builds and the "spinning" worker returns instantly, which silently voids the test.
        // The worker self-terminates so the suite does not leak a hot thread.
        let e = with_deadline("spinner", Duration::from_millis(150), || {
            let start = Instant::now();
            let mut x: u64 = 0;
            while start.elapsed() < Duration::from_secs(3) {
                x = std::hint::black_box(x.wrapping_add(1));
            }
        })
        .unwrap_err();
        assert!(
            e.contains("deadline"),
            "should report a deadline breach, got: {e}"
        );
    }

    #[test]
    fn deadline_reports_a_panicking_worker_rather_than_hanging() {
        let e = with_deadline("panicker", Duration::from_secs(5), || panic!("boom")).unwrap_err();
        assert!(e.contains("panicked"), "got: {e}");
    }

    #[test]
    fn socks_probe_rejects_a_non_socks_listener() {
        use std::net::TcpListener;
        let l = TcpListener::bind("127.0.0.1:0").unwrap();
        let addr = l.local_addr().unwrap().to_string();
        std::thread::spawn(move || {
            if let Ok((mut s, _)) = l.accept() {
                let mut b = [0u8; 3];
                let _ = s.read_exact(&mut b);
                let _ = s.write_all(&[0x04, 0x00]); // wrong version
            }
        });
        let e = probe_socks5(&addr, Duration::from_millis(800)).unwrap_err();
        assert!(e.contains("not SOCKS5"), "got: {e}");
    }

    #[test]
    fn socks_probe_fails_closed_on_dead_port() {
        // Port 1 is reserved and will not be listening.
        assert!(probe_socks5("127.0.0.1:1", Duration::from_millis(300)).is_err());
    }

    #[test]
    fn bringing_the_transport_up_clears_the_refusal_warning() {
        let mut c = Capabilities {
            tier: Tier::None,
            transport: Transport::Unavailable {
                reason: "not tried yet".into(),
            },
            privileged: true,
            tun_available: false,
            tun_reason: "no driver".into(),
            filtering_available: true,
            confidential: Confidential::None,
            warnings: vec![],
            probe_notes: vec!["no SOCKS5 at 127.0.0.1:9050".into()],
            probe_ms: 0,
        };
        c.recompute();
        assert_eq!(c.tier, Tier::None);
        assert!(c.warnings.iter().any(|w| w.contains("REFUSING")));

        c.transport_up(Transport::Embedded { bootstrap_ms: 5590 });
        assert_eq!(
            c.tier,
            Tier::Proxy,
            "transport up but no TUN means proxy tier"
        );
        assert!(
            !c.warnings.iter().any(|w| w.contains("REFUSING")),
            "stale refusal must be gone once the transport works: {:?}",
            c.warnings
        );
        assert!(
            c.probe_notes.iter().any(|n| n.contains("9050")),
            "raw diagnostics must survive a recompute"
        );
    }

    /// Absence must report as absence. Claiming memory privacy that is not there would be
    /// worse than not reporting it at all.
    #[test]
    fn confidential_probe_reports_absence_on_ordinary_hardware() {
        let c = probe_confidential();
        if !std::path::Path::new("/dev/sev-guest").exists()
            && !std::path::Path::new("/dev/tdx_guest").exists()
            && !std::path::Path::new("/dev/sgx_enclave").exists()
        {
            assert_eq!(
                c,
                Confidential::None,
                "no enclave device present, so nothing may be claimed"
            );
        }
        assert!(!c.describes().is_empty());
    }

    #[test]
    fn tier_none_refuses_everything_above_it() {
        let c = Capabilities {
            tier: Tier::None,
            transport: Transport::Unavailable {
                reason: "test".into(),
            },
            privileged: false,
            tun_available: false,
            tun_reason: "test".into(),
            filtering_available: false,
            confidential: Confidential::None,
            warnings: vec![],
            probe_notes: vec![],
            probe_ms: 0,
        };
        assert!(c.require(Tier::Proxy).is_err());
        assert!(c.require(Tier::FullTunnel).is_err());
        assert!(c.require(Tier::None).is_ok());
    }

    #[test]
    fn tier_ordering_allows_lower_requirements() {
        let c = Capabilities {
            tier: Tier::MeshOnly,
            transport: Transport::SystemTor {
                addr: "x".into(),
                probe_ms: 1,
            },
            privileged: true,
            tun_available: true,
            tun_reason: "test".into(),
            filtering_available: false,
            confidential: Confidential::None,
            warnings: vec![],
            probe_notes: vec![],
            probe_ms: 0,
        };
        assert!(c.require(Tier::Proxy).is_ok());
        assert!(c.require(Tier::MeshOnly).is_ok());
        assert!(c.require(Tier::FullTunnel).is_err());
    }
}
