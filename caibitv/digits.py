"""Local 5E cell OCR with procedural, geometric stroke models."""
from functools import lru_cache
import math
import numpy as np
from PIL import Image


@lru_cache(maxsize=14)
def _shape(c):
    """Rasterize a block numeral from analytic strokes on a supersampled grid."""
    w = {"1": 6, "3": 9, ".": 3, "-": 6, "+": 8, "/": 9}.get(c, 10)
    h = 16 if c == "/" else 13
    scale = 8
    y, x = (np.indices((h*scale, w*scale)) + .5) / scale

    def box(left, top, right, bottom, r=0):
        dx = np.maximum(0, np.maximum(left+r-x, x-right+r))
        dy = np.maximum(0, np.maximum(top+r-y, y-bottom+r))
        return dx*dx + dy*dy <= r*r

    if c in "0689":
        ink = box(.15, 0, w-.15, h, 2.5)
        if c == "0":
            ink &= ~box(3.5, 3, 6.5, 10, .5)
        else:
            ink &= ~box(3.5, 3, 6.5, 5, .3)
            ink &= ~box(3.5, 8, 6.5, 10, .3)
            if c == "6":
                ink &= ~box(6, 4, 10, 5.5)
            if c == "9":
                ink &= ~box(0, 7.5, 4, 9)
            if c == "8":
                ink &= ~(abs(x-5) > 4.4 + abs(y-6.5))
    elif c == "1":
        ink = (x > 2.6) | ((y > .45*(3-x)) & (y < 3 + .45*(3-x)))
    elif c == "2":
        ink = box(.3, 0, 9.7, 6, 2) & ~box(3.5, 3, 6.5, 6)
        ink &= (x > 6) | (y < 4)
        ink |= (abs(y - 6.5 + .4*(x-5)) < 1.65) & (x > .5) & (x < 9.5)
        ink |= box(.25, 7, 3.6, 13) | box(.25, 10, 9.75, 13)
    elif c == "3":
        ink = box(0, 0, 9, 13, 2)
        ink &= ~box(0, 3, 5.6, 5.2) & ~box(0, 7.8, 5.6, 10)
        ink &= ~box(0, 4, 2.7, 9)
    elif c == "4":
        ink = box(5.5, 0, 8.8, 13) | box(0, 7, 10, 10)
        ink |= (abs(x + .56*y - 5.5) < 1.9) & (y < 9)
    elif c == "5":
        ink = box(.5, 0, 9.6, 3) | box(.5, 0, 3.8, 6.5)
        ink |= box(.3, 5, 9.8, 13, 2.5) & ~box(0, 7.7, 6.5, 10) & ~box(0, 6.5, 3, 9.5)
        ink |= box(.5, 9.2, 3.5, 11)
    elif c == "7":
        ink = (y < 3) | ((y > 2) & (abs(x + .54*(y-3) - 7.7) < 1.8))
    elif c == ".":
        ink = y > 10
    elif c == "-":
        ink = abs(y-7.3) < 1.4
    elif c == "+":
        ink = (abs(y-6.5) < 1.35) | ((abs(x-4) < 1.45) & (abs(y-6.5) < 3.5))
    elif c == "/":
        ink = abs(x + .39*(y-8) - 4.5) < 1.6
    else:
        raise ValueError(c)
    return ink.reshape(h, scale, w, scale).mean(axis=(1, 3), dtype=np.float32)


@lru_cache(maxsize=14)
def _smooth(c):
    """Allow for antialiasing when the input is already resampled."""
    a = _shape(c)
    pad = np.pad(a, 1, mode='edge')
    return a + .115 * (pad[:-2, 1:-1] + pad[2:, 1:-1] + pad[1:-1, :-2] + pad[1:-1, 2:] - 4*a)


def _resize(a, w, h):
    return np.asarray(Image.fromarray(a).resize((w, h), Image.Resampling.BILINEAR))


@lru_cache(maxsize=4)
def _glyphs(mode):
    """Group by type and width, to score every position in one NumPy pass."""
    groups = {}
    for c in "0123456789.+-/":
        if (c == "/" and mode != "slash") or (c in ".+-" and mode != "decimal"):
            continue
        a = _smooth(c)
        if mode == "slash" and c != "/":
            a = np.pad(a, ((1, 2), (0, 0)))
        nominal = a.shape[1]
        for width in range(max(2, nominal-2), nominal+3):
            key = ("d" if c.isdigit() else c, width)
            groups.setdefault(key, []).append((c, _resize(a, width, len(a)), .033 * (width - nominal)**2))
    return groups


