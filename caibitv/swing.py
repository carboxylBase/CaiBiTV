"""原创配乐《下班打卡》 / Punch Clock. No sampled sounds or external synth.

Two-bar count-in, eight-bar minor riff and a major-key bridge. The score
uses triplet grid positions (0..11) and MIDI pitches. Render one bar at a
time so long games never allocate a full-length floating-point mix.
"""
from __future__ import annotations

from functools import lru_cache
import math
from pathlib import Path
import wave

import numpy as np

_SR = 44100
_TAU = 2.0 * math.pi

# Chord stabs and one walking note per beat. Last bass note leads into
# the downbeat of the next bar.
_A = (
    ((53, 57, 59, 64), (38, 41, 45, 42)),  # Dm6/9
    ((53, 57, 59, 62), (43, 47, 41, 37)),  # G9
    ((53, 57, 59, 62), (38, 45, 41, 40)),  # Dm6
    ((55, 58, 61, 64), (33, 37, 40, 45)),  # A7b9
    ((53, 55, 58, 62), (34, 38, 41, 42)),  # Bb6
    ((52, 55, 58, 62), (43, 46, 43, 41)),  # Gm6
    ((52, 55, 58, 62), (40, 43, 46, 34)),  # Em7b5
    ((55, 58, 61, 64), (33, 40, 43, 37)),  # A7b9
)
_B = (
    ((53, 57, 60, 62), (41, 45, 48, 37)),  # F6
    ((54, 57, 60, 64), (38, 42, 45, 44)),  # D9
    ((53, 55, 58, 62), (43, 46, 41, 37)),  # Gm7
    ((52, 55, 58, 62), (36, 40, 43, 40)),  # C9
    ((53, 57, 60, 62), (41, 45, 48, 35)),  # F6
    ((53, 56, 60, 62), (34, 41, 38, 39)),  # Bb9
    ((52, 56, 59, 62), (40, 44, 47, 34)),  # E7
    _A[7],
)
# (triplet, length in triplets, pitch)
_HEAD = (
    ((0, 1.6, 74), (2, .8, 77), (3, 2.5, 76), (6, 1, 69), (8, .8, 71), (9, 1.3, 72), (11, .8, 71)),
    ((0, 4, 67), (5, .8, 69), (6, 1.6, 71), (9, 1.4, 74)),
    ((0, 1.5, 77), (2, .8, 76), (3, 1.4, 74), (5, .8, 69), (6, 3.6, 71), (11, .8, 72)),
    ((0, 2.6, 73), (3, .9, 76), (6, 1.4, 70), (8, .8, 69), (9, 1.3, 67)),
    ((0, 2, 65), (2, .8, 67), (3, 4, 70), (8, .8, 74), (9, 2.4, 77)),
    ((0, 2, 76), (2, .8, 74), (3, 1.6, 70), (6, 1.4, 67), (8, .8, 70), (9, 2.5, 74)),
    ((0, 3, 76), (5, .8, 77), (6, 1.5, 79), (8, .8, 77), (9, 1.4, 76), (11, .8, 74)),
    ((0, 1.6, 73), (3, 1.2, 69), (5, .8, 70), (6, 2.5, 69), (9, 1.2, 64), (11, .8, 73)),
)
_BRIDGE = (
    ((0, 4, 69), (5, .8, 72), (6, 2, 74), (9, 1.3, 72)),
    ((2, .8, 72), (3, 2.2, 69), (6, 1.6, 66), (8, .8, 64), (9, 1.8, 62)),
    ((0, 1.3, 67), (2, .8, 70), (3, 3.6, 74), (8, .8, 77), (9, 1.4, 74)),
    ((0, 2, 72), (3, 2, 70), (6, 2.6, 67), (9, 1.4, 64)),
    ((0, 2.2, 65), (3, 1.3, 69), (5, .8, 72), (6, 4.4, 74)),
    ((0, 1, 74), (3, 1.5, 72), (5, .8, 70), (6, 1.8, 68), (9, 2.6, 65)),
    ((0, 2.4, 64), (3, 1.6, 68), (5, .8, 71), (6, 2.1, 74), (9, 1.5, 76)),
    ((0, 1.4, 79), (2, .8, 76), (3, 2.4, 73), (6, 1.4, 70), (9, 1.5, 69), (11, .8, 73)),
)


