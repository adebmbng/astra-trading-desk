import unittest,datetime as dt
from pathlib import Path
class Test(unittest.TestCase):
 def test_market(self):
  self.assertTrue(Path('refresh.py').exists())
  import refresh as r
  self.assertIsNone(r.convert([('a',10),('b',11)],{'b':20}))
  self.assertAlmostEqual(r.convert([('a',10),('b',11)],{'a':10,'b':9}),-1)
  self.assertEqual(r.cut('BTC',dt.datetime(2026,12,12,15,tzinfo=dt.timezone.utc)).isoformat(),'2026-12-11')
  self.assertEqual(r.cut('US',dt.datetime(2026,12,11,17,tzinfo=dt.timezone.utc)).isoformat(),'2026-12-10')
if __name__=='__main__':unittest.main()
