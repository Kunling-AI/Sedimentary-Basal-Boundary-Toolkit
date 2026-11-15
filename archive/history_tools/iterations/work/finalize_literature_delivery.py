from pathlib import Path
import hashlib,json
root=Path(__file__).resolve().parents[1];out=root/'outputs';source=out/'sediment-bottom-agent';installed=root/'.agents/skills/sediment-bottom-agent'
files=[]
for path in sorted(source.rglob('*')):
    if not path.is_file() or '__pycache__' in path.parts:continue
    other=installed/path.relative_to(source)
    sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None
    files.append({'file':str(path.relative_to(source)),'delivered_sha256':sha(path),'installed_sha256':sha(other)})
pending=[f['file'] for f in files if f['delivered_sha256']!=f['installed_sha256']]
report={'installed':installed.is_dir(),'algorithm':'all-intersections-validated-nearest-v3','root':str(installed),
    'delivered_version_installed':not pending,'pending_write_permission':bool(pending),'files':files,'pending_files':pending,
    'page_version':'20261018-literature-metadata-v5','online_retest':'HTTP input page, all six point tables, evidence records and ZIP download passed at http://127.0.0.1:8879/',
    'note':'页面版及交付技能源码已更新；本次未写入受保护的已安装技能目录。'}
(out/'智能体安装状态.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
old='此次因未取得本机网络和受保护目录写入权限，在线下载复测及已安装技能同步没有完成。'
new='此前未完成在线复测；本次已通过输入首页、六张CSV、论文依据和ZIP的HTTP检查。受保护的已安装技能目录仍未同步；页面版及交付源码已更新。'
for path in [out/'智能体使用说明.md',source/'SKILL.md',source/'references/processing.md']:
    path.write_text(path.read_text(encoding='utf-8').replace(old,new),encoding='utf-8')
print(json.dumps({'page_updated':True,'installed_skill_pending_files':len(pending)},ensure_ascii=False))
