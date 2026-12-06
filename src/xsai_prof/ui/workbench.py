"""Offline browser views of the exact same validated analysis JSON."""
import base64
import json
from pathlib import Path


def html_view(data):
    encoded = json.dumps(data, ensure_ascii=False).replace('<', '\\u003c').replace('\u2028', '\\u2028').replace('\u2029', '\\u2029')
    workbench = Path(__file__).with_name('report.js').read_text(encoding='utf-8')
    assets = Path(__file__).parent
    template = (assets / 'workbench.html').read_text(encoding='utf-8')
    return (template.replace('__WORKBENCH__', workbench)
            .replace('__FINDINGS_JS__', (assets/'findings.js').read_text())
            .replace('__SUMMARY_RULES__', (assets.parent/'analysis/summary_rules.json').read_text())
            .replace('__BRAND_LOGO__', base64.b64encode((assets / 'logo.png').read_bytes()).decode('ascii'))
            .replace('__TABLE_CSS__', (assets/'tables.css').read_text())
            .replace('__ACTIVITY_STYLE__', (assets/'activity.css').read_text())
            .replace('__SAMPLING_JS__', (assets/'sampling.js').read_text())
            .replace('__ACTIVITY_JS__', (assets/'activity.js').read_text())
            .replace('__CUTE_JS__', (assets/'cute.js').read_text())
            .replace('__CUTE_CSS__', (assets/'cute.css').read_text())
            .replace('__SOURCE_JS__', (assets/'source.js').read_text())
            .replace('__ELEMENTS_JS__', (assets/'elements.js').read_text())
            .replace('__DATA__', encoded))


def cute_html(data, view):
    """Render the same CUTE explorer for a standalone event database."""
    assets = Path(__file__).parent
    style = (assets/'cute.css').read_text() + (assets/'tables.css').read_text()
    scripts = (assets/'elements.js').read_text() + (assets/'cute.js').read_text()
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
