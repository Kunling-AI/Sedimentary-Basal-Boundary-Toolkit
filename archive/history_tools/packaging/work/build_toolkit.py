"""Create a separate toolkit; leave the verified source unchanged."""
from pathlib import Path
import hashlib, json, shutil
ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/'沉积底界提取_整理交付'
TARGET=ROOT/'沉积底界工具合集'
if TARGET.exists(): raise SystemExit('Target already exists; inspect instead of overwriting.')
TARGET.mkdir();records=[]
for source in sorted(SOURCE.rglob('*')):
    if not source.is_file(): continue
    relative=source.relative_to(SOURCE)
    if relative.parts[0]=='runtime' or '__pycache__' in relative.parts: continue
    if relative.as_posix() in ('MANIFEST.json','SOURCE_MAP.json'): continue
    target=TARGET/relative;target.parent.mkdir(parents=True,exist_ok=True)
    shutil.copy2(source,target)
    records.append({'path':relative.as_posix(),'source':str(source),'source_sha256':hashlib.sha256(source.read_bytes()).hexdigest()})
for name in ('runtime','src/model_api','src/web','config','workflows','skills/sediment-bottom-agent'):
    (TARGET/name).mkdir(parents=True,exist_ok=True)
(TARGET/'config/SOURCE_SNAPSHOT.json').write_text(json.dumps({'source_root':str(SOURCE),'collection_root':str(TARGET),'copied_files':records,'note':'Source snapshot remains unchanged; adaptations recorded separately.'},ensure_ascii=False,indent=2),encoding='utf-8')
for relative in ('src/app.py','src/index.html','start.ps1','tools/verify_delivery.py'):
    path=TARGET/relative
    text=path.read_text(encoding='utf-8-sig').replace('20261019-organized-v1','20261025-toolkit-api-v1')
    if relative=='start.ps1':text=text.replace('[int]$Port = 8891','[int]$Port = 8892')
    path.write_text(text,encoding='utf-8-sig' if path.suffix=='.ps1' else 'utf-8')
print(json.dumps({'target':str(TARGET),'copied_files':len(records)},ensure_ascii=False))
