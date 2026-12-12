from config import ORIGIN
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
 b=p.chromium.launch(channel='chrome');t=b.new_page(viewport={'width':375,'height':850},is_mobile=True,has_touch=True);t.set_default_timeout(8000);errors=[];t.on('pageerror',lambda e:errors.append(str(e)))
 t.goto(ORIGIN);t.fill('.search','bitcoin');assert t.locator('[data-symbol]').count()==1;t.locator('[data-symbol]').tap()
 def click(text):t.get_by_role('button',name=text,exact=True).tap()
 for tf in ['5m','1h','Daily','Weekly']:
  click(tf);t.wait_for_selector('#chart canvas');print(tf,'canvas')
 t.locator('nav button').nth(2).tap()
 for tab in ['Intel','Scanner','Alerts']:
  click(tab);t.wait_for_selector('main article' if tab!='Alerts' else '#budget');print(tab,t.locator('main article').count())
  if tab=='Scanner':assert 'Opportunity scanner' in t.locator('main').inner_text()
  for width in [320,375,390,430]:
   t.set_viewport_size({'width':width,'height':850});assert t.evaluate('document.documentElement.scrollWidth<=innerWidth')
 assert not errors,errors;print('4 widths OK');b.close()
