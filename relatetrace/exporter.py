"""Explorer export: one deterministic, self-contained HTML artifact (R-104).

Layout is computed here in Python - the viewer only renders - so both the
bytes of the export and the rendered picture are deterministic functions of
store content (specs.md S4.3). No wall-clock anywhere.
"""
from __future__ import annotations

import json

from .backends import as_runner
from .motifs import scan_findings

SPAN_COLUMNS = [
    "run_id", "span_id", "parent", "agent", "kind", "op", "tool_name",
    "call_id", "status", "error_type", "started_ms", "ended_ms", "outcome",
    "target_agent", "args_hash", "attrs", "name", "seq", "args", "result",
]

EDGE_TYPES = ("FOLLOWED_BY", "CHILD_OF", "EMITTED_BY", "DERIVED_FROM", "CARRIES_CONSTRAINT")

SPAN_QUERY = (
    "MATCH (s:Span) RETURN s.run_id AS run_id, s.span_id AS span_id, "
    "s.parent AS parent, s.agent AS agent, s.kind AS kind, s.op AS op, "
    "s.tool_name AS tool_name, s.call_id AS call_id, s.status AS status, "
    "s.error_type AS error_type, s.started_ms AS started_ms, s.ended_ms AS ended_ms, "
    "s.outcome AS outcome, s.target_agent AS target_agent, s.args_hash AS args_hash, "
    "s.attrs AS attrs, s.name AS name, s.seq AS seq, s.args AS args, s.result AS result"
)


def _rows(runner, query):
    return sorted(runner(query), key=lambda row: json.dumps(row, sort_keys=True, default=str))


def build_export(backend):
    """Extract the rtexplorer/v1 document. Deterministic for a fixed store."""
    runner = as_runner(backend)

    spans = _rows(runner, SPAN_QUERY)

    runs = _rows(runner, "MATCH (r:Run) RETURN r.run_id AS run_id")
    run_ids = sorted(row["run_id"] for row in runs)

    edges = runner(
        "MATCH (a)-[r]->(b) WHERE type(r) IN $types RETURN type(r) AS type, "
        "a.run_id AS run_id, coalesce(a.span_id, a.claim_id, a.constraint_id) AS source, "
        "coalesce(b.span_id, b.claim_id, b.constraint_id) AS target",
        {"types": list(EDGE_TYPES)},
    )
    edges.sort(key=lambda row: json.dumps(row, sort_keys=True, default=str))

    claims = _rows(
        runner,
        "MATCH (c:Claim) RETURN c.run_id AS run_id, c.claim_id AS claim_id, "
        "c.text AS text, c.verified AS verified",
    )
    constraints = _rows(
        runner,
        "MATCH (k:Constraint) RETURN k.run_id AS run_id, k.constraint_id AS constraint_id, "
        "k.text AS text",
    )

    findings = []
    for run_id in run_ids:
        for finding in scan_findings(backend, run_id):
            findings.append(json.loads(json.dumps(finding, default=str)))
    findings.sort(key=lambda row: json.dumps(row, sort_keys=True))

    positions = _layout(spans)

    return {
        "format": "rtexplorer/v1",
        "counts": {"runs": len(run_ids), "spans": len(spans), "edges": len(edges),
                   "claims": len(claims), "constraints": len(constraints)},
        "runs": [{"run_id": rid} for rid in run_ids],
        "spans": spans,
        "edges": edges,
        "claims": claims,
        "constraints": constraints,
        "findings": findings,
        "positions": positions,
    }


def _layout(spans):
    """Deterministic layout: x by start order within the run, y by depth in
    the CHILD_OF tree. Same store -> same picture, always."""
    positions = {}
    by_run = {}
    for span in spans:
        by_run.setdefault(span["run_id"], []).append(span)
    x_gap, y_gap, run_gap = 170, 110, 320
    for run_index, run_id in enumerate(sorted(by_run)):
        members = sorted(by_run[run_id], key=lambda s: (s["started_ms"] or 0, s["span_id"]))
        member_by_id = {m["span_id"]: m for m in members}
        depth_of = {}
        for span in members:
            chain, seen, cursor = [], set(), span
            while cursor is not None and cursor["span_id"] not in seen:
                seen.add(cursor["span_id"])
                chain.append(cursor)
                cursor = member_by_id.get(cursor.get("parent"))
            base = depth_of.get(cursor["span_id"], 0) if cursor else 0
            if cursor is not None and cursor["span_id"] in depth_of:
                base = depth_of[cursor["span_id"]]
            elif cursor is not None and cursor["span_id"] in seen:
                base = 0
            for back, node in enumerate(reversed(chain)):
                depth_of[node["span_id"]] = base + back

        for order, span in enumerate(members):
            positions[f"{run_id}/{span['span_id']}"] = {
                "x": order * x_gap,
                "y": run_index * run_gap + depth_of[span["span_id"]] * y_gap,
            }
    return positions


