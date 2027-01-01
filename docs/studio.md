# Studio

[All guides](README.md) · [Print gallery and codes](demos.md#studio) · [Using Internets](networks.md) · [Mail](desktop.md#mail) · [Clubs and desktop](workshop.md)

Open **Web → Internets → Studio**. You can design a print before Tor connects, without joining a network or signing into a mailbox.

![The Studio design editor in the live desktop](studio.png)

## Make a print

| [Breakwater](demos/breakwater.png) | [Last train](demos/last-train.png) | [Glasshouse](demos/glasshouse.png) |
| --- | --- | --- |
| ![Lighthouse on Salt paper](demos/breakwater.png) | ![Train on Midnight paper](demos/last-train.png) | ![Greenhouse on Moss paper](demos/glasshouse.png) |

Start with **Breakwater**, **Last train** or **Glasshouse**. Change the paper and ink, switch illustrations or use type alone. Pick a typeface, text size and spacing. For Internets, choose columns or a reading list. The preview changes while you work. Close the window to discard the draft.

**Shuffle** tries another combination. **Reload saved** puts the current destination’s saved design back in the editor. If the contrast is too low, pick a different ink or change paper to load its suggested ink.

Choose where the print belongs and press **Apply print**.

| Destination | What changes |
| --- | --- |
| All Internets | The front page and local library, including Internets without a personal override. Websites keep their own styles. |
| This Internet only | Your view of the active Internet. The choice follows its saved profile on an encrypted install. Unsaved profiles keep it for this session. **Use default** removes the override. |
| Chat | The sidebar, conversation text and composer, including private rooms. Finish any unsent drafts before reopening Chat. Closing Chat ends its session. |
| Mail | Inbox, message reader and composer. Switch back to Mail to see the change. Keep the window open to retain the session and draft. |
| Games & Tools | The two launcher windows when next opened. Individual games and utilities keep their own interfaces. |
| All four together | Sets the four app choices in one step. Individual Internet overrides stay in place. |

**Use original** returns the selected app to the desktop theme. High contrast takes priority over prints. The desktop theme, wallpaper, window controls and external sites stay separate.

## Collect stamps

Open **Stamps**, turn on **Collect on this device** and select a task. For example, choose **Night song**, set Chat’s type to **Mono** and apply it. Go back to Stamps and select Night song to pin it. Choose it again to unpin. There are six tasks. A pin is a personal decoration. It never appears beside a message another person receives.

Collecting is off by default. Turning it off pauses progress and hides the pin. **Erase stamp book** clears the collection and leaves your app designs in place. You can use every design control with collecting off. There are no points for messaging, signing in, browsing or inviting someone.

## Trade prints

1. In **Exchange**, choose **Copy print**. If the browser restricts clipboard access, press **Ctrl+C** with the code selected. **Show postcard** displays just the illustration, paper, name of the illustration and print code. It leaves out the Internet’s name and contents.
2. A friend can paste the code in **Try a friend’s print** and choose **Preview print**. Try `print1-000110-aa381b` for the lighthouse.
3. Change one detail and apply the result to an app to earn **Daybreak** if collecting is on. You can also keep the original design.

Anyone with the code can recreate that design. Codes contain the styling choices, including your ink color. They exclude invitations, contacts, messages, stamps and account information. Reusing a distinctive code in different groups can make it recognizable.

### Offer an Internet’s house style

As the owner, choose **Exchange → Publish style.mesh** and confirm. This uses one of your 16 signed pages. It leaves the listing, passphrase and web access alone. An unrelated page with that name blocks publication. A new print can replace a previous Studio print after confirmation.

Visitors choose **Preview owner’s print**, then **Apply print** to use it. Earlier clients can read the code as text. To stop offering the design, open **style.mesh → Edit page → Remove page**. People who copied it can keep it.

## Try the offline preview

[Download the demos](demos/meshtor-demos-0.7.0.zip?raw=1), extract the ZIP and open **index.html → Studio**. From a source checkout, run `python3 tools/wireframe.py` and open `out/meshtor-studio.html` instead.

To see both sides of an exchange, close Studio, select Orchard in **My Internets**, publish a print, then choose **View as visitor**. Reloading clears the demo. It cannot change your actual apps, contact peers or send mail.

The installed app choices and stamp book use `~/.config/meshtor/studio.json`. Local Internet overrides follow the existing Internet profile storage rules. Live sessions lose these changes at shutdown. The [workshop guide](workshop.md) covers local collections, desktop controls, signed club pages and optional Global print sharing.
