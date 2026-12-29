//! Loopback only. The browser, command tools, and resolver have separate
//! Arti isolation groups. No OS resolver or public peer receives a DNS query.
use super::{Client, Result};
use anyhow::ensure;
use std::{net::IpAddr, sync::Arc, time::Duration};
use tokio::{
    io::{AsyncReadExt, AsyncWriteExt},
    net::{TcpListener, TcpStream, UdpSocket},
    sync::Semaphore,
    time::timeout,
};
use tokio_util::compat::FuturesAsyncReadCompatExt;
const LIMIT: Duration = Duration::from_secs(45);

// One local portal owns the zone. Losing its socket revokes every route.
// Every switch drops in-flight streams and replaces all Arti isolation groups.
use std::sync::LazyLock;
use tokio::sync::watch;
#[derive(Default)]
struct Zone {
    names: Vec<String>,
    web: Option<Client>,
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
pub(super) async fn register(mut s: tokio::net::UnixStream, c: Option<Client>) -> Result<()> {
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
        let online = match entries.next() {
            Some("closed") => false,
            Some("web") if c.is_some() => true,
            _ => anyhow::bail!("bad zone"),
        };
        let names = entries.map(str::to_owned).collect::<Vec<_>>();
        ensure!(names.len() <= 25 && names.iter().all(|n| mesh(n)));
        let group = || c.as_ref().filter(|_| online).map(|t| t.isolated_client());
        ZONES.send_replace(Arc::new(Zone {
            names,
            web: group(),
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
async fn connect(c: Client, mut s: TcpStream, http: bool) -> Result<()> {
    let (name, port) = timeout(Duration::from_secs(8), async {
        if http {
            tunnel(&mut s).await
        } else {
            socks(&mut s).await
        }
    })
    .await??;
    ensure!(valid(&name) && matches!(port, 80 | 443));
    let remote = timeout(LIMIT, c.connect((name.as_str(), port))).await;
    let Ok(Ok(stream)) = remote else {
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
    tokio::io::copy_bidirectional(&mut s, &mut stream.compat()).await?;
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
                                let _=connect(g.clone(),s,port==httpport).await;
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
