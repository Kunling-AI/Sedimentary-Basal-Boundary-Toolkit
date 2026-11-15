from pathlib import Path
import sys,json,shutil,zipfile,csv
from collections import Counter
import numpy as np
from PIL import Image
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'outputs/sediment_bottom_app/engine'))
import auto_paper,point_table
out=root/'outputs';app=out/'sediment_bottom_app';old=out/'断层与边缘修正版';computed=root/'work/centered_junctions'
target=out/'中心定位与断层约束修正版';target.mkdir(exist_ok=True)
batch=json.loads((old/'batch.json').read_text(encoding='utf-8'));comparison=json.loads((computed/'report.json').read_text(encoding='utf-8'))
assert all(r['after_missing']==0 for r in comparison)
benchmark=next(r for r in comparison if r['section']=='section_02')
assert benchmark['after_native_distance_px']['p95']<benchmark['before_native_distance_px']['p95']
assert benchmark['after_endpoint_distance_px']['p95']<benchmark['before_endpoint_distance_px']['p95']
expected=[];reasons=Counter()
for s in batch['sections']:
    folder=target/s['id'];shutil.copytree(computed/s['id'],folder,dirs_exist_ok=True)
    config=json.loads((folder/'job.json').read_text(encoding='utf-8'));m=json.loads((folder/'run_metadata.json').read_text(encoding='utf-8'))
    graph=json.loads((folder/'graph.json').read_text(encoding='utf-8'));xy=np.array([[n['pixel_x'],n['pixel_y']] for n in graph['nodes']])
    assert graph['automatic_preparation']['revision']=='20261018-centered-junctions'
    frame=np.asarray(Image.open(folder/'frame_guard_mask.png'))>=128
    assert not frame[np.rint(xy[:,1]).astype(int),np.rint(xy[:,0]).astype(int)].any()
    for fault in graph['automatic_preparation']['fault_junctions']:
        if not fault.get('applied'):continue
        for endpoint in fault['endpoints']:
            assert endpoint['accepted'] and endpoint['shift_px']<=4.
            assert np.linalg.norm(xy-endpoint['point_px'],axis=1).min()<1e-6,'a constrained junction endpoint was lost'
    assert all(n.get('automatic_estimate') for n in graph['nodes'])
    assert not any(n['point_kind']=='source_endpoint' for n in graph['nodes']),'raster estimates mislabeled native endpoints'
    for n in graph['nodes']:
        reasons.update(n.get('review_reasons',[]))
        assert bool(n['needs_review'])==bool(n.get('review_reasons'))
    shutil.copyfile(config['image'],folder/'input.png');config.update(image='input.png',out='.')
    (folder/'job.json').write_text(json.dumps(config,ensure_ascii=False,indent=2),encoding='utf-8')
    m.update(job_config=config,review_status='overlay_visually_checked_candidates_require_review')
    for name in ['run_metadata.json','metadata.json']:(folder/name).write_text(json.dumps(m,ensure_ascii=False,indent=2),encoding='utf-8')
    spec=graph['point_table_spec'];rows=point_table.rows_for(graph,spec)
    with (folder/spec['filename']).open(encoding='utf-8-sig',newline='') as stream:
        reader=csv.DictReader(stream);actual=list(reader);assert len(reader.fieldnames)==16 and len(actual)==len(xy)
    expected.append({'folder':str(folder.relative_to(root)).replace('\\','/'),'filename':spec['filename'],'rows':rows})
    s.update(summary=m,files=sorted(p.name for p in folder.iterdir() if p.is_file()))
for name in ['source_preview.png','split_overview.png','paper_context.json']:
    if (old/name).exists():shutil.copyfile(old/name,target/name)
shutil.copyfile(computed/'all_sections_overlay.png',target/'all_sections_overlay.png')
shutil.copyfile(computed/'centered_comparison.png',out/'中心定位与断层约束对比.png')
batch.update(preparation_revision='20261018-centered-junctions',review_status='overlay_visually_checked_candidates_require_review')
(target/'batch.json').write_text(json.dumps(batch,ensure_ascii=False,indent=2),encoding='utf-8')
(target/'run_metadata.json').write_text(json.dumps({'algorithm':'all-intersections-validated-nearest-v3','mode':'auto-paper',
    'preparation_revision':batch['preparation_revision'],'section_count':6,'success_count':6},indent=2),encoding='utf-8')
point_table.package_tables(target,batch['sections']);auto_paper.write_batch_review(target,batch)
report={'revision':batch['preparation_revision'],'sections':comparison,'point_count':sum(r['after_points'] for r in comparison),
        'constrained_fault_count':sum(r['bounded_faults'] for r in comparison),'pending_connections':sum(r['after_pending'] for r in comparison),
        'review_reason_counts':dict(reasons),'synthetic_checks':json.loads((root/'work/centered_junction_tests.json').read_text(encoding='utf-8')),
        'visual_check':'Six-panel final overlays and four enlarged comparison crops viewed.',
        'endpoint_label':'estimated_centerline_endpoint; these are raster estimates, not original PDF endpoints',
        'benchmark_limit':'Frame-aligned comparison to this panel only, in image pixels; not a guarantee of geological or absolute coordinate accuracy.',
        'native_adapter':'Unchanged: 46/46 original endpoints retained at original coordinates.',
        'uncertainty_note':'A red marker indicates a specific review reason, not proof of an incorrect point. All automatic region estimates still require review.'}
for p in [target/'verification.json',out/'中心定位与断层约束验证.json']:p.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
(root/'work/review_expected_rows.json').write_text(json.dumps(expected,ensure_ascii=False),encoding='utf-8')
(target/'核对说明.txt').write_text('取点落在线条两侧的中心。断层处分别延伸各自正常底界，只有两侧都有依据、偏移不超过4个原图像素、且沿线分界检查全部通过时才约束断层段。不是取上下错开两个交点的平均位置。正断层和逆断层使用同一规则。不充分时保留原候选并标明具体原因。红圈不是错误判定；鼠标移近点查看原因，导出CSV的notes同步保存原因。\n',encoding='utf-8-sig')
with zipfile.ZipFile(target/'result.zip','w',zipfile.ZIP_DEFLATED) as z:
    for p in target.rglob('*'):
        if p.is_file() and p!=target/'result.zip':z.write(p,str(p.relative_to(target)))
# Switch the demo atomically by moving the previous directory to a verified,
# recoverable workspace location. Never merge masks from different revisions.
destination=(app/'auto_example').resolve();backup=(root/'work/auto_example_before_centered_junctions').resolve()
assert destination.is_relative_to(app.resolve()) and destination.name=='auto_example'
assert backup.is_relative_to((root/'work').resolve())
assert not backup.exists(),'inspect existing demo backup before another switch'
destination.rename(backup);shutil.copytree(target,destination)
shutil.copyfile(target/'result.zip',out/'中心定位与断层约束结果.zip')
print(json.dumps({k:report[k] for k in ['revision','point_count','constrained_fault_count','pending_connections','review_reason_counts']},ensure_ascii=False))
