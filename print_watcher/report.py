"""The review page.

Models are grouped by similar file names ("lid_v1", "lid v2 (1)" -> "lid"); each group opens and
closes. You can give any model a category and put models into groups of your own; those choices are
kept in the watcher's database by file fingerprint, so they survive renames and moves.

Two copies of the page:
  * live: http://127.0.0.1:8765/ while the watcher runs. Choices are saved on this Mac.
  * file: "_3dprint-watcher/review.html" in the watched folder (readable from the phone). Choices
    made there are kept only in that browser.
"""
from __future__ import annotations

import html
import json
import os
import time

from .config import Config
from .versions import model_key

LABELS = {
    "fits": "Fits as is", "rotated": "Turned to fit", "repacked": "Parts laid out again",
    "scaled": "Shrunk to fit", "redesign": "Too big to shrink", "skipped-version": "Another version fits",
    "error": "Couldn't read",
}


def _section(r: dict) -> str:
    if r.get("needs_review") and not r.get("resolved_by"):
        return "review"
    if r.get("resolved_by") or r.get("status") == "skipped-version":
        return "resolved"
    return "done"


def page_data(state, cfg: Config, live: bool) -> dict:
    base = cfg.review_dir
    items = []
    for r in state.records():
        if not os.path.exists(r.get("path", "")):
            continue
        def url(p):
            if not p or not os.path.exists(p):
                return None
            return ("/img/" + os.path.basename(p)) if live else os.path.relpath(p, base).replace(os.sep, "/")
        items.append({
            "sha": r["sha"], "name": r["name"], "path": r["path"],
            "folder": os.path.relpath(os.path.dirname(r["path"]), cfg.watch_folder)
            if r["path"].startswith(cfg.watch_folder) else os.path.dirname(r["path"]),
            "status": r.get("status"), "label": LABELS.get(r.get("status"), r.get("status")),
            "section": _section(r), "auto_group": model_key(r["name"]),
            "size": r.get("size_mm"), "notes": r.get("notes", []) + (r.get("chamfer") or {}).get("notes", []),
            "resolved_by": os.path.basename(r["resolved_by"]) if r.get("resolved_by") else None,
            "outputs": r.get("outputs", []), "processed_at": r.get("processed_at", ""),
            "before": url(r.get("thumb_before")), "after": [u for u in map(url, r.get("thumb_after") or []) if u],
        })
    items.sort(key=lambda i: (i["auto_group"], i["name"].lower()))
    return {"items": items, "meta": state.user_meta(), "ui": state.ui(), "live": live,
            "folder": cfg.watch_folder, "bed": [cfg.bed_x, cfg.bed_y, cfg.bed_z], "margin": cfg.margin,
            "port": cfg.review_port, "updated": time.strftime("%Y-%m-%d %H:%M")}


