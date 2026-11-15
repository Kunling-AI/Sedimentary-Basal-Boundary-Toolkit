"""Keep observed broad curvature while removing localized raster hooks."""
from pathlib import Path
import copy,json,sys,unittest
from unittest.mock import patch
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'));sys.path.insert(0,str(ROOT/'src/engine'))
import centerline_geometry as geometry
from services.directional_sampling import resample
from services import adaptive_preparation as preparation


def deviation(points,polyline):
    p=np.asarray(points,float);q=np.asarray(polyline,float)
    a=q[:-1];v=np.diff(q,axis=0)
    t=np.clip(np.sum((p[:,None]-a)*v,axis=2)/np.maximum(np.sum(v*v,axis=1),1e-15),0,1)
    return float(np.min(np.linalg.norm(p[:,None]-(a+t[:,:,None]*v),axis=2),axis=1).max())


class CurvatureTests(unittest.TestCase):
    def clean(self,p,evidence=None):
        p=np.asarray(p,float)
        # Real junction endpoints are shared with adjacent sources. They must
        # stay fixed rather than being eligible for isolated-tip alignment.
        sources=[dict(id='curve',points_px=p.tolist()),
                 dict(id='before',points_px=[(p[0]+[-.1,0]).tolist(),p[0].tolist()]),
                 dict(id='after',points_px=[p[-1].tolist(),(p[-1]+[.1,0]).tolist()])]
        before=copy.deepcopy(sources)
        if evidence is None:evidence=np.ones((540,820),bool)
        result,audit=geometry.clean_micro_bends(sources,evidence,np.zeros_like(evidence))
        self.assertEqual(sources,before)
        q=np.asarray(result[0]['points_px'])
        np.testing.assert_array_equal(q[[0,-1]],p[[0,-1]])
        return q,[a for a in audit if a['source_id']=='curve']

    def fixture(self):
        return np.asarray(json.loads((ROOT/'tests/fixtures/shallow_basal_arc.json').read_text('utf-8'))['points_px'])

    def test_observed_shallow_arc_no_longer_collapses_to_two_endpoints(self):
        p=self.fixture();self.assertEqual(len(p),54)
        self.assertEqual(geometry.simplify_indices(p,1.5),[0,53])
        q,audit=self.clean(p)
        self.assertGreater(len(q),2)
        self.assertLessEqual(deviation(p,q),.250001)
        self.assertTrue(any(a['kind']=='sustained_curvature_preserved' for a in audit))

    def test_curvature_guard_is_independent_of_rotation_and_traversal(self):
        t=np.linspace(0,1,81);p=np.c_[40*t,1.1*np.sin(np.pi*t)]
        for angle in (0,.7,np.pi/2,np.pi):
            rotation=np.array([[np.cos(angle),-np.sin(angle)],[np.sin(angle),np.cos(angle)]])
            for direction in (1,-1):
                points=(p@rotation.T+[100,100])[::direction]
                q,audit=self.clean(points)
                self.assertGreater(len(q),2)
                self.assertLessEqual(deviation(points,q),.250001)

    def test_fault_ink_near_endpoint_does_not_authorize_flattening_whole_arc(self):
        p=self.fixture();evidence=np.zeros((540,820),bool)
        x,y=np.rint(p[0]).astype(int);evidence[y-3:y+4,x-3:x+4]=True
        q,audit=self.clean(p,evidence)
        self.assertLessEqual(deviation(p,q),.250001)
        self.assertGreater(len(q),2)

    def test_localized_hooks_on_straight_fault_are_still_removed(self):
        p=np.array([[20,10],[20,20],[21,21],[20,22],[20,40],[19,41],[20,42],[20,60]],float)
        q,audit=self.clean(p)
        np.testing.assert_array_equal(q,p[[0,-1]])
        self.assertFalse(any(a['kind']=='sustained_curvature_preserved' for a in audit))

    def test_normal_and_reverse_fault_steps_keep_both_levels(self):
        for sign in (1,-1):
            p=np.array([[10,50],[40,50],[40,50+sign*20],[70,50+sign*20]],float)
            q,audit=self.clean(p)
            np.testing.assert_array_equal(q,p)

    def test_default_sampling_preserves_recovered_curve_and_step_limits(self):
        p=self.fixture();q,_=self.clean(p)
        nodes=[dict(node_id=f'N{i}',pixel_x=float(x),pixel_y=float(y)) for i,(x,y) in enumerate(q)]
        edges=[dict(from_node=a['node_id'],to_node=b['node_id'],status='validated',accepted=True) for a,b in zip(nodes[:-1],nodes[1:])]
        result=resample(dict(nodes=nodes,edges=edges,pending=[],display_bridges=[]))
        xy=np.array([[n['pixel_x'],n['pixel_y']] for n in result['nodes']])
        self.assertLessEqual(deviation(p,xy),.5)
        self.assertGreater(deviation(xy,xy[[0,-1]]),.5)
        self.assertLessEqual(np.abs(np.diff(xy,axis=0)).max(),2.750001)


