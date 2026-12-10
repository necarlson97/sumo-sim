"""The chiptune family, synthesised (sfxr's idea, numpy): each clip is a few voices of square,
triangle, saw, sine or NES-style clocked noise, with a pitch slide, an arpeggio, vibrato, an
envelope (attack, hold with punch, decay) and a fixed low / high pass, summed and crushed to a
low sample rate and bit depth. `RECIPES[clip_id](rng)` makes one variant; the rng jitters pitch
and length so variants differ. Loudness, trimming and loops are manifest.put's.

    .venv-voice\\Scripts\\python.exe scripts\\sound_tool.py gen chiptune [--only hit.slap,...]
"""

from __future__ import annotations

import numpy as np
from scipy import signal

from sound.audio import RATE


def voice(dur: float, f0: float, wave: str = "square", duty: float = 0.5, slide: float = 0.0,
          arp: list | None = None, vib: tuple[float, float] = (0.0, 0.0), attack: float = 0.002,
          hold: float = 0.0, decay: float = 0.1, punch: float = 0.0, curve: float = 1.0,
          lp: float | None = None, hp: float | None = None, amp: float = 1.0, at: float = 0.0,
          rng: np.random.Generator | None = None, tremolo: tuple[float, float] = (0.0, 0.0)) -> np.ndarray:
    """One voice `dur` s long, starting `at` s into its buffer. slide: octaves / s. arp: [(t, ratio)]
    pitch steps. vib: (semitones, Hz). curve > 1 bends the decay toward exponential. tremolo:
    (depth 0..1, Hz)."""
    rng = rng or np.random.default_rng(0)
    n = int((at + dur) * RATE)
    i0 = int(at * RATE)
    t = np.arange(n - i0) / RATE
    f = f0 * 2.0 ** (slide * t)
    for ta, r in arp or []:
        f = np.where(t >= ta, f0 * r * 2.0 ** (slide * t), f)
    if vib[0]:
        f = f * 2.0 ** (vib[0] / 12.0 * np.sin(2 * np.pi * vib[1] * t))
    f = np.clip(f, 1.0, RATE / 2.2)
    ph = np.cumsum(f) / RATE
    fr = ph % 1.0
    if wave == "square":
        y = np.where(fr < duty, 1.0, -1.0)
    elif wave == "tri":
        y = 4.0 * np.abs(fr - 0.5) - 1.0
    elif wave == "saw":
        y = 2.0 * fr - 1.0
    elif wave == "sine":
        y = np.sin(2 * np.pi * ph)
    elif wave == "noise":                       # a new random level each cycle of f
        k = ph.astype(np.int64)
        y = rng.uniform(-1.0, 1.0, int(k.max()) + 2)[k]
    else:
        raise ValueError(wave)
    env = np.ones_like(t)
    a, h = max(attack, 1e-4), max(hold, 0.0)
    env = np.where(t < a, t / a, env)
    env = np.where((t >= a) & (t < a + h), 1.0 + punch, env)
    dt = np.clip((t - a - h) / max(decay, 1e-4), 0.0, 1.0)
    tail = (1.0 - dt) ** curve
    env = np.where(t >= a + h, tail * (1.0 + punch * np.exp(-8 * dt)), env)
    if tremolo[0]:
        env = env * (1.0 - tremolo[0] * (0.5 + 0.5 * np.sin(2 * np.pi * tremolo[1] * t)))
    y = y * env
    if lp:
        y = signal.lfilter(*signal.butter(2, min(lp, RATE / 2.2), "low", fs=RATE), y)
    if hp:
        y = signal.lfilter(*signal.butter(2, hp, "high", fs=RATE), y)
    out = np.zeros(n)
    out[i0:] = amp * y
    return out


def mix(*vs: np.ndarray) -> np.ndarray:
    n = max(len(v) for v in vs)
    out = np.zeros(n)
    for v in vs:
        out[:len(v)] += v
    return out


def crush(x: np.ndarray, rate: float = 11025.0, bits: int = 6, antialias: bool = False) -> np.ndarray:
    """Sample-and-hold to `rate` and quantise to `bits`: the chip grit. With `antialias` the content
    the hold would fold back (over rate / 2) is filtered out first: a bright source (a pulse wave's
    harmonics run to the top) otherwise comes back as an inharmonic hiss between its harmonics."""
    if antialias:
        from scipy.signal import butter, sosfiltfilt
        x = sosfiltfilt(butter(8, 0.45 * rate / (RATE / 2), output="sos"), x)
    step = RATE / rate
    idx = (np.floor(np.arange(len(x)) / step) * step).astype(np.int64)
    y = x[np.clip(idx, 0, len(x) - 1)]
    q = 2.0 ** (bits - 1)
    pk = max(float(np.abs(y).max()), 1e-9)
    return np.round(y / pk * q) / q * pk


