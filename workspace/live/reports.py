"""Private dated reports. No agent interprets external text. No direct delivery."""
import datetime as dt,time,hashlib,fcntl,json,os,math,html
from pathlib import Path
import modules as m
import market
ROOT=Path(__file__).resolve().parent;from config import ORIGIN as URL
LABEL={'midday':'IDX midday','close':'IDX close review','prep':'US session preparation','sunday':'Week ahead','morning':'Morning briefing'}
FOCUS={'midday':('IDX','FX'),'close':('IDX','FX'),'prep':('US','Gold','FX','Crypto'),'sunday':('US','Gold','FX','Crypto','IDX')}
def date(n):return dt.datetime.fromtimestamp(n,m.WIB)
def esc(s):return html.escape(str(s),quote=True)
def source(v,label):
 u=m.link(v);return f'<a href="{esc(u)}" rel="noopener noreferrer" target="_blank">{esc(label)} ↗</a>' if u else esc(label)
def sections(state,slot):
 chunks=[];summary=[];finger=[]
 for k,title in [('intel','Calendar & markets'),('scanner','Opportunity research')]:
  v=state[k];items=v.get('items',[]) if v.get('status') in ('ok','partial') else []
  if not items:
   chunks.append(f'<h2>{title}</h2><p>No verified items available. Coverage may be incomplete.</p>');continue
  note=m.text(v.get('summary'),1050);when=date(m.stamp(v['asof']));summary.append(f"{title} ({v['status']}): {m.text(items[0]['title'],100)}")
  chunks.append(f'<h2>{title} · {esc(v["status"])}</h2><small>Snapshot {when:%d %b %H:%M} WIB</small><p>{esc(note)}</p>')
  for i,row in enumerate(items[:36]):
   name=m.text(row.get('title'),180);details=m.text(row.get('detail'),1450);src=m.link(row.get('source'))
   if not (name and details and src):continue
   finger.append((name,details));published=date(m.stamp(row['asof']))
   chunks.append('<details'+(' open' if i<2 else '')+'><summary>'+esc(name)+'</summary><p>'+esc(details)+'</p>'+source(src,'Source')+f' · {published:%d %b %Y %H:%M} WIB</details>')
 return ''.join(chunks),summary,finger

def markets(state,slot):
 now=state['now'];t=date(now);rows=[];changes=[];finger=[]
 for q in state['quotes']:
  if q['group'] not in FOCUS[slot] or q.get('status') not in ('Closed','Recent','Delayed') or not q.get('price') or not q.get('at') or not q.get('checked'):continue
  if not 0<=now-q['checked']<=420 or not -10<=now-q['at']<=345600:continue
  if slot in ('midday','close') and date(q['at']).date()!=t.date():continue
  if q['status']!='Closed' and now-q['at']>(90 if q['group']=='Crypto' else 2700):continue
  p=q['price'];bars=q['bars'];ref=bars[-1] if bars else None
  if ref and ref['time']>=market.local(q['group'],q['at']).date().isoformat():ref=bars[-2] if len(bars)>1 else None
  if slot=='sunday' and len(bars)>=6:ref=bars[-6]
  if not ref or not ref['close']:continue
  move=100*(p/ref['close']-1);s=q['s'];finger.append((s,q['at'],p));changes.append((abs(move),q['name'],move))
  rows.append(f'<article><b>{esc(q["name"])} · {p:,.2f} {esc(q.get("unit",""))} · {move:+.2f}%</b><br><small>{esc(q["status"])} · {date(q["at"]):%d %b %H:%M} WIB · vs {esc(ref["time"])} close</small><br>'+source(q['url'],q['source'])+'</article>')
 movers=' · '.join(f'{s} {v:+.2f}%' for _,s,v in sorted(changes,reverse=True)[:3]);return ''.join(rows),movers,finger

def build(slot,state,root,original=''):
 t=date(state['now']);news,summary,fp=sections(state,slot);title=LABEL[slot]
 if slot=='morning':
  if not original:return ''
  if not fp:return original
  body,sep,p=original.rpartition('\nMEDIA:');path=Path(p)
  if not sep or path.parent!=ROOT.parent/'desk/briefs' or path.suffix!='.html':return original
  data=path.read_text();page=data.replace('<details><summary>How to read this desk</summary>',news+'<details><summary>How to read this desk</summary>',1) if '<summary>How to read this desk</summary>' in data else data.replace('</section>',news+'</section>',1)
  fp.append(path.name);lines=[body]
 else:
  rows,change,prints=markets(state,slot)
  if not prints and not fp:return ''
  if slot in ('midday','close') and not prints and not any('IDX' in i[0] for i in fp):return ''
  fp+=prints;lines=[f'Trading Desk · {title} · {t:%d %b %H:%M} WIB']
  if change:lines.append(('Vs earlier daily reference closes: ' if slot=='sunday' else 'Quote vs prior close: ')+change)
  page='''<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><meta name=referrer content=no-referrer><title>Trading Desk</title><style>body{max-width:640px;background:#10171d;color:#eef4f3;font:16px/1.48 -apple-system,Arial,sans-serif;margin:auto;padding:16px;overflow-wrap:anywhere}small,p{color:#b8c7cf}h1{font-size:24px}h2{font-size:19px}summary,a{cursor:pointer;padding:11px 0;color:#81e6d0}article,details{padding:10px 0;border-bottom:1px solid #32404b}a{display:inline-block}</style>'''+f'<h1>{title}</h1><small>Generated {t:%Y-%m-%d %H:%M} WIB · Static snapshot</small><p>Quotes may be delayed. Changes use the displayed reference close, not an execution return. Research only.</p>'+(rows or '<p>No fresh quote set.</p>')+news+source(URL,'Open the live desk')+'</html>'
 if summary:lines.extend(summary);lines.append('Partial sources possible; check event dates and verification in the attachment. Research, not triggers.')
 digest=hashlib.sha256(json.dumps(fp,sort_keys=True).encode()).hexdigest();root.mkdir(mode=0o700,parents=True,exist_ok=True)
 with (root/'.lock').open('a') as f:
  fcntl.flock(f,fcntl.LOCK_EX);marker=root/('last-'+slot+'.json');prior=json.loads(marker.read_text()) if marker.exists() else {}
  if prior.get('day')==str(t.date()) or prior.get('digest')==digest:return ''
  dest=root/f'Desk-{slot}-{t:%Y-%m-%d-%H%M%S}-WIB.html'
  with dest.open('x') as out:out.write(page)
  if dest.read_text()!=page:raise ValueError('Attachment failed validation')
  tmp=marker.with_suffix('.tmp');tmp.write_text(json.dumps(dict(day=str(t.date()),digest=digest,file=dest.name,sha256=hashlib.sha256(page.encode()).hexdigest())));tmp.replace(marker)
 return '\n'.join(lines+['MEDIA:'+str(dest.resolve())])
