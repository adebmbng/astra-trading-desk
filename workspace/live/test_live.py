import os,sys,tempfile,unittest,time,json,hashlib
from pathlib import Path
from fastapi.testclient import TestClient
class Live(unittest.TestCase):
 def test_privacy_and_state(self):
  self.assertTrue(Path('service.py').is_file())
  import service as s
  with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR']) as d:
   s.DB=Path(d)/'test.sqlite';s.OWNER=hashlib.sha256(b'test@example.invalid').hexdigest();s.init()
   c=TestClient(s.app,base_url=s.ORIGIN,client=('127.0.0.1',52222));h={'Tailscale-User-Login':'test@example.invalid','X-Forwarded-Proto':'https'}
   from unittest.mock import patch
   with patch.object(s,'OWNER',''):
    self.assertEqual(c.get('/api/state',headers=h).status_code,403)
   for headers in [{},dict(h,host='bad'),dict(h,origin='https://bad'),{'Tailscale-User-Login':'other','X-Forwarded-Proto':'https'}]:self.assertEqual(c.get('/api/state',headers=headers).status_code,403)
   r=c.get('/api/state',headers=h);self.assertEqual(r.status_code,200);self.assertEqual(len(r.json()['quotes']),13);self.assertEqual(r.headers['cache-control'],'no-store')
   a='/api/action';data={'op':'watch','s':'AAPL','on':True};csrf=r.json()['csrf']
   for x in [h,dict(h,origin=s.ORIGIN),dict(h,origin='https://bad',**{'X-CSRF':csrf})]:self.assertEqual(c.post(a,json=data,headers=x).status_code,403)
   h.update({'Origin':s.ORIGIN,'X-CSRF':csrf});post=lambda v:c.post(a,json=v,headers=h).status_code
   self.assertEqual(post(data),200);self.assertEqual(post(dict(op='note',s='AAPL',text='<b>wait</b>')),200)
   pos=dict(op='open',s='BBCA.JK',entry=5000,qty=101,fx=1,fee=0.1);self.assertEqual(post(pos),422);self.assertEqual(post(dict(pos,qty=100)),200)
   s.init();read=lambda:c.get('/api/state',headers=h).json();state=read();self.assertIn('AAPL',state['watch']);self.assertEqual(state['notes'][0]['text'],'<b>wait</b>');x=dict(op='close',id=state['positions'][0]['id'],exit=5100,fx=1);self.assertEqual(post(x),200);self.assertNotEqual(post(x),200);self.assertAlmostEqual(read()['positions'][0]['pnl'],8990)
   self.assertEqual(post(dict(pos,s='AAPL',entry=100,qty=1,fx=16000,fee=0)),200);self.assertEqual(post(dict(x,id=read()['positions'][0]['id'],exit=110,fx=16500)),200);self.assertAlmostEqual(read()['positions'][0]['pnl'],215000)
   self.assertEqual(post(dict(pos,s='^JKSE',qty=100)),422);self.assertEqual(post(dict(data,s='X')),422)
   self.assertTrue(all(x['signal']=='Withheld' for x in read()['quotes']))
if __name__=='__main__':unittest.main()
