# MeshTor OS 0.7.0 · Demos and designs

**[Download the offline demos and design kit (ZIP, 1.9 MB)](demos/meshtor-demos-0.7.0.zip?raw=1)** · [Get the OS](../README.md) · [All guides](README.md)

Extract the whole ZIP and open **`index.html`** in a browser. Each demo uses sample data and resets on reload. You can explore without an account, network connection or virtual machine. The [native apps](#desktop-and-apps) and [games](#games-and-graphics) run on MeshTor OS.

## Studio

Choose **Studio → Exchange**. Paste a code from this table into **Try a friend’s print** and select **Preview print**. Change the paper or ink under **Design**, then choose **Exchange → Show postcard**. The ZIP includes all three original PNGs in the `postcards` folder.

| [Breakwater · Salt](demos/breakwater.png) | [Last train · Midnight](demos/last-train.png) | [Glasshouse · Moss](demos/glasshouse.png) |
| --- | --- | --- |
| [![A lighthouse and a red sail](demos/breakwater.png)](demos/breakwater.png) | [![A train on a viaduct under a full moon](demos/last-train.png)](demos/last-train.png) | [![The sun behind a greenhouse](demos/glasshouse.png)](demos/glasshouse.png) |
| `print1-000110-aa381b` | `print1-112001-ffc270` | `print1-220210-d5e87f` |

**Try a print swap.** Make a night version of Breakwater. Copy the code, reload the demo and preview your print as a friend would. A print code carries design choices. Joining an Internet takes a separate invitation. [Make and trade prints](studio.md)

| [Keep a design in Collection](workshop.md#the-print-drawer) | [Collect and pin a stamp](studio.md#collect-stamps) |
| --- | --- |
| ![Print drawer with two saved designs](demos/collection.png) | ![Glasshouse beside the six optional stamp challenges](demos/stamps.png) |

## Ferry Club

Enter the fictional print room as a visitor. Choose **Try challenge → Back to design**. Select **Midnight** paper, then **Check stamp → Keep stamp**. You can keep the Night passage stamp without changing your apps.

[![Ferry Club with Mara’s host card, Night passage and three prints to remix](demos/ferry-club.png)](demos/ferry-club.png)

Use **Edit as owner** at the top of the page. In **Studio**, draw the ferry in **Pages**, create a portrait in **Profiles**, or open **Exchange** to change the club show. Switch back to the visitor view to inspect your work. [Walk through Workshop](workshop.md)

| [Draw the masthead](demos/pages.png) | [Make a profile](demos/profiles.png) |
| --- | --- |
| ![Four-ink ferry banner and its front page preview](demos/pages.png) | ![Pixel portrait and the sample portside profile](demos/profiles.png) |
| [Set a print challenge](demos/night-passage.png) | [Curate a gallery](demos/gallery.png) |
| ![Editing the Night passage ticket stamp](demos/night-passage.png) | ![Choosing a print and crediting its artist](demos/gallery.png) |

## Design stacks

Open **Design stacks**. Close [Personal settings](demos/design-stack.png) to see Harbour Post. Reopen settings with the sliders at the top right and choose **Late edition**. Choose **My settings** to return to the original layout.

| [Harbour Post](../profiles/harbour/design.json) | [Late edition](../profiles/press/design.json) |
| --- | --- |
| ![Harbour Post with a hand-drawn ship and flag](demos/harbour-post.png) | ![Late edition with a dark reading list](demos/late-edition.png) |
| Gazette layout, ferry artwork and a custom stamp book | Carbon paper, a reading list and no stamps |

**Edit the examples.** See `design-kit/README.txt` in the ZIP. It includes the two designs, the [Proof sheet generator](../profiles/generator/proof.lua) for Lua 5.4, the compiler and the files needed to rebuild the demos. For a bootable system with your own tools, follow the [build profile guide](designs.md).

## Internets

Open **Internets** and select **Orchard** under **My Internets**. Open `garden.mesh` to read the sample sensor. Switch between Global, Private only and Offline LAN at the top. The demo simulates connections and publishing. Use the [network guide](networks.md) to connect actual devices.

| [Web on the standard desktop](desktop.md#browse-onion-sites) | [Private startup with Harbour Post](designs.md#private-boot) |
| --- | --- |
| ![The Web library with the globe and Hacker News](loom-web.png) | ![A private invitation prompt over the Harbour Post lighthouse](demos/private-harbour.png) |

## Desktop and apps

**Studio → Desktop** previews the wallpaper, taskbar and shortcuts. Boot the [live ISO](installation.md#first-boot) to apply them to the desktop. The examples below show how a print can change from one app to the next.

| [Arrange the taskbar](workshop.md#desktop-and-start) | [Open Home on Glasshouse](demos/glasshouse-home.png) |
| --- | --- |
| ![Night train preview with the taskbar along the top](demos/desktop.png) | ![Glasshouse wallpaper behind the open Start panel](demos/glasshouse-home.png) |
| [Chat with a profile](demos/room.png) | [Mail with stationery](demos/inbox.png) |
| ![Last train in Chat with a sample profile card](demos/chat.png) | ![Red sail stationery on a sample message](demos/stationery.png) |
| [Games in Last train](demos/games.png) | [Tools in Glasshouse](demos/tools.png) |
| ![Games with flight games, Luanti and puzzles](demos/games.png) | ![Tools with the greenhouse illustration](demos/tools.png) |

[Glasshouse wallpaper](demos/glasshouse-wallpaper.png) · [Eclipse](../rootfs/usr/local/share/meshtor/wallpapers/eclipse.png) · [Emerald](../rootfs/usr/local/share/meshtor/wallpapers/emerald.png) · [Choose a desktop theme](desktop.md#choose-an-appearance)

### Window names and icons

Compare the same open apps on Loom, Agent Garrett and 0rcus. Each icon keeps its shape as the palette changes. Click **⇥** beside the clock for the [logout confirmation](demos/logout.png).

[![Loom taskbar with Orbit catch, Games, Tools, Friends, Mail, Web and Chat](demos/taskbar.png)](demos/taskbar.png)
[![The same windows on the monochrome Agent Garrett taskbar](demos/taskbar-garrett.png)](demos/taskbar-garrett.png)
[![The same windows on the amber 0rcus taskbar](demos/taskbar-orcus.png)](demos/taskbar-orcus.png)

[Files and Editor](demos/taskbar-files.png) show the current folder and document. [Signing in to Garrett](garrett-private-dark.png) gives you three distinct windows with separate icons for **Tool selection**, **Agent Garrett** and **Web · Garrett**.

## Games and graphics

From **Start → Games**, choose **Meridian Rush** or **Vesper Patrol** and press **Enter**. Use the arrow keys to steer. **Space** boosts in Rush and fires in Patrol. Open **Luanti · Minetest** to explore Highlands in creative mode. [Full controls](arcade.md)

| [Meridian Rush](demos/rush.png) | [Vesper Patrol](demos/patrol.png) |
| --- | --- |
| ![Chasing the next gold ring on a city course](demos/rush.png) | ![First wave of drones against a ringed planet](demos/patrol.png) |
| [Highlands](demos/highlands.png) | [Rain](demos/rain.png) |
| ![A forest in a new single-player Highlands world](demos/highlands.png) | ![Green glyphs in the Rain graphics test](demos/rain.png) |
| [Meridian](demos/meridian.png) | [Meridian Storm](demos/storm.png) |
| ![Scripted flight toward a sunset over the city](demos/meridian.png) | ![Night flight over a wet road with city reflections](demos/storm.png) |

For the [graphics tests](graphics.md), open a terminal in the OS and run `rain`, `rain --meridian` or `rain --storm`. Press **Esc** to close a test. These scenes run automatically. Use the games above to fly the course yourself.

## Rebuild the demos

From a source checkout with Python 3.10 or later, run the following commands. The first creates the four HTML files under `out/`. The second checks each file in the downloadable ZIP against a fresh build from its included sources.

```sh
python3 -B tools/wireframe.py
python3 -B tools/pack_demos.py --check
```

Run `python3 -B tools/pack_demos.py` to refresh the ZIP after editing the demo source or postcards.
