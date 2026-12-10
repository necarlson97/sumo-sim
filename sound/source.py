"""Source a family from Freesound: for each clip in sound/queries.json, search every query
(cached per query in runs/sound/fetch/), cut the hits into candidates, rank them against the
manifest, and put the best as the clip's variants (distinct source files first).

Candidates: a one-shot's are the single sounds in each hit (`audio.split` when the file is longer
than the clip allows, else the trimmed file), at most PIECES_PER_FILE from one file; a loop's is
the middle of each hit long enough, cut to the clip's longest length. Every candidate is kept as
runs/sound/candidates/<family>/<clip>/c<k>.wav with index.json (score, measurements, source,
credit, which variant it became), for the candidates page and `sound_tool.py pick`.

The score (higher better) is what can be measured: length inside the manifest's range, attack in
its class, no clipping, a one-shot that falls quiet (not a sustained noise), a loop that holds
steady, then the search's own ranking and the sound's rating and downloads. Taste is the user's:
the page plays every candidate and `pick` swaps one in."""

from __future__ import annotations

import json
import math
import time
from pathlib import Path

import numpy as np

from sound import audio, freesound, manifest

QUERIES = Path(__file__).resolve().parent / "queries.json"
CANDS = manifest.ROOT / "runs" / "sound" / "candidates"
PIECES_PER_FILE = 6
ORDER = ["sharp", "quick", "soft", "swell"]
LOOP_XFADE = 0.25


def queries(family: str) -> dict[str, list[str]]:
    return json.loads(QUERIES.read_text(encoding="utf-8")).get(family, {})


def _search(query: str, n: int, min_dur: float, max_dur: float, refresh: bool) -> Path:
    """The query's fetch folder, searched once (refresh to search again)."""
    out = freesound.FETCH / freesound.slug(query)
    meta = out / "meta.json"
    if meta.exists() and not refresh:
        have = [v for v in json.loads(meta.read_text(encoding="utf-8")).values() if v.get("query") == query]
        if have:
            return out
    print(f"  search: {query!r}")
    freesound.fetch(query, n, licences=("cc0", "by"), min_dur=min_dur, max_dur=max_dur)
    time.sleep(1.0)                      # the API allows 60 a minute
    return out


def _hits(folder: Path, query: str) -> list[tuple[Path, dict, int]]:
    """(file, credit, rank in its search) for the query's hits."""
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    out = []
    for rank, (name, cr) in enumerate((k, v) for k, v in meta.items() if v.get("query") == query):
        p = folder / name
        if p.exists():
            out.append((p, cr, rank))
    return out


def _popularity(cr: dict, rank: int) -> float:
    return 0.05 * max(0, 10 - rank) + 0.1 * math.log10(1 + float(cr.get("num_downloads", 0) or 0))


def _score_one(clip: manifest.Clip, x: np.ndarray) -> tuple[float, audio.Shape, list[str]]:
    s = audio.shape(x)
    lo, hi = clip.len
    why = []
    sc = 0.0
    if s.length < lo:
        sc -= 2.0 * math.log(lo / max(s.length, 1e-3)); why.append("short")
    elif s.length > hi:
        sc -= 1.0 * math.log(s.length / hi); why.append("long")
    d = abs(ORDER.index(s.attack_class()) - ORDER.index(clip.attack))
    sc -= 0.7 * d
    if d:
        why.append(f"attack {s.attack_class()}")
    if np.count_nonzero(np.abs(x) > 0.995) > 5:
        sc -= 1.0; why.append("clipped")
    e = audio.envelope(x, ms=10.0)
    if len(e) and np.percentile(e, 20) > e.max() * audio.from_db(-24):
        sc -= 0.6; why.append("never quiet")       # a bed of noise under it, or not a single hit
    return sc, s, why


def _score_loop(clip: manifest.Clip, x: np.ndarray) -> tuple[float, audio.Shape, list[str]]:
    s = audio.shape(x)
    why = []
    sc = 0.0
    if len(x) / audio.RATE < clip.len[0]:
        sc -= 2.0; why.append("short")
    blocks = [audio.integrated(x[i:i + audio.RATE]) for i in range(0, len(x) - audio.RATE, audio.RATE)]
    blocks = [b for b in blocks if b > -90]
    if len(blocks) > 2:
        sd = float(np.std(blocks))
        sc -= sd / 4.0
        if sd > 4:
            why.append(f"unsteady {sd:.0f} dB")
    if np.count_nonzero(np.abs(x) > 0.995) > 5:
        sc -= 1.0; why.append("clipped")
    return sc, s, why


