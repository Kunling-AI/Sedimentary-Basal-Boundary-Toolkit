from pathlib import Path
import csv
import importlib.util
import json
import subprocess
import sys
from PIL import Image,ImageDraw

root=Path(__file__).resolve().parents[1]
scripts=root/'outputs/sediment-bottom-agent/scripts'
sys.path.insert(0,str(scripts))
import run_agent as runner
temp=root/'work/agent_tests'; temp.mkdir(exist_ok=True)
im=Image.new('RGB',(200,120),'white'); d=ImageDraw.Draw(im)
d.line([(10,40),(70,60)],fill='black',width=3)
d.line([(80,50),(180,30)],fill='black',width=3)
d.line([(100,10),(100,115)],fill='black',width=3)
d.line([(10,110),(180,110)],fill='black',width=3)
d.text((70,90),'LABEL',fill='black'); im.save(temp/'image.png')
im.convert('L').save(temp/'mask.png')
config={'name':'synthetic','mode':'raster-mask','image':'image.png','boundary_mask':'mask.png',
        'roi_px':[11,10,179,110],'step_px':1,
        'calibration':{'x_origin_px':10,'scale_bar_px':[10,110],'scale_bar_km':10,
                       'depth_ticks':[[10,0],[60,5],[110,10]]},
        'exclusions':{'polygons_px':[[[9,105],[181,105],[181,119],[9,119]],
                                    [[60,75],[130,75],[130,104],[60,104]]],
                      'lines_px':[{'points':[[100,10],[100,115]],'width_px':7}]},
        'fault_ranges_px':[[97,103]],'out':'raster_result'}
runner.write_json(temp/'raster.json',config)
raster=runner.run_job(temp/'raster.json')
with (temp/'raster_result/first_intersection_columns.csv').open(encoding='utf-8-sig') as f:
    raw=list(csv.DictReader(f))
assert any(r['status']=='no_valid_intersection' and float(r['pixel_x'])==100 for r in raw)
assert max(float(r['pixel_y']) for r in raw if r['pixel_y'])<65
assert abs(float(raw[0]['pixel_y'])-40)<1
assert runner.read_json(temp/'raster_result/run_metadata.json')['review_status']=='awaiting_visual_review'
assert runner.read_json(temp/'raster_result/run_metadata.json')['geographic_start']['longitude'] is None
vector=dict(config,mode='vector-candidates',candidates='candidates.json',out='vector_result')
runner.write_json(temp/'vector.json',vector)
runner.write_json(temp/'candidates.json',{'boundaries':[{'id':'A','points_px':[[10,40],[70,60]]},
                                                     {'id':'B','points_px':[[80,50],[180,30]]}]})
result=runner.run_job(temp/'vector.json')
with (temp/'vector_result/first_intersection_columns.csv').open(encoding='utf-8-sig') as f:
    rows=list(csv.DictReader(f))
assert sum(r['status']=='no_valid_intersection' for r in rows)==9
with (temp/'vector_result/bottom_continuous.csv').open(encoding='utf-8-sig') as f:
    pts=list(csv.DictReader(f))
assert {r['polyline_id'] for r in pts}=={'C01'}
assert any(r['point_kind']=='constructed_connection' for r in pts)
assert (temp/'vector_result/bottom_depth.svg').read_text(encoding='utf-8').count('<polyline ')==1
bad=dict(config,mode='unknown',out='bad_result'); runner.write_json(temp/'bad.json',bad)
runner.write_json(temp/'batch.json',{'jobs':['raster.json','bad.json','vector.json'],'summary':'summary.json'})
process=subprocess.run([sys.executable,str(scripts/'run_agent.py'),'--batch',str(temp/'batch.json')],capture_output=True)
assert process.returncode==1
summary=runner.read_json(temp/'summary.json')['results']
assert [r['status'] for r in summary]==['success','failed','success']
print('PASS: raster frame/text/fault exclusion, line center, missing traces, vector calibration and continuity, batch failure isolation, unverified review status, null geography.')
