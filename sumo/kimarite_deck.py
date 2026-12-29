"""The kimarite deck's index: which bout endings have been seen, in which replays.

The deck (godot_viewer/kimarite_deck.gd, res://kimarite_deck.tscn) shows every ending
data/bout_endings.json can name (the kimarite, the hiwaza, hansoku and the two draws) as a
card, coloured once some replay or honbasho bout ended that way. Reading ~40,000 replays
takes minutes, so this keeps a cache and the deck only reads what it writes:

  runs/kimarite_deck/cache.json   per file: [mtime, size, entry or None]; a file is opened
                                  again only when its mtime or size changes
  runs/kimarite_deck/index.json   the decks (below), for the viewer

An entry is one finished bout or episode: its ending, who won and lost, and what kind it
was. Only a replay's first line is read (sumo/measure.py's head: meta, result, the
wrestlers' names); replays from before the head line are skipped (scripts/measure_replays.py
gives them one). Honbasho bouts also come from data/honbasho/basho_NNN.json, so a bout
fought without a replay still counts; one with a replay is counted once.

  * a bout (meta "east" / "west": honbasho, bout tails, showcases): meta "kimarite", or
    "how" time / hikiwake -> hikiwake, both -> dotai; meta "winner" 0 / 1 (east / west)
  * a training episode (a stage's): result "kimarite" (a drill names it when B lost), the
    winner A unless result "loss"; B is the stage's prop (greys in the viewer) but in
    self-play ("sumo")

The decks, each ending id -> {"n", "first", "last"} (first / last: the earliest and latest
entry by when it happened: a file's mtime, a basho file's for its bouts without a replay):
  all       every entry
  canon     both sides roster wrestlers (data/wrestlers/, prior ones too)
  honbasho  honbasho bouts (meta basho / day, or the basho files)
  wrestlers id -> the endings that wrestler won by; "lost" id -> those they lost to
"""
from __future__ import annotations

import glob
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "runs", "kimarite_deck")
SCAN = ("replays", "runs")
SKIP_DIRS = {"kimarite_deck", "__pycache__", "checkpoints"}
HEAD_PREFIX = b'{"head":'
RULINGS = ("hikiwake", "dotai", "hansoku")
CACHE_V = 1


def endings() -> set[str]:
    with open(os.path.join(ROOT, "data", "kimarite.json"), encoding="utf-8") as fh:
        ids = {k["id"] for k in json.load(fh)["kimarite"]}
    return ids | set(RULINGS)


def roster_ids() -> set[str]:
    out = set()
    for pat in ("*.json", os.path.join("prior", "*.json")):
        for f in glob.glob(os.path.join(ROOT, "data", "wrestlers", pat)):
            out.add(os.path.splitext(os.path.basename(f))[0])
    return out


def _head(path: str) -> dict | None:
    """The head line's block, or None (not a replay, or one without a head)."""
    try:
        with open(path, "rb") as fh:
            if fh.read(len(HEAD_PREFIX)) != HEAD_PREFIX:
                return None
            line = fh.readline()
        return json.loads(line.decode("utf-8").rstrip().rstrip(","))
    except (OSError, ValueError, UnicodeDecodeError):
        return None


def entry_of(head: dict) -> dict | None:
    """What a replay's head says about its ending; None if it named none."""
    meta = head.get("meta") or {}
    res = head.get("result") or {}
    names = [str(w.get("name", "")) for w in head.get("wrestlers", [])]
    if len(names) < 2:
        return None
    e = {"t": head.get("t_end")}
    if "east" in meta and "west" in meta:
        how, kim, win = meta.get("how"), meta.get("kimarite"), meta.get("winner")
        if how in ("time", "hikiwake"):
            ending, win = "hikiwake", None
        elif how == "both":
            ending, win = "dotai", None
        elif kim and win in (0, 1):
            ending = kim
        else:
            return None
        e.update(kind="honbasho" if "basho" in meta and "day" in meta else "bout",
                 names=[str(meta["east"]), str(meta["west"])])
        for k in ("basho", "day", "index"):
            if k in meta:
                e[k] = meta[k]
    else:
        kim = res.get("kimarite")
        if not kim:
            return None
        win = 1 if res.get("loss") and not res.get("win") else 0
        ending = kim
        stage = head.get("stage") or meta.get("stage")
        e.update(kind="training", stage=stage, names=names[:2])
        if stage != "sumo":
            e["prop"] = 1              # B: the stage's prop, drawn in greys
        body = meta.get("body")
        if isinstance(body, dict) and body.get("size_t") and body.get("prefix"):
            e["size_t"] = {str(body["prefix"]): body["size_t"]}
    e["ending"] = str(ending)
    e["winner"] = win                  # 0 / 1: names' index; None for a draw
    return e


