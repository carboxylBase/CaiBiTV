"""Geometry-only detector for the 5E desktop scoreboard.

All returned boxes use Pillow's half-open coordinates on the input image.
Measurements are in units of the observed spacing between player rows.
"""
from __future__ import annotations

import numpy as np
from PIL import Image
from .nicknames import name_scores


_KEYS = ("kad", "hs", "adr", "ops", "rws", "swing", "rating")
_INCOMPLETE = "未找到完整的 5E 计分板，请截取两队共 10 行，包含左侧头像和右侧 Rating 列。"


def _spans(mask, gap=0):
    edges = np.flatnonzero(np.diff(np.r_[False, mask, False]))
    result = []
    for left, right in edges.reshape(-1, 2).tolist():
        if result and left - result[-1][1] <= gap:
            left = result.pop()[0]
        result.append((left, right))
    return result


def _rows(ink):
    """Find two five-row runs at the same pitch, separated by round history."""
    h, w = ink.shape
    count = ink.sum(1)
    for cutoff in (.043, .031, .056, .022, .014):
        bands = _spans(count > w * cutoff, max(1, int(w / 1000)))
        candidates = []
        for start in range(len(bands) - 4):
            group = np.array(bands[start:start + 5])
            mids = group.mean(1)
            pitch = (mids[-1] - mids[0]) / 4
            if not 12 <= pitch <= min(w / 18, h / 10):
                continue
            if np.max(np.abs(np.diff(mids) - pitch)) > .11 * pitch:
                continue
            heights = np.diff(group, axis=1)
            if heights.min() < .07*pitch or heights.max() > .4*pitch:
                continue
            for previous, step in candidates:
                if abs(pitch - step) < .06 * pitch and 1.65 < (mids[0]-previous[-1])/pitch < 3.8:
                    yield np.r_[previous, mids], (pitch+step)/2
            candidates.append((mids, pitch))


def _columns(ink, light, ys, step):
    """Vote across rows to distinguish numeric glyphs from sparse badges."""
    def votes(mask):
        return sum(mask[round(y-.13*step):round(y+.13*step)].any(0) for y in ys)

    # The ratios are from the standard column layout. Actual crops follow
    # the detected positions, including when the entire stat group moves.
    gaps = np.array([1.48, 1.13, 1.69, 1.79, 1.88, 2.54])
    counts = votes(ink)
    bright = votes(light)
    for threshold in (5, 4, 6):
        islands = _spans(counts >= threshold, round(.1*step))
        centers = [(l+r)/2 for l, r in islands if .20*step < r-l < 1.55*step]
        for i in range(len(centers) - 6):
            xs = np.array(centers[i:i+7])
            ratios = np.diff(xs) / step / gaps
            if np.any(np.abs(ratios-1) > .24):
                continue
            # The default 5E portrait has a dark disc and only its central
            # logo is bright. Estimate its center at several vote levels,
            # never its crop diameter (which follows the player row pitch).
            choices = []
            for quorum in (5, 4, 3, 7):
                for left, right in _spans(bright >= quorum, round(.035*step)):
                    cx = (left+right)/2
                    width = (right-left)/step
                    distance = (xs[0]-cx)/step
                    if not (.20 <= width <= .64 and 5.4 < distance < 13):
                        continue
                    name = counts[round(cx+.35*step):round(cx+.98*step)]
                    if (name >= 4).sum() >= .13*step:
                        # A true portrait has a clear gutter before it. A
                        # fragment inside a long nickname usually doesn't.
                        gutter = bright[max(0,round(cx-.62*step)):max(0,round(cx-.3*step))]
                        clutter = float(np.mean(gutter >= 3)) if len(gutter) else 0.
                        choices.append((3*clutter + 6*abs(width-.52) + .25*abs(distance-9.66), cx))
            for _, cx in sorted(set(choices)):
                if _player_rows(ink, light, ys, step, xs, cx):
                    return xs, cx
    raise ValueError(_INCOMPLETE)


def _player_rows(ink, light, ys, step, xs, avatar_x):
    """Reject a footer or round-history band, even if it is one pitch away."""
    for cy in ys:
        band = slice(round(cy-.14*step), round(cy+.14*step))
        # Check each row independently. Table-wide votes alone can be
        # satisfied by nine players plus an arbitrary line of text.
        identity = light[band, round(avatar_x-.19*step):round(avatar_x+1.8*step)]
        if identity.sum() < .009*step*step:
            return False
        occupied = [ink[band, round(x-.29*step):round(x+.29*step)].sum() >= .008*step*step
                    for x in xs]
        if sum(occupied) < 5 or sum(occupied[:3]) < 2:
            return False
    return True


