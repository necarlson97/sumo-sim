"""The repo tour: a video walking through the viewer's scenes, one after another.

    .venv\\Scripts\\python.exe scripts\\tour.py [--cut short|long] [--only NAME,..] [--list]
        [--size 1280x720] [--fps 30] [--fresh] [--no-join] [--out F:\\abs\\tour.mp4]

Each segment is one Godot run of one scene, recorded by Godot's movie writer
(`--write-movie`, fixed frame rate, so heavy scenes just take longer to record), with
the `Tour` autoload (godot_viewer/tour.gd) driving it from a segment file: a lead of
plain cream while the scene loads (trimmed off here), a fade in from cream, a caption
naming what is shown, timed key presses / method calls (stepping portraits, the
montage's policies, the dohyo-iri's sides), a fade out to cream, quit. Godot is
relaunched per scene, as the F3 scene switcher does, since scenes read the command line
and keep static state. ffmpeg then trims each to its length and joins them, so scenes
meet cream to cream: fade, white, fade.

Two cuts: `short` (~4 min: every kind of scene once, one language, one side, one
portrait, a few points of training) and `long` (~12 min: both sides, both languages,
every venue, the montage's before / during / passed for every rung, the labs).

Segments go to runs/tour/<cut>/NN_<name>.{json,avi,mp4,log}; a segment already recorded
with the same spec is reused (`--fresh` records everything again, `--only` records just
those and re-joins). The joined video defaults to docs/tour/tour_<cut>.mp4.

The list is SEGMENTS below: a new scene gets an entry there (see `seg`). Content that
comes and goes (the montage's ticks, the newest interview, the announcer's timelines)
is looked up when the tour is built, and a segment whose inputs are missing is skipped
with a note.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VIEWER = ROOT / "godot_viewer"
GODOT = Path(r"F:\Program Files (x86)\SteamLibrary\steamapps\common\Godot Engine\godot.windows.opt.tools.64.exe")
SCREEN = "0"            # CLAUDE.md: Godot launches go on the right display
NO_WINDOW = 0x08000000  # CREATE_NO_WINDOW (Godot's own window still opens)

R = lambda p: str(ROOT / p)   # an absolute repo path for a scene flag


# ------------------------------------------------------------------- the segments

def seg(name, scene, title, sub="", length=10.0, args=(), cuts=("short", "long"), lead=1.5,
        events=(), corner="top_centre", needs=(), **extra):
    """One scene of the tour. `length` is s of video (a dict {cut: s} for per-cut
    lengths), `args` the scene's user args, `events` tour.gd events (times from the
    end of the lead), `needs` repo paths that must exist or the segment is skipped."""
    d = dict(name=name, scene=scene, title=title, sub=sub, length=length, args=list(args),
             cuts=tuple(cuts), lead=lead, events=list(events), corner=corner, needs=list(needs))
    d.update(extra)
    return d


SHORT, LONG = ("short",), ("long",)
# Replays on today's body, drills_advanced episodes the current policy passed unassisted, copied out of
# probe batches into replays/tour/ (gitignored, like replays/) so a re-record shows the same ones:
#   .venv\Scripts\python.exe scripts\probe.py --goal own --n 12 --unassisted --which latest --out runs\tour\replays\own
# (likewise push, belt, dodge, strike, pull; carry's from the carry rung), then copy the pick here.
BOUT = "replays/tour/own.json"           # the replay viewer's
GRID = "replays/tour/grid"               # the replay grid's: one batch of own episodes

VENUES = [  # (id, hall, what it is, its replay: each hall a different episode type)
    ("royal_bloods", "Throne Hall", "pillars, a hanging roof with swinging tassels, taiko and a throne",
     "replays/tour/belt.json"),
    ("volcanics", "Caldera Hall", "a concrete bowl open to a smoggy sunset, spotlights and falling ash",
     "replays/tour/push.json"),
    ("oceaneers", "Tide Hall", "the dohyo on a platform at sea, spectators on moored rafts",
     "replays/tour/dodge.json"),
    ("ancient_lizards", "Sunstone Hall", "forest ruins: stone tiers, camphor trees, grass and falling leaves",
     "replays/tour/strike.json"),
    ("lost_spirits", "Lantern Hall", "an imperial graveyard at night: fireflies, stars and mist",
     "replays/tour/carry.json"),
    ("wind_walkers", "Cyclone Hall", "a snowy summit above the clouds, a pagoda and twisters",
     "replays/tour/pull.json"),
    ("angular_solids", "Prism Hall", "a geodesic dome in a pink lawn, a mobile, an aquarium",
     "replays/tour/own2.json"),
]
SHORT_VENUES = {"royal_bloods", "lost_spirits"}


def replay_play(path, slow=2, upto=16.0, hold=1.2):
    """Events that play a short replay from its start as the fade lifts (the lead let it run out), `slow`
    presses of the viewer's slower key (each 1/1.5), again from the start each time it ends (after `hold`)."""
    import json
    try:
        d = json.loads((ROOT / path).read_text(encoding="utf-8"))
        span = len(d["frames"]) * d["dt"]
    except (OSError, ValueError, KeyError):
        return []
    ev = [{"at": 0.02 * i, "key": "Minus"} for i in range(slow)]
    run = span * 1.5 ** slow + hold
    t = 0.02 * slow
    while t < upto:
        ev.append({"at": round(t, 2), "key": "R"})
        t += run
    return ev


