"""The acoustic family, synthesised by modal synthesis: a struck object is a sum of decaying
sine modes (ratios, decay times and amplitudes from its kind: wood block, hyoshigi bar, taiko
membrane, singing bowl, temple bell, bamboo, glass chime) excited by a mallet (a short noise click
whose brightness is the mallet's hardness), plus granular noise for straw, cloth, rice shakers and
a guiro's scrape. Dry wood for the ground (log drum, temple block, claves, castanets), straw for the
bales, shakers and scrapes for grips and slides, bowls and bells for markers. Blows (body percussion)
and joints past their stops (knuckle cracks) are recordings, not recipes. `RECIPES[clip_id](rng)` makes one variant.

    .venv-voice\\Scripts\\python.exe scripts\\sound_tool.py gen acoustic [--only hit.slap,...]
"""

from __future__ import annotations

import numpy as np
from scipy import signal

from sound.audio import RATE

# (ratio, decay s at f0 = 1 kHz-ish, amplitude). Decays scale with the object's own `ring`.
OBJECTS = {
    "block":    [(1.0, 0.09, 1.0), (2.57, 0.05, 0.5), (4.21, 0.03, 0.3), (6.3, 0.02, 0.15)],
    "temple":   [(1.0, 0.18, 1.0), (1.47, 0.12, 0.6), (2.09, 0.08, 0.35), (2.56, 0.05, 0.2)],   # mokugyo, hollow
    "bar":      [(1.0, 0.25, 1.0), (2.756, 0.12, 0.45), (5.404, 0.06, 0.25), (8.933, 0.03, 0.12)],  # hyoshigi
    "membrane": [(1.0, 0.5, 1.0), (1.59, 0.3, 0.5), (2.14, 0.22, 0.35), (2.30, 0.18, 0.3), (2.65, 0.14, 0.2), (2.92, 0.1, 0.15)],
    "bowl":     [(1.0, 3.0, 1.0), (2.71, 2.0, 0.5), (5.15, 1.2, 0.25), (8.43, 0.7, 0.12)],
    "bell":     [(0.5, 4.0, 0.6), (1.0, 3.0, 1.0), (1.19, 2.5, 0.5), (1.5, 2.0, 0.4), (2.0, 1.5, 0.35), (2.51, 1.0, 0.2), (3.0, 0.8, 0.15)],
    "bamboo":   [(1.0, 0.06, 1.0), (2.76, 0.035, 0.6), (5.4, 0.02, 0.35)],
    "chime":    [(1.0, 2.0, 1.0), (2.756, 1.2, 0.4), (5.404, 0.6, 0.2)],
    # the ground's wood (2026-12-09): one family of dry wooden voices, told apart by size and pitch
    "log":      [(1.0, 0.30, 1.0), (1.49, 0.16, 0.45), (2.43, 0.08, 0.22), (3.6, 0.04, 0.1)],   # slit / log drum
    "clave":    [(1.0, 0.16, 1.0), (2.68, 0.03, 0.15), (5.1, 0.015, 0.05)],                     # rosewood bar
    "castanet": [(1.0, 0.025, 1.0), (1.73, 0.018, 0.6), (2.86, 0.012, 0.35), (4.1, 0.008, 0.2)],  # small cupped shells
    # the blows' tabla: the dayan's loaded head rings in near-harmonic modes; the bayan is low, its
    # pitch bent up by the heel of the hand (negative glide)
    "tabla":    [(1.0, 0.45, 1.0), (2.0, 0.35, 0.7), (3.0, 0.26, 0.45), (4.0, 0.18, 0.3), (5.02, 0.12, 0.18)],
    "bayan":    [(1.0, 0.6, 1.0), (1.52, 0.25, 0.35), (2.1, 0.15, 0.2), (2.7, 0.08, 0.1)],
}