@lru_cache(maxsize=128)
def _voice(kind, note, frames):
    """Generate a mono voice. All randomness comes from fixed local seeds."""
    t = np.arange(frames, dtype=np.float32) / _SR
    rng = np.random.default_rng(frames * 128 + note)
    noise = rng.standard_normal(frames, dtype=np.float32)
    # Soften the uppermost octave of the noise layer before the attack.
    noise[1:] = .76 * (noise[1:] + noise[:-1])
    bright = np.diff(noise, prepend=np.float32(0))
    env = np.minimum(1., (frames / _SR - t) / .016)
    sin, exp = np.sin, np.exp
    if kind == 'kick':
        phase = _TAU * (50 * t + 2.8 * (1 - exp(-t * 48)))
        y = np.tanh(1.6 * sin(phase)) * exp(-9 * t) + .15 * noise * exp(-560 * t)
    elif kind == 'snare':
        clap = sum(exp(-48 * np.maximum(0, t - s)) * (t >= s) for s in (0., .011, .026))
        y = .32 * noise * (clap + .65 * exp(-16*t)) + .64 * sin(_TAU * (172*t + .45*(1-exp(-120*t)))) * exp(-28*t)
    elif kind in ('hat', 'ride'):
        metal = sum(sin(t * _TAU * f) for f in (3257, 4207, 5712, 6887, 8521))
        y = (.32 * bright + .11 * metal) * exp(-t * (64 if kind == 'hat' else 12))
    else:
        f = 440 * 2 ** ((note - 69) / 12)
        p = t * (_TAU * f)
        if kind == 'bass':
            p += .22 * (1 - exp(-50*t))
            y = (.82*sin(p) + .43*sin(2*p)*exp(-3*t) + .22*sin(3*p)*exp(-8*t)
                 + .10*sin(5*p)*exp(-32*t)) * exp(-3*t) + .09 * noise * exp(-130*t)
            y *= np.minimum(1., t * 220)
        elif kind == 'keys':
            y = (.6*sin(p) + .42*sin(p*1.002) + .33*sin(2.001*p) + .28*sin(3.004*p)*exp(-13*t)
                 + .21*sin(5.02*p)*exp(-23*t) + .08*bright*exp(-180*t)) * exp(-9*t)
            y *= np.minimum(1., t * 330)
        else:
            horn = kind == 'brass'
            # Short scoop into the note, then a delayed lip vibrato.
            p += _TAU*f*(.002 if horn else .0011)*exp(-36*t)
            p += (f/1450) * sin(34.7*t) * (1-exp(-10*t))
            body = 1-exp(-t * (110 if horn else 170))
            color = (.52+.48*exp(-6*t)) * body
            if horn:
                y = (sin(p) + color*(.72*sin(2*p) + .5*sin(3*p) + .35*sin(4*p)
                     + .23*sin(5*p) + .12*sin(6*p))) * .72
            else:
                y = (.82*sin(p) + .18*sin(2*p) + color*(.47*sin(3*p) + .24*sin(5*p)
                     + .12*sin(7*p)) + .022*noise*(.2+exp(-55*t)))
            y = np.tanh(y*1.32) * body * (.73+.27*exp(-5*t))
            env = np.minimum(1., (frames / _SR - t) / .042)
    return np.asarray(y * env, dtype=np.float32)


