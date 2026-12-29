//! Opt-in, loopback-only HTTP/1 reader for a single explicit mesh destination.
//! A local socket owns its upstream HTTP connection and RAM cache. Neither is
//! ever shared with another connection, even if two listeners target the same site.
//! Ordinary forwards, TLS and relays do not run this code.

use crate::{forward::Forwarder, Addr};
use http_body_util::{combinators::UnsyncBoxBody, BodyExt, Empty, Full};
use hyper::{
    body::{Bytes, Incoming},
    client::conn::http1 as client,
    header::{HeaderMap, HeaderName, HeaderValue},
    server::conn::http1 as server,
    service::service_fn,
    Method, Request, Response, StatusCode, Version,
};
use hyper_util::rt::{TokioIo, TokioTimer};
use std::{
    collections::VecDeque,
    convert::Infallible,
    io,
    net::{Ipv4Addr, SocketAddr},
    sync::Arc,
    time::{Duration, Instant, SystemTime},
};
use tokio::{
    net::{TcpListener, TcpStream},
    sync::{Mutex, Semaphore},
    time::timeout,
};

const MAX_ITEM: usize = 256 * 1024;
const MAX_BYTES: usize = 1024 * 1024;
const MAX_ITEMS: usize = 32;
const MAX_HEADERS: usize = 32 * 1024;
const DEADLINE: Duration = Duration::from_secs(60);
type Body = UnsyncBoxBody<Bytes, hyper::Error>;
type Sender = client::SendRequest<Empty<Bytes>>;
type Key = [u8; 32];

fn full(data: Bytes) -> Body {
    Full::new(data)
        .map_err(|never| match never {})
        .boxed_unsync()
}
fn failure(status: StatusCode) -> Response<Body> {
    Response::builder()
        .status(status)
        .header("cache-control", "no-store")
        .header("connection", "close")
        .body(full(Bytes::new()))
        .unwrap()
}
fn single<'a>(headers: &'a HeaderMap, name: &str) -> Option<&'a str> {
    let mut i = headers.get_all(name).iter();
    let s = i.next()?.to_str().ok()?;
    i.next().is_none().then_some(s)
}

fn acceptable<B>(req: &Request<B>, authority: &str) -> bool {
    let headers = req.headers();
    matches!(*req.method(), Method::GET | Method::HEAD)
        && req.version() == Version::HTTP_11
        && req.uri().scheme().is_none()
        && req.uri().authority().is_none()
        && req.uri().path().starts_with('/')
        && !req.uri().path().starts_with("//")
        && !req.uri().path().contains('\\')
        && single(headers, "host") == Some(authority)
        && (!headers.contains_key("sec-fetch-site")
            || matches!(
                single(headers, "sec-fetch-site"),
                Some("same-origin" | "none")
            ))
        && (!headers.contains_key("origin")
            || single(headers, "origin") == Some(format!("http://{authority}").as_str()))
        && ![
            "upgrade",
            "transfer-encoding",
            "expect",
            "proxy-authorization",
            "trailer",
            "te",
        ]
        .iter()
        .any(|k| headers.contains_key(*k))
        && (!headers.contains_key("content-length")
            || single(headers, "content-length") == Some("0"))
        && headers.get_all("connection").iter().all(|v| {
            v.to_str().is_ok_and(|s| {
                s.eq_ignore_ascii_case("keep-alive") || s.eq_ignore_ascii_case("close")
            })
        })
}

// An allow-list makes unknown authorization and conditional request headers
// uncacheable. Only a digest of the origin-form path and negotiation fields is kept.
fn key<B>(req: &Request<B>) -> Option<Key> {
    if req.method() != Method::GET || req.uri().query().is_some() || req.uri().path().len() > 2048 {
        return None;
    }
    let mut hash = blake3::Hasher::new();
    hash.update(req.uri().path().as_bytes());
    for (name, value) in req.headers() {
        match name.as_str() {
            "host" | "connection" | "referer" => continue,
            "accept"
            | "accept-encoding"
            | "accept-language"
            | "user-agent"
            | "priority"
            | "sec-fetch-dest"
            | "sec-fetch-mode"
            | "sec-fetch-site"
            | "sec-ch-ua"
            | "sec-ch-ua-mobile"
            | "sec-ch-ua-platform"
            | "sec-ch-ua-platform-version"
            | "upgrade-insecure-requests" => {}
            _ => return None,
        }
        hash.update(&[0]);
        hash.update(name.as_str().as_bytes());
        hash.update(&[0]);
        hash.update(value.as_bytes());
    }
    Some(*hash.finalize().as_bytes())
}
fn number(s: &str) -> Option<u64> {
    if s.is_empty() || !s.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    s.parse().ok()
}

