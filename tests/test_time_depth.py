"""Analytic TWT checks, axis provenance and immutable per-point enrichment."""
from pathlib import Path
import csv,io,json,math,sys,unittest
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from services.time_depth import VelocityCurve
from services.axis_types import detect,candidate,time_unit
from server.handler import Handler
import test_joint_export as fixture_module
from test_joint_export import FIELDS


class CurveTests(unittest.TestCase):
    def test_constant_seconds_and_milliseconds(self):
        for col,end in [('twt_s',2),('twt_ms',2000)]:
            curve=VelocityCurve(f'{col},velocity_m_s\n0,2000\n{end},2000\n')
            self.assertAlmostEqual(curve.depth(1),1000);self.assertAlmostEqual(curve.depth(2),2000)
            self.assertIsNone(curve.depth(2.001));self.assertIsNone(curve.depth(-.01))

    def test_time_linear_interval_velocity_integral(self):
        c=VelocityCurve('twt_s,velocity_m_s\n0,1500\n2,3500\n',reference_depth_m=100)
        self.assertAlmostEqual(c.depth(1),1100);self.assertAlmostEqual(c.depth(2),2600)

    def test_depth_velocity_exact_slowness_inversion(self):
        c=VelocityCurve('depth_m,velocity_m_s\n100,1500\n1100,2500\n',reference_depth_m=100)
        self.assertAlmostEqual(c.depth(2*math.log(2000/1500)),600,places=7)
        self.assertAlmostEqual(c.depth(2*math.log(2500/1500)),1100,places=7)

    def test_invalid_velocity_and_rms_are_not_integrated(self):
        for text in ['twt_s,velocity_m_s\n0,0\n1,2000','twt_s,velocity_m_s\n0,2000\n0,2100','twt_s,velocity_m_s\n1,2000\n2,2000','twt_s,velocity_m_s\n0,nan\n1,2000']:
            with self.assertRaises(ValueError):VelocityCurve(text)
        with self.assertRaises(ValueError):VelocityCurve('twt_s,velocity_m_s\n0,2000\n2,2000','rms')

    def test_geologic_ages_and_ambiguous_ticks_are_not_twt(self):
        self.assertIsNone(time_unit('one-way time (s)'));self.assertIsNone(time_unit('End of Eocene 40 Ma'));self.assertEqual(time_unit('TWT (ms)'),'ms')
        self.assertFalse(candidate('y','s',[[0,0],[10,1],[20,9]],'test')['calibrated'])


