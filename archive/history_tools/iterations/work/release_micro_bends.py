from pathlib import Path
import sys,json,shutil,zipfile,csv
from collections import Counter
import numpy as np
from PIL import Image
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'outputs/sediment_bottom_app/engine'))
import auto_paper,point_table,validated_bottom
out=root/'outputs';app=out/'sediment_bottom_app';old=out/'中心定位与断层约束修正版';computed=root/'work/micro_bends'
target=out/'去除小回折修正版';target.mkdir(exist_ok=True)
batch=json.loads((old/'batch.json').read_text(encoding='utf-8'));comparison=json.loads((computed/'report.json').read_text(encoding='utf-8'))
assert all(r['after_missing']==0 for r in comparison)
expected=[];reasons=Counter();cleanup_totals=Counter();adjusted=0;root_rows=[]
for s in batch['sections']:
    folder=target/s['id'];shutil.copytree(computed/s['id'],folder,dirs_exist_ok=True)
    config=json.loads((folder/'job.json').read_text(encoding='utf-8'));m=json.loads((folder/'run_metadata.json').read_text(encoding='utf-8'))
    graph=json.loads((folder/'graph.json').read_text(encoding='utf-8'));xy=np.array([[n['pixel_x'],n['pixel_y']] for n in graph['nodes']])
    a=graph['automatic_preparation'];assert a['revision']=='20261018-micro-bends'
    frame=np.asarray(Image.open(folder/'frame_guard_mask.png'))>=128
    assert not frame[np.rint(xy[:,1]).astype(int),np.rint(xy[:,0]).astype(int)].any()
    for fault in a['fault_junctions']:
        if not fault.get('applied'):continue
        for endpoint in fault['endpoints']:
            assert np.linalg.norm(xy-endpoint['point_px'],axis=1).min()<1e-6,'previously fixed junction was moved or lost'
    clean=a['micro_bend_cleanup']
    for key in ['all_sources_scanned','simplified_arc_count','aligned_visible_tip_count','collapsed_junction_step_count','removed_vertex_count']:cleanup_totals[key]+=clean[key]
    adjusted+=m['adjusted_visible_tip_trace_count']
    audits=json.loads((folder/'micro_bend_cleanup_audit.json').read_text(encoding='utf-8'))
    for record in audits:
        error=record.get('maximum_deviation_px',record.get('maximum_shift_px',0));assert error<=record['tolerance_px']+1e-7
    assert (folder/'auto_centerline_before_cleanup.json').exists()
    for n in graph['nodes']:reasons.update(n.get('review_reasons',[]))
    assert all(n.get('automatic_estimate') for n in graph['nodes'])
    shutil.copyfile(config['image'],folder/'input.png');config.update(image='input.png',out='.')
    (folder/'job.json').write_text(json.dumps(config,ensure_ascii=False,indent=2),encoding='utf-8')
    m.update(job_config=config,review_status='overlay_visually_checked_candidates_require_review')
    point_table.write_export(config,graph,m,folder)
    for name in ['run_metadata.json','metadata.json']:(folder/name).write_text(json.dumps(m,ensure_ascii=False,indent=2),encoding='utf-8')
    validated_bottom.render(Image.open(folder/'source_preview.png').convert('RGB'),graph,folder)
    spec=graph['point_table_spec'];rows=point_table.rows_for(graph,spec)
    with (folder/spec['filename']).open(encoding='utf-8-sig',newline='') as stream:
        reader=csv.DictReader(stream);actual=list(reader);assert len(reader.fieldnames)==16 and len(actual)==len(xy)
    expected.append({'folder':str(folder.relative_to(root)).replace('\\','/'),'filename':spec['filename'],'rows':rows})
    s.update(summary=m,files=sorted(p.name for p in folder.iterdir() if p.is_file()))
    root_rows.append({'section_id':s['id'],'status':'done','point_count':len(xy),'physical_calibrated':m['physical_calibrated'],
                      'pending_connections':m['pending_connection_count'],'adjusted_visible_tip_trace_count':m['adjusted_visible_tip_trace_count']})