def crush_volume(x: np.ndarray, rate: float = 11025.0, bits: int = 6, vol_bits: int = 4,
                 block: float = 0.006, lowpass: float | None = None, antialias: bool = True) -> np.ndarray:
    """`crush` the way a chip makes a quiet sound: the waveform at full scale, its loudness from a
    stepped volume register (`vol_bits`, held over `block` s). Quantising the quiet parts directly
    left them a few levels of steps, heard as hiss; here the steps' noise stays ~6 * bits dB under
    the sound at every level, and blocks under the lowest volume step are silent. `lowpass` (Hz)
    softens the hold's mirror images above it."""
    n = int(block * RATE)
    k = int(np.ceil(len(x) / n))
    pad = np.concatenate([x, np.zeros(k * n - len(x))]).reshape(k, n)
    lev = np.abs(pad).max(axis=1)
    top = max(float(lev.max()), 1e-9)
    steps = 2 ** vol_bits - 1
    vol = np.ceil(lev / top * steps - 0.25) / steps      # the register: just under a step rounds down
    # smooth the register's changes over a short ramp so its steps don't click
    v = np.repeat(vol, n)[:len(x)]
    ramp = np.ones(max(int(0.002 * RATE), 1)); ramp /= ramp.sum()
    v = np.convolve(v, ramp, mode="same")
    wave = np.where(v > 1e-6, x / np.maximum(v * top, 1e-9), 0.0)
    wave = np.clip(wave, -1.0, 1.0)
    y = crush(wave, rate, bits, antialias) * v * top
    if lowpass:
        from scipy.signal import butter, lfilter
        b, a = butter(2, lowpass / (RATE / 2))
        y = lfilter(b, a, y)
    return y


def _j(rng, semis: float = 1.0) -> float:
    """A pitch jitter factor, +-`semis` semitones."""
    return 2.0 ** (rng.uniform(-semis, semis) / 12.0)


def _d(rng, k: float = 0.12) -> float:
    return 1.0 + rng.uniform(-k, k)


def _done(x, rate=11025.0, bits=6):
    return crush(x, rate, bits).astype(np.float32)


# ---------------------------------------------------------------- recipes

def _hit(rng, f_noise, f_tone, dur, tone_slide=-3.0, wave="square", noise_amp=1.0, tone_amp=0.7, lp=None):
    return _done(mix(voice(dur * 0.6 * _d(rng), f_noise * _j(rng, 2), "noise", decay=dur * 0.6, curve=2, amp=noise_amp, rng=rng),
                     voice(dur * _d(rng), f_tone * _j(rng), wave, duty=0.25, slide=tone_slide, decay=dur, curve=1.5,
                           amp=tone_amp, lp=lp, rng=rng)))


def _kick(rng, f0, dur, amp=1.0, noise=0.3):
    return mix(voice(dur * _d(rng), f0 * _j(rng), "tri", slide=-4.0, decay=dur, curve=1.5, amp=amp, rng=rng),
               voice(0.03, 2000 * _j(rng, 3), "noise", decay=0.03, amp=noise, rng=rng))


def _arp(rng, f0, ratios, step, wave="square", duty=0.5, tail=0.15, amp=1.0, vib=(0.0, 0.0)):
    arp = [(i * step, r) for i, r in enumerate(ratios)]
    dur = step * len(ratios) + tail
    return voice(dur, f0, wave, duty=duty, arp=arp, hold=step * len(ratios), decay=tail, amp=amp, vib=vib, rng=rng)


def _crowd_noise(rng, dur, f, lp, swell, amp=1.0, trem=(0.0, 0.0)):
    return voice(dur, f, "noise", attack=swell, decay=dur - swell, curve=1.5, lp=lp, amp=amp, tremolo=trem, rng=rng)


# the crowd, by tier (replay_sound.gd TIERS): 0 low (a few voices: separate claps and chirps
# over a faint hiss), 1 medium, 2 high (a dense, bright wash and more voices)
TIERS = ["low", "medium", "high"]


def _claps(rng, dur, n, amp=0.7):
    return mix(np.zeros(int(dur * RATE)), *[voice(0.03, 2500 * _j(rng, 4), "noise", decay=0.03, curve=2, amp=amp * rng.uniform(0.5, 1.0),
                                                   at=float(rng.uniform(0, dur - 0.05)), rng=rng) for _ in range(n)])