def venue_segments():
    out = []
    for vid, hall, what, rp in VENUES:
        out.append(seg(f"venue_{vid}", "main.tscn", hall, f"A stable's arena: {what}",
                       length={"short": 9, "long": 9}, lead=3.0,
                       args=[f"--replay={R(rp)}", f"--venue={vid}", "--crowd=100%", "--bare"],
                       events=replay_play(rp, upto=9),
                       cuts=("short", "long") if vid in SHORT_VENUES else LONG, needs=[rp]))
    out.append(seg("venue_training_hall", "main.tscn", "A training hall",
                   "Each stable's closed keikoba, where training episodes play",
                   length=8, lead=3.0, cuts=LONG, needs=[BOUT], events=replay_play(BOUT, upto=8),
                   args=[f"--replay={R(BOUT)}", "--venue=royal_bloods_training", "--bare"]))
    return out


# The montage: which episode type to ask of each rung (else its first).
MONTAGE_TYPE = {"run": "running", "drills_simple": "push", "recover": "catch",
                "walk_perturbed": "forward", "harder_perturbed": "forward"}
MONTAGE_SHORT = [("born", "drills_simple:push"), ("passed_stand_perturbed", "drills_simple:push"),
                 ("passed_harder_perturbed", "drills_simple:push"), ("passed_run", "drills_simple:push"),
                 ("passed_drills_simple", "drills_simple:push")]
MONTAGE_CELL = {"short": 5.0, "long": 4.5}


