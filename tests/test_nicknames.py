"""In-memory labels, including ties where numerical data cannot decide."""
from unittest import TestCase
from PIL import Image, ImageDraw
from caibitv.nicknames import name_scores, _font
from caibitv.roster_match import match_rows
from caibitv.board_layout import locate
from test_footer import board_with_footer


def crop(text, family='msyhbd.ttc'):
    m=Image.new('RGB',(236,44),'#16171a')
    ImageDraw.Draw(m).text((3,9),text,font=_font(family,18),fill='white')
    return m


class NameTests(TestCase):
    def test_many_dark_icons(self):
        im=board_with_footer(10)
        d=ImageDraw.Draw(im)
        for i in range(10):
            y=94+51*i+(70 if i>=5 else 0)
            d.rectangle((110,y-13,135,y+12),fill='#19162b')
            d.rectangle((115,y-6,130,y+5),fill='#685587')
        rows=locate(im)['rows']
        self.assertEqual(len(rows),10)
        self.assertAlmostEqual(rows[5]['avatar'][1],406,delta=2)

    def test_chinese_prefix_ellipsis(self):
        scores=name_scores(crop('今天也要赢…'),['比赛第一名','今天也要赢一局','今天也要赢两局'])
        self.assertGreater(scores[1],.85)
        self.assertEqual(scores[1],scores[2])
        self.assertLess(scores[0],scores[1]-.2)

    def test_latin_prefix(self):
        a,b=name_scores(crop('Mirage...','arialbd.ttf'),['MirageClub','RainyNight'])
        self.assertGreater(a,.85)
        self.assertGreater(a,b+.15)

    def test_row_ties_and_name_ties(self):
        roster=[dict(id=str(i),k=15+i,a=1,d=10,adr=75,hs=3,op_k=0,mks=2,clutch=1) for i in range(10)]
        match={'teams':[{'players':roster[:5]},{'players':roster[5:]}]}
        rows=[[p['k'],1,10,round(3/p['k'],2),75,0,2,1] for p in roster]
        rank=[[float(j==i) for j in range(10)] for i in range(10)]
        rank[0][1]=rank[1][0]=1.
        result,_=match_rows(match,rows,rank)
        self.assertEqual(result,roster)
        roster[1]['k']=roster[0]['k']
        rows[1]=rows[0]
        result,notes=match_rows(match,rows,rank)
        self.assertTrue(notes)
        rank[0][0]=rank[1][1]=0.
        result,notes=match_rows(match,rows,rank)
        self.assertEqual(result[:2],roster[1::-1])
        self.assertFalse(notes)
        with self.assertRaises(ValueError):
            match_rows(match,[[0]*8 for _ in range(10)],rank)
