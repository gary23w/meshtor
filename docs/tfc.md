# Peer protection and offline file transfer

**Standard is the default.** Start Global, join a private Internet or connect over LAN as usual. Every peer link uses encrypted, padded records with key updates. Standard sends when there is data, plus periodic heartbeats. Timing and volume can reveal activity. To add a fixed schedule and cover traffic, turn on **Settings → Config → TFC mode**, or search for **TFC**. The same switch appears in Privacy. Both settings use one Global discovery pool. A private invitation still grants access to its own group.

On a Tor boot, wait for **TOR READY** before changing the mode. Config shows **Peer settings unavailable** while the service connects. The owner controls outgoing timing on this machine. Changing it affects existing desktop peer links and future connections, including after Internet recovery. It does not recall bytes already sent. The setting persists on an installed system. A new live boot starts in Standard. Run `meshtor config tfc` to check the setting, `meshtor config tfc on` to enable it and `meshtor config tfc off` to return to Standard. An independent terminal network command inherits the setting at launch. Restart that command to pick up a change. Use `meshtor tfc serve --password -` or `meshtor tfc connect - -` to request cover for that command explicitly.

**For cover in both directions, enable TFC on both machines.** One peer cannot enable cover or a faster rate on another machine. Config shows how many connected links report incoming cover. This is the peer's report, not independent verification of its timing. A change of mode is visible. Cover cannot prevent all traffic analysis or guarantee anonymity. Public posts remain public.

