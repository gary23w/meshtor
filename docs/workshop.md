# Make an Internet of your own

[All guides](README.md) · [Workshop gallery](demos.md#ferry-club) · [Print basics](studio.md) · [Internets](networks.md)

Open **Web → Internets → Studio**. Changes in the offline HTML examples last until you reload. In a live OS session they last until shutdown. Studio works before a peer arrives.

## Take the last ferry

[Download the demos](demos/meshtor-demos-0.7.0.zip?raw=1), extract the ZIP and open **index.html → Ferry Club**. From a source checkout, run `python3 tools/wireframe.py` and open `out/meshtor-workshop.html`. Ferry Club is a fictional print room with three artists, a host and a challenge. All the messages and connection indicators in the example are simulated.

[![Ferry Club showing the host, the Night passage challenge and three prints](demos/ferry-club.png)](demos/ferry-club.png)

1. Choose **Try challenge**, then **Back to design**. Pick Midnight paper, change the illustration or ink and select **Check stamp**.
2. **Keep stamp** puts Night passage in **Collection**. Pin it beside Studio or choose it as an emblem in native Chat. The stamp is yours even if the club changes next month.
3. Choose **Try & remix** under another artist’s print. Change something, open **Collection**, name it and select **Keep this print**. Saving leaves your current apps alone.
4. Use **Edit as owner** to try the publishing tools. Give the club a new masthead, change its challenge or replace the show. Switch back to visitor to see what members receive.

## Build the front page

Create an Internet or open one you own. Write ordinary pages under **Pages & devices**. Give them short addresses such as `schedule.mesh` or `workshop.mesh`. Use **Edit front page** for the title and introduction.

In **Studio → Pages**, choose Classic, Gazette, Poster or Reading room. Pick a featured page and up to five links. Arrange links as text, tabs or an index. Use the arrows to move sections. The Club section contains your navigation, feature, host, challenge and gallery. Reading room leaves off the banner and emblem. Access, invitations, addresses, publishing permissions and transfer controls stay separate.

Open **Draw a banner** or **Draw an emblem**. Draw with four inks, or edit a starting sketch. Drag across the grid or move with the arrow keys and press Space to paint. Undo swaps the last two versions. Clear a drawing to go back to the illustration in your print. The banner is 24 by 12 squares. An emblem, avatar or stamp is eight by eight. The inks follow the viewer’s print.

**Use here** saves your own layout. On Global it changes your local front page. In a private Internet the layout follows your local Internet profile. Save that Internet on an encrypted installation to keep the layout across restarts. **Remove override** goes back to the owner’s current layout. Hiding a section changes its visibility only. The Global reader stays available while a transfer or shared copy is open.

**Publish layout** changes the signed page visitors see. It leaves their personal overrides in place. Ask before including someone else’s artwork. Everyone who receives a published page can keep a copy.

## Profiles and conversations

| [Draw a portrait](demos/profiles.png) | [Style the room](demos/room.png) |
| --- | --- |
| ![Editing a sample profile in Studio](demos/profiles.png) | ![Last train and a custom portrait in Chat](demos/chat.png) |

**Studio → Profiles** keeps up to eight local profiles. Pick a pen name, draw a portrait, choose a print and write a status or short introduction. Save a profile to use it in Chat. Only an owner can publish a host card.

Open a conversation in native **Chat** and choose **Style** or press **Ctrl+Shift+S**. Use a saved print and a portrait or collected club stamp as a room emblem. Hide times or highlight your own name. **Reset room** returns to the Chat print. Chat remembers up to 32 conversation styles until it closes. It keeps these choices in memory.

**Set public name** uses the pen name on new public posts this session. Manage or clear it in **My identity**. **Place in draft** puts the visible profile card into an empty composer. Review the room or direct recipient before pressing Send. The message contains the name, status, bio, print and drawing. Older clients see a single text line. A vertical bar in the prose becomes a broken bar to keep fields separate. Other clients with Workshop can open **View profile**. Names, pictures and credits are self-reported. Compare full addresses through a trusted channel.

## The print drawer

Keep up to 24 named designs in **Collection**. Use a design to reopen it in Studio, then choose the app and apply. The Chat, Mail, Web and Games & Tools choices stay independent of the desktop. Removing a design from the drawer leaves applied copies in place.

With at least one saved design, Mail’s composer has a stationery selector beside the sender. It changes how this draft looks on your screen. **Insert code** adds the selected print code at the cursor as ordinary visible text. The recipient can paste it in Studio. Changing stationery leaves the subject, body, recipient and account alone.

## Desktop and Start

| [Preview shortcuts and wallpaper](demos/desktop.png) | [See the result on a desktop](demos/glasshouse-home.png) |
| --- | --- |
| ![Night train in the desktop editor](demos/desktop.png) | ![A Glasshouse desktop with the taskbar at the top](demos/glasshouse-home.png) |

In **Studio → Desktop**, choose a saved print or your current design. Arrange up to seven taskbar shortcuts, move the bar, switch clock format, align window titles and order Home’s six numbered shortcuts. Keys 1 through 6 follow the displayed order. Start and logout stay available. Offline boot substitutes Notes and Network for Chat and Friends in Home and omits Chat from the bar.

Pick a solid wallpaper, a print illustration or your current background. A type-only print uses solid paper. For photographs, use **Start → Settings → Desktop background**. **Apply desktop** updates the window frames, taskbar, Start, Home and shared palette. Reopen other applications to pick up changed colors. **Restore desktop** or choose a built-in desktop theme in Settings to remove the override. High contrast takes priority. External websites, game playfields and third-party applications can have independent styles.

## Run a club

As an Internet owner, use **Exchange → Curate club gallery** for up to six credited designs. Add prints with **Hang this print**, reorder them and publish the show. Use **Exchange → Create a challenge** to draw a stamp, give it a name, write a design prompt and choose one requirement for the paper, illustration or type. The visitor’s own device checks the requirement. It never reports the design, members or progress to the host. Members can keep up to 32 club stamps independently of the six built-in stamps. There are no participation requirements or streaks.

Every publication below uses one of the Internet’s 16 ordinary signed pages. An existing unrelated page at that address blocks replacement. To stop offering a card, open the page under **Pages & devices**, then **Edit page → Remove page**.

| Published page | Contents |
| --- | --- |
| `layout.mesh` | Layout, link names, featured page address and drawings |
| `style.mesh` | Optional print for visitors to preview |
| `profile.mesh` | One public host card |
| `gallery.mesh` | Titles, credits and codes of the chosen prints |
| `challenge.mesh` | Prompt, rule and stamp drawing |

## Share beyond the club

From Global, choose **Exchange → Offer on Global**. Enter a title and a credit, check permission and privacy, then publish for one hour. Credit the person whose design you remixed. Your signed listing advertises the title and page ID. The page carries the code and credit. Other people can keep and reshare them. Stop sharing from the Global reader. Leaving Global stops your upload.

**Show prints only** filters nearby listings. A title is a hint. **Get print** explicitly requests the copy and reveals that request to a provider. A verified copy with a readable, recognized print code offers a preview. You choose whether to apply it. Global uses the existing bounded page listings and transfer controls. There is no permanent catalogue or promise that a particular print will reach everyone.

## Local storage

The drawer uses `~/.config/meshtor/drawer.json`. Desktop choices use `desktop-print.json` in the same directory. They are local preference files, readable by the signed-in user. Removing an item from the drawer does not recall published copies or erase messages. Reusing the same pen name, avatar or distinctive design across groups can link those appearances.
