"""Bebebese from bonemes: an utterance built from a voice's boneme bank, then dressed per family.

  bank = Bank("wrestler", "plain")               # BONEMES/<voice>/<effort>/<unit>_<take>.wav
  x, times = utter(bank, ["HA", "GE", "O", "I"], seed=3)
  y = dress(x, "acoustic", "wrestler", f0=110)   # cello wearing the bebebese

Families: realistic (the recording, repitched, formants kept), cartoon and acoustic (an instrument's
sustained note, bent to the voice's pitch contour, wearing the recording's envelope:
`formant.envelope_transfer`), chiptune (a pulse wave, its duty following the vowel, wearing the
envelope, crushed: Q*bert's way of babbling).
"""
from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np

from . import audio, formant
from .audio import RATE
from .bonetics import BONEMES, fname

ROOT = Path(__file__).resolve().parents[1]
CARRIERS = ROOT / "assets" / "sounds" / "voices" / "carriers"

# which instrument voices whom, per family
INSTRUMENT = {
    "cartoon":  {"wrestler": "trombone", "gyoji": "trumpet", "spectator": "horn"},
    "acoustic": {"wrestler": "cello", "gyoji": "oboe", "spectator": "flute"},   # flutes since 2026-12-14 (violins before)
}
# how far each family pushes the recording's envelope onto the carrier
AMOUNT = {"cartoon": 0.35, "acoustic": 0.35, "chiptune": 0.45}   # 0: the instrument alone (only
# the syllables' loudness carried), 1: the full vowel envelope (too speech-like for bonemes)
DUTY = {"A": 0.5, "O": 0.4, "U": 0.25, "E": 0.33, "I": 0.125}


class Bank:
    """A voice's bonemes in one effort, falling back to plain."""

    def __init__(self, voice: str, effort: str = "plain", root: Path = BONEMES):
        self.voice, self.effort = voice, effort
        self.files: dict[str, list[Path]] = {}
        for eff in (effort, "plain"):
            d = root / voice / eff
            for p in sorted(d.glob("*.wav")) if d.exists() else []:
                unit = p.stem.rsplit("_", 1)[0]
                self.files.setdefault(unit, []).append(p)
        self._cache: dict[Path, np.ndarray] = {}

    def get(self, unit: str, pick: int = 0) -> np.ndarray:
        fs = self.files.get(fname(unit)) or self.files.get(fname(unit[-1:]))
        if not fs:
            raise KeyError(f"{self.voice}/{self.effort}: no boneme {unit}")
        p = fs[pick % len(fs)]
        if p not in self._cache:
            self._cache[p] = audio.read(p)
        return self._cache[p]


