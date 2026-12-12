"""Public data only. Run directly; no order or delivery path."""
import datetime as dt, hashlib, json, math, os, subprocess, time, re, html, tempfile, fcntl
from pathlib import Path
from statistics import mean, median, pstdev
from concurrent.futures import ThreadPoolExecutor
from zoneinfo import ZoneInfo
from collections import Counter, defaultdict
from xml.etree import ElementTree as ET

ROOT=Path(__file__).resolve().parent
WIB=ZoneInfo('Asia/Jakarta'); NY=ZoneInfo('America/New_York'); UTC=dt.timezone.utc
DAY=dt.timedelta(days=1)

def stamp(t): return t.astimezone(WIB).isoformat(timespec='seconds')
def ts(x): return dt.datetime.fromtimestamp(float(x), UTC)
def zone(m): return WIB if m=='IDX' else UTC if m=='Crypto' else NY

def end(m,d):
    if m=='Crypto': return dt.datetime.combine(d+DAY,dt.time(),UTC)
    return dt.datetime.combine(d,dt.time(17 if m in ('Gold','Macro') else 16),zone(m))

def session(m,now):
    d=now.astimezone(zone(m)).date()
    if now<end(m,d)+dt.timedelta(minutes=5 if m=='Crypto' else 45): d-=DAY
    while m!='Crypto' and d.weekday()>4: d-=DAY
    return d

IDX='BBCA BBRI BMRI BBNI BRIS TLKM ISAT EXCL ASII UNTR ICBP INDF KLBF AMRT MYOR CPIN JPFA UNVR GOTO BUKA ANTM MDKA INCO ADRO AADI PTBA ITMG MEDC PGAS AKRA AMMN BRMS BUMI SMGR INKP CTRA BSDE JSMR'.split()
NAS='AAPL MSFT NVDA GOOGL AMZN META AVGO AMD COST NFLX ASML TSLA MU QCOM PEP CSCO WMT'.split()
NYSE='JPM V MA BRK-B LLY JNJ UNH XOM CVX KO CAT DIS TSM NKE'.split()
ETF='SPY QQQ IWM XLK XLF XLV XLE XLI XLY XLP XLU SMH ARKK GLD TLT'.split()
COINS='BTC ETH SOL BNB XRP DOGE ADA AVAX LINK SUI TON DOT LTC NEAR AAVE UNI ARB OP INJ HYPE TAO TRX'.split()
MARKET={s:m for m,ls in [('IDX',IDX),('US',NAS+NYSE),('ETF',ETF),('Crypto',COINS),('Gold',['GC=F']),('Macro',['IDR=X','DX-Y.NYB'])] for s in ls}
THEME={s:k for k,v in {'coal':'AADI PTBA ITMG ADRO','metals':'ANTM MDKA INCO AMMN BRMS','energy':'MEDC PGAS AKRA XLE XOM CVX','semiconductors':'NVDA AMD ASML MU TSM AVGO SMH QCOM','DeFi':'AAVE UNI INJ HYPE','scaling':'OP ARB','AI infrastructure':'TAO NEAR','base layer':'ETH SOL ADA SUI AVAX DOT','technology':'XLK QQQ','gold':'GLD GC=F','defensive':'XLP XLU','financials':'XLF JPM','health':'XLV','industrials':'XLI','innovation':'ARKK','small caps':'IWM'}.items() for s in v.split()}

def atomic(path,data):
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        f.write(data); f.flush(); os.fsync(f.fileno())
    os.replace(f.name,path)

class Fetch:
    def __init__(self):
        self.cache=ROOT/'.cache';self.cache.mkdir(exist_ok=True)
        self.deadline=time.monotonic()+110
        self.requests=0;self.hits=0
    def __call__(self,url,ttl=900,body=None,raw=False):
        key=hashlib.sha256((url+str(body)).encode()).hexdigest()
        file=self.cache/key
        if file.exists() and 0<=time.time()-file.stat().st_mtime<ttl:
            self.hits+=1; data=file.read_bytes()
        else:
            if self.requests>=165 or time.monotonic()>self.deadline: raise ValueError('budget')
            self.requests+=1
            args=['curl','-q','--http1.1','-fsSL','--proto','=https','--max-redirs','2','--max-time','7','--max-filesize','3000000','-A','Mozilla/5.0',url]
            if body: args+=['-H','Content-Type: application/json','-d',json.dumps(body)]
            res=subprocess.run(args,capture_output=True,timeout=9)
            if res.returncode: raise ValueError('HTTP '+res.stderr.decode(errors='ignore')[:56])
            data=res.stdout
            if not raw: json.loads(data)
            atomic(file,data)
        return data.decode() if raw else json.loads(data)

