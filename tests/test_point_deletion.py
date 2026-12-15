"""Explicit, non-destructive point deletion across geometry and final exports."""
from pathlib import Path
import copy,csv,json,sys,unittest
from PIL import Image
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
import test_time_depth as fixtures
from services.postprocessing import PostprocessingService
from services.line_continuity import audit


class PointDeletionTests(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.PostprocessingTests();self.f.setUp();self.state=self.f.state
        self.source=self.f.source;self.base=self.f.base;self.job=self.state.jobs[self.f.f.jid]
        self.graph=copy.deepcopy(self.f.graph)
        Image.new('RGB',(300,120),'white').save(self.source/'input.png')
        self.graph.update(edges=[dict(from_node='A',to_node='B',accepted=True,status='validated')],
                          pending=[dict(from_node='B',to_node='C',status='pending_review')],
                          display_bridges=[dict(from_node='A',to_node='B',display_only=True)])
        (self.source/'graph.json').write_text(json.dumps(self.graph))
        self.raw=(self.source/'graph.json').read_bytes()

    def tearDown(self):self.f.tearDown()

    def save(self,removed,graph=None,added=None):
        graph=copy.deepcopy(graph or self.graph);deleted=set(removed)
        keep=lambda e:e['from_node'] not in deleted and e['to_node'] not in deleted
        payload=dict(self.base,deleted_node_ids=removed,nodes=[n for n in graph['nodes'] if n['node_id'] not in deleted],
                     edges=[e for e in graph.get('edges',[]) if keep(e)],pending=[e for e in graph.get('pending',[]) if keep(e)])
        if added is not None:payload['added_node_ids']=added
        return self.state.postprocessing.save('review',payload)

    def test_delete_removes_incident_links_and_final_row_without_renumbering(self):
        result=self.save(['B']);self.assertEqual([p['point_id'] for p in result['choices']],['p1','p3'])
        effective=self.state.postprocessing.effective_graph(self.job,self.source)
        self.assertEqual(effective['deleted_node_ids'],['B']);self.assertEqual([n['node_id'] for n in effective['nodes']],['A','C'])
        for group in ('edges','pending','display_bridges'):self.assertEqual(effective[group],[])
        self.assertEqual(audit(effective)['display_component_count'],2,'deletion must not invent an A-C link')
        folder,item,fields,rows=self.f.rows();self.assertEqual(fields,fixtures.FIELDS)
        self.assertEqual([r['point_id'] for r in rows],['p1','p3']);self.assertEqual(item['data_completeness']['point_count'],2)
        deleted=json.loads((folder/'section_01/point_deletion_audit.json').read_text())
        self.assertEqual(deleted['deleted_node_ids'],['B']);self.assertEqual(deleted['remaining_count'],2)
        self.assertEqual((self.source/'graph.json').read_bytes(),self.raw)
        self.assertEqual((self.source/self.f.name).read_bytes(),self.f.before)
        profile_folder,manifest=self.state.profile_results.prepare(self.job['id']);section=manifest['sections'][0]
        self.assertEqual(section['valid_point_count'],2);self.assertEqual(section['deleted_point_count'],1)
        self.assertEqual(json.loads((profile_folder/'section_01/graph.json').read_text())['deleted_node_ids'],['B'])
        with Image.open(profile_folder/'section_01/points_and_lines.png') as overlay:self.assertEqual(overlay.getpixel((110,30)),(255,255,255))

    def test_deletions_survive_reload_and_a_second_save(self):
        self.save(['B']);effective=PostprocessingService(self.state).effective_graph(self.job,self.source)
        effective['nodes'][1]['pixel_y']=35
        self.save(['A','B'],effective)
        fresh=PostprocessingService(self.state);current=fresh.effective_graph(self.job,self.source)
        self.assertEqual(current['deleted_node_ids'],['A','B']);self.assertEqual(len(current['nodes']),1)
        self.assertEqual(current['nodes'][0]['pixel_y'],35);self.assertEqual(fresh.public(self.job['id'],'section_01')['choices'][0]['point_id'],'p3')
        self.assertEqual([r['point_id'] for r in self.f.rows()[3]],['p3'])

    def test_missing_or_invalid_deletion_lists_and_dangling_links_are_rejected(self):
        base=dict(self.base,nodes=self.graph['nodes'][:1]+self.graph['nodes'][2:],edges=[],pending=[])
        for removed in (None,['unknown'],['B','B'],['A'],['B',1]):
            payload=copy.deepcopy(base)
            if removed is not None:payload['deleted_node_ids']=removed
            with self.assertRaises(ValueError):self.state.postprocessing.save('review',payload)
        for group in ('edges','pending'):
            payload=copy.deepcopy(base);payload['deleted_node_ids']=['B'];payload[group]=[dict(from_node='A',to_node='B',status='manual_confirmed' if group=='edges' else 'pending_review')]
            with self.assertRaises(ValueError):self.state.postprocessing.save('review',payload)
        self.assertEqual(self.state.postprocessing.settings(self.job,self.source),{})

    def test_deleting_all_points_exports_only_the_seventeen_column_header(self):
        self.save(['A','B','C']);effective=self.state.postprocessing.effective_graph(self.job,self.source)
        self.assertEqual(effective['nodes'],[]);self.assertEqual(audit(effective)['node_count'],0)
        _,item,fields,rows=self.f.rows();self.assertEqual(fields,fixtures.FIELDS);self.assertEqual(rows,[])
        self.assertEqual(item['data_completeness']['point_count'],0)

    def test_added_point_survives_reload_and_exports_with_axis_calibration(self):
        self.f.axis()
        edited=copy.deepcopy(self.graph)
        edited['nodes'].append(dict(node_id='MP_1',pixel_x=60,pixel_y=25.5))
        edited['edges'].append(dict(from_node='A',to_node='MP_1',status='manual_confirmed'))
        self.save([],edited,['MP_1'])

        service=PostprocessingService(self.state)
        effective=service.effective_graph(self.job,self.source)
        point=next(n for n in effective['nodes'] if n['node_id']=='MP_1')
        self.assertTrue(point['manual_modified'])
        self.assertTrue(any(e['to_node']=='MP_1' and e['status']=='manual_confirmed' for e in effective['edges']))
        _,_,fields,rows=self.f.rows()
        self.assertEqual(fields,fixtures.FIELDS)
        manual=[row for row in rows if row['point_id']=='m0001']
        self.assertEqual(len(manual),1)
        self.assertAlmostEqual(float(manual[0]['twt_ms']),500)
        self.assertIn('point_origin=manual_addition',manual[0]['notes'])

        point['pixel_x']=70
        self.save([],effective)
        manual=next(row for row in self.f.rows()[3] if row['point_id']=='m0001')
        self.assertAlmostEqual(float(manual['twt_ms']),600)
        service.save('sampling',dict(self.base,horizontal_step_px=2.5,vertical_step_px=2.5))
        resampled=service.effective_graph(self.job,self.source)
        pin=next(n for n in resampled['nodes'] if n['node_id']=='MP_1')
        self.assertEqual((pin['pixel_x'],pin['pixel_y'],pin['export_point_id']),(70,25.5,'m0001'))
        self.save(['MP_1'],resampled)
        self.assertNotIn('m0001',[row['point_id'] for row in self.f.rows()[3]])
        self.assertEqual((self.source/'graph.json').read_bytes(),self.raw)
        self.assertEqual((self.source/self.f.name).read_bytes(),self.f.before)

    def test_only_declared_valid_new_points_can_be_saved(self):
        edited=copy.deepcopy(self.graph)
        point=dict(node_id='MP_1',pixel_x=60,pixel_y=25)
        edited['nodes'].append(point)
        for added in (None,['A'],['MP_2'],['MP_1','MP_1']):
            with self.subTest(added=added),self.assertRaises(ValueError):self.save([],edited,added)
        for ident,x in (('MP_0',60),('MP_1',300),('MP_1',float('nan'))):
            point.update(node_id=ident,pixel_x=x)
            with self.subTest(ident=ident,x=x),self.assertRaises(ValueError):self.save([],edited,[ident])
        self.assertEqual(self.state.postprocessing.settings(self.job,self.source),{})

        self.save(['A','B','C'])
        point.update(node_id='MP_1',pixel_x=60)
        self.save(['A','B','C'],edited,['MP_1'])
        with self.assertRaises(ValueError):self.save(['A','B','C'],edited,['MP_1'])
        self.assertEqual([row['point_id'] for row in self.f.rows()[3]],['m0001'])

    def test_geometry_unchanged_preserves_navigation_but_deleting_expires_binding(self):
        self.state.navigation.save(self.f.f.payload)
        self.state.postprocessing.save('navigation',dict(self.base,assignments=[dict(route_order=0,point_id='p1'),dict(route_order=3,point_id='p3')]))
        self.save([]);self.assertIn('navigation',self.state.postprocessing.settings(self.job,self.source))
        self.save(['B']);self.assertNotIn('navigation',self.state.postprocessing.settings(self.job,self.source))
        self.assertTrue(all(not r['longitude_deg_e'] and not r['latitude_deg_n'] for r in self.f.rows()[3]))

    def test_shared_point_ids_stay_stable_and_deleted_shared_links_do_not_return(self):
        self.state.postprocessing.save('shared-boundary',dict(self.base,routes=[dict(points_px=[[20,50],[22,50]],evidence='Synthetic visible common boundary')]))
        before=self.state.postprocessing.effective_graph(self.job,self.source)
        labels={p['node_id']:p['point_id'] for p in self.state.postprocessing.choices(self.source,before)}
        first=next(n['node_id'] for n in before['nodes'] if n['node_id'].startswith('SH_manual_shared_'))
        self.save(['A',first],before);after=self.state.postprocessing.effective_graph(self.job,self.source)
        for pick in self.state.postprocessing.choices(self.source,after):self.assertEqual(pick['point_id'],labels[pick['node_id']])
        self.assertFalse(any(first in (e['from_node'],e['to_node']) for e in after['edges']))
        self.assertNotIn(labels[first],[r['point_id'] for r in self.f.rows()[3]])
        self.state.postprocessing.save('shared-boundary',dict(self.base,routes=[dict(points_px=[[30,60],[32,60]],evidence='Replacement synthetic boundary')]))
        after=self.state.postprocessing.effective_graph(self.job,self.source)
        self.assertEqual(after['deleted_node_ids'],['A']);self.assertNotIn('A',[n['node_id'] for n in after['nodes']])

    def test_deleted_points_do_not_reappear_in_twt_or_velocity_exports(self):
        self.f.axis();payload=dict(self.base,curve_csv='twt_s,velocity_m_s\n0,2000\n2,2000\n',conversion_confirmed=True)
        self.state.postprocessing.save('time-depth',payload)
        self.save(['B']);self.assertFalse(self.state.postprocessing.public(self.job['id'],'section_01')['time_depth_status']['conversion_confirmed'])
        self.state.postprocessing.save('time-depth',payload);folder,item,_,rows=self.f.rows()
        self.assertEqual([r['point_id'] for r in rows],['p1','p3']);self.assertEqual([float(r['twt_ms']) for r in rows],[0,2000])
        with (folder/'section_01/time_depth_points.csv').open(encoding='utf-8-sig') as stream:converted=list(csv.DictReader(stream))
        self.assertEqual([r['node_id'] for r in converted],['A','C']);self.assertEqual(item['time_depth_summary']['converted_count'],2)

if __name__=='__main__':unittest.main(verbosity=2)
