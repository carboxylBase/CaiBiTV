"""Read a local CS2 demo. No account, web requests, or game launch here."""
from __future__ import annotations

from bisect import bisect_right
from collections import Counter, defaultdict
import math
from pathlib import Path
import struct


def _int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return default


def _text(value):
    if value is None or str(value).lower() in {"none", "nan", "<na>", "null"}:
        return ""
    return str(value).strip()


def _varint(stream):
    value = 0
    for i in range(10):
        b = stream.read(1)
        if not b:
            break
        value |= (b[0] & 127) << (7 * i)
        if b[0] < 128:
            return value
    raise ValueError("invalid varint")


def _demo_info(path):
    # PBDEMS2 has an offset to CDemoFileInfo. The first two protobuf fields
    # are playback_time and playback_ticks. An unfinished demo may omit it.
    with path.open("rb") as f:
        if f.read(8) != b"PBDEMS2\0":
            raise ValueError("这不是 CS2 Demo，请先解压 5E 下载包并选择 .dem 文件。")
        try:
            f.seek(struct.unpack("<I", f.read(4))[0])
            if _varint(f) == 2:
                _varint(f)  # command tick
                _varint(f)  # body size
                if _varint(f) == 13:
                    seconds = struct.unpack("<f", f.read(4))[0]
                    if _varint(f) == 16 and seconds > 0 and math.isfinite(seconds):
                        ticks = _varint(f)
                        rate = ticks / seconds
                        if 16 <= rate <= 256:
                            return float(round(rate)), ticks
        except (struct.error, ValueError, OSError):
            pass
    return 64.0, None


def _side(value):
    key = _text(value).upper()
    if key in {"T", "TERRORIST", "TERRORISTS"}:
        return 2
    if key in {"CT", "COUNTER-TERRORISTS", "COUNTERTERRORISTS"}:
        return 3
    n = _int(value)
    return n if n in (2, 3) else 0


def _steamid(value):
    # SteamIDs exceed JavaScript's safe integer range. Keep them as strings
    # across both Python/JSON and browser boundaries.
    if isinstance(value, float):
        return ""
    number = _int(value)
    return str(number) if number > 0 else ""


def _records(frame):
    return frame.to_dicts() if hasattr(frame, "to_dicts") else frame.to_dict(orient="records")


def _warm(row):
    return _text(row.get("is_warmup_period")).lower() in ("1", "true")


def _ordered(rows):
    return sorted(rows, key=lambda row: _int(row["tick"]))


def _flag(row, key):
    v = _text(row.get(key)).lower()
    if v in ("true", "1", "1.0"):
        return True
    if v in ("false", "0", "0.0"):
        return False
    return None


def _round_stats(totals, members, duel_rows, lineup, result, winner, rate):
    """One round of event-based scoring. Never carry trades over to another round."""
    alive = [{pid for pid in lineup if members[pid] == team} for team in range(2)]
    # Only the winning side can clutch. When a losing player disconnected,
    # a visible opponent still proves a 1vX; a missing one proves nothing.
    full_winners = len(alive[winner]) == 5
    full_losers = len(alive[1 - winner]) == 5
    clutch = None
    frags = Counter()
    assists, dead, traded = set(), set(), set()
    killed_by = defaultdict(list)
    for tick, victim, attacker, assist, row in duel_rows:
        dead.add(victim)
        side = members[victim]
        if tick < result:
            alive[side].discard(victim)
            if side == winner and len(alive[side]) == 1:
                survivor = next(iter(alive[side]))
                if full_winners and alive[1 - side]:
                    clutch = survivor
                elif not (full_winners and full_losers):
                    totals[survivor]["missing_clutch"] += 1
        if attacker not in members or members[attacker] == side:
            continue
        if not frags:
            totals[attacker]["op_k"] += 1
            totals[victim]["op_d"] += 1
        frags[attacker] += 1
        head = _flag(row, "headshot")
        totals[attacker]["hs"] += int(bool(head))
        totals[attacker]["missing_hs"] += int(head is None)
        if assist in members and members[assist] != side:
            assists.add(assist)
            flash = _flag(row, "assistedflash")
            totals[assist]["flash_a"] += int(bool(flash))
            totals[assist]["missing_flash"] += int(flash is None)
        for previous, killed in killed_by[victim]:
            if killed != attacker and 0 <= tick - previous <= 5 * rate:
                traded.add(killed)
        killed_by[attacker].append((tick, victim))

    if clutch:
        totals[clutch]["clutch"] += 1
    for pid in lineup | dead | assists | set(frags):
        record = totals[pid]
        record["rounds"] += 1
        record["mks"] += int(frags[pid] >= 2)
        record["traded"] += int(pid in traded)
        record["kast"] += int(pid in frags or pid in assists or pid not in dead or pid in traded)


