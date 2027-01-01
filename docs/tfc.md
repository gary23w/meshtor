# TFC protection in MeshTor OS

This experimental profile has two independent uses. A networked computer can mask MeshTor links. Separate offline computers can seal and open files from any application. Both are opt-in. Existing Global, Private, LAN, installed-system and recovery choices keep their existing defaults.

The design draws on [Tinfoil Chat](https://github.com/maqp/tfc). MeshTor uses its own protocol. It cannot exchange messages with Tinfoil Chat. No independent audit has established the security of this integration.

## Choose a boot role

On a live image built from this source, choose **Experimental TFC** at the end of the boot menu. Run `status` to check the current role.

| Role | Available | Unavailable |
| --- | --- | --- |
| TFC Global | Separate TFC discovery over Tor, public conversations, listings, public pages, files and invitations | Ordinary Global peers, public web gateways, handoff keys |
| TFC Private | Invitation-only Tor rooms and Internets with other TFC peers | Global discovery, public web gateways, handoff keys |
| TFC Source | Create a key, check fingerprints, seal files, emit packets | Receiving packets, opening files with the handoff tool, network services |
| TFC Destination | Collect, verify and open packets, check fingerprints | Sealing and emitting packets, network services |

Use the same TFC profile family on both sides. A private invitation still needs its usual secret. Share it privately and tell the recipient to choose TFC. Public posts are readable by other members. Link encryption cannot make a public audience private. The TFC Global pool can be empty even when ordinary Global has peers.

### What travels over masked links

The shared transport carries introductions, routing, keepalives, public relay traffic, Chat, private Files, pages, themes, libraries, games and forwarded mesh streams. The CLI bridge requires TFC for terminal network commands during either networked TFC boot. A regular build can also opt in per command with `meshtor tfc serve --password -` and `meshtor tfc connect - -`.

The TFC profile uses a distinct Noise prologue. A mismatch fails during authentication. It never retries using ordinary v3 framing. After key confirmation, each direction sends a padded 1,992-byte encrypted record with a target spacing of 80 milliseconds, even when idle. Large frames span multiple records. Padding, cover and length are inside authenticated encryption. The [Noise rekey operation](https://noiseprotocol.org/noise.html#rekey) advances that direction after each successful record. A busy or slow link can stall. Missed slots do not trigger a catch-up burst.

Budget up to **2.99 MB per minute per connected link** counting both directions, plus Tor and network overhead. Each process allows eight paced links. Global neighbors and private rooms share the desktop service's eight slots. A full service refuses new links. For a dedicated room, use TFC Private. Additional CLI processes have their own budgets. Peak payload is roughly 24 KiB/s per direction per link. Connection times, discovery, number of links, pauses, congestion and session duration can still be observed. Tor may buffer, combine or delay writes. Rekeying alone cannot recover from a compromised endpoint.

### Web, Mail, DNS and other applications

Only the mesh path has matching software at both ends. During a networked TFC boot the gateway refuses external web routes, browser requests and public DNS. It does not listen on the SOCKS or HTTP proxy ports. Local `.mesh` pages and names remain available. Provider Mail, remote Agent Garrett requests, conventional onion websites and apps needing public Internet access stay offline. The portal cannot re-enable those routes. The ordinary boot options remain available when you need external access.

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

Use **ordinary** Mail on a networked computer with web access. **Compose → Packet** inserts a single 64 KiB packet in an empty draft. The composer shows a summary. Choose **Remove packet** to return to editing text. The largest plaintext that fits is 65,484 bytes. Choose a neutral subject, check the recipient and press **Send**. In the receiving mailbox choose **Save packet** and transfer the file to the destination. **Save packet** checks the outer format only. Mail never asks for the offline key. Providers can see addresses, subject, timing and the encoded packet. A provider may change or truncate the body. Verification then fails on the destination.

### Storage and trust limits

The key file uses Argon2id and XChaCha20-Poly1305. File packets use XChaCha20-Poly1305 with a fresh 24-byte nonce and padding to 64 KiB multiples, capped at 16 MiB including 52 bytes of overhead. No source filename or file type is embedded. The handoff uses a static shared key. Compromising it can expose past packets. Generate a new key to rotate it. There is no post-quantum key exchange.

The destination writes a hidden receipt beside the key before releasing plaintext. Deleting receipts, rolling back storage, or opening a copy in a different directory or device defeats the local replay check. An interrupted write can consume a receipt. Keep the original on the source and seal it again in that case.

Offline boot disables NetworkManager and MeshTor network services, and drops non-loopback IP traffic. Software checks and a firewall cannot enforce a physical one-way connection. Removable media can carry malicious content in either direction. Strong separation requires separately trusted machines and appropriate hardware. A single computer can still expose its memory, disk and keys to compromised software. This implementation provides no TFC data-diode drivers, Qubes integration, or protection against a compromised administrator.

## Local verification

Run `python3 -m unittest tests.test_tfc tests.test_mail tests.test_internets`. After building, run `python3 tests/tfc_pair.py out/bin/live out/bin/meshtor`. Supply `--legacy /path/to/previous/live` to check ordinary interoperability in both host roles. The pair test uses isolated loopback services and synthetic data. It does not contact Tor or send mail.

On Linux with user and network namespaces enabled, run `bash tests/tfc_isolation.sh` as a normal user. It loads the offline rules only inside a disposable network namespace and checks both IP families against a dummy interface and loopback.

Run `python3 tests/live_internets.py --tfc-offline out/bin/live` for a two-peer check of private pages and local DNS. The `--tfc-tor` variant uses Tor, temporary identities and a separate discovery label to test signed listings, a private Internet and a multi-block Global page. It can take several minutes. Neither test joins the production Global pool.