def _scores(a, x, y, step):
    # Search for digit ink in the side panel. A missing or cropped side
    # panel is valid: never fabricate a score from player rows.
    left = round(x-2.87*step)
    right = round(x-1.16*step)
    if left < 0 or right > a.shape[1]:
        return [], []
    r, g, b = a[:, left:right].astype(np.int16).transpose(2, 0, 1)
    purple = (b > 150) & (r > 64) & (b-r > 45) & (b-g > 70)
    green = (g > 135) & (r > 50) & (g-r > 28) & (g-b > 64)
    color = green | purple

    def digit(cx, cy, large):
        radius = (.83 if large else .375) * step
        height = (.55 if large else .23) * step
        x0, x1 = round(cx-radius)-left, round(cx+radius)-left
        y0, y1 = round(cy-height), round(cy+height)
        yy, xx = np.nonzero(color[y0:y1, x0:x1])
        if not len(xx):
            return None
        size = (yy.max()-yy.min()+1)/step
        if not ((.54 < size < .94) if large else (.12 < size < .39)):
            return None
        pad = max(1, round(.04*step))
        return (x0+left+int(xx.min())-pad, y0+int(yy.min())-pad,
                x0+left+int(xx.max())+1+pad, y0+int(yy.max())+1+pad)

    mid = x-2.02*step
    scores = [digit(mid, cy, True) for cy in (y[0]+1.69*step, y[-1]-2.69*step)]
    halves = [digit(cx, cy, False) for cx in (mid-.4*step, mid+.4*step)
              for cy in (y[4]-.15*step, y[5]-1.32*step)]
    return (scores if all(scores) else []), (halves if all(halves) else [])


def locate(im: Image.Image, names=None) -> dict:
    """Locate ten roster entries, two scores and four optional half scores."""
    w, h = im.size
    if w < 320 or h < 145:
        raise ValueError(_INCOMPLETE)
    a = np.asarray(im.convert("RGB"))
    r, g, b = a.transpose(2, 0, 1)
    white = (r > 145) & (g > 145) & (b > 145)
    ink = white | ((r > 168) & (g < 130) & (b < 132)) | ((r > 66) & (g > 145) & (b < 121))
    # Ignore solid screenshot padding, including white desktop margins.
    ink[:, ink.mean(0) > .52] = False
    light = a.max(2) > 83
    best = None
    seen = []
    for ys, step in _rows(ink):
        if any(np.max(np.abs(ys-other)) < .1*step for other in seen):
            continue
        try:
            xs, avatar_x = _columns(ink, light, ys, step)
            result = _boxes(a, white, ys, step, xs, avatar_x)
        except ValueError:
            continue
        if not names:
            return result
        # Rank alternative groups of rows by the names visible in this match.
        # In particular, a footer cannot supply a missing player name.
        seen.append(ys)
        scores = [name_scores(im.crop(row["name"]), names) for row in result["rows"]]
        result["name_scores"] = scores
        strength = sum(max(0., max(row)-.35) for row in scores)
        if best is None or strength > best[0]:
            best = (strength, result)
        if all(max(row) > .60 for row in scores):
            break
    if best is None:
        raise ValueError(_INCOMPLETE)
    return best[1]


def _boxes(a, white, ys, step, xs, avatar_x):
    h, w = white.shape
    side = round(.522*step)
    ax = round(avatar_x-side/2)
    if ax < 0 or ys[0] < .32*step or ys[-1]+.32*step > h or xs[-1]+.47*step > w:
        raise ValueError(_INCOMPLETE)
    rows = []
    for cy in ys:
        top = round(cy-.32*step)
        bottom = top+round(.64*step)
        # Refine the vertical center from the disc itself. Some avatars
        # (e.g. the default 5E mark) don't extend to the circle's full height.
        disc = a[top:bottom, ax:ax+side].max(2)>53
        occupied = np.flatnonzero(disc.sum(1) >= .08*side)
        center = cy-.022*step
        if len(occupied) and .76*side <= occupied[-1]-occupied[0]+1 <= 1.08*side:
            center = top+(int(occupied[0])+int(occupied[-1])+1)/2
        ay = round(center-side/2)
        # Only neutral name lettering: the green shield and coloured
        # achievement icons are deliberately outside the name crop.
        nx = round(avatar_x+.34*step)
        zone = slice(nx, round(avatar_x+3.9*step))
        name = white[top:bottom, zone].any(0)
        marks = a[top:bottom, zone].astype(np.int16)
        rr, gg, bb = marks.transpose(2, 0, 1)
        shield = np.flatnonzero(((gg > 145) & (gg-rr > 50) & (gg-bb > 50)).sum(0) >= .065*step)
        hits = np.flatnonzero(name[:shield[0]] if len(shield) else name)
        end = int(hits[-1])+1 if len(hits) else round(1.67*step)
        row = {"avatar": (ax, ay, ax+side, ay+side),
               "name": (nx, top, nx+end+max(1, round(.055*step)), bottom)}
        for key, cx, half in zip(_KEYS, xs, (.81, .55, .47, 1.1, .55, 1.2, 1.2)):
            row[key] = (round(cx-half*step), top, min(w, round(cx+half*step)), bottom)
        rows.append(row)
    scores, halves = _scores(a, avatar_x, ys, step)
    return {"rows": rows, "scores": scores, "halves": halves}
