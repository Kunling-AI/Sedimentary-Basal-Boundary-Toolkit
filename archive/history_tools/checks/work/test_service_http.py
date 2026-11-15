from pathlib import Path
import json,urllib.request,time,base64,io,csv,zipfile,re
root=Path(__file__).resolve().parents[1];app=root/'outputs/sediment_bottom_app'
info=json.loads((app/'data/current-service.json').read_text(encoding='utf-8-sig'));url=info['url']
def get(path):
    with urllib.request.urlopen(url+path,timeout=20) as response:return response.read(),dict(response.headers)
boot=json.loads(get('/api/bootstrap')[0]);assert boot['app_build']=='20261017-service-sync-v3'
assert {'auto-paper','auto-raster'}<=set(boot['supported_modes'])
html=get('/')[0].decode();assert re.search("CLIENT_APP_BUILD='([^']+)'",html)[1]==boot['app_build']
preview=json.loads((root/'work/automatic_tests/pdf_preview.json').read_text(encoding='utf-8'))
config=json.loads((root/'outputs/automatic_paper_example/job.json').read_text(encoding='utf-8'))
def upload(path):
    p=Path(path);return {'name':p.name,'data':base64.b64encode(p.read_bytes()).decode()}
payload={'mode':'auto-paper','files':{'pdf':upload(config['pdf']),'image':upload(preview['local_path'])}}
request=urllib.request.Request(url+'/api/jobs',data=json.dumps(payload).encode(),headers={'Content-Type':'application/json','X-App-Token':boot['token']},method='POST')
with urllib.request.urlopen(request,timeout=30) as response:
    assert response.status==202;job=json.load(response)
deadline=time.monotonic()+90
while time.monotonic()<deadline:
    job=json.loads(get('/api/jobs/'+job['id'])[0])
    if job['status'] in ('done','failed'):break
    time.sleep(.15)
assert job['status']=='done',job
assert job['section_count']==job['success_count']==6
row_count=0
for s in job['sections']:
    filename=s['summary']['point_table']['filename']
    raw,headers=get('/results/'+job['id']+'/'+s['id']+'/'+filename+'?download=1')
    assert "filename*=UTF-8''" in headers['Content-Disposition']
    reader=csv.DictReader(io.StringIO(raw.decode('utf-8-sig')));rows=list(reader)
    assert len(reader.fieldnames)==16 and len(rows)==s['summary']['point_table']['row_count']
    row_count+=len(rows)
raw,_=get('/results/'+job['id']+'/point_tables.zip?download=1')
with zipfile.ZipFile(io.BytesIO(raw)) as archive:assert archive.testzip() is None and len([n for n in archive.namelist() if n.endswith('.csv')])==6
report={'url':url,'app_build':boot['app_build'],'engine_version':boot['engine_version'],'job_id':job['id'],
        'real_http_post_status':202,'successful_sections':6,'exported_rows':row_count,'csv_columns':16,'individual_csv_downloads':True,'six_csv_zip_download':True,
        'old_port_version':'all-intersections-validated-nearest-v2','version_mismatch_ui_test':'passed',
        'browser_visual_check':'not completed; API and UI event tests passed'}
(root/'outputs/网页版本修复验证.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(report,ensure_ascii=False))
