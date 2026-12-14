"""Baked voices: every utterance the replay viewer can say, per family and pitch band, with mouth tracks.

  .venv-voice\\Scripts\\python.exe scripts\\sound_tool.py voices bake [--families f,..] [--only utt,..] [--procs N]

Writes assets/sounds/voices/baked/<family>/<voice>/<utterance>_<n>.ogg, where <voice> is a wrestler pitch
band (`w<hz>`: BANDS, 2 semitones apart over interview.py's PITCH_RANGE; the viewer plays the nearest band
and pitch_scales the rest, under a semitone) or `gyoji`; and assets/sounds/voices/baked/index.json:
bands, the gyoji's pitch, each utterance's variants and their mouth tracks ([t, rhubarb shape], the same in
every family and band, since dressing keeps the timing), and each roster wrestler's pitch (interview.py
`pitch_of`, so the interview and the bout speak alike).

An utterance is a RECIPE: boneme units, an effort, syllable length, a pitch shape over it and a level.
Bonemes come from the voice's recorded bank (bonetics.BONEMES/<voice>/<effort>), else its plain bank,
else the stand-in bank (`_standin`, one speaker's vowels with faked onsets, voice_demo.py); an effort the
bank doesn't have is put on by `effort_fx`, and an ending (K / H / N) it doesn't have by `ending_fx`.
"""
from __future__ import annotations

import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from . import audio, bebe, formant
from .audio import RATE
from .bonetics import BONEMES
from .speech import mouth_track, split_unit

ROOT = Path(__file__).resolve().parents[1]
BAKED = ROOT / "assets" / "sounds" / "voices" / "baked"
STANDIN = "_standin"
FAMILIES = ["realistic", "cartoon", "acoustic", "chiptune"]
VARIANTS = {"wrestler": 3, "gyoji": 6}     # the gyoji: one a take (TAKES)

PITCH_LO, PITCH_HI = 80.0, 200.0          # interview.PITCH_RANGE
BANDS = [round(PITCH_LO * 2 ** (k / 6), 1) for k in range(9)]      # 80 .. 201.6, 2 semitones apart
GYOJI_HZ = 230.0                          # high and nasal, like a real gyoji's cry


# units, effort, syllable s, pitch shape (semitones at the start / middle / end), dB, the instrument it plays
# on (wrestler / gyoji role in bebe.INSTRUMENT)
R = dict
WRESTLER = {
    "uh":   R(units=["A"], effort="plain", syll=0.16, shape=(0, 0, -3), db=-3),
    "ug":   R(units=["UK"], effort="strain", syll=0.14, shape=(1, 0, -2), db=-2),
    "eh":   R(units=["E"], effort="plain", syll=0.15, shape=(0, 1, -1), db=-4),
    "oof":  R(units=["OH"], effort="breath", syll=0.18, shape=(2, 0, -4), db=-1),
    "hn":   R(units=["HUN"], effort="strain", syll=0.18, shape=(0, 1, 0), db=-4),
    "hup":  R(units=["HUK"], effort="shout", syll=0.12, shape=(0, 2, 1), db=-2),
    "nngh": R(units=["NUN"], effort="strain", syll=0.55, shape=(-1, 1, 3), db=-3),
    "hah":  R(units=["HAK"], effort="shout", syll=0.2, shape=(2, 3, 0), db=0),
    "haa":  R(units=["HAH"], effort="breath", syll=0.3, shape=(0, 0, -2), db=-8),
    "ow":   R(units=["A", "U"], effort="plain", syll=0.15, shape=(3, 1, -3), db=-2),
    "huff": R(units=["UH"], effort="breath", syll=0.22, shape=(0, 0, -2), db=-10),
}
GYOJI = {
    "hakkeyoi":     R(units=["HA", "GE", "O", "I"], effort="call", syll=0.16, shape=(0, 2, 4), db=0),
    "nokotta":      R(units=["NO", "GO", "DA"], effort="call", syll=0.14, shape=(1, 2, 0), db=-1),
    "yoi_hakkeyoi": R(units=["O", "I", "HA", "GE", "O", "I", "E"], effort="cry", syll=0.17, shape=(0, 1, 3), db=-1),
    "shobu_ari":    R(units=["HO", "BU", "A", "I"], effort="call", syll=0.17, shape=(2, 3, -2), db=0),
    "shobu_atta":   R(units=["HO", "BU", "A", "DA"], effort="call", syll=0.17, shape=(2, 3, -2), db=0),
    "matta":        R(units=["BA", "DA"], effort="call", syll=0.16, shape=(3, 3, 0), db=0),
    "hansoku":      R(units=["HA", "NO", "GU"], effort="call", syll=0.16, shape=(1, 2, -1), db=0),
    "ow":           R(units=["A", "U"], effort="plain", syll=0.15, shape=(3, 1, -3), db=-2),
}


