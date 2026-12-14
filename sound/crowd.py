"""The crowd as bebebese (prototype, 2026-12-14): every crowd clip layered from spectator voices, like a
film's walla, in every family.

  .venv-voice\\Scripts\\python.exe scripts\\sound_tool.py crowd [--families f,..] [--only murmur,cheer,..] [--procs 12]

Two steps. ATOMS: per family and kind, a pool of single spectators' utterances (a few syllables from the
spectator bank, else the stand-in's; the kind's effort put on; each its own pitch, 95-240 Hz, and vocal
tract, a formant shift 0.85-1.2, so the one stand-in speaker reads as many people), dressed like the
wrestlers' voices (sound/voices.py dress_shaped: violins for acoustic, horns for cartoon, chip voices,
the voice itself for realistic). Then LAYERS: each clip draws VOICES[tier] of them (bent a little in
pitch, at their own level and onset) into the clip's shape, made to the manifest (trim, length, loop,
loudness). The tiers are just how many people.

Writes runs/sound/crowd_bebe/<family>/<clip>_<n>.ogg (not the families' folders, until picked) and
runs/sound/crowd_bebe/index.html beside the recordings in use.
"""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from . import audio, bebe, formant, manifest, voices
from .audio import RATE

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "runs" / "sound" / "crowd_bebe"
FAMILIES = ["acoustic", "realistic", "cartoon", "chiptune"]
TIERS = ["low", "medium", "high"]
VOICES = {"low": 5, "medium": 14, "high": 34}      # people in a clip (the murmur's talkers: a third of it)
ATOMS = 24                                         # utterances pooled per family and kind

# kind: effort, syllables (min, max), syllable s, held last syllable x, vowels liked, pitch shape
KINDS = {
    "chat":  dict(effort="plain", sylls=(2, 5), syll=0.13, hold=1.0, vowels="AEIOU", shape=(0, 1, -2)),
    "cheer": dict(effort="cheer", sylls=(1, 2), syll=0.16, hold=2.2, vowels="AEO", shape=(1, 3, 1)),
    "gasp":  dict(effort="gasp", sylls=(1, 1), syll=0.22, hold=2.2, vowels="AO", shape=(2, 1, 0)),
    "ooh":   dict(effort="ooh", sylls=(1, 1), syll=0.20, hold=3.5, vowels="OU", shape=(2, 1, -4)),
    "roar":  dict(effort="cheer", sylls=(1, 3), syll=0.18, hold=4.0, vowels="AEO", shape=(1, 4, 0)),
}
ONSETS = ["", "B", "D", "G", "H", "N"]

# clip -> (kind of its voices, how they come in)
CLIPS = {"murmur": "chat", "cheer_tachiai": "cheer", "gasp_edge": "gasp", "ooh_thud": "ooh", "roar_win": "roar"}


# ---------------------------------------------------------------- atoms

