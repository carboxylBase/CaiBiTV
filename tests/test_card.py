"""Scorecard rendering independent of Steam, CS2, and the GUI."""
import base64
from copy import deepcopy
from io import BytesIO
import json
import os
from pathlib import Path
import tempfile
import unittest

from PIL import Image

from caibitv import card


def _color(i):
    return (30+i*17, 225-i*12, 48+i*15)


def _example():
    players=[]
    rows=[]
    for i in range(10):
        # Duplicate nicknames across teams exercise ID-based association.
        players.append(dict(id=str(i+1),name=f"sample{i%5}",k=10+i,a=2,d=11))
        icon=BytesIO()
        Image.new("RGB",(40,40),_color(i)).save(icon,"PNG")
        rows.append(dict(id=str(i+1),stats=[10+i,2,11,.5,78.12,1,2,0,7.64,-1.23,.56],
                         icon=base64.b64encode(icon.getvalue()).decode("ascii")))
    return {"map":"de_test","teams":[{"score":7,"players":players[:5]},
                                        {"score":13,"players":players[5:]}],
            "halves":[[4,8],[3,5]],"first_sides":["T","CT"],
            "board":{"rows":rows[::-1]}}


class CardTests(unittest.TestCase):
    def test_flip_preserves_demo_stats_and_scores(self):
        match=_example()
        match["board"]["rows"][0]["stats"][2]=14
        match["board"]["scores"]=[16,3]
        match["board"]["halves"]=[[12,0],[4,3]]
        before=deepcopy(match)
        teams,halves,first,stats=card._table(match)
        self.assertEqual([t["score"] for t in teams],[13,7])
        self.assertEqual(halves,[[8,4],[5,3]])
        self.assertEqual(first,"CT")
        self.assertEqual([p["id"] for t in teams for p in t["players"]],
                         list(map(str,range(10,0,-1))))
        target=teams[0]["players"][0]
        self.assertEqual(card.figures(target,stats["10"])[0][0],"19 / 2 / 14")
        self.assertEqual(target["d"],11)
        self.assertEqual(match,before)

    def test_ids_and_large_portrait_priority(self):
        match=_example()
        match["five"]={"sample4":[0]*11}
        target=match["teams"][1]["players"][-1]
        icons=card.icons_for(match)
        self.assertEqual(len(icons),10)
        self.assertEqual(icons["10"].getpixel((20,20)),_color(9))
        preview=card.slate(match,target)
        self.assertEqual(preview.getpixel((349,563)),_color(9))
        self.assertEqual(preview.getpixel((603,397)),_color(9))
        self.assertEqual(preview.getpixel((603,787)),_color(4))
        self.assertEqual(preview.getpixel((590,378)),(172,203,236))
        self.assertNotEqual(preview.getpixel((590,768)),(172,203,236))
        colors=preview.crop((350,830,533,910)).getcolors(maxcolors=20000)
        self.assertIn((221,51,38),{rgb for _,rgb in colors})
        with tempfile.TemporaryDirectory() as tmp:
            photo=Path(tmp)/"photo.png"
            Image.new("RGB",(110,160),"red").save(photo)
            preview=card.slate(match,target,photo)
        self.assertEqual(preview.getpixel((349,563)),(255,0,0))
        self.assertEqual(preview.getpixel((603,397)),_color(9))

    def test_unselected_centered_no_highlight(self):
        match=_example()
        preview=card.slate(match,None,photo="not-needed.jpg")
        self.assertEqual(preview.size,(1920,1080))
        # Same avatar shifted left, scoreboard margin balanced at both sides.
        self.assertEqual(preview.getpixel((378,397)),_color(9))
        self.assertEqual(preview.getpixel((365,378)),(255,255,255))
        self.assertEqual(preview.getpixel((1555,378)),(255,255,255))
        for box in ((0,0,315,1080),(1605,0,1920,1080)):
            self.assertEqual(len(preview.crop(box).getcolors()),1)

    def test_demo_only_and_legacy_without_icons(self):
        match=_example()
        match.pop("board")
        for i,p in enumerate([p for t in match["teams"] for p in t["players"]]):
            p["name"]=str(i)
        self.assertEqual(card.icons_for(match),{})
        self.assertEqual(card.slate(match,None).mode,"RGB")
        match["five"]={str(i):[5,1,8,.4,76.,0,3,0,5.,.2,.8] for i in range(10)}
        match["five_image"]="missing.png"
        self.assertEqual(card.icons_for(match),{})
        self.assertEqual(card.slate(match,match["teams"][0]["players"][1]).size,(1920,1080))

    def test_duplicate_assignment_not_silently_used(self):
        match=_example()
        match["board"]["rows"][1]["id"]="10"
        with self.assertRaisesRegex(ValueError,"玩家"):
            card.slate(match,None)

    @unittest.skipUnless(os.getenv("CAIBITV_DIGIT_FIXTURE"), "Optional local 5E screenshot")
    def test_legacy_image_sizing(self):
        folder=Path(os.environ["CAIBITV_DIGIT_FIXTURE"])
        match=json.loads((folder/"analysis.json").read_text("utf-8-sig"))
        match["five"]=json.loads((folder/"five.json").read_text("utf-8-sig"))
        with tempfile.TemporaryDirectory() as tmp,Image.open(folder/"five.png") as image:
            match["five_image"]=Path(tmp)/"half.png"
            image.resize((932,559)).save(match["five_image"])
            icons=card.icons_for(match)
            self.assertEqual(len(icons),10)
            self.assertEqual(icons[match["teams"][0]["players"][0]["id"]].size,(18,18))


if __name__=="__main__":
    unittest.main()