# The gyoji's timing varies a lot from call to call, so each of its utterances has takes, written as
# bebebese text: units by spaces, "~" a held syllable (x1.6, "~~" x2.3), "." a clipped one (x0.75),
# "|" a short breath between (80 ms). Variant n plays take n (each syllable then +-10% more).
TAKES = {
    "nokotta":      ["NO GO DA", "NO~ | GO DA", "NO GO~ DA~", "NO GO DA~~", "NO. GO. DA", "NO~~ GO DA."],
    "hakkeyoi":     ["HA GE O I", "HA. GE~ | O I~", "HA~ | GE. O. I~", "HA GE. O~ I~~", "HA. GE | O I", "HA GE O | I~~"],
    "yoi_hakkeyoi": ["O I HA GE O I E", "O~ I | HA GE O I~ E", "O I~ HA. GE. O I~~ E", "O. I. | HA~ GE O I E~",
                     "O I HA GE~ | O I~ E.", "O~~ I HA GE O. I E~"],
    "shobu_ari":    ["HO BU A I", "HO~ BU | A I~", "HO. BU. A~ I~", "HO BU~ | A. I~~", "HO BU A~~ I", "HO~ | BU A I"],
    "shobu_atta":   ["HO BU A DA", "HO~ BU | A DA~", "HO. BU. A~ DA~", "HO BU~ | A. DA~~", "HO BU A~~ DA", "HO~ | BU A DA"],
    "matta":        ["BA DA", "BA~ DA", "BA. DA~~", "BA | DA~", "BA DA.", "BA~~ DA."],
    "hansoku":      ["HA NO GU", "HA~ NO GU.", "HA NO~ | GU", "HA. NO. GU~~", "HA | NO GU~", "HA~ NO. GU"],
    "ow":           ["A U", "A~ U", "A U~", "A. U~~", "A~~ U.", "A | U"],
}
HOLD = {"~": 1.6, "~~": 2.3, ".": 0.75}
BREATH = 0.08


def parse_take(text: str) -> list[tuple[str, float, float]]:
    """[(unit, length factor, breath after s)] from a take's text."""
    out = []
    for tok in text.split():
        if tok == "|":
            if out:
                u, k, _ = out[-1]
                out[-1] = (u, k, BREATH)
            continue
        mark = tok.lstrip("ABDEGHIKNOU")
        out.append((tok[:len(tok) - len(mark)], HOLD.get(mark, 1.0), 0.0))
    return out


def recipes(role: str) -> dict:
    return WRESTLER if role == "wrestler" else GYOJI


# ---------------------------------------------------------------- building one

def _bank(voice: str, effort: str):
    for v in (voice, STANDIN):
        b = bebe.Bank(v, effort)
        if b.files:
            return b, effort in _efforts(v)
    raise FileNotFoundError(f"no bonemes for {voice} nor {STANDIN} in {BONEMES}")


def _efforts(voice: str) -> set[str]:
    d = BONEMES / voice
    return {p.name for p in d.iterdir() if p.is_dir() and any(p.glob("*.wav"))} if d.exists() else set()


def syllable(bank, unit: str, rng) -> np.ndarray:
    try:
        return audio.trim(bank.get(unit, int(rng.integers(1 << 16))), RATE)
    except KeyError:
        base, end = split_unit(unit)
        return ending_fx(audio.trim(bank.get(base, int(rng.integers(1 << 16))), RATE), end, rng)


