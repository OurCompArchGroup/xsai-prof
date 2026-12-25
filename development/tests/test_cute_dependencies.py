"""Behavioral checks for register constraints and event-instance integrity."""
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'src'))
from xsai_prof.analysis.operator.rtl.cute import constraints, analyze_database, dense_int8_estimate


def node(seq, reads=None, writes=None, issue=0, finish=10):
    return {'id': str(seq), 'seq_id': seq, 'reads': reads or {}, 'writes': writes or [], 'issue': issue, 'finish': finish}


class CuteTests(unittest.TestCase):
    def test_read_release_precedes_compute_writeback(self):
        a=node(1,writes=['AB0'],finish=10)
        c=node(2,reads={'AB0':[15]},writes=['C0'],issue=11,finish=30)
        overwrite=node(3,writes=['AB0'],issue=16,finish=22)
        edges,_=constraints([overwrite,c,a])
        hold=next(e for e in edges if e['type']=='hold')
        self.assertEqual(hold['ready'],15)
        self.assertEqual(hold['slack'],1)

    def test_all_readers_and_missing_phase(self):
        rows=[node(1,writes=['AB0']),node(2,reads={'AB0':[12]}),node(3,reads={'AB0':[None]}),node(4,writes=['AB0'])]
        edges,_=constraints(rows)
        holds=[e for e in edges if e['type']=='hold']
        self.assertEqual(len(holds),2)
        self.assertEqual(holds[1]['status'],'unresolved')

    def test_accumulation_and_store(self):
        rows=[node(1,writes=['C0']),node(2,reads={'C0':[20]},writes=['C0'],issue=11,finish=20),node(3,reads={'C0':[25]},issue=21,finish=25),node(4,writes=['C0'],issue=26)]
        edges,_=constraints(rows)
        self.assertTrue(any(e['src']=='2' and e['dst']=='3' and e['type']=='setup' for e in edges))
        self.assertTrue(any(e['src']=='3' and e['dst']=='4' and e['ready']==25 for e in edges))
        self.assertFalse(any(e['src']==e['dst'] for e in edges))

    def test_dense_int8_model_and_unknown_encoding(self):
        nodes = [
            {'kind':'Compute','issue_fields':{'MTILEM':3,'MTILEN':4,'MTILEK':8,'ISFP':0,'ISMMA':1}},
            {'kind':'Load','issue_fields':{'ROW':3,'COLUMN':8,'NEEDMASK':1}},
            {'kind':'Store','lane':'CML-store','issue_fields':{'ROW':3,'COLUMN':4}}]
        model = dense_int8_estimate(nodes, 24, [])
        self.assertEqual((model['integer_ops'], model['ops_per_cycle']), (192,8))
        self.assertEqual((model['load_payload_bytes'], model['store_payload_bytes']), (24,48))
        self.assertEqual(model['payload_bytes_per_cycle'], 3)
        nodes[0]['issue_fields']['ISFP'] = 1
        self.assertIsNone(dense_int8_estimate(nodes, 24, [])['integer_ops'])

    def test_latest_readiness_retains_ties_and_unknowns(self):
        nodes = [node(1,writes=['AB0'],finish=4), node(2,writes=['AB1'],finish=8),
                 node(3,writes=['AB2'],finish=8), node(4,writes=['AB3'],finish=None),
                 node(5,reads={reg:[12] for reg in ('AB0','AB1','AB2','AB3')},issue=10)]
        edges,_ = constraints(nodes)
        self.assertEqual([e['src'] for e in edges if e['latest_observed']], ['2','3'])
        self.assertIsNone(edges[-1]['slack'])

    def test_overlap_and_preissue_phases_in_raw_capture(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'events.db'
            with sqlite3.connect(path) as db:
                db.execute('CREATE TABLE CUTELoadEvent(ID,SEQID,STAMP,EVENTTYPE,SITE,REGID,ISACC,NEEDMASK)')
                rows = [(1,1,1,0,'LoadAllocate',0,0,1),(2,1,3,1,'LoadIssue',0,0,1),
                        (3,1,10,2,'LoadFinish',0,0,1),(4,2,7,1,'LoadIssue',1,0,2),
                        (5,2,12,2,'LoadFinish',1,0,2),(6,3,12,1,'LoadIssue',2,0,1),
                        (7,3,15,2,'LoadFinish',2,0,1)]
                db.executemany('INSERT INTO CUTELoadEvent VALUES(?,?,?,?,?,?,?,?)', rows)
            data = analyze_database(path)
            stats = data['activity']
            self.assertEqual((stats['begin'], stats['end'], stats['span_cycles']), (3,15,12))
            self.assertEqual((stats['overlap_cycles'],stats['first_peak_cycle']), (3,7))
            self.assertEqual((stats['observed_busy_union_cycles'],stats['sum_task_interval_cycles']), (12,15))
            self.assertEqual(stats['peak_outstanding_task_intervals'],2)
            self.assertEqual(data['tables']['CUTELoadEvent']['events']['LoadIssue'],3)
            self.assertEqual(data['tables']['CUTEStoreEvent']['status'],'missing')
            self.assertEqual(data['nodes'][0]['phases'][0]['stamp'],1)

    def test_fifo_only_captures_preserve_intervals_without_inventing_dependencies(self):
        with tempfile.TemporaryDirectory() as tmp:
            dbpath = Path(tmp) / 'trace.db'
            with sqlite3.connect(dbpath) as db:
                db.execute('CREATE TABLE CUTEStoreEvent(ID,FIFOIDX,STAMP,EVENTTYPE,SITE,REGID,ISACC)')
                db.executemany('INSERT INTO CUTEStoreEvent VALUES(?,?,?,?,?,?,?)', [
                    (1,0,10,0,'StoreIssue',0,1),(2,0,15,1,'StoreFinish',0,1),
                    (3,0,15,0,'StoreIssue',0,1),(4,0,19,1,'StoreFinish',0,1),
                    (5,1,20,0,'StoreIssue',1,1),(6,1,21,0,'StoreIssue',1,1)])
            result = analyze_database(dbpath)
            self.assertEqual([(n['issue'],n['finish']) for n in result['nodes']],[(10,15),(15,19)])
            self.assertEqual(len({n['id'] for n in result['nodes']}),2)
            self.assertEqual(result['dependency_order'],'unavailable')
            self.assertEqual(result['edges'],[])
            self.assertTrue(any(i.get('fifo') == 1 for i in result['issues']))

    def test_sequence_pairing_with_reused_fifo_and_missing_finish(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'events.db'
            with sqlite3.connect(path) as c:
                c.execute('CREATE TABLE CUTELoadEvent(ID,SEQID,STAMP,EVENTTYPE,SITE,REGID,ISACC,NEEDMASK,FIFOIDX)')
                c.executemany('INSERT INTO CUTELoadEvent VALUES(?,?,?,?,?,?,?,?,?)',[(1,1,10,1,'LoadIssue',0,0,1,0),(2,2,20,1,'LoadIssue',1,0,2,0),(3,2,25,2,'LoadFinish',1,0,2,0)])
            data=analyze_database(path)
            self.assertIsNone(next(n for n in data['nodes'] if n['seq_id']==1)['finish'])
            self.assertEqual(next(n for n in data['nodes'] if n['seq_id']==2)['finish'],25)
            self.assertEqual(data['status'],'partial')

if __name__=='__main__':unittest.main()
