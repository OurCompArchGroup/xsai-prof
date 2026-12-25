"""Offline browser views of the exact same validated analysis JSON."""
import base64
import json
from pathlib import Path


def _render(kind, data, peer, assets):
    from urllib.parse import quote

    root = Path(__file__).parent
    page = (root / kind / 'workbench.html').read_text(encoding='utf-8')
    for key, name in (('THEME', 'common/theme.css'), ('TABLE_CSS', 'common/tables.css'),
                      ('VIEWPORT_CSS', 'common/viewport.css'),
                      ('ELEMENTS_JS', 'common/elements.js'), ('VIEWPORT_JS', 'common/viewport.js'),
                      *assets.items()):
        page = page.replace('__' + key + '__', (root / name).read_text(encoding='utf-8'))
    logo = base64.b64encode((root / 'common/logo.png').read_bytes()).decode('ascii')
    page = page.replace('__BRAND_LOGO__', logo)
    label = 'Operator Summary' if kind == 'system' else 'System'
    link = f'<a class="peer" href="./{quote(peer, safe="")}">Open {label} ↗</a>' if peer else ''
    encoded = json.dumps(data, ensure_ascii=True).replace('<', '\\u003c')
    shell, payload = page.split('__DATA__')
    return shell.replace('__PEER__', link) + encoded + payload


def html_view(data, *, system=None):
    return _render('operator', data, system, {
        'WORKBENCH': 'operator/report.js', 'FINDINGS_JS': 'operator/findings.js',
        'SUMMARY_RULES': '../analysis/operator/summary_rules.json',
        'ACTIVITY_STYLE': 'operator/activity.css', 'SAMPLING_JS': 'operator/sampling.js',
        'EVENTS_JS': 'operator/events.js', 'ACTIVITY_JS': 'operator/activity.js',
        'CUTE_JS': 'operator/cute.js', 'CUTE_CSS': 'operator/cute.css',
        'SOURCE_JS': 'operator/source.js',
    })


def system_view(data, operator):
    from xsai_prof.analysis.system.reader import from_analysis

    payload = {'label': data.get('display_title') or data['label'],
               'system': data.get('system') or from_analysis(data),
               'version': data.get('producer', {}).get('version')}
    return _render('system', payload, operator, {
        'SYSTEM_CSS': 'system/style.css', 'SYSTEM_JS': 'system/calls.js',
    })


def cute_html(data, view):
    """Render the same CUTE explorer for a standalone event database."""
    assets = Path(__file__).parent
    style = (assets/'operator/cute.css').read_text() + (assets/'common/tables.css').read_text()
    scripts = (assets/'common/elements.js').read_text() + (assets/'operator/cute.js').read_text()
    encoded = json.dumps(data, ensure_ascii=True).replace('<', '\\u003c')
    return ('''<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>XSAI-Prof | CUTE events</title>
<style>body{font:14px system-ui;background:#191b1e;color:#e7e8eb;margin:24px}
button,input,select,article,table{background:#232629;color:inherit;border:1px solid #494c50;padding:6px}
.toolbar{display:flex;gap:8px;align-items:center;flex-wrap:wrap}.scroll{overflow:auto}
table{border-collapse:collapse;width:100%}td,th{text-align:left;padding:7px;border-bottom:1px solid #414345}
svg text{fill:#cbd5e1}.report-note{color:#bac4d1}
''' + style + '</style><main id="cute"><h1>CUTE Instruction Dependencies</h1></main><script type="application/json" id="data">'
            + encoded + '</script><script>' + scripts
            + "renderCute(document.getElementById('cute'), JSON.parse(document.getElementById('data').textContent), "
            + json.dumps(view) + ');</script></html>')
