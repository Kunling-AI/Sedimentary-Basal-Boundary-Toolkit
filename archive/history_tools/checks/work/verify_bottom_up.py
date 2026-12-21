from pathlib import Path
import copy
import csv
import importlib.util
import json
import numpy as np
from pypdf import PdfReader

root=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('scan',root/'outputs/extract_bottom_up.py')
scan=importlib.util.module_from_spec(spec); spec.loader.exec_module(scan)

def source(points,index=0):
    return {'points_form':points,'path_id':index,'subpath_id':0,
            'source_segment_id':f'S{index:02d}'}

# Multiple crossings: retain the first encountered when traveling upward.
folded=source([[0,2],[4,2],[0,8],[4,8]])
hit=scan.vector_first_intersection([folded],2,10,0)
assert hit['y']==8 and hit['intersection_count']==3
assert scan.vector_first_intersection([folded],5,10,0) is None
vertical=source([[2,3],[2,9]],1)
assert scan.vector_first_intersection([vertical],2,10,0)['y']==9
joint=source([[0,1],[2,4],[4,1]],2)
assert scan.vector_first_intersection([joint],2,10,0)['intersection_count']==1

# A masked fault below the true boundary must not become the first encounter.
mask=np.zeros((20,4),dtype=bool); mask[5,0]=True; mask[15,0]=True; mask[9,2]=True
excluded=np.zeros_like(mask); excluded[15,0]=True
ys=scan.raster_first_intersections(mask,excluded)
assert ys[0]==5 and np.isnan(ys[1]) and ys[2]==9 and np.isnan(ys[3])

# Strong color-invariance test: replace EVERY PDF fill/stroke color.
pdf=next(Path('C:/Users/example/Desktop/Lang2026_jiang/文献/files/63').glob('*.pdf'))
reader=PdfReader(pdf)
paths=scan.utils.parse_form(reader.pages[8]['/Resources']['/XObject']['/I10'].get_object(),reader)
args=(scan.utils.PANEL,scan.utils.FIGURE_WIDTH,scan.utils.FIGURE_HEIGHT)
expected,_,_,_=scan.prepare_valid_boundaries(paths,*args)
changed=copy.deepcopy(paths)
for index,path in enumerate(changed):
    path['fill_rgb']=[1.,1.,1.] if index%2 else [0.,0.,0.]
    path['stroke_rgb']=[0.7,0.1,0.9]
actual,_,_,_=scan.prepare_valid_boundaries(changed,*args)
assert expected==actual and len(actual)==23
old=json.loads((root/'outputs/fig9e_bottom_native.json').read_text(encoding='utf-8'))['segments']
assert {(s['path_id'],s['subpath_id']) for s in actual}=={(s['path_id'],s['subpath_id']) for s in old}

out=root/'outputs/bottom_up'
metadata=json.loads((out/'metadata.json').read_text(encoding='utf-8'))
with (out/'bottom_continuous.csv').open(encoding='utf-8-sig') as stream:
    continuous=list(csv.DictReader(stream))
with (out/'first_intersection_columns.csv').open(encoding='utf-8-sig') as stream:
    raw=list(csv.DictReader(stream))
assert {r['polyline_id'] for r in continuous}=={'C01'}
assert [int(r['point_id']) for r in continuous]==list(range(1,len(continuous)+1))
assert len(continuous)==metadata['continuous_point_count']==1371
assert len(raw)==metadata['regular_trace_count']==1297
assert sum(r['status']=='no_valid_intersection' for r in raw)==0
assert sum(r['point_kind']=='constructed_connection' for r in continuous)==28
assert (out/'bottom_depth.svg').read_text().count('<polyline ')==1
observed=[r for r in continuous if r['point_kind']!='constructed_connection']
tf=metadata['calibration']['form_to_screenshot']
for row in observed:
    x=float(row['form_x']); hit=scan.first_valid_hit(metadata['source_boundaries'],metadata['fallback_layer_outlines'],x,scan.utils.PANEL[3],scan.utils.PANEL[1])
    assert hit is not None and abs(hit['y']-float(row['form_y']))<1e-7
for row in raw:
    if row['status']=='no_valid_intersection':
        assert not row['pixel_y'] and not row['depth_km']
    else:
        x=(float(row['pixel_x'])-tf['tx'])/tf['sx']
        hit=scan.first_valid_hit(metadata['source_boundaries'],metadata['fallback_layer_outlines'],x,scan.utils.PANEL[3],scan.utils.PANEL[1])
        assert abs(hit['y']-float(row['form_y']))<1e-6
assert float(continuous[-1]['pixel_x'])>1396
right=[r for r in observed if float(r['pixel_x'])>1346]
assert right and all(r['source_segment_id'].startswith('L') for r in right)
outlines=scan.layer_outline_sources(changed,scan.prepare_valid_boundaries(changed,*args)[3])
expected_outlines=scan.layer_outline_sources(paths,scan.prepare_valid_boundaries(paths,*args)[3])
assert outlines==expected_outlines
print('PASS: multiple intersections, mask exclusion, empty columns, color invariance, right outer edge retained, standalone fault tails excluded by layer geometry, single continuous output, exported first-hit geometry.')
