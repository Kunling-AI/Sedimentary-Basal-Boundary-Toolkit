"""Record this project snapshot. Do not run to conceal unexpected changes."""
from pathlib import Path
from datetime import datetime,timezone,timedelta
import hashlib,json
from package_toolkit import include
ROOT=Path(__file__).resolve().parents[1]
def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(1048576),b''):h.update(block)
    return h.hexdigest()
files=[]
for p in sorted(ROOT.rglob('*')):
    if not include(p):continue
    relative=p.relative_to(ROOT)
    if p.name=='MANIFEST.json':continue
    files.append({'path':relative.as_posix(),'bytes':p.stat().st_size,'sha256':sha(p)})
data={'schema':'organized-sediment-delivery-v1','created_at':datetime.now(timezone(timedelta(hours=8))).isoformat(timespec='seconds'),
      'file_count':len(files),'bytes':sum(f['bytes'] for f in files),'files':files}
(ROOT/'MANIFEST.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'manifest_files':len(files),'bytes':data['bytes']}))
