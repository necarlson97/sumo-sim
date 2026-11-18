"""Pick an announcer script from Google Drive, build it, and watch or render it.

    .venv-voice\\Scripts\\python.exe scripts\\voiceover.py              numbered list, pick one, watch
    ... --pick 2                    pick without the menu (number or name)
    ... --render [--fps 30] [--size 1920x1080]   render a WebM instead of watching

The scripts are the Google Docs (or .txt files) in the Drive folder
sumo-sim/scripts (or --folder ID), read with the service-account key
my-claude-*.json (in voiceover/ or the repo root, gitignored; or set
SUMO_SA_KEY). A picked script is mirrored to voiceover/<name>/script.txt,
along with its recording when the folder has one: an audio file named like
the doc ("Test Script.wav", .m4a, ...), plus any files its [take: ...] cues
name. Without a recording the bebebese babble voice stands in.

Watching: builds the timeline (scripts/announce.py's work), opens the Godot
announcer viewer on it, then polls Drive every --poll seconds. When the doc
or its audio changes it re-downloads and rebuilds, and the open viewer reloads
the timeline by itself, keeping its place. When the viewer's own code or art
changes (godot_viewer/ scripts, scenes, shaders; assets/), it restarts the
viewer, which comes back at the same time, paused or playing as it was, in
the same window spot (a state file, voiceover/<name>/.viewer_state.json).
--no-restart turns that off. Closing the viewer ends it.

Rendering: builds, runs Godot's Movie Maker (every frame, with the audio) to
voiceover/<name>/<name>.avi, then ffmpeg to <name>.webm (VP9 + Opus).

Godot: the Steam editor binary on Windows, `godot` elsewhere; override with
the GODOT environment variable.
"""

from __future__ import annotations

import argparse
import glob
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from announce import script as script_mod  # noqa: E402
from announce import timeline  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
VOICEOVER = ROOT / "voiceover"
SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]
DOC = "application/vnd.google-apps.document"
FOLDER = "application/vnd.google-apps.folder"
AUDIO_EXTS = timeline.AUDIO_EXTS
WIN_GODOT = r"F:\Program Files (x86)\SteamLibrary\steamapps\common\Godot Engine\godot.windows.opt.tools.64.exe"


# ---------------------------------------------------------------- drive

def drive():
    from google.oauth2 import service_account
    from googleapiclient.discovery import build
    key = os.environ.get("SUMO_SA_KEY") or next(
        iter(sorted(glob.glob(str(VOICEOVER / "my-claude-*.json")) + glob.glob(str(ROOT / "my-claude-*.json")))), None)
    if not key:
        sys.exit("No service-account key: put my-claude-*.json in voiceover/ or set SUMO_SA_KEY")
    creds = service_account.Credentials.from_service_account_file(key, scopes=SCOPES)
    return build("drive", "v3", credentials=creds, cache_discovery=False)


def _list(d, q: str) -> list[dict]:
    out, token = [], None
    while True:
        r = d.files().list(q=q + " and trashed=false", pageSize=200, pageToken=token,
                           fields="nextPageToken, files(id, name, mimeType, modifiedTime, parents)",
                           supportsAllDrives=True, includeItemsFromAllDrives=True).execute()
        out += r.get("files", [])
        token = r.get("nextPageToken")
        if not token:
            return out


def find_folder(d) -> str:
    """The id of a folder 'scripts' inside a folder 'sumo-sim'."""
    parents = {f["id"] for f in _list(d, f"mimeType='{FOLDER}' and name='sumo-sim'")}
    for f in _list(d, f"mimeType='{FOLDER}' and name='scripts'"):
        if parents & set(f.get("parents", [])):
            return f["id"]
    sys.exit("No Drive folder sumo-sim/scripts shared with the service account (or pass --folder ID)")


def folder_files(d, folder: str) -> list[dict]:
    return sorted(_list(d, f"'{folder}' in parents"), key=lambda f: f["name"].lower())


def scripts_in(files: list[dict]) -> list[dict]:
    return [f for f in files if f["mimeType"] == DOC or f["name"].lower().endswith(".txt")]


def read_text(d, f: dict) -> str:
    if f["mimeType"] == DOC:
        data = d.files().export(fileId=f["id"], mimeType="text/plain").execute()
    else:
        data = d.files().get_media(fileId=f["id"]).execute()
    return data.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")


def download(d, f: dict, dest: Path) -> None:
    from googleapiclient.http import MediaIoBaseDownload
    buf = io.BytesIO()
    req = d.files().get_media(fileId=f["id"])
    dl = MediaIoBaseDownload(buf, req)
    done = False
    while not done:
        _, done = dl.next_chunk()
    tmp = dest.with_suffix(dest.suffix + ".part")
    tmp.write_bytes(buf.getvalue())
    tmp.replace(dest)


