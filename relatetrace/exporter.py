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
<title>RelateTrace explorer</title>
<style>
body{margin:0;font:13px monospace;background:#12141a;color:#dde;display:flex;height:100vh}
#side{width:280px;overflow-y:auto;border-right:1px solid #333;padding:8px;flex-shrink:0}
#detail{width:320px;overflow-y:auto;border-left:1px solid #333;padding:8px;flex-shrink:0;word-break:break-all}
#main{flex:1;position:relative}
canvas{display:block}
h2{font-size:12px;text-transform:uppercase;color:#889;margin:12px 0 4px}
.run,.finding{padding:3px 6px;cursor:pointer;border-radius:3px}
.run:hover,.finding:hover{background:#1e2230}
.run.active{background:#263048}
.finding{color:#e8a}
pre{white-space:pre-wrap;font-size:11px;color:#bbc}
.kv{color:#9ab}
</style></head><body>
<div id="side"><h2>Runs</h2><div id="runs"></div><h2>Findings</h2><div id="findings"></div></div>
<div id="main"><canvas id="canvas"></canvas></div>
<div id="detail"><h2>Detail</h2><div id="props">select a span</div></div>
<script type="application/json" id="rt-data">/*__RT_DATA__*/</script>
<script>
const data=JSON.parse(document.getElementById('rt-data').textContent);
const canvas=document.getElementById('canvas'),ctx=canvas.getContext('2d');
const KIND_COLOR={chat:'#4a9eff',tool:'#4caf7d',verify:'#ff9f40',review:'#b57aff',handoff:'#e8e050'};
const EDGE_STYLE={CHILD_OF:[],FOLLOWED_BY:[6,4],EMITTED_BY:[2,3],DERIVED_FROM:[2,3],CARRIES_CONSTRAINT:[1,3]};
let selected=null,activeRun=null,highlight=new Set();
const key=s=>s.run_id+'/'+s.span_id,pos=s=>data.positions[key(s)]||{x:0,y:0};
function fit(){canvas.width=canvas.parentElement.clientWidth;canvas.height=canvas.parentElement.clientHeight;}
window.addEventListener('resize',()=>{fit();draw();});fit();
const spanByKey={};data.spans.forEach(s=>spanByKey[key(s)]=s);
function edgeEndpoints(e){
 const a=Object.keys(spanByKey).map(k=>spanByKey[k]).find(s=>s.span_id===e.source&&s.run_id===e.run_id);
 const b=Object.keys(spanByKey).map(k=>spanByKey[k]).find(s=>s.span_id===e.target&&s.run_id===e.run_id);
 return a&&b?[pos(a),pos(b)]:null;}
let ox=40,oy=40;
function draw(){
 ctx.clearRect(0,0,canvas.width,canvas.height);ctx.save();ctx.translate(ox,oy);
 data.edges.forEach(e=>{const ep=edgeEndpoints(e);if(!ep)return;
  ctx.strokeStyle='#445';ctx.setLineDash(EDGE_STYLE[e.type]||[]);ctx.beginPath();
  ctx.moveTo(ep[0].x+50,ep[0].y+15);ctx.lineTo(ep[1].x+50,ep[1].y+15);ctx.stroke();});
 ctx.setLineDash([]);
 data.spans.forEach(s=>{const p=pos(s),k=key(s);
  if(activeRun&&s.run_id!==activeRun)ctx.globalAlpha=0.15;
  ctx.fillStyle=KIND_COLOR[s.kind]||'#888';
  if(highlight.has(k))ctx.fillStyle='#ff4d6d';
  ctx.fillRect(p.x,p.y,100,30);
  if(s.status==='ERROR'){ctx.strokeStyle='#ff4d6d';ctx.lineWidth=2;ctx.strokeRect(p.x,p.y,100,30);ctx.lineWidth=1;}
  if(selected===k){ctx.strokeStyle='#fff';ctx.strokeRect(p.x-2,p.y-2,104,34);}
  ctx.fillStyle='#12141a';ctx.fillText((s.op||s.tool_name||s.kind||'').slice(0,13),p.x+4,p.y+18);
  ctx.globalAlpha=1;});
 ctx.restore();}
function showDetail(s){document.getElementById('props').innerHTML=
 Object.keys(s).filter(k=>s[k]!==null&&s[k]!=='').sort().map(k=>
 '<div class="kv">'+k+':</div><pre>'+String(s[k]).replace(/</g,'&lt;')+'</pre>').join('');}
canvas.addEventListener('click',ev=>{
 const r=canvas.getBoundingClientRect(),x=ev.clientX-r.left-ox,y=ev.clientY-r.top-oy;
 const hit=data.spans.find(s=>{const p=pos(s);return x>=p.x&&x<=p.x+100&&y>=p.y&&y<=p.y+30;});
 selected=hit?key(hit):null;if(hit)showDetail(hit);draw();});
const runsEl=document.getElementById('runs');
data.runs.forEach(r=>{
 const n=data.spans.filter(s=>s.run_id===r.run_id).length;
 const errs=data.spans.filter(s=>s.run_id===r.run_id&&s.status==='ERROR').length;
 const el=document.createElement('div');el.className='run';
 el.textContent=r.run_id.slice(0,22)+'  '+n+' spans'+(errs?'  '+errs+' err':'');
 el.onclick=()=>{activeRun=activeRun===r.run_id?null:r.run_id;
  document.querySelectorAll('.run').forEach(x=>x.classList.remove('active'));
  if(activeRun)el.classList.add('active');draw();};
 runsEl.appendChild(el);});
const findEl=document.getElementById('findings');
data.findings.forEach(f=>{
 const el=document.createElement('div');el.className='finding';
 const label=f.motif||f.type||'finding';
 el.textContent=label+(f.run?'  @'+String(f.run).slice(0,10):'');
 el.onclick=()=>{highlight=new Set();
  const ids=f.span_ids||f.spans||f.evidence||(f.span_id?[f.span_id]:[]);
  ids.forEach(id=>{Object.keys(spanByKey).forEach(k=>{
   if(spanByKey[k].span_id===id)highlight.add(k);});});
  if(!ids.length&&f.run)data.spans.forEach(s=>{if(s.run_id===f.run)highlight.add(key(s));});
  draw();};
 findEl.appendChild(el);});
if(!data.findings.length)findEl.innerHTML='<div class="kv">no findings</div>';
draw();
</script></body></html>
"""
