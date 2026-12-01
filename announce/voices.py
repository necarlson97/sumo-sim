"""Voices: where a take's audio and timing come from.

A take is a run of script words spoken in one audio file. A voice turns the
take's words into a `Take`: the audio file, its length, a (start, end) time
for every word, and the mouth shapes over time. Two voices:

  RecordedVoice   a recording of the script read aloud. Word times come from
                  WhisperX (transcribe, then align to words), matched onto the
                  script's words; mouth shapes from Rhubarb Lip Sync, given the
                  script text as a hint. Needs `.venv-voice` (WhisperX) and
                  `tools/Rhubarb-Lip-Sync-*/rhubarb.exe`.
  BebebeseVoice   no recording: synthesises "be-be-be" babble, a blip per
                  syllable, so the timing and the mouths are known exactly.
                  Good for drafts, tests, and as the template for any later
                  generated voice.

Both cache their slow work under the take's `.cache` folder, keyed by the audio
(and text) contents, so re-running after editing cues alone is instant.

Mouth shapes are the art names in assets/mouths/rhubarb/: Rhubarb's A..H, X
map to mbp, tween, e, ai, o, wq, fv, l, x.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import wave
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path

from .script import word_key

ROOT = Path(__file__).resolve().parents[1]
RHUBARB_SHAPES = {"A": "mbp", "B": "tween", "C": "e", "D": "ai", "E": "o",
                  "F": "wq", "G": "fv", "H": "l", "X": "x"}
REST = "x"


@dataclass
class Take:
    audio: Path                     # a WAV Godot can load
    duration: float
    words: list[tuple[float, float]]           # per take word, seconds into the audio
    mouth: list[tuple[float, str]]             # (time, shape) changes, sorted
    report: list[str] = field(default_factory=list)   # warnings for the user


class Voice:
    """Base: `make(words, cache)` -> Take. `words` are the script's display words."""

    def make(self, words: list[str], cache: Path) -> Take:      # pragma: no cover
        raise NotImplementedError


def _sha(*parts: bytes | str) -> str:
    h = hashlib.sha1()
    for p in parts:
        h.update(p if isinstance(p, bytes) else p.encode())
        h.update(b"\0")
    return h.hexdigest()[:16]


def _file_sha(path: Path) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:16]


def _ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise RuntimeError("ffmpeg not found on PATH")
    return exe


# ---------------------------------------------------------------- recorded

class RecordedVoice(Voice):
    def __init__(self, audio: Path, model: str | None = None, device: str | None = None):
        self.audio = Path(audio)
        self.model = model
        self.device = device

    def make(self, words: list[str], cache: Path) -> Take:
        cache.mkdir(parents=True, exist_ok=True)
        src_sha = _file_sha(self.audio)
        wav = cache / f"{self.audio.stem}_{src_sha}.wav"
        if not wav.exists():
            # 16-bit PCM WAV: what Rhubarb wants and Godot loads at runtime
            subprocess.run([_ffmpeg(), "-v", "error", "-y", "-i", str(self.audio),
                            "-ac", "1", "-ar", "44100", "-c:a", "pcm_s16le", str(wav)], check=True)
        duration = _wav_duration(wav)
        heard = self._transcribe(wav, cache, src_sha)
        times, report = match_words(words, heard, duration)
        mouth = self._rhubarb(wav, " ".join(words), cache, src_sha)
        return Take(wav, duration, times, mouth, report)

    def _transcribe(self, wav: Path, cache: Path, sha: str) -> list[dict]:
        if self.model is None:
            # any model's cached words will do (checking for CUDA imports torch: slow)
            done = sorted(cache.glob(f"whisperx_{sha}_*.json"))
            if done:
                return json.loads(done[-1].read_text())
            self.model = "medium.en" if _has_cuda() else "small.en"
        out = cache / f"whisperx_{sha}_{self.model}.json"
        if not out.exists():
            print(f"  whisperx: transcribing {wav.name} ({self.model}) ...", flush=True)
            words = whisperx_words(wav, self.model, self.device)
            out.write_text(json.dumps(words, indent=0))
        return json.loads(out.read_text())

    def _rhubarb(self, wav: Path, text: str, cache: Path, sha: str) -> list[tuple[float, str]]:
        out = cache / f"rhubarb_{_sha(sha, text)}.json"
        if not out.exists():
            exe = rhubarb_exe()
            dialog = cache / "dialog.txt"
            dialog.write_text(text, encoding="utf-8")
            print(f"  rhubarb: mouth shapes for {wav.name} ...", flush=True)
            subprocess.run([str(exe), "-q", "-f", "json", "--extendedShapes", "GHX",
                            "-r", "pocketSphinx", "--dialogFile", str(dialog),
                            "-o", str(out), str(wav)], check=True)
        data = json.loads(out.read_text())
        return [(float(c["start"]), RHUBARB_SHAPES.get(c["value"], REST)) for c in data["mouthCues"]]


