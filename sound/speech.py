"""Bebebese lines (the interview, the announcer without a recording) from bonemes, in every family.

announce/voices.py `BebebeseVoice` lays out the syllables (one per vowel group, its times, a pitch
each) and turns each word into boneme units (`units_of`); this renders them like the replay viewer's
voices (sound/voices.py): each syllable from the voice's bank (else the stand-in's), fitted to its
slot, the line dressed per family through sound/bebe.py at the voice's pitch, its syllables' pitch
moves kept. One WAV per family.

Run in a process with numpy / scipy (`.venv-voice`); the training `.venv` has neither, so
BebebeseVoice hands it a job file: `python -m sound.speech JOB.json` (JOB: {"sylls": [[t0, t1, unit,
pitch_k], ...], "duration", "pitch", "role", "out": {family: wav path}}).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from .bonetics import MOUTH_ON, MOUTH_V

VERSION = 1      # bump when the rendering changes: it's part of every cached take's name

ONSET = {**{c: "B" for c in "bpmfvw"}, **{c: "D" for c in "dtlrszjy"}, **{c: "G" for c in "gkcqx"},
         "h": "H", "n": "N"}
VOWEL = {"a": "A", "e": "E", "i": "I", "y": "I", "o": "O", "u": "U"}
ENDING = {**{c: "K" for c in "kgtdpbcq"}, **{c: "N" for c in "nm"}, **{c: "H" for c in "shfxz"}}


def units_of(word: str) -> list[str]:
    """A word's syllables as boneme units: an onset from the consonant before each vowel group, the
    group's first vowel, and on the last syllable an ending from the word's final consonant.
    "hakkeyoi" -> HA GE O(I)...; "nokotta" -> NO GO DA; "strong" -> DON."""
    w = "".join(c for c in word.lower() if c.isalpha())
    out, i, cons = [], 0, ""
    while i < len(w):
        c = w[i]
        nxt_vowel = i + 1 < len(w) and w[i + 1] in "aeiou"
        if c in "aeiou" or (c == "y" and not nxt_vowel and (cons or i == len(w) - 1)):
            j = i + 1
            # a y before a vowel starts the next syllable ("yoi"), otherwise it's part of the group
            while j < len(w) and (w[j] in "aeiou" or (w[j] == "y" and not (j + 1 < len(w) and w[j + 1] in "aeiou"))):
                j += 1
            on = ONSET.get(cons[-1], "") if cons else ""
            out.append(on + VOWEL[c])
            cons = ""
            i = j
        else:
            cons += c
            i += 1
    if not out:
        return ["E"]
    if len(out) > 1 and w.endswith("e") and not w.endswith(("le", "ee")):
        out.pop()
    if cons and cons[-1] in ENDING:
        out[-1] += ENDING[cons[-1]]
    return out


def render(job: dict) -> None:
    import numpy as np
    from . import audio, voices
    from .audio import RATE
    sylls = job["sylls"]
    n = int(float(job["duration"]) * RATE)
    rng = np.random.default_rng(len(sylls) * 7919 + n)
    bank, _ = voices._bank(job.get("role", "wrestler"), "plain")
    x = np.zeros(n)
    times, units = [], []
    semis = np.zeros(n)
    for t0, t1, unit, k in sylls:
        s = voices.syllable(bank, unit, rng)
        a, b = int(t0 * RATE), min(int(t1 * RATE), n)
        slot = max(b - a, 1)
        _, end = voices.split_unit(unit)
        keep = slot + (int(0.08 * RATE) if end else 0)      # an ending may run on past the slot
        s = audio.fade(s[:keep], 0.004, min(0.03, keep / RATE / 4), RATE)
        e = min(a + len(s), n)
        x[a:e] += s[:e - a]
        semis[a:b] = 12 * np.log2(max(float(k), 1e-3))
        times.append((t0, t1))
        units.append(unit)
    for fam, path in job["out"].items():
        y = voices.dress_shaped(x, fam, job.get("role", "wrestler"), float(job["pitch"]), semis, units, times)
        y = audio.normalise(y, -18.0)[0]
        audio.write(Path(path), y, RATE)


def split_unit(u: str) -> tuple[str, str]:
    """(onset + vowel, ending): "HUK" -> ("HU", "K"), "UH" -> ("U", "H"), "HA" -> ("HA", "")."""
    i = next(k for k, c in enumerate(u) if c in "AEIOU")
    return u[:i + 1], u[i + 1:]


def mouth_track(units: list[str], times) -> list:
    """[[t, rhubarb shape]]: the onset's shape 40 ms, the vowel's, a hum's mbp at the end, x (rest) after."""
    out = []
    for k, (u, (t0, t1)) in enumerate(zip(units, times)):
        nxt = times[k + 1][0] if k + 1 < len(times) else None
        rest = nxt is None or nxt - t1 > 0.03          # a joined syllable runs on into the next
        t1 = t1 if rest else nxt
        base, end = split_unit(u)
        on = base[0] if len(base) > 1 else "-"
        m = MOUTH_ON.get(on)
        if m:
            out.append([round(t0, 3), m])
        out.append([round(t0 + (0.04 if m else 0.0), 3), MOUTH_V[base[-1]]])
        if end == "N":
            out.append([round(t1 - 0.12, 3), "mbp"])
        elif end == "H" and on != "H":
            out.append([round(t1 - 0.12, 3), "e"])
        if rest:
            out.append([round(t1, 3), "x"])
    clean = []
    for t, s in sorted(out, key=lambda a: a[0]):
        if clean and abs(clean[-1][0] - t) < 1e-4:
            clean[-1] = [t, s]
        elif not clean or clean[-1][1] != s:
            clean.append([t, s])
    return clean


if __name__ == "__main__":
    render(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")))
