"""Mono float clips: read / write through ffmpeg, loudness (ITU BS.1770 K-weighting), the
envelope's onset, attack, decay and length, and the edits the tool makes (trim, split at
silences, normalise, fit a length, make a seamless loop).

Every clip here is a 1-D float32 numpy array at RATE (44.1 kHz), mono: the viewer plays them
from 3D emitters, which want mono."""

from __future__ import annotations

import math
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy import signal

RATE = 44100
SILENCE_DB = -50.0      # a clip's end: the envelope last above this, relative to its peak
ONSET_DB = -40.0        # its start: first above this


def ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise RuntimeError("ffmpeg not found on PATH")
    return exe


def read(path: Path | str, rate: int = RATE) -> np.ndarray:
    """Any file ffmpeg reads, as mono float32 at `rate`."""
    out = subprocess.run([ffmpeg(), "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "1",
                          "-ar", str(rate), "-"], check=True, capture_output=True).stdout
    return np.frombuffer(out, dtype=np.float32).copy()


def write(path: Path | str, x: np.ndarray, rate: int = RATE, quality: int = 6) -> Path:
    """.ogg (Vorbis, `quality` 0-10) or .wav (16 bit) by the suffix; clipped to +-1."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    x = np.clip(np.asarray(x, dtype=np.float32), -1.0, 1.0)
    codec = ["-c:a", "libvorbis", "-q:a", str(quality)] if path.suffix == ".ogg" else ["-c:a", "pcm_s16le"]
    subprocess.run([ffmpeg(), "-v", "error", "-y", "-f", "f32le", "-ar", str(rate), "-ac", "1", "-i", "-",
                    *codec, str(path)], input=x.tobytes(), check=True)
    return path


def db(x: float) -> float:
    return 20.0 * math.log10(max(x, 1e-12))


def from_db(d: float) -> float:
    return 10.0 ** (d / 20.0)


# ---------------------------------------------------------------- loudness

def _k_weight(x: np.ndarray, rate: int) -> np.ndarray:
    """BS.1770's K filter: a high shelf (+4 dB from ~1.7 kHz) then a ~38 Hz high-pass, designed
    at any rate from the standard's analogue parameters (as pyloudnorm does)."""
    # stage 1: high shelf
    g, fc, q = 3.99984385397, 1681.9744509555319, 0.7071752369554193
    k = math.tan(math.pi * fc / rate)
    vh = 10.0 ** (g / 20.0)
    vb = vh ** 0.4996667741545416
    a0 = 1.0 + k / q + k * k
    b1 = [(vh + vb * k / q + k * k) / a0, 2.0 * (k * k - vh) / a0, (vh - vb * k / q + k * k) / a0]
    a1 = [1.0, 2.0 * (k * k - 1.0) / a0, (1.0 - k / q + k * k) / a0]
    # stage 2: high-pass
    fc, q = 38.13547087613982, 0.5003270373253953
    k = math.tan(math.pi * fc / rate)
    a0 = 1.0 + k / q + k * k
    b2 = [1.0, -2.0, 1.0]
    a2 = [1.0, 2.0 * (k * k - 1.0) / a0, (1.0 - k / q + k * k) / a0]
    return signal.lfilter(b2, a2, signal.lfilter(b1, a1, x))


def _blocks(x: np.ndarray, rate: int, win: float = 0.4, hop: float = 0.1) -> np.ndarray:
    """Mean square of K-weighted 400 ms blocks (75% overlap); a clip shorter than a block is one
    block padded with silence, so a click reads as quiet as it sounds."""
    y = _k_weight(x.astype(np.float64), rate) ** 2
    n, h = int(win * rate), int(hop * rate)
    if len(y) < n:
        y = np.pad(y, (0, n - len(y)))
    c = np.concatenate([[0.0], np.cumsum(y)])
    starts = np.arange(0, len(y) - n + 1, h)
    return (c[starts + n] - c[starts]) / n


def _lufs(ms: np.ndarray) -> float:
    return -0.691 + 10.0 * math.log10(max(float(ms), 1e-20))


def momentary_max(x: np.ndarray, rate: int = RATE) -> float:
    """A one-shot's loudness, LUFS: its loudest K-weighted block, the block as long as the sound
    itself (onset to tail) between 0.1 and 0.4 s (BS.1770's momentary window). Short sounds get a
    short window, so a 50 ms slap and a 400 ms thump can be matched without the slap's level being
    pinned by its peak; past 0.4 s it is plain momentary loudness."""
    if not len(x) or not np.any(x):
        return -120.0
    e = envelope(x, rate)
    act = np.nonzero(e >= e.max() * from_db(SILENCE_DB))[0]
    win = min(0.4, max(0.1, (act[-1] - act[0]) / rate))
    return _lufs(_blocks(x, rate, win, win / 4).max())