CSS = """
:root{color-scheme:light dark;--bg:light-dark(#f4f4f6,#16171a);--card:light-dark(#fff,#222429);--ink:light-dark(#1d1d1f,#ececf0);
--mute:light-dark(#666,#a0a3aa);--line:light-dark(#e3e3e8,#34363c);--acc:#0a84ff}
*{box-sizing:border-box;min-width:0}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.45 -apple-system,BlinkMacSystemFont,Segoe UI,sans-serif}
header{position:sticky;top:0;z-index:3;background:var(--card);border-bottom:1px solid var(--line);padding:12px 20px}
h1{font-size:20px;margin:0}.sub{color:var(--mute);font-size:13px}
.bar{display:flex;flex-wrap:wrap;gap:8px;margin-top:10px;align-items:center}
input,select,button,textarea{font:inherit;font-size:14px;border-radius:8px;border:1px solid var(--line);background:var(--card);color:var(--ink);padding:6px 10px}
button{cursor:pointer}button.pri{background:var(--acc);color:#fff;border-color:var(--acc)}
.tabs{display:flex;gap:6px;margin-top:10px;flex-wrap:wrap}.tabs button.on{background:var(--acc);color:#fff;border-color:var(--acc)}
main{padding:10px 20px 60px;max-width:1300px;margin:0 auto}
details.group{background:var(--card);border:1px solid var(--line);border-radius:12px;margin:10px 0}
details.group>summary{padding:10px 14px;cursor:pointer;font-weight:600;list-style:none;display:flex;gap:10px;align-items:center}
details.group>summary::before{content:"▸";transition:transform .15s}details.group[open]>summary::before{transform:rotate(90deg)}
.gcount{color:var(--mute);font-weight:400;font-size:13px}.gtag{font-size:12px;padding:1px 8px;border-radius:10px;background:light-dark(#eef,#2b2f45)}
.card{display:flex;gap:14px;flex-wrap:wrap;padding:12px 14px;border-top:1px solid var(--line)}
.solo{background:var(--card);border:1px solid var(--line);border-radius:12px;margin:10px 0}
.thumbs{display:flex;gap:6px;flex-wrap:wrap}.thumbs figure{margin:0;text-align:center;font-size:11px;color:var(--mute)}
.thumbs img{width:150px;height:150px;object-fit:contain;border:1px solid var(--line);border-radius:8px;background:#fff}
.info{flex:1;min-width:260px}.name{font-weight:600}.tag{font-size:12px;padding:2px 8px;border-radius:10px;margin-left:6px}
.t-scaled{background:#fff3cd;color:#5a4500}.t-redesign,.t-error{background:#f8d7da;color:#6b1a20}.t-fits,.t-rotated,.t-repacked{background:#d1f2dd;color:#14532d}.t-skipped-version{background:#e2e3f3;color:#2b2f6b}
ul{margin:6px 0 6px 18px;padding:0}code{font-size:12px;overflow-wrap:anywhere;color:var(--mute)}
.row{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px;align-items:center}.choice.on{background:var(--acc);color:#fff;border-color:var(--acc)}
textarea{width:100%;min-height:36px;margin-top:6px}.sel{width:18px;height:18px}
.banner{background:#fff3cd;color:#5a4500;padding:8px 20px;font-size:13px}.empty{color:var(--mute);padding:20px 0}
@media(max-width:600px){.thumbs img{width:110px;height:110px}}
"""

