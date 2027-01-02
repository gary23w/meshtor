//! Explicit offline boot only. No discovery, DNS lookup, routing or Tor bootstrap.
use super::*;
use std::net::Ipv4Addr;
use tokio::{
    net::{TcpListener, TcpStream, UnixStream},
    task::JoinSet,
};
use tokio_util::compat::TokioAsyncReadCompatExt;
use zeroize::Zeroizing;

const PORT: u16 = 9467;
pub(super) fn network(id: Identity) -> Arc<Network> {
    Arc::new(Network {
        c: None,
        id,
        onion: String::new(),
        peers: Mutex::new(HashMap::new()),
        changes: tokio::sync::watch::channel(0).0,
        capabilities: tokio::sync::watch::channel(()).0,
        private: true,
        directory: broadcast::channel(1).0,
        inbox: broadcast::channel(64).0,
        hints: mpsc::channel(1).0,
        permits: Arc::new(Semaphore::new(MAX + 2)),
    })
}

fn allowed(ip: Ipv4Addr, lab: bool) -> bool {
    ip.is_private() || ip.is_link_local() || (lab && ip == Ipv4Addr::LOCALHOST)
}
async fn link(node: Arc<Network>, stream: TcpStream, dial: bool) -> Result<()> {
    let enc = timeout(
        Duration::from_secs(10),
        AsyncLink::handshake(stream.compat(), &node.id, dial, node.id.network()),
    )
    .await??;
    node.attach(enc, None, dial).await
}

pub(super) async fn room(mut sock: UnixStream) -> Result<()> {
    let cmd = social::command(&mut sock).await?;
    let mut parts = std::str::from_utf8(&cmd)?.split(' ');
    let host = match parts.next() {
        Some("LOCAL") => true,
        Some("PEER") => false,
        _ => anyhow::bail!("offline only"),
    };
    let token = parts.next().unwrap_or_default();
    ensure!(token.len() == 32);
    let raw = Zeroizing::new(data_encoding::HEXLOWER.decode(token.as_bytes())?);
    let seed = Zeroizing::new(blake3::derive_key(
        "MeshTor offline Internet links v1",
        &raw,
    ));
    let psk = tokio::task::spawn_blocking(move || rotate::rotating_psk(&seed, "")).await??;
    let n = network(Identity::generate().in_network(&psk));
    let lab = std::env::var_os("MT_LAB").is_some();
    let address = if lab {
        Ipv4Addr::LOCALHOST
    } else {
        Ipv4Addr::UNSPECIFIED
    };
    let port = if lab {
        std::env::var("MT_LAN_PORT")?.parse::<u16>()?
    } else {
        PORT
    };
    let listener = if host {
        Some(TcpListener::bind((address, port)).await?)
    } else {
        None
    };
    let target = if host {
        None
    } else {
        let ip = parts.next().unwrap_or_default().parse::<Ipv4Addr>()?;
        ensure!(allowed(ip, lab));
        Some(ip)
    };
    ensure!(parts.next().is_none());
    let work = async {
        if let Some(ip) = target {
            loop {
                if let Ok(Ok(s)) =
                    timeout(Duration::from_secs(6), TcpStream::connect((ip, port))).await
                {
                    let _ = link(n.clone(), s, true).await;
                }
                sleep(Duration::from_secs(4)).await;
            }
        }
        let listener = listener.unwrap();
        let mut links = JoinSet::new();
        loop {
            tokio::select! {
                _=links.join_next(),if !links.is_empty()=>(),
                pair=listener.accept()=>{
                    let Ok((s,from))=pair else{break};
                    let std::net::IpAddr::V4(ip)=from.ip() else{continue};
                    if !allowed(ip,lab) || links.len()>=MAX+2{continue}
                    links.spawn(link(n.clone(),s,false));
                }
            }
        }
    };
    tokio::select! {
        r=social::desktop(n.clone(),sock,"",false)=>r,
        _=work=>Ok(())
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn local_links_only() {
        for ip in ["10.0.0.2", "192.168.4.2", "172.20.2.2", "169.254.5.6"] {
            assert!(allowed(ip.parse().unwrap(), false));
        }
        for ip in ["127.0.0.1", "0.0.0.0", "224.0.0.1", "8.8.8.8", "172.32.0.1"] {
            assert!(!allowed(ip.parse().unwrap(), false));
        }
    }
}
