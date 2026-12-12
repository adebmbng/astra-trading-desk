import tempfile,os,unittest,time,sqlite3,json
from pathlib import Path
from unittest.mock import patch
import service as s
class Phase(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(dir=os.environ['TMPDIR']);self.old=s.DB;s.DB=Path(self.tmp.name)/'test.sqlite';s.init()
 def tearDown(self):s.DB=self.old;self.tmp.cleanup()
 def test_health(self):
  self.assertTrue('settings' in s.snapshot());self.assertIn('intel',s.snapshot());self.assertIn('scanner',s.snapshot());self.assertTrue(s.snapshot()['settings']['enabled'])
  self.assertEqual(s.bars('AAPL','5m')['status'],'Missing');now=int(time.time())
  bar=dict(time=now-330,open=1,low=1,high=2,close=2,volume=20)
  with patch('feeds.intraday',return_value=dict(bars=[bar],checked=now,source='test',status='Recent')):s.update('BTC-USD','5m')
  self.assertEqual(s.bars('BTC-USD','5m')['bars'][0]['volume'],20)
  with patch('feeds.intraday',side_effect=TimeoutError):s.update('BTC-USD','5m')
  self.assertEqual(s.bars('BTC-USD','5m')['status'],'Stale');self.assertEqual(s.bars('BTC-USD','5m')['checked'],now)
  self.assertTrue('intraday' in s.snapshot(True)['quotes'][0]);self.assertNotIn('intraday',s.snapshot()['quotes'][0]);self.assertNotIn('alerts',s.snapshot()['scanner'])
if __name__=='__main__':unittest.main()
