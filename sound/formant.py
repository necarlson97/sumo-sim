"""Formants: how vowel-like a sound is, and making it more so.

A vowel is mostly the spectral envelope's first two peaks, F1 and F2. This module measures them
(LPC) and moves envelopes between sounds (cross-synthesis), which is how every family but realistic
gets its bebebese: an instrument or chip carrier wearing a recorded boneme's envelope.

  lpc(frame, order)                 -> a (the all-pole filter)
  formant_track(x)                  -> per frame (F1, F2, energy, voiced)
  vowel_likeness(x, voice)          -> {vowel: 0..1}, nearest first: "how /a/-like is this?"
  envelope_transfer(car, mod, amt)  -> the carrier wearing the modulator's envelope by `amt` (0..1):
                                       "make this more like that". Pitch, noise and timbre's fine
                                       structure stay the carrier's; level follows the modulator.
  vowel_filter(x, vowel, amt)       -> the same with a textbook vowel envelope instead of a recording
  formant_shift(x, k)               -> envelope stretched by k (k < 1: a longer vocal tract, bigger body)
  repitch(x, k)                     -> pitch times k, formants kept (a deep voice that isn't slowed down)
"""
from __future__ import annotations

import numpy as np
from scipy.linalg import solve_toeplitz
from scipy.signal import get_window, lfilter

from .audio import RATE

# textbook formants (Hz), adult male / female / child-ish: Peterson & Barney (1952) averages, rounded
VOWEL_F = {
    "male":   {"A": (730, 1090), "E": (530, 1840), "I": (270, 2290), "O": (570, 840), "U": (300, 870)},
    "female": {"A": (850, 1220), "E": (610, 2330), "I": (310, 2790), "O": (590, 920), "U": (370, 950)},
}
F3 = {"male": 2500, "female": 2900}
VOICE_SET = {"wrestler": "male", "gyoji": "male", "spectator": "male"}

FRAME = 0.032
HOP = 0.008


