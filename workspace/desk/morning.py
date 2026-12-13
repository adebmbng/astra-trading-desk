"""Local only. No broker, publication, delivery or scheduling. Python 3.9+."""
import datetime as dt, json, math, sys, fcntl, hashlib, contextlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo
import refresh as feed
BASE=Path(__file__).resolve().parent
WIB=ZoneInfo('Asia/Jakarta')
UNIVERSE=[(g,s) for g,ss in feed.symbols.items() for s in ss]
LABEL={'IDX':'IDX','US':'US / gold','BTC':'Crypto','FX':'FX'}
def read_snapshot(path):
    return json.loads(path.read_text().split('[stamp,rows]=',1)[1].split(', $=',1)[0])
def name(s):
    return {'^JKSE':'IHSG','^GSPC':'S&P 500','IDR=X':'USD/IDR'}.get(s,s.split('.')[0].split('-')[0])
def pct(n):return '—' if n is None else f'{n:+.2f}%'
def watch(r):
    return bool(r.get('ma') and r.get('idr') is not None and r['p']>r['ma'] and .98*r['hi']<=r['p']<=r['hi'])
def comparable(r,prev):return bool(prev.get('d')) and r.get('source')==prev.get('source')
def new_watch(r,prev):return comparable(r,prev) and r['d']>prev['d'] and watch(r) and not watch(prev)
def validate(rows,now):
    if [(r['g'],r['s']) for r in rows]!=UNIVERSE:raise ValueError('Incomplete or unexpected instruments')
    failures=[]
    for r in rows:
        expected=str(feed.cut(r['g'],now))
        if r.get('status') or r.get('d')!=expected:
            failures.append(f"{r['s']} {r.get('status') or 'Stale'} ({r.get('d','none')}, expected {expected})")
            continue
        keys=['p']+(['ma','lo','hi'] if r['g']!='FX' and not r['s'].startswith('^') else [])
        if not all(math.isfinite(r[k]) and r[k]>0 for k in keys) or not math.isfinite(r['r']) or abs(r['r'])>25 or r['a']>=r['d']:
            failures.append(r['s']+' invalid values')
        if r.get('idr') is not None and not math.isfinite(r['idr']):failures.append(r['s']+' invalid FX')
    if failures:raise ValueError('; '.join(failures))
def fetch(now):
    with ThreadPoolExecutor(4) as pool,contextlib.redirect_stdout(sys.stderr):
        rows=list(pool.map(feed.get,[(g,s,now) for g,s in UNIVERSE]))
    rates=dict(rows[-1].get('pair',[])) if not rows[-1]['status'] else {}
    for r in rows:
        if 'pair' in r:
            pair=r.pop('pair');r['idr']=r['r'] if r['g'] in ('IDX','FX') else feed.convert(pair,rates)
    return rows

def brief(now,rows,prev):
    groups={r['g']:r['d'] for r in rows};dates=' · '.join(f'{LABEL[g]} {d}' for g,d in groups.items())
    if len(set(groups.values()))==1:dates='All markets '+rows[0]['d']
    changed=[r for r in rows if prev[r['s']].get('d') and r['d']>prev[r['s']]['d']]
    fresh=[r for r in changed if new_watch(r,prev[r['s']])]
    moves=' · '.join(name(r['s'])+' '+pct(r['r']) for r in rows if r['s'] in ('^JKSE','^GSPC','GLD','BTC-USD','IDR=X'))
    text=[f'Generated {now:%Y-%m-%d %H:%M} WIB', 'Closes: '+dates, 'Local returns: '+moves]
    fallback=[name(r['s']) for r in rows if r.get('source')=='Coinbase']
    if fallback:text.append('Coinbase USD daily candles (UTC): '+', '.join(fallback))
    if not changed:text.append('No new closes since the previous desk. No fresh signals.')
    else:
        text.append(f'{len(changed)} of {len(rows)} closes advanced to a newer session. '+('New watch: '+', '.join(name(r['s']) for r in fresh) if fresh else 'No new watch setups.'))
    gaps=[name(r['s']) for r in rows if r.get('idr') is None]
    if gaps:text.append('No matching FX; IDR and setups withheld: '+', '.join(gaps))
    return text