def integrated(x: np.ndarray, rate: int = RATE) -> float:
    """BS.1770 gated integrated loudness, LUFS: a loop's."""
    b = _blocks(x, rate)
    b = b[np.array([_lufs(v) for v in b]) > -70.0]
    if not len(b):
        return -120.0
    rel = _lufs(b.mean()) - 10.0
    b = b[np.array([_lufs(v) for v in b]) > rel]
    return _lufs(b.mean()) if len(b) else -120.0


# ---------------------------------------------------------------- envelope

def envelope(x: np.ndarray, rate: int = RATE, ms: float = 5.0) -> np.ndarray:
    """RMS over a sliding `ms` window, one value per sample."""
    n = max(int(rate * ms / 1000.0), 1)
    c = np.concatenate([[0.0], np.cumsum(x.astype(np.float64) ** 2)])
    e = np.empty(len(x))
    half = n // 2
    i0 = np.clip(np.arange(len(x)) - half, 0, len(x))
    i1 = np.clip(np.arange(len(x)) - half + n, 0, len(x))
    e[:] = np.sqrt((c[i1] - c[i0]) / np.maximum(i1 - i0, 1))
    return e


@dataclass
class Shape:
    onset: float        # s, first above ONSET_DB of the peak
    end: float          # s, last above SILENCE_DB
    peak_t: float       # s, the envelope's maximum
    attack_ms: float    # onset to first within 6 dB of the peak (6, not 3: a run of strikes that sum up later still reads as its first)
    decay: float        # peak to the last time above -30 dB
    length: float       # onset to end
    peak_db: float      # sample peak, dBFS
    loud_m: float       # momentary max, LUFS
    loud_i: float       # integrated, LUFS

    def attack_class(self) -> str:
        a = self.attack_ms
        return "sharp" if a < 8 else "quick" if a < 30 else "soft" if a < 120 else "swell"


def shape(x: np.ndarray, rate: int = RATE) -> Shape:
    if not len(x) or not np.any(x):
        return Shape(0, 0, 0, 0, 0, 0, -120, -120, -120)
    e = envelope(x, rate)
    top = float(e.max())
    above = lambda d: np.nonzero(e >= top * from_db(d))[0]  # noqa: E731
    on = above(ONSET_DB)
    i_on, i_end = int(on[0]), int(above(SILENCE_DB)[-1])
    i_pk = int(np.argmax(e))
    i_att = int(above(-6.0)[0])
    i_dec = int(above(-30.0)[-1])
    return Shape(onset=i_on / rate, end=i_end / rate, peak_t=i_pk / rate,
                 attack_ms=1000.0 * max(i_att - i_on, 0) / rate, decay=max(i_dec - i_pk, 0) / rate,
                 length=(i_end - i_on) / rate, peak_db=db(float(np.abs(x).max())),
                 loud_m=momentary_max(x, rate), loud_i=integrated(x, rate))


# ---------------------------------------------------------------- edits

def fade(x: np.ndarray, fin: float = 0.0, fout: float = 0.0, rate: int = RATE) -> np.ndarray:
    """Half-cosine fades in and out (s)."""
    x = x.copy()
    for n, sl, rev in ((int(fin * rate), slice(None), False), (int(fout * rate), slice(None), True)):
        n = min(n, len(x))
        if n <= 0:
            continue
        r = 0.5 - 0.5 * np.cos(np.linspace(0.0, math.pi, n))
        if rev:
            x[len(x) - n:] *= r[::-1]
        else:
            x[:n] *= r
    return x


def trim(x: np.ndarray, rate: int = RATE, pre: float = 0.004, post: float = 0.02,
         tail_db: float = SILENCE_DB) -> np.ndarray:
    """Cut to the onset (less `pre`) and the tail's fall below `tail_db` (plus `post`), with short
    fades so neither end clicks."""
    if not len(x) or not np.any(x):
        return x[:0]
    e = envelope(x, rate)
    top = float(e.max())
    i0 = int(np.nonzero(e >= top * from_db(ONSET_DB))[0][0])
    i1 = int(np.nonzero(e >= top * from_db(tail_db))[0][-1])
    a, b = max(i0 - int(pre * rate), 0), min(i1 + int(post * rate), len(x))
    return fade(x[a:b], fin=min(pre, 0.002) if a > 0 else 0.0, fout=min(post, (b - a) / rate / 4), rate=rate)


