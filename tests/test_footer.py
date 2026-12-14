"""Regression tests for numeric footers below a 5E player table."""
import unittest

from PIL import Image, ImageDraw

from caibitv.board_layout import locate


COLUMNS = (644, 721, 779, 863, 952, 1047, 1179)
CENTERS = [94 + 51*i + (70 if i >= 5 else 0) for i in range(10)]


def board_with_footer(count, *, sparse=False):
    im = Image.new("RGB", (1275, 740), "#171824")
    pen = ImageDraw.Draw(im)
    for i, y in enumerate(CENTERS[:count]):
        # At the first ink-density cutoff, the sixth row can be overlooked.
        # The footer then appears to be the fifth evenly spaced entry of team B.
        short = sparse and i == 5
        pen.ellipse((110, y-13, 135, y+12), fill="#64ddff")
        pen.rectangle((144, y-5, 158 if short else 213, y+4), fill="white")
        for x in COLUMNS:
            if short:
                for dx in (-9, 7):
                    pen.rectangle((x+dx, y-5, x+dx+1, y+4), fill="white")
            else:
                pen.rectangle((x-15, y-5, x+15, y+4), fill="white")
    footer = CENTERS[count-1] + 51
    pen.text((410, footer), "TOTAL", anchor="mm", fill="white", font_size=14)
    values = ("80/18/74", "42%", "83.4", "6/19/3", "11.4", "+3.2", "1.32")
    for x, text in zip(COLUMNS, values):
        pen.text((x, footer), text, anchor="mm", fill="white", font_size=14)
    return im


class FooterTests(unittest.TestCase):
    def test_footer_never_displaces_a_real_player(self):
        for sparse in (False, True):
            with self.subTest(sparse=sparse):
                result = locate(board_with_footer(10, sparse=sparse))
                self.assertEqual(len(result["rows"]), 10)
                for row, y in zip(result["rows"], CENTERS):
                    for key in ("avatar", "kad", "rating"):
                        _, top, _, bottom = row[key]
                        self.assertAlmostEqual((top + bottom) / 2, y, delta=2)

    def test_footer_cannot_complete_a_nine_player_roster(self):
        with self.assertRaisesRegex(ValueError, "计分板"):
            locate(board_with_footer(9))