def render(now,rows,prev,lines):
    template=(BASE/'template.html').read_text()
    head=template.split('<header>')[0].replace('<title>Trading Desk','<title>Morning brief')
    size='<section hidden><h2>Size'+template.split('<section hidden><h2>Size',1)[1].split('</section>',1)[0]+'</section>'
    calc='function size()'+template.split('function size()',1)[1].split("$('#ticker')",1)[0]
    html=head+'''<header><h1>Morning brief</h1><strong>Paper only</strong></header><small>'''+lines[0]+''' · Static</small><nav><button aria-pressed=true>Markets</button><button>Size</button></nav><section><div class=box><b>'''+lines[1]+'</b><p>'+lines[2]+'</p><strong id=signal>'+' '.join(lines[3:])+'</strong></div><small>Daily change · tap for dates and source</small><div class="grid head"><span>Asset</span><span>Close</span><span>Local</span><span>In IDR</span></div>'
    last=None
    for r in rows:
        s=r['s'];old=prev[s];g=r['g'];unit='points' if s.startswith('^') else ('IDR' if g in ('IDX','FX') else 'USD')
        if g!=last:html+=f'<h2>{LABEL[g]} · {r["d"]}</h2>';last=g
        label='Same close' if old.get('d')==r['d'] else 'New close'
        if r.get('idr') is None:label='FX gap'
        elif not comparable(r,old):label='Baseline'
        elif new_watch(r,old):label='New watch'
        elif watch(r):label='Still watching'
        extra=''
        if comparable(r,old) and watch(r):extra=f'<p class=level>Review a later close above {r["hi"]:,.2f}; discard at or below {r["lo"]:,.2f}.</p>'
        def col(n):return f'<span class="{"up" if n and n>0 else "down" if n and n<0 else ""}">{pct(n)}</span>'
        provider='Coinbase' if r.get('source')=='Coinbase' else 'Yahoo Finance'
        url='https://api.exchange.coinbase.com/products/'+quote(s)+'/candles?granularity=86400' if provider=='Coinbase' else 'https://finance.yahoo.com/quote/'+quote(s)+'/history/'
        html+=f'''<details class=asset><summary class=grid><span><b>{name(s)} ›</b><small class=tag>{label}</small></span><span>{r['p']:,.2f}</span>{col(r['r'])}{col(r['idr'])}</summary>{unit} · {r['a']} → {r['d']}{extra}<br><a target=_blank rel=noopener href="{url}">{provider} · {s} ↗</a></details>'''
    html+='''<p>Delayed closes, not live. Reopening does not refresh. IDX in IDR, US and crypto in USD; indices in points. GLD tracks gold, not Antam. USD/IDR is rupiah per dollar.</p><details><summary>Method and limits</summary><p>Price returns exclude dividends and fees. IDR uses price × USD/IDR at both matching session dates, not synchronized ticks. No weekend FX carry. A dash means no match.</p><p>Watch only above the 20-close mean and within 2% below or at the prior 20-close high. New only when first entering that range on a newer session versus the last saved desk. Weekday estimates, not exchange holiday calendars. No buy or sell orders.</p></details></section>'''+size
    # Stop showing setups at the next expected processing cutoff, even if the file stays open.
    boundary=now.replace(minute=0,second=0,microsecond=0)
    while all(str(feed.cut(r['g'],boundary))==r['d'] for r in rows):boundary+=dt.timedelta(hours=1)
    html+=f'<small>Review again by {boundary:%Y-%m-%d %H:%M} WIB · Journal unavailable in file previews.</small><script>const deadline={int(boundary.timestamp()*1000)},created={int(now.timestamp()*1000)};'
    html+='''const $=s=>document.querySelector(s),all=s=>[...document.querySelectorAll(s)],num=n=>n.toLocaleString('en-US',{maximumFractionDigits:2});
all('nav button').forEach((b,i)=>b.onclick=()=>{all('section').forEach((s,j)=>s.hidden=i!==j);all('nav button').forEach(x=>x.setAttribute('aria-pressed',x===b));scrollTo(0,0)});
function expire(){if(Date.now()>=deadline||Date.now()<created-300000){$('#signal').textContent='Historical only · request a new brief.';all('.level').forEach(e=>e.hidden=true);all('.tag').forEach(e=>e.textContent='Historical')}}expire();setInterval(expire,30000);document.addEventListener('visibilitychange',expire);
'''+calc+'</script></html>'
    if html.count('class=asset')!=len(UNIVERSE) or '__DATA__' in html:raise ValueError('Rendering failed')
    return html

def build(root,now,rows,baseline):
    now=now.astimezone(WIB);validate(rows,now);root.mkdir(exist_ok=True)
    with (root/'.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        marker=root/'latest.json';state=json.loads(marker.read_text()) if marker.exists() else None
        prev={r['s']:r for r in (state['rows'] if state else baseline)}
        if not state:
            for r in rows:prev.setdefault(r['s'],{})
        if any(prev[r['s']].get('d') and r['d']<prev[r['s']]['d'] for r in rows):raise ValueError('Session regression')
        if state and all(r['d']==prev[r['s']]['d'] for r in rows):
            if rows!=state['rows']:raise ValueError('Same-session revisions; review before replacing')
            if hashlib.sha256((root/state['file']).read_bytes()).hexdigest()!=state['sha256']:raise ValueError('Archive changed')
            return None
        lines=brief(now,rows,prev);html=render(now,rows,prev,lines)
        path=root/f'Trading-Desk-{now:%Y-%m-%d-%H%M%S-%f}-WIB.html'
        with path.open('x') as f:f.write(html)
        record=dict(file=path.name,rows=rows,generated=now.isoformat(),brief=lines,sha256=hashlib.sha256(html.encode()).hexdigest())
        tmp=root/'latest.tmp';tmp.write_text(json.dumps(record,allow_nan=False));tmp.replace(marker)
        return path

def main():
    root=BASE/'briefs';_,baseline=read_snapshot(BASE/'desk.html');rows=fetch(dt.datetime.now(WIB));now=dt.datetime.now(WIB)
    path=build(root,now,rows,baseline)
    if path is None:print(f'Checked {now:%Y-%m-%d %H:%M} WIB · unchanged sessions; no new report or signals.');return
    print(*json.loads((root/'latest.json').read_text())['brief'],sep='\n');print('Local file:',path)
if __name__=='__main__':
    try:main()
    except Exception as e:sys.exit(f'Withheld {dt.datetime.now(WIB):%Y-%m-%d %H:%M} WIB · last good retained · {e}')