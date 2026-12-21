import importlib.util
import json
import math
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw
from pypdf import PdfReader

root=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('base',root/'outputs/extract_fig9e.py')
base=importlib.util.module_from_spec(spec); spec.loader.exec_module(base)
reader=PdfReader(next(Path('C:/Users/example/Desktop/Lang2026_jiang/文献/files/63').glob('*.pdf')))
paths=base.parse_form(reader.pages[8]['/Resources']['/XObject']['/I10'].get_object(),reader)
sc=16
mask=Image.new('1',(math.ceil(base.FIGURE_WIDTH*sc)+2,math.ceil(base.FIGURE_HEIGHT*sc)+2))
d=ImageDraw.Draw(mask); included=[]
for p in paths:
    if p['paint_op'] in ('S','s'): continue
    for k,sub in enumerate(p['subpaths']):
        v=np.array(sub['points']); x,y=v.T
        area=abs(np.dot(x,np.roll(y,1))-np.dot(y,np.roll(x,1)))/2
        if (x.min()<base.PANEL[0]-1 or x.max()>base.PANEL[2]+1 or
            y.min()<base.PANEL[1]-1 or y.max()>base.PANEL[3]+1 or area<20): continue
        d.polygon([(a*sc,b*sc) for a,b in v],fill=1)
        included.append((p['path_id'],k))
mask=np.asarray(mask)
selected=[]
for p in paths:
    if p['paint_op'] not in ('S','s','B','B*','b','b*'): continue
    for k,sub in enumerate(p['subpaths']):
        v=np.array(sub['points'])
        if (v[:,0].min()<base.PANEL[0]-.5 or v[:,0].max()>base.PANEL[2]+.2 or
            v[:,1].min()<base.PANEL[1] or v[:,1].max()>base.PANEL[3] or
            np.ptp(v[:,0])<1 or np.min(np.diff(v[:,0])) < -1e-6 or
            abs(v[-1,1]-v[0,1])/np.ptp(v[:,0])>3): continue
        x=np.linspace(v[0,0],v[-1,0],83)[2:-2]; y=np.interp(x,v[:,0],v[:,1])
        scores=[]
        for off in (.25,.4,.6,.9):
            ix=np.rint(x*sc).astype(int); ya=np.rint((y-off)*sc).astype(int); yb=np.rint((y+off)*sc).astype(int)
            scores.append(float((mask[ya,ix]&~mask[yb,ix]).mean()))
        support=max(scores)
        if support>=.85: selected.append((p['path_id'],k,support,v[0].tolist(),v[-1].tolist()))
print(json.dumps({'fills':included,'selected':selected},indent=2))
