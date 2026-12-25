"""The review page: models that were too big, what was done, and buttons to record your call."""
from __future__ import annotations

import html
import json
import os
import time

from .config import Config

LABELS = {
    "fits": "Fits as is", "rotated": "Turned to fit", "repacked": "Parts laid out again",
    "scaled": "Shrunk to fit", "redesign": "Too big to shrink", "skipped-version": "Another version fits",
    "error": "Couldn't read",
}

CSS = """
body{font:15px/1.45 -apple-system,BlinkMacSystemFont,Segoe UI,sans-serif;margin:0;background:#f5f5f7;color:#1d1d1f}
header{padding:18px 24px;background:#fff;border-bottom:1px solid #ddd;position:sticky;top:0;z-index:2}
h1{font-size:20px;margin:0 0 4px} h2{font-size:17px;margin:26px 24px 10px}
.sub{color:#666;font-size:13px}
.card{background:#fff;border-radius:12px;margin:10px 24px;padding:14px 16px;box-shadow:0 1px 3px rgba(0,0,0,.08);display:flex;gap:16px;flex-wrap:wrap}
.thumbs{display:flex;gap:6px;flex-wrap:wrap} .thumbs figure{margin:0;text-align:center;font-size:12px;color:#666}
.thumbs img{width:170px;height:170px;object-fit:contain;border:1px solid #eee;border-radius:8px;background:#fff}
.info{flex:1;min-width:260px} .name{font-weight:600;font-size:16px}
.tag{display:inline-block;font-size:12px;padding:2px 8px;border-radius:10px;margin-left:6px;vertical-align:2px}
.t-scaled{background:#fff3cd}.t-redesign{background:#f8d7da}.t-error{background:#f8d7da}
.t-fits,.t-rotated,.t-repacked{background:#d1f2dd}.t-skipped-version{background:#e2e3f3}
ul{margin:6px 0 6px 18px;padding:0} code{font-size:12px;word-break:break-all;color:#444}
.choices button{margin:6px 6px 0 0;padding:6px 12px;border-radius:8px;border:1px solid #bbb;background:#fff;cursor:pointer;font-size:14px}
.choices button.on{background:#0a84ff;color:#fff;border-color:#0a84ff}
textarea{width:100%;box-sizing:border-box;margin-top:8px;border-radius:8px;border:1px solid #ccc;padding:6px;font:inherit;min-height:38px}
table{border-collapse:collapse;margin:0 24px 30px;background:#fff;border-radius:10px;overflow:hidden;font-size:13px}
td,th{padding:6px 10px;border-bottom:1px solid #eee;text-align:left;vertical-align:top}
#copy{padding:8px 14px;border-radius:8px;border:0;background:#0a84ff;color:#fff;font-size:14px;cursor:pointer}
.empty{margin:10px 24px;color:#666}
"""

JS = """
const KEY='3dprint-watcher-decisions';
let d=JSON.parse(localStorage.getItem(KEY)||'{}');
function save(){localStorage.setItem(KEY,JSON.stringify(d));}
document.querySelectorAll('.card[data-id]').forEach(c=>{
  const id=c.dataset.id; const cur=d[id]||{};
  c.querySelectorAll('.choices button').forEach(b=>{
    if(cur.choice===b.dataset.v) b.classList.add('on');
    b.onclick=()=>{d[id]=Object.assign(d[id]||{},{choice:b.dataset.v,name:c.dataset.name,path:c.dataset.path});
      c.querySelectorAll('.choices button').forEach(x=>x.classList.toggle('on',x===b));save();};
  });
  const t=c.querySelector('textarea'); t.value=cur.note||'';
  t.oninput=()=>{d[id]=Object.assign(d[id]||{},{note:t.value,name:c.dataset.name,path:c.dataset.path});save();};
});
document.getElementById('copy').onclick=()=>{
  const words={ok:'shrunk copy is fine',redesign:'needs a redesign',ignore:'ignore it'};
  const lines=Object.values(d).filter(x=>x.choice||x.note).map(x=>`- ${x.name}: ${words[x.choice]||'no choice'}${x.note?' ('+x.note+')':''}\\n  ${x.path}`);
  const txt='3dprint-watcher review:\\n'+(lines.join('\\n')||'(nothing marked yet)');
  navigator.clipboard.writeText(txt).then(()=>{document.getElementById('copy').textContent='Copied, paste it to Claude';});
};
"""


def _rel(p: str, base: str) -> str:
    return html.escape(os.path.relpath(p, base).replace(os.sep, "/"))


