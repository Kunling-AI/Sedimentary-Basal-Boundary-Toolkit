"""Thin observations and actual frame ink: source geometry, not mirror tests."""
from pathlib import Path
import collections,csv,json,subprocess,sys,tempfile,unittest
from PIL import Image,ImageDraw
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from services.adaptive_preparation import prepare,REVISION,CUKUR_PDF_SHA256

class AdaptiveTests(unittest.TestCase):
    def setUp(self):
        base=ROOT/'runtime/tests/adaptive';base.mkdir(parents=True,exist_ok=True);self.tmp=tempfile.TemporaryDirectory(dir=base);self.folder=Path(self.tmp.name)
    def tearDown(self):self.tmp.cleanup()
    def job(self,kind='thin',color=(90,160,220)):
        im=Image.new('RGB',(260,190),(251,249,245));d=ImageDraw.Draw(im);frame=[5,5,254,184];d.rectangle(frame,outline=(170,170,170),width=1)
        if kind in ('thin','thin_open_frame'):
            d.rectangle((6,6,253,10),fill=color);d.line((6,10,253,10),fill=(35,35,35),width=1);d.line((110,6,113,65),fill=(210,25,60),width=2)
            if kind=='thin_open_frame':
                d.line((5,184,254,184),fill=(251,249,245));d.line((5,5,254,5),fill=(35,35,35));d.line((5,6,5,184),fill=(150,150,150));d.line((254,6,254,184),fill=(150,150,150))
        elif kind=='thick_crossed':
            d.rectangle((6,6,253,89),fill=color);d.line((6,90,253,90),fill=(25,25,25),width=1)
            d.line((120,40,120,160),fill=(225,25,35),width=2)
        elif kind=='stacked_dim':
            d.rectangle((6,6,253,19),fill=(245,250,175));d.line((6,20,253,20),fill=(110,220,10))
            d.rectangle((6,21,129,22),fill=(0,4,130));d.rectangle((130,21,253,29),fill=(0,0,245));d.line([(6,23),(129,23),(130,30),(253,30)],fill=(30,30,30),width=1)
        elif kind=='steep':
            pts=[(6,6),(253,6),(253,20),(250,60),(6,60)];d.polygon(pts,fill=color);d.line([(253,20),(250,60),(6,60)],fill=(35,35,35),width=1)
        elif kind=='reverse':
            pts=[(6,6),(253,6),(253,18),(130,18),(130,32),(6,32)];d.polygon(pts,fill=color);d.line([(6,32),(130,32),(130,18),(253,18)],fill=(35,35,35),width=1)
        elif kind=='cukur_faults':
            bottom=[(6,74),(98,74),(98,116),(130,116),(132,74),(253,74)]
            d.polygon([(6,6),(253,6),*reversed(bottom)],fill=(209,209,209));d.line(bottom,fill=(25,25,25),width=2)
            d.rectangle((6,6,253,32),fill=(94,94,94));d.line((6,33,253,33),fill=(20,20,20),width=2)
            for x in (40,64,175,205):d.line((x-12,6,x+12,153),fill=(0,0,0),width=3)
            for y in range(130,178,16):
                for x in range(18,250,18):d.line((x-3,y,x+3,y),fill=(25,25,25));d.line((x,y-3,x,y+3),fill=(25,25,25))
            d.rectangle((183,47,219,63),fill='white',outline=(0,0,0),width=1);d.text((187,49),'MB2',fill='black')
            # The anti-aliased flank of a fault shares gray fill values. It
            # still has no broad material interior in the basement.
            d.line((54,90,59,146),fill=(209,209,209),width=1)
        elif kind in ('cukur_pattern','cukur_legend'):
            bottom=[(6,88),(80,78),(150,102),(220,84),(253,96)]
            d.polygon([(6,6),(253,6),*reversed(bottom)],fill=(209,209,209));d.line(bottom,fill=(25,25,25),width=2)
            d.line((6,42,253,42),fill=(20,20,20),width=2)
            for y in range(112,178,16):
                for x in range(18,250,18):d.line((x-3,y,x+3,y),fill=(45,45,45));d.line((x,y-3,x,y+3),fill=(45,45,45))
            d.text((18,140),'B',fill=(0,0,0));d.rectangle((180,55,215,73),outline=(0,0,0),width=2);d.text((184,58),'MB1',fill=(0,0,0))
            if kind=='cukur_legend':
                d.rectangle((128,112,225,184),fill=(250,250,250),outline=(130,130,130),width=2)
                d.rectangle((132,120,160,140),fill=(140,140,140),outline=(40,40,40),width=1);d.text((165,121),'Legend',fill=(20,20,20))
        image=self.folder/'source.png';im.save(image);out=self.folder/'results';out.mkdir();job=dict(mode='auto-raster',image=str(image),out=str(out),roi_px=frame,frame_px=frame,coordinate_units='pixel',step_px=1,
            export_metadata=dict(paper_id='Synthetic',figure_id='Fig1',profile_id='L1',source_stage='test',source_type='restored_section',horizon_type='uncertain_boundary'))
        if kind in ('cukur_pattern','cukur_legend','cukur_faults'):
            job['image_provenance']={'source_pdf_sha256':CUKUR_PDF_SHA256,'source_figure_id':'Fig19'}
            if kind=='cukur_legend':job['export_metadata']['source_stage']='present'
        path=self.folder/'job.json';path.write_text(json.dumps(job));return job,path,out
    def run_engine(self,kind='thin',color=(90,160,220)):
        config,path,out=self.job(kind,color);before=Path(config['image']).read_bytes();r=subprocess.run([sys.executable,'-X','utf8','-B',str(ROOT/'src/services/adaptive_runner.py'),'--job',str(path)],capture_output=True,text=True,encoding='utf-8',timeout=60)
        self.assertEqual(r.returncode,0,r.stderr[-2000:]);self.assertEqual(Path(config['image']).read_bytes(),before)
        return json.loads((out/'graph.json').read_text('utf-8')),out
    def test_thin_bed_stays_on_observed_bottom_not_fault_tail(self):
        graph,out=self.run_engine();nodes=graph['nodes'];chosen=[p for p in nodes if 20<p['pixel_x']<90 or 140<p['pixel_x']<240]
        self.assertGreater(len(chosen),100);self.assertLess(max(abs(p['pixel_y']-10) for p in chosen),1.1)
        self.assertLess(max(p['pixel_y'] for p in nodes),15);self.assertEqual(graph['automatic_preparation']['revision'],REVISION)
        self.assertTrue(graph['automatic_preparation']['low_coverage_thin_candidate']);self.assertGreater(graph['thin_layer_audit']['guarded_point_count'],0)
        for row in graph['automatic_preparation']['thin_layer_budgets']:
            if row['thin_layer']:self.assertLessEqual(row['maximum_fault_shift_px'],1.)
        files=list(out.glob('Synthetic_*.csv'));self.assertEqual(len(files),1)
        with files[0].open(encoding='utf-8-sig') as f:reader=csv.DictReader(f);self.assertEqual(len(reader.fieldnames),17);self.assertEqual(len(list(reader)),len(nodes))
    def test_two_sides_are_audited_and_gray_frame_is_not_depth_trace(self):
        graph,out=self.run_engine();audit=json.loads((out/'edge_audit.json').read_text('utf-8'));self.assertEqual(set(audit['sides']),{'left','right'})
        for side in audit['sides'].values():self.assertGreater(side['examined_point_count'],0)
        self.assertTrue(any(a['axis']=='v' for a in graph['automatic_preparation']['frame_strokes']['adaptive_strokes']))
        self.assertFalse(any(p['pixel_y']>20 and (p['pixel_x']<11 or p['pixel_x']>248) for p in graph['nodes']))
        self.assertTrue((out/'edge_point_audit.csv').is_file())
    def test_true_steep_edge_interface_remains(self):
        graph,out=self.run_engine('steep');nodes=[p for p in graph['nodes'] if p['pixel_x']>249 and 20<p['pixel_y']<60]
        self.assertGreaterEqual(len(nodes),2);self.assertGreater(max(p['pixel_y'] for p in nodes)-min(p['pixel_y'] for p in nodes),10)
        self.assertTrue(all(abs(40*(p['pixel_x']-253)+3*(p['pixel_y']-20))/(1609**.5)<1.3 for p in nodes));self.assertLess(max(p['pixel_y'] for p in graph['nodes']),63)
    def test_reverse_step_keeps_multiple_hits_at_same_trace(self):
        graph,out=self.run_engine('reverse');rows=collections.defaultdict(list)
        for n in graph['nodes']:rows[round(n['pixel_x'],6)].append(n['pixel_y'])
        self.assertTrue(any(max(ys)-min(ys)>5 for ys in rows.values() if len(ys)>1))
    def test_alternate_sediment_color_uses_same_geometry(self):
        graph,out=self.run_engine(color=(140,105,65));nodes=[p for p in graph['nodes'] if 20<p['pixel_x']<90]
        self.assertGreater(len(nodes),30);self.assertLess(max(abs(p['pixel_y']-10) for p in nodes),1.1)
    def test_open_gray_sides_and_black_top_do_not_make_false_vertical_points(self):
        graph,out=self.run_engine('thin_open_frame');self.assertFalse(any(n['pixel_y']>16 and (n['pixel_x']<12 or n['pixel_x']>247) for n in graph['nodes']))
        self.assertTrue(any(a['axis']=='v' for a in graph['automatic_preparation']['frame_strokes']['adaptive_strokes']))

    def test_dim_thin_lower_unit_does_not_jump_to_upper_layer(self):
        graph,out=self.run_engine('stacked_dim');points=[n for n in graph['nodes'] if 15<n['pixel_x']<105]
        self.assertGreater(len(points),50);self.assertLess(max(abs(n['pixel_y']-23) for n in points),1.1)
        self.assertTrue(all(a['shift_px']<=a['maximum_shift_px']+.000001<=.750001 for a in json.loads((out/'thin_stroke_anchor_audit.json').read_text('utf-8'))))

    def test_gray_bed_same_color_as_frame_is_not_deleted_by_color(self):
        graph,out=self.run_engine(color=(170,170,170));points=[n for n in graph['nodes'] if 20<n['pixel_x']<90]
        self.assertGreater(len(points),40);self.assertLess(max(abs(n['pixel_y']-10) for n in points),1.1)

    def test_bare_frame_does_not_become_sediment(self):
        config,path,out=self.job();im=Image.new('RGB',(260,190),(251,249,245));ImageDraw.Draw(im).rectangle((5,5,254,184),outline=(170,170,170));im.save(config['image'])
        with self.assertRaises(ValueError):prepare(config,self.folder,out)
        self.assertTrue((out/'thin_layer_preparation.json').is_file())

    def test_extraction_keeps_geometry_without_automatic_point_alerts(self):
        graph,out=self.run_engine('thick_crossed',color=(106,107,111))
        summary=graph['review_confidence_summary'];self.assertFalse(summary['automatic_point_review']);self.assertEqual(summary['position_review_count'],0);self.assertTrue(all(not n['position_review_marker'] for n in graph['nodes']))
        self.assertTrue(all('position_needs_review' in n and 'connection_needs_review' in n for n in graph['nodes']))
        center=[n for n in graph['nodes'] if abs(n['pixel_x']-120)<3]
        self.assertTrue(all(not n['position_needs_review'] for n in center))

    def test_known_cukur_pattern_keeps_only_gray_sediment_basement_contact(self):
        graph,out=self.run_engine('cukur_pattern');nodes=graph['nodes'];report=graph['automatic_preparation']
        self.assertTrue(report['known_semantic_adapter']['applied']);self.assertIn('plus-pattern',report['known_semantic_adapter']['paper_rule'])
        self.assertGreater(len(nodes),120);self.assertFalse(any(n['pixel_y']>120 for n in nodes),'Pattern and B label must not become bottom points')
        self.assertFalse(any(abs(n['pixel_y']-42)<4 for n in nodes),'Internal sediment boundary must not become the basal contact')
        self.assertFalse(any(abs(n['pixel_x']-20)<12 and n['pixel_y']>132 for n in nodes))
        self.assertFalse(any(abs(a['pixel_x']-b['pixel_x'])>10 for a,b in [(next(x for x in nodes if x['node_id']==e['from_node']),next(x for x in nodes if x['node_id']==e['to_node'])) for e in graph['edges']]))
        self.assertIn('review_regions',graph);self.assertLessEqual(sum(n.get('review_marker',False) for n in nodes),len(graph['review_regions']))
        self.assertTrue(all(e.get('display_only') for e in graph.get('display_bridges',[])))

    def test_known_cukur_bottom_legend_is_not_exported_as_basement(self):
        graph,out=self.run_engine('cukur_legend');nodes=graph['nodes'];report=graph['automatic_preparation']
        self.assertGreater(report['bottom_legend_filter']['box_count'],0)
        self.assertGreater(len([n for n in nodes if n['pixel_x']<120]),60)
        self.assertFalse(any(n['pixel_x']>=124 and n['pixel_y']>=108 for n in nodes))
        self.assertFalse(any(n['pixel_y']>120 for n in nodes),'Legend border and basement pattern must not become bottom points')

    def test_connected_black_fault_tails_and_gray_antialias_are_not_sediment(self):
        graph,out=self.run_engine('cukur_faults');nodes=graph['nodes'];report=graph['automatic_preparation']
        normal=[n for n in nodes if 15<n['pixel_x']<90 or 145<n['pixel_x']<242]
        self.assertGreater(len(normal),100)
        self.assertTrue(all(abs(n['pixel_y']-74)<2.5 for n in normal),[(n['pixel_x'],n['pixel_y']) for n in normal if abs(n['pixel_y']-74)>=2.5][:10])
        self.assertFalse(any(n['pixel_y']>120 for n in nodes),'A black tail or hatch was exported below the material contact')
        audit=report['known_semantic_adapter']['material_contact_reconstruction']
        self.assertGreater(audit['rejected_attached_ink_pixel_count'],50)
        self.assertFalse(report['vertical_fault_filter']['applied'])

    def test_material_supported_vertical_throw_remains_a_bottom_boundary(self):
        graph,out=self.run_engine('cukur_faults')
        wall=[n for n in graph['nodes'] if abs(n['pixel_x']-98)<2.5 and 80<n['pixel_y']<110]
        self.assertGreater(len(wall),8,'A real gray/white vertical contact was deleted by its angle')
        self.assertGreater(max(n['pixel_y'] for n in wall)-min(n['pixel_y'] for n in wall),20)

if __name__=='__main__':unittest.main()
