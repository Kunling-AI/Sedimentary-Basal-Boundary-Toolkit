from pathlib import Path
import sys,json,shutil,zipfile,csv,hashlib
import numpy as np
from PIL import Image,ImageDraw,ImageFont
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'outputs/sediment_bottom_app/engine'))
import point_table,auto_paper,validated_bottom
out=root/'outputs';app=out/'sediment_bottom_app';work=root/'work';computed=work/'fault_refinement'
old=app/'data/20261018_091120_6e3db9be/results';target=out/'断层与边缘修正版';target.mkdir(exist_ok=True)
batch=json.loads((old/'batch.json').read_text(encoding='utf-8'))
root_config=json.loads((old/'job.json').read_text(encoding='utf-8'))
whole=Image.open(root_config['image']).convert('RGB')
context=point_table.document_context(root_config,old,whole)
assert context.get('_verified_yu_fig9')=='figure9','Do not reuse Yu panel identities for an unverified source.'
comparison=json.loads((computed/'report.json').read_text(encoding='utf-8'))
assert all(r['after_missing']==0 and r['after_pending']<=r['before_pending'] for r in comparison)
bench=next(r for r in comparison if r['section']=='section_02')
assert bench['after_endpoint_distance_px']['median']<bench['before_endpoint_distance_px']['median']
assert bench['after_native_distance_px']['p95']<bench['before_native_distance_px']['p95']
for index,s in enumerate(batch['sections'],1):
    ident=s['id'];folder=target/ident;shutil.copytree(computed/ident,folder,dirs_exist_ok=True)
    config=json.loads((folder/'job.json').read_text(encoding='utf-8'));m=json.loads((folder/'run_metadata.json').read_text(encoding='utf-8'))
    g=json.loads((folder/'graph.json').read_text(encoding='utf-8'))
    config['export_metadata']=point_table.section_context(context,index,m.get('automatic_calibration',{}))
    # Each panel can be rerun from its included crop, with no original paths.
    shutil.copyfile(config['image'],folder/'input.png');config.update(image='input.png',out='.')
    (folder/'job.json').write_text(json.dumps(config,ensure_ascii=False,indent=2),encoding='utf-8')
    m['job_config']=config;m['review_status']='overlay_visually_checked_candidates_require_review'
    point_table.write_export(config,g,m,folder)
    for name in ['run_metadata.json','metadata.json']:(folder/name).write_text(json.dumps(m,ensure_ascii=False,indent=2),encoding='utf-8')
    validated_bottom.render(Image.open(folder/'source_preview.png').convert('RGB'),g,folder)
    frame_ink=np.asarray(Image.open(folder/'frame_guard_mask.png'))>=128
    assert not any(frame_ink[round(n['pixel_y']),round(n['pixel_x'])] for n in g['nodes'])
    assert g['automatic_preparation']['revision']=='20261018-fault-edge'
    assert all(n['automatic_estimate'] for n in g['nodes'])
    with (folder/m['point_table']['filename']).open(encoding='utf-8-sig',newline='') as stream:
        reader=csv.DictReader(stream);rows=list(reader);assert len(reader.fieldnames)==16 and len(rows)==len(g['nodes'])
    s.update(summary=m,files=sorted(p.name for p in folder.iterdir() if p.is_file()))
whole.save(target/'source_preview.png')
for name in ['split_overview.png','paper_context.json']:
    if (old/name).is_file():shutil.copyfile(old/name,target/name)
batch['preparation_revision']='20261018-fault-edge';batch['review_status']='overlay_visually_checked_candidates_require_review'
(target/'batch.json').write_text(json.dumps(batch,ensure_ascii=False,indent=2),encoding='utf-8')
(target/'run_metadata.json').write_text(json.dumps({'algorithm':validated_bottom.VERSION,'mode':'auto-paper','preparation_revision':batch['preparation_revision'],
    'section_count':6,'success_count':6,'source_job':'20261018_091120_6e3db9be'},indent=2),encoding='utf-8')