def strike(kind: str, f0: float, ring: float = 1.0, hard: float = 0.5, dur: float | None = None, glide: float = 0.0,
           glide_t: float = 0.15, amp: float = 1.0, at: float = 0.0, rng: np.random.Generator | None = None,
           detune: float = 0.01) -> np.ndarray:
    """One strike of `kind` at `f0` Hz. ring scales the decays; hard (0..1) the mallet's click and
    how bright the upper modes are; glide: octaves the pitch falls over glide_t (a drum head's
    tension relaxing). `at` s of silence first."""
    rng = rng or np.random.default_rng(0)
    modes = OBJECTS[kind]
    longest = max(d for _, d, _ in modes) * ring
    dur = dur or min(longest * 5.0, 8.0)
    t = np.arange(int(dur * RATE)) / RATE
    bend = 2.0 ** (-glide * (1.0 - np.exp(-t / max(glide_t, 1e-3))))
    y = np.zeros_like(t)
    for i, (r, d, a) in enumerate(modes):
        f = f0 * r * (1.0 + rng.uniform(-detune, detune))
        if f > RATE / 2.3:
            continue
        bright = (0.25 + 0.75 * hard) ** i
        ph = 2 * np.pi * np.cumsum(f * bend) / RATE + rng.uniform(0, 2 * np.pi)
        y += a * bright * np.exp(-t / (d * ring)) * np.sin(ph)
    # the mallet: a few ms of noise, brighter the harder
    nc = int(0.004 * RATE)
    click = rng.standard_normal(nc) * np.exp(-np.arange(nc) / (0.0008 * RATE))
    fc = 1500 + 8000 * hard
    click = signal.lfilter(*signal.butter(2, min(fc, RATE / 2.3), "low", fs=RATE), click)
    y[:nc] += click * 0.6 * hard
    y *= 1.0 - np.exp(-t / 0.0005)           # no step at sample 0
    return np.concatenate([np.zeros(int(at * RATE)), amp * y])


def grains(dur: float, rate: float, lo: float, hi: float, grain: float = 0.004, env: np.ndarray | None = None,
           amp: float = 1.0, at: float = 0.0, rng: np.random.Generator | None = None, jitter: float = 1.0) -> np.ndarray:
    """Noise grains (`rate` a second, Poisson; or evenly spaced with jitter < 1) band-passed lo..hi:
    rice shakers, straw, cloth, sliding grit. `env` (len samples, optional) shapes the density's
    loudness over time."""
    rng = rng or np.random.default_rng(0)
    n = int(dur * RATE)
    y = np.zeros(n)
    if jitter >= 1.0:
        times = np.cumsum(rng.exponential(1.0 / rate, int(rate * dur * 1.5) + 4))
    else:
        base = np.arange(0.0, dur, 1.0 / rate)
        times = base + rng.uniform(-0.5, 0.5, len(base)) * jitter / rate
    g = int(grain * RATE)
    shape = np.exp(-np.arange(g) / max(g / 4, 1))
    for tt in times[times < dur]:
        i = int(tt * RATE)
        k = min(g, n - i)
        if k > 0:
            y[i:i + k] += rng.uniform(0.3, 1.0) * shape[:k] * rng.standard_normal(k)
    y = signal.lfilter(*signal.butter(2, [lo, min(hi, RATE / 2.3)], "band", fs=RATE), y)
    if env is not None:
        y *= np.interp(np.arange(n), np.linspace(0, n, len(env)), env)
    return np.concatenate([np.zeros(int(at * RATE)), amp * y])


def mix(*vs: np.ndarray) -> np.ndarray:
    n = max(len(v) for v in vs)
    out = np.zeros(n)
    for v in vs:
        out[:len(v)] += v / max(1e-9, 1.0)
    return out


def ad(n: int, attack: float, decay_pow: float = 1.0) -> np.ndarray:
    """An attack / decay curve of n points (attack as a share)."""
    x = np.linspace(0, 1, n)
    a = max(attack, 1e-3)
    return np.where(x < a, x / a, (1 - (x - a) / (1 - a)) ** decay_pow)


def _j(rng, semis: float = 1.0) -> float:
    return 2.0 ** (rng.uniform(-semis, semis) / 12.0)


def _d(rng, k: float = 0.12) -> float:
    return 1.0 + rng.uniform(-k, k)


def _f(x) -> np.ndarray:
    return np.asarray(x, dtype=np.float32)


def _scrape(rng, dur, rate, f0, ring=0.03, amp=1.0, accel=0.0):
    """A guiro: evenly spaced ticks through a resonant wooden body."""
    out = []
    t, k = 0.0, 0
    while t < dur:
        out.append(strike("block", f0 * _j(rng, 0.5), ring=ring / 0.09, hard=0.6, dur=0.04, amp=amp * rng.uniform(0.6, 1.0), at=t, rng=rng))
        r = rate * (1.0 + accel * t / max(dur, 1e-3))
        t += 1.0 / r * rng.uniform(0.85, 1.15)
        k += 1
    return mix(*out)


def _loop_grains(rng, dur, rate, lo, hi, grain=0.004, wobble=0.3, amp=1.0):
    env = 1.0 - wobble * (0.5 + 0.5 * np.sin(np.linspace(0, 2 * np.pi * dur * rng.uniform(0.3, 0.8), 400) + rng.uniform(0, 6)))
    return grains(dur, rate, lo, hi, grain, env=env, amp=amp, rng=rng)


def _na(r, amp=1.0):
    return strike("tabla", 330 * _j(r, 1), ring=0.9 * _d(r), hard=0.85, amp=amp, rng=r)


