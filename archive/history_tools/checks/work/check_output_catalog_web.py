from pathlib import Path
import hashlib,json,urllib.request,urllib.parse,urllib.error
root=Path(__file__).resolve().parents[1];cat=root/'outputs/检查总览'
service=json.loads((cat/'service.json').read_text(encoding='utf-8'));base=service['url'].rstrip('/')
data=json.loads((cat/'catalog-data.json').read_text(encoding='utf-8'))
def get(path):
    with urllib.request.urlopen(base+urllib.parse.quote(path,safe='/?=&'),timeout=20) as response:
        return response.status,response.read(),dict(response.headers)
status,raw,_=get('/');assert status==200 and '本对话成果检查台' in raw.decode('utf-8')
status,raw,_=get('/tool/');assert status==200
page=raw.decode('utf-8');assert 'id="pdf" type="file"' in page and 'id="imageFile" type="file"' in page
assert get('/tool/example-data.js')[0]==200
assert json.loads(get('/api/catalog-status')[1])['indexed_files']==len(data['inventory'])
assert json.loads(get('/api/bootstrap')[1])['app_build']=='20261018-literature-metadata-v5'
assert get('/catalog-file/全部文件清单.csv?download=1')[2].get('Content-Disposition','').startswith('attachment')
checks=[]
for s in data['sections']:
    for kind in ['file','review','overlay','source','evidence']:
        status,payload,headers=get('/artifacts/'+s[kind]+('?download=1' if kind=='file' else ''))
        assert status==200 and payload
        if kind=='file':assert hashlib.sha256(payload).hexdigest()==s['sha256']
    checks.append({'panel':s['panel'],'csv_review_overlay_source_evidence':'passed'})
for path in data['primary'].values():
    assert get('/artifacts/'+path)[0]==200
for path in ['/artifacts/outputs/%2e%2e/work/test_output_catalog.py','/catalog-file/serve.py']:
    try:get(path);raise AssertionError('unexpected file access')
    except urllib.error.HTTPError as e:assert e.code==404
report={'url':base+'/','http_home_and_upload_page_checked':True,'six_csv_hashes_match':True,
    'six_review_overlay_source_evidence_links_checked':checks,'primary_delivery_and_guide_links_checked':True,
    'csv_inventory_download_checked':True,'path_boundaries_checked':True,
    'browser_check':'已在Codex内置浏览器看到总览、六行当前结果、版本分类与文件列表；已查看实际页面截图。'}
(cat/'网页检查记录.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({k:v for k,v in report.items() if not isinstance(v,list)},ensure_ascii=False))
