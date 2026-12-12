from pathlib import Path
import unittest,sqlite3,tempfile,os
class Maint(unittest.TestCase):
 def test_maint(self):
  self.assertTrue(Path('maintain.py').is_file())
  import maintain as m
  with tempfile.TemporaryDirectory(dir=os.environ['TMPDIR']) as d:
   root=Path(d);db=root/'desk.sqlite'
   with sqlite3.connect(db) as c:
    for t in m.REQUIRED:c.execute(f'create table {t}(s text)');c.execute(f'insert into {t} values(?)',('retained',))
   a=m.backup(db,root/'backups');self.assertEqual(a.stat().st_mode&0o777,0o600);self.assertEqual(m.restore_test(a),len(m.REQUIRED));self.assertTrue(m.check(a))
   with self.assertRaises(Exception):m.backup(root/'absent',root/'backups')
   self.assertFalse((root/'absent').exists())
if __name__=='__main__':unittest.main()
