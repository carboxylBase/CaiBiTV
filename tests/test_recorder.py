"""CSDM boundary tests. No Steam, CS2 or CS:DM process is launched."""

import json
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from caibitv import recorder as rec


def player(count):
    return {
        "id": "1" * 17,
        "name": "名字 // #7",
        "deaths": [
            {"tick": n * 2000 + 1000, "start_tick": n * 2000,
             "end_tick": n * 2000 + 1800, "round": n + 1}
            for n in range(count)
        ],
    }


class RecorderTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name)
        self.demo = self.tmp / "5E 汉字 #1 & test.dem"
        self.demo.write_bytes(b"PBDEMS2\0")
        self.output = self.tmp / "clips #1"
        self.cmd = self.tmp / "csdm.cmd"
        self.cmd.touch()
        (self.tmp / "cs-demo-manager.exe").touch()
        (self.tmp / "resources").mkdir()
        (self.tmp / "resources/app.asar").touch()

    def test_windows_cli_without_shell(self):
        with patch.dict(os.environ, {"CAIBITV_CSDM": str(self.tmp)}):
            self.assertEqual(rec.find_csdm(), str(self.cmd.resolve()))
        prefix, env = rec._command(self.cmd)
        self.assertEqual(prefix, [str(self.tmp / "cs-demo-manager.exe"),
                                  str(self.tmp / "resources/app.asar/cli.js")])
        self.assertEqual(env["ELECTRON_RUN_AS_NODE"], "1")
        with patch.object(rec.subprocess, "Popen") as popen:
            popen.return_value.wait.return_value = 0
            args = ["analyze", str(self.demo)]
            rec._run(self.cmd, args, self.tmp / "a.log", "检查", Mock(), 15)
            self.assertEqual(popen.call_args.args[0], prefix + args)
            self.assertFalse(popen.call_args.kwargs["shell"])

    def test_portable_settings_and_temp_are_local_to_child(self):
        portable = self.tmp / "CaiBiTV-lab" / "csdm" / "csdm.cmd"
        before = os.environ.copy()
        _, env = rec._command(portable)
        self.assertEqual(Path(env["USERPROFILE"]), self.tmp / "CaiBiTV-lab/csdm-home")
        self.assertEqual(Path(env["TEMP"]), Path(env["USERPROFILE"]) / "temp")
        self.assertTrue(Path(env["TEMP"]).is_dir())
        self.assertEqual(before, dict(os.environ))

    def test_queue_json_excludes_daemon_output(self):
        def fake_start(command, *, stderr, stdout, **kwargs):
            stderr.write(b"Server starting\n")
            stdout.write(b'{"videos":[]}')
            process = Mock()
            process.wait.return_value = 0
            return process

        log = self.tmp / "queue.log"
        with patch.object(rec.subprocess, "Popen", side_effect=fake_start):
            answer = rec._run(self.cmd, ["video", "list", "--json", "--quiet"],
                              log, "检查队列", Mock(), 60)
        self.assertEqual(json.loads(answer), {"videos": []})
        self.assertEqual(log.read_text().strip(), "Server starting")

    def test_plan_clamps_at_round_boundaries(self):
        data = player(2)
        data["deaths"][0].update(start_tick=872, end_tick=1064)
        config, offsets = rec._plan(self.demo, data, 64, self.output)
        self.assertEqual(offsets, [2, 6])
        seq, second = config["sequences"]
        self.assertEqual((seq["startTick"], seq["endTick"]), (872, 1064))
        self.assertEqual((second["startTick"], second["endTick"]), (2616, 3096))
        self.assertEqual(seq["playerCameras"][0]["playerSteamId"], data["id"])
        self.assertEqual(seq["playerCameras"][0]["tick"], 872)
        self.assertFalse(seq["playerVoicesEnabled"])
        self.assertTrue(seq["recordAudio"])
        self.assertFalse(config["concatenateSequences"])
        self.assertEqual(config["ffmpegSettings"]["videoContainer"], "mp4")
        self.assertEqual(config["recordingSystem"], "CS")
        self.assertEqual((config["width"], config["height"]), (1280,720))

    def test_capture_sizes_and_disk_budget(self):
        for width, height, gib in ((1280,720,16), (1920,1080,34), (2560,1440,58)):
            with self.subTest(height=height):
                plan, offsets = rec._plan(self.demo, player(18), 64, self.output, height=height)
                self.assertEqual((plan["width"], plan["height"]), (width, height))
                self.assertEqual(plan["framerate"], 30)
                self.assertEqual(offsets, [6] * 18)
                self.assertEqual(rec._required_gib(plan, 64), gib)

    def test_bad_resolution_never_launches_cli(self):
        with patch.object(rec, "_run") as run:
            for height in (0, 721, 2160, 1080.1, "1440", True, None, []):
                with self.subTest(height=height), self.assertRaisesRegex(ValueError, "分辨率"):
                    rec.record(self.demo, player(1), 64, self.output, Mock(),
                               str(self.cmd), height=height)
            run.assert_not_called()

    def test_low_space_message_includes_selected_height(self):
        plan, _ = rec._plan(self.demo, player(18), 64, self.output, height=1440)
        with patch.object(rec, "_game_root", return_value=self.tmp), \
                patch.object(rec.shutil, "disk_usage", return_value=Mock(free=40 * 2**30)), \
                patch.object(rec, "os", Mock(name="Windows")) as system, \
                patch.object(rec.subprocess, "check_output") as check:
            system.name = "nt"
            with self.assertRaisesRegex(RuntimeError, "1440p.*58 GiB.*降低"):
                rec._preflight(plan, 64, self.cmd)
            check.assert_not_called()

    def test_invalid_inputs_stop_before_launch(self):
        for bad in [player(0), dict(player(1), id="0"),
                    dict(player(1), deaths=[{"tick": 100, "start_tick": 100, "end_tick": 500}])]:
            with self.assertRaises(ValueError):
                rec._plan(self.demo, bad, 64, self.output)
        with self.assertRaises(ValueError):
            rec._plan(self.demo, player(1), 0, self.output)

    def test_cli_sessions_are_isolated_and_ordered_by_index(self):
        sidecar = self.demo.with_suffix(".dem.json")
        sidecar.write_text("leave it alone")
        calls = []
        sizes = []

        def fake_run(cli, args, log, label, notify, timeout):
            calls.append(args)
            if args[0] == "analyze":
                self.assertNotEqual(Path(args[1]), self.demo)
                self.assertEqual(Path(args[1]).read_bytes(), self.demo.read_bytes())
                self.assertEqual(args[2:], ["--source", "5eplay"])
            elif args == ["video", "list", "--json", "--quiet"]:
                return '{"videos":[{"status":"success"}]}'
            elif args[:2] == ["video", "--config-file"]:
                cfg = Path(args[2]).read_text(encoding="utf-8")
                self.assertNotIn("#", cfg)
                plan = json.loads(cfg)
                sizes.append((plan["width"],plan["height"]))
                out = Path(plan["outputFolderPath"]) / "random-uuid"
                out.mkdir()
                for s in reversed(plan["sequences"]):
                    name = f"sequence-{s['number']}-tick-{s['startTick']}-to-{s['endTick']}.mp4"
                    (out / name).write_bytes(bytes([s["number"]]))
            else:
                self.fail(args)
            return ""

        with patch.object(rec, "_preflight"), patch.object(rec, "_run", side_effect=fake_run):
            runs = [rec.record(self.demo, player(12), 64, self.output, Mock(), str(self.cmd), **opts)
                    for opts in ({}, {"height":1080}, {"height":1440})]
        self.assertEqual(sizes, [(1280,720), (1920,1080), (2560,1440)])
        self.assertEqual(len(calls), 9)
        self.assertNotEqual(runs[0][0][0].parent, runs[1][0][0].parent)
        for clips in runs:
            self.assertEqual([p.read_bytes()[0] for p, _ in clips], list(range(1, 13)))
            self.assertEqual([t for _, t in clips], [6] * 12)
        self.assertEqual(sidecar.read_text(), "leave it alone")

    def test_mismatched_missing_or_empty_output_fails(self):
        cfg, offsets = rec._plan(self.demo, player(1), 64, self.tmp)
        wrong = self.tmp / "sequence-1-tick-616-to-1097.mp4"
        wrong.write_bytes(b"other")
        for empty in (False, True):
            if empty:
                (self.tmp / "sequence-1-tick-616-to-1096.mp4").touch()
            with self.assertRaisesRegex(RuntimeError, "第 1 段"):
                rec._clips(self.tmp, cfg["sequences"], offsets)

    def test_pending_queue_not_resumed(self):
        with patch.object(rec, "_preflight"), patch.object(rec, "_run") as run:
            run.side_effect = ["", '{"videos":[{"status":"pending"}]}']
            with self.assertRaisesRegex(RuntimeError, "队列"):
                rec.record(self.demo, player(1), 64, self.output, Mock(), str(self.cmd))
            self.assertEqual(run.call_count, 2)

    def test_timeout_only_stops_cli_client(self):
        with patch.object(rec.subprocess, "Popen") as popen:
            process = popen.return_value
            process.wait.side_effect = [subprocess.TimeoutExpired("test", 5), 0]
            with self.assertRaisesRegex(RuntimeError, "超时"):
                rec._run(self.cmd, ["analyze"], self.tmp / "b.log", "分析", Mock(), 0)
            process.kill.assert_called_once_with()

    def test_nonzero_exit_reports_log(self):
        with patch.object(rec.subprocess, "Popen") as popen:
            popen.return_value.wait.return_value = 2
            with self.assertRaisesRegex(RuntimeError, "c.log"):
                rec._run(self.cmd, ["analyze"], self.tmp / "c.log", "分析", Mock(), 10)
