import hashlib,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
import service as s,research
class DiscoverAPI(unittest.TestCase):
 def test_directory_risk_without_target(self):
  now=1800000000
  row=dict(s='ZZZZ-USD',group='Crypto',unit='USD')
  with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR']) as t,patch.object(s,'DB',Path(t)/'test.sqlite'),patch.object(research,'catalog',return_value=({row['s']:row},now)),patch('service.time.time',return_value=now):
   s.init()
   with s.db() as c:
    c.execute('INSERT INTO positions(s,qty,entry,fx,fee,at) VALUES(?,1,100,16000,0,?)',(row['s'],now))
   def evaluate(status='Recent',age=0,checked=0,fx_age=0):
    with s.db() as c:
     c.execute('INSERT OR REPLACE INTO marks VALUES(?,100,?,?,?)',(row['s'],now-age,status,now-checked))
    with patch.object(s.market,'view',side_effect=lambda sym,*a:dict(s=sym,group=s.market.SYMS[sym],price=14400,at=now-fx_age,status='Delayed')):
     state=s.snapshot(True)
    state['settings'].update(categories=['risk'],quietStart=0,quietEnd=0)
    return s.alerts.evaluate(state,now,{})
   self.assertIn('Paper risk: ZZZZ-USD -10.0%',evaluate())
   self.assertFalse(evaluate('Stale'))
   self.assertFalse(evaluate(age=301))
   self.assertFalse(evaluate(checked=361))
   self.assertFalse(evaluate(fx_age=2701))
 def test_private_research(self):
  row=dict(s='ASII.JK',name='Astra International',group='IDX',unit='IDR',sector='Manufacturing',turnover=500,pe=8,growth=2,rsi=58)
  import time
  with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR']) as t,patch.object(s,'DB',Path(t)/'test.sqlite'),patch.object(s,'OWNER',hashlib.sha256(b'example').hexdigest()),patch.object(research,'catalog',return_value=({row['s']:row},time.time())):
   s.init();client=TestClient(s.app,base_url=s.ORIGIN,client=('127.0.0.1',50001));h={'Tailscale-User-Login':'example','X-Forwarded-Proto':'https','Origin':s.ORIGIN}
   self.assertEqual(client.get('/api/discover').status_code,403)
   def get(q):return client.get('/api/'+q,headers=h)
   def post(**kw):return client.post('/api/action',headers=h,json=kw).status_code
   self.assertEqual(get('discover?q=astra&pe=9').json()['total'],1);self.assertEqual(get('instrument?s=NOTKNOWN').status_code,404)
   data=dict(op='research',s='ASII.JK',lists=['Core'],target=10,thesis='Example');self.assertEqual(post(**data),403);h['X-CSRF']=s.CSRF
   self.assertEqual(post(**data),200);self.assertEqual(get('discover?list=Core').json()['total'],1)
   with patch('quotes35.quote',return_value=row):self.assertEqual(get('instrument?s=ASII.JK').json()['thesis'],'Example')
   entry=dict(op='open',s='ASII.JK',qty=10,entry=10,fee=0,fx=1);self.assertEqual(post(**entry),422);entry['qty']=100;self.assertEqual(post(**entry),200)
   position=get('state').json()['positions'][0];self.assertIsNone(position['pnl']);self.assertEqual(post(op='close',id=position['id'],exit=11,fx=1),200);self.assertEqual(get('state').json()['positions'][0]['pnl'],100)