def closed(rows,d):
    a=[(day,float(p),float(v)) for day,p,v in rows if day<=d and p is not None and v is not None]
    if not a or a[-1][0]!=d: raise ValueError('missing closed session '+str(d))
    if len(a)<31 or (d-a[-31][0]).days>55 or any(y[0]<=x[0] for x,y in zip(a,a[1:])): raise ValueError('history')
    if any(not (0<p<1e10 and 0<=v<1e17) for _,p,v in a): raise ValueError('bad bar')
    return a

def history(get,s,now):
    m=MARKET[s]; d=session(m,now); events=[]
    if m=='Crypto':
        for host in ['api.binance.com','data-api.binance.vision']:
            url=f'https://{host}/api/v3/klines?symbol={s}USDT&interval=1d&limit=50'
            try:
                rows=[(ts(a[0]/1000).date(),a[4],a[5]) for a in get(url) if ts(a[6]/1000)<now]
                bars=closed(rows,d)
                if (d-bars[-31][0]).days!=30: raise ValueError('crypto gap')
                return bars,url,events
            except Exception:
                if host!='api.binance.com':break
        url=f'https://api.exchange.coinbase.com/products/{s}-USD/candles?granularity=86400'
        bars=closed([(ts(a[0]).date(),a[4],a[5]) for a in reversed(get(url))],d)
        if (d-bars[-31][0]).days!=30:raise ValueError('crypto gap')
        return bars,url,events
    sym=s+'.JK' if m=='IDX' else s
    for host in ['query1','query2']:
        url=f'https://{host}.finance.yahoo.com/v8/finance/chart/{sym}?interval=1d&range=3mo&events=div%2Csplits'
        try:
            a=get(url)['chart']['result'][0]; q=a['indicators']['quote'][0]
            if a['meta']['symbol']!=sym: raise ValueError('ticker mismatch')
            rows=[(ts(t).astimezone(zone(m)).date(),p,v) for t,p,v in zip(a['timestamp'],q['close'],q['volume'])]
            bars=closed([r for r in rows if r[0].weekday()<5],d)
            if ts(a['meta']['regularMarketTime'])<end(m,d)-dt.timedelta(minutes=30) and m not in ('Macro','Gold'): raise ValueError('partial quote')
            for k,ev in a.get('events',{}).items():
                for x in ev.values():
                    day=ts(x['date']).astimezone(zone(m)).date()
                    if 0<=(d-day).days<=30: events.append([str(day),k,x.get('amount',x.get('splitRatio'))])
            return bars,url,events
        except Exception:
            if host=='query2': raise

def collect(jobs,errors):
    def work(pair):
        k,f=pair
        try: return k,f()
        except Exception as e: errors[k]=type(e).__name__+': '+str(e)[:100];return k,None
    with ThreadPoolExecutor(5) as pool: return {k:v for k,v in pool.map(work,jobs.items()) if v is not None}

def scan(get,now):
    errors={};bars=collect({s:lambda s=s:history(get,s,now) for s in MARKET},errors)
    out=dict(asof=stamp(now),status='unavailable',items=[],alerts=[],summary='No verified setup; keep cash. No usable market data.',errors=errors,coverage={'antam':'Unavailable; no spread','idx_flow':'Unavailable; no accumulation inference'},universe=len(MARKET)-2)
    if not set(bars)-{'IDR=X','DX-Y.NYB'}: return out
    return analyze(out,bars,get,now)

PHYS='https://harga-emas.org/'
MONTHS='jan feb mar apr mei jun jul agu sep okt nov des'.split()
def indo(s):
    d,m,y=s.split();return dt.date(int(y),MONTHS.index(m.lower()[:3])+1,int(d))
