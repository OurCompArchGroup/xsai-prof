"""Check sample boundaries, carried credits, missing rows and same-run clocks."""
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'src'))
from xsai_prof.analysis.operator import sampling as pm
from xsai_prof.analysis.operator.rtl.pm_clock import mappings


class Sampling(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name)/'capture.db'

    def sql(self, statements):
        with sqlite3.connect(self.db) as conn:
            conn.executescript(statements)

    def test_partial_overlap_and_upper_endpoint(self):
        self.sql('''CREATE TABLE LifeTimeCommitTrace(SN,PC,AtCommit);
            INSERT INTO LifeTimeCommitTrace VALUES (1,2,11),(1,2,12),(2,4,14),(3,4,15);''')
        tasks = [{'kind':'Compute','begin':a,'end':b} for a,b in [(8,13),(12,15)]]
        result = pm.trace_samples(self.db,(10,15),(0,4),{2:{'instruction':'vadd.vv'}},tasks,{},3)
        self.assertEqual(result['end'],[13,15])
        self.assertEqual([s['counts'] for s in result['series']],[[1,1],[1,0],[0,0],[3,2],[0,0]])

    def test_missing_fixed_window_and_duplicate(self):
        self.sql('''CREATE TABLE xsai_memstall_l1miss_rolling_0(XAXISPT,YAXISPT);
                    INSERT INTO xsai_memstall_l1miss_rolling_0 VALUES(1000,2),(3000,7);''')
        group, = pm.rolling_samples(self.db)
        self.assertEqual(group['begin'],[0,2000])
        self.assertEqual(group['series'][0]['counts'],[2,7])
        self.sql('INSERT INTO xsai_memstall_l1miss_rolling_0 VALUES(1000,7)')
        with self.assertRaisesRegex(ValueError, 'endpoints'):
            pm.rolling_samples(self.db)

    def test_trace_resolution_and_fixed_issue_windows(self):
        self.sql('''CREATE TABLE LifeTimeCommitTrace(SN,PC,AtCommit);
                    INSERT INTO LifeTimeCommitTrace VALUES(1,4,31),(2,4,32),(3,4,1001);
                    CREATE TABLE xsai_issue_active_rolling_0(ID,STAMP,YAXISPT);
                    INSERT INTO xsai_issue_active_rolling_0 VALUES(1,1000,2),(2,2000,1);''')
        for name in ('issue_slot_fires','exec_stall_cycle','memstall_store','memstall_l1miss',
                     'memstall_l2miss','memstall_l3miss'):
            self.sql(f'CREATE TABLE xsai_{name}_rolling_0(ID,STAMP,YAXISPT)')
        trace = pm.trace_samples(self.db,(0,2000),(0,4),{},None,{})
        self.assertEqual((trace['period'], len(trace['begin'])), (32,63))
        self.assertEqual(trace['series'][0]['counts'][:2], [1,1])
        aligned = pm.invocation_samples(self.db,{'issue':{'offset':0}},(0,2000),(0,4),{},None,{},None)
        self.assertEqual(aligned['begin'], [0,1000])
        self.assertEqual([s['counts'] for s in aligned['series']], [[2,1],[0,0],[2,1]])

    def test_trigger_carry_and_missing_dispatch_window(self):
        self.sql('''CREATE TABLE cpi_rolling_0(ID INTEGER PRIMARY KEY,STAMP,XAXISPT,YAXISPT);
            INSERT INTO cpi_rolling_0 VALUES(1,700,1002,700),(2,1250,2003,550),(3,2075,3003,825);
            CREATE TABLE td_NoStall_rolling_0 AS SELECT * FROM cpi_rolling_0;
            INSERT INTO td_NoStall_rolling_0 VALUES(4,4075,5003,402);''')
        group, = pm.retirement_triggered_samples(self.db)
        self.assertEqual(group['series'][0]['counts'],[1002,999,999])
        self.assertEqual(group['begin'],[0,700,1250])
        slots, = pm.dispatch_samples(self.db)
        self.assertEqual(slots['begin'],[700,1250])
        self.assertEqual(slots['end'],[1250,2075])

    def test_clock_observation_and_registered_retirement(self):
        self.sql('''CREATE TABLE ipc_rolling_0(ID,STAMP,YAXISPT);
            INSERT INTO ipc_rolling_0 VALUES(1,1000,1),(2,2000,2);
            CREATE TABLE LifeTimeCommitTrace(SN,PC,AtCommit);
            INSERT INTO LifeTimeCommitTrace VALUES(1,4,2),(2,4,1002),(2,4,1002),(3,4,2001),(4,4,2002);''')
        for kind in ('Load','Compute','Store'):
            self.sql(f'CREATE TABLE CUTE{kind}Event(ID,SEQID,STAMP)')
        log = self.db.with_suffix('.log')
        log.write_text('XSAI_PM_CLOCK 1000 1003\nXSAI_PM_CLOCK 2000 2003\n')
        clock = mappings(self.db,log)['rob']
        group = pm.compare_retirements(self.db,clock,(2,2002),{})
        self.assertEqual(group['validation']['exact'],2)
        log.write_text('XSAI_PM_CLOCK 1000 1003\n')
        with self.assertRaisesRegex(ValueError,'observations'):
            mappings(self.db,log)

    def test_tilelink_sites_and_signed_mask(self):
        self.sql('''CREATE TABLE TLAEvent(SITE,STAMP,OPCODE,MASK); CREATE TABLE TLDEvent(SITE);
            INSERT INTO TLAEvent VALUES('TLA_near_cute_channel0',20,4,0),
              ('TLA_near_cute_channel0',1022,1,-1),('TLA_near_manager_0',100,1,-1);''')
        group, = pm.tilelink_samples(self.db)
        self.assertEqual(group['end'],[1020,1023])
        self.assertEqual([s['counts'] for s in group['series']],[[1,0],[0,64]])
