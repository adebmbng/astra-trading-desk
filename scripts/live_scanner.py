import sys,datetime as dt,os
from pathlib import Path
home=Path(__file__).resolve().parents[1]
if Path(os.environ.get('HERMES_HOME',home)).resolve()!=home:sys.exit('Invalid profile')
root=home/'workspace/live'
os.execv(str(root/'.venv/bin/python'),[str(root/'.venv/bin/python'),'-B',str(root/'jobs.py'),'scanner'])