def clean(s): return ' '.join(html.unescape(re.sub('<[^>]+>',' ',re.sub('<script.*?</script>','',s,flags=re.S))).split())
def physical(page,now):
    s=clean(page); a=re.search(r'Pada (\d+ \w+ \d{4}), (\d+)\.(\d+) WIB',s)
    b=re.search(r'Update harga LM Antam: (\d+ \w+ \d{4}) pukul (\d+)\.(\d+)',s)
    def clock(x):return dt.datetime.combine(indo(x[1]),dt.time(int(x[2]),int(x[3])),WIB)
    spot,local=clock(a),clock(b)
    data=dict(source=PHYS,spot_asof=stamp(spot),antam_asof=stamp(local),alerts=[],status='Stale or mismatched Antam and spot dates; spreads withheld')
    if local.date()!=spot.date() or not 0<=(now-spot).total_seconds()<7200 or not 0<=(now-local).total_seconds()<86400:return data
    def money(x):return int(x.replace('.',''))
    world=money(re.search(r'IDR \(Spot Dunia\).*?Rp([\d.]+) \([^)]*\) / gr',s)[1])
    ask=money(re.search(r'Satuan Antam Pegadaian.*? 1 ([\d.]+) [\d.]+ 0\.5 ',s)[1]);bid=money(re.search(r'Harga pembelian kembali: Rp([\d.]+)',s)[1])
    if not 0<bid<=ask or not .6<ask/world<2: raise ValueError('physical price validation')
    data.update(status='Same-day secondary quotes; times differ, not executable',antam_idr_g=ask,buyback_idr_g=bid,spot_idr_g=world,spread_pct=round(100*(1-bid/ask),2),premium_pct=round(100*(ask/world-1),2));return data

def flow(get,now):
    locs=re.findall(r'<loc>(https://pasardana.id/news/\d+/\d+/\d+/analis-market-[\w-]+)</loc>',get('https://pasardana.id/sitemap.xml',7200,raw=True))
    byday=defaultdict(list); reports=[]
    for url in locs:byday[url.split('/analis')[0]].append(url)
    for day in sorted(byday,key=lambda x:tuple(map(int,x.split('/')[-3:])),reverse=True)[:3]:
        for url in byday[day][:2]:
            try:
                text=clean(get(url,86400,raw=True)); match=re.search(r'transaksi tanggal (\d+ \w+ \d{4}).{0,900}?Pembelian bersih asing terbesar tercatat pada saham ([A-Z, ]+dan [A-Z]+), sedangkan penjualan bersih asing terbesar terjadi pada saham ([A-Z, ]+dan [A-Z]+)',text)
                if not match:continue
                d=indo(match[1]); names=lambda x:re.findall(r'\b[A-Z]{4}\b',x)
                if 0<=(session('IDX',now)-d).days<=6 and str(d) not in [x['session'] for x in reports]:
                    reports.append(dict(session=str(d),buyers=names(match[2]),sellers=names(match[3]),source=url));break
            except Exception:continue
    if not reports:raise ValueError('no dated foreign flow reports')
    counts=Counter(s for x in reports for s in x['buyers']);sold={s for x in reports for s in x['sellers']}
    return dict(reports=reports,repeated_buyers=[k for k,v in counts.items() if v>=2 and k not in sold],status=f"Partial: top foreign buys/sells through {max(x['session'] for x in reports)} only; no full IDX net volumes or confirmed accumulation")

def central(get,now):
    root='https://www.gold.org/goldhub/gold-focus'
    page=get(root,14400,raw=True)
    url='https://www.gold.org'+re.search(r'href="(/goldhub/gold-focus/\d{4}/\d{2}/central-bank-[\w-]+)"',page)[1]
    article=get(url,86400,raw=True);date=dt.datetime.fromisoformat(re.search(r'"datePublished":\s*"([^"]+)',article)[1])
    if not 0<=(now-date).days<60:raise ValueError('old WGC report')
    return dict(source=url,asof=stamp(date),report=clean(page.split(url[len('https://www.gold.org'):])[-1].split('</a>')[0].split('>',1)[1])[:220])

def rates(get,now):
    url='https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml?data=daily_treasury_real_yield_curve&field_tdr_date_value='+str(now.year)
    root=ET.fromstring(get(url,7200,raw=True));rows=[]
    for p in root.findall('.//{*}properties'):
        day=dt.date.fromisoformat(p.findtext('{*}NEW_DATE')[:10]);v=p.findtext('{*}TC_10YEAR')
        if day<=session('US',now) and v: rows.append((day,float(v)))
    rows.sort()
    if (session('US',now)-rows[-1][0]).days>3:raise ValueError('old yield')
    return dict(source=url,session=str(rows[-1][0]),real10_pct=rows[-1][1],change5_bp=round((rows[-1][1]-rows[-6][1])*100))