def ending_fx(x: np.ndarray, end: str, rng) -> np.ndarray:
    """A syllable's ending put on when the bank has none: K cut short (a catch), H a breath out after it
    (noise wearing the vowel's last envelope), N a hum (its tail low-passed, lips shut)."""
    from scipy.signal import butter, lfilter
    if end == "K":
        n = int(len(x) * 0.6)
        return audio.fade(x[:n], 0.0, 0.006, RATE)
    if end == "H":
        tail = x[-int(0.08 * RATE):]
        noise = rng.normal(0, 0.3, int(0.18 * RATE))
        br = formant.envelope_transfer(noise, np.tile(tail, 3)[:len(noise)], 1.0, level=False)
        br = br / (np.abs(br).max() + 1e-9) * np.abs(x).max() * 0.35 * np.linspace(1, 0, len(br)) ** 1.5
        return np.concatenate([audio.fade(x, 0.0, 0.02, RATE), br])
    if end == "N":
        b, a = butter(2, 350 / (RATE / 2))
        hum = lfilter(b, a, np.tile(x[len(x) // 3:len(x) // 3 + int(0.05 * RATE)], 4)) * 1.8
        hum = hum * np.linspace(1, 0, len(hum)) ** 0.7
        n = min(int(0.02 * RATE), len(hum), len(x))
        out = x.copy()
        out[-n:] = out[-n:] * np.linspace(1, 0, n) + hum[:n] * np.linspace(0, 1, n)
        return np.concatenate([out, hum[n:]])
    return x


def effort_fx(x: np.ndarray, effort: str, rng) -> tuple[np.ndarray, float]:
    """An effort put on a plain take when the bank has none: (audio, semitones to raise it). Shout: brighter
    and pressed; strain: squeezed (soft clip) with a tremble; breath / gasp: mostly air (noise wearing the
    take's envelope); call: bright; cry: a slow vibrato."""
    from scipy.signal import butter, lfilter
    if effort == "shout":
        b, a = butter(1, 1500 / (RATE / 2), "high")
        y = x + 0.8 * lfilter(b, a, x)
        return np.tanh(2.0 * y / (np.abs(y).max() + 1e-9)), 3.0
    if effort == "strain":
        n = np.arange(len(x)) / RATE
        trem = 1 + 0.25 * np.sin(2 * np.pi * 9 * n + rng.uniform(0, 6))
        return np.tanh(3.0 * x / (np.abs(x).max() + 1e-9)) * trem, 1.5
    if effort in ("breath", "gasp"):
        air = formant.envelope_transfer(rng.normal(0, 0.3, len(x)), x, 1.0)
        air *= np.abs(x).max() / (np.abs(air).max() + 1e-9)
        return 0.75 * air + 0.35 * x, -1.0
    if effort in ("call", "cheer"):
        b, a = butter(1, 1200 / (RATE / 2), "high")
        return x + 0.6 * lfilter(b, a, x), 1.0
    if effort in ("cry", "ooh"):
        return x, 0.0
    return x, 0.0


def shape_curve(n: int, shape) -> np.ndarray:
    """Semitones over n samples through (start, middle, end)."""
    s0, s1, s2 = shape
    t = np.linspace(0, 1, n)
    return np.where(t < 0.5, s0 + (s1 - s0) * t * 2, s1 + (s2 - s1) * (t - 0.5) * 2)


def render(role: str, utt: str, variant: int, voice: str, family: str, f0: float) -> tuple[np.ndarray, list]:
    """One utterance variant: (audio at RATE, mouth track [[t, shape], ...])."""
    r = recipes(role)[utt]
    rng = np.random.default_rng(bebe.seed_of(role, utt, variant))
    bank, has_effort = _bank(voice, r["effort"])
    syll = r["syll"] * rng.uniform(0.88, 1.12)
    takes = TAKES.get(utt) if role == "gyoji" else None
    plan = parse_take(takes[(variant - 1) % len(takes)]) if takes else [(u, 1.0, 0.0) for u in r["units"]]
    units = [u for u, _, _ in plan]
    pieces, times = [], []
    for u, k, _ in plan:
        s = syllable(bank, u, rng)
        _, end = split_unit(u)
        want = int(syll * k * (rng.uniform(0.9, 1.1) if takes else 1.0) * RATE)
        if not end and want > len(s):          # held past the take: stretched, pitch kept
            s = formant.time_stretch(s, want)
        keep = want if not end else len(s)
        s = audio.fade(s[:max(keep, int(0.05 * RATE))], 0.0, 0.03, RATE)
        pieces.append(s)
    x = np.zeros(int(0.06 * RATE))
    for s, (_, _, gap) in zip(pieces, plan):
        n = min(int(0.015 * RATE), len(s) // 3, len(x))
        t0 = len(x) - n
        ramp = np.linspace(0, 1, n)
        x[-n:] = x[-n:] * (1 - ramp) + s[:n] * ramp
        x = np.concatenate([x, s[n:]])
        times.append((t0 / RATE, len(x) / RATE))
        if gap:
            x = np.concatenate([x, np.zeros(int(gap * RATE))])
    x = np.concatenate([x, np.zeros(int(0.12 * RATE))])
    semis = 0.0
    if not has_effort:
        x, semis = effort_fx(x, r["effort"], rng)
    pitch = f0 * 2 ** ((semis + rng.uniform(-0.6, 0.6)) / 12)
    if r["effort"] == "cry":
        n = np.arange(len(x)) / RATE
        vib = 0.35 * np.sin(2 * np.pi * 5.5 * n) * np.clip(n / 0.3, 0, 1)
    else:
        vib = 0.0
    curve_semis = shape_curve(len(x), r["shape"]) + vib
    y = dress_shaped(x, family, role, pitch, curve_semis, units, times)
    y = audio.normalise(y, -18.0 + r["db"])[0]
    return y, mouth_track(units, times)


def dress_shaped(x, family, role, f0, curve_semis, units, times):
    """bebe.dress with the utterance's own pitch shape laid over the recording's intonation."""
    if family == "realistic":
        tr = bebe.pitch_track(x)
        med = np.median(tr[tr > 0]) if (tr > 0).any() else f0
        y = formant.repitch(x, f0 / med)
        # the shape: a varying-rate read of the repitched take, wearing its envelope again
        k = 2 ** (curve_semis / 12)
        pos = np.clip(np.cumsum(k) - k[0], 0, len(y) - 2)
        pos = pos * (len(y) - 2) / max(pos[-1], 1)      # same length: rate varies, the total stays
        i = pos.astype(int)
        bent = y[i] * (1 - (pos - i)) + y[i + 1] * (pos - i)
        return formant.envelope_transfer(bent, x, 0.8)
    curve = bebe.contour(x, f0) * 2 ** (curve_semis / 12)
    amt = bebe.AMOUNT[family]
    if family == "chiptune":
        duty = np.full(len(x), 0.5)
        for u, (t0, t1) in zip(units, times):
            v = next((c for c in u if c in bebe.DUTY), "A")
            duty[int(t0 * RATE):int(t1 * RATE)] = bebe.DUTY[v]
        car = bebe.pulse(np.round(curve / 4) * 4, duty)
        from .chip import crush_volume
        return crush_volume(formant.envelope_transfer(car, x, amt), 11025.0, 6)
    note, nf0 = bebe.load_carrier(bebe.INSTRUMENT[family][role])
    return formant.envelope_transfer(bebe.bend(note, nf0, curve), x, amt)


# ---------------------------------------------------------------- baking

def voices() -> list[tuple[str, str, float]]:
    """(role, voice folder, f0) for every voice baked."""
    return [("wrestler", f"w{b:g}", b) for b in BANDS] + [("gyoji", "gyoji", GYOJI_HZ)]


def _job(args):
    role, voice, f0, family, utt, n = args
    out = BAKED / family / voice / f"{utt}_{n}.ogg"
    y, mouth = render(role, utt, n, voice if voice == "gyoji" else "wrestler", family, f0)
    out.parent.mkdir(parents=True, exist_ok=True)
    audio.write(out, y)
    return (role, utt, n, mouth, len(y) / RATE)


def roster_pitches() -> dict[str, float]:
    import sys
    sys.path.insert(0, str(ROOT))
    from sumo import interview
    table = interview.load_personalities()
    out = {}
    for p in sorted((ROOT / "data" / "wrestlers").glob("*.json")):
        w = json.loads(p.read_text(encoding="utf-8"))
        try:
            out[p.stem] = interview.pitch_of(w, table["personalities"][interview.personality_of(w, table)]
                                             if "personalities" in table else table[interview.personality_of(w, table)])
        except Exception as e:      # a file without what the voice needs
            print(f"  {p.stem}: no pitch ({e})")
    return out


def bake(families=None, only=None, procs: int = 8) -> Path:
    families = families or FAMILIES
    jobs = [(role, voice, f0, fam, utt, n)
            for role, voice, f0 in voices() for fam in families
            for utt in recipes(role) if not only or utt in only for n in range(1, VARIANTS[role] + 1)]
    print(f"baking {len(jobs)} utterances ({len(families)} families) with {procs} processes")
    idx_p = BAKED / "index.json"
    idx = json.loads(idx_p.read_text(encoding="utf-8")) if idx_p.exists() else {}
    mouths = idx.get("mouths", {})
    lens = idx.get("lengths", {})
    with ProcessPoolExecutor(procs) as ex:
        for k, (role, utt, n, mouth, length) in enumerate(ex.map(_job, jobs, chunksize=4)):
            key = f"{role}/{utt}_{n}"
            mouths[key] = mouth
            lens[key] = round(max(length, lens.get(key, 0.0)), 3)
            if k % 100 == 0:
                print(f"  {k}/{len(jobs)}")
    idx = {"about": __doc__.split("\n\n")[1].strip() if __doc__ else "",
           "bands": BANDS, "gyoji": GYOJI_HZ, "variants": VARIANTS, "families": FAMILIES,
           "utterances": {"wrestler": list(WRESTLER), "gyoji": list(GYOJI)},
           "mouths": mouths, "lengths": lens, "wrestlers": roster_pitches()}
    BAKED.mkdir(parents=True, exist_ok=True)
    idx_p.write_text(json.dumps(idx, indent=1, ensure_ascii=False), encoding="utf-8")
    return idx_p
