"""The clip manifest (assets/sounds/clips.json) and the family folders.

A family is assets/sounds/<family>/: <id>_<n>.ogg for each clip id and variant n (from 1), and
credits.json, {file name: {source, author, licence, url, note}} for anything not made here.
`put` is how every clip gets in: trimmed (one-shots), cut to the manifest's longest length,
made seamless (loops), normalised to the manifest's loudness, written as the next free
variant (or a given one), credited."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from sound import audio

ROOT = Path(__file__).resolve().parents[1]
SOUNDS = ROOT / "assets" / "sounds"
MANIFEST = SOUNDS / "clips.json"


@dataclass
class Clip:
    id: str
    group: str
    kind: str                  # "one" | "loop"
    len: tuple[float, float]
    attack: str
    decay: float
    loud: float
    variants: int
    where: str = ""
    note: str = ""
    extra: dict = field(default_factory=dict)

    @property
    def mode(self) -> str:
        return "one" if self.kind == "one" else "loop"


def load() -> dict:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def clips() -> dict[str, Clip]:
    out = {}
    for c in load()["clips"]:
        c = dict(c)
        base = {k: c.pop(k) for k in ("id", "group", "kind", "len", "attack", "decay", "loud", "variants")}
        base["len"] = tuple(base["len"])
        out[base["id"]] = Clip(**base, where=c.pop("where", ""), note=c.pop("note", ""), extra=c)
    return out


def families() -> list[str]:
    return list(load()["families"])


def family_dir(family: str) -> Path:
    return SOUNDS / family


_FILE = re.compile(r"^(?P<id>.+)_(?P<n>\d+)\.(ogg|wav)$")


def files(family: str) -> dict[str, dict[int, Path]]:
    """{clip id: {variant: path}} present in a family's folder."""
    out: dict[str, dict[int, Path]] = {}
    d = family_dir(family)
    if not d.exists():
        return out
    for p in sorted(d.iterdir()):
        m = _FILE.match(p.name)
        if m:
            out.setdefault(m["id"], {})[int(m["n"])] = p
    return out


def credits(family: str) -> dict:
    p = family_dir(family) / "credits.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def _save_credits(family: str, data: dict) -> None:
    p = family_dir(family) / "credits.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(dict(sorted(data.items())), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def prepare(clip: Clip, x: np.ndarray, rate: int = audio.RATE, loop_xfade: float = 0.25) -> tuple[np.ndarray, float]:
    """A raw clip made to the manifest: trimmed, cut to len's top, looped, normalised."""
    if clip.kind == "one":
        x = audio.trim(x, rate)
        x = audio.fit_length(x, clip.len[1], rate)
    else:
        x = x[:int((clip.len[1] + loop_xfade) * rate)]
        x = audio.make_loop(x, loop_xfade, rate)
    return audio.normalise(x, clip.loud, clip.mode, rate)


def put(family: str, clip_id: str, x: np.ndarray, credit: dict | None = None, variant: int | None = None,
        rate: int = audio.RATE, raw: bool = False) -> Path:
    """Write a clip into a family as `variant` (default: the next free one). `raw` skips
    `prepare` (a generator that already made it to measure)."""
    cs = clips()
    if clip_id not in cs:
        raise KeyError(f"no clip {clip_id!r} in {MANIFEST.name}")
    if not raw:
        x, _ = prepare(cs[clip_id], x, rate)
    have = files(family).get(clip_id, {})
    n = variant or next(i for i in range(1, 1000) if i not in have)
    path = family_dir(family) / f"{clip_id}_{n}.ogg"
    for p in have.values():
        if p.name == path.name or (p.stem == path.stem and p != path):
            p.unlink()
    audio.write(path, x, rate)
    cr = credits(family)
    if credit:
        cr[path.name] = credit
    else:
        cr.pop(path.name, None)
    _save_credits(family, cr)
    return path


def check(clip: Clip, x: np.ndarray, rate: int = audio.RATE) -> list[str]:
    """What a file misses of its manifest entry (empty when it fits)."""
    s = audio.shape(x, rate)
    out = []
    lo, hi = clip.len
    if clip.kind == "one" and not lo * 0.8 <= s.length <= hi * 1.05:
        out.append(f"length {s.length:.2f} s (want {lo}-{hi})")
    if clip.kind == "loop" and len(x) / rate < lo * 0.95:
        out.append(f"loop {len(x) / rate:.1f} s (want >= {lo})")
    order = ["sharp", "quick", "soft", "swell"]
    if clip.kind == "one" and abs(order.index(s.attack_class()) - order.index(clip.attack)) > 1:
        out.append(f"attack {s.attack_ms:.0f} ms {s.attack_class()} (want {clip.attack})")
    loud = s.loud_m if clip.kind == "one" else s.loud_i
    if abs(loud - clip.loud) > 2.0:
        out.append(f"loudness {loud:.1f} LUFS (want {clip.loud})")
    if s.peak_db > -0.5:
        out.append(f"peak {s.peak_db:.1f} dBFS")
    return out