TV='https://scanner.tradingview.com/'
def facts(get,now,region):
    names=['IDX:'+x for x in IDX] if region=='indonesia' else ['NASDAQ:'+x for x in NAS]+['NYSE:'+x.replace('-','.') for x in NYSE]
    fields='close price_earnings_ttm earnings_per_share_diluted_ttm earnings_per_share_diluted_yoy_growth_ttm return_on_equity_fq dividends_yield_current sector time earnings_release_date earnings_release_next_date fiscal_period_end_fq debt_to_equity_fq'.split()
    url=TV+region+'/scan';out={}
    for row in get(url,1800,dict(symbols=dict(tickers=names),columns=fields))['data']:
        if row['s'] not in names:continue
        s=row['s'].split(':')[1].replace('.','-');m=MARKET[s];d=session(m,now)
        a=dict(zip('close pe eps growth roe yield_pct sector time release next period leverage'.split(),row['d']))
        if not a['period'] or not a['time'] or ts(a['time']).astimezone(zone(m)).date()!=d:continue
        if not 0<=(d-ts(a['period']).date()).days<=180:continue
        if a['release'] and ts(a['release'])>now:continue
        a.update(source=url,session=str(d));out[s]=a
    return out

def insider(get,s,now):
    url=f'https://api.nasdaq.com/api/company/{s}/insider-trades?limit=10'
    rows=get(url,14400)['data']['transactionTable']['table']['rows']; trades=[]
    for row in rows or []:
        d=dt.datetime.strptime(row['lastDate'],'%m/%d/%Y').date()
        if 0<=(session('US',now)-d).days<=30:trades.append([str(d),row['transactionType'],row['sharesTraded']])
    return dict(source=url,transactions=trades)

FAPI='https://fapi.binance.com/'
def funding(get,now):
    url=FAPI+'fapi/v1/premiumIndex';data={}
    rows=get(url,180)
    if isinstance(get,Fetch): now=dt.datetime.now(WIB)
    for row in rows:
        s=row['symbol'][:-4];t=ts(row['time']/1000)
        if row['symbol'].endswith('USDT') and s in COINS and 0<=(now-t).total_seconds()<900:
            data[s]=dict(source=url,asof=stamp(t),last_funding_pct=float(row['lastFundingRate'])*100)
    return data

def deriv(get,s,now):
    url=FAPI+f'futures/data/openInterestHist?symbol={s}USDT&period=1h&limit=25'
    a=get(url,600);t=ts(a[-1]['timestamp']/1000)
    if not 0<=(now-t).total_seconds()<5400 or (t-ts(a[0]['timestamp']/1000))!=DAY:raise ValueError('OI window')
    def change(k):return float(a[-1][k])/float(a[0][k])
    oi=change('sumOpenInterest');price=change('sumOpenInterestValue')/oi
    return dict(source=url,asof=stamp(t),oi24_pct=round(100*(oi-1),2),implied_price24_pct=round(100*(price-1),2),divergence=(oi-1)*(price-1)<0)

def futures(get,s,now):
    url=FAPI+f'fapi/v1/klines?symbol={s}USDT&interval=1d&limit=3';d=session('Crypto',now)
    a=next(x for x in get(url) if ts(x[0]/1000).date()==d and ts(x[6]/1000)<now)
    return dict(source=url,session=str(d),close=float(a[4]),volume=float(a[5]))

def liquidations(get,s,now):
    url=f'https://www.okx.com/api/v5/public/liquidation-orders?instType=SWAP&uly={s}-USDT&state=filled'
    a=[(ts(int(x['ts'])/1000),x['posSide']) for b in get(url,300)['data'] if b['instId']==s+'-USDT-SWAP' for x in b['details'] if 0<=(now-ts(int(x['ts'])/1000)).total_seconds()<86400]
    return dict(source=url,latest=stamp(max(a)[0]) if a else None,sample24h=Counter(k for _,k in a))

def observed(t,now,limit):
    if not 0<=(now-t).total_seconds()<limit:raise ValueError('stale or future observation')
    return t

def rsi(prices):
    diffs=[b-a for a,b in zip(prices[-15:],prices[-14:])];total=sum(map(abs,diffs))
    return round(100*sum(max(0,z) for z in diffs)/total,2) if total else 50

