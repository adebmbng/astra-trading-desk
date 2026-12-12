import json, tempfile, unittest, os, datetime, subprocess,sys
from pathlib import Path
import modules,reports,alerts,jobs
class Overlap(unittest.TestCase):
 def test_overlap(self):
  with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR']) as d:
   p=Path(d)/'latest.json';tmp=p.with_suffix('.tmp')
   for hour in (8,12):
    now=datetime.datetime(2026,12,14,hour,15,tzinfo=modules.WIB).timestamp()
    def iso(n):return datetime.datetime.fromtimestamp(now+n,modules.WIB).isoformat()
    def row(title,n):return dict(title=title,detail='Funding',source='https://www.binance.com/',asof=iso(n),valid_until=iso(n+900))
    old=dict(status='partial',asof=iso(-600),items=[row('Previous',-600),row('Expired',-900)],alerts=[])
    p.write_text(json.dumps(old));tmp.write_text('{')
    def render():return reports.sections(dict(intel=modules.load('intel',now,p),scanner={}), 'midday' if hour==12 else 'morning')[0]
    self.assertIn('Previous',render());self.assertNotIn('<summary>Expired</summary>',render())
    tmp.write_text(json.dumps(dict(old,asof=iso(0),items=[row('Replacement',0)])));tmp.replace(p);self.assertIn('Replacement',render());self.assertNotIn('Previous',render())
 def test_restart(self):
  with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR']) as d:
   now=datetime.datetime(2026,12,14,10,0,tzinfo=modules.WIB).timestamp()
   state=dict(now=now,settings=alerts.DEFAULTS,scanner=dict(asof=now,status='partial',alerts=[dict(category='breakout',title='Confirmed close',id='demo',asof=now,expires=now+400)]))
   def tick():return subprocess.check_output([sys.executable,'-c','import json,jobs,alerts,sys,pathlib;print(jobs.dispatch(json.loads(sys.argv[1]),pathlib.Path(sys.argv[2]),alerts.evaluate))',json.dumps(state),d]).strip()
   self.assertTrue(tick());state['now']+=300;state['scanner']['alerts'][0].update(asof=now+300,title='Reworded');self.assertFalse(tick());state['now']+=300;state['scanner']['alerts'][0].update(id='expired');self.assertFalse(tick())