def _chirps(rng, dur, n, f=700, amp=0.3):
    return mix(np.zeros(int(dur * RATE)), *[voice(float(rng.uniform(0.08, 0.2)), f * _j(rng, 6), "square", duty=0.25,
                                                   slide=float(rng.uniform(-2, 2)), decay=0.15, amp=amp, lp=2500,
                                                   at=float(rng.uniform(0, dur - 0.25)), rng=rng) for _ in range(n)])


def _murmur(rng, k):
    dur = 8.3
    hiss = voice(dur, 600 + 300 * k, "noise", attack=0.5, decay=dur - 0.5, curve=0.05, lp=900 + 600 * k,
                 tremolo=(0.3 - 0.08 * k, 0.7 + 0.3 * k), amp=(0.25, 1.0, 1.2)[k], rng=rng)
    return mix(hiss, _chirps(rng, dur, (14, 8, 4)[k], 500, amp=(0.5, 0.25, 0.15)[k]))


def _cheer(rng, k, dur, ratios, swell):
    wash = _crowd_noise(rng, dur, 2500 + 500 * k, 2500 + 1000 * k, swell, amp=(0.35, 1.0, 1.3)[k],
                        trem=(0.2, 3.0) if dur > 3 else (0.0, 0.0))
    arps = [_arp(rng, 523 * _j(rng, 0.5) * (1, 1.5, 2)[i], ratios, 0.1, "square", duty=0.25, tail=dur * 0.25,
                 amp=0.25 / (1 + i), vib=(0.6, 9)) for i in range(k + 1)]
    return mix(wash, _claps(rng, dur * 0.8, (6, 12, 24)[k], amp=(0.9, 0.5, 0.35)[k]), *arps)


def _gasp(rng, k):
    vs = [voice(1.0, 2200 * _j(rng, 2), "noise", slide=-0.8, attack=0.08, decay=0.9, curve=1.5, lp=3000 + 800 * k,
                amp=1.0 / (1 + 0.3 * i), at=float(rng.uniform(0, 0.06 * i)), rng=rng) for i in range(1 + 2 * k)]
    return mix(*vs)


def _ooh(rng, k):
    tones = [voice(1.2, 300 * _j(rng, 2) * (1, 1.26, 1.5, 0.75, 2)[i], "tri", slide=-0.4, attack=0.2, decay=1.0,
                   vib=(0.5, 6), amp=0.7 / (1 + 0.4 * i), rng=rng) for i in range(1 + 2 * k)]
    return mix(_crowd_noise(rng, 1.2, 1500, 1500, 0.2, amp=(0.2, 0.6, 0.9)[k]), *tones)


