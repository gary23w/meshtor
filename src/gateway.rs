//! Loopback only. The browser, command tools, and resolver have separate
//! Arti isolation groups. No OS resolver or public peer receives a DNS query.
use super::{
    circuits::{Load, Monitor},
    Client, Network, Result,
};
use anyhow::ensure;
use std::{net::IpAddr, sync::Arc, time::Duration};
use tokio::{
    io::{AsyncReadExt, AsyncWriteExt},
    net::{TcpListener, TcpStream, UdpSocket},
    sync::{oneshot, Semaphore},
    time::{timeout, Instant},
};
use tokio_util::compat::FuturesAsyncReadCompatExt;
const LIMIT: Duration = Duration::from_secs(45);
// Reserve the remainder of LIMIT for a single sequential recovery.
const FIRST_ONION: Duration = Duration::from_secs(10);
const FIRST_HTTPS: Duration = Duration::from_secs(6);
const PAGE_DOWNLINK: usize = 32 * 1024;

// One local portal owns the zone. Losing its socket revokes every route.
// Every switch drops in-flight streams and replaces all Arti isolation groups.
use std::sync::{
    atomic::{AtomicBool, Ordering},
    LazyLock,
};
use tokio::sync::watch;
#[derive(Default)]
struct Zone {
    names: Vec<String>,
    generation: String,
    web: Option<Client>,
    global: Option<Arc<Load>>,
    tools: Option<Client>,
    resolver: Option<Client>,
}
static ZONES: LazyLock<watch::Sender<Arc<Zone>>> =
    LazyLock::new(|| watch::channel(Arc::default()).0);
static WRITER: Semaphore = Semaphore::const_new(1);
struct Lease;
impl Drop for Lease {
    fn drop(&mut self) {
        ZONES.send_replace(Arc::default());
    }
}
fn mesh(name: &str) -> bool {
    let Some(label) = name.strip_suffix(".mesh") else {
        return false;
    };
    (1..=32).contains(&label.len())
        && !label.starts_with('-')
        && !label.ends_with('-')
        && label
            .bytes()
            .all(|v| v.is_ascii_lowercase() || v.is_ascii_digit() || v == b'-')
}
// Only FIND reads this local scheduling hint. No individual measurement
// appears on any mesh connection.
pub(super) fn mesh_load(total: usize, slow: usize, now: Instant) -> bool {
    ZONES
        .borrow()
        .global
        .as_ref()
        .is_some_and(|load| load.snapshot(total, slow, now))
}

fn allow_route(route: &str, tfc: bool) -> bool {
    !tfc || route == "closed"
}

pub(super) async fn register(mut s: tokio::net::UnixStream, network: &Network) -> Result<()> {
    let c = &network.c;
    let _permit = WRITER.try_acquire()?;
    let _lease = Lease;
    loop {
        let mut data = Vec::new();
        loop {
            let b = s.read_u8().await?;
            if b == b'\n' {
                break;
            }
            ensure!(data.len() < 1200);
            data.push(b);
        }
        let mut entries = std::str::from_utf8(&data)?.split_ascii_whitespace();
        let label = entries.next().unwrap_or_default();
        let (route, generation) = label.split_once('@').unwrap_or((label, ""));
        ensure!(
            generation.is_empty()
                || (generation.len() == 24 && generation.bytes().all(|v| v.is_ascii_hexdigit()))
        );
        // A raw ZONE request must not be able to turn exit traffic back on.
        ensure!(allow_route(route, meshtor::tfc::required()), "external gateways disabled");
        let online = match route {
            "closed" => false,
            "web" if c.is_some() => true,
            "global"
                if c.is_some()
                    && !generation.is_empty()
                    && !network.private
                    && !network.onion.is_empty() =>
            {
                true
            }
            _ => anyhow::bail!("bad zone"),
        };
        let names = entries.map(str::to_owned).collect::<Vec<_>>();
        ensure!(names.len() <= 25 && names.iter().all(|n| mesh(n)));
        let group = || c.as_ref().filter(|_| online).map(|t| t.isolated_client());
        ZONES.send_replace(Arc::new(Zone {
            names,
            generation: generation.into(),
            web: group(),
            global: (route == "global").then(Arc::default),
            tools: group(),
            resolver: group(),
        }));
        s.write_all(b"OK\n").await?;
    }
}