def _te(r):
    """Te: the dayan closed by the fingers: a dry tick, the head's ring choked."""
    return mix(strike("tabla", 360 * _j(r, 1.5), ring=0.12, hard=0.9, rng=r), grains(0.02, 900, 2000, 7000, 0.002, amp=0.25, rng=r))


def _ge(r, amp=1.0):
    return strike("bayan", 95 * _j(r, 2), ring=0.8 * _d(r), hard=0.45, glide=-0.35 * _d(r, 0.3), glide_t=0.12, amp=amp, rng=r)


def _ka(r):
    """Ka: the bayan slapped flat with the palm: a low dry thump."""
    return mix(strike("bayan", 115 * _j(r, 2), ring=0.12, hard=0.55, rng=r), grains(0.03, 700, 200, 2500, 0.003, amp=0.35, rng=r))


def _knuckles(r):
    """Knuckles cracking: 1-4 cavitation pops a few ms to 30 ms apart, each a sub-millisecond broadband
    click through a small bony resonance, the first the loudest."""
    k = int(r.integers(1, 5))
    t = 0.0
    out = []
    for i in range(k):
        n = int(r.uniform(0.0002, 0.0007) * RATE)
        click = r.standard_normal(n) * np.hanning(n)
        click = signal.lfilter(*signal.butter(2, [1200, 9000], "band", fs=RATE), click)
        amp = (1.0 if i == 0 else r.uniform(0.35, 0.8))
        body = strike("bamboo", 1700 * _j(r, 4), ring=0.25, hard=1.0, amp=0.25 * amp, rng=r)
        out.append(np.concatenate([np.zeros(int(t * RATE)), mix(click * 3.0 * amp, body)]))
        t += r.uniform(0.006, 0.03)
    return mix(*out)


