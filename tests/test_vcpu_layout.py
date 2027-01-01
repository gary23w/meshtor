"""Exercise the optional per-guest CPU layout without booting a VM."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, call, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import live_pair


class PlacementTests(unittest.TestCase):
    def setUp(self):
        files = tempfile.TemporaryDirectory()
        self.addCleanup(files.cleanup)
        self.root = Path(files.name)
        for i in range(12):
            top = self.root / f"cpu{i}" / "topology"
            top.mkdir(parents=True)
            (top / "thread_siblings_list").write_text(f"{i%6},{i%6+6}\n")

    def test_uses_one_allowed_worker_per_core_and_leaves_headroom(self):
        self.assertEqual(live_pair.core_plan(range(12), 4, self.root), [2, 3, 4, 5])
        self.assertEqual(live_pair.core_plan(range(6, 12), 4, self.root), [8, 9, 10, 11])
        self.assertEqual(live_pair.core_plan(range(5), 4, self.root), [])
        (self.root / "cpu3/topology/thread_siblings_list").write_text("unknown")
        self.assertEqual(live_pair.core_plan(range(12), 4, self.root), [])

    def test_normal_and_paired_launchers_keep_their_titles(self):
        for single, spread in ((True, False), (False, True), (True, True)):
            args = live_pair.command("test.iso", 1, single=single, spread=spread)
            name = args[args.index("-name")+1]
            self.assertEqual(name, "MeshTor OS - Live 1" +
                             (",debug-threads=on" if single and spread else ""))
            self.assertNotIn("-qmp", args)

    def apply_plan(self, labels, setter):
        for tid, label in labels.items():
            task = self.root / str(tid)
            task.mkdir()
            (task / "comm").write_text(label + "\n")
        guest = Mock(pid=123)
        guest.poll.return_value = None
        with patch.object(live_pair, "Path", return_value=self.root), \
                patch.object(live_pair, "core_plan", return_value=[6, 8]), \
                patch.object(live_pair.os, "sched_getaffinity", return_value={6, 7, 8}, create=True), \
                patch.object(live_pair.os, "sched_setaffinity", setter, create=True):
            return live_pair.spread_workers(guest, 2)

    def test_pins_only_identified_vcpus_in_guest_order(self):
        setter = Mock()
        self.assertTrue(self.apply_plan({52: "CPU 1/KVM", 55: "CPU 0/KVM", 56: "GTK"}, setter))
        self.assertEqual(setter.call_args_list, [call(55, {6}), call(52, {8})])

    def test_unknown_layout_is_left_alone(self):
        setter = Mock()
        self.assertFalse(self.apply_plan({52: "CPU 1/KVM", 55: "QEMU", 56: "GTK"}, setter))
        setter.assert_not_called()

    def test_partial_failure_restores_affinity(self):
        setter = Mock(side_effect=[None, OSError(), None, None])
        self.assertFalse(self.apply_plan({52: "CPU 0/KVM", 55: "CPU 1/KVM"}, setter))
        self.assertIn(call(52, {6, 7, 8}), setter.call_args_list)
