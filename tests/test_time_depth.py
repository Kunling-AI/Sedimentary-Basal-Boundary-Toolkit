"""Analytic TWT checks, axis provenance and immutable per-point enrichment."""
from pathlib import Path
import csv,io,json,math,sys,unittest
from unittest.mock import patch
from PIL import Image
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

    def test_reviewed_points_keep_both_panel_origin_coordinates(self):
        path=self.source/'job.json';config=json.loads(path.read_text())
        config['frame_px']=[5,15,220,60]
        path.write_text(json.dumps(config))
        path=self.source/'point_table_export.json';data=json.loads(path.read_text())
        data['spec'].update(x_type='chainage_km',x_left_px=5,x_km_per_px=.1,
                            depth_method='direct_depth',depth_zero_px=15,depth_km_per_px=.25)
        path.write_text(json.dumps(data))
        self.state.postprocessing.save('review',dict(self.base,nodes=self.graph['nodes'],edges=[],pending=[]))
        _,item,_,rows=self.rows()
        self.assertEqual(item['axis_info']['panel_origin_px'],[5,15])
        self.assertEqual([float(row['chainage_km']) for row in rows],[.5,10.5,20.5])
        self.assertEqual([float(row['depth_km']) for row in rows],[1.25,3.75,6.25])

    def axis(self,axis='x',unit='ms'):
        return self.state.postprocessing.save('axis',dict(self.base,type='time',axis=axis,unit=unit,ticks_px=[[10,0],[110,1000 if unit=='ms' else 1],[210,2000 if unit=='ms' else 2]]))

    def test_origin_only_rebases_export_and_preserves_axis_and_source_points(self):
        Image.new('RGB',(240,80)).save(self.source/'source_preview.png')
        service=self.state.postprocessing
        axis=service.save('axis',dict(self.base,type='distance',distance_ticks_px=[[10,0],[210,20]],distance_unit='km',
            depth_ticks_px=[[20,0],[40,5]],depth_unit='km',panel_origin_px=[10,20]))['axis_info']
        original_graph=(self.source/'graph.json').read_bytes()
        old_folder=self.rows()[0]
        change=dict(self.base,panel_origin_px=[12.5,15],expected_origin_px=[10,20])
        saved=service.save('origin',change)['axis_info']
        self.assertEqual(saved,{**axis,'panel_origin_px':[12.5,15]})
        folder,item,_,rows=self.rows()
        self.assertNotEqual(folder,old_folder)
        self.assertEqual(item['axis_info']['panel_origin_px'],[12.5,15])
        self.assertEqual([float(r['chainage_km']) for r in rows],[-.25,9.75,19.75])
        self.assertEqual([float(r['depth_km']) for r in rows],[1.25,3.75,6.25])
        with self.assertRaisesRegex(ValueError,'刷新'):service.save('origin',change)
        for invalid in ([1,80],[240,0],[-1,10],[True,0],None,[float('nan'),20]):
            with self.assertRaises(ValueError):service.save('origin',dict(self.base,panel_origin_px=invalid))
        self.assertEqual(service.public(self.f.jid,'section_01')['axis_info'],saved)
        self.assertEqual((self.source/self.name).read_bytes(),self.before)
        self.assertEqual((self.source/'graph.json').read_bytes(),original_graph)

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
        self.state.postprocessing.save('time-depth',dict(self.base,curve_csv='twt_s,velocity_m_s\n0,2000\n1,2000\n',reference_depth_m=0,time_datum_s=0,conversion_confirmed=True))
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
        with self.assertRaises(ValueError):self.state.postprocessing.save('time-depth',dict(self.base,curve_csv='twt_s,velocity_m_s\n0,2000\n2,2000',conversion_confirmed=True))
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

    def test_verified_seconds_ticks_default_to_twt_without_confirming_conversion(self):
        evidence=dict(measurement_domain='time',printed_y_unit='s',printed_y_ticks=[[520,0],[540,2]],
                      accepted_scale=dict(scale_bar_px=[20,120],scale_bar_km=10))
        config=dict(image_provenance=dict(panel_crop_in_figure_px=[6,500,220,555]),
                    automatic_calibration=evidence)
        (self.source/'job.json').write_text(json.dumps(config),encoding='utf-8')
        axis=detect(self.source,self.graph)
        self.assertEqual((axis['axis'],axis['unit'],axis['travel_time_kind']),('y','s','twt'))
        self.assertTrue(axis['travel_time_assumed'] and axis['calibrated'])
        _,_,_,rows=self.rows()
        self.assertEqual([float(row['twt_ms']) for row in rows],[0,1000,2000])
        self.assertTrue(all(not row['depth_km'] and 'travel_time_assumption=default_twt' in row['notes'] for row in rows))

    def test_explicit_one_way_preserves_observations_and_blocks_twt_conversion(self):
        config=dict(automatic_calibration=dict(patches=[dict(kind='unit',text='OWT (s)')],
                                               depth_ticks_read=[[20,0],[30,1],[40,2]]))
        (self.source/'job.json').write_text(json.dumps(config),encoding='utf-8')
        self.assertEqual(detect(self.source,self.graph)['travel_time_kind'],'owt')
        with self.assertRaisesRegex(ValueError,'单程'):
            self.state.postprocessing.save('time-depth',dict(self.base,curve_csv='twt_s,velocity_m_s\n0,2000\n2,2000',conversion_confirmed=True))
        _,_,_,rows=self.rows()
        self.assertTrue(all(not row['twt_ms'] and 'travel_time_kind=owt' in row['notes'] for row in rows))
        self.state.postprocessing.save('axis',dict(self.base,type='time',axis='y',unit='s',ticks_px=[[20,0],[40,2]]))
        view=self.state.postprocessing.public(self.f.jid,'section_01')
        self.assertEqual(view['axis_info']['travel_time_kind'],'owt')

    def test_printed_seconds_axis_uses_figure_offset_and_keeps_horizontal_distance(self):
        config={'image_provenance':{'panel_crop_in_figure_px':[6,500,220,555]},
                'automatic_calibration':{'printed_time_axis':{'unit':'s',
                    'source':'verified_raster_figure_ticks','ticks_figure_px':[[520,1],[530,2],[540,3]]}}}
        (self.source/'job.json').write_text(json.dumps(config),encoding='utf-8')
        _,_,fields,rows=self.rows()
        self.assertEqual(fields,FIELDS)
        self.assertEqual([float(r['twt_ms']) for r in rows],[1000,2000,3000])
        self.assertEqual([r['chainage_km'] for r in rows],['1','2','3'])
        self.assertTrue(all(not r['depth_km'] and not r['depth_method'] for r in rows))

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

    def test_old_assumed_origins_are_removed_and_reviewed_ticks_restore_coordinates(self):
        config=dict(image_provenance=dict(source_kind='automatic_pdf_figure_and_panel',panel_crop_in_figure_px=[30,50]),
            automatic_calibration=dict(accepted_scale=dict(scale_bar_px=[30,130],scale_bar_km=10),depth_unit_km_confirmed=True,
                accepted_depth_ticks=[[50,0],[150,10]],depth_calibration_method='shared_figure_depth_axis_from_verified_ticks'))
        (self.source/'job.json').write_text(json.dumps(config),encoding='utf-8')
        _,_,_,rows=self.rows()
        self.assertTrue(all(not r['chainage_km'] and not r['depth_km'] and r['x_type']=='unscaled_pending_review' for r in rows))
        payload=dict(self.base,type='distance',distance_unit='m',distance_ticks_px=[[10,20000],[210,40000]],
                     depth_unit='km',depth_ticks_px=[[20,3],[40,5]],panel_origin_px=[5,15])
        self.state.postprocessing.save('axis',payload)
        _,_,_,rows=self.rows()
        self.assertEqual([float(r['chainage_km']) for r in rows],[.5,10.5,20.5])
        self.assertEqual([float(r['depth_km']) for r in rows],[.5,1.5,2.5])
        self.assertEqual((self.source/self.name).read_bytes(),self.before)

    def test_unreviewed_or_descending_depth_axis_is_rejected(self):
        for ticks in [[[20,5],[40,0]],[[20,0],[20,5]],[[20,0],[30,1],[40,5]]]:
            with self.assertRaises(ValueError):self.state.postprocessing.save('axis',dict(self.base,type='distance',depth_unit='km',depth_ticks_px=ticks))

    def test_converted_depth_uses_difference_from_top_at_nonzero_time(self):
        config=dict(mode='auto-raster',frame_px=[5,20,220,90],coordinate_units='pixel')
        (self.source/'job.json').write_text(json.dumps(config))
        self.state.postprocessing.save('axis',dict(self.base,type='time',axis='y',unit='s',ticks_px=[[20,1],[30,2],[40,3]]))
        self.assertTrue(all(not r['depth_km'] for r in self.rows()[3]))
        velocity=dict(self.base,curve_csv='twt_s,velocity_m_s\n0,2000\n3,5000\n',reference_depth_m=500,conversion_confirmed=True)
        result=self.state.postprocessing.save('time-depth',velocity)
        self.assertTrue(result['time_depth_status']['conversion_confirmed'])
        rows=self.rows()[3]
        self.assertEqual([float(r['twt_ms']) for r in rows],[1000,2000,3000])
        for r,z in zip(rows,[0,1.75,4.]):self.assertAlmostEqual(float(r['depth_km']),z)
        Image.new('RGB',(240,100)).save(self.source/'input.png')
        result=self.state.postprocessing.save('origin',dict(self.base,panel_origin_px=[5,25]))
        self.assertTrue(result['time_depth_status']['requires_confirmation'])
        adjusted=self.rows()[3]
        self.assertEqual([float(r['twt_ms']) for r in adjusted],[1000,2000,3000])
        self.assertTrue(all(not r['depth_km'] for r in adjusted))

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

    def test_velocity_draft_and_axis_save_never_calculate_point_depth(self):
        text='twt_s,velocity_m_s\n0,2000\n2,2000\n'
        with patch.object(VelocityCurve,'depth',side_effect=AssertionError('Draft must not calculate point depth')) as calculate:
            saved=self.state.postprocessing.save('time-depth',dict(self.base,curve_csv=text,conversion_confirmed=False))
            self.assertEqual(saved['time_depth_status']['status'],'awaiting_confirmation')
            self.assertEqual(saved['time_depth_curve_csv'],text)
            self.axis();folder,item,fields,rows=self.rows()
            self.assertEqual(fields,FIELDS);self.assertTrue(all(not row['depth_km'] for row in rows))
            self.assertEqual(item['time_depth_status']['reason'],'explicit_confirmation_required')
            self.assertIsNone(item['time_depth_summary']);self.assertFalse((folder/'section_01/time_depth_conversion.json').exists())
            calculate.assert_not_called()
        self.assertEqual((self.source/self.name).read_bytes(),self.before)

    def test_legacy_velocity_settings_cannot_convert_without_new_confirmation(self):
        self.axis();self.state.postprocessing.save('time-depth',dict(self.base,curve_csv='twt_s,velocity_m_s\n0,2000\n2,2000\n'))
        path=self.state.postprocessing.root/self.f.jid/'section_01/current.json';saved=json.loads(path.read_text())
        saved['time_depth']['conversion_confirmed']=True;path.write_text(json.dumps(saved))
        with patch.object(VelocityCurve,'depth',side_effect=AssertionError('Legacy settings require explicit confirmation')):
            _,item,_,rows=self.rows()
        self.assertTrue(all(not row['depth_km'] for row in rows));self.assertEqual(item['time_depth_status']['status'],'awaiting_confirmation')
        self.assertIsNone(item['time_depth_summary'])

    def test_geometry_axis_or_velocity_change_requires_fresh_confirmation(self):
        text='twt_s,velocity_m_s\n0,2000\n3,2000\n'
        confirm=dict(self.base,curve_csv=text,conversion_confirmed=True)
        self.axis();self.state.postprocessing.save('time-depth',confirm)
        self.assertTrue(self.state.postprocessing.public(self.f.jid,'section_01')['time_depth_status']['conversion_confirmed'])
        nodes=[dict(node,pixel_x=node['pixel_x']+1) for node in self.graph['nodes']]
        changed=self.state.postprocessing.save('review',dict(self.base,nodes=nodes,edges=[],pending=[]))
        self.assertEqual(changed['time_depth_status']['reason'],'inputs_changed')
        _,item,_,rows=self.rows();self.assertTrue(all(not row['depth_km'] for row in rows));self.assertIsNone(item['time_depth_summary'])
        self.state.postprocessing.save('time-depth',confirm)
        self.assertTrue(all(row['depth_km'] for row in self.rows()[3]))
        changed=self.state.postprocessing.save('axis',dict(self.base,type='time',axis='x',unit='ms',ticks_px=[[10,0],[110,900],[210,1800]]))
        self.assertEqual(changed['time_depth_status']['reason'],'inputs_changed');self.assertEqual(changed['time_depth_curve_csv'],text)
        self.state.postprocessing.save('time-depth',confirm)
        changed=self.state.postprocessing.save('time-depth',dict(self.base,curve_csv=text.replace('2000','2500'),conversion_confirmed=False))
        self.assertFalse(changed['time_depth_status']['conversion_confirmed'])
        self.assertTrue(all(not row['depth_km'] for row in self.rows()[3]))

    def test_confirmation_is_strict_and_requires_finished_extraction(self):
        self.axis();payload=dict(self.base,curve_csv='twt_s,velocity_m_s\n0,2000\n2,2000\n')
        for value in ('true',1,None):
            with self.assertRaises(ValueError):self.state.postprocessing.save('time-depth',dict(payload,conversion_confirmed=value))
        self.state.jobs[self.f.jid]['status']='running'
        with self.assertRaisesRegex(ValueError,'先完成提取'):self.state.postprocessing.save('time-depth',dict(payload,conversion_confirmed=True))

    def test_direct_source_depth_is_preferred_per_point_over_conversion(self):
        path=self.source/self.name
        with path.open(encoding='utf-8-sig',newline='') as stream:rows=list(csv.DictReader(stream))
        rows[0].update(depth_method='direct_depth',depth_km='4.25')
        with path.open('w',encoding='utf-8-sig',newline='') as stream:
            writer=csv.DictWriter(stream,fieldnames=FIELDS);writer.writeheader();writer.writerows(rows)
        original=path.read_bytes();self.axis()
        _,_,_,rows=self.rows();self.assertEqual(rows[0]['depth_km'],'4.25');self.assertEqual(rows[0]['depth_method'],'direct_depth')
        self.assertTrue(all(not row['depth_km'] for row in rows[1:]))
        self.state.postprocessing.save('time-depth',dict(self.base,curve_csv='twt_s,velocity_m_s\n0,2000\n2,2000\n',conversion_confirmed=True))
        _,item,_,rows=self.rows()
        self.assertEqual(rows[0]['depth_km'],'4.25');self.assertEqual(rows[0]['depth_method'],'direct_depth')
        self.assertEqual([row['depth_method'] for row in rows[1:]],['TWT_converted','TWT_converted'])
        self.assertEqual(item['time_depth_summary']['converted_count'],2);self.assertEqual(item['time_depth_summary']['direct_depth_preferred_count'],1)
        self.assertEqual(path.read_bytes(),original)

    def test_moving_source_depth_point_requires_its_calibration_or_new_confirmation(self):
        path=self.source/self.name
        with path.open(encoding='utf-8-sig',newline='') as stream:rows=list(csv.DictReader(stream))
        rows[0].update(depth_method='direct_depth',depth_km='4.25')
        with path.open('w',encoding='utf-8-sig',newline='') as stream:
            writer=csv.DictWriter(stream,fieldnames=FIELDS);writer.writeheader();writer.writerows(rows)
        self.axis();nodes=[dict(node) for node in self.graph['nodes']];nodes[0]['pixel_y']=25
        self.state.postprocessing.save('review',dict(self.base,nodes=nodes,edges=[],pending=[]))
        rows=self.rows()[3];self.assertEqual(rows[0]['depth_km'],'');self.assertIn('geometry_changed_requires_depth_calibration',rows[0]['notes'])

    def test_direct_calibration_recomputes_moved_depth_and_disallows_conversion(self):
        path=self.source/'point_table_export.json';data=json.loads(path.read_text())
        data['spec'].update(depth_method='direct_depth',depth_km_per_px=.25,depth_zero_px=20)
        path.write_text(json.dumps(data));self.axis()
        nodes=[dict(node) for node in self.graph['nodes']];nodes[0]['pixel_y']=25
        self.state.postprocessing.save('review',dict(self.base,nodes=nodes,edges=[],pending=[]))
        rows=self.rows()[3];self.assertAlmostEqual(float(rows[0]['depth_km']),1.25);self.assertEqual(rows[0]['depth_method'],'direct_depth')
        with patch.object(VelocityCurve,'depth',side_effect=AssertionError('Direct source depth must not be converted')) as calculate:
            with self.assertRaisesRegex(ValueError,'原文直接深度'):
                self.state.postprocessing.save('time-depth',dict(self.base,curve_csv='twt_s,velocity_m_s\n0,2000\n2,2000\n',conversion_confirmed=True))
            calculate.assert_not_called()

    def test_confirmation_checks_velocity_coverage_only_for_missing_source_depth(self):
        path=self.source/self.name
        with path.open(encoding='utf-8-sig',newline='') as stream:rows=list(csv.DictReader(stream))
        rows[0].update(depth_method='direct_depth',depth_km='4.25')
        with path.open('w',encoding='utf-8-sig',newline='') as stream:
            writer=csv.DictWriter(stream,fieldnames=FIELDS);writer.writeheader();writer.writerows(rows)
        self.axis()
        with self.assertRaisesRegex(ValueError,'没有覆盖任何已提取点'):
            self.state.postprocessing.save('time-depth',dict(self.base,curve_csv='twt_s,velocity_m_s\n0,2000\n0.5,2000\n',conversion_confirmed=True))

if __name__=='__main__':unittest.main(verbosity=2)
