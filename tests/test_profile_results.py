"""Per-section storage, overlays and navigation scope; synthetic geometry only."""
from pathlib import Path
import csv,io,json,sys,tempfile,types,unittest,zipfile
from PIL import Image
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from services.state import State
from server.handler import Handler
from test_joint_export import FIELDS


class ProfileResultsTests(unittest.TestCase):
    def setUp(self):
        base=ROOT/'runtime/tests/profile_results';base.mkdir(parents=True,exist_ok=True)
        self.tmp=tempfile.TemporaryDirectory(dir=base);self.root=Path(self.tmp.name);self.state=State(self.root);self.out=self.root/'output';self.out.mkdir()
        self.job='profile_test';self.state.jobs[self.job]=dict(id=self.job,status='done',out=self.out)
        self.sections=[dict(id='section_01',name='Fig1 stage A',status='done',source_figure_id='Fig1',source_pdf_page=2),dict(id='section_02',name='Fig1 stage B',status='done',source_figure_id='Fig1',source_pdf_page=2),dict(id='section_03',name='Fig2 stage C',status='failed',reason='Synthetic thin region')]
        (self.out/'batch.json').write_text(json.dumps(dict(sections=self.sections)))
        self.before={}
        for i in range(1,4):
            d=self.out/f'section_{i:02d}';d.mkdir();Image.new('RGB',(80,40),'white').save(d/'input.png')
            (d/'job.json').write_text(json.dumps({'name':'Synthetic section '+str(i)}))
            if i==3:continue
            identity=dict(paper_id='Synthetic',figure_id='Fig1',profile_id='Line1',source_stage='stage'+str(i));name='Synthetic_Fig1_Line1_stage'+str(i)+'_uncertain_boundary_unscaled_pending_review.csv'
            (d/'point_table_export.json').write_text(json.dumps({'spec':{'filename':name,'identity':identity}}))
            with (d/name).open('w',encoding='utf-8-sig',newline='') as f:
                w=csv.DictWriter(f,fieldnames=FIELDS);w.writeheader();w.writerow(dict(paper_id='Synthetic',profile_id='Line1',point_id='p0001'))
            graph=dict(nodes=[dict(node_id='A',pixel_x=10,pixel_y=10,needs_review=False),dict(node_id='B',pixel_x=30,pixel_y=10,needs_review=True),dict(node_id='C',pixel_x=50,pixel_y=20,needs_review=False)],edges=[dict(from_node='A',to_node='B',accepted=True,status='validated')],pending=[dict(from_node='B',to_node='C',status='pending_review')])
            (d/'graph.json').write_text(json.dumps(graph));(d/'run_metadata.json').write_text(json.dumps(dict(unexplained_missing_trace_count=0)))
            for file in d.iterdir():self.before[file]=file.read_bytes()

    def tearDown(self):self.state.close();self.tmp.cleanup()

    def test_each_stage_has_own_record_and_missing_navigation(self):
        folder,m=self.state.profile_results.prepare(self.job);self.assertEqual(len(m['sections']),3)
        for s in m['sections']:
            d=folder/s['key'];self.assertTrue((d/'profile_record.json').is_file());self.assertTrue((d/'navigation/status.json').is_file());self.assertIsNone(s['navigation']);self.assertEqual(s['review_status'],'awaiting_visual_review')
        self.assertNotEqual(m['sections'][0]['storage_path'],m['sections'][1]['storage_path'])
        self.assertEqual(m['sections'][2]['reason'],'Synthetic thin region')
        self.assertTrue(all(f.read_bytes()==before for f,before in self.before.items()))
        targets=next(j['profiles'] for j in self.state.navigation.jobs(self.job)['jobs'] if j['id']==self.job)
        self.assertEqual([t['section_ids'] for t in targets],[['section_01'],['section_02']])

    def test_comparison_uses_same_source_pixels_and_all_nodes(self):
        folder,m=self.state.profile_results.prepare(self.job);s=m['sections'][0];d=folder/s['key']
        with Image.open(d/'original.png') as original,Image.open(d/'comparison.png') as pair,Image.open(d/'points_and_lines.png') as overlay:
            self.assertEqual(pair.size,(80,136));self.assertEqual(pair.crop((0,28,80,68)).tobytes(),original.tobytes());self.assertEqual(pair.crop((0,96,80,136)).tobytes(),overlay.tobytes())
            self.assertEqual(overlay.getpixel((20,10)),(0,183,212));self.assertEqual(overlay.getpixel((50,20)),(181,35,197))
            self.assertEqual(overlay.getpixel((40,15)),(223,40,40),'Pending link must be a continuous solid red candidate, including former dash gaps.')
        self.assertEqual(s['valid_point_count'],3);self.assertEqual(s['pending_connection_count'],1);self.assertEqual(s['review_point_count'],0);self.assertFalse(s['point_review_enabled'])
        self.assertEqual(s['line_continuity']['validated_component_count'],2);self.assertEqual(s['line_continuity']['display_component_count'],1)
        self.assertFalse(s['line_continuity']['all_connections_validated']);self.assertEqual(s['line_continuity']['added_sampling_points'],0)
        with (d/s['joint_table']).open(encoding='utf-8-sig') as f:self.assertEqual(len(next(csv.reader(f))),17)

    def test_download_contains_only_selected_section_and_preserves_failed_image(self):
        for key in ['section_01','section_03']:
            path=self.state.profile_results.download(self.job,key,'result.zip')
            with zipfile.ZipFile(path) as z:
                self.assertIsNone(z.testzip());self.assertFalse(any(n.startswith(key+'/') for n in z.namelist()))
                self.assertEqual(sum(n.endswith('/original.png') for n in z.namelist()),1)
                self.assertTrue(any(n.endswith('/导出目录.csv') for n in z.namelist()))
                if key=='section_01':self.assertIn('Synthetic_年份待核对/Line1/stage1/点表.csv',z.namelist())
        for key,name in [('../bad','graph.json'),('section_01','../manifest.json'),('section_01','../../private/model_api.json'),('section_50','original.png')]:
            with self.assertRaises(ValueError):self.state.profile_results.download(self.job,key,name)

    def route(self,path,token=True):
        h=object.__new__(Handler);h.server=types.SimpleNamespace(state=self.state,server_port=8893);h.path=path;h.headers={'Host':'127.0.0.1'}
        if token:h.headers['X-App-Token']=self.state.token
        seen={};h.reply=lambda value,status=200:seen.update(status=status,value=value);h.file=lambda p,download=False:seen.update(path=str(p),exists=p.is_file());h.do_GET();return seen

    def test_api_and_retired_page_routes(self):
        self.assertEqual(self.route('/api/profiles/'+self.job,False)['status'],403)
        result=self.route('/api/profiles/'+self.job)['value'];self.assertEqual(len(result['sections']),3)
        self.assertTrue(self.route(result['sections'][0]['urls']['original.png'],False)['exists'])
        self.assertEqual(self.route('/profile-results/profile_test/section_01/../manifest.json')['status'],404)
        self.assertTrue(self.route('/single?job='+self.job)['path'].endswith('profiles.html'))
        self.assertTrue(self.route('/single')['path'].endswith('batch.html'))
        self.assertTrue(self.route('/results/'+self.job+'/batch_review.html')['path'].endswith('profiles.html'))

    def test_cache_refreshes_after_geometry_changes(self):
        before,_=self.state.profile_results.prepare(self.job);g=self.out/'section_01/graph.json';value=json.loads(g.read_text());value['nodes'].append(dict(node_id='D',pixel_x=70,pixel_y=30));g.write_text(json.dumps(value))
        after,m=self.state.profile_results.prepare(self.job);self.assertNotEqual(before,after);self.assertEqual(m['sections'][0]['valid_point_count'],4)
        self.assertTrue(before.is_dir())

    def test_missing_edges_are_reported_without_forced_joining(self):
        from services.line_continuity import audit
        g=dict(nodes=[dict(node_id='a'),dict(node_id='b')],edges=[],pending=[])
        result=audit(g);self.assertEqual(result['display_component_count'],2);self.assertFalse(result['display_connected']);self.assertEqual(result['added_connections'],0)

    def test_recovered_links_match_exported_tables_overlay_and_audit(self):
        import test_boundary_connections as fixtures
        graph,assets,sources=fixtures.ConnectionTests().fixture();source=self.out/'section_01'
        for name,array in zip(('source_preview.png','sediment_region_mask.png','adaptive_visible_fill.png'),assets):
            Image.fromarray(array if array.ndim==3 else array.astype('uint8')*255).save(source/name)
        (source/'auto_centerline_candidates.json').write_text(json.dumps(dict(boundaries=sources)))
        (source/'graph.json').write_text(json.dumps(graph));before=(source/'graph.json').read_bytes()
        original_links='from_node,to_node,status\nraw,old,diagnostic\n';(source/'connections.csv').write_text(original_links)
        folder,manifest=self.state.profile_results.prepare(self.job);target=folder/'section_01';current=json.loads((target/'graph.json').read_text())
        self.assertEqual(manifest['sections'][0]['connection_repair']['repaired_count'],17)
        with (target/'connections.csv').open(encoding='utf-8-sig') as f:links=list(csv.DictReader(f))
        self.assertEqual({(e['from_node'],e['to_node']) for e in links},{(e['from_node'],e['to_node']) for e in current['edges']})
        self.assertEqual((target/'extraction_originals/connections.csv').read_text(),original_links)
        self.assertEqual((source/'graph.json').read_bytes(),before);self.assertEqual((source/'connections.csv').read_text(),original_links)
        self.assertEqual(json.loads((target/'connection_repair_audit.json').read_text())['repaired_count'],17)
        self.assertEqual((target/'bottom_overlay.png').read_bytes(),(target/'points_and_lines.png').read_bytes())
        with (target/'unresolved_connections.csv').open(encoding='utf-8-sig') as f:self.assertEqual(list(csv.DictReader(f)),[])

    def test_confirmed_red_display_bridge_stays_cyan_after_save_reload_and_export(self):
        from services.postprocessing import PostprocessingService
        source=self.out/'section_01';graph=json.loads((source/'graph.json').read_text())
        graph['display_bridges']=[dict(from_node='C',to_node='B',display_only=True),dict(from_node='A',to_node='C',display_only=True)]
        (source/'graph.json').write_text(json.dumps(graph));original=(source/'graph.json').read_bytes()
        self.state.postprocessing.save('review',dict(job_id=self.job,section_key='section_01',confirmed=True,
            nodes=graph['nodes'],edges=[*graph['edges'],dict(from_node='B',to_node='C',status='manual_confirmed')],pending=[],evidence='Synthetic source-checked B-C contact'))
        fresh=PostprocessingService(self.state);effective=fresh.effective_graph(self.state.jobs[self.job],source)
        self.assertEqual(effective['display_bridges'],[graph['display_bridges'][1]],'only the explicitly confirmed pair loses its red bridge')
        folder,manifest=self.state.profile_results.prepare(self.job);saved=json.loads((folder/'section_01/graph.json').read_text())
        self.assertEqual(saved['display_bridges'],[graph['display_bridges'][1]])
        with Image.open(folder/'section_01/points_and_lines.png') as overlay:self.assertEqual(overlay.getpixel((40,15)),(0,183,212))
        self.assertTrue(any(e['from_node']=='B' and e['to_node']=='C' and e['status']=='manual_confirmed' for e in saved['edges']))
        self.assertEqual(self.state.profile_results.prepare(self.job)[0],folder)
        self.assertEqual((source/'graph.json').read_bytes(),original)

    def test_saved_review_geometry_replaces_generated_overlay_not_source_graph(self):
        source=self.out/'section_01';original=(source/'graph.json').read_bytes();graph=json.loads(original);graph['nodes'][1].update(pixel_y=15,manual_modified=True,needs_review=False,review_reasons=[])
        self.state.postprocessing.save('review',dict(job_id=self.job,section_key='section_01',confirmed=True,nodes=graph['nodes'],edges=[dict(from_node='A',to_node='B',status='manual_confirmed'),dict(from_node='B',to_node='C',status='manual_confirmed')],pending=[],evidence='Synthetic reviewed geometry'))
        folder,manifest=self.state.profile_results.prepare(self.job);item=manifest['sections'][0];saved=json.loads((folder/'section_01/graph.json').read_text())
        self.assertEqual(saved['nodes'][1]['pixel_y'],15);self.assertEqual(item['pending_connection_count'],0);self.assertEqual(item['review_point_count'],0);self.assertEqual(item['review_status'],'user_reviewed_geometry');self.assertTrue(item['line_continuity']['all_connections_validated']);self.assertEqual((source/'graph.json').read_bytes(),original)

if __name__=='__main__':unittest.main()
