"""Test message updates using an unconnected Tk window on a test display."""
from collections import OrderedDict
import os
from pathlib import Path
import sys
import time
import unittest
from unittest.mock import patch


@unittest.skipUnless(os.environ.get("MESHTOR_TEST_DISPLAY") and
                     os.environ.get("MESHTOR_TEST_DISPLAY") == os.environ.get("DISPLAY"),
                     "Set MESHTOR_TEST_DISPLAY to the isolated test display for Tk checks")
class History(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        with patch.object(sys, "path", sys.path.copy()):
            sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rootfs/usr/local/lib/meshtor"))
            from chat import Chat, ALL
        self.root = tk.Tk()
        self.addCleanup(self.root.destroy)
        self.chat = chat = Chat.__new__(Chat)
        chat.logs = OrderedDict()
        chat.current = ALL
        chat.text = tk.Text(self.root, state="disabled", width=60, height=14, wrap="word")
        chat.text.pack()
        for i in range(150):
            chat.append(ALL, "Peer", f"body {i}")
        self.root.update()

    def test_burst_preserves_selection_position_and_limit(self):
        chat = self.chat
        view = chat.text
        view.yview_moveto(.50)
        self.root.update()
        view.tag_add("sel", "224.0", "224.end")
        selected = view.get("sel.first", "sel.last")
        start = time.perf_counter()
        for i in range(150, 190):
            chat.append(chat.current, "Peer", f"body {i}")
        self.root.update()
        elapsed = (time.perf_counter() - start) * 1000
        self.assertEqual(view.get("sel.first", "sel.last"), selected)
        self.assertLess(view.yview()[1], .95)
        self.assertEqual(str(view["state"]), "disabled")
        actual = view.get("1.0", "end")
        self.assertNotIn("body 39\n", actual)
        self.assertIn("body 40\n", actual)
        self.assertTrue(view.tag_ranges("Peer"))
        chat.render()
        self.assertEqual(view.get("1.0", "end"), actual)
        print(f"40 incoming messages with full history in {elapsed:.1f} ms")

    def test_follow_latest_includes_header_and_body(self):
        chat = self.chat
        chat.append(chat.current, "You", "sent")
        self.root.update()
        self.assertGreater(chat.text.yview()[1], .99)
        self.assertTrue(chat.text.tag_ranges("You"))
        self.assertEqual(chat.text.get("449.0", "449.end"), "sent")

    def test_copy_from_disabled_history_to_an_entry(self):
        import tkinter as tk
        from desk import text_menus
        text_menus(self.root)
        field = tk.Entry(self.root)
        field.pack()
        view = self.chat.text
        view.tag_add("sel", "449.0", "449.end")
        view.event_generate("<<Copy>>")
        self.root.update()
        field.event_generate("<<Paste>>")
        self.root.update()
        self.assertEqual(field.get(), "body 149")
        self.assertEqual(str(view["state"]), "disabled")