def render(path: Path, seconds: float, bpm: float = 126.0) -> None:
    """Write an exact-duration stereo PCM16 WAV. Beat zero is frame zero."""
    if not (math.isfinite(seconds) and seconds > 0 and 30 <= bpm <= 300):
        raise ValueError('无效的时长或节拍速度')
    beat = 60. / bpm
    total = round(seconds * _SR)
    bar = beat * _SR * 4
    buf = np.zeros((math.ceil(bar) + 2 * _SR, 2), dtype=np.float32)
    rnd = np.random.default_rng(117)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    def play(voice, at, volume, pan=0., length=.3, pitch=0, offset=0.):
        j = round((at * beat + offset) * _SR)
        x = _voice(voice, pitch, max(1, round(length * _SR)))
        l, r = volume * math.sqrt(1-pan), volume * math.sqrt(1+pan)
        buf[j:j+len(x), 0] += x*l
        buf[j:j+len(x), 1] += x*r
        if pitch and voice != 'bass':
            for lag, gain, ch in ((.039, .115, 0), (.064, .092, 1), (.111, .06, 0), (beat/3, .085, 1)):
                k = j + round(lag * _SR)
                buf[k:k+len(x), ch] += x * (gain * volume)

    with wave.open(str(path), 'wb') as out:
        out.setparams((2, 2, _SR, 0, 'NONE', ''))
        for m in range(math.ceil(total / bar)):
            start = round(m * bar)
            n = min(total, round((m+1)*bar)) - start
            if n <= 0:  # Rounded sample count may already end on a bar line.
                break
            i = m - 2
            section, step = divmod(i, 8)
            bridge = section % 4 == 2
            chords, bass = (_B if bridge else _A)[step if i >= 0 else (0 if m == 0 else 7)]
            fill = (i < 0 and m == 1) or step == 7
            thin = i < 0 or (bridge and step < 4)

            for b in range(4):
                if not thin or b % 2 == 0:
                    play('kick', b, .35 if b == 0 else .295, length=.43)
                if b % 2:
                    play('snare', b, .16 if thin else .215, -.08, .28, offset=.007)
                play('hat', b, .052 if b % 2 else .042, -.57, .117, offset=.003)
                play('ride' if b % 2 else 'hat', b + .632, .093, .5, .33, offset=rnd.uniform(0., .01))
                play('bass', b, .234 if b % 2 == 0 else .209, 0., .86*beat, bass[b], offset=.009)

            if fill:
                for pos in (2+2/3, 3+1/3, 3+2/3):
                    play('snare', pos, .125, .14, .21)
            if step == 0 or m == 0:
                play('ride', 0, .123, -.27, .55)
            if step in (1, 5) and i >= 0:
                play('snare', 2+2/3, .065, -.22, .16)

            stabs = (0, 5, 9) if step % 2 == 0 else (2, 6, 11)
            for t in stabs:
                for h, note in enumerate(chords):
                    play('keys', t/3, .076, -.60, .31, note, offset=.005*h)
            if i < 0 or step in (1, 3, 7):
                hits = (0, 5, 9) if m == 0 else ((0, 3, 6) if m == 1 else (5, 9))
                for t in hits:
                    for h, note in enumerate(chords[1:]):
                        play('brass', t/3, .066 if i >= 0 else .095, .24 + .18*h,
                             (.45 if t != 9 else .7)*beat, note, offset=.007*h)
            if i < 0:
                phrase = () if m == 0 else ((8, .8, 64), (9, 1.6, 69), (11, .8, 73))
            else:
                phrase = (_BRIDGE if bridge else _HEAD)[step]
            for t, duration, note in phrase:
                accent = 1. if t % 3 == 0 else .87
                main = 'brass' if bridge or (section % 4 == 1 and step % 2) else 'reed'
                play(main, t/3, .181*accent, -.14, beat*duration/3, note, offset=.005)
                if section >= 4 and t % 3 == 0:
                    play('keys', t/3, .068, .4, .31, note+12, offset=.02)
                if section >= 0 and section % 4 in (1, 3) and t in (0, 6):
                    play('brass', t/3, .087, .33, beat*duration/3, note-12, offset=.014)
            pcm = (29400 * np.tanh(buf[:n] * 1.42)).astype('<i2')
            out.writeframesraw(pcm.tobytes())
            buf[:-n] = buf[n:]
            buf[-n:] = 0.
