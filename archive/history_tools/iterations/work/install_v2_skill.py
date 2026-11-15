from pathlib import Path
import hashlib
import json
import shutil

root=Path(__file__).resolve().parents[1]
source=root/'outputs/sediment-bottom-agent'
installed=root/'.agents/skills/sediment-bottom-agent'
installed.mkdir(parents=True,exist_ok=True);installed_root=installed.resolve();manifest=[]
for path in source.rglob('*'):
    if not path.is_file() or '__pycache__' in path.parts:continue
    target=installed/path.relative_to(source)
    assert target.resolve().is_relative_to(installed_root),target
    target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(path,target)
    digest=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
    assert digest(path)==digest(target)
    manifest.append({'file':str(path.relative_to(source)),'sha256':digest(target)})
report={'installed':True,'algorithm':'all-intersections-validated-nearest-v3','root':str(installed),
        'files':manifest,'verification':'all delivered skill files match installed copies'}
(root/'outputs/智能体安装状态.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
guide=root/'outputs/智能体使用说明.md'
text=guide.read_text(encoding='utf-8').replace('独立工作区已安装技能是否同步，以本次交付说明为准。',
          '当前工作区已安装的 sediment-bottom-agent 已同步为 v3，并逐文件检查与交付版本一致。')
guide.write_text(text,encoding='utf-8')
print(json.dumps({'installed':True,'files':len(manifest),'algorithm':report['algorithm']},ensure_ascii=False))