# ---------------------------------------------------------------- mirror

def slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", Path(name).stem.lower() if name.lower().endswith(".txt") else name.lower())
    return s.strip("_") or "script"


def audio_for(doc: dict, text: str, files: list[dict]) -> dict[str, dict]:
    """Local file name -> Drive file: the doc's own recording and its [take:] files."""
    stem = Path(doc["name"]).stem if doc["name"].lower().endswith(".txt") else doc["name"]
    out = {}
    for f in files:
        p = Path(f["name"])
        if p.suffix.lower() in AUDIO_EXTS and p.stem == stem:
            out["script" + p.suffix.lower()] = f
    try:
        takes = [c.arg.strip() for c in script_mod.parse(text).items
                 if isinstance(c, script_mod.Cue) and c.name == "take" and c.arg.strip().lower() != "bebebese"]
    except script_mod.ScriptError:
        takes = []
    by_name = {f["name"]: f for f in files}
    for t in takes:
        if t in by_name:
            out[t] = by_name[t]
    return out


class Mirror:
    """voiceover/<slug>/ kept in step with one Drive script and its audio."""

    def __init__(self, d, folder: str, doc: dict):
        self.d = d
        self.folder = folder
        self.doc = doc
        self.dir = VOICEOVER / slug(doc["name"])
        self.dir.mkdir(parents=True, exist_ok=True)
        self.script = self.dir / "script.txt"
        self.stamps: dict[str, str] = {}

    def sync(self) -> bool:
        """Fetch what changed on Drive; True if anything did."""
        files = folder_files(self.d, self.folder)
        doc = next((f for f in files if f["id"] == self.doc["id"]), None)
        if doc is None:
            print(f"{self.doc['name']} is gone from Drive")
            return False
        changed = False
        if self.stamps.get(doc["id"]) != doc["modifiedTime"] or not self.script.exists():
            text = read_text(self.d, doc)
            if not self.script.exists() or self.script.read_text(encoding="utf-8") != text:
                self.script.write_text(text, encoding="utf-8")
                changed = True
            self.stamps[doc["id"]] = doc["modifiedTime"]
        text = self.script.read_text(encoding="utf-8")
        wanted = audio_for(doc, text, files)
        for local, f in wanted.items():
            dest = self.dir / local
            if self.stamps.get(f["id"]) != f["modifiedTime"] or not dest.exists():
                print(f"  downloading {f['name']} ...", flush=True)
                download(self.d, f, dest)
                self.stamps[f["id"]] = f["modifiedTime"]
                changed = True
        # a recording removed from Drive: drop the stale local copy
        for ext in AUDIO_EXTS:
            p = self.dir / ("script" + ext)
            if p.exists() and p.name not in wanted:
                p.unlink()
                changed = True
        return changed

    def build(self) -> Path | None:
        out = self.script.with_suffix(".timeline.json")
        t0 = time.time()
        try:
            sc = script_mod.parse(self.script.read_text(encoding="utf-8"))
            tl = timeline.build(sc, self.script)
        except Exception as e:          # keep watching through typos
            print(f"  build failed: {e}")
            return None
        tl["script"] = str(self.script).replace("\\", "/")
        tl["source"] = self.doc["name"]
        out.write_text(json.dumps(tl, indent=1, ensure_ascii=False), encoding="utf-8")
        print(f"  built {out.name}: {tl['duration']:.1f} s, {len(tl['cards'])} cards, "
              f"{len(tl['events'])} events ({time.time() - t0:.1f} s)")
        for r in tl["report"]:
            print("    - " + r)
        return out


# ---------------------------------------------------------------- godot

def godot() -> str:
    exe = os.environ.get("GODOT") or (WIN_GODOT if os.name == "nt" else shutil.which("godot"))
    if not exe or not Path(exe).exists() and not shutil.which(exe):
        sys.exit("Godot not found: set the GODOT environment variable")
    return exe


VIEWER_EXTS = {".gd", ".tscn", ".tres", ".gdshader", ".gdshaderinc", ".png", ".json", ".ttf"}


def viewer_files() -> dict[str, float]:
    """mtime of everything the viewer loads: its project (not the .godot cache) and assets/."""
    out = {}
    for base in (ROOT / "godot_viewer", ROOT / "assets"):
        for dirpath, dirs, files in os.walk(base):
            dirs[:] = [x for x in dirs if not x.startswith(".")]
            for f in files:
                if Path(f).suffix.lower() in VIEWER_EXTS:
                    p = os.path.join(dirpath, f)
                    try:
                        out[p] = os.path.getmtime(p)
                    except OSError:
                        pass
    return out