def montage_segment(cut):
    """The training montage, stepping through policies in one run (tour_select calls).
    Short: a few policies from across the ladder at one task. Long: every rung's own
    task by its policy before, halfway through and as passed."""
    index = ROOT / "runs/montage/median/index.json"
    if not index.exists():
        return None
    d = json.loads(index.read_text(encoding="utf-8"))
    ticks = {t["key"]: t for t in d["ticks"]}
    cells = d["cells"]

    def resolve(key):
        while key in ticks and ticks[key].get("alias_of"):
            key = ticks[key]["alias_of"]
        return key

    def has(tick, task):
        stage, typ = task.split(":")
        return f"{resolve(tick)}|{stage}|{typ}|s1" in cells

    picks = []
    if cut == "short":
        picks = [p for p in MONTAGE_SHORT if has(*p)]
    else:
        for r in d["rungs"]:
            st = r["stage"]
            typ = MONTAGE_TYPE.get(st, r["types"][0])
            if typ not in r["types"]:
                typ = r["types"][0]
            task = f"{st}:{typ}"
            for kind in ("before", "mid", "passed"):
                key = "born" if (kind == "before" and not picks) else f"{kind}_{st}"
                if key in ticks and has(key, task):
                    picks.append((key, task))
    if not picks:
        return None
    step = MONTAGE_CELL[cut]
    first_tick, first_task = picks[0]
    events = [{"at": i * step, "call": "tour_select", "args": [tk, ts, 0]}
              for i, (tk, ts) in enumerate(picks) if i > 0]
    sub = ("One task, asked of the policy at points along its training"
           if cut == "short" else "Each rung's task, by the policy before, halfway through and as it passed")
    return seg("training_montage", "training_montage.tscn", "Training montage", sub,
               length=len(picks) * step, lead=3.0, cuts=(cut,), corner="top_right",
               args=["--wrestler=median", f"--tick={first_tick}", f"--task={first_task}"], events=events)


def newest(pattern):
    found = sorted(ROOT.glob(pattern), key=lambda p: p.stat().st_mtime, reverse=True)
    return found[0] if found else None


# Hovering a stable's line on the timeline lights it and hangs its stablemaster's portrait
# and card beside the scroll (fractions of the window, the demo canon's layout).
TIMELINE_HOVER = [{"at": 2.5, "mouse": [0.62, 0.39]}, {"at": 7.0, "mouse": [0.55, 0.76]}]


def interview_segments():
    out = []
    picks = [ROOT / "runs/interviews/towering_wedge_bout_10_tachiai/interview.json",
             ROOT / "runs/interviews/sudden_moth_bout_7_shortest/interview.json"]
    picks = [p for p in picks if p.exists()] or [p for p in [newest("runs/interviews/*/interview.json")] if p]
    for i, p in enumerate(picks[:2]):
        out.append(seg(f"interview_{i + 1}", "interview.tscn", "Post-bout interview",
                       "The announcer asks, the wrestler answers in bebebese, wearing what the bout left on them",
                       length=40, lead=0.5, cuts=("short", "long") if i == 0 else LONG,
                       args=[f"--interview={p}"], until="finished"))
    return out


def announcer_segment():
    t = ROOT / "voiceover/intro/script.timeline.json"
    if not t.exists():
        t = newest("voiceover/*/*.timeline.json")
    if not t:
        return []
    return [seg("announcer", "announcer.tscn", "The announcer",
                "Voice-over scenes from a script with cues: subtitles, popups, replays and shows",
                length=24, lead=2.0, cuts=LONG, args=[f"--timeline={t}"])]


# The ukiyo-e lab fits its window to the portrait; tour.gd re-centres it in the movie's frame.
LAB_ZOOM = 1
LAB_WINDOW = {"corner": "top_left", "lead": 0.3}     # the card curls in as the fade lifts


