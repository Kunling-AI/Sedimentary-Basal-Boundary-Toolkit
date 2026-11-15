from pathlib import Path
from datetime import datetime,timezone,timedelta
import hashlib,json,re,subprocess,sys,zipfile

ROOT=Path(__file__).resolve().parents[1];DEST=ROOT/'沉积底界提取_整理交付'
def load(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
test=load(DEST/'runtime/tests/test_results.json');assert test['passed'] and not test['skipped']
engine=[]
for original in sorted((ROOT/'outputs/sediment_bottom_app/engine').iterdir()):
    if original.is_file() and original.suffix in ['.py','.html','.ps1']:
        target=DEST/'src/engine'/original.name;same=sha(original)==sha(target)
        assert same;engine.append({'file':original.name,'unchanged':same,'sha256':sha(target)})
results=[]
for source,folder in [(ROOT/'outputs/论文核实后的结果',DEST/'results/current'),(ROOT/'outputs/agent_example_v2',DEST/'results/native_reference')]:
    graphs=list(folder.glob('section_*/graph.json')) if (folder/'batch.json').exists() else [folder/'graph.json']
    for graph in graphs:
        old=source/graph.relative_to(folder);assert graph.read_bytes()==old.read_bytes()
        spec=load(graph)['point_table_spec'];csv=graph.with_name(spec['filename'])
        assert csv.read_bytes()==(old.parent/csv.name).read_bytes()
        results.append({'folder':graph.parent.relative_to(DEST).as_posix(),'graph_and_coordinates_unchanged':True,'csv_sha256':sha(csv)})
report={'organized_at':datetime.now(timezone(timedelta(hours=8))).isoformat(timespec='seconds'),
    'root':str(DEST),'test_suite':test,'engine_file_checks':engine,'result_checks':results,
    'algorithm_and_existing_coordinates_unchanged':True,
    'adapted_files':'app.py/index.html/start.ps1 and test paths only; distinct build 20261019-organized-v1',
    'known_reference_difference':'原生单图核对页动态补充connection_unconfirmed原因，固定CSV的notes没有该后缀。检查严格限定此说明差异；当前六图逐字段一致；原始点表未重写。',
    'packaging':'Only the readable project snapshot; runtime/test artifacts and external historical file bodies excluded.',
    'not_performed':'未启动新的网页服务、未重新处理真实论文图像、未调用模型API、未同步已安装技能、未发布公网服务。'}
(DEST/'docs/evidence/整理验证.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
known={p['target']:p for p in load(DEST/'SOURCE_MAP.json')['files']}
# Record path-only test adaptation missed in the first draft explicitly.
known['tests/test_frame.py']['adaptation']='Import, fixture and all report paths adapted to runtime/tests/; assertions unchanged.'
mapping=load(DEST/'SOURCE_MAP.json');mapping['files']=list(known.values())
(DEST/'SOURCE_MAP.json').write_text(json.dumps(mapping,ensure_ascii=False,indent=2),encoding='utf-8')
for path in [DEST/'index.html']+list((DEST/'docs').glob('*.md'))+[DEST/'README.md']:
    text=path.read_text(encoding='utf-8')
    links=re.findall(r'(?:href="([^"]+)"|\]\(([^)]+)\))',text)
    for pair in links:
        target=(pair[0] or pair[1]).split('#',1)[0]
        if not target or '://' in target:continue
        assert (path.parent/target).exists(),(path,target)
subprocess.run([sys.executable,'-X','utf8','-B',str(DEST/'tools/generate_manifest.py')],check=True)
subprocess.run([sys.executable,'-X','utf8','-B',str(DEST/'tools/verify_delivery.py')],check=True)
archive=ROOT/'outputs/沉积底界提取_整理交付.zip'
with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
    for path in sorted(DEST.rglob('*')):
        if not path.is_file():continue
        relative=path.relative_to(DEST)
        if relative.parts[0]=='runtime' or '__pycache__' in relative.parts:continue
        z.write(path,(Path(DEST.name)/relative).as_posix())
with zipfile.ZipFile(archive) as z:
    assert z.testzip() is None
    assert not any('/runtime/' in p or '/__pycache__/' in p for p in z.namelist())
    assert DEST.name+'/README.md' in z.namelist()
manifest=load(DEST/'MANIFEST.json')
summary={'folder':str(DEST),'readme':str(DEST/'README.md'),'offline_navigation':str(DEST/'index.html'),
    'source':str(DEST/'src'),'file_count':manifest['file_count'],'bytes':manifest['bytes'],
    'zip':str(archive),'zip_bytes':archive.stat().st_size,'checks_passed':len(test['checks']),
    'original_engine_files_unchanged':len(engine),'original_results_unchanged':len(results)}
(ROOT/'outputs/代码整理交付说明.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(summary,ensure_ascii=False))
