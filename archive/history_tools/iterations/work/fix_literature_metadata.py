from pathlib import Path
import csv,hashlib,json,shutil,sys,zipfile
from PIL import Image

root=Path(__file__).resolve().parents[1];out=root/'outputs';app=out/'sediment_bottom_app'
sys.path.insert(0,str(app/'engine'))
import point_table as pt,validated_bottom,auto_paper

def dump(path,data):path.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
def load(path):return json.loads(path.read_text(encoding='utf-8'))
def digest(graph):
    return hashlib.sha256(json.dumps({k:graph[k] for k in ['nodes','edges','pending','chains','calibration']},sort_keys=True,ensure_ascii=False).encode()).hexdigest()

manual=Path('C:/Users/example/Desktop/Lang2026_Fig9_F2_T80_restored_basement_1.csv')
manual_hash=hashlib.sha256(manual.read_bytes()).hexdigest()
pdf=Path('C:/Users/example/Desktop/Lang2026_jiang/文献/files/63/Yu 等 - 2026 - Structural styles and growth of inversion structures in the Xihu Depression, East China Sea Shelf Ba.pdf')
original_image=Path('C:/Users/example/Desktop/Lang2026_jiang/Lang2026_5_picture.jpg')
context=pt.document_context({'pdf':str(pdf)},root,Image.open(original_image))
assert context['_verified_yu_fig9']=='panel9e'
assert context['literature_search']['pages_searched']==12
backup=root/'work/literature_metadata_before';backup.mkdir(exist_ok=True)

def migrate(folder,panel):
    graph=load(folder/'graph.json');before=digest(graph);meta=load(folder/'run_metadata.json')
    config=load(folder/'job.json') if (folder/'job.json').exists() else meta['job_config']
    supplied=config.setdefault('export_metadata',{})
    supplied.update(pt.verified_yu_metadata(panel));supplied.setdefault('paper_id','Yu2026')
    supplied['literature_search']=context['literature_search']
    meta['job_config']=config
    if meta.get('original_job_config'):
        meta['original_job_config']['export_metadata']=supplied.copy()
    dump(folder/'job.json',config)
    pt.write_export(config,graph,meta,folder)
    for name in ['metadata.json','run_metadata.json']:dump(folder/name,meta)
    validated_bottom.render(Image.open(folder/'source_preview.png').convert('RGB'),graph,folder)
    assert before==digest(load(folder/'graph.json')),'metadata change modified geometry or calibration'
    name=meta['point_table']['filename']
    with (folder/name).open(encoding='utf-8-sig',newline='') as stream:
        reader=csv.DictReader(stream);rows=list(reader)
        assert reader.fieldnames==pt.schema_fields(meta['point_table']['x_type'])
        assert len(rows)==len(graph['nodes'])
        assert all(r['profile_id']=='Fig9' and r['horizon_name']=='T80' and r['horizon_type']=='restored_basement' and r['source_type']=='restored_section' for r in rows)
        assert all(not r['longitude_deg_e'] and not r['latitude_deg_n'] for r in rows)
        assert all('profile01' not in r['notes'] and 'uncertain_boundary' not in r['notes'] for r in rows)
    for alias in pt.POINT_ALIASES:assert (folder/alias).read_bytes()==(folder/name).read_bytes()
    return meta,{'panel':'Fig9'+panel,'filename':name,'row_count':len(rows),'fields':pt.schema_fields(meta['point_table']['x_type']),
        'geometry_and_calibration_unchanged':True,'geometry_sha256':before,'identity':graph['point_table_spec']['identity']}

def batch_export(folder):
    batch=load(folder/'batch.json');checks=[]
    for index,s in enumerate(batch['sections'],1):
        assert s['status']=='done'
        meta,check=migrate(folder/s['id'],'fedcba'[index-1]);checks.append(dict(section=s['id'],**check))
        s.update(summary=meta,files=sorted(p.name for p in (folder/s['id']).iterdir() if p.is_file()))
    batch['metadata_revision']='20261018-literature-metadata-v5'
    dump(folder/'batch.json',batch)
    dump(folder/'paper_metadata_evidence.json',pt.verified_yu_metadata()['metadata_evidence'])
    pt.package_tables(folder,batch['sections']);auto_paper.write_batch_review(folder,batch);pt.package_result(folder)
    return checks

