#!/usr/bin/env python3
"""Optional real Chromium acceptance; playwright is a test-only dependency."""
import argparse
import csv
import hashlib
import json
import re
from pathlib import Path


def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(analysis, output, baseline=None, incompatible=None):
    from playwright.sync_api import sync_playwright
    analysis,output=analysis.resolve(),output.resolve()
    assert not output.exists(),'Preserve browser attempts'
    output.mkdir(parents=True)
    data=json.loads((analysis/'analysis.json').read_text());checks=[];errors=[];requests=[]
    with sync_playwright() as api:
        browser=api.chromium.launch(headless=True,args=['--no-sandbox'])
        page=browser.new_page(viewport={'width':1440,'height':1000})
        page.context.set_offline(True)
        page.on('pageerror',lambda error:errors.append(str(error)))
        page.on('request',lambda request:requests.append(request.url))
        page.goto((analysis/'index.html').as_uri());page.wait_for_selector('#kernel-performance')
        assert page.locator('#title').inner_text()==(data.get('display_title') or data['label'])
        assert page.get_by_label('Measured result').count() == int(bool(data['performance']['measurements']))
        assert 'Input shapes' not in page.locator('#kernel-performance').inner_text()
        for m in data['performance']['measurements']:
            for group in ('compute', 'memory'):
                if group in m.get('throughput', {}):
                    assert f"{m['throughput'][group]:.2f}%" in page.locator('#kernel-performance').inner_text()
        def check_bar(cell, percent):
            extent, fill, align = cell.evaluate("""el => {
                const s = getComputedStyle(el);
                return [parseFloat(s.getPropertyValue('--extent')), s.backgroundImage, s.textAlign];
            }""")
            assert abs(extent - min(100, abs(percent))) < 0.006, (extent, percent)
            assert 'to left' in fill and align == 'right', (fill, align)

        def check_labels():
            labels = page.locator('header,nav,h1,h2,h3,summary,button,option,dt,th,[title]').evaluate_all(
                "nodes => nodes.flatMap(node => [node.textContent, node.title || ''])")
            for label in [page.title(), *labels]:
                assert not any(mark in label for mark in ('\u00b7', '\u2022', '\u22c5')), label

        check_labels()

        def visit(name):
            if name in ('ranges','calls'):
                page.locator('#tab-context').click()
            else:page.locator('#tab-'+name).click()
            assert page.locator('#'+name).is_visible()

        assert page.locator('#nav button').all_text_contents()==['Summary','Details','Timeline','Source','Context','Comments','Raw','Session']
        explorer=page.locator('#project-explorer')
        assert explorer.is_visible()
        explorer.get_by_label('Filter reports').fill('no matches for this capture')
        assert not explorer.locator('[aria-current=true]').is_visible()
        explorer.get_by_label('Filter reports').fill('')
        explorer.get_by_text('Hide explorer',exact=True).click()
        assert not explorer.is_visible()
        page.get_by_role('button',name='Project explorer',exact=True).click()
        page.locator('#tab-overview').focus()
        page.keyboard.press('ArrowRight')
        assert page.locator('#details').is_visible()
        visit('context')
        assert not page.locator('#subnav').count()
        assert not page.locator('#context #timeline').count()
        assert page.locator('#context #calls').is_visible()==bool(data.get('instruction_navigation',{}).get('calls'))
        assert page.locator('#context #ranges').is_visible()==bool(data.get('ranges',{}).get('events'))
        page.evaluate("location.hash='timeline'")
        page.wait_for_function("document.querySelector('#timeline.active') !== null")
        assert page.get_by_role('tab',name='Timeline').get_attribute('aria-selected')=='true'
        views=['overview','details','timeline','context','source','comparison','comments','raw','session']
        for name in views:
            visit(name)
            assert not re.search(r'\b[0-9a-f]{40,64}\b|sha-?256',page.locator('body').inner_text(),re.I),name
            page.screenshot(path=str(output/(name+'.png')))
        checks.append('Offline file report renders without a server and every navigation tab works')
        visit('overview')
        page.locator('#documents').get_by_text('Welcome',exact=True).click()
        example={'schema':data['schema'],'label':'Second report','performance':data['performance']}
        page.get_by_label('Open report',exact=True).set_input_files(
            {'name':'second.json','mimeType':'application/json','buffer':json.dumps(example).encode()})
        second=page.frame_locator('iframe.report-document').locator('#kernel-performance')
        second.wait_for(state='visible',timeout=10000)
        page.locator('#documents button').nth(1).click()
        assert page.locator('#kernel-performance').is_visible()
        page.get_by_text('Tools',exact=True).click()
        page.get_by_role('button',name='Find instruction').click()
        assert page.locator('#source-search').evaluate('el=>el===document.activeElement')
        checks.append('Welcome opens a second offline report and Tools navigates to instruction search')
        visit('overview')
        assert 'Implementation' not in page.locator('#kernel-performance thead').inner_text()
        toolbar=page.locator('.results-toolbar')
        for width in (1440,390):
            page.set_viewport_size({'width':width,'height':1000})
            boxes=toolbar.locator('h2, .transpose-button, summary').evaluate_all(
                'els=>els.map(el=>el.getBoundingClientRect().toJSON())')
            assert len(boxes)==3 and max(b['top'] for b in boxes)<min(b['bottom'] for b in boxes),boxes
        page.set_viewport_size({'width':1440,'height':1000})
        measured=data['performance']['measurements']
        if measured and measured[0].get('throughput',{}).get('pipelines'):
            throughput=measured[0]['throughput']
            peak=max(throughput['pipelines'],key=lambda p:p['percent'])
            work=data.get('performance_identity',{}).get('workload_contract',{}).get('workload',{})
            finding=page.locator('#overview .finding-detail')
            if work.get('id') in ('independent-rvv-add-n65','cute-gemm-m64-k32-n4'):
                assert finding.is_visible() and finding.locator('.finding-copy p').count()==2
                assert finding.locator('.info-icon').is_visible()
                title=finding.get_by_role('button')
                left,right=title.bounding_box(),finding.locator('.finding-copy').bounding_box()
                assert left['x']+left['width']<=right['x']
                if work['op']=='gemm':
                    assert '521 CUTE cycles' in finding.inner_text() and '2,062 cycles' in finding.inner_text()
                    assert '3 captured pairs' in finding.inner_text()
                    title.click()
                    assert 'Store:16' in page.locator('#cute-detail h3').first.inner_text()
                    assert page.evaluate('''()=>{const c=structuredClone(cd);
                      c.nodes.find(n=>n.id==='Compute:15').issue=c.nodes.find(n=>n.id==='Store:10').finish-1;
                      return !serialWriteback(c) && !serialWriteback({...cd,edges:[]})}''')
                else:
                    assert '34 iterations across 2 calls' in finding.inner_text()
                    assert '65 elements' in finding.inner_text()
                    title.click()
                    assert page.locator('#source-instructions tr[aria-current=true]').inner_text().count('vsetvli')
                    assert page.evaluate('''()=>{const x=structuredClone(d);
                        x.timeline.events.find(e=>e.name.startsWith('vadd.vv')).name='vsub.vv v8,v8,v9';
                        return !singleVectorAdd(x,timedWork) &&
                          !singleVectorAdd({...d,collector:{mode:'sampled'}},timedWork)}''')
                assert page.evaluate('!workloadFinding(d,{unit:"PROGRAM",op:"unrelated"},timedWork)')
            visit('details')
            sol=page.locator('[data-section=sol]')
            table=sol.locator('#sol-overview')
            assert not sol.locator('.sol-inspector').is_visible()
            assert not sol.locator('.metric-inspect button:visible').count()
            window=throughput['window']
            assert table.locator('tbody tr').first.locator('td').last.inner_text()==f"{window['end']-window['begin']:,}"
            assert all(p['name'] not in sol.inner_text() for p in throughput['pipelines'])
            if all(k in throughput for k in ('compute','memory')) and round(throughput['compute'],2)!=round(throughput['memory'],2):
                note=sol.locator('.sol-finding')
                assert note.locator('.info-icon').is_visible()
                higher='memory' if throughput['memory']>throughput['compute'] else 'compute'
                target=page.locator('[data-section='+higher+']')
                target.evaluate('s=>s.open=false')
                note.get_by_role('button').click()
                assert target.evaluate('s=>s.open')

            sol.screenshot(path=str(output/'sol-overview.png'))
            for group,label in [('compute','Compute Throughput'),('memory','Memory Throughput')]:
                members=[p for p in throughput['pipelines'] if p['reference']['group']==group]
                if not members:continue
                idx=table.locator('th').all_text_contents().index(label)
                cell=table.locator('tbody tr').first.locator('td').nth(idx)
                check_bar(cell,throughput[group])
                cell.get_by_role('button').click()
                assert sol.locator('.metric-inspect h3').inner_text()==max(members,key=lambda p:p['percent'])['name']
                for member in members:
                    sol.get_by_label('Measured pipeline').select_option(member['name'])
                    assert sol.locator('.sol-equation').inner_text().endswith(f"= {member['percent']:.2f}%")
                sol.get_by_role('button',name='Close',exact=True).click()
                assert not sol.locator('.sol-inspector').is_visible()
            idx=table.locator('th').all_text_contents().index(
                'Compute Throughput' if peak['reference']['group']=='compute' else 'Memory Throughput')
            table.locator('tbody tr').first.locator('td').nth(idx).get_by_role('button').click()
            assert sol.locator('.metric-inspect h3').inner_text()==peak['name']
            assert f"{peak['count']:,}" in sol.locator('.metric-inspect').inner_text()
            page.screenshot(path=str(output/'finding-calculation.png'))
            if peak.get('related_pcs'):
                pc=peak['related_pcs'][0]
                sol.locator('.metric-inspect').get_by_role('button',name=re.compile('^'+pc+' ')).click()
                assert page.locator('#source-instructions tr[aria-current=true] td').first.inner_text()==pc
                page.screenshot(path=str(output/'finding-instruction.png'))
                visit('details')
            inspect=sol.get_by_role('button',name=re.compile(r'^Inspect .* in Source$'))
            if inspect.count():
                function=inspect.inner_text().removeprefix('Inspect ').removesuffix(' in Source')
                inspect.click()
                current=page.locator('#source-instructions tr[aria-current=true]')
                assert current.locator('td').nth(3).inner_text()==function
                page.screenshot(path=str(output/'finding-source.png'))
            visit('details')
            if sol.get_by_role('button',name='Open first traced call in Timeline').count():
                visit('timeline')
                if page.locator('#timeline-events').is_visible():
                    page.locator('#timeline-events').evaluate('e=>e.open=true')
                    page.locator('#timeline-filter').fill('old filter with zero matches')
                visit('details')
                sol.get_by_role('button',name='Open first traced call in Timeline').click()
                assert page.locator('#timeline-filter').input_value()==''
                assert page.locator('#timeline-scope').get_by_role('columnheader',name='Return cycle (CPU)').is_visible()
                page.screenshot(path=str(output/'finding-interval.png'))
                page.locator('#timeline').get_by_role('button',name='Show full capture').click()
                if page.locator('#timeline-events').is_visible():
                    page.locator('#timeline-events').evaluate('e=>e.open=false')
            checks.append('Findings link to trace evidence; measured throughput links to its calculation')
        visit('details')
        def check_details_order(result):
            blocks=page.locator('#details .measure-section')
            titles=blocks.evaluate_all("bs=>bs.map(b=>b.querySelector('summary').firstChild.textContent)")
            prefix=[]
            if result and result.get('throughput',{}).get('pipelines'):
                prefix.append('Speed Of Light Throughput')
            if data.get('timeline',{}).get('sampling'):
                prefix.append('PM Sampling')
            if result:
                prefix.append('Compute Workload Analysis')
            assert titles[:len(prefix)]==prefix, titles
            assert page.get_by_label('Go to section').locator('option').all_text_contents()[1:]==titles
            assert blocks.evaluate_all("bs=>bs.every(b=>getComputedStyle(b).borderTop==='2px solid rgb(255, 138, 61)')")

        check_details_order(next(iter(measured),None))
        current = next(iter(measured), {}) or {}
        hw = current.get('throughput', {}).get('hardware')
        if hw:
            memory = page.locator('[data-section="memory"]')
            units = page.locator('[data-section="compute"]')
            assert not units.locator('.hardware-breakdown[open]').count()
            assert not memory.locator('.hardware-breakdown[open]').count()
            if hw.get('issue_groups'):
                for group in hw['issue_groups']:
                    cell = units.get_by_role('row').filter(has_text=group['name']).locator('td').last
                    assert cell.inner_text() == f"{group['slot_percent']:.2f}%"
            units.screenshot(path=str(output/'compute-workload.png'))
            memory.screenshot(path=str(output/'memory-workload.png'))
            cache_box = memory.locator('details').filter(has=page.get_by_text('Cache requests and hits',exact=True))
            cache_box.locator('summary').click()
            for c in hw['caches']:
                row = cache_box.get_by_role('row').filter(has_text=c['traffic'])
                assert int(row.locator('td').nth(2).inner_text()) == c['accesses']
                assert row.locator('td').last.inner_text() == (f"{c['hit_percent']:.2f}%" if c['accesses'] else 'No lookups')
            cache_box.locator('summary').click()
            axi = memory.locator('details').filter(has=page.get_by_text('External memory AXI port and transfer pipelines',exact=True))
            axi.locator('summary').click()
            for entry in hw['external_memory_axi']:
                cells = axi.get_by_role('table').first.get_by_role('row').filter(has_text=entry['direction']).locator('td')
                assert [int(cells.nth(i).inner_text()) for i in (1,2)] == [entry['requests'], entry['data_beats']]
            axi.locator('summary').click()
            if hw.get('issue_groups'):
                box = units.locator('details').filter(has=page.get_by_text('Execution ports and RVV operations',exact=True))
                box.locator('summary').click()
                for port in hw['issue_ports']:
                    row = box.get_by_role('row').filter(has_text=port['name'])
                    assert int(row.locator('td').nth(2).inner_text()) == port['accepted']
                box.locator('summary').click()
            checks.append('Hardware port counts and cache hit rates match the selected timed window')
        assert not page.get_by_text('Findings in the captured range',exact=True).count()
        first=page.locator('#hotspot-table tbody tr').first
        scope=data.get('hardware',{}).get('hotspots',{}).get('scope') or {}
        if scope.get('roi_cycles') and first.locator('button').count():
            visit('details')
            observed={h['function']:h['retirement_gap_cycles'] for h in data['diagnosis']['observations'] if h['kind']=='hotspot'}
            for row in page.locator('#hotspot-table tbody tr').all():
                cycles=observed[row.locator('td').first.inner_text()]
                share=100*cycles/scope['roi_cycles']
                cell=row.locator('td').nth(2)
                assert cell.inner_text()==f'{cycles:,} ({share:.2f}%)'
                check_bar(cell, share)
            assert not page.get_by_text('CPU cycle attribution',exact=True).count()
            assert f"{scope['roi_cycles']:,} CPU cycles" in first.locator('xpath=ancestor::details').locator('.report-note').inner_text()
            name=first.locator('button').inner_text()
            first.locator('button').click()
            assert name in page.locator('#source-detail h3').first.inner_text()
            checks.append('Function hotspots link to Source and show cycle counts and shares against the captured range')
        visit('details')
        if data.get('memory',{}).get('status')=='available':
            page.locator('#traffic-details summary').click()
            returned=data['memory']['metrics']['read_payload_bytes']
            assert str(returned) in page.locator('#ame-metrics').inner_text() if returned is not None else 'Actual return payload bytes' not in page.locator('#ame-metrics').inner_text()
            page.screenshot(path=str(output/'memory.png'),full_page=True)
        checks.append('Memory workload sections follow available interface observations')
        groups = data.get('timeline',{}).get('sampling',[])
        assert page.locator('.pm-sampling').count()==int(bool(groups))
        if groups:
            section = page.locator('#details .pm-sampling')
            tabs = section.locator('.sample-tabs')
            if tabs.count():
                if any(g.get('event_group') for g in groups):
                    for name in ('Compute','Memory','Pipeline','Cache'):
                        button=tabs.get_by_text(name,exact=True)
                        if button.count():
                            button.click()
                            assert section.locator('.sample-plots svg').count()
                            section.screenshot(path=str(output/('pm-'+name.lower()+'.png')))
                tabs.get_by_text('Custom',exact=True).click()
            group_picker = section.get_by_label('Sample source')
            for index, group in enumerate(groups):
                if len(groups)>1:group_picker.select_option(index=index)
                metric = section.get_by_label('Sample metric',exact=True)
                metric.select_option(index=len(group['series'])-1)
                if len(group['series'])>1:
                    section.get_by_label('Second sample metric').select_option(index=1)
                    assert section.locator('.sample-plots svg').count()==2
                picker = section.get_by_label('Sample interval')
                picker.focus()
                page.keyboard.press('End')
                last = int(picker.input_value())
                assert f"{group['begin'][last]:,}" in section.locator('output').inner_text()
                assert '=' not in section.locator('output').inner_text()
                meta=section.locator('.hardware-breakdown')
                assert not meta.locator('.sample-fields').is_visible()
                meta.locator('summary').click()
                assert f"{group['end'][last]:,})" in meta.locator('.sample-counts').inner_text()
                assert '=' in meta.locator('.sample-counts').inner_text()
                meta.locator('summary').click()
            if len(groups)>1:group_picker.select_option(index=0)
            slider=section.get_by_label('Sample interval')
            before=(int(slider.get_attribute('min')),int(slider.get_attribute('max')))
            if before[1]>before[0]:
                slider.focus()
                page.keyboard.press('End')
                section.get_by_text('Zoom in',exact=True).click()
                assert int(slider.get_attribute('min'))>before[0] and int(slider.input_value())==before[1]
                section.get_by_text('Reset zoom',exact=True).click()
                assert int(slider.get_attribute('min'))==before[0] and int(slider.input_value())==before[1]
            with page.expect_download() as download:
                section.get_by_text('Export samples',exact=True).click()
            with download.value.path().open() as stream:
                rows=list(csv.DictReader(stream))
            group=groups[0]
            start=int(section.get_by_label('Sample interval').get_attribute('min'))
            end=int(section.get_by_label('Sample interval').get_attribute('max'))+1
            assert len(rows)==(end-start)*len(group['series'])
            for j, row in enumerate(rows):
                metric=group['series'][j//(end-start)]
                i=start+j%(end-start)
                a,b=group['begin'][i],group['end'][i]
                assert (int(row['Begin (inclusive)']),int(row['End (exclusive)']))==(a,b)
                assert int(row['Count'])==metric['counts'][i] and row['Unit']==metric['unit']
                assert abs(float(row['Rate'])-metric['counts'][i]/(b-a))<1e-10
            section.screenshot(path=str(output/'pm-sampling.png'))
            checks.append('Sampling sources, paired charts, keyboard cursor, CSV endpoints, counts and rates')
        page.locator('#tab-source').click()
        if data.get('source_pcs'):
            page.set_viewport_size({'width':1024,'height':768})
            scroll=page.locator('#assembly-list > .scroll')
            if scroll.evaluate('s=>s.scrollHeight>s.clientHeight && s.scrollWidth>s.clientWidth'):
                scroll.scroll_into_view_if_needed()
                for x,y in ((0,100),(75,0),(75,100)):
                    scroll.evaluate('(s,xy)=>s.scrollTo(...xy)',[x,y])
                    page.evaluate('()=>new Promise(requestAnimationFrame)')
                    state=scroll.evaluate('''s=>{
                        const r=s.getBoundingClientRect(), h=s.querySelector('th').getBoundingClientRect();
                        const at=(x,y)=>document.elementFromPoint(x,y)?.closest('th,td');
                        const corner=at(r.left+8,r.top+8), address=at(r.left+8,h.bottom+8);
                        return [s.scrollLeft,s.scrollTop,corner?.textContent,address?.cellIndex,
                                address?.tagName,address?.getBoundingClientRect().left-r.left];
                    }''')
                    assert (state[0]>0)==bool(x) and (state[1]>0)==bool(y), state
                    assert state[2:5]==['PC',0,'TD'] and abs(state[5])<=2, state
                scroll.evaluate('s=>s.scrollTo(0,0)')
                checks.append('PC header stays visible above address rows during vertical and horizontal scrolling')
            page.set_viewport_size({'width':1440,'height':1000})
            first=data['source_pcs'][0]
            page.locator('#source-search').fill(first['pc'])
            assert page.locator('#source-instructions tbody tr').count()>=1
            page.locator('#source-instructions tbody tr').first.click()
            assert first['pc'] in page.locator('#source-detail').inner_text()
            page.get_by_label('Instruction metric').select_option('instructions')
            row=page.locator('#source-instructions tbody tr[aria-current=true]')
            assert int(row.locator('td').nth(2).inner_text().replace(',',''))==first['instructions']
            for mode in ('global', 'function'):
                page.get_by_label('Metric display').select_option(mode)
                total=sum(p['instructions'] for p in data['source_pcs']
                          if mode=='global' or p['function']==first['function'])
                if total:
                    share=100*first['instructions']/total
                    cell=row.locator('td').nth(2)
                    assert abs(float(cell.inner_text().rstrip('%'))-share)<=0.0051
                    check_bar(cell, share)
            page.get_by_label('Metric display').select_option('absolute')
            if first.get('archived_source'):
                archive=first['archived_source']
                page.locator('#source-detail button[aria-current=line]').click()
                expected={p['pc'] for p in data['source_pcs'] if (p.get('archived_source') or {}).get('file')==archive['file']
                          and p['archived_source']['line']==archive['line']}
                assert set(page.locator('#source-instructions tbody tr td:first-child').all_text_contents())==expected
                page.screenshot(path=str(output/'source-line.png'))
        files=data.get('source_files') or {}
        if files:
            name=next(iter(files))
            page.get_by_label('Source file',exact=True).select_option(name)
            assert page.locator('#source-detail .code-line').count()==len(files[name])
            first_pc=page.locator('#source-instructions [aria-current=true] td').first.inner_text()
            if page.get_by_role('button',name='Next',exact=True).is_enabled():
                page.get_by_role('button',name='Next',exact=True).click()
                assert first_pc!=page.locator('#source-instructions [aria-current=true] td').first.inner_text()
                page.get_by_role('button',name='Previous',exact=True).click()
            heat=page.locator('.pc-heatmap button').last
            if heat.count():
                target=heat.get_attribute('title').split(' / ')[0]
                heat.click()
                assert page.locator('#source-instructions [aria-current=true] td').first.inner_text()==target
            page.get_by_label('Code view').select_option('assembly')
            assert not page.locator('#source-detail').is_visible()
            page.get_by_label('Code view').select_option('both')
            page.get_by_label('Source file',exact=True).select_option('')
            page.get_by_label('Search mode').select_option('value')
            page.locator('#source-search').fill('>= 0')
            assert page.locator('#source-instructions tbody tr').count()>0
            page.get_by_label('Search mode').select_option('text')
            checks.append('Complete archived file, instruction navigation, views and metric comparisons')
        inline=data.get('inline_sites',{})
        if inline:
            pc,chain=next(iter(inline.items()))
            page.locator('#source-search').fill(pc)
            panel=page.locator('#source-detail details').filter(has=page.get_by_text('Inline functions',exact=True))
            assert panel.locator('table').first.locator('tbody tr td:first-child').all_text_contents()==[f['function'] for f in chain]
            for frame in chain:
                if frame.get('archived'):
                    panel.get_by_role('button',name=f"{frame['file']}:{frame['line']}",exact=True).click()
                    assert files[frame['file']][frame['line']-1] in panel.locator('pre').inner_text()
            panel.get_by_role('button',name=pc,exact=True).click()
            assert page.locator('#source-instructions [aria-current=true] td').first.inner_text()==pc
            page.screenshot(path=str(output/'inline-functions.png'))
            checks.append('Inline frames, archived caller lines and per-call-site PC selection')
        if len(data.get('source_pcs',[]))>=2:
            page.locator('#source-search').fill('')
            page.get_by_label('Instruction metric').select_option('instructions')
            page.get_by_label('Select PCs for statistics').check()
            addresses=page.locator('#source-instructions tbody tr td:first-child').all_text_contents()[:2]
            for address in addresses:page.get_by_label('Include '+address,exact=True).check()
            counts=[p['instructions'] for p in data['source_pcs'] if p['pc'] in addresses]
            stats=page.locator('#source details').filter(has=page.get_by_text('Selected PC statistics',exact=True))
            cells=stats.locator('tbody tr td').all_text_contents()
            assert [float(v.replace(',','')) for v in cells[1:]]==[2,min(counts),max(counts),sum(counts)/2]
            page.get_by_label('Select PCs for statistics').uncheck()
            page.locator('#source-instructions tbody tr').first.focus()
            page.keyboard.press('ArrowDown')
            assert page.locator('#source-instructions tr[aria-current=true] td').first.inner_text()==addresses[1]
            checks.append('Keyboard PC navigation and statistics on explicitly selected PC values')
        edges=data.get('instruction_navigation',{}).get('register_edges',[])
        if edges:
            edge=edges[0]
            page.locator('#source-search').fill(edge['producer'])
            dep=page.locator('#source details').filter(has=page.get_by_text('Instruction register dependencies',exact=True))
            assert dep.evaluate('d=>d.open')
            dep.get_by_role('button',name=edge['consumer'],exact=True).first.click()
            assert page.locator('#source-instructions tr[aria-current=true] td').first.inner_text()==edge['consumer']
            page.get_by_role('button',name='Comment on instruction').click()
            page.get_by_label('Comment',exact=True).fill('Inspect operand')
            page.get_by_role('button',name='Open location').click()
            assert page.get_by_label('Source markers').is_visible()
            checks.append('Register producer-to-consumer navigation and source annotation return to the selected PC')
        page.locator('#source-search').fill('not-a-recorded-function-08')
        assert page.locator('#source-instructions tbody tr').count()==0
        page.locator('#source-search').fill('')
        checks.append('Source search, empty matches and recorded row detail work')
        def check_cycle_view(toolbar):
            def bounds():
                text=toolbar.locator('output').inner_text().replace(',', '')
                return tuple(map(int,re.match(r'(\d+)–(\d+)',text).groups()))
            first,last=bounds()
            if last-first<=1:
                return
            slider=toolbar.get_by_role('slider')
            slider.focus()
            slider.press('End')
            a,b=bounds()
            assert b-a==1
            slider.press('Home')
            assert bounds()==(first,last)
            toolbar.get_by_role('button',name='Zoom in',exact=True).click()
            left,right=bounds()
            assert first<=left<right<=last and right-left<last-first
            pan=toolbar.get_by_role('button',name='Pan left',exact=True)
            if pan.is_enabled():
                pan.click()
                a,b=bounds()
                assert a<left and b-a==right-left
            toolbar.get_by_role('button',name='Zoom out',exact=True).click()
            fit=toolbar.get_by_role('button',name='Fit range',exact=True)
            if fit.is_enabled():
                fit.click()
            assert bounds()==(first,last)

        visit('timeline')
        full_capture=page.locator('#timeline').get_by_role('button',name='Show full capture')
        if full_capture.is_visible():full_capture.click()
        if data.get('timeline',{}).get('component_activity'):
            assert page.locator('#timeline .activity').is_visible()
            chart=page.locator('#timeline .activity')
            assert not chart.locator('.sample-track, .timeline-hpm').count()
            hardware=[g for g in data['timeline'].get('sampling',[]) if g.get('event_group')]
            labels=chart.locator('.activity-name:visible').all_text_contents()
            assert labels==[
                'Instruction Throughput','Frontend Stalls','Backend Stalls',
                'Vector Instructions','AMU Activity','Matrix Compute','Tile Loader 0',
                'Tile Loader 1','Accumulator Load','Accumulator Store',
                'Load / Store Requests','Matrix Read / Write Requests',
                'L1 Data Cache','L2 Cache','Load','Compute','Store'],labels
            headings=chart.locator('.track-section:visible,.native-cute .cycle-viewport strong:visible').all_text_contents()
            assert headings==['CPU Pipeline','Vector Unit (RVV)','Matrix Unit (AMU)',
                              'Memory Subsystem','CUTE Instruction Trace'], headings
            (output/'tracks.json').write_text(json.dumps(labels,indent=2))
            for empty in chart.locator('.empty-track').all():
                line=empty.locator('..')
                assert '—' in line.text_content() and line.get_attribute('title')
            if not data.get('cute_dependencies',{}).get('nodes'):
                assert chart.locator('.empty-trace .empty-track').count()==3
            checks.append('Fixed hardware layout across workloads, including idle units')
            if hardware:
                group=chart.locator('summary.metric-line').filter(has_text=re.compile('^(Load / Store|Matrix Read / Write) Requests'))
                if group.count():
                    graph=group.first.locator('svg')
                    group.first.locator('.activity-name').click()
                    group.first.locator('..').locator('.activity-children .metric-line').first.wait_for(state='visible',timeout=3000)
                    group.first.locator('.activity-name').click()
                    graph.click()
                    assert chart.locator('.metric-tip.pinned tbody tr').count()>=2
                    assert chart.locator('.metric-cursor').is_visible()
                    chart.get_by_title('Unpin').click()
                    picker=chart.get_by_label('Timeline view')
                    picker.select_option('Execution')
                    assert not graph.is_visible()
                    picker.select_option('Metrics')
                    assert graph.is_visible()
                    picker.select_option('Overview')
                    checks.append('Timeline groups, shared cursor, pinned sample values and view selection')
                visit('details')
                section.locator('.sample-tabs').get_by_text('Custom',exact=True).click()
                selected=section.get_by_label('Sample metric',exact=True)
                if 'All HPM' in group_picker.locator('option:checked').inner_text():
                    assert selected.locator('option').count()==sum(len(g['series']) for g in hardware)
                else:
                    group_picker.select_option(index=groups.index(hardware[0]))
                query=section.get_by_label('Find sample event')
                query.fill('no event matches')
                assert not section.locator('figure').count()
                event=selected_event=hardware[0]['series'][0]['name']
                if any(m['name']=='amu_mem_wr_req' for g in hardware for m in g['series']):
                    event='Matrix Memory Write Requests'
                    selected_event='amu_mem_wr_req'
                query.fill(event)
                assert selected_event in section.locator('figcaption').first.inner_text()
                query.fill(selected_event)
                sample_group,metric=next((g,m) for g in hardware for m in g['series'] if m['name']==selected_event)
                index=next((i for i,n in enumerate(metric['counts']) if n),0)
                cursor=section.get_by_label('Sample interval',exact=True)
                cursor.fill(str(index))
                cursor.dispatch_event('input')
                begin,end=sample_group['begin'][index],sample_group['end'][index]
                value=metric['counts'][index]
                detail=section.locator('.sample-counts').text_content().replace(',','')
                assert f'[{begin} {end})' in detail and f'{selected_event}: {value} / {end-begin}' in detail,detail
                section.get_by_text('Add to Timeline',exact=True).first.click()
                visit('timeline')
                track=chart.locator('.sample-track')
                assert track.count()==1 and track.locator('rect').count()
                if selected_event=='amu_mem_wr_req':
                    visit('details')
                    section.locator('.sample-tabs').get_by_text('Memory',exact=True).click()
                    same=section.locator('figure').filter(has_text=selected_event)
                    assert same.get_by_text('Remove from Timeline',exact=True).count()==1
                    visit('timeline')
                    assert track.count()==1
                assert selected_event in track.locator('.activity-name').get_attribute('title')
                title=track.locator('rect title').nth(index).text_content()
                assert f'({begin}–{end})' in title and title.startswith(f'{value:,} '),title
                checks.append('Details and Timeline agree on the recorded sample numerator and interval')
                check_cycle_view(chart.locator('.cycle-viewport').first)
                chart.screenshot(path=str(output/'hpm-timeline.png'))
                if selected_event=='amu_mem_wr_req':
                    expected=next(sum(m['counts']) for g in hardware for m in g['series'] if m['name']==selected_event)
                    assert f'{expected:,} requests' in track.inner_text()
                track.hover()
                track.get_by_role('button').click()
                assert not track.count()
                checks.append('PM presets, event search, shared timeline zoom and removable tracks')
            for toolbar in chart.locator('.cycle-viewport').all():
                check_cycle_view(toolbar)
            windows=data['timeline']['component_activity']['windows']
            capture=data['timeline']['component_activity']
            if capture['cute_aligned']:
                gap=(windows[1]['begin'],windows[1]['end']) if len(windows)>1 else None
                unit='CPU cycles'
            else:
                nodes=(data.get('cute_dependencies') or {}).get('nodes',[])
                intervals=sorted((n['issue'],n['finish']) for n in nodes if n.get('issue') is not None
                                 and n.get('finish') is not None and n['finish']>n['issue'])
                merged=[]
                for start,end in intervals:
                    if merged and start<=merged[-1][1]:
                        merged[-1][1]=max(end,merged[-1][1])
                    else:
                        merged.append([start,end])
                gap=max(((a[1],b[0]) for a,b in zip(merged,merged[1:])),key=lambda g:g[1]-g[0],default=None)
                unit='CUTE cycles'
            marker=chart.locator('.activity-line').filter(has_text='Longest CUTE task gap')
            assert marker.count()==int(gap is not None)
            if gap:
                start,end=gap
                picker=chart.get_by_label('Timeline view')
                if picker.count():
                    assert not marker.is_visible()
                    picker.select_option('Execution')
                assert f'{end-start:,} {unit}' in marker.inner_text()
                bars=marker.locator('rect')
                assert bars.count()==3 and bars.nth(1).locator('title').text_content()==f'Longest CUTE task gap ({start}–{end})'
                chart.get_by_role('button',name='Zoom to gap').click()
                region=marker.locator('xpath=../..')
                viewport=region.locator(':scope > .cycle-viewport')
                lo,hi=map(int,re.match(r'(\d+)–(\d+)',viewport.locator('output').inner_text().replace(',','')).groups())
                assert lo<start<end<hi and unit in viewport.locator('output').inner_text()
                region.screenshot(path=str(output/'cute-task-gap.png'))
                if viewport.get_by_text('Fit range',exact=True).is_enabled():
                    viewport.get_by_text('Fit range',exact=True).click()
                if picker.count():picker.select_option('Overview')
            if len(windows)>1 and windows[1]['functions']:
                chart.get_by_role('button',name=windows[1]['label'],exact=False).click()
                function=windows[1]['functions'][0]
                chart.locator('summary').filter(has_text=function['name']).first.click()
                address=function['pcs'][0][0]
                chart.get_by_role('button',name=address,exact=True).first.click()
                selected=page.locator('#source-instructions tr[aria-current] td').first.inner_text()
                assert int(selected,16)==int(address,16)
                checks.append('Timeline instruction opens the same PC in Source')
                visit('timeline')
        hardware=[e for e in data.get('timeline',{}).get('events',[]) if e['kind'] not in ('residence','commit')]
        panel=page.locator('#timeline-events')
        assert panel.is_visible()==bool(hardware)
        if hardware:
            panel.evaluate('e=>e.open=true')
            assert set(page.locator('#timeline-graph rect').evaluate_all("bs=>bs.map(b=>b.dataset.kind)"))=={e['kind'] for e in hardware}
        for toolbar in page.locator('#timeline-graph .cycle-viewport').all():
            check_cycle_view(toolbar)
        def check_event_legends():
            for heading in page.locator('#timeline-graph h3').all():
                assert heading.inner_text() in ('CPU events','CUTE events','Events on the CPU clock')
                section=heading.locator('xpath=following-sibling::div[1]')
                bars=section.locator('rect[data-kind]')
                entries=section.get_by_role('list',name='Event legend').locator('li')
                counts=bars.evaluate_all('''bars=>bars.reduce((totals,bar)=>{
                    const key=getComputedStyle(bar).fill;
                    totals[key]=(totals[key]||0)+1;return totals;
                },{})''')
                for entry in entries.all():
                    color=entry.locator('i').evaluate('el=>getComputedStyle(el).backgroundColor')
                    number=int(re.search(r'\(([\d,]+)\)$',entry.inner_text())[1].replace(',',''))
                    assert counts.pop(color)==number
                assert not counts
                assert not section.locator('[data-kind=residence],[data-kind=commit]').count()
        check_event_legends()
        raw_async=[e for e in data.get('timeline',{}).get('events',[]) if e['kind']=='ame_memory']
        if raw_async:
            shown=page.locator('[data-kind="ame_memory"]')
            assert shown.count()>0,'Instruction display cap must not erase asynchronous AME returns'
            shown.first.click(force=True)
            assert page.locator('#memory').is_visible()
            assert 'Interface event' in page.locator('#memory').inner_text()
            checks.append('Real asynchronous AME intervals survive display caps and open memory without fabricated PC ownership')
        else:
            assert page.locator('[data-kind="ame_memory"]').count()==0
            checks.append('Missing AME events produce no fabricated timeline intervals')
        visit('timeline')
        if hardware:
            combo=panel.get_by_role('combobox',name='Filter hardware events')
            assert combo.get_attribute('placeholder')=='All events'
            combo.click()
            choices=panel.get_by_role('option')
            assert choices.first.inner_text()==f'All events ({len(hardware):,})'
            if len(hardware)==15 and all(e['domain']=='cute' for e in hardware):
                assert choices.count()==7
                before=page.locator('#timeline .activity .cycle-viewport output').all_text_contents()
                for name,n in [('Load',9),('Compute',3),('Store',3),('CUTELoadEvent/1',3),
                               ('CUTELoadEvent/2',3),('CUTELoadEvent/4',3)]:
                    combo.click()
                    options=choices.filter(has_text=re.compile(re.escape(name)+r' \('+str(n)+r'\)$'))
                    options.click()
                    matches=[e for e in hardware if e['track']==name or e['name']=='CUTE'+name+'Event']
                    assert page.locator('#timeline-graph rect').count()==len(matches)==n
                    check_event_legends()
                    assert f'{n} of {n} matching' in panel.inner_text()
                    first,last=min(e['begin'] for e in matches),max(e['end'] for e in matches)
                    assert f'{first:,}–{last:,} CUTE cycles' in panel.inner_text()
                    assert page.locator('#timeline .activity .cycle-viewport output').all_text_contents()==before
                panel.get_by_text('Clear',exact=True).click()
                panel.get_by_role('button',name='Zoom in',exact=True).click()
                zoom=panel.locator('output').inner_text()
                combo.fill('cuteloadevent/2')
                combo.press('ArrowDown')
                combo.press('Enter')
                assert combo.input_value().endswith('CUTELoadEvent/2')
                assert panel.locator('output').inner_text()==zoom
                panel.get_by_text('Clear',exact=True).click()
                panel.get_by_role('button',name='Fit range').click()
                combo.click()
                panel.screenshot(path=str(output/'event-picker.png'))
                page.set_viewport_size({'width':390,'height':844})
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
                panel.screenshot(path=str(output/'picker-mobile.png'))
                page.set_viewport_size({'width':1440,'height':1000})
                combo.press('Escape')
                checks.append('All 15 CUTE events, per-type and lane counts, clocks, legends, keyboard and zoom')
            page.locator('#timeline-filter').fill('not-a-recorded-event-08')
            assert panel.locator('#event-options').inner_text()=='No matching events.'
            assert page.locator('#timeline-graph rect').count()==0
            page.locator('#timeline-filter').fill('')
            assert page.locator('#timeline-graph rect').count()>0
        else:
            assert not page.locator('#timeline-filter').is_visible()
            assert not panel.locator('[role=option]').count()
        if data.get('ranges',{}).get('events'):
            visit('ranges');page.locator('#ranges button').first.click()
            assert page.locator('#timeline.active #timeline-scope tbody td').count()==2
        checks.append('Timeline filtering, reset and recorded range navigation work')
        calls=data.get('instruction_navigation',{}).get('calls',[])
        if calls:
            visit('calls')
            assert page.locator('#guest-calls tbody tr').count()==len(calls)
            stack=page.locator('#selected-call')
            page.locator('#guest-calls tbody tr').first.get_by_role('button').click()
            assert stack.is_visible() and not page.locator('#timeline').is_visible()
            if len(calls)>1 and 'end' in calls[1]:
                page.locator('#guest-calls tbody tr').nth(1).get_by_role('button').click()
                assert calls[1]['callee'] in page.locator('#execution-context').inner_text()
                stack.get_by_text('View in Timeline').click()
                if data['timeline'].get('component_activity',{}).get('windows'):
                    assert page.locator('#timeline .activity-name',has_text='Selected interval').is_visible()
                bounds=page.locator('#timeline-scope tbody td').all_text_contents()
                assert list(map(int,bounds))==[calls[1]['begin'],calls[1]['end']]
                visit('calls')
                assert page.locator('#guest-calls tbody tr').nth(1).get_attribute('aria-current')=='true'
                page.locator('#guest-calls tbody tr').first.get_by_role('button').click()
            call=calls[0]
            page.locator('#calls').get_by_role('button',name=call['caller'],exact=True).first.click()
            assert page.locator('#source-instructions tr[aria-current=true] td').first.inner_text()==call['call_pc']
            if 'end' in call:
                visit('calls')
                stack.get_by_text('View in Timeline').click()
                assert page.locator('#timeline').is_visible()
                assert call['caller']+' → '+call['callee'] in page.locator('#timeline').inner_text()
                check_event_legends()
                cells=page.locator('#timeline-scope tbody td').all_text_contents()
                assert [int(v.replace(',','')) for v in cells]==[call['begin'],call['end']]
                assert panel.is_visible()==bool(page.locator('#timeline-graph rect').count())
                page.locator('#timeline').screenshot(path=str(output/'call-interval.png'))
                page.locator('#timeline').get_by_role('button',name='Show full capture',exact=True).click()
            checks.append('Guest call stack links to its call-site PC and recorded timeline interval')
        page.locator('#tab-comparison').click()
        if data.get('comparison'):
            assert page.locator('#comparison-table tbody tr').count()==len(data['comparison']['sections']['performance']['measurements'])
        else:
            assert page.get_by_label('Open baseline report').is_visible()
        visit('details')
        assert not page.get_by_text('Suggested experiment',exact=True).count()
        visit('session')
        if data.get('validation',{}).get('diagnostics_bound_to_perf') is False:
            assert 'Independent replay' in page.locator('#session').inner_text()
        checks.append('Comparison and capture-session qualifications are visible')
        visit('overview')
        visit('details')
        hotspot=page.locator('#hotspot-table button').first
        if hotspot.count():
            name=hotspot.inner_text()
            hotspot.click()
            assert name in page.locator('#source-detail').inner_text()
        visit('details')
        captured=data.get('cute_dependencies',{}).get('nodes',[])
        block=page.locator('#details > #cute')
        assert block.count()==int(bool(captured))
        assert not page.locator('#open-cute').count()
        if captured:
            assert block.evaluate('s=>s.open')
            page.get_by_label('Go to section').select_option(label='CUTE Instruction Dependencies')
            assert page.locator('#tab-details').get_attribute('aria-selected')=='true'
            block.locator('summary').click()
            page.evaluate("location.hash='cute'")
            page.wait_for_function("location.hash==='#details' && document.querySelector('#cute').open")
            compute=next((n for n in captured if n['kind']=='Compute'),captured[0])
            page.locator('#cute-search').fill(compute['id'])
            page.locator('[data-cute-id="'+compute['id']+'"]').press('Enter')
            phases=block.locator('#cute-phases')
            assert phases.locator('tbody tr td:first-child').all_text_contents()==[p['site'] for p in compute['phases']]
            for width in (1440,900,390):
                page.set_viewport_size({'width':width,'height':1000})
                assert phases.locator('td,th').evaluate_all("""cells=>cells.every(cell=>{
                    const range=document.createRange();range.selectNodeContents(cell);
                    return range.getClientRects().length===1;
                })""")
                assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth+1')
                if width==1440:
                    assert phases.evaluate('t=>t.scrollWidth<=t.parentElement.clientWidth+1')
                    phases.screenshot(path=str(output/'instruction-phases.png'))
            page.set_viewport_size({'width':1440,'height':1000})
            page.locator('#cute-search').fill('')
            block.screenshot(path=str(output/'cute-in-details.png'))
        nodes=page.locator('[data-cute-id]')
        if nodes.count():
            nodes.first.focus()
            page.keyboard.press('Enter')
            assert 'Related constraints' in page.locator('#cute-detail').inner_text()
            link=page.locator('#cute-detail button').first
            if link.count():
                target=link.inner_text().split()[1]
                link.click()
                assert target in page.locator('#cute-detail h3').first.inner_text()
            activity=data['cute_dependencies'].get('activity')
            if activity and activity.get('active_percent') is not None:
                check_bar(page.locator('#cute-summary tbody tr').first.locator('td').nth(4),activity['active_percent'])
            assert page.locator('#cute-plot svg').is_visible() and page.locator('#cute-lifecycle svg').is_visible()
            page.locator('#cute-lifecycle').scroll_into_view_if_needed()
            assert page.locator('.cute-phase').count()
            page.screenshot(path=str(output/'lifecycle.png'))
        visit('overview')
        transpose=page.get_by_role('button',name='Transpose table',exact=True)
        transpose.focus();transpose.press('Enter')
        assert transpose.get_attribute('aria-pressed')=='true'
        assert page.locator('#summary-transposed th').first.inner_text()=='Metric'
        transpose.press('Space')
        assert transpose.get_attribute('aria-pressed')=='false' and page.locator('#kernel-performance').is_visible()
        visit('raw')
        transpose=page.get_by_role('button',name='Transpose table',exact=True)
        pipelines=next((m['throughput']['pipelines'] for m in data['performance']['measurements']
                        if m.get('throughput',{}).get('pipelines')),[])
        if pipelines:
            stream=pipelines[0]
            page.get_by_label('Filter metrics').fill(stream['name']+' throughput')
            for mode in ('columns','transpose','rows'):
                if mode=='transpose':transpose.click()
                else:page.get_by_label('Metric layout').select_option(mode)
                assert transpose.is_visible()==(mode!='rows')
                btn=page.locator('#raw-metrics tbody button').first
                cell=btn.locator('..')
                check_bar(cell, stream['percent'])
                btn.click()
                check_bar(page.locator('#raw .metric-inspect tbody tr').first.locator('td').nth(1), stream['percent'])
            assert cell.evaluate("el=>getComputedStyle(el).borderInlineStartWidth")== '1px'
            for hidden in (True,False):
                page.get_by_text('View',exact=True).click()
                page.get_by_role('button',name='Toggle table bars').click()
                assert cell.evaluate("el=>getComputedStyle(el).backgroundImage==='none'")==hidden
                assert cell.evaluate("el=>getComputedStyle(el).borderBottomWidth")=='1px'
                assert btn.inner_text()
            page.get_by_label('Metric layout').select_option('columns')
            assert transpose.get_attribute('aria-pressed')=='true'
            transpose.click()
        page.get_by_label('Filter metrics').fill('Cycles per call')
        assert not page.locator('#raw-metrics .data-bar').count()
        assert page.locator('#raw-metrics th').first.inner_text()=='Metric'
        transpose.click()
        assert page.locator('#raw-metrics th').first.inner_text()=='Result / scope'
        page.get_by_label('Regular expression',exact=True).check()
        page.get_by_label('Filter metrics').fill('[')
        assert page.locator('#raw [role=status]').inner_text()
        page.get_by_label('Filter metrics').fill('Cycles per call')
        page.locator('#raw-metrics tbody button').first.click()
        assert page.locator('#raw .metric-inspect tr[aria-current=true]').count()==1
        page.get_by_label('Regular expression',exact=True).uncheck()
        checks.append('Raw transpose, regular-expression error recovery and exact sample inspection')
        page.get_by_label('Metric layout').select_option('rows')
        page.locator('#exports summary').click()
        with page.expect_download() as downloaded:
            page.locator('#export-csv').click()
        with downloaded.value.path().open() as f:
            exported=list(csv.DictReader(f))
        cycles=[v for m in data['performance']['measurements'] for v in m['cycles']]
        assert [float(r['Value']) for r in exported if ' / baseline /' not in r['Result / scope']]==cycles
        assert all(r['Unit']=='cycles/call' for r in exported)
        page.locator('#exports summary').click()
        with page.expect_download() as downloaded:
            page.locator('#export-data').click()
        assert json.loads(downloaded.value.path().read_bytes())==data
        assert not page.locator('#exports').evaluate('menu=>menu.open')
        checks.append('Raw CSV cycles and units match the sidecar; full JSON export matches field-for-field')
        visit('comparison')
        picker=page.get_by_label('Open baseline report')
        if baseline:
            picker.set_input_files(str(baseline))
            page.get_by_text('Uninstrumented performance comparison',exact=True).wait_for()
            paired=data['comparison']['sections']['performance']['measurements'][0]
            cells=page.locator('#comparison-table tbody tr').first.locator('td').all_text_contents()
            assert cells[1:4]==[str(int(paired['candidate_cycles'][0])),str(int(paired['baseline_cycles'][0])),
                                 str(int(paired['candidate_cycles'][0]-paired['baseline_cycles'][0]))]
        if incompatible:
            picker.set_input_files(str(incompatible))
            page.get_by_text('Baseline rejected:',exact=False).wait_for()
        if baseline or incompatible:
            page.get_by_text('Restore recorded comparison',exact=True).click()
            checks.append('Local baseline selection, compatibility messages and restore')
        first_result=next(iter(data['performance']['measurements']),{})
        if first_result.get('throughput',{}).get('pipelines') and data.get('performance_comparison',{}).get('status')=='available':
            picker.set_input_files(str(analysis/'index.html'))
            page.locator('#comparison-streams').wait_for()
            for row in page.locator('#comparison-streams tbody tr').all():
                cells=row.locator('td')
                for col in (2,3,4):
                    check_bar(cells.nth(col),float(cells.nth(col).inner_text().replace(',','')))
            page.locator('#comparison-streams').screenshot(path=str(output/'throughput-comparison.png'))
            visit('overview')
            assert page.locator('#kernel-performance .baseline-value').count()>=2
            if files:
                visit('source')
                page.get_by_label('Source file',exact=True).select_option(next(iter(files)))
                assert page.locator('#source .line-baseline').count()>0
            visit('details')
            sol=page.locator('#compute [data-section=sol]')
            assert sol.locator('#sol-overview tbody tr').last.locator('td').first.inner_text()=='Baseline'
            for row in sol.locator('table').first.locator('tbody tr').all():
                for cell in row.locator('td.data-bar').all():
                    check_bar(cell,float(cell.inner_text().split('%',1)[0]))
            sol.locator('table').first.screenshot(path=str(output/'throughput-details.png'))
            sol.locator('tbody button').first.click()
            assert '100 ×' in sol.locator('.metric-inspect').inner_text()
            assert sol.locator('.metric-plot').is_visible() and sol.locator('.metric-inspect').is_visible()
            visit('comparison')
            active=page.get_by_label('Active baseline')
            active.select_option('')
            assert page.locator('#comparison-streams').count()==0
            active.select_option(index=active.locator('option').count()-1)
            assert page.locator('#comparison-streams').count()
            page.get_by_role('button',name='Remove baseline').click()
            checks.append('Matched baseline overlays, throughput chart and measured numerator/denominator')
        if first_result:
            visit('details')
            page.get_by_role('button',name='Collapse all',exact=True).click()
            check_details_order(first_result)
            page.locator('#details').screenshot(path=str(output/'details-sections.png'))
            section=page.locator('#details [data-section=compute]')
            select=page.get_by_label('Go to section')
            select.select_option(label='Compute Workload Analysis')
            assert section.evaluate('e=>e.open')
            section.get_by_role('button',name='Comment on Compute Workload Analysis').click()
            page.get_by_label('Comment',exact=True).fill('Inspect IPC')
            page.get_by_role('button',name='Open location').click()
            assert section.locator('button.has-note').is_visible()
            page.get_by_role('button',name='Expand all',exact=True).click()
            checks.append('Section selection, folding and bidirectional section comments')
        visit('comments')
        message='Review <retirement> & </script>'
        scope_key=None
        if data['performance']['measurements']:
            first=data['performance']['measurements'][0]
            scope_key=json.dumps([first['op'],first['unit'],'compute'],separators=(',',':'),ensure_ascii=False)
            page.get_by_label('Comment scope').select_option(scope_key)
        page.get_by_label('Comment',exact=True).fill(message)
        with page.expect_download() as downloaded:
            page.get_by_text('Save annotated report',exact=True).click()
        saved=output/'annotated.html'
        downloaded.value.save_as(saved)
        page.goto(saved.as_uri()+'#comments')
        if scope_key:
            assert page.get_by_label('Comment',exact=True).input_value()==''
            page.get_by_label('Comment scope').select_option(scope_key)
        assert page.get_by_label('Comment',exact=True).input_value()==message
        if edges:
            visit('source')
            page.get_by_label('Source markers').select_option(edges[0]['consumer'])
            assert page.locator('#source-instructions tr[aria-current=true] td').first.inner_text()==edges[0]['consumer']
        checks.append('Saved report reopens offline with its scoped comment intact')
        page.set_viewport_size({'width':390,'height':844})
        for name in views:
            visit(name)
            assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth+1'),name
        page.locator('#tab-overview').click()
        page.screenshot(path=str(output/'mobile.png'),full_page=True)
        page.goto((analysis/'index.html').as_uri())
        assert not page.locator('#tab-system').count()
        peer=page.locator('header .peer')
        if (analysis/'system.html').exists() or list(analysis.glob('*-system.html')):
            assert peer.count()==1
        if peer.count():
            page.set_viewport_size({'width':1440,'height':1000})
            peer.click()
            page.wait_for_selector('#timeline.active')
            check_labels()
            assert page.locator('#nav button').all_text_contents()==['Timeline','Statistics','Call Tree','Events','Session']
            assert not page.locator('#kernel-performance').count()
            page.screenshot(path=str(output/'system.png'))
            for name in ('statistics','tree','events','session','timeline'):
                visit(name)
                page.screenshot(path=str(output/('system-'+name+'.png')))
            page.set_viewport_size({'width':390,'height':844})
            for name in ('statistics','tree','events','session','timeline'):
                visit(name)
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),name
            page.screenshot(path=str(output/'system-mobile.png'))
            page.set_viewport_size({'width':1440,'height':1000})
            if calls:
                assert page.locator('#tree details').count()==len(calls)
                assert page.locator('#tree details details').count()==sum(c.get('parent') is not None for c in calls)
                assert page.locator('#statistics tbody tr').count()==sum(len(l['functions']) for l in page.evaluate('system.lanes'))
                zoom=page.locator('#timeline .cycle-viewport').first
                if zoom.count() and zoom.get_by_text('Zoom in').is_enabled():
                    original=zoom.locator('output').inner_text()
                    zoom.get_by_text('Zoom in').click()
                    assert zoom.locator('output').inner_text()!=original
                    zoom.get_by_text('Fit range').click()
                    assert zoom.locator('output').inner_text()==original
                visit('events')
                page.locator('#filter').fill('no_matching_call')
                assert page.locator('#matches').inner_text()=='0 events'
                page.locator('#filter').fill('')
                visit('timeline')
                for i,call in enumerate(calls):
                    page.locator('#timeline tbody tr').nth(i).get_by_role('link',name='Context').click()
                    page.wait_for_selector('#context.active')
                    assert page.locator('#guest-calls tbody tr').nth(i).get_attribute('aria-current')=='true'
                    page.reload()
                    assert page.locator('#guest-calls tbody tr').nth(i).get_attribute('aria-current')=='true'
                    page.locator('header .peer').click()
                    page.wait_for_selector('#timeline.active')
                    assert page.locator('#timeline tbody tr').nth(i).get_attribute('aria-current')=='true'
                    if call.get('end') is not None:
                        page.locator('#timeline tbody tr').nth(i).get_by_role('link',name='Timeline').click()
                        page.wait_for_selector('#timeline.active #timeline-scope tbody td')
                        values=page.locator('#timeline-scope tbody td').all_text_contents()
                        assert list(map(int,values))==[call['begin'],call['end']]
                        page.reload()
                        values=page.locator('#timeline-scope tbody td').all_text_contents()
                        assert list(map(int,values))==[call['begin'],call['end']]
                        page.locator('header .peer').click()
                        page.wait_for_selector('#timeline.active')
                        assert page.locator('#timeline tbody tr').nth(i).get_attribute('aria-current')=='true'
                for origin,selector in [('tree','summary'),('events','tbody tr')]:
                    visit(origin)
                    page.locator('#'+origin).get_by_role('link',name='Context').last.click()
                    page.wait_for_selector('#context.active')
                    page.reload()
                    page.locator('header .peer').click()
                    page.wait_for_selector('#'+origin+'.active')
                    assert page.locator('#'+origin+' '+selector).nth(len(calls)-1).get_attribute('aria-current')=='true'
                checks.append('Reload and return preserve the selected call across Timeline, Call Tree and Events')
            page.locator('header .peer').click()
            page.wait_for_selector('#overview.active')
            checks.append('Separate System pages, event search and exact Operator call links work offline')
        assert not errors,errors
        assert not [url for url in requests if url.startswith(('http:','https:'))],requests
        checks.append('Mobile layout fits; no browser JavaScript errors or external network dependencies')
        version=browser.version;browser.close()
    receipt={'schema':'xsai-prof.browser/v1','status':'passed','checks_passed':len(checks),'checks':checks,
        'analysis':str(analysis),'analysis_sha256':digest(analysis/'analysis.json'),'html_sha256':digest(analysis/'index.html'),
        'browser':'Chromium '+version,'javascript_errors':errors,'external_network_requests':[],
        'screenshots':{p.name:digest(p) for p in output.glob('*.png')}}
    (output/'acceptance.json').write_text(json.dumps(receipt,indent=2)+'\n')
    print(json.dumps(receipt))


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--analysis',type=Path,required=True);parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--baseline',type=Path)
    parser.add_argument('--incompatible',type=Path)
    args=parser.parse_args();verify(args.analysis,args.output,args.baseline,args.incompatible)
