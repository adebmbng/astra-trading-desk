from config import ORIGIN
from playwright.sync_api import sync_playwright
import json,datetime as dt,subprocess,os
with sync_playwright() as p:
 b=p.chromium.launch(channel='chrome');t=b.new_page(viewport={'width':375,'height':812},is_mobile=True);t.goto(ORIGIN);t.wait_for_selector('[data-symbol]')
 print(t.evaluate('''async()=>{const s=await (await fetch('/api/state',{credentials:'omit'})).json();const r=await fetch('/api/action',{method:'POST',headers:{'Content-Type':'application/json','X-CSRF':s.csrf},credentials:'omit',body:'{}'});return [r.status,s.quotes.map(x=>[x.s,x.checked,x.status]),s.now]}'''))
 t.locator('[data-symbol="BBCA.JK"]').click();t.locator('nav button').nth(3).click();assert not t.locator('#capital').input_value() and not t.locator('#risk').input_value(),'capital and risk must be user inputs'