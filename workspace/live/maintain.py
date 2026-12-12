"""Online snapshots. Restore drills never open production for writes."""
from pathlib import Path
import datetime as dt,sqlite3,contextlib,os,sys,hashlib,tempfile
from zoneinfo import ZoneInfo
BASE=Path(__file__).resolve().parent
REQUIRED={'watch','notes','positions','quotes'}
def ro(p):return contextlib.closing(sqlite3.connect(p.as_uri()+'?mode=ro',uri=True,timeout=8))
def check(p):
 with ro(p) as c:
  names={x[0] for x in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
  if c.execute('PRAGMA integrity_check').fetchall()!=[('ok',)] or not REQUIRED<=names:raise ValueError('Incomplete database')
  return names
def restore_test(p):
 names=check(p)
 with ro(p) as src,contextlib.closing(sqlite3.connect(':memory:')) as dst:
  src.backup(dst)
  if dst.execute('PRAGMA integrity_check').fetchone()!=('ok',):raise RuntimeError('Restore failed')
  for name in names:
   sql='SELECT * FROM "'+name.replace('"','""')+'" ORDER BY rowid'
   def digest(c):return hashlib.sha256(repr(c.execute(sql).fetchall()).encode()).digest()
   if digest(src)!=digest(dst):raise RuntimeError('Restore mismatch')
 return len(names)
def backup(source,directory,initial=False):
 directory.mkdir(mode=0o700,exist_ok=True);date=dt.datetime.now(ZoneInfo('Asia/Jakarta')).date();slot='before-upgrade' if initial else f'slot-{date.toordinal()%14:02d}'
 dest=directory/(slot+'.sqlite');
 if initial and dest.exists():raise FileExistsError(dest)
 with ro(source) as src,tempfile.NamedTemporaryFile(dir=directory,prefix='.backup-',delete=False) as f:
  tmp=Path(f.name)
  with contextlib.closing(sqlite3.connect(tmp)) as dst:src.backup(dst,pages=128)
  restore_test(tmp);os.fsync(f.fileno());tmp.replace(dest)
 return dest
if __name__=='__main__':
 os.umask(0o077);p=backup(BASE/'desk.sqlite',BASE/'backups','--initial' in sys.argv);print(p.name,'integrity and restore verified',restore_test(p),'tables',p.stat().st_size,'bytes')