class PostprocessingTests(unittest.TestCase):
    def setUp(self):
        self.fixture=fixture_module.JointTests();self.fixture.setUp();self.f=self.fixture;self.state=self.f.state;self.source=self.f.out/'section_01';self.graph=dict(nodes=[dict(node_id='A',pixel_x=10,pixel_y=20),dict(node_id='B',pixel_x=110,pixel_y=30),dict(node_id='C',pixel_x=210,pixel_y=40)],edges=[],pending=[])
        (self.source/'graph.json').write_text(json.dumps(self.graph));self.name=json.loads((self.source/'point_table_export.json').read_text())['spec']['filename']
        with (self.source/self.name).open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.DictWriter(f,fieldnames=FIELDS);w.writeheader()
            for i,n in enumerate(self.graph['nodes'],1):w.writerow(dict(paper_id='PaperTest',profile_id='profile_uncertain',point_id='p'+str(i),chainage_km=i,depth_km=9,notes='node_id='+n['node_id']+'; original node'))
        self.before=(self.source/self.name).read_bytes();self.base=dict(job_id=self.f.jid,section_key='section_01',confirmed=True)

    def tearDown(self):self.fixture.tearDown()

    def rows(self):
        folder,m=self.state.joint_exports.prepare(self.f.jid);item=next(t for t in m['tables'] if t['section_id']=='section_01')
        with (folder/item['archive_path']).open(encoding='utf-8-sig',newline='') as f:r=csv.DictReader(f);fields=r.fieldnames;rows=list(r)
        return folder,item,fields,rows

    def axis(self,axis='x',unit='ms'):
        return self.state.postprocessing.save('axis',dict(self.base,type='time',axis=axis,unit=unit,ticks_px=[[10,0],[110,1000 if unit=='ms' else 1],[210,2000 if unit=='ms' else 2]]))

    def test_corresponding_rows_receive_route_coords_and_other_rows_remain_blank(self):
        record=self.state.navigation.save(self.f.payload);self.state.joint_exports.prepare(self.f.jid)
        self.state.postprocessing.save('navigation',dict(self.base,assignments=[dict(route_order=0,point_id='p1'),dict(route_order=1,point_id='p2')],evidence='Synthetic explicit node correspondence'))
        folder,item,fields,rows=self.rows();self.assertEqual(len(fields),17);self.assertEqual(len(rows),3)
        self.assertAlmostEqual(float(rows[0]['longitude_deg_e']),record['route_points'][0]['longitude_deg_e']);self.assertAlmostEqual(float(rows[1]['latitude_deg_n']),record['route_points'][1]['latitude_deg_n']);self.assertEqual(rows[2]['longitude_deg_e'],'');self.assertIn('route_point_role=turn',rows[1]['notes']);self.assertEqual([r['navigation_method'] for r in rows],['published_line_map','published_line_map','not_georeferenced'])
        self.assertTrue((folder/'section_01/route_review.svg').is_file());self.assertEqual(item['point_navigation_summary']['bound_vertex_count'],2);self.assertEqual((self.source/self.name).read_bytes(),self.before)

    def test_map_route_never_stretches_partial_profile_to_full_survey_endpoints(self):
        with (self.source/self.name).open(encoding='utf-8-sig',newline='') as f:reader=csv.DictReader(f);fields=reader.fieldnames;source_rows=list(reader)
        target=self.source/'map_interpolation_test';target.mkdir()
        source_rows[0]['chainage_km']='66.93037975'
        record=dict(record_id='map-route',datum='published_geographic_graticule',point_interpolation='linear_chainage',coordinate_quality='map_derived_approximate',estimated_registration_error_m=10000,
            route_points=[dict(point_role='start',longitude_deg_e=120.,latitude_deg_n=30.),dict(point_role='end',longitude_deg_e=122.,latitude_deg_n=32.)])
        rows,columns,meta=self.state.postprocessing.transform(self.state.jobs[self.f.jid],self.source,record,source_rows,fields,target)
        self.assertEqual(columns,FIELDS);self.assertEqual([r['navigation_method'] for r in rows],['not_georeferenced']*3)
        self.assertTrue(all(r['longitude_deg_e']=='' and r['latitude_deg_n']=='' for r in rows))
        self.assertEqual(meta['point_navigation_summary']['interpolated_point_count'],0);self.assertEqual(meta['point_navigation_summary']['bound_vertex_count'],0);self.assertFalse(meta['point_navigation_summary']['complete'])

    def test_start_and_end_use_only_their_own_rows_with_no_extra_columns(self):
        record=self.state.navigation.save(self.f.payload);self.state.joint_exports.prepare(self.f.jid)
        self.state.postprocessing.save('navigation',dict(self.base,assignments=[dict(route_order=0,point_id='p1'),dict(route_order=3,point_id='p3')],evidence='Synthetic start/end node correspondence'))
        _,item,fields,rows=self.rows();self.assertEqual(fields,FIELDS);self.assertEqual(item['columns'],17)
        for index,order in [(0,0),(2,3)]:
            self.assertAlmostEqual(float(rows[index]['longitude_deg_e']),record['route_points'][order]['longitude_deg_e'])
            self.assertAlmostEqual(float(rows[index]['latitude_deg_n']),record['route_points'][order]['latitude_deg_n'])
        self.assertEqual(rows[1]['longitude_deg_e'],'');self.assertEqual(rows[1]['latitude_deg_n'],'');self.assertIn('route_point_role=start',rows[0]['notes']);self.assertIn('route_point_role=end',rows[2]['notes'])
        self.assertNotIn('profile_start_longitude_deg_e',fields);self.assertNotIn('profile_start_latitude_deg_n',fields);self.assertEqual([r['navigation_method'] for r in rows],['published_line_map','not_georeferenced','published_line_map'])

    def test_twt_ms_is_fixed_before_depth_and_depth_waits_for_velocity(self):
        self.axis();folder,item,fields,rows=self.rows()
        self.assertEqual(fields,FIELDS);self.assertEqual(fields[10:13],['depth_method','twt_ms','depth_km'])
        self.assertEqual([float(r['twt_ms']) for r in rows],[0,1000,2000])
        self.assertTrue(all(r['depth_km']=='' and r['depth_method']=='' for r in rows))
        self.assertTrue(all(r['chainage_km']=='' and r['x_type']=='unscaled_pending_review' for r in rows))
        before=self.state.joint_exports.signature(self.f.jid)
        self.state.postprocessing.save('time-depth',dict(self.base,curve_csv='twt_s,velocity_m_s\n0,2000\n1,2000\n',reference_depth_m=0,time_datum_s=0))
        folder,item,fields,rows=self.rows();self.assertEqual(fields,FIELDS);self.assertEqual(len(fields),17);self.assertEqual(len(rows),3)
        self.assertEqual(float(rows[0]['twt_ms']),0);self.assertAlmostEqual(float(rows[1]['depth_km']),1);self.assertEqual(rows[1]['depth_method'],'TWT_converted');self.assertEqual(rows[2]['depth_km'],'');self.assertIn('outside_velocity_curve',rows[2]['notes']);self.assertNotEqual(before,self.state.joint_exports.signature(self.f.jid));self.assertFalse(item['archive_path'].endswith('_twt_s.csv'));self.assertEqual((self.source/self.name).read_bytes(),self.before)
        with (folder/'section_01/time_depth_points.csv').open(encoding='utf-8-sig') as f:audit=list(csv.DictReader(f))
        self.assertEqual([r['node_id'] for r in audit],['A','B','C']);self.assertTrue((folder/'section_01/time_depth_review.svg').is_file())

    def test_dense_source_coordinates_are_blank_except_bound_route_vertices(self):
        record=self.state.navigation.save(self.f.payload);self.state.joint_exports.prepare(self.f.jid)
        p=self.source/self.name
        with p.open(encoding='utf-8-sig',newline='') as f:r=csv.DictReader(f);fields=r.fieldnames;source_rows=list(r)
        for row in source_rows:row.update(longitude_deg_e='121.5',latitude_deg_n='30.5',navigation_method='raw_navigation')
        with p.open('w',encoding='utf-8-sig',newline='') as f:w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(source_rows)
        raw=p.read_bytes()
        self.state.postprocessing.save('navigation',dict(self.base,assignments=[dict(route_order=0,point_id='p1'),dict(route_order=3,point_id='p3')],evidence='Synthetic route endpoints only'))
        _,_,out_fields,rows=self.rows();self.assertEqual(out_fields,FIELDS)
        self.assertEqual(rows[1]['longitude_deg_e'],'');self.assertEqual(rows[1]['latitude_deg_n'],'');self.assertEqual(rows[1]['navigation_method'],'not_georeferenced')
        self.assertAlmostEqual(float(rows[0]['longitude_deg_e']),record['route_points'][0]['longitude_deg_e']);self.assertAlmostEqual(float(rows[2]['latitude_deg_n']),record['route_points'][3]['latitude_deg_n']);self.assertEqual(p.read_bytes(),raw);self.assertEqual(set(r['navigation_method'] for r in rows),{'published_line_map','not_georeferenced'})

    def test_distance_profile_cannot_be_converted_and_geometry_change_expires_bindings(self):
        self.state.postprocessing.save('axis',dict(self.base,type='distance'))
        with self.assertRaises(ValueError):self.state.postprocessing.save('time-depth',dict(self.base,curve_csv='twt_s,velocity_m_s\n0,2000\n2,2000'))
        self.axis();g=dict(self.graph);g['nodes'][0]['pixel_x']=11;(self.source/'graph.json').write_text(json.dumps(g))
        self.assertEqual(self.state.postprocessing.settings(self.state.jobs[self.f.jid],self.source),{})

    def test_unknown_node_duplicate_binding_or_unconfirmed_save_is_rejected(self):
        self.state.navigation.save(self.f.payload);self.state.joint_exports.prepare(self.f.jid)
        for assignments in [[dict(route_order=0,point_id='other')],[dict(route_order=0,point_id='p1'),dict(route_order=1,point_id='p1')]]:
            with self.assertRaises(ValueError):self.state.postprocessing.save('navigation',dict(self.base,assignments=assignments))
        with self.assertRaises(ValueError):self.state.postprocessing.save('axis',dict(self.base,type='distance',confirmed=False))

    def test_axis_label_ocr_recognizes_time_without_stage_age(self):
        config=dict(automatic_calibration=dict(patches=[dict(kind='stage',text='50 Ma'),dict(kind='unit',text='TWT / ms')],depth_ticks_read=[[10,0],[110,1000],[210,2000]]))
        (self.source/'job.json').write_text(json.dumps(config));result=detect(self.source,self.graph);self.assertEqual(result['type'],'time');self.assertEqual(result['axis'],'y');self.assertTrue(result['calibrated'])

    def test_depth_is_calibrated_without_horizontal_scale_in_metres_or_km(self):
        for unit,maximum in [('m',5000),('km',5)]:
            self.state.postprocessing.save('axis',dict(self.base,type='distance',depth_unit=unit,depth_ticks_px=[[20,0],[40,maximum]],depth_evidence='Reviewed synthetic depth ticks'))
            folder,item,fields,rows=self.rows()
            self.assertEqual([float(r['depth_km']) for r in rows],[0,2.5,5])
            self.assertEqual([r['chainage_km'] for r in rows],['1','2','3'])
            self.assertTrue(all(r['depth_method']=='direct_depth' and not r['longitude_deg_e'] for r in rows))
            self.assertEqual(item['data_completeness']['depth_populated_count'],3)
            self.assertEqual(item['data_completeness']['route_coordinate_populated_count'],0)
            self.assertTrue((folder/'section_01/data_completeness.json').is_file());self.assertEqual((self.source/self.name).read_bytes(),self.before)

    def test_unreviewed_or_descending_depth_axis_is_rejected(self):
        for ticks in [[[20,5],[40,0]],[[20,0],[20,5]],[[20,0],[30,1],[40,5]]]:
            with self.assertRaises(ValueError):self.state.postprocessing.save('axis',dict(self.base,type='distance',depth_unit='km',depth_ticks_px=ticks))

    def test_reviewed_point_geometry_is_saved_non_destructively_and_recomputes_depth(self):
        original=(self.source/'graph.json').read_bytes();nodes=[]
        for node in self.graph['nodes']:
            saved=dict(node,needs_review=False,review_reasons=[])
            if saved['node_id']=='A':saved.update(pixel_y=25,manual_modified=True)
            nodes.append(saved)
        result=self.state.postprocessing.save('review',dict(self.base,nodes=nodes,edges=[],pending=[],evidence='Synthetic visual point correction'))
        self.assertTrue(result['review_saved']);self.assertEqual(result['choices'][0]['pixel_y'],25);self.assertEqual((self.source/'graph.json').read_bytes(),original)
        self.state.postprocessing.save('axis',dict(self.base,type='distance',depth_unit='km',depth_ticks_px=[[20,0],[40,5]],depth_evidence='Synthetic reviewed ticks'))
        _,item,_,rows=self.rows();self.assertEqual(float(rows[0]['depth_km']),1.25);self.assertIn('geometry_source=user_reviewed',rows[0]['notes']);self.assertTrue(item['geometry_review_saved'])
        effective=self.state.postprocessing.effective_graph(self.state.jobs[self.f.jid],self.source);self.assertEqual(effective['nodes'][0]['pixel_y'],25)

    def test_invalid_review_geometry_is_rejected(self):
        nodes=[dict(n,needs_review=False,review_reasons=[]) for n in self.graph['nodes']]
        for bad in [nodes[:-1],[dict(n) for n in nodes]]:
            if len(bad)==len(nodes):bad[0]['pixel_x']=-1
            with self.assertRaises(ValueError):self.state.postprocessing.save('review',dict(self.base,nodes=bad,edges=[],pending=[]))
        with self.assertRaises(ValueError):self.state.postprocessing.save('review',dict(self.base,nodes=nodes,edges=[dict(from_node='A',to_node='B',status='manual_confirmed')],pending=[dict(from_node='B',to_node='A',status='pending_review')]))

if __name__=='__main__':unittest.main(verbosity=2)
