"""Standalone memory interface report."""
import json
from pathlib import Path


def html_view(data):
    encoded = json.dumps(data, ensure_ascii=False).replace('<', '\u003c')
    tables = Path(__file__).parent.joinpath('common/tables.css').read_text(encoding='utf-8')
    return '''<!doctype html><html lang="en" data-table-theme="light"><meta charset="utf-8"><title>XSAI memory interfaces</title>
<style>body{font:15px system-ui;max-width:1400px;margin:24px auto;padding:16px}table{border-collapse:collapse;width:100%}td,th{padding:8px;text-align:left}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f3f5f8;padding:12px}input{font:inherit;padding:8px;min-width:500px}button{padding:8px;margin:8px}.scroll{max-height:600px;overflow:auto}''' + tables + '''</style>
<h1>Actual memory interface traffic</h1><p><a href="memory.json">JSON evidence</a> <a style="margin-inline-start:.75em" href="README.md">Definitions</a></p>
<p>Reviewed near_cute requests and mask-enabled writes. AME read payload and service latency appear when the reviewed matrix_data_in observer is captured. CPU/RVV observations have separate coverage; DRAM traffic remains unknown.</p>
<h2>Metrics and boundaries</h2><div id="summary"></div><h2>Transactions</h2>
<input id="filter" placeholder="Source, address, opcode, completion or timestamp"><button id="csv">Export filtered CSV</button><p id="count"></p><div class="scroll"><table id="transactions"></table></div>
<h2>CPU/RVV observations</h2><pre id="cpu-summary"></pre><input id="cpu-filter" placeholder="CPU function, PC, address, kind or mask"><p id="cpu-count"></p><div class="scroll"><table id="cpu-events"></table></div><h2>Selected transaction</h2><pre id="detail"></pre><details><summary>All evidence, limits and provenance</summary><pre id="raw"></pre></details>
<script id="data" type="application/json">''' + encoded + '''</script><script>
const d=JSON.parse(document.getElementById('data').textContent),cols=['kind','source','address','request_cpu_stamp','response_cpu_stamp','request_bytes','write_payload_bytes','latency_cycles','completion'];
const el=(t,s)=>{const e=document.createElement(t);if(s!==undefined)e.textContent=s;return e};
const pre=el('pre',JSON.stringify({status:d.status,scope:d.scope,metrics:d.metrics,boundary:d.boundary,timestamps:d.timestamps,ame_tasks:d.ame_tasks},null,2));document.getElementById('summary').append(pre);
const cpu=d.cpu||{status:'unavailable'};
document.getElementById('cpu-summary').textContent=JSON.stringify({status:cpu.status,coverage:cpu.coverage,metrics:cpu.metrics,boundary:cpu.boundary,timestamps:cpu.timestamps,functions:cpu.functions},null,2);
function drawCpu(){const q=document.getElementById('cpu-filter').value.toLowerCase();const all=[...(cpu.requests||[]),...(cpu.store_events||[]),...(cpu.sbuffer_events||[])];const rows=all.filter(r=>JSON.stringify(r).toLowerCase().includes(q));const table=document.getElementById('cpu-events');table.replaceChildren();const columns=['kind','cpu_stamp','pc','virtual_address','address','mask','enabled_bytes','ownership'];const h=el('tr');columns.forEach(c=>h.append(el('th',c)));h.append(el('th','function'));table.append(h);rows.slice(0,10000).forEach(r=>{const tr=el('tr');columns.forEach(c=>tr.append(el('td',r[c]===undefined||r[c]===null?'unavailable':String(r[c]))));tr.append(el('td',(r.source||{}).function||'unattributed'));tr.onclick=()=>document.getElementById('detail').textContent=JSON.stringify(r,null,2);table.append(tr)});document.getElementById('cpu-count').textContent=rows.length+' matches; at most 10000 rows displayed';}
document.getElementById('cpu-filter').oninput=drawCpu;drawCpu();
document.getElementById('raw').textContent=JSON.stringify(d,null,2);let shown=[];
function draw(){const q=document.getElementById('filter').value.toLowerCase();shown=(d.transactions||[]).filter(r=>JSON.stringify(r).toLowerCase().includes(q));const t=document.getElementById('transactions');t.replaceChildren();const h=el('tr');cols.forEach(c=>h.append(el('th',c)));t.append(h);shown.slice(0,10000).forEach(r=>{const tr=el('tr');cols.forEach(c=>tr.append(el('td',r[c]===null?'unavailable':String(r[c]))));tr.onclick=()=>document.getElementById('detail').textContent=JSON.stringify(r,null,2);t.append(tr)});document.getElementById('count').textContent=shown.length+' matches; at most 10000 rows displayed';}
document.getElementById('filter').oninput=draw;document.getElementById('csv').onclick=()=>{const quote=v=>JSON.stringify(v===null?'':String(v));const body=[cols.join(','),...shown.map(r=>cols.map(c=>quote(r[c])).join(','))].join(String.fromCharCode(10));const a=el('a');a.href=URL.createObjectURL(new Blob([body],{type:'text/csv'}));a.download='ame-interface.csv';a.click();URL.revokeObjectURL(a.href);};draw();
</script>'''
