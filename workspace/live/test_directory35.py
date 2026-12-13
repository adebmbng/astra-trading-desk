"""Offline by default. Set DIRECTORY35_LIVE=1 for the public scanner test."""
import os
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import directory35 as d


def record(key, kind='stock', specs=('common',), unit='USD'):
    return {'s': key, 'd': [key.split(':')[1], 'Sample', kind, list(specs), unit,
                            'Finance', 25, 100, 12, -4, 55, 1700000000]}


class DirectoryTest(unittest.TestCase):
    def test_conversion(self):
        for raw, ticker, group in [
            (record('IDX:TEST', unit='IDR'), 'TEST.JK', 'IDX'),
            (record('NYSE:ABC.B'), 'ABC-B', 'US'),
            (record('AMEX:ABC', 'fund', ['etf']), 'ABC', 'ETF'),
            (record('KRAKEN:ABCUSD', 'spot'), 'ABC-USD', 'Crypto'),
            (record('FX_IDC:EURUSD', 'forex'), 'EURUSD=X', 'FX'),
            (record('SP:SPX', 'index', unit=None), '^GSPC', 'Index'),
            (record('COMEX:GC1!', 'futures'), 'GC=F', 'Commodity')]:
            row = d._convert(raw)
            self.assertEqual((row['s'], row['group']), (ticker, group))
            self.assertEqual(row['turnover'], None if group in ('FX', 'Index', 'Commodity') else 2500)
            self.assertEqual(row['asof'], '2023-11-14T22:13:20Z')
        self.assertIsNone(d._convert(record('NYSE:ABC', specs=['preferred'])))
        self.assertIsNone(d._convert(record('KRAKEN:ABCEUR', 'spot', unit='EUR')))
        raw = record('NASDAQ:ABC')
        raw['d'][7] = float('nan')
        self.assertEqual([d._convert(raw)[k] for k in ('turnover','pe','growth','rsi')],
                         [None, 12, -4, 55])
    def test_daily_atomic(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'cache'
            self.assertEqual(d.rows(path), [])
            row = d._convert(record('NYSE:ABC'))
            with patch.object(d, '_fetch', return_value=[row]) as fetch, \
                    patch.object(d, '_MIN', {'US': 1}), \
                    patch.object(d, '_today', return_value='2025-01-01') as today:
                d.sync(path)
                d.sync(path)
                fetch.assert_called_once()
                self.assertEqual(d.rows(path), [row])
                original = path.read_bytes()
                today.return_value = '2025-01-02'
                with patch.object(os, 'replace', side_effect=OSError):
                    with self.assertRaises(OSError):
                        d.sync(path)
                self.assertEqual(list(path.parent.iterdir()), [path])
                fetch.return_value = []
                with self.assertRaises(ValueError):
                    d.sync(path)
                fetch.side_effect = TimeoutError
                with self.assertRaises(TimeoutError):
                    d.sync(path)
                self.assertEqual(path.read_bytes(), original)

    def test_incomplete_batch(self):
        with patch.object(d, '_post', return_value={'totalCount': 2, 'data': [record('NYSE:A')]}):
            with self.assertRaises(ValueError):
                d._fetch()

    @unittest.skipUnless(os.getenv('DIRECTORY35_LIVE') == '1', 'network opt-in')
    def test_public_scanner(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'snapshot'
            d.sync(path)
            data = d.rows(path)
            counts = Counter(r['group'] for r in data)
            print(len(data), counts, path.stat().st_size, 'bytes')
            for group in sorted(counts):
                subset = [r for r in data if r['group'] == group]
                print(group, {field: sum(r[field] is not None for r in subset)
                              for field in 'price turnover sector pe growth rsi asof'.split()})
            self.assertTrue(all(all(r[k] for k in ('s','name','group','unit')) for r in data))
            symbols = {r['s'] for r in data}
            self.assertEqual(len(symbols), len(data))
            self.assertTrue({'BBCA.JK', 'AAPL', 'SPY', 'BTC-USD', 'USDIDR=X',
                             '^GSPC', 'GC=F'} <= symbols, 'missing reference symbols')
            self.assertGreater(sum(all(r[k] is not None for k in
                                       ('pe','growth','turnover','sector','rsi'))
                                   for r in data), 1000)


if __name__ == '__main__':
    unittest.main()
