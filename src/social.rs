//! Local UI protocol. A room lives exactly as long as its Unix socket.
//! The public directory never receives private peer addresses or traffic.
use super::*;
use data_encoding::{BASE32_NOPAD, HEXLOWER};
use tokio::{
    io::{AsyncReadExt, AsyncWriteExt},
    net::UnixStream,
    task::JoinSet,
};
use zeroize::Zeroizing;

pub(super) const MAX_LINE: usize = 48 * 1024;
pub(super) const BULK_LINE: usize = 22 * 1024;
pub(super) const BULK_BURST: usize = 112;
pub(super) const RELAY_BURST: usize = 64;
pub(super) const RELAY_PREFIX: &[u8] = b"[\"global1\",\"mesh2\",";
const CHAT_RESERVE: usize = 8;

// Private Shelf requests have a canonical, compact JSON header. Track only
// successfully queued, direct requests from this desktop. A peer cannot grant
// itself credit by sending offers, downloads, or requests in the other direction.
const SHELF_BLOCK: usize = 24 * 1024;
const SHELF_WINDOW: usize = 4;
// Keep one-use credits for up to eight explicitly requested 96 KiB
// windows. The per-link rate cap and the chat reserve do not change.
const IN_FLIGHT: usize = 8 * SHELF_WINDOW;
pub(super) const REQUESTED_BURST: usize = 96 * SHELF_WINDOW; // per five seconds

#[derive(Default)]
pub(super) struct RequestedBlocks(std::collections::VecDeque<(String, std::time::Instant)>);

