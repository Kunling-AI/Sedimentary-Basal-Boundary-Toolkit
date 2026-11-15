"""Image evidence, curve fidelity, protected nodes and density-change drift."""
from pathlib import Path
import copy,csv,json,math,sys,tempfile,unittest
import numpy as np
from PIL import Image,ImageDraw
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from services.reference_curve import RasterEvidence,corners
from services.directional_sampling import resample
from test_directional_sampling import graph,SamplingServiceTests
from test_time_depth import FIELDS


def evidence(folder,points):
    p=np.asarray(points,float);width=int(p[:,0].max()+20);height=int(p[:,1].max()+20)
    mask=Image.new('L',(width,height),0);ImageDraw.Draw(mask).polygon([(p[0,0],0),*map(tuple,p),(p[-1,0],0)],fill=255)
    boundary=Image.new('L',mask.size,255);ImageDraw.Draw(boundary).line(list(map(tuple,p)),fill=0,width=3)
    mask.save(folder/'sediment_region_mask.png');boundary.save(folder/'auto_boundary.png')
    return RasterEvidence(folder)


class ReferenceCurveTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=ROOT/'runtime/tests');self.folder=Path(self.tmp.name)
        self.points=np.array([(x,round(30+.18*x)) for x in range(10,111)],float)
        self.source=graph(self.points)
        for n in self.source['nodes']:n.update(automatic_estimate=True,point_kind='estimated_centerline_corner')
        self.e=evidence(self.folder,self.points)

    def tearDown(self):self.tmp.cleanup()

    def test_pixel_stairs_are_cleaned_before_uniform_sampling(self):
        before=resample(self.source);after=resample(self.source,evidence=self.e)
        self.assertLess(after['sampling_summary']['output_point_count'],before['sampling_summary']['output_point_count'])
        self.assertGreater(after['sampling_summary']['near_target_edge_count']/after['sampling_summary']['accepted_edge_count'],.9)
        self.assertGreater(after['sampling_summary']['reference_adjusted_point_count'],50)
        self.assertEqual(after['sampling_summary']['short_edge_count'],0)

    def test_observation_cap_support_and_original_edge_direction(self):
        result=resample(self.source,evidence=self.e);q=result['sampling_reference_graph'];p=self.points
        xy=np.array([[n['pixel_x'],n['pixel_y']] for n in q['nodes']])
        self.assertLessEqual(float(np.linalg.norm(xy-p,axis=1).max()),.750001)
        for i,(a,b) in enumerate(zip(xy[:-1],xy[1:])):
            self.assertTrue(self.e.supported(a,b));self.assertGreaterEqual(float((b-a)@(p[i+1]-p[i])),0)
        self.assertEqual(self.source['nodes'][0]['pixel_x'],10)

    def test_thin_layer_has_smaller_cap(self):
        for n in self.source['nodes']:n['local_visible_thickness_px']=.4
        result=resample(self.source,evidence=self.e)
        for change in result['reference_curve_audit']['changes']:
            self.assertLessEqual(np.linalg.norm(np.array(change['after_px'])-change['reference_input_px']),.100001)

    def test_excluded_pixels_do_not_move(self):
        self.e.excluded[:]=True
        q,_,changes,_=self.e.refine(self.points,self.source['nodes'])
        np.testing.assert_array_equal(q,self.points);self.assertFalse(changes)

    def test_manual_navigation_pending_and_disconnected_nodes_stay_fixed(self):
        self.source['nodes'][20]['manual_modified']=True
        self.source['pending']=[dict(from_node='N30',to_node='N35',status='pending_review')]
        self.source['edges'].pop(60)
        result=resample(self.source,protected=['N25'],evidence=self.e);nodes={n['node_id']:n for n in result['nodes']}
        for i in (0,20,25,30,35,60,61,100):
            np.testing.assert_array_equal([nodes['N'+str(i)]['pixel_x'],nodes['N'+str(i)]['pixel_y']],self.points[i])
        self.assertEqual(result['pending'],self.source['pending'])
        self.assertFalse(any(e.get('sampling_source_edge_count',0)>1 and {e['from_node'],e['to_node']}=={'N60','N61'} for e in result['edges']))

    def test_genuine_cusp_survives_while_smooth_bow_is_not_a_corner(self):
        points=np.array([(x,30) for x in range(10,41)]+[(40,y) for y in range(31,61)]+[(x,60) for x in range(41,81)],float)
        self.assertEqual(corners(points),[30,60])
        source=graph(points)
        for n in source['nodes']:n['automatic_estimate']=True
        result=resample(source,evidence=evidence(self.folder,points));xy=[(n['pixel_x'],n['pixel_y']) for n in result['nodes']]
        self.assertIn((40.,30.),xy);self.assertIn((40.,60.),xy)
        curve=np.array([(x,20+6*math.sin(x/15)) for x in np.linspace(10,90,200)])
        self.assertFalse(corners(curve))

    def test_shallow_bow_and_quarter_pixel_sampling_error_are_preserved(self):
        raw=json.loads((ROOT/'tests/fixtures/shallow_basal_arc.json').read_text('utf-8'))['points_px'];points=np.array(raw);points-=points.min(axis=0)-[10,30]
        source=graph(points)
        for n in source['nodes']:n['automatic_estimate']=True
        result=resample(source,evidence=evidence(self.folder,points));ref=result['sampling_reference_graph']['nodes']
        nodes={n['node_id']:np.array([n['pixel_x'],n['pixel_y']]) for n in result['nodes']}
        a=np.array([nodes[e['from_node']] for e in result['edges']]);v=np.array([nodes[e['to_node']]-nodes[e['from_node']] for e in result['edges']])
        for n in ref:
            p=np.array([n['pixel_x'],n['pixel_y']]);t=np.clip(np.sum((p-a)*v,axis=1)/np.maximum(np.sum(v*v,axis=1),1e-20),0,1)
            self.assertLessEqual(np.linalg.norm(p-(a+t[:,None]*v),axis=1).min(),.250001)
        start,end=nodes[result['nodes'][0]['node_id']],nodes[result['nodes'][-1]['node_id']];d=end-start
        self.assertGreater(max(abs(np.linalg.det(np.array([d,p-start])))/np.linalg.norm(d) for p in nodes.values()),.5)

    def test_repeated_density_changes_reuse_reference_without_drift(self):
        first=resample(self.source,evidence=self.e);same=resample(first,evidence=self.e);self.assertEqual(first,same)
        snapshot=copy.deepcopy(first['sampling_reference_graph'])
        for _ in range(3):
            dense=resample(first,dict(horizontal_step_px=1,vertical_step_px=1),evidence=self.e)
            first=resample(dense,evidence=self.e)
            self.assertEqual(first['sampling_reference_graph'],snapshot)
            self.assertTrue(first['sampling_summary']['reference_curve_reused'])

    def test_manual_changes_invalidate_reference_and_remain_fixed(self):
        first=resample(self.source,evidence=self.e);node=first['nodes'][5];key=node['node_id'];node['pixel_y']+=1;node['manual_modified']=True
        result=resample(first,evidence=self.e);saved=next(n for n in result['nodes'] if n['node_id']==key)
        self.assertEqual(saved['pixel_y'],node['pixel_y']);self.assertFalse(result['sampling_summary']['reference_curve_reused'])

    def test_changed_evidence_invalidates_cache_and_absent_evidence_does_not_guess(self):
        result=resample(self.source,evidence=self.e);self.e.signature='changed';new=resample(result,evidence=self.e)
        self.assertFalse(new['sampling_summary']['reference_curve_reused'])
        self.assertIsNone(RasterEvidence.load(self.folder,graph(self.points)))
        (self.folder/'auto_boundary.png').unlink();self.assertIsNone(RasterEvidence.load(self.folder,self.source))


