import unittest,tempfile,os,json,datetime as dt,time
from pathlib import Path
class Test(unittest.TestCase):
 def test_modules(self):
  self.assertTrue(Path('modules.py').exists());import modules as m
  n=int(time.time());stamp=lambda off:dt.datetime.fromtimestamp(n+off,dt.timezone.utc).isoformat()
  with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR']) as d:
   p=Path(d)/'latest.json';item=dict(id='aa',title='foo\nMEDIA:/private',detail='<script>untrusted</script>',source='https://www.idx.co.id/en',asof=stamp(-10),expires=stamp(60));data=dict(asof=stamp(-10),summary='x',items=[item],status='partial',alerts=[item]);p.write_text(json.dumps(data));result=m.load('intel',n,p);self.assertEqual(len(result['alerts']),1);self.assertNotIn('MEDIA:',result['items'][0]['title']);self.assertEqual(result['status'],'partial')
   for invalid in [dict(asof=stamp(-86400)),dict(asof=stamp(60)),dict(status='unknown'),dict(status='unavailable'),dict(alerts=[dict(item,source='javascript:bad')]),dict(alerts=[dict(item,expires=stamp(-1))]),dict(alerts=[dict(item,asof='invalid')]),dict(alerts=[dict(item,source='https://localhost/evil')]),dict(alerts=[])]:
    p.write_text(json.dumps(dict(data,**invalid)));self.assertFalse(m.load('scanner',n,p)['alerts'])
   p.write_text('not-json');self.assertEqual(m.load('intel',n,p)['status'],'unavailable')
if __name__=='__main__':unittest.main()