fn valid(name: &str) -> bool {
    let name = name.trim_end_matches('.').to_ascii_lowercase();
    name.len() <= 253
        && name.contains('.')
        && name.parse::<IpAddr>().is_err()
        && ![
            "mesh",
            "localhost",
            "local",
            "lan",
            "internal",
            "home",
            "invalid",
            "test",
            "arpa",
        ]
        .contains(&name.rsplit('.').next().unwrap_or(""))
        && name.split('.').all(|x| {
            !x.is_empty()
                && x.len() <= 63
                && !x.starts_with('-')
                && !x.ends_with('-')
                && x.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'-')
        })
}
async fn socks(s: &mut TcpStream) -> Result<(String, u16)> {
    ensure!(s.read_u8().await? == 5);
    let mut methods = vec![0; s.read_u8().await? as usize];
    s.read_exact(&mut methods).await?;
    ensure!(methods.contains(&0));
    s.write_all(&[5, 0]).await?;
    let mut head = [0; 4];
    s.read_exact(&mut head).await?;
    if head != [5, 1, 0, 3] {
        s.write_all(&[5, 8, 0, 1, 0, 0, 0, 0, 0, 0]).await?;
        anyhow::bail!("requires a domain name")
    }
    let mut name = vec![0; s.read_u8().await? as usize];
    s.read_exact(&mut name).await?;
    Ok((String::from_utf8(name)?, s.read_u16().await?))
}
async fn tunnel(s: &mut TcpStream) -> Result<(String, u16)> {
    let mut buf = Vec::new();
    while !buf.ends_with(b"\r\n\r\n") {
        ensure!(buf.len() < 8192);
        buf.push(s.read_u8().await?);
    }
    let mut lines = std::str::from_utf8(&buf)?.split("\r\n");
    let line = lines.next().unwrap_or_default();
    let addr = line
        .strip_prefix("CONNECT ")
        .and_then(|x| x.strip_suffix(" HTTP/1.1"))
        .ok_or_else(|| anyhow::anyhow!("CONNECT only"))?;
    let (name, port) = addr
        .rsplit_once(':')
        .ok_or_else(|| anyhow::anyhow!("missing port"))?;
    let mut host = false;
    for l in lines.take_while(|l| !l.is_empty()) {
        let (k, v) = l
            .split_once(':')
            .ok_or_else(|| anyhow::anyhow!("invalid header"))?;
        match k.to_ascii_lowercase().as_str() {
            "host" => {
                ensure!(!host && v.trim().eq_ignore_ascii_case(addr));
                host = true;
            }
            "user-agent" | "proxy-connection" | "connection" | "accept" => (),
            _ => anyhow::bail!("unsupported header"),
        }
    }
    ensure!(host);
    Ok((name.into(), port.parse()?))
}
// A new WebKit session receives its own loopback listener and Arti isolation
// group. The desktop holds the Unix socket for exactly that session's lifetime.
// The hostname is local policy, never an identifier sent to a Tor relay.
static BROWSERS: Semaphore = Semaphore::const_new(8);

#[derive(Clone, Copy)]
enum Resources {
    Origin,
    Https,
    Account,
}

#[derive(Clone)]
enum Proxy {
    Connect,
    Socks,
    Browser {
        host: Arc<str>,
        resources: Resources,
        first_port: Option<u16>,
        confirmed: bool,
    },
}

impl Proxy {
    fn adaptive(&self) -> bool {
        matches!(self, Self::Browser {
            host, resources: Resources::Origin | Resources::Https, first_port: Some(443), ..
        } if !host.ends_with(".onion"))
    }

    // Only the site's own HTTPS connection can overlap the Tor exit's
    // connect reply with the TLS handshake. Never race exits or replay data.
    fn optimistic_https(&self, name: &str, port: u16) -> bool {
        matches!(self, Self::Browser {host, resources: Resources::Origin | Resources::Https, confirmed: false, ..}
            if port == 443 && name.eq_ignore_ascii_case(host)
            && !host.ends_with(".onion") && self.permits(name, port))
    }

    fn permits(&self, name: &str, port: u16) -> bool {
        if !valid(name) {
            return false;
        }
        if let Self::Browser {
            host, resources, ..
        } = self
        {
            let same = name.eq_ignore_ascii_case(host);
            return match port {
                443 => {
                    same || (matches!(resources, Resources::Account)
                        && (name.eq_ignore_ascii_case("challenges.cloudflare.com")
                            || (host.as_ref() == "dash.cloudflare.com"
                                && name.eq_ignore_ascii_case("api.cloudflare.com"))))
                        || (matches!(resources, Resources::Https)
                            && !name
                                .to_ascii_lowercase()
                                .trim_end_matches('.')
                                .ends_with(".onion"))
                }
                80 => same && host.ends_with(".onion"),
                _ => false,
            };
        }
        matches!(port, 80 | 443)
    }
}

fn browser_policy(zone: &Zone, request: &str) -> Result<Proxy> {
    let mut fields = request.split(' ');
    let generation = fields.next().unwrap_or_default();
    ensure!(!generation.is_empty() && zone.generation == generation);
    let resources = match fields.next() {
        Some("strict") => Resources::Origin,
        Some("scripts") => Resources::Https,
        Some("account") => Resources::Account,
        _ => anyhow::bail!("unknown browser policy"),
    };
    let host = fields.next().unwrap_or_default();
    // Only a submitted navigation supplies a port. A policy-only request
    // (including sign-in and diagnostic probes) makes no remote connection.
    let first_port = match fields.next() {
        None => None,
        Some("443") => Some(443),
        Some("80") if host.to_ascii_lowercase().ends_with(".onion") => Some(80),
        _ => anyhow::bail!("invalid first port"),
    };
    // After an explicit retry, let the exit confirm the destination before
    // the TLS handshake. This lets a setup failure reach bounded_dial while
    // the browser still owns all request bytes.
    let confirmed = match fields.next() {
        None => false,
        Some("confirm")
            if first_port == Some(443) && !host.to_ascii_lowercase().ends_with(".onion") =>
        {
            true
        }
        _ => anyhow::bail!("invalid confirmation mode"),
    };
    ensure!(fields.next().is_none() && valid(host) && !host.ends_with('.'));
    if matches!(resources, Resources::Account) {
        ensure!(
            matches!(host, "agent.garrettstimpson.ca" | "dash.cloudflare.com")
                && first_port.is_none()
        );
    }
    Ok(Proxy::Browser {
        host: Arc::from(host.to_ascii_lowercase()),
        resources,
        first_port,
        confirmed,
    })
}

type Opened = (arti_client::DataStream, usize);
type Delivery = oneshot::Sender<Option<Opened>>;

struct Routes {
    clients: [Client; 2],
    monitor: Monitor,
}

impl Routes {
    async fn dial(&self, host: &str, optimistic: bool) -> Option<Opened> {
        use arti_client::HasKind;
        adaptive_dial(&self.monitor, FIRST_HTTPS, |epoch, retry| async move {
            let mut prefs = arti_client::StreamPrefs::new();
            if optimistic && !retry {
                prefs.optimistic();
            }
            self.clients[epoch % 2]
                .connect_with_prefs((host, 443), &prefs)
                .await
                .map_err(|e| e.kind())
        })
        .await
    }
}

