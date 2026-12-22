"""Google Drawings in a Drive folder under sumo-sim/, for the pipelines that draw from them (ukiyoe.py's poses
and faces, icons.py's icons). Runs in .venv-voice, which has the Drive client (voiceover.py's service account);
the callers run it there as a subprocess.

    import drive_drawings as dd
    d = dd.drive()
    for rel, f in dd.drawings(d, dd.folder(d, "icons")).items():   # "stables/volcanics" -> Drive file
        open(rel + ".svg", "wb").write(dd.export(d, f, "image/svg+xml"))
"""
from __future__ import annotations

import sys

import voiceover as v

DRAWING = "application/vnd.google-apps.drawing"
drive = v.drive


def folder(d, *path: str) -> str:
    """The id of the folder sumo-sim/<path...> (exits if it isn't shared with the service account)."""
    ids = {f["id"] for f in v._list(d, f"mimeType='{v.FOLDER}' and name='sumo-sim'")}
    for name in path:
        ids = {f["id"] for f in v._list(d, f"mimeType='{v.FOLDER}' and name='{name}'")
               if ids & set(f.get("parents", []))}
        if not ids:
            sys.exit(f"No Drive folder sumo-sim/{'/'.join(path)} shared with the service account")
    return next(iter(ids))


def drawings(d, folder_id: str, recurse: bool = True, key=lambda name: name, _prefix: str = "") -> dict[str, dict]:
    """Every Google Drawing in the folder (and its subfolders, as "sub/name"), by key(name). Two of one key (a
    rename): the newest wins, with a warning."""
    out: dict[str, dict] = {}
    for f in v.folder_files(d, folder_id):
        if f["mimeType"] == v.FOLDER and recurse:
            out.update(drawings(d, f["id"], True, key, _prefix + key(f["name"]) + "/"))
        elif f["mimeType"] == DRAWING:
            k = _prefix + key(f["name"])
            if k in out:
                print("! two drawings named", k, "- keeping the newer")
            if k not in out or f["modifiedTime"] > out[k]["modifiedTime"]:
                out[k] = f
    return out


def export(d, f: dict, mime: str = "image/svg+xml") -> bytes:
    """A drawing exported as `mime` (image/svg+xml, image/png, application/pdf), through its export link: files.export
    refuses anything over 10 MB (an embedded reference print)."""
    link = d.files().get(fileId=f["id"], fields="exportLinks").execute()["exportLinks"][mime]
    resp, data = d._http.request(link)
    if resp.status != 200:
        sys.exit(f"export of {f['name']} as {mime} failed: {resp.status}")
    return data
