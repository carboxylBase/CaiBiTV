"""Template similarity is not a probability. Flag low scores for inspection."""
from io import BytesIO
import json
import os
from pathlib import Path
import unittest

import numpy as np
from PIL import Image

from caibitv.digits import _shape, read_cell


def typeset(text):
    """Assemble novel strings from procedural strokes, including touching digits."""
    glyphs = [np.pad(_shape(c), ((1, 2), (0, 0))) if "/" in text and c != "/" else _shape(c) for c in text]
    image = np.pad(np.hstack(glyphs), ((12, 12), (20, 20)))
    return Image.fromarray((image * 210 + 20).astype("uint8")).convert("RGB")


class DigitTests(unittest.TestCase):
    def test_new_text(self):
        for text, kind, expected in [
            ("34/8/27", "kad", [34, 8, 27]), ("0/10/1", "ops", [0, 10, 1]),
            ("-10.57", "swing", [-10.57]), ("+2.98", "swing", [2.98]),
            ("0.99", "hs", [0.99]), ("135.65", "adr", [135.65]),
            ("14.56", "rws", [14.56]), ("2.74", "rating", [2.74]),
            ("08", "half", [8]), ("24", "score", [24]),
        ]:
            with self.subTest(text=text):
                nums, score = read_cell(typeset(text), kind)
                self.assertEqual(nums, expected)
                self.assertGreater(score, .8)
                self.assertLessEqual(score, 1.)

    def test_blank(self):
        self.assertEqual(read_cell(Image.new("RGB", (100, 38), "#362763"), "kad"), ([], 0.))

    def test_downsampled_sixes_and_eights(self):
        for text, scale in [("18.66", .73), ("16.88", .70)]:
            with self.subTest(text=text, scale=scale):
                source = typeset(text)
                size = tuple(round(x * scale) for x in source.size)
                cell = source.resize(size, Image.Resampling.LANCZOS)
                values, quality = read_cell(cell, "adr")
                self.assertEqual(values, [float(text)])

    def test_ambiguous_digit_requires_review(self):
        # Simulate an uncertain closed upper loop, without relying on a specific
        # amount of antialiasing from the image resizer to create the ambiguity.
        source = Image.blend(typeset("16.88"), typeset("18.88"), .7)
        size = tuple(round(x * .7) for x in source.size)
        values, quality = read_cell(source.resize(size, Image.Resampling.LANCZOS), "adr")
        self.assertIn(values, ([16.88], [18.88]))
        self.assertLess(quality, .73)

    @unittest.skipUnless(os.getenv("CAIBITV_DIGIT_FIXTURE"), "Optional private local screenshot")
    def test_local_screenshot(self):
        # Point CAIBITV_DIGIT_FIXTURE at the folder with five.png and five.json.
        folder = Path(os.environ["CAIBITV_DIGIT_FIXTURE"])
        src = Image.open(folder / "five.png").convert("RGB")
        rows = json.loads((folder / "five.json").read_text(encoding="utf-8")).values()
        kinds = ["kad", "hs", "adr", "ops", "rws", "swing", "rating"]
        ys = [279, 348, 417, 486, 554, 727, 796, 865, 933, 1002]
        xs = [820, 940, 1025, 1096, 1258, 1344, 1519, 1695]
        for scale, jpeg in [(1, False), (.75, False), (1.25, False), (1, True), (.75, True), (1.25, True)]:
            image = src.resize(tuple(round(s * scale) for s in src.size), Image.Resampling.LANCZOS)
            if jpeg:
                stream = BytesIO()
                image.save(stream, "JPEG", quality=82)
                image = Image.open(stream).convert("RGB")
            for y, row in zip(ys, rows, strict=True):
                values = [row[:3], [row[3]], [row[4]], row[5:8], [row[8]], [row[9]], [row[10]]]
                for col, kind in enumerate(kinds):
                    box = (xs[col], y - 22, xs[col+1], y + 22)
                    with self.subTest(scale=scale, jpeg=jpeg, y=y, kind=kind):
                        result, confidence = read_cell(image.crop(tuple(round(v*scale) for v in box)), kind)
                        self.assertEqual(result, values[col])
                        self.assertGreater(confidence, .70)