// One short deadline at a time per lease. Other simultaneous resource
// opens keep their normal budget. Drop a stalled attempt before opening
// its replacement and confirm the replacement before handing it off.
async fn adaptive_dial<T, F>(
    monitor: &Monitor,
    first: Duration,
    mut open: impl FnMut(usize, bool) -> F,
) -> Option<(T, usize)>
where
    F: std::future::Future<Output = std::result::Result<T, arti_client::ErrorKind>>,
{
    timeout(LIMIT, async {
        let (epoch, eligible) = monitor.current();
        let permit = monitor.recovery.try_lock().ok();
        let result = if eligible && permit.is_some() {
            timeout(first, open(epoch, false))
                .await
                .unwrap_or(Err(arti_client::ErrorKind::TorNetworkTimeout))
        } else {
            open(epoch, false).await
        };
        match result {
            Ok(stream) => Some((stream, epoch)),
            Err(kind) if retryable(kind, false) && monitor.setup_failed(epoch, Instant::now()) => {
                let next = epoch + 1;
                open(next, true).await.ok().map(|stream| (stream, next))
            }
            Err(_) => None,
        }
    })
    .await
    .ok()
    .flatten()
}

#[derive(Clone)]
struct FirstStream {
    host: Arc<str>,
    port: u16,
    routes: Option<Arc<Routes>>,
    onion_load: Option<Arc<Load>>,
    claim: Arc<std::sync::Mutex<Option<oneshot::Sender<Delivery>>>>,
    // At most one extra attempt across all subsequent onion connections
    // on this lease, even when many images fail together.
    onion_retry: Arc<AtomicBool>,
}

impl FirstStream {
    fn onion_budget(&self, name: &str, port: u16) -> Option<&AtomicBool> {
        (self.port == port && self.host.ends_with(".onion") && self.host.eq_ignore_ascii_case(name))
            .then_some(self.onion_retry.as_ref())
    }

    fn take(&self, name: &str, port: u16) -> Option<oneshot::Receiver<Option<Opened>>> {
        if self.port != port || !self.host.eq_ignore_ascii_case(name) {
            return None;
        }
        let sender = self.claim.lock().ok()?.take()?;
        let (tx, rx) = oneshot::channel();
        sender.send(tx).ok()?;
        Some(rx)
    }
}

async fn dial(c: &Client, proxy: &Proxy, name: &str, port: u16) -> Option<arti_client::DataStream> {
    timeout(LIMIT, async {
        if proxy.optimistic_https(name, port) {
            let mut prefs = arti_client::StreamPrefs::new();
            prefs.optimistic();
            c.connect_with_prefs((name, port), &prefs).await
        } else {
            c.connect((name, port)).await
        }
    })
    .await
    .ok()?
    .ok()
}

// Only the initial, explicitly requested onion service can retry a failed
// rendezvous. Authentication, protocol errors and unavailable services stop.
fn retryable(kind: arti_client::ErrorKind, initial_onion: bool) -> bool {
    use arti_client::ErrorKind::*;
    matches!(
        kind,
        TorNetworkTimeout
            | RemoteNetworkTimeout
            | ExitTimeout
            | CircuitCollapse
            | RemoteHostResolutionFailed
    ) || (initial_onion && kind == OnionServiceConnectionFailed)
}

// Both attempts share one deadline, isolation group and exact destination.
// No browser data is available here. Reserve time for recovery if the first
// onion rendezvous or HTTPS setup hangs without producing an error.
async fn bounded_dial<T, F>(
    retry: &AtomicBool,
    initial_onion: bool,
    connect: impl FnMut() -> F,
) -> Option<T>
where
    F: std::future::Future<Output = std::result::Result<T, arti_client::ErrorKind>>,
{
    let first = initial_onion.then_some(FIRST_ONION);
    timed_dial(retry, first, initial_onion, LIMIT, connect).await
}

async fn timed_dial<T, F>(
    retry: &AtomicBool,
    first: Option<Duration>,
    initial_onion: bool,
    budget: Duration,
    mut connect: impl FnMut() -> F,
) -> Option<T>
where
    F: std::future::Future<Output = std::result::Result<T, arti_client::ErrorKind>>,
{
    timeout(budget, async {
        let result = match first {
            Some(limit) => timeout(limit, connect())
                .await
                .unwrap_or(Err(arti_client::ErrorKind::TorNetworkTimeout)),
            None => connect().await,
        };
        match result {
            Ok(stream) => Some(stream),
            Err(kind) if retryable(kind, initial_onion) && retry.swap(false, Ordering::Relaxed) => {
                connect().await.ok()
            }
            Err(_) => None,
        }
    })
    .await
    .ok()
    .flatten()
}

async fn first_dial(
    group: &Client,
    routes: Option<&Routes>,
    host: &str,
    port: u16,
    optimistic: bool,
) -> Option<Opened> {
    use arti_client::HasKind;
    if let Some(routes) = routes {
        return routes.dial(host, optimistic).await;
    }
    let mut prefs = arti_client::StreamPrefs::new();
    if optimistic {
        prefs.optimistic();
    }
    let retry = AtomicBool::new(true);
    let connect = || async {
        group
            .connect_with_prefs((host, port), &prefs)
            .await
            .map_err(|err| err.kind())
    };
    if optimistic {
        // Only the user-submitted first HTTPS stream. Cancel a stalled
        // circuit build before retrying, never duplicate the TLS handshake.
        timed_dial(&retry, Some(FIRST_HTTPS), false, LIMIT, connect).await
    } else {
        bounded_dial(&retry, host.ends_with(".onion"), connect).await
    }
    .map(|stream| (stream, 0))
}