class RasterSmoothingTests(unittest.TestCase):
    def test_quantized_curve_is_smoother_without_flattening_its_bow(self):
        x=np.linspace(10,110,201);truth=30+.18*x+1.2*np.sin(np.pi*(x-10)/100)
        p=np.c_[x,np.round(truth)]
        q,audit=geometry.smooth_raster_path(p)
        inside=slice(12,-12)
        self.assertLess(np.mean((q[inside,1]-(30+.18*q[inside,0]+1.2*np.sin(np.pi*(q[inside,0]-10)/100)))**2),np.mean((p[inside,1]-truth[inside])**2)*.65)
        self.assertLess(np.mean(np.linalg.norm(np.diff(q,n=2,axis=0),axis=1)),np.mean(np.linalg.norm(np.diff(p,n=2,axis=0),axis=1)))
        self.assertGreater(deviation(q,q[[0,-1]]),.7)
        self.assertTrue(audit);self.assertLessEqual(max(a['shift_px'] for a in audit),.500001)
        np.testing.assert_array_equal(q[[0,-1]],p[[0,-1]])

    def test_rotations_and_reverse_traversal_do_not_change_fit(self):
        x=np.linspace(0,50,101);p=np.c_[x,np.round(.3*x)]
        q,_=geometry.smooth_raster_path(p)
        angle=.8;rotation=np.array([[np.cos(angle),-np.sin(angle)],[np.sin(angle),np.cos(angle)]])
        for direction in (1,-1):
            source=(p@rotation.T+[90,90])[::direction]
            fitted,_=geometry.smooth_raster_path(source)
            np.testing.assert_allclose(fitted,(q@rotation.T+[90,90])[::direction],atol=.04)

    def test_fault_corners_multiple_levels_and_thin_limits_are_preserved(self):
        p=np.r_[np.c_[np.arange(10,41),np.full(31,30.)],np.c_[np.full(30,40.),np.arange(31,61)],np.c_[np.arange(41,72),np.full(31,60.)]]
        q,_=geometry.smooth_raster_path(p)
        for point in ([10,30],[40,30],[40,60],[71,60]):self.assertTrue(np.any(np.linalg.norm(q-point,axis=1)<1e-8))
        noisy=np.c_[np.linspace(10,80,141),np.round(.21*np.linspace(10,80,141))+20]
        q,audit=geometry.smooth_raster_path(noisy,maximum_shift=.125)
        self.assertLessEqual(np.linalg.norm(q-noisy,axis=1).max(),.125001)

    def test_unsupported_moves_are_reverted_and_inputs_stay_unchanged(self):
        p=np.c_[np.linspace(10,80,141),np.round(.21*np.linspace(10,80,141))+20];before=p.copy()
        q,audit=geometry.smooth_raster_path(p,validate_segment=lambda a,b:False)
        np.testing.assert_array_equal(p,before);np.testing.assert_array_equal(q,p);self.assertFalse(audit)

    def test_fixed_internal_tips_are_not_projected_independently(self):
        y=np.arange(10,30);p=np.r_[np.c_[np.full(len(y),50.),y],[[50.4,30],[51.2,31],[52.4,32]]]
        source=[dict(id='partition',points_px=p.tolist())];evidence=np.ones((100,100),bool)
        q,audit=geometry.clean_micro_bends(source,evidence,np.zeros_like(evidence),fixed_endpoints=[p[0],p[-1]])
        np.testing.assert_array_equal(np.asarray(q[0]['points_px'])[[0,-1]],p[[0,-1]])
        self.assertFalse(any(a['kind']=='visible_tip_alignment' for a in audit))

    def test_thickness_partitions_keep_exact_shared_junctions(self):
        x=np.linspace(10,90,161);p=np.c_[x,30+.002*(x-50)**2]
        region=np.ones((140,140),bool);excluded=np.zeros_like(region);rgb=np.zeros((140,140,3),dtype='uint8')
        def thickness(point,*unused):return (2.,True) if 40<=point[0]<60 else (20.,True)
        with patch.object(preparation,'local_thickness',side_effect=thickness):
            sources,_,audit,_,_=preparation.protected_sources([p],excluded,region,excluded,region,region,rgb,lambda a,b:True,excluded)
        for anchor in (p[np.flatnonzero(x>=40)[0]],p[np.flatnonzero(x>=60)[0]]):
            ends=[np.array(source['points_px'])[[0,-1]] for source in sources]
            self.assertGreaterEqual(sum(np.any(np.linalg.norm(end-anchor,axis=1)<1e-7) for end in ends),2)


if __name__=='__main__':unittest.main()
