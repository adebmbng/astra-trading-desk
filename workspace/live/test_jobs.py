import tempfile,os,unittest,json,time,datetime as dt
from pathlib import Path
class Jobs(unittest.TestCase):
 def test_alerts(self):
  self.assertTrue(Path('jobs.py').exists());import jobs
  with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR']) as d:
   p=Path(d);state=dict(now=int(time.time()))
   def fake(s,n,l):
    if l.get('hit'):return ''
    l['hit']=1;return 'alert'
   self.assertEqual(jobs.dispatch(state,p,fake),'alert');self.assertEqual(jobs.dispatch(state,p,fake),'');self.assertTrue((p/'ledger.json').exists());self.assertEqual((p/'ledger.json').stat().st_mode&0o777,0o600)
   self.assertEqual(jobs.dispatch(state,p,lambda *a:'MEDIA:/private'),'')
   self.assertEqual(jobs.dispatch(state,p,lambda *a:'::page{}'),'')
if __name__=='__main__':unittest.main()
