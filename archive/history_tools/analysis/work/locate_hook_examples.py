from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw,ImageFont
root=Path(__file__).resolve().parents[1];old=root/'outputs/中心定位与断层约束修正版';new=root/'work/micro_bends'
paths=['C:/Users/example/AppData/Local/Temp/codex-clipboard-922c7fed-5e16-4070-ae7b-b5618867159b.png',
       'C:/Users/example/AppData/Local/Temp/codex-clipboard-bb5c26f3-91c8-455a-9537-51894181b8b5.png']
matches=[]
for path in paths:
    t=np.asarray(Image.open(path).convert('RGB')).astype('int16');h,w=t.shape[:2]
    cyan=(t[:,:,0]<100)&(t[:,:,1]>100)&(t[:,:,2]>110)
    mask=~cyan;yy,xx=np.where(mask);samples=np.linspace(0,len(xx)-1,65).astype(int);best=[]
    for folder in sorted(old.glob('section_*')):
        a=np.pad(np.asarray(Image.open(folder/'source_preview.png').convert('RGB')).astype('int16'),((30,30),(30,30),(0,0)),constant_values=248);height,width=a.shape[:2]
        score=np.zeros((height-h+1,width-w+1),dtype='int16')
        for i in samples:
            y,x=yy[i],xx[i];delta=np.abs(a[y:y+score.shape[0],x:x+score.shape[1]]-t[y,x]).max(2)
            score+=delta<35
        chosen=np.argpartition(score.ravel(),-20)[-20:]
        for item in chosen:
            y,x=np.unravel_index(item,score.shape);crop=a[y:y+h,x:x+w]
            error=float(np.mean(np.minimum(np.abs(crop-t)[mask],60)**2))
            best.append((error,folder.name,int(x)-30,int(y)-30,w,h))
    matches.append(min(best));print(matches[-1],flush=True)
font=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',20);im=Image.new('RGB',(1200,650*len(matches)),'white');d=ImageDraw.Draw(im)
import json
for i,(_,ident,x,y,w,h) in enumerate(matches):
    for j,(base,label) in enumerate([(old,'清理前'),(new,'清理后')]):
        source=Image.open(base/ident/'source_preview.png').convert('RGB');draw=ImageDraw.Draw(source)
        g=json.loads((base/ident/'graph.json').read_text(encoding='utf-8'));nodes={n['node_id']:n for n in g['nodes']}
        for e in g['edges']:
            a,b=(nodes[e[k]] for k in ('from_node','to_node'));draw.line([(a['pixel_x'],a['pixel_y']),(b['pixel_x'],b['pixel_y'])],fill='#00afe1',width=2)
        from PIL import ImageOps
        p=ImageOps.expand(source,border=30,fill='#fafcfc').crop((x+30,y+30,x+w+30,y+h+30));ratio=min(560/w,580/h);p=p.resize((round(w*ratio),round(h*ratio)),Image.Resampling.NEAREST)
        im.paste(p,(j*600+15,i*650+50));d.text((j*600+15,i*650+10),f'截图{i+1} · {label} · {ident}',font=font,fill='#18363f')
im.save(new/'user_hook_comparison.png')
(new/'user_hook_locations.json').write_text(json.dumps(matches),encoding='utf-8')
