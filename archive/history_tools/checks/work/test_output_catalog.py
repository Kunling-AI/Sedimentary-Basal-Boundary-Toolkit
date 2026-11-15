from pathlib import Path
import ast,csv,importlib.util,json,types
root=Path(__file__).resolve().parents[1];catalog=root/'outputs/检查总览'
data=json.loads((catalog/'catalog-data.json').read_text(encoding='utf-8'))
assert len(data['sections'])==6 and sum(s['point_count'] for s in data['sections'])==8277
assert data['audit']['depth_missing_panels']==['Fig9f','Fig9a']
assert data['audit']['pending_connections']==9
assert not data['audit']['errors']
paths={f['path'] for f in data['inventory']};assert len(paths)==len(data['inventory'])
for f in data['inventory']:
    assert (root/f['path']).is_file()
    assert '/inputs/' not in f['path'] and not f['path'].endswith('.pdf')
for s in data['sections']:
    assert len(s['fields'])==16 and s['passed']
    assert all(s[k] in paths for k in ['file','review','overlay','source','evidence','graph'])
with (catalog/'全部文件清单.csv').open(encoding='utf-8-sig',newline='') as stream:
    rows=list(csv.reader(stream));assert len(rows)==len(paths)+1
for name in ['serve.py',str(root/'work/build_output_catalog.py')]:
    path=Path(name);path=path if path.is_absolute() else catalog/path
    ast.parse(path.read_text(encoding='utf-8'))
spec=importlib.util.spec_from_file_location('catalog_server',catalog/'serve.py');module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
state=module.extraction_app.State(root/'work/catalog_tests/data')
def get(path,host='127.0.0.1'):
    h=object.__new__(module.Handler);h.server=types.SimpleNamespace(state=state,catalog_paths=paths,catalog_snapshot=data['created_at'])
    h.headers={'Host':host};h.path=path;seen={}
    h.file=lambda p,download=False:seen.update(file=str(p),exists=Path(p).is_file(),download=download)
    h.reply=lambda value,status=200:seen.update(status=status,value=value)
    h.do_GET();return seen
for path in ['/','/tool/','/tool/example-data.js','/catalog-data.json','/catalog-file/检查结果.json','/artifacts/'+data['sections'][0]['review']]:
    assert get(path).get('exists'),(path,get(path))
assert get('/catalog-file/全部文件清单.csv?download=1')['download']
for path in ['/artifacts/outputs/../work/test_output_catalog.py','/artifacts/outputs/%2e%2e/work/test_output_catalog.py',
             '/artifacts/outputs\\..\\work\\test_output_catalog.py','/artifacts/.agents/skills/sediment-bottom-agent/SKILL.md',
             '/catalog-file/serve.py','/artifacts/outputs/sediment_bottom_app/data/current-service.json']:
    assert get(path).get('status')==404,(path,get(path))
assert get('/',host='example.com')['status']==403
report={'inventory_files':len(paths),'files_exist':True,'six_tables_and_8277_points':True,'nine_pending_connections':True,
    'actual_missing_depth_f_and_a':True,'private_inputs_omitted':True,'routing_and_path_boundaries':True}
(root/'work/catalog_tests').mkdir(exist_ok=True)
(root/'work/catalog_tests/offline_checks.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps(report))
