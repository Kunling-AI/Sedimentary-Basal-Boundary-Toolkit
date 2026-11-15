import json,sys
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'src/engine'))
import validated_bottom as core
import run_agent
folder=root/'runtime/tests/frame';folder.mkdir(parents=True,exist_ok=True)
frame=[4,4,75,75]
assert core.frame_aligned([4,4],[4,75],frame)
assert core.frame_aligned([74.8,4],[75,75],frame)
assert not core.frame_aligned([4,45],[70,50],frame),'real edge meeting wall must survive'
assert not core.frame_aligned([75,15],[65,75],frame),'steep sloping bottom must survive'
assert not core.frame_aligned([50,4],[50,75],frame),'vertical edge away from frame must survive'
sources=[{'id':'continuous','points_px':[[4,4],[4,45],[40,45],[75,45],[75,75]],'preferred':True},
         {'id':'steep','points_px':[[75,15],[65,75]],'preferred':True}]
cleaned,rejected=core.remove_frame_segments(sources,frame)
assert len(rejected)==2 and len(cleaned)==2
assert cleaned[0]['points_px']==[[4,45],[40,45],[75,45]]
region=np.zeros((80,80),dtype=bool);region[5:46,4:76]=True
Image.new('RGB',(80,80),'white').save(folder/'image.png')
Image.fromarray(region.astype('uint8')*255).save(folder/'region.png')
source=[{'id':'bottom','points_px':[[4,45],[75,45]]},
        {'id':'left_frame','points_px':[[4,4],[4,75]]},
        {'id':'right_frame','points_px':[[75,4],[75,75]]}]
(folder/'candidates.json').write_text(json.dumps({'boundaries':source}),encoding='utf-8')
job={'mode':'vector-candidates','image':'image.png','candidates':'candidates.json','sediment_mask':'region.png',
     'roi_px':frame,'frame_px':frame,'frame_margin_px':3,'step_px':1,
     'calibration':{'x_origin_px':4,'scale_bar_px':[4,74],'scale_bar_km':7,'depth_ticks':[[5,0],[75,7]]},
     'out':'vector'}
(folder/'vector.json').write_text(json.dumps(job),encoding='utf-8');run_agent.run_job(folder/'vector.json')
graph=json.loads((folder/'vector/graph.json').read_text(encoding='utf-8'))
assert len(graph['nodes'])==72 and {n['source_segment_id'] for n in graph['nodes']}=={'bottom'}
assert min(n['pixel_x'] for n in graph['nodes'])==4 and max(n['pixel_x'] for n in graph['nodes'])==75
ink=Image.new('L',(80,80),255);draw=ImageDraw.Draw(ink)
for s in source:draw.line([tuple(p) for p in s['points_px']],fill=0,width=1)
ink.save(folder/'boundary.png')
raster=dict(job,mode='raster-mask',boundary_mask='boundary.png',out='raster')
(folder/'raster.json').write_text(json.dumps(raster),encoding='utf-8');run_agent.run_job(folder/'raster.json')
graph=json.loads((folder/'raster/graph.json').read_text(encoding='utf-8'))
assert len(graph['nodes'])==64 and all(n['pixel_y']==45 for n in graph['nodes'])
assert all(7<n['pixel_x']<72 for n in graph['nodes'])
for bad_frame,bad_margin in [([float('nan'),4,75,75],3),([4,4,80,75],3),(frame,-1),(frame,100)]:
    try:core.validate_frame(bad_frame,bad_margin,(80,80));raise AssertionError('invalid frame accepted')
    except ValueError:pass
report={'left_and_right_wall_segments_excluded':'passed','real_boundary_meeting_wall_retained':'passed',
        'steep_and_interior_vertical_edges_retained':'passed','vector_frame_contact_endpoints_preserved':'passed',
        'raster_frame_guard_kept_empty':'passed','invalid_frame_options_rejected':'passed'}
(root/'runtime/tests/frame_check.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps(report))
