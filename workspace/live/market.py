"""Public, read-only quotes. No accounts. Times are UTC epoch seconds."""
import datetime as dt,json,math,time,subprocess
from urllib.parse import quote
from zoneinfo import ZoneInfo
GROUPS={'IDX':['^JKSE','BBCA.JK','BBRI.JK','BMRI.JK','TLKM.JK'],'US':['^GSPC','AAPL','MSFT','NVDA'],'Gold':['GLD'],'Crypto':['BTC-USD','ETH-USD'],'FX':['IDR=X']}
SYMS={s:g for g,ss in GROUPS.items() for s in ss}
ZONES={'IDX':'Asia/Jakarta','US':'America/New_York','Gold':'America/New_York','Crypto':'UTC','FX':'UTC'}
def local(g,n):return dt.datetime.fromtimestamp(n,ZoneInfo(ZONES[g]))
def due(g,n):
    t=local(g,n);d=t.date()
    if g in ('Crypto','FX'):d-=dt.timedelta(days=1+(t.hour<1))
    elif t.hour<18:d-=dt.timedelta(days=1)
    while g!='Crypto' and d.weekday()>4:d-=dt.timedelta(days=1)
    return d.isoformat()
def active(g,n):
    t=local(g,n);h=t.hour*60+t.minute;w=t.weekday()
    if g=='Crypto':return True
    if g=='FX':return w<4 or w==4 and t.hour<22 or w==6 and t.hour>=22
    if w>4:return False
    if g=='IDX':return 540<=h<(690 if w==4 else 720) or (840 if w==4 else 810)<=h<975
    return 570<=h<960

def get(url):
    b=subprocess.check_output(['/usr/bin/curl','-q','-fsS','--max-time','8','--max-filesize','1000000','--proto','=https','-A','Mozilla/5.0',url],stderr=subprocess.DEVNULL)
    return json.loads(b)
def valid(x):return type(x) in (float,int) and math.isfinite(x) and 0<x<1e12
def ticker(s):
    d=get('https://api.exchange.coinbase.com/products/'+s+'/ticker');price=float(d['price']);at=int(dt.datetime.fromisoformat(d['time'][:19]).replace(tzinfo=dt.timezone.utc).timestamp());n=int(time.time())
    if not valid(price) or not 0<at<=n+15:raise ValueError()
    return dict(price=price,at=at,checked=n)
def yahoo(s):
    g=SYMS[s];r=get('https://query1.finance.yahoo.com/v8/finance/chart/'+quote(s)+'?interval=1d&range=3mo')['chart']['result'][0];m=r['meta'];n=int(time.time());end=due(g,n)
    if m['symbol']!=s or m['currency']!=('IDR' if g in ('IDX','FX') else 'USD'):raise ValueError()
    zone=ZoneInfo(m['exchangeTimezoneName']);q=r['indicators']['quote'][0];bars={}
    for i,t in enumerate(r['timestamp']):
        d=dt.datetime.fromtimestamp(t,zone).date();day=d.isoformat()
        if day>end or g!='Crypto' and d.weekday()>4:continue
        bar={k:q[k][i] for k in ('open','high','low','close')}
        if all(map(valid,bar.values())) and bar['low']<=min(bar['open'],bar['close'])<=max(bar['open'],bar['close'])<=bar['high']:
            bars[day]=dict(time=day,**bar)
    if len(bars)<2:raise ValueError()
    out={'bars':[bars[d] for d in sorted(bars)[-64:]],'historyChecked':n}
    if g!='Crypto':
        if not valid(m['regularMarketPrice']) or not 0<m['regularMarketTime']<=n+15:raise ValueError()
        out.update(price=m['regularMarketPrice'],at=m['regularMarketTime'],checked=n)
    return out

def quality(g,v,n):
    if not v.get('at'):return 'Missing'
    age=n-v['at'];crypto=g=='Crypto'
    if age< -15 or n-v['checked']>(35 if crypto else 420) or v.get('failed'):return 'Stale'
    if crypto:return 'Recent' if age<60 else 'Stale'
    if active(g,n):return 'Delayed' if age<=2700 else 'Stale'
    return 'Closed' if local(g,v['at']).date().isoformat()>=due(g,n) and age<360000 else 'Stale'

def view(s,v,fx,n):
    g=SYMS[s];crypto=g=='Crypto';bars=v.get('bars',[]);status=quality(g,v,n);day=bars[-1]['time'] if bars else None
    name={'^GSPC':'S&P 500','^JKSE':'IHSG','IDR=X':'USD/IDR','GLD':'GLD'}.get(s,s.split('.')[0].split('-')[0]);unit='points' if s.startswith('^') else 'IDR' if g in ('IDX','FX') else 'USD'
    x=dict(s=s,name=name,group=g,unit=unit,price=v.get('price'),at=v.get('at'),checked=v.get('checked'),status=status,day=day,bars=bars,signal='Withheld',trigger=None,invalid=None,local=None,idr=None,reason='Awaiting a current quote and completed daily bars.',source='Coinbase · daily bars via Yahoo' if crypto else 'Yahoo Finance · delay varies',url='https://www.coinbase.com/price/'+('bitcoin' if s=='BTC-USD' else 'ethereum') if crypto else 'https://finance.yahoo.com/quote/'+quote(s)+'/history/')
    if len(bars)<2:return x
    a,b=bars[-2:];x['local']=100*(b['close']/a['close']-1)
    if g in ('IDX','FX'):x['idr']=x['local']
    else:
        rates={k['time']:k['close'] for k in fx.get('bars',[])}
        if all(t['time'] in rates for t in [a,b]):x['idr']=100*(b['close']*rates[b['time']]/(a['close']*rates[a['time']])-1)
    if status in ('Stale','Missing') or day!=due(g,n) or v.get('historyFailed') or n-v.get('historyChecked',0)>1800:return x
    if s.startswith('^') or g=='FX':return dict(x,signal='Context',reason='Reference only; no paper setup.')
    if g!='IDX' and (x['idr'] is None or quality('FX',fx,n) in ('Stale','Missing')):return dict(x,reason='No reliable matched USD/IDR closes. No weekend FX carry.')
    dates=[dt.date.fromisoformat(k['time']) for k in bars[-21:]]
    if len(dates)<21 or any((j-i).days>(1 if crypto else 4) for i,j in zip(dates,dates[1:])) or abs(x['local'])>25:return dict(x,reason='Check history: gaps, short sample or unusually large move.')
    closes=[k['close'] for k in bars];trigger=max(closes[-21:-1]);invalid=min(closes[-5:]);mean=sum(closes[-20:])/20
    flag=closes[-1]>mean and .98*trigger<=closes[-1]<=trigger and invalid<v['price']<=trigger
    reason='Watch only if the last close is above its 20-close mean and within 2% below the prior 20-close high. Review a later close above that high; cancel at or below the five-close low.'
    if v['price']>trigger:reason='Quote already above the prior high. Wait for a completed close; do not chase. '+reason
    elif v['price']<=invalid:reason='Quote at or below invalidation. '+reason
    return dict(x,signal='Watch' if flag else 'Wait',reason=reason,trigger=trigger,invalid=invalid)
