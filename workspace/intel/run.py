"""Standalone public market monitor. Nothing sent or scheduled."""
import concurrent.futures as cf
from datetime import datetime, timedelta as D, timezone
from zoneinfo import ZoneInfo
from pathlib import Path
import subprocess, re, json, math, os, tempfile, time, statistics, fcntl
from email.utils import parsedate_to_datetime
from xml.etree import ElementTree as ET
from html import unescape

ROOT=Path(__file__).resolve().parent
WIB=ZoneInfo('Asia/Jakarta')
NY=ZoneInfo('America/New_York')
UTC=timezone.utc

def iso(t): return t.astimezone(WIB).isoformat(timespec='seconds')
def fresh(t,now,hours): return D(0)<=now-t<D(hours=hours)
def epoch(n): return datetime.fromtimestamp(float(n),WIB)
def session(t):
    if t.weekday()==6: return 'Sunday outlook','Plan the week around the next releases; recheck weekend gaps on Monday.'
    if t.weekday()==5: return 'Weekend','Treat equity closes as context; check crypto leverage separately.'
    if t.hour<11: return 'Morning','Compare the rupiah with overnight US risk before the IDX session.'
    if t.hour<16: return 'Midday','Check whether rupiah pressure challenges the opening move; daily bars exclude intraday trading.'
    if t.hour<18: return 'IDX close','Compare the dated Jakarta close with FX; watch for delayed closing prints.'
    return 'US prep','Review yields and scheduled releases before taking US gap risk.'

FEEDS=[]
REQUIRED=set()
def build(data,now):
    items=[]; alerts=[]; errors=[]
    def add(key,title,fact,view,src,t,hours,**extras):
        if not fresh(t,now,hours) or not src.startswith('https://'): return
        items.append(dict(category=key,title=title,detail=fact+' Read: '+view,fact=fact,interpretation=view,source=src,asof=iso(t),valid_until=iso(t+D(hours=hours)),**extras))
    for name,fn in FEEDS:
        try: fn(data,now,add,alerts)
        except Exception as e: errors.append(name+': '+type(e).__name__)
    missing=sorted(REQUIRED-{x['category'] for x in items})
    status='unavailable' if not items else 'partial' if missing or errors else 'ok'
    label,note=session(now)
    upcoming=sorted((x for x in items if 'event_at' in x),key=lambda x:x['event_at'])
    first=next((x['title']+'. ' for x in items if x['category']=='regime'),'')
    if upcoming: first+=upcoming[0]['title']+'. '
    return dict(asof=iso(now),session=label,status=status,summary=label+' — '+(first+note if items else 'No fresh evidence; signals withheld.'),items=items,alerts=alerts,missing=missing,errors=errors)

# Key -> URL, fetched timestamp, response text in the working data map.
MACRO={
 'tic':('united-states/net-long-term-tic-flows','Net Long-term TIC Flows','US long-term TIC flows',None,'Lagged cross-border securities flows, not exclusively institutional or real time.'),
 'bi':('indonesia/interest-rate','Interest Rate Decision','BI rate',None,'A higher rate may support IDR but pressure borrowers.'),
 'fed':('united-states/interest-rate','Fed Interest Rate Decision','Fed upper bound','Federal Funds Rate','Higher US rates can weigh on growth stocks and IDR.'),
 'jobs':('united-states/non-farm-payrolls','Non Farm Payrolls','US payroll change','Non-Farm Employment Change','A downside surprise could lower yields but raise growth concerns.'),
 'cpi':('united-states/inflation-cpi','Inflation Rate YoY','US CPI YoY','CPI y/y','An upside surprise could pressure long-duration assets.'),
 'idcpi':('indonesia/inflation-cpi','Inflation Rate YoY','Indonesia CPI YoY',None,'High inflation could limit BI easing.')}