def segments(cut):
    S = []
    # --- watching the training
    S.append(seg("replay_viewer", "main.tscn", "Replay viewer",
                 "Any episode from training or a bout, with stat cards, ghosts and the training panel",
                 length={"short": 12, "long": 16}, lead=3.0, args=[f"--replay={R(BOUT)}"], needs=[BOUT],
                 events=replay_play(BOUT, slow=1)))
    S += venue_segments()
    S.append(seg("replay_grid", "replay_grid.tscn", "Replay grid",
                 "Matched episodes side by side on one clock", length=10, lead=4.0,
                 args=[f"--dir={R(GRID)}", "--cols=4", "--page=8"], needs=[GRID], corner="bottom_left",
                 events=[{"at": 0.0, "key": "R"}]))
    m = montage_segment(cut)
    if m:
        S.append(m)
    S.append(seg("timeline", "timeline.tscn", "Canon timeline",
                 "Stables and wrestlers through the league's history, like a subway map",
                 length={"short": 12, "long": 18}, lead=3.0, args=["--demo"], corner="bottom_left",
                 events=TIMELINE_HOVER + ([{"at": 11, "key": "Tab", "mouse": [0.97, 0.97],
                                            "caption": ["Canon timeline: wrestlers", "One line per wrestler, slotted by banzuke place"]}]
                                           if cut == "long" else [])))
    # --- the world and its posters
    S.append(seg("world_map", "world_map.tscn", "World map",
                 "The archipelago, its stables and the subway the visiting stables ride to the host",
                 length={"short": 14, "long": 20}, lead=2.0))
    S.append(seg("world_map_print", "world_map.tscn", "World map: the print",
                 "The same map as a riso print in spot inks, unrolled as a hand scroll",
                 length={"short": 12, "long": 16}, lead=0.5, args=["--paper"], corner="top_left"))
    S.append(seg("banzuke_text_en", "text_banzuke.tscn", "Banzuke",
                 "The ranking sheet, printed by hand: rank told by place, size and weight",
                 length=8, lead=0.5, corner="top_left"))
    S.append(seg("banzuke_text_kanji", "text_banzuke.tscn", "Banzuke (kanji)",
                 "East right, West left, top ranks at the outer edges", length=8, lead=0.5, corner="top_left",
                 args=["--kanji"], cuts=LONG))
    S.append(seg("banzuke_picture_en", "picture_banzuke.tscn", "Picture banzuke",
                 "The roster as a poster, posed in their kesho-mawashi, gyoji down the middle",
                 length=8, lead=0.5, corner="top_left"))
    S.append(seg("banzuke_picture_kanji", "picture_banzuke.tscn", "Picture banzuke (kanji)", "",
                 length=8, lead=0.5, corner="top_left", args=["--kanji"], cuts=LONG))
    S.append(seg("banzuke_ukiyoe_crowd", "ukiyoe_crowd.tscn", "Ukiyo-e crowd banzuke",
                 "The whole roster as one ukiyo-e mass, top ranks in front", length=8, lead=0.5, corner="top_left"))
    S.append(seg("banzuke_shuffle", "banzuke_shuffle.tscn", "Banzuke shuffle",
                 "One basho's order becoming the next: each column flies to its new place",
                 length=10, lead=0.5, args=["--demo", "--hold=1.5"], corner="top_left"))
    S.append(seg("banzuke_shuffle_picture", "banzuke_shuffle.tscn", "Banzuke shuffle: the picture poster", "",
                 length=10, lead=0.5, args=["--picture", "--demo", "--hold=1.5"], cuts=LONG,
                 corner="top_left"))
    # --- ceremonies and shows
    if cut == "short":
        S.append(seg("dohyo_iri", "makuuchi_dohyo_iri.tscn", "Makuuchi dohyo-iri",
                     "The top division's ring-entering ceremony, one side in their kesho-mawashi",
                     length=17, lead=1.0, args=["--orbit=15"]))
    else:
        S.append(seg("dohyo_iri", "makuuchi_dohyo_iri.tscn", "Makuuchi dohyo-iri: East",
                     "The top division's ring-entering ceremony, in their kesho-mawashi",
                     length=37, lead=1.0, args=["--orbit=17"],
                     events=[{"at": 18.5, "caption": ["Makuuchi dohyo-iri: West", ""]}]))
    S.append(seg("kensho_parade", "sponsor_flag.tscn", "Kenshō parade",
                 "Yobidashi carry the league's posters round the ring",
                 length={"short": 20, "long": 24}, lead=8.0, args=["--length=20"]))
    S.append(seg("kensho_sponsors", "sponsor_flag.tscn", "Kenshō parade: sponsors",
                 "The prize money's sponsors' banners", length=18, lead=4.0,
                 args=["--banners=sponsors", "--length=16"], cuts=LONG))
    S.append(seg("versus", "versus.tscn", "Versus", "Two wrestlers' stat cards over a crawling Turing labyrinth",
                 length=10, lead=3.0, args=["--seed=3", "--hold=12"]))
    S.append(seg("versus_stand", "versus.tscn", "Versus: standing", "", length=10, lead=4.0,
                 args=["--seed=5", "--mode=stand", "--hold=12"], cuts=LONG))
    S += interview_segments()
    S += announcer_segment()
    # --- portraits and cards
    if cut == "short":
        S.append(seg("ukiyoe_portrait", "ukiyoe_lab.tscn", "Ukiyo-e portrait",
                     "Each wrestler printed in their personality's pose", length=9,
                     **LAB_WINDOW, args=["--drift", f"--zoom={LAB_ZOOM}"]))
    else:
        S.append(seg("ukiyoe_portrait", "ukiyoe_lab.tscn", "Ukiyo-e portraits",
                     "Each wrestler printed in their personality's pose", length=24,
                     **LAB_WINDOW, args=["--drift", f"--zoom={LAB_ZOOM}"],
                     events=[{"at": a, "key": "Right"} for a in (5, 10, 15, 20)]))
        S.append(seg("ukiyoe_gyoji", "ukiyoe_lab.tscn", "Ukiyo-e gyoji", "Today's four most senior referees",
                     length=16, args=["--gyoji", "--drift", f"--zoom={LAB_ZOOM}"], **LAB_WINDOW,
                     events=[{"at": a, "key": "Right"} for a in (4, 8, 12)]))
    S.append(seg("tegata", "tegata_lab.tscn", "Tegata", "Each wrestler's handprint and signature card", **LAB_WINDOW,
                 length={"short": 7, "long": 15}, args=["--zoom=1"],
                 events=[{"at": a, "key": "Right"} for a in (5, 10)] if cut == "long" else []))
    S.append(seg("kimarite_museum", "kimarite_museum.tscn", "Kimarite museum",
                 "The finish of every winning technique, posed on the roster's bodies",
                 length={"short": 10, "long": 18}, lead=3.0, corner="bottom_right",
                 events=[{"at": a, "key": "Down"} for a in ((4, 8, 12) if cut == "long" else (5,))]))
    S.append(seg("stare_down", "stare_down.tscn", "Stare-down", "After the famous shikiri photo",
                 length=8, lead=2.0, corner="bottom_left"))
    S.append(seg("gyoji_lab", "gyoji_lab.tscn", "Gyoji", "Every serving referee in seat order, robes patterned by rank",
                 length=9, lead=2.0, cuts=LONG, corner="bottom_left"))
    # --- labs
    S.append(seg("hit_lab", "hit_lab.tscn", "Hit lab", "Blows: skin ripples, bruises and nosebleeds",
                 length=10, lead=2.0, cuts=LONG))
    S.append(seg("dust_lab", "dust_lab.tscn", "Dust lab", "The clay's dust from thuds and sliding feet",
                 length=9, lead=2.0, cuts=LONG))
    S.append(seg("sea_lab", "sea_lab.tscn", "Sea lab", "Tide Hall's water, above and below",
                 length=8, lead=2.0, cuts=LONG))
    S.append(seg("shikiri_lab", "shikiri_lab.tscn", "Shikiri lab", "Every body's balanced crouch before the charge",
                 length=8, lead=3.0, cuts=LONG, needs=["runs/shikiri_lab.json"]))
    S.append(seg("lift_lab", "lift_lab.tscn", "Lift lab", "Scripted belt lifts, searched per pair of bodies",
                 length=9, lead=3.0, cuts=LONG))
    S.append(seg("strike_lab", "strike_lab.tscn", "Strike lab", "A/B-ing the thrusting drill's help",
                 length=9, lead=3.0, cuts=LONG))
    S.append(seg("choreo_lab", "choreo_lab.tscn", "Choreo lab", "Ritual clips (shiko, salt) on a puppet",
                 length=10, lead=3.0, cuts=LONG))
    S.append(seg("hair_lab", "hair_lab.tscn", "Hair lab", "Body hair styles", length=6, lead=2.0, cuts=LONG))
    S.append(seg("girth_compare", "girth_compare.tscn", "Girth check",
                 "Real wrestlers' photos beside our bodies at their height and weight",
                 length=8, lead=3.0, cuts=LONG))
    S.append(seg("pose_library", "pose_library.tscn", "Pose library", "The stat cards' portrait poses, posed by IK",
                 length=7, lead=3.0, cuts=LONG))
    S.append(seg("turing_lab", "turing_lab.tscn", "Turing lab", "The reaction-diffusion labyrinth behind the versus screen",
                 length=7, lead=2.0, cuts=LONG))
    S.append(seg("unfurl_lab", "unfurl_lab.tscn", "Unfurl lab", "Paper unrolling, for every scroll in the viewer",
                 length=8, lead=2.0, cuts=LONG))
    out = []
    for s in S:
        if cut not in s["cuts"]:
            continue
        missing = [n for n in s["needs"] if not (ROOT / n).exists()]
        if missing:
            print(f"skip {s['name']}: missing {', '.join(missing)}")
            continue
        if isinstance(s["length"], dict):
            s["length"] = s["length"][cut]
        out.append(s)
    return out


