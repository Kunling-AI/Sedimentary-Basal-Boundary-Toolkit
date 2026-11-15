import base64
import csv
import importlib.util
import io
import json
from pathlib import Path
import threading
import time
from urllib.error import HTTPError
from urllib.request import Request,urlopen
import zipfile
from PIL import Image

root=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('local_app',root/'outputs/sediment_bottom_app/app.py')
app=importlib.util.module_from_spec(spec); spec.loader.exec_module(app)
server=app.ThreadingHTTPServer(('127.0.0.1',0),app.Handler)
server.state=app.State(root/'work/app_test_data')
threading.Thread(target=server.serve_forever,daemon=True).start()
base=f'http://127.0.0.1:{server.server_port}'

def request(path,payload=None,token=None):
    headers={'X-App-Token':token or server.state.token}
    body=None if payload is None else json.dumps(payload).encode()
    if body: headers['Content-Type']='application/json'
    try:
        with urlopen(Request(base+path,data=body,headers=headers),timeout=10) as response:
            return response.status,response.read()
    except HTTPError as error: return error.code,error.read()

def jget(path):
    code,data=request(path); assert code==200,(code,data)
    return json.loads(data)

def finish(payload):
    code,data=request('/api/jobs',payload); assert code==202,(code,data)
    ident=json.loads(data)['id']; deadline=time.monotonic()+120
    while time.monotonic()<deadline:
        job=jget('/api/jobs/'+ident)
        if job['status']=='done': return job
        assert job['status']!='failed',job
        time.sleep(.5)
    raise AssertionError('job timeout')

try:
    assert jget('/api/bootstrap')['app']=='sediment-bottom-local'
    example=jget('/api/jobs/example')
    assert example['summary']['continuous_point_count']==1371
    assert request('/api/jobs',{'mode':'yu-fig9e'},token='invalid')[0]==403
    assert request('/api/jobs',{'mode':'wrong'})[0]==400
    assert request('/results/example/../app.py')[0]==404
    actual=finish({'mode':'yu-fig9e','use_example':True,'step_px':1})
    points=jget('/results/'+actual['id']+'/points.json')['points']
    assert len(points)==1371 and float(points[-1]['pixel_x'])>1396
    assert actual['summary']['regular_missing_count']==0
    assert actual['summary']['geographic_start']['longitude'] is None
    assert actual['summary']['review_status']=='awaiting_visual_review'
    code,data=request('/results/'+actual['id']+'/result.zip'); assert code==200
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        assert archive.testzip() is None
        assert {'bottom_continuous.csv','source_preview.png','job.json'}<=set(archive.namelist())
    image=io.BytesIO(); Image.new('RGB',(96,64),'white').save(image,format='PNG')
    boundaries={'boundaries':[{'id':'low','points_px':[[1,40],[94,30]]},
                              {'id':'high','points_px':[[1,10],[94,20]]}]}
    generic=finish({'mode':'vector-candidates','files':{
       'image':{'name':'新图.png','data':base64.b64encode(image.getvalue()).decode()},
       'candidates':{'name':'candidates.json','data':base64.b64encode(json.dumps(boundaries).encode()).decode()}},
       'settings':{'roi_px':[1,1,94,62],'calibration':{'x_origin_px':1,'scale_bar_px':[1,94],
                   'scale_bar_km':9.3,'depth_ticks':[[0,0],[60,6]]}}})
    first=jget('/results/'+generic['id']+'/points.json')['points'][0]
    assert abs(float(first['pixel_y'])-40)<1e-7
    assert abs(float(first['depth_km'])-4)<1e-7
    assert generic['summary']['regular_trace_count']==94
    assert generic['summary']['geographic_start']['longitude'] is None
    report={'http_example_job':actual['id'],'right_end_px':float(points[-1]['pixel_x']),
            'point_count':len(points),'new_uploaded_vector_job':generic['id'],
            'token_and_path_checks':'passed','result_zip_crc':'passed'}
    (root/'work/local_app_test_report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False))
finally:
    server.shutdown(); server.server_close()
