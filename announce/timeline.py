"""Script + takes -> the timeline JSON the Godot director plays.

Everything is resolved here into one "show time" axis, so the director only
looks things up by time (scrubbing, --shot and Movie Maker renders all just
ask "what is true at t?").

Cue timing:
  * Cues between two words fire as the next word starts. Cues after the last
    word of a take fire as that word ends.
  * Clock cues:
        [hold: 2.5]      stop the voice for 2.5 s here (the show goes on)
        [hold: bout]     ... until the playing replay's bout is over (its
                         result time, plus HOLD_TAIL), at its current speed
        [hold: bout+1]   ... and 1 s more
        [hold: popup]    ... until every popup showing (or still to type in a
        [hold: popup+1]  chain) has gone, (and 1 s more); popups after it
                         start a new box rather than joining a chain
        [breath]         a pause of BREATH s of silence (a blank script line
        [breath: 2.5]    is one): the voice waits until that much silence has
                         passed since the last word, so a recording's own
                         pause counts toward it
    A hold sits in the silence after the previous word (at most HOLD_INSET
    in). Cues before it in the same group fire as it starts, cues after it
    as it ends.
  * Replay clock cues (per slot, default "main"):
        [load: name]     replays/<name>.json (or a path), playing from 0 at x1
        [load: name.tscn, k=v, flag]   a Godot scene instead (a "show":
                         godot_viewer/<name>.tscn or a res:// path; plain
                         [load: world_map] finds it too when no replay has
                         that name), with "--k=v" / "--flag" args for it
        [play] [pause] [speed: 0.25] [seek: 3.2] [loop: on|off] [unload]
    A show takes the same clock cues; the director hands it the time
    (announcer_stage.gd, "Shows"). [hold: bout] doesn't wait for shows.
  * [take: file.wav] starts a new take: the words after it are in that audio
    file (relative to the script), so one take can be re-recorded alone.
    [take: bebebese] babbles them instead. Before any [take:], the script's
    own audio (script.wav / .mp3 / ...) is the take, or bebebese without one.

Other cues pass through as events for the director:
    [scene: NAME] [cam: NAME(, SECONDS | , cut)(, seed=K)] [pose: NAME(, SECONDS)]
    ([cam:] on a move marker, one with a "from", cuts to the start and travels
    over the marker's own "time" unless SECONDS is given; see the director.
    seed=K picks another spectator for a crowd camera, that cue alone)
    [look: TARGET] [announcer: MARKER] [info: TEXT] [dyk: TEXT] [title: TEXT]
    [eyes: ART] [arrow: TARGET(, SIDE)(, SECONDS) | off]
    ([arrow:] points an on-screen arrow at TARGET, a node's name (a wrestler
    part, joint, the gyoji, a UI element; see the director's anchors.gd), from
    SIDE (left, right, above, below, above_left, ...; default left), gliding
    there from the last one over SECONDS (default ARROW_TIME))
plus a "line" event per script line (the parser's [line] cue; the announcer
picks a new idle pose on each).

Popups ([info:] [dyk:] [title:]) are also timed here, into "popups" (see
PopupChains): same-kind popups on consecutive script lines chain into one
box, each text waiting for the last to type and hold. The UI only measures
and animates them, with the phase lengths in "popup_timing" (POPUP).

docs/announcer_cheatsheet.md is the writer's reference to all of this (plus
scenes, markers and poses); keep it in step when cues change.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .script import Cue, Script, Word, norm_id
from .voices import REST, ROOT, BebebeseVoice, RecordedVoice, Take, Voice

HOLD_INSET = 0.3          # s after a word's end, at most, that a hold starts
HOLD_TAIL = 0.5           # s past a bout's result before [hold: bout] lets go
BREATH = 1.0              # s of silence a [breath] (blank line) makes, by default
POPUP = {                 # popup timing (s; cps characters a second), shared with announcer_ui.gd
    "slide": 0.35,        # side popups: the disc slides in / out
    "grow": 0.4,          # ... the box grows out of it / shrinks back
    "resize": 0.3,        # a chained box fitting its next text
    "cps": 25.0,          # typing speed
    "hold": 1.0,          # side popups: held after typing
    "title_fade": 0.45,   # title card fade in / out
    "title_hold": 1.5,    # ... held after typing
}
CARD_LINGER = 2.0         # s a subtitle card stays after its last word, at most
CARD_MAX = 90             # chars; longer cards are split near the middle
END_TAIL = 1.5            # s after everything before the show ends
AUDIO_EXTS = (".wav", ".mp3", ".m4a", ".flac", ".ogg", ".aac")

REPLAY_CUES = {"load", "play", "pause", "speed", "seek", "loop", "unload"}
EVENT_CUES = {"scene", "cam", "pose", "look", "announcer", "info", "dyk", "title", "eyes", "line", "arrow"}
ARROW_SIDES = {"left", "right", "above", "below", "above_left", "above_right", "below_left", "below_right"}
ARROW_SIDE_ALIASES = {"up": "above", "top": "above", "over": "above", "down": "below", "bottom": "below",
                      "under": "below", "upper_left": "above_left", "upper_right": "above_right",
                      "lower_left": "below_left", "lower_right": "below_right"}
ARROW_TIME = 0.5
POPUP_CUES = {"info", "dyk", "title"}


@dataclass
class ReplayClock:
    """Piecewise-linear replay time per slot: segments start at show time t."""
    segs: list = field(default_factory=list)
    _ends: dict = field(default_factory=dict)       # file -> bout end (s)

    def state(self) -> dict | None:
        return self.segs[-1] if self.segs else None

    def time_at(self, t: float) -> float:
        s = self.state()
        if not s or not s["file"]:
            return 0.0
        rt = s["at"] + ((t - s["t"]) * s["speed"] if s["playing"] else 0.0)
        return rt

    def push(self, t: float, **change) -> None:
        cur = dict(self.state() or {"file": "", "args": [], "at": 0.0, "speed": 1.0, "playing": False, "loop": False})
        if cur.get("file"):
            cur["at"] = self.time_at(t)
        cur.update(change)
        cur["t"] = round(t, 4)
        if self.segs and abs(self.segs[-1]["t"] - cur["t"]) < 1e-6:
            self.segs[-1] = cur
        else:
            self.segs.append(cur)

    def bout_end(self, path: str) -> float:
        if path not in self._ends:
            data = json.loads(Path(path).read_text())
            res = data.get("result") or {}
            end = res.get("t")
            if end is None:
                end = (len(data.get("frames", [])) - 1) * float(data.get("dt", 0.02))
            self._ends[path] = float(end)
        return self._ends[path]


class PopupChains:
    """When each popup types, and when each box comes and goes.

    chains: [{kind, start, out (last text's hold over), end (gone), segs:
    [{text, resize (box starts fitting this text; the first: start), type0,
    type1 (typing span)}]}]. A popup joins the open chain of its kind when it
    is on the same or the next script row; close() ends every chain."""

    def __init__(self):
        self.chains: list[dict] = []
        self._open: dict[str, dict] = {}

    def add(self, kind: str, text: str, t: float, row: int) -> None:
        title = kind == "title"
        hold = POPUP["title_hold"] if title else POPUP["hold"]
        c = self._open.get(kind)
        if c is not None and row <= c["row"] + 1:
            resize = max(t, c["segs"][-1]["type1"] + hold)
            type0 = resize + POPUP["resize"]
        else:
            c = {"kind": kind, "start": t, "segs": []}
            self._open[kind] = c
            self.chains.append(c)
            resize = t
            type0 = t + (POPUP["title_fade"] if title else POPUP["slide"] + POPUP["grow"])
        type1 = type0 + len(text) / POPUP["cps"]
        c["segs"].append({"text": text, "resize": round(resize, 4), "type0": round(type0, 4),
                          "type1": round(type1, 4)})
        c["row"] = row
        c["out"] = round(type1 + hold, 4)
        c["end"] = round(c["out"] + (POPUP["title_fade"] if title else POPUP["grow"] + POPUP["slide"]), 4)

    def gone_by(self, t: float) -> float:
        """When the last popup up (or due) at t has gone."""
        return max([c["end"] for c in self.chains if c["end"] > t], default=t)

    def close(self) -> None:
        self._open.clear()

    def out(self) -> list[dict]:
        return [{k: v for k, v in c.items() if k != "row"} for c in self.chains]


class Builder:
    def __init__(self, script: Script, script_path: Path, default_voice: Voice | None):
        self.script = script
        self.dir = script_path.parent
        self.cache = self.dir / ".cache"
        self.report: list[str] = []
        self.default_voice = default_voice or self._own_audio(script_path)
        self.events: list[dict] = []
        self.clips: list[dict] = []
        self.mouth: list[tuple[float, str]] = []
        self.word_times: dict[int, tuple[float, float]] = {}   # id(word) -> show times
        self.replays: dict[str, ReplayClock] = {}
        self.popups = PopupChains()

    # -- takes ---------------------------------------------------------
    def _own_audio(self, script_path: Path) -> Voice:
        for ext in AUDIO_EXTS:
            p = script_path.with_suffix(ext)
            if p.exists():
                return RecordedVoice(p)
        self.report.append(f"no audio beside {script_path.name}: using bebebese babble")
        return BebebeseVoice()

    def _voice_for(self, arg: str) -> Voice:
        if arg.strip().lower() == "bebebese":
            return BebebeseVoice()
        p = Path(arg.strip())
        if not p.is_absolute():
            p = self.dir / p
        if not p.exists():
            raise FileNotFoundError(f"take audio not found: {p}")
        return RecordedVoice(p)

    def _split_takes(self) -> list[tuple[Voice, list]]:
        """[(voice, items)], a new take at each [take:] cue."""
        takes = [(self.default_voice, [])]
        for it in self.script.items:
            if isinstance(it, Cue) and it.name == "take":
                takes.append((self._voice_for(it.arg), []))
            else:
                takes[-1][1].append(it)
        if not any(isinstance(i, Word) for i in takes[0][1]) and len(takes) > 1:
            # cues before the first [take:] ride along with it
            first = takes.pop(0)[1]
            takes[0] = (takes[0][0], first + takes[0][1])
        return takes

    # -- build ---------------------------------------------------------
    def build(self) -> dict:
        show = 0.0                 # show time of the current take's audio t = 0
        for voice, items in self._split_takes():
            words = [i for i in items if isinstance(i, Word)]
            take = voice.make([w.text for w in words], self.cache) if words else None
            if take:
                self.report += [f"[{take.audio.name}] {r}" for r in take.report]
            tw = {id(w): take.words[k] for k, w in enumerate(words)} if take else {}
            dur = take.duration if take else 0.0
            clip_from = 0.0
            clip_show = show
            prev_end = None
            group: list[Cue] = []

            def run_group(next_start):
                nonlocal show, clip_from, clip_show
                if not group:
                    return
                holds = [c for c in group if c.name in ("hold", "breath")]
                if not holds:
                    at = show + (next_start if next_start is not None else (prev_end or 0.0))
                    for c in group:
                        self._cue(c, at)
                    group.clear()
                    return
                # the hold point, in take audio time
                if prev_end is None:
                    p = 0.0 if next_start is None else max(0.0, next_start - HOLD_INSET)
                elif next_start is None:
                    p = min(prev_end + HOLD_INSET, dur)
                else:
                    p = prev_end + min(HOLD_INSET, (next_start - prev_end) / 2)
                gap = 0.0 if prev_end is None or next_start is None else next_start - prev_end
                for c in group:
                    at = show + p
                    if c.name not in ("hold", "breath"):
                        self._cue(c, at)
                        continue
                    if c.name == "breath":
                        d = max(0.0, self._breath_len(c) - gap)
                        gap += d      # a second breath in a row adds its whole length
                    else:
                        d = self._hold_len(c, at)
                    if d <= 1e-4:
                        continue
                    if take and p > clip_from:
                        self.clips.append(self._clip(take, clip_show, clip_from, p))
                    self.mouth.append((at, REST))
                    show += d
                    clip_from = p
                    clip_show = show + p
                    self.events.append({"t": round(at, 4), "type": "hold", "kind": c.name, "len": round(d, 4)})
                group.clear()

            for it in items:
                if isinstance(it, Cue):
                    group.append(it)
                    continue
                s, e = tw[id(it)]
                run_group(s)
                self.word_times[id(it)] = (show + s, show + e)
                prev_end = e
            run_group(None)
            if take:
                if dur > clip_from:
                    self.clips.append(self._clip(take, clip_show, clip_from, dur))
                show += dur
        return self._result(show)

    def _clip(self, take: Take, at: float, a: float, b: float) -> dict:
        # mouth shapes inside [a, b), moved to show time
        cur = REST
        for t, s in take.mouth:
            if t <= a:
                cur = s
        self.mouth.append((at, cur))
        for t, s in take.mouth:
            if a < t < b:
                self.mouth.append((at + t - a, s))
        self.mouth.append((at + b - a, REST))
        clip = {"file": str(take.audio.resolve()).replace("\\", "/"),
                "start": round(at, 4), "from": round(a, 4), "to": round(b, 4)}
        if take.families:       # bebebese: a WAV per sound family (--sound-family= picks one)
            clip["files"] = {f: str(Path(p).resolve()).replace("\\", "/") for f, p in take.families.items()}
        return clip

    def _breath_len(self, c: Cue) -> float:
        if not c.arg.strip():
            return BREATH
        try:
            return max(0.0, float(c.arg))
        except ValueError:
            self.report.append(f"line {c.line}: bad breath {c.arg!r}")
            return BREATH

    def _hold_len(self, c: Cue, at: float) -> float:
        arg = c.arg.strip().lower().replace(" ", "")
        if arg.startswith("popup"):
            extra = float(arg[6:]) if arg.startswith("popup+") else 0.0
            gone = self.popups.gone_by(at)
            self.popups.close()
            if gone <= at:
                self.report.append(f"line {c.line}: [hold: popup] with no popup up: no hold")
            return gone - at + extra
        if arg.startswith("bout"):
            extra = float(arg[5:]) if arg.startswith("bout+") else 0.0
            clock = self.replays.get("main")
            st = clock.state() if clock else None
            if not st or not st["file"]:
                self.report.append(f"line {c.line}: [hold: bout] with no replay loaded: no hold")
                return extra
            if st["file"].endswith(".tscn"):
                self.report.append(f"line {c.line}: [hold: bout] on a show (a scene, not a replay): no hold")
                return extra
            if not st["playing"] or st["speed"] <= 0 or st["loop"]:
                self.report.append(f"line {c.line}: [hold: bout] on a paused / looping replay: no hold")
                return extra
            end = clock.bout_end(st["file"]) + HOLD_TAIL
            return max(0.0, (end - clock.time_at(at)) / st["speed"]) + extra
        try:
            return max(0.0, float(arg))
        except ValueError:
            self.report.append(f"line {c.line}: bad hold {c.arg!r}")
            return 0.0

    def _cue(self, c: Cue, t: float) -> None:
        t = round(max(t, 0.0), 4)
        if c.name in REPLAY_CUES:
            self._replay_cue(c, t)
            return
        ev: dict = {"t": t, "type": c.name, "line": c.line}
        o = c.opts()
        if c.name == "scene":
            ev["scene"] = norm_id(c.arg)
        elif c.name == "cam":
            ev["cam"] = norm_id(o[0]) if o else ""
            ev["cut"] = False       # "time" only when given: a move keeps its own
            for x in o[1:]:
                if x.lower() == "cut":
                    ev["cut"] = True
                elif x.lower().replace(" ", "").startswith("seed="):
                    ev["seed"] = int(x.split("=", 1)[1])
                else:
                    ev["time"] = float(x)
        elif c.name == "pose":
            ev["pose"] = norm_id(o[0]) if o else "stand"
            if len(o) > 1:
                ev["for"] = float(o[1])
        elif c.name == "look":
            ev["look"] = norm_id(c.arg)
        elif c.name == "announcer":
            ev["at"] = norm_id(c.arg)
        elif c.name in POPUP_CUES:
            text = _breaks(c.arg)
            ev["text"] = text
            ev["row"] = c.row
            self.popups.add(c.name, text, t, c.row)
        elif c.name == "line":
            ev["posed"] = c.arg == "posed"
            ev["row"] = c.row
        elif c.name == "eyes":
            ev["eyes"] = c.arg.strip()
        elif c.name == "arrow":
            ev["target"] = o[0] if o else "off"
            ev["side"] = "left"
            ev["time"] = ARROW_TIME
            for x in o[1:]:
                k = norm_id(x)
                k = ARROW_SIDE_ALIASES.get(k, k)
                if k in ARROW_SIDES:
                    ev["side"] = k
                    continue
                try:
                    ev["time"] = max(0.0, float(x))
                except ValueError:
                    self.report.append(f"line {c.line}: [arrow:] option {x!r} is neither a side "
                                       f"({', '.join(sorted(ARROW_SIDES))}) nor seconds")
        else:
            self.report.append(f"line {c.line}: unknown cue [{c.name}] (passed through)")
            ev["arg"] = c.arg
        self.events.append(ev)

    def _replay_cue(self, c: Cue, t: float) -> None:
        slot = "main"
        clock = self.replays.setdefault(slot, ReplayClock())
        a = c.arg.strip()
        if c.name == "load":
            o = c.opts()
            show = self._show_path(o[0] if o else "")
            if show:
                args = [f"--{x}" for x in o[1:] if x]
                clock.push(t, file=show, args=args, speed=1.0, playing=True)
                clock.segs[-1]["at"] = 0.0
                return
            p = Path(a)
            if not p.suffix:
                p = p.with_suffix(".json")
            if not p.is_absolute():
                p = (ROOT / "replays" / p) if not (self.dir / p).exists() else self.dir / p
            if not p.exists():
                self.report.append(f"line {c.line}: replay not found: {p}")
            clock.push(t, file=str(p.resolve()).replace("\\", "/"), args=[], speed=1.0, playing=True)
            clock.segs[-1]["at"] = 0.0
        elif c.name == "unload":
            clock.push(t, file="", playing=False)
        elif c.name == "play":
            clock.push(t, playing=True)
        elif c.name == "pause":
            clock.push(t, playing=False)
        elif c.name == "speed":
            clock.push(t, speed=float(a))
        elif c.name == "seek":
            clock.push(t)
            clock.segs[-1]["at"] = float(a)
        elif c.name == "loop":
            clock.push(t, loop=a.lower() not in ("off", "no", "false", "0"))

    def _show_path(self, a: str) -> str:
        """[load:]'s argument as a show's res:// path, or "" if it's a replay."""
        p = Path(a)
        if a.startswith("res://"):
            if not (ROOT / "godot_viewer" / a[6:]).exists():
                self.report.append(f"show not found: {a}")
            return a
        if p.suffix == ".tscn":
            if not (ROOT / "godot_viewer" / p).exists():
                self.report.append(f"show not found: godot_viewer/{p}")
            return "res://" + p.as_posix()
        if p.suffix or p.is_absolute():
            return ""
        replay = (self.dir / p.with_suffix(".json")).exists() or (ROOT / "replays" / p.with_suffix(".json")).exists()
        if not replay and (ROOT / "godot_viewer" / p.with_suffix(".tscn")).exists():
            return "res://" + p.with_suffix(".tscn").as_posix()
        return ""

    # -- output --------------------------------------------------------
    def _result(self, end: float) -> dict:
        cards = self._cards()
        last = max([end] + [e["t"] for e in self.events] + [c["t1"] for c in cards]
                   + [c["end"] for c in self.popups.chains])
        duration = last + END_TAIL
        mouth = sorted(self.mouth, key=lambda m: m[0])
        dedup: list = []
        for t, s in mouth:
            if dedup and abs(dedup[-1][0] - t) < 1e-4:
                dedup[-1] = [round(t, 4), s]
            elif not dedup or dedup[-1][1] != s:
                dedup.append([round(t, 4), s])
        return {
            "version": 1,
            "duration": round(duration, 3),
            "audio": self.clips,
            "cards": cards,
            "mouth": dedup,
            "events": sorted(self.events, key=lambda e: e["t"]),
            "replays": {k: v.segs for k, v in self.replays.items()},
            "popups": self.popups.out(),
            "popup_timing": POPUP,
            "report": self.report,
        }

    def _cards(self) -> list[dict]:
        by_card: dict[int, list[Word]] = {}
        for w in self.script.words:
            by_card.setdefault(w.card, []).append(w)
        chunks: list[tuple[str, list[Word], int]] = []
        for ci, ws in sorted(by_card.items()):
            text = self.script.cards[ci]
            for part in _split_card(text, ws):
                a = part[0].span[0]
                b = part[-1].span[1]
                chunks.append((text[a:b], part, a))
        out = []
        for k, (text, ws, off) in enumerate(chunks):
            words = []
            for w in ws:
                t0, t1 = self.word_times[id(w)]
                words.append([round(t0, 4), round(t1, 4), w.span[0] - off, w.span[1] - off])
            out.append({"t0": words[0][0], "t1": words[-1][1], "text": text, "words": words})
        for k, c in enumerate(out):
            nxt = out[k + 1]["t0"] if k + 1 < len(out) else c["t1"] + CARD_LINGER
            c["until"] = round(min(c["t1"] + CARD_LINGER, max(nxt, c["t1"])), 4)
        return out


def _breaks(text: str) -> str:
    r"""A popup's text with each `\n` as a line break (spaces round it dropped)."""
    return re.sub(r"[ \t]*\\n[ \t]*", "\n", text)


def _split_card(text: str, ws: list[Word]) -> list[list[Word]]:
    if len(ws) < 2 or ws[-1].span[1] - ws[0].span[0] <= CARD_MAX:
        return [ws]
    # break after the word with the best punctuation nearest the middle
    a = ws[0].span[0]
    mid = (ws[-1].span[1] + a) / 2
    best, score = 1, -1e9
    for k in range(1, len(ws)):
        end = ws[k - 1].text[-1:]
        brk = "\n" in text[ws[k - 1].span[1]:ws[k].span[0]]     # the writer's own break
        pri = 6 if brk else 3 if end in ".!?" else 2 if end in ",;:" else 0
        s = pri * 20 - abs(ws[k - 1].span[1] - mid)
        if s > score:
            best, score = k, s
    return _split_card(text, ws[:best]) + _split_card(text, ws[best:])


def build(script: Script, script_path: Path, voice: Voice | None = None) -> dict:
    return Builder(script, script_path, voice).build()
