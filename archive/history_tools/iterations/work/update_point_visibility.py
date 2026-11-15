"""Update existing review artifacts and the editable output generators."""
from pathlib import Path
import re
import zipfile

root=Path(__file__).resolve().parents[1]; outputs=root/'outputs'
draw="""function draw(){
canvas.width=image.width;canvas.height=image.height;
canvas.style.width=image.width*Number(document.getElementById('zoom').value)+'px';
canvas.style.height=image.height*Number(document.getElementById('zoom').value)+'px';
ctx.drawImage(image,0,0);ctx.globalAlpha=Number(document.getElementById('alpha').value);
if(document.getElementById('visible').checked){
 for(const s of segments){ctx.beginPath();s.points.forEach((p,i)=>i?ctx.lineTo(p[0],p[1]):ctx.moveTo(p[0],p[1]));ctx.strokeStyle='white';ctx.lineWidth=5;ctx.stroke();ctx.strokeStyle='#00afe1';ctx.lineWidth=2.5;ctx.stroke();}
}
if(document.getElementById('dots').checked||document.getElementById('edit').checked){
 ctx.fillStyle='#c026d3';ctx.strokeStyle='white';ctx.lineWidth=0.9;
 for(const s of segments){for(const p of s.points){ctx.beginPath();ctx.arc(p[0],p[1],2.5,0,2*Math.PI);ctx.fill();ctx.stroke();}}
}
ctx.globalAlpha=1;
}"""
targets=list(outputs.rglob('*review*.html'))
targets += [outputs/'extract_fig9e.py',outputs/'sediment-bottom-agent/scripts/extract_fig9e.py',
            outputs/'sediment_bottom_app/engine/extract_fig9e.py']
for path in targets:
    source=path.read_text(encoding='utf-8')
    changed,count=re.subn(r'function draw\(\)\{.*?\n(?=function coordinate)',lambda _:draw+'\n',source,flags=re.S)
    assert count==1,(path,count)
    changed=changed.replace('checked> 显示底界</label>','checked> 显示底界（青色）</label>')
    changed=changed.replace('> 显示采样点</label>','> 显示采样点（紫红）</label>')
    path.write_text(changed,encoding='utf-8')
example=outputs/'sediment_bottom_app/example'
with zipfile.ZipFile(example/'result.zip','w',zipfile.ZIP_DEFLATED) as archive:
    for path in example.iterdir():
        if path.is_file() and path.name!='result.zip':archive.write(path,path.name)
skill=outputs/'sediment-bottom-agent'
with zipfile.ZipFile(outputs/'沉积底界智能体.zip','w',zipfile.ZIP_DEFLATED) as archive:
    for path in skill.rglob('*'):
        if path.is_file() and '__pycache__' not in path.parts:archive.write(path,str(path.relative_to(outputs)))
with zipfile.ZipFile(outputs/'逐道扫描_底界提取结果.zip','w',zipfile.ZIP_DEFLATED) as archive:
    for name in ['extract_fig9e.py','extract_bottom_up.py']:archive.write(outputs/name,name)
    for path in (outputs/'bottom_up').iterdir():
        if path.is_file():archive.write(path,'bottom_up/'+path.name)
page=(outputs/'sediment_bottom_app/index.html').read_text(encoding='utf-8')
(root/'work/app_ui_check.js').write_text(page.split('<script>',1)[1].split('</script>',1)[0],encoding='utf-8')
print('updated point visibility in',len(targets),'review artifacts and generators')
