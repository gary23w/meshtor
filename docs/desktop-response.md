# Testing desktop and Web response

Use the same ISO, CPU count, memory, display size and host load when comparing graphics options. Record the driver's name separately from frame rates. Run the [graphics checks](graphics.md) alongside these tests to distinguish typing delays from animation pauses.

## Local targets

| Check | Threshold | What the host observes |
| --- | ---: | --- |
| App launch | 1,000 ms | The new window covers a central Home tile |
| Internets content | 2,500 ms | The local library heading appears |
| Navigation, filtering and scrolling | 100 ms | The content changes after an input event |

These engineering targets draw on [RAIL response guidance](https://web.dev/articles/rail) and [web.dev loading guidance](https://web.dev/articles/lcp). Use the nearest-rank 95th percentile and count every missing response as a failure. With three launches this checks the slowest of the three. Also inspect the worst individual delay. A percentile can hide a long pause.

Window feedback can precede readiness. The host samples the QEMU window on a private X server. Timing excludes the physical monitor and Windows desktop composition. These checks measure local UI latency. They cannot establish real-user [Interaction to Next Paint](https://web.dev/articles/inp), Largest Contentful Paint, Tor transfer speed or an overall certification.

## Repeating a run

Use the isolated Xvfb and disposable QEMU setup required by [display_input.py](../tests/display_input.py). Disable networking with `-nic none`, boot the standard live entry, and use [Loom](desktop.md#choose-an-appearance) at 1280 × 800. Keep other windows clear of the guest. No input test should run on a personal desktop. Start each test with a fresh guest.

1. Set `REPO` to the absolute path of the checkout. Run `python3 "$REPO/tests/display_input.py" --disposable` from the probe working directory. This measures navigation and typing in Home, the address bar and Terminal.
2. With Home in front, add `--apps` to time three passes through Internets, Chat, Games, Friends, Files, Tools, Terminal, Web and Editor. The [app probe](../tests/app_latency.py) also scrolls the local page and visits six Home sections.
3. To test a longer page, run [web_interaction.py](../tests/web_interaction.py) inside the offline guest first. It uses the bundled WebKit view to display 1,000 generated entries in memory. Run the host probe with `--disposable --web`. It checks the page reaches both edges, then watches the result rows during 24 filter changes and 24 page scrolls.
4. To include the selection and scroll checks in the Python suite, set `MESHTOR_TEST_DISPLAY` to the same private X display as `DISPLAY`. Run `python3 -B -m unittest discover -s tests` from the checkout. No live chat session is needed.

Keep the app probe and display script together. For hosts using different display IDs or temporary paths, keep the isolation checks matched to the disposable test environment.