fn freshness(headers: &HeaderMap, delay: Duration) -> Option<(usize, Duration, Duration)> {
    if [
        "set-cookie",
        "set-cookie2",
        "vary",
        "content-range",
        "www-authenticate",
        "proxy-authenticate",
        "authentication-info",
        "proxy-authentication-info",
        "pragma",
        "trailer",
        "transfer-encoding",
        "clear-site-data",
        "location",
        "refresh",
        "upgrade",
        "content-disposition",
    ]
    .iter()
    .any(|k| headers.contains_key(*k))
    {
        return None;
    }
    let kind = single(headers, "content-type")?
        .split(';')
        .next()?
        .trim()
        .to_ascii_lowercase();
    if !matches!(
        kind.as_str(),
        "image/png"
            | "image/jpeg"
            | "image/webp"
            | "image/avif"
            | "image/gif"
            | "text/css"
            | "application/javascript"
            | "text/javascript"
            | "font/woff"
            | "font/woff2"
    ) {
        return None;
    }
    let length = usize::try_from(number(single(headers, "content-length")?)?).ok()?;
    if length == 0 || length > MAX_ITEM {
        return None;
    }
    let mut public = false;
    let mut age = None;
    for item in single(headers, "cache-control")?.split(',') {
        let d = item.trim().to_ascii_lowercase();
        match d.as_str() {
            "public" if !public => public = true,
            "immutable" => {}
            _ if d.starts_with("max-age=") && age.is_none() => age = Some(number(&d[8..])?),
            _ => return None,
        }
    }
    if !public {
        return None;
    }
    let ttl = Duration::from_secs(age?.min(300));
    let age = if headers.contains_key("age") {
        number(single(headers, "age")?)?
    } else {
        0
    };
    let date = httpdate::parse_http_date(single(headers, "date")?).ok()?;
    let apparent = SystemTime::now().duration_since(date).unwrap_or_default();
    let current = apparent.max(Duration::from_secs(age).checked_add(delay)?);
    (current < ttl).then_some((length, current, ttl))
}
fn strip(headers: &mut HeaderMap) {
    let named: Vec<_> = headers
        .get_all("connection")
        .iter()
        .filter_map(|v| v.to_str().ok())
        .flat_map(|s| s.split(','))
        .filter_map(|s| HeaderName::from_bytes(s.trim().as_bytes()).ok())
        .collect();
    for name in named {
        headers.remove(name);
    }
    for name in [
        "connection",
        "proxy-connection",
        "keep-alive",
        "proxy-authorization",
        "proxy-authenticate",
        "te",
        "trailer",
        "transfer-encoding",
        "upgrade",
    ] {
        headers.remove(name);
    }
}

