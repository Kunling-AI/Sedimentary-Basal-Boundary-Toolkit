"""Check functional catalog, preserved geometry and share-package boundaries."""
from pathlib import Path
import hashlib,importlib.util,json,tempfile,zipfile
ROOT=Path(__file__).resolve().parents[1]
catalog=json.loads((ROOT/'config/tool_catalog.json').read_text(encoding='utf-8'))
assert len(catalog['groups'])==10
for group in catalog['groups']:
    for tool in group['tools']:
        assert (ROOT/tool['path']).is_file(),tool
        assert tool['path'] in catalog['readable_files'],tool
for relative in catalog['readable_files']:
    assert (ROOT/relative).is_file(),relative
    assert not relative.startswith('runtime/')
snapshot=json.loads((ROOT/'config/SOURCE_SNAPSHOT.json').read_text(encoding='utf-8'))
source_map={row['path']:row for row in json.loads((ROOT/'SOURCE_MAP.json').read_text(encoding='utf-8'))['files']}
preserved=0;adapted=[]
for row in snapshot['copied_files']:
    if row['path'].startswith('src/engine/'):
        current=hashlib.sha256((ROOT/row['path']).read_bytes()).hexdigest()
        if current==row['source_sha256']:
            assert source_map[row['path']]['status']=='unchanged_copy';preserved+=1
        else:
            assert source_map[row['path']]['status']=='adapted';adapted.append(row['path'])
assert preserved+len(adapted)==10
assert set(adapted)=={'src/engine/auto_paper.py','src/engine/centerline_geometry.py','src/engine/ocr_words.ps1','src/engine/point_table.py','src/engine/run_agent.py','src/engine/validated_bottom.py','src/engine/validated_review.html'}
spec=importlib.util.spec_from_file_location('toolkit_pack',ROOT/'tools/package_toolkit.py')
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
assert not module.include(ROOT/'runtime/private/model_api.json')
assert not module.include(ROOT/'.env')
assert module.include(ROOT/'src/model_api/client.py')
# File selection assertions cover all sharing boundaries without recompressing 100MB per check.
files=[p.relative_to(ROOT).as_posix() for p in ROOT.rglob('*') if module.include(p)]
assert not any(name.startswith('runtime/') or '__pycache__' in name for name in files)
assert 'skills/sediment-bottom-agent/SKILL.md' in files
print(f"PASS: {len(catalog['groups'])} categories, {sum(len(g['tools']) for g in catalog['groups'])} current tools, {preserved} preserved + {len(adapted)} provenance-marked adapted engine files, and runtime-free share selection.")
