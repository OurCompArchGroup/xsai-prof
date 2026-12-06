"""HTML rendering for Markdown and source-level reports."""
import html
import re


def html_document(md, title):
    # Small dependency-free renderer for the Markdown subset emitted above.
    parts, navigation, table_open, code = [], [], False, False
    def inline(value):
        escaped = html.escape(value)
        def link(match):
            target = html.unescape(match[2])
            if ':' in target or target.startswith('//'):
                return match[0]
            return '<a href="' + html.escape(target, quote=True) + '">' + match[1] + '</a>'
        return re.sub(r'\[([^\]]+)\]\(([^)]+)\)', link, escaped)
    for line in md.splitlines():
        if line.startswith('```'):
            if table_open:
                parts.append('</tbody></table>')
                table_open = False
            parts.append('</code></pre>' if code else '<pre><code>')
            code = not code
        elif code:
            parts.append(html.escape(line) + '\n')
        elif line.startswith('| '):
            cells = re.split(r'(?<!\\)\|', line)[1:-1]
            if all(c.strip() == '---' for c in cells):
                continue
            if not table_open:
                parts.append('<table><thead><tr>' + ''.join('<th>' + html.escape(c.strip()) + '</th>' for c in cells) + '</tr></thead><tbody>')
                table_open = True
            else:
                parts.append('<tr>' + ''.join('<td>' + html.escape(c.strip()) + '</td>' for c in cells) + '</tr>')
        else:
            if table_open:
                parts.append('</tbody></table>')
                table_open = False
            match = re.match(r'^(#{1,3}) (.*)', line)
            if match:
                n, content = len(match[1]), match[2]
                anchor = 'section-' + str(len(parts))
                parts.append(f'<h{n} id="{anchor}">{html.escape(content)}</h{n}>')
                if n == 2:
                    navigation.append(f'<a href="#{anchor}">{html.escape(content)}</a>')
            elif line:
                parts.append('<p>' + inline(line) + '</p>')
    return ('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
            '<title>' + html.escape(title) + '</title><style>'
            'body{font:15px system-ui,sans-serif;color:#172033;max-width:1250px;margin:32px auto;padding:0 20px}'
            'table{display:block;overflow:auto;border-collapse:collapse;width:100%;margin:16px 0}'
            'th,td{border:1px solid #dce2ea;padding:8px;text-align:left}th{background:#edf2f8}'
            'pre{background:#f3f5f8;padding:16px;overflow:auto}h2{margin-top:36px}p{line-height:1.6}'
            'nav{display:flex;gap:12px;flex-wrap:wrap;margin:20px 0}a{color:#145ab5}'
            '</style><header><a href="report.json">JSON</a> <a style="margin-inline-start:.75em" href="report.md">Markdown</a></header>' +
            '<nav>' + ''.join(navigation) + '</nav>' + ''.join(parts) + '</html>')


def source_html(trace):
    """Self-contained, searchable PC details; never read a mutable source tree."""
    escape = html.escape
    rows = []
    for pc in trace['pcs']:
        source = pc.get('archived_source')
        snippet = ''
        if source:
            snippet = '<p>Verified archive: ' + escape(source['file']) + '</p><pre>' + escape(
                '\n'.join(f'{line["number"]}: {line["text"]}' for line in source['lines'])) + '</pre>'
        rows.append('<details><summary>' + escape(
            f'{pc["pc"]} | {pc["function"]} | count {pc["instructions"]} | '
            f'attributed cycles {pc["retirement_cycles"]} | {pc["instruction"]}') +
            '</summary><p>' + escape(pc['source']) + '</p><pre>' +
            escape(pc['disassembly_context']) + '</pre>' + snippet + '</details>')
    return ('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
            '<title>XSAI source and assembly</title><style>body{font:15px system-ui;max-width:1400px;margin:30px auto;padding:0 20px}'
            'input{width:90%;padding:12px;margin:12px 0}details{border-bottom:1px solid #ddd;padding:10px}'
            'summary{cursor:pointer;font-family:monospace}pre{background:#f3f5f8;padding:15px;overflow:auto}</style>'
            '<a href="index.html">Report</a> <a style="margin-inline-start:.75em" href="report.json">JSON</a><h1>Source and assembly</h1>'
            '<p>All PCs in the selected ROI, sorted by retirement attribution. Counts are emitted instructions; '
            'attributed cycles are not exclusive execution time. Source text appears only from verified archives.</p>'
            '<label>Filter function, instruction or source <input id="filter" type="search" placeholder="e.g. flash_attention_update_i8 or vle8.v"></label>'
            '<p id="count"></p><main>' + ''.join(rows) + '</main><script>'
            'const rows=[...document.querySelectorAll("details")], input=document.querySelector("#filter");'
            'function filter(){const q=input.value.toLowerCase();let n=0;for(const r of rows){'
            'r.hidden=!r.textContent.toLowerCase().includes(q);if(!r.hidden)n++;}'
            'document.querySelector("#count").textContent=n+" / "+rows.length+" PCs";}'
            'input.addEventListener("input",filter);filter();</script></html>')