def render_html(export):
    payload = json.dumps(export, sort_keys=True, separators=(",", ":"), default=str)
    payload = payload.replace("</", "<\\/")
    return _TEMPLATE.replace("/*__RT_DATA__*/", payload)


def export_store(store_path, out_path):
    import relate

    connection = relate.connect(store_path, read_only=True)
    try:
        export = build_export(connection)
    finally:
        connection.close()
    html = render_html(export)
    with open(out_path, "w", encoding="utf-8") as handle:
        handle.write(html)
    return export


_TEMPLATE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>RelateTrace — forensic explorer</title>
<style>
:root{
  --bg:#0a0d13; --bg-panel:#10141d; --bg-raised:#161c28; --bg-hover:#1c2434;
  --line:#232c3d; --line-soft:#1a2130;
  --text:#e6eaf2; --text-dim:#8b95a9; --text-faint:#5c6679;
  --accent:#5ea2ff; --danger:#ff5d73; --warn:#ffb454;
  --chat:#5ea2ff; --tool:#3ec98f; --verify:#ffb454; --review:#b58aff; --handoff:#e8dc5a;
  --mono:ui-monospace,'SF Mono','Cascadia Code',Menlo,Consolas,monospace;
  --sans:system-ui,-apple-system,'Segoe UI',Roboto,sans-serif;
}
*{box-sizing:border-box}
::selection{background:#2a4a7f;color:#fff}
html,body{height:100%}
body{margin:0;font:13px/1.5 var(--sans);background:var(--bg);color:var(--text);
  display:flex;flex-direction:column;overflow:hidden}
header{display:flex;align-items:baseline;gap:14px;padding:10px 16px;
  border-bottom:1px solid var(--line);background:var(--bg-panel);flex-shrink:0}
header .brand{font-weight:650;font-size:14px;letter-spacing:.01em}
header .brand span{color:var(--accent)}
header .meta{font-family:var(--mono);font-size:11px;color:var(--text-dim);font-variant-numeric:tabular-nums}
header .meta b{color:var(--text);font-weight:600}
main{display:flex;flex:1;min-height:0}
#side{width:264px;flex-shrink:0;overflow-y:auto;border-right:1px solid var(--line);
  background:var(--bg-panel);padding:12px 10px}
#detail{width:312px;flex-shrink:0;overflow-y:auto;border-left:1px solid var(--line);
  background:var(--bg-panel);padding:14px}
