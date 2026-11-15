from pathlib import Path
import sys,json
import numpy as np
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'src/engine'))
(root/'runtime/tests').mkdir(parents=True,exist_ok=True)
import centerline_geometry as c
# A thick, straight stroke: distances to the two labels have their zero in
# the stroke center, and this result has fractional coordinates.
yy,xx=np.indices((50,60));field=(20.5-yy).astype(float)
region=field>0;target=region&(yy==20);floor=~region
paths=c.contours(field,target,floor,np.zeros_like(region))
assert len(paths)==1 and np.allclose(paths[0][:,1],20.5)

def corner_path(reverse=False):
    # Deliberate two-pixel corner overshoot on a drawn vertical fault.
    p=np.r_[np.c_[np.arange(10,41),np.full(31,30.)],
            [[40.5,30.5],[41.,31.]],np.c_[np.full(30,40.5),np.arange(32,62)],
            [[41.,61.]],np.c_[np.arange(42,73),np.full(31,60.)]]
    if reverse:p[:,1]=100-p[:,1]
    return p
cases=[]
for reverse in (False,True):
    p=corner_path(reverse);disturbance=np.ones((110,90),bool)
    sources,audit=c.constrain_faults([p],disturbance)
    applied=[v for v in audit if v.get('applied')];assert len(applied)==1
    endpoints=np.array([v['point_px'] for v in applied[0]['endpoints']])
    expected=[40.,70.] if reverse else [30.,60.]
    assert np.allclose(sorted(endpoints[:,1]),expected,atol=.1),(endpoints,expected)
    fault=next(np.array(s['points_px']) for s in sources if len(s['points_px'])==2)
    assert fault[:,1].min()>=min(expected)-.1 and fault[:,1].max()<=max(expected)+.1
    assert np.ptp(endpoints[:,1])>29,'displaced levels were averaged'
    # The original path remains untouched. New points are raster estimates.
    assert np.array_equal(p,corner_path(reverse))
    assert all(s['coordinate_origin']=='estimated_stroke_center' for s in sources)
    cases.append({'reverse_throw':reverse,'endpoints':endpoints.tolist()})
# No thin-ink disturbance: never straighten a naturally steep sediment slope.
sources,audit=c.constrain_faults([corner_path()],np.zeros((110,90),bool));assert not audit
# Semantic conflict: retain the observed contour instead of forcing a fit.
p=corner_path();sources,audit=c.constrain_faults([p],np.ones((110,90),bool),validate_segment=lambda a,b:False)
assert not any(v.get('applied') for v in audit) and np.array_equal(sources[0]['points_px'],p)
# Insufficient normal extent: report a reason, do not fabricate a cap.
p=corner_path()[29:];sources,audit=c.constrain_faults([p],np.ones((110,90),bool))
assert not any(v.get('applied') for v in audit)
assert any(e['reason']=='normal_trace_fit_insufficient' for v in audit for e in v['endpoints'])
report={'center_of_thick_stroke':True,'normal_and_reverse_throws':cases,
        'independent_displaced_levels':True,'caps_do_not_overshoot':True,
        'curved_or_short_evidence_deferred':True,'semantic_conflict_deferred':True}
(root/'runtime/tests/centered_junction_tests.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps(report))