def _rounds(events, rate, ticks):
    starts = sorted({_int(r["tick"]) for r in events.get("round_start", []) if not _warm(r)})
    end_rows = [row for row in _ordered(events.get("round_end", []))
                if not _warm(row) and _side(row.get("winner"))]
    if not end_rows:
        raise ValueError("未找到有胜方的正式回合，请检查录像是否完整，或尝试较新的比赛。")
    last_result = _int(end_rows[-1]["tick"])
    begin = max((_int(row["tick"]) for row in events.get("begin_new_match", [])
                 if _int(row["tick"]) < last_result), default=0)
    panel = min((_int(row["tick"]) for row in events.get("cs_win_panel_match", [])
                 if _int(row["tick"]) >= last_result), default=last_result)
    rounds = []
    use_counter = any(_int(r.get("round", r.get("total_rounds_played"))) > 0 for r in end_rows)
    for row in end_rows:
        end = _int(row["tick"])
        if end < begin:
            continue
        i = bisect_right(starts, end)
        start = max(begin, starts[i - 1] if i else 0)
        # On older servers round_end is sent before the round counter is incremented.
        # Use the counter only to detect rollbacks, not to label the video.
        seq = _int(row.get("round", row.get("total_rounds_played")), -1)
        if rounds and rounds[-1]["result"] == end:
            continue
        if use_counter and seq >= 0:
            while rounds and rounds[-1]["seq"] >= seq:
                rounds.pop()
        if rounds:
            start = max(start, rounds[-1]["result"] + 1)
        tail = starts[i] - 1 if i < len(starts) else end + int(6 * rate)
        if ticks:
            tail = min(tail, ticks - int(rate) - 1)
        # Rendering may continue beyond the last death, but the end-of-match
        # panel must never contribute spurious disconnect/suicide events.
        active_end = panel if end == last_result else min(tail, end + int(10 * rate))
        rounds.append(dict(start=start, result=end, winner=_side(row["winner"]), seq=seq,
                           tail=max(end, tail), active_end=max(end, active_end)))
    for current, following in zip(rounds, rounds[1:]):
        current["active_end"] = min(current["active_end"], following["start"] - 1)
        current["tail"] = min(current["tail"], following["start"] - 1)
    return rounds