FF='https://nfs.faireconomy.media/ff_calendar_thisweek.json'
TE='https://tradingeconomics.com/'
def gmt(day,clock):
    return datetime.strptime(day+' '+clock,'%Y-%m-%d %I:%M %p').replace(tzinfo=UTC).astimezone(WIB)

def alert(key,t,now,urls):
    if not (now<t<=now+D(hours=12) and urls==[TE+MACRO[key][0],FF] and MACRO[key][3]): return None
    title=MACRO[key][2]+' • '+t.strftime('%d %b %H:%M WIB')
    return dict(id=key+'-'+str(int(t.timestamp())),title=title,detail='Trading Economics + Forex Factory agree on timing. Review event exposure before release. '+MACRO[key][4],source=urls[0],sources=urls,asof=iso(now),expires=iso(t))

def clean(x): return ' '.join(unescape(re.sub('<[^>]*>',' ',x)).split())
def calendar(key,data,now,add,alerts):
    url,fetch,body=data[key]
    _,event,label,match,view=MACRO[key]
    table=body.split('id="calendar">')[1].split('</table>')[0]
    if 'GMT' not in clean(table): return
    rows=[]
    for row in re.findall('(?is)<tr.*?</tr>',table):
        c=[clean(x) for x in re.findall('(?is)<td.*?>(.*?)</td>',row)]
        if len(c)==8 and c[2]==event:
            rows.append((gmt(*c[:2]),c[4],c[5]))
    prior=[x for x in rows if x[0]<=now]
    if prior:
        t,v,prev=max(prior)
        if re.fullmatch(r'[$]?[+-]?[0-9,.]+[%KMB]?',v):
            add(key,label+' • '+v,f'{t:%d %b %Y} release: {v}'+(f' vs {prev} prior' if prev else '')+'. Trading Economics; single-source actual.',view,url,t,24*(60 if key=='fed' else 42))
    for t,v,_ in sorted(rows):
        if v or not now<t<=now+D(days=70): continue
        sources=[url]
        if match and 'ff' in data and fresh(fetch,now,0.5) and fresh(data['ff'][1],now,0.5):
            for x in json.loads(data['ff'][2]):
                if x['country']=='USD' and x['title']==match and datetime.fromisoformat(x['date'])==t:
                    sources.append(FF);break
        confirmed=len(sources)==2
        note='Trading Economics; '+('time corroborated by Forex Factory.' if confirmed else 'single source, uncorroborated; no alert.')
        stamp=t.strftime('%d %b %Y %H:%M WIB')
        add(key+'_next',label+' • '+stamp,'Scheduled '+stamp+'. '+note,view,url,fetch,min(2,(t-fetch).total_seconds()/3600),event_at=iso(t),corroborated=confirmed,sources=sources)
        a=alert(key,t,now,sources)
        if a: alerts.append(a)
        break

SECTORS='XLC XLY XLP XLE XLF XLV XLI XLB XLRE XLK XLU'.split()
SYMS=SECTORS+' SPY GLD ^TNX ^VIX DX-Y.NYB IDR=X ^JKSE'.split()

def bars(sym,raw,now,fetched=None):
    if not raw: return {}
    j=json.loads(raw)['chart']['result'][0]
    if j['meta']['symbol']!=sym: return {}
    fx=sym=='IDR=X'; idx=sym=='^JKSE'
    tz=WIB if idx else UTC if fx else NY
    out={}
    for n,x in zip(j['timestamp'],j['indicators']['quote'][0]['close']):
        dt=epoch(n).astimezone(tz)
        if x is None or x<=0 or not math.isfinite(x) or dt.weekday()>4: continue
        end=dt.replace(hour=0,minute=0,second=0)+D(hours=24 if fx else 17)
        if end<=min(now,fetched or now): out[dt.date()]=(x,end.astimezone(WIB))
    if not out or not fresh(out[max(out)][1],now,100): return {}
    return out

