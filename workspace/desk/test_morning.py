import unittest,tempfile,json,copy,datetime as dt,os
from pathlib import Path
class Brief(unittest.TestCase):
 def test_partial_baseline_recovery(self):
  import morning as m
  now=dt.datetime(2026,1,7,8,15,tzinfo=m.WIB)
  rows=[dict(g=g,s=s,d=str(m.feed.cut(g,now)),a='2026-01-05',p=95,r=1,idr=1,ma=90,lo=80,hi=100) for g,s in m.UNIVERSE]
  baseline=copy.deepcopy(rows)
  for old,row in zip(baseline,rows):
   if row['s']=='AAPL':
    old.pop('d');old['status']='Missing';row['p']=99
  with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR']) as temp:
   root=Path(temp);page=m.build(root,now,rows,baseline).read_text()
   self.assertIn('AAPL ›</b><small class=tag>Baseline',page)
   self.assertNotIn('New watch',page)
   self.assertNotIn('Still watching',page)
   self.assertIsNone(m.build(root,now,rows,baseline))
 @unittest.skipUnless(Path("desk.html").exists(),"run refresh.py for online test")
 def test_real_snapshot(self):
  self.assertTrue(Path('morning.py').exists())
  import morning as m
  with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR']) as temp:
   root=Path(temp);stamp,rows=m.read_snapshot(Path('desk.html'));now=dt.datetime.fromisoformat(stamp)
   a=m.build(root,now,rows,rows);self.assertTrue(a.exists());self.assertIn('No new closes',a.read_text());self.assertNotIn('Save decision',a.read_text());self.assertIn('Generated',a.read_text());self.assertIn(rows[0]['d'],a.read_text())
   original=(root/'latest.json').read_bytes();self.assertIsNone(m.build(root,now,rows,rows));self.assertEqual(original,(root/'latest.json').read_bytes())
   for status in ['Stale','Missing','Check data']:
    bad=copy.deepcopy(rows);bad[0]['status']=status
    with self.assertRaises(ValueError):m.build(root,now,bad,rows)
    self.assertEqual(original,(root/'latest.json').read_bytes())
   with self.assertRaises(ValueError):m.build(root,now+dt.timedelta(days=4),rows,rows)
   self.assertEqual(len(list(root.glob('*.html'))),1)
   self.assertFalse(m.new_watch(dict(ma=90,p=99,hi=100,idr=1,d='b'),dict(ma=91,p=99,hi=100,idr=1,d='a')))
   self.assertTrue(m.new_watch(dict(ma=90,p=99,hi=100,idr=1,d='b'),dict(ma=91,p=95,hi=100,idr=1,d='a')))
if __name__=='__main__':unittest.main()
