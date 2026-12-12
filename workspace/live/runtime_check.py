from config import ORIGIN
"""Read-only, sanitized runtime verification for the desk owner."""
import json,subprocess,sys,time,sqlite3,os,hashlib
from pathlib import Path
import httpx
URL=ORIGIN;folder=Path(__file__).resolve().parent
c=httpx.Client(base_url=URL,trust_env=False,timeout=10);res=c.get('/api/state');res.raise_for_status();s=res.json()
print('HTTPS',res.status_code,'private',res.headers.get('cache-control'),'quotes',len(s['quotes']));print('quotes/status',[(q['s'],q['status'],q['checked'],q['source'][:22]) for q in s['quotes']])
print('SQLite',sqlite3.connect((folder/'desk.sqlite').as_uri()+'?mode=ro',uri=True).execute('PRAGMA quick_check').fetchone()[0]);assert c.get('/',headers={'Origin':'https://other.invalid'}).status_code==403 and c.post('/api/action',headers={'Origin':URL},json={}).status_code==403
assert httpx.get('http://127.0.0.1:18765/api/state',trust_env=False).status_code==403
print('anonymous loopback, invalid origin and CSRF blocked')
serve=json.loads(subprocess.check_output(['tailscale','serve','status','--json']));assert not serve.get('AllowFunnel')
for k in ['intel','scanner']:
 if k in s:print(k,s[k]['status'],s[k]['asof'],len(s[k]['items']));assert 'alerts' not in s[k]
if 'settings' in s:
 for tf in ['5m','1h']:
  for q in s['quotes']:
   v=c.get('/api/bars',params={'s':q['s'],'tf':tf}).json();print(tf,q['s'],len(v['bars']),v['status'])
