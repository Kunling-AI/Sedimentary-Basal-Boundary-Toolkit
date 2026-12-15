import importlib.util
import json
from pathlib import Path
import sys
import numpy as np
from PIL import Image,ImageDraw

root=Path(__file__).resolve().parents[1];engine=root/'src/engine'
sys.path.insert(0,str(engine))
import validated_bottom as core
import run_agent

folder=root/'runtime/tests/validated';folder.mkdir(parents=True,exist_ok=True)
region=np.zeros((80,80),dtype=bool);region[10:20]=True;region[40:50]=True
options=core.DEFAULTS.copy()
assert core.point_is_interface(region,[30,19.5],options)
assert core.point_is_interface(region,[30,9.5],options),'both region orientations must be eligible'
assert not core.point_is_interface(region,[30,15],options)
assert not core.point_is_interface(region,[30,70],options)
sources=[{'id':'A','points_px':[[1,19.5],[78,19.5]]},{'id':'B','points_px':[[1,49.5],[78,49.5]]}]
assert len(core.all_vector_hits(sources,20,0,79))==2
vertical=[{'id':'V','points_px':[[20,15],[20,45]]}]
assert sorted(p['pixel_y'] for p in core.all_vector_hits(vertical,20,0,79))==[15,45]
assert not core.validate_link([20,19.5],[21,49.5],region,np.ones_like(region),options)['accepted']

# A nearer valid point belongs to another component. Its shortcut must fail;
# the farther candidate along the actual diagonal interface must then win.
diagonal=np.zeros((80,80),dtype=bool)
for x in range(80):diagonal[max(0,x-8):x+1,x]=True
diagonal[6:11,27:34]=True
ink=Image.new('L',(80,80));draw=ImageDraw.Draw(ink)
draw.line([(0,0),(79,79)],fill=255);draw.line([(27,10),(33,10)],fill=255)
boundary=core.grow(np.asarray(ink)>0,3)
nodes=[{'node_id':'A','pixel_x':10.,'pixel_y':10.},
       {'node_id':'B','pixel_x':30.,'pixel_y':10.},
       {'node_id':'C','pixel_x':30.,'pixel_y':30.}]
test_options=dict(options,maximum_trace_gap_px=21)
edges,attempts,pending=core.nearest_connections(nodes,diagonal,boundary,test_options)
assert any(e['from_node']=='A' and e['to_node']=='C' for e in edges),(edges,attempts)
assert any(e['from_node']=='A' and e['to_node']=='B' and not e['accepted'] for e in attempts)
ordered,chains=core.assign_chains(nodes,edges,pending)
assert {n['node_id'] for n in ordered}=={'A','B','C'} and pending

gap_nodes=[{'node_id':'G1','pixel_x':5.,'pixel_y':20.},{'node_id':'G2','pixel_x':60.,'pixel_y':55.}]
gap_edges,gap_attempts,gap_pending=core.nearest_connections(gap_nodes,region,np.ones_like(region),options)
assert not gap_edges and not gap_pending,'Missing trace gaps must remain disconnected instead of drawing an unsupported diagonal'

# Display metadata may bridge a short visual interruption without changing the
# validated or pending topology, and collapses one continuous review run to one
# representative marker.
display_graph={'nodes':[{'node_id':'D1','pixel_x':1.,'pixel_y':20.,'polyline_id':'C1','needs_review':True,'review_reasons':['thin']},
                        {'node_id':'D2','pixel_x':2.,'pixel_y':20.,'polyline_id':'C1','needs_review':True,'review_reasons':['thin']},
                        {'node_id':'D3','pixel_x':8.,'pixel_y':21.,'polyline_id':'C2','needs_review':True,'review_reasons':['thin']}],
               'edges':[{'from_node':'D1','to_node':'D2','status':'validated','accepted':True}],'pending':[]}
original_edges=list(display_graph['edges']);core.add_display_metadata(display_graph)
assert display_graph['edges']==original_edges and len(display_graph['display_bridges'])==1
assert display_graph['display_bridges'][0]['display_only'] is True and len(display_graph['review_regions'])==1
assert sum(bool(n.get('review_marker')) for n in display_graph['nodes'])==1

Image.new('RGB',(80,80),'white').save(folder/'image.png')
Image.fromarray(region.astype('uint8')*255).save(folder/'sediment.png')
sources.extend([{'id':'internal','points_px':[[1,15],[78,15]]},
                {'id':'tail','points_px':[[1,70],[78,70]]}])
(folder/'candidates.json').write_text(json.dumps({'boundaries':sources}),encoding='utf-8')
config={'name':'two independent bottom crossings','mode':'vector-candidates','image':'image.png',
        'candidates':'candidates.json','sediment_mask':'sediment.png','roi_px':[1,1,78,78],
        'calibration':{'x_origin_px':1,'scale_bar_px':[1,78],'scale_bar_km':7.7,'depth_ticks':[[0,0],[70,7]]},
        'out':'vector_result'}
(folder/'vector.json').write_text(json.dumps(config),encoding='utf-8')
result=run_agent.run_job(folder/'vector.json')
meta=json.loads((folder/'vector_result/run_metadata.json').read_text(encoding='utf-8'))
graph=json.loads((folder/'vector_result/graph.json').read_text(encoding='utf-8'))
assert len(graph['nodes'])==156 and meta['multi_intersection_trace_count']==78,meta
assert meta['all_valid_points_preserved'] and meta['polyline_count']==2
assert {p['source_segment_id'] for p in graph['nodes']}=={'A','B'}
assert not graph['pending']
# The scan region alone does not identify a physical plot origin.
assert all(n['depth_km'] is None and n['distance_km'] is None for n in graph['nodes'])
# Raster mode must also retain both disconnected strokes on every ray.
target=Image.new('L',(80,80),255);draw=ImageDraw.Draw(target)
draw.line([(1,19),(78,19)],fill=0);draw.line([(1,49),(78,49)],fill=0);draw.line([(1,70),(78,70)],fill=0)
target.save(folder/'boundary.png')
raster=dict(config,mode='raster-mask',boundary_mask='boundary.png',out='raster_result')
(folder/'raster.json').write_text(json.dumps(raster),encoding='utf-8');run_agent.run_job(folder/'raster.json')
raster_meta=json.loads((folder/'raster_result/run_metadata.json').read_text(encoding='utf-8'))
assert raster_meta['multi_intersection_trace_count']==78 and raster_meta['valid_point_count']==156
missing=dict(config);missing.pop('sediment_mask');missing['out']='missing_region'
(folder/'missing.json').write_text(json.dumps(missing),encoding='utf-8')
try:run_agent.run_job(folder/'missing.json');raise AssertionError('Missing semantic mask must fail')
except ValueError as error:assert 'sediment_mask' in str(error)
report={'two_crossings_per_ray':'passed','both_region_orientations':'passed','interior_and_fault_tail_rejection':'passed',
        'try_farther_candidate_after_nearest_fails':'passed','unmatched_point_retained_and_flagged':'passed',
        'coincident_vertical_edge_endpoints':'passed','unsupported_gap_not_drawn':'passed','compact_review_display_bridge':'passed','generic_vector_and_raster_runs':'passed','required_region_mask':'passed'}
(folder/'test_report.json').write_text(json.dumps(report,indent=2),encoding='utf-8');print(json.dumps(report))
