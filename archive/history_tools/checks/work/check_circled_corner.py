from pathlib import Path
import json
import numpy as np
from PIL import Image

root=Path(__file__).resolve().parents[1]
match=json.loads((root/'work/circled_point_match.json').read_text(encoding='utf-8'))[0]
scale=match['zoom']; x,y=match['matched_anchor_px']
image=Image.open(root/'outputs/agent_example/bottom_overlay.png')
crop=image.transform((140,151),Image.Transform.AFFINE,(1/scale,0,x-60/scale,0,1/scale,y-50/scale),Image.Resampling.BICUBIC)
crop.save(root/'work/matched_circle_crop.png')
data=json.loads((root/'work/vector_paths.json').read_text(encoding='utf-8'))
paths=data['paths'] if isinstance(data,dict) and 'paths' in data else data
print('vector data',type(paths).__name__,len(paths))
if isinstance(paths,dict):print('keys',list(paths)[:20]);raise SystemExit
p=np.array(match['source_endpoint'][-2:]); nearby=[]
for path in paths:
    if path.get('id')==231:continue
    for k,sub in enumerate(path.get('subpaths',[])):
        v=np.array(sub,dtype=float)
        if np.any(p<v.min(axis=0)-.5) or np.any(p>v.max(axis=0)+.5):continue
        for index,(a,b) in enumerate(zip(v[:-1],v[1:])):
            d=b-a; length=np.dot(d,d)
            t=0 if length<1e-20 else float(np.clip(np.dot(p-a,d)/length,0,1))
            q=a+t*d; distance=float(np.linalg.norm(q-p))
            if distance<.5:
                nearby.append({'path':path.get('id'),'sub':k,'edge':index,'paint':path.get('op'),
                   'stroke':path.get('stroke'),'fill':path.get('fill'),'distance_form':distance,
                   'closest':q.tolist(),'a':a.tolist(),'b':b.tolist()})
nearby.sort(key=lambda r:r['distance_form'])
(root/'work/corner_nearby_vectors.json').write_text(json.dumps(nearby,indent=2),encoding='utf-8')
print(json.dumps(nearby[:12],indent=2))
