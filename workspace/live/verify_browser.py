from config import ORIGIN
from playwright.sync_api import sync_playwright
import time
url=ORIGIN
with sync_playwright() as p:
 b=p.chromium.launch(channel='chrome'); t=b.new_page(viewport={'width':390,'height':844},is_mobile=True,has_touch=True); errors=[];t.on('pageerror',lambda e:errors.append(str(e)));t.on('console',lambda m:errors.append(m.text[:130]) if m.type=='error' and '404' not in m.text else None)
 cycles=[];t.on('response',lambda r:cycles.append(r.status) if r.url.endswith('/api/state') else None);t.set_default_timeout(12000);r=t.goto(url);print('HTTPS',r.status);t.wait_for_selector('[data-symbol]');assert t.locator('[data-symbol]').count()==13
 t.screenshot(path='monitor.png');t.locator('[data-symbol="BTC-USD"]').tap();t.wait_for_selector('#chart canvas');t.screenshot(path='candle.png'); t.evaluate('window.proof=42');start=time.monotonic();changes=[]
 for i in range(26):
  a=t.locator('.price').inner_text();ts=t.locator('main small').filter(has_text='Collected').inner_text()
  if not changes or changes[-1][2]!=ts:changes.append((round(time.monotonic()-start,1),a,ts))
  if len(changes)>=3:break
  t.wait_for_timeout(1000)
 print('changes',changes,'requests',cycles,'errors',errors);assert len(changes)>=2 and t.evaluate('window.proof')==42 and all(x==200 for x in cycles)
 t.get_by_role('button',name='All',exact=True).tap();t.locator('select').select_option('BBCA.JK');t.locator('nav button').nth(3).tap()
 for k,v in {'capital':'220000','entry':'1000','stop':'900','risk':'20','fee':'0'}.items():t.fill('#'+k,v)
 t.get_by_text('Use maximum').tap();assert t.locator('#qty').input_value()=='2';t.locator('nav button').nth(2).tap();assert 'Generated' in t.locator('main').inner_text()
 for width in [320,375,390,430]:
  t.set_viewport_size({'width':width,'height':812})
  for btn in t.locator('nav button').all():
   btn.tap();assert t.evaluate('document.documentElement.scrollWidth<=innerWidth'),(width,btn.inner_text())
 print('PASS 4 widths; actual chart, brief and sizer',errors);assert not errors
