//! SOCKS5 server backed by the embedded Tor client.
//!
//! Exists because a host that cannot run Tor itself can still join a mesh through one that
//! can. `x86_64-pc-windows-gnu` is the concrete case: arti never completes bootstrap there,
//! while the same source bootstraps in seconds on Linux.
//!
//! Only CONNECT with a domain name is supported, in either mode. Refusing literal addresses is
//! deliberate: a name is what lets Tor resolve at the far end, and resolving one here would
//! leak the lookup to this host's DNS.
//!
//! Non-onion names are refused unless the caller asks for clearnet. Onion-only reaches no exit
//! relay at all, so nothing carried here is readable by an exit operator or attributable to
//! one; allowing clearnet accepts both of those in exchange for reaching the ordinary web. Off
//! by default, and off-loopback plus clearnet is an open proxy.

use std::net::SocketAddr;

use anyhow::{Context, Result};
use arti_client::TorClient;
use tokio::io::{AsyncReadExt, AsyncWriteExt};
use tokio::net::{TcpListener, TcpStream};
use tokio_util::compat::FuturesAsyncReadCompatExt;

const VER: u8 = 0x05;
const CMD_CONNECT: u8 = 0x01;
const ATYP_IPV4: u8 = 0x01;
const ATYP_DOMAIN: u8 = 0x03;
const ATYP_IPV6: u8 = 0x04;

const REP_OK: u8 = 0x00;
const REP_NOT_ALLOWED: u8 = 0x02;
const REP_HOST_UNREACHABLE: u8 = 0x04;
const REP_CMD_UNSUPPORTED: u8 = 0x07;
const REP_ATYP_UNSUPPORTED: u8 = 0x08;

/// Serve SOCKS5 on `listen`, forwarding CONNECT requests over Tor.
pub async fn run(
    client: std::sync::Arc<TorClient<tor_rtcompat::PreferredRuntime>>,
    listen: SocketAddr,
    allow_clearnet: bool,
) -> Result<()> {
    let listener = TcpListener::bind(listen)
        .await
        .with_context(|| format!("bind {listen}"))?;
    println!("  SOCKS5 listening on {listen}");
    if allow_clearnet {
        println!("  clearnet ALLOWED: traffic leaves through Tor exit relays.");
        println!("           An exit sees everything not carried inside TLS. Prefer https://.");
    } else {
        println!("  onion-only. Pass --allow-clearnet to reach the ordinary web too.");
    }
    if !listen.ip().is_loopback() {
        println!("  WARNING: reachable off-host. Anyone who can reach this port can use your");
        println!("           Tor client. Bind to loopback unless you intend otherwise.");
    }

    loop {
        let (sock, peer) = match listener.accept().await {
            Ok(v) => v,
            Err(e) => {
                eprintln!("  accept failed: {e}");
                continue;
            }
        };
        let client = client.clone();
        tokio::spawn(async move {
            if let Err(e) = handle(client, sock, allow_clearnet).await {
                eprintln!("  [{peer}] {e:#}");
            }
        });
    }
}

/// Read the address field for `atyp`, always consuming its bytes. `None` means the type is
/// one we refuse, but the bytes have still been drained.
async fn read_target(sock: &mut TcpStream, atyp: u8) -> Option<String> {
    match atyp {
        ATYP_DOMAIN => {
            let mut l = [0u8; 1];
            sock.read_exact(&mut l).await.ok()?;
            let mut b = vec![0u8; l[0] as usize];
            sock.read_exact(&mut b).await.ok()?;
            String::from_utf8(b).ok()
        }
        ATYP_IPV4 => {
            let mut b = [0u8; 4];
            let _ = sock.read_exact(&mut b).await;
            None
        }
        ATYP_IPV6 => {
            let mut b = [0u8; 16];
            let _ = sock.read_exact(&mut b).await;
            None
        }
        _ => None,
    }
}

async fn reply(sock: &mut TcpStream, code: u8) -> Result<()> {
    // BND.ADDR/BND.PORT are unused by clients that only CONNECT.
    sock.write_all(&[VER, code, 0x00, ATYP_IPV4, 0, 0, 0, 0, 0, 0])
        .await?;
    sock.flush().await?;
    Ok(())
}

