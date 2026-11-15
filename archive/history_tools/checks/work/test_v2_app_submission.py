from pathlib import Path
import base64
import importlib.util
import json
import time

root=Path(__file__).resolve().parents[1];app_path=root/'outputs/sediment_bottom_app/app.py'
spec=importlib.util.spec_from_file_location('v2_app',app_path);app=importlib.util.module_from_spec(spec);spec.loader.exec_module(app)
data=root/'work/v2_app_submission';state=app.State(data)
source=root/'work/validated_tests'
def file(name):return {'name':name,'data':base64.b64encode((source/name).read_bytes()).decode()}
settings=json.loads((source/'raster.json').read_text(encoding='utf-8'))
payload={'mode':'raster-mask','files':{'image':file('image.png'),'mask':file('boundary.png'),'sediment':file('sediment.png')},
         'settings':{k:settings[k] for k in ['roi_px','calibration']}}
job=state.submit(payload);deadline=time.monotonic()+30
while time.monotonic()<deadline:
    job=state.public(state.jobs[job['id']])
    if job['status'] in ('done','failed'):break
    time.sleep(.05)
assert job['status']=='done',job
assert job['summary']['algorithm']=='all-intersections-validated-nearest-v3'
assert job['summary']['continuous_point_count']==156
assert {'graph.json','all_intersections.csv','bottom_points.csv','unresolved_connections.csv'}<=set(job['files'])
assert not 'first_intersection_columns.csv' in job['files']
assert (data/job['id']/'inputs/sediment.png').is_file()
try:
    missing={**payload,'files':{'image':file('image.png'),'mask':file('boundary.png')}}
    state.submit(missing);raise AssertionError('Missing region upload was accepted')
except ValueError as error:assert 'sediment' in str(error)
assert app.ENGINE_VERSION=='all-intersections-validated-nearest-v3'
report={'upload_and_job_submission':'passed','region_mask_required':'passed','new_result_files':'passed',
        'mode':'direct server-state integration, no browser or HTTP visual claim','points':156}
(source/'app_submission_report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(report,ensure_ascii=False))
