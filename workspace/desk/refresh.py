import datetime as dt, subprocess,json,math,concurrent.futures as cf
from zoneinfo import ZoneInfo
from pathlib import Path
from urllib.parse import quote
base=Path(__file__).resolve().parent
symbols={'IDX':['^JKSE','BBCA.JK','BBRI.JK','BMRI.JK','TLKM.JK'],'US':['^GSPC','AAPL','MSFT','NVDA','GLD'],'BTC':['BTC-USD','ETH-USD'],'FX':['IDR=X']}
def cut(g,now):
 t=now.astimezone(ZoneInfo({'IDX':'Asia/Jakarta','US':'America/New_York','FX':'UTC','BTC':'UTC'}[g]))
 d=t.date()-dt.timedelta(days=int(t.hour<{'IDX':18,'US':18,'FX':24,'BTC':24}[g]))
 if g in ('BTC','FX') and t.hour==0:d-=dt.timedelta(days=1)
 while g!='BTC' and d.weekday()>4:d-=dt.timedelta(days=1)
 return d
def convert(pair,fx):
 (a,x),(b,y)=pair
 if a in fx and b in fx:return 100*(y*fx[b]/(x*fx[a])-1)
def get(args):
 g,s,now=args; end=cut(g,now); out={'s':s,'g':g,'due':str(end)}
 providers=['query1','query2']+(['Coinbase'] if g=='BTC' and s in symbols['BTC'] else [])
 for host in providers:
  try:
   exchange=host=='Coinbase'
   url=('https://api.exchange.coinbase.com/products/'+s+'/candles?granularity=86400' if exchange else
        'https://'+host+'.finance.yahoo.com/v8/finance/chart/'+quote(s)+'?interval=1d&range=3mo')
   payload=json.loads(subprocess.check_output(['curl','-fsS','--max-time','15','-A','Mozilla/5.0',url]))
   if exchange:
    zone=dt.timezone.utc
    series=((row[0],row[4]) for row in payload if len(row)==6)
   else:
    r=payload['chart']['result'][0];m=r['meta']
    zone=dt.timezone.utc if g=='BTC' else ZoneInfo(m['exchangeTimezoneName'])
    if m['symbol']!=s or m['currency']!=('IDR' if g in ('IDX','FX') else 'USD'):raise ValueError('wrong instrument')
    series=zip(r['timestamp'],r['indicators']['quote'][0]['close'])
   bars={}
   for stamp,p in series:
    if g=='BTC' and (type(stamp)!=int or stamp%86400):continue
    day=dt.datetime.fromtimestamp(stamp,zone).date()
    if day<=end and (g=='BTC' or day.weekday()<5) and type(p) in (int,float) and math.isfinite(p) and p>0:
     if g=='BTC' and str(day) in bars:raise ValueError('duplicate daily candle')
     bars[str(day)]=p
   data=sorted(bars.items())[-21:];d,p=data[-1];a,x=data[-2];prices=[v for k,v in data]
   gap=any((dt.date.fromisoformat(j)-dt.date.fromisoformat(i)).days>(1 if g=='BTC' else 4) for (i,_),(j,_) in zip(data,data[1:]))
   status='Stale' if d!=str(end) else 'Check data' if gap or len(data)<21 or abs(p/x-1)>.25 else ''
   if status and host!=providers[-1]:continue
   if exchange:out.update(source=host)
   out.update(d=d,a=a,p=p,r=100*(p/x-1),status=status,line=prices[-10:],pair=data[-2:])
   if not status and g!='FX' and not s.startswith('^'):
    out.update(ma=sum(prices[-20:])/20,hi=max(prices[:-1]),lo=min(prices[-5:]))
   return out
  except Exception as e: print(s,host,str(e)[:100])
 return dict(out,status='Missing')
def main():
 now=dt.datetime.now(dt.timezone.utc)
 with cf.ThreadPoolExecutor(3) as pool:rows=list(pool.map(get,[(g,s,now) for g in symbols for s in symbols[g]]))
 fx=rows[-1]; rates=dict(fx.get('pair',[])) if not fx['status'] else {}
 for r in rows:
  if 'pair' in r:
   pair=r.pop('pair');r['idr']=r['r'] if r['g'] in ('IDX','FX') else convert(pair,rates)
  print(r['s'],r.get('d'),r.get('p'),r.get('idr'),r['status'])
 if not any('p' in r for r in rows):raise SystemExit('No prices; existing snapshot retained')
 payload=json.dumps([now.astimezone(ZoneInfo('Asia/Jakarta')).isoformat(timespec='seconds'),rows],separators=(',',':'))
 html=(base/'template.html').read_text().replace('__DATA__',payload)
 tmp=base/'next.html';tmp.write_text(html);tmp.replace(base/'desk.html')
if __name__=='__main__':main()