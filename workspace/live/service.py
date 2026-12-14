import asyncio,contextlib,hashlib,hmac,json,math,os,secrets,sqlite3,time
from pathlib import Path
from fastapi import FastAPI,Request,HTTPException
from fastapi.responses import FileResponse,PlainTextResponse
import market,modules,alerts,feeds,research,quotes35,archive
ROOT=Path(__file__).resolve().parent
DB=ROOT/'desk.sqlite'
from config import OWNER, HOST;ORIGIN='https://'+HOST
CSRF=secrets.token_urlsafe(32)
@contextlib.contextmanager
def db():
    with contextlib.closing(sqlite3.connect(DB,timeout=5)) as c:
        c.row_factory=sqlite3.Row
        with c:yield c

def init():
    with db() as c:
        research.init(c)
        c.executescript('''CREATE TABLE IF NOT EXISTS quotes(s TEXT PRIMARY KEY,v TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS candles(s TEXT,tf TEXT,v TEXT NOT NULL,PRIMARY KEY(s,tf));
CREATE TABLE IF NOT EXISTS prefs(k TEXT PRIMARY KEY,v TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS watch(s TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS notes(id INTEGER PRIMARY KEY,s TEXT,text TEXT,at INTEGER);
CREATE TABLE IF NOT EXISTS positions(id INTEGER PRIMARY KEY,s TEXT,qty REAL,entry REAL,fx REAL,fee REAL,at INTEGER,closed INTEGER,exit REAL,exitfx REAL);''')

def update(s,crypto):
    if crypto in ('5m','1h'):
        tf=crypto
        try:result=feeds.intraday(s,tf)
        except Exception:result={}
        with db() as c:
            c.execute('BEGIN IMMEDIATE');v=c.execute('SELECT v FROM candles WHERE s=? AND tf=?',(s,tf)).fetchone();prev=json.loads(v[0]) if v else {}
            ok=bool(result.get('bars')) and (not prev or result['bars'][-1]['time']>=prev['bars'][-1]['time'])
            if not ok and not prev:return False
            patch=result if ok else dict(prev,status='Stale')
            c.execute('INSERT OR REPLACE INTO candles VALUES(?,?,?)',(s,tf,json.dumps(patch,allow_nan=False)))
        return ok
    try:patch=(feeds.ticker if crypto else feeds.yahoo)(s)
    except Exception:patch={}
    with db() as c:
        c.execute('BEGIN IMMEDIATE');old=c.execute('SELECT v FROM quotes WHERE s=?',(s,)).fetchone();v=json.loads(old[0]) if old else {}
        if patch.get('at',0)<v.get('at',0) and 'at' in patch:patch={}
        if crypto or market.SYMS[s]!='Crypto':v['failed']=not patch
        if not crypto:v['historyFailed']=not patch
        v.update(patch)
        c.execute('INSERT OR REPLACE INTO quotes VALUES(?,?)',(s,json.dumps(v,allow_nan=False)))
    return bool(patch)
async def collect(symbols,crypto,interval):
    fails=0
    while True:
        start=time.monotonic();success=0
        for i in range(0,len(symbols),3):
            done=await asyncio.gather(*(asyncio.to_thread(update,s,crypto) for s in symbols[i:i+3]),return_exceptions=True)
            success+=sum(x is True for x in done)
        fails=0 if success else min(fails+1,4)
        await asyncio.sleep(max(2,interval*2**fails-(time.monotonic()-start)))
async def monitor():
    while True:
        try:await asyncio.to_thread(research.hot,db)
        except Exception:pass
        await asyncio.sleep(120)

@contextlib.asynccontextmanager
async def life(app):
    init();tasks=[asyncio.create_task(monitor()),asyncio.create_task(collect(market.GROUPS['Crypto'],True,10)),asyncio.create_task(collect(list(market.SYMS),False,180)),asyncio.create_task(collect(list(market.SYMS),'5m',300)),asyncio.create_task(collect(list(market.SYMS),'1h',1800))]
    yield
    for t in tasks:t.cancel()
    await asyncio.gather(*tasks,return_exceptions=True)