def unlocks(get,now):
    url='https://api.coinmarketcap.com/data-api/v3/token-unlock/listing?start=1&limit=100';j=get(url,900)
    t=dt.datetime.fromisoformat(j['status']['timestamp'].replace('Z','+00:00'))
    observed(t,dt.datetime.now(WIB) if isinstance(get,Fetch) else now,3600)
    data=[]
    for x in j['data']['tokenUnlockList']:
        a=x.get('nextUnlocked') or {};u=ts(a.get('date',0)/1000)
        if max(now,t)<u<now+DAY*7:data.append(dict(symbol=x['symbol'],slug=x['slug'],date=stamp(u),amount=a['tokenAmount']))
    return dict(source=url,asof=stamp(t),upcoming=data)

def ret(a,n=20):return 100*(a[-1][1]/a[-1-n][1]-1)
def relative(rows,bars,b):
    if b not in bars:return None
    a=bars[b][0]
    if any(a[i][0]!=rows[i][0] for i in (-1,-21)):return None
    return round(ret(rows)-ret(a),2)

def rank(s,bars,x,now):
    rows,source,events=bars[s];m=MARKET[s];d,p,v=rows[-1];prior=rows[-21:-1];c=[r[1] for r in prior]
    high=max(c);low=min(c);avg=median(z for _,_,z in prior);rv=v/avg if avg else 0
    adv=median(z*q for _,q,z in prior)*(100 if m=='Gold' else 1);liq={'IDX':1e10,'Crypto':1e7,'Gold':1e7}.get(m,5e7)
    move=ret(rows);vol=pstdev([b/a-1 for a,b in zip(c,c[1:]+[p])]);trend=p>mean(c)
    f=x.get('facts',{}).get(s,{});crypto=m=='Crypto';stock=m in ('IDX','US');gold=m=='Gold'
    benchmark='BTC' if crypto else 'SPY' if m in ('US','ETF') else None
    rel=relative(rows,bars,benchmark); theme=THEME.get(s) or f.get('sector') or m
    eps=f.get('eps') or 0;growth=f.get('growth');roe=f.get('roe');pe=f.get('pe');y=f.get('yield_pct') or 0
    quality=eps>0 and (roe or 0)>=12;value=eps>0 and pe and 0<pe<=(15 if m=='IDX' else 25)
    danger=(stock and (eps<0 or (roe or 0)<0 or (growth is not None and growth<-40))) or move<-25 or vol>.07
    tags=[];risk=[];facts=0;valuation=0;catalyst=0
    usd_crypto=crypto and 'coinbase.com' in source
    if crypto and 'BTC' in bars and usd_crypto!=('coinbase.com' in bars['BTC'][1]):rel=None
    if stock:
        if eps>0:facts+=7
        if quality:facts+=6;tags.append('quality')
        if eps>0 and (growth or 0)>=10:facts+=7;tags.append('EPS growth')
        if value:valuation=10;tags.append('profitable value')
        elif eps>0 and pe and 0<pe<=35:valuation=4
        if y>=4:tags.append('yield ≥4%');catalyst+=3
        if quality and rsi(c+[p])<=30:tags.append('oversold quality')
        if f.get('release') and 0<=(now-ts(f['release'])).days<=45 and (growth or 0)>0:catalyst+=5
        if f.get('next') and now<=ts(f['next'])<=now+DAY*3:risk.append('earnings near')
        if not f:risk.append('fundamentals missing')
        if events:tags.append('dividend/split recorded')
    if crypto:
        funding_rate=x.get('funding',{}).get(s,{}).get('last_funding_pct');oi=x.get('oi:'+s);perp=x.get('perp:'+s)
        if funding_rate is not None and abs(funding_rate)>.05:risk.append('extreme funding')
        if oi and oi['divergence']:tags.append('OI divergence')
        if perp and not usd_crypto and v>0:tags.append(f"perp/spot volume {perp['volume']/v:.1f}x; close basis {(perp['close']/p-1)*100:+.2f}%")
        if any(a['symbol']==s for a in x.get('unlocks',{}).get('upcoming',[])):risk.append('possible unlock; verify identity')
        if oi and perp and oi['oi24_pct']>0 and oi['implied_price24_pct']>0 and funding_rate is not None and abs(funding_rate)<.03:catalyst+=6
    if gold:
        if x.get('rates',{}).get('change5_bp',0)<0:catalyst+=5;tags.append('real yield down')
        if 'DX-Y.NYB' in bars and ret(bars['DX-Y.NYB'][0],5)<0:catalyst+=5;tags.append('USD softer')
    if danger:risk.append('distress screen')
    if rv>=1.5:tags.append('volume surge');catalyst+=5
    if p>high:tags.append('20-session closing breakout')
    if rel is not None and rel>0:tags.append('beats '+benchmark)
    if rel is not None and rel>3:catalyst+=4
    points=dict(fundamentals=facts,technicals=10*trend+7*(move>0)+8*(p>high),catalyst=min(15,catalyst),liquidity=15 if adv>=liq*3 else 10 if adv>=liq else 0,valuation=valuation,risk=max(0,10-4*(vol>.025)-6*(vol>.05)-5*len(risk)),portfolio_fit=0)
    if not stock:
        # No equity PE/EPS assumptions for a coin, fund or futures contract.
        for key,den,weight in [('technicals',25,35),('catalyst',15,25),('liquidity',15,20),('risk',10,15)]:
            points[key]=round(points[key]*weight/den)
    score=sum(points.values());t=end(m,d);expiry=t+DAY
    verified=stock and quality and growth is not None and growth>0 and not risk and score>=68 and adv>=liq and 1.5<=rv<15 and high<p<=high*1.06 and t<=now<expiry and session(m,now)==d and not events and abs(f.get('close',0)/p-1)<.005
    unit='IDR' if m=='IDX' else 'USDT' if crypto and not usd_crypto else 'USD/oz' if gold else 'USD'
    stop=min(high,p)*(1-max(.02,2*vol));target=max(high,p)+2*(max(high,p)-stop)
    case='Rising real yields or USD could reverse demand.' if gold else 'Leverage or token supply can unwind the move.' if crypto else 'Sector leadership may reverse.' if m=='ETF' else 'Earnings may disappoint; a breakout can fail.'
    idr=None
    if m=='IDX':idr=p
    elif (not crypto or usd_crypto) and 'IDR=X' in bars and bars['IDR=X'][0][-1][0]==d:idr=round(p*bars['IDR=X'][0][-1][1])
    trigger=f'Close > {high:,.6g} on ≥1.5× volume'; detail=f'{p:,.6g} {unit}'+(f' (~Rp{idr:,.0f})' if idr and m!='IDX' else '')+f' · 20 sessions {move:+.1f}% · volume {rv:.2f}×. {trigger}; invalid below {stop:,.6g}; 2R {target:,.6g}. '+case
    return dict(title=f'{s} · {theme} · {score}/100',symbol=s,market=m,theme=theme,score=score,components=points,detail=detail,source=source,asof=stamp(t),expires=stamp(expiry),qualified=bool(verified),session=str(d),currency=unit,close=p,idr=idr,change20_pct=round(move,2),relative_pp=rel,benchmark=benchmark,median_turnover=adv,liquid=adv>=liq,rsi14=rsi(c+[p]),volume_ratio=round(rv,2),tags=tags,risks=risk,trigger=trigger,invalidation=stop,target=target,opposing=case,events=events)

