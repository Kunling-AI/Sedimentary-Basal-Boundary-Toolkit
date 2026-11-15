from pathlib import Path
import csv,hashlib,io,json,urllib.request,urllib.parse,zipfile
root=Path(__file__).resolve().parents[1];out=root/'outputs';app=out/'sediment_bottom_app'
base=json.loads((app/'data/current-service.json').read_text(encoding='utf-8-sig'))['url']
def get(path):
    with urllib.request.urlopen(base+path,timeout=15) as response:return response.read()
boot=json.loads(get('/api/bootstrap'))
assert boot['app_build']=='20261018-literature-metadata-v5'
page=get('/').decode('utf-8')
assert 'id="pdf" type="file"' in page and 'id="imageFile" type="file"' in page
assert "setMode(false)" in page and 'auto-paper' in page and 'auto-raster' in page
review=get('/results/auto-example/batch_review.html').decode('utf-8')
assert 'T80' in review and 'restored_basement' in review
batch=json.loads(get('/results/auto-example/batch.json'));checks=[]
for section in batch['sections']:
    prefix='/results/auto-example/'+section['id']+'/'
    name=section['summary']['point_table']['filename']
    payload=get(prefix+urllib.parse.quote(name)+'?download=1')
    reader=csv.DictReader(io.StringIO(payload.decode('utf-8-sig')));rows=list(reader)
    assert len(reader.fieldnames)==16 and len(rows)==section['summary']['valid_point_count']
    assert all(r['profile_id']=='Fig9' and r['horizon_name']=='T80' and r['horizon_type']=='restored_basement' for r in rows)
    assert get(prefix+'bottom_points.csv')==payload
    evidence=json.loads(get(prefix+'metadata_evidence.json'))
    assert evidence['evidence']['status']=='verified_cross_figure'
    html=get(prefix+'bottom_review.html').decode('utf-8')
    assert 'identityNotice' in html and 'T80' in html and 'restored_basement' in html
    checks.append({'section':section['id'],'rows':len(rows),'filename':name,'download_sha256':hashlib.sha256(payload).hexdigest()})
with zipfile.ZipFile(io.BytesIO(get('/results/auto-example/point_tables.zip?download=1'))) as z:
    assert len(z.namelist())==6 and z.testzip() is None
report={'input_url':base+'/','results_url':base+'/results/auto-example/batch_review.html',
    'app_build':boot['app_build'],'http_input_page_checked':True,'pdf_and_image_inputs_present':True,
    'default_mode':'auto-paper','six_csv_downloads_and_compatibility_aliases_checked':True,
    'literature_evidence_and_review_pages_checked':True,'total_points':sum(c['rows'] for c in checks),'checks':checks,
    'limits':'HTTP content and export checks; no new browser screenshot or new extraction run in this metadata-only change.'}
(out/'论文元数据网页验证.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({k:v for k,v in report.items() if k not in ['checks','limits']},ensure_ascii=False))