def _frames(x: np.ndarray, n: int, hop: int) -> np.ndarray:
    pad = np.concatenate([np.zeros(n // 2), x, np.zeros(n)])
    k = 1 + (len(pad) - n) // hop
    idx = np.arange(n)[None, :] + hop * np.arange(k)[:, None]
    return pad[idx]


def lpc(frame: np.ndarray, order: int) -> tuple[np.ndarray, float]:
    """All-pole fit by the autocorrelation method: (a with a[0] = 1, prediction error power)."""
    r = np.correlate(frame, frame, "full")[len(frame) - 1:len(frame) + order]
    if r[0] <= 1e-12:
        a = np.zeros(order + 1); a[0] = 1.0
        return a, 0.0
    r = r.copy(); r[0] *= 1.0001                       # a little white noise: keeps it stable
    coef = solve_toeplitz(r[:order], -r[1:order + 1])
    a = np.concatenate([[1.0], coef])
    return a, float(max(r[0] + np.dot(coef, r[1:order + 1]), 1e-12))


def _order(rate: int) -> int:
    return int(rate / 1000) + 4


def formant_track(x: np.ndarray, rate: int = RATE, fmax: float = 5000.0):
    """Per frame: F1, F2 (Hz; nan when unvoiced or unclear), RMS energy, voiced (bool)."""
    # analyse at 2 * fmax so the poles land on the formants rather than the top octave
    from scipy.signal import resample_poly
    r2 = int(2 * fmax)
    y = resample_poly(x, r2, rate)
    y = lfilter([1.0, -0.63], [1.0], y)               # pre-emphasis (lifts the spectral tilt)
    n, hop = int(FRAME * r2), int(HOP * r2)
    fr = _frames(y, n, hop) * get_window("hamming", n)[None, :]
    order = 12 if r2 <= 10000 else _order(r2)
    energy = np.sqrt((_frames(resample_poly(x, r2, rate), n, hop) ** 2).mean(axis=1))
    zc = (np.abs(np.diff(np.sign(fr), axis=1)) > 0).mean(axis=1)
    loud = energy > energy.max() * 0.05
    voiced = loud & (zc < 0.25)
    F = np.full((len(fr), 2), np.nan)
    from scipy.signal import find_peaks, freqz
    grid = np.linspace(0, fmax, 512)
    for i in np.nonzero(voiced)[0]:
        a, _ = lpc(fr[i], order)
        # the envelope's peaks (roots can split one formant or sit on a harmonic pair)
        _, h = freqz([1.0], a, worN=grid, fs=r2)
        env = 20 * np.log10(np.abs(h) + 1e-12)
        pk, _ = find_peaks(env, prominence=2.0)
        f = grid[pk]
        lo = f[(f > 180) & (f < 1100)]
        if not len(lo):
            continue
        f1 = lo[0]
        lv = env[pk]
        l1 = lv[np.nonzero(f == f1)[0][0]]
        hi = (f > f1 + 250) & (f < 2900) & (lv > l1 - 22)     # a weak far peak isn't F2
        # none: F2 sits merged under F1 (the back rounded vowels' low pair): stood in for by F1
        if hi.any():
            F[i] = (f1, f[hi][0])
        elif f1 < 450:                  # only a low F1 can hide F2 under it
            F[i] = (f1, f1)
    return F[:, 0], F[:, 1], energy, voiced


def mean_formants(x: np.ndarray, rate: int = RATE) -> tuple[float, float]:
    """Median F1, F2 over the loud voiced frames (the edges and dropouts are noisy)."""
    f1, f2, e, v = formant_track(x, rate)
    ok = v & ~np.isnan(f1) & (e > e.max() * 0.3)
    if not ok.any():
        return float("nan"), float("nan")
    m1 = float(np.median(f1[ok]))
    merged = np.abs(f2[ok] - f1[ok]) < 1
    if merged.mean() > 0.5:
        return m1, m1
    return m1, float(np.median(f2[ok][~merged]))


def _bark(f):
    f = np.asarray(f, float)
    return 26.81 * f / (1960 + f) - 0.53


def vowel_likeness(x: np.ndarray, voice: str = "male", rate: int = RATE,
                   refs: dict[str, tuple[float, float]] | None = None) -> dict[str, float]:
    """How like each vowel x is, 0..1, nearest first: the distance in Bark between its median (F1, F2)
    and each vowel's (1 Bark apart ~ 0.6). A merged F2 (reported equal to F1) is compared on F1 and
    the back vowels' F2 being low. `refs`: {vowel: (F1, F2)} measured on a voice's own held vowels
    (`mean_formants`), else the textbook table for `voice`."""
    table = refs or VOWEL_F[VOICE_SET.get(voice, voice)]
    f1, f2 = mean_formants(x, rate)
    if np.isnan(f1):
        return {v: 0.0 for v in table}
    merged = abs(f2 - f1) < 1
    out = {}
    for v, (a, b) in table.items():
        d1 = _bark(f1) - _bark(a)
        d2 = max(_bark(b) - _bark(1100), 0.0) if merged else (_bark(f2) - _bark(b)) * 0.8
        out[v] = float(np.exp(-0.5 * (d1 * d1 + d2 * d2)))
    return dict(sorted(out.items(), key=lambda kv: -kv[1]))


# ----------------------------------------------------------------- envelopes in the STFT

N_FFT = 2048
HOP_S = 256


def _stft(x):
    w = get_window("hann", N_FFT)
    return np.fft.rfft(_frames(x, N_FFT, HOP_S) * w[None, :], axis=1)


def _istft(S, length):
    w = get_window("hann", N_FFT)
    fr = np.fft.irfft(S, n=N_FFT, axis=1) * w[None, :]
    out = np.zeros(len(fr) * HOP_S + N_FFT)
    norm = np.zeros_like(out)
    for i, f in enumerate(fr):
        out[i * HOP_S:i * HOP_S + N_FFT] += f
        norm[i * HOP_S:i * HOP_S + N_FFT] += w * w
    out = out[N_FFT // 2:N_FFT // 2 + length]
    nm = norm[N_FFT // 2:N_FFT // 2 + length]
    return out / np.maximum(nm, 0.5 * nm.max())        # the edges, under one window, not blown up


def _env(S, lifter: int = 140):
    """Smooth log-magnitude envelope per frame by cepstral liftering (keeps the formants, drops
    the harmonics): quefrencies under `lifter` samples (140: 3.2 ms at 44.1 kHz) are kept, enough to
    part F1 from F2, and harmonics stay out while f0 is under ~300 Hz (period > lifter)."""
    mag = np.abs(S)
    top = mag.max(axis=1, keepdims=True) + 1e-9
    logm = np.log(np.maximum(mag, top * 1e-3))         # floored 60 dB down: a pulse's empty bins
                                                       # would drag the envelope into its gaps
    c = np.fft.irfft(logm, axis=1)
    c[:, lifter:-lifter] = 0.0
    return np.fft.rfft(c, axis=1).real


def _fit(a: np.ndarray, n: int) -> np.ndarray:
    if len(a) >= n:
        return a[:n]
    return np.concatenate([a, np.zeros(n - len(a))])


def envelope_transfer(carrier: np.ndarray, modulator: np.ndarray, amount: float = 1.0,
                      rate: int = RATE, lifter: int = 140, level: bool = True,
                      floor_db: float = -60.0) -> np.ndarray:
    """The carrier with its own spectral envelope swapped (by `amount`) for the modulator's, frame by
    frame. The output is the modulator's length (the carrier is looped or cut to it). With `level`
    the loudness follows the modulator's frames (so a syllable's shape carries over)."""
    n = len(modulator)
    if len(carrier) < n:
        carrier = np.tile(carrier, int(np.ceil(n / len(carrier))))
    carrier = carrier[:n]
    C, M = _stft(carrier), _stft(modulator)
    k = min(len(C), len(M))
    C, M = C[:k], M[:k]
    ec, em = _env(C, lifter), _env(M, lifter)
    if level:
        # per-frame level: modulator's energy over the carrier's
        pc = np.log(np.sqrt((np.abs(C) ** 2).mean(axis=1)) + 1e-9)
        pm = np.log(np.sqrt((np.abs(M) ** 2).mean(axis=1)) + 1e-9)
        top = pm.max()
        gate = np.clip((pm - top - floor_db / 20 * np.log(10)) / 2.0, 0, 1)
        ec_mean, em_mean = ec.mean(axis=1, keepdims=True), em.mean(axis=1, keepdims=True)
        shape = (em - em_mean) - (ec - ec_mean)
        gain = (pm - pc)[:, None]
        log_g = amount * np.clip(shape, -5.0, 5.0) + gain     # at most ~43 dB of reshaping
        Y = C * np.exp(log_g) * gate[:, None]
    else:
        Y = C * np.exp(amount * (em - ec))
    return _istft(Y, n)


def textbook_envelope(vowel: str, voice: str = "male", rate: int = RATE, bw=(90, 110, 170)) -> np.ndarray:
    """A log-magnitude envelope (rfft bins of N_FFT) of three resonances at the vowel's formants."""
    table = VOWEL_F[VOICE_SET.get(voice, voice)]
    f1, f2 = table[vowel]
    f = np.fft.rfftfreq(N_FFT, 1 / rate)
    s = np.zeros_like(f, dtype=complex) + 1.0
    z = np.exp(-2j * np.pi * f / rate)
    for fc, b in zip((f1, f2, F3[VOICE_SET.get(voice, voice)]), bw):
        rr = np.exp(-np.pi * b / rate)
        th = 2 * np.pi * fc / rate
        s /= (1 - 2 * rr * np.cos(th) * z + rr * rr * z * z)
    return np.log(np.abs(s) + 1e-9)


def vowel_filter(x: np.ndarray, vowel: str, amount: float = 1.0, voice: str = "male",
                 rate: int = RATE, lifter: int = 140) -> np.ndarray:
    """Push x's envelope toward the textbook vowel's by `amount` (0..1), loudness kept."""
    S = _stft(x)
    ec = _env(S, lifter)
    et = textbook_envelope(vowel, voice, rate)[None, :]
    shape = (et - et.mean()) - (ec - ec.mean(axis=1, keepdims=True))
    Y = S * np.exp(amount * shape)
    y = _istft(Y, len(x))
    rx, ry = np.sqrt((x ** 2).mean()), np.sqrt((y ** 2).mean())
    return y * (rx / max(ry, 1e-9))


def formant_shift(x: np.ndarray, k: float, rate: int = RATE, lifter: int = 140) -> np.ndarray:
    """Envelope's frequency axis scaled by k (0.85: a bigger vocal tract), pitch kept."""
    S = _stft(x)
    e = _env(S, lifter)
    bins = np.arange(e.shape[1])
    src = np.clip(bins / k, 0, e.shape[1] - 1)
    e2 = np.stack([np.interp(src, bins, row) for row in e])
    return _istft(S * np.exp(e2 - e), len(x))


def repitch(x: np.ndarray, k: float, rate: int = RATE, lifter: int = 140) -> np.ndarray:
    """Pitch times k with the same length and formants: a resampled copy (pitch and envelope both
    moved, length kept by stretching in the STFT) wearing the original's envelope again."""
    from scipy.signal import resample
    if abs(k - 1) < 1e-3:
        return x.copy()
    y = resample(x, int(len(x) / k))                  # pitch up by k, k times shorter
    y = time_stretch(y, len(x))
    return envelope_transfer(y, x, 1.0, rate, lifter)


def time_stretch(x: np.ndarray, length: int) -> np.ndarray:
    """Phase-vocoder stretch to `length` samples."""
    S = _stft(x)
    k = len(S)
    n_out = int(np.ceil(length / HOP_S)) + N_FFT // HOP_S
    pos = np.linspace(0, k - 1.001, n_out)
    omega = 2 * np.pi * HOP_S * np.arange(S.shape[1]) / N_FFT
    phase = np.angle(S[0])
    out = np.zeros((n_out, S.shape[1]), complex)
    for i, p in enumerate(pos):
        j = int(p); t = p - j
        mag = (1 - t) * np.abs(S[j]) + t * np.abs(S[min(j + 1, k - 1)])
        out[i] = mag * np.exp(1j * phase)
        dphi = np.angle(S[min(j + 1, k - 1)]) - np.angle(S[j]) - omega
        dphi -= 2 * np.pi * np.round(dphi / (2 * np.pi))
        phase = phase + omega + dphi
    return _istft(out, length)
