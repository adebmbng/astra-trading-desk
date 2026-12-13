"""python3 -B -m unittest test_quotes35; set QUOTES35_LIVE=1 for network tests."""
import os
import unittest
from unittest.mock import patch
import quotes35 as q

US = dict(s='COST', name='Costco', group='US', unit='USD')
IDX = dict(s='ASII.JK', name='Astra', group='IDX', unit='IDR')
KEYS = set('s name group unit price at checked status source url local idr day bars signal trigger invalid reason'.split())


NOW = 1797022800 + 1800  # Friday after US close


def chart(host, s, tf):
    end = NOW - 1800
    step = {'1d':86400, '1h':3600, '5m':300}[tf]
    times = [end - i*step for i in (2,1,0)]
    if tf == '1d':
        times = [t-23400 for t in times]
    meta = dict(symbol=s, dataGranularity=tf, currency='IDR' if s.endswith('.JK') else 'USD',
                regularMarketPrice=13, regularMarketTime=end, exchangeTimezoneName='America/New_York',
                currentTradingPeriod={'regular':{'end':end}})
    cols = dict(open=[10]*3, high=[14]*3, low=[9]*3, close=[10,12,13], volume=[100,200,0])
    return dict(meta=meta, timestamp=times, indicators={'quote':[cols]})


class Offline(unittest.TestCase):
    def setUp(self):
        for obj, attr, kwargs in [(q.time, 'time', dict(return_value=NOW)),
                                  (q, '_fetch', dict(side_effect=chart))]:
            p = patch.object(obj, attr, **kwargs)
            p.start()
            self.addCleanup(p.stop)
        for tier in getattr(q, '_tiers', ()):
            tier.clear()

    def test_cache(self):
        x = q.quote(US)
        x['bars'].clear()
        self.assertEqual(len(q.quote(US)['bars']), 3)
        self.assertEqual(q._fetch.call_count, 1)
        q.time.time.return_value += 181
        q.quote(US)
        self.assertEqual(q._fetch.call_count, 1)
        q.quote(US, hot=True)
        self.assertEqual(q._fetch.call_count, 2)
        for i in range(200):
            q.quote(dict(US, s='T'+str(i)))
        self.assertLess(len(q._tiers[0]), 200)
        self.assertEqual(len(q._tiers[1]), 1)

    def test_failure(self):
        x = q.quote(US, hot=True)
        q.time.time.return_value += 181
        q._fetch.side_effect = TimeoutError()
        y = q.quote(US, hot=True)
        self.assertEqual((y['status'], y['checked'], y['signal']), ('Stale', x['checked'], 'Withheld'))
        z = q.quote(dict(IDX, price=1))
        self.assertEqual((z['status'], z['price']), ('Missing', None))
        q.quote(IDX)
        self.assertEqual(q._fetch.call_count, 5)

    def test_history(self):
        self.assertIsNone(q.quote(US)['idr'])
        x = q.quote(IDX)
        self.assertEqual(x['local'], x['idr'])
        self.assertEqual(x['status'], 'Closed')
        y = q.bars(US, '5m')
        self.assertEqual(y['bars'][-1]['volume'], 200)
        self.assertEqual(y['status'], 'Closed')

    def test_invalid_last_close(self):
        data = chart(None, 'ASII.JK', '1d')
        data['indicators']['quote'][0]['close'][-1] = float('nan')
        q._fetch.side_effect = lambda *_: data
        x = q.quote(IDX)
        self.assertIsNone(x['idr'])
        self.assertEqual(x['signal'], 'Withheld')

    def test_forming_and_stale(self):
        q.time.time.return_value = NOW - 1800
        x = q.quote(US)
        self.assertEqual(len(x['bars']), 2)
        q.time.time.return_value += 7*86400
        self.assertEqual(q.quote(US)['status'], 'Stale')
        self.assertEqual(q.bars(US, '5m')['status'], 'Stale')

    def test_security(self):
        for s in ('../ABC', 'https://host', 'A?b', 'A%2fB', 'A B', 'x'*33):
            with self.assertRaises(ValueError):
                q.quote(dict(US, s=s))
        with self.assertRaises(ValueError):
            q.bars(US, '1m')
        q._fetch.assert_not_called()
        self.assertEqual(q.quote(dict(US, unit='IDR'))['status'], 'Missing')


@unittest.skipUnless(os.getenv('QUOTES35_LIVE') == '1', 'network opt-in')
class Live(unittest.TestCase):
    def test_history(self):
        for row in (US, IDX):
            with self.subTest(s=row['s']):
                x = q.quote(row, hot=True)
                self.assertEqual(set(x), KEYS)
                self.assertTrue(x['price'] and x['at'] and x['checked'])
                self.assertGreater(len(x['bars']), 50)
                self.assertEqual(x['day'], x['bars'][-1]['time'])
                print(x['s'], x['day'], x['status'], len(x['bars']))
                for tf in ('5m', '1h'):
                    y = q.bars(row, tf)
                    self.assertEqual(set(y), {'bars','status','source','checked'})
                    self.assertGreater(len(y['bars']), 10)
                    self.assertTrue(any(b['volume'] for b in y['bars']))
                    print(tf, y['status'], len(y['bars']))


if __name__ == '__main__':
    unittest.main()
