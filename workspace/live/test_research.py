import tempfile,sqlite3,time,unittest,os
from pathlib import Path
from unittest.mock import patch
import research as r
class Research(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(dir=os.environ['TMPDIR']);self.addCleanup(self.tmp.cleanup)
  self.c=sqlite3.connect(':memory:');self.addCleanup(self.c.close);r.init(self.c)
  self.row=dict(s='ABCD.JK',name='Four letters',group='IDX',sector='Banks',unit='IDR',pe=8,turnover=500,growth=20,rsi=55)
  self.rows=[self.row,dict(self.row,s='BCDE.JK',pe=None)]
 def test_filter(self):
  q=dict(q='four',sector='banks',turnover='500',pe='9',growth='10',rsi='51')
  self.assertEqual(r.screen(self.rows,q,{},False),[self.row]);self.assertFalse(r.screen(self.rows,q,{},True))
  self.assertFalse(r.screen(self.rows,dict(q='xyz'),{},False))
  with self.assertRaises(ValueError):r.screen(self.rows,dict(pe='nan'),{},False)
 def test_research(self):
  v=dict(lists=['Core','Core','Ideas'],target=22,thesis='Private')
  r.save(self.c,self.row,v);self.assertEqual(r.get(self.c,'ABCD.JK')['lists'],['Core','Ideas'])
  for bad in [dict(target=float('nan')),dict(lists='a'),dict(thesis='a'*3001)]:
   with self.assertRaises(ValueError):r.save(self.c,self.row,dict(v,**bad))
  self.assertEqual(r.screen(self.rows,dict(list='Core'),r.members(self.c),False),[self.row])
 def test_distinct_targets(self):
  import alerts
  now=int(time.time());book={};symbol='BBCA.JK'
  cfg=dict(alerts.DEFAULTS,quietStart=0,quietEnd=0,targets={symbol:101})
  def tick(t,price):
   q=dict(s=symbol,price=price,at=t,status='Delayed')
   return alerts.evaluate(dict(settings=cfg,quotes=[q],watch=[symbol],targets=[dict(q,target=102)]),t,book)
  self.assertFalse(tick(now,100))
  msg=tick(now+1,103)
  self.assertIn('crossed research target 102',msg)
  self.assertIn('crossed target 101',msg)
  self.assertFalse(tick(now+2,100))
 def test_hot_rotation(self):
  import service
  symbols=['X%03d'%i for i in range(160)]
  index={s:dict(self.row,s=s) for s in symbols}
  target=symbols[-1]
  with patch.object(service,'DB',Path(self.tmp.name)/'rotation.sqlite'),patch.object(r,'catalog',return_value=(index,0)):
   service.init()
   with service.db() as c:
    r.save(c,index[target],dict(lists=[],target=12,thesis=''))
    c.executemany('INSERT INTO positions(s) VALUES(?)',[(s,) for s in symbols])
   seen=set()
   for _ in range(3):
    with patch('quotes35.quote',side_effect=OSError) as fetch:
     r.hot(service.db)
     batch=[call.args[0]['s'] for call in fetch.call_args_list]
    self.assertEqual(len(batch),80)
    self.assertEqual(batch.count(target),1)
    seen.update(batch)
   self.assertEqual(seen,set(symbols))
 def test_refresh_before_alert(self):
  import service,jobs
  symbols=['C%03d-USD'%i for i in range(87)]
  index={s:dict(self.row,s=s,group='Crypto',unit='USD') for s in symbols}
  with patch.object(service,'DB',Path(self.tmp.name)/'alert.sqlite'),patch.object(r,'catalog',return_value=(index,0)),patch.object(jobs,'RUNTIME',Path(self.tmp.name)),patch('jobs.dispatch',return_value='') as send:
   service.init()
   with service.db() as c:c.executemany('INSERT INTO positions(s,entry,qty,fx,fee) VALUES(?,100,1,18000,0)',[(s,) for s in symbols])
   seen=set()
   for tick in (100000,100300):
    with patch('time.time',return_value=tick),patch('quotes35.quote',return_value=dict(price=90,at=tick-100,status='Delayed')):
     jobs.task('alerts');marks=send.call_args.args[0]['riskMarks'];seen.update(v['s'] for v in marks if v['at']==tick-100)
   self.assertEqual(len(seen),len(symbols))
 def test_cross(self):
  now=time.time();book={};q=dict(s='ABCD.JK',price=20,at=now,status='Delayed',target=21,group='IDX')
  self.assertFalse(r.cross(q,book,now));self.assertTrue(r.cross(dict(q,price=22,at=now+10),book,now+10));self.assertFalse(r.cross(dict(q,at=now+15,status='Stale'),book,now+15))
