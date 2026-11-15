from pathlib import Path
import ast
import hashlib
import json
import re
import shutil
import zipfile

root=Path(__file__).resolve().parents[1]; skill=root/'outputs/sediment-bottom-agent'
entry=(skill/'SKILL.md').read_text(encoding='utf-8')
match=re.match(r'^---\n(.*?)\n---\n',entry,re.S); assert match
front={}
for line in match[1].splitlines():
    key,value=line.split(':',1); value=value.strip()
    front[key]=json.loads(value) if value.startswith('"') else value
assert front['name']=='sediment-bottom-agent'
assert re.fullmatch('[a-z0-9-]{1,64}',front['name'])
assert isinstance(front['description'],str) and 0<len(front['description'])<=1024
assert '[TODO:' not in entry and 'run_agent.py' in entry
for target in re.findall(r'\]\((references/[^)]+)\)',entry): assert (skill/target).is_file()
yaml=(skill/'agents/openai.yaml').read_text(encoding='utf-8')
assert yaml.startswith('interface:\n')
interface={}
for line in yaml.splitlines()[1:]:
    key,value=line.strip().split(':',1); interface[key]=json.loads(value.strip())
assert '$sediment-bottom-agent' in interface['default_prompt']
assert 25<=len(interface['short_description'])<=64
for file in (skill/'scripts').glob('*.py'):
    ast.parse(file.read_text(encoding='utf-8'),filename=str(file))
# The real adapter output must agree with the corrected and visually inspected figure.
reference=root/'outputs/bottom_up/bottom_overlay.png'
example=root/'outputs/agent_example/bottom_overlay.png'
assert reference.read_bytes()==example.read_bytes()
meta_file=root/'outputs/agent_example/run_metadata.json'
metadata=json.loads(meta_file.read_text(encoding='utf-8'))
assert metadata['continuous_point_count']==1371
metadata['review_status']='visual_overlay_checked'
metadata['review_evidence']='Output PNG is byte-identical to the corrected image visually inspected in this conversation.'
meta_file.write_text(json.dumps(metadata,ensure_ascii=False,indent=2),encoding='utf-8')
(root/'outputs/agent_example/review_notes.md').write_text('''# 本次核对记录

状态：叠加图已目视核对。

来源：Yu 2026 原论文 Fig.9e，截图阶段 End Liulang Fm.。
方法：从下向上逐道首交点，地层多边形外轮廓兜底。
右端：已保留与地层外缘重合的断层段；白色空区中的断层尾端未纳入。
标定：沿用已检查的原截图图框、10 km 比例尺及图示深度刻度；换图需重做。
来源切换：48 条拼接记录不等于 48 条断层；28 个内部插值点单独标记。
地理起点：缺少可靠控制点，经纬度留空。
限制：当前技能尚未经过另一篇真实论文的完整端到端提取验证；通用模式已用合成边界测试。交互页未完成真实浏览器截图验证。
''',encoding='utf-8')
report={'skill_frontmatter_and_interfaces':'valid controlled YAML subset',
        'linked_resources':'all present','python_syntax':'passed',
        'bundled_quick_validator':'attempted; unavailable because PyYAML is absent in bundled Python',
        'behavior_tests':['vector first-hit and calibration','raster exclusion and line centering',
                          'missing traces','single continuous polyline','batch failure isolation',
                          'PDF color invariance','right outer boundary included'],
        'real_example_point_count':1371,'real_example_overlay':'visual check and byte equality passed',
        'other_real_paper_end_to_end_tested':False,'browser_interaction_visually_tested':False}
(root/'outputs/智能体验证记录.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
install=root/'.agents/skills/sediment-bottom-agent'
assert install.resolve().is_relative_to(root.resolve())
if not install.exists():
    shutil.copytree(skill,install,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
for source in skill.rglob('*'):
    if source.is_file() and '__pycache__' not in source.parts:
        target=install/source.relative_to(skill)
        assert hashlib.sha256(source.read_bytes()).digest()==hashlib.sha256(target.read_bytes()).digest()
archive=root/'outputs/沉积底界智能体.zip'
with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
    for source in skill.rglob('*'):
        if source.is_file() and '__pycache__' not in source.parts and source.suffix!='.pyc':
            z.write(source,Path(skill.name)/source.relative_to(skill))
with zipfile.ZipFile(archive) as z: assert z.testzip() is None
print('PASS: package structure, UTF-8 metadata, script syntax, real adapter overlay; skill installed in workspace; ZIP verified.')
