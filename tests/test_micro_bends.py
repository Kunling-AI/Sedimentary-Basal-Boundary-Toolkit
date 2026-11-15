from pathlib import Path
import sys,json
import numpy as np
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'src/engine'))
(root/'runtime/tests').mkdir(parents=True,exist_ok=True)
import centerline_geometry as c
evidence=np.ones((160,180),bool);excluded=np.zeros_like(evidence)
def clean(points):return c.clean_micro_bends([{'id':'test','points_px':np.asarray(points,float).tolist()}],evidence,excluded)
# Pixel staircases and backward hooks on a long fault must become straight.
p=[[20,10],[20,20],[21,21],[20,22],[20,40],[19,41],[20,42],[20,60]]
sources,audit=clean(p);q=np.array(sources[0]['points_px']);assert len(q)==2 and np.allclose(q[:,0],20)
# A short bevel at the normal/fault junction should be one true intersection.
p=[[10,60],[30,40],[32.3,40],[35,10]];sources,audit=clean(p);q=np.array(sources[0]['points_px'])
assert len(q)==3 and any(a['kind']=='junction_micro_step_collapse' for a in audit)
assert abs((q[1,0]-10)+(q[1,1]-60))<1e-8,'normal trace does not meet the new corner'
# The two displaced horizon levels survive for either throw direction.
for sign in (1,-1):
    p=np.array([[10,50],[40,50],[40,50+sign*20],[70,50+sign*20]],float)
    sources,audit=clean(p);q=np.array(sources[0]['points_px']);assert np.ptp(q[:,1])==20
    assert np.array_equal(q,p),'a real fault throw was flattened'
# Evidence absent: no generic simplification of unrelated small geology.
p=np.array([[10,20],[20,21],[30,20]],float)
sources,audit=c.clean_micro_bends([{'id':'test','points_px':p.tolist()}],np.zeros_like(evidence),excluded)
assert np.array_equal(sources[0]['points_px'],p) and not audit
# A tip curling sideways within 4 pixels is projected onto the stable stem.
p=np.r_[np.c_[np.full(20,50.),np.arange(10,30)],[[50.4,30],[51.2,31],[52.4,32]]]
sources,audit=clean(p);q=np.array(sources[0]['points_px']);assert np.allclose(q[:,0],50,atol=.01)
assert any(a['kind']=='visible_tip_alignment' for a in audit)
# An excluded frame stroke must never be bridged by a proposed shortcut.
excluded[19:22,19:22]=True;p=[[10,10],[10,30],[30,30]]
sources,audit=clean(p)
for a in audit:
    if a['kind']=='bounded_micro_bend_removal':
        start,end=np.array(a['after_px']);sample=start+np.linspace(0,1,100)[:,None]*(end-start)
        assert not c.at(excluded,sample).any()
report={'pixel_hooks_removed':True,'short_junction_bevel_collapsed':True,'normal_and_reverse_throws_preserved':True,
        'no_evidence_no_change':True,'terminal_curl_straightened':True,'frame_not_bridged':True}
(root/'runtime/tests/micro_bend_tests.json').write_text(json.dumps(report,indent=2),encoding='utf-8');print(json.dumps(report))
