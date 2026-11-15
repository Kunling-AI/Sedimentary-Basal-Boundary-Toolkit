"""Automatic extreme-row binding with scoped coordinates, never fake geography."""
from pathlib import Path
import copy,csv,json,sys,unittest
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from services.automatic_endpoints import binding,extrema,METHOD
from services.postprocessing import write_json
from test_chart_measurement import MeasurementTests


class EndpointSelectionTests(unittest.TestCase):
    def setUp(self):
        self.choices=[dict(point_id='p'+str(i),node_id='N'+str(i),pixel_x=x,pixel_y=y) for i,(x,y) in enumerate([(10,3),(5,30),(20,1),(5,100),(20,40)])]
        self.record=dict(record_id='synthetic',geometry_acceptable=True,review_status='automatic_published_evidence',automatic_evidence_validated=True,
                         route_points=[dict(point_role='start',longitude_deg_e=-2,latitude_deg_n=1),dict(point_role='end',longitude_deg_e=0,latitude_deg_n=2)])

    def test_extreme_x_rows_are_chosen_without_deepest_point_or_node_sort(self):
        self.assertEqual([p['point_id'] for p in extrema(self.choices)],['p1','p4'])
        result=binding(self.choices,self.record);self.assertEqual(result['status'],'complete')
        self.assertEqual([p['point_id'] for p in result['assignments']],['p1','p4']);self.assertFalse(result['geographic_interpolation'])
        self.assertFalse(result['coordinates_reviewed'],'automatic checks must not be described as manual review')

    def test_missing_record_keeps_pixel_endpoints_but_not_coordinates(self):
        result=binding(self.choices,None);self.assertEqual(len(result['endpoints']),2);self.assertFalse(result['assignments'])
        self.assertTrue(all(p['longitude_deg_e'] is None and p['latitude_deg_n'] is None for p in result['endpoints']))

    def test_bad_coordinate_duplicate_roles_and_unvalidated_record_are_not_used(self):
        for change in ('invalid','duplicate','unvalidated'):
            record=copy.deepcopy(self.record)
            if change=='invalid':record['route_points'][1]['latitude_deg_n']=91
            elif change=='duplicate':record['route_points'].append(copy.deepcopy(record['route_points'][1]))
            else:record['automatic_evidence_validated']=False
            result=binding(self.choices,record)
            self.assertFalse(any(p['route_order']==1 for p in result['assignments']))

    def test_degenerate_and_invalid_geometry_does_not_invent_two_endpoints(self):
        for points in ([],self.choices[:1],[dict(self.choices[0],pixel_x=float('nan'))], [dict(p,pixel_x=10) for p in self.choices]):
            self.assertEqual(binding(points,self.record)['status'],'profile_extrema_missing')


