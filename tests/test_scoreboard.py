"""5E sheet validation, persistence and optional local end-to-end checks."""
import base64
from copy import deepcopy
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PIL import Image

from caibitv.scoreboard import FILENAME, checked, read_sheet, restore, save_sheet


def _demo_and_sheet():
    players = [{"id": f"p{i}", "name": f"player{i}", "deaths": [{"tick": 500 + i}]}
               for i in range(10)]
    match = {"teams": [{"score": 8, "players": players[:5]}, {"score": 13, "players": players[5:]}]}
    rows = [
        {"id": p["id"], "icon": f"icon_{i}", "tag": f"tag_{i}",
         "stats": [i+1, 3, 12, .5, 75.1, 1, 1, 0, 8.5, -2.06, .95], "weak": [10]}
        for i, p in enumerate(players)
    ]
    return match, {"rows": rows, "warnings": ["请核对"]}


class ScoreboardTests(unittest.TestCase):
    def setUp(self):
        self.match, self.sheet = _demo_and_sheet()

    def test_checked_preserves_source_images_and_demo(self):
        original = deepcopy((self.match, self.sheet))
        edits = deepcopy(self.sheet["rows"])
        edits[0].update(id="p1", icon="replacement", tag="other")
        edits[1]["id"] = "p0"
        edits[0]["stats"][0] = 14.0
        edits[0]["stats"][9] = -1.238
        out = checked(self.sheet, self.match, edits)
        self.assertEqual(list(out), ["rows"])
        first = out["rows"][0]
        self.assertEqual(set(first), {"id", "icon", "tag", "stats"})
        self.assertEqual((first["id"], first["icon"], first["tag"]), ("p1", "icon_0", "tag_0"))
        self.assertIs(type(first["stats"][0]), int)
        self.assertEqual(first["stats"][9], -1.24)
        self.assertEqual((self.match, self.sheet), original)

    def test_can_swap_whole_teams(self):
        rows = self.sheet["rows"]
        reversed_teams = rows[5:] + rows[:5]
        self.assertEqual(checked({"rows": reversed_teams}, self.match)["rows"][0]["id"], "p5")

    def test_invalid_players_and_lengths(self):
        rows = self.sheet["rows"]
        for wrong in (rows[:-1], rows + rows[:1], "not rows", [None] + rows[1:],
                      [rows[1]] + rows[1:], [dict(rows[0], id="unknown")] + rows[1:],
                      [dict(rows[0], id=True)] + rows[1:],
                      [rows[5]] + rows[1:5] + [rows[0]] + rows[6:],
                      [dict(rows[0], stats=rows[0]["stats"][:10])] + rows[1:]):
            with self.assertRaises(ValueError):
                checked(self.sheet, self.match, wrong)

    def test_invalid_numbers(self):
        for col, value in [(0, True), (2, -1), (3, 58), (4, None), (5, .5), (6, "2"),
                           (7, 1000), (8, 101), (9, float("inf")), (10, float("nan")), (10, 10)]:
            with self.subTest(column=col, value=value):
                rows = deepcopy(self.sheet["rows"])
                rows[7]["stats"][col] = value
                with self.assertRaises(ValueError):
                    checked(self.sheet, self.match, rows)

    def test_save_restore_reset_and_preserve_old_sheet_on_error(self):
        expected = checked(self.sheet, self.match)
        original = deepcopy(self.match)
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = (self.match, None, root)
            file = root / FILENAME
            legacy = root / "five.json"
            legacy.write_text("{}", encoding="utf8")
            self.assertFalse(restore(self.match, root))
            self.match.update(five={}, five_image="image")
            save_sheet(project, self.sheet)
            self.assertEqual(self.match, {**original, "board": expected})
            self.assertFalse(file.with_suffix(".tmp").exists())
            self.assertEqual(json.loads(file.read_text("utf8")), expected)
            prev = file.read_bytes()
            with self.assertRaises(ValueError):
                save_sheet(project, {"rows": []})
            self.assertEqual(file.read_bytes(), prev)
            other = deepcopy(original)
            self.assertTrue(restore(other, root))
            self.assertEqual(other, self.match)
            save_sheet(project, None)
            self.assertIsNone(json.loads(file.read_text("utf8")))
            self.assertEqual(self.match, original)
            # Explicit reset suppresses fallback to a legacy manual screenshot.
            self.assertTrue(restore(self.match, root))
            self.assertNotIn("board", self.match)
            self.assertEqual(legacy.read_text("utf8"), "{}")

    def test_restore_rejects_bad_file(self):
        original = deepcopy(self.match)
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for content in ('{"rows": []}', '{broken'):
                (root / FILENAME).write_text(content, encoding="utf8")
                with self.assertRaises(ValueError):
                    restore(self.match, root)
                self.assertEqual(self.match, original)

    def test_invalid_or_incomplete_image(self):
        with TemporaryDirectory() as tmp:
            file = Path(tmp) / "bad.png"
            file.write_bytes(b"not an image")
            with self.assertRaises(ValueError):
                read_sheet(file, self.match)
            Image.new("RGB", (640, 256)).save(file)
            with self.assertRaises(ValueError):
                read_sheet(file, self.match)


@unittest.skipUnless(os.getenv("CAIBITV_DIGIT_FIXTURE"), "Optional local 5E screenshot")
class LocalSheetTests(unittest.TestCase):
    def setUp(self):
        root = Path(os.environ["CAIBITV_DIGIT_FIXTURE"])
        self.original = root / "five.png"
        self.match = json.loads((root / "analysis.json").read_text("utf-8-sig"))
        gold = json.loads((root / "five.json").read_text("utf-8-sig"))
        ids = {p["name"]: p["id"] for t in self.match["teams"] for p in t["players"]}
        self.assertEqual(len(gold), 10)
        self.assertTrue(set(ids) == set(gold), "The local reference and demo roster do not match")
        self.expected = [(ids[name], stats) for name, stats in gold.items()]

    def _assert_board(self, path):
        sheet = read_sheet(path, self.match)
        self.assertEqual(len(sheet["rows"]), 10)
        self.assertFalse(sheet["warnings"])
        for index, (row, (pid, stats)) in enumerate(zip(sheet["rows"], self.expected, strict=True)):
            self.assertTrue(row["id"] == pid, f"Player assignment at row {index+1}")
            self.assertEqual(len(stats), 11)
            self.assertTrue(row["stats"] == stats, f"Statistics at row {index+1}")
            for key in ("tag", "icon"):
                with Image.open(BytesIO(base64.b64decode(row[key], validate=True))) as image:
                    self.assertEqual(image.format, "PNG")
                    self.assertGreater(min(image.size), 0)
                    image.verify()
        checked(sheet, self.match)

    def test_original_and_resampled_scoreboard(self):
        self._assert_board(self.original)
        with Image.open(self.original) as src, TemporaryDirectory() as tmp:
            for scale, jpeg in ((.75, False), (1.25, False), (1., True), (.75, True), (1.25, True)):
                with self.subTest(scale=scale, jpeg=jpeg):
                    size = tuple(round(n * scale) for n in src.size)
                    image = src.convert("RGB").resize(size, Image.Resampling.LANCZOS)
                    path = Path(tmp) / ("scaled.jpg" if jpeg else "scaled.png")
                    image.save(path, quality=82)
                    self._assert_board(path)

    def test_warning_for_wrong_score(self):
        self.match["teams"][0]["score"] += 1
        sheet = read_sheet(self.original, self.match)
        self.assertTrue(any("比分" in message for message in sheet["warnings"]))


if __name__ == "__main__":
    unittest.main()
