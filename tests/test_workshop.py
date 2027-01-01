"""Exercise Studio, local identity, owner pages and explicit Global transfers offline."""
import http.client
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

LIB = Path(__file__).resolve().parents[1] / "rootfs/usr/local/lib/meshtor"
sys.path.insert(0, str(LIB))
import appearance
from bulletins import Board
import cabinet
import chat_style
import desktop_print
from hub import Hub
import layout
import pages
from portal import LocalServer
import start_panel

COAST = "print1-000110-aa381b"
RAIL = "print1-112001-ffc270"
PIXELS = "0213"*16
PERSON = dict(name="River", avatar=PIXELS, code=COAST, status="At the pier", bio="I collect radios.")
FRONT = dict(template="poster", order=list(cabinet.SECTIONS), hide=["library"], links=["pier.mesh"],
             emblem=PIXELS, banner="3210"*72, navigation="tabs", feature="pier.mesh")
CHALLENGE = dict(title="Harbor", prompt="Make an invitation for the ferry.", rule=0, choice=1, art=PIXELS)
DESKTOP = dict(code=COAST, wall="plate", edge="top", clock="12", title="center", pins=["chat", "web", "tools"],
               home=list(reversed(desktop_print.HOME)))


class Studio(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(appearance, "path", return_value=self.home / "appearance"))

    def test_private_drawer_capacity_overwrite_and_bad_data(self):
        def add(name, **changes):
            return cabinet.change(cabinet.read(), dict(dict(slot="prints", name=name, item=RAIL), **changes), None)
        for i in range(24):
            add(str(i))
        with self.assertRaises(ValueError):
            add("25")
        with self.assertRaises(ValueError):
            add("0", item=COAST)
        self.assertEqual(add("0", item=COAST, replace=True)["prints"]["0"], COAST)
        self.assertNotIn("11", add("11", remove=True)["prints"])
        add("River", slot="people", item=PERSON)
        self.assertEqual(cabinet.path().stat().st_mode & 0o777, 0o600)
        for bad in (dict(PERSON, name="other"), dict(PERSON, bio="mt1.t"+"Z"*64),
                    dict(PERSON, avatar="2002"), dict(PERSON, bio="a\nb"), dict(PERSON, tracking=True)):
            with self.assertRaises(ValueError):
                add("River", slot="people", item=bad, replace=True)
        self.assertEqual(cabinet.read()["people"], {"River":PERSON})
        for raw in (b"null", b"{}"*16000, b"bad", b"\xff", b'{"pin":null}'):
            cabinet.path().write_bytes(raw)
            self.assertEqual(cabinet.read(), cabinet.empty())

    def test_profiles_readable_only_after_explicit_card(self):
        from chat import valid_text
        from discussions import line
        body = chat_style.profile_line(PERSON)
        self.assertEqual(chat_style.profile(body), PERSON)
        self.assertTrue(valid_text(line(body, "River", "f"*16)))
        for bad in (body+"x", body.replace(COAST,"https://example.org"), body.replace("River","bad name"),
                    body+"\n", body.replace(PIXELS, "4"*64), "Just a message"):
            self.assertIsNone(chat_style.profile(bad))

    def test_signed_club_round_trip_and_local_priority(self):
        host, visitor = Hub("global","/nonexistent"), Hub("global","/nonexistent")
        self.addCleanup(host.close)
        self.addCleanup(visitor.close)
        def change(hub, action, **fields):
            return hub.change(dict(action=action, generation=hub.generation, **fields))
        change(host, "create", title="Pier club", color="sky")
        change(host, "put", name="pier.mesh", label="Meet", body="Every Sunday at five.")
        cards = dict(front=FRONT, profile=PERSON, challenge=CHALLENGE, gallery=[["Dawn","River",COAST]])
        for i, (kind, item) in enumerate(cards.items(), 2):
            change(host, "share-card", kind=kind, item=item, version=i)
        doc = host.record["doc"]
        self.assertEqual(cabinet.cards(doc), cards)
        change(host, "local-front", previous=None, item=dict(FRONT, template="plain"))
        self.assertEqual(cabinet.cards(host.effective_doc()), cards)
        with self.assertRaises(pages.Problem):
            change(host, "local-front", previous=None, item=None)
        change(visitor,"join",token=host.record["token"])
        visitor.challenges["host"] = nonce = secrets.token_hex(12)
        packet = pages.signed(host.record,"front-v1",[nonce,doc])
        self.assertNotIn("plain",packet)
        with self.assertRaises(pages.Problem):
            visitor.receive("host",packet.replace(COAST,RAIL),time.monotonic())
        visitor.receive("host",packet,time.monotonic())
        self.assertEqual(cabinet.cards(visitor.effective_doc()),cards)
        self.assertNotIn("front",visitor.record)
        with self.assertRaises(pages.Problem):
            change(visitor,"share-card",kind="profile",item=PERSON,version=6)
        action = dict(slot="badges", name="Harbor", task=CHALLENGE, item=RAIL)
        for bad in (dict(action,item=COAST), dict(action,task=dict(CHALLENGE,title="Other"))):
            with self.assertRaises(ValueError):
                cabinet.change(cabinet.empty(),bad,visitor.effective_doc())
        result = cabinet.change(cabinet.empty(),action,visitor.effective_doc())
        self.assertEqual(result["badges"], {"Harbor":PIXELS})
        result = cabinet.change(result,dict(slot="pin",name="Harbor"),None)
        self.assertEqual(cabinet.change(result,dict(slot="badges",name="Harbor",remove=True),None),cabinet.empty())
        change(host,"remove",name="challenge.mesh")
        self.assertNotIn("challenge",cabinet.cards(host.effective_doc()))
        with self.assertRaises(pages.Problem):
            change(host,"share-card",version=6,kind="challenge",item=CHALLENGE)
        change(host,"put",name="challenge.mesh",label="My own page",body="Keep me.")
        with self.assertRaises(pages.Problem):
            change(host,"share-card",version=8,kind="challenge",item=CHALLENGE)
        self.assertEqual(host.record["doc"]["pages"]["challenge.mesh"]["body"],"Keep me.")

    def test_only_strict_cards_recognized_and_maximum_page_fits(self):
        names = ["a"*31+str(i)+".mesh" for i in range(5)]
        front = dict(FRONT, feature=names[0], links=names, hide=["library","club","directory","publicPages"])
        self.assertTrue(cabinet.front(front))
        self.assertLessEqual(len(cabinet.encode("front",front)),640)
        for bad in (dict(FRONT,template="body{}"),dict(FRONT,order=["pages"]*7),
                    dict(FRONT,hide=["pages"]),dict(FRONT,banner="1"*289),
                    dict(FRONT,links=["file:///etc/passwd"]),dict(FRONT,feature="not a page")):
            self.assertFalse(cabinet.front(bad))
        for kind, (name,label) in cabinet.CARDS.items():
            for bad in ("{}", "null", "true", '["<script>"]', '{"banner":[]}', '"hello"'):
                self.assertEqual(cabinet.cards({"pages":{name:dict(label=label,body=bad)}}),{})
        self.assertFalse(cabinet.gallery([["T","C",COAST]]*7))
        self.assertFalse(cabinet.challenge(dict(CHALLENGE,rule=True)))
        self.assertFalse(cabinet.challenge(dict(CHALLENGE,art="0"*64)))

    def test_generated_desktop_keeps_controls_and_rejects_commands(self):
        desktop_print.save(DESKTOP)
        self.assertEqual(desktop_print.active(),DESKTOP)
        for key, value in (("edge","left\nbad"),("pins",["web","web"]),("pins",["sh"]),
                           ("wall","file:/"),("clock","%S"),("code","no"),("home",["web"])):
            with self.assertRaises(ValueError):
                desktop_print.save(dict(DESKTOP, **{key:value}))
        name = appearance.DEFAULT
        rc, panel = layout.profile(self.home, appearance.THEMES[name])
        for f in (rc,panel):
            f.parent.mkdir(parents=True,exist_ok=True)
        rc.write_text("<theme><name>MeshTor</name></theme>")
        panel.write_text("panel_position = bottom center horizontal\nlauncher_item_app = a.desktop\ntime1_format = %H:%M\n")
        config, bar = desktop_print.files(self.home,self.home,name,DESKTOP)
        self.assertIn(b"MeshTorPrint",config)
        self.assertEqual(bar.count(b"launcher_item_app = "),4)
        self.assertEqual(bar.count(b"--logout"),1)
        self.assertIn(b"top center horizontal",bar)
        self.assertIn(b"time1_format = %I:%M %p",bar)
        self.assertLess(bar.index(b"home.desktop"),bar.index(b"chat.desktop"))
        custom = dict(DESKTOP, pins=["garrett", "web", "mail"])
        _, saved = desktop_print.files(self.home, self.home, name, custom)
        self.assertLess(saved.index(b"agent-garrett.desktop"), saved.index(b"meshtor-web.desktop"))
        self.assertLess(saved.index(b"meshtor-web.desktop"), saved.index(b"meshtor-mail.desktop"))
        self.assertNotIn(b"chat.desktop",desktop_print.files(self.home,self.home,name,DESKTOP,offline=True)[1])
        self.assertIn("justify: center",(self.home/".themes/MeshTorPrint/openbox-3/themerc").read_text())
        self.assertGreater(start_panel.geometry(1024,768,top=True)[1],layout.PANEL_HEIGHT)
        appearance.save_access(False,True)
        self.assertIsNone(desktop_print.active())
        self.assertEqual(desktop_print.read(),DESKTOP)
        desktop_print.save(None)
        self.assertIsNone(desktop_print.read())

    def test_private_editor_requires_local_token_generation_and_revision(self):
        hub=Hub("private","/nonexistent")
        self.addCleanup(hub.close)
        server=LocalServer(hub,0)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        self.addCleanup(server.shutdown)

        def post(action, token=server.token, **items):
            con=http.client.HTTPConnection(server.host,timeout=3)
            data=dict(dict(action=action,generation=hub.generation),**items)
            con.request("POST","/api",json.dumps(data),{"Origin":"http://"+server.host,
                        "Content-Type":"application/json","X-MeshTor":token})
            res=con.getresponse()
            raw=res.read()
            con.close()
            return res.status,json.loads(raw) if raw else None

        self.assertEqual(post("open-drawer","wrong")[0],403)
        self.assertEqual(post("open-drawer",generation="old")[0],400)
        self.assertEqual(post("drawer",revision=0,slot="people",name="River",item=PERSON)[0],200)
        self.assertNotIn("River",json.dumps(post("state")[1]))
        self.assertEqual(post("open-drawer")[1]["drawer"]["people"]["River"],PERSON)
        self.assertEqual(post("desktop-print",revision=0,item=DESKTOP)[0],400)
        self.assertEqual(post("desktop-print",revision=1,item=DESKTOP)[1]["desktop"],DESKTOP)
        self.assertEqual(post("desktop-print",revision=2,item=None)[1]["desktop"],None)
        self.assertFalse(hub.board and hub.board.sharing)

    def test_global_print_request_one_block_no_automatic_fetch_or_reshare(self):
        from test_bulletins import Channel
        source, reader = Channel("reader"), Channel("source")
        seller, buyer = Board(), Board()
        body="MeshTor print 1\n"+COAST+"\nRiver"
        offer=dict(action="global-publish",title="Print · Dawn",body=body)
        with self.assertRaises(ValueError):
            seller.change_public(offer)
        seller.change_public(dict(offer,public=True))
        now=time.monotonic()
        seller.tick(source,now)
        packet=source.drain()[0][1]
        self.assertNotIn(COAST,packet)
        buyer.receive_public(reader,"source",packet,now)
        buyer.tick(reader,now)
        self.assertFalse(reader.drain())
        self.assertEqual(buyer.status()["items"][0]["title"],offer["title"])
        buyer.change_public(dict(action="global-fetch",id=seller.key))
        buyer.tick(reader,now+.1)
        wants=reader.drain()
        self.assertEqual(len(wants),1)
        seller.receive_public(source,"reader",wants[0][1],now+.1)
        buyer.receive_public(reader,"source",source.drain()[0][1],now+.2)
        self.assertTrue(buyer.complete)
        self.assertFalse(buyer.sharing)
        self.assertEqual(buyer.change_public(dict(action="global-read",id=seller.key,offset=0))["text"],body)


if __name__ == "__main__":
    unittest.main()
