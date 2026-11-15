"""Density, geometry fidelity and immutable editing of resampled point tables."""
from pathlib import Path
import copy,csv,json,sys,unittest
import math
import numpy as np
from PIL import Image
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from services.directional_sampling import resample,parameters
from services.postprocessing import PostprocessingService
import test_time_depth as fixtures


def graph(points,status='validated'):
    nodes=[dict(node_id='N'+str(i),pixel_x=float(x),pixel_y=float(y)) for i,(x,y) in enumerate(points)]
    return dict(nodes=nodes,edges=[dict(from_node=a['node_id'],to_node=b['node_id'],accepted=True,status=status) for a,b in zip(nodes[:-1],nodes[1:])],pending=[],display_bridges=[])


class SamplingGeometryTests(unittest.TestCase):
    def test_automatic_control_corners_do_not_restart_the_regular_grid(self):
        source=graph([(x,20) for x in np.linspace(0,106,501)])
        for node in source['nodes']:node['point_kind']='estimated_centerline_corner'
        result=resample(source);points=np.array([[n['pixel_x'],n['pixel_y']] for n in result['nodes']])
        gaps=np.linalg.norm(np.diff(points,axis=0),axis=1)
        self.assertLess(np.std(gaps),1e-8);self.assertGreater(min(gaps),2.25);self.assertLessEqual(max(gaps),2.75)
        self.assertEqual(result['sampling_summary']['protected_point_count'],2)
        self.assertGreater(result['sampling_summary']['released_automatic_corner_count'],490)

    def test_gently_curved_line_keeps_uniform_spacing_and_original_shape(self):
        source=graph([(x,30+3*math.sin(x/13)) for x in np.linspace(0,100,401)])
        for node in source['nodes']:node['point_kind']='estimated_centerline_corner'
        result=resample(source);stats=result['sampling_summary']
        self.assertGreater(stats['spacing_median_px'],2.4)
        self.assertGreater(stats['near_target_edge_count']/stats['accepted_edge_count'],.95)
        self.assertEqual(stats['short_edge_count'],0)

    def test_close_manual_and_navigation_points_are_never_merged(self):
        source=graph([(0,20),(2,20),(2.05,20),(10,20)])
        source['nodes'][1]['manual_modified']=True
        result=resample(source,protected=['N2']);nodes={n['node_id']:n for n in result['nodes']}
        self.assertEqual(nodes['N1']['pixel_x'],2);self.assertEqual(nodes['N2']['pixel_x'],2.05)
        self.assertTrue(any({e['from_node'],e['to_node']}=={'N1','N2'} for e in result['edges']))

    def test_redundant_coincident_ordinary_points_are_removed(self):
        source=graph([(0,20),(1,20),(1,20),(1.00001,20),(30,20)])
        for node in source['nodes']:node['point_kind']='estimated_centerline_corner'
        result=resample(source);positions=[(n['pixel_x'],n['pixel_y']) for n in result['nodes']]
        self.assertEqual(len(positions),len(set(positions)))
        self.assertGreater(result['sampling_summary']['spacing_min_px'],2.4)

    def test_zero_length_protected_link_remains_explicit(self):
        source=graph([(1,2),(1,2)]);result=resample(source)
        self.assertEqual([n['node_id'] for n in result['nodes']],['N0','N1']);self.assertEqual(len(result['edges']),1)

    def test_curved_resampling_is_idempotent_but_manual_moves_invalidate_cache(self):
        source=graph([(x,30+3*math.sin(x/13)) for x in range(100)])
        result=resample(source);unchanged=copy.deepcopy(result)
        for _ in range(4):result=resample(result)
        self.assertEqual(result,unchanged)
        moved=result['nodes'][7];key=moved['node_id'];moved['pixel_y']+=.3;moved['manual_modified']=True
        fresh=resample(result);saved=next(n for n in fresh['nodes'] if n['node_id']==key)
        self.assertEqual(saved['pixel_y'],moved['pixel_y']);self.assertTrue(saved['manual_modified'])

    def test_small_curve_can_redistribute_neighbors_without_extra_dense_points(self):
        source=graph([(0,0),(1.8,.65),(4,0),(25,0)])
        for node in source['nodes']:node['point_kind']='estimated_centerline_corner'
        result=resample(source);stats=result['sampling_summary']
        self.assertGreater(stats['redistributed_curve_sample_count'],0)
        self.assertGreater(stats['spacing_min_px'],1.4)
        self.assertLessEqual(stats['spacing_max_px'],2.750001)
        values={n['node_id']:np.array([n['pixel_x'],n['pixel_y']]) for n in result['nodes']}
        a=np.array([values[e['from_node']] for e in result['edges']]);v=np.array([values[e['to_node']]-values[e['from_node']] for e in result['edges']])
        for node in source['nodes']:
            p=np.array([node['pixel_x'],node['pixel_y']]);t=np.clip(np.sum((p-a)*v,axis=1)/np.maximum(np.sum(v*v,axis=1),1e-20),0,1)
            self.assertLessEqual(float(np.linalg.norm(p-(a+t[:,None]*v),axis=1).min()),.250001)

    def test_two_and_half_pixel_default_is_sparser_than_previous_setting_with_pins_kept(self):
        source=graph([(x,20) for x in range(101)])
        source['nodes'][9]['manual_modified']=True
        previous=resample(source,dict(horizontal_step_px=1.5,vertical_step_px=1.5),protected=['N23'])
        current=resample(source,protected=['N23'])
        self.assertEqual(parameters({}),dict(horizontal_step_px=2.5,vertical_step_px=2.5))
        self.assertLess(len(current['nodes']),len(previous['nodes']))
        ids={n['node_id'] for n in current['nodes']}
        self.assertTrue({'N0','N9','N23','N100'}<=ids)
        self.assertTrue(all(n['pixel_y']==20 for n in current['nodes']))

    def test_flat_points_are_reduced_and_vertical_interval_is_densified(self):
        flat=graph([(x,20) for x in range(101)]);raw=copy.deepcopy(flat)
        sparse=resample(flat);self.assertEqual(len(sparse['nodes']),41);self.assertEqual(flat,raw)
        gaps=[b['pixel_x']-a['pixel_x'] for a,b in zip(sparse['nodes'][:-1],sparse['nodes'][1:])];self.assertTrue(all(1-1e-8<=g<=2.5+1e-8 for g in gaps))
        dense=resample(graph([(20,10),(20,110)]));self.assertEqual(len(dense['nodes']),41)
        self.assertTrue(all(n['pixel_x']==20 for n in dense['nodes']))
        gaps=[abs(dense['nodes'][i+1]['pixel_y']-n['pixel_y']) for i,n in enumerate(dense['nodes'][:-1])];self.assertTrue(all(1-1e-8<=g<=2.5+1e-8 for g in gaps))

    def test_corners_reverse_throws_branches_and_disconnected_paths_survive(self):
        points=[(5,70),(45,70),(45,30),(20,30),(20,80),(60,80)]
        result=resample(graph(points));xy=[(n['pixel_x'],n['pixel_y']) for n in result['nodes']]
        for p in points:self.assertIn(p,xy)
        self.assertLess(xy.index((45,30)),xy.index((20,30)));self.assertGreater(len(xy),70)
        disconnected=graph([(0,10),(20,10),(60,40),(80,40)]);disconnected['edges'].pop(1)
        sampled=resample(disconnected)
        self.assertFalse(any(abs(next(n['pixel_x'] for n in sampled['nodes'] if n['node_id']==e['to_node'])-next(n['pixel_x'] for n in sampled['nodes'] if n['node_id']==e['from_node']))>21 for e in sampled['edges']))

    def test_manual_navigation_and_pending_endpoints_are_pinned(self):
        source=graph([(x,20) for x in range(30)]);source['nodes'][7]['manual_modified']=True
        source['pending']=[dict(from_node='N9',to_node='N17',status='pending_review')]
        source['display_bridges']=[dict(from_node='N5',to_node='N23',display_only=True)]
        result=resample(source,protected=['N11']);ids={n['node_id'] for n in result['nodes']}
        self.assertTrue({'N7','N9','N17','N5','N23','N11'}<=ids)
        self.assertEqual(source['pending'],result['pending']);self.assertEqual(source['display_bridges'],result['display_bridges'])
        pending=graph([(10,10),(10,100)]);pending['pending']=pending.pop('edges');pending['edges']=[]
        self.assertEqual(len(resample(pending)['nodes']),2,'unconfirmed space must never be densified as a confirmed edge')

    def test_generated_points_have_no_invented_geographic_or_physical_values(self):
        source=graph([(20,10),(20,30)]);source['nodes'][0].update(longitude_deg_e=120,latitude_deg_n=30,depth_km=8)
        result=resample(source);new=[n for n in result['nodes'] if n['node_id'].startswith('RS_')]
        self.assertTrue(new);self.assertTrue(all('longitude_deg_e' not in n and n['depth_km'] is None for n in new))
        again=resample(result);self.assertEqual([(n['node_id'],n['pixel_x'],n['pixel_y']) for n in result['nodes']],[(n['node_id'],n['pixel_x'],n['pixel_y']) for n in again['nodes']])

    def test_bad_spacing_is_rejected(self):
        for p in [dict(horizontal_step_px=0),dict(vertical_step_px=float('nan')),dict(vertical_step_px=True),dict(horizontal_step_px=2.6,vertical_step_px=1),dict(vertical_step_px=.9)]:
            with self.assertRaises(ValueError):parameters(p)
        self.assertEqual(parameters(dict(horizontal_step_px=1,vertical_step_px=2)),dict(horizontal_step_px=1.,vertical_step_px=2.))

    def test_curved_path_stays_within_quarter_pixel_of_source_geometry(self):
        import numpy as np
        points=np.array([(x,30+3*math.sin(x/13)) for x in range(201)],float);result=resample(graph(points))
        values={n['node_id']:np.array([n['pixel_x'],n['pixel_y']]) for n in result['nodes']}
        starts=np.array([values[e['from_node']] for e in result['edges']]);delta=np.array([values[e['to_node']]-values[e['from_node']] for e in result['edges']])
        for p in points:
            t=np.clip(np.sum((p-starts)*delta,axis=1)/np.maximum(np.sum(delta*delta,axis=1),1e-20),0,1)
            self.assertLessEqual(float(np.linalg.norm(p-(starts+t[:,None]*delta),axis=1).min()),.250001)


