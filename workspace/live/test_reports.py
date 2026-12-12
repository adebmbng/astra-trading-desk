import unittest,os,tempfile,json,datetime as dt
from pathlib import Path
class Report(unittest.TestCase):
 def test_us_close_after_midnight_wib(self):
  import reports as r
  at=dt.datetime(2026,1,6,21,tzinfo=dt.timezone.utc).timestamp()
  q=dict(s='AAPL',name='Apple',price=105,status='Closed',checked=at,at=at,group='US',
         bars=[dict(time='2026-01-05',close=100),dict(time='2026-01-06',close=105)],
         url='https://finance.yahoo.com/',source='Yahoo')
  page,movers,_=r.markets(dict(now=at,quotes=[q]),'prep')
  self.assertIn('vs 2026-01-05 close',page)
  self.assertIn('Apple +5.00%',movers)
 def test_output(self):
  self.assertTrue(Path('reports.py').is_file());import reports as r
  now=int(dt.datetime.now().timestamp());s={'now':now,'watch':[],'quotes':[],'intel':dict(items=[],status='unavailable'),'scanner':dict(items=[],status='unavailable')}
  with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR']) as d:
   root=Path(d);self.assertEqual(r.build('midday',s,root),'');self.assertFalse(list(root.glob('*.html')))
   s['quotes']=[dict(s='^JKSE',name='IHSG',price=123,status='Closed',checked=now,at=now,group='IDX',bars=[dict(time='2025-01-01',close=124)],url='https://finance.yahoo.com/',source='Yahoo')]
   s['intel']=dict(asof=dt.datetime.fromtimestamp(now,dt.timezone.utc).isoformat(),summary='partial',status='partial',items=[dict(title='Test <script>',source='https://www.idx.co.id/',detail='Detail',asof=dt.datetime.fromtimestamp(now,dt.timezone.utc).isoformat())])
   msg=r.build('sunday',s,root);self.assertEqual(msg.count('MEDIA:'),1);path=Path(msg.split('MEDIA:')[1]);self.assertTrue(path.exists());self.assertNotIn('<script>',path.read_text());self.assertIn('partial',path.read_text());self.assertFalse(r.build('sunday',s,root))
   s['quotes'][0]['status']='Stale';s['intel']['items']=[];self.assertFalse(r.build('close',s,root))
if __name__=='__main__':unittest.main()
