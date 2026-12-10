"""The bonetic set: the bebebese's crude stand-in for phonemes ("bonemes"), and the recording sheets.

Every in-world voice (wrestlers, the gyoji, spectators) speaks bebebese built from these and nothing
else, in every family: realistic plays a recorded person's bonemes, the others stamp those recordings'
formants onto an instrument (`sound/formant.py`) or a chip voice. No human words are ever played in the
world; the gyoji's calls are bebebese too ("Hakkeyoi" is HA GE O I).

A syllable is ONSET + VOWEL (+ ENDING):

  vowels   A E I O U         mouths ai, e, e, o, wq
  onsets   - B D G H N       a hard glottal start, lips, tongue, back of the tongue, breath, nose
                             mouths: -/H the vowel's, B mbp, D l, G the vowel's (tween first), N mbp
  endings  - K H N           open, clipped (a catch in the throat), a breath tail, a hum

Each voice records them in its efforts (how hard or how it is said): see EFFORTS. The sheet is read
row by row, one item a beat with a clear gap (~0.6 s) between items and a longer one (~2 s) between
rows, a file per section (effort), so `split_section` can cut it by its silences and check each
row's count.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
SHEETS = ROOT / "docs" / "voice_sheets"
RECORDINGS = ROOT / "assets" / "sounds" / "voices" / "recordings"
BONEMES = ROOT / "assets" / "sounds" / "voices" / "bonemes"

VOWELS = ["A", "E", "I", "O", "U"]
ONSETS = ["-", "B", "D", "G", "H", "N"]
ENDINGS = ["-", "K", "H", "N"]

# how a reader says each piece (English-ish spellings on the sheet)
SAY_V = {"A": "ah", "E": "eh", "I": "ee", "O": "oh", "U": "oo"}
SAY_ON = {"-": "", "B": "b", "D": "d", "G": "g", "H": "h", "N": "n"}
SAY_END = {"-": "", "K": "!", "H": "-hh", "N": "n"}

MOUTH_V = {"A": "ai", "E": "e", "I": "e", "O": "o", "U": "wq"}
MOUTH_ON = {"-": None, "B": "mbp", "D": "l", "G": "tween", "H": None, "N": "mbp"}

VOICES = ["wrestler", "gyoji", "spectator"]

# effort: (what it sounds like, how much of the set is recorded in it)
EFFORTS = {
    "wrestler": {
        "plain":  ("speaking voice: deep, relaxed, from the chest (interviews, asides)", "full"),
        "strain": ("pressed and tight, as if pushing a car: low, through the teeth (nngh, hn, ug)", "core"),
        "shout":  ("the tachiai's kiai: loud, short, forceful (hah!, hup!)", "core"),
        "breath": ("breathy, half-whispered, out of breath (huff, haa, oof)", "core"),
    },
    "gyoji": {
        "plain":  ("speaking voice: high, nasal, clear", "full"),
        "call":   ("the sharp call: high, bright, clipped, carried to the back rows (no-GO-da!)", "core"),
        "cry":    ("the long wavering cry, held and rising (ha-ge-o-iii)", "core"),
    },
    "spectator": {
        "plain":  ("chatter, a neighbour talking: ordinary, a bit quick", "full"),
        "cheer":  ("shouting a cheer, open and loud", "core"),
        "gasp":   ("a gasp: breathed IN on the vowel, short", "vowels"),
        "ooh":    ("an impressed ooh / aah: held, sliding down at the end", "vowels"),
    },
}

# connected strings, recorded plain in each voice, to hear the joins and to test synthesis against
STRINGS = {
    "wrestler": [["HA", "GE", "O", "I"], ["BA", "DO", "GE", "NU"], ["U", "GU", "K"], ["NA", "BI", "DA"]],
    "gyoji": [["HA", "GE", "O", "I"], ["NO", "GO", "DA"], ["NO", "GO", "DA", "NO", "GO", "DA"],
              ["HO", "BU", "A", "DA"], ["BA", "DA"], ["I", "HA", "GE", "O", "I", "E"]],
    "spectator": [["BA", "NE", "DO", "GI"], ["HA", "NA", "BO"], ["O", "GE", "DA", "NI"]],
}


@dataclass(frozen=True)
class Item:
    unit: str        # boneme id: onset+vowel+ending, "-" dropped: "BA", "A", "AK", "HUH", "A~" (held), "A>" (pitch)
    say: str         # what the sheet shows
    take: int = 1


def unit_id(onset: str, vowel: str, ending: str = "-") -> str:
    return (onset if onset != "-" else "") + vowel + (ending if ending != "-" else "")


def say(onset: str, vowel: str, ending: str = "-") -> str:
    return SAY_ON[onset] + SAY_V[vowel] + SAY_END[ending]


def rows(voice: str, effort: str) -> list[tuple[str, list[Item]]]:
    """The sheet's rows for one effort: (heading, items)."""
    part = EFFORTS[voice][effort][1]
    out: list[tuple[str, list[Item]]] = []
    held = [Item(v + "~", SAY_V[v] + " (held 2 s, steady)") for v in VOWELS]
    out.append(("vowels, held steady", held))
    if part == "vowels":
        out.append(("vowels, short", [Item(v, SAY_V[v]) for v in VOWELS]))
        out.append(("vowels, short (second take)", [Item(v, SAY_V[v], 2) for v in VOWELS]))
        return out
    if part == "full":
        out.append(("vowels held, LOW in your range", [Item(v + "_", SAY_V[v] + " (low)") for v in VOWELS]))
        out.append(("vowels held, HIGH in your range", [Item(v + "^", SAY_V[v] + " (high)") for v in VOWELS]))
    takes = 2 if part == "full" else 1
    for t in range(1, takes + 1):
        for o in ONSETS:
            label = "bare vowel, hard start" if o == "-" else f"{o}- syllables"
            out.append((label + (f" (take {t})" if takes > 1 else ""),
                        [Item(unit_id(o, v), say(o, v), t) for v in VOWELS]))
    for e in ENDINGS[1:]:
        what = {"K": "clipped short with a catch", "H": "with a breath out after", "N": "ending in a hum"}[e]
        out.append((f"endings: {what}", [Item(unit_id("-", v, e), say("-", v, e)) for v in VOWELS]))
    return out


