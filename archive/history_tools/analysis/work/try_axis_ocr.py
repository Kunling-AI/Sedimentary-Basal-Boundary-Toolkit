from pathlib import Path
import json,subprocess
from PIL import Image
root=Path(__file__).resolve().parents[1];work=root/'work/automatic_tests/ocr';work.mkdir(exist_ok=True)
image=Image.open('C:/Users/example/Desktop/Lang2026_jiang/Lang2026_5_picture.jpg').convert('RGB')
for name,box,rotation,scale in [('ticks',(33,45,96,790),0,2),('units',(0,55,39,314),90,3),('scale',(670,730,860,790),0,3),('scale2',(660,725,865,790),0,2)]:
    patch=image.crop(box)
    if rotation:patch=patch.rotate(rotation,expand=True)
    patch=patch.resize((patch.width*scale,patch.height*scale));path=work/(name+'.png');patch.save(path)
    p=subprocess.run(['C:/Windows/System32/WindowsPowerShell/v1.0/powershell.exe','-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',str(root/'outputs/sediment_bottom_app/engine/ocr_words.ps1'),'-ImagePath',str(path)],capture_output=True,encoding='utf-8',errors='replace')
    print(name,p.stdout[:2500],p.stderr[:200])