class SamplingServiceTests(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.PostprocessingTests();self.f.setUp();self.state=self.f.state;self.source=self.f.source;self.base=self.f.base;self.job=self.state.jobs[self.f.f.jid]
        Image.new('RGB',(300,150),'white').save(self.source/'input.png')
        self.original=graph([(x,20) for x in range(10,111)]+[(110,100)])
        self.original['nodes'][0]['node_id']='A';self.original['nodes'][100]['node_id']='B';self.original['nodes'][101]['node_id']='C'
        self.original['edges']=[dict(from_node=a['node_id'],to_node=b['node_id'],accepted=True,status='validated') for a,b in zip(self.original['nodes'][:-1],self.original['nodes'][1:])]
        (self.source/'graph.json').write_text(json.dumps(self.original));self.raw=(self.source/'graph.json').read_bytes()
        with (self.source/self.f.name).open('w',encoding='utf-8-sig',newline='') as stream:
            w=csv.DictWriter(stream,fieldnames=fixtures.FIELDS);w.writeheader()
            for i,n in enumerate(self.original['nodes']):w.writerow(dict(point_id='p'+str(i+1),notes='node_id='+n['node_id'],x_type='chainage_km'))
        self.raw_csv=(self.source/self.f.name).read_bytes()

    def tearDown(self):self.f.tearDown()

    def sample(self):return self.state.postprocessing.save('sampling',dict(self.base,horizontal_step_px=1.5,vertical_step_px=1.5))

    def test_reapplying_same_saved_spacing_keeps_exact_points_and_labels(self):
        self.sample();before=self.state.postprocessing.effective_graph(self.job,self.source)
        self.sample();after=self.state.postprocessing.effective_graph(self.job,self.source)
        fields=lambda g:[(n['node_id'],n['pixel_x'],n['pixel_y'],n.get('export_point_id')) for n in g['nodes']]
        self.assertEqual(fields(after),fields(before))

    def test_final_csv_matches_geometry_and_new_depth_values_without_reextracting(self):
        result=self.sample();self.assertTrue(result['sampling_undo_available'])
        self.state.postprocessing.save('axis',dict(self.base,type='distance',depth_unit='km',depth_ticks_px=[[20,0],[100,8]],depth_evidence='Synthetic depth ticks'))
        effective=self.state.postprocessing.effective_graph(self.job,self.source);folder,item,fields,rows=self.f.rows()
        self.assertEqual(len(rows),len(effective['nodes']));self.assertEqual(fields,fixtures.FIELDS)
        self.assertEqual([r['notes'].split('node_id=')[1].split(';')[0] for r in rows],[n['node_id'] for n in effective['nodes']])
        for row,n in zip(rows,effective['nodes']):self.assertAlmostEqual(float(row['depth_km']),(n['pixel_y']-20)*.1)
        self.assertTrue((folder/'section_01/directional_sampling_audit.json').is_file())
        self.assertEqual((self.source/'graph.json').read_bytes(),self.raw);self.assertEqual((self.source/self.f.name).read_bytes(),self.raw_csv)

    def test_generated_point_can_be_moved_deleted_saved_and_reloaded(self):
        self.sample();g=self.state.postprocessing.effective_graph(self.job,self.source);new=next(n for n in g['nodes'] if n['node_id'].startswith('RS_'))
        new['pixel_x']+=.25;new['manual_modified']=True
        self.state.postprocessing.save('review',dict(self.base,nodes=g['nodes'],deleted_node_ids=[],edges=g['edges'],pending=g['pending']))
        current=self.state.postprocessing.effective_graph(self.job,self.source);self.assertEqual(next(n for n in current['nodes'] if n['node_id']==new['node_id'])['pixel_x'],new['pixel_x'])
        keep=lambda e:new['node_id'] not in (e['from_node'],e['to_node'])
        self.state.postprocessing.save('review',dict(self.base,nodes=[n for n in current['nodes'] if n['node_id']!=new['node_id']],deleted_node_ids=[new['node_id']],edges=[e for e in current['edges'] if keep(e)],pending=[]))
        fresh=PostprocessingService(self.state).effective_graph(self.job,self.source);self.assertNotIn(new['node_id'],[n['node_id'] for n in fresh['nodes']])
        self.assertNotIn(new['node_id'],[r['notes'].split('node_id=')[1].split(';')[0] for r in self.f.rows()[3]])

    def test_undo_restores_original_sampling_exactly(self):
        self.sample();self.state.postprocessing.save('sampling-undo',self.base)
        result=self.state.postprocessing.effective_graph(self.job,self.source)
        self.assertEqual([(n['node_id'],n['pixel_x'],n['pixel_y']) for n in result['nodes']],[(n['node_id'],n['pixel_x'],n['pixel_y']) for n in self.original['nodes']])
        self.assertEqual(len(self.f.rows()[3]),len(self.original['nodes']))

    def test_existing_manual_position_and_binding_survive_density_change(self):
        self.state.navigation.save(self.f.f.payload)
        self.state.postprocessing.save('navigation',dict(self.base,assignments=[dict(route_order=0,point_id='p1'),dict(route_order=3,point_id='p102')]))
        self.sample();settings=self.state.postprocessing.settings(self.job,self.source);self.assertIn('navigation',settings)
        result=self.state.postprocessing.public(self.job['id'],'section_01');self.assertEqual(result['point_navigation_summary']['bound_vertex_count'],2)

    def test_existing_deletions_stay_deleted_through_resampling_and_undo(self):
        g=copy.deepcopy(self.original);deleted='N10';keep=lambda e:deleted not in (e['from_node'],e['to_node'])
        self.state.postprocessing.save('review',dict(self.base,nodes=[n for n in g['nodes'] if n['node_id']!=deleted],deleted_node_ids=[deleted],edges=[e for e in g['edges'] if keep(e)],pending=[]))
        self.sample();g=self.state.postprocessing.effective_graph(self.job,self.source);new=next(n['node_id'] for n in g['nodes'] if n['node_id'].startswith('RS_'));keep=lambda e:new not in (e['from_node'],e['to_node'])
        self.state.postprocessing.save('review',dict(self.base,nodes=[n for n in g['nodes'] if n['node_id']!=new],deleted_node_ids=[deleted,new],edges=[e for e in g['edges'] if keep(e)],pending=[]))
        self.sample();self.state.postprocessing.save('sampling-undo',self.base)
        ids={n['node_id'] for n in self.state.postprocessing.effective_graph(self.job,self.source)['nodes']}
        self.assertNotIn(deleted,ids);self.assertNotIn(new,ids)

    def test_shared_boundary_replacement_after_density_change_does_not_duplicate_old_points(self):
        self.sample()
        for y in (80,90):
            self.state.postprocessing.save('shared-boundary',dict(self.base,routes=[dict(points_px=[[150,y],[155,y]],evidence='Synthetic visible common contact')]))
            g=self.state.postprocessing.effective_graph(self.job,self.source);shared=[n for n in g['nodes'] if n['node_id'].startswith('SH_manual_shared_')]
            self.assertEqual(len(shared),6);self.assertTrue(all(n['pixel_y']==y for n in shared))
            self.state.postprocessing.save('review',dict(self.base,nodes=g['nodes'],deleted_node_ids=[],edges=g['edges'],pending=g['pending']))

if __name__=='__main__':unittest.main(verbosity=2)