def _summarize(map_name, rate, ticks, events, snapshots):
    rounds = _rounds(events, rate, ticks)
    by_tick = defaultdict(list)
    for row in snapshots:
        if _steamid(row.get("steamid")):
            by_tick[_int(row["tick"])].append(row)

    # Group by stable Steam IDs, never by nicknames. Infer side swaps from
    # the players still in the game, so overtime also works.
    membership = {}
    people = {}
    names = [Counter(), Counter()]
    scores = [0, 0]
    last_stats = {}
    totals = defaultdict(Counter)
    halves = []
    previous_side = None
    freezes = sorted(_int(r["tick"]) for r in events.get("round_freeze_end", []) if not _warm(r))
    live = [r for r in _ordered(events.get("player_death", [])) if not _warm(r)]
    death_ticks = [_int(r["tick"]) for r in live]
    for number, current in enumerate(rounds, 1):
        first, end = current["start"], current["result"]
        rows = by_tick[end]
        ids = {_steamid(row["steamid"]): row for row in rows}
        freeze_tick = next((tick for tick in freezes if first <= tick < end), None)
        for row in by_tick.get(freeze_tick, []):
            ids.setdefault(_steamid(row["steamid"]), row)
        deaths = live[bisect_right(death_ticks, first - 1):bisect_right(death_ticks, current["active_end"])]
        for row in deaths:
            for key in ("user", "attacker", "assister"):
                pid = _steamid(row.get(key + "_steamid"))
                if pid and pid not in ids:
                    ids[pid] = dict(name=row.get(key + "_name"), team_num=row.get(key + "_team_num"))
        sides = {pid: _side(row.get("team_num")) for pid, row in ids.items()}
        votes = Counter(membership[pid] ^ (side - 2) for pid, side in sides.items() if side and pid in membership)
        reverse = int(votes[1] > votes[0])
        winning_team = (current["winner"] - 2) ^ reverse
        scores[winning_team] += 1
        # Side swaps mark halves. OT can start on the last side of regulation.
        if reverse != previous_side or (number >= 25 and (number - 25) % 6 == 0):
            halves.append([0, 0])
        halves[-1][winning_team] += 1
        previous_side = reverse
        for pid, row in ids.items():
            side = sides[pid]
            if not side and pid not in membership:
                continue
            team = membership.setdefault(pid, (side - 2) ^ reverse)
            if label := _text(row.get("team_clan_name")):
                names[team][label] += 1
            player = people.setdefault(pid, dict(id=pid, name=pid, k=0, d=0, a=0, adr=None, deaths=[]))
            if label := _text(row.get("name")):
                player["name"] = label
            if "kills_total" in row:
                last_stats[pid] = row
        duels = []
        for row in deaths:
            t = _int(row["tick"])
            victim = _steamid(row.get("user_steamid"))
            attacker = _steamid(row.get("attacker_steamid"))
            assist = _steamid(row.get("assister_steamid"))
            if victim not in people:
                continue
            # Some 5E servers remove entities after the win or while
            # resetting. Keep genuine post-round combat, skip cleanup.
            if t > end and (attacker == victim or not attacker):
                continue
            clips = people[victim]["deaths"]
            if clips and clips[-1]["tick"] == t:
                continue
            clips.append(dict(tick=t, round=number, start_tick=first, end_tick=max(t, current["tail"])))
            people[victim]["d"] += 1
            duels.append((t, victim, attacker, assist, row))
            if attacker in people and membership[attacker] != membership[victim]:
                people[attacker]["k"] += 1
            if assist in people and membership[assist] != membership[victim]:
                people[assist]["a"] += 1
        lineup = {_steamid(row["steamid"]) for row in by_tick.get(freeze_tick, [])
                  if _flag(row, "is_alive")} & membership.keys()
        if not lineup:
            lineup = {pid for pid, side in sides.items() if side}
            for pid in lineup:
                if membership[pid] == winning_team:
                    totals[pid]["missing_clutch"] += 1
        _round_stats(totals, membership, duels, lineup, end, winning_team, rate)

    # Prefer the engine scoreboard at match end. Use event counts when a
    # disconnected player has no final score or the aggregate props are absent.
    for row in by_tick[rounds[-1]["active_end"]]:
        if "kills_total" in row:
            last_stats[_steamid(row["steamid"])] = row
    teams = [dict(name=labels.most_common(1)[0][0] if labels else f"队伍 {'AB'[i]}",
                  score=scores[i], players=[]) for i, labels in enumerate(names)]
    for pid, player in people.items():
        stats = last_stats.get(pid, {})
        extra = totals[pid]
        for key in ("op_k", "op_d", "mks", "hs", "flash_a", "traded", "clutch"):
            player[key] = extra[key] if extra["rounds"] else None
        if extra["missing_hs"]:
            player["hs"] = None
        if extra["missing_flash"]:
            player["flash_a"] = None
        if extra["missing_clutch"]:
            player["clutch"] = None
        player["kast"] = round(extra["kast"] * 100 / extra["rounds"], 1) if extra["rounds"] else None
        if _int(stats.get("tick")) >= rounds[-1]["result"]:
            player["k"] = _int(stats.get("kills_total"), player["k"])
            player["a"] = _int(stats.get("assists_total"), player["a"])
            player["hs"] = _int(stats.get("headshot_kills_total"), player["hs"])
            damage = _int(stats.get("damage_total"), -1)
            player["adr"] = round(damage / len(rounds), 1) if damage >= 0 else None
        teams[membership[pid]]["players"].append(player)
    if not all(t["players"] for t in teams):
        raise ValueError("未能从录像中读取双方 SteamID 和阵营，无法生成战绩卡。")
    for team in teams:
        team["players"].sort(key=lambda p: (-p["k"], p["d"], p["id"]))
    # Team A is defined as the team that started on T, B on CT.
    return dict(map=map_name, tickrate=rate, teams=teams, halves=halves, first_sides=["T", "CT"])


def analyze(path: str | Path) -> dict:
    """Return a JSON-safe scoreboard, ID-keyed player choices and death ticks."""
    source = Path(path)
    if not source.is_file():
        raise ValueError("未找到本地 Demo，请重新选择文件。")
    rate, ticks = _demo_info(source)
    try:
        from demoparser2 import DemoParser
    except ImportError as exc:
        raise RuntimeError("缺少 demoparser2，请重新安装项目依赖。") from exc
    try:
        parser = DemoParser(str(source))
        map_name = _text(parser.parse_header().get("map_name")) or "未知地图"
        kinds = ["round_start", "round_end", "player_death", "begin_new_match", "cs_win_panel_match",
                 "round_freeze_end"]
        try:
            raw = parser.parse_events(kinds, player=["team_num"], other=["is_warmup_period", "total_rounds_played"])
        except Exception:
            raw = parser.parse_events(kinds, player=["team_num"])
        events = {k: _records(v) for k, v in raw}
        rounds = _rounds(events, rate, ticks)
        freezes = {_int(r["tick"]) for r in events.get("round_freeze_end", []) if not _warm(r)}
        samples = sorted({r["result"] for r in rounds} | {rounds[-1]["active_end"]} | freezes)
        try:
            frame = parser.parse_ticks(["team_num", "team_clan_name", "kills_total", "deaths_total",
                                        "assists_total", "damage_total", "is_alive", "headshot_kills_total"],
                                       ticks=samples)
        except Exception:
            frame = parser.parse_ticks(["team_num"], ticks=samples)
        return _summarize(map_name, rate, ticks, events, _records(frame))
    except BaseException as exc:
        # pyo3_runtime.PanicException inherits BaseException, not Exception.
        if not isinstance(exc, Exception) and type(exc).__name__ != "PanicException":
            raise
        raise ValueError(f"解析 CS2 Demo 失败，请检查文件是否完整或更新解析器。{str(exc)[:180]}") from exc