for name in ['source_preview.png','split_overview.png','paper_context.json']:
    if (old/name).exists():shutil.copyfile(old/name,target/name)
shutil.copyfile(computed/'all_sections_overlay.png',target/'all_sections_overlay.png')
shutil.copyfile(computed/'user_hook_comparison.png',out/'小回折清理前后对比.png')
batch.update(preparation_revision='20261018-micro-bends',review_status='overlay_visually_checked_candidates_require_review')
(target/'batch.json').write_text(json.dumps(batch,ensure_ascii=False,indent=2),encoding='utf-8')
(target/'run_metadata.json').write_text(json.dumps({'algorithm':'all-intersections-validated-nearest-v3','mode':'auto-paper',
    'preparation_revision':batch['preparation_revision'],'section_count':6,'success_count':6},indent=2),encoding='utf-8')
point_table.package_tables(target,batch['sections']);auto_paper.write_batch_review(target,batch)
validated_bottom.table(target/'batch_summary.csv',root_rows,['section_id','status','point_count','physical_calibrated','pending_connections','adjusted_visible_tip_trace_count'])
report={'revision':batch['preparation_revision'],'sections':comparison,'point_count':sum(r['after_points'] for r in comparison),
        'pending_connections':sum(r['after_pending'] for r in comparison),'cleanup_totals':dict(cleanup_totals),
        'adjusted_tip_sampling_rays':adjusted,'review_reason_counts':dict(reasons),
        'synthetic_checks':json.loads((root/'work/micro_bend_tests.json').read_text(encoding='utf-8')),
        'visual_check':'Viewed all six final overlays, four standard enlarged crops and two screenshot-type comparisons.',
        'accuracy_limit':'Geometric micro-bend suppression, not a claim of higher accuracy. Fig9e median distance to native reference changes from about 0.36 to 0.47 px; endpoint median from about 1.11 to 1.16 px.',
        'tip_handling':'Visible tips can shift within 4 px; horizontal sampling range may shrink by a few pixels. These rays are explicitly recorded, not reported as unexplained or filled behind the frame.',
        'raw_candidates':'Each panel retains auto_centerline_before_cleanup.json and micro_bend_cleanup_audit.json.',
        'native_adapter':'Original vector adapter unchanged; no original source endpoint moved.'}
for p in [target/'verification.json',out/'小回折清理验证.json']:p.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
(root/'work/review_expected_rows.json').write_text(json.dumps(expected,ensure_ascii=False),encoding='utf-8')
(target/'核对说明.txt').write_text('所有面板、所有候选线统一扫描。小幅抖动在1.5原图像素内合并；短于5像素的交会台阶，依据相邻长线求交点，调整不超过4像素；图框末端投影到可辨认的直线段，不拐向图框，不向遮挡区补线。真正的断层错位及已经定位的交点保留，清理后拐点单独采样。清理前候选和改动均有记录。红色待确认连接仍需核对。\n',encoding='utf-8-sig')
with zipfile.ZipFile(target/'result.zip','w',zipfile.ZIP_DEFLATED) as z:
    for p in target.rglob('*'):
        if p.is_file() and p!=target/'result.zip':z.write(p,str(p.relative_to(target)))
destination=(app/'auto_example').resolve();backup=(root/'work/auto_example_before_micro_bends').resolve()
assert destination.is_relative_to(app.resolve()) and destination.name=='auto_example'
assert backup.is_relative_to((root/'work').resolve()) and not backup.exists()
destination.rename(backup);shutil.copytree(target,destination)
shutil.copyfile(target/'result.zip',out/'去除小回折结果.zip')
print(json.dumps({k:report[k] for k in ['revision','point_count','pending_connections','cleanup_totals','adjusted_tip_sampling_rays']},ensure_ascii=False))
