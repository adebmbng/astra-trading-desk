"""Standalone interim supervisor, independent of launchctl. LaunchAgent handles future logins."""
import fcntl,signal,subprocess,os,time,sys,json,socket
from pathlib import Path
ROOT=Path(__file__).resolve().parent
def run(root,script,attempts=None,delay=4):
 child=None;stopping=False;count=0;rc=0
 def stop(*args):
  nonlocal stopping
  stopping=True
  if child and child.poll() is None:child.terminate()
 old={k:signal.signal(k,stop) for k in [signal.SIGTERM,signal.SIGINT]}
 try:
  with (root/'.supervisor.lock').open('a') as f:
   fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
   while not stopping and (attempts is None or count<attempts):
    if attempts is None:
     with socket.socket() as sock:
      if sock.connect_ex(('127.0.0.1',18765))==0:return 0
    child=subprocess.Popen([sys.executable,'-B',str(script)],cwd=root,env={'ASTRA_HOST':os.environ.get('ASTRA_HOST',''),'ASTRA_OWNER_SHA256':os.environ.get('ASTRA_OWNER_SHA256',''),'HOME':str(Path.home()),'PATH':'/usr/bin:/bin:/usr/sbin:/sbin','LANG':'en_US.UTF-8'},stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    count+=1;stamp=time.monotonic();(root/'.runtime').write_text(json.dumps(dict(supervisor=os.getpid(),pid=child.pid,start=time.time(),count=count)))
    if stopping:stop()
    rc=child.wait()
    if stopping or (attempts is not None and count>=attempts):break
    time.sleep(delay if attempts or time.monotonic()-stamp>30 else min(delay*count,60))
  return rc
 finally:
  for k,v in old.items():signal.signal(k,v)
if __name__=='__main__':
 os.umask(0o077);sys.exit(run(ROOT,ROOT/'service.py'))
