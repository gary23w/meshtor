"""Run in a MeshTor test root with installed icons and a private test display."""
import os
import tempfile
if __name__ != "__main__" or not os.environ.get("DISPLAY") or os.environ.get("MESHTOR_TEST_DISPLAY") != os.environ["DISPLAY"]:
    raise SystemExit("Use a private MESHTOR_TEST_DISPLAY for this check.")

from types import SimpleNamespace
from unittest.mock import patch
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"rootfs/usr/local/lib/meshtor"))
import appearance
import cabinet, studio
import desk
import mail_app
import tkinter as tk
import chat,chat_style

with tempfile.TemporaryDirectory() as home, patch.object(appearance,"path",return_value=Path(home)/"appearance"):
    coast='print1-000110-aa381b'
    rail='print1-112001-ffc270'
    person=dict(name="portside",status="At the boathouse",bio="Mends sails. Collects radio plays.",code=rail,avatar="0100001012100121122222211222222112122121122332210122221000111100")
    d=cabinet.change(cabinet.read(),dict(slot="prints",name="Last train",item=rail,replace=True),None)
    cabinet.change(d,dict(slot="people",name="portside",item=person,replace=True),None)
    studio.save(studio.read(),dict(target="mail",code=coast))
    m=mail_app.Mail()
    m.active=SimpleNamespace(provider="AgentMail",email="sam@example.org",can_send=True)
    m.accounts=[m.active]
    m.compose()
    m.to.set_text("example@example.org")
    m.subject.set_text("Ferry")
    body=m.body.get_buffer()
    body.set_text("Tomorrow at six.")
    origin=m.area.get_children()[0].get_children()[0].get_children()
    paper,insert=origin[-2:]
    assert not insert.get_sensitive()
    paper.set_active(1)
    assert insert.get_sensitive() and m.look.code==rail
    m.apply_print()
    assert body.get_text(*body.get_bounds(),False)=="Tomorrow at six." and m.subject.get_text()=="Ferry" and m.to.get_text()=="example@example.org"
    insert.clicked()
    assert body.get_text(*body.get_bounds(),False)=="Tomorrow at six."+rail
    m.reset('inbox')
    assert m.look.code==coast
    m.window.hide()
    root=tk.Tk()
    with patch.object(chat,"Link"):
        c=chat.Chat(root)
        c.append(chat.ALL,"You",chat_style.profile_line(person))
        root.update()
        assert len(c.text.tag_ranges("profile"))==2
        c.style.set(rail,person["avatar"],False,True)
        assert c.text["bg"]=="#101928" and c.text.tag_cget("time","elide")=="1"
        c.compose.insert(0,"Existing draft")
        c.select("x"*50)
        assert c.style.image is None and c.text.tag_cget("time","elide")=="0"
        c.select(chat.ALL)
        assert c.style.image and c.compose.get()=="Existing draft"
        c.style.editor()
        popup=root.grab_current()
        def controls(w):
            for item in w.winfo_children():
                if isinstance(item,tk.Button):yield item
                yield from controls(item)
        button=next(b for b in controls(popup) if b["text"]=="Place in draft")
        button.invoke()
        assert c.compose.get()=="Existing draft"
        c.compose.delete(0,"end")
        button.invoke()
        assert c.compose.get()==chat_style.profile_line(person)
        assert c.name==""
        c.style.set()
        assert c.style.image is None and c.text["bg"]==desk.BG
        c.style.set(rail,person['avatar'])
        assert c.text['bg']=='#101928'
        root.destroy()
print("Local mail stationery, Chat profiles, conversation styles and drafts passed.")
