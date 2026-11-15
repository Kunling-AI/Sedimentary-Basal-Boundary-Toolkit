"""Audit this conversation's generated artifacts and build a read-only catalogue.

Existing geometry, input documents and historical outputs are not moved.
Only the demonstrably incorrect summary of available depth columns is fixed.
"""
from pathlib import Path
from datetime import datetime,timezone,timedelta
from collections import Counter,defaultdict
import csv,hashlib,json,zipfile

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'outputs';CAT=OUT/'检查总览';CAT.mkdir(exist_ok=True)
CURRENT=OUT/'论文核实后的结果'
NOW=datetime.now(timezone(timedelta(hours=8))).isoformat(timespec='seconds')
FIELDS=['paper_id','figure_id','profile_id','point_id','source_type','source_stage','horizon_name','horizon_type','chainage_km','x_type','depth_km','longitude_deg_e','latitude_deg_n','depth_method','navigation_method','notes']

def load(path):return json.loads(path.read_text(encoding='utf-8-sig'))
def dump(path,value):path.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
    return h.hexdigest()
def rel(path):return path.relative_to(ROOT).as_posix()

stage_zh={'present':'现今参考状态','end_Liulang_Fm':'柳浪组末期','end_Longjing_Event':'龙井事件末期',
          'end_Longjing_Fm':'龙井组末期','end_Huagang_Fm':'花港组末期','end_Pinghu_Fm':'平湖组末期'}
batch=load(CURRENT/'batch.json');sections=[];errors=[]
for section in batch['sections']:
    folder=CURRENT/section['id'];graph=load(folder/'graph.json');meta=load(folder/'run_metadata.json')
    table=meta['point_table'];file=folder/table['filename']
    with file.open(encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f);fields=reader.fieldnames;rows=list(reader)
    expected=[table['x_type'] if x=='chainage_km' else x for x in FIELDS]
    identity=graph['point_table_spec']['identity']
    checks={'schema_matches_16_columns':fields==expected and len(fields)==16,
            'all_rows_have_16_fields':all(None not in r and all(v is not None for v in r.values()) for r in rows),
            'row_count_matches_graph':len(rows)==len(graph['nodes'])==table['row_count'],
            'identity_matches_export':all(all(r[k]==str(v) for k,v in identity.items()) for r in rows),
            'profile_Fig9_horizon_T80_restored':all(r['profile_id']=='Fig9' and r['horizon_name']=='T80' and r['horizon_type']=='restored_basement' for r in rows),
            'no_fabricated_geographic_coordinates':all(not r['longitude_deg_e'] and not r['latitude_deg_n'] for r in rows),
            'aliases_are_standard_table':all((folder/alias).read_bytes()==file.read_bytes() for alias in ['bottom_points.csv','bottom_continuous.csv'])}
    failures=[k for k,v in checks.items() if not v]
    if failures:errors.append({'section':section['id'],'failures':failures})
    depth_rows=sum(bool(r['depth_km']) for r in rows)
    sections.append({'id':section['id'],'panel':identity['figure_id'],'stage':identity['source_stage'],
        'stage_zh':stage_zh.get(identity['source_stage'],identity['source_stage']),'point_count':len(rows),
        'pending_connections':len(graph['pending']),'x_type':table['x_type'],
        'depth_available':depth_rows==len(rows),'depth_rows':depth_rows,'fields':fields,'identity':identity,
        'file':rel(file),'sha256':sha(file),'review':rel(folder/'bottom_review.html'),
        'overlay':rel(folder/'bottom_overlay.png'),'source':rel(folder/'source_preview.png'),
        'evidence':rel(folder/'metadata_evidence.json'),'graph':rel(folder/'graph.json'),
        'preview':rows[:20],'checks':checks,'passed':not failures})

