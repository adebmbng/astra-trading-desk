from pathlib import Path
import sys,os,tempfile,datetime as dt,contextlib,io
h=Path(__file__).resolve().parents[2];sys.path.insert(0,str(h/'scripts'))
assert (h/'scripts/desk_brief.py').is_file(), 'Delivery adapter missing'
import unittest
from unittest.mock import patch
class Delivery(unittest.TestCase):
 @unittest.skipUnless((h/'workspace/desk/desk.html').exists(),'run refresh.py first')
 def test_report(self):
  with patch.dict(os.environ,{'HERMES_HOME':str(h)}):
   import desk_brief as job
   m=job.m;stamp,rows=m.read_snapshot(m.BASE/'desk.html');now=dt.datetime.fromisoformat(stamp)
   with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR']) as t:
    root=Path(t);prior=[dict(r,d=r['a']) for r in rows]
    text=job.report(root,now,rows,prior);assert 'MEDIA:' in text and Path(text.split('MEDIA:')[1]).exists();print('New session: one dated file',text.count('MEDIA:'))
    assert job.report(root,now,rows,prior)=='';print('Unchanged: silent')
    before=(root/'latest.json').read_bytes()
    try:job.report(root,now,[dict(r,status='Missing') for r in rows],prior);raise AssertionError()
    except ValueError:assert before==(root/'latest.json').read_bytes();print('Failure: blocked, prior retained')
if __name__=='__main__':unittest.main()
