"""Coverage and the audition page.

`coverage()` is {clip id: {family: [variants]}}. `audition()` writes runs/sound/audition.html:
a row per clip (grouped as the manifest), a column per family, each variant a play button
with its waveform drawn under it (an inline SVG of the envelope) and its measurements; a cell
that misses the manifest's length, attack or loudness is ringed and says why. Space plays the
row under the mouse across families, so the families can be compared clip by clip. Files load
by relative path, so open it from runs/sound/ (any browser)."""

from __future__ import annotations

import html
import json
import os
from pathlib import Path

import numpy as np

from sound import audio, manifest

OUT = manifest.ROOT / "runs" / "sound"


def coverage() -> dict[str, dict[str, list[int]]]:
    fams = manifest.families()
    have = {f: manifest.files(f) for f in fams}
    return {cid: {f: sorted(have[f].get(cid, {})) for f in fams} for cid in manifest.clips()}


def print_coverage() -> None:
    fams = manifest.families()
    cs = manifest.clips()
    cov = coverage()
    w = max(len(c) for c in cs)
    print(f"{'clip':{w}}  " + "  ".join(f"{f[:10]:>10}" for f in fams))
    group = None
    for cid, c in cs.items():
        if c.group != group:
            group = c.group
            print(f"-- {group}")
        cells = []
        for f in fams:
            n = len(cov[cid][f])
            cells.append(f"{'.' if n == 0 else f'{n}/{c.variants}':>10}")
        print(f"{cid:{w}}  " + "  ".join(cells))
    tot = {f: sum(1 for cid in cs if cov[cid][f]) for f in fams}
    print(f"{'clips covered':{w}}  " + "  ".join(f"{tot[f]:>10}" for f in fams) + f"   of {len(cs)}")


