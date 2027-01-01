"""Headless checks for the same verdict used by the visible rain test."""
import math
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "rootfs/usr/local/lib/meshtor"))
sys.path.insert(0, str(ROOT / "tests"))
import harness_load
import rain
import meridian
import storm_scene as storm


class RainTest(unittest.TestCase):
    def test_screen_gpu_timer_keeps_pending_slots_and_draws_every_frame(self):
        g = Mock()
        g.glGetQueryiv.return_value = 64
        g.glGenQueries.return_value = [17, 18]
        timer = storm.ScreenTimer(g)
        timer.draw()
        timer.draw()
        g.glGetQueryObjectiv.assert_not_called()
        g.glGetQueryObjectiv.return_value = False
        timer.draw()
        g.glGetQueryObjectuiv.assert_not_called()
        # Frame 3 couldn't get a slot. It still drew, and the result for
        # frame 1 stays attached to frame 1 instead of shifting by two.
        self.assertEqual(g.glBeginQuery.call_count, 2)
        self.assertEqual(g.glDrawArrays.call_count, 3)
        g.glGetQueryObjectiv.return_value = True
        g.glGetQueryObjectuiv.side_effect = [202, 101, 404]
        timer.draw()
        self.assertEqual(list(timer.finish(3)), [202, -1, 404])
        self.assertEqual(g.glDrawArrays.call_count, 4)
        self.assertEqual(g.glEndQuery.call_count, 3)
        g.glDeleteQueries.assert_called_once()
        g.glFinish.assert_not_called()

    def test_screen_gpu_timer_rejects_unusable_readings(self):
        g = Mock()
        g.glGetQueryiv.return_value = 0
        with self.assertRaisesRegex(RuntimeError, "timer"):
            storm.ScreenTimer(g)
        g.glGenQueries.assert_not_called()
        g.glGetQueryiv.return_value = 32
        g.glGenQueries.return_value = [101, 102, 103, 104]
        g.glGetQueryObjectiv.side_effect = [True, True, False, True]
        g.glGetQueryObjectuiv.side_effect = [0, 0xffffffff, 54321]
        timer = storm.ScreenTimer(g)
        for _ in range(4):
            timer.draw()
        self.assertEqual(list(timer.finish(4)), [-1, -1, -1, 54321])
        g.glDeleteQueries.assert_called_once()

    def test_screen_gpu_timer_rejects_missing_measurements_after_warmup(self):
        g = Mock()
        g.glGetQueryiv.return_value = 64
        g.glGenQueries.return_value = [100, 101]
        g.glGetQueryObjectiv.side_effect = [True, False]
        g.glGetQueryObjectuiv.return_value = 1000
        timer = storm.ScreenTimer(g)
        timer.draw()
        timer.draw()
        with self.assertRaisesRegex(RuntimeError, "No valid"):
            timer.finish(1)
        g.glDeleteQueries.assert_called_once()

    def test_screen_gpu_timer_ends_a_query_on_draw_error(self):
        g = Mock()
        g.glGetQueryiv.return_value = 64
        g.glGenQueries.return_value = [104]
        g.glDrawArrays.side_effect = RuntimeError("draw failed")
        with self.assertRaisesRegex(RuntimeError, "draw failed"):
            storm.ScreenTimer(g).draw()
        g.glEndQuery.assert_called_once_with(g.GL_TIME_ELAPSED)

    def test_editor_ready_before_or_after_window_relabel(self):
        for title in ("Untitled - Mousepad", "Text editor · Untitled 1"):
            listing = "0x02 0 456 local Text editor · Another\n0x03 0 123 local " + title
            with patch.object(harness_load.subprocess, "check_output", return_value=listing):
                self.assertEqual(harness_load.find_window("Mousepad", 123), "0x03")

    def test_distinct_cpus_in_a_disposable_guest(self):
        cpus = {0, 2, 4, 6}
        self.assertEqual(harness_load.split_cores("web", cpus), [0, 2])
        self.assertEqual(harness_load.split_cores("garrett", cpus), [4])
        self.assertEqual(harness_load.split_cores("rain", cpus), [6])
        with self.assertRaises(ValueError):
            harness_load.split_cores("rain", {0, 1})

    def test_timing_rows_keep_every_interval_and_release_storage(self):
        log = rain.FrameLog(4)
        for i in range(12000):
            log.append((i, 0, 75, 275000))
        self.assertEqual(len(log), 12000)
        self.assertEqual(len(log.data), 12000*4*8)
        self.assertEqual(list(log)[-1], (11999, 0, 75, 275000))
        log.clear()
        self.assertEqual(len(log), 0)
        log.append((4, 1, 2, 3))
        self.assertEqual(list(log), [(4, 1, 2, 3)])

    def test_storm_works_with_ordinary_pages(self):
        with patch.object(storm, "CELLS", 16), patch.object(storm, "mmap", spec=()):
            field = storm.wind_field()
            self.assertEqual(len(field), 16)
            field[-1] = 0x1234
            self.assertEqual(field[15], 0x1234)

    def test_storm_falls_back_when_a_private_mapping_is_denied(self):
        with patch.object(storm, "CELLS", 16), patch.object(storm, "mmap") as memory:
            memory.MAP_ANONYMOUS, memory.MAP_PRIVATE = 32, 2
            memory.mmap.side_effect = PermissionError
            field = storm.wind_field()
            memory.mmap.assert_called_once_with(-1, 64, flags=34)
            self.assertEqual(len(field), 16)

    def test_storm_has_a_fixed_cost_and_real_reflected_geometry(self):
        models = storm.storm_models()
        vertices, indices, runs = meridian.indexed(models, flat_normals=storm.Storm.flat_normals)
        self.assertLess(max(indices), len(vertices)//40)
        self.assertEqual([count for _, count in models], [26, 1, 384, 24576])
        self.assertEqual(storm.workload(runs), 639140)
        self.assertEqual(storm.STREAM_BYTES, 768 * 1024)
        self.assertEqual(storm.FIELD_MIB, 64)
        for mesh, _ in models:
            self.assertTrue(all(map(math.isfinite, mesh.data)))
        scene = storm.Storm.__new__(storm.Storm)
        g = scene.gl = Mock()
        g.GL_COLOR_BUFFER_BIT, g.GL_DEPTH_BUFFER_BIT = 1, 2
        scene.stream, scene.mirror, scene.fbo = 6, 7, 9
        scene.wait_ns, scene.fence = 0, None
        scene.drops, scene.drop_vao, scene.vao, scene.aspect, scene.aspect_ratio = 23, 24, 25, 26, 1.6
        scene.group, scene.mirrored, scene.reflection, scene.positions = 8, 10, 11, 12
        scene.runs = runs
        scene.sheets = [m.open_count for m, _ in models[:3]]
        self.assertEqual(scene.first_target(), scene.mirror)
        scene.update_weather = g.update_weather
        with patch.object(storm, "perf_counter_ns", side_effect=AssertionError):
            scene.draw_models()
        order = [call[0] for call in g.mock_calls]
        self.assertEqual(order.count("glFlush"), 1)
        self.assertEqual(order.count("update_weather"), 1)
        self.assertEqual(order[:order.index("glFlush")].count("glDrawElementsInstanced"), 12)
        self.assertLess(order.index("glFlush"), order.index("update_weather"))
        self.assertLess(order.index("update_weather"), order.index("glBufferSubData"))
        self.assertEqual(order[order.index("glBufferSubData"):].count("glDrawElementsInstanced"), 1)
        g.glBindFramebuffer.assert_called_once_with(g.GL_FRAMEBUFFER, 9)
        g.glClear.assert_called_once_with(3)
        g.glEnable.assert_any_call(g.GL_CLIP_DISTANCE0)
        g.glDisable.assert_any_call(g.GL_CLIP_DISTANCE0)
        self.assertEqual([c.args[0] for c in g.glBindVertexArray.call_args_list], [24, 25])
        g.glUseProgram.assert_called_once_with(scene.drops)
        g.glUniform1f.assert_called_once_with(scene.aspect, scene.aspect_ratio)
        calls = g.glDrawElementsInstanced.call_args_list
        self.assertEqual([c.args[4] for c in calls], [26, 1, 384]*4+[24576])
        self.assertEqual(sum(c.args[1]*c.args[4] for c in calls), 3*639140)
        for i, (start, count, copies) in enumerate(runs[:3]):
            for offset in (0, 6):
                box, sheet = calls[offset+i].args, calls[offset+i+3].args
                self.assertEqual(sheet[3].value or 0, start*2)
                self.assertEqual(box[3].value, (start+sheet[1])*2)
                self.assertEqual(box[1]+sheet[1], count)
                self.assertEqual(box[1]%36, 0)
        self.assertEqual([c.args[0] for c in g.glCullFace.call_args_list],
                         [g.GL_BACK, g.GL_FRONT, g.GL_BACK])
        self.assertEqual([c.args[0] for c in g.glDisable.call_args_list].count(g.GL_CULL_FACE), 2)
        g.glBufferData.assert_not_called()
        g.glBufferSubData.assert_called_once_with(g.GL_ARRAY_BUFFER, 0, 768 * 1024, 12)
        g.glDepthMask.assert_called_with(True)
        g.glDisable.assert_called_with(g.GL_BLEND)

    def test_flat_indexing_preserves_every_shader_input_used_for_storm(self):
        models = storm.storm_models()
        full, src, runs = meridian.indexed(models)
        compact, dst, draws = meridian.indexed(models, flat_normals=True)
        self.assertEqual(runs, draws)
        self.assertEqual(len(src), len(dst))
        self.assertLess(len(compact), len(full))
        for i, (before, after) in enumerate(zip(src, dst)):
            a = full[before*40:(before+1)*40]
            b = compact[after*40:(after+1)*40]
            if i % 3 == 2:
                self.assertEqual(a, b)
            else:
                self.assertEqual(a[:12]+a[24:], b[:12]+b[24:])

    def test_storm_avoids_an_extra_flush_when_the_driver_is_idle(self):
        scene = storm.Storm.__new__(storm.Storm)
        scene.cost = (30, 5400)
        scene.presented(800, 120)
        self.assertFalse(scene.overlap)
        scene.presented(3000, 120)
        self.assertTrue(scene.overlap)
        scene.cost = (1540, 1200)
        scene.presented(600, 120)
        self.assertTrue(scene.overlap)
        scene.presented(600, 60)
        self.assertFalse(scene.overlap)

    def test_storm_waits_before_updating_the_drop_buffer(self):
        scene = storm.Storm.__new__(storm.Storm)
        g = scene.gl = Mock()
        scene.wait_ns, scene.fence, scene.overlap = 0, 24, False
        scene.stream_wait = True
        scene.fbo, scene.reflection, scene.stream = 1, 2, 3
        scene.drops, scene.aspect, scene.aspect_ratio, scene.drop_vao = 4, 5, 2, 6
        scene.vao, scene.positions = 7, 8
        scene.runs = [(0, 6, 1)] * 4
        scene.draw_solids = g.solids
        scene.update_weather = g.weather
        g.GL_COLOR_BUFFER_BIT, g.GL_DEPTH_BUFFER_BIT = 0x4000, 0x100
        g.glClientWaitSync.return_value = g.GL_CONDITION_SATISFIED
        scene.draw_models()
        self.assertIsNone(scene.fence)
        events = [c[0] for c in g.mock_calls if c[0] in (
            "solids", "weather", "glClientWaitSync", "glDeleteSync", "glBufferSubData")]
        self.assertEqual(events, ["solids", "solids", "weather", "glClientWaitSync",
                                  "glDeleteSync", "glBufferSubData"])
        scene.fence = 25
        g.glClientWaitSync.return_value = g.GL_TIMEOUT_EXPIRED
        with self.assertRaises(RuntimeError):
            scene.draw_models()
        self.assertIsNone(scene.fence)
        self.assertEqual(g.glBufferSubData.call_count, 1)

    def test_resize_finishes_the_old_frame_before_touching_targets(self):
        scene = storm.Storm.__new__(storm.Storm)
        scene.scale, scene.fence, scene.stream_wait = 100, 11, True
        scene.extent = (1200, 590)
        g = scene.gl = Mock()
        g.glClientWaitSync.return_value = g.GL_TIMEOUT_EXPIRED
        with self.assertRaisesRegex(RuntimeError, "GPU timeout"):
            meridian.Flythrough.draw(scene, 640, 480, 0.)
        g.glDeleteSync.assert_called_once_with(11)
        g.glBindFramebuffer.assert_not_called()
        self.assertEqual(scene.extent, (1200, 590))
        self.assertIsNone(scene.fence)

    def test_storm_never_reduces_load_to_pass(self):
        perfect = rain.score([1000/120]*1201)
        self.assertTrue(rain.storm_pass(perfect, 120))
        self.assertFalse(rain.storm_pass(dict(perfect, rolling_min=118), 120))
        self.assertFalse(rain.storm_pass(dict(perfect, late=1), 120))
        scene = storm.Storm.__new__(storm.Storm)
        scene.wind = None
        with patch.object(Path, "read_text", return_value="MemAvailable: 50000 kB\n"), \
                patch.object(storm, "Wind") as field:
            with self.assertRaises(MemoryError):
                scene.start_weather()
            field.assert_not_called()

    def test_storm_reports_only_measured_steps_and_releases_the_field(self):
        scene = storm.Storm.__new__(storm.Storm)
        scene.wind, scene.positions = object(), object()
        scene.physics = [(9000, 24000), (601, 630), (605, 1300), (610, 640)]
        scene.trace = True
        scene.usage = [(1, 2, 3, 4, 5, 6), (626, 45, 0, 0, 1, 0), (6, 5, 4, 3, 2, 1)]
        scene.stages = [(9999,)*11, (4,)*11, (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 37), (9,)*11]
        with patch.object(Path, "read_text", return_value="VmHWM:   121000 kB\n"), \
                patch("builtins.print") as log:
            scene.report_weather([8.3, 18.1, 8.4])
            log.assert_any_call("Storm weather at longest frame", 2, "CPU/wall µs", 605, 1300, flush=True)
            log.assert_any_call("Storm submit µs setup/mirror/city/kick/upload/drops/rebind/state/screen/fence, draw CPU incl fence at longest frame",
                                2, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 37, flush=True)
            log.assert_any_call("Storm submit", "mirror", "wall µs median/p95/max", 4, 9, 9, flush=True)
            log.assert_any_call("Storm thread", 2, "user/sys µs, minor/major faults, voluntary/involuntary switches",
                                626, 45, 0, 0, 1, 0, flush=True)
            log.assert_any_call("Storm physics", "CPU", "µs median/p95/max", 605, 610, 610,
                                "steps", 3, flush=True)
            log.assert_any_call("Storm process peak RSS KiB", 121000, flush=True)
        scene.release_weather()
        self.assertIsNone(scene.wind)
        self.assertIsNone(scene.positions)
        self.assertEqual(scene.physics, [])
        self.assertEqual(scene.stages, [])
        self.assertEqual(scene.usage, [])

    def test_dense_sampling_does_not_expand_or_replay_the_health_interval(self):
        samples = []
        with patch.object(harness_load, "reference_cost", return_value=(64, 125)), \
                patch.object(harness_load.time, "monotonic", side_effect=[4.0, 4.0, 4.01, 4.55]), \
                patch.object(harness_load.time, "sleep") as sleep:
            harness_load.sample_interval(b"x", samples, 1, 16)
            self.assertEqual(samples, [(3.0, 64, 125)])
            sleep.assert_called_once_with(1/16)

    def test_no_reference_work_in_default_run(self):
        with patch.object(harness_load, "reference_cost") as cost, \
                patch.object(harness_load.time, "sleep") as sleep:
            harness_load.sample_interval(None, [], 1, 2)
            cost.assert_not_called()
            sleep.assert_called_once_with(.5)

    def test_reference_reports_thread_time_for_each_operation(self):
        with patch.object(harness_load.time, "thread_time_ns",
                          side_effect=(1_000_000, 1_040_000, 1_165_000)):
            self.assertEqual(harness_load.reference_cost(bytes(range(256))*1024), (40, 125))

    def test_render_thread_stats_handle_comm_and_missing_pid(self):
        with patch.object(Path, "read_text", side_effect=[
            "55000000 201000 92", "72 (rain ) gl) S 2 3 4 5 6 7 8 9 10 11", FileNotFoundError(),
        ]):
            self.assertEqual(harness_load.main_thread(72), (55000000, 201000, 10))
            self.assertIsNone(harness_load.main_thread(72))

    def test_meridian_draws_the_same_geometry_at_each_scale(self):
        batches = meridian.batches()
        vertices, indices, runs = meridian.indexed(batches)
        self.assertLess(len(vertices) // 40, len(indices) * .72)
        for (start, count, instances), (model, copies) in zip(runs, batches):
            self.assertEqual(instances, copies)
            replay = b"".join(vertices[40*i:40*(i+1)] for i in indices[start:start+count])
            self.assertEqual(replay, model.data.tobytes())
        self.assertEqual([count for _, count in batches], [26, 1, 96])
        self.assertEqual(sum(len(m.data)//30 * k for m, k in batches), 88210)
        for (mesh, copies), (again, _) in zip(batches, meridian.batches()):
            self.assertEqual(mesh.data, again.data)
            self.assertEqual(len(mesh.data) % 30, 0)
            self.assertTrue(all(math.isfinite(f) for f in mesh.data))
            for i in range(3, len(mesh.data), 10):
                self.assertAlmostEqual(math.hypot(*mesh.data[i:i+3]), 1, places=5)
        self.assertIn(200, rain.SCALES)

    def test_flight_profile_uses_the_costs_of_the_slowest_frame(self):
        line = rain.phase_report([8, 45, 9], [(1, 20, 25, 6000), (15, 810, 20, 43155), (1, 20, 25, 7100)])
        self.assertIn("Slowest #2 µs 45000 15 810 20 43155 1000", line)

    def test_meridian_scales_only_the_offscreen_target(self):
        scene = meridian.Flythrough.__new__(meridian.Flythrough)
        g = scene.gl = Mock()
        scene.private, scene.fence, scene.extent = True, None, None
        scene.scale = 200
        scene.fbo = scene.vao = scene.city = scene.post = scene.view = scene.light = 1
        scene.group = scene.texture = scene.depth = 1
        scene.runs = [(0, 300, 26), (300, 30, 1), (330, 30, 96)]
        g.GL_COLOR_BUFFER_BIT, g.GL_DEPTH_BUFFER_BIT = 0x4000, 0x100
        g.glCheckFramebufferStatus.return_value = g.GL_FRAMEBUFFER_COMPLETE
        scene.draw(1220, 591, .5)
        self.assertEqual(scene.extent, (2440, 1182))
        self.assertEqual(g.glDrawElementsInstanced.call_count, 3)
        g.glViewport.assert_called_with(0, 0, 1220, 591)
        g.glDrawArrays.assert_called_once_with(g.GL_TRIANGLES, 0, 3)
        g.glClientWaitSync.return_value = g.GL_TIMEOUT_EXPIRED
        with self.assertRaises(RuntimeError):
            scene.draw(1220, 591, .6)
        self.assertEqual(g.glDrawElementsInstanced.call_count, 3)
        with self.assertRaises(ValueError):
            scene.resize(7680, 4320)

    def test_200_requires_a_five_millisecond_budget(self):
        result = rain.score([5.0] * 2000, target=200)
        self.assertTrue(result["passed"])
        self.assertEqual(result["fps"], 200)
        self.assertFalse(rain.score([1000 / 120] * 1200, target=200)["passed"])
        self.assertFalse(rain.score([5.0] * 1997 + [15], target=200)["passed"])
        self.assertEqual(rain.score([5.0] * 2000 + [7.5, 7.6], target=200)["late"], 1)
        with self.assertRaises(ValueError):
            rain.score([5.0] * 2000, target=0)

    def test_consistent_frames_and_refresh_rates(self):
        for hz in (120, 144, 165, 240):
            result = rain.score([1000 / hz] * (hz * 10))
            self.assertTrue(result["passed"])
            self.assertAlmostEqual(result["fps"], hz)
            self.assertEqual(result["late"], 0)
        for hz in (30, 55, 60, 75, 100, 110):
            self.assertFalse(rain.score([1000 / hz] * (hz * 10))["passed"])

    def test_minute_needs_the_whole_sample(self):
        with self.assertRaises(ValueError):
            rain.score([1000 / 120] * 7199, 60)
        self.assertTrue(rain.score([1000 / 120] * 7200, 60)["passed"])

    def test_fixed_scene_uses_one_indexed_buffer(self):
        vertices, indices = rain.geometry()
        count = 280 * 24 + 1200
        self.assertEqual(len(vertices), 4 * 10 * count)
        visible = [i for i in range(count) if vertices[i*40 + 8] > 0]
        self.assertLess(len(visible), count)
        self.assertEqual(len(indices), 6 * len(visible))
        self.assertEqual(list(indices[::6]), [4*i for i in visible])
        self.assertEqual(visible[-rain.DROPS:], list(range(count-rain.DROPS, count)))
        self.assertTrue(all(i * rain.GLYPHS in visible for i in range(rain.STREAMS)))
        self.assertEqual(max(indices), 4 * count - 1)
        for channel in (7, 8, 9):
            self.assertGreaterEqual(min(vertices[channel::10]), 0)
            self.assertLessEqual(max(vertices[channel::10]), 1)

    def test_averages_cannot_hide_bad_pacing(self):
        times = [5] * 1050 + [10] * 100 + [5] * 750
        self.assertEqual(rain.score(times)["rolling_min"], 100)
        for times in ([5, 11.5] * 610, [8.32] * 1190 + [13] * 13, [8.33] * 1201 + [25]):
            result = rain.score(times)
            self.assertGreater(result["fps"], 114)
            self.assertFalse(result["passed"])
        result = rain.score([16] * 600 + [18] * 30 + [24] * 10)
        self.assertEqual(result["p95"], 18)
        self.assertEqual(result["p99"], 24)

    def test_private_back_buffer_is_cleared_once_and_only_for_its_size(self):
        scene = rain.Scene.__new__(rain.Scene)
        gl = scene.gl = Mock()
        scene.fence = scene.prepared = None
        scene.private, scene.bound_size = True, None
        scene.program = scene.vao = scene.tex = scene.size = scene.seconds = scene.count = 1
        gl.glClientWaitSync.return_value = gl.GL_ALREADY_SIGNALED
        scene.prepare(640, 480)
        gl.glDrawElements.assert_not_called()
        scene.draw(640, 480, 0)
        gl.glClear.assert_called_once()
        self.assertIsNone(scene.prepared)
        scene.prepare(640, 480)
        scene.draw(800, 600, .01)
        self.assertEqual(gl.glClear.call_count, 3)
        gl.glViewport.assert_called_with(0, 0, 800, 600)
        self.assertEqual(gl.glDrawElements.call_count, 2)
        gl.glClientWaitSync.assert_called_once()
        scene.prepare(800, 600)
        scene.draw(800, 600, .02)
        self.assertEqual(gl.glDrawElements.call_count, 3)
        self.assertEqual(gl.glUniform1f.call_count, 3)
        self.assertEqual(gl.glUseProgram.call_count, 2)
        self.assertEqual(gl.glViewport.call_count, 2)
        scene.private = False
        scene.draw(800, 600, .03)
        self.assertEqual(gl.glUseProgram.call_count, 3)
        gl.glDisable.assert_called_once_with(gl.GL_BLEND)

    def test_incomplete_runs_cannot_pass(self):
        for times in ([], [16] * 500, [16] * 700 + [0], [math.inf], [math.nan]):
            with self.assertRaises(ValueError):
                rain.score(times)

    def test_no_adapter_identifiers_in_results(self):
        self.assertEqual(rain.renderer_type("virgl (host llvmpipe)"), "Software")
        self.assertEqual(rain.renderer_type("virgl (host device)"), "Virtual GPU")
        self.assertEqual(rain.renderer_type("AMD Radeon example"), "OpenGL")

    def test_scene_and_launchers_are_in_the_image(self):
        self.assertTrue(Path(rain.__file__).with_suffix(".vert").is_file())
        self.assertIn("rain.py", (ROOT / "rootfs/usr/local/bin/rain").read_text())
        packages = (ROOT / "assemble.sh").read_text()
        for name in ("firmware-amd-graphics", "firmware-nvidia-graphics", "firmware-intel-graphics",
                     "libgl1-mesa-dri", "libsdl2-2.0-0", "python3-opengl"):
            self.assertIn(name, packages)