def split(x: np.ndarray, rate: int = RATE, thresh_db: float = -40.0, gap: float = 0.12,
          min_len: float = 0.04) -> list[np.ndarray]:
    """The sounds in a recording of several: runs above `thresh_db` (of the file's peak envelope)
    joined across gaps shorter than `gap`, each then trimmed; runs shorter than `min_len` dropped."""
    e = envelope(x, rate, ms=10.0)
    on = e >= e.max() * from_db(thresh_db)
    idx = np.nonzero(on)[0]
    if not len(idx):
        return []
    runs, s, prev = [], int(idx[0]), int(idx[0])
    for i in idx[1:]:
        if i - prev > gap * rate:
            runs.append((s, prev))
            s = int(i)
        prev = int(i)
    runs.append((s, prev))
    out = []
    pad = int(gap * rate * 0.5)
    for a, b in runs:
        if (b - a) / rate < min_len:
            continue
        seg = trim(x[max(a - pad, 0):min(b + pad, len(x))], rate)
        if len(seg):
            out.append(seg)
    return out


def limit(x: np.ndarray, ceil: float, max_db: float = 6.0, rate: int = RATE, look: float = 0.0015,
          release: float = 0.06) -> np.ndarray:
    """A look-ahead peak limiter: gain pulled down to keep |x| under `ceil`, by at most `max_db`,
    reached over `look` s ahead of each peak (no clicks), let back up over `release` s. Tames a
    recording's sharpest transient so its body can reach the loudness target."""
    a = np.abs(x)
    need = np.minimum(1.0, ceil / np.maximum(a, 1e-12))
    need = np.maximum(need, from_db(-max_db))
    n = max(int(look * rate), 1)
    # the lowest gain within the look-ahead window, then smoothed: down fast, up slow
    pad = np.concatenate([need, np.ones(n)])
    g = np.lib.stride_tricks.sliding_window_view(pad, n + 1).min(axis=1)[:len(need)]
    k_rel = math.exp(-1.0 / (release * rate))
    out = np.empty_like(g)
    cur = 1.0
    for i, v in enumerate(g):                       # one pass; clips are short
        cur = v if v < cur else v + (cur - v) * k_rel
        out[i] = cur
    return x * signal.lfilter([1.0 / n] * n, [1.0], out) if n > 1 else x * out


def normalise(x: np.ndarray, target: float, mode: str = "one", rate: int = RATE,
              ceiling_db: float = -1.0, max_limit_db: float = 6.0) -> tuple[np.ndarray, float]:
    """Gain to `target` LUFS (momentary max for a one-shot, integrated for a loop), never past a
    sample peak of `ceiling_db`: up to `max_limit_db` of the excess goes to the limiter, the rest
    is taken off the gain (the clip then lands short of its target). Returns the clip and the
    loudness it reached."""
    now = momentary_max(x, rate) if mode == "one" else integrated(x, rate)
    g = from_db(target - now)
    ceil = from_db(ceiling_db)
    y = x * g
    if len(y) and float(np.abs(y).max()) > ceil:
        y = limit(y, ceil, max_db=max_limit_db, rate=rate)
        pk = float(np.abs(y).max())
        if pk > ceil:                       # past what the limiter may take: plain gain for the rest
            y = y * (ceil / pk)
    y = y.astype(np.float32)
    return y, (momentary_max(y, rate) if mode == "one" else integrated(y, rate))


def fit_length(x: np.ndarray, hi: float, rate: int = RATE) -> np.ndarray:
    """Shorten to `hi` s with a fade over the last quarter (never stretches)."""
    n = int(hi * rate)
    if len(x) <= n:
        return x
    return fade(x[:n], fout=hi / 4, rate=rate)


def make_loop(x: np.ndarray, xfade: float = 0.25, rate: int = RATE) -> np.ndarray:
    """A seamless loop: the last `xfade` s crossfaded (equal power) into the head, so the end runs
    on into the start. The loop is `xfade` shorter than the input."""
    n = min(int(xfade * rate), len(x) // 3)
    if n <= 0:
        return x
    body, tail = x[:len(x) - n].copy(), x[len(x) - n:]
    r = np.linspace(0.0, 1.0, n)
    body[:n] = body[:n] * np.sin(0.5 * math.pi * r) + tail * np.cos(0.5 * math.pi * r)
    return body


def silence(seconds: float, rate: int = RATE) -> np.ndarray:
    return np.zeros(int(seconds * rate), dtype=np.float32)