struct Item {
    key: Key,
    headers: HeaderMap,
    data: Bytes,
    at: Instant,
    age: Duration,
    ttl: Duration,
    size: usize,
}
impl Item {
    fn age(&self) -> Duration {
        self.age.saturating_add(self.at.elapsed())
    }
}
#[derive(Default)]
struct Cache {
    items: VecDeque<Item>,
    bytes: usize,
}
impl Cache {
    fn evict(&mut self, key: Option<Key>) {
        self.items.retain(|entry| {
            if Some(entry.key) == key || entry.age() >= entry.ttl {
                self.bytes -= entry.size;
                false
            } else {
                true
            }
        });
    }
    fn get(&mut self, key: Key) -> Option<Response<Body>> {
        self.evict(None);
        let pos = self.items.iter().position(|i| i.key == key)?;
        let item = self.items.remove(pos)?;
        let mut resp = Response::new(full(item.data.clone()));
        *resp.headers_mut() = item.headers.clone();
        resp.headers_mut()
            .insert("age", HeaderValue::from(item.age().as_secs()));
        self.items.push_back(item);
        Some(resp)
    }
    fn put(
        &mut self,
        key: Key,
        headers: HeaderMap,
        data: Bytes,
        at: Instant,
        age: Duration,
        ttl: Duration,
    ) {
        self.evict(Some(key));
        let size = data.len()
            + headers
                .iter()
                .map(|(n, v)| n.as_str().len() + v.len())
                .sum::<usize>();
        if size > MAX_BYTES || data.len() > MAX_ITEM || age.saturating_add(at.elapsed()) >= ttl {
            return;
        }
        while self.items.len() >= MAX_ITEMS || self.bytes + size > MAX_BYTES {
            let Some(old) = self.items.pop_front() else {
                return;
            };
            self.bytes -= old.size;
        }
        self.bytes += size;
        self.items.push_back(Item {
            key,
            headers,
            data,
            at,
            age,
            ttl,
            size,
        });
    }
}

#[derive(Clone)]
struct Target {
    fwd: Arc<Forwarder>,
    peer: Addr,
    port: u16,
    authority: String,
}
impl Target {
    async fn connect(&self) -> anyhow::Result<Sender> {
        let this = self.clone();
        let socket = tokio::task::spawn_blocking(move || this.fwd.web_stream(this.peer, this.port))
            .await??;
        let io = TokioIo::new(TcpStream::from_std(socket)?);
        let (sender, conn) = client::Builder::new()
            .max_buf_size(MAX_HEADERS)
            .handshake(io)
            .await?;
        tokio::spawn(async move {
            let _ = conn.await;
        });
        Ok(sender)
    }
}

#[derive(Default)]
struct Session {
    cache: Cache,
    upstream: Option<Sender>,
    completed: Option<tokio::sync::oneshot::Receiver<Item>>,
}
impl Session {
    async fn serve(
        &mut self,
        target: &Target,
        mut req: Request<Incoming>,
    ) -> anyhow::Result<Response<Body>> {
        if !acceptable(&req, &target.authority) {
            return Ok(failure(StatusCode::BAD_REQUEST));
        }
        // Only complete responses can reach the next request. An interrupted
        // response drops its sender, and pipelining never waits on a cache fill.
        if let Some(mut completed) = self.completed.take() {
            if let Ok(i) = completed.try_recv() {
                self.cache.put(i.key, i.headers, i.data, i.at, i.age, i.ttl);
            }
        }
        let candidate = key(&req);
        if let Some(k) = candidate {
            if let Some(hit) = self.cache.get(k) {
                return Ok(hit);
            }
        } else if ["cookie", "authorization", "cache-control", "pragma"]
            .iter()
            .any(|h| req.headers().contains_key(*h))
        {
            self.cache = Cache::default();
        }
        strip(req.headers_mut());
        let (parts, _) = req.into_parts();
        let request = Request::from_parts(parts, Empty::<Bytes>::new());
        // Reuse only this browser socket's authenticated forward. Reconnect
        // before sending if the origin closed. Do not replay a sent request.
        let mut sender = match self.upstream.take() {
            Some(mut s) if !s.is_closed() => {
                if s.ready().await.is_ok() {
                    s
                } else {
                    target.connect().await?
                }
            }
            _ => target.connect().await?,
        };
        let start = Instant::now();
        let res = sender.send_request(request).await?;
        let received = Instant::now();
        self.upstream = Some(sender);
        if res.status().is_informational()
            || !res.headers().get_all("connection").iter().all(|v| {
                v.to_str().is_ok_and(|s| {
                    s.split(',').all(|name| {
                        name.trim().eq_ignore_ascii_case("close")
                            || name.trim().eq_ignore_ascii_case("keep-alive")
                    })
                })
            })
        {
            return Ok(failure(StatusCode::BAD_GATEWAY));
        }
        let (mut parts, body) = res.into_parts();
        if parts.headers.contains_key("set-cookie") || parts.headers.contains_key("clear-site-data")
        {
            self.cache = Cache::default();
        }
        let policy = if parts.status == StatusCode::OK {
            candidate.and_then(|k| {
                freshness(&parts.headers, received.duration_since(start)).map(|p| (k, p))
            })
        } else {
            None
        };
        strip(&mut parts.headers);
        // Keep forwarding every chunk as it arrives, including the first one.
        // Copy only eligible public assets, bounded by their declared length.
        if let Some((k, (len, age, ttl))) = policy {
            let (tx, rx) = tokio::sync::oneshot::channel();
            self.completed = Some(rx);
            let mut capture = Some((tx, parts.headers.clone(), Vec::with_capacity(len)));
            let stream = body.map_frame(move |frame| {
                if let (Some((tx, headers, mut bytes)), Some(chunk)) =
                    (capture.take(), frame.data_ref())
                {
                    if chunk.len() <= len - bytes.len() {
                        bytes.extend_from_slice(chunk);
                        if bytes.len() == len {
                            let _ = tx.send(Item {
                                key: k,
                                headers,
                                data: bytes.into(),
                                at: received,
                                age,
                                ttl,
                                size: 0,
                            });
                        } else {
                            capture = Some((tx, headers, bytes));
                        }
                    }
                }
                frame
            });
            Ok(Response::from_parts(parts, stream.boxed_unsync()))
        } else {
            Ok(Response::from_parts(parts, body.boxed_unsync()))
        }
    }
}