async fn handle(
    client: std::sync::Arc<TorClient<tor_rtcompat::PreferredRuntime>>,
    mut sock: TcpStream,
    allow_clearnet: bool,
) -> Result<()> {
    let mut head = [0u8; 2];
    sock.read_exact(&mut head).await.context("read greeting")?;
    anyhow::ensure!(head[0] == VER, "not SOCKS5 (version {:#x})", head[0]);
    let mut methods = vec![0u8; head[1] as usize];
    sock.read_exact(&mut methods)
        .await
        .context("read methods")?;
    anyhow::ensure!(methods.contains(&0x00), "client offered no no-auth method");
    sock.write_all(&[VER, 0x00]).await?;
    sock.flush().await?;

    let mut req = [0u8; 4];
    sock.read_exact(&mut req).await.context("read request")?;
    anyhow::ensure!(req[0] == VER, "bad request version");
    if req[1] != CMD_CONNECT {
        reply(&mut sock, REP_CMD_UNSUPPORTED).await?;
        anyhow::bail!("unsupported command {:#x}", req[1]);
    }

    // Consume the WHOLE request before replying. Closing a socket with unread inbound data
    // makes Windows send RST, which discards the reply we just wrote, so a refused client
    // would never learn why.
    let target = read_target(&mut sock, req[3]).await;
    let mut portb = [0u8; 2];
    sock.read_exact(&mut portb).await?;
    let port = u16::from_be_bytes(portb);

    let host = match target {
        Some(h) => h,
        None => {
            reply(&mut sock, REP_ATYP_UNSUPPORTED).await?;
            anyhow::bail!("literal addresses refused; this proxy is for .onion names");
        }
    };
    if !allow_clearnet && !host.ends_with(".onion") {
        reply(&mut sock, REP_NOT_ALLOWED).await?;
        anyhow::bail!("refused non-onion target {host} (--allow-clearnet to permit)");
    }

    let stream = match client.connect((host.as_str(), port)).await {
        Ok(s) => s,
        Err(e) => {
            reply(&mut sock, REP_HOST_UNREACHABLE).await?;
            return Err(anyhow::anyhow!(e)).with_context(|| format!("connect {host}:{port}"));
        }
    };
    if reply(&mut sock, REP_OK).await.is_err() {
        anyhow::bail!("client vanished before data");
    }

    let mut tor = stream.compat();
    let (up, down) = tokio::io::copy_bidirectional(&mut sock, &mut tor)
        .await
        .context("relaying")?;
    println!("  {host}:{port} closed ({up} B up, {down} B down)");
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    /// With clearnet off, which is the default, the proxy must refuse anything that is not a
    /// .onion, so it cannot be used as an open clearnet relay by whoever can reach the port.
    #[tokio::test]
    async fn refuses_literal_addresses_and_clearnet_names() {
        // Drive the parser directly over a socket pair; no Tor client is needed because the
        // refusal happens before any connect attempt.
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let addr = listener.local_addr().unwrap();

        for (atyp, payload, label) in [
            (ATYP_IPV4, vec![1u8, 1, 1, 1], "ipv4 literal"),
            (
                ATYP_DOMAIN,
                {
                    let mut v = vec![b"example.com".len() as u8];
                    v.extend_from_slice(b"example.com");
                    v
                },
                "clearnet name",
            ),
        ] {
            let client = tokio::spawn(async move {
                let mut s = TcpStream::connect(addr).await.unwrap();
                s.write_all(&[VER, 1, 0x00]).await.unwrap();
                let mut r = [0u8; 2];
                s.read_exact(&mut r).await.unwrap();
                assert_eq!(r, [VER, 0x00]);
                let mut req = vec![VER, CMD_CONNECT, 0x00, atyp];
                req.extend_from_slice(&payload);
                req.extend_from_slice(&80u16.to_be_bytes());
                s.write_all(&req).await.unwrap();
                let mut resp = [0u8; 10];
                s.read_exact(&mut resp).await.unwrap();
                resp[1]
            });

            let (sock, _) = listener.accept().await.unwrap();
            // No Tor client available in a unit test, so exercise the request parser alone.
            let res = parse_and_reject(sock).await;
            let code = client.await.unwrap();
            assert_ne!(code, REP_OK, "{label} must be refused");
            assert!(res.is_err(), "{label} must error out");
        }
    }

    /// Mirrors `handle` up to the point a target is accepted, without needing a TorClient.
    async fn parse_and_reject(mut sock: TcpStream) -> Result<()> {
        let mut head = [0u8; 2];
        sock.read_exact(&mut head).await?;
        let mut methods = vec![0u8; head[1] as usize];
        sock.read_exact(&mut methods).await?;
        sock.write_all(&[VER, 0x00]).await?;
        sock.flush().await?;

        let mut req = [0u8; 4];
        sock.read_exact(&mut req).await?;
        let target = read_target(&mut sock, req[3]).await;
        let mut portb = [0u8; 2];
        sock.read_exact(&mut portb).await?;

        let host = match target {
            Some(h) => h,
            None => {
                reply(&mut sock, REP_ATYP_UNSUPPORTED).await?;
                anyhow::bail!("literal refused");
            }
        };
        if !host.ends_with(".onion") {
            reply(&mut sock, REP_NOT_ALLOWED).await?;
            anyhow::bail!("non-onion refused");
        }
        Ok(())
    }
}
