# Can peers reduce loading time?

Sites can now [opt in to public asset packs](site-images.md). Readers fetch the complete signed pack on Global and explicitly open the site with it. The live origin must approve the exact pack before the browser can use it. The [new trials](site-images-live.md) separate setup traffic, ordinary Tor browsing, participating pages and time to discover peers.

The [Global pages implementation](global-pages.md) lets readers fetch a signed public page from up to three compatible neighbors at a time. The [live scaling results](global-scaling.md) measure transfers of the same page with different numbers of providers and simultaneous readers, alongside separate browser visits over Tor.

For ordinary browsing, the size of Global does not determine page speed. [MeshTor Web](../rootfs/usr/local/lib/meshtor/destinations.py) asks [the local gateway](../src/gateway.rs) for an isolated route. The browser's origin connections go over Arti. Public peers do not fetch the user's URL or relay their browsing session. A new user can open a website before finding a neighbor.

In 0.6.3, [user-created Tor Internets](../rootfs/usr/local/lib/meshtor/hub.py) can share a collection signed by that Internet's owner. The [file scheduler](../rootfs/usr/local/lib/meshtor/library.py) can request different blocks from up to three providers for larger transfers. This needs available members sharing the same collection. A request is visible to the peer serving it. Ordinary tabs never advertise their visits to find a matching copy.

See [the peer transfer results](atlas-preview.md#peer-transfers) and [the live onion navigation measurements](onion-navigation.md) for the difference between fetching shared files and waiting for a site's first connection.

## Reading preview

The [new reading preview](reading-preview.md) implements a separate protocol for opt-in public text, with a fresh signed manifest from the Internet owner. It also measures real HTTPS and onion page loads. The historical CSS experiment below is still a test-only fixture.

## A three-guest experiment

We tested an alternative for **publisher-approved public artifacts**. Only the test harness implements it. No component of this experiment is installed in the daily ISO.

Three private-mode KVM guests ran independent Tor clients. A publisher opened a fresh MeshTor Internet using the room protocol. A replica and reader joined it. The replica first downloaded eight static blocks from the publisher over Tor, verified them against a pinned test manifest and advertised availability to its direct neighbors. The reader waited for two distinct live providers. For each trial it fetched and verified all 131,064 bytes afresh, assembled a synthetic HTML document containing the CSS and waited for WebKit to report completion and the expected title. No web user supplied this content. Nothing was sent to Global.

| Test with connected peers | First verified block, median | All blocks verified, median | WebKit completion, median | Three completion times, ms |
| --- | ---: | ---: | ---: | --- |
| Publisher | 810 ms | 1,253 ms | 1,271 ms | 1,271, 1,305, 1,267 |
| Replica | 522 ms | 875 ms | 888 ms | 892, 888, 769 |
| Four blocks per source | 510 ms | 1,145 ms | 1,164 ms | 987, 1,164, 1,263 |
| Split with a second source available after 1.6 s | 543 ms | 993 ms | 1,014 ms | 1,014, 868, 1,145 |

The fastest single source completed the page about 30% sooner than the publisher on this run. The fixed split reduced time to the first piece and took longer to finish than the replica alone. The second-source deadline never fired in these three successful trials. Those samples cannot show a benefit from retrying. The reader received 48 blocks from each source in total. The publisher also supplied eight blocks to seed the replica, which took 2,173 ms.

In a separate preliminary run the first two completions were 1,064 ms from the publisher and 1,250 ms split. A replica-only transfer then exceeded 14 seconds. The updated test records misses and continues. Three observations per mode cannot establish a typical Tor speed or a reliable improvement.

The measurements omit boot, initial discovery, publishing, the time to acquire a trusted manifest, the cost of seeding and a cold WebKit launch. They compare established **private onion peer streams** carrying an artificial workload. They are not HTTP benchmarks, general onion-site load times, screen paint times or evidence of reduced total bandwidth. A hot replica consumes additional bandwidth and the private-room test format adds base64 overhead.

## How to apply the result

1. **Start with signed opt-in content.** Good candidates include MeshTor Internet assets, a publisher's public documentation, large release artifacts and application packages with independently verified package metadata. Ordinary web navigation, searches, forms, personalized pages, cookies and account traffic stay with their origin. Do not intercept TLS. Respect HTTP caching restrictions including `no-store` and `private`. [HTTP caching rules](https://www.rfc-editor.org/rfc/rfc9111.html)
2. **Authenticate the publisher separately.** A real manifest needs an authentic origin or previously pinned owner key, object digests, resource type and length, expiry and rollback protection. TLS to a random replica cannot establish who published its bytes. The experiment uses test digests delivered with the fixture. [Hypercore](https://github.com/holepunchto/hypercore) illustrates verified partial replication.
3. **Retain Tor transport.** Borrow topic discovery from [Hyperswarm](https://github.com/holepunchto/hyperswarm). Exchange bounded availability messages only on existing encrypted connections inside the same Internet. [HyperDHT](https://github.com/holepunchto/hyperdht) normally uses UDP hole punching, while [Tor SOCKS](https://spec.torproject.org/socks-extensions.html) lacks UDP association. Direct peer connections disclose network addresses. No new network exceptions are needed for the test.
4. **Protect reading habits.** Even an opaque object hash can reveal a known page. A peer sees requests and timing. Never announce browsing history or look up URL-derived public topics. Keep caches partitioned by Internet and publisher. Consider distributing an entire small public collection independently of visits, with explicit data and bandwidth limits. Do not seed private or personalized responses.
5. **Make one good source sufficient.** Start from an already connected provider. Compare observed delivery times in memory, favor the faster provider, and request only missing blocks when a transfer stalls. Never delay an ordinary first visit for discovery. Avoid parallel requests for small assets. Bound retries and total extra bytes. Reject invalid pieces and discard pending work on network changes.
6. **Measure the slow cases.** Compare cold and warm first readable text, completion, failed loads, p95, bytes per successful visit, data served to peers and CPU use under contention. Test low-memory devices, slow links and a disappearing replica. Keep origin-only navigation as the baseline and default until representative trials show a benefit with acceptable privacy costs.

## Reproducing the private experiment

[swarm_vm.py](../tests/swarm_vm.py) is a disposable guest probe. Create an isolated test root and run `python3 tests/swarm_vm.py --make-fixture` from the staging directory containing `root/usr/local/lib/meshtor`. Copy the probe into that test tree. Use a fresh fixture per group, the private-only boot and three diskless QEMU guests with distinct virtual network addresses. Set SMBIOS products to `MeshLab1`, `MeshLab2` and `MeshLab3` with `-smbios type=1,product=MeshLab1` and the corresponding values. From each test desktop run `python3 -I -B /usr/local/lib/meshtor/swarm_vm.py --disposable` as the unprivileged user once the MeshTor control socket is available. Start within the same minute. Collect only the numeric test records and destroy the private test ISO and temporary guests afterward. The test image contains a shared disposable membership secret. Never distribute it.