def _svg(x: np.ndarray, w: int = 120, h: int = 28) -> str:
    if not len(x):
        return ""
    e = audio.envelope(x, ms=8.0)
    k = max(len(e) // w, 1)
    pts = e[: k * w].reshape(-1, k).max(axis=1) if len(e) >= w else e
    pts = pts / max(float(np.abs(x).max()), 1e-9)
    n = len(pts)
    d = " ".join(f"{i * w / max(n - 1, 1):.1f},{h / 2 - v * h / 2:.1f}" for i, v in enumerate(pts))
    d2 = " ".join(f"{i * w / max(n - 1, 1):.1f},{h / 2 + v * h / 2:.1f}" for i, v in reversed(list(enumerate(pts))))
    return f'<svg width="{w}" height="{h}"><polygon points="{d} {d2}" /></svg>'


def audition(families: list[str] | None = None) -> Path:
    fams = families or manifest.families()
    cs = manifest.clips()
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    group = None
    for cid, c in cs.items():
        if c.group != group:
            group = c.group
            rows.append(f'<tr class="g"><td colspan="{len(fams) + 1}">{html.escape(group)}</td></tr>')
        cells = []
        for f in fams:
            vs = manifest.files(f).get(cid, {})
            items = []
            for n, p in sorted(vs.items()):
                x = audio.read(p)
                s = audio.shape(x)
                bad = manifest.check(c, x)
                rel = os.path.relpath(p, OUT).replace("\\", "/")
                loud = s.loud_m if c.kind == "one" else s.loud_i
                tip = html.escape("; ".join(bad) if bad else "fits the manifest")
                items.append(f'<div class="v{" bad" if bad else ""}" title="{tip}" data-src="{rel}" data-loop="{int(c.kind == "loop")}">'
                             f'<button>{n}</button>{_svg(x)}<small>{len(x) / audio.RATE:.2f}s {s.attack_ms:.0f}ms '
                             f'{loud:.0f}LU</small></div>')
            cells.append(f'<td>{"".join(items) or "<span class=none>—</span>"}</td>')
        spec = (f"{c.kind} · {c.len[0]}–{c.len[1]} s · {c.attack} · {c.loud} LUFS · {c.variants} var")
        rows.append(f'<tr data-id="{cid}"><th><b>{cid}</b><br><small>{html.escape(spec)}</small><br>'
                    f'<small class=n>{html.escape(c.note)}</small></th>{"".join(cells)}</tr>')
    head = "".join(f"<th>{f}</th>" for f in fams)
    page = _PAGE.replace("{HEAD}", head).replace("{ROWS}", "\n".join(rows))
    p = OUT / "audition.html"
    p.write_text(page, encoding="utf-8")
    return p


_HELP = ("Click a number to play (again to stop). <b>Space</b> over a row: play its first variant in each family in turn. "
         "<b>V</b> over a cell: every variant in turn. Ringed: misses the manifest (hover for why). Loops play looped; click to stop.")


def candidates_page(family: str) -> Path:
    """runs/sound/candidates_<family>.html: per clip, the family's variants and every candidate
    `sound_tool.py source` kept, best first (score, length, attack, what counted against it,
    source and licence on hover); green: in use as that variant. Clicking a candidate's "pick"
    copies the command that puts it in."""
    from sound import source
    cs = manifest.clips()
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    have = manifest.files(family)
    for cid in source.queries(family):
        if cid not in cs:
            continue
        c = cs[cid]
        d = source.CANDS / family / cid
        index = json.loads((d / "index.json").read_text(encoding="utf-8")) if (d / "index.json").exists() else []
        cur = []
        for n, p in sorted(have.get(cid, {}).items()):
            rel = os.path.relpath(p, OUT).replace("\\", "/")
            cur.append(f'<div class="v" data-src="{rel}" data-loop="{int(c.kind == 'loop')}"><button>{n}</button></div>')
        items = []
        for e in index:
            p = d / f"c{e['k']}.wav"
            if not p.exists():
                continue
            rel = os.path.relpath(p, OUT).replace("\\", "/")
            cr = e.get("credit", {})
            tip = html.escape(f"{cr.get('name', '')} by {cr.get('author', '')} ({cr.get('licence', '')}) {cr.get('note', '')} | query: {e.get('query', '')}")
            cmd = f"pick {family} {cid} {e['k']}"
            used = f" used" if e.get("variant") else ""
            items.append(f'<div class="v{used}" title="{tip}" data-src="{rel}" data-loop="{int(c.kind == 'loop')}">'
                         f'<button>c{e["k"]}</button><small>{e["score"]:+.1f} {e["length"]:.2f}s {e["attack_ms"]:.0f}ms '
                         f'{html.escape(",".join(e.get("why", [])))}{" → v" + str(e["variant"]) if e.get("variant") else ""}</small>'
                         f'<a class="pk" data-cmd="{cmd}">pick</a></div>')
        spec = f"{c.kind} · {c.len[0]}–{c.len[1]} s · {c.attack} · {c.variants} var"
        rows.append(f'<tr data-id="{cid}"><th><b>{cid}</b><br><small>{html.escape(spec)}</small></th>'
                    f'<td>{"".join(cur) or "<span class=none>—</span>"}</td><td>{"".join(items) or "<span class=none>no candidates</span>"}</td></tr>')
    help_ = (f"{family}: candidates from Freesound, best scored first (the score only knows length, attack, clipping and steadiness: "
             "listen). Green: in use, as the variant after the arrow. <b>pick</b> copies the command that puts one in "
             "(run it in the repo folder). <b>V</b> over a cell plays it through.")
    page = (_PAGE.replace("{HELP}", help_).replace("{HEAD}", "<th>in use</th><th>candidates</th>")
            .replace("{ROWS}", "\n".join(rows)))
    p = OUT / f"candidates_{family}.html"
    p.write_text(page, encoding="utf-8")
    return p


_PAGE = """<!doctype html><meta charset="utf-8"><title>sumo-sim sounds</title>
<style>
body{font:13px system-ui,sans-serif;background:#f4efe6;color:#2b2a33;margin:16px}
table{border-collapse:collapse} td,th{border-bottom:1px solid #ddd3c4;padding:4px 8px;vertical-align:top;text-align:left}
th small{color:#7a7268} .n{font-style:italic}
tr.g td{background:#2b2a33;color:#f4efe6;font-weight:600;text-transform:uppercase;letter-spacing:.08em}
.v{display:inline-flex;align-items:center;gap:4px;margin:2px 6px 2px 0;padding:2px 4px;border-radius:6px;background:#fffaf2}
.v.bad{outline:2px solid #e07a5f} .v.used{outline:2px solid #5fa37a} .v.on{background:#cde7d8}
.pk{cursor:pointer;color:#6c63a8;font-size:11px;text-decoration:underline}
.v button{border:0;border-radius:4px;background:#2b2a33;color:#fff;width:22px;cursor:pointer}
.v small{color:#7a7268;font-size:11px} svg polygon{fill:#6c63a8} .none{color:#bbb}
#help{position:sticky;top:0;background:#f4efe6;padding:6px 0;margin-bottom:8px}
</style>
<div id="help">{HELP}</div>
<table><tr><th>clip</th>{HEAD}</tr>
{ROWS}
</table>
<script>
let cur=null, queue=[], hover=null;
function stop(){ if(cur){cur.a.pause(); cur.el.classList.remove('on'); cur=null;} queue=[]; }
function play(el, then){
  if(cur&&cur.el===el&&!then){stop();return;}
  if(cur){cur.a.pause();cur.el.classList.remove('on');}
  const a=new Audio(el.dataset.src); a.loop=el.dataset.loop==='1'&&!then;
  el.classList.add('on'); cur={a,el};
  a.onended=()=>{el.classList.remove('on'); if(cur&&cur.el===el)cur=null; const n=queue.shift(); if(n) setTimeout(()=>play(n,true),250);};
  if(then&&el.dataset.loop==='1') setTimeout(()=>{if(cur&&cur.el===el){a.pause();a.onended();}},2500);
  a.play();
}
document.querySelectorAll('.v button').forEach(b=>b.onclick=()=>{queue=[];play(b.parentElement);});
document.querySelectorAll('.pk').forEach(a=>a.onclick=()=>{navigator.clipboard.writeText('.venv-voice\\\\Scripts\\\\python.exe scripts\\\\sound_tool.py '+a.dataset.cmd); a.textContent='copied';setTimeout(()=>a.textContent='pick',1200);});
document.addEventListener('mouseover',e=>hover=e.target);
document.addEventListener('keydown',e=>{
  if(!hover) return;
  if(e.code==='Space'){ const tr=hover.closest('tr'); if(!tr) return; e.preventDefault(); stop();
    queue=[...tr.querySelectorAll('td')].map(td=>td.querySelector('.v')).filter(Boolean); const f=queue.shift(); if(f) play(f,true); }
  if(e.code==='KeyV'){ const td=hover.closest('td'); if(!td) return; stop();
    queue=[...td.querySelectorAll('.v')]; const f=queue.shift(); if(f) play(f,true); }
  if(e.code==='Escape') stop();
});
</script>
"""
