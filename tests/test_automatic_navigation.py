"""Automatic origin evidence and extraction lifecycle; all coordinates are synthetic."""
from pathlib import Path
import copy,csv,hashlib,json,sys,tempfile,unittest
from unittest.mock import patch
from PIL import Image
from reportlab.pdfgen.canvas import Canvas
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from navigation.regional_estimate import regional_sketch_route,PDF_SHA,QUALITY,METHOD,VERSION,LEGACY_VERSION
from navigation.automatic import angles,line_ids,explicit_route,vector_map,verified_raster_route,ALGORITHM
from services.joint_export import matched_record
from services.state import State
from test_joint_export import FIELDS


def line(text):return dict(text=text,bbox=[10,10,500,30])


def word(text,x,y):return dict(text=text,x0=x-3,x1=x+3,top=y-3,bottom=y+3)


def map_page():
    words=[word(str(v)+'E',x,550) for x,v in [(100,120),(300,121),(500,122)]]+[word(str(v)+'N',50,y) for y,v in [(100,32),(300,31),(500,30)]]+[word('L1',300,180)]
    return dict(page=2,width=600,height=600,text='Location map L1 WGS84',words=words,paths=[[(150,250),(300,180),(450,250)]])


class EvidenceTests(unittest.TestCase):
    def test_regional_estimate_is_reproducible_scoped_and_never_claims_precise_controls(self):
        item=regional_sketch_route(PDF_SHA,'Fig9','Fig9')
        self.assertEqual(item['method'],METHOD);self.assertEqual(item['coordinate_quality'],QUALITY)
        self.assertEqual(item['estimated_registration_error_m'],50000);self.assertIsNone(item['point_interpolation'])
        self.assertEqual([p['point_role'] for p in item['route_points']],['start','end'])
        self.assertAlmostEqual(item['route_points'][0]['longitude_deg_e'],124.955603,places=6)
        self.assertAlmostEqual(item['route_points'][1]['latitude_deg_n'],29.462555,places=6)
        self.assertNotEqual(item['route_points'][0]['longitude_deg_e'],124.96)
        self.assertEqual(item['evidence']['minimum_output_decimal_places'],3)
        evidence=item['evidence'];self.assertEqual(evidence['independent_anchor_count'],1)
        self.assertIsNone(evidence['absolute_position_accuracy_m']);self.assertEqual(evidence['model'],VERSION)
        self.assertAlmostEqual(evidence['sketch_length_km'],142.8,delta=1)
        for args in [('0'*64,'Fig9','Fig9'),(PDF_SHA,'Fig4','Fig9'),(PDF_SHA,'Fig9','Fig4')]:
            self.assertIsNone(regional_sketch_route(*args))

    def test_parse_dms_hemisphere_and_real_line_names(self):
        pair=angles('Line L1 start 120°30\'W 30°15\'S WGS84')
        self.assertEqual([a['value'] for a in pair],[-120.5,-30.25]);self.assertFalse(angles('-120E -30N'));self.assertFalse(angles('120°99\'E'))
        self.assertEqual(line_ids('The balanced cross section of line 86w206.'),['86w206']);self.assertEqual(line_ids('X4 测线 seismic line X4'),['X4'])

    def test_explicit_starts_require_unique_line_modern_role_and_datum(self):
        pages=[dict(page=1,lines=[line('Line L1 start 0E 0N WGS84'),line('Line L11 start 120E 30N WGS84')])]
        item,_=explicit_route(pages,'L1');self.assertEqual(item['route_points'][0]['longitude_deg_e'],0)
        for value in ['Line L1 start 120E 30N','Line L1 start 120E 30N CGCS2000 WGS84','Line L1 not start 120E 30N WGS84','Study region Line L1 approx start 120E 30N WGS84']:
            self.assertIsNone(explicit_route([dict(page=1,lines=[line(value)])],'L1')[0])
        pages[0]['lines'].append(line('Line L1 start 1E 1N WGS84'));self.assertIsNone(explicit_route(pages,'L1')[0])

    def test_turn_order_is_preserved_and_ambiguous_order_blocks_route(self):
        lines=[line('Line L1 start 120E 30N WGS84'),line('Line L1 turn 2 120.2E 30.2N WGS84'),line('Line L1 end 121E 31N WGS84'),line('Line L1 turn 1 120.1E 30.1N WGS84')]
        item,_=explicit_route([dict(page=1,lines=lines)],'L1');self.assertEqual([r['point_role'] for r in item['route_points']],['start','turn','turn','end'])
        self.assertEqual([r['longitude_deg_e'] for r in item['route_points']],[120,120.1,120.2,121])
        lines.pop();self.assertIsNone(explicit_route([dict(page=1,lines=lines)],'L1')[0])

    def test_vector_map_needs_unique_label_path_graticule_and_direction(self):
        page=map_page();direction=dict(left='W',right='E');item,issues=vector_map(page,'L1',direction)
        self.assertIsNotNone(item,issues);self.assertEqual([p['point_role'] for p in item['route_points']],['start','turn','end']);self.assertLess(item['route_points'][0]['longitude_deg_e'],item['route_points'][-1]['longitude_deg_e'])
        reverse,_=vector_map(page,'L1',dict(left='E',right='W'));self.assertGreater(reverse['route_points'][0]['longitude_deg_e'],reverse['route_points'][-1]['longitude_deg_e'])
        self.assertIsNone(vector_map(page,'L1',None)[0]);page['paths']*=2;self.assertIsNone(vector_map(page,'L1',direction)[0]);page=map_page();page['text']='Location map';self.assertIsNone(vector_map(page,'L1',direction)[0])

    def test_verified_cukur_raster_routes_are_exact_pdf_scoped_and_matchable(self):
        sha='c760621338f15a97fd126063eb697c6be2c5c41028f8ecd921b43db0740d61fc';item=verified_raster_route(sha,'Line 2')
        self.assertEqual(item['method'],'published_exact_raster_graticule_line');self.assertEqual(item['point_interpolation'],'linear_chainage');self.assertEqual(len(item['route_points']),2)
        self.assertAlmostEqual(item['route_points'][0]['longitude_deg_e'],124.08);self.assertAlmostEqual(item['route_points'][1]['latitude_deg_n'],31.18)
        self.assertIsNone(verified_raster_route('0'*64,'Line 2'))
        record=dict(job_id='job',paper_id='Cukur2011',profile_id='Line 2',review_status='automatic_published_evidence',automatic_evidence_validated=True,
            automatic_algorithm=ALGORITHM,datum=item['datum'],navigation_method=item['method'],evidence=item['evidence'],geometry_acceptable=True,
            coordinate_role='modern_original_survey_start',reference={'source_sha256':sha},target_section_ids=['section_08'],longitude_deg_e=124.08,latitude_deg_n=32.32)
        self.assertIs(matched_record([record],'job',{'paper_id':'Cukur2011','profile_id':'Line 2'},'section_08',sha),record)