def utter(bank, units: list[str], seed: int = 0, gap: float = 0.0, xfade: float = 0.02,
          syll: float | None = None) -> tuple[np.ndarray, list[tuple[float, float]]]:
    """Syllables joined with short crossfades (`gap` > 0 leaves silence instead). `syll` cuts each to
    at most that many seconds (faded). Returns the audio and each syllable's (t0, t1)."""
    rng = np.random.default_rng(seed)
    out = np.zeros(0)
    times = []
    nx = int(xfade * RATE)
    for u in units:
        s = bank.get(u, int(rng.integers(0, 1 << 16)))
        s = audio.trim(s, RATE)
        if syll:
            s = audio.fade(s[:int(syll * RATE)], 0.0, min(0.04, syll / 3), RATE)
        if gap > 0 or len(out) == 0:
            if len(out):
                out = np.concatenate([out, np.zeros(int(gap * RATE))])
            t0 = len(out)
            out = np.concatenate([out, s])
        else:
            n = min(nx, len(s) // 3, len(out))
            ramp = np.linspace(0, 1, n)
            t0 = len(out) - n
            out[-n:] = out[-n:] * (1 - ramp) + s[:n] * ramp
            out = np.concatenate([out, s[n:]])
        times.append((t0 / RATE, len(out) / RATE))
    return out, times


# ---------------------------------------------------------------- pitch

def pitch_track(x: np.ndarray, rate: int = RATE, hop: float = 0.01, fmin=60.0, fmax=500.0) -> np.ndarray:
    """f0 per hop by autocorrelation (0 where unvoiced or quiet)."""
    n = int(0.04 * rate)
    h = int(hop * rate)
    out = []
    starts = range(0, max(len(x) - n, 1), h)
    e_top = max((np.sqrt(np.mean(x[i:i + n] ** 2)) for i in starts), default=0.0) + 1e-9
    for i in starts:
        f = x[i:i + n]
        if len(f) < n or np.sqrt(np.mean(f ** 2)) < 0.15 * e_top:
            out.append(0.0)
            continue
        f = f - f.mean()
        r = np.correlate(f, f, "full")[n - 1:]
        lo, hi = int(rate / fmax), int(rate / fmin)
        seg = r[lo:hi]
        best = seg.max()
        # the shortest lag nearly as good as the best: the period, not a multiple of it
        k = lo + int(np.nonzero(seg >= 0.95 * best)[0][0])
        while k + 1 < hi and r[k + 1] > r[k]:
            k += 1
        ok = r[k] > 0.35 * r[0] and lo + 1 < k < hi - 1      # a peak at the range's edge is no period
        out.append(rate / k if ok else 0.0)
    out = np.array(out)
    v = out > 0
    if v.sum() > 3:                       # a harmonic taken for the period: far off the median, dropped
        med = np.median(out[v])
        out[v & (np.abs(np.log2(np.where(v, out, 1) / med)) > 0.6)] = 0.0
    return out


def contour(x: np.ndarray, f0: float, rate: int = RATE, hop: float = 0.01, follow: float = 1.0) -> np.ndarray:
    """A pitch contour per sample for the carrier: the recording's own intonation (`follow` of it, in
    log pitch round its median) moved to centre on `f0`; held through unvoiced gaps."""
    tr = pitch_track(x, rate, hop)
    v = tr > 0
    if not v.any():
        return np.full(len(x), f0)
    med = np.median(tr[v])
    lt = np.where(v, np.log(np.where(v, tr, 1) / med), np.nan)
    idx = np.arange(len(lt))
    lt = np.interp(idx, idx[v], lt[v])
    lt = np.clip(np.convolve(lt, np.ones(5) / 5, mode="same"), -0.5, 0.5)    # +-8.7 semitones
    per_sample = np.interp(np.arange(len(x)) / rate / hop, idx, lt)
    return f0 * np.exp(follow * per_sample)


def bend(note: np.ndarray, note_f0: float, f0_curve: np.ndarray) -> np.ndarray:
    """Read a sustained note at a varying rate so its pitch follows f0_curve (one value a sample);
    the note loops (from its steady middle) if it runs out."""
    a, b = int(len(note) * 0.15), int(len(note) * 0.85)
    loop = note[a:b]
    pos = np.cumsum(f0_curve / note_f0)
    pos = pos % (len(loop) - 2)
    i = pos.astype(int)
    t = pos - i
    return loop[i] * (1 - t) + loop[i + 1] * t


# ---------------------------------------------------------------- families

def load_carrier(name: str) -> tuple[np.ndarray, float]:
    """An instrument's sustained note and its pitch: CARRIERS/<name>_<hz>.wav (the nearest one is
    up to the caller: we keep one per instrument, chosen near its voice's range)."""
    fs = sorted(CARRIERS.glob(f"{name}_*.wav"))
    if not fs:
        raise FileNotFoundError(f"no carrier {name} in {CARRIERS}")
    p = fs[0]
    return audio.read(p), float(p.stem.rsplit("_", 1)[1])


def pulse(f0_curve: np.ndarray, duty_curve: np.ndarray, rate: int = RATE) -> np.ndarray:
    ph = np.cumsum(f0_curve / rate) % 1.0
    return np.where(ph < duty_curve, 1.0, -1.0) * 0.5


def dress(x: np.ndarray, family: str, voice: str, f0: float, units=None, times=None,
          amount: float | None = None, rate: int = RATE, carrier=None) -> np.ndarray:
    """The utterance x (a recording) in a family, at pitch f0 (Hz, the voice's centre)."""
    if family == "realistic":
        tr = pitch_track(x, rate)
        med = np.median(tr[tr > 0]) if (tr > 0).any() else f0
        return formant.repitch(x, f0 / med, rate)
    amt = AMOUNT[family] if amount is None else amount
    curve = contour(x, f0, rate)
    if family == "chiptune":
        duty = np.full(len(x), 0.5)
        if units and times:
            for u, (t0, t1) in zip(units, times):
                v = next((c for c in u if c in DUTY), "A")
                duty[int(t0 * rate):int(t1 * rate)] = DUTY[v]
        car = pulse(np.round(curve / 4) * 4, duty, rate)        # pitch in coarse steps, as a chip's divider
        y = formant.envelope_transfer(car, x, amt, rate, lifter=140)
        from .chip import crush, crush_volume
        if getattr(dress, "old_crush", False):           # the demo's before / after
            return crush(y, 11025.0, 6)
        return crush_volume(y, 11025.0, 6)               # anti-aliased hold, a volume register: no hiss
    note, nf0 = carrier if carrier is not None else load_carrier(INSTRUMENT[family][voice])
    car = bend(note, nf0, curve)
    return formant.envelope_transfer(car, x, amt, rate)


def seed_of(*parts) -> int:
    return int(hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest()[:8], 16)