JS = r"""
const D=JSON.parse(document.getElementById('data').textContent);
const LS='3dprint-watcher-v2';
let local={};try{local=JSON.parse(localStorage.getItem(LS)||'{}')}catch(e){}
const meta=Object.assign({},D.meta,D.live?{}:(local.meta||{}));
const ui=Object.assign({},D.ui,D.live?{}:(local.ui||{}));
let tab=ui.__tab||'review',q='',cat='__all',sel=new Set();
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
async function save(kind,body){
  if(D.live){try{await fetch('/api/'+kind,{method:'POST',headers:{'Content-Type':'application/json','X-PW':'1'},body:JSON.stringify(body)})}catch(e){alert('Not saved: is 3dprint-watcher running?')}}
  else{local.meta=local.meta||{};local.ui=local.ui||{};
    if(kind==='meta'){local.meta[body.sha]=Object.assign(local.meta[body.sha]||{},body)}else{local.ui[body.key]=body.value}
    try{localStorage.setItem(LS,JSON.stringify(local))}catch(e){}}
}
function setMeta(sha,f){meta[sha]=Object.assign(meta[sha]||{},f);save('meta',Object.assign({sha},f));}
function setUi(k,v){ui[k]=v;save('ui',{key:k,value:v});}
const gkey=i=>(meta[i.sha]||{}).group_name||i.auto_group;
function cats(){return [...new Set(Object.values(meta).map(m=>m&&m.category).filter(Boolean))].sort()}
function groupsList(){return [...new Set(Object.values(meta).map(m=>m&&m.group_name).filter(Boolean))].sort()}
function card(i){
  const m=meta[i.sha]||{};
  const th=[i.before?`<figure><img loading=lazy src="${esc(i.before)}"><figcaption>Original</figcaption></figure>`:'']
    .concat(i.after.map((a,k)=>`<figure><img loading=lazy src="${esc(a)}"><figcaption>Print-ready${i.after.length>1?' '+(k+1):''}</figcaption></figure>`)).join('');
  const size=i.size?i.size.join(' x ')+' mm':'';
  const notes=i.notes.map(n=>`<li>${esc(n)}</li>`).join('')+(i.resolved_by?`<li>Another version fits: ${esc(i.resolved_by)}</li>`:'');
  const outs=i.outputs.map(o=>`<div><code>${esc(o)}</code></div>`).join('');
  const dec=i.section==='review'?`<div class=row>${i.status==='scaled'?`<button class="choice${m.decision==='ok'?' on':''}" data-d=ok>Shrunk copy is fine</button>`:''}<button class="choice${m.decision==='redesign'?' on':''}" data-d=redesign>Needs a redesign</button><button class="choice${m.decision==='ignore'?' on':''}" data-d=ignore>Ignore</button></div>`:'';
  return `<div class=card data-sha="${i.sha}"><input type=checkbox class=sel ${sel.has(i.sha)?'checked':''} aria-label="Select ${esc(i.name)}"><div class=thumbs>${th}</div>
  <div class=info><div class=name>${esc(i.name)}<span class="tag t-${esc(i.status)}">${esc(i.label)}</span></div>
  <div class=sub>${esc(i.folder)} · ${esc(size)} · ${esc(i.processed_at)}</div><ul>${notes}</ul>
  ${outs?'<div class=sub>Print-ready file:</div>'+outs:''}
  <div class=row><label class=sub>Category <input list=catlist class=cat value="${esc(m.category||'')}" placeholder="none"></label>
  <label class=sub>Group <input list=grplist class=grp value="${esc(m.group_name||'')}" placeholder="${esc(i.auto_group)}"></label></div>
  ${dec}${i.section==='review'?`<textarea class=note placeholder="Note for Claude (optional)">${esc(m.note||'')}</textarea>`:''}</div></div>`;
}
function render(){
  const its=D.items.filter(i=>i.section===tab).filter(i=>{
    const m=meta[i.sha]||{};if(cat==='__none'&&m.category)return false;if(cat!=='__all'&&cat!=='__none'&&m.category!==cat)return false;
    return !q||(i.name+' '+i.folder+' '+(m.category||'')+' '+gkey(i)).toLowerCase().includes(q)});
  const groups={};its.forEach(i=>(groups[gkey(i)]=groups[gkey(i)]||[]).push(i));
  const keys=Object.keys(groups).sort((a,b)=>a.localeCompare(b));
  document.getElementById('list').innerHTML=keys.length?keys.map(k=>{
    const g=groups[k];if(g.length===1&&!(meta[g[0].sha]||{}).group_name)return `<div class=solo>${card(g[0])}</div>`;
    const own=g.some(i=>(meta[i.sha]||{}).group_name===k);const key=tab+'|'+k;const open=ui[key]===true;
    return `<details class=group data-k="${esc(key)}" ${open?'open':''}><summary>${esc(k)} <span class=gcount>${g.length} files</span>${own?'<span class=gtag>your group</span>':''}</summary>${g.map(card).join('')}</details>`}).join(''):'<p class=empty>Nothing here.</p>';
  const n=s=>D.items.filter(i=>i.section===s).length;
  document.querySelectorAll('.tabs button').forEach(b=>{b.classList.toggle('on',b.dataset.t===tab);b.querySelector('span').textContent=n(b.dataset.t)});
  document.getElementById('catlist').innerHTML=cats().map(c=>`<option value="${esc(c)}">`).join('');
  document.getElementById('grplist').innerHTML=groupsList().map(c=>`<option value="${esc(c)}">`).join('');
  const cf=document.getElementById('catf');const cur=cf.value;
  cf.innerHTML='<option value=__all>All categories</option><option value=__none>No category</option>'+cats().map(c=>`<option>${esc(c)}</option>`).join('');cf.value=[...cf.options].some(o=>o.value===cur)?cur:'__all';
  document.getElementById('selcount').textContent=sel.size?sel.size+' selected':'';
}
document.addEventListener('toggle',e=>{const d=e.target;if(d.matches&&d.matches('details.group')&&(ui[d.dataset.k]===true)!==d.open)setUi(d.dataset.k,d.open)},true);
document.getElementById('list').addEventListener('click',e=>{const b=e.target.closest('.choice');if(!b)return;const sha=b.closest('.card').dataset.sha;
  const v=(meta[sha]||{}).decision===b.dataset.d?'':b.dataset.d;setMeta(sha,{decision:v});render()});
document.getElementById('list').addEventListener('change',e=>{const c=e.target.closest('.card');if(!c)return;const sha=c.dataset.sha;
  if(e.target.classList.contains('sel')){e.target.checked?sel.add(sha):sel.delete(sha);render();return}
  if(e.target.classList.contains('cat')){setMeta(sha,{category:e.target.value.trim()});render()}
  if(e.target.classList.contains('grp')){setMeta(sha,{group_name:e.target.value.trim()});render()}
  if(e.target.classList.contains('note')){setMeta(sha,{note:e.target.value})}});
document.querySelectorAll('.tabs button').forEach(b=>b.onclick=()=>{tab=b.dataset.t;setUi('__tab',tab);render()});
document.getElementById('q').oninput=e=>{q=e.target.value.toLowerCase();render()};
document.getElementById('catf').onchange=e=>{cat=e.target.value;render()};
document.getElementById('applysel').onclick=()=>{const g=document.getElementById('selgrp').value.trim(),c=document.getElementById('selcat').value.trim();
  if(!sel.size)return;sel.forEach(sha=>{const f={};if(g)f.group_name=g;if(c)f.category=c;if(g||c)setMeta(sha,f)});sel.clear();render()};
document.getElementById('ungroup').onclick=()=>{sel.forEach(sha=>setMeta(sha,{group_name:''}));sel.clear();render()};
document.getElementById('expand').onclick=()=>document.querySelectorAll('details.group').forEach(d=>d.open=true);
document.getElementById('collapse').onclick=()=>document.querySelectorAll('details.group').forEach(d=>d.open=false);
document.getElementById('copy').onclick=()=>{const w={ok:'shrunk copy is fine',redesign:'needs a redesign',ignore:'ignore it'};
  const lines=D.items.filter(i=>i.section==='review').map(i=>[i,meta[i.sha]||{}]).filter(([i,m])=>m.decision||m.note)
   .map(([i,m])=>`- ${i.name}: ${w[m.decision]||'no choice'}${m.note?' ('+m.note+')':''}${m.category?' [category: '+m.category+']':''}${m.group_name?' [group: '+m.group_name+']':''}\n  ${i.path}`);
  navigator.clipboard.writeText('3dprint-watcher review:\n'+(lines.join('\n')||'(nothing marked yet)')).then(()=>{document.getElementById('copy').textContent='Copied, paste it to Claude'},()=>{})};
if(!D.live)document.getElementById('banner').innerHTML=`Opened as a file: your choices are kept in this browser only. For choices saved on your Mac, open <b>http://127.0.0.1:${D.port}/</b> while 3dprint-watcher runs.`;
render();
"""


