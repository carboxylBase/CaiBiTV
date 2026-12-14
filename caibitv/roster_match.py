"""Match 5E rows to players using visible nicknames and independent demo statistics."""

from functools import lru_cache
from math import isfinite


def _number(value):
    try:
        value = float(value)
        return value if isfinite(value) and value >= 0 else None
    except (TypeError, ValueError, OverflowError):
        return None


def _features(player):
    k = _number(player.get("k"))
    hs = _number(player.get("hs"))
    ratio = hs / k if k and hs is not None else None
    return (k, _number(player.get("a")), _number(player.get("d")), ratio,
            *(_number(player.get(key)) for key in ("adr", "op_k", "mks", "clutch")))


# Tolerances, cost per extra unit, cost ceiling. 5E deaths and ADR can differ
# from the demo even when the other six numbers agree. Cap any one OCR error.
_COSTS = (
    (0, 3, 10), (0, 1.5, 5), (0, 1.3, 5), (.006, 45, 5),
    (1, .32, 7), (0, 1.2, 3), (0, 1.2, 3), (0, .5, 1),
)


def _distance(row, player):
    cost = 0
    for x, y, (tolerance, scale, cap) in zip(row, player, _COSTS):
        if x is not None and y is not None:
            cost += min(cap, max(0, abs(x - y) - tolerance) * scale)
        elif x is not None:
            # A missing demo field should not be rewarded as an exact match.
            cost += cap / 2
    return cost


def _supported(row, player):
    # Require independent anchors, not just matches on frequently zero stats.
    def near(i, tolerance):
        return row[i] is not None and player[i] is not None and abs(row[i] - player[i]) <= tolerance

    anchors = near(0, 0) + near(4, 3) + near(3, .012)
    return anchors >= 2 or (anchors and (near(1, 0) or near(2, 1))) or (
        near(0, 1) and near(1, 1) and near(2, 1)
    )


def match_rows(match, rows, name_scores=None):
    """Return original player dicts in screenshot order and UI warnings."""
    teams = match.get("teams", [])
    if len(teams) != 2 or any(len(team.get("players", [])) != 5 for team in teams):
        raise ValueError("需要双方各 5 名玩家的 Demo。")
    if len(rows) != 10 or any(not isinstance(row, (list, tuple)) for row in rows):
        raise ValueError("请提供完整的 5E 战绩截图，需包含双方共 10 行玩家数据。")
    players = [p for team in teams for p in team["players"]]
    features = [_features(p) for p in players]
    # RWS, Swing and 5E rating are not comparable to demo statistics.
    rows = [tuple(map(_number, row[:8])) + (None,) * max(0, 8 - len(row)) for row in rows]
    costs = [[_distance(row, p) for p in features] for row in rows]

    # A visible nickname can separate players with identical stats. Equal
    # prefixes get equal costs. Never use names to waive match-level checks:
    # another game can have the same roster.
    affinity = [[0.]*10 for _ in range(10)]
    anchors = {}
    if name_scores is not None:
        for i, scores in enumerate(name_scores):
            high, second = sorted(scores, reverse=True)[:2]
            if high >= .55:
                affinity[i] = [min(1., max(0., (high-v-.045)/.24)) * 12 for v in scores]
                if high-second >= .14:
                    anchors[i] = scores.index(high)

    @lru_cache(None)
    def solve(used, flip):
        # Globally optimize the one-to-one assignment. A team mismatch is a
        # soft penalty so that an interleaved scoreboard still works.
        i = used.bit_count()
        if i == 10:
            return ((0, ()),)
        candidates = []
        for j in range(10):
            if used & (1 << j):
                continue
            penalty = 3 if (i // 5 ^ flip) != j // 5 else 0
            for tail_cost, order in solve(used | (1 << j), flip):
                candidates.append((costs[i][j] + affinity[i][j] + penalty + tail_cost, (j,) + order))
        return tuple(sorted(candidates)[:2])

    options = sorted(solve(0, 0) + solve(0, 1))
    best, order = options[0]
    weak = {i for i, j in enumerate(order) if not _supported(rows[i], features[j])}
    if len(weak) > 4 or sum(costs[i][j] for i, j in enumerate(order)) > 115:
        raise ValueError("截图与 Demo 的战绩不符或可识别的数据不足，请检查是否为同一场比赛。")
    uncertain = weak | {i for i, j in enumerate(order) if costs[i][j] >= 8}
    uncertain.update(i for i,j in anchors.items() if order[i]!=j)
    for score, alternative in options[1:]:
        if score - best < 2:
            uncertain.update(i for i in range(10) if alternative[i] != order[i])
    warnings = []
    if uncertain:
        numbers = "、".join(str(i + 1) for i in sorted(uncertain))
        warnings.append(f"截图第 {numbers} 行玩家匹配不确定，请核对。")
    return [players[j] for j in order], warnings
