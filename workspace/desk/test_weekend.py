import datetime as dt,json,unittest,tempfile,os
from pathlib import Path
from unittest.mock import patch
import morning as m,refresh as f

class Weekend(unittest.TestCase):
 def test_switch(self):
  a=dict(d='2026-12-11',p=89,ma=90,hi=100,idr=1)
  b=dict(a,d='2026-12-12',p=99)
  self.assertTrue(m.new_watch(b,a));self.assertFalse(m.new_watch(dict(b,source='Coinbase'),a));self.assertFalse(m.new_watch(b,dict(a,source='Coinbase')))
 def setUp(self):
  self.now=dt.datetime(2026,12,13,8,15,tzinfo=m.WIB)
  self.t=int(dt.datetime(2026,12,12,tzinfo=dt.timezone.utc).timestamp())
  self.records=[[self.t-k*86400,95,110,100,101-k,5] for k in range(-1,21)]
  self.records[0][4]=999
 def yahoo(self,s,close=None):
  return json.dumps(dict(chart=dict(result=[dict(meta=dict(symbol=s,currency='USD',exchangeTimezoneName='UTC'),timestamp=[r[0] for r in self.records[::-1]],indicators=dict(quote=[dict(close=[80]*20+[close,999])]))])))
 def test_weekend(self):
  self.assertEqual(str(f.cut('BTC',self.now)),'2026-12-12');self.assertEqual(str(f.cut('FX',self.now)),'2026-12-11')
  for s in f.symbols['BTC']:
   with patch('refresh.subprocess.check_output',side_effect=[self.yahoo(s),self.yahoo(s),json.dumps(self.records)]):
    r=f.get(('BTC',s,self.now));self.assertEqual(r['status'],'');self.assertEqual(r['p'],101);self.assertAlmostEqual(r['r'],1);self.assertEqual(r['source'],'Coinbase');self.assertIsNone(f.convert(r['pair'],{'2026-12-11':1}))
   with patch('refresh.subprocess.check_output',side_effect=[self.yahoo(s),self.yahoo(s,81)]):
    self.assertEqual(f.get(('BTC',s,self.now))['p'],81)
 def test_gap_and_failure(self):
  for last in [OSError(),json.dumps(self.records[2:]),json.dumps(self.records[:6]+self.records[7:])]:
   s='BTC-USD'
   with patch('refresh.subprocess.check_output',side_effect=[self.yahoo(s),self.yahoo(s),last]):self.assertTrue(f.get(('BTC',s,self.now))['status'])
 def test_duplicate(self):
  rows=[dict(g=g,s=s,d=str(f.cut(g,self.now)),a='2026-12-10',p=99,r=1,idr=None,ma=90,lo=80,hi=100) for g,s in m.UNIVERSE]
  old=[dict(r,d='2026-12-11') for r in rows]
  with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR']) as d:
   root=Path(d);self.assertTrue(m.build(root,self.now,rows,old));before=(root/'latest.json').read_bytes();self.assertIsNone(m.build(root,self.now,rows,old));rows[-2]['status']='Stale'
   with self.assertRaises(ValueError):m.build(root,self.now,rows,old)
   self.assertEqual((root/'latest.json').read_bytes(),before)