def build_page(state, cfg: Config, live: bool) -> str:
    data = page_data(state, cfg, live)
    blob = json.dumps(data, default=str).replace("</", "<\\/")
    return f"""<!DOCTYPE html><html><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>3dprint-watcher review</title><style>{CSS}</style></head><body>
<div id=banner class=banner style="{'display:none' if live else ''}"></div>
<header><h1>3dprint-watcher review</h1>
<div class=sub>Folder: {html.escape(cfg.watch_folder)} · bed {cfg.bed_x:g} x {cfg.bed_y:g} x {cfg.bed_z:g} mm, {cfg.margin:g} mm margin · updated {data['updated']}</div>
<div class=tabs><button data-t=review>Too big: needs your look (<span></span>)</button><button data-t=resolved>Another version fits (<span></span>)</button><button data-t=done>Handled automatically (<span></span>)</button></div>
<div class=bar><input id=q type=search placeholder="Search names, folders, categories"><select id=catf></select>
<button id=expand>Open all groups</button><button id=collapse>Close all groups</button><button id=copy class=pri>Copy my answers for Claude</button></div>
<div class=bar><span id=selcount class=sub></span><input id=selgrp list=grplist placeholder="Put selected in group…"><input id=selcat list=catlist placeholder="Set category…">
<button id=applysel>Apply to selected</button><button id=ungroup>Take selected out of their group</button></div>
<datalist id=catlist></datalist><datalist id=grplist></datalist></header>
<main id=list></main>
<script id=data type="application/json">{blob}</script><script>{JS}</script></body></html>"""


def write_review(state, cfg: Config) -> str:
    base = cfg.review_dir
    os.makedirs(base, exist_ok=True)
    path = os.path.join(base, "review.html")
    with open(path + ".tmp", "w") as f:
        f.write(build_page(state, cfg, live=False))
    os.replace(path + ".tmp", path)
    review = [i for i in page_data(state, cfg, False)["items"] if i["section"] == "review"]
    meta = state.user_meta()
    for i in review:
        i["your_choice"] = meta.get(i["sha"], {})
    with open(os.path.join(base, "review.json.tmp"), "w") as f:
        json.dump(review, f, indent=1, default=str)
    os.replace(os.path.join(base, "review.json.tmp"), os.path.join(base, "review.json"))
    return path