source=out/'按手动样表整理的结果';target=out/'论文核实后的结果'
assert not target.exists(),'Inspect the previous literature-metadata export before rerunning.'
shutil.copytree(source,target);checks=batch_export(target)
expected=[]
for c in checks:
    folder=target/c['section'];graph=load(folder/'graph.json')
    expected.append({'folder':str(folder.relative_to(root)).replace('\\','/'),'filename':c['filename'],
                     'rows':pt.rows_for(graph,graph['point_table_spec'])})
dump(root/'work/review_expected_rows.json',expected)

# Replace current public examples only after the independent copy passed checks.
for current,label in [(source,'standard_table_results'),(app/'auto_example','auto_example')]:
    saved=backup/label
    assert current.resolve().is_relative_to(out.resolve()) and not saved.exists()
    current.rename(saved);shutil.copytree(target,current)
native=out/'agent_example_v2'
shutil.copytree(native,backup/'agent_example_v2');native_meta,native_check=migrate(native,'e');pt.package_result(native)
job=out/'agent_jobs/yu_fig9e_v2.json';cfg=load(job);cfg['export_metadata']=native_meta['job_config']['export_metadata'];dump(job,cfg)
latest=app/'data/20261018_110131_49eaaec3/results'
if latest.exists():
    shutil.copytree(latest,backup/'latest_user_results');batch_export(latest)

for name in ['论文核实_六剖面标准CSV.zip','按手动样表_六剖面标准CSV.zip','各剖面点坐标表.zip']:
    shutil.copyfile(target/'point_tables.zip',out/name)
with zipfile.ZipFile(target/'point_tables.zip') as z:
    assert len(z.namelist())==6 and all(n.endswith('.csv') for n in z.namelist())
    for name in z.namelist():
        reader=csv.DictReader(z.read(name).decode('utf-8-sig').splitlines())
        assert len(reader.fieldnames)==16
        assert next(reader)['horizon_name']=='T80'
assert hashlib.sha256(manual.read_bytes()).hexdigest()==manual_hash
report={'revision':'20261018-literature-metadata-v5','source_pdf':str(pdf),'source_pdf_sha256':hashlib.sha256(pdf.read_bytes()).hexdigest(),
    'evidence':pt.verified_yu_metadata()['metadata_evidence'],'whole_paper_text_pages_searched':12,
    'pdf_pages_visually_checked':[2,4,5,9],'checks':checks,'native_adapter_check':native_check,
    'total_points':sum(c['row_count'] for c in checks),'all_six_tables_fixed':True,'columns_unchanged':16,
    'points_connections_calibration_unchanged':True,'manual_reference_unchanged':True,'manual_sha256':manual_hash,
    'manual_profile_id_difference':'手动参考的 F2 为原文断层编号；目标测线在 Fig.1b 标注 Fig.9，论文未给独立测线代码，故 profile_id=Fig9。',
    'type_interpretation':'restored_basement 按用户说明书是恢复剖面底界类别；不把 T80 解释为 Tg 变质基底。',
    'current_csv_zip':str(out/'论文核实_六剖面标准CSV.zip')}
dump(out/'论文元数据核实记录.json',report)
for folder in [target,source,app/'auto_example']:dump(folder/'论文元数据核实记录.json',report)
old=load(out/'手动样表格式核对.json');old.update(section_checks=checks,total_points=report['total_points'],
    only_format_and_packaging_changed=False,metadata_revision=report['revision'],
    reference_value_policy='字段与顺序遵守手动样表；地层名称及类型经 Fig.2/Fig.9 核实，测线标识经 Fig.1b/Fig.9 核实；不把 F2 断层当成测线。')
dump(out/'手动样表格式核对.json',old)
dump(out/'点坐标表导出验证.json',{'csv_count':6,'total_rows':report['total_points'],'fields_per_file':16,
    'same_physical_profile_id':'Fig9','horizon_name':'T80','horizon_type':'restored_basement',
    'depth_available_panels':[c['panel'] for c in checks if c['section']!='section_01'],
    'depth_missing_panels':['Fig9f'],'horizontal_normalized_panels':['Fig9f'],
    'geographic_coordinates':'blank; no reliable navigation','content_verified_against_graph':True,
    'output':str(out/'各剖面点坐标表.zip'),'metadata_evidence':str(out/'论文元数据核实记录.json')})
print(json.dumps({'tables':len(checks),'points':report['total_points'],'profile_id':'Fig9','horizon_name':'T80',
    'horizon_type':'restored_basement','geometry_unchanged':True},ensure_ascii=False))
