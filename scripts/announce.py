"""Build an announcer timeline: script (+ audio) -> JSON for the Godot director.

    .venv-voice\\Scripts\\python.exe scripts\\announce.py voiceover\\demo\\script.txt
    ... --voice bebebese        babble instead of the recording (drafts)
    ... --watch                 rebuild whenever the script or audio changes

Writes <script>.timeline.json beside the script (or --out) and prints a
report: words the aligner didn't hear, cues it didn't know, holds that
couldn't hold. Play it with the announcer scene:

    godot --path godot_viewer res://announcer.tscn -- --timeline=F:\\abs\\script.timeline.json

The script format and cue list are in announce/script.py and
announce/timeline.py; voices (WhisperX + Rhubarb, bebebese) in
announce/voices.py. The recorded voice needs `.venv-voice` (WhisperX); the
bebebese voice runs anywhere.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from announce import script as script_mod  # noqa: E402
from announce import timeline  # noqa: E402
from announce.voices import BebebeseVoice, RecordedVoice  # noqa: E402


def build_once(args) -> Path:
    path = Path(args.script).resolve()
    sc = script_mod.parse(path.read_text(encoding="utf-8"))
    voice = None
    if args.voice == "bebebese":
        voice = BebebeseVoice()
    elif args.audio:
        voice = RecordedVoice(Path(args.audio), model=args.model)
    t0 = time.time()
    tl = timeline.build(sc, path, voice)
    tl["script"] = str(path).replace("\\", "/")
    out = Path(args.out) if args.out else path.with_suffix(".timeline.json")
    out.write_text(json.dumps(tl, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"{out}  ({tl['duration']:.1f} s, {len(tl['cards'])} cards, "
          f"{len(tl['events'])} events, {time.time() - t0:.1f} s to build)")
    for r in tl["report"]:
        print("  - " + r)
    return out


def _inputs(args) -> list[Path]:
    path = Path(args.script).resolve()
    files = [path] + [path.with_suffix(e) for e in timeline.AUDIO_EXTS]
    if args.audio:
        files.append(Path(args.audio))
    try:
        for it in script_mod.parse(path.read_text(encoding="utf-8")).items:
            if isinstance(it, script_mod.Cue) and it.name == "take" and it.arg.lower() != "bebebese":
                files.append(path.parent / it.arg)
    except Exception:
        pass
    return files


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("script")
    ap.add_argument("--voice", choices=["auto", "bebebese"], default="auto",
                    help="auto: the recording beside the script / [take:] files, else bebebese")
    ap.add_argument("--audio", help="the recording, if not beside the script with the same name")
    ap.add_argument("--model", help="WhisperX model (default medium.en with CUDA, else small.en)")
    ap.add_argument("--out")
    ap.add_argument("--watch", action="store_true")
    args = ap.parse_args()
    if not args.watch:
        build_once(args)
        return
    seen: dict = {}
    while True:
        stamp = {str(f): f.stat().st_mtime for f in _inputs(args) if f.exists()}
        if stamp != seen:
            seen = stamp
            try:
                build_once(args)
            except Exception as e:      # keep watching through typos
                print(f"error: {e}")
        time.sleep(0.5)


if __name__ == "__main__":
    main()