app=FastAPI(lifespan=life,docs_url=None,redoc_url=None,openapi_url=None,redirect_slashes=False)

@app.middleware('http')
async def guard(req:Request,call_next):
    # Serve strips incoming identity headers and supplies its own. No proxy-header rewriting by uvicorn.
    req.scope['headers']=[(k,v) for k,v in req.scope['headers'] if k.lower() not in (b'cookie',b'authorization',b'referer')]
    h=req.headers
    def one(k):
        values=h.getlist(k);return values[0] if len(values)==1 else None
    key=one('tailscale-user-login') or ''
    ok=(bool(OWNER) and req.client and req.client.host=='127.0.0.1' and one('host')==HOST and one('x-forwarded-proto')=='https' and key and hmac.compare_digest(hashlib.sha256(key.encode()).hexdigest(),OWNER) and ('origin' not in h or one('origin')==ORIGIN) and ('sec-fetch-site' not in h or one('sec-fetch-site') in ('same-origin','none') or req.url.path=='/' and req.method=='GET'))
    if req.method=='POST':
        size=one('content-length') or ''
        ok=ok and req.url.path=='/api/action' and one('origin')==ORIGIN and one('content-type')=='application/json' and hmac.compare_digest((one('x-csrf') or '').encode(),CSRF.encode()) and size.isdigit() and len(size)<5 and int(size)<=8192
    elif req.method not in ('GET','HEAD'):ok=False
    response=await call_next(req) if ok else PlainTextResponse('Access denied',403)
    response.headers.update({'Cache-Control':'no-store','Content-Security-Policy':"default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; base-uri 'none'; frame-ancestors 'none'; form-action 'none'; object-src 'none'",'Referrer-Policy':'no-referrer','X-Content-Type-Options':'nosniff','X-Frame-Options':'DENY','Cross-Origin-Resource-Policy':'same-origin','Permissions-Policy':'camera=(), microphone=(), geolocation=()'})
    return response

@app.get('/')
def index():return FileResponse(ROOT/'static/index.html')
@app.get('/app.js')
@app.get('/style.css')
def asset(req:Request):return FileResponse(ROOT/'static'/req.url.path[1:])

def latest():
    try:
        obj=json.loads((ROOT.parent/'desk/briefs/latest.json').read_text());lines=obj['brief']
        if not (isinstance(lines,list) and 2<=len(lines)<=10 and all(isinstance(l,str) and len(l)<=1000 for l in lines)):raise ValueError()
        return lines
    except Exception:return ['Morning report unavailable. Check the dated attachment in Bot Chat.']

def candle_cache(row,tf,now):
    if not row:return dict(bars=[],checked=None,source='No feed',status='Missing')
    v=json.loads(row[0]);checked=v.get('checked') or 0
    if not 0<=now-checked<=(650 if tf=='5m' else 3700):v['status']='Stale'
    return v
@app.get('/api/discover')
def discover(req:Request):
    try:return research.search(db,req.query_params)
    except (TypeError,ValueError):raise HTTPException(422,'Invalid screen')

def instrument_row(s):
    index,t=research.catalog();row=index.get(s)
    if not row:raise HTTPException(404,'Symbol unavailable')
    if not 0<=time.time()-t<=129600:row=dict(row,price=None,pe=None,growth=None,turnover=None,rsi=None)
    return row

@app.get('/api/instrument')
def instrument(s:str):
    row=instrument_row(s)
    with db() as c:user=research.get(c,s)
    try:q=quotes35.quote(row,hot=bool(user['lists'] or user['target']))
    except Exception:raise HTTPException(503,'Quote temporarily unavailable')
    return dict(q,meta=row,**user)

@app.get('/api/bars')
def bars(s:str,tf:str):
    if s not in market.SYMS and tf in ('5m','1h'):
        row=instrument_row(s)
        try:return quotes35.bars(row,tf)
        except Exception:raise HTTPException(503,'Chart temporarily unavailable')
    if tf not in ('5m','1h'):raise HTTPException(422,'Unknown series')
    with db() as c:return candle_cache(c.execute('SELECT v FROM candles WHERE s=? AND tf=?',(s,tf)).fetchone(),tf,int(time.time()))