def string_rows(voice: str) -> list[tuple[str, list[Item]]]:
    out = []
    for s in STRINGS[voice]:
        text = "-".join(s)
        sayit = "-".join(_say_unit(u) for u in s)
        out.append((f"string {text} (connected, one breath)", [Item("+" + text, sayit)]))
    return out


def _say_unit(u: str) -> str:
    on = u[0] if u[0] in "BDGHN" and len(u) > 1 else "-"
    rest = u[1:] if on != "-" else u
    v, end = rest[0], (rest[1] if len(rest) > 1 else "-")
    if v not in SAY_V:                 # a bare ending ("K"): the catch alone
        return "(catch)"
    return say(on, v, end)


def sheet(voice: str) -> list[tuple[str, str, list[tuple[str, list[Item]]]]]:
    """[(effort, description, rows)], strings last (said plain)."""
    out = [(e, d[0], rows(voice, e)) for e, d in EFFORTS[voice].items()]
    out.append(("strings", "connected strings in the plain voice: the joins between syllables",
                string_rows(voice)))
    return out


def sheet_markdown(voice: str) -> str:
    sec = sheet(voice)
    n_items = sum(len(it) for _, _, rs in sec for _, it in rs)
    n_rows = sum(len(rs) for _, _, rs in sec)
    lines = [f"# Bebebese recording sheet: {voice}", "",
             f"{n_items} items in {n_rows} rows (about {round(n_items * 1.4 / 60 + n_rows * 2 / 60)} min).",
             "",
             "How to read it:",
             "",
             "- Mono WAV, 44.1 or 48 kHz, close mic (~20 cm), a quiet dry room, one input level for every",
             "  file of this voice (set it on the loudest section first, so nothing clips).",
             "- Start each file with **3 s of silence** (room tone).",
             "- Each row left to right, **one item a beat with a clear gap (~0.6 s)** between them.",
             "- **About 2 s of silence between rows.** Each section (## heading) is its own file; if you",
             "  flub a row, just record that section again.",
             "- Keep the pitch level within an effort (no question or statement intonation), except where",
             "  the row says low / high. Pitch is set again at synthesis; what matters is the vowel colour.",
             "- `!` is a vowel cut short with a catch in the throat, `-hh` a breath out after it,",
             "  `n` a hum at the end (lips open). `oo` as in *food*, `ee` as in *feet*, `ah` as in *father*.",
             "",
             f"Save each section as `assets/sounds/voices/recordings/{voice}/<section>.wav`",
             "(`plain.wav`, ...), then check and cut them (it says which rows it couldn't match):",
             "",
             "```powershell",
             f".venv-voice\\Scripts\\python.exe scripts\\sound_tool.py bonemes split {voice}",
             "```", ""]
    for effort, desc, rs in sec:
        lines += [f"## {effort}", "", f"*{desc}*  →  `{voice}/{effort}.wav`", ""]
        for heading, items in rs:
            lines.append(f"- **{heading}:** " + " · ".join(f"`{i.say}`" for i in items))
        lines.append("")
    return "\n".join(lines)


