"""Temporary dry run; never advances job ledger or the morning marker."""
from pathlib import Path
import tempfile,os,json,datetime as dt,sys,hashlib,time
import reports,modules
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parent/'desk'))
import morning

def run(state,root):
 print('Coverage:',[(k,state[k]['status'],len(state[k]['items']),len(state[k]['alerts'])) for k in ['intel','scanner']]);print('Quotes',len(state['quotes']))
 for slot in reports.FOCUS:
  msg=reports.build(slot,state,root)
  if not msg:print(slot,'silent');continue
  p=Path(msg.split('MEDIA:')[-1]);assert p.exists() and msg.count('MEDIA:')==1 and '<script' not in p.read_text().lower();print(slot,'verified',p.stat().st_size);assert not reports.build(slot,state,root)
 marker=json.loads((here.parent/'desk/briefs/latest.json').read_text());src=here.parent/'desk/briefs'/marker['file'];assert hashlib.sha256(src.read_bytes()).hexdigest()==marker['sha256']
 message='\n'.join(marker['brief']+['MEDIA:'+str(src)])
 enhanced=reports.build('morning',state,root,message);dest=Path(enhanced.split('MEDIA:')[-1]);assert dest.exists() and enhanced.count('MEDIA:')==1;print('morning verified, enriched',src!=dest,dest.stat().st_size)
 if src!=dest:assert dest.read_text().count('<script>')==src.read_text().count('<script>') and 'Opportunity research' in dest.read_text()
if __name__=='__main__':
 import service
 with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR']) as d:run(service.snapshot(True),Path(d))
