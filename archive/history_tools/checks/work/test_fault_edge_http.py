from pathlib import Path
import json,urllib.request,base64,time,io,csv,zipfile
root=Path(__file__).resolve().parents[1];app=root/'outputs/sediment_bottom_app'
info=json.loads((app/'data/current-service.json').read_text(encoding='utf-8-sig'));url=info['url']
def get(path):
    with urllib.request.urlopen(url+path,timeout=30) as response:return response.read()
boot=json.loads(get('/api/bootstrap'));assert boot['engine_version']=='all-intersections-validated-nearest-v3'
demo=json.loads(get('/api/jobs/auto-example'));assert sum(s['summary']['valid_point_count'] for s in demo['sections'])==8410
assert all(s['summary']['automatic_preparation']['revision']=='20261018-fault-edge' for s in demo['sections'])
config=json.loads((app/'data/20261018_091120_6e3db9be/job.json').read_text(encoding='utf-8'))
def upload(path):
    p=Path(path);return {'name':p.name,'data':base64.b64encode(p.read_bytes()).decode()}
payload={'mode':'auto-paper','files':{'pdf':upload(config['pdf']),'image':upload(config['image'])}}
request=urllib.request.Request(url+'/api/jobs',data=json.dumps(payload).encode(),headers={'Content-Type':'application/json','X-App-Token':boot['token']},method='POST')
with urllib.request.urlopen(request,timeout=30) as response:assert response.status==202;job=json.load(response)
deadline=time.monotonic()+180
while time.monotonic()<deadline:
    job=json.loads(get('/api/jobs/'+job['id']))
    if job['status'] in ('done','failed'):break
    time.sleep(.2)
assert job['status']=='done',job
assert job['section_count']==job['success_count']==6
total=0
for section in job['sections']:
    m=section['summary'];assert m['automatic_preparation']['revision']=='20261018-fault-edge'
    assert m['all_valid_points_preserved'] and m['point_table']['row_count']==m['valid_point_count']
    filename=m['point_table']['filename'];assert filename.startswith('Yu2026_Fig9') and '_profile01_' in filename
    path='/results/'+job['id']+'/'+section['id']+'/'
    reader=csv.DictReader(io.StringIO(get(path+filename+'?download=1').decode('utf-8-sig')));rows=list(reader)
    assert len(reader.fieldnames)==16 and len(rows)==m['valid_point_count'];total+=len(rows)
    graph=json.loads(get(path+'graph.json'))
    expected=json.loads((root/'outputs/断层与边缘修正版'/section['id']/'graph.json').read_text(encoding='utf-8'))
    assert {(n['pixel_x'],n['pixel_y']) for n in graph['nodes']}=={(n['pixel_x'],n['pixel_y']) for n in expected['nodes']}
assert total==8410
raw=get('/results/'+job['id']+'/point_tables.zip?download=1')
with zipfile.ZipFile(io.BytesIO(raw)) as archive:assert archive.testzip() is None and len([n for n in archive.namelist() if n.endswith('.csv')])==6
report={'url':url,'job_id':job['id'],'pipeline_revision':'20261018-fault-edge','real_http_upload_processing_download':'passed',
        'successful_sections':6,'point_count':total,'same_geometry_as_delivered_fix':True,'standard_csv_fields':16,
        'demo_refreshed':True,'browser_visual_check':'not completed; final overlay images inspected and UI events checked'}
(root/'outputs/断层边缘网页复测.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(report,ensure_ascii=False))