def corr(a,b):
    def center(x):
        m=statistics.mean(x);return [v-m for v in x]
    x,y=center(a),center(b)
    return sum(u*v for u,v in zip(x,y))/math.sqrt(sum(u*u for u in x)*sum(v*v for v in y))

def market(data,now,add,alerts):
    q={}
    for s in SYMS:
        if s not in data: continue
        try: q[s]=bars(s,data[s][2],now,data[s][1])
        except (ValueError,KeyError,IndexError,TypeError): continue
    for s,key,label,unit,view in [
        ('^TNX','yield','US 10Y yield','%','Rising yields increase the discount rate for long-duration stocks.'),
        ('^VIX','volatility','VIX','','Higher implied volatility means costlier index protection.'),
        ('DX-Y.NYB','dollar','Dollar index','','A firm dollar can tighten offshore funding.'),
        ('IDR=X','idr','USD/IDR',' IDR','An increase means a weaker rupiah and costlier imports.'),
        ('^JKSE','idx','Jakarta Composite','','Use the local close rather than US sectors to judge IDX direction.')]:
        z=q.get(s,{})
        if len(z)<2: continue
        a,b=sorted(z)[-2:];x,t=z[b];y=z[a][0]
        change=f'{(x-y)*100:+.1f} bp' if unit=='%' else f'{(x/y-1)*100:+.2f}%'
        add(key,f'{label} • {x:,.3f}{unit}',f'{b} daily bar, {change} vs {a}.',view,data[s][0],t,100)
    spy=q.get('SPY',{})
    if len(spy)<21: return
    d=sorted(spy); b=d[-1];x,t=spy[b];url=data['SPY'][0]
    avg=statistics.mean(spy[k][0] for k in d[-20:]);vix=q.get('^VIX',{}).get(b)
    if vix:
        v=vix[0]; state='risk-on' if x>avg and v<20 else 'risk-off' if x<avg and v>=20 else 'mixed'
        add('regime','US regime • '+state,f'{b}: SPY {x:.2f} vs 20-close mean {avg:.2f}; VIX {v:.2f}.','Trend and a VIX threshold of 20 define this heuristic, not a forecast.',url,t,100,sources=[url,data['^VIX'][0]])
    if all(all(k in q.get(s,{}) for k in d[-6:]) for s in SECTORS):
        move={s:100*(q[s][b][0]/q[s][d[-6]][0]-1) for s in SECTORS}
        lead=max(move,key=move.get);lag=min(move,key=move.get);n=sum(v>0 for v in move.values())
        add('breadth',f'US sector rotation • {lead} / {lag}',f'{d[-6]} to {b}: {lead} {move[lead]:+.2f}%, {lag} {move[lag]:+.2f}%; {n}/11 sector ETFs rose.',('Majority participation.' if n>=6 else 'Limited participation.')+' Sector proxy, not stock-level breadth.',data[lead][0],t,100,sources=[data[s][0] for s in SECTORS])
    if all(k in q.get('GLD',{}) for k in d[-21:]):
        def changes(z): return [z[j][0]/z[i][0]-1 for i,j in zip(d[-21:-1],d[-20:])]
        rho=corr(changes(spy),changes(q['GLD']))
        add('correlation','Equities / gold',f'SPY–GLD daily return correlation {rho:+.2f}, 20 matched sessions through {b}.','Positive co-movement can weaken diversification.' if rho>0 else 'Recent offset is not a guaranteed hedge.',url,t,100,sources=[url,data['GLD'][0]])

def euro_week(label):
    return datetime.strptime(label+'-7','%G-W%V-%u').replace(tzinfo=ZoneInfo('Europe/Paris'))