# ------------------------------------------------------------------- recording

def spec_for(s):
    return {"until": s.get("until", ""), "title": s["title"], "sub": s["sub"], "length": s["length"], "lead": s["lead"],
            "fade": 0.6, "caption_for": 4.5, "corner": s["corner"], "events": s["events"]}


def record(s, path_stem, size, fps):
    """One Godot run with the movie writer. Returns the .avi."""
    seg_json = path_stem.with_suffix(".json")
    avi = path_stem.with_suffix(".avi")
    log = path_stem.with_suffix(".log")
    seg_json.write_text(json.dumps(spec_for(s), indent=1, ensure_ascii=False), encoding="utf-8")
    if avi.exists():
        avi.unlink()
    cmd = [str(GODOT), "--screen", SCREEN, "--resolution", size, "--write-movie", str(avi),
           "--fixed-fps", str(fps), "--path", str(VIEWER), "res://" + s["scene"], "--",
           *s["args"], f"--tour={seg_json}"]
    total = s["lead"] + s["length"]
    deadline = 120 + total * 30          # recording runs well under real time in heavy scenes
    t0 = time.time()
    with open(log, "w", encoding="utf-8") as lf:
        lf.write(" ".join(f'"{c}"' if " " in c else c for c in cmd) + "\n\n")
        lf.flush()
        p = subprocess.Popen(cmd, stdout=lf, stderr=subprocess.STDOUT, creationflags=NO_WINDOW)
        try:
            p.wait(timeout=deadline)
        except subprocess.TimeoutExpired:
            p.kill()
            print(f"  {s['name']}: timed out after {deadline:.0f} s (log {log})")
            return None
    if not avi.exists() or avi.stat().st_size < 10000:
        print(f"  {s['name']}: no movie written (exit {p.returncode}; log {log})")
        return None
    errors = [l.strip() for l in log.read_text(encoding="utf-8", errors="replace").splitlines()
              if l.startswith("SCRIPT ERROR") or "Failed to load script" in l]
    if errors:
        print(f"  {s['name']}: script errors, recorded anyway (log {log}):\n    " + "\n    ".join(errors[:4]))
    print(f"  {s['name']}: recorded {total:.0f} s in {time.time() - t0:.0f} s")
    return avi