def _has_cuda() -> bool:
    try:
        import torch
        return torch.cuda.is_available()
    except ImportError:
        return False


def rhubarb_exe() -> Path:
    hits = sorted((ROOT / "tools").glob("Rhubarb-Lip-Sync-*/rhubarb*"))
    hits = [h for h in hits if h.suffix in ("", ".exe")]
    if not hits:
        raise RuntimeError("Rhubarb not found: unpack a release into tools/ (see announce/README.md)")
    return hits[-1]


def whisperx_words(wav: Path, model: str, device: str | None) -> list[dict]:
    """[{word, start, end}] for the whole file (start/end may be missing on a word)."""
    import whisperx   # only in .venv-voice
    import torch
    device = device or ("cuda" if torch.cuda.is_available() else "cpu")
    compute = "float16" if device == "cuda" else "int8"
    audio = whisperx.load_audio(str(wav))
    asr = whisperx.load_model(model, device, compute_type=compute, language="en")
    result = asr.transcribe(audio, batch_size=8, language="en")
    del asr
    align, meta = whisperx.load_align_model(language_code="en", device=device)
    result = whisperx.align(result["segments"], align, meta, audio, device, return_char_alignments=False)
    out = []
    for seg in result["segments"]:
        for w in seg.get("words", []):
            out.append({"word": w.get("word", ""), "start": w.get("start"), "end": w.get("end")})
    return out


def match_words(script: list[str], heard: list[dict], duration: float):
    """Times for the script's words from the words heard (WhisperX).

    The two word lists are lined up with difflib on their normalised keys;
    matched script words take the heard word's times, and runs that don't
    match (ad-libs, misheard names) share the time between their matched
    neighbours in proportion to their lengths. Returns (times, report)."""
    sk = [word_key(w) for w in script]
    hk = [word_key(h["word"]) for h in heard]
    ht = []
    for h in heard:
        ht.append((h.get("start"), h.get("end")))
    times: list = [None] * len(script)
    sm = SequenceMatcher(a=sk, b=hk, autojunk=False)
    report = []
    matched = 0
    for tag, a0, a1, b0, b1 in sm.get_opcodes():
        if tag == "equal":
            for k in range(a1 - a0):
                s, e = ht[b0 + k]
                if s is not None and e is not None:
                    times[a0 + k] = (float(s), float(e))
                    matched += 1
        elif tag == "replace" and (a1 - a0) == (b1 - b0):
            # same count, different spelling (names, numbers): trust the slots
            for k in range(a1 - a0):
                s, e = ht[b0 + k]
                if s is not None and e is not None:
                    times[a0 + k] = (float(s), float(e))
            report.append(f"heard {' '.join(h['word'].strip() for h in heard[b0:b1])!r} "
                          f"for {' '.join(script[a0:a1])!r}")
        else:
            if a1 > a0:
                report.append(f"not heard: {' '.join(script[a0:a1])!r}")
            if b1 > b0:
                report.append(f"not in script: {' '.join(h['word'].strip() for h in heard[b0:b1])!r}")
    _fill_gaps(times, script, duration)
    if script:
        report.insert(0, f"{matched}/{len(script)} words matched exactly")
    return times, report


def _fill_gaps(times: list, script: list[str], duration: float) -> None:
    n = len(times)
    i = 0
    while i < n:
        if times[i] is not None:
            i += 1
            continue
        j = i
        while j < n and times[j] is None:
            j += 1
        lo = times[i - 1][1] if i > 0 else 0.0
        hi = times[j][0] if j < n else duration
        if hi < lo:
            hi = lo
        weights = [max(len(w), 1) for w in script[i:j]]
        total = float(sum(weights))
        t = lo
        for k in range(i, j):
            d = (hi - lo) * weights[k - i] / total
            times[k] = (t, t + d)
            t += d
        i = j