def _ink(im, score=False):
    rgb = np.asarray(im.convert("RGB"), dtype=np.float32)
    # The background may contain two shades of purple separated by a vertical
    # progress bar edge. Estimate a separate reference for each column.
    bg = (np.percentile(rgb, 5, axis=(0, 1)) if score
          else np.median(np.vstack((rgb[:3], rgb[-3:])), axis=0))
    ink = np.maximum(0, rgb - bg).max(axis=2)
    peak = np.percentile(ink, 99.5)
    if peak < 50:
        return None
    ink = np.clip(ink / peak, 0, 1).astype(np.float32)
    yy, xx = np.where(ink > .52)
    if not len(xx) or np.ptp(yy) < 5:
        return None
    tile = ink[yy.min():yy.max()+1, xx.min():xx.max()+1]
    if not .22 < tile.shape[1]/len(tile) < 9:
        return None
    # Chroma subsampling spreads colored strokes into their surroundings.
    if not score and peak < 200 and np.percentile(ink[:3], 90) > .006:
        tile = tile ** 1.3
    return tile


def _matches(tile, mode):
    h = 16 if mode == "slash" else 13
    w = max(1, round(tile.shape[1]*h/len(tile)))
    im = _resize(tile, w, h)
    glyphs = {}
    for (symbol, width), group in _glyphs(mode).items():
        if width > w:
            continue
        chars, samples, penalty = zip(*group)
        windows = np.lib.stride_tricks.sliding_window_view(im, width, axis=1).transpose(1,0,2)
        samples = np.asarray(samples)
        diff = windows[:, None] - samples[None]
        cost = np.einsum("ijxy,ijxy->ij", diff, diff) / h + np.array(penalty)
        best = np.argmin(cost, axis=1)
        chosen = best
        weak = np.zeros(len(best), dtype=bool)
        if symbol == "d" and len(tile) < h and len(chars) > 1:
            # Downsampling fills the horizontal opening of a 6. Match against
            # vertically softened strokes, retaining original segmentation costs.
            padded = np.pad(samples, ((0, 0), (1, 1), (0, 0)), mode="edge")
            blend = .35 * (1 - len(tile) / h)
            blurred = samples + blend * (padded[:, :-2] + padded[:, 2:] - 2*samples)
            diff = windows[:, None] - blurred[None]
            refined = np.einsum("ijxy,ijxy->ij", diff, diff) / h + np.array(penalty)
            chosen = np.argmin(refined, axis=1)
            first, second = np.partition(refined, 1, axis=1)[:, :2].T
            # Softened geometric strokes have smaller error margins than hard edges.
            weak = (second - first < .02) | (first / width > .065)
        options = [(float(cost[i, j]), chars[chosen[i]], bool(weak[i])) for i, j in enumerate(best)]
        glyphs.setdefault(symbol, []).append((width, options))
    # Prefix sum of squared ink energy for gaps.
    gap = np.r_[0., np.cumsum((im**2).mean(0))]
    return w, glyphs, gap


def _recognize(tile, kind):
    mode = "slash" if kind in ("kad","ops") else "score" if kind in ("score","half") else "decimal"
    w, glyphs, gap = _matches(tile, mode)
    # State = (next x, group number, digits in group). Keep only the best
    # prefix per state. Do not require empty columns between touching glyphs.
    frontier = {(0,0,0): (0., "", False)}
    answer = (math.inf, "", False)
    for _ in range(10):
        nxt = {}
        for (x,g,n), (cost, text, weak) in frontier.items():
            if mode == "slash":
                done = g == 2 and n
                choices = ("d" if n < 2 else "") + ("/" if n and g < 2 else "")
            elif mode == "score":
                done = n > 0
                choices = "d" if n < 2 else ""
            elif kind == "swing" and not text:
                choices, done = "+-", False
            else:
                done = g == 1 and n == 2
                choices = ("d" if n < (2 if g else 3) else "") + ("." if n and not g else "")
            if done and x >= w - 2:
                answer = min(answer, (cost + float(gap[w]-gap[x]), text, weak))
            if cost >= answer[0]:
                continue
            for symbol in choices:
                for pad in range(4 if x else 2):
                    start = x + pad
                    if start >= w:
                        break
                    base = cost + float(gap[start]-gap[x]) + .008*(pad-1)**2
                    for width, options in glyphs.get(symbol, ()):
                        if start >= len(options):
                            continue
                        local, char, uncertain = options[start]
                        new_cost = base + local
                        if new_cost > .19*w:
                            continue
                        key = (start+width, g + (symbol in "./"), n+1 if symbol == "d" else 0)
                        if key not in nxt or new_cost < nxt[key][0]:
                            nxt[key] = new_cost, text + char, weak or uncertain
        frontier = nxt
    # A single uncertain digit should still trigger review in a long cell.
    return answer[1], max(answer[0] / w, .07 if answer[2] else 0.)


def read_cell(im: Image.Image, kind: str) -> tuple[list[int | float], float]:
    """Returns numbers and a 0..1 template similarity (not a probability)."""
    if kind not in ("kad","ops","score","half","hs","adr","rws","swing","rating"):
        raise ValueError("未知的 5E 计分板字段")
    if min(im.size) < 5:
        return [], 0.
    tile = _ink(im, kind in ("score", "half"))
    if tile is None:
        return [], 0.
    text, error = _recognize(tile, kind)
    if not text:
        return [], 0.
    values = [int(v) for v in text.split("/")] if "." not in text else [float(text)]
    return values, round(max(0., 1 - 4*error), 4)
