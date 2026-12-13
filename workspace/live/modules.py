"""Trust boundary: no treating news/scans as agent instructions or HTML."""
from pathlib import Path
import re,json,datetime as dt,time,unicodedata,urllib.parse
from zoneinfo import ZoneInfo
ROOT=Path(__file__).resolve().parent
WIB=ZoneInfo('Asia/Jakarta')
def stamp(s):
 if not isinstance(s,str):raise ValueError()
 t=dt.datetime.fromisoformat(s.replace('Z','+00:00'))
 if t.tzinfo is None:raise ValueError()
 return t.timestamp()
def text(v,n=500):
 if not isinstance(v,str):return ''
 v=' '.join(''.join(' ' if unicodedata.category(c).startswith('C') else c for c in v).split())
 v=re.sub(r'(?i)(?:MEDIA\s*:|@(?:image|file)\s*:|::|\[SILENT\]|(?:https?|javascript|data)://?\S+|www\.\S+)',' ',v)
 return v.translate(str.maketrans({'<':'‹','>':'›','`':'′','[':'(','[':'(',']':')','{':'(','}':')','*':'·','|':'/','\\':'/'})).strip()[:n]
def link(v):
 if not isinstance(v,str) or len(v)>1400 or re.search(r'[\s<>"\'`\\\x00-\x1f]|%0[ad]',v,re.I):return ''
 try:
  u=urllib.parse.urlsplit(v);host=u.hostname or ''
  if u.scheme!='https' or u.username is not None or u.password is not None or u.port not in (None,443) or not re.fullmatch(r'(?:[A-Za-z0-9-]+\.)+[a-zA-Z]{2,}',host) or host.endswith(('.test','.invalid','.internal','.local','.localhost','.ts.net','.home','.arpa')):return ''
  return v
 except ValueError:return ''
def clean(row,now,alert=False):
 if not isinstance(row,dict) or row.get('stale') or row.get('status') in ('stale','unavailable','invalid','missing'):return None
 try:
  t=stamp(row.get('asof'));src=link(row.get('source'));title=text(row.get('title'),180);detail=text(row.get('detail'),1500)
  if not title or not detail or not src or t>now:return None
  if any(k in row and stamp(row[k])<=now for k in ('valid_until','event_at')):return None
  out=dict(title=title,detail=detail,source=src,asof=row['asof'])
  if not alert and row.get('symbol'):
   symbol=text(row.get('symbol'),32)
   if row.get('market')=='IDX' and not symbol.endswith('.JK'):symbol+='.JK'
   if row.get('market')=='Crypto' and '-' not in symbol:symbol+='-USD'
   out['symbol']=symbol
  if not alert and 'expires' in row and stamp(row['expires'])<=now and not title.startswith('Watch only'):
   out.update(title='Historical only · '+text(row.get('symbol'),40),detail='Expired screen. Review the next completed session; no current trigger.')
  if 'event_at' in row:out['event_at']=row['event_at']
  if alert:
   if row.get('corroborated') is False:return None
   if not 0<=now-t<=7200 or not now<stamp(row.get('expires')) or not text(row.get('id'),180) or row.get('verified') is False:return None
   out.update(id=text(row['id'],180),expires=row['expires'])
   for k in ('category','kind','type','symbol','ticker'):
    if text(row.get(k)):out[k]=text(row[k],50)
  return out
 except (ValueError,OverflowError,TypeError):return None
def load(key,now=None,path=None):
 if key not in ('intel','scanner'):raise ValueError(key)
 p=path or ROOT.parent/key/'latest.json';now=now or time.time();missing=dict(asof=None,items=[],alerts=[],status='unavailable',summary='No verified snapshot available.')
 try:
  if p.is_symlink() or p.stat().st_size>8_000_000:return missing
  v=json.loads(p.read_text());age=now-stamp(v.get('asof'))
  if age<0 or v.get('status') not in ('ok','partial'):return missing
  if age>5400:return dict(missing,asof=v['asof'],status='stale',summary='Refresh overdue. Results withheld.')
  rows=v.get('items',[]);items=[o for r in rows[:100] if (o:=clean(r,now))];events=[o for r in v.get('alerts',[])[:100] if (o:=clean(r,now,True))]
  caveat=('Calendar coverage may exceed verified alerts. Check source dates; Trading Economics is secondary where BLS/BI feeds are unavailable.' if key=='intel' else 'No foreign-flow inference from turnover. No physical premium inferred from GLD or mismatched spot and Antam dates.')
  if key=='scanner':
   coverage=v.get('coverage') if isinstance(v.get('coverage'),dict) else {}
   caveat+=' Physical gold (information only): '+(text(coverage.get('antam'),320) or 'unverified')+' · IDX flow: '+(text(coverage.get('idx_flow'),320) or 'unverified')
   evidence=v.get('evidence',{});funding=evidence.get('funding',{})
   def fresh(r):
    try:return 0<=now-stamp(r['asof'])<900
    except Exception:return False
   live={s:r for s,r in funding.items() if fresh(r)}
   if funding:
    caveat+=f' · Scanner funding: {len(live)} fresh of {len(funding)} sampled (15 min limit).'
    if live:caveat+=' Oldest: '+dt.datetime.fromtimestamp(min(stamp(r['asof']) for r in live.values()),WIB).strftime('%d %b %H:%M:%S WIB')+'.'
   for r in rows:
    if r.get('market')=='Crypto' and r.get('symbol') not in live:r['stale']=True
   items=[o for r in rows[:100] if (o:=clean(r,now))]
  if key=='intel':
   items.sort(key=lambda r:stamp(r['event_at']) if r.get('event_at') else float('inf'))
   gaps=[text(item,60) for item in v.get('missing',[]) if isinstance(item,str)]
   if gaps:caveat+=' Unavailable: '+', '.join(gaps[:12])+'.'
  events=[ev for ev in events if not re.search(r'antam|physical[ _-]?gold|buyback spread|logam mulia',str(ev),re.I)]
  for e in events:e.setdefault('category','breakout' if key=='scanner' else 'macro')
  complete=len(rows)==len(items)
  return dict(asof=v['asof'],items=items,alerts=events,status=v['status'] if complete else 'partial',summary=caveat+' '+(text(v.get('summary'),750) if complete else 'Expired or invalid items omitted.'))
 except (ValueError,TypeError,OSError,OverflowError,AttributeError,KeyError):return missing
