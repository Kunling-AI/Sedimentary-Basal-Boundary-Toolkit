import csv,json
from pathlib import Path
from collections import Counter
import numpy as np

root=Path('outputs')
def read(name):
    with (root/name).open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))

rows=read('fig9e_bottom_100m.csv')
source=read('fig9e_bottom_source_segments_100m.csv')
connections=read('fig9e_fault_connections.csv')
assert len(rows)==1170 and len(source)==1086 and len(connections)==22
assert {r['segment_id'] for r in rows}=={'C01'}
assert [int(r['point_id']) for r in rows]==list(range(1,len(rows)+1))
origin=[r for r in rows if r['sample_kind']!='fault_connector_interpolation']
assert len(origin)==len(source)
for original,now in zip(source,origin):
    assert original['segment_id']==now['source_segment_id']
    for field in ['form_x','form_y','pixel_x','pixel_y','distance_km','depth_km','sample_kind']:
        assert original[field]==now[field],(field,original,now)
assert Counter(r['incoming_edge_kind'] for r in rows)['fault_connection']==106
assert sum(r['sample_kind']=='fault_connector_interpolation' for r in rows)==84
for connector in connections:
    cid=connector['connector_id']
    indices=[i for i,r in enumerate(rows) if r['connector_id']==cid]
    assert indices and indices==list(range(min(indices),max(indices)+1))
    a=rows[min(indices)-1]; b=rows[max(indices)]
    assert a['source_segment_id']==connector['from_segment']
    assert b['source_segment_id']==connector['to_segment']
    points=np.array([[float(r['distance_km']),float(r['depth_km'])]
                     for r in rows[min(indices)-1:max(indices)+1]])
    assert np.max(np.linalg.norm(np.diff(points,axis=0),axis=1))<=.100003
assert (root/'fig9e_bottom_depth.svg').read_text(encoding='utf-8').count('<polyline')==1
metadata=json.loads((root/'fig9e_metadata.json').read_text(encoding='utf-8'))
assert metadata['polyline_count']==1 and metadata['fault_connection_count']==22
print('PASS: one ordered continuous polyline; all 22 faults connected; 84 connector samples; original 1086 points unchanged; 100 m maximum connector step; one SVG path')
