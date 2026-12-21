from pathlib import Path
import csv,hashlib,json,shutil,sys,zipfile,xml.etree.ElementTree as ET
from PIL import Image
root=Path(__file__).resolve().parents[1];out=root/'outputs';app=out/'sediment_bottom_app'
sys.path.insert(0,str(app/'engine'))
import point_table,validated_bottom,auto_paper
manual=Path('C:/Users/example/Desktop/Lang2026_Fig9_F2_T80_restored_basement_1.csv')
requirement=Path('C:/Users/example/Documents/Codex/2026-10-17/tu/outputs/点坐标表填写要求.xlsx')
manual_hash=hashlib.sha256(manual.read_bytes()).hexdigest()
with manual.open(encoding='utf-8-sig',newline='') as f:
    reader=csv.DictReader(f);reference=reader.fieldnames;manual_rows=list(reader)
with zipfile.ZipFile(requirement) as z:
    ns={'s':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
    strings=[''.join(c.itertext()) for c in ET.fromstring(z.read('xl/sharedStrings.xml')).findall('s:si',ns)]
    sheet=ET.fromstring(z.read('xl/worksheets/sheet1.xml'))
    fields={c.get('r'):(strings[int(c.find('s:v',ns).text)] if c.get('t')=='s' else ''.join(c.find('s:is',ns).itertext()) if c.get('t')=='inlineStr' else c.find('s:v',ns).text if c.find('s:v',ns) is not None else '') for c in sheet.findall('.//s:c',ns)}
    workbook_fields=[fields['B'+str(r)] for r in range(5,21)]
assert reference==workbook_fields==point_table.FIELDS and len(reference)==16
backup=root/'work/table_contract_before';backup.mkdir(exist_ok=True)
def geometry_digest(graph):
    value={k:graph[k] for k in ['nodes','edges','pending','chains']}
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
def migrate(folder):
    graph=json.loads((folder/'graph.json').read_text(encoding='utf-8'));before=geometry_digest(graph)
    meta=json.loads((folder/'run_metadata.json').read_text(encoding='utf-8'))
    config=json.loads((folder/'job.json').read_text(encoding='utf-8')) if (folder/'job.json').exists() else meta['job_config']
    point_table.write_export(config,graph,meta,folder)
    for name in ['metadata.json','run_metadata.json']:(folder/name).write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding='utf-8')
    validated_bottom.render(Image.open(folder/'source_preview.png').convert('RGB'),graph,folder)
    name=meta['point_table']['filename'];expected=[meta['point_table']['x_type'] if c=='chainage_km' else c for c in reference]
    with (folder/name).open(encoding='utf-8-sig',newline='') as stream:
        rows=list(csv.reader(stream));assert rows[0]==expected and {len(row) for row in rows}=={16}
    for alias in point_table.POINT_ALIASES:assert (folder/alias).read_bytes()==(folder/name).read_bytes()
    assert before==geometry_digest(graph),'format repair changed point geometry or connections'
    return meta,{'filename':name,'column_count':16,'fields':expected,'row_count':len(rows)-1,
                 'manual_header_match':expected==reference,'normalized_column_exception':expected[8]=='x_normalized',
                 'point_geometry_unchanged':True,'geometry_sha256':before}
source=out/'去除小回折修正版';target=out/'按手动样表整理的结果'
assert not target.exists(),'Review existing export-fix directory before rerunning.'
shutil.copytree(source,target)
batch=json.loads((target/'batch.json').read_text(encoding='utf-8'));checks=[];expected_rows=[]
for s in batch['sections']:
    folder=target/s['id'];meta,check=migrate(folder);checks.append(dict(section=s['id'],**check))
    s.update(summary=meta,files=sorted(p.name for p in folder.iterdir() if p.is_file()))
    graph=json.loads((folder/'graph.json').read_text(encoding='utf-8'))
    expected_rows.append({'folder':str(folder.relative_to(root)).replace('\\','/'),'filename':check['filename'],
                          'rows':point_table.rows_for(graph,graph['point_table_spec'])})
(target/'batch.json').write_text(json.dumps(batch,ensure_ascii=False,indent=2),encoding='utf-8')
point_table.package_tables(target,batch['sections']);auto_paper.write_batch_review(target,batch)
point_table.package_result(target)
shutil.copyfile(target/'point_tables.zip',out/'按手动样表_六剖面标准CSV.zip')
with zipfile.ZipFile(target/'point_tables.zip') as archive:
    assert len(archive.namelist())==6 and all(n.endswith('.csv') for n in archive.namelist())
with zipfile.ZipFile(target/'result.zip') as archive:
    assert not any(Path(n).name in point_table.POINT_ALIASES for n in archive.namelist())
    assert all('核对记录/' in n for n in archive.namelist() if Path(n).name.startswith('diagnostic_'))
destination=(app/'auto_example').resolve();save=(backup/'auto_example').resolve()
assert destination.is_relative_to(app.resolve()) and save.is_relative_to(backup.resolve()) and not save.exists()
destination.rename(save);shutil.copytree(target,destination)
# Update the native adapter demo's export only, retaining the old files.
native=out/'agent_example_v2';native_backup=backup/'agent_example_v2';shutil.copytree(native,native_backup)
migrate(native);point_table.package_result(native)
for p in native.iterdir():
    if p.is_file():shutil.copyfile(p,app/'example'/p.name)
# Refresh the most recent real web job with the same geometry, if present.
latest=app/'data/20261018_110131_49eaaec3/results'
if latest.exists():
    shutil.copytree(latest,backup/'latest_user_results')
    recent=json.loads((latest/'batch.json').read_text(encoding='utf-8'))
    for s in recent['sections']:
        m,_=migrate(latest/s['id']);s.update(summary=m,files=sorted(p.name for p in (latest/s['id']).iterdir() if p.is_file()))
    (latest/'batch.json').write_text(json.dumps(recent,ensure_ascii=False,indent=2),encoding='utf-8')
    point_table.package_tables(latest,recent['sections']);auto_paper.write_batch_review(latest,recent);point_table.package_result(latest)
assert hashlib.sha256(manual.read_bytes()).hexdigest()==manual_hash,'manual reference was modified'
report={'manual_reference':str(manual),'manual_sha256':manual_hash,'manual_row_count':len(manual_rows),
        'required_columns':reference,'source_workbook_fields_match_manual':True,'section_checks':checks,
        'total_points':sum(c['row_count'] for c in checks),'only_format_and_packaging_changed':True,
        'internal_point_tables':'preserved as diagnostic_*.csv under 核对记录 inside complete results',
        'reference_value_policy':'Manual column order is the contract; manual point coordinates, project identifiers and horizon interpretation were not copied into a different automatic dataset.',
        'zip':str(out/'按手动样表_六剖面标准CSV.zip')}
for p in [out/'手动样表格式核对.json',target/'表格格式核对.json',destination/'表格格式核对.json']:
    p.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
(root/'work/review_expected_rows.json').write_text(json.dumps(expected_rows,ensure_ascii=False),encoding='utf-8')
print(json.dumps({'manual_columns':len(reference),'tables':len(checks),'points':report['total_points'],
    'geometry_unchanged':True,'normalized_column_sections':[c['section'] for c in checks if c['normalized_column_exception']]},ensure_ascii=False))