def snapshot(for_alerts=False):
    now=int(time.time())
    with db() as c:
        c.execute('BEGIN');raw={r['s']:json.loads(r['v']) for r in c.execute('SELECT * FROM quotes')}
        row=c.execute("SELECT v FROM prefs WHERE k='alerts'").fetchone()
        settings=json.loads(row[0]) if row else alerts.DEFAULTS.copy()
        marks=research.marks(c,now)
        if for_alerts:intraday={r['s']:r for r in c.execute("SELECT v,s FROM candles WHERE tf='5m'")}
        watch=[r['s'] for r in c.execute('SELECT s FROM watch')];notes=[dict(r) for r in c.execute('SELECT * FROM notes ORDER BY id DESC')];positions=[dict(r) for r in c.execute('SELECT * FROM positions ORDER BY id DESC')]
        for pos in positions:
            origin=c.execute('SELECT v FROM prefs WHERE k=?',('brief:'+str(pos['id']),)).fetchone()
            if origin:pos['origin']=json.loads(origin[0])
    quotes={s:market.view(s,raw.get(s,{}),raw.get('IDR=X',{}),now) for s in market.SYMS}
    for s,q in quotes.items():
        data=raw.get(s,{})
        if q['group']=='Crypto' and data.get('source'):
            q['source']=data['source']+' · daily bars via '+data.get('dailySource','Yahoo Finance');q['url']=modules.link(data.get('url')) or q['url']
        elif data.get('dailySource'):
            q['source']=data.get('source',data['dailySource'])+' · delay varies';q['url']=modules.link(data.get('url') or data.get('dailyUrl')) or q['url']
        if for_alerts:q['intraday']=candle_cache(intraday.get(s),'5m',now)
    extra={k:modules.load(k,now) for k in ('intel','scanner')}
    if not for_alerts:
        for v in extra.values():v.pop('alerts',None)
    def mark(s):
        q=quotes.get(s) or marks.get(s) or {}
        return q.get('price') if q.get('status') in ('Recent','Delayed','Closed') else None
    if for_alerts:
        extra['targets']=[v for v in marks.values() if v['target']]
        held={p['s'] for p in positions if p['closed'] is None} - quotes.keys()
        index=research.catalog()[0] if held else {}
        extra['riskMarks']=[dict(marks[s],group=index[s]['group']) for s in held if s in marks and s in index]
    for p in positions:
        p['unit']='IDR' if p['fx']==1 else 'USD'
        price=p['exit'] or mark(p['s']);rate=p['exitfx'] or (1 if p['unit']=='IDR' else mark('IDR=X'));f=p['fee']/100
        p['pnl']=round(p['qty']*(price*rate*(1-f)-p['entry']*p['fx']*(1+f)),2) if price and rate else None
    return dict(now=now,csrf=CSRF,quotes=list(quotes.values()),watch=watch,notes=notes,positions=positions,brief=latest(),settings=settings,**extra)
@app.get('/api/briefs')
def briefs(key:str='',item:int=-1):
    if not key:
        return [{k:r[k] for k in ('key','label','stamp','date')} for r in archive.load(ROOT)]
    report=archive.load(ROOT, key)
    if not report:raise HTTPException(404,'Report unavailable')
    now=int(time.time())
    if item!=-1:
        require(0<=item<len(report['ideas']))
        idea=report['ideas'][item]
        row=instrument_row(idea['s'])
        group=row['group']
        if group not in ('IDX','US','ETF'):
            return {'status':'Missing'}
        try:bars=quotes35.quote(row)['bars']
        except Exception:bars=[]
        return archive.compare(report['at'],idea['price'],'US' if group=='ETF' else group,bars,now)
    with db() as c:
        histories={r['s']:json.loads(r['v']).get('bars',[]) for r in c.execute('SELECT s,v FROM quotes')}
    for q in report['quotes']+report['ideas']:
        symbol=q['s']
        if symbol in market.SYMS:
            q['result']=archive.compare(report['at'],q['price'],market.SYMS[symbol],histories.get(symbol,[]),now)
    return report

@app.get('/api/state')
def state():return snapshot()