class PipelineTests(unittest.TestCase):
    def setUp(self):
        base=ROOT/'runtime/tests/automatic_navigation';base.mkdir(parents=True,exist_ok=True);self.tmp=tempfile.TemporaryDirectory(dir=base);self.root=Path(self.tmp.name);self.state=State(self.root);self.out=self.root/'results';self.out.mkdir();self.pdf=self.root/'synthetic.pdf'
        c=Canvas(str(self.pdf),pagesize=(600,800));c.drawString(40,750,'Line L1 start 120.5E 30.25N WGS84');c.drawString(40,730,'Line L1 turn 1 120.6E 30.3N WGS84');c.drawString(40,710,'Line L1 end 120.7E 30.4N WGS84');c.save()
        (self.out/'job.json').write_text(json.dumps({'pdf':str(self.pdf)}));self.job=dict(id='auto_origin_test',status='done',out=self.out);self.state.jobs[self.job['id']]=self.job
        sections=[];self.before={}
        for i,figure in enumerate(['Fig1','Fig1','Fig2'],1):
            sid=f'section_{i:02d}';d=self.out/sid;d.mkdir();sections.append(dict(id=sid,name=sid,status='done',source_figure_id=figure,source_pdf_page=1));Image.new('RGB',(80,40),'white').save(d/'input.png')
            identity=dict(paper_id='Synthetic',figure_id=figure,profile_id='profile_uncertain',source_stage='stage'+str(i));name='Synthetic_'+figure+'_profile_uncertain_stage'+str(i)+'_uncertain_boundary_unscaled_pending_review.csv'
            (d/'point_table_export.json').write_text(json.dumps({'spec':{'filename':name,'identity':identity}}));(d/'run_metadata.json').write_text('{}');(d/'job.json').write_text(json.dumps(dict(image_provenance=dict(pdf_page=1,source_figure_id=figure))))
            with (d/name).open('w',encoding='utf-8-sig',newline='') as f:
                w=csv.DictWriter(f,fieldnames=FIELDS);w.writeheader();w.writerow(dict(identity,point_id='p0001',longitude_deg_e='',latitude_deg_n='',notes='synthetic node'))
            self.before[d/name]=(d/name).read_bytes()
        (self.out/'batch.json').write_text(json.dumps(dict(sections=sections,section_count=3,success_count=3)))
        (self.out/'pdf_discovery.json').write_text(json.dumps(dict(pdf_sha256=hashlib.sha256(self.pdf.read_bytes()).hexdigest(),candidates=[dict(selected=True,figure_id='Fig1',page=1,caption='Fig. 1. Balanced cross section of line L1.'),dict(selected=True,figure_id='Fig2',page=1,caption='Fig. 2. Balanced cross section of line L2.') ])))

    def tearDown(self):self.state.close();self.tmp.cleanup()

    def test_coarse_reference_estimate_stays_distinct_from_located_evidence(self):
        item=regional_sketch_route(PDF_SHA,'Fig9','Fig9');item['page']=1
        with patch('services.automatic_navigation.regional_sketch_route',side_effect=lambda sha,profile,figure:item if profile=='L1' else None):
            report=self.state.automatic_navigation.ensure(self.job)
        self.assertEqual(report['approximate_count'],2);self.assertEqual(report['located_count'],0)
        self.assertEqual(report['unresolved_count'],1);self.assertEqual(report['sections'][0]['status'],'approximate')
        for record in self.state.navigation.store.listing():
            self.assertEqual(record['coordinate_quality'],QUALITY);self.assertEqual(record['estimated_registration_error_m'],50000)
            self.assertIs(matched_record([record],self.job['id'],dict(paper_id='Synthetic',profile_id='profile_uncertain'),record['target_section_ids'][0],record['reference']['source_sha256']),record)
        folder,manifest=self.state.joint_exports.prepare(self.job['id'])
        self.assertEqual(manifest['approximate_tables'],2);self.assertEqual(manifest['located_tables'],0)
        self.assertIn(METHOD,manifest['navigation_method_values'])
        self.assertTrue(all(path.read_bytes()==value for path,value in self.before.items()))

    def test_precision_upgrade_supersedes_only_scoped_legacy_records_and_preserves_history(self):
        item=regional_sketch_route(PDF_SHA,'Fig9','Fig9');item['page']=1
        legacy=dict(paper_id='Synthetic',profile_id='L1',resolved_profile_id='L1',job_id=self.job['id'],
            longitude_deg_e=124.96,latitude_deg_n=30.11,route_points=copy.deepcopy(item['route_points']),
            coordinate_role='modern_original_survey_start',datum='regional_reference_sketch',coordinate_quality=QUALITY,
            navigation_method=METHOD,review_status='automatic_published_evidence',automatic_algorithm=ALGORITHM,
            automatic_evidence_validated=True,geometry_acceptable=True,estimated_registration_error_m=50000,
            evidence=dict(item['evidence'],model=LEGACY_VERSION),reference_page=1,target_section_ids=['section_01'],
            reference=dict(source_sha256=hashlib.sha256(self.pdf.read_bytes()).hexdigest()))
        previous=self.state.navigation.store.add(legacy);path=self.state.navigation.store.folder(previous['record_id'])/'record.json';before=path.read_bytes()
        v49=self.state.navigation.store.add(dict(legacy,evidence=dict(legacy['evidence'],model='regional-scale-anchor-v2-precision3'),supersedes_record_id=previous['record_id']))
        self.state.navigation.store.add(dict(legacy,job_id='foreign_job',target_section_ids=['section_02']))
        with patch('services.automatic_navigation.regional_sketch_route',side_effect=lambda sha,profile,figure:item if profile=='L1' else None):
            report=self.state.automatic_navigation.ensure(self.job)
        current=[r for r in self.state.navigation.store.listing() if r.get('job_id')==self.job['id'] and r['evidence']['model']==VERSION]
        self.assertEqual(len(current),2)
        one=next(r for r in current if r['target_section_ids']==['section_01']);two=next(r for r in current if r['target_section_ids']==['section_02'])
        self.assertEqual(one['supersedes_record_id'],v49['record_id']);self.assertEqual(one['supersedes_record_ids'],[v49['record_id'],previous['record_id']]);self.assertNotIn('supersedes_record_id',two)
        self.assertEqual(one['longitude_deg_e'],124.955603);self.assertEqual(path.read_bytes(),before)
        count=len(self.state.navigation.store.listing());self.state.automatic_navigation.ensure(self.job)
        self.assertEqual(len(self.state.navigation.store.listing()),count,'refreshing must not keep creating new precision records')

    def test_automatically_fills_final_table_with_evidence_and_no_cross_line_leak(self):
        report=self.state.automatic_navigation.ensure(self.job);self.assertEqual(report['located_count'],2);self.assertEqual(report['unresolved_count'],1)
        self.assertEqual(len(self.state.navigation.store.listing()),2);self.state.automatic_navigation.ensure(self.job);self.assertEqual(len(self.state.navigation.store.listing()),2)
        folder,manifest=self.state.joint_exports.prepare(self.job['id']);self.assertEqual(manifest['located_tables'],2)
        for item in manifest['tables']:
            with (folder/item['archive_path']).open(encoding='utf-8-sig') as f:reader=csv.DictReader(f);self.assertEqual(len(reader.fieldnames),17);row=next(reader)
            if item['section_id']!='section_03':
                self.assertEqual(row['profile_id'],'L1');self.assertIn('_L1_',item['archive_path']);self.assertEqual(row['longitude_deg_e'],'');self.assertEqual(row['latitude_deg_n'],'');self.assertNotIn('profile_start_longitude_deg_e',row);self.assertIn('automatic_published_evidence',row['notes']);self.assertIn('origin_reference_page=1',row['notes'])
            else:self.assertEqual(row['profile_id'],'L2');self.assertEqual(row['longitude_deg_e'],'');self.assertNotIn('profile_start_latitude_deg_n',row);self.assertIn('automatic_navigation_reasons=',row['notes'])
            self.assertEqual(row['longitude_deg_e'],'');self.assertEqual(row['latitude_deg_n'],'')
        self.assertTrue(all(f.read_bytes()==before for f,before in self.before.items()))
        for record in self.state.navigation.store.listing():
            self.assertEqual(len(record['target_section_ids']),1);self.assertEqual(record['review_status'],'automatic_published_evidence');self.assertNotIn('chart_review_attestation',record)
            self.assertEqual(record['turn_count'],1);self.assertTrue(self.state.navigation.download(record['record_id'],'location_overlay.png').is_file())

    def test_changed_caption_cannot_reuse_an_older_automatic_origin(self):
        self.state.automatic_navigation.ensure(self.job)
        path=self.out/'pdf_discovery.json';value=json.loads(path.read_text());value['candidates'][0]['caption']='Fig. 1. Balanced cross section of line L2.';path.write_text(json.dumps(value))
        report=self.state.automatic_navigation.ensure(self.job);self.assertEqual(report['located_count'],0)
        _,manifest=self.state.joint_exports.prepare(self.job['id']);self.assertEqual(manifest['located_tables'],0)

    def test_foreign_discovery_cannot_supply_a_profile_identity(self):
        path=self.out/'pdf_discovery.json';value=json.loads(path.read_text());value['pdf_sha256']='0'*64;path.write_text(json.dumps(value))
        report=self.state.automatic_navigation.ensure(self.job);self.assertEqual(report['located_count'],0)
        self.assertFalse(self.state.navigation.store.listing())

    def test_known_profile_conflict_is_not_silently_overridden(self):
        path=self.out/'section_01/point_table_export.json';value=json.loads(path.read_text());value['spec']['identity']['profile_id']='OtherLine';path.write_text(json.dumps(value))
        report=self.state.automatic_navigation.ensure(self.job);first=report['sections'][0];self.assertEqual(first['status'],'unresolved');self.assertIn('profile_identity_conflict',first['reason_codes'])

    def test_extraction_executes_navigation_before_publishing_done(self):
        self.job['status']='running';seen=[];original=self.state.automatic_navigation.ensure
        def observe(job):seen.append(job['status']);return original(job)
        with patch('services.state.execute',return_value=dict(status='done',phase='Extraction complete')),patch.object(self.state.automatic_navigation,'ensure',side_effect=observe):self.state.run(self.job,None,{})
        self.assertEqual(seen[0],'running');self.assertEqual(self.job['status'],'done');self.assertEqual(self.job['automatic_navigation_summary']['located_count'],2)
        self.assertTrue((self.out/'automatic_navigation.json').is_file());self.assertTrue(list(self.state.profile_results.root.rglob('profile_record.json')))

if __name__=='__main__':unittest.main()
