"""Run by profile-scoped, script-only Hermes jobs. Never sends messages directly."""
from pathlib import Path
import datetime as dt,time,os,sys,fcntl,json,re,subprocess,tempfile
import reports,modules,maintain
ROOT=Path(__file__).resolve().parent;HOME=ROOT.parents[1];RUNTIME=ROOT/'private'

def atomic(path,content):
 with tempfile.NamedTemporaryFile(mode='w',dir=path.parent,delete=False) as f:
  f.write(content);f.flush();os.fsync(f.fileno());tmp=Path(f.name)
 tmp.replace(path)
def dispatch(state,root,evaluate):
 root.mkdir(exist_ok=True,mode=0o700);p=root/'ledger.json'
 with (root/'alerts.lock').open('a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX);ledger=json.loads(p.read_text()) if p.exists() else {}
  msg=evaluate(state,state['now'],ledger)
  if msg and (len(msg)>4200 or re.search(r'(?i)MEDIA\s*:|@(?:image|file)\s*:|::[a-z]+\s*\{|\[SILENT\]|[\x00-\x08\x0b-\x1f]',msg)):return ''
  atomic(p,json.dumps(ledger,allow_nan=False));return msg

def refresh(key):
 if key not in ('intel','scanner'):raise ValueError()
 target=ROOT.parent/key
 if target.is_symlink() or not (target/'run.py').is_file():raise RuntimeError('Source not installed')
 with (RUNTIME/(key+'.lock')).open('a') as lock:
  try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
  except BlockingIOError:return
  env={'PATH':'/usr/bin:/bin:/opt/homebrew/bin','HOME':str(Path.home()),'HERMES_HOME':str(HOME),'TMPDIR':str(HOME/'cache/scratch'),'LANG':'en_US.UTF-8','PYTHONDONTWRITEBYTECODE':'1'}
  start=time.time();subprocess.run([sys.executable,'run.py'],cwd=target,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=420,check=True)
  val=modules.load(key)
  if val['status'] not in ('partial','ok') or (target/'latest.json').stat().st_mtime<start-3:raise RuntimeError('No fresh coverage')

def task(job):
 if job=='backup':maintain.backup(ROOT/'desk.sqlite',ROOT/'backups');return ''
 if job in ('intel','scanner'):refresh(job);return ''
 import service
 if job=='alerts':
  import alerts,research
  research.hot(service.db,alert=True)
  return dispatch(service.snapshot(True),RUNTIME,alerts.evaluate)
 if job not in reports.FOCUS:raise ValueError('Invalid run')
 return reports.build(job,service.snapshot(),ROOT/'reports')
if __name__=='__main__':
 os.umask(0o077);RUNTIME.mkdir(mode=0o700,exist_ok=True);key=sys.argv[1]
 if os.environ.get('HERMES_HOME') and Path(os.environ['HERMES_HOME']).resolve()!=HOME:raise SystemExit(2)
 try:
  out=task(key);status='emitted' if out else 'quiet'
 except Exception as e:
  status='withheld: '+type(e).__name__;out=''
 atomic(RUNTIME/(key+'.status'),json.dumps({'at':int(time.time()),'status':status}))
 if status.startswith('withheld'):raise SystemExit(1)
 if out:print(out)
