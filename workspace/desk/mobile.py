from playwright.sync_api import sync_playwright
from pathlib import Path
with sync_playwright() as p:
 b=p.chromium.launch(channel='chrome');t=b.new_page(viewport={'width':375,'height':812},is_mobile=True,has_touch=True);errors=[];t.on('pageerror',lambda e:errors.append(str(e)))
 path=Path('desk.html').resolve();assert path.exists(),'Build the page first';t.goto(path.as_uri());assert t.locator('#market details.asset').count()==13
 for width in (320,375,390,430):
  t.set_viewport_size({'width':width,'height':812})
  for btn in t.locator('nav button').all():
   btn.click();assert t.evaluate('document.documentElement.scrollWidth<=innerWidth')
 t.set_viewport_size({'width':375,'height':812});t.locator('nav button').first.click();t.screenshot(path='phone.png');t.locator('.asset summary').first.click();assert t.locator('.asset a').first.is_visible()
 t.get_by_text('Size',exact=True).click()
 for i,v in zip(t.locator('input').all(),['220000','50000','1000','900','0','0']):i.fill(v)
 print(t.locator('output').inner_text());assert '2 lots' in t.locator('output').inner_text();t.locator('input').last.fill('1');assert '24,000' not in t.locator('output').inner_text() or '23,800' in t.locator('output').inner_text();assert '23,800' in t.locator('output').inner_text()
 t.locator('input').nth(3).fill('1000');assert 'below' in t.locator('output').inner_text();t.locator('input').nth(3).fill('900');t.locator('input').first.fill('100');assert 'risk ≤ capital' in t.locator('output').inner_text();t.locator('input').first.fill('60000');assert 'No trade' in t.locator('output').inner_text()
 t.get_by_text('Journal',exact=True).click();t.fill('textarea','<b>test</b>');t.click('#save');t.wait_for_selector('article');t.reload();t.get_by_text('Journal',exact=True).click();assert '<b>test</b>' in t.locator('article').first.inner_text()
 t.evaluate("rows[0].status='Missing'; rows[1].status='Stale';rows[2].idr=null; render()")
 assert t.locator('.asset').nth(0).text_content().find('Missing')>=0 and 'Watch' not in t.locator('.asset').nth(1).text_content()
 t.evaluate('Date.now=()=>Date.parse(stamp)+864000000;render()');assert not t.locator('.asset:has-text("Watch")').count();assert not errors,errors;print('PASS mobile, calculator, storage reload, stale/missing, expiry; errors:',errors)
