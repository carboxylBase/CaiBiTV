"""Offline tests for editor actions. No real demos, game, browser or video encoder."""
from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PIL import Image

from caibitv import inputs, portraits, scoreboard, studio
from caibitv import workflow as wf


class StudioTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.work = self.root / "work"
        self.music = self.root / "music"
        self.out = self.root / "out"
        paths = dict(ROOT=self.root, WORK=self.work, MUSIC=self.music, OUTPUT=self.out)
        self.enterContext(patch.multiple(inputs, **paths))
        self.enterContext(patch.multiple(studio, **paths))
        self.enterContext(patch.object(portraits, "DIR", self.root / "avatars"))
        self.enterContext(patch.object(wf, "WORK", self.work))
        self.demo = self.root / "fixture.dem"
        self.demo.write_bytes(b"fixture only")
        self.enterContext(patch.object(studio, "recent", return_value=[self.demo]))
        self.enterContext(patch.object(studio, "output_stem", return_value=self.out / "cover"))
        self.slate = self.enterContext(patch.object(studio, "slate", return_value=Image.new("RGB", (12, 8))))
        self.thread = self.enterContext(patch.object(studio.threading, "Thread"))
        self.record = self.enterContext(patch.object(wf, "record", side_effect=AssertionError("unexpected record")))
        self.make = self.enterContext(patch.object(wf, "make", return_value=self.out / "video.mp4"))
        self.dimensions = self.enterContext(patch.object(studio, "dimensions", return_value=(1280, 720)))
        self.app = studio.StudioApp()
        self.folder = self.work / "match"
        self.folder.mkdir()
        self.players = [
            dict(id=str(i+1), name=f"player-{i}", k=i, a=3, d=2,
                 deaths=[dict(round=1, tick=900), dict(round=4, tick=5400)])
            for i in range(10)
        ]
        self.hero = self.players[2]
        self.match = dict(map="de_test", tickrate=64, teams=[
            dict(score=8, players=self.players[:5]), dict(score=13, players=self.players[5:])])
        self.load = self.enterContext(patch.object(wf, "load", return_value=(self.match, self.demo, self.folder)))
        self.song = self.music / studio.TRACK
        self.song.write_bytes(b"stub")
        self.png = self.root / "avatar.png"
        Image.new("RGB", (15, 20), "blue").save(self.png)

    def choose(self):
        state = self.app.get("state", {})
        return self.app.post("choose", {"id": state["recent"][0]["id"]})

    def opts(self, **extra):
        return {"version": self.app.version, "player": self.hero["id"], **extra}

    def upload(self, kind, file=None, **options):
        file = file or self.png
        return self.app.upload(kind, file.name, file, studio._fingerprint(file), self.opts(**options))

    def run_worker(self):
        """Execute just the captured callback, synchronously with mocked media I/O."""
        args = self.thread.call_args.kwargs
        self.thread.return_value.start.assert_called_once_with()
        args["target"](*args["args"])
        return self.app.get("job", {})

    def cache(self):
        folder = self.folder / self.hero["id"]
        folder.mkdir()
        takes = []
        for i in range(2):
            path = folder / f"{i}.mp4"
            path.write_bytes(b"mock")
            takes.append([str(path), 2.5])
        (folder / "takes.json").write_text(json.dumps(takes), "utf8")
        return folder

    def sheet(self):
        icon = studio.encode_png(Image.new("RGB", (10, 10), "red"))
        rows = [dict(id=p["id"], icon=icon, tag="", weak=[],
                     stats=[p["k"], 3, 4, .25, 73.01, 2, 2, 0, 11.2, -1.1, .82])
                for p in self.players]
        return dict(rows=rows, warnings=[])

    def test_no_implicit_selection_and_preview(self):
        self.assertIsNone(self.app.get("state", {})["match"])
        state = self.choose()
        self.assertIsNone(state["match"].get("player"))
        self.assertEqual(state["match"]["teams"][0]["players"][2]["rounds"], [1, 4])
        self.assertEqual(state["match"]["teams"][0]["players"][2]["height"], 0)
        preview = self.app.get("preview", {"version": state["version"]})
        self.slate.assert_called_once_with(self.match, None, None)
        with Image.open(BytesIO(preview)) as img:
            self.assertEqual(img.format, "PNG")
        for route in ("cover", "render"):
            for player in (None, "", "missing"):
                with self.assertRaisesRegex(ValueError, "主角"):
                    self.app.post(route, self.opts(player=player, allow_record=True))
        self.thread.assert_not_called()

    def test_manual_photo_and_auto_avatar_are_distinct(self):
        self.choose()
        original = self.opts()
        state = self.upload("photo")
        saved = studio._custom(self.app.project, self.hero)
        self.assertTrue(saved.is_relative_to(self.folder))
        self.assertTrue(state["match"]["teams"][0]["players"][2]["photo"])
        self.assertIsNone(studio._custom(self.app.project, self.players[1]))
        with self.assertRaises(ValueError):
            self.app.get("preview", original)
        self.app.get("preview", self.opts(avatar="manual"))
        self.slate.assert_called_with(self.match, self.hero, saved)
        self.app.get("preview", self.opts(avatar="auto"))
        self.slate.assert_called_with(self.match, self.hero, None)
        item = self.app.post("cover", self.opts(avatar="manual"))
        self.slate.assert_called_with(self.match, self.hero, saved)
        output = self.app.get("output", {"id": item["url"].split("=")[-1]})
        self.assertTrue(output.is_file())
        self.assertEqual(output.parent, self.out)
        self.assertEqual(studio._custom(self.app.project, self.hero), saved)

    def test_same_player_in_new_match_has_no_selection_or_portrait(self):
        self.choose()
        self.upload("photo")
        old = self.opts()
        first = self.app.project
        other = self.work / "second"
        other.mkdir()
        self.load.return_value = (deepcopy(self.match), self.demo, other)
        state = self.choose()
        self.assertNotEqual(old["version"], state["version"])
        self.assertIsNone(state["match"].get("player"))
        self.assertEqual(state["match"]["teams"][0]["players"][2]["photo"], "")
        self.assertIsNone(studio._custom(self.app.project, self.hero))
        self.assertTrue(studio._custom(first, self.hero).is_file())
        with self.assertRaises(ValueError):
            self.app.post("render", dict(old, allow_record=True))
        self.app.get("preview", {"version": state["version"]})
        self.slate.assert_called_with(self.match, None, None)
        self.thread.assert_not_called()

    def test_confident_sheet_saves_and_reset_restores_demo(self):
        self.choose()
        sheet = self.sheet()
        sheet["rows"] = sheet["rows"][5:] + sheet["rows"][:5]
        with patch.object(studio, "read_sheet", return_value=sheet):
            state = self.upload("board")
        self.assertIsNone(self.app.draft)
        self.assertEqual(state["match"]["teams"][0]["score"], 13)
        p = state["match"]["teams"][1]["players"][2]
        self.assertEqual(p["kad"], [2, 3, 4])
        self.assertEqual(p["rating"], .82)
        self.assertTrue(p["icon"])
        self.assertEqual(p["rounds"], [1, 4])
        file = self.folder / scoreboard.FILENAME
        self.assertEqual(json.loads(file.read_text("utf8")), self.match["board"])
        state = self.app.post("reset", self.opts())
        self.assertIsNone(json.loads(file.read_text("utf8")))
        self.assertIsNone(state["match"]["board"])
        self.assertEqual(state["match"]["teams"][0]["players"][2]["kad"], [2, 3, 2])

    def test_uncertain_sheet_requires_review_then_validates_edits(self):
        self.choose()
        initial = self.opts()
        sheet = self.sheet()
        sheet["rows"][0].update(weak=[1])
        with patch.object(studio, "read_sheet", return_value=sheet):
            result = self.upload("board")
        self.assertNotEqual(initial["version"], result["version"])
        self.assertNotIn("board", self.match)
        file = self.folder / scoreboard.FILENAME
        self.assertFalse(file.exists())
        changes = deepcopy(result["draft"]["rows"])
        with self.assertRaises(ValueError):
            self.app.post("apply", dict(initial, draft=True, rows=changes))
        changes[0]["stats"][1] = -1
        with self.assertRaises(ValueError):
            self.app.post("apply", self.opts(draft=True, rows=changes))
        self.assertFalse(file.exists())
        changes[0]["icon"] = "client content"
        changes[0]["stats"][1] = 9
        state = self.app.post("apply", self.opts(draft=True, rows=changes))
        first = state["match"]["board"]["rows"][0]
        self.assertEqual(first["stats"][1], 9)
        self.assertEqual(first["icon"], sheet["rows"][0]["icon"])
        self.assertIsNone(self.app.draft)

    def test_recording_requires_explicit_confirmation(self):
        self.choose()
        for consent in (None, False, "true", 1):
            with self.assertRaisesRegex(ValueError, "CS2"):
                self.app.post("render", self.opts(allow_record=consent))
        self.thread.assert_not_called()
        self.record.assert_not_called()
        self.assertEqual(self.app.get("job", {})["status"], "idle")
        self.app.post("render", self.opts(allow_record=True))
        self.assertIs(self.thread.call_args.kwargs["args"][2]["allow_record"], True)
        for route in ("quit", "reset", "render", "choose"):
            with self.assertRaisesRegex(ValueError, "正在"):
                self.app.post(route, self.opts())
        self.record.assert_not_called()

    def test_cache_reuse_with_music_and_auto_avatar(self):
        self.cache()
        state = self.choose()
        self.assertTrue(state["match"]["teams"][0]["players"][2]["cached"])
        self.upload("photo")
        track = state["music"][0]["id"]
        self.assertEqual(self.app.get("song", {"id": track}), self.song)
        self.app.post("render", self.opts(track=track, avatar="auto", bpm=120, beats=8,
                                          offset=.305, volume=12))
        self.assertEqual(self.app.job["status"], "running")
        job = self.run_worker()
        self.record.assert_not_called()
        self.make.assert_called_once()
        args = self.make.call_args.kwargs
        self.assertEqual(args["height"], 720)
        self.assertIsNone(args["photo"])
        self.assertEqual((args["music"], args["music_start"], args["bpm"], args["game"], args["beats"]),
                         (self.song, .305, 120., .12, 8))
        self.assertEqual((job["status"], job["percent"]), ("done", 100))
        self.assertEqual(job["video"]["name"], "video.mp4")
        self.assertEqual(job["cover"]["name"], "video.png")

    def test_upscale_reuses_original_without_recording(self):
        folder = self.cache()
        state = self.choose()
        self.assertEqual(state["match"]["teams"][0]["players"][2]["height"], 720)
        self.dimensions.assert_called_with(folder / "0.mp4")
        self.app.post("render", self.opts(height="1080", refresh=False))
        self.assertEqual(self.run_worker()["status"], "done")
        self.record.assert_not_called()
        self.assertEqual(self.make.call_args.kwargs["height"], 1080)

    def test_unreadable_cache_metadata_does_not_block_player_selection(self):
        self.cache()
        self.dimensions.side_effect = ValueError("无法读取视频")
        state = self.choose()
        self.assertEqual(state["match"]["teams"][0]["players"][2]["height"], 0)
        self.record.assert_not_called()

    def test_refresh_requires_consent_and_records_at_requested_height(self):
        folder = self.cache()
        self.choose()
        for consent in (None, False, "true", 1):
            with self.assertRaisesRegex(ValueError, "CS2"):
                self.app.post("render", self.opts(refresh=True, height=1440, allow_record=consent))
        self.thread.assert_not_called()
        self.record.side_effect = None
        self.record.return_value = [(folder / "0.mp4", 2.2), (folder / "1.mp4", 3.1)]
        self.app.post("render", self.opts(refresh=True, height=1440, allow_record=True))
        self.assertEqual(self.run_worker()["status"], "done")
        self.assertEqual(self.record.call_args.kwargs["height"], 1440)
        self.assertEqual(self.make.call_args.kwargs["height"], 1440)
        self.assertEqual(wf.cached(self.folder, self.hero), self.record.return_value)

    def test_failed_refresh_preserves_old_cache(self):
        index = self.cache() / "takes.json"
        original = index.read_bytes()
        self.choose()
        self.record.side_effect = RuntimeError("录制失败")
        self.app.post("render", self.opts(refresh=True, height=1080, allow_record=True))
        self.assertEqual(self.run_worker()["status"], "error")
        self.assertEqual(index.read_bytes(), original)
        self.make.assert_not_called()

    def test_cache_change_never_starts_unapproved_recording(self):
        folder = self.cache()
        self.choose()
        self.app.post("render", self.opts())
        (folder / "0.mp4").write_bytes(b"")
        job = self.run_worker()
        self.record.assert_not_called()
        self.make.assert_not_called()
        self.assertEqual(job["status"], "error")
        self.assertIn("缓存", job["text"])
        self.assertTrue((self.work / "last-error.log").is_file())

    def test_same_content_reuses_demo_even_with_new_name(self):
        copy = self.root / "another.dem"
        copy.write_bytes(self.demo.read_bytes())
        self.upload("demo", copy)
        self.load.assert_called_once_with(self.demo)
        copy.write_bytes(b"other sample")
        self.upload("demo", copy)
        self.assertNotEqual(self.load.call_args.args[0], self.demo)
        self.assertEqual(self.load.call_args.args[0].parent, self.work / "imports")

    def test_invalid_inputs_do_not_queue(self):
        with self.assertRaises(ValueError):
            self.app.get("preview", self.opts())
        self.choose()
        for invalid in ({"bpm": 79}, {"bpm": "nan"}, {"volume": 101}, {"volume": -1},
                        {"beats": 8.5}, {"beats": 9}, {"offset": float("inf")}, {"offset": -1},
                        {"height": 1080.5}, {"height": 2160}, {"refresh": "false"},
                        {"track": "unknown"}, {"version": "stale"}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.app.post("render", self.opts(allow_record=True, **invalid))
        for route in ("map", "song", "output", "bad"):
            with self.assertRaises(ValueError):
                self.app.get(route, {"id": "unknown"})
        with self.assertRaises(ValueError):
            self.app.post("choose", {"id": "missing"})
        self.thread.assert_not_called()
        self.record.assert_not_called()
        self.make.assert_not_called()


if __name__ == "__main__":
    unittest.main()