def other(k,data,now,add,alerts):
    url,fetch,body=data[k]
    if k=='ecb':
        import csv
        a,b=sorted(csv.DictReader(body.splitlines()),key=lambda x:x['TIME_PERIOD'])
        t=euro_week(b['TIME_PERIOD'])
        if t-euro_week(a['TIME_PERIOD'])!=D(days=7) or not all(x['UNIT']=='EUR' and x['UNIT_MULT']=='6' and x['OBS_STATUS']=='A' for x in (a,b)):return
        x,y=int(a['OBS_VALUE']),int(b['OBS_VALUE'])
        add(k,'Euro liquidity • Eurosystem assets',f"{b['TIME_PERIOD']}: €{y:,} million, {y-x:+,} million WoW.",'Compare with the Fed to assess whether balance sheets are moving together. Not a global aggregate.',url,t,24*15)
        return
    if k=='news':
        stories=[]
        for item in ET.fromstring(body).findall('./channel/item'):
            title=clean(item.findtext('title'));link=item.findtext('link')
            t=parsedate_to_datetime(item.findtext('pubDate')).astimezone(WIB)
            if re.search(r'\b(sanctions?|oil|tariffs?|ceasefires?|Ukraine|Russia|China|Iran|Gaza|Israel|trade war|shipping|strait|NATO)\b',title,re.I) and fresh(t,now,30): stories.append((t,title,link))
        for t,title,link in sorted(stories,reverse=True)[:2]:
            add(k,'Geopolitics • BBC',title,'Watch energy, shipping and safe-haven pricing for confirmation; headline only.',link,t,30)
        return
    if k=='h41':
        text=clean(body)
        m=re.search(r'Eliminations from consolidation Wednesday (\w+ \d+, \d{4}).{0,3500}?Total assets \(0\) ([\d,]+) ([+-]) ([\d,]+)',text)
        date,total,sign,delta=m.groups(); t=datetime.strptime(date,'%b %d, %Y').replace(tzinfo=NY)
        add(k,'USD liquidity • Fed assets',f'H.4.1 {date}: ${total} million, {sign}${delta} million WoW.','Balance-sheet expansion may ease dollar conditions; not a global money-supply measure.',url,t,24*12)
        return
    j=json.loads(body)
    if k=='fg':
        x=j['data'][0]; t=epoch(x['timestamp'])
        add(k,'Crypto sentiment',f"Fear & Greed {int(x['value'])}/100 • {x['value_classification']}.",'Extreme sentiment is not a reversal signal by itself.',url,t,36)
    if k in ('oi','funding','okoi','okfunding'):
        ok=k.startswith('ok');base=k[2:] if ok else k
        if ok: j=j['data'][0]
        if (j.get('instId') if ok else j.get('symbol'))!=('BTC-USDT-SWAP' if ok else 'BTCUSDT'): return
        t=epoch(float(j['ts' if ok else 'time'])/1000)
        venue='OKX' if ok else 'Binance'
        if base=='oi':
            v=float(j['oiCcy' if ok else 'openInterest'])
            if math.isfinite(v) and v>0: add(base,venue+' • BTC perpetual OI',f'{v:,.1f} BTC outstanding.','Open contracts measure exposure, not net direction.',url,t,0.25)
        else:
            v=float(j['fundingRate' if ok else 'lastFundingRate'])
            if math.isfinite(v): add(base,venue+' • BTC perpetual funding',('Indicative' if ok else 'Latest quoted')+f' rate {v:+.5%}.','Positive rates cost longs; negative rates cost shorts.',url,t,0.25)
    if k=='liq':
        x,y=j[-1],j[-8];t=epoch(x['date'])
        if t-epoch(y['date'])!=D(days=7): return
        a,b=[z['totalCirculatingUSD']['peggedUSD'] for z in (x,y)]
        add(k,'Global stablecoin liquidity',f'USD-pegged supply ${a/1e9:.2f}bn, {a/b-1:+.2%} in 7 days.','Supply growth can expand crypto buying capacity; it is not realized inflow.',url,t,56)
    if k=='cot':
        def date(x): return datetime.fromisoformat(x['report_date_as_yyyy_mm_dd']).replace(tzinfo=NY)
        def net(x): return int(x['asset_mgr_positions_long'])-int(x['asset_mgr_positions_short'])
        a,b=j;t=date(a)
        if not all(x['cftc_contract_market_code']=='13874A' for x in j) or t-date(b)!=D(days=7): return
        add(k,'Institutional flow proxy • CFTC',f'{t:%d %b}: E-mini S&P 500 asset managers net {net(a):+,} contracts, {net(a)-net(b):+,} WoW.','Lagged change in futures positioning, not cash fund flows or a directional call.',url,t,24*12)
    if k.startswith('sec'):
        z=j['filings']['recent']
        for i,form in enumerate(z['form']):
            if form!='8-K': continue
            t=datetime.fromisoformat(z['acceptanceDateTime'][i].replace('Z','+00:00'))
            codes=z['items'][i].split(',');labels={'1.01':'material agreement','2.01':'asset transaction','2.02':'results','2.05':'exit costs','2.06':'impairment','5.02':'leadership or compensation','7.01':'Reg FD','8.01':'other events'}
            topics=', '.join(labels[c] for c in codes if c in labels)
            if not topics: continue
            acc=z['accessionNumber'][i];link=f"https://www.sec.gov/Archives/edgar/data/{int(j['cik'])}/{acc.replace('-','')}/{acc}-index.htm"
            add('filing',j['name']+' • 8-K','SEC items '+', '.join(codes)+': '+topics+'.','Read the filing for scope and financial impact; the form alone does not indicate direction.',link,t,24*10)
            break
    if k.startswith(('earn','div')):
        earn=k.startswith('earn');z=j['data'] if earn else j['data']['calendar']
        day=datetime.strptime(z['asOf'],'%a, %b %d, %Y').replace(tzinfo=NY)
        if day.date().isoformat()!=url[-10:] or day<=now: return
        rows=z['rows'] or []
        if not earn: rows=[x for x in rows if datetime.strptime(x['dividend_Ex_Date'],'%m/%d/%Y').date()==day.date()]
        if not rows:return
        names=', '.join(x['symbol'] for x in rows[:5]);title='Estimated earnings' if earn else 'Ex-dividend'
        add('earn' if earn else 'div',title+f' • {day:%d %b} US',names+'. Nasdaq calendar; single source, uncorroborated. US date only.','Confirm timing with issuers before assessing gap risk.' if earn else 'Check entitlement and expected mechanical price adjustments.',url,fetch,min(4,(day-fetch).total_seconds()/3600),corroborated=False,event_date_us=str(day.date()))

