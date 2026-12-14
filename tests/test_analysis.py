import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from caibitv.analysis import _demo_info, _summarize, analyze


class TestDemo(unittest.TestCase):
    def test_wrong_file(self):
        with TemporaryDirectory() as root:
            file = Path(root) / "错的比赛.dem"
            file.write_bytes(b"PK\x03\x04")
            with self.assertRaisesRegex(ValueError, "解压"):
                _demo_info(file)

    def test_side_swap_warmup_restart_and_same_name(self):
        a, b = str(10**16 + 1), str(10**16 + 2)
        starts = [{"tick": tick} for tick in [1, 300, 500, 1000]]
        ends = [
            {"tick": 120, "winner": "CT", "is_warmup_period": True},
            {"tick": 440, "winner": "T", "total_rounds_played": 1},
            {"tick": 910, "winner": "CT", "total_rounds_played": 1},
            {"tick": 1500, "winner": "T", "total_rounds_played": 2},
        ]
        deaths = [
            {"tick": tick, "user_name": "同名", "user_steamid": b,
             "attacker_name": "同名", "attacker_steamid": a}
            for tick in [110, 434, 910, 1460]
        ]
        snapshots = [
            {"tick": t, "steamid": who, "name": "同名", "team_num": side}
            for t, side_a in [(910, 3), (1500, 2)] for who, side in [(a, side_a), (b, 5 - side_a)]
        ]
        game = _summarize("de_test", 64, 1720, {
            "round_start": starts, "round_end": ends, "player_death": deaths,
        }, snapshots)
        json.dumps(game, allow_nan=False)
        players = {p["id"]: p for team in game["teams"] for p in team["players"]}
        self.assertEqual(players[a]["k"], 2)
        self.assertEqual(players[b]["d"], 2)
        self.assertEqual([d["tick"] for d in players[b]["deaths"]], [910, 1460])
        self.assertEqual([d["end_tick"] for d in players[b]["deaths"]], [999, 1655])
        self.assertEqual(next(t["score"] for t in game["teams"] if players[a] in t["players"]), 2)
        self.assertEqual(game["first_sides"], ["T", "CT"])
        self.assertEqual(game["halves"], [[0, 1], [0, 1]])
        self.assertIsNone(players[a]["hs"])
        self.assertIsNone(players[a]["clutch"])
        self.assertIsNone(players[a]["adr"])

    def test_clutch_and_five_second_trade_boundary(self):
        roster = [dict(steamid=str(i), team_num=2 if i <= 5 else 3, is_alive=True)
                  for i in range(1, 11)]
        deaths = [
            dict(tick=t, user_steamid=str(v), attacker_steamid=str(a), headshot=(v == 10))
            for t, v, a in [(99, 1, 6), (100, 2, 6), (115, 3, 7), (135, 4, 8),
                            (420, 6, 5), (480, 7, 5), (490, 8, 5), (530, 9, 5), (560, 10, 5)]
        ]
        deaths[0].update(assister_steamid="10", assistedflash=True)
        game = _summarize("de_test", 64, 1000, {
            "round_start": [{"tick": 1}], "round_freeze_end": [{"tick": 60}],
            "round_end": [{"tick": 560, "winner": "T"}], "player_death": deaths,
        }, [dict(p, tick=t) for t in (60, 560) for p in roster])
        people = {p["id"]: p for team in game["teams"] for p in team["players"]}
        self.assertEqual(people["1"]["op_d"], 1)
        self.assertEqual(people["6"]["op_k"], 1)
        self.assertEqual(people["1"]["traded"], 0)
        self.assertEqual(people["2"]["traded"], 1)
        self.assertEqual(people["1"]["kast"], 0.0)
        self.assertEqual(people["2"]["kast"], 100.0)
        self.assertEqual(people["5"]["clutch"], 1)
        self.assertEqual(people["5"]["hs"], 1)
        self.assertEqual(people["5"]["mks"], 1)
        self.assertEqual(people["10"]["flash_a"], 1)

    def test_5e_cleanup_events_and_scoreboard(self):
        # 5E can remove players during round reset and again after the
        # scoreboard appears. Neither belongs in the player's montage.
        a, b = str(10**16 + 1), str(10**16 + 2)
        snapshots = [
            dict(tick=500, steamid=a, name="A", team_num=2, kills_total=1, damage_total=125),
            dict(tick=500, steamid=b, name="B", team_num=3, kills_total=1, damage_total=100),
        ]
        game = _summarize("de_test", 64, 720, {
            "round_start": [{"tick": 50}, {"tick": 350}],
            "round_end": [{"tick": 200, "winner": "CT"}, {"tick": 500, "winner": "T"}],
            "player_death": [
                {"tick": 80, "is_warmup_period": True, "user_steamid": a},
                {"tick": 200, "user_steamid": a, "attacker_steamid": b},
                {"tick": 242, "user_steamid": b},
                {"tick": 500, "user_steamid": b, "attacker_steamid": a},
                {"tick": 500, "user_steamid": b, "attacker_steamid": a},
                {"tick": 600, "user_steamid": a, "attacker_steamid": b},
            ],
            "cs_win_panel_match": [{"tick": 565}],
        }, snapshots + [dict(row, tick=200) for row in snapshots])
        self.assertEqual([t["score"] for t in game["teams"]], [1, 1])
        p, q = [t["players"][0] for t in game["teams"]]
        self.assertEqual([p["d"], q["d"]], [1, 1])
        self.assertEqual(p["adr"], 62.5)
        self.assertEqual(q["deaths"][0]["round"], 2)

    def test_no_official_rounds(self):
        with self.assertRaisesRegex(ValueError, "正式回合"):
            _summarize("x", 64, None, {"round_end": [
                {"tick": 10, "is_warmup_period": True, "winner": 2},
                {"tick": 100, "winner": 0},
            ]}, [])

    @unittest.skipUnless(os.environ.get("CAIBITV_TEST_DEMO"), "未指定可选的本机测试 Demo")
    def test_local_file(self):
        game = analyze(os.environ["CAIBITV_TEST_DEMO"])
        json.dumps(game, allow_nan=False)
        self.assertEqual(len(game["teams"]), 2)
        players = [p for team in game["teams"] for p in team["players"]]
        self.assertEqual(len(set(p["id"] for p in players)), len(players))
        self.assertGreater(sum(p["d"] for p in players), 0)
        for p in players:
            self.assertEqual(p["d"], len(p["deaths"]))
            for d in p["deaths"]:
                self.assertLessEqual(d["start_tick"], d["tick"])
                self.assertGreaterEqual(d["end_tick"], d["tick"])


if __name__ == "__main__":
    unittest.main()