async fn deliver(request: oneshot::Receiver<Delivery>, stream: Option<Opened>) {
    if let Ok(Ok(sender)) = timeout(Duration::from_secs(10), request).await {
        let _ = sender.send(stream);
    }
}

async fn prepare_first(
    tasks: &mut tokio::task::JoinSet<()>,
    group: &Client,
    global: Option<&Arc<Load>>,
    policy: &Proxy,
    owner: &mut tokio::net::UnixStream,
    changes: &mut watch::Receiver<Arc<Zone>>,
) -> Result<Option<FirstStream>> {
    let Proxy::Browser {
        host,
        first_port: Some(port),
        ..
    } = policy
    else {
        return Ok(None);
    };
    let (offer, wait) = oneshot::channel::<Delivery>();
    let routes = global.filter(|_| policy.adaptive()).map(|load| {
        Arc::new(Routes {
            // Arti shares its existing runtime and guards. Creating the second
            // isolation handle opens no connection until there is actual demand.
            clients: [group.clone(), group.isolated_client()],
            monitor: Monitor::new(load.clone()),
        })
    });
    if policy.optimistic_https(host, *port) {
        // For an explicitly opened public site, let WebKit start its process
        // and local SOCKS handshake while Arti builds this same site's route.
        // The first matching connection still waits for its exact ticket.
        // Dropping this lease aborts preparation and waiting sockets together.
        let (group, host, port) = (group.clone(), host.clone(), *port);
        let paths = routes.clone();
        tasks.spawn(async move {
            let stream = first_dial(&group, paths.as_deref(), &host, port, true).await;
            deliver(wait, stream).await;
        });
    } else {
        // Keep slow onion rendezvous and confirmed retries outside WebKit's
        // socket timeout. No account route may claim a prepared stream.
        let stream = tokio::select! {
            biased;
            _ = changes.changed() => anyhow::bail!("route changed"),
            _ = owner.read_u8() => anyhow::bail!("browser closed"),
            result = first_dial(group, routes.as_deref(), host, *port, false) => result,
        };
        if stream.is_none() {
            owner.write_all(b"E").await?;
            return Ok(None);
        }
        tasks.spawn(deliver(wait, stream));
    }
    owner.write_all(b"R").await?;
    Ok(Some(FirstStream {
        host: host.clone(),
        port: *port,
        routes,
        onion_load: global.filter(|_| host.ends_with(".onion")).cloned(),
        claim: Arc::new(std::sync::Mutex::new(Some(offer))),
        onion_retry: Arc::new(AtomicBool::new(true)),
    }))
}

pub(super) async fn browser(mut owner: tokio::net::UnixStream) -> Result<()> {
    let _permit = BROWSERS.try_acquire()?;
    let mut changes = ZONES.subscribe();
    let zone = changes.borrow_and_update().clone();
    let Some(client) = &zone.web else {
        anyhow::bail!("web disabled")
    };
    let policy = timeout(Duration::from_secs(2), async {
        let mut line = Vec::new();
        loop {
            let b = owner.read_u8().await?;
            if b == b'\n' {
                break;
            }
            ensure!(line.len() < 288);
            line.push(b);
        }
        browser_policy(&zone, std::str::from_utf8(&line)?)
    })
    .await??;
    let group = client.isolated_client();
    let listener = TcpListener::bind(("127.0.0.1", 0)).await?;
    let port = listener.local_addr()?.port();
    owner.write_all(format!("{port}\n").as_bytes()).await?;
    let mut streams = tokio::task::JoinSet::new();
    let first = prepare_first(
        &mut streams,
        &group,
        zone.global.as_ref(),
        &policy,
        &mut owner,
        &mut changes,
    )
    .await?;
    loop {
        tokio::select! {
            biased;
            _ = changes.changed() => break,
            _ = owner.read_u8() => break,
            _ = streams.join_next(), if !streams.is_empty() => (),
            incoming = listener.accept() => {
                let (socket, peer) = incoming?;
                if peer.ip().is_loopback() && streams.len() < 32 {
                    let client = group.clone();
                    let mode = policy.clone();
                    let ticket = first.clone();
                    streams.spawn(async move {
                        let _ = connect(client, socket, mode, ticket).await;
                    });
                }
            }
        }
    }
    // Dropping the JoinSet aborts pending connects and established copies.
    Ok(())
}

async fn connect(
    c: Client,
    mut s: TcpStream,
    proxy: Proxy,
    first: Option<FirstStream>,
) -> Result<()> {
    s.set_nodelay(true)?;
    let http = matches!(proxy, Proxy::Connect);
    let (name, port) = timeout(Duration::from_secs(8), async {
        if http {
            tunnel(&mut s).await
        } else {
            socks(&mut s).await
        }
    })
    .await??;
    ensure!(proxy.permits(&name, port));
    let ticket = first.as_ref();
    let routes = ticket.and_then(|t| t.routes.as_deref());
    let claimed = ticket.and_then(|t| t.take(&name, port));
    let initial = claimed.is_some();
    let remote = if let Some(rx) = claimed {
        rx.await.ok().flatten()
    } else if let Some(routes) = routes {
        ensure!(port == 443);
        routes
            .dial(&name, proxy.optimistic_https(&name, port))
            .await
    } else if let Some(budget) = ticket.and_then(|t| t.onion_budget(&name, port)) {
        use arti_client::HasKind;
        bounded_dial(budget, false, || async {
            c.connect((name.as_str(), port)).await.map_err(|e| e.kind())
        })
        .await
        .map(|stream| (stream, 0))
    } else {
        dial(&c, &proxy, &name, port)
            .await
            .map(|stream| (stream, 0))
    };
    let Some((stream, epoch)) = remote else {
        s.write_all(if http {
            b"HTTP/1.1 502 Bad Gateway\r\nConnection: close\r\n\r\n"
        } else {
            &[5, 4, 0, 1, 0, 0, 0, 0, 0, 0]
        })
        .await?;
        return Ok(());
    };
    s.write_all(if http {
        b"HTTP/1.1 200 Connection Established\r\n\r\n"
    } else {
        &[5, 0, 0, 1, 0, 0, 0, 0, 0, 0]
    })
    .await?;
    // A large first response can carry the document and multiplexed
    // resources. Drain ready data in larger batches, without ever waiting
    // for a full buffer. One first stream per lease, up to eight leases.
    // Global also batches the downlink for media and allowed subresources.
    let mut stream = stream.compat();
    if let Some(routes) = routes {
        routes
            .monitor
            .relay(epoch, &mut s, stream, PAGE_DOWNLINK)
            .await?;
    } else if let Some(load) = ticket.and_then(|t| t.onion_load.as_deref()) {
        load.relay_onion(&mut s, stream, PAGE_DOWNLINK).await?;
    } else if initial {
        tokio::io::copy_bidirectional_with_sizes(&mut s, &mut stream, 8192, PAGE_DOWNLINK).await?;
    } else {
        tokio::io::copy_bidirectional(&mut s, &mut stream).await?;
    }
    Ok(())
}

