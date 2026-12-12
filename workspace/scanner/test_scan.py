import unittest, datetime as dt
import run as r

class Tests(unittest.TestCase):
    def test_closed(self):
        t=dt.datetime.fromisoformat('2026-12-11T15:30:00+07:00')
        self.assertEqual(str(r.session('IDX',t)), '2026-12-10')
        self.assertEqual(str(r.session('Crypto',t)), '2026-12-10')
        self.assertEqual(str(r.session('US',t)), '2026-12-10')
        self.assertEqual(str(r.session('IDX', t+dt.timedelta(days=2))), '2026-12-11')

    def test_outage(self):
        def down(*a,**kw): raise ValueError('offline')
        out=r.scan(down,dt.datetime.now(r.WIB))
        self.assertEqual((out['status'],out['items'],out['alerts']),('unavailable',[],[]))
        self.assertIn('cash',out['summary'].lower())
    def test_reject_partial(self):
        d=dt.date(2026,12,11)
        rows=[(d-r.DAY*i,100,200) for i in range(35,-1,-1)]
        self.assertEqual(r.closed(rows,d-r.DAY)[-1][0],d-r.DAY)
        with self.assertRaises(ValueError): r.closed(rows,d+r.DAY)
    def test_physical(self):
        t=dt.datetime.fromisoformat('2026-12-12T23:45:00+07:00')
        sample='Pada 12 Des 2026, 23.31 WIB IDR (Spot Dunia) Rp2.000.000 ( + Rp1 ) / gr Satuan Antam Pegadaian 1 2.500.000 2.100.000 0.5 Update harga LM Antam: 11 Desember 2026 pukul 10.46 Harga pembelian kembali: Rp2.300.000 /grm'
        stale=r.physical(sample,t)
        self.assertNotIn('spread_pct',stale)
        self.assertNotIn('premium_pct',stale)
        self.assertEqual(stale['alerts'],[])
        current=r.physical(sample.replace('11 Desember','12 Desember'),t)
        self.assertAlmostEqual(current['premium_pct'],25)
        self.assertAlmostEqual(current['spread_pct'],8)
    def test_flow(self):
        def get(url,*a,**kw):
            if url.endswith('xml'):return '<loc>https://pasardana.id/news/2026/12/11/analis-market-test</loc>'
            return 'transaksi tanggal 10 Desember 2026. Pembelian bersih asing terbesar tercatat pada saham BBCA, dan INDF, sedangkan penjualan bersih asing terbesar terjadi pada saham BMRI, dan GOTO.'
        self.assertEqual(r.flow(get,dt.datetime.fromisoformat('2026-12-12T10:00:00+07:00'))['reports'][0]['buyers'],['BBCA','INDF'])
    def test_ranking(self):
        d=dt.date(2026,12,11);now=dt.datetime.fromisoformat('2026-12-12T08:00:00+07:00')
        rows=[(d-r.DAY*i,100-i*.2,10000000) for i in range(39,0,-1)]+[(d,101,20000000)]
        bars={'AAPL':(rows,'https://example.org',[])}
        f=dict(close=101,eps=4,pe=14,growth=20,roe=22,sector='Tech',yield_pct=0)
        a=r.rank('AAPL',bars,dict(facts={'AAPL':f}),now)
        weak=r.rank('AAPL',bars,dict(facts={'AAPL':dict(f,eps=-1)}),now)
        self.assertGreater(a['score'],weak['score']);self.assertFalse(weak['qualified'])
        self.assertTrue(a['qualified']);self.assertEqual(sum(a['components'].values()),a['score'])
        self.assertFalse(r.rank('AAPL',bars,{},now)['qualified'])
        self.assertFalse(r.rank('AAPL',bars,dict(facts={'AAPL':f}),now+r.DAY)['qualified'])
    def test_isolation(self):
        def down(*a,**kw):raise ValueError('offline')
        d=dt.date(2026,12,11);now=dt.datetime.fromisoformat('2026-12-12T08:00:00+07:00')
        rows=[(d-r.DAY*i,100-i*.2,10000000) for i in range(39,0,-1)]+[(d,101,20000000)]
        bars={'AAPL':(rows,'https://example.org',[])}
        o=r.analyze(dict(errors={},coverage={},universe=1,alerts=[]),bars,down,now)
        self.assertEqual(o['alerts'],[])
        self.assertIn('cash',o['summary'].lower())
        self.assertEqual(o['status'],'partial')
        self.assertIn('antam',o['coverage'])
    def test_concentration(self):
        rows=[dict(symbol=str(i),theme='Banks' if i<4 else 'Energy',market='IDX',liquid=True,risks=[],score=95-i,qualified=True) for i in range(6)]
        self.assertEqual([a['symbol'] for a in r.select(rows)],['0','1','4'])
    def test_lagged_flow_cannot_change_any_rank_or_trigger(self):
        d=dt.date(2026,12,11);now=dt.datetime.fromisoformat('2026-12-11T19:00:00+07:00')
        for volume in [100000000,200000000]:
            rows=[(d-r.DAY*i,1000-i,100000000) for i in range(39,0,-1)]+[(d,1010,volume)]
            bars={'BBCA':(rows,'https://example.org',[])}
            x={'facts':{'BBCA':dict(eps=50,pe=12,growth=15,roe=20,close=1010)}}
            a=r.rank('BBCA',bars,x,now)
            b=r.rank('BBCA',bars,dict(x,flow=dict(repeated_buyers=['BBCA'],reports=[dict(session='2026-12-10')])),now)
            self.assertEqual(a,b)
            self.assertEqual(a['qualified'],volume==200000000)
    def test_oversold(self):
        self.assertEqual(r.rsi([100-i for i in range(15)]),0)
        self.assertEqual(r.rsi([100 for i in range(15)]),50)
    def test_no_future_data(self):
        now=dt.datetime.now(r.WIB)
        with self.assertRaises(ValueError):r.observed(now+r.DAY,now,900)
        with self.assertRaises(ValueError):r.observed(now-r.DAY,now,900)
    def test_dollar_fallback(self):
        now=dt.datetime.fromisoformat('2026-12-12T10:00:00+07:00')
        d=dt.datetime.fromisoformat('2026-12-12T00:00:00+00:00')
        def provider(url):
            if 'coinbase' not in url:raise ValueError('unavailable')
            return [[(d-i*r.DAY).timestamp(),1,2,1,2,100000] for i in range(45)]
        a=r.history(provider,'TON',now)
        self.assertEqual(a[0][-1][0],dt.date(2026,12,11))
        result=r.rank('TON',{'TON':a,'BTC':(a[0],'https://api.binance.com',[])},{},now)
        self.assertEqual(result['currency'],'USD');self.assertIsNone(result['relative_pp'])
    def test_comparable(self):
        d=dt.date(2026,12,11);now=dt.datetime.fromisoformat('2026-12-12T08:00:00+07:00')
        rows=[(d-r.DAY*i,100-i*.2,10000000) for i in range(39,0,-1)]+[(d,101,20000000)]
        a=r.rank('QQQ',{'QQQ':(rows,'https://example.org',[])},{},now)
        self.assertEqual(a['score'],sum(a['components'].values()))
        self.assertGreater(a['score'],65);self.assertFalse(a['qualified'])

    def test_funding_checks_receipt_not_scan_start(self):
        class Provider(r.Fetch):
            def __init__(self): pass
            def __call__(self,*args):
                return [dict(symbol=s+'USDT', time=int((dt.datetime.now(r.WIB).timestamp()+delta)*1000), lastFundingRate='0.0001') for s,delta in [('BTC',-2),('ETH',60),('SOL',-1000)]]
        data=r.funding(Provider(),dt.datetime.now(r.WIB)-dt.timedelta(seconds=30))
        self.assertEqual(list(data),['BTC'])