The [0.7.1 image](https://github.com/gary23w/meshtor/releases/tag/v0.7.1) shipped an earlier opt-in design. Versions 0.7.2, 0.7.3 and 0.7.4 share link v6. Use 0.7.4 on both machines for adaptive file requests and the private reconnect changes. A link to a pre-0.7.2 build fails during authentication. There is no attempt to send traffic under the older format. MeshTor draws on [Tinfoil Chat](https://github.com/maqp/tfc) and has its own wire format. This integration has no independent security audit.

## What uses the protected links

| Activity | What to expect |
| --- | --- |
| Global | The usual peer introductions, public posts, replies, signed listings, pages and relay traffic use protected links. Public posts remain public. |
| Private | Rooms, Files, Internet pages, designs, libraries and other mesh data use the same transport. Private boot still skips Global discovery. |
| Local network | LAN peer links use the same format. Nearby computers can see local IP addresses. The LAN boot has no Tor or public web gateway. |
| Terminal and applications | Games, directories, private chat, routing, keepalives and forwarded streams use protected links, including the standalone CLI's external Tor SOCKS option. |
| Web, Mail and other external services | Web browsing, external DNS, provider Mail, Agent Garrett and Steam keep their Tor gateway when allowed. Websites and mail providers receive their normal protocols. The peer layer ends at the MeshTor peer. |

Global web access works with zero peers. Check **Internets** for the current web and public DNS permission. Switching to a newly created private Internet starts with both off. You can enable them there. Closing access revokes the gateway. A failed Tor connection cannot be replaced by a direct connection from the desktop.

## Bandwidth and privacy

Run `status` to see the Global peer count. Link v6 uses encrypted 498-byte records in both modes. A record can carry several frames, part of a large frame or just cover. After each authenticated record the corresponding direction advances its key using [Noise rekey](https://noiseprotocol.org/noise.html#rekey). Upgrade pre-v6 peers and relays together.

**Standard** has no fixed stream of idle cover. An otherwise silent sender writes a heartbeat about every 15 seconds. Peer discovery, quality checks, routing and Tor also consume bandwidth. Transfer speed depends on the path, devices, application limits and other traffic.

**TFC starts at steady speed.** Each enabled sender schedules one record every 80 ms regardless of data, about 22.41 MB/hour per outgoing link. Missed slots are skipped. The figures below assume **both peers enable steady TFC** and include both directions in decimal MB before Tor, discovery, retransmissions and other network costs. With no peers the gateway can still browse over Tor.

| Links | Per minute | Per hour |
| --- | ---: | ---: |
| 0 | 0 B of link cover | 0 B of link cover |
| 1 | 0.747 MB | 44.82 MB |
| 4 | 2.988 MB | 179.28 MB |

The earlier development build used 717.12 MB per hour across four links. The savings come with a smaller steady payload budget of about 5.85 KiB/s per direction per link. A fresh 1 MiB of incompressible data needs at least 175 seconds at that rate. Public text and selected file blocks can be compressed independently. A repeated block with the same length and digest in the current manifest only needs one verified copy. Clearing it drops that data. These optimizations leave credentials and browser streams alone.

### Transfer a file

In a private room, choose **Files → Host files**. You can offer up to 12 files of up to 1 GiB each. Small snapshots share a 16 MiB memory budget. Larger offers retain a read-only file descriptor. Keep the source available and unchanged. The sender checks each requested window against the original digest for that window. Changing a window stops its transfer.

The reader can start a second 96 KiB request while the first reply is in transit. As the sender supplies receipts and the reader accepts consecutive blocks, updated peers can gradually expand from four to eight requests in flight. This helps when a long round trip would leave the sender waiting. It cannot speed up an already full circuit. With a 0.7.3 peer the limit stays at four. A 0.7.2 peer uses the earlier schedule.

Each requested block has a one-use allowance on the same private link, bound to its file ID and offset. The sender still limits bursts and the receiver keeps the existing five-second traffic limits. Slow transfers and restarts fall back to one request at a time. File requests never enable fast TFC or change the cover schedule.

**Keep both private Chat windows open.** When Internet access returns, Chat automatically reopens the same room in its original role. The window keeps a temporary random secret in memory so the local service can restore that window’s identity after a restart. Each new window gets a different identity, even with the same invitation. The recovery secret stays on the device and is never added to saved networks. Room members can recognize a returning window.

When you join a new private Chat room and the host is slow to appear, the service can switch to a fresh Tor isolation group once on a scheduled retry after 13 seconds. This applies only to the host from your invitation. The same retry limits, authentication and timing settings apply.

An Internet connection can return before a private host is reachable over Tor. A joiner that previously connected can try up to three fresh isolated Tor sessions on its usual retries. Only the original private host is eligible. Allow several minutes for the host to become reachable again. The sender and receiver keep their own Standard or TFC choices.

Files waits for the same authenticated sender, offer, name, size and SHA-256. With updated peers, the first request after reconnection skips blocks already received. An older sender may repeat part of a window. The reader ignores duplicate blocks, retries gaps and preserves the bytes it has accepted. While the sender is offline, a paused download retains its space until you cancel or close the room. The three-minute stall timer applies while the peer is connected. Withdrawing an offer while connected or replacing it with a changed offer cancels the download. Closing either room window or rebooting ends automatic recovery.

Downloads above 16 MiB use a hidden temporary file beside the destination. Choose a local filesystem that supports hard links and has enough free space. A live system may use RAM for that space. The receiver checks the final SHA-256 before making the destination available. Existing names are never overwritten. A crash may leave a hidden partial file. A matching digest confirms the offered bytes, never the safety of their contents.

### Offer a faster minute in TFC mode

With TFC on, choose **Offer a fast minute** in Config or Privacy, or run `meshtor speed fast`. Check `meshtor speed` for the remaining time and number of accepting links. Run `meshtor speed steady` or choose **Return to steady** to stop early. The other side must also offer. A remote peer, a web page or a new download cannot turn on your offer. Changing the rate is visible. It applies to any consenting link in that service, including new connections during the minute. Disabling TFC cancels outstanding offers. The standalone terminal commands have their own process. Run `meshtor fast serve --password -` and `meshtor fast connect - -` to start a one-time offer at the first authenticated connection.

During the overlap, each direction schedules 40 records every 40 ms. **Budget up to 59.76 MB per accepting link per minute plus overhead, even when idle.** Four accepting links can use 239 MB in that minute. The payload ceiling is about 468 KiB/s per direction per link. Slow paths, small frames, relay hops and congestion can lower throughput. Each hop has its own agreement. Expiry returns that connection to steady without dropping the session. Cover does not guarantee constant timing outside MeshTor. Tor can combine or delay records.

Global targets four peers and admits up to eight. The process allows 16 total links including private connections, parallel circuits and directory handoffs. A full process refuses new connections. Web and external Mail use the Tor gateway and share the underlying network. Discovery, link lifetime, circuit behavior and stalls remain observable. Relays can see routing metadata. Key updates cannot repair a compromised endpoint.

## Offline roles

On the live image choose **Offline file transfer**. The **Source** can make keys and seal files. The **Destination** can verify and open packets. Both disable networking. A regular MeshTor OS session can copy or carry encrypted packets. It cannot use the handoff commands to unlock a key.

## Move an application file across separate machines

Use a dedicated random key per contact and direction. Generate the key on a trusted source, provision an identical copy directly on the offline destination over a trusted separate channel, and communicate its strong password separately. Never take the key or password to the networked relay. Compare the full printed fingerprint with the recipient independently. Keep the key and its receipt files on private writable storage. A live session loses RAM-backed files on shutdown.

On the **source**, export any message, document, page or application data to a file. These commands prompt for the key password without putting it in the command line.

```sh
meshtor tfc keygen outbound.key
meshtor tfc fingerprint outbound.key
meshtor tfc seal outbound.key report.txt delivery.mtp
```

Move only `delivery.mtp` across the one-way boundary. The **networked computer** can make a new copy with `meshtor tfc relay delivery.mtp forward.mtp`. This checks the format only. It cannot authenticate the contents. In a private room open **Files → Host files** and choose the packet. Use a neutral name. Other members can see the outer file name, padded size and transfer timing. The recipient saves the packet and passes it to the offline destination.

For an existing binary pipe or data-diode adapter use `meshtor tfc emit delivery.mtp` on the sending side and `meshtor tfc collect received.mtp` on the receiving side. Emit writes one four-byte big-endian size followed by the packet to standard output. Collect reads exactly one such record from standard input. Neither command writes back to the other end. Use a raw binary pipe, without terminal translation. There is no acknowledgement or automatic retransmission. Keep the original encrypted packet for a manual retry.

On the **destination** use a new output path.

```sh
meshtor tfc fingerprint inbound.key
meshtor tfc open inbound.key received.mtp report.txt
```

The destination checks the entire packet before writing plaintext. Nothing opens automatically. Inspect content before using it. A valid packet proves possession of the shared key. It cannot distinguish different holders of that key.

### Carry a packet by email

Use **Mail** on a networked computer with web access. **Compose → Packet** inserts a single 64 KiB packet in an empty draft. The composer shows a summary. Choose **Remove packet** to return to editing text. The largest plaintext that fits is 65,484 bytes. Choose a neutral subject, check the recipient and press **Send**. In the receiving mailbox choose **Save packet** and transfer the file to the destination. **Save packet** checks the outer format only. Mail never asks for the offline key. Providers can see addresses, subject, timing and the encoded packet. A provider may change or truncate the body. Verification then fails on the destination.

### Storage and trust limits

The key file uses Argon2id and XChaCha20-Poly1305. File packets use XChaCha20-Poly1305 with a fresh 24-byte nonce and padding to 64 KiB multiples, capped at 16 MiB including 52 bytes of overhead. No source filename or file type is embedded. The handoff uses a static shared key. Compromising it can expose past packets. Generate a new key to rotate it. There is no post-quantum key exchange.

The destination writes a hidden receipt beside the key before releasing plaintext. Deleting receipts, rolling back storage, or opening a copy in a different directory or device defeats the local replay check. An interrupted write can consume a receipt. Keep the original on the source and seal it again in that case.

Offline boot disables NetworkManager and MeshTor network services, and drops non-loopback IP traffic. Software checks and a firewall cannot enforce a physical one-way connection. Removable media can carry malicious content in either direction. Strong separation requires separately trusted machines and appropriate hardware. A single computer can still expose its memory, disk and keys to compromised software. This implementation provides no TFC data-diode drivers, Qubes integration, or protection against a compromised administrator.

## Local verification

Run `python3 -m unittest tests.test_tfc tests.test_shelf tests.test_mail tests.test_internets`. On the Linux build host, run `python3 tests/tfc_pair.py out/bin/live out/bin/meshtor`, `python3 tests/peer_modes.py --offline out/bin/live` and `python3 tests/live_internets.py --offline out/bin/live`. These checks use isolated loopback services and synthetic data. The paired test combines multiple offline roles in a fixture. An ordinary MeshTor OS boot denies offline key operations.

On Linux with user and network namespaces enabled, run `bash tests/tfc_isolation.sh` as a normal user. It loads the offline rules only inside a disposable network namespace and checks both IP families against a dummy interface and loopback.

The following tests contact Tor with temporary identities and isolated discovery labels. They can take several minutes. The browser check sends TLS requests to the Tor Project and checks that the gateway stops serving a revoked session.

```sh
python3 tests/live_internets.py --live-tor out/bin/live
python3 tests/peer_modes.py --live-tor out/bin/live
python3 tests/live_global_web.py --live-tor out/bin/live
python3 tests/live_global_web.py --live-tor out/bin/live --with-peer
```
