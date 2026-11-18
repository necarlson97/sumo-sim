"""Parse an announcer script: spoken text with bracketed cues.

    [scene: desktop sumo]
    [cam: close] [pose: hello] Welcome back everyone!
    # a comment line
    [hold: bout]

Rules:
  * A cue is `[name]` or `[name: argument]`. Everything up to the first
    unescaped `]` belongs to the cue, so its text may hold any characters;
    write `\\]` for a literal `]` and `\\\\` for a backslash. Cues don't nest.
  * Outside cues, `\\[` and `\\]` are literal brackets and `\\\\` a backslash.
  * `\\n` is a line break. In spoken text it breaks the subtitle card there
    (a long card is split at it first). In the popup cues' text timeline.py
    makes it a break too; other cues keep it as typed, so a Windows path's
    `\\new` survives.
  * Lines starting with `#` are comments.
  * Each script line's spoken text is one subtitle card (long lines are split
    later, see timeline.py).
  * A blank line is a breath: a `[breath]` cue (a pause, see timeline.py).
    A run of blank lines is one breath; blank lines before the first words
    are ignored.
  * Every line (blank ones too) starts with a `[line]` cue, put there by the
    parser: the announcer changes to another idle pose on each one unless the
    line names a `[pose:]` (posed = "posed" then).
  * Cue names are lowercased; the scene name `desktop sumo` becomes
    `desktop_sumo` (see `norm_id`).

The result is a flat list of items in script order: `Cue` and `Word`. Words
carry the card (script line) they belong to and their character span in that
card's display text, so subtitles can reveal them one at a time.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass
class Cue:
    name: str
    arg: str
    line: int                       # 1-based script line, for messages
    row: int = 0                    # index among the script's non-comment lines (popup chains)

    def opts(self) -> list[str]:
        """The argument split on commas, trimmed (for cues that take options)."""
        return [s.strip() for s in self.arg.split(",")] if self.arg.strip() else []


@dataclass
class Word:
    text: str                       # as written, with its punctuation
    key: str                        # normalised for matching: lowercase letters, digits, apostrophes
    card: int                       # index into Script.cards
    span: tuple[int, int]           # [start, end) in that card's text
    line: int


@dataclass
class Script:
    items: list = field(default_factory=list)   # Cue | Word, in order
    cards: list[str] = field(default_factory=list)

    @property
    def words(self) -> list[Word]:
        return [w for w in self.items if isinstance(w, Word)]


class ScriptError(ValueError):
    pass


_KEY_DROP = re.compile(r"[^a-z0-9']+")


def word_key(text: str) -> str:
    k = _KEY_DROP.sub("", text.lower().replace("’", "'"))
    return k.strip("'")


def norm_id(s: str) -> str:
    """`Desktop Sumo` -> `desktop_sumo`."""
    return re.sub(r"[^a-z0-9]+", "_", s.strip().lower()).strip("_")


def parse(text: str) -> Script:
    out = Script()
    row = -1
    prev_blank = False
    for ln, raw in enumerate(text.splitlines(), start=1):
        if raw.lstrip().startswith("#"):
            continue
        row += 1
        if not raw.strip():
            if not prev_blank and out.words:
                out.items.append(Cue("line", "", ln, row))
                out.items.append(Cue("breath", "", ln, row))
            prev_blank = True
            continue
        prev_blank = False
        spoken: list[str] = []          # this line's display text, cues removed
        pending: list = []              # items for this line, words with spans to fill
        i = 0
        n = len(raw)
        buf = ""

        def flush_words():
            nonlocal buf
            if not buf:
                return
            # split the run of text into words, keeping each one's span
            base = len("".join(spoken))
            seg = buf
            spoken.append(seg)
            for m in re.finditer(r"\S+", seg):
                pending.append(("word", m.group(0), base + m.start(), base + m.end()))
            buf = ""

        while i < n:
            c = raw[i]
            if c == "\\" and i + 1 < n and raw[i + 1] in "[]\\":
                buf += raw[i + 1]
                i += 2
            elif c == "\\" and i + 1 < n and raw[i + 1] == "n":
                buf += "\n"
                i += 2
            elif c == "[":
                flush_words()
                j = i + 1
                body = ""
                while j < n and raw[j] != "]":
                    if raw[j] == "\\" and j + 1 < n and raw[j + 1] in "]\\":
                        body += raw[j + 1]
                        j += 2
                    else:
                        body += raw[j]
                        j += 1
                if j >= n:
                    raise ScriptError(f"line {ln}: cue not closed: {raw[i:]!r}")
                name, _, arg = body.partition(":")
                name = name.strip().lower()
                if not name:
                    raise ScriptError(f"line {ln}: empty cue name")
                pending.append(Cue(name, arg.strip(), ln, row))
                i = j + 1
            else:
                buf += c
                i += 1
        flush_words()

        # collapse whitespace in the card text, remapping word spans onto it
        display = "".join(spoken)
        card_text, remap = _squash(display)
        card_idx = len(out.cards)
        has_word = False
        posed = any(isinstance(it, Cue) and it.name == "pose" for it in pending)
        out.items.append(Cue("line", "posed" if posed else "", ln, row))
        for it in pending:
            if isinstance(it, Cue):
                out.items.append(it)
                continue
            _, w, a, b = it
            key = word_key(w)
            if not key:
                continue                # a lone dash etc.: shown, never timed
            has_word = True
            out.items.append(Word(w, key, card_idx, (remap[a], remap[b - 1] + 1), ln))
        if has_word:
            out.cards.append(card_text)
    return out


def _squash(s: str) -> tuple[str, list[int]]:
    """Trim and collapse runs of whitespace (to a line break if the run holds
    one, else a space); remap[i] = index in the result of s[i]."""
    out: list[str] = []
    remap: list[int] = []
    prev_space = True
    for ch in s:
        if ch.isspace():
            if not prev_space:
                out.append(" ")
            if ch == "\n" and out:
                out[-1] = "\n"
            remap.append(max(len(out) - 1, 0))
            prev_space = True
        else:
            remap.append(len(out))
            out.append(ch)
            prev_space = False
    while out and out[-1] in " \n":
        out.pop()
    return "".join(out), remap
