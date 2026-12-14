"""Sound clips for the viewer's families (docs/sound.md; manifest assets/sounds/clips.json).

Run with the voice venv (numpy, scipy, requests) and ffmpeg on PATH:

    .venv-voice\\Scripts\\python.exe scripts\\sound_tool.py COMMAND ...

  report [--families a,b]      coverage table; writes runs/sound/audition.html (play and compare
                               every clip across families; ringed cells miss the manifest)
  check [FAMILY]               every file that misses its manifest entry, and why
  analyse FILE...              onset, attack, decay, length, peak, loudness of any audio files
  gen FAMILY [--only a,b] [--seed S] [--keep]
                               synthesise a family (chiptune: sound/chip.py, acoustic:
                               sound/modal.py) into assets/sounds/FAMILY/, every variant the
                               manifest asks; --keep leaves clips already there
  fetch QUERY [--n 15] [--licence cc0,by] [--min-dur S] [--max-dur S]
                               Freesound search -> runs/sound/fetch/<query>/ (previews + meta.json)
  split FILE OUTDIR [--thresh -40] [--gap 0.12] [--min 0.04]
                               cut a recording of several sounds at its silences into OUTDIR
                               (<stem>_NN.wav, credits carried in OUTDIR/meta.json)
  trim FILE OUT                cut to onset and tail, with short fades
  source FAMILY [--only a,b] [--redo] [--refresh]
                               Freesound -> a family: every clip in sound/queries.json searched,
                               cut into candidates, ranked against the manifest, the best put as
                               variants (sound/source.py); clips already full are skipped unless
                               --redo; --refresh searches again. Writes
                               runs/sound/candidates_FAMILY.html (every candidate, playable)
  pick FAMILY CLIP K... [--variant N]
                               put candidate cK (from the candidates page) as a variant
                               (default: the next free one)
  put FAMILY CLIP FILE... [--variant N] [--from S] [--to S] [--author A --licence L --url U]
                               make FILE(s) to the manifest (trim, length, loop, loudness) and
                               add them as CLIP's next variants; credits from a fetch or split
                               folder's meta.json, else the flags
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402

from sound import audio, manifest, report  # noqa: E402
from sound import freesound  # noqa: E402

GENERATORS = {"chiptune": "sound.chip", "acoustic": "sound.modal"}


def _seed(*parts) -> int:
    import hashlib
    return int(hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest()[:8], 16)


def cmd_report(a) -> None:
    report.print_coverage()
    fams = a.families.split(",") if a.families else None
    p = report.audition(fams)
    print(f"\naudition page: {p}")


def cmd_check(a) -> None:
    cs = manifest.clips()
    bad = 0
    for fam in ([a.family] if a.family else manifest.families()):
        for cid, vs in manifest.files(fam).items():
            if cid not in cs:
                print(f"{fam}/{cid}: not in the manifest")
                bad += 1
                continue
            for n, p in sorted(vs.items()):
                miss = manifest.check(cs[cid], audio.read(p))
                if miss:
                    bad += 1
                    print(f"{fam}/{p.name}: " + "; ".join(miss))
    print(f"{bad} file(s) off the manifest" if bad else "all files fit the manifest")


def cmd_analyse(a) -> None:
    print(f"{'file':40} {'len':>6} {'onset':>6} {'att ms':>7} {'decay':>6} {'peak':>6} {'LUFS-m':>7} {'LUFS-i':>7}")
    for f in a.files:
        x = audio.read(f)
        s = audio.shape(x)
        print(f"{Path(f).name[:40]:40} {s.length:6.2f} {s.onset:6.2f} {s.attack_ms:7.1f} {s.decay:6.2f} "
              f"{s.peak_db:6.1f} {s.loud_m:7.1f} {s.loud_i:7.1f}  {s.attack_class()}")


def cmd_gen(a) -> None:
    if a.family not in GENERATORS:
        raise SystemExit(f"no generator for {a.family!r} (have: {', '.join(GENERATORS)})")
    import importlib
    recipes = importlib.import_module(GENERATORS[a.family]).RECIPES
    cs = manifest.clips()
    only = set(a.only.split(",")) if a.only else None
    unknown = [r for r in recipes if r not in cs]
    if unknown:
        print("recipes not in the manifest (skipped): " + ", ".join(unknown))
    have = manifest.files(a.family)
    made = 0
    for cid, fn in recipes.items():
        if cid not in cs or (only and cid not in only):
            continue
        c = cs[cid]
        for n in range(1, c.variants + 1):
            if a.keep and n in have.get(cid, {}):
                continue
            rng = np.random.default_rng(_seed(a.seed, a.family, cid, n))
            x = np.asarray(fn(rng), dtype=np.float32)
            p = manifest.put(a.family, cid, x, credit={"source": "generated", "by": GENERATORS[a.family]}, variant=n)
            miss = manifest.check(c, audio.read(p))
            made += 1
            print(f"  {p.name:32} " + ("; ".join(miss) if miss else "ok"))
    print(f"{made} clip(s) written to {manifest.family_dir(a.family)}")


def cmd_fetch(a) -> None:
    lic = tuple(a.licence.split(","))
    out = freesound.fetch(a.query, a.n, licences=lic, min_dur=a.min_dur, max_dur=a.max_dur)
    print(f"-> {out}")


def cmd_split(a) -> None:
    x = audio.read(a.file)
    parts = audio.split(x, thresh_db=a.thresh, gap=a.gap, min_len=a.min)
    out = Path(a.outdir)
    out.mkdir(parents=True, exist_ok=True)
    credit = freesound.credit_for(Path(a.file))
    meta_p = out / "meta.json"
    meta = json.loads(meta_p.read_text(encoding="utf-8")) if meta_p.exists() else {}
    stem = Path(a.file).stem
    for i, seg in enumerate(parts, 1):
        name = f"{stem}_{i:02d}.wav"
        audio.write(out / name, seg)
        s = audio.shape(seg)
        print(f"  {name:40} {s.length:5.2f} s  attack {s.attack_ms:5.1f} ms  {s.loud_m:6.1f} LUFS")
        if credit:
            meta[name] = dict(credit, note=f"cut from {Path(a.file).name}")
    if credit:
        meta_p.write_text(json.dumps(meta, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(parts)} piece(s) -> {out}")


def cmd_trim(a) -> None:
    audio.write(a.out, audio.trim(audio.read(a.file)))


def cmd_put(a) -> None:
    for f in a.files:
        x = audio.read(f)
        if a.frm is not None or a.to is not None:
            x = x[int((a.frm or 0) * audio.RATE):int(a.to * audio.RATE) if a.to else None]
        credit = freesound.credit_for(Path(f))
        if not credit and (a.author or a.licence or a.url):
            credit = {"source": "manual", "author": a.author, "licence": a.licence, "url": a.url}
        if not credit:
            print(f"  warning: {Path(f).name} has no credit (no meta.json beside it, no --author/--licence)")
        p = manifest.put(a.family, a.clip, x, credit=credit, variant=a.variant)
        miss = manifest.check(manifest.clips()[a.clip], audio.read(p))
        print(f"  {p.name}: " + ("; ".join(miss) if miss else "ok"))
        a.variant = None


def cmd_source(a) -> None:
    from sound import source
    only = set(a.only.split(",")) if a.only else None
    source.source(a.family, only, redo=a.redo, refresh=a.refresh)
    p = report.candidates_page(a.family)
    print(f"\ncandidates page: {p}")


def cmd_pick(a) -> None:
    from sound import source
    for k in a.k:
        p = source.pick(a.family, a.clip, k, a.variant)
        print(f"  c{k} -> {p.name}")
        a.variant = None
    report.candidates_page(a.family)


def cmd_bonemes(a) -> None:
    from sound import bonetics
    if a.what == "sheets":
        for p in bonetics.write_sheets():
            print(p)
    elif a.what == "split":
        voices = [a.voice] if a.voice else bonetics.VOICES
        for v in voices:
            for effort in (a.effort.split(",") if a.effort else [*bonetics.EFFORTS[v], "strings"]):
                f = bonetics.section_file(v, effort)
                if not f.exists():
                    print(f"{v}/{effort}: no recording ({f})")
                    continue
                r = bonetics.split_section(v, effort, dry=a.dry)
                print(f"{v}/{effort}: {r['written']} bonemes, rows {r['rows_heard']}/{r['rows_wanted']}")
                for b in r["bad"]:
                    print("   ", b)
    elif a.what == "vowel":
        from sound import audio, formant
        for f in ([a.voice] if a.voice else []) + a.files:
            x = audio.read(f)
            f1, f2 = formant.mean_formants(x)
            like = formant.vowel_likeness(x)
            print(f"{Path(f).name}: F1 {f1:.0f} F2 {f2:.0f}  " + "  ".join(f"{k} {v:.2f}" for k, v in like.items()))
    elif a.what == "demo":
        from sound import voice_demo
        voice_demo.main()


def cmd_voices(a) -> None:
    from sound import voices
    p = voices.bake(a.families.split(",") if a.families else None, a.only.split(",") if a.only else None, a.procs)
    print(p)


def cmd_crowd(a) -> None:
    from sound import crowd
    fams = a.families.split(",") if a.families else None
    if not a.install_only:
        print(crowd.build(fams, a.only.split(",") if a.only else None, a.procs))
    if a.install or a.install_only:
        print(f"installed {len(crowd.install(fams))} crowd clips (the old ones in runs/sound/crowd_replaced/)")


def main() -> None:
    for s in (sys.stdout, sys.stderr):      # Freesound names carry any script; the Windows console is cp1252
        s.reconfigure(encoding="utf-8", errors="replace")
    ap =argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("report"); p.add_argument("--families"); p.set_defaults(fn=cmd_report)
    p = sub.add_parser("check"); p.add_argument("family", nargs="?"); p.set_defaults(fn=cmd_check)
    p = sub.add_parser("analyse"); p.add_argument("files", nargs="+"); p.set_defaults(fn=cmd_analyse)
    p = sub.add_parser("gen"); p.add_argument("family"); p.add_argument("--only"); p.add_argument("--seed", default="0")
    p.add_argument("--keep", action="store_true"); p.set_defaults(fn=cmd_gen)
    p = sub.add_parser("fetch"); p.add_argument("query"); p.add_argument("--n", type=int, default=15)
    p.add_argument("--licence", default="cc0,by"); p.add_argument("--min-dur", type=float, default=0.0)
    p.add_argument("--max-dur", type=float, default=10.0); p.set_defaults(fn=cmd_fetch)
    p = sub.add_parser("split"); p.add_argument("file"); p.add_argument("outdir")
    p.add_argument("--thresh", type=float, default=-40.0); p.add_argument("--gap", type=float, default=0.12)
    p.add_argument("--min", type=float, default=0.04); p.set_defaults(fn=cmd_split)
    p = sub.add_parser("trim"); p.add_argument("file"); p.add_argument("out"); p.set_defaults(fn=cmd_trim)
    p = sub.add_parser("put"); p.add_argument("family"); p.add_argument("clip"); p.add_argument("files", nargs="+")
    p.add_argument("--variant", type=int); p.add_argument("--from", dest="frm", type=float); p.add_argument("--to", type=float)
    p.add_argument("--author"); p.add_argument("--licence"); p.add_argument("--url"); p.set_defaults(fn=cmd_put)
    p = sub.add_parser("source"); p.add_argument("family"); p.add_argument("--only")
    p.add_argument("--redo", action="store_true"); p.add_argument("--refresh", action="store_true"); p.set_defaults(fn=cmd_source)
    p = sub.add_parser("pick"); p.add_argument("family"); p.add_argument("clip"); p.add_argument("k", type=int, nargs="+")
    p.add_argument("--variant", type=int); p.set_defaults(fn=cmd_pick)
    p = sub.add_parser("bonemes", help="voices: sheets | split [VOICE] [--effort E] [--dry] | vowel FILE... | demo")
    p.add_argument("what", choices=["sheets", "split", "vowel", "demo"]); p.add_argument("voice", nargs="?")
    p.add_argument("files", nargs="*"); p.add_argument("--effort"); p.add_argument("--dry", action="store_true")
    p.set_defaults(fn=cmd_bonemes)
    p = sub.add_parser("voices", help="bake every utterance per family and pitch band (sound/voices.py)")
    p.add_argument("what", choices=["bake"]); p.add_argument("--families"); p.add_argument("--only")
    p.add_argument("--procs", type=int, default=12); p.set_defaults(fn=cmd_voices)
    p = sub.add_parser("crowd", help="the crowd as bebebese, a prototype in runs/sound/crowd_bebe (sound/crowd.py)")
    p.add_argument("--families"); p.add_argument("--only"); p.add_argument("--procs", type=int, default=4)
    p.add_argument("--install", action="store_true", help="then put them in the families' folders")
    p.add_argument("--install-only", action="store_true", help="install what's built, no rebuild")
    p.set_defaults(fn=cmd_crowd)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