def write_sheets() -> list[Path]:
    SHEETS.mkdir(parents=True, exist_ok=True)
    out = []
    for v in VOICES:
        p = SHEETS / f"{v}.md"
        p.write_text(sheet_markdown(v), encoding="utf-8")
        out.append(p)
    return out


# ------------------------------------------------------------------ splitting a recording

ITEM_GAP = 0.3     # s of silence that ends an item (a stop's closure inside one is shorter)
ROW_GAP = 1.2      # s that ends a row


def section_file(voice: str, effort: str) -> Path:
    return RECORDINGS / voice / f"{effort}.wav"


def _runs(x: np.ndarray, rate: int, thresh_db: float = -38.0) -> list[tuple[int, int]]:
    from . import audio
    e = audio.envelope(x, rate, ms=10.0)
    floor = np.percentile(e, 10)
    level = max(e.max() * audio.from_db(thresh_db), floor * 4)
    idx = np.nonzero(e >= level)[0]
    if not len(idx):
        return []
    runs, s, prev = [], int(idx[0]), int(idx[0])
    for i in idx[1:]:
        if i - prev > ITEM_GAP * rate:
            runs.append((s, prev))
            s = int(i)
        prev = int(i)
    runs.append((s, prev))
    return [(a, b) for a, b in runs if (b - a) / rate >= 0.05]


def split_section(voice: str, effort: str, path: Path | None = None, dry: bool = False) -> dict:
    """Cut one section's recording into a file per item: BONEMES/<voice>/<effort>/<unit>_<take>.wav.

    Rows are told apart by their long gaps and matched to the sheet in order; a row whose count is off
    is reported and skipped (re-record the section to fix it). Returns a report."""
    from . import audio
    path = Path(path) if path else section_file(voice, effort)
    want = dict((e, rs) for e, _, rs in sheet(voice))[effort]
    x = audio.read(path)
    rate = audio.RATE
    spoken: list[list[tuple[int, int]]] = []
    for r in _runs(x, rate):
        if spoken and (r[0] - spoken[-1][-1][1]) / rate <= ROW_GAP:
            spoken[-1].append(r)
        else:
            spoken.append([r])
    rep = {"voice": voice, "effort": effort, "file": str(path), "rows_heard": len(spoken),
           "rows_wanted": len(want), "written": 0, "bad": []}
    if len(spoken) != len(want):
        rep["bad"].append(f"heard {len(spoken)} rows, want {len(want)}: "
                          + ", ".join(str(len(r)) for r in spoken) + " items per row heard")
    pad = int(0.04 * rate)
    out = BONEMES / voice / effort
    for k, ((heading, items), runs_k) in enumerate(zip(want, spoken)):
        if len(runs_k) != len(items):
            rep["bad"].append(f"row {k + 1} ({heading}): heard {len(runs_k)}, want {len(items)} "
                              f"(at {runs_k[0][0] / rate:.1f} s)")
            continue
        for (a, b), it in zip(runs_k, items):
            seg = audio.fade(x[max(a - pad, 0):min(b + pad, len(x))], 0.005, 0.02, rate)
            if not dry:
                out.mkdir(parents=True, exist_ok=True)
                audio.write(out / f"{fname(it.unit)}_{it.take}.wav", seg, rate)
            rep["written"] += 1
    if not dry:
        out.mkdir(parents=True, exist_ok=True)
        (out / "split.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
    return rep


def fname(unit: str) -> str:
    """A unit id as a file name: A~ A_held, A_ A_low, A^ A_high, +HA-GE HA-GE (strings folder-free)."""
    for mark, word in (("~", "_held"), ("^", "_high")):
        if unit.endswith(mark):
            return unit[:-1] + word
    if unit.endswith("_"):
        return unit[:-1] + "_low"
    return unit.lstrip("+")


def mouths(units: list[str], times: list[tuple[float, float]]) -> list[tuple[float, str]]:
    """A mouth track for a syllable string: the onset's shape for 40 ms, then the vowel's, rest after."""
    out: list[tuple[float, str]] = [(0.0, "x")]
    for u, (t0, t1) in zip(units, times):
        on = u[0] if len(u) > 1 and u[0] in "BDGHN" else "-"
        v = (u[1:] if on != "-" else u)[:1]
        m = MOUTH_ON[on]
        if m:
            out.append((t0, m))
        out.append((t0 + (0.04 if m else 0.0), MOUTH_V.get(v, "e")))
        if u[-1:] == "N":
            out.append((t1 - 0.05, "mbp"))
        out.append((t1, "x"))
    return out
