"""The native MeshTor mail window. No browser view, local database or account daemon."""
from pathlib import Path
import subprocess
import sys
from threading import Thread

sys.path.insert(0, str(Path(__file__).resolve().parent))

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk, Pango

import appearance
import feedback
import studio
import sealed_mail
from mail_client import Mailbox, MailError

PROTON_MAIL = "https://protonmailrmez3lotccipshtkleegetolb73fuirgj7r4o4vfu7ozyd.onion/"

# name, capability, explanation, key label, action, attribution/help
PROVIDERS = (
    ("Guerrilla Mail", "Receive only", "Get an address for one hour without a key. Anyone who knows the inbox name "
     "may be able to read it. Keep sensitive messages and account recovery elsewhere.",
     "", "Create address", "https://www.guerrillamail.com/"),
    ("Temp-Mail.io", "Receive only", "Create a temporary inbox with your own provider key. "
     "Your plan sets the lifetime and request limits.", "API key", "Create address", "https://docs.temp-mail.io/"),
    ("AgentMail", "Send and receive", "Create an address on the free plan or reopen one you own. "
     "Creating an inbox uses a slot on your account and it stays with AgentMail after you close Mail.",
     "API key", "Create address", "https://console.agentmail.to/"),
    ("Gmail", "Send and receive", "Connect an existing account using a Google OAuth access token "
     "with Gmail read and send permissions. Never enter your Google password. Tokens expire.",
     "OAuth access token", "Open Gmail", "https://developers.google.com/workspace/gmail/api/quickstart/python"),
    ("Proton Mail", "Webmail", "Sign in on Proton’s onion site to read and send mail in MeshTor Web.",
     "", "Open Proton Mail", "https://proton.me/support/tor-setup"),
)


def box(vertical=True, gap=10, margin=0, name=None):
    widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL,
                     spacing=gap, margin=margin)
    if name:
        widget.set_name(name)
    return widget


def add(parent, widget, grow=False):
    parent.pack_start(widget, grow, True, 0)
    return widget


def label(text, name="muted", wrap=False, select=False):
    item = Gtk.Label(label=text, xalign=0, name=name, selectable=select)
    if wrap:
        item.set_line_wrap(True)
        item.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        item.set_max_width_chars(48)
    else:
        item.set_ellipsize(Pango.EllipsizeMode.END)
    return item


def button(text, action, name="action", icon=None):
    item = Gtk.Button(label=text, name=name)
    item.set_focus_on_click(False)
    if icon:
        item.set_always_show_image(True)
        item.set_image(Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.MENU))
    item.connect("clicked", lambda *_: action())
    return item


def scroll(child):
    area = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
    area.add(child)
    return area


def clear(parent):
    for child in parent.get_children():
        child.destroy()


def text_area(editable=False):
    return Gtk.TextView(editable=editable, cursor_visible=editable, wrap_mode=Gtk.WrapMode.WORD_CHAR,
                        left_margin=14, right_margin=14, top_margin=12, bottom_margin=12,
                        pixels_below_lines=3, accepts_tab=False)


def css(p):
    return appearance.gtk_css(p) + f"""
        * {{font: {p.pixels}px '{p.face}';}}
        #bar, #status {{background:{p.panel};padding:12px 18px;}}
        #bar {{border-bottom:1px solid {p.edge};}}
        #status {{border-top:1px solid {p.edge};}}
        #brand, #heading {{font: bold 20px '{p.heading}';color:{p.text};}}
        #brand, #symbol, #provider {{color:{p.secondary};}}
        #muted {{color:{p.muted};}}
        #error {{color:{p.danger};}}
        #tag {{font: bold 12px 'DejaVu Sans Mono';color:{p.accent};letter-spacing:1px;}}
        #subject {{font-weight:bold;color:{p.text};}}
        #provider {{font-weight:bold;}}
        #separator {{border-left:1px solid {p.edge};padding-left:24px;}}
        #address {{color:{p.text};font: bold 14px 'DejaVu Sans Mono';}}
        button, entry {{padding:7px 12px;min-height:22px;}}
        button image {{margin-right:5px;}}
        button#primary {{background:{p.accent};color:{p.bg};border-color:{p.accent};}}
        button#primary label {{font-weight:bold;}}
        button#primary:focus {{outline-color:{p.bg};}}
        button#primary:hover:not(:backdrop):not(:disabled) {{background:{p.text};}}
        button#choice, button#selected {{padding:10px 12px;border:0;border-left:3px solid transparent;background:transparent;}}
        button#selected, button#choice:hover:not(:backdrop) {{background:{p.raised};border-left-color:{p.secondary};}}
        button#choice:hover:not(:backdrop) #subject, button#selected #subject {{color:{p.secondary};}}
        button#choice:focus, button#selected:focus {{outline-width:1px;outline-offset:-1px;}}
        button.link, button.link label {{color:{p.secondary};border:0;background:transparent;}}
        textview, textview text {{background:{p.panel};color:{p.text};}}
        textview text selection {{background:{p.accent};color:{p.bg};}}
        #divider {{background:{p.edge};min-height:1px;}}
        #message {{border-top:1px solid {p.edge};padding-top:12px;}}
        """