URLS={
 'ecb':'https://data-api.ecb.europa.eu/service/data/ILM/W.U2.C.T000000.Z5.Z01?format=csvdata&lastNObservations=2',
 'ff':FF,'h41':'https://www.federalreserve.gov/releases/h41/current/',
 'news':'https://feeds.bbci.co.uk/news/world/rss.xml',
 'fg':'https://api.alternative.me/fng/','liq':'https://stablecoins.llama.fi/stablecoincharts/all',
 'cot':'https://publicreporting.cftc.gov/resource/gpe5-46if.json?cftc_contract_market_code=13874A&$order=report_date_as_yyyy_mm_dd%20DESC&$limit=2',
 'funding':'https://fapi.binance.com/fapi/v1/premiumIndex?symbol=BTCUSDT',
 'oi':'https://fapi.binance.com/fapi/v1/openInterest?symbol=BTCUSDT',
 'okfunding':'https://www.okx.com/api/v5/public/funding-rate?instId=BTC-USDT-SWAP',
 'okoi':'https://www.okx.com/api/v5/public/open-interest?instId=BTC-USDT-SWAP'}
URLS.update({k:TE+x[0] for k,x in MACRO.items()})
URLS.update({s:'https://query1.finance.yahoo.com/v8/finance/chart/'+s.replace('^','%5E')+'?range=3mo&interval=1d' for s in SYMS})
CIKS=['320193','789019','1045810','1318605','1018724','1652044','1326801','1341439']
for i,cik in enumerate(CIKS): URLS['sec'+str(i)]=f'https://data.sec.gov/submissions/CIK{int(cik):010d}.json'


