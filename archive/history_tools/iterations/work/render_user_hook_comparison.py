from pathlib import Path
import json
from PIL import Image,ImageDraw,ImageFont
root=Path(__file__).resolve().parents[1];old=root/"outputs/中心定位与断层约束修正版";new=root/"work/micro_bends"
matches=json.loads((new/"user_hook_locations.json").read_text(encoding="utf-8"))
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