pub(crate) fn listen(
    fwd: Arc<Forwarder>,
    local: u16,
    peer: Addr,
    port: u16,
) -> io::Result<SocketAddr> {
    let std_listener = std::net::TcpListener::bind((Ipv4Addr::LOCALHOST, local))?;
    let addr = std_listener.local_addr()?;
    std_listener.set_nonblocking(true)?;
    let listener = TcpListener::from_std(std_listener)?;
    let warm = fwd.clone();
    tokio::task::spawn_blocking(move || warm.warm(peer));
    let target = Target {
        fwd,
        peer,
        port,
        authority: addr.to_string(),
    };
    tokio::spawn(async move {
        let slots = Arc::new(Semaphore::new(32));
        while let Ok((socket, _)) = listener.accept().await {
            let Ok(permit) = slots.clone().try_acquire_owned() else {
                continue;
            };
            let target = target.clone();
            tokio::spawn(async move {
                let _permit = permit;
                let _ = socket.set_nodelay(true);
                let session = Arc::new(Mutex::new(Session::default()));
                let service = service_fn(move |req| {
                    let target = target.clone();
                    let state = session.clone();
                    async move {
                        let mut state = state.lock().await;
                        let response = match timeout(DEADLINE, state.serve(&target, req)).await {
                            Ok(Ok(res)) => res,
                            Ok(Err(_)) => failure(StatusCode::BAD_GATEWAY),
                            Err(_) => failure(StatusCode::GATEWAY_TIMEOUT),
                        };
                        Ok::<_, Infallible>(response)
                    }
                });
                let _ = server::Builder::new()
                    .timer(TokioTimer::new())
                    .header_read_timeout(Duration::from_secs(60))
                    .max_buf_size(MAX_HEADERS)
                    .serve_connection(TokioIo::new(socket), service)
                    .await;
            });
        }
    });
    Ok(addr)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::atomic::{AtomicUsize, Ordering};

    fn public() -> HeaderMap {
        let mut h = HeaderMap::new();
        h.insert(
            "date",
            httpdate::fmt_http_date(SystemTime::now()).parse().unwrap(),
        );
        h.insert("content-type", "text/css".parse().unwrap());
        h.insert("content-length", "4".parse().unwrap());
        h.insert("cache-control", "public, max-age=60".parse().unwrap());
        h
    }

    fn asset() -> Request<()> {
        Request::get("/styles.css")
            .header("host", "127.0.0.1:8000")
            .body(())
            .unwrap()
    }

    #[test]
    fn cache_requires_public_complete_fresh_static_assets() {
        let h = public();
        assert!(freshness(&h, Duration::ZERO).is_some());
        for (k, v) in [
            ("cache-control", "max-age=60"),
            ("cache-control", "public"),
            ("cache-control", "public, max-age=0"),
            ("cache-control", "public, private, max-age=60"),
            ("cache-control", "public, no-cache, max-age=60"),
            ("cache-control", "public, no-store, max-age=60"),
            ("cache-control", "public, max-age=20, max-age=90"),
            ("cache-control", "public, max-age=x"),
            ("age", "60"),
            ("age", "xxx"),
            ("content-range", "bytes 0-3/10"),
            ("vary", "Accept-Encoding"),
            ("set-cookie", "test=secret"),
            ("www-authenticate", "Basic"),
            ("content-type", "text/html"),
            ("content-length", "262145"),
            ("transfer-encoding", "chunked"),
            ("date", "invalid"),
        ] {
            let mut candidate = h.clone();
            candidate.insert(k, v.parse().unwrap());
            assert!(freshness(&candidate, Duration::ZERO).is_none(), "{k} {v}");
        }
        let mut duplicate = h.clone();
        duplicate.append("cache-control", "no-store".parse().unwrap());
        assert!(freshness(&duplicate, Duration::ZERO).is_none());
        let mut old = h;
        old.insert(
            "date",
            httpdate::fmt_http_date(SystemTime::now() - Duration::from_secs(90))
                .parse()
                .unwrap(),
        );
        assert!(freshness(&old, Duration::ZERO).is_none());
    }

    #[test]
    fn credentials_queries_ranges_and_unknown_headers_never_use_the_cache() {
        let original = key(&asset()).unwrap();
        for h in [
            "cookie",
            "authorization",
            "proxy-authorization",
            "range",
            "if-none-match",
            "cache-control",
            "pragma",
            "x-secret",
            "origin",
        ] {
            let mut r = asset();
            r.headers_mut().insert(h, "x".parse().unwrap());
            assert!(key(&r).is_none(), "{h}");
        }
        let r = Request::get("/styles.css?token=private").body(()).unwrap();
        assert!(key(&r).is_none());
        let mut alternative = asset();
        alternative
            .headers_mut()
            .insert("accept-encoding", "gzip".parse().unwrap());
        assert_ne!(key(&alternative).unwrap(), original);
    }

    #[test]
    fn web_mode_is_never_an_open_proxy_or_a_request_tunnel() {
        let a = "127.0.0.1:8000";
        assert!(acceptable(&asset(), a));
        assert!(!acceptable(&asset(), "127.0.0.1:9999"));
        for (h, v) in [
            ("sec-fetch-site", "cross-site"),
            ("origin", "http://example.invalid"),
        ] {
            let mut r = asset();
            r.headers_mut().append(h, v.parse().unwrap());
            assert!(!acceptable(&r, a));
        }
        for (method, path) in [
            ("POST", "/"),
            ("CONNECT", "localhost:80"),
            ("GET", "http://example.invalid/"),
            ("GET", "//example.invalid"),
        ] {
            let r = Request::builder()
                .method(method)
                .uri(path)
                .header("host", a)
                .body(())
                .unwrap();
            assert!(!acceptable(&r, a))
        }
        for (name, v) in [
            ("host", a),
            ("connection", "upgrade"),
            ("upgrade", "websocket"),
            ("content-length", "5"),
            ("transfer-encoding", "chunked"),
        ] {
            let mut r = asset();
            r.headers_mut().append(name, v.parse().unwrap());
            assert!(!acceptable(&r, a));
        }
    }

    #[test]
    fn expiry_and_lru_bound_both_bytes_and_count() {
        let mut c = Cache::default();
        for i in 0..40 {
            c.put(
                [i; 32],
                public(),
                Bytes::from_static(b"test"),
                Instant::now(),
                Duration::ZERO,
                Duration::from_secs(50),
            );
        }
        assert_eq!(c.items.len(), 32);
        assert!(c.get([0; 32]).is_none());
        assert!(c.get([39; 32]).is_some());
        c.items.back_mut().unwrap().at -= Duration::from_secs(51);
        assert!(c.get([39; 32]).is_none());
        for i in 0..6 {
            c.put(
                [i; 32],
                public(),
                Bytes::from(vec![0; MAX_ITEM]),
                Instant::now(),
                Duration::ZERO,
                Duration::from_secs(60),
            );
        }
        assert!(c.bytes <= MAX_BYTES);
        assert!(c.items.len() < 5);
    }

    #[tokio::test(flavor = "multi_thread", worker_threads = 2)]
    async fn reuse_and_cache_are_scoped_to_one_browser_connection() {
        use crate::{
            identity::Identity,
            node::{connect_nodes, Delivery, MeshNode},
        };
        use tokio::io::{AsyncBufReadExt, AsyncWriteExt, BufReader};
        let (a, rx) = MeshNode::new(Identity::from_seed([74; 32]), Delivery::Local);
        let (b, ry) = MeshNode::new(Identity::from_seed([75; 32]), Delivery::Local);
        connect_nodes(&a, &b).unwrap();
        let service = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let port = service.local_addr().unwrap().port();
        let calls = Arc::new(AtomicUsize::new(0));
        let sockets = Arc::new(AtomicUsize::new(0));
        let (hits, connects) = (calls.clone(), sockets.clone());
        tokio::spawn(async move {
            while let Ok((sock, _)) = service.accept().await {
                connects.fetch_add(1, Ordering::SeqCst);
                let hits = hits.clone();
                tokio::spawn(async move {
                    let mut reader = BufReader::new(sock);
                    loop {
                        let mut msg = String::new();
                        while !msg.ends_with("\r\n\r\n") {
                            if reader.read_line(&mut msg).await.unwrap_or(0) == 0 {
                                return;
                            }
                        }
                        let count = hits.fetch_add(1, Ordering::SeqCst);
                        let policy = if msg.starts_with("GET /live ") {
                            "private, no-store"
                        } else {
                            "public, max-age=120"
                        };
                        let date = httpdate::fmt_http_date(SystemTime::now());
                        let response=format!("HTTP/1.1 200 OK\r\nContent-Length: 1\r\nContent-Type: text/css\r\nDate: {date}\r\nCache-Control: {policy}\r\n\r\n{count}");
                        reader
                            .get_mut()
                            .write_all(response.as_bytes())
                            .await
                            .unwrap();
                    }
                });
            }
        });
        let fwd = Forwarder::new(a, vec![]);
        fwd.run(rx);
        Forwarder::new(b.clone(), vec![port]).run(ry);
        let local = listen(fwd, 0, b.addr(), port).unwrap();
        async fn browser(a: SocketAddr) -> Sender {
            let io = TokioIo::new(TcpStream::connect(a).await.unwrap());
            let (sender, c) = client::handshake(io).await.unwrap();
            tokio::spawn(c);
            sender
        }
        async fn get(s: &mut Sender, addr: SocketAddr, url: &str) -> Bytes {
            let req = Request::get(url)
                .header("host", addr.to_string())
                .body(Empty::new())
                .unwrap();
            let res = s.send_request(req).await.unwrap();
            assert_eq!(res.status(), 200);
            res.into_body().collect().await.unwrap().to_bytes()
        }
        timeout(Duration::from_secs(18), async {
            let mut first = browser(local).await;
            assert_eq!(get(&mut first, local, "/a.css").await, "0");
            assert_eq!(get(&mut first, local, "/a.css").await, "0");
            assert_eq!(get(&mut first, local, "/live").await, "1");
            assert_eq!(get(&mut first, local, "/live").await, "2");
            assert_eq!(sockets.load(Ordering::SeqCst), 1);
            let mut other = browser(local).await;
            assert_eq!(get(&mut other, local, "/a.css").await, "3");
            assert_eq!(sockets.load(Ordering::SeqCst), 2);
            assert_eq!(calls.load(Ordering::SeqCst), 4);
        })
        .await
        .unwrap();
    }
}
