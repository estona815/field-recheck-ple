"""Compare several route lengths on the same recovered plan before exporting a script."""
import json
from pathlib import Path
from plan_reader import read_sheets
from hall_layout import audit,background,route

def candidates(files):
    p=read_sheets(files)
    fixed=background(p)
    output=[]
    for i,reserve in enumerate((.98,.88,.93)):
        solids=fixed+route(p,reserve)
        evidence=audit(p,solids)
        data=dict(bounds=[p['w'],p['h'],*p['notch']],solids=solids)
        desc=dict(index=i,**evidence)
        output.append((desc,data))
    return output

def script(data):
    src=Path(__file__).with_name('hall_ifc.py').read_text()
    content=json.dumps(data,sort_keys=True,allow_nan=False,separators=(',',':'))
    src+='\nDATA=json.loads('+repr(content)+')\n'
    src+="""
if __name__=='__main__':
    out=Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).with_name('model.ifc')
    build(DATA,out)
"""
    return src.encode()

