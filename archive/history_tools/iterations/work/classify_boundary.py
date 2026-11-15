import json
import numpy as np
from PIL import Image, ImageDraw
from pathlib import Path
root=Path(__file__).resolve().parents[1]
paths=json.loads((root/'work/vector_paths.json').read_text())
sc=16
mask=Image.new('L',(int(439.669*sc)+3,int(359.127*sc)+3),0)
d=ImageDraw.Draw(mask)
for p in paths:
    if p['op'] in ('S','s') or max(p['fill'])<.05:
        continue
    gray=max(p['fill'])-min(p['fill'])<.08 and .3<sum(p['fill'])/3<.6
    for s in p['subpaths']:
        d.polygon([(x*sc,y*sc) for x,y in s],fill=1 if gray else 2)
a=np.asarray(mask)
selected=[]
for p in paths:
    if p['op'] not in ('S','s') or max(p['stroke'])>.05:
        continue
    for si,s in enumerate(p['subpaths']):
        v=np.array(s)
        if v[:,0].min()<14 or v[:,0].max()>197 or v[:,1].min()<150 or v[:,1].max()>233 or np.ptp(v[:,0])<1.:
            continue
        v=v[2:-2]
        scores=[]
        for offset in [.25,.4,.6,.9]:
            x=np.rint(v[:,0]*sc).astype(int)
            ya=np.rint((v[:,1]-offset)*sc).astype(int)
            yb=np.rint((v[:,1]+offset)*sc).astype(int)
            scores.append(float(((a[ya,x]==1)&(a[yb,x]==0)).mean()))
        if max(scores)>.7:
            selected.append({'path':p['id'],'subpath':si,'score':max(scores),'first':s[0],'last':s[-1]})
print(json.dumps(selected,indent=2))
(root/'work/selected_boundary.json').write_text(json.dumps(selected),encoding='utf-8')