def view(tl: Path, state: Path | None = None) -> subprocess.Popen:
    cmd = [godot(), "--path", str(ROOT / "godot_viewer"), "res://announcer.tscn", "--", f"--timeline={tl}"]
    if state:
        cmd.append(f"--state={state}")
    return subprocess.Popen(cmd)


def render(tl: Path, name: str, out_dir: Path, fps: int, size: str | None) -> Path:
    avi = out_dir / f"{name}.avi"
    cmd = [godot(), "--path", str(ROOT / "godot_viewer"), "--write-movie", str(avi), "--fixed-fps", str(fps)]
    if size:
        cmd += ["--resolution", size]
    cmd += ["res://announcer.tscn", "--", f"--timeline={tl}"]
    print(f"rendering {avi.name} at {fps} fps ...", flush=True)
    subprocess.run(cmd, check=True)
    webm = avi.with_suffix(".webm")
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        print(f"ffmpeg not on PATH: left {avi}")
        return avi
    print(f"encoding {webm.name} ...", flush=True)
    subprocess.run([ffmpeg, "-v", "error", "-y", "-i", str(avi), "-c:v", "libvpx-vp9", "-b:v", "0",
                    "-crf", "30", "-row-mt", "1", "-c:a", "libopus", "-b:a", "128k", str(webm)], check=True)
    avi.unlink()
    return webm


# ---------------------------------------------------------------- main

def choose(docs: list[dict], pick: str | None) -> dict:
    if pick:
        if pick.isdigit() and 1 <= int(pick) <= len(docs):
            return docs[int(pick) - 1]
        for f in docs:
            if f["name"].lower() == pick.lower() or slug(f["name"]) == slug(pick):
                return f
        sys.exit(f"No script {pick!r}")
    for i, f in enumerate(docs, 1):
        print(f"  {i}. {f['name']}   (edited {f['modifiedTime'][:16].replace('T', ' ')} UTC)")
    while True:
        a = input("Script number (q to quit): ").strip()
        if a.lower() in ("q", "quit", ""):
            sys.exit(0)
        if a.isdigit() and 1 <= int(a) <= len(docs):
            return docs[int(a) - 1]
        print("  not on the list")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--folder", help="Drive folder id (default: find sumo-sim/scripts)")
    ap.add_argument("--pick", help="script number or name, skipping the menu")
    ap.add_argument("--render", action="store_true", help="render a WebM instead of watching")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--size", help="render size, e.g. 1920x1080 (default: the project's 1280x720)")
    ap.add_argument("--poll", type=float, default=3.0, help="seconds between Drive checks while watching")
    ap.add_argument("--no-restart", action="store_true", help="don't restart the viewer when its code changes")
    args = ap.parse_args()

    d = drive()
    folder = args.folder or find_folder(d)
    docs = scripts_in(folder_files(d, folder))
    if not docs:
        sys.exit("No scripts (Google Docs or .txt) in the Drive folder")
    if not args.pick:
        print("Scripts in sumo-sim/scripts:")
    doc = choose(docs, args.pick)
    m = Mirror(d, folder, doc)
    print(f"{doc['name']} -> {m.dir}")
    m.sync()
    tl = m.build()
    if tl is None:
        sys.exit(1)

    if args.render:
        out = render(tl, m.dir.name, m.dir, args.fps, args.size)
        print(f"done: {out}")
        return

    state = m.dir / ".viewer_state.json"
    state.unlink(missing_ok=True)       # a fresh run starts from the top
    proc = view(tl, state)
    seen = viewer_files()
    changed_at = None                   # when viewer files were last seen changing
    next_drive = time.time() + args.poll
    print(f"watching Drive every {args.poll:g} s" + ("" if args.no_restart else ", and the viewer's code")
          + "; close the viewer (or Ctrl+C) to stop")
    try:
        while proc.poll() is None:
            time.sleep(0.5)
            if not args.no_restart:
                now = viewer_files()
                if now != seen:
                    seen = now
                    changed_at = time.time()
                elif changed_at and time.time() - changed_at > 1.0:   # settled: editors save in bursts
                    changed_at = None
                    print(time.strftime("%H:%M:%S") + " viewer code changed: restarting the viewer", flush=True)
                    proc.terminate()
                    proc.wait()
                    proc = view(tl, state)
            if time.time() >= next_drive:
                next_drive = time.time() + args.poll
                try:
                    if m.sync():
                        print(time.strftime("%H:%M:%S") + f" {doc['name']} changed:", flush=True)
                        m.build()
                except Exception as e:      # network blips: try again next poll
                    print(f"  drive check failed: {e}")
    except KeyboardInterrupt:
        proc.terminate()


if __name__ == "__main__":
    main()