REQUIRED=set(MACRO)|{k+'_next' for k in MACRO}|set('idx idr dollar volatility yield regime breadth correlation news liq h41 ecb cot fg funding oi earn div'.split())
FEEDS=[('market',market)]
for k in list(URLS)+[x+str(i) for x in ['div','earn'] for i in range(3)]:
    if k not in SYMS and k!='ff':
        FEEDS.append((k,lambda data,now,add,alerts,k=k: (calendar if k in MACRO else other)(k,data,now,add,alerts) if k in data else None))

def atomic(path,text):
    with tempfile.NamedTemporaryFile('w',dir=path.parent,delete=False,encoding='utf-8') as f:
        f.write(text);f.flush();os.fsync(f.fileno())
    os.replace(f.name,path)

CACHE=ROOT/'.cache'
def timeout(k): return 16 if k.startswith(('earn','div')) else 8

def fetch(pair):
    k,url=pair
    ttl=120 if k in ('oi','funding','okoi','okfunding') else 600 if k in MACRO or k in ('ff','news') else 1800
    file=CACHE/k
    now=datetime.now(WIB)
    try:
        old=json.loads(file.read_text());t=epoch(old['time'])
        if old['url']==url and fresh(t,now,ttl/3600):return k,(old['source'],t,old['body'])
    except (ValueError,OSError,KeyError,TypeError): pass
    if k.startswith('sec'): time.sleep(int(k[3:])*0.22)
    for src in ([url,url.replace('query1.','query2.')] if k in SYMS else [url]):
        try:
            b=subprocess.run(['curl','-q','--proto','=https','-fsSL','--max-redirs','3','--max-filesize','5000000','--connect-timeout','3','--max-time',str(timeout(k)),'-A','Mozilla/5.0' if not k.startswith('sec') else 'TradingDesk personal research','--',src],capture_output=True,timeout=timeout(k)+2,check=True).stdout.decode('utf-8-sig')
            if k in MACRO:
                if 'id="calendar"' not in b: continue
            elif k=='ecb':
                if 'OBS_VALUE' not in b:continue
            elif k=='h41':
                if 'Total assets' not in b:continue
            elif k=='news': ET.fromstring(b)
            elif not json.loads(b):continue
        except (subprocess.SubprocessError,ValueError,ET.ParseError):continue
        t=datetime.now(WIB)
        atomic(file,json.dumps(dict(url=url,source=src,time=t.timestamp(),body=b)))
        return k,(src,t,b)
    return k,None

def main():
    CACHE.mkdir(exist_ok=True)
    lock=(CACHE/'lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX)
    urls=URLS.copy();day=datetime.now(NY).date()
    for i in range(3):
        day+=D(days=1)
        while day.weekday()>4: day+=D(days=1)
        for name in ('earnings','dividends'):
            urls[('earn' if name=='earnings' else 'div')+str(i)]=f'https://api.nasdaq.com/api/calendar/{name}?date={day}'
    with cf.ThreadPoolExecutor(14) as pool:
        data={k:v for k,v in pool.map(fetch,urls.items()) if v}
    out=build(data,datetime.now(WIB));out['unreachable']=sorted(set(urls)-set(data))
    if out['unreachable'] and out['status']=='ok':out['status']='partial'
    atomic(ROOT/'latest.json',json.dumps(out,ensure_ascii=False,indent=2,allow_nan=False))
    print(out['status'],len(out['items']),'items',len(out['alerts']),'alerts',out['missing'],out['errors'],out['unreachable'])
    lock.close()

if __name__=='__main__':main()
