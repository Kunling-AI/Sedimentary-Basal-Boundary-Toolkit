from pathlib import Path
import json
from PIL import Image,ImageDraw,ImageFont
root=Path(__file__).resolve().parents[1];old=root/'outputs/中心定位与断层约束修正版';new=root/'work/micro_bends'
font=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',19)
im=Image.new('RGB',(1500,1290),'white');d=ImageDraw.Draw(im)
for i in range(6):
    ident=f'section_{i+1:02d}';p=Image.open(new/ident/'bottom_overlay.png').convert('RGB');p.thumbnail((730,380))
    x=(i%2)*750;y=(i//2)*430;im.paste(p,(x+5,y+38));d.text((x+10,y+4),ident,font=font,fill='#18363f')
im.save(new/'all_sections_overlay.png')
im=Image.new('RGB',(1100,1400),'white');d=ImageDraw.Draw(im)
for i,(label,box) in enumerate([('断层拐角',(175,260,230,340)),('陡直断层段',(635,480,685,570)),('左侧边缘',(0,96,35,160)),('右侧边缘',(1265,0,1303,100))]):
    for j,(folder,side) in enumerate([(old,'清理前'),(new,'去除小回折后')]):
        p=Image.open(folder/'section_02/source_preview.png').convert('RGB');draw=ImageDraw.Draw(p)
        g=json.loads((folder/'section_02/graph.json').read_text(encoding='utf-8'));nodes={n['node_id']:n for n in g['nodes']}
        for e in g['edges']:
            a,b=(nodes[e[k]] for k in ('from_node','to_node'));draw.line([(a['pixel_x'],a['pixel_y']),(b['pixel_x'],b['pixel_y'])],fill='#00afe1',width=1)
        for n in g['nodes']:
            x,y=n['pixel_x'],n['pixel_y'];draw.ellipse([x-.6,y-.6,x+.6,y+.6],fill='#c026d3')
        p=p.crop(box);ratio=min(520/p.width,285/p.height);p=p.resize((round(p.width*ratio),round(p.height*ratio)),Image.Resampling.NEAREST)
        im.paste(p,(j*550+10,i*350+45));d.text((j*550+10,i*350+8),label+' · '+side,font=font,fill='#18363f')
im.save(new/'centered_comparison.png')
print('Created six-panel montage and enlarged point/line comparison.')
