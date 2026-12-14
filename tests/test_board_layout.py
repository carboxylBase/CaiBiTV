from io import BytesIO
import os
from pathlib import Path
import unittest

from PIL import Image, ImageDraw, ImageOps

from caibitv.board_layout import locate


class LayoutTests(unittest.TestCase):
    def test_invalid(self):
        for im in (Image.new("RGB", (1864, 1117), "white"),
                   Image.new("RGB", (1864, 1117), "black"),
                   Image.effect_noise((900, 600), 70)):
            with self.assertRaisesRegex(ValueError, "计分板"):
                locate(im)

    def test_alternate_board_without_personal_data(self):
        # Run even when local screenshots are omitted from a distribution.
        im = Image.new("RGB", (1275, 740), "#171824")
        pen = ImageDraw.Draw(im)
        for i in range(10):
            y = 94 + 51*i + (70 if i >= 5 else 0)
            pen.ellipse((110, y-13, 135, y+12), fill="#98ddff")
            pen.rectangle((144, y-6, 213, y+4), fill="white")
            for x in (644, 721, 779, 863, 952, 1047, 1179):
                pen.rectangle((x-15, y-5, x+15, y+4), fill="white")
        board = locate(im)
        self.assertEqual(len(board["rows"]), 10)
        self.assertEqual(board["scores"], [])
        self.assertEqual(board["halves"], [])


@unittest.skipUnless(os.getenv("CAIBITV_DIGIT_FIXTURE"), "Optional local 5E screenshot")
class ExampleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with Image.open(Path(os.environ["CAIBITV_DIGIT_FIXTURE"]) / "five.png") as img:
            cls.im=img.convert("RGB")

    def assert_center(self, box, x, y, tol):
        x0, y0, x1, y1 = box
        self.assertAlmostEqual((x0+x1)/2, x, delta=tol)
        self.assertAlmostEqual((y0+y1)/2, y, delta=tol)

    def check(self, im, sx=1, sy=1, dx=0, dy=0, move=0):
        b = locate(im)
        self.assertEqual(len(b["rows"]), 10)
        self.assertEqual(len(b["scores"]), 2)
        self.assertEqual(len(b["halves"]), 4)
        for i, row in enumerate(b["rows"]):
            avatar_y = 278+i*69+(102 if i>=5 else 0)
            self.assert_center(row["avatar"], 214*sx+dx, avatar_y*sy+dy, 3)
            l, t, r, bottom = row["avatar"]
            self.assertEqual(r-l,bottom-t)
            self.assertAlmostEqual(r-l,36*sx,delta=2)
            self.assertAlmostEqual(row["name"][0],237*sx+dx,delta=3)
            if not i:
                self.assertLess(row["name"][2],299*sx+dx)
                self.assertGreater(row["name"][2],285*sx+dx)
            for k, x in zip(("kad","hs","adr","ops","rws","swing","rating"),
                            (880,983,1060,1177,1300,1430,1606)):
                self.assert_center(row[k], x*sx+dx+move, (avatar_y+1.5)*sy+dy, 4)
                self.assertAlmostEqual(row[k][3]-row[k][1],44*sy,delta=2)
        for box, y in zip(b["scores"],(396,817)):
            self.assert_center(box,74*sx+dx,y*sy+dy,3)
        for box, (x,y) in zip(b["halves"],((46,545),(46,635),(102,545),(102,635))):
            self.assert_center(box,x*sx+dx,y*sy+dy,3)

    def test_original(self):
        self.check(self.im)

    def test_scale_jpeg(self):
        for factor in (.5,.75,1.25):
            w,h=self.im.size
            scaled=self.im.resize((round(w*factor),round(h*factor)))
            encoded=BytesIO()
            scaled.save(encoded,"JPEG",quality=72)
            with Image.open(encoded) as image:
                self.check(image,scaled.width/w,scaled.height/h)

    def test_crop_padding_and_shifted_columns(self):
        self.check(self.im.crop((0,235,1864,1040)),dy=-235)
        self.check(ImageOps.expand(self.im,(280,161,83,92),"white"),dx=280,dy=161)
        self.check(ImageOps.expand(self.im,(32,95,83,25),"black"),dx=32,dy=95)
        for offset in (-90,139):
            shifted=Image.new("RGB",(1864+offset,1117),"#121212")
            shifted.paste(self.im.crop((0,0,800,1117)))
            shifted.paste(self.im.crop((800,0,1864,1117)),(800+offset,0))
            self.check(shifted,move=offset)

    def test_incomplete_sidebar_and_truncated_roster(self):
        self.assertEqual(locate(self.im.crop((165,200,1845,1040)))["scores"], [])
        without_halves=self.im.copy()
        without_halves.paste("black",(0,510,145,660))
        result=locate(without_halves)
        self.assertEqual(len(result["scores"]),2)
        self.assertEqual(result["halves"],[])
        with self.assertRaisesRegex(ValueError,"计分板"):
            locate(self.im.crop((0,0,1864,968)))
