"""One scrollable, keyboard-navigable list for threads and Internets."""
from desk import BG, BLUE, DIM, FONT, HEADING, MINT, PANEL, TEXT, box, button, field, label, tk


class Feed:
    def __init__(self, chat):
        self.chat = chat
        self.rows = []
        self.selected = None
        self.newest = False
        self.queries = {"threads": "", "internets": ""}
        self.panel = box(chat.main)
        top = box(self.panel)
        top.pack(fill="x", pady=(13, 10))
        self.caption = label(top, "Search", DIM, 9, True)
        self.caption.pack(side="left", padx=(0, 10))
        self.query = tk.StringVar(chat.root)
        self.search = field(top, width=1, textvariable=self.query)
        self.search.pack(side="left", fill="x", expand=True, ipady=6)
        self.search.bind("<Return>", lambda _: self.open())
        self.search.bind("<Down>", lambda _: self.move(0))
        self.query.trace_add("write", self.changed)
        self.sort = button(top, "Active", self.toggle)
        self.sort.pack(side="right", padx=(8, 0))
        self.wider = button(self.panel, "Share my public listing one link farther…", chat.internets.share_listing)
        self.body = box(self.panel)
        self.body.pack(fill="both", expand=True)
        scroll = tk.Scrollbar(self.body)
        scroll.pack(side="right", fill="y")
        self.view = view = tk.Text(self.body, bg=BG, fg=TEXT, state="disabled", cursor="hand2",
            wrap="word", bd=0, padx=3, pady=4, height=1, width=1, highlightthickness=0,
            font=(FONT, 10), yscrollcommand=scroll.set, takefocus=True)
        view.pack(fill="both", expand=True)
        scroll.configure(command=view.yview)
        view.tag_configure("index", foreground=MINT, font=(FONT, 10, "bold"))
        view.tag_configure("title", font=(HEADING, 11, "bold"))
        view.tag_configure("meta", foreground=DIM, font=(FONT, 9), spacing1=4, spacing3=13, lmargin1=40)
        view.tag_configure("space", spacing1=4, spacing3=13, lmargin1=40)
        view.tag_configure("detail", foreground=BLUE, font=(FONT, 9, "bold"))
        view.tag_configure("mark", background=PANEL)
        view.tag_configure("mention", foreground=MINT, font=(FONT, 9, "bold"))
        view.tag_configure("blank", foreground=DIM, spacing1=14, font=(FONT, 10))
        view.bind("<Button-1>", self.click)
        view.bind("<Return>", lambda _: self.open())
        view.bind("<Up>", lambda _: self.move(-1))
        view.bind("<Down>", lambda _: self.move(1))
        view.bind("<Tab>", lambda _: self.focus_next())
        view.bind("<Motion>", self.hover)

    def focus_next(self):
        self.view.tk_focusNext().focus_set()
        return "break"

    def changed(self, *_):
        self.queries[self.chat.page] = self.query.get()
        self.selected = None
        self.view.yview_moveto(0)
        self.chat.schedule_feed()

    def show(self):
        self.panel.pack(fill="both", expand=True)
        self.query.set(self.queries[self.chat.page])
        self.caption.configure(text="Filter" if self.chat.page == "internets" else "Search")
        self.refresh()
        self.search.focus_set()

    def toggle(self):
        if self.chat.page == "internets":
            self.chat.internets.refresh()
        else:
            self.newest = not self.newest
            self.refresh()
            self.view.yview_moveto(0)

    def threads(self):
        self.sort.configure(text="Newest first" if self.newest else "Active first")
        for key, topic in self.chat.discussions.ranked(self.query.get(), self.newest):
            n = len(topic.replies)
            info = f"{n} " + ("reply" if n == 1 else "replies")
            yield key, topic.first.body, topic.first.author + "    ·    " + topic.latest.stamp, info, False

    def internets(self):
        self.sort.configure(text="Refresh")
        state = self.chat.internets.snapshot
        if not state:
            return
        query = self.query.get().strip().casefold()
        for mine, rows in ((False, state["directory"]), (True, state["records"])):
            for r in sorted(rows, key=lambda row: row["name"].casefold()):
                if query not in (r["name"] + " " + r["id"]).casefold():
                    continue
                active = r["id"] == state["active"]
                status = "Via mesh" if r.get("via") else "Listed on Global"
                if mine:
                    status = ("Hosting" if r["owner"] else "Current") if active else "My Internets"
                info = "Passphrase" if r["locked"] else "Open"
                # Never publish an owner's local alias or the actual invitation.
                mention = not mine or (active and state["listed"] and r["owner"])
                yield r["id"], r["name"], status + "    ·    " + r["id"][:10], info, mention

    def refresh(self):
        internet = self.chat.page == "internets"
        state = self.chat.internets.snapshot
        if internet and state and state["listed"] and not state.get("mesh"):
            self.wider.pack(before=self.body, anchor="w", pady=(0, 8))
        else:
            self.wider.pack_forget()
        items = list(self.internets() if internet else self.threads())
        if self.rows == items and self.rows:
            return
        view = self.view
        top = view.yview()[0]
        self.rows = items
        view.configure(state="normal")
        view.delete("1.0", "end")
        if not items:
            if self.query.get():
                msg = "No matches. Try a shorter search."
            elif internet:
                msg = ("No listings yet. Open Web to create an Internet or join by invitation.\n"
                       "Public listings arrive through connected peers.")
            else:
                msg = ("Start a discussion in Public chat.\n"
                       "Posts and replies can travel through several peers.")
            view.insert("end", msg, ("blank",))
        for i, (_, name, meta, info, mention) in enumerate(items, 1):
            title = name if len(name) <= 115 else name[:114].rstrip() + "…"
            view.insert("end", f"{i:02}    ", ("index",), title + "\n", ("title",),
                        meta + "     ·     ", ("meta",), info, ("detail",))
            if mention:
                view.insert("end", "       Mention in chat", ("mention",))
            view.insert("end", "\n", ("space",))
            view.tag_add("space", f"{2*i}.0", f"{2*i+1}.0")
        view.configure(state="disabled")
        view.yview_moveto(top)
        self.highlight()

    def highlight(self):
        self.view.tag_remove("mark", "1.0", "end")
        if self.selected:
            i = self.position()
            if self.rows and self.rows[i][0] == self.selected:
                self.view.tag_add("mark", f"{2*i+1}.0", f"{2*i+3}.0")

    def position(self):
        return next((i for i, row in enumerate(self.rows) if row[0] == self.selected), 0)

    def move(self, delta):
        self.view.focus_set()
        if self.rows:
            i = min(max(0, self.position() + delta), len(self.rows) - 1)
            self.selected = self.rows[i][0]
            self.highlight()
            self.view.see(f"{2*i+1}.0")
            self.view.see(f"{2*i+2}.end")
        return "break"

    def hover(self, event):
        idx = self.view.index(f"@{event.x},{event.y}")
        i = (int(idx.split(".")[0]) - 1) // 2
        key = self.rows[i][0] if i < len(self.rows) else None
        if self.selected != key:
            self.selected = key
            self.highlight()

    def click(self, event):
        self.hover(event)
        if self.selected:
            tags = self.view.tag_names(f"@{event.x},{event.y}")
            if "mention" in tags:
                self.chat.mention(self.selected)
            else:
                self.open()
        return "break"

    def open(self):
        if self.chat.feed_job:
            self.chat.refresh_feed()
        if self.rows:
            key = self.rows[self.position()][0]
            if self.chat.page == "threads":
                self.chat.open_thread(key)
            else:
                self.chat.internets.review(key=key)
        return "break"
