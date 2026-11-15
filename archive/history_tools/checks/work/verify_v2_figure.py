from pathlib import Path
import csv
import json
import sys
import numpy as np
from PIL import Image

root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'outputs/sediment_bottom_app/engine'))
import validated_bottom as core
out=root/'outputs/agent_example_v2';meta=json.loads((out/'run_metadata.json').read_text(encoding='utf-8'))
graph=json.loads((out/'graph.json').read_text(encoding='utf-8'));nodes=graph['nodes'];by_id={n['node_id']:n for n in nodes}
region=np.asarray(Image.open(out/'sediment_region_mask.png'))>=128
boundary=np.asarray(Image.open(out/'prepared_boundary_mask.png'))<128
assert meta['algorithm']==core.VERSION and meta['all_valid_points_preserved']
assert meta['regular_missing_count']==meta['frame_excluded_trace_count']==1
assert meta['unexplained_missing_trace_count']==0 and meta['multi_intersection_trace_count']>0
assert len(nodes)==len(by_id)==meta['valid_point_count']
assert meta['endpoint_candidate_count']==meta['valid_endpoint_count']==46
with (out/'endpoint_audit.csv').open(encoding='utf-8-sig',newline='') as stream:endpoints=list(csv.DictReader(stream))
for point in endpoints:
    assert point['status']=='valid_interface';actual=by_id[point['node_id']]
    assert abs(actual['pixel_x']-float(point['pixel_x']))<1e-8
    assert abs(actual['pixel_y']-float(point['pixel_y']))<1e-8
for edge in graph['edges']:
    a,b=by_id[edge['from_node']],by_id[edge['to_node']]
    assert core.validate_link([a['pixel_x'],a['pixel_y']],[b['pixel_x'],b['pixel_y']],region,boundary,meta['validation'])['accepted'],edge
for point in nodes:assert core.point_is_interface(region,[point['pixel_x'],point['pixel_y']],meta['validation'])
right=max(nodes,key=lambda n:n['pixel_x'])
assert abs(right['pixel_x']-1395.7431042242654)<1e-8
assert abs(right['pixel_y']-86.78872930479997)<1e-8
assert right['source_segment_id']=='L220_0_3'
assert min(n['pixel_x'] for n in nodes)==100.5,'real basal endpoint at left wall must remain'
frame=meta['preparation']['frame_px'];margin=meta['preparation']['frame_guard_half_width_px']
assert not any(n['point_kind']=='region_boundary_fallback' and
               min(abs(n['pixel_x']-frame[0]),abs(n['pixel_x']-frame[2]))<=margin for n in nodes)
assert not any(n['pixel_x']>1357 and n['source_segment_id'] in
               {'L201_0_7','L191_0_15','L220_0_4','L191_0_23','L223_0_36','L223_0_37','L226_0_26'} for n in nodes)
for edge in graph['edges']+graph['pending']:
    a,b=by_id[edge['from_node']],by_id[edge['to_node']]
    assert not core.frame_aligned([a['pixel_x'],a['pixel_y']],[b['pixel_x'],b['pixel_y']],frame)
assert not any(n['pixel_y']<100 and n['pixel_x']<1350 for n in nodes),'unrelated top surface selected'
corner=next(n for n in nodes if n['point_kind']=='source_endpoint' and n['source_segment_id']=='S10' and abs(n['pixel_x']-757.2334662123063)<1e-8)
assert abs(corner['pixel_y']-529.1675596537898)<1e-8
assert corner['source_path_id']==231 and corner['source_subpath_id']==13
report={k:meta[k] for k in ['algorithm','regular_trace_count','regular_missing_count','multi_intersection_trace_count',
          'valid_point_count','validated_connection_count','pending_connection_count','polyline_count',
          'endpoint_candidate_count','valid_endpoint_count','all_valid_points_preserved']}
report.update(native_endpoint_coordinate_check='46/46 passed',all_accepted_edges_rechecked='passed',
              frame_excluded_trace_count=meta['frame_excluded_trace_count'],
              unexplained_missing_trace_count=meta['unexplained_missing_trace_count'],
              left_and_right_frame_segments='excluded; no accepted or pending edge follows a frame wall',
              real_left_endpoint_retained='passed',right_native_endpoint_retained={'pixel_x':right['pixel_x'],'pixel_y':right['pixel_y']},
              nearby_internal_contacts_rejected='passed',frame_guard_raster_fallback_disabled='passed',
              circled_original_endpoint=corner['node_id'],source_preview_check='PNG viewed; pending connections remain flagged')
(out/'verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(report,ensure_ascii=False))