def has_audio(path):
    probe = shutil.which("ffprobe")
    if not probe:
        return False
    r = subprocess.run([probe, "-v", "error", "-select_streams", "a", "-show_entries", "stream=index",
                        "-of", "csv=p=0", str(path)], capture_output=True, text=True, creationflags=NO_WINDOW)
    return r.stdout.strip() != ""


def encode(s, avi, mp4, size, fps):
    """Trim the lead off and encode one segment to H.264 / AAC at the tour's size."""
    w, h = size.split("x")
    vf = (f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color={s.get('pad', 'fbf8f3')},"
          f"fps={fps},format=yuv420p")
    cmd = [FFMPEG, "-y", "-v", "error", "-ss", f"{s['lead']:.3f}", "-i", str(avi)]
    if has_audio(avi):
        amap = ["-map", "0:a:0"]
    else:
        cmd += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
        amap = ["-map", "1:a:0"]
    if s.get("until") != "finished":            # else the scene ended it, the whole recording kept
        cmd += ["-t", f"{s['length']:.3f}"]
    cmd += ["-map", "0:v:0", *amap, "-vf", vf,
            "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-r", str(fps),
            "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2", "-shortest", str(mp4)]
    r = subprocess.run(cmd, capture_output=True, text=True, creationflags=NO_WINDOW)
    if r.returncode != 0:
        print(f"  {s['name']}: ffmpeg failed:\n{r.stderr}")
        return None
    return mp4