// A single IN A/AAAA question. Never forward the wire message, EDNS,
// search domains, PTR queries or client metadata to a resolver.
fn question(q: &[u8]) -> Option<(String, u16, usize)> {
    if q.len() < 17 || q[2] & 0xf8 != 0 || q[3] & 0x8f != 0 || q[4..10] != [0, 1, 0, 0, 0, 0] {
        return None;
    }
    let mut i = 12;
    let mut parts = Vec::new();
    loop {
        let len = usize::from(*q.get(i)?);
        i += 1;
        if len == 0 {
            break;
        }
        if len > 63 || i + len > 266 {
            return None;
        }
        let part = std::str::from_utf8(q.get(i..i + len)?).ok()?;
        if part.contains('.') {
            return None;
        }
        parts.push(part);
        i += len;
    }
    let kind = u16::from_be_bytes(q.get(i..i + 2)?.try_into().ok()?);
    if q.get(i + 2..i + 4)? != [0, 1] {
        return None;
    }
    Some((parts.join(".").to_ascii_lowercase(), kind, i + 4))
}
async fn dns(zone: &Zone, q: &[u8]) -> Option<Vec<u8>> {
    let (name, kind, end) = question(q)?;
    let mut r = q[..end].to_vec();
    r[2] = 0x80 | (q[2] & 1);
    r[3] = 0x80;
    r[6..12].fill(0);
    if name.ends_with(".mesh") {
        if !zone.names.contains(&name) {
            r[3] |= 3;
        } else if kind == 1 {
            r[7] = 1;
            r.extend_from_slice(&[0xc0, 12, 0, 1, 0, 1, 0, 0, 0, 0, 0, 4, 127, 0, 0, 1]);
        }
        return Some(r);
    }
    let Some(c) = &zone.resolver else {
        r[3] |= 5;
        return Some(r);
    };
    if !valid(&name) || name.ends_with(".onion") || !matches!(kind, 1 | 28) {
        r[3] |= 5;
        return Some(r);
    }
    let Ok(Ok(ips)) = timeout(Duration::from_secs(12), c.resolve(name.as_str())).await else {
        r[3] |= 2;
        return Some(r);
    };
    for ip in ips.into_iter().take(6) {
        let bytes = match (ip, kind) {
            (IpAddr::V4(a), 1) => a.octets().to_vec(),
            (IpAddr::V6(a), 28) => a.octets().to_vec(),
            _ => continue,
        };
        if r.len() + bytes.len() + 12 > 512 {
            break;
        }
        r.extend_from_slice(&[
            0xc0,
            12,
            0,
            kind as u8,
            0,
            1,
            0,
            0,
            0,
            30,
            0,
            bytes.len() as u8,
        ]);
        r.extend(bytes);
        r[7] += 1;
    }
    Some(r)
}
async fn tcp_dns(c: &Zone, mut s: TcpStream) -> Result<()> {
    let size = s.read_u16().await?;
    ensure!((17..=4096).contains(&size));
    let mut q = vec![0; size as usize];
    s.read_exact(&mut q).await?;
    if let Some(r) = dns(c, &q).await {
        s.write_u16(r.len() as u16).await?;
        s.write_all(&r).await?;
    }
    Ok(())
}
pub async fn run(online: bool, dnsport: u16, socksport: u16, httpport: u16) -> Result<()> {
    let local = "127.0.0.1";
    let udp = Arc::new(UdpSocket::bind((local, dnsport)).await?);
    for port in [socksport, httpport, dnsport] {
        if !online && port != dnsport {
            continue;
        }
        let listener = TcpListener::bind((local, port)).await?;
        tokio::spawn(async move {
            let slots = Arc::new(Semaphore::new(64));
            while let Ok((s, addr)) = listener.accept().await {
                if !addr.ip().is_loopback() {
                    continue;
                }
                let Ok(permit) = slots.clone().try_acquire_owned() else {
                    continue;
                };
                let mut changes = ZONES.subscribe();
                let zone = changes.borrow_and_update().clone();
                tokio::spawn(async move {
                    let _permit = permit;
                    tokio::select! {
                        biased;
                        _=changes.changed()=>(),
                        _=async {
                            if port==dnsport {
                                let _=timeout(LIMIT,tcp_dns(&zone,s)).await;
                            } else if let Some(g)=if port==httpport{&zone.tools}else{&zone.web} {
                                let mode = if port == httpport { Proxy::Connect } else { Proxy::Socks };
                                let _=connect(g.clone(),s,mode,None).await;
                            }
                        }=>()
                    }
                });
            }
        });
    }
    tokio::spawn(async move {
        let slots = Arc::new(Semaphore::new(24));
        let mut buf = [0; 4096];
        while let Ok((n, from)) = udp.recv_from(&mut buf).await {
            if !from.ip().is_loopback() {
                continue;
            }
            let Ok(permit) = slots.clone().try_acquire_owned() else {
                continue;
            };
            let (q, s) = (buf[..n].to_vec(), udp.clone());
            let mut changes = ZONES.subscribe();
            let zone = changes.borrow_and_update().clone();
            tokio::spawn(async move {
                let _permit = permit;
                tokio::select! {
                    biased;
                    _=changes.changed()=>(),
                    r=dns(&zone,&q)=>if let Some(r)=r{let _=s.send_to(&r,from).await;}
                }
            });
        }
    });
    Ok(())
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn tfc_allows_local_names_but_never_exit_routes() {
        assert!(allow_route("closed", true));
        for route in ["web", "global", "other"] {
            assert!(!allow_route(route, true));
            assert!(allow_route(route, false));
        }
    }
    #[test]
    fn adaptive_routes_require_public_browser_navigation() {
        let zone = Zone {
            generation: "now".into(),
            ..Zone::default()
        };
        for path in [
            "now strict example.org 443",
            "now scripts example.org 443 confirm",
        ] {
            assert!(browser_policy(&zone, path).unwrap().adaptive());
        }
        for path in [
            "now strict example.org",
            "now scripts example.org",
            "now scripts site.onion 443",
            "now strict site.onion 80",
            "now account agent.garrettstimpson.ca",
        ] {
            assert!(!browser_policy(&zone, path).unwrap().adaptive());
        }
        assert!(!Proxy::Connect.adaptive());
        assert!(!Proxy::Socks.adaptive());
    }

    #[tokio::test]
    async fn stalled_setup_is_dropped_before_switching_and_next_socket_follows() {
        let monitor = Monitor::new(Arc::default());
        let active = tokio::sync::Mutex::new(());
        let mut attempts = vec![];
        let result = adaptive_dial(&monitor, Duration::from_millis(15), |epoch, retry| {
            attempts.push((epoch, retry));
            let guard = active.try_lock().expect("no overlapping dials");
            async move {
                let _held = guard;
                if !retry {
                    std::future::pending::<()>().await;
                }
                Ok(37)
            }
        })
        .await;
        assert_eq!(attempts, [(0, false), (1, true)]);
        assert_eq!(result, Some((37, 1)));
        let next = adaptive_dial(&monitor, FIRST_HTTPS, |epoch, retry| {
            assert!(!retry);
            std::future::ready(Ok(epoch))
        })
        .await;
        assert_eq!(next, Some((1, 1)));
    }

    #[tokio::test]
    async fn parallel_resources_can_follow_one_failed_setup_without_more_switches() {
        let monitor = Monitor::new(Arc::default());
        let ready = tokio::sync::Barrier::new(6);
        let resource = || async {
            let mut attempts = Vec::new();
            let result = adaptive_dial(&monitor, FIRST_HTTPS, |epoch, retry| {
                attempts.push((epoch, retry));
                let ready = &ready;
                async move {
                    if retry {
                        return Ok(());
                    }
                    ready.wait().await;
                    Err(arti_client::ErrorKind::CircuitCollapse)
                }
            })
            .await;
            (result, attempts)
        };
        let (a, b, c, d, e, f) = tokio::join!(
            resource(),
            resource(),
            resource(),
            resource(),
            resource(),
            resource()
        );
        let group = [a, b, c, d, e, f];
        assert_eq!(
            group.iter().filter(|(result, _)| result.is_some()).count(),
            6
        );
        for (result, attempts) in group {
            assert_eq!(attempts, [(0, false), (1, true)]);
            assert_eq!(result, Some(((), 1)));
        }
        assert_eq!(monitor.current().0, 1);
    }

    #[tokio::test]
    async fn global_setup_respects_refusals_and_caps_transient_recovery() {
        use arti_client::ErrorKind::*;
        let monitor = Monitor::new(Arc::default());
        let mut attempts = vec![];
        for error in [RemoteConnectionRefused, CircuitCollapse, TorNetworkTimeout] {
            let result = adaptive_dial(&monitor, FIRST_HTTPS, |epoch, retry| {
                attempts.push((epoch, retry));
                std::future::ready(Err::<(), _>(error))
            })
            .await;
            assert!(result.is_none());
        }
        assert_eq!(attempts, [(0, false), (0, false), (1, true), (1, false)]);
    }

    #[tokio::test]
    async fn zone_is_scoped() {
        let query =
            b"\x00\x02\x01\x00\x00\x01\x00\x00\x00\x00\x00\x00\x04lamp\x04mesh\x00\x00\x01\x00\x01";
        let mut z = Zone::default();
        assert_eq!(dns(&z, query).await.unwrap()[3] & 15, 3);
        z.names.push("lamp.mesh".into());
        let r = dns(&z, query).await.unwrap();
        assert_eq!(&r[r.len() - 10..], &[0, 0, 0, 0, 0, 4, 127, 0, 0, 1]);
        assert!(!mesh("bad.name.mesh"));
        assert!(!mesh("-test.mesh"));
        assert!(mesh("desk-1.mesh"));
    }
    #[test]
    fn browser_paths_are_scoped() {
        let zone = Zone {
            generation: "current".into(),
            ..Zone::default()
        };
        for line in [
            "prior strict site.org",
            "current disabled site.org",
            "current strict private.mesh",
            "current strict site.org extra",
            "current scripts 127.0.0.1",
        ] {
            assert!(browser_policy(&zone, line).is_err());
        }
        let account = browser_policy(&zone, "current account agent.garrettstimpson.ca").unwrap();
        assert!(!account.optimistic_https("agent.garrettstimpson.ca", 443));
        for allowed in ["agent.garrettstimpson.ca", "challenges.cloudflare.com"] {
            assert!(account.permits(allowed, 443));
            assert!(!account.permits(allowed, 80));
        }
        for denied in [
            "dash.cloudflare.com",
            "challenges.cloudflare.com.evil.org",
            "example.org",
            "127.0.0.1",
            "api.garrettstimpson.ca",
        ] {
            assert!(!account.permits(denied, 443));
        }
        assert!(browser_policy(&zone, "current account example.org").is_err());
        assert!(browser_policy(&zone, "current account agent.garrettstimpson.ca 443").is_err());
        let dash = browser_policy(&zone, "current account dash.cloudflare.com").unwrap();
        assert!(dash.permits("api.cloudflare.com", 443));
        assert!(dash.permits("challenges.cloudflare.com", 443));
        assert!(!dash.permits("agent.garrettstimpson.ca", 443));
        assert!(!account.permits("api.cloudflare.com", 443));
        let strict = browser_policy(&zone, "current strict site.org").unwrap();
        assert!(strict.permits("SITE.ORG", 443));
        assert!(!strict.permits("tracker.org", 443));
        assert!(!strict.permits("site.org", 80));
        let scripts = browser_policy(&zone, "current scripts site.org").unwrap();
        assert!(scripts.permits("cdn.site.org", 443));
        for (name, port) in [
            ("site.org", 80),
            ("other.onion", 443),
            ("home.mesh", 443),
            ("127.0.0.1", 443),
            ("site.org", 8443),
        ] {
            assert!(!scripts.permits(name, port));
        }
        let onion = browser_policy(&zone, "current strict site.onion").unwrap();
        assert!(onion.permits("site.onion", 80));
        assert!(!onion.permits("other.onion", 80));
    }

    #[test]
    fn only_first_party_public_tls_has_an_early_handshake() {
        let zone = Zone {
            generation: "one".into(),
            ..Zone::default()
        };
        for policy in ["one strict example.org", "one scripts example.org"] {
            let p = browser_policy(&zone, policy).unwrap();
            assert!(p.optimistic_https("EXAMPLE.ORG", 443));
            assert!(!p.optimistic_https("other.org", 443));
            assert!(!p.optimistic_https("example.org", 80));
            let retry = browser_policy(&zone, &format!("{policy} 443 confirm")).unwrap();
            assert!(!retry.optimistic_https("example.org", 443));
            assert!(retry.permits("example.org", 443));
            assert_eq!(p.permits("other.org", 443), retry.permits("other.org", 443));
        }
        let onion = browser_policy(&zone, "one strict fixture.onion").unwrap();
        for port in [80, 443] {
            assert!(!onion.optimistic_https("fixture.onion", port));
        }
        assert!(!Proxy::Connect.optimistic_https("example.org", 443));
        assert!(!Proxy::Socks.optimistic_https("example.org", 443));
    }

    #[test]
    fn first_stream_is_exact_and_single_use() {
        let zone = Zone {
            generation: "now".into(),
            ..Zone::default()
        };
        for line in [
            "now strict test.org 80",
            "now scripts test.org 444",
            "now strict test.onion 80 extra",
            "now strict test.onion 443 confirm",
            "now strict test.org confirm",
            "now scripts test.org 443 confirm extra",
            "now account agent.garrettstimpson.ca 443 confirm",
        ] {
            assert!(browser_policy(&zone, line).is_err());
        }
        assert!(browser_policy(&zone, "now strict test.onion 80").is_ok());
        assert!(browser_policy(&zone, "now scripts test.org 443").is_ok());
        let (claim, _wait) = oneshot::channel();
        let ticket = FirstStream {
            host: Arc::from("test.org"),
            port: 443,
            routes: None,
            onion_load: None,
            claim: Arc::new(std::sync::Mutex::new(Some(claim))),
            onion_retry: Arc::new(AtomicBool::new(true)),
        };
        assert!(ticket.take("other.org", 443).is_none());
        assert!(ticket.take("test.org", 80).is_none());
        assert!(ticket.take("TEST.org", 443).is_some());
        assert!(ticket.clone().take("test.org", 443).is_none());
        assert!(ticket.onion_budget("test.org", 443).is_none());
        let onion = FirstStream {
            host: Arc::from("test.onion"),
            ..ticket
        };
        assert!(onion.onion_budget("sub.test.onion", 443).is_none());
        assert!(onion.onion_budget("test.onion", 80).is_none());
        let other = onion.clone();
        let retry = other.onion_budget("TEST.ONION", 443).unwrap();
        assert!(retry.swap(false, Ordering::Relaxed));
        assert!(!onion
            .onion_budget("test.onion", 443)
            .unwrap()
            .load(Ordering::Relaxed));
    }

    #[tokio::test]
    async fn initial_copy_delivers_partial_text_before_end_of_stream() {
        let (mut browser, mut local) = tokio::io::duplex(2048);
        let (mut server, mut remote) = tokio::io::duplex(2048);
        let copy = tokio::spawn(async move {
            tokio::io::copy_bidirectional_with_sizes(&mut local, &mut remote, 8192, PAGE_DOWNLINK)
                .await
                .unwrap()
        });
        timeout(Duration::from_secs(2), async {
            server.write_all(b"first").await.unwrap();
            let mut data = [0; 5];
            browser.read_exact(&mut data).await.unwrap();
            assert_eq!(&data, b"first");
            browser.write_all(b"next!").await.unwrap();
            server.read_exact(&mut data).await.unwrap();
            assert_eq!(&data, b"next!");
            browser.shutdown().await.unwrap();
            server.shutdown().await.unwrap();
            assert_eq!(copy.await.unwrap(), (5, 5));
        })
        .await
        .unwrap();
    }

    #[tokio::test]
    async fn stalled_rendezvous_releases_first_attempt_before_retry() {
        use std::sync::atomic::AtomicUsize;
        let active = AtomicUsize::new(0);
        struct Attempt<'a>(&'a AtomicUsize);
        impl Drop for Attempt<'_> {
            fn drop(&mut self) {
                self.0.fetch_sub(1, Ordering::Relaxed);
            }
        }
        let retry = AtomicBool::new(true);
        let mut count = 0;
        let got = timed_dial(
            &retry,
            Some(Duration::from_millis(5)),
            true,
            Duration::from_secs(1),
            || {
                assert_eq!(active.fetch_add(1, Ordering::Relaxed), 0);
                let guard = Attempt(&active);
                count += 1;
                let attempt = count;
                async move {
                    let _guard = guard;
                    if attempt == 1 {
                        std::future::pending().await
                    } else {
                        Ok(23)
                    }
                }
            },
        )
        .await;
        assert_eq!(got, Some(23));
        assert_eq!(count, 2);
        assert_eq!(active.load(Ordering::Relaxed), 0);
        assert!(!retry.load(Ordering::Relaxed));
        let expired = timed_dial::<u8, _>(
            &retry,
            None,
            false,
            Duration::from_millis(5),
            std::future::pending,
        )
        .await;
        assert_eq!(expired, None);
    }

    #[tokio::test]
    async fn early_tls_deadline_preserves_onion_retry_boundary() {
        let retry = AtomicBool::new(true);
        let got = timed_dial::<u8, _>(
            &retry,
            Some(Duration::from_millis(5)),
            false,
            Duration::from_secs(1),
            || std::future::ready(Err(arti_client::ErrorKind::OnionServiceConnectionFailed)),
        )
        .await;
        assert_eq!(got, None);
        assert!(retry.load(Ordering::Relaxed));
    }

    #[tokio::test]
    async fn stalled_browser_never_receives_a_second_first_stream() {
        let (offer, wait) = oneshot::channel::<Delivery>();
        let ticket = FirstStream {
            host: Arc::from("example.org"),
            port: 443,
            routes: None,
            onion_load: None,
            claim: Arc::new(std::sync::Mutex::new(Some(offer))),
            onion_retry: Arc::new(AtomicBool::new(true)),
        };
        let receiver = ticket.take("example.org", 443).unwrap();
        assert!(ticket.take("example.org", 443).is_none());
        deliver(wait, None).await;
        assert!(receiver.await.unwrap().is_none());
    }

    #[tokio::test]
    async fn retry_transient_setup_once_before_handoff() {
        use arti_client::ErrorKind::*;
        for kind in [
            TorNetworkTimeout,
            ExitTimeout,
            RemoteNetworkTimeout,
            CircuitCollapse,
            RemoteHostResolutionFailed,
        ] {
            for second in [Ok(17), Err(kind)] {
                let mut calls = [Err(kind), second].into_iter();
                let result = bounded_dial(&AtomicBool::new(true), false, || {
                    std::future::ready(calls.next().unwrap())
                })
                .await;
                assert_eq!(result, second.ok());
                assert_eq!(calls.len(), 0);
            }
        }
        let mut initial = [Err(OnionServiceConnectionFailed), Ok(7)].into_iter();
        let got = bounded_dial(&AtomicBool::new(true), true, || {
            std::future::ready(initial.next().unwrap())
        })
        .await;
        assert_eq!(got, Some(7));
        for kind in [
            OnionServiceWrongClientAuth,
            OnionServiceMissingClientAuth,
            OnionServiceNotFound,
            OnionServiceNotRunning,
            OnionServiceProtocolViolation,
            RemoteConnectionRefused,
            ExitPolicyRejected,
        ] {
            assert!(!retryable(kind, true));
        }
        let mut used = [Err::<i32, _>(CircuitCollapse)].into_iter();
        let got = bounded_dial(&AtomicBool::new(false), false, || {
            std::future::ready(used.next().unwrap())
        })
        .await;
        assert_eq!(got, None);
        for result in [
            Ok(42),
            Err(RemoteHostNotFound),
            Err(RemoteConnectionRefused),
            Err(ExitPolicyRejected),
            Err(OnionServiceConnectionFailed),
            Err(OnionServiceWrongClientAuth),
            Err(OnionServiceNotFound),
            Err(OnionServiceProtocolViolation),
        ] {
            let mut calls = [result].into_iter();
            let got = bounded_dial(&AtomicBool::new(true), false, || {
                std::future::ready(calls.next().unwrap())
            })
            .await;
            assert_eq!(got, result.ok());
        }
    }

    #[tokio::test]
    async fn closed_zone_rejects_browser() {
        let (s, mut owner) = tokio::net::UnixStream::pair().unwrap();
        assert!(browser(s).await.is_err());
        assert!(owner.read_u8().await.is_err());
    }

    #[test]
    fn restrict_names_and_dns_grammar() {
        for s in [
            "127.0.0.1",
            "fixture.MESH.",
            "home.mesh",
            "a.local",
            "x.lan",
            "mesh",
            "localhost",
            "x.\ncom",
            "a..com",
            "a.arpa",
            "name.internal",
        ] {
            assert!(!valid(s));
        }
        let q=b"\x00\x02\x01\x00\x00\x01\x00\x00\x00\x00\x00\x00\x07example\x03org\x00\x00\x01\x00\x01";
        assert_eq!(question(q), Some(("example.org".into(), 1, q.len())));
        for n in 0..q.len() {
            assert!(question(&q[..n]).is_none());
        }
        let mut bad = q.to_vec();
        bad[12] = 192;
        assert!(question(&bad).is_none());
    }
}
