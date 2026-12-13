"""Optional network integration: real market data, disposable paper ledger."""
import hashlib,os,tempfile
from pathlib import Path
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright
import directory35,research,service as s

with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR']) as d, sync_playwright() as p:
    s.DB=Path(d)/'paper.sqlite';s.init()
    s.OWNER=hashlib.sha256(b'fixture').hexdigest()
    research.PATH=Path(d)/'directory.json'
    directory35.sync(research.PATH)
    c=TestClient(s.app,base_url=s.ORIGIN,client=('127.0.0.1',51001))
    web=p.chromium.launch(channel='chrome')
    t=web.new_page(viewport={'width':375,'height':812},is_mobile=True,has_touch=True)
    t.set_default_timeout(16000);writes=[];errors=[]
    t.on('pageerror',lambda e:errors.append(str(e)))
    def proxy(route):
        req=route.request
        if not req.url.startswith(s.ORIGIN+'/'):return route.abort()
        headers={k:v for k,v in req.headers.items() if k in ('x-csrf','origin','content-type','sec-fetch-site')}
        headers.update({'X-Forwarded-Proto':'https','Tailscale-User-Login':'fixture'})
        out=c.request(req.method,req.url,headers=headers,content=req.post_data_buffer)
        if req.method=='POST':writes.append(out.status_code)
        route.fulfill(status=out.status_code,headers=dict(out.headers),body=out.content)
    t.route('**/*',proxy);t.goto(s.ORIGIN+'/')
    t.get_by_text('Explore all markets',exact=False).first.tap()
    t.get_by_label('Ticker or name').fill('Astra International')
    t.locator('.dc-row').filter(has_text='ASII.JK').tap()
    t.wait_for_selector('textarea[name=thesis]');t.wait_for_selector('#chart canvas')
    for w in (320,375,390,430):
        t.set_viewport_size({'width':w,'height':812})
        assert t.evaluate('document.documentElement.scrollWidth<=innerWidth'),w
    for k,v in [('thesis','Isolated demo'),('lists','Research, Test'),('target','6000')]:t.fill('[name='+k+']',v)
    t.get_by_text('Save research',exact=True).tap();t.get_by_text('Research saved.',exact=True).wait_for()
    for k,v in [('qty','100'),('entry','5000'),('fee','0')]:t.fill('[name='+k+']',v)
    t.get_by_text('Open paper long',exact=True).tap();t.get_by_text('Paper long opened.',exact=True).wait_for()
    t.reload();t.locator('nav button').nth(3).tap();t.get_by_text('Paper close',exact=True).tap();t.fill('#exit-1','5100')
    button=t.get_by_text('Close paper long',exact=True);assert button.is_enabled(),'Directory paper close disabled';button.tap()
    t.get_by_text('Rp 10,000',exact=True).wait_for()
    with s.db() as db:assert research.get(db,'ASII.JK')['lists']==['Research','Test']
    assert writes==[200]*3 and not errors,(writes,errors)
    print('Directory-only paper lifecycle, research and 4 mobile widths passed',writes)
    web.close()