class Mail:
    def __init__(self):
        self.window = Gtk.Window(title="Mail", role="mail")
        feedback.watch(self.window)
        self.window.set_position(Gtk.WindowPosition.CENTER)
        area = self.window.get_screen().get_display().get_monitor(0).get_workarea()
        self.window.set_default_size(min(880, area.width - 32), min(544, area.height - 64))
        self.window.set_size_request(560, 390)
        self.window.connect("destroy", self.quit)
        self.window.connect("key-press-event", self.keypress)
        self.window.connect("delete-event", self.before_close)
        self.style = Gtk.CssProvider()
        self.paper = None
        self.look = self.brand = self.plate_box = self.reader_text = None
        self.apply_print()
        self.window.connect("focus-in-event", self.apply_print)
        Gtk.StyleContext.add_provider_for_screen(self.window.get_screen(), self.style,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.accounts = []
        self.active = None
        self.working = self.closed = self.sending = False
        self.page = ""
        self.auto_check = False
        self.current = None
        self.items = []
        root = box(gap=0)
        self.window.add(root)
        self.bar = add(root, box(False, 12, name="bar"))
        self.area = add(root, box(gap=0), True)
        status = add(root, box(False, name="status"))
        self.spinner = add(status, Gtk.Spinner())
        self.status = add(status, label(""), True)
        add(status, Gtk.Label(label="VIA MESHTOR", name="tag"))
        self.setup()
        self.window.show_all()
        self.timer = GLib.timeout_add_seconds(90, self.poll)

    def apply_print(self, *_):
        # Restyle existing controls in place. Reopening an inbox would lose its
        # session and rebuilding a composer would throw away the current draft.
        look = studio.Look("mail", code=self.paper)
        if self.look and (look.code, look.pin, look.size) == (self.look.code, self.look.pin, self.look.size):
            return
        self.look = look
        self.plate = look.picture(186)
        self.window.set_icon_from_file(look.palette.app_icon("mail"))
        rules = css(look.palette)
        if look.code:
            space = (5, 10, 14)[look.spacing]
            rules += f"""
                textview, textview text {{font: {13 + 2 * look.size}px '{look.face}';}}
                button#choice, button#selected {{padding:{space}px 12px;}}
                #subject {{font-family:'{look.face}';}}
                #provider, #brand {{color:{look.palette.accent};}}
            """
        self.style.load_from_data(rules.encode())
        if self.brand:
            self.brand.set_text(self.brand_text())
        if self.reader_text:
            self.reader_text.set_pixels_below_lines((0, 3, 6)[look.spacing])
        self.show_plate()

    def brand_text(self):
        return "Mail" + ("  " + self.look.pin if self.look.pin else "")

    def show_plate(self):
        if self.plate_box:
            self.plate_box.set_from_pixbuf(self.plate)
            self.plate_box.set_visible(self.plate is not None)

    def plate_in(self, parent):
        self.plate_box = add(parent, Gtk.Image(no_show_all=True))
        self.show_plate()

    def before_close(self, *_):
        if self.sending:
            self.tell("Waiting for a send confirmation. Closing now could leave delivery uncertain.", True)
            return True
        if self.page != "compose":
            return False
        dlg = Gtk.MessageDialog(transient_for=self.window, modal=True, message_type=Gtk.MessageType.QUESTION,
                                title="Discard draft", icon=self.window.get_icon(),
                                buttons=Gtk.ButtonsType.NONE, text="Discard this draft and close Mail?")
        dlg.add_button("Keep editing", Gtk.ResponseType.CANCEL)
        dlg.add_button("Discard", Gtk.ResponseType.OK)
        result = dlg.run()
        dlg.destroy()
        return result != Gtk.ResponseType.OK

    def quit(self, *_):
        self.closed = True
        GLib.source_remove(self.timer)
        for account in self.accounts:
            account.close()
        Gtk.main_quit()

    def keypress(self, _, event):
        if self.working:
            return False
        key = Gdk.keyval_name(event.keyval)
        if self.page == "inbox":
            if key == "F5":
                self.refresh()
                return True
            if key == "n" and event.state & Gdk.ModifierType.CONTROL_MASK and self.active.can_send:
                self.compose()
                return True
        if self.page == "setup" and key == "Escape" and self.active:
            self.inbox()
            return True
        return False

    def reset(self, page):
        feedback.dismiss()
        self.plate_box = self.reader_text = self.brand = None
        if self.paper:
            self.paper = None
            self.apply_print()
        self.page = page
        clear(self.bar)
        clear(self.area)
        logo = add(self.bar, Gtk.Image.new_from_icon_name("loom-mail-symbolic", Gtk.IconSize.LARGE_TOOLBAR))
        logo.set_name("symbol")
        self.brand = add(self.bar, label(self.brand_text(), "brand"))
        self.tell("")

    def tell(self, message, error=False):
        self.status.set_text(message)
        self.status.set_name("error" if error else "muted")
        feedback.hint(self.status, message)

    def run(self, message, task, done, *, sending=False):
        if self.working:
            return
        self.working = True
        self.sending = sending
        self.spinner.start()
        self.tell(message)
        self.area.set_sensitive(False)
        self.bar.set_sensitive(False)

        def finish(result, error):
            if self.closed:
                return False
            self.working = self.sending = False
            self.area.set_sensitive(True)
            self.bar.set_sensitive(True)
            self.spinner.stop()
            if error:
                self.auto_check = False
                self.tell(error + (" Check Sent before retrying." if sending else ""), True)
            else:
                self.tell("")
                done(result)
            return False

        def work():
            try:
                result = task()
            except MailError as exc:
                GLib.idle_add(finish, None, str(exc))
            except Exception:
                # Exception text or response data could contain a credential or private mail.
                GLib.idle_add(finish, None, "Unexpected response. Check the provider and try again.")
            else:
                GLib.idle_add(finish, result, "")

        Thread(target=work, daemon=True).start()

    def setup(self):
        self.reset("setup")
        add(self.bar, label("Add an inbox"), True)
        if self.active:
            add(self.bar, button("Back to inbox", self.inbox))
        panel = add(self.area, box(False, 22, 22), True)
        providers = box(gap=4)
        providers.set_size_request(195, -1)
        add(panel, scroll(providers)).set_min_content_width(197)
        self.plate_in(providers)
        add(providers, label("CHOOSE A SERVICE", "tag"))
        self.choices = []
        for index, (name, detail, *_) in enumerate(PROVIDERS):
            item = add(providers, Gtk.Button(name="choice"))
            item.connect("clicked", lambda _, idx=index: self.choose(idx))
            item.get_accessible().set_name(name + ", " + detail)
            row = box(gap=4)
            add(row, label(name, "subject"))
            add(row, label(detail))
            item.add(row)
            self.choices.append(item)
        self.fields = box(gap=13, name="separator")
        add(panel, scroll(self.fields), True)
        self.choose(0)
        self.window.show_all()

    def choose(self, index):
        for i, choice in enumerate(self.choices):
            choice.set_name("selected" if i == index else "choice")
        name, capability, description, secret, action, url = PROVIDERS[index]
        clear(self.fields)
        add(self.fields, label(capability.upper(), "tag"))
        add(self.fields, label(name, "heading"))
        add(self.fields, label(description, wrap=True))
        key = existing = None
        if secret:
            key = add(self.fields, Gtk.Entry(placeholder_text=secret, visibility=False, max_length=4096))
            key.get_accessible().set_name(secret)
            key.set_input_purpose(Gtk.InputPurpose.PASSWORD)
        if name == "AgentMail":
            existing = add(self.fields, Gtk.Entry(placeholder_text="Existing address (optional)", max_length=254))
            existing.get_accessible().set_name("Existing AgentMail address")
        def connect():
            try:
                account = Mailbox(name, key.get_text() if key else "", existing.get_text() if existing else "")
            except MailError as exc:
                self.tell(str(exc), True)
                return
            def open_mailbox():
                try:
                    return account.open()
                except Exception:
                    account.close()
                    raise
            self.run("Connecting to " + name + "…", open_mailbox, self.connected)
        webmail = name == "Proton Mail"
        go = add(self.fields, button(action, self.open_proton if webmail else connect, "primary"))
        go.set_halign(Gtk.Align.START)
        if existing:
            existing.connect("changed", lambda entry: go.set_label("Open inbox" if entry.get_text().strip() else action))
        add(self.fields, Gtk.Separator(name="divider"))
        if webmail:
            notice = "Signing in can identify you. Closing Mail leaves your Proton session open in Web."
            self.tell("Sign out in Web when you’re done.")
        else:
            notice = ("Mail keeps keys and messages in memory while open. Providers can see and retain "
                      "your mail. Signing in can identify you.")
            self.tell("Keys and messages stay in memory for this session.")
        add(self.fields, label(notice, wrap=True))
        link = add(self.fields, Gtk.LinkButton.new_with_label(url, name + (" setup" if secret or webmail else "")))
        link.set_halign(Gtk.Align.START)
        self.fields.show_all()

    def open_proton(self):
        try:
            subprocess.Popen(["/usr/local/bin/web", PROTON_MAIL], start_new_session=True)
        except OSError:
            self.tell("Could not open MeshTor Web.", True)
        else:
            self.tell("Continue in MeshTor Web.")

    def connected(self, account):
        for i, other in enumerate(self.accounts):
            if other.provider == account.provider and other.email == account.email:
                other.close()
                self.accounts[i] = account
                break
        else:
            self.accounts.append(account)
        self.active = account
        self.inbox()

    def inbox(self, sent=False):
        self.reset("inbox")
        self.sent = sent
        self.items = []
        self.current = None
        select = add(self.bar, Gtk.ComboBoxText(), True)
        select.get_accessible().set_name("Open inboxes")
        for account in self.accounts:
            select.append_text(account.email)
        select.set_active(self.accounts.index(self.active))
        feedback.hint(select, self.active.email)
        for cell in select.get_cells():
            cell.set_property("ellipsize", Pango.EllipsizeMode.END)
        select.connect("changed", self.switch)
        add(self.bar, button("Copy", self.copy_address, icon="edit-copy-symbolic"))
        add(self.bar, button("Add inbox", self.setup, icon="list-add-symbolic"))
        panel = add(self.area, box(False, 18, 16), True)
        left = add(panel, box(gap=10))
        actions = add(left, box(False, 6))
        add(actions, button("Inbox", lambda: self.inbox(False), "selected" if not sent else "choice"))
        if self.active.can_send:
            add(actions, button("Sent", lambda: self.inbox(True), "selected" if sent else "choice"))
        add(actions, box(), True)
        refresh = add(actions, button("", self.refresh, icon="view-refresh-symbolic"))
        refresh.get_accessible().set_name("Refresh")
        feedback.hint(refresh, "Refresh (F5)")
        self.listing = box(gap=3)
        column = box(gap=8)
        self.plate_in(column)
        add(column, self.listing)
        add(left, scroll(column), True).set_min_content_width(236)
        add(left, button("Close inbox", self.remove_account))
        right = add(panel, box(gap=14, name="separator"), True)
        line = add(right, box(False))
        add(line, label(self.active.provider, "provider"), True)
        if self.active.can_send:
            add(line, button("Compose", self.compose, "primary", "document-edit-symbolic"))
        else:
            add(line, Gtk.Label(label="RECEIVE ONLY", name="tag"))
        self.reader = add(right, box(gap=8, name="message"), True)
        self.placeholder()
        self.window.show_all()
        self.refresh()

    def switch(self, selector):
        selected = selector.get_active()
        if selected >= 0 and self.accounts[selected] is not self.active:
            self.active = self.accounts[selected]
            self.inbox()

    def remove_account(self):
        dlg = Gtk.MessageDialog(transient_for=self.window, modal=True, message_type=Gtk.MessageType.QUESTION,
                                title="Close inbox", icon=self.window.get_icon(),
                                buttons=Gtk.ButtonsType.NONE, text="Close this inbox?")
        dlg.format_secondary_text("Mail will forget this session. You may lose access to a temporary inbox. "
                                  "This does not delete mail at the provider.")
        dlg.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dlg.add_button("Close inbox", Gtk.ResponseType.OK)
        self.page = "confirm"
        choice = dlg.run()
        dlg.destroy()
        self.page = "inbox"
        if choice == Gtk.ResponseType.OK:
            self.active.close()
            self.accounts.remove(self.active)
            self.active = self.accounts[-1] if self.accounts else None
            if self.active:
                self.inbox()
            else:
                self.setup()

    def copy_address(self):
        Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(self.active.email, -1)
        self.tell("Address copied. Other apps can read the clipboard.")

    def placeholder(self):
        self.reader_text = None
        clear(self.reader)
        self.current = None
        add(self.reader, label("Select a message" if self.items else "Waiting for mail", "heading"))
        add(self.reader, label("Messages open as plain text. Mail never loads remote images or attachments.",
                               wrap=True))
        if not self.active.can_send:
            add(self.reader, label("For outgoing mail, add an AgentMail inbox or connect Gmail.", wrap=True))
        self.reader.show_all()

    def poll(self):
        if self.auto_check and not self.working and self.page == "inbox" and not self.sent and self.window.is_active():
            self.refresh()
        return True

    def refresh(self):
        account, sent = self.active, self.sent
        self.run("Checking for messages…", lambda: account.messages(sent), self.show_list)

    def show_list(self, items):
        self.auto_check = True
        if items == self.items and self.listing.get_children():
            self.tell("Up to date  ·  F5 to refresh")
            return
        self.items = items
        if self.current not in items:
            self.placeholder()
        clear(self.listing)
        if not items:
            if self.sent:
                clear(self.reader)
                add(self.reader, label("No recent sent messages", "heading"))
                self.reader.show_all()
            add(self.listing, label("No sent mail." if self.sent else "Your inbox is empty."))
        for message in items:
            choice = add(self.listing, Gtk.Button(name="selected" if message == self.current else "choice"))
            row = box(gap=5)
            choice.add(row)
            add(row, label(message.subject, "subject"))
            add(row, label(message.sender))
            feedback.hint(choice, message.subject + "\n" + message.sender)
            choice.get_accessible().set_name(message.subject + ", " + message.sender)
            choice.connect("clicked", lambda _, item=message: self.read(item))
        self.listing.show_all()
        count = len(items)
        self.tell(f"{count} recent message" + ("" if count == 1 else "s") +
                  ("  ·  F5 to refresh" if self.sent else "  ·  Checks every 90 seconds while active"))

    def read(self, message):
        def show(text):
            self.current = message
            for choice, item in zip(self.listing.get_children(), self.items):
                choice.set_name("selected" if item == message else "choice")
            clear(self.reader)
            heading = add(self.reader, label(message.subject, "heading", select=True))
            feedback.hint(heading, message.subject)
            sender = add(self.reader, label(("To  " if message.sent else "From  ") + message.sender,
                                            "address", select=True))
            feedback.hint(sender, message.sender)
            add(self.reader, label(message.date))
            self.reader_text = content = text_area()
            if self.look.code:
                content.set_pixels_below_lines((0, 3, 6)[self.look.spacing])
            packet = sealed_mail.unpack(text)
            if packet is not None:
                text = ("MeshTor packet · 64 KiB\n\nThis file has not been verified. "
                        "Save it and check it on the offline destination with meshtor tfc open.")
                add(self.reader, button("Save packet…", lambda: self.packet_file(packet)))
            content.get_buffer().set_text(text)
            add(self.reader, scroll(content), True)
            if self.active.can_send and not message.sent:
                reply = add(self.reader, button("Reply", lambda: self.compose(message), icon="mail-reply-sender-symbolic"))
                reply.set_halign(Gtk.Align.START)
            self.tell("Plain text  ·  Remote content blocked")
            self.reader.show_all()
        account = self.active
        self.run("Opening message…", lambda: account.read(message), show)

    packet_note = ("MeshTor packet  ·  64 KiB\n\n"
                   "Mail will send the sealed file as encoded text. Verify it on the offline destination.\n\n"
                   "Your provider can read the addresses and subject. Use a neutral subject line.")

    def packet_file(self, packet=None):
        saving = packet is not None
        if not saving and self.packet_draft is not None:
            self.packet_draft = None
            self.body.get_buffer().set_text("")
            self.body.set_editable(True)
            self.packet_button.set_label("Packet…")
            self.tell("Packet removed. The file is unchanged.")
            return
        if not saving and self.body.get_buffer().get_char_count():
            self.tell("Use an empty draft for a sealed packet. Your text was kept.", True)
            return
        dialog = Gtk.FileChooserDialog(
            title="Save unverified packet" if saving else "Choose a sealed MeshTor packet",
            transient_for=self.window, modal=True,
            action=Gtk.FileChooserAction.SAVE if saving else Gtk.FileChooserAction.OPEN)
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL,
                           "Save" if saving else "Insert packet", Gtk.ResponseType.OK)
        if saving:
            dialog.set_current_name("delivery.mtp")
        try:
            if dialog.run() != Gtk.ResponseType.OK or not dialog.get_filename():
                return
            path = dialog.get_filename()
            if saving:
                sealed_mail.save(path, packet)
                self.tell("Saved without opening. Verify on the offline destination.")
            else:
                self.packet_draft = sealed_mail.load(path)
                self.body.get_buffer().set_text(self.packet_note)
                self.body.set_editable(False)
                self.packet_button.set_label("Remove packet")
                self.tell("Packet inserted. The provider can see addresses, subject and timing.")
        except ValueError as error:
            self.tell(str(error), True)
        except OSError:
            self.tell("Choose a new file name." if saving else "Cannot read this packet.", True)
        finally:
            dialog.destroy()

    def compose(self, message=None):
        try:
            recipient = message.recipient() if message else ""
        except MailError:
            self.tell("Cannot determine the sender’s address. Compose a new message instead.", True)
            return
        self.reset("compose")
        self.packet_draft = None
        add(self.bar, label("New message" if not message else "Reply"), True)
        self.packet_button = add(self.bar, button("Packet…", self.packet_file))
        add(self.bar, button("Discard", lambda: self.inbox(self.sent)))
        add(self.bar, button("Send", self.send, "primary", "mail-send-symbolic"))
        editor = add(self.area, box(margin=18), True)
        origin = add(editor, box(False))
        add(origin, label("From  " + self.active.email, "address", select=True), True)
        import cabinet
        prints = cabinet.read()["prints"]
        if prints:
            paper = add(origin, Gtk.ComboBoxText())
            paper.get_accessible().set_name("Local stationery")
            paper.append_text("Mail default")
            for name in prints:
                paper.append_text(name)
            paper.get_cells()[0].set_property("ellipsize", Pango.EllipsizeMode.END)
            paper.get_cells()[0].set_property("width-chars", 15)
            paper.set_active(0)

            def choose(widget):
                self.paper = prints[widget.get_active_text()] if widget.get_active() > 0 else None
                self.apply_print()
                insert.set_sensitive(bool(self.paper))
                self.tell("Stationery is local. Insert code adds only the print code to the message.")

            def include():
                if self.packet_draft is not None:
                    self.tell("Remove the packet before adding stationery.", True)
                    return
                if self.paper:
                    self.body.get_buffer().insert_at_cursor(self.paper)
                    self.body.grab_focus()

            insert = add(origin, button("Insert code", include))
            insert.set_sensitive(False)
            paper.connect("changed", choose)
        self.to = add(editor, Gtk.Entry(placeholder_text="To", text=recipient, max_length=254))
        self.to.get_accessible().set_name("Recipient")
        self.subject = add(editor, Gtk.Entry(placeholder_text="Subject", max_length=250))
        self.subject.get_accessible().set_name("Subject")
        if message:
            prefix = "" if message.subject.lower().startswith("re:") else "Re: "
            self.subject.set_text((prefix + message.subject)[:250])
        self.reader_text = self.body = text_area(True)
        if self.look.code:
            self.body.set_pixels_below_lines((0, 3, 6)[self.look.spacing])
        self.body.get_accessible().set_name("Message")
        add(editor, scroll(self.body), True)
        self.tell("Plain text  ·  Check the recipient before sending.")
        self.window.show_all()
        (self.body if message else self.to).grab_focus()

    def send(self):
        contents = self.body.get_buffer()
        body = contents.get_text(*contents.get_bounds(), False)
        if self.packet_draft is not None:
            if body != self.packet_note:
                self.tell("The packet draft was edited. Remove the packet and insert it again.", True)
                return
            body = self.packet_draft
        values = self.to.get_text(), self.subject.get_text(), body
        account = self.active
        try:
            account.validate(*values)
        except MailError as exc:
            self.tell(str(exc), True)
            return
        def accepted(_):
            self.inbox(True)
            self.tell("Provider accepted your message. Checking Sent…")
        self.run("Sending…", lambda: account.send(*values), accepted, sending=True)


if __name__ == "__main__":
    GLib.set_prgname("MeshTorMail")
    Gdk.set_program_class("MeshTorMail")
    window = Mail()
    Gtk.main()