def join(parts, out, crf):
    out.parent.mkdir(parents=True, exist_ok=True)
    lst = out.with_suffix(".txt")
    lst.write_text("".join(f"file '{p.as_posix()}'\n" for p in parts), encoding="utf-8")
    out.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run([FFMPEG, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
                        "-c:v", "libx264", "-preset", "slow", "-crf", str(crf), "-c:a", "copy",
                        "-movflags", "+faststart", str(out)],
                       capture_output=True, text=True, creationflags=NO_WINDOW)
    lst.unlink()
    if r.returncode != 0:
        print(r.stderr)
        return False
    return True


# The README's poster: a 3 x 2 grid of stills from the short cut's segments (name, s in).
POSTER = [("venue_royal_bloods", 7), ("training_montage", 22), ("world_map", 5.8),
          ("kensho_parade", 6), ("dohyo_iri", 6), ("banzuke_ukiyoe_crowd", 6)]


def poster(work, out):
    ins, chains = [], []
    for i, (name, at) in enumerate(POSTER):
        found = sorted(work.glob(f"*_{name}.mp4"))
        if not found:
            print(f"poster: no {name} segment, left as it was")
            return
        ins += ["-ss", str(at), "-i", str(found[0])]
        chains.append(f"[{i}:v]scale=640:360[p{i}]")
    fc = ";".join(chains) + ";[p0][p1][p2]hstack=3[r1];[p3][p4][p5]hstack=3[r2];[r1][r2]vstack=2"
    subprocess.run([FFMPEG, "-y", "-v", "error", *ins, "-filter_complex", fc, "-frames:v", "1", "-q:v", "3",
                    str(out)], creationflags=NO_WINDOW, check=True)
    print(f"wrote {out}")


def web_cut(src, out, limit_mb=9.5):
    """A copy under GitHub's 10 MB attachment cap (free accounts), for dragging into the README on
    github.com, where only uploaded attachments play inline: 960x540, two-pass to fit, mono audio."""
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                str(src)], capture_output=True, text=True, creationflags=NO_WINDOW).stdout)
    audio = 40
    video = int(limit_mb * 8 * 1000 * 0.97 / dur) - audio      # kbit/s, a little headroom for the container
    log = str(out.with_suffix(""))
    base = [FFMPEG, "-y", "-v", "error", "-i", str(src), "-vf", "scale=960:540:flags=lanczos", "-c:v", "libx264",
            "-preset", "slower", "-b:v", f"{video}k", "-passlogfile", log]
    subprocess.run([*base, "-pass", "1", "-an", "-f", "null", "-"], creationflags=NO_WINDOW, check=True)
    subprocess.run([*base, "-pass", "2", "-c:a", "aac", "-b:a", f"{audio}k", "-ac", "1", "-movflags", "+faststart",
                    str(out)], creationflags=NO_WINDOW, check=True)
    for f in out.parent.glob(out.stem + "-*.log*"):
        f.unlink()
    print(f"wrote {out} ({out.stat().st_size / 1e6:.1f} MB, for the README's inline player: drag it in on github.com)")


FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
CRF = 26         # the joined video's x264 quality (segments are kept at 18): toon shading holds up


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--cut", choices=["short", "long"], default="short")
    ap.add_argument("--only", help="record just these segments (comma-separated names), then join")
    ap.add_argument("--list", action="store_true", help="list the cut's segments and quit")
    ap.add_argument("--size", default="1280x720",
                    help="the video's size; Godot records at the project's base size (1280x720), scaled to this")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--fresh", action="store_true", help="record every segment again")
    ap.add_argument("--crf", type=int, default=CRF, help=f"the joined video's x264 CRF (default {CRF}; lower: bigger, sharper)")
    ap.add_argument("--no-join", action="store_true")
    ap.add_argument("--out", help="the joined video (default docs/tour/tour_<cut>.mp4)")
    a = ap.parse_args()

    segs = segments(a.cut)
    if a.list:
        total = 0.0
        for i, s in enumerate(segs):
            total += s["length"]
            print(f"{i:02d} {s['name']:28s} {s['length']:5.1f} s  {s['scene']}  {' '.join(s['args'])}")
        print(f"{len(segs)} segments, {total / 60:.1f} min")
        return
    only = set(a.only.split(",")) if a.only else None
    if only and (unknown := only - {s["name"] for s in segs}):
        sys.exit(f"not in the {a.cut} cut: {', '.join(sorted(unknown))}")
    work = ROOT / "runs/tour" / a.cut
    work.mkdir(parents=True, exist_ok=True)
    parts = []
    left_out = []
    for i, s in enumerate(segs):
        stem = work / f"{i:02d}_{s['name']}"
        mp4 = stem.with_suffix(".mp4")
        key = hashlib.sha1(json.dumps([spec_for(s), s["scene"], s["args"], a.size, a.fps,
                                       s.get("resolution"), s.get("pad")],
                                      sort_keys=True).encode()).hexdigest()[:12]
        keyf = stem.with_suffix(".key")
        if only is not None and s["name"] not in only:     # kept as recorded
            if mp4.exists():
                parts.append(mp4)
            else:
                left_out.append(s["name"])
            continue
        fresh = a.fresh or only is not None or not mp4.exists() \
            or not keyf.exists() or keyf.read_text() != key
        if fresh:
            print(f"[{i + 1}/{len(segs)}] {s['name']} ({s['length']:.0f} s)")
            avi = record(s, stem, s.get("resolution", a.size), a.fps)
            if not avi or not encode(s, avi, mp4, a.size, a.fps):
                continue
            keyf.write_text(key)
            avi.unlink()                       # the MJPEG is big; the mp4 is kept
        parts.append(mp4)
    for old in work.glob("*.mp4"):             # segments renumbered or dropped since
        if old not in parts and (only is None):
            old.unlink()
            old.with_suffix(".key").unlink(missing_ok=True)
    if left_out:
        print(f"not recorded yet, left out: {', '.join(left_out)}")
    if a.no_join or not parts:
        return
    out = Path(a.out) if a.out else ROOT / "docs/tour" / f"tour_{a.cut}.mp4"
    if join(parts, out, a.crf):
        mb = out.stat().st_size / 1e6
        print(f"wrote {out} ({len(parts)} segments, {mb:.1f} MB)")
        if a.cut == "short" and not a.out:
            poster(work, out.with_name("tour_poster.jpg"))
            web_cut(out, ROOT / "runs/tour/tour_short_web.mp4")


if __name__ == "__main__":
    main()
