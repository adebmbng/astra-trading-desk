"""Directory search and private research. No outbound request uses a raw query."""
import concurrent.futures as futures
import datetime as dt
import json, math, re, threading, time
from pathlib import Path

PATH=Path(__file__).resolve().parent/'private'/'directory.json'
_lock=threading.Lock()
_cache=(None,{},0)

def catalog():
    import directory35
    global _cache
    with _lock:
        try:
            stat=PATH.stat()
            key=(stat.st_ino,stat.st_mtime_ns)
            if key!=_cache[0]:
                index={r['s']:r for r in directory35.rows(PATH) if re.fullmatch(r'[A-Z0-9^.=-]{1,32}',r.get('s',''))}
                if index:_cache=(key,index,stat.st_mtime)
        except (OSError,KeyError,ValueError,TypeError):pass
        return _cache[1:]

def init(c):
    c.execute('CREATE TABLE IF NOT EXISTS research(s TEXT PRIMARY KEY, lists TEXT NOT NULL, thesis TEXT NOT NULL, target REAL, unit TEXT, kind TEXT)')
    c.execute('CREATE TABLE IF NOT EXISTS marks(s TEXT PRIMARY KEY, price REAL, at INTEGER, status TEXT, checked INTEGER)')

def get(c,s):
    v=c.execute('SELECT lists,thesis,target FROM research WHERE s=?',(s,)).fetchone()
    return dict(lists=json.loads(v[0]),thesis=v[1],target=v[2]) if v else dict(lists=[],thesis='',target=None)

def members(c):
    result={}
    for s,raw in c.execute('SELECT s,lists FROM research'):
        for name in json.loads(raw):result.setdefault(name,set()).add(s)
    return result

def save(c,row,v):
    names=v.get('lists');target=v.get('target');text=v.get('thesis')
    if not isinstance(text,str) or len(text)>3000 or not isinstance(names,list) or len(names)>20:raise ValueError()
    if any(not isinstance(n,str) or not 1<=len(n.strip())<=48 or not n.isprintable() for n in names):raise ValueError()
    if target is not None and (type(target) not in (float,int) or not 0<target<=1e12):raise ValueError()
    names=list(dict.fromkeys(n.strip() for n in names));s=row['s']
    c.execute('BEGIN IMMEDIATE')
    if target is not None and c.execute('SELECT count(*) FROM research WHERE target IS NOT NULL AND s<>?',(s,)).fetchone()[0]>=40:raise ValueError('Maximum 40 active research targets')
    c.execute('INSERT OR REPLACE INTO research VALUES(?,?,?,?,?,?)',(s,json.dumps(names),text,target,row['unit'],row['group']))

def screen(rows,q,membership,stale):
    word=q.get('q','').strip().casefold();selected=q.get('list','');filters={}
    for k in ['pe','rsi','turnover','growth']:
        if q.get(k,'')!='':
            filters[k]=float(q[k])
            if not math.isfinite(filters[k]):raise ValueError()
    if filters and stale:return []
    results=[]
    for row in rows:
        s=row['s']
        if selected and s not in membership.get(selected,set()):continue
        if word and word not in (s+' '+row['name']).casefold():continue
        if any(q.get(k) and q[k].casefold() not in ('all',str(row.get(k) or '').casefold()) for k in ('group','sector')):continue
        def match(k,v):
            x=row.get(k)
            if type(x) not in (int,float) or not math.isfinite(x):return False
            return 0<x<=v if k=='pe' else x>=v
        if all(match(k,v) for k,v in filters.items()):results.append(row)
    return sorted(results,key=lambda x:(x['s'].casefold()!=word,not x['s'].casefold().startswith(word),x['s']))

def search(db,q):
    index,t=catalog();stale=not 0<=time.time()-t<=36*3600
    with db() as c:lists=members(c)
    found=screen(index.values(),q,lists,stale)
    rows=found[:80]
    if stale:rows=[dict(v,price=None,growth=None,rsi=None,turnover=None,pe=None) for v in rows]
    return dict(rows=rows,total=len(found),asof=dt.datetime.fromtimestamp(t,dt.timezone.utc).isoformat() if t else None,stale=stale,lists=sorted(lists),groups=sorted({r['group'] for r in index.values()}))

def hot(db,alert=False):
    from bisect import bisect_right
    import quotes35
    index,_=catalog()
    with db() as c:
        c.execute('BEGIN IMMEDIATE')
        targets={s for s, in c.execute('SELECT s FROM research WHERE target IS NOT NULL') if s in index}
        held=[s for s, in c.execute('SELECT DISTINCT s FROM positions WHERE closed IS NULL ORDER BY s') if s in index and s not in targets]
        # Targets are capped at 40. Advance before I/O so failures cannot pin the queue.
        key='alertCursor' if alert else 'hotCursor'
        if alert:
            targets={s for s in targets if index[s]['group']=='Crypto'}
            held=[s for s in held if index[s]['group']=='Crypto']
        cursor=c.execute('SELECT v FROM prefs WHERE k=?',(key,)).fetchone()
        start=bisect_right(held,cursor[0]) if cursor else 0
        batch=(held[start:]+held[:start])[:80-len(targets)]
        if batch:c.execute('INSERT OR REPLACE INTO prefs VALUES(?,?)',(key,batch[-1]))
    def fetch(s):
        try:
            q=quotes35.quote(index[s],hot=True)
            with db() as c:c.execute('INSERT OR REPLACE INTO marks VALUES(?,?,?,?,?)',(s,q['price'],q['at'],q['status'],int(time.time())))
        except Exception:return False
        return True
    with futures.ThreadPoolExecutor(4) as pool:list(pool.map(fetch,sorted(targets)+batch))

def marks(c,now):
    return {r[0]:dict(s=r[0],price=r[1],at=r[2],status=r[3],target=r[4],group=r[5]) for r in c.execute('SELECT m.s,m.price,m.at,m.status,r.target,r.kind FROM marks m LEFT JOIN research r ON m.s=r.s WHERE m.checked BETWEEN ? AND ?',(now-360,now))}

def cross(q,book,now):
    s=q['s'];p=q.get('price');target=q.get('target');t=q.get('at')
    if not (target and p and t and q['status'] in ('Recent','Delayed') and 0<=now-t<=(300 if q.get('group')=='Crypto' else 2700)):return ''
    old=book.get(s)
    if old and old[0]>=t:return ''
    book[s]=[t,p,target]
    if old and old[2]==target and now-old[0]<=3600 and (old[1]<target<=p or old[1]>target>=p):return f'{s} crossed research target {target:g}'
    return ''
