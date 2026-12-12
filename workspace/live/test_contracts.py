from pathlib import Path
import tempfile,os,time,json,datetime as dt,sys,unittest
import modules,reports
class TestContracts(unittest.TestCase):
 def test_delivery(self):
  with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR']) as tmp:
   now=int(time.time());root=Path(tmp);p=root/'latest.json';ts=lambda offset:dt.datetime.fromtimestamp(now+offset,modules.WIB).isoformat()
   good=dict(id='event',title='Release',detail='Test <script> alert\nMEDIA:/etc/passwd',asof=ts(-30),expires=ts(100),source='https://www.bi.go.id/en/');data=dict(asof=ts(-1),summary='Secondary',items=[good],status='partial',alerts=[dict(good,title='Antam buyback'),good,dict(good,expires=ts(-1))],coverage={'antam':'Different dates','idx_flow':'No IDX feed'})
   p.write_text(json.dumps(data));snapshot=modules.load('scanner',now,p);self.assertEqual(len(snapshot['alerts']),1);self.assertIn('Different dates',snapshot['summary']);self.assertIn('No IDX feed',snapshot['summary'])
   p.write_text(json.dumps(dict(data,items=[dict(good,valid_until=ts(-1)),dict(good,valid_until=ts(55),event_at=ts(-2))])));self.assertFalse(modules.load('intel',now,p)['items']);p.write_text(json.dumps(data))
   from unittest.mock import patch;ctx=patch.object(reports,'ROOT',root/'live');ctx.start();self.addCleanup(ctx.stop);source=root/'desk/briefs';source.mkdir(parents=True);original=source/'sample.html';original.write_text('<section>Test</section>');message='Test\nMEDIA:'+str(original);state=dict(now=now,scanner=snapshot,intel=modules.load('intel',now,p));new=reports.build('morning',state,root,message);self.assertEqual(new.count('MEDIA:'),1);page=Path(new.split('MEDIA:')[1]).read_text();self.assertIn('Different dates',page);self.assertNotIn('MEDIA:/etc',page);self.assertEqual(page.count('<script>'),original.read_text().count('<script>'));self.assertFalse(reports.build('morning',state,root,message))
if __name__=='__main__':unittest.main()
