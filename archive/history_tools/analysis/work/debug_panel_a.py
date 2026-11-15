exec((__import__('pathlib').Path(__file__).with_name('test_split_and_calibration.py')).read_text(encoding='utf-8').split('boxes,method=auto_paper.detect_panels(im)')[0])
preview=json.loads((work/'pdf_preview.json').read_text(encoding='utf-8'));page=Image.open(preview['local_path'])
import numpy as np
dark=np.asarray(page.convert('RGB')).max(axis=2)<85
for y in range(1070,1390):
    for a,b in auto_paper.auto_prepare.runs(dark[y]):
        if b-a>600:print(y,a,b,'side support',dark[1092:1368,max(0,int(a)-2):int(a)+3].mean(axis=0).max(),dark[1092:1368,int(b)-2:int(b)+3].mean(axis=0).max())