RECIPES = {
    # blows: wood
    # blows (hit.slap / fist / body / head / light / clash / foul) and joint.limit are recordings in the
    # acoustic family (body percussion and knuckle cracks from Freesound, sound/queries.json "acoustic"),
    # not recipes: `gen acoustic` leaves them alone. (Tabla strokes, _na / _te / _ge / _ka, were tried
    # 2026-12-09 and set aside.)
    "hit.daze": lambda r: _f(mix(*[strike("chime", 2093 * rr * _j(r, 0.2), ring=0.5, hard=0.4, amp=0.5, at=float(r.uniform(0, 2.6)), dur=1.2, rng=r)
                                    for rr in r.choice([1, 1.122, 1.26, 1.498, 1.682], 10)], np.zeros(int(3.3 * RATE)))),
    "hit.knock": lambda r: _f(strike("bowl", 880 * _j(r, 0.5), ring=0.35, hard=0.9, rng=r)),
    "push.drive": lambda r: _f(mix(_scrape(r, 4.3, 14, 500, amp=0.6), _loop_grains(r, 4.3, 300, 300, 3000, amp=0.4))),
    "push.lean": lambda r: _f(_scrape(r, 4.3, 5, 260, ring=0.05, amp=0.7)),
    # ground: drums, clay-soft
    # the ground: dry wood. foot = a muffled log, knee = temple block, hand = claves, body = a big
    # slit drum, the win = the slit drum low with a clave over it; out of the ring = a woodblock's
    # two tones; on the bales = a castanet roll
    "thud.foot": lambda r: _f(strike("log", 340 * _j(r, 2), ring=0.35 * _d(r), hard=0.15, rng=r)),
    "thud.hand": lambda r: _f(strike("clave", 2300 * _j(r, 2), ring=0.5 * _d(r), hard=0.6, rng=r)),
    "thud.knee": lambda r: _f(strike("temple", 520 * _j(r, 2), ring=0.45 * _d(r), hard=0.35, rng=r)),
    "thud.body": lambda r: _f(mix(strike("log", 165 * _j(r, 2), ring=1.0 * _d(r), hard=0.4, rng=r),
                                  grains(0.15, 300, 300, 2500, amp=0.2, rng=r))),
    "thud.win": lambda r: _f(mix(strike("log", 125 * _j(r, 1), ring=1.8, hard=0.6, rng=r),
                                 strike("clave", 2000 * _j(r, 0.5), ring=0.8, hard=0.7, amp=0.45, at=0.03, rng=r))),
    "step.out": lambda r: _f(mix(strike("block", 920 * _j(r), ring=0.5, hard=0.5, rng=r),
                                 strike("block", 690 * _j(r), ring=0.6, hard=0.5, amp=0.8, at=0.07, rng=r))),
    "step.bale": lambda r: _f(grains(0.22 * _d(r), 500, 1500, 7000, 0.003, env=ad(100, 0.05, 2), rng=r)),
    "slide.foot": lambda r: _f(_loop_grains(r, 3.3, 900, 600, 5000, 0.003)),
    "lift.up": lambda r: _f(mix(*[strike("chime", 1047 * rr, ring=0.25, hard=0.5, amp=0.6, at=i * 0.07 * _d(r, 0.2), rng=r)
                                  for i, rr in enumerate([1, 1.122, 1.26, 1.498])])),
    "leg.hook": lambda r: _f(_scrape(r, 0.18 * _d(r), 55, 700, accel=0.5)),
    # grips: cloth, shakers, scrapes
    "grip.take.belt": lambda r: _f(mix(grains(0.08, 700, 500, 4000, env=ad(50, 0.05, 2), rng=r), strike("temple", 420 * _j(r, 2), ring=0.4, hard=0.4, amp=0.6, rng=r))),
    "grip.take.skin": lambda r: _f(strike("block", 1200 * _j(r, 2), ring=0.4, hard=0.3, rng=r)),
    "grip.strain": lambda r: _f(_scrape(r, 4.3, 7, 340, ring=0.04, amp=0.8)),
    "grip.slip": lambda r: _f(_scrape(r, 0.2 * _d(r), 40, 900, accel=1.0)),
    "grip.release": lambda r: _f(grains(0.08, 500, 800, 4000, env=ad(50, 0.1, 2), rng=r)),
    "grip.break": lambda r: _f(mix(strike("bamboo", 1400 * _j(r, 2), ring=1.0, hard=1.0, rng=r), grains(0.06, 900, 1500, 8000, amp=0.4, rng=r))),
    "sagari.tear": lambda r: _f(grains(0.3 * _d(r), 1200, 1200, 8000, 0.002, env=ad(80, 0.02, 1.5), rng=r)),
    "sagari.clack": lambda r: _f(strike("bamboo", 2600 * _j(r, 3), ring=0.5, hard=0.8, rng=r)),
    "gyoji.step": lambda r: _f(strike("castanet", 2600 * _j(r, 2), ring=0.8, hard=0.3, rng=r)),
    "gunbai.drop": lambda r: _f(mix(*[strike("block", 820 * _j(r, 1), ring=0.6, hard=0.7, amp=1 - 0.2 * i, at=(0, 0.13, 0.22, 0.27)[i], rng=r) for i in range(4)])),
    # markers
    "bout.start": lambda r: _f(mix(strike("bar", 1250, ring=1.3, hard=1.0, rng=r), strike("bar", 1290, ring=1.3, hard=1.0, at=0.004, rng=r))),
    "drill.pass": lambda r: _f(mix(strike("bowl", 660, ring=0.3, hard=0.6, rng=r), strike("bowl", 990, ring=0.35, hard=0.6, at=0.12, rng=r))),
    "drill.fail": lambda r: _f(mix(strike("temple", 520, ring=0.8, hard=0.5, rng=r), strike("temple", 390, ring=0.9, hard=0.5, at=0.15, rng=r))),
    "drill.timeout": lambda r: _f(strike("temple", 330, ring=1.0, hard=0.4, rng=r)),
    # venue props and reactions
    "prop.taiko": lambda r: _f(strike("membrane", 62 * _j(r, 1), ring=1.6, hard=0.6, glide=0.25, rng=r)),
    "react.chime": lambda r: _f(mix(*[strike("chime", 1568 * rr * _j(r, 0.2), ring=0.6, hard=0.5, amp=0.7, at=i * 0.11 * _d(r, 0.4), rng=r)
                                      for i, rr in enumerate(r.permutation([1, 1.122, 1.26, 1.498, 1.682])[:3])])),
    "react.bell": lambda r: _f(strike("bell", 220 * _j(r, 0.3), ring=1.0, hard=0.5, dur=6.0, rng=r)),
    "react.fusa": lambda r: _f(grains(0.8 * _d(r), 250, 600, 3000, 0.006, env=ad(100, 0.3, 1.5), rng=r)),
    "react.leaves": lambda r: _f(grains(1.5 * _d(r), 500, 1500, 7000, 0.004, env=ad(100, 0.3, 1.2), rng=r)),
    "prop.fire": lambda r: _f(mix(_loop_grains(r, 6.3, 120, 200, 1500, 0.01, amp=0.6),
                                  *[strike("bamboo", float(r.uniform(1500, 3000)), ring=0.3, hard=0.9, amp=float(r.uniform(0.2, 0.6)),
                                           at=float(r.uniform(0, 6.0)), rng=r) for _ in range(25)])),
    "prop.creak": lambda r: _f(_scrape(r, 0.6 * _d(r), 12, 300 * _j(r, 3), ring=0.05, accel=0.6)),
}