# Correct a factual summary, keeping its original bytes for comparison.
summary_path=OUT/'点坐标表导出验证.json';summary=load(summary_path)
actual_depth=[s['panel'] for s in sections if s['depth_available']]
actual_missing=[s['panel'] for s in sections if not s['depth_available']]
summary_corrections=[]
if summary.get('depth_available_panels')!=actual_depth or summary.get('depth_missing_panels')!=actual_missing:
    saved=ROOT/'work/catalog_audit_before';saved.mkdir(exist_ok=True)
    backup=saved/summary_path.name
    if not backup.exists():backup.write_bytes(summary_path.read_bytes())
    summary_corrections.append({'file':rel(summary_path),'before_available':summary.get('depth_available_panels'),
        'before_missing':summary.get('depth_missing_panels'),'after_available':actual_depth,'after_missing':actual_missing,
        'reason':'按当前CSV实际非空depth_km及point_table_spec复核；只更正汇总记录，未改坐标或标定。','backup':rel(backup)})
    summary.update(depth_available_panels=actual_depth,depth_missing_panels=actual_missing,summary_checked_at=NOW)
    dump(summary_path,summary)

zip_checks=[]
for name in ['论文核实_六剖面标准CSV.zip','按手动样表_六剖面标准CSV.zip','各剖面点坐标表.zip']:
    path=OUT/name
    with zipfile.ZipFile(path) as z:
        ok=z.testzip() is None and sorted(z.namelist())==sorted(Path(s['file']).name for s in sections)
        ok=ok and all(hashlib.sha256(z.read(Path(s['file']).name)).hexdigest()==s['sha256'] for s in sections)
    zip_checks.append({'file':rel(path),'passed':ok,'kind':'six_canonical_csv','sha256':sha(path)})
    if not ok:errors.append({'file':rel(path),'failure':'ZIP differs from current six canonical CSVs'})
for path in [OUT/'沉积底界智能体_页面版.zip',OUT/'沉积底界智能体.zip',OUT/'新版底界提取结果.zip',CURRENT/'result.zip']:
    with zipfile.ZipFile(path) as z:
        failure=z.testzip();members=len(z.namelist())
    zip_checks.append({'file':rel(path),'passed':failure is None,'member_count':members,'kind':'delivery_integrity'})
    if failure:errors.append({'file':rel(path),'failure':failure})

# Check actual files rather than trusting yesterday's installed-skill report.
skill=OUT/'sediment-bottom-agent';installed=ROOT/'.agents/skills/sediment-bottom-agent';skill_checks=[]
for path in sorted(skill.rglob('*')):
    if not path.is_file() or '__pycache__' in path.parts:continue
    other=installed/path.relative_to(skill)
    skill_checks.append({'file':path.relative_to(skill).as_posix(),'same':other.is_file() and sha(path)==sha(other)})
pending_skill=[r['file'] for r in skill_checks if not r['same']]
engine_names=[p.name for p in (OUT/'sediment_bottom_app/engine').iterdir() if p.is_file() and p.suffix in ['.py','.html','.ps1']]
source_copies=[]
for name in engine_names:
    paths=[OUT/'sediment_bottom_app/engine'/name,skill/'scripts'/name,OUT/name]
    source_copies.append({'file':name,'matching':all(p.is_file() for p in paths) and len({sha(p) for p in paths})==1})

native=load(OUT/'agent_example_v2/run_metadata.json')
audit={'created_at':NOW,'scope':'盘点所有可见交付物及工作记录；重查当前六张CSV与主交付ZIP。未重新进行地质解释或新的图像提取。',
    'current_results':rel(CURRENT),'section_count':len(sections),'total_points':sum(s['point_count'] for s in sections),
    'pending_connections':sum(s['pending_connections'] for s in sections),'all_current_csv_checks_pass':not errors,
    'errors':errors,'sections':[{k:v for k,v in s.items() if k!='preview'} for s in sections],
    'depth_available_panels':actual_depth,'depth_missing_panels':actual_missing,
    'summary_corrections':summary_corrections,'zip_checks':zip_checks,
    'installed_skill_pending_files':pending_skill,'source_copy_checks':source_copies,
    'native_example':{'points':native['valid_point_count'],'pending_connections':native['pending_connection_count'],
        'endpoint_count':native['valid_endpoint_count'],'scope':'原始Fig9e矢量适配器；与六图自动栅格结果是不同数据集，不能混作一份点表。'},
    'current_capability':'本地自动处理工具；尚未接入自主通读新论文并反复核查的模型智能体，未部署为公网多人服务。',
    'navigation':'本批次无可靠导航配准；所有经纬度列留空。'}
dump(CAT/'检查结果.json',audit)