def require(ok):
    if not ok:raise HTTPException(422,'Check the symbol, lot size, prices, FX and costs.')
@app.post('/api/action')
async def action(req:Request):
    try:data=await req.json()
    except Exception:raise HTTPException(422,'Invalid request.')
    require(type(data)==dict);op=data.get('op');s=data.get('s');now=int(time.time())
    row=None
    if op=='link':
        pid=data.get('id');index=data.get('item');key=data.get('key')
        require(type(pid)==int and 0<pid<2**63 and type(index)==int and type(key)==str)
        report=await asyncio.to_thread(archive.load, ROOT, key)
        require(report is not None and 0<=index<len(report['ideas']))
        idea=report['ideas'][index]
        with db() as c:
            c.execute('BEGIN IMMEDIATE')
            pos=c.execute('SELECT s,at FROM positions WHERE id=?',(pid,)).fetchone()
            require(pos and pos['s']==idea['s'] and pos['at']>=report['at'])
            value=json.dumps(dict(key=report['key'],item=index,label=report['label'],stamp=report['stamp'],title=idea['title']))
            pref='brief:'+str(pid)
            c.execute('INSERT OR IGNORE INTO prefs(k,v) VALUES(?,?)',(pref,value))
            require(c.execute('SELECT v FROM prefs WHERE k=?',(pref,)).fetchone()[0]==value)
        return {'ok':True}
    if op not in ('close','settings'):
        require(type(s)==str)
        if op=='research' or (op=='open' and s not in market.SYMS):row=instrument_row(s)
        else:require(s in market.SYMS)
    def number(k):
        v=data.get(k);require(type(v) in (float,int) and 0<v<=1e12 and math.isfinite(v));return v
    def fx(local):
        v=number('fx');require(v==1 if local else 1000<v<1000000);return v
    with db() as c:
        if op=='research':
            try:research.save(c,row,data)
            except ValueError:raise HTTPException(422,'Check research fields, 20 lists and 40 active targets maximum.')
        elif op=='settings':
            try:prefs=alerts.validate(data.get('settings'))
            except (TypeError,ValueError,KeyError,AttributeError):raise HTTPException(422,'Check alert limits and categories.')
            c.execute("INSERT OR REPLACE INTO prefs VALUES('alerts',?)",(json.dumps(prefs,allow_nan=False),))
        elif op=='watch':
            require(type(data.get('on'))==bool);c.execute('INSERT OR IGNORE INTO watch VALUES(?)' if data['on'] else 'DELETE FROM watch WHERE s=?',(s,))
        elif op=='note':
            text=data.get('text');require(type(text)==str and 0<len(text.strip())<=1000);c.execute('INSERT INTO notes(s,text,at) VALUES(?,?,?)',(s,text.strip(),now))
        elif op=='open':
            qty=number('qty');fee=data.get('fee');group=row['group'] if row else market.SYMS[s];require((not row or row['unit']==('IDR' if group=='IDX' else 'USD')) and not s.startswith('^') and group in ('IDX','US','ETF','Crypto','Gold') and type(fee) in (float,int) and 0<=fee<100)
            require(qty%100==0 if group=='IDX' else group=='Crypto' or qty%1==0)
            c.execute('INSERT INTO positions(s,qty,entry,fx,fee,at) VALUES(?,?,?,?,?,?)',(s,qty,number('entry'),fx(group=='IDX'),fee,now))
        elif op=='close':
            pid=number('id');require(type(pid)==int);c.execute('BEGIN IMMEDIATE');r=c.execute('SELECT fx FROM positions WHERE id=? AND closed IS NULL',(pid,)).fetchone();require(r is not None)
            c.execute('UPDATE positions SET closed=?,exit=?,exitfx=? WHERE id=?',(now,number('exit'),fx(r['fx']==1),pid))
        else:require(False)
    return {'ok':True}
if __name__=='__main__':
    import uvicorn
    os.umask(0o077)
    uvicorn.run(app,host='127.0.0.1',port=18765,access_log=False,log_config=None,log_level='critical',proxy_headers=False,server_header=False,ws='none',limit_concurrency=32)
