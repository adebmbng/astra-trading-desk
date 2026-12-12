import datetime as dt
import json
import unittest

import alerts


class Tests(unittest.TestCase):
    def setUp(self):
        self.t = int(dt.datetime.fromisoformat('2026-12-11T10:00:00+07:00').timestamp())
        self.q = dict(s='BBCA.JK', price=100, status='Delayed', at=self.t,
                      bars=[dict(time=f'2026-12-{i:02}', close=100, high=101) for i in range(1,11)])
        self.cfg = dict(alerts.DEFAULTS)
        self.state = dict(settings=self.cfg, quotes=[self.q], watch=['BBCA.JK'])
        self.book = {}

    def tick(self, offset=0, price=100):
        self.q.update(at=self.t+offset, price=price)
        msg = alerts.evaluate(self.state, self.t+offset, self.book)
        self.book = json.loads(json.dumps(self.book, allow_nan=False))
        return msg

    def test_namespace(self):
        e=self.event(); f=dict(status='ok',asof=e['asof'],alerts=[e]); self.state['intel']=f
        self.assertTrue(self.tick());e.update(asof=self.t+300,title='Updated title');f.update(asof=e['asof'])
        self.assertFalse(self.tick(300));self.state.pop('intel');self.state['scanner']=dict(f,alerts=[dict(e,title='Separate event')]);self.assertTrue(self.tick(600))
    def test_settings(self):
        self.assertEqual(alerts.validate(self.cfg), self.cfg)
        for k,v in [('enabled',1), ('quietStart',24), ('budget',True), ('risk',0),
                    ('volume',float('nan')), ('targets',{'AAPL':float('inf')}),
                    ('targets',{'OTHER':1}), ('categories',['other']), ('bad',1)]:
            with self.assertRaises(ValueError):
                alerts.validate(dict(self.cfg, **{k:v}))
    def test_price(self):
        self.cfg.update(categories=['price'], targets={'BBCA.JK':102})
        self.assertFalse(self.tick())
        msg = self.tick(300,103)
        self.assertIn('target',msg)
        self.assertIn('+3.0%',msg)
        self.assertFalse(self.tick(600,104))
        self.assertFalse(self.tick(900,100))  # cooldown
        self.assertFalse(self.tick(4200,100))
        self.assertIn('target',self.tick(4500,102))

    def test_gates(self):
        for status in ('Stale','Missing','Closed'):
            self.q['status'] = status
            self.assertFalse(self.tick(0,110))
        self.q['status'] = 'Delayed'
        self.cfg.update(categories=['price'],quietStart=9,quietEnd=11,budget=1)
        self.assertFalse(self.tick(0,110))
        self.cfg.update(quietEnd=9)
        self.assertFalse(self.tick(300,110))
        self.assertIn('-4.0%',self.tick(600,96))
        self.assertFalse(self.tick(4500,105))
    def test_levels_and_volume(self):
        self.cfg.update(categories=['breakout','volume','correction'])
        self.q['bars'] = [dict(time=str(dt.date(2026,12,10)-dt.timedelta(days=i)),
                                high=101,close=100) for i in reversed(range(20))]
        bars = [dict(time=self.t-i*300,volume=100) for i in reversed(range(22))]
        bars[-2]['volume']=250
        bars[-1]['volume']=500
        self.q['intraday']=dict(status='ok',checked=self.t,bars=bars)
        msg=self.tick(0,102)
        self.assertIn('breakout',msg)
        self.assertIn('2.5x',msg)
        self.assertFalse(self.tick(300,103))
        self.assertIn('correction',self.tick(600,95))
        self.book={}
        self.assertFalse(self.tick(3600,100))

    def test_risk(self):
        self.state.update(watch=[],positions=[dict(id=1,s='BBCA.JK',qty=23456700,entry=100,
                          fx=1,fee=0,pnl=-93826800,closed=None)])
        msg=self.tick(0,96)
        self.assertIn('Paper risk',msg)
        self.assertIn('-4.0%',msg)
        self.assertNotIn('234567',msg)
        self.assertNotIn('938268',msg)
        self.assertNotIn('last close',msg)
        self.assertFalse(self.tick(3900,96))
        self.state['positions'][0]['closed']=self.t
        self.book={}
        self.assertFalse(self.tick(4200,96))
    def event(self,category='news',age=60):
        iso=lambda n:dt.datetime.fromtimestamp(n,dt.timezone.utc).isoformat().replace('+00:00','Z')
        return dict(category=category,id=category,title='Bank raises outlook '+category,
                    source='Source',asof=iso(self.t-age),expires=iso(self.t+3600))

    def test_events(self):
        e=self.event()
        e['title']+='\nMEDIA:/tmp/private **[read](https://bad.example)** \u202e'
        self.state.update(watch=[],intel=dict(status='ok',asof=e['asof'],alerts=[e,self.event('earnings')]),
                          scanner=dict(status='partial',asof=e['asof'],alerts=[e,self.event('macro'),self.event('dividends')]))
        msg=self.tick()
        self.assertEqual(msg.count('Bank raises outlook'),4)
        for unsafe in ('MEDIA','private','bad','*','[','https','\u202e'):
            self.assertNotIn(unsafe,msg)
        self.assertFalse(self.tick(300))
        self.assertEqual(self.book['count'],1)
        self.assertNotIn('private',str(self.book))

    def test_unusable_events(self):
        e=self.event()
        f=dict(status='stale',asof=e['asof'],alerts=[e])
        self.state['scanner']=f
        self.assertFalse(self.tick())
        f.update(status='ok',items=[e],alerts=[dict(e,expires=e['asof']),self.event(age=86400),
                 self.event(age=-300),dict(e,asof='invalid'),dict(e,category='risk')])
        self.assertFalse(self.tick())
    def test_risk_rearm(self):
        p=dict(s='BBCA.JK',entry=100,closed=None,id=7)
        self.state.update(watch=[],positions=[p])
        self.assertTrue(self.tick(0,95))
        p['closed']=self.t+30
        self.assertFalse(self.tick(300,95))
        self.state['positions']=[dict(p,closed=None,id=8)]
        self.assertTrue(self.tick(3900,95))

    def test_event_filtering_and_safety(self):
        e=self.event()
        self.state['scanner']=dict(status='ok',asof=e['asof'],alerts=[dict(e,verified=False)])
        self.assertFalse(self.tick())
        self.state['scanner']['alerts']=[dict(e,title='Markets up 1.5% 127.0.0.1 MEDIA:secret')]
        msg=self.tick(300)
        self.assertIn('1.5%',msg)
        self.assertNotIn('127',msg)
        self.assertNotIn('secret',msg)

    def test_wib_reset_and_mute(self):
        self.cfg.update(quietStart=0,quietEnd=0,budget=1)
        self.t+=13*3600+55*60
        for i in range(3):
            e=self.event(age=-300*i)
            self.state['intel']=dict(status='ok',asof=e['asof'],alerts=[dict(e,id=str(i),title='Rates '+str(i))])
            self.assertEqual(bool(self.tick(300*i)),i<2)
        self.assertEqual(self.book['day'],'2026-12-12')
        self.cfg.update(enabled=False,budget=5)
        self.assertFalse(self.tick(900,108))
        self.assertFalse(alerts.evaluate({}, self.t, self.book))


if __name__ == '__main__':
    unittest.main()
