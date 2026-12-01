#!/usr/bin/env python3
"""Render graph.json as a self-contained interactive HTML and a static SVG.

The HTML has no CDN dependency: it embeds the graph data and implements a small
force-directed canvas layout with drag, zoom, filtering, search and details.

Usage:
    python render_graph.py graph.json -o graph.html [--svg graph.svg]
"""

from __future__ import annotations

import argparse
import html
import json
import math
from pathlib import Path

PALETTE = {
    "材料": "#ef6c6c", "方法": "#3b82f6", "现象": "#a855f7", "性能": "#10b981",
    "指标": "#f59e0b", "概念": "#06b6d4", "作者": "#8b5cf6", "文献": "#64748b",
    "机构": "#84cc16", "其他": "#94a3b8",
}


def render_svg(graph: dict, path: Path) -> None:
    nodes = graph["nodes"]
    by_id = {n["id"]: n for n in nodes}
    communities: dict[int, list[dict]] = {}
    for node in nodes:
        communities.setdefault(node.get("community", 1), []).append(node)
    positions: dict[str, tuple[float, float]] = {}
    width, height = 1200, 800
    for group_id, members in sorted(communities.items()):
        cx = width * (0.5 + 0.32 * math.cos(group_id * 2.399))
        cy = height * (0.5 + 0.32 * math.sin(group_id * 2.399))
        radius = 60 + 22 * len(members) ** 0.5
        for i, node in enumerate(members):
            angle = 2 * math.pi * i / len(members)
            positions[node["id"]] = (cx + radius * math.cos(angle), cy + radius * math.sin(angle))
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}">',
        '<rect width="100%" height="100%" fill="#f8fafc"/>',
        f'<text x="24" y="40" font-size="22" font-weight="700" fill="#0f172a">{html.escape(graph.get("title") or "文献知识图谱")}</text>',
        f'<text x="24" y="64" font-size="13" fill="#64748b">{len(nodes)} 节点 · {len(graph["edges"])} 关系</text>',
    ]
    for edge in graph["edges"]:
        src, tgt = positions.get(edge["source"]), positions.get(edge["target"])
        if not src or not tgt:
            continue
        parts.append(
            f'<line x1="{src[0]:.1f}" y1="{src[1]:.1f}" x2="{tgt[0]:.1f}" y2="{tgt[1]:.1f}" '
            f'stroke="#cbd5e1" stroke-width="{1 + edge.get("weight", 0.5):.1f}"/>'
        )
    for node in nodes:
        x, y = positions[node["id"]]
        color = PALETTE.get(node.get("type"), PALETTE["其他"])
        r = 6 + min(10, node.get("degree", 0) * 1.2)
        name = html.escape(node["name"])
        parts.append(
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r:.1f}" fill="{color}" stroke="#fff" stroke-width="2"><title>{name}｜{html.escape(node.get("type",""))}｜度 {node.get("degree",0)}</title></circle>'
        )
        parts.append(
            f'<text x="{x + r + 3:.1f}" y="{y + 4:.1f}" font-size="11" fill="#334155">{name[:18]}</text>'
        )
    parts.append("</svg>")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(parts), encoding="utf-8")


TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>文献知识图谱</title>
<style>
:root{--bg:#f6f8fc;--panel:#ffffff;--text:#1e293b;--muted:#64748b;--border:#e2e8f0;--accent:#2563eb}
*{box-sizing:border-box}body{margin:0;font-family:-apple-system,'Segoe UI','Microsoft YaHei',sans-serif;background:var(--bg);color:var(--text)}
header{padding:20px 28px 12px}h1{margin:0;font-size:24px}.sub{color:var(--muted);font-size:13px;margin-top:6px}
.layout{display:grid;grid-template-columns:1fr 300px;gap:16px;padding:0 28px 28px;height:calc(100vh - 120px)}
.canvas-wrap{position:relative;background:var(--panel);border:1px solid var(--border);border-radius:12px;overflow:hidden}
canvas{width:100%;height:100%;display:block;cursor:grab}canvas.dragging{cursor:grabbing}
.toolbar{position:absolute;top:12px;left:12px;display:flex;gap:8px;flex-wrap:wrap;z-index:2}
.toolbar input,.toolbar button{font:inherit;font-size:13px;padding:6px 10px;border:1px solid var(--border);border-radius:8px;background:#fff;color:var(--text)}
.toolbar button{cursor:pointer}.toolbar button:hover{border-color:var(--accent)}
.legend{position:absolute;bottom:12px;left:12px;background:#ffffffdd;border:1px solid var(--border);border-radius:8px;padding:8px 10px;font-size:12px;display:flex;gap:10px;flex-wrap:wrap;max-width:80%}
.legend span{display:flex;align-items:center;gap:4px;cursor:pointer}.dot{width:10px;height:10px;border-radius:50%;display:inline-block}
.tip{position:absolute;pointer-events:none;display:none;background:#0f172aee;color:#fff;padding:8px 10px;border-radius:8px;font-size:12px;max-width:260px;z-index:5;line-height:1.5}
.side{background:var(--panel);border:1px solid var(--border);border-radius:12px;padding:16px;overflow:auto}
.side h2{font-size:15px;margin:0 0 10px;border-bottom:1px solid var(--border);padding-bottom:8px}
.side h3{font-size:13px;margin:16px 0 6px;color:var(--muted)}
.kv{font-size:13px;margin:6px 0;line-height:1.6}.tag{display:inline-block;padding:2px 7px;border-radius:6px;color:#fff;font-size:11px;margin-right:5px}
.edge-item{font-size:12px;padding:5px 0;border-bottom:1px dashed var(--border)}.muted{color:var(--muted)}
@media(max-width:800px){.layout{grid-template-columns:1fr;height:auto}.canvas-wrap{height:60vh}}
</style></head><body>
<header><h1>文献知识图谱</h1><div class="sub">__SUBTITLE__ ｜ 拖拽节点 · 滚轮缩放 · 点击查看详情</div></header>
<div class="layout">
 <div class="canvas-wrap" id="wrap">
  <div class="toolbar">
   <input id="search" placeholder="搜索实体…">
   <button id="reset">重置视图</button><button id="pause">暂停布局</button>
  </div>
  <canvas id="cv"></canvas>
  <div class="legend" id="legend"></div>
  <div class="tip" id="tip"></div>
 </div>
 <aside class="side">
  <h2>图谱概览</h2>
  <div id="stats"></div>
  <div id="detail"><div class="kv muted">点击节点查看实体详情与关联关系。</div></div>
 </aside>
</div>
<script>
const graph = __GRAPH_DATA__;
const palette = __PALETTE__;
const canvas = document.getElementById('cv'), ctx = canvas.getContext('2d');
const wrap = document.getElementById('wrap'), tip = document.getElementById('tip');
const byId = {}; graph.nodes.forEach(n => byId[n.id] = n);
const nodeById = {}; graph.nodes.forEach((n,i) => nodeById[n.id] = i);
const hidden = new Set();
let scale = 1, ox = 0, oy = 0, hover = -1, selected = -1, paused = false, dragNode = -1, panning = false, last = null;
const W = graph.nodes.length || 1;
graph.nodes.forEach((n,i) => {
  const a = 2*Math.PI*((n.community||1)-1)/Math.max(1, Math.max(...graph.nodes.map(x=>x.community||1))) + i*2.399;
  const r = 90 + 24*Math.sqrt(i+1);
  n.x = Math.cos(a)*r; n.y = Math.sin(a)*r; n.vx = 0; n.vy = 0;
});
function resize(){
  const dpr = window.devicePixelRatio || 1;
  canvas.width = wrap.clientWidth*dpr; canvas.height = wrap.clientHeight*dpr;
  ctx.setTransform(dpr,0,0,dpr,0,0);
}
window.addEventListener('resize', resize); resize();
function radius(n){ return 5 + Math.min(12, (n.degree||0)*1.1); }
function step(){
  if(paused) return;
  const ns = graph.nodes;
  for(let i=0;i<ns.length;i++) for(let j=i+1;j<ns.length;j++){
    const a=ns[i],b=ns[j]; let dx=b.x-a.x, dy=b.y-a.y, d2=dx*dx+dy*dy+40;
    if(d2>40000) continue;
    const d=Math.sqrt(d2), f=Math.min(3.2, 2600/d2);
    a.vx-=f*dx/d; a.vy-=f*dy/d; b.vx+=f*dx/d; b.vy+=f*dy/d;
  }
  graph.edges.forEach(e=>{
    const a=byId[e.source], b=byId[e.target]; if(!a||!b) return;
    const dx=b.x-a.x, dy=b.y-a.y, d=Math.sqrt(dx*dx+dy*dy)+0.01;
    const target=100 + 30/(1+e.weight||1), f=(d-target)*0.012*(e.weight||0.6);
    a.vx+=f*dx/d; a.vy+=f*dy/d; b.vx-=f*dx/d; b.vy-=f*dy/d;
  });
  ns.forEach(n=>{ n.vx-=n.x*0.0016; n.vy-=n.y*0.0016; n.vx*=0.84; n.vy*=0.84; n.x+=n.vx; n.y+=n.vy; });
}
function draw(){
  const w=wrap.clientWidth, h=wrap.clientHeight;
  ctx.clearRect(0,0,w,h);
  ctx.save(); ctx.translate(w/2+ox, h/2+oy); ctx.scale(scale,scale);
  graph.edges.forEach(e=>{
    if(hidden.has(e.source)||hidden.has(e.target)) return;
    const a=byId[e.source], b=byId[e.target]; if(!a||!b) return;
    ctx.strokeStyle = selected>=0 && (e.source===graph.nodes[selected].id||e.target===graph.nodes[selected].id) ? '#2563eb' : '#cbd5e1';
    ctx.lineWidth = (0.8+(e.weight||0.5)*1.4)/Math.max(.6,scale);
    ctx.beginPath(); ctx.moveTo(a.x,a.y); ctx.lineTo(b.x,b.y); ctx.stroke();
  });
  graph.nodes.forEach((n,i)=>{
    if(hidden.has(n.id)) return;
    const r=radius(n), isSel=i===selected, isHov=i===hover;
    ctx.beginPath(); ctx.arc(n.x,n.y,r,0,2*Math.PI);
    ctx.fillStyle=palette[n.type]||palette['其他']; ctx.globalAlpha= n.degree===0 ? .55 : 1;
    ctx.fill(); ctx.globalAlpha=1; ctx.lineWidth=isSel?3:1.5;
    ctx.strokeStyle=isSel?'#0f172a':'#fff'; ctx.stroke();
    if(isSel||isHov||n.degree>=4||scale>1.4){
      ctx.font=`${isSel?14:11}px 'Microsoft YaHei',sans-serif`;
      ctx.fillStyle='#1e293b'; ctx.fillText(n.name.slice(0,16), n.x+r+4, n.y+4);
    }
  });
  ctx.restore();
}
function loop(){ step(); draw(); requestAnimationFrame(loop); }
function screenToGraph(px,py){ return {x:(px-wrap.clientWidth/2-ox)/scale, y:(py-wrap.clientHeight/2-oy)/scale}; }
function hit(px,py){
  const p=screenToGraph(px,py); let best=-1, bd=1e9;
  graph.nodes.forEach((n,i)=>{ if(hidden.has(n.id)) return; const d=Math.hypot(n.x-p.x,n.y-p.y); if(d<radius(n)+6 && d<bd){bd=d;best=i;} });
  return best;
}
canvas.addEventListener('mousemove', ev=>{
  const rect=canvas.getBoundingClientRect(), px=ev.clientX-rect.left, py=ev.clientY-rect.top;
  if(dragNode>=0){ const p=screenToGraph(px,py); graph.nodes[dragNode].x=p.x; graph.nodes[dragNode].y=p.y; return; }
  if(panning && last){ ox+=px-last.x; oy+=py-last.y; last={x:px,y:py}; return; }
  const i=hit(px,py); hover=i;
  if(i>=0){ const n=graph.nodes[i]; tip.style.display='block';
    tip.style.left=(px+14)+'px'; tip.style.top=(py+14)+'px';
    tip.innerHTML=`<b>${n.name}</b><br>${n.type||'其他'} ｜ 度 ${n.degree||0}<br>${(n.description||'').slice(0,120)}`;
  } else tip.style.display='none';
});
canvas.addEventListener('mousedown', ev=>{
  const rect=canvas.getBoundingClientRect(), px=ev.clientX-rect.left, py=ev.clientY-rect.top;
  const i=hit(px,py);
  if(i>=0){ dragNode=i; selected=i; showDetail(i); } else { panning=true; last={x:px,y:py}; canvas.classList.add('dragging'); }
});
window.addEventListener('mouseup', ()=>{ dragNode=-1; panning=false; last=null; canvas.classList.remove('dragging'); });
canvas.addEventListener('wheel', ev=>{
  ev.preventDefault(); const factor=ev.deltaY>0?0.9:1.1; scale=Math.min(4,Math.max(.3,scale*factor));
},{passive:false});
document.getElementById('reset').onclick=()=>{ scale=1; ox=0; oy=0; };
document.getElementById('pause').onclick=ev=>{ paused=!paused; ev.target.textContent=paused?'继续布局':'暂停布局'; };
document.getElementById('search').oninput=ev=>{
  const q=ev.target.value.trim(); hidden.clear();
  graph.nodes.forEach(n=>{ if(q && !(n.name.includes(q)||(n.aliases||[]).some(a=>a.includes(q)))) hidden.add(n.id); });
};
function showDetail(i){
  const n=graph.nodes[i]; if(!n) return;
  const related=graph.edges.filter(e=>e.source===n.id||e.target===n.id).map(e=>{
    const other=e.source===n.id?byId[e.target]:byId[e.source];
    return `<div class="edge-item"><span class="tag" style="background:${palette[e.type]||palette['其他']}">${e.type}</span>${other?other.name:''} <span class="muted">(${e.confidence})</span><div class="muted" style="font-size:11px">${(e.quote||e.evidence||'').slice(0,80)} · ${e.source_id||'?'}:${e.paragraph_id||'?'}</div></div>`;
  }).join('')||'<div class="muted">无关联关系</div>';
  document.getElementById('detail').innerHTML=`<h2>${n.name}</h2>
    <div class="kv"><span class="tag" style="background:${palette[n.type]||palette['其他']}">${n.type||'其他'}</span> 入度 ${n.in_degree||0} · 出度 ${n.out_degree||0}</div>
    <div class="kv">${n.description||'<span class="muted">无描述</span>'}</div>
    ${(n.aliases||[]).length?`<div class="kv muted">别名：${n.aliases.join('、')}</div>`:''}
    ${(n.sources||[]).map(s=>`<div class="kv muted">来源 ${s.source_id||'?'}:${s.paragraph_id||'?'} · ${(s.quote||'').slice(0,120)}</div>`).join('')}
    ${(n.conflicts||[]).length?`<div class="kv muted">冲突：${n.conflicts.join('；')}</div>`:''}
    <h3>关联关系</h3>${related}`;
}
const counts=graph.stats.node_types||{}, legend=document.getElementById('legend');
Object.keys(counts).forEach(t=>{
  const s=document.createElement('span'); s.innerHTML=`<i class="dot" style="background:${palette[t]||palette['其他']}"></i>${t} ${counts[t]}`;
  s.onclick=()=>{ graph.nodes.forEach(n=>{ if(n.type===t && !hidden.has(n.id)) hidden.add(n.id); else if(n.type===t) hidden.delete(n.id); }); };
  legend.appendChild(s);
});
document.getElementById('stats').innerHTML=`<div class="kv">节点 <b>${graph.stats.nodes}</b> · 关系 <b>${graph.stats.edges}</b></div>
<div class="kv">社区 ${graph.stats.communities} · 平均置信度 ${graph.stats.avg_confidence}</div>
<div class="kv">孤立节点 ${graph.stats.isolated_nodes}</div>
<h3>关键枢纽</h3>${(graph.stats.top_hubs||[]).map(h=>`<div class="edge-item">${h.name} <span class="muted">度 ${h.degree}</span></div>`).join('')}`;
loop();
</script></body></html>
"""


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input", type=Path)
    ap.add_argument("-o", "--output", type=Path)
    ap.add_argument("--svg", type=Path)
    args = ap.parse_args()
    graph = json.loads(args.input.read_text(encoding="utf-8"))
    used_types = {n.get("type", "其他") for n in graph["nodes"]}
    palette = {t: PALETTE.get(t, PALETTE["其他"]) for t in sorted(used_types)}
    subtitle = f"{graph.get('title') or graph.get('source') or '文献知识图谱'} ｜ {graph['stats']['nodes']} 节点 · {graph['stats']['edges']} 关系"
    data = json.dumps(graph, ensure_ascii=False).replace("</", "<\\/")
    page = TEMPLATE.replace("__GRAPH_DATA__", data).replace("__PALETTE__", json.dumps(palette, ensure_ascii=False)).replace("__SUBTITLE__", html.escape(subtitle))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(page, encoding="utf-8")
    print(f"Interactive HTML -> {args.output}")
    if args.svg:
        render_svg(graph, args.svg)
        print(f"Static SVG -> {args.svg}")


if __name__ == "__main__":
    main()
