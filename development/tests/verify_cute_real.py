"""Cross-check normalized CUTE phases against a read-only real SQLite capture."""
import argparse
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'src'))
from xsai_prof.analysis.operator.rtl.cute import analyze_database, TABLES


def verify(db, output):
    before=hashlib.sha256(db.read_bytes()).hexdigest()
    data=analyze_database(db)
    with sqlite3.connect(db.resolve().as_uri()+'?mode=ro',uri=True) as conn:
        for kind,(table,issue,finish) in TABLES.items():
            rows=conn.execute(f'SELECT SEQID,STAMP FROM {table} WHERE EVENTTYPE=?',(issue,)).fetchall()
            nodes=[n for n in data['nodes'] if n['kind']==kind]
            assert len(rows)==len(nodes),(table,len(rows),len(nodes))
            assert sorted(rows)==sorted((n['seq_id'],n['issue']) for n in nodes)
            for n in nodes:
                expected=conn.execute(f'SELECT SITE,STAMP FROM {table} WHERE SEQID=?',(n['seq_id'],)).fetchall()
                assert sorted(expected)==sorted((p['site'],p['stamp']) for p in n['phases'])
    assert before==hashlib.sha256(db.read_bytes()).hexdigest()
    result={'status':'passed','db':str(db.resolve()),'sha256':before,'nodes':len(data['nodes']),
            'edges':len(data['edges']),'segments':len(data['segments']),'issues':data['issues'],
            'timing_conflicts':[e for e in data['edges'] if e['status']=='timing-conflict'],
            'checks':['Every issue agrees with SQL','All normalized phase sites/timestamps agree','Original DB unchanged']}
    with output.open('x') as f:json.dump(result,f,indent=2)
    print(json.dumps(result))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--db',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();verify(a.db,a.output)
