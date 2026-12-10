"""Freesound search and preview download (API v2, token auth).

The key: $FREESOUND_KEY, else the first line of sound/.freesound_key (gitignored). Get one at
https://freesound.org/apiv2/apply (free). Token auth reads the catalog and the HQ previews
(OGG ~192 kbps, plenty for game clips); the original files would need OAuth2, not done here.

Each fetch goes to runs/sound/fetch/<slug>/: <id>_<name>.ogg per hit and meta.json, {file name:
credit}, which `sound_tool.py put` picks up so a clip made from it is credited."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KEY_FILE = Path(__file__).resolve().parent / ".freesound_key"
FETCH = ROOT / "runs" / "sound" / "fetch"
API = "https://freesound.org/apiv2"

# Licence names as the search filter wants them -> short tags
LICENCES = {"cc0": "Creative Commons 0", "by": "Attribution", "by-nc": "Attribution NonCommercial"}


def key() -> str:
    k = os.environ.get("FREESOUND_KEY", "").strip()
    if not k and KEY_FILE.exists():
        k = KEY_FILE.read_text(encoding="utf-8").strip().splitlines()[0].strip()
    if not k:
        raise SystemExit(f"no Freesound key: set $FREESOUND_KEY or write it to {KEY_FILE} "
                         "(free at https://freesound.org/apiv2/apply)")
    return k


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")[:60] or "q"


def search(query: str, n: int = 15, licences: tuple[str, ...] = ("cc0", "by"), min_dur: float = 0.0,
           max_dur: float = 10.0, sort: str = "score") -> list[dict]:
    import requests
    lic = " OR ".join(f'"{LICENCES[l]}"' for l in licences)
    params = {"query": query, "page_size": min(n, 150), "sort": sort, "token": key(),
              "filter": f"license:({lic}) duration:[{min_dur} TO {max_dur}]",
              "fields": "id,name,username,license,duration,previews,url,tags,avg_rating,num_downloads"}
    r = requests.get(f"{API}/search/text/", params=params, timeout=30)
    if r.status_code == 404:         # newer API folds text search into /search/
        r = requests.get(f"{API}/search/", params=params, timeout=30)
    r.raise_for_status()
    return r.json().get("results", [])[:n]


def fetch(query: str, n: int = 15, **kw) -> Path:
    """Search and download the previews; returns the folder."""
    import requests
    out = FETCH / slug(query)
    out.mkdir(parents=True, exist_ok=True)
    meta_p = out / "meta.json"
    meta = json.loads(meta_p.read_text(encoding="utf-8")) if meta_p.exists() else {}
    for hit in search(query, n, **kw):
        url = hit["previews"].get("preview-hq-ogg") or hit["previews"].get("preview-hq-mp3")
        ext = ".ogg" if url.endswith(".ogg") else ".mp3"
        name = f"{hit['id']}_{slug(hit['name'])[:40]}{ext}"
        p = out / name
        if not p.exists():
            data = requests.get(url, timeout=60).content
            p.write_bytes(data)
        meta[name] = {"source": "freesound", "id": hit["id"], "name": hit["name"], "author": hit["username"],
                      "licence": hit["license"], "url": hit["url"], "duration": hit["duration"],
                      "tags": hit.get("tags", [])[:12], "query": query,
                      "avg_rating": hit.get("avg_rating"), "num_downloads": hit.get("num_downloads")}
        print(f"  {hit['duration']:6.2f} s  {hit['username'][:16]:16}  {name}")
    meta_p.write_text(json.dumps(meta, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return out


def credit_for(path: Path) -> dict | None:
    """The credit of a fetched file (meta.json beside it), or None."""
    m = Path(path).parent / "meta.json"
    if m.exists():
        return json.loads(m.read_text(encoding="utf-8")).get(Path(path).name)
    return None
