from pathlib import Path
import json,urllib.request,base64,time,io,csv,zipfile
root=Path(__file__).resolve().parents[1];app=root/'outputs/sediment_bottom_app';url='http://127.0.0.1:8878'
def get(path):
    with urllib.request.urlopen(url+path,timeout=30) as r:return r.read()
boot=json.loads(get('/api/bootstrap'));assert boot['engine_version']=='all-intersections-validated-nearest-v3'
demo=json.loads(get('/api/jobs/auto-example'));assert sum(s['summary']['valid_point_count'] for s in demo['sections'])==8277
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
    time.sleep(.3)
assert job['status']=='done',job
assert job['section_count']==job['success_count']==6
total=0;constrained=0
for s in job['sections']:
    m=s['summary'];assert m['automatic_preparation']['revision']=='20261018-micro-bends'
    assert m['all_valid_points_preserved'] and m['unexplained_missing_trace_count']==0
    constrained+=m['automatic_preparation']['constrained_fault_count']
    path='/results/'+job['id']+'/'+s['id']+'/'
    table=m['point_table'];rows=list(csv.DictReader(io.StringIO(get(path+table['filename']+'?download=1').decode('utf-8-sig'))))
    assert len(rows[0])==16 and len(rows)==m['valid_point_count'];total+=len(rows)
    graph=json.loads(get(path+'graph.json'));expected=json.loads((root/'outputs/去除小回折修正版'/s['id']/'graph.json').read_text(encoding='utf-8'))
    assert {(n['pixel_x'],n['pixel_y']) for n in graph['nodes']}=={(n['pixel_x'],n['pixel_y']) for n in expected['nodes']}
    assert any('待核对原因' in r['notes'] for r in rows)
    page=get(path+'bottom_review.html').decode();assert 'function reviewText(n)' in page
assert total==8277 and constrained==59
with zipfile.ZipFile(io.BytesIO(get('/results/'+job['id']+'/point_tables.zip?download=1'))) as z:
    assert z.testzip() is None and len([n for n in z.namelist() if n.endswith('.csv')])==6
report={'url':url,'job_id':job['id'],'revision':'20261018-micro-bends','actual_two_file_http_upload':'passed',
        'successful_sections':6,'point_count':total,'constrained_faults':constrained,'same_geometry_as_delivered_result':True,
        'csv_and_review_reason_export':'passed','demo_updated':True,'browser_visual_check':'not completed; PNGs viewed and UI events checked in JS VM'}
(root/'outputs/小回折网页复测.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(report,ensure_ascii=False))
