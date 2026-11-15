from pathlib import Path
import json,shutil,zipfile
root=Path(__file__).resolve().parents[1];out=root/'outputs';target=out/'断层与边缘修正版';app=out/'sediment_bottom_app'
report=json.loads((out/'断层与边缘修正验证.json').read_text(encoding='utf-8'))
report['visual_check']='All six final overlay panels and four enlarged before/after crops visually inspected; candidates, occluded frame contacts and unresolved links still require user confirmation.'
batch=json.loads((target/'batch.json').read_text(encoding='utf-8'))
import sys
sys.path.insert(0,str(app/'engine'));import validated_bottom
validated_bottom.table(target/'batch_summary.csv',[{'section_id':s['id'],'status':s['status'],'point_count':s['summary']['valid_point_count'],
    'physical_calibrated':s['summary']['physical_calibrated'],'pending_connections':s['summary']['pending_connection_count']} for s in batch['sections']],
    ['section_id','status','point_count','physical_calibrated','pending_connections'])
for p in [out/'断层与边缘修正验证.json',target/'verification.json']:
    p.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
shutil.copyfile(out/'断层与边缘修正对比.png',target/'before_after_details.png')
with zipfile.ZipFile(target/'result.zip','w',zipfile.ZIP_DEFLATED) as archive:
    for p in target.rglob('*'):
        if p.is_file() and p!=target/'result.zip':archive.write(p,str(p.relative_to(target)))
# Only refreshing files in the already-switched, verified same revision demo.
assert json.loads((app/'auto_example/batch.json').read_text(encoding='utf-8'))['preparation_revision']=='20261018-fault-edge'
shutil.copytree(target,app/'auto_example',dirs_exist_ok=True)
shutil.copyfile(target/'result.zip',out/'断层与边缘修正版结果.zip')
with zipfile.ZipFile(out/'断层与边缘修正版结果.zip') as archive:assert archive.testzip() is None
print(json.dumps({'points':report['new_point_count'],'pending_connections':report['pending_connections'],'visual_checked':True}))
