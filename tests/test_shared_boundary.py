"""Pinchouts with shared visible traces, missing ink, and existing-job repair."""
from pathlib import Path
import copy,csv,json,subprocess,sys,tempfile,unittest
from PIL import Image,ImageDraw
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from services.adaptive_preparation import prepare
from services.results import read_json
from services.shared_boundary import reviewed,RELATION
import test_time_depth as fixtures


class SharedExtractionTests(unittest.TestCase):
    def setUp(self):
        folder=ROOT/'runtime/tests/shared_boundary';folder.mkdir(parents=True,exist_ok=True)
        self.tmp=tempfile.TemporaryDirectory(dir=folder);self.folder=Path(self.tmp.name)
    def tearDown(self):self.tmp.cleanup()
    def make_job(self,kind='shared'):
        image=Image.new('RGB',(320,180),'white');d=ImageDraw.Draw(image);frame=[5,5,314,174]
        d.rectangle(frame,outline=(170,170,170))
        left=[(6,60),(110,60),(85,80),(6,105)];right=[(200,60),(313,60),(313,105),(225,80)]
        if kind=='untapered':left=[(6,60),(110,60),(110,105),(6,105)];right=[(200,60),(313,60),(313,105),(200,105)]
        for polygon in (left,right):d.polygon(polygon,fill=(205,205,205));d.line(polygon+[polygon[0]],fill=(30,30,30),width=1)
        d.line((6,60,313,60),fill=(30,30,30),width=1)
        # A distant top-like line and cross-pattern are never shared candidates.
        d.line((120,125,195,125),fill=(30,30,30),width=1)
        for x in range(125,195,12):d.line((x-2,145,x+2,145),fill='black');d.line((x,143,x,147),fill='black')
        if kind=='erased':d.rectangle((148,57,156,63),fill='white')
        path=self.folder/'source.png';image.save(path);out=self.folder/'out';out.mkdir()
        config=dict(mode='auto-raster',image=str(path),out=str(out),frame_px=frame,roi_px=frame,step_px=1,
            calibration=dict(scale_bar_px=[10,110],scale_bar_km=10,x_origin_px=5,depth_ticks=[[10,0],[110,1]]),
            export_metadata=dict(paper_id='Synthetic',figure_id='Fig1',profile_id='L1',source_stage='test',horizon_type='uncertain_boundary',source_type='restored_section'))
        job=self.folder/'job.json';job.write_text(json.dumps(config));return config,job,out
    def test_visible_zero_thickness_interval_is_sampled_and_exported_at_its_true_depth(self):
        config,job,out=self.make_job();result=subprocess.run([sys.executable,'-X','utf8','-B',str(ROOT/'src/services/adaptive_runner.py'),'--job',str(job)],capture_output=True,text=True,encoding='utf-8',timeout=60)
        self.assertEqual(result.returncode,0,result.stderr[-3000:]);graph=read_json(out/'graph.json')
        shared=[n for n in graph['nodes'] if n.get('boundary_relation')==RELATION]
        self.assertGreater(len(shared),70);middle=[n for n in shared if 120<n['pixel_x']<190]
        self.assertGreater(len(middle),60);self.assertLess(max(abs(n['pixel_y']-60) for n in middle),1.5)
        self.assertFalse(any(n['pixel_y']>115 for n in shared));self.assertTrue(all(not n['position_needs_review'] and n['position_status']=='manual_editable' for n in middle))
        self.assertLessEqual(sum(n.get('review_marker',False) for n in middle),2)
        shared_ids={n['node_id'] for n in middle};linked={e[k] for e in graph['edges'] for k in ('from_node','to_node')}
        self.assertTrue(shared_ids<=linked)
        table=out/read_json(out/'point_table_export.json')['spec']['filename']
        with table.open(encoding='utf-8-sig') as f:reader=csv.DictReader(f);rows=list(reader)
        self.assertEqual(len(reader.fieldnames),17);self.assertEqual(len(rows),len(graph['nodes']))
        exported=[r for r in rows if 'boundary_relation=top_bottom_coincident' in r['notes'] and 11.5<float(r['chainage_km'])<18.5]
        # The shared contact is at y=60; the plot begins at y=5 and spans 100 px/km.
        self.assertGreater(len(exported),60);self.assertTrue(all(abs(float(r['depth_km'])-.55)<.02 for r in exported))
        self.assertTrue(all('重合不代表深度为0' in r['notes'] for r in exported));self.assertTrue((out/'bottom_overlay.png').is_file())
        with (out/'trace_summary.csv').open(encoding='utf-8-sig') as f:traces=list(csv.DictReader(f))
        self.assertTrue(all(int(r['valid_intersection_count'])>0 for r in traces if 120<float(r['pixel_x'])<190))
        with (out/'all_intersections.csv').open(encoding='utf-8-sig') as f:intersections=list(csv.DictReader(f))
        self.assertTrue({n['node_id'] for n in middle}<={r['node_id'] for r in intersections})
    def test_missing_stroke_is_not_filled_by_a_straight_bridge(self):
        config,job,out=self.make_job('erased');prepared=prepare(config,self.folder,out)
        self.assertEqual(prepared['auto_report']['shared_boundary_routes'],[])
    def test_ordinary_top_above_a_thick_cut_gap_is_not_a_shared_bottom(self):
        config,job,out=self.make_job('untapered');prepared=prepare(config,self.folder,out)
        self.assertEqual(prepared['auto_report']['shared_boundary_routes'],[])