def _wav_duration(path: Path) -> float:
    with wave.open(str(path), "rb") as w:
        return w.getnframes() / float(w.getframerate())


# ---------------------------------------------------------------- bebebese

class BebebeseVoice(Voice):
    """Babble: one blip per syllable, words separated by short gaps, longer at
    punctuation. Deterministic (seeded by the text)."""

    RATE = 22050
    SYLLABLE = 0.13      # s per blip
    WORD_GAP = 0.06
    COMMA_GAP = 0.25
    STOP_GAP = 0.45
    LEAD = 0.3           # s of silence before and after

    def __init__(self, pitch: float = 190.0, rate: float = 1.0):
        self.pitch = pitch
        self.rate = rate         # speaking speed: syllables and gaps shorter by this factor

    def make(self, words: list[str], cache: Path) -> Take:
        cache.mkdir(parents=True, exist_ok=True)
        text = " ".join(words)
        k = 1.0 / max(self.rate, 0.1)
        syll, word_gap, comma_gap, stop_gap = (self.SYLLABLE * k, self.WORD_GAP * k, self.COMMA_GAP * k,
                                               self.STOP_GAP * k)
        key = (text, str(self.pitch)) if self.rate == 1.0 else (text, str(self.pitch), str(self.rate))
        wav = cache / f"bebebese_{_sha(*key)}.wav"
        t = self.LEAD
        times = []
        blips = []          # (t0, t1, pitch, vowel shape)
        seed = int(_sha(text)[:8], 16)
        for w in words:
            sylls = _syllables(w)
            t0 = t
            for k, shape in enumerate(sylls):
                seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
                jitter = ((seed >> 8) % 1000) / 1000.0
                p = self.pitch * (1.0 + 0.25 * (jitter - 0.5))
                if w.endswith("?") and k == len(sylls) - 1:
                    p *= 1.3
                blips.append((t, t + syll * 0.85, p, shape))
                t += syll
            times.append((t0, t))
            t += word_gap
            if w[-1:] in ",;:":
                t += comma_gap
            elif w[-1:] in ".!?":
                t += stop_gap
        duration = t + self.LEAD
        if not wav.exists():
            _write_blips(wav, blips, duration, self.RATE)
        mouth: list[tuple[float, str]] = [(0.0, REST)]
        for b0, b1, _, shape in blips:
            mouth.append((b0, "mbp"))
            mouth.append((b0 + 0.03, shape))
            mouth.append((b1, REST))
        return Take(wav, duration, times, _dedupe(mouth), [])


def _dedupe(mouth):
    out = []
    for t, s in sorted(mouth, key=lambda x: x[0]):
        if out and abs(out[-1][0] - t) < 1e-6:
            out[-1] = (t, s)
        elif not out or out[-1][1] != s:
            out.append((t, s))
    return out


_VOWEL_SHAPE = {"a": "ai", "e": "e", "i": "e", "o": "o", "u": "wq", "y": "e"}


def _syllables(word: str) -> list[str]:
    """A mouth shape per vowel group of the word (at least one)."""
    w = word_key(word)
    shapes = []
    prev = False
    for ch in w:
        v = ch in "aeiouy"
        if v and not prev:
            shapes.append(_VOWEL_SHAPE[ch])
        prev = v
    if len(shapes) > 1 and w.endswith("e") and not w.endswith(("le", "ee")):
        shapes.pop()        # silent e
    return shapes or ["e"]


def _write_blips(path: Path, blips, duration: float, rate: int) -> None:
    n = int(duration * rate)
    buf = [0.0] * n
    for t0, t1, p, shape in blips:
        i0 = int(t0 * rate)
        i1 = min(int(t1 * rate), n)
        length = max(i1 - i0, 1)
        bright = {"ai": 3.0, "e": 4.0, "o": 2.0, "wq": 1.5}.get(shape, 3.0)
        for i in range(i0, i1):
            x = (i - i0) / length
            env = min(1.0, x / 0.08) * min(1.0, (1.0 - x) / 0.25)
            ph = 2 * math.pi * p * (i - i0) / rate
            s = math.sin(ph) + 0.5 * math.sin(2 * ph) / 1 + 0.25 * math.sin(bright * ph)
            buf[i] += 0.25 * env * s
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"".join(struct.pack("<h", int(max(-1.0, min(1.0, v)) * 32000)) for v in buf))


VOICES = {"recorded": RecordedVoice, "bebebese": BebebeseVoice}
