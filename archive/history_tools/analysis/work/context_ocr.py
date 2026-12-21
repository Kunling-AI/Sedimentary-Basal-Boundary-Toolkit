from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
import numpy as np,subprocess
root=Path(__file__).resolve().parents[1];im=Image.open('C:/Users/example/Desktop/Lang2026_jiang/Lang2026_5_picture.jpg').convert('RGB')
font=ImageFont.truetype('C:/Windows/Fonts/arial.ttf',40)
tiles=[]
for y in [65,180,299,416,533,649,765]:tiles.append(im.crop((32,y-23,90,y+23)))
tiles.append(im.crop((0,55,39,280)).rotate(270,expand=True))
tiles.append(im.crop((760,737,855,779)))
canvas=Image.new('RGB',(1100,100*len(tiles)),'white');d=ImageDraw.Draw(canvas)
for i,tile in enumerate(tiles):
    t=tile.resize((tile.width*2,tile.height*2));canvas.paste(t,(190,i*100));d.text((5,i*100+25),'value',font=font,fill='black');d.text((max(380,t.width+220),i*100+25),'unit',font=font,fill='black')
path=root/'work/automatic_tests/ocr/context.png';canvas.save(path)
p=subprocess.run(['C:/Windows/System32/WindowsPowerShell/v1.0/powershell.exe','-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',str(root/'outputs/sediment_bottom_app/engine/ocr_words.ps1'),'-ImagePath',str(path)],capture_output=True,encoding='utf-8',errors='replace')
print(p.stdout,p.stderr)
