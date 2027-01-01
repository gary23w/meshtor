"""Exercise both arcade campaigns without opening an X display or using the GPU."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

LIB = Path(__file__).resolve().parents[1] / "rootfs/usr/local/lib/meshtor"
sys.path.insert(0, str(LIB))
from flight_game import Flight, GATES, STEP, TITLES, checkpoint
from flight_view import Arena
from meridian import indexed
from rain import Canvas


class FlightTests(unittest.TestCase):
    def test_simulation_uses_the_same_clock_at_30_and_120(self):
        for mode in TITLES:
            a, b = Flight(mode), Flight(mode)
            for s in (a, b):
                s.press("return")
                s.press("space")
                s.press("left")
            for _ in range(60):
                a.advance(1/30)
            for _ in range(240):
                b.advance(STEP)
            self.assertAlmostEqual(a.acc, b.acc, places=12)
            for key, value in vars(a).items():
                if key != "acc":
                    self.assertEqual(value, getattr(b,key), key)

    def test_pause_stops_motion_and_clears_keys(self):
        for mode in TITLES:
            s = Flight(mode)
            s.press("space")
            s.press("right")
            s.advance(.1)
            s.press("escape")
            self.assertEqual(s.state, "paused")
            self.assertFalse(s.held)
            x = s.x
            s.advance(.4)
            self.assertEqual(x, s.x)
            s.press("p")
            s.advance(5.)
            self.assertEqual(s.state, "paused")
            self.assertEqual(s.press("escape"), "close")

    def test_race_is_winnable_using_controls(self):
        s = Flight("rush")
        s.start()
        for _ in range(6000):
            if s.state != "playing":
                break
            z, goal, hazard = checkpoint(s.passed)
            self.assertGreaterEqual(abs(goal-hazard), 5)
            delta = goal-s.x-s.vx*.07
            s.held = {"right"} if delta > .25 else {"left"} if delta < -.25 else set()
            s.advance(STEP)
        self.assertEqual((s.state,s.hits,s.level,s.lives), ("won",GATES,3,4))

    def test_red_gate_damages_once_even_across_a_slow_frame(self):
        s = Flight("rush")
        s.start()
        z, _, s.x = checkpoint(0)
        s.distance = z-2.
        s.advance(.56)
        self.assertEqual((s.lives, s.passed), (3, 1))
        s.press("r")
        self.assertEqual((s.passed, s.lives, s.score), (0, 4, 0))

    def test_drone_waves_combat_repair_and_final_score(self):
        s = Flight("patrol")
        s.start()
        s.lives = 3
        s.repair.append([0,0,.02])
        s.advance(STEP)
        self.assertEqual(s.lives, 4)
        for _ in range(21):
            x,y,z,_ = s.drone(s.drones[0])
            s.shots.append([x,y,z-.3])
            s.advance(STEP)
        self.assertEqual((s.state,s.level,s.hits), ("won",3,21))
        self.assertGreater(s.score, 4200)

    def test_idle_pilot_is_vulnerable_and_can_restart(self):
        s = Flight("patrol")
        s.start()
        for _ in range(60):
            s.advance(.25)
        self.assertEqual((s.state,s.lives), ("lost",0))
        s.press("return")
        self.assertEqual((s.state,s.lives,s.hits), ("playing",4,0))

    def test_campaigns_fit_the_shader_and_share_one_geometry_buffer(self):
        for mode, title in TITLES.items():
            for ui in ("games.py","desktop.py"):
                self.assertIn(title,(LIB / ui).read_text())
            a = Arena.__new__(Arena)
            s = a.game = Flight(mode)
            vertices, indices, groups = indexed(a.models())
            self.assertLessEqual(len(vertices)//40,65536)
            self.assertEqual(len(groups),2+len(a.instances()))
            self.assertLess(max(indices),len(vertices)//40)
            s.start()
            s.press("space")
            for _ in range(120):
                s.advance(1/30)
                self.assertLessEqual(max(map(len, a.instances())),48)

    def test_no_swap_is_skipped_when_draining_duplicate_events(self):
        c = Canvas.__new__(Canvas)
        c.window, c.next_pump = 1, 0
        c.present, c.pump, c.flush = Mock(), Mock(), Mock()
        with patch("rain.time.monotonic",side_effect=[1.,1.008,1.016,1.042]):
            for _ in range(4):
                c.swap()
        self.assertEqual(c.present.call_count,4)
        self.assertEqual(c.pump.call_count,2)
        self.assertEqual(c.flush.call_count,2)


if __name__ == "__main__":
    unittest.main()
