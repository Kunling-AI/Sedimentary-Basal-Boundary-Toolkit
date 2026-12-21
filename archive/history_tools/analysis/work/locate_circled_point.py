from pathlib import Path
import csv
import json
import numpy as np
from PIL import Image

root=Path(__file__).resolve().parents[1]
target=np.array(Image.open('C:/Users/example/AppData/Local/Temp/codex-clipboard-2f704d71-590f-462c-9c26-47343506f423.png').convert('RGB'))
original=np.array(Image.open(root/'outputs/agent_example/bottom_overlay.png').convert('RGB'))
meta=json.loads((root/'outputs/agent_example/run_metadata.json').read_text(encoding='utf-8'))
tf=meta['calibration']['form_to_screenshot']
candidates=[]
for source in meta['source_boundaries']:
    for index in [0,-1]:
        x,y=source['points_form'][index]
        candidates.append((x*tf['sx']+tf['tx'],y*tf['sy']+tf['ty'],source['source_segment_id'],index,x,y))
yy,xx=np.indices(target.shape[:2]); red=(target[:,:,0]>140)&(target[:,:,1]<115)&(target[:,:,2]<130)
use=(xx%3==0)&(yy%3==0)&~red
tx,ty=xx[use],yy[use]; colors=target[use].astype(float)
weights=np.ones(len(colors)); weights[(colors[:,2]>colors[:,0]+25)]=4
weights[colors.max(axis=1)<50]=4
offsets=np.array([(dx,dy) for dx in np.arange(-3,3.01,1.5) for dy in np.arange(-3,3.01,1.5)])
best=[]
for candidate in candidates:
    cx,cy,*info=candidate
    for scale in np.arange(.7,6.01,.1):
        gx=np.rint(cx+(tx[None,:]-60)/scale+offsets[:,0,None]).astype(int)
        gy=np.rint(cy+(ty[None,:]-50)/scale+offsets[:,1,None]).astype(int)
        good=(gx.min(axis=1)>=0)&(gx.max(axis=1)<original.shape[1])&(gy.min(axis=1)>=0)&(gy.max(axis=1)<original.shape[0])
        if not good.any():continue
        samples=original[gy[good],gx[good]].astype(float)
        differences=np.minimum(np.abs(samples-colors[None,:,:]).mean(axis=2),90)
        scores=(differences*weights).sum(axis=1)/weights.sum()
        index=int(np.argmin(scores)); offset=offsets[good][index]
        best.append((float(scores[index]),float(scale),float(cx+offset[0]),float(cy+offset[1]),candidate))
best.sort(key=lambda x:x[0])
with (root/'outputs/agent_example/bottom_continuous.csv').open(encoding='utf-8-sig') as stream:rows=list(csv.DictReader(stream))
report=[]
for score,scale,x,y,candidate in best[:5]:
    nearest=sorted(rows,key=lambda r:np.hypot(float(r['pixel_x'])-candidate[0],float(r['pixel_y'])-candidate[1]))[:3]
    report.append({'score':score,'zoom':scale,'matched_anchor_px':[x,y],'source_endpoint':candidate,'nearest_rows':nearest})
(root/'work/circled_point_match.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(report[:1],ensure_ascii=False,indent=2))