class ReferenceServiceTests(unittest.TestCase):
    setUp=SamplingServiceTests.setUp
    tearDown=SamplingServiceTests.tearDown
    def test_image_reference_updates_export_and_undo_preserves_original(self):
        self.original=graph([(x,round(20+.18*(x-10))) for x in range(10,111)])
        for n in self.original['nodes']:n['automatic_estimate']=True
        (self.source/'graph.json').write_text(json.dumps(self.original))
        with (self.source/self.f.name).open('w',encoding='utf-8-sig',newline='') as stream:
            w=csv.DictWriter(stream,fieldnames=FIELDS);w.writeheader()
            for i,n in enumerate(self.original['nodes']):w.writerow(dict(point_id='p'+str(i+1),notes='node_id='+n['node_id'],x_type='chainage_km'))
        evidence(self.source,[(n['pixel_x'],n['pixel_y']) for n in self.original['nodes']])
        result=self.state.postprocessing.save('sampling',dict(self.base,horizontal_step_px=2.5,vertical_step_px=2.5))
        folder,_,_,rows=self.f.rows();audit=json.loads((folder/'section_01/directional_sampling_audit.json').read_text('utf-8'))
        self.assertTrue(audit['reference_curve']['changes']);self.assertEqual(len(rows),result['sampling_summary']['output_point_count'])
        self.state.postprocessing.save('sampling-undo',self.base)
        restored=self.state.postprocessing.effective_graph(self.job,self.source)
        self.assertEqual([(n['pixel_x'],n['pixel_y']) for n in restored['nodes']],[(n['pixel_x'],n['pixel_y']) for n in self.original['nodes']])


if __name__=='__main__':
    suite=unittest.TestLoader().loadTestsFromTestCase(ReferenceCurveTests)
    suite.addTest(ReferenceServiceTests('test_image_reference_updates_export_and_undo_preserves_original'))
    raise SystemExit(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())
