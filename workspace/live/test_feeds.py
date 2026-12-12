import unittest
from unittest.mock import patch
import feeds

NOW = 1797093289


class TestFeeds(unittest.TestCase):
    @patch('feeds.time.time', return_value=NOW)
    def test_ticker(self, clock):
        old = {'time': '2026-12-12T15:00:00Z', 'price': '40'}
        def kraken(at):
            return {'error': [], 'result': {'XXBTZUSD': [['42', '1', at]]}}
        with patch('feeds._get', side_effect=[old, kraken(NOW-2)]):
            q = feeds.ticker('BTC-USD')
            self.assertEqual((q['source'], q['at'], q['price']), ('Kraken', NOW-2, 42))
        with patch('feeds._get', side_effect=[OSError(), kraken(NOW-70)]):
            with self.assertRaises(ValueError):
                feeds.ticker('BTC-USD')

    def chart(self, s, times, at, tf='1d'):
        meta = dict(symbol=s, currency='USD', regularMarketPrice=42,
                    regularMarketTime=at, dataGranularity=tf,
                    exchangeTimezoneName='UTC' if '-' in s else 'America/New_York')
        q = {k: [42]*len(times) for k in ('open', 'high', 'low', 'close')}
        q['volume'] = list(range(100, 100+len(times)))
        result = dict(meta=meta, timestamp=times, indicators={'quote': [q]})
        return {'chart': {'result': [result]}}

    @patch('feeds.time.time', return_value=NOW)
    def test_daily(self, clock):
        chart = self.chart('BTC-USD', [NOW-172800, NOW-86400, NOW], NOW)
        with patch('feeds._get', side_effect=[OSError(), chart]) as get:
            d = feeds.yahoo('BTC-USD')
            self.assertIn('query2.', get.call_args.args[0])
            self.assertEqual(set(d), {'historyChecked', 'dailySource', 'dailyUrl', 'bars'})
            self.assertEqual([b['volume'] for b in d['bars']], [100, 101])

    @patch('feeds.time.time', return_value=NOW)
    def test_nasdaq(self, clock):
        chart = self.chart('AAPL', [1796913000, 1796999400], NOW-500000)
        data = dict(symbol='AAPL', marketStatus='Closed', assetClass='STOCKS',
                    primaryData=dict(lastSalePrice='$43', lastTradeTimestamp='Dec 11, 2026'))
        with patch('feeds._get', side_effect=[chart, OSError(), {'data': data}]):
            d = feeds.yahoo('AAPL')
            self.assertEqual((d['price'], d['at']), (43, 1797022800))
            self.assertIn('Nasdaq', d['source'])
            self.assertIn('Yahoo', d['dailySource'])

    @patch('feeds.time.time', return_value=NOW)
    def test_crypto_buckets(self, clock):
        end = NOW//300*300
        rows = [[end-i*300, 1, 4, 2, 3, i] for i in range(200)]
        with patch('feeds._get', return_value=rows+rows[:3]):
            d = feeds.intraday('BTC-USD','5m')
        self.assertEqual(d['status'], 'Recent')
        self.assertEqual([b['time'] for b in d['bars']], list(range(end-180*300,end,300)))
        self.assertEqual(d['bars'][-1]['volume'], 1)
        with patch('feeds._get', side_effect=[rows[8:], OSError()]):
            self.assertEqual(feeds.intraday('BTC-USD','5m')['status'], 'Stale')

    @patch('feeds.time.time', return_value=NOW)
    def test_session_end(self, clock):
        end = 1797022800
        chart = self.chart('AAPL', [end-5400, end-1800, end], end+1, '1h')
        with patch('feeds._get', return_value=chart):
            d = feeds.intraday('AAPL','1h')
            self.assertEqual(d['status'], 'Closed')
            self.assertEqual(d['bars'][-1]['time'], end-1800)
            clock.return_value = end-300
            chart['chart']['result'][0]['meta']['regularMarketTime'] = end-300
            d = feeds.intraday('AAPL','1h')
            self.assertEqual(d['bars'][-1]['time'], end-5400)
            self.assertEqual(d['status'], 'Delayed')

    def test_delayed_forming(self):
        start = 1796999400
        chart = self.chart('AAPL', [start, start+300, start+480], start+480, '5m')
        with patch('feeds._get', return_value=chart), patch('feeds.time.time', return_value=start+1320):
            d = feeds.intraday('AAPL','5m')
            self.assertEqual([b['time'] for b in d['bars']], [start])
            self.assertEqual(d['status'], 'Delayed')
            chart['chart']['result'][0]['indicators']['quote'][0]['volume'] = []
            self.assertEqual(feeds.intraday('AAPL','5m')['status'], 'Incomplete')

    @patch('feeds.time.time', return_value=1797023100)
    def test_closed_prior_session_not_current(self, clock):
        chart = self.chart('AAPL', [1796826600, 1796913000], 1796936400)
        with patch('feeds._get', side_effect=[chart, chart, OSError()]):
            with self.assertRaises((OSError, ValueError)):
                feeds.yahoo('AAPL')

    @patch('feeds.time.time', return_value=NOW)
    def test_cached_partial_day(self, clock):
        chart = self.chart('BTC-USD', [NOW-172800, NOW-86400], NOW-86400)
        with patch('feeds._get', return_value=chart):
            with self.assertRaises(ValueError):
                feeds.yahoo('BTC-USD')

    @patch('feeds.time.time', return_value=NOW)
    def test_weekend_morning_print_not_close(self, clock):
        chart = self.chart('AAPL', [1796913000, 1796999400], 1796999400)
        with patch('feeds._get', side_effect=[chart, chart, OSError()]):
            with self.assertRaises((OSError, ValueError)):
                feeds.yahoo('AAPL')

    def test_missing(self):
        chart = self.chart('AAPL', [], 1797022801, '5m')
        with patch('feeds.time.time', return_value=NOW), patch('feeds._get', return_value=chart):
            self.assertEqual(feeds.intraday('AAPL','5m')['status'], 'Missing')
        with patch('feeds._get', side_effect=OSError()):
            with self.assertRaises(ValueError):
                feeds.intraday('AAPL','1h')
        with self.assertRaises(ValueError):
            feeds.intraday('AAPL','1m')

if __name__ == '__main__':
    unittest.main()
