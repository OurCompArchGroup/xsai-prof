"""Standalone timeline report and component activity charts."""
from collections import Counter
import html
import json
from pathlib import Path


def activity_script():
    return '\n'.join((Path(__file__).parent / name).read_text(encoding='utf-8')
                     for name in ('common/viewport.js', 'operator/activity.js'))


def activity_markup(capture):
    encoded = json.dumps(capture, ensure_ascii=True).replace('<','\\u003c')
    style = ''.join((Path(__file__).parent / name).read_text(encoding='utf-8')
                    for name in ('common/viewport.css', 'operator/activity.css'))
    return (f'<style>{style}</style><div id="component-activity"></div>'
            f'<script type="application/json" id="component-records">{encoded}</script>'
            f'<script>{activity_script()}\nrenderActivity(document.getElementById("component-activity"),'
            'JSON.parse(document.getElementById("component-records").textContent));</script>')


def html_view(data):
    # User-controlled text is escaped; JSON is served separately, not interpolated as JS.
    tables = Path(__file__).parent.joinpath('common/tables.css').read_text(encoding='utf-8')
    parts = ['<!doctype html><html lang="en" data-table-theme="light"><meta charset="utf-8"><title>XSAI timeline</title>',
             '<style>body{font:15px system-ui;margin:24px}svg{border:1px solid #ccc}pre{white-space:pre-wrap}table{border-collapse:collapse}td,th{padding:6px}.scroll{overflow:auto;max-height:600px}h2{margin-top:32px}' + tables + '</style>',
             '<h1>' + html.escape(data['label']) + '</h1><p><a href="timeline.json">JSON</a> <a style="margin-inline-start:.75em" href="events.csv">CSV</a></p>',
             '<p>Clock mapping: ' + html.escape(data.get('clock_contract', {}).get('reason', 'Unproven')) + '</p>',
             '<ul>' + ''.join('<li>' + html.escape(s) + '</li>' for s in data['limitations']) + '</ul>',
             '<p>CPU selection: ' + html.escape(json.dumps(data['cpu_selection'])) + '</p>',
             '<p>CUTE selection: ' + html.escape(json.dumps(data['cute_selection'])) + '</p>']
    if data.get('component_activity'):
        parts.insert(3, activity_markup(data['component_activity']))
    hardware = [e for e in data['events'] if e['kind'] not in ('residence', 'commit')]
    if hardware:
        parts.append('<label>Zoom <input id="zoom" type="range" min="1" max="10" value="1"></label>')
    for domain in data['domains']:
        events = [e for e in hardware if e['domain'] == domain['id']]
        if not events:
            continue
        parts += ['<h2>' + domain['id'].upper() + ' — hardware events</h2>',
                  '<p>Unit: recorded timestamp cycles. Scope: ' + html.escape(json.dumps(domain['scope'])) + '</p>']
        begin, end = domain['origin'], domain['end']
        tracks = list(dict.fromkeys(e['track'] for e in events))
        # Intervals can overlap on a track. Rows separate event glyphs,
        # with full exact timestamps in tooltips/table rather than inferred occupancy.
        height = 45 + len(tracks) * 85
        shapes = [f'<svg width="1400" height="{height}" viewBox="0 0 1400 {height}">']
        shapes += [f'<text x="190" y="18">{begin}</text><text x="1260" y="18">{end}</text>']
        for index, track in enumerate(tracks):
            shapes += [f'<text x="4" y="{42+index*85}">{html.escape(track)}</text>']
        lanes = Counter()
        for event in events:
            x = 190 + (event['begin'] - begin) / max(1, end - begin) * 1190
            width = max(1, (event['end'] - event['begin']) / max(1, end - begin) * 1190)
            lane = lanes[event['track']] % 5
            lanes[event['track']] += 1
            y = 30 + tracks.index(event['track']) * 85 + lane * 12
            title = html.escape(json.dumps(event, ensure_ascii=False))
            shapes += [f'<rect x="{x:.3f}" y="{y}" width="{width:.3f}" height="10" fill="#3478b9" opacity="0.65"><title>{title}</title></rect>']
        shapes += ['</svg>']
        parts += ['<div class="scroll">' + ''.join(shapes) + '</div>']
    parts += ['<h2>Exact events and source</h2><input id="filter" placeholder="Filter function, PC, source or instruction"><div class="scroll"><table><tr><th>Domain/track</th><th>Begin/end cycles</th><th>Instruction/task and source</th></tr>']
    for event in data['events']:
        parts.append('<tr class="event"><td>' + html.escape(event['domain'] + '/' + event['track']) + '</td><td>' +
                     html.escape(f'{event["begin"]} → {event["end"]}') + '</td><td><pre>' +
                     html.escape(json.dumps(event, ensure_ascii=False)) + '</pre></td></tr>')
    parts += ['</table></div><script>document.getElementById("zoom")?.addEventListener("input",e=>document.querySelectorAll(".scroll > svg").forEach(s=>s.setAttribute("width",1400*e.target.value)));document.getElementById("filter").oninput=e=>document.querySelectorAll(".event").forEach(r=>r.hidden=!r.textContent.toLowerCase().includes(e.target.value.toLowerCase()));</script></html>']
    return ''.join(parts)
