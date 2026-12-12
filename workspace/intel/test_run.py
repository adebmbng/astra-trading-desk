import unittest, json
from datetime import datetime, timedelta as D
import run as r

class Test(unittest.TestCase):
    def setUp(self):
        self.now=datetime(2026,12,11,8,tzinfo=r.WIB)
    def test_session(self):
        self.assertEqual([r.session(self.now.replace(hour=h))[0] for h in (8,12,16,20)],['Morning','Midday','IDX close','US prep'])
        self.assertEqual(r.session(self.now+D(days=2))[0],'Sunday outlook')
    def test_window(self):
        self.assertFalse(r.fresh(self.now+D(seconds=1),self.now,1))
        self.assertFalse(r.fresh(self.now-D(hours=1),self.now,1))
        self.assertTrue(r.fresh(self.now,self.now,1))
    def test_empty(self):
        out=r.build({},self.now)
        self.assertEqual(out['status'],'unavailable')
        self.assertEqual(out['alerts'],[])
        self.assertEqual(out['items'],[])
    def test_rollover(self):
        t=r.gmt('2026-12-09','07:00 PM')
        self.assertEqual(r.iso(t),'2026-12-10T02:00:00+07:00')
        self.assertIsNone(r.alert('fed',t,t-D(hours=1),['https://tradingeconomics.com/a']))
        urls=[r.TE+r.MACRO['fed'][0],r.FF]
        self.assertIsNone(r.alert('fed',t,t,urls))
        self.assertIsNone(r.alert('fed',t,t-D(days=2),urls))
        self.assertEqual(r.alert('fed',t,t-D(hours=2),urls)['expires'],r.iso(t))
    def test_no_stale_quotes(self):
        self.assertEqual(r.bars('SPY','',self.now),{})
    def test_correlation(self):
        self.assertAlmostEqual(r.corr([1,2,3],[4,2,0]),-1)
    def test_atomic(self):
        with r.tempfile.TemporaryDirectory(dir=r.ROOT) as d:
            f=r.Path(d)/'empty.json'
            r.atomic(f,'{}');self.assertEqual(json.loads(f.read_text()),{})
            self.assertEqual(list(f.parent.iterdir()),[f])
    def test_failure_isolation(self):
        out=r.build({'fg':('https://api.alternative.me/fng/',self.now,'')},self.now)
        self.assertEqual(out['items'],[])
        self.assertTrue(out['errors'])
    def test_incomplete_daily_bar(self):
        self.assertEqual(r.bars('SPY','',self.now,self.now),{})
    def test_cache_policy(self):
        self.assertGreater(r.timeout('earn0'),10)
    def test_stale_alert_source(self):
        t=self.now+D(hours=2)
        self.assertIsNone(r.alert('bi',t,self.now,[r.TE+r.MACRO['bi'][0],r.FF]))
    def test_euro(self):
        self.assertEqual(r.euro_week('2026-W49').date().isoformat(),'2026-12-06')
    def test_snapshot(self):
        if not (r.ROOT/'latest.json').exists(): self.skipTest('run python3 run.py first')
        out=json.loads((r.ROOT/'latest.json').read_text());now=datetime.fromisoformat(out['asof'])
        self.assertEqual(now.utcoffset(),D(hours=7))
        for x in out['items']:
            self.assertTrue(x['source'].startswith('https://'))
            self.assertTrue(datetime.fromisoformat(x['asof'])<=now<datetime.fromisoformat(x['valid_until']))
            if x.get('event_at'):
                self.assertIn('Trading Economics',x['detail']);self.assertIn('corroborated',x['detail'])
                if not x['corroborated']:
                    self.assertNotIn(x['source'],[a['source'] for a in out['alerts']])
        for a in out['alerts']:
            self.assertEqual(len(set(a['sources'])),2)
            self.assertTrue(now<datetime.fromisoformat(a['expires'])<=now+D(hours=12))
    def test_single_source_inside_alert_window(self):
        # Replay a real upcoming US entry at T-1h; no secondary feed supplied.
        path=r.CACHE/'fed'
        if not path.exists(): self.skipTest('live Fed cache required')
        x=json.loads(path.read_text());t=r.epoch(x['time'])
        data={'fed':(x['url'],t,x['body'])}
        future=[a for a in r.build(data,t)['items'] if 'event_at' in a]
        if not future:self.skipTest('no upcoming Fed event available')
        at=datetime.fromisoformat(future[0]['event_at'])-D(hours=1)
        result=r.build({'fed':(x['url'],at,x['body'])},at)
        self.assertTrue(any('single source' in a['detail'] for a in result['items']))
        self.assertEqual(result['alerts'],[])
    def test_real_cache_age(self):
        path=r.CACHE/'SPY'
        if not path.exists():self.skipTest('live SPY cache required')
        x=json.loads(path.read_text());t=r.epoch(x['time'])
        self.assertEqual(r.bars('SPY',x['body'],t+D(days=8),t),{})
    def test_concurrent(self):
        import shutil,sys,os
        if not os.environ.get('INTEL_CONCURRENCY_TEST'): self.skipTest('opt in to isolated process test')
        with r.tempfile.TemporaryDirectory(dir=r.ROOT) as d:
            dest=r.Path(d);shutil.copy(r.ROOT/'run.py',dest)
            shutil.copytree(r.CACHE,dest/'.cache',ignore=shutil.ignore_patterns('lock'))
            with (dest/'.cache'/'lock').open('a') as lock:
                r.fcntl.flock(lock,r.fcntl.LOCK_EX)
                ps=[r.subprocess.Popen([sys.executable,'run.py'],cwd=d) for i in range(2)]
                r.time.sleep(0.4)
                self.assertFalse((dest/'latest.json').exists())
                self.assertTrue(all(p.poll() is None for p in ps))
            start=r.time.monotonic();seen=0
            while any(p.poll() is None for p in ps):
                self.assertLess(r.time.monotonic()-start,120)
                if (dest/'latest.json').exists():
                    self.assertIn('items',json.loads((dest/'latest.json').read_text()));seen+=1
                r.time.sleep(0.002)
            self.assertEqual([p.returncode for p in ps],[0,0]);self.assertGreater(seen,0)
            self.assertTrue(json.loads((dest/'latest.json').read_text())['items'])
