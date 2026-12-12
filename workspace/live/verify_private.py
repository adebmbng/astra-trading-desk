# Isolated browser-to-ASGI integration; no writes to the live database.
import sys,os,sqlite3,hashlib,tempfile,json
from pathlib import Path
import service as s
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright
with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR']) as d, sync_playwright() as p:
 source=sqlite3.connect('file:desk.sqlite?mode=ro',uri=True);s.DB=Path(d)/'test.sqlite';s.init();s.OWNER=hashlib.sha256(b'fixture').hexdigest()
 with s.db() as db:db.executemany('INSERT INTO quotes VALUES(?,?)',source.execute('SELECT * FROM quotes'))
 def client():return TestClient(s.app,base_url=s.ORIGIN,client=('127.0.0.1',50001))
 c=client();web=p.chromium.launch(channel='chrome');t=web.new_page(viewport={'width':375,'height':812},is_mobile=True,has_touch=True);t.set_default_timeout(5500);writes=[]
 def proxy(route):
  r=route.request;assert r.url.startswith(s.ORIGIN+'/');headers={k:v for k,v in r.headers.items() if k in ('x-csrf','origin','content-type','sec-fetch-site')};headers.update({'X-Forwarded-Proto':'https','Tailscale-User-Login':'fixture'});out=c.request(r.method,r.url,headers=headers,content=r.post_data_buffer)
  if r.method=='POST':writes.append(out.status_code)
  route.fulfill(status=out.status_code,headers=dict(out.headers),body=out.content)
 t.route('**/*',proxy);t.goto(s.ORIGIN+'/');t.locator('[aria-label="Watch BBCA.JK"]').tap();t.locator('[aria-label="Watch BBCA.JK"][aria-pressed=true]').wait_for();t.locator('[data-symbol="BBCA.JK"]').tap();t.locator('nav button').last.tap();t.fill('#note','Paper only <demo>');t.get_by_text('Save note').tap();t.locator('article .text').wait_for();t.locator('nav button').nth(3).tap()
 for k,v in {'capital':'220000','risk':'20','stop':'900','entry':'1000','fee':'0','qty':'2'}.items():t.fill('#'+k,v)
 t.get_by_text('Open paper long').tap();t.locator('summary').wait_for();t.locator('summary').tap();t.fill('#exit-1','1100');t.get_by_text('Close paper long').tap();t.get_by_text('Rp 20,000',exact=True).wait_for();c=client();t.reload();t.get_by_text('Watchlist',exact=True).tap();assert t.locator('[data-symbol]').count()==1;t.locator('nav button').last.tap();assert 'Paper only <demo>' in t.locator('article').inner_text();assert writes==[200]*4;print('Isolated app: watch, note, open, close',writes,'IDR result and reload passed')
