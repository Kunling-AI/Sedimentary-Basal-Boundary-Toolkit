from pathlib import Path
import sys,json,hashlib,zipfile,xml.etree.ElementTree as ET
from PIL import Image
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'outputs/sediment_bottom_app/engine'))
import point_table,validated_bottom
out=root/'outputs';work=root/'work/automatic_tests'
report=json.loads((work/'app_report.json').read_text(encoding='utf-8'))
source=work/'app_submission'/report['job_id']/'results'
batch=json.loads((source/'batch.json').read_text(encoding='utf-8'));tables=[]
for section in batch['sections']:
    if section['status']!='done':continue
    folder=source/section['id'];g=json.loads((folder/'graph.json').read_text(encoding='utf-8'))
    spec=g['point_table_spec'];rows=point_table.rows_for(g,spec)
    assert spec['identity']['profile_id']=='profile01' and spec['identity']['paper_id']=='Yu2026'
    assert len(rows)==section['summary']['valid_point_count']
    assert all(r['longitude_deg_e'] is None and r['latitude_deg_n'] is None for r in rows)
    tables.append({'filename':spec['filename'],'fields':spec['fields'],'rows':rows,'section_id':section['id']})
assert len(tables)==6 and len({t['filename'] for t in tables})==6
(root/'work/point_tables_data.json').write_text(json.dumps(tables,ensure_ascii=False),encoding='utf-8')
# Add the standard export to the previously verified native result, without
# running or altering its geometry preparation.
for folder in [out/'agent_example_v2',out/'automatic_single_example',out/'auto_crop_example']:
    if not (folder/'graph.json').is_file():continue
    g=json.loads((folder/'graph.json').read_text(encoding='utf-8'))
    m=json.loads((folder/'run_metadata.json').read_text(encoding='utf-8'))
    config=m.get('job_config',{})
    if folder.name=='agent_example_v2':config=dict(config,mode='yu-fig9e')
    if not config.get('export_metadata') and config.get('image') and Path(config['image']).is_file():
        ctx=point_table.document_context(config,folder,Image.open(config['image']))
        config=dict(config,export_metadata=point_table.section_context(ctx,1,m.get('automatic_calibration',{})) if ctx.get('_verified_yu_fig9') else ctx)
    before=[(n['node_id'],n['pixel_x'],n['pixel_y']) for n in g['nodes']]
    point_table.write_export(config,g,m,folder)
    assert before==[(n['node_id'],n['pixel_x'],n['pixel_y']) for n in g['nodes']]
    validated_bottom.render(Image.open(folder/'source_preview.png').convert('RGB'),g,folder)
    for name in ['metadata.json','run_metadata.json']:(folder/name).write_text(json.dumps(m,ensure_ascii=False,indent=2),encoding='utf-8')
requirement=Path('C:/Users/example/Documents/Codex/2026-10-17/tu/outputs/点坐标表填写要求.xlsx')
ns={'s':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
with zipfile.ZipFile(requirement) as z:
    strings=[]
    if 'xl/sharedStrings.xml' in z.namelist():
        strings=[''.join(t.itertext()) for t in ET.fromstring(z.read('xl/sharedStrings.xml')).findall('s:si',ns)]
    data={}
    for cell in ET.fromstring(z.read('xl/worksheets/sheet1.xml')).findall('.//s:c',ns):
        v=cell.find('s:v',ns)
        data[cell.attrib['r']]=strings[int(v.text)] if cell.attrib.get('t')=='s' else ''.join(cell.find('s:is',ns).itertext()) if cell.attrib.get('t')=='inlineStr' else v.text if v is not None else ''
req={'source':str(requirement),'sha256':hashlib.sha256(requirement.read_bytes()).hexdigest(),
     'fields':[{'field':data.get('B'+str(i)), 'requirement':data.get('C'+str(i))} for i in range(5,21)],
     'filename_rule':'<文献编号>_<图号或面板号>_<剖面编号>_<阶段>_<界面类型>_<坐标类型>.csv'}
assert [f['field'] for f in req['fields']]==point_table.FIELDS
(out/'点坐标导出规范.json').write_text(json.dumps(req,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'tables':len(tables),'total_rows':sum(len(t['rows']) for t in tables),'source_job':report['job_id'],'geometry_unchanged':True},ensure_ascii=False))
