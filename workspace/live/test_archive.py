import datetime as dt
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
import archive as a
import service as s


class Archive(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / 'live'
        self.folder = self.root / 'reports'
        self.folder.mkdir(parents=True)
        self.file = self.folder / 'Desk-prep-2024-01-05-193000-WIB.html'
        self.file.write_text('<h1>US session preparation</h1>Generated 2024-01-05 19:30 WIB'
                             '<article><b>AAPL · 100.00 USD · +1%</b><br><small>Closed</small></article>'
                             '<h2>Opportunity research</h2><details><summary>Watch only · AAPL · Tech</summary>'
                             '<p>100 USD · test</p><a href="https://query1.finance.yahoo.com/v8/finance/chart/AAPL?interval=1d">'
                             'Source</a></details></html>')

    def test_archive(self):
        original = a.load(self.root)[0]
        self.assertEqual(original['quotes'][0]['s'], 'AAPL')
        self.assertEqual(original['ideas'][0]['s'], 'AAPL')
        duplicate = self.file.with_name(self.file.name.replace('193000','193001'))
        duplicate.write_bytes(self.file.read_bytes())
        (self.folder/'Desk-prep-2024-01-06-193000-WIB.html').write_text('truncated')
        self.assertEqual(a.load(self.root), [original])
        (self.folder/'last-prep.json').write_text(json.dumps(dict(
            day=original['date'], file=duplicate.name, sha256=original['sha'])))
        self.assertEqual(a.load(self.root), [original])
        self.assertEqual(a.load(self.root, original['key']), original)
        duplicate.unlink()
        (self.folder/'last-prep.json').write_text(json.dumps(dict(file=self.file.name,sha256='wrong')))
        self.assertEqual(a.load(self.root), [])
        self.assertIsNone(a.load(self.root, original['key']))

    def test_newest_valid_report_after_marker_advances(self):
        original = a.load(self.root)[0]
        page = self.file.read_text().replace('100.00', '120.00')
        self.file.with_name(self.file.name.replace('193000', '193500')).write_text(page)
        self.file.with_name(self.file.name.replace('193000', '194000')).write_text('truncated')
        marker = self.folder/'last-prep.json'
        marker.write_text(json.dumps(dict(day=original['date'], file=self.file.name, sha256=original['sha'])))
        self.assertEqual(a.load(self.root), [original])

        later = self.folder/'Desk-prep-2024-01-06-193000-WIB.html'
        later.write_text(page)
        marker.write_text(json.dumps(dict(
            day='2024-01-06', file=later.name, sha256=hashlib.sha256(later.read_bytes()).hexdigest())))
        self.assertEqual([(r['date'], r['stamp'], r['quotes'][0]['price']) for r in a.load(self.root)], [
            ('2024-01-06', '2024-01-06 19:30:00 WIB', 120),
            ('2024-01-05', '2024-01-05 19:35:00 WIB', 120),
        ])
        self.assertEqual(a.load(self.root, original['key']), original)

    def test_standalone_morning_fallback_and_symlinked_desk(self):
        desk = self.root.parent/'desk'
        briefs = desk/'briefs'
        briefs.mkdir(parents=True)
        page = 'Generated 2024-01-05 07:00 WIB' + ''.join(
            f'<details class=asset><summary><span>{name} ›</span><span>100</span>'
            '<span>0</span><span>0</span></summary>Quote</details>' for name in a.NAMES
        ) + '</html>'
        (briefs/'Trading-Desk-2024-01-05-071000-000001-WIB.html').write_text(page)
        live = self.folder/'Desk-morning-2024-01-05-070000-WIB.html'
        live.write_text(page.replace('>100<', '>110<'))
        self.assertEqual(a.load(self.root)[1]['quotes'][0]['price'], 110)
        live.write_text('truncated')
        self.assertEqual(a.load(self.root)[1]['quotes'][0]['price'], 100)

        actual_desk = desk.rename(desk.with_name('actual-desk'))
        desk.symlink_to(actual_desk, target_is_directory=True)
        self.assertEqual([r['label'] for r in a.load(self.root)], ['US Prep'])

    def test_symlinked_live_and_reports_directories(self):
        for directory in (self.folder, self.root):
            with self.subTest(directory=directory):
                actual = directory.rename(directory.with_name('actual-'+directory.name))
                directory.symlink_to(actual, target_is_directory=True)
                self.assertEqual(a.load(self.root), [])
                directory.unlink()
                actual.rename(directory)

    def test_reports_and_markers_require_bounded_regular_files(self):
        page = self.file.read_bytes()
        key = a.load(self.root)[0]['key']
        marker = self.folder/'last-prep.json'
        target = self.root/'target'
        for path in (self.file, marker):
            with self.subTest(path=path):
                path.unlink(missing_ok=True)
                target.write_bytes(page if path == self.file else b'{}')
                path.symlink_to(target)
                self.assertEqual(a.load(self.root), [])
                self.assertIsNone(a.load(self.root, key))
                path.unlink()
                os.mkfifo(path)
                self.assertEqual(a.load(self.root), [])
                path.unlink()
                path.mkdir()
                self.assertEqual(a.load(self.root), [])
                path.rmdir()
                with path.open('wb') as output:
                    output.truncate(a.MAX_BYTES + 1)
                self.assertEqual(a.load(self.root), [])
                path.unlink()
                self.file.write_bytes(page)

    def test_scanner_requires_matching_ticker_and_provider(self):
        yahoo = 'https://query2.finance.yahoo.com/v8/finance/chart/'
        coinbase = 'https://api.exchange.coinbase.com/products/'
        fixture = self.file.read_text()
        for ticker, url, expected in [
            ('BBCA', yahoo+'BBCA.JK', 'BBCA.JK'),
            ('BBCA.JK', yahoo+'BBCA.JK', 'BBCA.JK'),
            ('BRK-B', yahoo+'BRK-B', 'BRK-B'),
            ('GC=F', yahoo+'GC%3DF', 'GC=F'),
            ('BTC', coinbase+'BTC-USD/candles?granularity=86400', 'BTC-USD'),
            ('BTC-USD', coinbase+'BTC-USD/candles', 'BTC-USD'),
            ('AAPL', 'https://example.org/v8/finance/chart/AAPL', ''),
            ('AAPL', 'https://query2.finance.yahoo.com.example.org/v8/finance/chart/AAPL', ''),
            ('AAPL', 'https://query2.finance.yahoo.com/chart/AAPL', ''),
            ('AAPL', yahoo+'AAPL/extra', ''),
            ('AAPL', yahoo.replace('https:', 'http:')+'AAPL', ''),
            ('AAPL', yahoo+'MSFT', ''),
            ('AA', yahoo+'AAPL', ''),
            ('BBCA.JK', yahoo+'BBCA', ''),
            ('BTC', coinbase+'ETH-USD/candles', ''),
            ('BTC-USD', coinbase+'BTC-USD', ''),
            ('BTC', 'https://example.org/products/BTC-USD/candles', ''),
        ]:
            with self.subTest(ticker=ticker, url=url):
                page = fixture.replace('· AAPL · Tech', f'· {ticker} · Tech').split('href="')[0]
                page += f'href="{url}">Source</a></details></html>'
                self.assertEqual(a.extract(page, 'prep')['ideas'][0]['s'], expected)

    def test_sessions(self):
        report = a.load(self.root)[0]
        bars = [dict(time='2024-01-05',close=105)]
        check = lambda g,t:a.compare(report['at'],100,g,bars,dt.datetime.fromisoformat(t).timestamp())
        self.assertEqual(check('US','2024-01-05T23:59+07:00')['status'],'Pending')
        self.assertEqual(check('US','2024-01-06T07:00+07:00')['day'],'2024-01-05')
        self.assertEqual(check('IDX','2024-01-08T19:00+07:00')['status'],'Missing')
        self.assertEqual(check('Crypto','2024-01-06T06:00+07:00')['status'],'Pending')
        self.assertEqual(check('Crypto','2024-01-06T08:00+07:00')['close'],105)

    def test_explicit_link(self):
        with patch.object(s,'ROOT',self.root), patch.object(s,'DB',self.root/'db'), patch.object(s,'OWNER',hashlib.sha256(b'test').hexdigest()):
            s.init()
            c=TestClient(s.app,base_url=s.ORIGIN,client=('127.0.0.1',52222))
            self.assertEqual(c.get('/api/briefs').status_code,403)
            c.headers.update({'Tailscale-User-Login':'test','X-Forwarded-Proto':'https','Origin':s.ORIGIN,'X-CSRF':s.CSRF})
            marker = self.folder/'last-prep.json'
            original = a.load(self.root)[0]
            marker.write_text(json.dumps(dict(day=original['date'], file=self.file.name, sha256=original['sha'])))
            key=c.get('/api/briefs').json()[0]['key']
            page = self.file.read_text().replace('100.00', '120.00').replace('· Tech', '· Revised')
            self.file.with_name(self.file.name.replace('193000', '193500')).write_text(page)
            later = self.folder/'Desk-prep-2024-01-06-193000-WIB.html'
            later.write_text(page)
            marker.write_text(json.dumps(dict(
                day='2024-01-06', file=later.name, sha256=hashlib.sha256(later.read_bytes()).hexdigest())))
            revised = c.get('/api/briefs').json()[1]
            self.assertNotEqual(revised['key'], key)
            self.assertEqual(c.get('/api/briefs', params={'key': revised['key']}).json()['quotes'][0]['price'], 120)
            detail = c.get('/api/briefs', params={'key': key})
            self.assertEqual(detail.status_code, 200)
            self.assertEqual(detail.json()['quotes'][0]['price'], 100)
            self.assertEqual(c.get('/api/state').json()['positions'],[])
            payload=dict(op='link',id=1,key=key,item=0)
            post=lambda **kw:c.post('/api/action',json=dict(payload,**kw)).status_code
            self.assertEqual(post(),422)
            self.assertEqual(c.post('/api/action',json=dict(op='open',s='AAPL',qty=1,entry=100,fx=15000,fee=0)).status_code,200)
            self.assertEqual(post(item=9),422)
            self.assertEqual(post(key='../'),422)
            with patch.object(s.asyncio, 'to_thread', wraps=s.asyncio.to_thread) as offload:
                self.assertEqual(post(),200)
                offload.assert_any_await(a.load, self.root, key)
            self.assertEqual(post(),200)
            positions=c.get('/api/state').json()['positions']
            self.assertEqual(len(positions),1)
            self.assertEqual(positions[0]['origin']['key'],key)
            self.assertEqual(positions[0]['origin']['title'], original['ideas'][0]['title'])