def classify(path):
    relative=path.relative_to(ROOT);parts=relative.parts;name=path.name
    if parts[0]=='work':
        if any('before' in p for p in parts):return '备份与历史','backup'
        if path.suffix in ['.py','.cjs','.js','.ps1']:return '检查脚本','source'
        return '过程与验证','record'
    top=parts[1]
    if top=='论文核实后的结果':return '当前六剖面结果','current'
    if top=='按手动样表整理的结果':return '当前结果兼容副本','copy'
    if top=='agent_example_v2':return '原始单剖面矢量示例','reference'
    if top=='sediment_bottom_app':
        if len(parts)>2 and parts[2]=='auto_example':return '网页六图示例副本','copy'
        if len(parts)>2 and parts[2]=='example':return '网页单图示例副本','copy'
        if len(parts)>2 and parts[2]=='data':return '历史网页任务','history'
        return '网页程序源码','source'
    if top=='sediment-bottom-agent':return '交付技能源码','source'
    if top in ['论文核实_六剖面标准CSV.zip','沉积底界智能体_页面版.zip','沉积底界智能体.zip','新版底界提取结果.zip','打开底界提取页面.cmd','打开对话成果总览.cmd']:return '建议优先查看','current'
    if top in ['按手动样表_六剖面标准CSV.zip','各剖面点坐标表.zip']:return '相同表格包的兼容名称','copy'
    if path.suffix in ['.py','.ps1','.html'] and len(parts)==2:return '引擎源码根目录副本','copy'
    if path.suffix=='.json' and len(parts)==2:return '验证及规范记录','record'
    if top in ['论文信息核实说明.md','智能体使用说明.md','点坐标导出规范.json']:return '说明与规范','record'
    if name in ['source_screenshot.jpg','paper_fig2_reference.png','paper_fig9_reference.png']:return '原图参考副本','reference'
    if path.suffix=='.png' and len(parts)==2:return '历次优化对比图','history'
    return '历次版本与旧结果','history'

inventory=[];excluded=Counter();all_size=0;all_count=0
for base in [OUT,ROOT/'work']:
    for path in sorted(base.rglob('*')):
        if not path.is_file():continue
        all_count+=1;all_size+=path.stat().st_size
        parts=path.relative_to(ROOT).parts
        if path.is_relative_to(CAT):excluded['目录页自身及目录生成文件']+=1;continue
        if '__pycache__' in parts or path.suffix=='.pyc':excluded['Python缓存']+=1;continue
        if 'inputs' in parts or path.suffix.lower()=='.pdf':excluded['上传输入与PDF副本']+=1;continue
        if path.suffix in ['.log','.pid'] or path.name=='current-service.json':excluded['运行日志和服务状态']+=1;continue
        if path.suffix not in ['.html','.csv','.json','.png','.jpg','.jpeg','.svg','.md','.zip','.py','.ps1','.cmd','.cjs','.js','.yaml','.txt','.xlsx']:
            excluded['其他辅助文件']+=1;continue
        category,status=classify(path);st=path.stat()
        inventory.append({'path':rel(path),'name':path.name,'folder':path.parent.relative_to(ROOT).as_posix(),
            'category':category,'status':status,'type':path.suffix.lstrip('.'),'bytes':st.st_size,
            'modified_at':datetime.fromtimestamp(st.st_mtime,timezone(timedelta(hours=8))).isoformat(timespec='seconds')})

grouped=defaultdict(list)
for item in inventory:grouped[item['category']].append(item)
groups=[{'name':name,'files':len(items),'bytes':sum(i['bytes'] for i in items)} for name,items in grouped.items()]
duplicate_groups=[];candidates=[p for p in OUT.glob('*.zip')]+[p for p in (OUT/'sediment_bottom_app/engine').glob('*') if p.is_file()]
by_sha=defaultdict(list)
for p in candidates:by_sha[sha(p)].append(rel(p))
for key,paths in by_sha.items():
    if len(paths)>1:duplicate_groups.append({'sha256':key,'files':paths,'reason':'内容完全相同，检查时选其中一个即可。'})
folders=[]
for path in sorted(OUT.iterdir()):
    if path.is_dir() and path!=CAT and path.name!='__pycache__':
        items=[i for i in inventory if i['path'].startswith(rel(path)+'/')]
        folders.append({'name':path.name,'path':rel(path),'files':len(items),'bytes':sum(i['bytes'] for i in items),
            'category':classify(next(path.glob('*'),path))[0] if items else '辅助目录'})