class AutomaticEndpointServiceTests(unittest.TestCase):
    def setUp(self):
        self.f=MeasurementTests();self.f.setUp();self.state=self.f.state
        payload=copy.deepcopy(self.f.payload);payload['points']=[payload['points'][0],payload['points'][-1]]
        self.state.navigation.measure(payload)
        self.path=self.state.postprocessing.root/self.f.job/'root/current.json'
        current=json.loads(self.path.read_text('utf-8'));current.pop('navigation',None);write_json(self.path,current)

    def tearDown(self):self.f.tearDown()

    def test_public_and_final_table_auto_bind_only_the_two_extreme_rows(self):
        result=self.state.postprocessing.public(self.f.job,'root');self.assertTrue(result['point_navigation_summary']['complete'])
        self.assertEqual(result['navigation_binding']['method'],METHOD);self.assertEqual([p['point_id'] for p in result['route_markers']],['p1','p5'])
        rows=self.f.rows();self.assertEqual(len(rows[0]),17)
        self.assertEqual([bool(r['longitude_deg_e']) for r in rows],[True,False,False,False,True])
        self.assertIn('route_node_binding=automatic_profile_extrema',rows[0]['notes'])
        self.assertEqual(rows[0]['longitude_deg_e'],'-2.00000000');self.assertEqual(rows[-1]['latitude_deg_n'],'1.20000000')
        self.assertNotIn('navigation',json.loads(self.path.read_text('utf-8')),'automatic output must not create a false manual confirmation')
        self.assertTrue(all(p.read_bytes()==raw for p,raw in self.f.before.items()))

    def test_coarse_estimate_exports_only_endpoints_and_remains_unverified(self):
        service=self.state.postprocessing;job=self.state.jobs[self.f.job];_,source,raw,spec=service.inputs(self.f.job,'root')
        record=service.record(job,source,spec);record.update(coordinate_quality='regional_sketch_estimate',estimated_registration_error_m=50000,navigation_method='regional_map_scale_anchor_estimate')
        saved=service.record;service.record=lambda *args:record
        try:
            public=service.public(self.f.job,'root');summary=public['point_navigation_summary']
            self.assertTrue(summary['approximate']);self.assertFalse(summary['complete']);self.assertFalse(summary['coordinates_validated'])
            self.assertEqual(summary['status'],'approximate');self.assertEqual(public['estimated_registration_error_m'],50000)
            with self.f.csv.open(encoding='utf-8-sig') as stream:reader=csv.DictReader(stream);columns=list(reader.fieldnames);rows=list(reader)
            target=self.f.root/'coarse-output';target.mkdir()
            rows,fields,meta=service.transform(job,source,record,rows,columns,target)
            self.assertEqual(len(fields),17);self.assertEqual(sum(bool(r['longitude_deg_e']) for r in rows),2)
            for row in rows:
                self.assertEqual(row['depth_km'],'2.5')
                if row['longitude_deg_e']:
                    self.assertEqual(row['navigation_method'],'regional_map_scale_anchor_estimate')
                    self.assertRegex(row['longitude_deg_e'],r'^-?\d+\.\d{3}$');self.assertRegex(row['latitude_deg_n'],r'^-?\d+\.\d{3}$')
                    self.assertIn('coordinate_status=approximate',row['notes']);self.assertIn('estimated_registration_error_m=50000',row['notes'])
            self.assertTrue(all(path.read_bytes()==value for path,value in self.f.before.items()))
        finally:service.record=saved

    def test_precision_record_reuses_saved_point_bindings_without_rewriting_settings(self):
        service=self.state.postprocessing;job=self.state.jobs[self.f.job];_,source,raw,spec=service.inputs(self.f.job,'root')
        old=service.record(job,source,spec);record=copy.deepcopy(old)
        record.update(record_id='nav_'+'a'*24,supersedes_record_id='nav_'+'b'*24,supersedes_record_ids=['nav_'+'b'*24,old['record_id']],coordinate_quality='regional_sketch_estimate',estimated_registration_error_m=50000,navigation_method='regional_map_scale_anchor_estimate')
        record['route_points'][0]['longitude_deg_e']=-2.123456
        current=json.loads(self.path.read_text('utf-8'));current['navigation']=dict(record_id=old['record_id'],coordinates_reviewed=True,assignments=[dict(route_order=0,point_id='p2',node_id='N1'),dict(route_order=1,point_id='p4',node_id='N3')]);write_json(self.path,current)
        before=self.path.read_bytes();saved=service.record;service.record=lambda *args:record
        try:
            result=service.public(self.f.job,'root')
            self.assertEqual([p['point_id'] for p in result['route_markers']],['p2','p4'])
            self.assertEqual(result['navigation_binding']['binding_reused_from_record_id'],old['record_id'])
            with self.f.csv.open(encoding='utf-8-sig') as stream:reader=csv.DictReader(stream);columns=list(reader.fieldnames);rows=list(reader)
            target=self.f.root/'upgraded-output';target.mkdir();rows,fields,meta=service.transform(job,source,record,rows,columns,target)
            self.assertEqual(rows[1]['longitude_deg_e'],'-2.123');self.assertEqual(rows[3]['latitude_deg_n'],'1.200')
            self.assertFalse(rows[0]['longitude_deg_e']);self.assertFalse(rows[-1]['longitude_deg_e']);self.assertEqual(self.path.read_bytes(),before)
        finally:service.record=saved

    def test_resampling_keeps_automatic_endpoints_without_filling_internal_rows(self):
        self.state.postprocessing.save('sampling',dict(job_id=self.f.job,section_key='root',confirmed=True,horizontal_step_px=2.5,vertical_step_px=2.5))
        rows=self.f.rows();self.assertGreater(len(rows),5);self.assertEqual(sum(bool(p['longitude_deg_e']) for p in rows),2)
        result=self.state.postprocessing.public(self.f.job,'root');self.assertEqual([p['pixel_x'] for p in result['route_markers']],[20.,180.])

    def test_unmatched_source_does_not_reuse_another_route(self):
        original=self.state.postprocessing.record
        self.state.postprocessing.record=lambda job,source,spec:None
        try:
            result=self.state.postprocessing.public(self.f.job,'root');self.assertFalse(result['point_navigation_summary']['complete']);self.assertFalse(result['route_markers'])
            self.assertTrue(all(p['longitude_deg_e'] is None for p in result['navigation_binding']['endpoints']))
        finally:self.state.postprocessing.record=original


if __name__=='__main__':
    suite=unittest.TestSuite([unittest.TestLoader().loadTestsFromTestCase(c) for c in (EndpointSelectionTests,AutomaticEndpointServiceTests)])
    raise SystemExit(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())
