"""Script-only Hermes job. Emit one private attachment or silence."""
from pathlib import Path
import datetime as dt, sys, os, json, hashlib
home=Path(__file__).resolve().parents[1]
if Path(os.environ.get('HERMES_HOME',home)).resolve()!=home:
    sys.exit('Wrong profile; briefing withheld.')
sys.path.insert(0,str(home/'workspace'/'desk'))
import morning as m

def report(root,now,rows,baseline):
    path=m.build(root,now,rows,baseline)
    if not path:return ''
    state=json.loads((root/'latest.json').read_text())
    if state['file']!=path.name or hashlib.sha256(path.read_bytes()).hexdigest()!=state['sha256']:
        raise ValueError('Report verification failed')
    if 'No new closes' in '\n'.join(state['brief']):return ''
    return '\n'.join(['Trading Desk · Morning briefing',*state['brief'],'MEDIA:'+str(path)])

if __name__=='__main__':
    try:
        _,baseline=m.read_snapshot(m.BASE/'desk.html')
        rows=m.fetch(dt.datetime.now(m.WIB))
        result=report(m.BASE/'briefs',dt.datetime.now(m.WIB),rows,baseline)
        if result:
            try:
                sys.path.insert(0,str(home/'workspace/live'))
                import modules,reports
                t=int(dt.datetime.now(m.WIB).timestamp())
                state={k:modules.load(k,t) for k in ('intel','scanner')};state['now']=t
                enriched=reports.build('morning',state,home/'workspace/live/reports',result)
            except Exception:
                enriched=result
            if enriched:print(enriched)
    except Exception as e:
        sys.exit(f'Briefing withheld at {dt.datetime.now(m.WIB):%Y-%m-%d %H:%M} WIB. No attachment. '+(str(e)[:300] if isinstance(e,ValueError) else type(e).__name__))