def select(rows):
    keep=[];themes=Counter();markets=Counter()
    for a in sorted(rows,key=lambda v:(-v['qualified'],-v['score'],v['symbol'])):
        if not a['liquid'] or a['risks'] or a['score']<48:continue
        if themes[a['theme']]>=2 or markets[a['market']]>=3:continue
        themes[a['theme']]+=1;markets[a['market']]+=1;keep.append(a)
        if len(keep)>=10:break
    return keep

def analyze(out,bars,get,now):
    errors=out['errors'];cov=out['coverage']
    jobs={'physical':lambda:physical(get(PHYS,900,raw=True),now),'indonesia':lambda:facts(get,now,'indonesia'),'america':lambda:facts(get,now,'america')}
    for f in [rates,central,flow,funding,unlocks]:jobs[f.__name__]=lambda f=f:f(get,now)
    def active(ls,n):return sorted([s for s in ls if s in bars],key=lambda s:-median(p*v for _,p,v in bars[s][0][-21:-1]))[:n]
    for s in active(COINS,7):
        jobs['oi:'+s]=lambda s=s:deriv(get,s,now)
        jobs['perp:'+s]=lambda s=s:futures(get,s,now)
        jobs['liq:'+s]=lambda s=s:liquidations(get,s,now)
    for s in active(NAS+NYSE,7): jobs['insider:'+s]=lambda s=s:insider(get,s,now)
    x=collect(jobs,errors);x['facts']={**x.pop('indonesia',{}),**x.pop('america',{})}
    for s in list(x['facts']):
        if s not in bars or not x['facts'][s]['close'] or abs(x['facts'][s]['close']/bars[s][0][-1][1]-1)>=.005:
            errors['facts:'+s]='missing bar or close mismatch';x['facts'].pop(s)
    phys=x.pop('physical',{'status':'Unavailable; no spread','alerts':[]});out['physical']=phys
    cov.update(antam=phys['status'],idx_flow=x.get('flow',{}).get('status','Unavailable; no accumulation inference'),portfolio='Holdings unknown; shortlist capped by theme and market, not personalized.',fundamentals=len(x['facts']),insiders=sum(k.startswith('insider:') for k in x),funding=len(x.get('funding',{})),open_interest=sum(k.startswith('oi:') for k in x),perpetuals=sum(k.startswith('perp:') for k in x),liquidations=sum(k.startswith('liq:') for k in x),unlocks='First 100 schedules only; ticker matches require verification' if 'unlocks' in x else 'Unavailable',actions='Yahoo recorded dividends/splits only; no rights or M&A calendar',themes='Static exposure groups; not live narrative sentiment',gaps='No audited distress, full foreign tape, full insider tape, network valuation, central bank live flows or account positions.')
    for s in ('IDR=X','DX-Y.NYB','SPY'):
        if s in bars:
            a,url,_=bars[s];x[s]=dict(session=str(a[-1][0]),source=url,close=a[-1][1],change5_pct=round(ret(a,5),2))
    ranks=collect({s:lambda s=s:rank(s,bars,x,now) for s in bars if MARKET[s]!='Macro'},errors)
    rows=sorted(ranks.values(),key=lambda a:(-a['score'],a['symbol']))
    out['global_gold']={k:x[k] for k in ('rates','central','DX-Y.NYB') if k in x}
    if 'GC=F' in ranks:
        out['global_gold']['futures']=ranks['GC=F']
        if 'SPY' in bars and bars['SPY'][0][-1][0]==bars['GC=F'][0][-1][0] and bars['SPY'][0][-6][0]==bars['GC=F'][0][-6][0]:
            out['global_gold']['safe_haven_pattern']='Gold up / SPY down over 5 sessions; cause unknown' if ret(bars['GC=F'][0],5)>0>ret(bars['SPY'][0],5) else 'No gold-up / SPY-down pattern over 5 sessions'
    groups=defaultdict(list)
    for a in rows:
        if a['market']=='IDX' and a['liquid'] and a['symbol'] in x['facts']:
            sector=x['facts'][a['symbol']].get('sector')
            if sector:groups[sector].append(a['change20_pct'])
    out['idx_rotation']=sorted([dict(sector=k,n=len(v),median20_pct=round(median(v),2)) for k,v in groups.items() if len(v)>=2],key=lambda z:-z['median20_pct'])
    out['evidence']=x;out['ranking']=rows;out['status']='partial' if rows else 'unavailable';out['items']=select(rows)
    cov['scanned']=Counter(a['market'] for a in rows);cov['liquid']=sum(a['liquid'] for a in rows)
    for a in out['items']:
        a['title']=('Confirmed close · ' if a['qualified'] else 'Watch only · ')+a['title']
        if a['qualified']:
            out['alerts'].append(dict(id=f"scan:{a['symbol']}:{a['session']}:close20",**{k:a[k] for k in ('title','detail','source','asof','expires')}))
    out['summary']=f"{len(rows)}/{out['universe']} closed histories; {cov['liquid']} liquid; {len(out['items'])} research screens. "+(f"Confirmed close triggers: {len(out['alerts'])}; check risk before acting." if out['alerts'] else 'No confirmed triggers; cash is valid.')+' '+cov['antam']+'. '+cov['idx_flow']+'.'
    return out

def main():
    with (ROOT/'.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        get=Fetch();now=dt.datetime.now(WIB);out=scan(get,now)
        out['started']=out['asof'];out['asof']=out['generated']=stamp(dt.datetime.now(WIB));out['fetch']=dict(requests=get.requests,cache_hits=get.hits)
        atomic(ROOT/'latest.json',(json.dumps(out,ensure_ascii=False,allow_nan=False,indent=2)+'\n').encode());print(out['summary'],out['fetch'])
if __name__=='__main__':main()