def atom(args) -> np.ndarray:
    family, kind, i = args
    k = KINDS[kind]
    rng = np.random.default_rng(bebe.seed_of("crowd", family, kind, i))
    bank, has_effort = voices._bank("spectator", k["effort"])
    n = int(rng.integers(k["sylls"][0], k["sylls"][1] + 1))
    units = [str(rng.choice(ONSETS)) + str(rng.choice(list(k["vowels"]))) for _ in range(n)]
    x = np.zeros(int(0.03 * RATE))
    times = []
    for j, u in enumerate(units):
        s = voices.syllable(bank, u, rng)
        want = int(k["syll"] * rng.uniform(0.8, 1.25) * (k["hold"] * rng.uniform(0.7, 1.2) if j == n - 1 else 1.0) * RATE)
        if want > len(s):
            s = formant.time_stretch(s, want)
        s = audio.fade(s[:want], 0.004, min(0.05, want / RATE / 3), RATE)
        m = min(int(0.015 * RATE), len(s) // 3, len(x))
        t0 = len(x) - m
        r = np.linspace(0, 1, m)
        x[-m:] = x[-m:] * (1 - r) + s[:m] * r
        x = np.concatenate([x, s[m:]])
        times.append((t0 / RATE, len(x) / RATE))
    x = np.concatenate([x, np.zeros(int(0.05 * RATE))])
    semis = 0.0
    if not has_effort:
        x, semis = voices.effort_fx(x, k["effort"], rng)
    x = formant.formant_shift(x, float(rng.uniform(0.85, 1.2)))       # another person's vocal tract
    f0 = float(rng.uniform(95, 240)) * 2 ** (semis / 12)
    shape = tuple(v + rng.uniform(-1, 1) for v in k["shape"])
    curve = voices.shape_curve(len(x), shape)
    if kind in ("ooh", "roar"):
        tt = np.arange(len(x)) / RATE
        curve = curve + 0.3 * np.sin(2 * np.pi * rng.uniform(4.5, 6.5) * tt + rng.uniform(0, 6))
    y = voices.dress_shaped(x, family, "spectator", f0, curve, units, times)
    return (y / (np.abs(y).max() + 1e-9)).astype(np.float32)


def _bend(x: np.ndarray, semis: float) -> np.ndarray:
    """Resampled: pitch and length moved together (a crowd hides it)."""
    k = 2 ** (semis / 12)
    pos = np.arange(0, len(x) - 1, k)
    return np.interp(pos, np.arange(len(x)), x)


# ---------------------------------------------------------------- layers

def layer(pool: dict, clip: str, tier: str, n: int) -> np.ndarray:
    kind = CLIPS[clip]
    rng = np.random.default_rng(bebe.seed_of("crowd", clip, tier, n))
    people = VOICES[tier]
    atoms = pool[kind]
    if clip == "murmur":
        dur = 13.0
        out = np.zeros(int(dur * RATE))
        for _ in range(max(2, people // 3)):         # talkers, each saying something now and then
            t = rng.uniform(-1.0, 1.5)
            while t < dur:
                a = _bend(atoms[int(rng.integers(len(atoms)))], rng.uniform(-2, 2)) * 10 ** (rng.uniform(-12, 0) / 20)
                _add(out, a, t)
                t += len(a) / RATE + rng.uniform(0.3, 2.2)
        return out
    dur = {"cheer_tachiai": 2.8, "gasp_edge": 1.6, "ooh_thud": 1.9, "roar_win": 5.5}[clip]
    out = np.zeros(int(dur * RATE))
    for p in range(people):
        if clip == "gasp_edge":
            t = abs(rng.normal(0, 0.035))                # all at once
        elif clip == "ooh_thud":
            t = abs(rng.normal(0.05, 0.08))
        else:
            t = 0.0 if p < 2 else rng.exponential(0.12)  # the first two at once, then the rest join in
        level = 10 ** (rng.uniform(-10, 0) / 20)
        a = _bend(atoms[int(rng.integers(len(atoms)))], rng.uniform(-2.5, 2.5)) * level
        _add(out, a, t)
        if clip in ("cheer_tachiai", "roar_win"):        # shout again, and again for the win
            again = 1 if clip == "cheer_tachiai" else 3
            tt = t
            for _ in range(again):
                if rng.random() < 0.55:
                    tt += len(a) / RATE * rng.uniform(0.4, 1.0) + rng.uniform(0.05, 0.4)
                    a = _bend(atoms[int(rng.integers(len(atoms)))], rng.uniform(-2.5, 2.5)) * level * rng.uniform(0.5, 0.9)
                    _add(out, a, tt)
    if clip == "roar_win":                               # swells, then dies away over the last seconds
        tt = np.arange(len(out)) / RATE
        out *= np.clip(tt / 0.15, 0, 1) * np.clip(1.25 - tt / 4.4, 0, 1)
    return out


def _add(out: np.ndarray, a: np.ndarray, t: float) -> None:
    i = int(t * RATE)
    if i < 0:
        a, i = a[-i:], 0
    m = min(len(a), len(out) - i)
    if m > 0:
        out[i:i + m] += a[:m]


# ---------------------------------------------------------------- building

def build(families=None, only=None, procs: int = 12) -> Path:
    families = families or FAMILIES
    clips = [c for c in CLIPS if not only or c in only]
    kinds = sorted({CLIPS[c] for c in clips})
    jobs = [(f, k, i) for f in families for k in kinds for i in range(ATOMS)]
    print(f"crowd: {len(jobs)} atoms ({', '.join(kinds)}) in {len(families)} families")
    pools: dict = {f: {k: [] for k in kinds} for f in families}
    with ProcessPoolExecutor(procs) as ex:
        for (f, k, _), y in zip(jobs, ex.map(atom, jobs, chunksize=2)):
            pools[f][k].append(y)
    cs = manifest.clips()
    for f in families:
        d = OUT / f
        d.mkdir(parents=True, exist_ok=True)
        for c in clips:
            for tier in TIERS:
                cid = f"crowd.{c}.{tier}"
                for n in range(1, cs[cid].variants + 1):
                    x, loud = manifest.prepare(cs[cid], layer(pools[f], c, tier, n))
                    audio.write(d / f"{cid}_{n}.ogg", x)
                    miss = manifest.check(cs[cid], x)
                    print(f"  {f}/{cid}_{n}  {loud:.1f} LUFS" + ("  " + "; ".join(miss) if miss else ""))
    return page()


def install(families=None) -> list[str]:
    """The built crowd into the families' folders: every family's old crowd.<clip>.* clips (and the
    untiered ones) moved to runs/sound/crowd_replaced/<family>/ first, then the staged ones put in,
    credited as generated. crowd.knocked (a single spectator's cry) is left alone."""
    import shutil
    families = families or [f for f in FAMILIES if (OUT / f).exists()]
    done = []
    for f in families:
        fam = manifest.family_dir(f)
        keep = ROOT / "runs" / "sound" / "crowd_replaced" / f
        cr = manifest.credits(f)
        for c in CLIPS:
            for old in fam.glob(f"crowd.{c}*.ogg"):
                keep.mkdir(parents=True, exist_ok=True)
                shutil.move(str(old), keep / old.name)
                cr.pop(old.name, None)
        for p in sorted((OUT / f).glob("crowd.*.ogg")):
            shutil.copy2(p, fam / p.name)
            cr[p.name] = {"source": "generated", "by": "sound.crowd", "note": "bebebese crowd, stand-in speaker"}
            done.append(f"{f}/{p.name}")
        manifest._save_credits(f, cr)
    return done


def page() -> Path:
    """index.html: each crowd clip, the bebebese prototype per family beside the recordings in use."""
    fams = [f for f in FAMILIES if (OUT / f).exists()]
    snd = ROOT / "assets" / "sounds"

    def cell(paths):
        return "".join(f'<audio controls preload=none src="{p}"></audio>' for p in paths)

    rows = []
    for c in CLIPS:
        for tier in TIERS:
            cid = f"crowd.{c}.{tier}"
            used = sorted((snd / "realistic").glob(f"{cid}_*.ogg"))
            cells = [cell(["../../../assets/sounds/realistic/" + p.name for p in used])]
            for f in fams:
                cells.append(cell([f"{f}/{p.name}" for p in sorted((OUT / f).glob(f"{cid}_*.ogg"))]))
            rows.append(f"<tr><td><b>{c}</b><br>{tier}</td>" + "".join(f"<td>{x}</td>" for x in cells) + "</tr>")
    html = ("<meta charset=utf-8><title>crowd as bebebese</title><style>body{font:14px sans-serif;margin:2em}"
            "td,th{padding:4px 8px;vertical-align:top;text-align:left}audio{width:170px;display:block;margin:2px 0}"
            "tr:nth-child(even){background:#f3f1f6}</style>"
            "<h2>The crowd as bebebese (prototype)</h2><p>Each clip layered from spectator voices: low "
            f"{VOICES['low']}, medium {VOICES['medium']}, high {VOICES['high']} people (the murmur's talkers a third of that). "
            "All from the stand-in speaker until the spectator sheet is recorded. First column: the recordings "
            "every family plays now (realistic's).</p><table><tr><th>clip</th><th>in use now</th>"
            + "".join(f"<th>{f}</th>" for f in fams) + "</tr>" + "".join(rows) + "</table>")
    p = OUT / "index.html"
    p.write_text(html, encoding="utf-8")
    return p