class SharedRepairTests(unittest.TestCase):
    def setUp(self):
        self.fixture=fixtures.PostprocessingTests();self.fixture.setUp();self.f=self.fixture
        self.source=self.f.source;self.state=self.f.state;self.job=self.state.jobs[self.f.f.jid]
        Image.new('RGB',(320,180),'white').save(self.source/'source_preview.png')
        p=self.source/'point_table_export.json';data=read_json(p);data['spec'].update(x_type='chainage_km',x_left_px=10,x_km_per_px=.1,depth_zero_px=10,depth_km_per_px=.01,depth_method='direct_depth');p.write_text(json.dumps(data))
        self.original=(self.source/'graph.json').read_bytes();self.raw=(self.source/self.f.name).read_bytes()
        self.route=dict(points_px=[[110,60],[150,65],[200,60]],evidence='Synthetic: basal horizon and upper boundary visibly merge along this trace.')
    def tearDown(self):self.fixture.tearDown()
    def save(self,routes):return self.state.postprocessing.save('shared-boundary',dict(self.f.base,routes=routes))
    def test_existing_job_can_add_shared_points_without_zeroing_depth_or_changing_columns(self):
        value=self.save([self.route]);self.assertEqual(value['shared_boundary_summary']['segment_count'],1)
        self.assertGreater(len(value['choices']),80);self.state.postprocessing.save('axis',dict(self.f.base,type='distance'))
        folder,item,fields,rows=self.f.rows();added=[r for r in rows if 'boundary_relation=top_bottom_coincident' in r['notes']]
        self.assertEqual(len(fields),17);self.assertGreater(len(added),80)
        self.assertTrue(all(.499<=float(r['depth_km'])<=.551 for r in added));self.assertTrue(all(r['longitude_deg_e']=='' for r in added))
        self.assertTrue(all(r['depth_method']=='direct_depth' for r in added));self.assertEqual(len({r['point_id'] for r in rows}),len(rows))
        self.assertTrue((folder/'section_01/shared_boundary_audit.json').is_file())
        graph=self.state.postprocessing.effective_graph(self.job,self.source)
        self.assertEqual(len(graph['nodes']),len(rows));self.assertTrue(any(e['connection_kind']=='shared_boundary_trace' for e in graph['edges']))
        self.assertEqual((self.source/'graph.json').read_bytes(),self.original);self.assertEqual((self.source/self.f.name).read_bytes(),self.raw)
        _,profiles=self.state.profile_results.prepare(self.f.f.jid);section=next(s for s in profiles['sections'] if s['key']=='section_01')
        self.assertEqual(section['valid_point_count'],len(rows));self.assertEqual(section['shared_boundary_summary']['segment_count'],1)
    def test_review_replace_and_clear_do_not_restore_old_shared_nodes_or_connections(self):
        self.save([self.route]);graph=self.state.postprocessing.effective_graph(self.job,self.source)
        self.state.postprocessing.save('review',dict(self.f.base,nodes=graph['nodes'],edges=graph['edges'],pending=graph['pending']))
        saved=self.state.postprocessing.effective_graph(self.job,self.source)
        self.assertTrue(all(e.get('boundary_relation')==RELATION for e in saved['edges'] if e.get('connection_kind')=='shared_boundary_trace'))
        self.save([dict(self.route,points_px=[[110,70],[200,70]])]);graph=self.state.postprocessing.effective_graph(self.job,self.source)
        self.assertTrue(all(n['pixel_y']==70 for n in graph['nodes'] if n['node_id'].startswith('SH_manual_')))
        self.assertTrue(any(e.get('connection_kind')=='shared_boundary_trace' for e in graph['edges']))
        self.save([]);graph=self.state.postprocessing.effective_graph(self.job,self.source)
        self.assertEqual(len(graph['nodes']),3);self.assertFalse(graph['edges']);self.assertEqual(len(self.f.rows()[3]),3)
    def test_shared_rows_use_twt_and_wait_for_velocity_instead_of_fake_zero_depth(self):
        path=self.source/'point_table_export.json';data=read_json(path)
        for key in ('depth_km_per_px','depth_zero_px','depth_method'):data['spec'].pop(key,None)
        path.write_text(json.dumps(data))
        self.save([self.route]);self.f.axis('y')
        _,_,_,rows=self.f.rows();added=[r for r in rows if 'boundary_relation=top_bottom_coincident' in r['notes']]
        self.assertGreater(len(added),80);self.assertTrue(all(r['twt_ms'] and r['depth_km']=='' and r['depth_method']=='' for r in added))
    def test_shared_rows_keep_direct_source_depth_when_time_axis_is_also_present(self):
        self.save([self.route]);self.f.axis('y')
        _,_,_,rows=self.f.rows();added=[row for row in rows if 'boundary_relation=top_bottom_coincident' in row['notes']]
        self.assertGreater(len(added),80)
        self.assertTrue(all(row['twt_ms'] and row['depth_method']=='direct_depth' and .499<=float(row['depth_km'])<=.551 for row in added))
    def test_invalid_unreviewed_outside_or_unexplained_traces_do_not_save(self):
        for route in [dict(self.route,evidence=''),dict(self.route,points_px=[[0,0],[320,20]]),dict(self.route,points_px=[[1,1],[1,1]]),dict(self.route,points_px=[[1,1],[True,2]]),dict(self.route,points_px=[[1,1],[float('nan'),2]])]:
            with self.assertRaises(ValueError):self.save([route])
        with self.assertRaises(ValueError):self.state.postprocessing.save('shared-boundary',dict(self.f.base,routes=[self.route],confirmed=False))
        self.assertEqual(self.state.postprocessing.settings(self.job,self.source),{})

if __name__=='__main__':unittest.main()
