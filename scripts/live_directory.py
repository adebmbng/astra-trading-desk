"""Daily batch adapter. A failed validation never replaces the last directory."""
from pathlib import Path
import os,sys
home=Path(__file__).resolve().parents[1]
if Path(os.environ.get('HERMES_HOME',home)).resolve()!=home:sys.exit('Wrong profile')
os.umask(0o077)
sys.path.insert(0,str(home/'workspace/live'))
import directory35,research
directory35.sync(research.PATH)