data={'schema':'conversation-artifact-catalog-v1','created_at':NOW,'workspace':str(ROOT),'audit':audit,
      'sections':sections,'inventory':inventory,'groups':groups,'folders':folders,'duplicate_groups':duplicate_groups,
      'counts':{'inventoried_files':len(inventory),'inventoried_bytes':sum(i['bytes'] for i in inventory),
                'scanned_files':all_count,'scanned_bytes':all_size,'omitted':dict(excluded)},
      'primary':{'csv_zip':rel(OUT/'论文核实_六剖面标准CSV.zip'),'batch_review':rel(CURRENT/'batch_review.html'),
                 'app_zip':rel(OUT/'沉积底界智能体_页面版.zip'),'skill_zip':rel(OUT/'沉积底界智能体.zip'),
                 'native_review':rel(OUT/'agent_example_v2/bottom_review.html'),'guide':rel(OUT/'智能体使用说明.md'),
                 'metadata_guide':rel(OUT/'论文信息核实说明.md'),'metadata_report':rel(OUT/'论文元数据核实记录.json')}}
dump(CAT/'catalog-data.json',data)
with (CAT/'全部文件清单.csv').open('w',encoding='utf-8-sig',newline='') as stream:
    writer=csv.writer(stream);writer.writerow(['分类','状态','文件名','相对路径','字节数','修改时间'])
    for item in inventory:writer.writerow([item['category'],item['status'],item['name'],item['path'],item['bytes'],item['modified_at']])
text=f'''# 本对话成果检查说明

整理时间：{NOW}（北京时间）。本次没有移动或删除既有输出，也没有重算点位。

建议先打开成果检查首页，按“当前六剖面 → 标准表格 → 论文依据 → 历史版本”查看。

## 当前结果

- 当前主结果目录：outputs/论文核实后的结果。
- 六条剖面，共 {audit['total_points']} 点，{audit['pending_connections']} 条待确认连接。
- 深度有值：{', '.join(actual_depth)}；深度空缺：{', '.join(actual_missing)}。
- 当前六表固定16列；Fig9f横向缺少可靠公里尺度，按要求使用x_normalized列。
- profile_id=Fig9、horizon_name=T80、horizon_type=restored_basement；依据见论文核实记录。Fig9是原文地图线标识，F2为断层编号。
- 经纬度均空缺；没有可靠导航配准证据。
- 六个CSV的结构、点数、导出身份和下载ZIP一致性已复核；没有重新进行地质判读。

## 其他输出

- 原始Fig9e矢量适配示例：{native['valid_point_count']}点，{native['valid_endpoint_count']}个原生端点，{native['pending_connection_count']}条待确认连接。与六条自动栅格结果不同，单列查看。
- 页面程序源码、交付技能源码、完整ZIP、各次优化对比图、校验记录和历史任务均已列入目录。
- 已安装技能有{len(pending_skill)}个文件与交付源码不一致，目录页明确标为未同步。
- 当前是本地自动提取工具；自主理解新论文的完整智能体和公网多人服务尚未实现。
- 3个六表ZIP内容相同，统一推荐“论文核实_六剖面标准CSV.zip”。旧的27列内部点表及早期结果不能当作当前16列标准表。

## 本次发现

旧汇总“点坐标表导出验证.json”把Fig9a列为已有深度，实际CSV为空。本次按实际表格更正汇总，原记录备份在work/catalog_audit_before中；点位及标定没有修改。

共盘点{len(inventory)}个可浏览生成文件。上传原件、PDF副本、缓存与运行状态不混入成果列表；统计及排除数量见catalog-data.json。目录页展示的是现有成果快照，后续新任务可重新运行整理脚本更新。
'''
(CAT/'检查说明.md').write_text(text,encoding='utf-8')
print(json.dumps({'catalog':str(CAT/'index.html'),'files':len(inventory),'points':audit['total_points'],
    'pending_connections':audit['pending_connections'],'depth_missing':actual_missing,
    'installed_skill_pending_files':len(pending_skill),'summary_corrections':len(summary_corrections),'errors':errors},ensure_ascii=False))
