import sys,os,tempfile,unittest,time
from pathlib import Path
class Recovery(unittest.TestCase):
 def test_restart(self):
  self.assertTrue(Path('supervise.py').is_file());import supervise
  with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR']) as d:
   root=Path(d);probe=root/'probe.py';probe.write_text("from pathlib import Path\np=Path(__file__).with_suffix('.count')\np.write_text(str(int(p.read_text())+1 if p.exists() else 1))\nraise SystemExit(7)")
   self.assertEqual(supervise.run(root,probe,attempts=2,delay=.05),7);self.assertEqual(probe.with_suffix('.count').read_text(),'2')
if __name__=='__main__':unittest.main()