def candidates(clip: manifest.Clip, qs: list[str], refresh: bool = False) -> list[dict]:
    one = clip.kind == "one"
    n = 12 if one else 6
    min_dur, max_dur = (0.03, max(4.0, clip.len[1] * 6)) if one else (clip.len[0] + 1.0, 180.0)
    out = []
    for q in qs:
        folder = _search(q, n, min_dur, max_dur, refresh)
        for path, cr, rank in _hits(folder, q):
            try:
                x = audio.read(path)
            except Exception as e:      # noqa: BLE001
                print(f"    unreadable {path.name}: {e}")
                continue
            if not len(x) or not np.any(x):
                continue
            if one:
                pieces = audio.split(x) if len(x) / audio.RATE > clip.len[1] * 1.3 else [audio.trim(x)]
                if len(pieces) > PIECES_PER_FILE:
                    pieces = [pieces[i] for i in np.linspace(0, len(pieces) - 1, PIECES_PER_FILE).astype(int)]
            else:
                dur = len(x) / audio.RATE
                margin = min(1.0, dur * 0.1)
                want = min(clip.len[1] + LOOP_XFADE, dur - 2 * margin)
                if want < clip.len[0] * 0.8:
                    continue
                a = int((dur - want) / 2 * audio.RATE)
                pieces = [x[a:a + int(want * audio.RATE)]]
            for i, seg in enumerate(pieces):
                if len(seg) < int(0.02 * audio.RATE):
                    continue
                sc, s, why = (_score_one if one else _score_loop)(clip, seg)
                sc += _popularity(cr, rank)
                out.append({"x": seg, "score": round(sc, 3), "src": path.name, "piece": i + 1, "query": q,
                            "length": round(s.length if one else len(seg) / audio.RATE, 3),
                            "attack_ms": round(s.attack_ms, 1), "why": why,
                            "credit": dict(cr, note=f"piece {i + 1} of {path.name}" if len(pieces) > 1 else "")})
    out.sort(key=lambda c: -c["score"])
    return out


def choose(cands: list[dict], k: int) -> list[int]:
    """Indices of k candidates: best first, one per source file, then a second from a file."""
    picked, used = [], {}
    for limit in (1, 2, 99):
        for i, c in enumerate(cands):
            if len(picked) >= k:
                return picked
            if i in picked or used.get(c["src"], 0) >= limit:
                continue
            picked.append(i)
            used[c["src"]] = used.get(c["src"], 0) + 1
    return picked


def source(family: str, only: set[str] | None = None, redo: bool = False, refresh: bool = False,
           max_cands: int = 40) -> None:
    cs = manifest.clips()
    have = manifest.files(family)
    for cid, qs in queries(family).items():
        if cid not in cs or (only and cid not in only):
            continue
        clip = cs[cid]
        if not redo and len(have.get(cid, {})) >= clip.variants:
            print(f"{cid}: has {clip.variants} variant(s), skipped (--redo to replace)")
            continue
        print(f"{cid}:")
        cands = candidates(clip, qs, refresh)[:max_cands]
        d = CANDS / family / cid
        if d.exists():
            for p in d.glob("c*.wav"):
                p.unlink()
        d.mkdir(parents=True, exist_ok=True)
        chosen = choose(cands, clip.variants)
        for p in have.get(cid, {}).values():
            p.unlink()
        index = []
        for k, c in enumerate(cands, 1):
            audio.write(d / f"c{k}.wav", c["x"])
            var = chosen.index(k - 1) + 1 if (k - 1) in chosen else None
            if var:
                cr = {kk: c["credit"].get(kk) for kk in ("source", "id", "name", "author", "licence", "url", "note") if c["credit"].get(kk)}
                p = manifest.put(family, cid, c["x"], credit=cr, variant=var)
                miss = manifest.check(clip, audio.read(p))
                print(f"  v{var} <- c{k} {c['score']:+.2f} {c['src'][:44]}" + (f"  ({'; '.join(miss)})" if miss else ""))
            index.append({kk: v for kk, v in c.items() if kk != "x"} | {"k": k, "variant": var})
        (d / "index.json").write_text(json.dumps(index, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        if not cands:
            print("  no candidates")


def pick(family: str, cid: str, k: int, variant: int | None = None) -> Path:
    """Put candidate k as a variant (default: the next free one)."""
    d = CANDS / family / cid
    index = json.loads((d / "index.json").read_text(encoding="utf-8"))
    c = next(c for c in index if c["k"] == k)
    cr = {kk: c["credit"].get(kk) for kk in ("source", "id", "name", "author", "licence", "url", "note") if c["credit"].get(kk)}
    p = manifest.put(family, cid, audio.read(d / f"c{k}.wav"), credit=cr, variant=variant)
    for e in index:
        if e["variant"] is not None and variant is not None and e["variant"] == variant:
            e["variant"] = None
    c["variant"] = int(p.stem.rsplit("_", 1)[1])
    (d / "index.json").write_text(json.dumps(index, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return p