impl RequestedBlocks {
    fn grant(&mut self, line: &str, now: std::time::Instant) {
        let Some((id, tail)) = line.strip_prefix(r#"{"t":"get","id":""#)
            .and_then(|s| s.split_once(r#"","offset":"#)) else { return };
        let Some((start, proof)) = tail.split_once(r#","flow":""#) else { return };
        let (proof, skip) = if let Some((proof, tail)) = proof.split_once(r#"","skip":"#) {
            let Some(skip) = tail.strip_suffix('}').and_then(|v| v.parse::<usize>().ok()) else { return };
            if !(1..SHELF_WINDOW).contains(&skip) || !proof.is_empty() { return; }
            (proof, skip)
        } else {
            let Some(proof) = proof.strip_suffix(r#""}"#) else { return };
            (proof, 0)
        };
        let hex = |s: &str| s.len() == 24 && s.bytes().all(|b| b.is_ascii_hexdigit());
        let Ok(start) = start.parse::<usize>() else { return };
        if !hex(id) || (!proof.is_empty() && !hex(proof))
            || start >= 1024 * 1024 * 1024 || start % (SHELF_BLOCK * SHELF_WINDOW) != 0 {
            return;
        }
        for i in skip..SHELF_WINDOW {
            let offset = start + i * SHELF_BLOCK;
            let prefix = format!(r#"{{"t":"data","id":"{id}","offset":{offset},""#);
            self.0.retain(|(key, _)| *key != prefix);
            if self.0.len() == IN_FLIGHT {
                self.0.pop_front();
            }
            self.0.push_back((prefix, now));
        }
    }

    pub(super) fn consume(&mut self, packed: &[u8], now: std::time::Instant) -> bool {
        if packed.len() > SHELF_BLOCK + 259 {
            return false;
        }
        self.0.retain(|(_, sent)| now.duration_since(*sent) < Duration::from_secs(45));
        let Some(i) = self.0.iter().position(|(key, _)| packed.starts_with(key.as_bytes()))
            else { return false };
        let rest = &packed[self.0[i].0.len()..];
        let Some(end) = rest.iter().position(|b| *b == 0) else { return false };
        if !(1..=SHELF_BLOCK).contains(&(rest.len() - end - 1)) {
            return false;
        }
        let mut field = &rest[..end];
        if let Some(ticket) = field.strip_prefix(b"ticket\":\"") {
            if ticket.len() < 24 || !ticket[..24].iter().all(u8::is_ascii_hexdigit) {
                return false;
            }
            let Some(next) = ticket[24..].strip_prefix(b"\",\"") else { return false };
            field = next;
        }
        if field != b"body\":\"" && field != b"body\":\"~" {
            return false;
        }
        self.0.remove(i);
        true
    }
}

pub(super) fn bulletin_line(line: &str) -> bool {
    line.len() <= BULK_LINE
        && (!line.as_bytes().starts_with(RELAY_PREFIX) || line.len() <= 2048)
        && line.starts_with("[\"global1\",")
        && line.bytes().all(|c| (32..127).contains(&c))
}
// The local portal uses newline-delimited JSON. Across a negotiated link,
// a piece is 00 P, compression flag, ordinal, 32-byte publication ID,
// 8-byte request tag, and the bytes. Neither IDs nor payloads are logged.
const PIECE: &str = "[\"global1\",\"piece\",";
const BLOCK: usize = 16 * 1024;

fn pack_piece(line: &str) -> Option<Vec<u8>> {
    let (key, rest) = line
        .strip_prefix(PIECE)?
        .strip_prefix('"')?
        .split_once("\",\"")?;
    let (tag, rest) = rest.split_once("\",")?;
    let (ordinal, rest) = rest.split_once(",\"")?;
    let i = ordinal.parse::<u8>().ok()?;
    if i >= 96 || i.to_string() != ordinal || key.len() != 64 || tag.len() != 16 {
        return None;
    }
    let data = rest.strip_suffix("\"]")?;
    let payload = data.strip_prefix('~').unwrap_or(data);
    let bytes = data_encoding::BASE64.decode(payload.as_bytes()).ok()?;
    if bytes.is_empty() || bytes.len() > BLOCK {
        return None;
    }
    let mut frame = Vec::with_capacity(44 + bytes.len());
    frame.extend([0, b'P', u8::from(data.starts_with('~')), i]);
    frame.extend(HEXLOWER.decode(key.as_bytes()).ok()?);
    frame.extend(HEXLOWER.decode(tag.as_bytes()).ok()?);
    frame.extend(bytes);
    Some(frame)
}

pub(super) fn unpack_piece(frame: &[u8]) -> Option<String> {
    if !(45..=44 + BLOCK).contains(&frame.len())
        || !frame.starts_with(b"\0P")
        || frame[2] > 1
        || frame[3] >= 96
    {
        return None;
    }
    let marker = if frame[2] == 1 { "~" } else { "" };
    Some(format!(
        "{PIECE}\"{}\",\"{}\",{},\"{marker}{}\"]",
        HEXLOWER.encode(&frame[4..36]),
        HEXLOWER.encode(&frame[36..44]),
        frame[3],
        data_encoding::BASE64.encode(&frame[44..])
    ))
}

// Only remove the final base64 wrapper of known private data frames.
// Preserve the original header and compression marker byte for byte.
fn private_suffix(prefix: &str) -> Option<&'static str> {
    if prefix.starts_with("{\"t\":\"data\",") {
        Some("\"}")
    } else if prefix.starts_with("[\"library1\",\"piece\",")
        || prefix.starts_with("[\"reading1\",\"piece\",") {
        Some("\"]")
    } else {
        None
    }
}

pub(super) fn pack_private(line: &str) -> Option<Vec<u8>> {
    let suffix = private_suffix(line)?;
    let (header, payload) = line.strip_suffix(suffix)?.rsplit_once('"')?;
    let marker = if payload.starts_with('~') { "~" } else { "" };
    let encoded = payload.strip_prefix(marker)?;
    if encoded.len() < 128 || header.len() > 256 || !valid(line, true) {
        return None;
    }
    let raw = data_encoding::BASE64.decode(encoded.as_bytes()).ok()?;
    let mut frame = format!("\0B{header}\"{marker}\0").into_bytes();
    frame.extend(raw);
    Some(frame)
}

pub(super) fn unpack_private(frame: &[u8]) -> Option<String> {
    let body = frame.strip_prefix(b"\0B")?;
    let split = body.iter().take(259).position(|b| *b == 0)?;
    let prefix = std::str::from_utf8(&body[..split]).ok()?;
    let suffix = private_suffix(prefix)?;
    let raw = &body[split+1..];
    if !(prefix.ends_with('"') || prefix.ends_with("\"~")) || !valid(prefix, true)
        || raw.is_empty() || raw.len() > MAX_LINE
        || prefix.len() + raw.len().div_ceil(3)*4 + suffix.len() > MAX_LINE {
        return None;
    }
    Some(format!("{prefix}{}{suffix}", data_encoding::BASE64.encode(raw)))
}

pub(super) fn wire_message(line: &str) -> Option<std::borrow::Cow<'_, [u8]>> {
    match line.strip_prefix("\0G") {
        Some(body) if body.starts_with(PIECE) => pack_piece(body).map(std::borrow::Cow::Owned),
        _ => Some(std::borrow::Cow::Borrowed(line.as_bytes())),
    }
}

pub(super) fn valid(body: &str, private: bool) -> bool {
    if !private {
        return clean(body);
    }
    !body.is_empty() && body.len() <= MAX_LINE && body.bytes().all(|b| (32..127).contains(&b))
}
fn addr(a: &Addr) -> String {
    HEXLOWER.encode(a)
}
fn code(raw: &[u8; 16]) -> String {
    let mut b = raw.to_vec();
    b.extend_from_slice(&blake3::hash(raw).as_bytes()[..2]);
    BASE32_NOPAD
        .encode(&b)
        .as_bytes()
        .chunks(5)
        .map(|s| std::str::from_utf8(s).unwrap())
        .collect::<Vec<_>>()
        .join("-")
}
fn decode(token: &str) -> Result<[u8; 16]> {
    let s = token.replace(['-', ' '], "").to_ascii_uppercase();
    let data = BASE32_NOPAD.decode(s.as_bytes())?;
    ensure!(data.len() == 18);
    let mut raw = [0; 16];
    raw.copy_from_slice(&data[..16]);
    ensure!(code(&raw).replace('-', "") == s);
    Ok(raw)
}

// An onion host can restart with fresh introduction points while a joiner
// still has a valid but unusable circuit or descriptor. Give an established
// Chat room a bounded number of fresh Tor sessions on ordinary redials.
// Only the exact host requested in this Chat window qualifies. No public
// discovery hint, neighbor suggestion or page visit can activate it.
#[derive(Default)]
pub(super) struct HostRecovery<'a> {
    target: &'a str,
    first_dial: Option<tokio::time::Instant>,
    lost: Option<tokio::time::Instant>,
    refreshed: Option<tokio::time::Instant>,
    attempts: usize,
}

impl<'a> HostRecovery<'a> {
    fn new(target: &'a str, rejoining: bool) -> Self {
        let mut recovery = Self { target, ..Self::default() };
        if rejoining {
            // The open window had an authenticated peer before its own
            // service restarted. Both ends may be coming back together.
            recovery.disconnected(tokio::time::Instant::now());
        }
        recovery
    }

    fn disconnected(&mut self, now: tokio::time::Instant) {
        self.lost = Some(now);
        self.attempts = 0;
    }

    fn fresh_for_dial(&mut self, now: tokio::time::Instant) -> bool {
        if self.lost.is_some() {
            return self.renew(now);
        }
        // The first dial can race publication of a new room. Replace the
        // isolation group once on an existing retry after two cooldowns.
        // A live or pending connection excludes another dial in the loop.
        let first = *self.first_dial.get_or_insert(now);
        if self.attempts == 0 && now >= first + Duration::from_secs(13) {
            self.attempts = 1;
            return true;
        }
        false
    }

    fn renew(&mut self, now: tokio::time::Instant) -> bool {
        let Some(lost) = self.lost else { return false };
        let Some(&delay) = [15, 120, 300].get(self.attempts) else { return false };
        if now < lost + Duration::from_secs(delay)
            || self.refreshed.is_some_and(|last| now < last + Duration::from_secs(90))
        {
            return false;
        }
        self.attempts += 1;
        self.refreshed = Some(now);
        true
    }
}

// Dropping this future aborts all handshakes and links. In particular no
// background peer can remain in a private room after its window closes.
pub(super) async fn connections(
    n: Arc<Network>,
    mut hints: mpsc::Receiver<(Option<Addr>, String)>,
    requests: impl futures::Stream<Item = tor_hsservice::RendRequest> + Send,
    mut room_host: Option<HostRecovery<'_>>,
) -> Result<()> {
    let mut streams = Box::pin(tor_hsservice::handle_rend_requests(requests));
    let mut jobs = JoinSet::<Option<(String, bool)>>::new();
    let mut rejoining = None;
    let mut dialing = std::collections::HashSet::new();
    let mut recent = HashMap::new();
    let mut next_dial = tokio::time::Instant::now();
    loop {
        tokio::select! {
            Some(result)=jobs.join_next(),if !jobs.is_empty()=>{
                if let Ok(Some((name, lost_host)))=result {
                    dialing.remove(&name);
                    if let Some(recovery) = room_host.as_mut().filter(|_| lost_host) {
                        recovery.disconnected(tokio::time::Instant::now());
                    }
                }
            }
            Some((expected,o))=async {
                tokio::time::sleep_until(next_dial).await;
                hints.recv().await
            }, if jobs.len().saturating_sub(n.count())<3 => {
                let now=tokio::time::Instant::now();
                recent.retain(|_,until| *until>now);
                if !n.seeking() || !onion(&o) || o==n.onion || recent.contains_key(&o)
                    || n.peers.lock().unwrap().values().any(|p|p.onion==o)
                    || !dialing.insert(o.clone()){continue}
                // Untrusted suggestions are bounded by the queue, the shared
                // semaphore, the launch rate and a per-address cooldown.
                next_dial=now+Duration::from_millis(750);
                recent.insert(o.clone(),now+Duration::from_secs(6));
                let node=n.clone();
                let client = node.c.as_ref().ok_or_else(|| anyhow::anyhow!("offline"))?;
                let host = room_host.as_mut().filter(|h|
                    node.private && expected.is_none() && h.target == o);
                let is_host = host.is_some();
                let client = if let Some(recovery) = host {
                    if recovery.fresh_for_dial(now) {
                        rejoining = Some(client.isolated_client());
                    }
                    rejoining.as_ref().unwrap_or(client).clone()
                } else {
                    client.clone()
                };
                jobs.spawn(async move {
                    // A successful private dial returns only after its authenticated
                    // link ends. Failed attempts never replenish the retry budget.
                    let joined = node.dial(expected, o.clone(), client).await.is_ok();
                    Some((o, is_host && joined))
                });
            }
            next=streams.next()=>{
                let Some(req)=next else{anyhow::bail!("onion service stopped")};
                let Ok(permit)=n.permits.clone().try_acquire_owned() else {continue};
                let node=n.clone();
                jobs.spawn(async move{
                    let _permit=permit;
                    let s=timeout(WAIT,req.accept(tor_cell::relaycell::msg::Connected::new_empty())).await.ok()?.ok()?;
                    let l=timeout(WAIT,AsyncLink::handshake(s,&node.id,false,node.id.network())).await.ok()?.ok()?;
                    let _=node.attach(l,None,false).await;
                    None
                });
            }
        }
    }
}

pub(super) fn deliver(n: &Network, to: &str, body: &str, ads: bool) -> (usize, usize) {
    // Local FIND -> DESK delivery from the signature verifier. No network
    // frame can set the NUL marker or turn this label into a DM address.
    if ads && !n.private && to.starts_with('~') {
        let Some((label, topic)) = to[1..].split_once(':') else {
            return (0, 0);
        };
        let mut author = [0; 16];
        if label.len() != 32
            || HEXLOWER.decode_mut(label.as_bytes(), &mut author).is_err()
            || topic.len() != 16
            || HEXLOWER.decode(topic.as_bytes()).is_err()
            || !clean(body)
        {
            return (0, 0);
        }
        let _ = n.inbox.send((author, false, format!("\0R{topic}{body}")));
        return (1, 1);
    }
    // On FIND, broadcasts are still small directory listings. A public
    // file message goes to exactly one negotiated Global neighbor.
    let bulletin = ads && to != "*";
    let relay = bulletin && body.as_bytes().starts_with(RELAY_PREFIX);
    if (ads && (n.private || (!bulletin && bulletin_line(body))))
        || if bulletin {
            !bulletin_line(body)
        } else {
            !valid(body, n.private)
        }
    {
        return (0, 0);
    }
    let peers = n.peers.lock().unwrap();
    let mut eligible = 0;
    let mut sent = 0;
    for (id, p) in peers.iter() {
        let supported = if bulletin {
            p.bulletins && (!relay || p.relay)
        } else {
            p.modern
        };
        if to != "*" && (addr(id) != to || !supported) {
            continue;
        }
        eligible += 1;
        let file = n.private && body.starts_with(r#"{"t":"data","#);
        if (bulletin || file) && p.tx.capacity() <= CHAT_RESERVE {
            continue; // Leave room for chat, directory traffic and control messages.
        }
        if p.tx
            .try_send((
                to != "*" && !ads,
                if bulletin {
                    format!("\0G{body}")
                } else if ads {
                    format!("\0W{body}")
                } else {
                    body.to_owned()
                },
            ))
            .is_ok()
        {
            if n.private && !ads && to != "*" && body.starts_with(r#"{"t":"get","#) {
                p.requested.lock().unwrap().grant(body, std::time::Instant::now());
            }
            sent += 1;
        }
    }
    // Only locally sent Global broadcasts can originate a public relay.
    // Plain lines from old neighbors, DMs, and room traffic stay local.
    if sent > 0 && !ads && to == "*" && !n.private {
        let _ = n.directory.send((n.id.addr(), true, body.to_owned()));
    }
    (sent, eligible)
}

fn peer_line(n: &Network, ads: bool) -> String {
    // Preserve the original capability list for older readers. Only the
    // local Global FIND socket gets the optional link costs, never DESK.
    let peers = n.peers.lock().unwrap();
    let now = tokio::time::Instant::now();
    let mut flags = Vec::with_capacity(peers.len());
    let mut costs = Vec::new();
    let mut congested = 0;
    for (id, p) in peers.iter() {
        if p.quality.weak || p.tx.capacity() <= CHAT_RESERVE {
            congested += 1;
        }
        let flag = if !ads {
            p.modern as u8
        } else if p.bulletins && p.relay {
            2
        } else {
            p.bulletins as u8
        };
        flags.push(format!("{}:{flag}", addr(id)));
        if ads && !n.private && p.bulletins {
            let free = p.tx.capacity();
            let queued = p.tx.max_capacity() - free;
            let room = !p.tx.is_closed() && free > CHAT_RESERVE;
            if let Some(ms) = p.quality.cost(now, queued, room) {
                costs.push(format!("{}:{ms}", addr(id)));
            }
        }
    }
    drop(peers);
    let reduced = ads && !n.private && gateway::mesh_load(flags.len(), congested, now);
    flags.sort_unstable();
    costs.sort_unstable();
    let mut line = format!("PEERS\t{}", flags.join(" "));
    if !costs.is_empty() || reduced {
        line.push('\t');
        line.push_str(&costs.join(" "));
    }
    if reduced {
        line.push_str("\treduced");
    }
    line.push('\n');
    line
}

pub(super) async fn desktop(
    n: Arc<Network>,
    sock: UnixStream,
    invite: &str,
    ads: bool,
) -> Result<()> {
    let (mut input, mut output) = sock.into_split();
    let mut inbox = if ads {
        n.directory.subscribe()
    } else {
        n.inbox.subscribe()
    };
    let mut tick = tokio::time::interval(Duration::from_millis(900));
    let mut membership = n.changes.subscribe();
    let mut capabilities = n.capabilities.subscribe();
    let mut last = None;
    let mut line = Vec::new();
    let mut chunk = [0; 8192];
    timeout(
        WAIT,
        output.write_all(format!("READY\t{}\t{invite}\n", addr(&n.id.addr())).as_bytes()),
    )
    .await??;
    loop {
        let response = tokio::select! {
            _=async {
                // Wake only the local desktop for a new link or a capability
                // change. Keep the slower periodic refresh for quality/cost.
                tokio::select! {
                    _ = tick.tick() => (),
                    _ = membership.changed() => (),
                    _ = capabilities.changed() => (),
                }
            }=>{
                let out=peer_line(&n,ads);
                if last.as_ref()==Some(&out){continue}
                last=Some(out.clone());
                out
            }
            data=inbox.recv()=>match data{
                Ok((id,true,body)) if ads && id==n.id.addr() =>
                    format!("IN\t{}\t2\t{}\n",addr(&id),body),
                Ok((id,false,body)) if !ads && !n.private && body.starts_with("\0R") =>
                    format!("IN\t{}\t2:{}\t{}\n",addr(&id),&body[2..18],&body[18..]),
                Ok((id,dm,body))=>format!("IN\t{}\t{}\t{}\n",addr(&id),dm as u8,body),
                Err(broadcast::error::RecvError::Lagged(_))=>"BUSY\n".into(),
                Err(_)=>return Ok(()),
            },
            read=input.read(&mut chunk)=>{
                let len=read?;
                if len==0{return Ok(())}
                let mut results=String::new();
                for &b in &chunk[..len]{
                    if b!=b'\n'{ensure!(line.len()<MAX_LINE+96);line.push(b);continue}
                    let cmd=std::str::from_utf8(&line)?;
                    let mut fields=cmd.splitn(3,'\t');
                    let tag=fields.next().unwrap_or("");
                    ensure!(tag.len()<=16 && tag.bytes().all(|v|v.is_ascii_digit()));
                    let destination=fields.next().unwrap_or("");
                    let payload=fields.next().unwrap_or("");
                    let (sent,all)=deliver(&n,destination,payload,ads);
                    results.push_str(&format!("TX\t{tag}\t{sent}\t{all}\n"));
                    line.clear();
                }
                results
            },
        };
        if !response.is_empty() {
            timeout(WAIT, output.write_all(response.as_bytes())).await??;
        }
    }
}

pub(super) async fn command(sock: &mut UnixStream) -> Result<Zeroizing<Vec<u8>>> {
    let command = timeout(Duration::from_secs(10), async {
        let mut line = Zeroizing::new(Vec::new());
        while line.len() < 70 {
            let b = sock.read_u8().await?;
            if b == b'\n' {
                return Ok::<_, anyhow::Error>(line);
            }
            line.push(b);
        }
        anyhow::bail!("room command too long")
    })
    .await??;
    Ok(command)
}

// The hint queue already deduplicates in-flight dials and enforces a
// six-second per-address cooldown. Back off once the cold start has passed.
fn host_delay(round: u8, jitter: u32) -> Duration {
    let (base, spread) = match round {
        0..=2 => (6500, 1600),
        3..=5 => (12000, 3500),
        _ => (20000, 8000),
    };
    Duration::from_millis(u64::from(base + jitter % spread))
}

// The open Chat window keeps this random secret across local service restarts.
// Neither the invitation alone nor another window in this room can recreate
// this identity. No room secret is written to the service state directory.
fn window_identity(secret: &[u8; 32], key: &[u8; 16], host: bool) -> Identity {
    let mut material = Zeroizing::new([0u8; 49]);
    material[..32].copy_from_slice(secret);
    material[32..48].copy_from_slice(key);
    material[48] = u8::from(host);
    Identity::from_seed(blake3::derive_key("MeshTor private Chat window v1", &*material))
}

async fn room_command(sock: &mut UnixStream) -> Result<(Zeroizing<Vec<u8>>, Option<Zeroizing<[u8; 32]>>)> {
    let first = command(sock).await?;
    let Some(hex) = first.strip_prefix(b"KEEP ") else {
        return Ok((first, None));
    };
    ensure!(hex.len() == 64);
    let mut secret = Zeroizing::new([0u8; 32]);
    HEXLOWER.decode_mut(hex, &mut *secret)
        .map_err(|_| anyhow::anyhow!("invalid private session"))?;
    let cmd = command(sock).await?;
    ensure!(cmd.as_slice() == b"NEW" || cmd.starts_with(b"HOST ")
        || cmd.starts_with(b"JOIN ") || cmd.starts_with(b"REJOIN "));
    Ok((cmd, Some(secret)))
}

pub(super) async fn room(c: Client, mut sock: UnixStream) -> Result<()> {
    let (command, window) = room_command(&mut sock).await?;
    let input = std::str::from_utf8(&command)?;
    let rejoin = input.strip_prefix("REJOIN ").filter(|_| window.is_some());
    let page = input
        .strip_prefix("PUBLISH ")
        .or_else(|| input.strip_prefix("VISIT "));
    let host = input == "NEW" || input.starts_with("HOST ") || input.starts_with("PUBLISH ");
    let mut key = Zeroizing::new([0u8; 16]);
    if let Some(token) = page {
        ensure!(token.len() == 32);
        HEXLOWER
            .decode_mut(token.as_bytes(), &mut *key)
            .map_err(|_| anyhow::anyhow!("invalid key"))?;
    } else if input == "NEW" {
        OsRng.fill_bytes(&mut *key)
    } else {
        let token = input
            .strip_prefix("JOIN ")
            .or_else(|| input.strip_prefix("HOST "))
            .or(rejoin)
            .unwrap_or_default();
        let Ok(raw) = decode(token) else {
            sock.write_all(b"INVALID\n").await?;
            return Ok(());
        };
        *key = raw;
    }
    // The code is a membership credential. Its holders can also re-host.
    let intro = Zeroizing::new(blake3::derive_key(
        if page.is_some() {
            "MeshTor Internet rendezvous v1"
        } else {
            "MeshTor private group rendezvous v1"
        },
        &*key,
    ));
    let scope = Zeroizing::new(blake3::derive_key(
        if page.is_some() {
            "MeshTor Internet links v1"
        } else {
            "MeshTor private group links v1"
        },
        &*key,
    ));
    let psk = tokio::task::spawn_blocking(move || rotate::rotating_psk(&scope, "")).await??;
    let target = rotate::epoch_address(&intro, 0);
    let c = c.isolated_client();
    let nick = format!("group{:016x}", OsRng.next_u64());
    let cfg = tor_hsservice::config::OnionServiceConfigBuilder::default()
        .nickname(nick.parse()?)
        .build()?;
    let own = if host {
        rotate::epoch_keypair(&intro, 0)
    } else {
        rotate::epoch_keypair(&rotate::generate_seed(), 0)
    };
    let (service, requests) = c
        .launch_onion_service_with_hsid(cfg, own)?
        .ok_or_else(|| anyhow::anyhow!("room unavailable"))?;
    let onion = service
        .onion_address()
        .ok_or_else(|| anyhow::anyhow!("missing contact"))?
        .display_unredacted()
        .to_string();
    let id = match window.as_deref() {
        Some(secret) => window_identity(secret, &key, host),
        None => Identity::generate(),
    };
    let room_host = (window.is_some() && !host)
        .then(|| HostRecovery::new(&target, rejoin.is_some()));
    drop(window);
    let (tx, rx) = mpsc::channel(20);
    let n = Arc::new(Network {
        c: Some(c),
        id: id.in_network(&psk),
        onion,
        peers: Mutex::new(HashMap::new()),
        changes: tokio::sync::watch::channel(0).0,
        capabilities: tokio::sync::watch::channel(()).0,
        directory: broadcast::channel(1).0,
        inbox: broadcast::channel(64).0,
        private: true,
        hints: tx,
        permits: Arc::new(Semaphore::new(MAX + 2)),
    });
    let invitation = Zeroizing::new(code(&key));
    let connect = async {
        let mut events = n.changes.subscribe();
        let mut round = 0u8;
        loop {
            events.borrow_and_update();
            if host
                || n.count() >= MAX
                || n.peers.lock().unwrap().values().any(|p| p.onion == target)
            {
                round = 0;
                let _ = events.changed().await;
                continue;
            }
            let _ = n.hints.try_send((None, target.clone()));
            sleep(host_delay(round, OsRng.next_u32())).await;
            round = round.saturating_add(1);
        }
    };
    let _keep = service;
    tokio::select! {
        r=desktop(n.clone(),sock,if page.is_some(){""}else{&invitation},false)=>r,
        r=connections(n.clone(),rx,requests,room_host)=>r,
        _=connect=>Ok(()),
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn only_established_rooms_get_bounded_fresh_sessions() {
        let mut recovery = HostRecovery::default();
        let start = tokio::time::Instant::now();
        let at = |s| start + Duration::from_secs(s);
        assert!(!recovery.renew(at(800)));
        recovery.disconnected(start);
        assert!(!recovery.renew(at(14)));
        assert!(recovery.renew(at(15)));
        assert!(!recovery.renew(at(119)));
        assert!(recovery.renew(at(120)));
        assert!(!recovery.renew(at(299)));
        assert!(recovery.renew(at(300)));
        assert!(!recovery.renew(at(800)));
    }

    #[test]
    fn first_join_can_refresh_only_once_and_never_uses_recovery_credit() {
        let start = tokio::time::Instant::now();
        let at = |s| start + Duration::from_secs(s);
        let mut fresh = HostRecovery::new("host", false);
        assert!(!fresh.fresh_for_dial(start));
        assert!(!fresh.fresh_for_dial(at(12)));
        assert!(fresh.fresh_for_dial(at(13)));
        assert!(!fresh.fresh_for_dial(at(700)));
        fresh.disconnected(at(710));
        assert!(!fresh.fresh_for_dial(at(724)));
        assert!(fresh.fresh_for_dial(at(725)));
        assert!(!fresh.fresh_for_dial(at(800)));
        let mut returning = HostRecovery::new("host", true);
        assert!(!returning.fresh_for_dial(at(13)));
        assert!(returning.fresh_for_dial(at(17)));
    }

    #[test]
    fn rejoining_window_recovers_after_both_services_restart() {
        let mut fresh = HostRecovery::new("host", false);
        let mut previous = HostRecovery::new("host", true);
        let now = tokio::time::Instant::now();
        assert!(!previous.renew(now));
        assert!(previous.renew(now + Duration::from_secs(20)));
        assert!(!fresh.renew(now + Duration::from_secs(600)));
    }

    #[test]
    fn repeated_disconnects_cannot_reset_the_cooldown() {
        let mut recovery = HostRecovery::default();
        let at = tokio::time::Instant::now();
        recovery.disconnected(at);
        assert!(recovery.renew(at + Duration::from_secs(16)));
        recovery.disconnected(at + Duration::from_secs(17));
        assert!(!recovery.renew(at + Duration::from_secs(40)));
        assert!(recovery.renew(at + Duration::from_secs(108)));
        assert!(!recovery.renew(at + Duration::from_secs(150)));
    }

    #[test]
    fn rejoining_keeps_only_the_same_window_in_the_same_role_and_room() {
        let identity = |window, room, host| {
            *window_identity(&[window; 32], &[room; 16], host).public().as_bytes()
        };
        for host in [true, false] {
            let original = identity(1, 2, host);
            assert_eq!(original, identity(1, 2, host));
            assert_ne!(original, identity(3, 2, host));
            assert_ne!(original, identity(1, 3, host));
            assert_ne!(original, identity(1, 2, !host));
        }
    }

    #[tokio::test]
    async fn private_window_command_is_local_and_excludes_internet_roles() {
        async fn parse(line: &str) -> Option<(bool, Vec<u8>)> {
            let (mut ui, mut daemon) = UnixStream::pair().unwrap();
            ui.write_all(line.as_bytes()).await.unwrap();
            drop(ui);
            let (cmd, key) = room_command(&mut daemon).await.ok()?;
            Some((key.is_some(), cmd.to_vec()))
        }
        assert_eq!(parse("NEW\n").await, Some((false, b"NEW".to_vec())));
        let prefix = format!("KEEP {}\n", "ad".repeat(32));
        for cmd in ["NEW", "JOIN abc", "REJOIN abc", "HOST abc"] {
            assert_eq!(parse(&format!("{prefix}{cmd}\n")).await, Some((true, cmd.as_bytes().to_vec())));
        }
        for cmd in ["VISIT abc", "PUBLISH abc", "LOCAL abc", "KEEP xyz", "DESK"] {
            assert!(parse(&format!("{prefix}{cmd}\n")).await.is_none());
        }
        assert!(parse("KEEP bad\nNEW\n").await.is_none());
        assert!(parse(&format!("KEEP {}\nNEW\n", "zz".repeat(32))).await.is_none());
    }

    #[test]
    fn partial_window_credits_exclude_already_received_blocks() {
        let mut credits = RequestedBlocks::default();
        let now = std::time::Instant::now();
        for skip in [0, 4, 5] {
            let get = format!(r#"{{"t":"get","id":"ab1234567890ab1234567890","offset":0,"flow":"","skip":{skip}}}"#);
            credits.grant(&get, now);
            assert!(credits.0.is_empty());
        }
        credits.grant(r#"{"t":"get","id":"ab1234567890ab1234567890","offset":0,"flow":"","skip":2}"#, now);
        assert_eq!(credits.0.len(), 2);
        assert!(credits.0[0].0.contains("\"offset\":49152,"));
        assert!(credits.0[1].0.contains("\"offset\":73728,"));
    }

    #[test]
    fn download_credit_is_local_bounded_and_one_use() {
        let mut node = local::network(Identity::generate());
        let n = Arc::get_mut(&mut node).unwrap();
        n.private = true;
        let a = [1; 16];
        let b = [2; 16];
        let (tx, mut rx) = mpsc::channel(1);
        let (tx_b, _rx_b) = mpsc::channel(1);
        n.peers.lock().unwrap().insert(a, Peer::new(String::new(), tx, true));
        n.peers.lock().unwrap().insert(b, Peer::new(String::new(), tx_b, true));
        let get = r#"{"t":"get","id":"ab1234567890ab1234567890","offset":0,"flow":""}"#;
        let data = |i| {
            let payload = data_encoding::BASE64.encode(&vec![17; SHELF_BLOCK]);
            let line = format!(r#"{{"t":"data","id":"ab1234567890ab1234567890","offset":{i},"body":"{payload}"}}"#);
            pack_private(&line).unwrap()
        };
        assert_eq!(deliver(n, &addr(&a), get, false), (1, 1));
        assert_eq!(deliver(n, &addr(&a), &get.replace(":0,", ":98304,"), false), (0, 1));
        assert_eq!(rx.try_recv().unwrap(), (true, get.to_owned()));
        let peers = n.peers.lock().unwrap();
        let now = std::time::Instant::now();
        let mut credits = peers[&a].requested.lock().unwrap();
        assert_eq!(credits.0.len(), SHELF_WINDOW);
        assert!(peers[&b].requested.lock().unwrap().0.is_empty());
        assert!(!credits.consume(&data(98304)[2..], now));
        let mut wrong = data(0);
        wrong[25] = b'z';
        assert!(!credits.consume(&wrong[2..], now));
        assert!(!credits.consume(&data(1)[2..], now));
        assert!(credits.consume(&data(0)[2..], now));
        assert!(!credits.consume(&data(0)[2..], now));
        let with_ticket = |suffix: &str| {
            let header = format!(r#"{{"t":"data","id":"ab1234567890ab1234567890","offset":24576,"ticket":"ab1234567890ab1234567890",{suffix}"body":"~"#);
            let mut body = header.into_bytes();
            body.extend_from_slice(&[0, 91]);
            body
        };
        assert!(!credits.consume(&with_ticket(r#""t":"text","#), now));
        assert!(credits.consume(&with_ticket(""), now));
        let later = now + Duration::from_secs(45);
        assert!(!credits.consume(&data(2 * SHELF_BLOCK)[2..], later));
        assert!(credits.0.is_empty());
        for invalid in [
            get.replace(":0,", ":1,"),
            get.replace("get", "data"),
            get.replace("ab12", "xx12"),
            get.replace("flow", "other"),
            get.replace(":0,", ":18446744073709551615,"),
        ] {
            credits.grant(&invalid, later);
        }
        assert!(credits.0.is_empty());
        for k in 0..128 {
            let offset = k * SHELF_WINDOW * SHELF_BLOCK;
            let line = get.replace(":0,", &format!(":{offset},"));
            credits.grant(&line, later);
            credits.grant(&line, later);
            assert!(credits.0.len() <= IN_FLIGHT);
        }
        assert_eq!(credits.0.len(), IN_FLIGHT);
        assert!(!credits.consume(&data(0)[2..], later));
    }

    #[tokio::test]
    async fn local_desktop_sees_readiness_without_waiting_for_a_poll() {
        use tokio::io::{AsyncBufReadExt, BufReader};
        let mut node = local::network(Identity::generate());
        Arc::get_mut(&mut node).unwrap().private = false;
        let (client, service) = UnixStream::pair().unwrap();
        let job = tokio::spawn(desktop(node.clone(), service, "", true));
        let mut lines = BufReader::new(client).lines();
        async fn next(lines: &mut tokio::io::Lines<BufReader<UnixStream>>) -> String {
            timeout(Duration::from_millis(500), lines.next_line()).await.unwrap().unwrap().unwrap()
        }
        assert!(next(&mut lines).await.starts_with("READY"));
        assert_eq!(next(&mut lines).await, "PEERS\t");
        let id = [3; 16];
        let (tx, _rx) = mpsc::channel(24);
        node.peers.lock().unwrap().insert(id, Peer::new(String::new(), tx, true));
        node.changes.send_replace(1);
        let row = next(&mut lines).await;
        assert!(row.starts_with(&format!("PEERS\t{}:0", addr(&id))));
        {
            let mut peers = node.peers.lock().unwrap();
            let peer = peers.get_mut(&id).unwrap();
            peer.relay = true;
            peer.bulletins = true;
        }
        node.capabilities.send_replace(());
        let row = next(&mut lines).await;
        assert!(row.starts_with(&format!("PEERS\t{}:2", addr(&id))));
        drop(lines);
        job.await.unwrap().unwrap();
    }

    #[test]
    fn host_retry_respects_cooldown_and_backs_off() {
        for jitter in [0, 1, u32::MAX] {
            assert!(host_delay(0, jitter) > Duration::from_secs(6));
            assert!(host_delay(0, jitter) < Duration::from_secs(9));
            assert!(host_delay(1, jitter) < host_delay(4, jitter));
            assert!(host_delay(4, jitter) < host_delay(u8::MAX, jitter));
        }
    }
    #[test]
    fn membership_code_rejects_typos() {
        let raw = [0x6a; 16];
        let text = code(&raw);
        assert_eq!(decode(&text.to_lowercase()).unwrap(), raw);
        assert!(decode(&format!("A{}", &text[1..])).is_err());
        assert!(decode("lunch").is_err());
    }
    #[test]
    fn binary_pieces_preserve_the_exact_portal_payload() {
        let mut raw = vec![0u8; BLOCK];
        for (i, byte) in raw.iter_mut().enumerate() {
            *byte = (i % 256) as u8;
        }
        for marker in ["", "~"] {
            let text = format!(
                "{PIECE}\"{}\",\"{}\",95,\"{marker}{}\"]",
                "ea".repeat(32),
                "b5".repeat(8),
                data_encoding::BASE64.encode(&raw)
            );
            let mut frame = wire_message(&format!("\0G{text}")).unwrap().into_owned();
            assert_eq!(frame.len(), BLOCK + 44);
            assert_eq!(unpack_piece(&frame).unwrap(), text);
            assert!(unpack_piece(&frame[..44]).is_none());
            frame.push(0);
            assert!(unpack_piece(&frame).is_none());
            frame.pop();
            frame[3] = 96;
            assert!(unpack_piece(&frame).is_none());
            frame[3] = 0;
            frame[2] = 2;
            assert!(unpack_piece(&frame).is_none());
            assert!(pack_piece(&text.replace(",95,", ",96,")).is_none());
            assert!(pack_piece(&text.replace("b5b5", "not!")).is_none());
        }
        assert!(wire_message(&format!("\0G{PIECE}oops")).is_none());
        assert_eq!(wire_message("hello").unwrap().as_ref(), b"hello");
    }
    #[test]
    fn known_private_payloads_round_trip_without_base64_overhead() {
        for marker in ["", "~"] {
            let b64 = data_encoding::BASE64.encode(&vec![0xff; 24*1024]);
            for line in [
                format!("{{\"t\":\"data\",\"body\":\"{marker}{b64}\"}}"),
                format!("[\"reading1\",\"piece\",\"id\",0,\"{marker}{b64}\"]"),
                format!("[\"library1\",\"piece\",\"id\",1,\"{marker}{b64}\"]"),
            ] {
                let frame = pack_private(&line).unwrap();
                assert!(frame.len() < 25 * 1024);
                assert_eq!(unpack_private(&frame).unwrap(), line);
                assert!(unpack_private(&frame[..8]).is_none());
                assert!(unpack_private(&[frame, vec![0; MAX_LINE]].concat()).is_none());
            }
        }
        assert!(pack_private("{\"t\":\"text\",\"body\":\"abcd\"}").is_none());
        assert!(unpack_private(b"\0Bbad\0hello").is_none());
    }
    #[test]
    fn only_global_find_reports_quality_and_reserved_queue_pressure() {
        let mut node = local::network(Identity::generate());
        let n = Arc::get_mut(&mut node).unwrap();
        let id = [8; 16];
        let label = addr(&id);
        let (tx, _rx) = mpsc::channel(24);
        let mut peer = Peer::new(String::new(), tx.clone(), true);
        peer.bulletins = true;
        peer.relay = true;
        n.peers.lock().unwrap().insert(id, peer);
        let plain = format!("PEERS\t{label}:2\n");
        n.private = false;
        assert_eq!(peer_line(n, true), plain);
        n.measure(id, |link| {
            let start = tokio::time::Instant::now();
            let nonce = link.probe(start, true).unwrap().unwrap();
            link.reply(nonce, start + Duration::from_millis(270));
        });
        assert_eq!(
            peer_line(n, true),
            format!("PEERS\t{label}:2\t{label}:270\n")
        );
        assert_eq!(peer_line(n, false), format!("PEERS\t{label}:1\n"));
        while tx.capacity() > CHAT_RESERVE {
            tx.try_send((false, "test".into())).unwrap();
        }
        assert_eq!(peer_line(n, true), format!("PEERS\t{label}:2\t{label}:0\n"));
        assert_eq!(deliver(n, &label, "direct", false), (1, 1));
        n.private = true;
        assert_eq!(peer_line(n, true), plain);
    }

    #[test]
    fn global_file_channel_requires_an_upgraded_neighbor_and_find() {
        let mut node = local::network(Identity::generate());
        let n = Arc::get_mut(&mut node).unwrap();
        let id = [7; 16];
        let to = addr(&id);
        let (tx, mut rx) = mpsc::channel(24);
        n.peers
            .lock()
            .unwrap()
            .insert(id, Peer::new(String::new(), tx, true));
        let data = format!("[\"global1\",\"piece\",\"{}\"]", "a".repeat(21950));
        assert!(bulletin_line(&data));
        assert!(!bulletin_line(&format!("{data}\n")));
        assert!(!bulletin_line(&format!("{data}{}", "a".repeat(700))));
        assert_eq!(deliver(n, &to, &data, true), (0, 0)); // private
        n.private = false;
        assert_eq!(deliver(n, &to, &data, true), (0, 0)); // legacy
        n.peers.lock().unwrap().get_mut(&id).unwrap().bulletins = true;
        let envelope = "[\"global1\",\"mesh2\",1,0,[]]";
        assert_eq!(deliver(n, &to, envelope, true), (0, 0));
        n.peers.lock().unwrap().get_mut(&id).unwrap().relay = true;
        assert_eq!(deliver(n, &to, envelope, true), (1, 1));
        assert_eq!(rx.try_recv().unwrap(), (false, format!("\0G{envelope}")));
        assert_eq!(deliver(n, "*", &data, true), (0, 0));
        assert_eq!(deliver(n, "*", "[\"global1\",\"have\"]", true), (0, 0));
        assert_eq!(deliver(n, &to, &data, false), (0, 0)); // chat
        assert_eq!(deliver(n, &to, "ordinary message", true), (0, 0));
        assert_eq!(deliver(n, &to, &data, true), (1, 1));
        assert_eq!(rx.try_recv().unwrap(), (false, format!("\0G{data}")));
        assert_eq!(deliver(n, "*", "listing", true), (1, 1));
        assert_eq!(rx.try_recv().unwrap(), (false, "\0Wlisting".into()));
    }
    #[test]
    fn public_relay_stays_separate_from_direct_and_room_traffic() {
        let mut node = local::network(Identity::generate());
        let n = Arc::get_mut(&mut node).unwrap();
        let id = [7; 16];
        let (tx, mut rx) = mpsc::channel(24);
        n.peers.lock().unwrap().insert(
            id,
            Peer {
                bulletins: true,
                relay: true,
                ..Peer::new(String::new(), tx, true)
            },
        );
        let mut events = n.directory.subscribe();
        let mut local = n.inbox.subscribe();
        let dest = format!("~{}:0123456789abcdef", addr(&id));
        assert_eq!(deliver(n, "*", "room", false), (1, 1));
        assert_eq!(deliver(n, &dest, "room", true), (0, 0));
        assert_eq!(rx.try_recv().unwrap(), (false, "room".into()));
        n.private = false;
        assert_eq!(deliver(n, &addr(&id), "invite", false), (1, 1));
        assert_eq!(rx.try_recv().unwrap(), (true, "invite".into()));
        assert!(events.try_recv().is_err());
        assert_eq!(deliver(n, "*", "public", false), (1, 1));
        assert_eq!(rx.try_recv().unwrap(), (false, "public".into()));
        assert_eq!(
            events.try_recv().unwrap(),
            (n.id.addr(), true, "public".into())
        );
        assert_eq!(deliver(n, &dest, "from mesh", false), (0, 0));
        assert_eq!(deliver(n, "~bad:00", "x", true), (0, 0));
        assert_eq!(deliver(n, &dest, "x\ny", true), (0, 0));
        assert!(local.try_recv().is_err());
        assert_eq!(deliver(n, &dest, "from mesh", true), (1, 1));
        let (who, dm, body) = local.try_recv().unwrap();
        assert_eq!(who, id);
        assert!(!dm && !valid(&body, false));
        assert!(rx.try_recv().is_err() && events.try_recv().is_err());
    }
    #[test]
    fn ui_fields_are_bounded() {
        assert!(valid("hi", false));
        assert!(!valid("bad\tfield", true));
        assert!(!valid("x\ny", false));
        assert!(!valid(&"a".repeat(481), false));
        assert!(valid(&"a".repeat(4096), true));
        assert!(!valid(&"a".repeat(MAX_LINE + 1), true));
    }
}
