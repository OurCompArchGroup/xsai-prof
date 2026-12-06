import argparse
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from types import SimpleNamespace

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'src'))
from xsai_prof.collection import collect
from xsai_prof import reports as profile
from xsai_prof.collection import workload
from xsai_prof import adapter as core


def config(source):
    t={'shape':[17],'dtype':'i32','layout':'row-major'}
    return {'adapter':'program-v1','source':str(source),'program':{
        'build':['python3','{source}/build.py','{source}','{mode}','{instrument}'],
        'image':'build/program-{mode}-{instrument}.bin','elf':'build/program-{mode}-{instrument}.elf',
        'harness':['main.c','build.py','Makefile']},
        'workload':{'id':'rvv-add17','op':'add','inputs':[t,t],'outputs':[t], 'parameters':{},
            'correctness':{'reference':'scalar-integer','input_generation':'rvv-add-v1','rtol':0,'atol':0},
            'measurement':{'scope':'vector_add','calls':2,'warmup':1}},
        'diagnostics':[]}


class ProgramTests(unittest.TestCase):
    def test_builtin_workloads_share_platform_and_resolve_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            platform = root / 'platform.json'
            profile.dump(platform, {'noop_home': 'rtl', 'rtl_config': 'rtl.json'})
            parser = argparse.ArgumentParser()
            collect.add_parser(parser.add_subparsers())
            argv = ['collect', '-o', 'run', '--platform', str(platform), '--workload']
            vector = collect.settings(parser.parse_args(argv + ['vector-add']))
            gemm = collect.settings(parser.parse_args(argv + ['gemm']))
            self.assertEqual(vector['rtl_config'], gemm['rtl_config'])
            self.assertTrue((Path(vector['source']) / 'kernel.c').is_file())
            self.assertTrue((Path(gemm['source']) / 'kernel.c').is_file())
            self.assertEqual(gemm['adapter'], 'program-v1')

    def test_program_requires_no_external_harness(self):
        c=workload.program_config(config(Path('/example/source')),Path('/'))
        self.assertNotIn('harness',c)
        c['backend']='ame'
        with self.assertRaisesRegex(RuntimeError,'legacy'):workload.program_config(c,Path('/'))

    def test_config_rejects_shell_strings_and_escaping_artifacts(self):
        c=config(Path('/example/source'));c['program']['build']='make image'
        with self.assertRaisesRegex(RuntimeError,'argv'):workload.program_config(c,Path('/'))
        c=config(Path('/example/source'));c['program']['elf']='../other.elf'
        with self.assertRaisesRegex(RuntimeError,'inside'):workload.program_config(c,Path('/'))
        c=config(Path('/example/source'));c['workload']['measurement']['calls']=True
        with self.assertRaisesRegex(RuntimeError,'calls'):workload.program_config(c,Path('/'))

    def test_event_gate_rejects_duplicates_bad_counts_and_wrong_workload(self):
        c=config(Path('/example/source'));adapter=workload.ProgramWorkload(SimpleNamespace(harness='/example/source'),c)
        row={'schema':'xsai-prof.events/v1','kind':'correctness','workload_id':'rvv-add17','passed':1,'failed':0}
        selection=workload.PREFIX+json.dumps({'schema':'xsai-prof.events/v1','kind':'implementation','workload_id':'rvv-add17','provider':'independent-rvv-add','implementation':'rvv'})
        text=workload.PREFIX+json.dumps(row)+'\n'+selection
        self.assertEqual(adapter.correctness(text)['passed'],1)
        with self.assertRaisesRegex(RuntimeError,'exactly one'):adapter.correctness(text+'\n'+text)
        row['workload_id']='other'
        with self.assertRaisesRegex(RuntimeError,'differs'):adapter.correctness(workload.PREFIX+json.dumps(row))
        with self.assertRaisesRegex(RuntimeError,'Malformed'):adapter.correctness(workload.PREFIX+'{')

    def test_measurement_captures_actual_selection(self):
        c=config(Path('/example/source'));adapter=workload.ProgramWorkload(SimpleNamespace(harness='/example/source'),c)
        adapter.run=SimpleNamespace(data={})
        rows=[{'schema':'xsai-prof.events/v1','kind':'measurement','workload_id':'rvv-add17','calls':2,'warmup':1,'cycles':101,'instret':50},
              {'schema':'xsai-prof.events/v1','kind':'implementation','workload_id':'rvv-add17','provider':'independent-rvv-add','implementation':'rvv'}]
        def text():return '\n'.join(workload.PREFIX+json.dumps(row) for row in rows)
        self.assertEqual(adapter.measurements(text())[0]['cycles_per_run'],50.5)
        self.assertEqual(adapter.run.data['actual_implementation']['provider'],'independent-rvv-add')
        adapter.correctness_selection={**rows[1],'implementation':'other'}
        with self.assertRaisesRegex(RuntimeError,'differs from correctness'):adapter.measurements(text())
        del adapter.correctness_selection
        rows[0]['calls']=1
        with self.assertRaisesRegex(RuntimeError,'call counts'):adapter.measurements(text())

    def test_sdk_preparation_is_archived_not_mutated_by_build(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);source=root/'source';source.mkdir();(source/'main.c').write_text('int main(void){return 0;}')
            out=root/'bundle';out.mkdir();c=config(source)
            receipt=collect.freeze_source(source,out,core,c)
            self.assertFalse((source/'.xsai-prof').exists())
            self.assertIn('.xsai-prof/xsai_prof.h',receipt['files'])
            self.assertEqual(core.source_identity(out/'source'),receipt['identity'])
            self.assertIn('XSAI_PROF_HPM_COUNT 0',(out/'source/.xsai-prof/xsai_prof_events.h').read_text())

    def test_comparison_binds_semantics_not_just_operator_name(self):
        a={'performance_eligible':True,'target':'rtl','instrumentation':'none','correctness':{'passed':1,'failed':0},
           'measurements':[{'op':'same','unit':'PROGRAM','cycles_per_run':100}],
           'workload_contract':{'workload':{'quantization':'group32'}}}
        b=copy.deepcopy(a);b['workload_contract']['workload']['quantization']='per-tensor'
        with self.assertRaisesRegex(RuntimeError,'workload_contract'):core.compare_runs(a,b)
        self.assertIn('actual_implementation',profile.BIND_FIELDS)

    def test_hpm_header_uses_receipt_selected_events(self):
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp);receipt=source/'rtl.json'
            profile.dump(receipt,{'hpm_event_coding':[{'group':'backend','id':0,'name':'noEvent'}, {'group':'backend','id':67,'name':'EXEC_STALL_CYCLE'}]})
            c=config(source);c.update(diagnostics=['hpm'],hpm_events=[{'counter':11,'events':[67]}],rtl_config=str(receipt))
            workload.prepare(source,c)
            text=(source/'.xsai-prof/xsai_prof_events.h').read_text()
            self.assertIn('XSAI_PROF_CONFIG_11 0x43ULL',text)
            self.assertIn('csrw 811',text)
            self.assertIn('csrr %0, 2827',text)
            self.assertIn('per_run=%lu\\n',text)

    def test_program_preflight_needs_explicit_hpm_events(self):
        with tempfile.TemporaryDirectory() as tmp:
            c=config(Path(tmp));c['diagnostics']=['hpm']
            with self.assertRaisesRegex(RuntimeError,'explicit hpm_events'):
                workload.preflight(c)
            c['diagnostics']=[]
            identity=workload.preflight(c)
            self.assertEqual(set(identity['resources']),{'xsai_prof.h'})

    def test_report_redecodes_generic_hpm_totals_without_integer_truncation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            event={'schema':'xsai-prof.events/v1','kind':'measurement','workload_id':'rvv-add17','calls':2,'warmup':1,'cycles':101,'instret':50}
            (root/'perf.log').write_text('[xsai-prof-hpm] counter=11 event=custom_11 config=0x43 total=101 per_run=50\n'+workload.PREFIX+json.dumps(event))
            profile.dump(root/'rtl-config.json',{'hpm_event_coding':[{'group':'backend','id':0,'name':'noEvent'},{'group':'backend','id':67,'name':'EXEC_STALL_CYCLE'}]})
            manifest={'workload_contract':{'adapter':'program-v1','workload':config(root)['workload']},
                      'artifacts':{name:{'sha256':profile.digest(root/name)} for name in ('perf.log','rtl-config.json')}}
            result=profile.hpm_section({'manifest':manifest,'path':root},core)
            self.assertEqual(result['counters'][0]['per_run'],50.5)
            self.assertTrue(result['encoding_resolved'])

    def test_invalid_tensor_metadata_rejected_before_build(self):
        c=config(Path('/example/source'));c['workload']['inputs'][0]['dtype']=None
        with self.assertRaisesRegex(RuntimeError,'dtype and layout'):
            workload.program_config(c,Path('/'))

    def test_legacy_bridge_uses_callers_module_identity(self):
        from xsai_prof.collection.legacy import LegacyWorkload
        calls=[]
        api=SimpleNamespace(image=lambda *args:calls.append(args) or ('image','elf'))
        args=SimpleNamespace()
        self.assertEqual(LegacyWorkload(args,api).build('run','test','none'),('image','elf'))
        self.assertEqual(calls,[(args,'run','test','none')])


if __name__=='__main__':unittest.main()
