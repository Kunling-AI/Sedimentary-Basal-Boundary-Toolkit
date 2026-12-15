"""Chart registration, node bindings, plotted labels and exported CSV agree."""
from pathlib import Path
import csv,json,sys,unittest,zipfile
from PIL import Image
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
import test_joint_export as fixture
from navigation.automatic import ALGORITHM


class RouteWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.fixture=fixture.JointTests();self.fixture.setUp();self.f=self.fixture;self.state=self.f.state
        self.source=self.f.out/'section_01';Image.new('RGB',(300,120),'white').save(self.source/'input.png')
        self.graph={'nodes':[dict(node_id=chr(65+i),pixel_x=20+i*50,pixel_y=40) for i in range(5)],'edges':[],'pending':[]}
        (self.source/'graph.json').write_text(json.dumps(self.graph))
        self.name=json.loads((self.source/'point_table_export.json').read_text())['spec']['filename']
        with (self.source/self.name).open('w',encoding='utf-8-sig',newline='') as stream:
            writer=csv.DictWriter(stream,fieldnames=fixture.FIELDS);writer.writeheader()
            for i,n in enumerate(self.graph['nodes'],1):writer.writerow(dict(point_id='p'+str(i),chainage_km=60+i,longitude_deg_e=129,latitude_deg_n=32,notes='node_id='+n['node_id']))
        self.original=(self.source/self.name).read_bytes()
        self.base=dict(job_id=self.f.jid,section_key='section_01',confirmed=True,coordinates_reviewed=True,require_complete=True)
        self.assignments=[dict(route_order=0,point_id='p1'),dict(route_order=1,point_id='p2'),dict(route_order=2,point_id='p4'),dict(route_order=3,point_id='p5')]
    def tearDown(self):self.fixture.tearDown()
    def test_geographic_scale_uses_reviewed_span_and_leaves_originals_and_vertical_data_alone(self):
        section_config=self.source/'job.json';config=json.loads(section_config.read_text());config['frame_px']=[10,5,270,110];section_config.write_text(json.dumps(config))
        record=self.state.navigation.save(dict(self.f.payload,require_end=True))
        service=self.state.postprocessing
        def view():return service.public(self.f.jid,'section_01')['axis_info']
        self.assertNotIn('distance_calibration',view());self.assertIn('候选水平比例尺',view()['horizontal_scale_notice']);self.assertIsNone(view()['x_km_per_px'])
        picks=[dict(route_order=i,point_id='p'+str(i+2)) for i in range(4)]
        service.save('navigation',dict(self.base,record_id=record['record_id'],assignments=picks))
        estimate=view()['distance_calibration'];self.assertTrue(estimate['is_estimate']);self.assertEqual(estimate['endpoint_x_px'],[70,220]);self.assertEqual(len(estimate['segment_km']),3)
        rate=sum(estimate['segment_km'])/150;self.assertAlmostEqual(estimate['linear_fit_km'][0],rate)
        folder,manifest=self.state.joint_exports.prepare(self.f.jid);item=next(t for t in manifest['tables'] if t['section_id']=='section_01')
        self.assertEqual(item['axis_info']['distance_calibration'],estimate)
        with (folder/item['archive_path']).open(encoding='utf-8-sig',newline='') as stream:rows=list(csv.DictReader(stream))
        self.assertEqual(rows[0]['chainage_km'],'');self.assertIn('不作外推',rows[0]['notes'])
        self.assertAlmostEqual(float(rows[1]['chainage_km']),(70-10)*rate,places=5)
        self.assertTrue(all('非原图标尺' in row['notes'] and not row['depth_km'] and not row['twt_ms'] for row in rows))
        self.assertEqual((self.source/self.name).read_bytes(),self.original)
        service.save('axis',dict(self.base,type='distance',distance_unit='km',distance_ticks_px=[[20,0],[120,5]]))
        self.assertEqual(view()['distance_calibration']['source'],'user_reviewed_distance_ticks');self.assertAlmostEqual(view()['x_km_per_px'],.05)
        service.save('axis',dict(self.base,type='time',axis='x',unit='s',ticks_px=[[20,0],[70,1],[120,2]]))
        self.assertNotIn('distance_calibration',view());self.assertIsNone(view()['x_km_per_px'])
        config['automatic_calibration']={'accepted_scale':{'scale_bar_px':[30,80],'scale_bar_km':5}};section_config.write_text(json.dumps(config))
        self.assertNotIn('distance_calibration',view());self.assertAlmostEqual(view()['x_km_per_px'],.1)
    def test_chart_route_all_vertices_write_exactly_the_bound_rows_and_markers(self):
        record=self.state.navigation.save(dict(self.f.payload,require_end=True))
        public=self.state.postprocessing.save('navigation',dict(self.base,record_id=record['record_id'],assignments=self.assignments))
        self.assertTrue(public['point_navigation_summary']['complete']);self.assertEqual(len(public['route_markers']),4)
        folder,manifest=self.state.joint_exports.prepare(self.f.jid);item=next(t for t in manifest['tables'] if t['section_id']=='section_01')
        with (folder/item['archive_path']).open(encoding='utf-8-sig',newline='') as stream:
            reader=csv.DictReader(stream);self.assertEqual(reader.fieldnames,fixture.FIELDS);rows=list(reader)
        by_id={r['point_id']:r for r in rows}
        for assignment in self.assignments:
            row=by_id[assignment['point_id']];point=record['route_points'][assignment['route_order']]
            self.assertAlmostEqual(float(row['longitude_deg_e']),point['longitude_deg_e'],places=7)
            self.assertAlmostEqual(float(row['latitude_deg_n']),point['latitude_deg_n'],places=7)
            self.assertIn('route_point_role='+point['point_role'],row['notes'])
        self.assertEqual(by_id['p3']['longitude_deg_e'],'');self.assertEqual(by_id['p3']['latitude_deg_n'],'')
        self.assertTrue(item['data_completeness']['navigation_complete']);self.assertEqual(item['point_navigation_summary']['bound_vertex_count'],4)
        exported,profiles=self.state.profile_results.prepare(self.f.jid);profile=next(p for p in profiles['sections'] if p['section_id']=='section_01')
        self.assertEqual([m['point_id'] for m in profile['route_markers']],['p1','p2','p4','p5'])
        self.assertEqual([m['label'] for m in profile['route_markers']],['S','T1','T2','E'])
        with Image.open(exported/'section_01/points_and_lines.png') as overlay:self.assertEqual(overlay.getpixel((20,40)),(8,123,61))
        self.assertEqual((self.source/self.name).read_bytes(),self.original)
        self.assertEqual(manifest['route_complete_tables'],1);self.assertEqual(manifest['route_pending_tables'],3)
    def test_complete_save_rejects_missing_nodes_missing_end_and_stale_route(self):
        record=self.state.navigation.save(self.f.payload)
        for update in [dict(assignments=self.assignments[:-1]),dict(assignments=self.assignments,coordinates_reviewed=False),dict(assignments=self.assignments,record_id='stale')]:
            with self.assertRaises(ValueError):self.state.postprocessing.save('navigation',dict(self.base,**update))
        with self.assertRaises(ValueError):self.state.navigation.estimate(dict(self.f.payload,end=None,require_end=True))
        self.state.navigation.save(dict(self.f.payload,end=None))
        with self.assertRaises(ValueError):self.state.postprocessing.save('navigation',dict(self.base,assignments=self.assignments[:-1]))
    def test_manual_chart_record_overrides_stale_or_failed_automatic_analysis(self):
        record=self.state.navigation.save(self.f.payload)
        automatic=dict(record,review_status='automatic_published_evidence',automatic_algorithm=ALGORITHM,automatic_evidence_validated=True,navigation_method='published_graticule_vector_line',evidence='Synthetic stale automatic evidence')
        self.state.navigation.store.add(automatic)
        (self.source/'navigation_analysis.json').write_text(json.dumps(dict(status='unresolved',record_id='old')))
        spec=json.loads((self.source/'point_table_export.json').read_text())['spec']
        self.assertEqual(self.state.postprocessing.record(self.state.jobs[self.f.jid],self.source,spec)['record_id'],record['record_id'])
        saved=self.state.postprocessing.save('navigation',dict(self.base,record_id=record['record_id'],assignments=self.assignments))
        self.assertTrue(saved['point_navigation_summary']['complete'])
        self.state.automatic_navigation.ensure(self.state.jobs[self.f.jid])
        analysis=json.loads((self.source/'navigation_analysis.json').read_text())
        self.assertEqual(analysis['status'],'located');self.assertEqual(analysis['record_id'],record['record_id'])
    def test_changed_geometry_expires_bindings_and_other_sections_stay_unbound(self):
        record=self.state.navigation.save(self.f.payload)
        self.state.postprocessing.save('navigation',dict(self.base,assignments=self.assignments))
        graph=json.loads((self.source/'graph.json').read_text());graph['nodes'][0]['pixel_x']+=1;(self.source/'graph.json').write_text(json.dumps(graph))
        public=self.state.postprocessing.public(self.f.jid,'section_01');self.assertFalse(public['point_navigation_summary']['complete']);self.assertFalse(public['route_markers'])
        folder,manifest=self.state.joint_exports.prepare(self.f.jid)
        for table in manifest['tables']:
            with (folder/table['archive_path']).open(encoding='utf-8-sig') as stream:self.assertTrue(all(not r['longitude_deg_e'] and not r['latitude_deg_n'] for r in csv.DictReader(stream)))

    def test_reuse_same_physical_line_keeps_phase_bindings_independent(self):
        for key in ('section_01','section_02'):
            path=self.f.out/key/'point_table_export.json';value=json.loads(path.read_text());value['spec']['identity']['profile_id']='Line-A';path.write_text(json.dumps(value))
        second=self.f.out/'section_02';(second/'graph.json').write_text(json.dumps(self.graph));name=json.loads((second/'point_table_export.json').read_text())['spec']['filename'];(second/name).write_bytes(self.original)
        record=self.state.navigation.save(self.f.payload)
        before=self.state.postprocessing.public(self.f.jid,'section_02');self.assertEqual(before['reusable_routes'][0]['record_id'],record['record_id'])
        clone=self.state.navigation.reuse(dict(job_id=self.f.jid,section_key='section_02',record_id=record['record_id'],confirmed=True))
        self.assertEqual(clone['target_section_ids'],['section_02']);self.assertEqual(clone['route_points'],record['route_points']);self.assertNotEqual(clone['record_id'],record['record_id'])
        after=self.state.postprocessing.public(self.f.jid,'section_02');self.assertFalse(after['point_navigation_summary']['complete'])
        self.assertEqual(after['navigation_binding']['method'],'automatic_profile_extrema')
        self.assertEqual([(p['route_order'],p['point_id']) for p in after['navigation_binding']['assignments']],[(0,'p1'),(3,'p5')])
        self.assertEqual([p['label'] for p in after['route_markers']],['S','E'],'interior turn bindings are not copied from another phase')
        third=self.f.out/'section_03';(third/'graph.json').write_text(json.dumps(self.graph));path=third/'point_table_export.json';value=json.loads(path.read_text());value['spec']['identity']['profile_id']='Line-B';path.write_text(json.dumps(value));(third/value['spec']['filename']).write_bytes(self.original)
        with self.assertRaises(ValueError):self.state.navigation.reuse(dict(job_id=self.f.jid,section_key='section_03',record_id=record['record_id'],confirmed=True))
        foreign=dict(record,reference=dict(record['reference'],source_sha256='0'*64));foreign=self.state.navigation.store.add(foreign)
        with self.assertRaises(ValueError):self.state.navigation.reuse(dict(job_id=self.f.jid,section_key='section_02',record_id=foreign['record_id'],confirmed=True))

if __name__=='__main__':unittest.main()
