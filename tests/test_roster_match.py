import unittest

from caibitv.roster_match import match_rows


class TestRosterMatch(unittest.TestCase):
    def setUp(self):
        self.players = []
        self.rows = []
        for i in range(10):
            k, a, d = 8 + 2*i, (3*i + 1) % 7, 10 + 5*i % 9
            hs, adr = k // 2 + i % 5 - 2, 48.75 + 7*i
            op_k, mks, clutch = i % 4, i // 2 + 1, int(i % 4 == 1)
            self.players.append(dict(id=str(i), k=k, a=a, d=d, hs=hs, adr=adr,
                                     op_k=op_k, mks=mks, clutch=clutch))
            self.rows.append([k, a, d, round(hs / k, 2), adr + .2,
                              op_k, mks, clutch, None, -1, 1])
        # Platform summaries can count deaths and damage differently.
        self.rows[1][2] += 3
        self.rows[7][2] -= 1
        self.rows[4][4] -= 5
        self.match = {"teams": [{"players": self.players[:5]}, {"players": self.players[5:]}]}

    def check_order(self, order):
        result, warnings = match_rows(self.match, [self.rows[i] for i in order])
        self.assertEqual(len(result), 10)
        for actual, i in zip(result, order):
            self.assertIs(actual, self.players[i])
        return warnings

    def test_swapped_teams_and_rows(self):
        self.assertEqual(self.check_order([6, 8, 5, 9, 7, 4, 1, 2, 0, 3]), [])

    def test_interleaving(self):
        self.check_order([0, 5, 1, 6, 2, 7, 8, 3, 9, 4])

    def test_missing_and_ocr_errors(self):
        self.rows[0][0] = 233
        self.rows[2][0:3] = [None] * 3
        self.rows[9] = [None] * 11
        self.assertTrue(self.check_order(range(10)))

    def test_tie(self):
        self.players[0].update(self.players[1], id="0")
        self.rows[0] = self.rows[1][:]
        result, warnings = match_rows(self.match, self.rows)
        self.assertEqual(len({p["id"] for p in result}), 10)
        self.assertTrue(warnings)

    def test_different_game_and_insufficient_data(self):
        for rows in ([[6, 5, 6, .33, 40, 1, 0, 0]] * 10,
                     [[None] * 11] * 10, self.rows[:9]):
            with self.assertRaises(ValueError):
                match_rows(self.match, rows)