RECIPES = {
    # blows
    "hit.clash": lambda r: _done(mix(voice(0.45 * _d(r), 1800 * _j(r), "noise", decay=0.45, curve=2.5, rng=r),
                                     voice(0.5 * _d(r), 220 * _j(r), "square", duty=0.5, slide=-2.5, decay=0.5, curve=1.5, amp=0.8, rng=r),
                                     voice(0.2, 90 * _j(r), "tri", slide=-2, decay=0.2, amp=0.8, rng=r))),
    "hit.slap": lambda r: _hit(r, 5000, 1400, 0.09, tone_slide=-6, noise_amp=1.0, tone_amp=0.35),
    "hit.fist": lambda r: _hit(r, 1500, 300, 0.13, tone_slide=-5, noise_amp=0.8, tone_amp=0.8),
    "hit.foul": lambda r: _done(mix(_hit(r, 1500, 300, 0.13), _arp(r, 880 * _j(r), [1, 0.75, 1, 0.75], 0.07, duty=0.25, amp=0.6))),
    "hit.body": lambda r: _hit(r, 900, 160, 0.18, tone_slide=-4, wave="tri", noise_amp=0.7, tone_amp=1.0),
    "hit.head": lambda r: _done(mix(voice(0.06, 3000 * _j(r), "noise", decay=0.06, rng=r),
                                    voice(0.25 * _d(r), 700 * _j(r), "square", duty=0.125, slide=-6, decay=0.25, amp=0.6, rng=r))),
    "hit.light": lambda r: _done(voice(0.04 * _d(r), 4000 * _j(r, 3), "noise", decay=0.04, curve=2, rng=r)),
    "hit.daze": lambda r: _done(np.tile(_arp(r, 1320 * _j(r, 0.5), [1, 1.25, 1.5, 1.25, 1, 1.5], 0.1, "tri", tail=0.0, amp=0.7), 4)),
    "hit.knock": lambda r: _done(mix(voice(0.6, 520 * _j(r), "tri", slide=-0.5, decay=0.6, curve=2, rng=r),
                                     voice(0.6, 1040 * _j(r), "square", duty=0.125, slide=-0.5, decay=0.4, curve=2, amp=0.3, rng=r))),
    "joint.limit": lambda r: _done(mix(voice(0.03, 6000 * _j(r, 3), "noise", decay=0.03, rng=r),
                                       voice(0.1, 2500 * _j(r, 3), "noise", attack=0.01, decay=0.09, amp=0.5, rng=r))),
    "push.drive": lambda r: _done(mix(voice(4.3, 300, "noise", attack=0.3, decay=4.0, curve=0.2, lp=900, tremolo=(0.5, 5.0), rng=r),
                                      voice(4.3, 70, "square", duty=0.25, attack=0.3, decay=4.0, curve=0.2, vib=(0.3, 3.0), amp=0.25, lp=600, rng=r))),
    "push.lean": lambda r: _done(voice(4.3, 55, "square", duty=0.125, attack=0.4, decay=3.9, curve=0.2, vib=(0.5, 1.3), lp=400, amp=0.6, rng=r)),
    # ground
    "thud.foot": lambda r: _done(_kick(r, 120, 0.1, noise=0.25)),
    "thud.hand": lambda r: _done(mix(voice(0.06 * _d(r), 1200 * _j(r, 2), "noise", decay=0.06, curve=2, rng=r),
                                     voice(0.08, 180 * _j(r), "tri", slide=-3, decay=0.08, amp=0.6, rng=r))),
    "thud.knee": lambda r: _done(_kick(r, 150, 0.15, noise=0.4)),
    "thud.body": lambda r: _done(mix(_kick(r, 110, 0.4, noise=0.2), voice(0.3 * _d(r), 600 * _j(r), "noise", decay=0.3, curve=2, amp=0.7, rng=r))),
    "thud.win": lambda r: _done(mix(_kick(r, 100, 0.5), voice(0.4, 500, "noise", decay=0.4, curve=2, amp=0.6, rng=r),
                                    _arp(r, 523 * _j(r, 0.3), [1, 1.26, 1.5, 2], 0.08, "square", duty=0.25, tail=0.5, amp=0.5))),
    "step.out": lambda r: _done(mix(_kick(r, 140, 0.1, noise=0.2), voice(0.12, 990 * _j(r), "square", duty=0.25, slide=-1, decay=0.12, amp=0.4, rng=r))),
    "step.bale": lambda r: _done(mix(*[voice(0.025, 2500 * _j(r, 4), "noise", decay=0.025, amp=0.8 - 0.15 * i, at=i * 0.03 * _d(r, 0.3), rng=r)
                                       for i in range(4)])),
    "slide.foot": lambda r: _done(voice(3.3, 2200, "noise", attack=0.05, decay=3.25, curve=0.05, lp=3000, rng=r)),
    "lift.up": lambda r: _done(voice(0.45 * _d(r), 200 * _j(r), "square", duty=0.25, slide=2.5, attack=0.06, decay=0.39, curve=0.7, rng=r)),
    "leg.hook": lambda r: _done(voice(0.12 * _d(r), 400 * _j(r), "square", duty=0.5, slide=6, decay=0.12, rng=r)),
    # grips
    "grip.take.belt": lambda r: _done(mix(voice(0.05, 1800 * _j(r, 3), "noise", decay=0.05, rng=r),
                                          voice(0.08, 330 * _j(r), "square", duty=0.25, decay=0.08, amp=0.6, rng=r))),
    "grip.take.skin": lambda r: _done(voice(0.06, 660 * _j(r), "square", duty=0.25, slide=-2, decay=0.06, rng=r)),
    "grip.strain": lambda r: _done(voice(4.3, 98, "square", duty=0.125, attack=0.3, decay=4.0, curve=0.1, vib=(0.4, 7.0), lp=1200, rng=r)),
    "grip.slip": lambda r: _done(voice(0.12 * _d(r), 3000 * _j(r), "noise", slide=-5, decay=0.12, rng=r)),
    "grip.release": lambda r: _done(voice(0.06, 880 * _j(r), "square", duty=0.25, slide=-4, decay=0.06, rng=r)),
    "grip.break": lambda r: _done(mix(voice(0.08, 3500 * _j(r), "noise", decay=0.08, curve=2, rng=r),
                                      voice(0.1, 1200 * _j(r), "square", duty=0.5, slide=4, decay=0.1, amp=0.5, rng=r))),
    "sagari.tear": lambda r: _done(voice(0.25 * _d(r), 2500 * _j(r), "noise", slide=-1.5, attack=0.01, decay=0.24, vib=(3, 40), rng=r)),
    "sagari.clack": lambda r: _done(voice(0.025, 1800 * _j(r, 3), "square", duty=0.125, decay=0.025, rng=r)),
    "gyoji.step": lambda r: _done(voice(0.04, 1500 * _j(r, 3), "noise", decay=0.04, curve=2, rng=r)),
    "gunbai.drop": lambda r: _done(mix(*[voice(0.05, (700 - 120 * i) * _j(r), "square", duty=0.25, decay=0.05, amp=1 - 0.2 * i,
                                               at=(0, 0.11, 0.19, 0.24)[i], rng=r) for i in range(4)])),
    # crowd
    **{f"crowd.murmur.{t}": (lambda k: lambda r: _done(_murmur(r, k)))(k) for k, t in enumerate(TIERS)},
    **{f"crowd.cheer_tachiai.{t}": (lambda k: lambda r: _done(_cheer(r, k, 1.8, [1, 1.5], 0.15)))(k) for k, t in enumerate(TIERS)},
    **{f"crowd.gasp_edge.{t}": (lambda k: lambda r: _done(_gasp(r, k)))(k) for k, t in enumerate(TIERS)},
    **{f"crowd.ooh_thud.{t}": (lambda k: lambda r: _done(_ooh(r, k)))(k) for k, t in enumerate(TIERS)},
    **{f"crowd.roar_win.{t}": (lambda k: lambda r: _done(_cheer(r, k, 4.5, [1, 1.26, 1.5, 2, 1.5, 2], 0.04)))(k) for k, t in enumerate(TIERS)},
    "crowd.knocked": lambda r: _done(mix(_kick(r, 160, 0.2), voice(0.3, 900 * _j(r), "square", duty=0.25, slide=-3, decay=0.3, amp=0.5, rng=r))),
    # markers
    "bout.start": lambda r: _done(mix(voice(0.06, 5000, "noise", decay=0.06, rng=r), voice(0.06, 5000, "noise", decay=0.06, at=0.35, rng=r),
                                      voice(0.06, 1800, "square", duty=0.125, decay=0.06, amp=0.5, rng=r),
                                      voice(0.06, 1800, "square", duty=0.125, decay=0.06, amp=0.5, at=0.35, rng=r))),
    "drill.pass": lambda r: _done(_arp(r, 523, [1, 1.26, 1.5, 2], 0.07, "square", duty=0.25, tail=0.3)),
    "drill.fail": lambda r: _done(_arp(r, 330, [1, 0.94, 0.89, 0.75], 0.11, "square", duty=0.5, tail=0.3)),
    "drill.timeout": lambda r: _done(voice(0.45, 110, "square", duty=0.5, hold=0.3, decay=0.15, vib=(0.3, 12), rng=r)),
    # venue reactions and props
    "prop.taiko": lambda r: _done(_kick(r, 80, 0.9, noise=0.15)),
    "prop.fire": lambda r: _done(mix(voice(6.3, 600, "noise", attack=0.5, decay=5.8, curve=0.05, lp=800, amp=0.5, rng=r),
                                     *[voice(0.02, 3000 * _j(r, 5), "noise", decay=0.02, at=float(r.uniform(0.2, 6.0)), amp=0.6, rng=r)
                                       for _ in range(30)])),
    "prop.servo": lambda r: _done(voice(2.3, 440, "square", duty=0.125, attack=0.1, decay=2.2, curve=0.05, vib=(0.2, 20), lp=2000, rng=r)),
    "react.chime": lambda r: _done(mix(*[voice(1.2, 1568 * rr * _j(r, 0.3), "tri", decay=1.2, curve=3, at=i * 0.09 * _d(r, 0.4), amp=0.6, rng=r)
                                         for i, rr in enumerate(r.permutation([1, 1.26, 1.5, 1.68])[:3])])),
    "react.whale": lambda r: _done(voice(1.8, 800, "noise", slide=-0.6, attack=0.1, decay=1.7, curve=1.2, lp=2000, rng=r)),
    "react.bell": lambda r: _done(mix(voice(4.0, 196, "tri", decay=4.0, curve=3, rng=r), voice(4.0, 392 * 1.01, "square", duty=0.125, decay=2.5, curve=3, amp=0.2, rng=r))),
}