def _card(r: dict, base: str, interactive: bool) -> str:
    st = r.get("status", "?")
    thumbs = []
    if r.get("thumb_before") and os.path.exists(r["thumb_before"]):
        thumbs.append(f'<figure><img src="{_rel(r["thumb_before"], base)}"><figcaption>Original</figcaption></figure>')
    for i, a in enumerate(r.get("thumb_after") or []):
        if os.path.exists(a):
            cap = "Print-ready copy" + (f" {i + 1}" if len(r["thumb_after"]) > 1 else "")
            thumbs.append(f'<figure><img src="{_rel(a, base)}"><figcaption>{cap}</figcaption></figure>')
    size = " x ".join(f"{v:g}" for v in r.get("size_mm", [])) + " mm" if r.get("size_mm") else ""
    notes = "".join(f"<li>{html.escape(n)}</li>" for n in r.get("notes", []))
    if r.get("resolved_by"):
        notes += f"<li>Another version now fits: {html.escape(os.path.basename(r['resolved_by']))}</li>"
    outs = "".join(f"<div><code>{html.escape(o)}</code></div>" for o in r.get("outputs", []))
    choices = ""
    if interactive:
        choices = ('<div class="choices">'
                   + ('<button data-v="ok">Shrunk copy is fine</button>' if st == "scaled" else "")
                   + '<button data-v="redesign">Needs a redesign</button><button data-v="ignore">Ignore</button>'
                   + '</div><textarea placeholder="Note for Claude (optional)"></textarea>')
    return (f'<div class="card" data-id="{html.escape(r["id"])}" data-name="{html.escape(r["name"])}" '
            f'data-path="{html.escape(r["path"])}"><div class="thumbs">{"".join(thumbs)}</div>'
            f'<div class="info"><div class="name">{html.escape(r["name"])}'
            f'<span class="tag t-{st}">{LABELS.get(st, st)}</span></div>'
            f'<div class="sub">{html.escape(os.path.dirname(r["path"]))} · original {size} · {html.escape(r.get("processed_at", ""))}</div>'
            f'<ul>{notes}</ul>{("<div class=sub>Print-ready file:</div>" + outs) if outs else ""}{choices}</div></div>')


def write_review(state, cfg: Config) -> str:
    base = cfg.review_dir
    os.makedirs(base, exist_ok=True)
    recs = sorted(state.files.values(), key=lambda r: r.get("processed_at", ""), reverse=True)
    recs = [r for r in recs if os.path.exists(r.get("path", "")) or r.get("needs_review")]
    review = [r for r in recs if r.get("needs_review") and not r.get("resolved_by")]
    resolved = [r for r in recs if r.get("resolved_by") or r.get("status") == "skipped-version"]
    done = [r for r in recs if r not in review and r not in resolved]
    parts = [f"<!doctype html><html><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
             f"<title>3dprint-watcher review</title><style>{CSS}</style></head><body><header>"
             f"<h1>3dprint-watcher review</h1><div class=sub>Folder: {html.escape(cfg.watch_folder)} · "
             f"bed {cfg.bed_x:g} x {cfg.bed_y:g} x {cfg.bed_z:g} mm, {cfg.margin:g} mm margin · updated "
             f"{time.strftime('%Y-%m-%d %H:%M')}</div><p><button id=copy>Copy my answers for Claude</button></p></header>"]
    parts.append(f"<h2>Too big: needs your look ({len(review)})</h2>")
    parts += [_card(r, base, True) for r in review] or ["<p class=empty>Nothing to review.</p>"]
    if resolved:
        parts.append(f"<h2>Too big, but another version fits ({len(resolved)})</h2>")
        parts += [_card(r, base, False) for r in resolved]
    parts.append(f"<h2>Handled automatically ({len(done)})</h2>")
    if done:
        rows = "".join(
            f"<tr><td>{html.escape(r['name'])}</td><td>{LABELS.get(r.get('status'), r.get('status'))}</td>"
            f"<td>{html.escape('; '.join(r.get('notes', []) + (r.get('chamfer') or {}).get('notes', [])) or 'chamfered')}</td>"
            f"<td>{''.join('<code>' + html.escape(os.path.basename(o)) + '</code><br>' for o in r.get('outputs', []))}</td></tr>"
            for r in done)
        parts.append(f"<table><tr><th>File</th><th>Result</th><th>Notes</th><th>Print-ready copy</th></tr>{rows}</table>")
    else:
        parts.append("<p class=empty>Nothing yet.</p>")
    parts.append(f"<script>{JS}</script></body></html>")
    path = os.path.join(base, "review.html")
    with open(path + ".tmp", "w") as f:
        f.write("".join(parts))
    os.replace(path + ".tmp", path)
    with open(os.path.join(base, "review.json"), "w") as f:
        json.dump(review, f, indent=1, default=str)
    return path
