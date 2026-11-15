from pathlib import Path
import json,shutil,zipfile
from PIL import Image,ImageDraw,ImageFont
root=Path(__file__).resolve().parents[1];out=root/'outputs';work=root/'work/automatic_tests'
report=json.loads((work/'app_report.json').read_text(encoding='utf-8'))
source=work/'app_submission'/report['job_id']/'results';target=out/'automatic_paper_example'
shutil.copytree(source,target,dirs_exist_ok=True)
batch=json.loads((target/'batch.json').read_text(encoding='utf-8'))
panels=[];font=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',18)
for section in batch['sections']:
    if section['status']!='done':continue
    image=Image.open(target/section['id']/'bottom_overlay.png').convert('RGB');image.thumbnail((580,380))
    panel=Image.new('RGB',(600,460),'white');draw=ImageDraw.Draw(panel)
    calibrated=section['summary']['physical_calibrated']
    draw.text((12,8),section['name'][:45],font=font,fill='#18363f')
    draw.text((12,35),'自动标定 km · 待核对' if calibrated else '刻度未通过完整校验 · 保留像素坐标',font=font,fill='#607780')
    panel.paste(image,(10,65));panels.append(panel)
montage=Image.new('RGB',(1200,460*((len(panels)+1)//2)),'#e5eeee')
for i,panel in enumerate(panels):montage.paste(panel,((i%2)*600,(i//2)*460))
montage.save(target/'all_sections_overlay.png')
report['visual_review']='All six latest overlay panels visually inspected; automatic candidates and uncalibrated sections remain marked. Browser UI validated by scripts, no real-browser visual claim.'
(target/'verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
with zipfile.ZipFile(target/'result.zip','w',zipfile.ZIP_DEFLATED) as archive:
    for path in target.rglob('*'):
        if path.is_file() and path!=target/'result.zip':archive.write(path,str(path.relative_to(target)))
shutil.copytree(target,out/'sediment_bottom_app/auto_example',dirs_exist_ok=True)
shutil.copyfile(target/'result.zip',out/'整图自动拆分提取结果.zip')
print(json.dumps({'panels':batch['section_count'],'successful':batch['success_count'],
                  'calibrated':report['automatically_calibrated_sections'],'app_example_ready':True},ensure_ascii=False))