def _scan_files() -> dict[str, tuple[float, int]]:
    out = {}
    stack = [os.path.join(ROOT, d) for d in SCAN]
    while stack:
        d = stack.pop()
        try:
            it = os.scandir(d)
        except OSError:
            continue
        with it:
            for de in it:
                if de.is_dir(follow_symlinks=False):
                    if de.name not in SKIP_DIRS:
                        stack.append(de.path)
                elif de.name.endswith(".json"):
                    try:
                        st = de.stat()
                    except OSError:
                        continue
                    if st.st_size > 20_000:     # replays are big; run_info, specs, ... aren't
                        out[os.path.relpath(de.path, ROOT).replace(os.sep, "/")] = (st.st_mtime, st.st_size)
    return out


def _load_cache() -> dict:
    try:
        with open(os.path.join(OUT, "cache.json"), encoding="utf-8") as fh:
            c = json.load(fh)
        return c["files"] if c.get("v") == CACHE_V else {}
    except (OSError, ValueError, KeyError):
        return {}


def update_cache(workers: int = 16, log=print) -> dict:
    """The cache brought up to date with the disk: {path: [mtime, size, entry]}."""
    cache = _load_cache()
    files = _scan_files()
    todo = [p for p, (mt, sz) in files.items()
            if p not in cache or cache[p][0] != mt or cache[p][1] != sz]
    log(f"{len(files)} files, {len(todo)} new or changed")
    t0 = time.time()
    cache = {p: v for p, v in cache.items() if p in files}

    def one(p):
        h = _head(os.path.join(ROOT, p))
        return p, (entry_of(h) if h else None)

    with ThreadPoolExecutor(workers) as ex:
        for i, (p, e) in enumerate(ex.map(one, todo)):
            cache[p] = [files[p][0], files[p][1], e]
            if (i + 1) % 2000 == 0:
                log(f"  {i + 1} / {len(todo)} ({time.time() - t0:.0f} s)")
                _save_cache(cache)
    _save_cache(cache)
    return cache


def _save_cache(cache: dict) -> None:
    os.makedirs(OUT, exist_ok=True)
    tmp = os.path.join(OUT, "cache.json.tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"v": CACHE_V, "files": cache}, fh, separators=(",", ":"))
    os.replace(tmp, os.path.join(OUT, "cache.json"))


def basho_entries() -> list[dict]:
    """Honbasho bouts from the basho result files (bouts fought without a replay count too)."""
    out = []
    for f in sorted(glob.glob(os.path.join(ROOT, "data", "honbasho", "basho_*.json"))):
        try:
            with open(f, encoding="utf-8") as fh:
                r = json.load(fh)
        except (OSError, ValueError):
            continue
        mt = os.path.getmtime(f)
        days = list(r.get("days") or []) + list(r.get("playoff") or [])
        for di, bouts in enumerate(days):
            for i, b in enumerate(bouts):
                how, kim, w = b.get("how"), b.get("kimarite"), b.get("winner")
                if how == "hikiwake":
                    ending, win = "hikiwake", None
                elif kim and w in (b.get("east"), b.get("west")):
                    ending, win = kim, 0 if w == b["east"] else 1
                else:
                    continue           # a lot (decided by drawing lots) names no ending
                out.append({"kind": "honbasho", "ending": str(ending), "winner": win,
                            "names": [b["east"], b["west"]], "basho": r.get("basho"), "day": di + 1, "index": i,
                            "mtime": mt, "path": None})
    return out


def build(cache: dict) -> dict:
    known = endings()
    roster = roster_ids()
    entries = []
    seen_bouts = set()
    for p, (mt, _sz, e) in cache.items():
        if e:
            entries.append({**e, "path": p, "mtime": mt})
            if e.get("kind") == "honbasho":
                seen_bouts.add((e.get("basho"), e.get("day"), e.get("index")))
    for e in basho_entries():
        if (e["basho"], e["day"], e["index"]) not in seen_bouts:
            entries.append(e)
    entries.sort(key=lambda e: e["mtime"])

    decks: dict = {"all": {}, "canon": {}, "honbasho": {}, "wrestlers": {}, "lost": {}}
    unknown: dict[str, int] = {}

    def add(deck: dict, e: dict) -> None:
        c = deck.setdefault(e["ending"], {"n": 0})
        c["n"] += 1
        brief = {k: e[k] for k in ("path", "mtime", "names", "winner", "kind", "stage", "prop", "size_t",
                                   "basho", "day", "index", "t") if e.get(k) is not None}
        c.setdefault("first", brief)
        c["last"] = brief

    for e in entries:
        if e["ending"] not in known:
            unknown[e["ending"]] = unknown.get(e["ending"], 0) + 1
            continue
        add(decks["all"], e)
        names = e["names"]
        if all(n in roster for n in names):
            add(decks["canon"], e)
        if e["kind"] == "honbasho":
            add(decks["honbasho"], e)
        w = e.get("winner")
        for i, n in enumerate(names):
            if n not in roster:
                continue
            if w is None or w == i:
                add(decks["wrestlers"].setdefault(n, {}), e)
            else:
                add(decks["lost"].setdefault(n, {}), e)
    return {"built": time.strftime("%Y-%m-%d %H:%M:%S"), "entries": len(entries),
            "unknown": unknown, "decks": decks}


def write(index: dict) -> str:
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, "index.json")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(index, fh, separators=(",", ":"))
    os.replace(tmp, path)
    return path