#canvas-wrap{flex:1;position:relative;min-width:0;background:
  radial-gradient(circle at 1px 1px, #1a2130 1px, transparent 0) 0 0/26px 26px, var(--bg)}
canvas{position:absolute;inset:0;cursor:grab}
canvas.dragging{cursor:grabbing}
h2{font-size:10.5px;font-weight:650;text-transform:uppercase;letter-spacing:.09em;
  color:var(--text-dim);margin:14px 4px 6px}
h2:first-child{margin-top:2px}
.run{padding:7px 9px;border-radius:7px;cursor:pointer;border:1px solid transparent;
  margin-bottom:2px;transition:background .12s}
.run:hover{background:var(--bg-hover)}
.run.active{background:var(--bg-raised);border-color:var(--line)}
.run .rid{font-family:var(--mono);font-size:11px;display:block;
  white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.run .stats{display:flex;gap:8px;font-size:10.5px;color:var(--text-dim);
  font-variant-numeric:tabular-nums;margin-top:2px}
.run .stats .err{color:var(--danger)}
.dot{display:inline-block;width:7px;height:7px;border-radius:50%;margin-right:5px;vertical-align:1px}
.dot.ok{background:var(--tool)}.dot.err{background:var(--danger)}
.finding{padding:8px 9px;border-radius:7px;cursor:pointer;margin-bottom:4px;
  background:var(--bg-raised);border:1px solid var(--line-soft);transition:border-color .12s}
.finding:hover{border-color:var(--line);background:var(--bg-hover)}
.finding .motif{font-family:var(--mono);font-size:11px;font-weight:600;color:var(--warn)}
.finding .what{font-size:11px;color:var(--text-dim);margin-top:2px;line-height:1.4}
.empty{color:var(--text-faint);font-size:11.5px;padding:4px}
#detail h2{margin-top:0}
.kv-row{display:grid;grid-template-columns:88px 1fr;gap:6px;padding:4px 0;
  border-bottom:1px solid var(--line-soft);align-items:baseline}
.kv-row .k{font-size:10.5px;color:var(--text-dim);text-transform:lowercase;
  font-family:var(--mono);overflow:hidden;text-overflow:ellipsis}
.kv-row .v{font-family:var(--mono);font-size:11px;word-break:break-all;
  white-space:pre-wrap;color:var(--text);font-variant-numeric:tabular-nums}
.hint{position:absolute;bottom:10px;right:12px;font-size:10.5px;color:var(--text-faint);
  font-family:var(--mono);pointer-events:none}
.legend{position:absolute;top:10px;left:12px;display:flex;gap:12px;pointer-events:none;
  font-size:10.5px;color:var(--text-dim)}
.legend span{display:flex;align-items:center;gap:5px}
.legend i{width:9px;height:9px;border-radius:2.5px;display:inline-block}
::-webkit-scrollbar{width:9px}
::-webkit-scrollbar-track{background:transparent}
::-webkit-scrollbar-thumb{background:#242e42;border-radius:5px;border:2px solid var(--bg-panel)}
::-webkit-scrollbar-thumb:hover{background:#32405c}
button:focus-visible,.run:focus-visible,.finding:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
</style></head><body>
<header>
  <div class="brand">relate<span>trace</span> explorer</div>
  <div class="meta" id="counts"></div>
</header>
<main>
<div id="side"><h2>Runs</h2><div id="runs"></div><h2>Motif findings</h2><div id="findings"></div></div>
<div id="canvas-wrap"><canvas id="canvas" tabindex="0"></canvas>
<div class="legend" id="legend"></div>
<div class="hint">drag pan · wheel zoom · click inspect</div></div>
<div id="detail"><h2>Span detail</h2><div id="props"><div class="empty">Select a span to inspect its properties.</div></div></div>
</main>
<script type="application/json" id="rt-data">/*__RT_DATA__*/</script>
<script>
const data=JSON.parse(document.getElementById('rt-data').textContent);
document.getElementById('counts').innerHTML=
 '<b>'+data.counts.runs+'</b> runs &nbsp;<b>'+data.counts.spans+'</b> spans &nbsp;<b>'+
 data.counts.edges+'</b> edges &nbsp;<b>'+data.findings.length+'</b> findings';
const KIND_COLOR={chat:'#5ea2ff',tool:'#3ec98f',verify:'#ffb454',review:'#b58aff',handoff:'#e8dc5a'};
const EDGE_STYLE={CHILD_OF:[],FOLLOWED_BY:[5,4],EMITTED_BY:[2,3],DERIVED_FROM:[2,3],CARRIES_CONSTRAINT:[1,3]};
const EDGE_COLOR={CHILD_OF:'#5b6b84',FOLLOWED_BY:'#4d5e7d',EMITTED_BY:'#6b5a8a',DERIVED_FROM:'#6b5a8a',CARRIES_CONSTRAINT:'#8a6b5a'};
const canvas=document.getElementById('canvas'),ctx=canvas.getContext('2d');
let selected=null,activeRun=null,highlight=new Set();
let ox=60,oy=50,zoom=1,dragging=false,dragStart=null;
const key=s=>s.run_id+'/'+s.span_id,pos=s=>data.positions[key(s)]||{x:0,y:0};
const spanByKey={};data.spans.forEach(s=>spanByKey[key(s)]=s);
const NW=118,NH=38;
function fit(){const w=canvas.parentElement;canvas.width=w.clientWidth*devicePixelRatio;
canvas.height=w.clientHeight*devicePixelRatio;canvas.style.width=w.clientWidth+'px';
canvas.style.height=w.clientHeight+'px';}
window.addEventListener('resize',()=>{fit();draw();});fit();
document.getElementById('legend').innerHTML=Object.keys(KIND_COLOR).map(k=>
 '<span><i style="background:'+KIND_COLOR[k]+'"></i>'+k+'</span>').join('');
function lookup(id,run){return data.spans.find(s=>s.span_id===id&&s.run_id===run);}
function rr(x,y,w,h,r){ctx.beginPath();ctx.moveTo(x+r,y);ctx.arcTo(x+w,y,x+w,y+h,r);
ctx.arcTo(x+w,y+h,x,y+h,r);ctx.arcTo(x,y+h,x,y,r);ctx.arcTo(x,y,x+w,y,r);ctx.closePath();}
function draw(){
 ctx.setTransform(devicePixelRatio,0,0,devicePixelRatio,0,0);
 ctx.clearRect(0,0,canvas.width,canvas.height);
 ctx.save();ctx.translate(ox,oy);ctx.scale(zoom,zoom);
 // run band labels
 const runYs={};
 data.spans.forEach(s=>{const p=pos(s);if(!(s.run_id in runYs)||p.y<runYs[s.run_id])runYs[s.run_id]=p.y;});
 ctx.font='600 10px ui-monospace,Menlo,monospace';
 Object.keys(runYs).sort().forEach(rid=>{
  ctx.fillStyle='#5c6679';
  ctx.fillText(rid.length>26?rid.slice(0,26)+'…':rid,-52,runYs[rid]+14);});
 // edges with arrows
 data.edges.forEach(e=>{
  const a=lookup(e.source,e.run_id),b=lookup(e.target,e.run_id);if(!a||!b)return;
  const pa=pos(a),pb=pos(b);
  const x1=pa.x+NW/2,y1=pa.y+NH/2,x2=pb.x+NW/2,y2=pb.y+NH/2;
  ctx.strokeStyle=EDGE_COLOR[e.type]||'#3d4b63';ctx.lineWidth=1.6;
  ctx.setLineDash(EDGE_STYLE[e.type]||[]);
  ctx.beginPath();ctx.moveTo(x1,y1);ctx.lineTo(x2,y2);ctx.stroke();
  const ang=Math.atan2(y2-y1,x2-x1);
  ctx.setLineDash([]);ctx.fillStyle=EDGE_COLOR[e.type]||'#3d4b63';
  ctx.beginPath();ctx.moveTo(x2,y2);
  ctx.lineTo(x2-7*Math.cos(ang-0.42),y2-7*Math.sin(ang-0.42));
  ctx.lineTo(x2-7*Math.cos(ang+0.42),y2-7*Math.sin(ang+0.42));
  ctx.closePath();ctx.fill();});
 ctx.setLineDash([]);
 // nodes
 data.spans.forEach(s=>{
  const p=pos(s),k=key(s);
  const dimmed=activeRun&&s.run_id!==activeRun;
  ctx.globalAlpha=dimmed?0.12:1;
  const col=highlight.has(k)?'#ff5d73':(KIND_COLOR[s.kind]||'#8b95a9');
  ctx.save();
  ctx.shadowColor='rgba(0,0,0,0.45)';ctx.shadowBlur=8;ctx.shadowOffsetY=2;
  ctx.fillStyle='#161c28';rr(p.x,p.y,NW,NH,7);ctx.fill();
  ctx.restore();
  // kind chip strip along the top
  ctx.fillStyle=col;rr(p.x,p.y,NW,4,2);ctx.fill();
  if(s.status==='ERROR'){ctx.strokeStyle='#ff5d73';ctx.lineWidth=1.6;rr(p.x,p.y,NW,NH,7);ctx.stroke();ctx.lineWidth=1;}
  if(selected===k){ctx.strokeStyle='#e6eaf2';ctx.lineWidth=1.4;rr(p.x-2.5,p.y-2.5,NW+5,NH+5,9);ctx.stroke();ctx.lineWidth=1;}
  ctx.fillStyle='#e6eaf2';ctx.font='600 10.5px ui-monospace,Menlo,monospace';
  ctx.fillText((s.op||s.tool_name||s.kind||'span').slice(0,16),p.x+8,p.y+19);
  ctx.fillStyle='#8b95a9';ctx.font='10px ui-monospace,Menlo,monospace';
  ctx.fillText((s.kind||'')+(s.status==='ERROR'?' · ERROR':''),p.x+8,p.y+31);
  ctx.globalAlpha=1;});
 ctx.restore();}
function esc(s){return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;');}
function showDetail(s){document.getElementById('props').innerHTML=
 Object.keys(s).filter(k=>s[k]!==null&&s[k]!=='').sort().map(k=>
 '<div class="kv-row"><div class="k">'+esc(k)+'</div><div class="v">'+esc(s[k])+'</div></div>').join('');}
function toWorld(cx,cy){const r=canvas.getBoundingClientRect();
 return{x:(cx-r.left-ox)/zoom,y:(cy-r.top-oy)/zoom};}
canvas.addEventListener('click',ev=>{
 const w=toWorld(ev.clientX,ev.clientY);
 const hit=data.spans.find(s=>{const p=pos(s);return w.x>=p.x&&w.x<=p.x+NW&&w.y>=p.y&&w.y<=p.y+NH;});
 selected=hit?key(hit):null;if(hit)showDetail(hit);draw();});
canvas.addEventListener('mousedown',ev=>{dragging=true;canvas.classList.add('dragging');
 dragStart={x:ev.clientX,y:ev.clientY,ox,oy};});
window.addEventListener('mouseup',()=>{dragging=false;canvas.classList.remove('dragging');});
window.addEventListener('mousemove',ev=>{if(!dragging)return;
 ox=dragStart.ox+(ev.clientX-dragStart.x);oy=dragStart.oy+(ev.clientY-dragStart.y);draw();});
canvas.addEventListener('wheel',ev=>{ev.preventDefault();
 const f=ev.deltaY<0?1.12:0.89,z2=Math.min(3,Math.max(0.3,zoom*f));
 const r=canvas.getBoundingClientRect(),mx=ev.clientX-r.left,my=ev.clientY-r.top;
 ox=mx-(mx-ox)*(z2/zoom);oy=my-(my-oy)*(z2/zoom);zoom=z2;draw();},{passive:false});
const runsEl=document.getElementById('runs');
data.runs.forEach(r=>{
 const spans=data.spans.filter(s=>s.run_id===r.run_id);
 const errs=spans.filter(s=>s.status==='ERROR').length;
 const el=document.createElement('div');el.className='run';el.tabIndex=0;
 el.innerHTML='<span class="rid"><span class="dot '+(errs?'err':'ok')+'"></span>'+esc(r.run_id)+'</span>'+
 '<span class="stats">'+spans.length+' spans'+(errs?'<span class="err">'+errs+' errors</span>':'')+'</span>';
 const toggle=()=>{activeRun=activeRun===r.run_id?null:r.run_id;
  document.querySelectorAll('.run').forEach(x=>x.classList.remove('active'));
  if(activeRun){el.classList.add('active');fitRun(activeRun);}else{fitRun(data.runs.length?data.runs[0].run_id:null);}};
 el.onclick=toggle;el.onkeydown=e=>{if(e.key==='Enter')toggle();};
 runsEl.appendChild(el);});
const findEl=document.getElementById('findings');
const MOTIF_LABEL={M1:'repeated failed action',M2:'thrashing window',M3:'unsupported claim',M4:'dropped constraint'};
data.findings.forEach(f=>{
 const el=document.createElement('div');el.className='finding';el.tabIndex=0;
 el.innerHTML='<div class="motif">'+esc(f.motif||'finding')+' · '+esc(MOTIF_LABEL[f.motif]||'')+'</div>'+
 '<div class="what">run '+esc(String(f.run||''))+(f.constraint?' · constraint '+esc(f.constraint):'')+'</div>';
 const go=()=>{highlight=new Set();
  const ids=f.span_ids||f.spans||f.evidence||(f.span_id?[f.span_id]:[]);
  ids.forEach(id=>{Object.keys(spanByKey).forEach(k=>{
   if(spanByKey[k].span_id===id)highlight.add(k);});});
  if(!ids.length&&f.run)data.spans.forEach(s=>{if(s.run_id===f.run)highlight.add(key(s));});
  // center the first highlighted span
  const first=ids.length?data.spans.find(s=>s.span_id===ids[0]):null;
  if(first){const p=pos(first);ox=canvas.width/(2*devicePixelRatio)-p.x*zoom;
   oy=canvas.height/(2*devicePixelRatio)-p.y*zoom;}
  draw();};
 el.onclick=go;el.onkeydown=e=>{if(e.key==='Enter')go();};
 findEl.appendChild(el);});
if(!data.findings.length)findEl.innerHTML='<div class="empty">No motif findings in this store.</div>';
function fitRun(rid){
 const members=data.spans.filter(s=>!rid||s.run_id===rid);
 if(!members.length){draw();return;}
 let minX=1e9,minY=1e9,maxX=-1e9,maxY=-1e9;
 members.forEach(s=>{const p=pos(s);minX=Math.min(minX,p.x);minY=Math.min(minY,p.y);
  maxX=Math.max(maxX,p.x+NW);maxY=Math.max(maxY,p.y+NH);});
 const cw=canvas.width/devicePixelRatio,ch=canvas.height/devicePixelRatio;
 const pad=110,zx=(cw-pad*2)/(maxX-minX+110),zy=(ch-pad*2)/(maxY-minY+50);
 zoom=Math.min(1.5,Math.max(0.35,Math.min(zx,zy)));
 ox=(cw-(maxX-minX+110)*zoom)/2-(minX-55)*zoom;
 oy=(ch-(maxY-minY)*zoom)/2-minY*zoom+20;
 draw();}
fitRun(data.runs.length?data.runs[0].run_id:null);
</script></body></html>
"""