point_table.package_tables(target,batch['sections']);auto_paper.write_batch_review(target,batch)
font=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',20)
montage=Image.new('RGB',(1500,430*3),'white');d=ImageDraw.Draw(montage)
for i,s in enumerate(batch['sections']):
    image=Image.open(target/s['id']/'bottom_overlay.png').convert('RGB');image.thumbnail((730,380))
    x=(i%2)*750;y=(i//2)*430;montage.paste(image,(x+5,y+38));d.text((x+10,y+4),s['summary']['point_table']['filename'].split('_profile')[0],font=font,fill='#18363f')
montage.save(target/'all_sections_overlay.png')
# Enlarged crops are for inspection only; extracted coordinates are unchanged.
details=Image.new('RGB',(1000,4*350),'white');draw=ImageDraw.Draw(details)
boxes=[('断层拐角',(175,260,230,340)),('陡直断层段',(635,480,685,570)),('左侧边缘',(0,96,35,160)),('右侧边缘',(1265,0,1303,100))]
for i,(label,box) in enumerate(boxes):
    for j,(base,side) in enumerate([(old,'修改前'),(target,'修改后')]):
        image=Image.open(base/'section_02/bottom_overlay.png').convert('RGB').crop(box)
        image.thumbnail((480,290));ratio=min(480/image.width,290/image.height)
        image=image.resize((round(image.width*ratio),round(image.height*ratio)),Image.Resampling.NEAREST)
        details.paste(image,(j*500+10,i*350+45));draw.text((j*500+10,i*350+8),label+' · '+side,font=font,fill='#18363f')
details.save(out/'断层与边缘修正对比.png')
report={'revision':'20261018-fault-edge','source_job':'20261018_091120_6e3db9be','sections':comparison,
        'new_point_count':sum(s['summary']['valid_point_count'] for s in batch['sections']),
        'pending_connections':sum(s['summary']['pending_connection_count'] for s in batch['sections']),
        'native_reference_note':'Distances in pixels after aligning the original screenshot and uploaded panel frames; only this panel was compared to native PDF-derived endpoints. These are not geological depth accuracy or exact endpoint guarantees.',
        'synthetic_cases':json.loads((work/'fault_refinement_tests/report.json').read_text(encoding='utf-8')),
        'visual_check':'Latest overlay comparison inspected; six-panel final montage and crops require final inspection.',
        'original_user_results_preserved':str(old),'output':str(target)}
(out/'断层与边缘修正验证.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
(target/'verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
(target/'核对说明.txt').write_text('已在原图附近细化沉积区/空白区分界；不按最大 y 删除交点。只排除实测边框墨迹，不整列删除。红圈为颜色/线条或边框遮挡处需要核对的位置；红虚线为待确认连接。完全遮住的真实交点无法从栅格图保证恢复，未强行补点。六张标准 CSV 使用同一物理剖面编号 profile01，原始像素和待核对状态写入 notes。\n',encoding='utf-8-sig')
# Archive the old demo before switching it, never merge stale masks/calibration.
destination=(app/'auto_example').resolve();backup=(work/'auto_example_before_fault_edge').resolve()
assert destination.is_relative_to(app.resolve()) and destination.name=='auto_example'
assert backup.is_relative_to(work.resolve())
if destination.exists():
    if backup.exists():raise ValueError('Demo backup already exists; inspect before replacing again.')
    destination.rename(backup)
with zipfile.ZipFile(target/'result.zip','w',zipfile.ZIP_DEFLATED) as archive:
    for p in target.rglob('*'):
        if p.is_file() and p!=target/'result.zip':archive.write(p,str(p.relative_to(target)))
shutil.copytree(target,destination)
shutil.copyfile(target/'result.zip',out/'断层与边缘修正版结果.zip')
print(json.dumps({'sections':6,'points':report['new_point_count'],'pending':report['pending_connections'],'output':str(target)},ensure_ascii=False))
