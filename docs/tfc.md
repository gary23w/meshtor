# Peer protection and offline file transfer

**The current source protects every MeshTor peer link by default.** Start Global, join a private Internet or connect over LAN as usual. The terminal commands use the same protection. There is one Global discovery pool. A private invitation still grants access to its own group. No extra boot choice, account or discovery service is needed.

The [0.7.1 image](https://github.com/gary23w/meshtor/releases/tag/v0.7.1) shipped an earlier opt-in design. Use the updated build at both ends and on relays. A link to an old build fails during authentication. There is no attempt to send traffic under the older format. MeshTor draws on [Tinfoil Chat](https://github.com/maqp/tfc) and has its own wire format. This integration has no independent security audit.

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

Run `status` to see the peer count on Global. The handshake binds both ends to MeshTor link v4. After key confirmation each direction writes a 1,992-byte authenticated record on an 80 ms schedule. Blank slots carry encrypted cover. A large frame spans several records. The length and padding are encrypted. Each side uses [Noise rekey](https://noiseprotocol.org/noise.html#rekey) on the corresponding direction after each successful record. A delayed write does not cause a catch-up burst.

**On a metered connection, count idle time.** The following upper bounds include both directions and exclude Tor and other network overhead.

| Connected links | Per minute | Per hour |
| --- | ---: | ---: |
| 0 | 0 B of link cover | 0 B of link cover |
| 1 | 2.99 MB | 179.28 MB |
| 4 | 11.96 MB | 717.12 MB |

Global normally targets four peers and admits up to eight. The service limits the total to 16 paced links to leave space for private connections and directory handoffs. Additional CLI processes have separate budgets. A full process refuses new links. Each circuit counts separately. A direction can carry about 24 KiB/s of payload at most. Small frames, relays and congestion can reduce throughput. External web transfers do not go through this scheduler, but share the network connection.

Observers can still see discovery, connection timing, circuit behavior, stalls and session duration. Relays handle routing metadata. Tor may combine or delay records. Key updates do not repair a compromised endpoint.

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

Run `python3 -m unittest tests.test_tfc tests.test_mail tests.test_internets`. After building, run `python3 tests/tfc_pair.py out/bin/live out/bin/meshtor` and `python3 tests/live_internets.py --offline out/bin/live`. These checks use isolated loopback services and synthetic data. No special protection flag is needed.

On Linux with user and network namespaces enabled, run `bash tests/tfc_isolation.sh` as a normal user. It loads the offline rules only inside a disposable network namespace and checks both IP families against a dummy interface and loopback.

The following tests contact Tor with temporary identities and isolated discovery labels. They can take several minutes. The browser check sends TLS requests to the Tor Project and checks that the gateway stops serving a revoked session.

```sh
python3 tests/live_internets.py --live-tor out/bin/live
python3 tests/live_global_web.py --live-tor out/bin/live
python3 tests/live_global_web.py --live-tor out/bin/live --with-peer
```
