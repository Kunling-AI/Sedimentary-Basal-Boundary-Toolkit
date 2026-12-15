"""Integrated navigation/point exports: synthetic positions only, never paper coordinates."""
from pathlib import Path
import csv,hashlib,io,json,sys,tempfile,types,unittest,zipfile
from PIL import Image
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from services.state import State
from server.handler import Handler
TEST_ROOT=ROOT/'runtime/tests/joint_export';TEST_ROOT.mkdir(parents=True,exist_ok=True)
FIELDS=['paper_id','figure_id','profile_id','point_id','source_type','source_stage','horizon_name','horizon_type','chainage_km','x_type','depth_method','twt_ms','depth_km','longitude_deg_e','latitude_deg_n','navigation_method','notes']


def controls():
    return [dict(x=x,y=y,longitude=lon,latitude=lat,label='Synthetic GCP '+str(i),coordinate_source='test_fixture') for i,(x,y,lon,lat) in enumerate([(100,100,-1,1),(900,100,1,1),(900,700,1,-1),(100,700,-1,-1)])]


class JointTests(unittest.TestCase):
    def test_preferred_depth_panel_filters_defaults_without_removing_source_files(self):
        original={path:path.read_bytes() for path in self.original}
        sections=[dict(id='section_01',name='Time counterpart',status='done',measurement_selection=dict(preferred=False,preferred_section_id='section_02')),
                  dict(id='section_02',name='Published depth',status='done',measurement_selection=dict(preferred=True))]
        (self.out/'batch.json').write_text(json.dumps(dict(section_count=4,success_count=4,sections=sections)))
        folder,manifest=self.state.joint_exports.prepare(self.jid)
        self.assertNotIn('section_01',{item['section_id'] for item in manifest['tables']})
        self.assertIn('section_02',{item['section_id'] for item in manifest['tables']})
        _,profiles=self.state.profile_results.prepare(self.jid)
        self.assertIn('section_01',{item['section_id'] for item in profiles['sections']})
        self.assertIn('section_02',{item['section_id'] for item in profiles['sections']})
        self.assertTrue(all(path.read_bytes()==content for path,content in original.items()))
        settings_folder=self.state.postprocessing.root/self.jid/'section_02';settings_folder.mkdir(parents=True,exist_ok=True)
        settings=dict(basis=self.state.postprocessing.basis(self.state.jobs[self.jid],self.out/'section_02'),
                      axis=dict(type='distance',source='user_reviewed_axis'))
        (settings_folder/'current.json').write_text(json.dumps(settings),encoding='utf-8')
        _,updated=self.state.joint_exports.prepare(self.jid)
        self.assertIn('section_01',{item['section_id'] for item in updated['tables']})

    def test_stage_resolution_updates_table_page_directory_and_evidence_together(self):
        before,manifest=self.state.joint_exports.prepare(self.jid);item=manifest['tables'][0]
        with (before/item['archive_path']).open(encoding='utf-8-sig') as f:baseline=list(csv.DictReader(f))
        source=self.out/'section_01';path=source/'job.json';config=json.loads(path.read_text());config['restoration_stage']='C EARLY MIOCENE';path.write_text(json.dumps(config))
        old={p:p.read_bytes() for p in source.iterdir() if p.is_file()}
        folder,manifest=self.state.joint_exports.prepare(self.jid);self.assertNotEqual(folder,before);item=manifest['tables'][0]
        self.assertEqual(item['effective_identity']['source_stage'],'early_miocene')
        self.assertEqual(item['source_stage_evidence']['method'],'panel_label')
        with (folder/item['archive_path']).open(encoding='utf-8-sig') as f:rows=list(csv.DictReader(f))
        for a,b in zip(baseline,rows):
            self.assertEqual(b['source_stage'],'early_miocene');self.assertEqual(len(b),17)
            for key in b:
                if key not in ('source_stage','notes'):self.assertEqual(a[key],b[key],key)
        evidence=json.loads((folder/'section_01/source_stage_evidence.json').read_text());self.assertEqual(evidence['original_label'],'C EARLY MIOCENE')
        self.assertIn('section_01/source_stage_evidence.json',item['postprocessing_files'])
        profiles,public=self.state.profile_results.prepare(self.jid);section=next(s for s in public['sections'] if s['key']=='section_01')
        self.assertEqual(section['identity']['source_stage'],'early_miocene');self.assertEqual(section['source_stage_evidence']['period_title'],'Early Miocene')
        archive=self.state.joint_exports.archive(self.jid)
        with zipfile.ZipFile(archive) as z:
            table=next(n for n in z.namelist() if n.endswith('/Early Miocene/点表.csv'));final=list(csv.DictReader(io.StringIO(z.read(table).decode('utf-8-sig'))))
            self.assertTrue(all(r['source_stage']=='early_miocene' for r in final));self.assertIn(table.removesuffix('点表.csv')+'postprocess/source_stage_evidence.json',z.namelist())
        self.assertTrue(all(p.read_bytes()==data for p,data in old.items()))

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=TEST_ROOT);self.root=Path(self.tmp.name);self.state=State(self.root);manager=self.state.batches
        raw=b'%PDF-1.4 synthetic input used for hash tests only'
        batch=manager.create({'mode':'auto-pdf','files':[{'name':'synthetic.pdf','size':len(raw)}]});aid=batch['files'][0]['id'];self.bid=batch['id']
        manager.chunk(self.bid,aid,0,raw);manager.commit(self.bid,aid);manager.plan(self.bid,{'mode':'auto-pdf'})
        self.batch=manager.batches[self.bid];task=self.batch['tasks'][0];self.jid='joint_test';self.relative='tasks/'+task['id']+'/attempt_1'
        task.update(job_id=self.jid,job_relative=self.relative,status='done',attempt=1,section_count=4,success_count=4)
        self.batch.update(status='done',launched=True);manager._save(self.batch)
        self.out=manager._folder(self.bid)/self.relative/'results';self.out.mkdir(parents=True)
        self.pdf=manager._path(self.batch,manager._asset(self.batch,aid));self.sha=hashlib.sha256(raw).hexdigest()
        (self.out/'job.json').write_text(json.dumps({'pdf':str(self.pdf)}))
        (self.out/'batch.json').write_text(json.dumps({'section_count':4,'success_count':4,'sections':[]}))
        self.original={}
        for i,figure in enumerate(['Fig9','Fig9','Fig10','Fig10'],1):
            d=self.out/f'section_{i:02d}';d.mkdir();identity=dict(paper_id='PaperTest',profile_id='profile_uncertain',figure_id=figure)
            filename='PaperTest_'+figure+'_profile_uncertain_stage'+str(i)+'_uncertain_boundary_chainage_km.csv'
            (d/'point_table_export.json').write_text(json.dumps({'spec':{'filename':filename,'identity':identity}}))
            (d/'job.json').write_text(json.dumps({'image_provenance':{'source_figure_id':figure}}))
            with (d/filename).open('w',encoding='utf-8-sig',newline='') as stream:
                writer=csv.DictWriter(stream,fieldnames=FIELDS);writer.writeheader()
                for n in [1,2]:writer.writerow(dict(identity,point_id='p'+str(n),longitude_deg_e='121.5',latitude_deg_n='30.5',notes='synthetic existing node coordinate'))
            self.original[d/filename]=(d/filename).read_bytes()
        self.state.jobs[self.jid]={'id':self.jid,'out':self.out,'status':'done'}
        ref_id='c'*24;im=self.root/'reference.png';Image.new('RGB',(1000,800),'white').save(im)
        ref=dict(reference_id=ref_id,reference_page=1,source_name='Synthetic test fixture',source_sha256=self.sha,image_path=str(im),source_path=str(self.pdf),image_sha256=hashlib.sha256(im.read_bytes()).hexdigest(),width=1000,height=800,job_id=self.jid)
        p=self.state.navigation._reference_path(ref_id);p.parent.mkdir(parents=True);p.write_text(json.dumps(ref))
        self.payload=dict(reference_id=ref_id,controls=controls(),start={'x':500,'y':400},turns=[{'x':650,'y':400},{'x':650,'y':500}],end={'x':600,'y':600},paper_id='PaperTest',profile_id='Line-A',target_section_ids=['section_01'],provider_id='openseamap',direction_confirmed=True,chart_reviewed=True,direction_evidence='Synthetic orientation evidence; these coordinates are not from a real paper.')

    def tearDown(self):self.state.close();self.tmp.cleanup()

    def test_missing_origin_is_blank_and_original_17_columns_remain_unchanged(self):
        folder,manifest=self.state.joint_exports.prepare(self.jid)
        self.assertEqual(manifest['located_tables'],0);self.assertEqual(manifest['unlocated_tables'],4);self.assertEqual(manifest['navigation_method_values'],['published_line_map','not_georeferenced'])
        for table in manifest['tables']:
            with (folder/table['archive_path']).open(encoding='utf-8-sig',newline='') as stream:
                reader=csv.DictReader(stream);self.assertEqual(reader.fieldnames,FIELDS);self.assertEqual(len(reader.fieldnames),17)
                row=next(reader);self.assertNotIn('profile_start_longitude_deg_e',row);self.assertNotIn('profile_start_latitude_deg_n',row);self.assertIn('not_located',row['notes'])
        self.assertTrue(all(path.read_bytes()==before for path,before in self.original.items()))

    def test_reviewed_origin_does_not_fill_unmatched_point_rows(self):
        record=self.state.navigation.save(self.payload);folder,manifest=self.state.joint_exports.prepare(self.jid)
        self.assertEqual(manifest['located_tables'],1)
        for table in manifest['tables']:
            with (folder/table['archive_path']).open(encoding='utf-8-sig',newline='') as stream:row=next(csv.DictReader(stream))
            self.assertEqual(row['longitude_deg_e'],'');self.assertEqual(row['latitude_deg_n'],'');self.assertEqual(row['navigation_method'],'not_georeferenced')
            if table['section_id']=='section_01':
                self.assertEqual(table['navigation_record_id'],record['record_id']);self.assertEqual(record['longitude_deg_e'],0);self.assertEqual(record['latitude_deg_n'],0);self.assertIn('origin_reference_page=1',row['notes']);self.assertNotIn('profile_start_longitude_deg_e',row)
            else:self.assertIsNone(table['navigation_record_id']);self.assertNotIn('profile_start_latitude_deg_n',row)
        self.assertTrue(all(path.read_bytes()==before for path,before in self.original.items()))

    def test_route_order_turns_and_end_are_saved_and_exported(self):
        record=self.state.navigation.save(self.payload)
        self.assertEqual([p['point_role'] for p in record['route_points']],['start','turn','turn','end'])
        self.assertEqual(record['turn_count'],2)
        route=json.loads(self.state.navigation.download(record['record_id'],'profile_route.geojson').read_text('utf-8'))
        self.assertEqual(route['geometry']['type'],'LineString');self.assertEqual(len(route['geometry']['coordinates']),4)
        folder,_=self.state.joint_exports.prepare(self.jid)
        with (folder/'profile_navigation.csv').open(encoding='utf-8-sig',newline='') as stream:rows=list(csv.DictReader(stream))
        self.assertEqual([r['point_role'] for r in rows],['start','turn','turn','end'])
        self.assertEqual([r['point_order'] for r in rows],['0','1','2','3'])

    def test_unknown_or_cross_figure_binding_requires_explicit_unambiguous_sections(self):
        payload=dict(self.payload);payload.pop('target_section_ids')
        with self.assertRaises(ValueError):self.state.navigation.save(payload)
        with self.assertRaises(ValueError):self.state.navigation.save(dict(self.payload,target_section_ids=['section_01','section_03']))
        groups=next(j['profiles'] for j in self.state.navigation.jobs()['jobs'] if j['id']==self.jid)
        self.assertEqual(len(groups),4);self.assertEqual(groups[0]['section_ids'],['section_01'])
        with self.assertRaises(ValueError):self.state.navigation.save(dict(self.payload,target_section_ids=['section_01','section_02']))

    def test_bad_or_duplicate_route_vertex_prevents_saving_valid_start_as_valid_route(self):
        candidate=self.state.navigation.estimate(dict(self.payload,turns=[{'x':20,'y':30}]))
        self.assertFalse(candidate['geometry_acceptable']);self.assertIn('start_outside_control_hull',candidate['issues'])
        with self.assertRaises(ValueError):self.state.navigation.save(dict(self.payload,turns=[{'x':20,'y':30}]))
        with self.assertRaises(ValueError):self.state.navigation.estimate(dict(self.payload,turns=[self.payload['start']]))

    def test_foreign_pdf_record_never_supplies_origin(self):
        record=self.state.navigation.save(self.payload)
        record['reference']['source_sha256']='0'*64
        for path in self.state.navigation.store.root.glob('nav_*/record.json'):path.write_text(json.dumps(record))
        _,manifest=self.state.joint_exports.prepare(self.jid);self.assertEqual(manifest['located_tables'],0)

    def test_new_navigation_record_invalidates_job_and_batch_export_cache(self):
        before=self.state.batches.package(self.bid,'joint');first=self.state.joint_exports.signature(self.jid)
        self.state.navigation.save(self.payload)
        after=self.state.batches.package(self.bid,'joint');self.assertNotEqual(before['url'],after['url']);self.assertNotEqual(first,self.state.joint_exports.signature(self.jid))
        archive_path=self.state.batches.download(self.bid,after['url'].rsplit('/',1)[-1])
        with zipfile.ZipFile(archive_path) as archive:
            self.assertIsNone(archive.testzip());self.assertEqual(sum(n.endswith('/点表.csv') for n in archive.namelist()),4)
            self.assertEqual(len(archive.namelist()),len(set(archive.namelist())))
            self.assertTrue(any(n.endswith('测线路线.csv') for n in archive.namelist()))
            self.assertFalse(any(n.endswith('.pdf') for n in archive.namelist()))
            self.assertTrue(any('/navigation/' in n and n.endswith('record.json') for n in archive.namelist()))
            self.assertTrue(any(n.endswith('location_overlay.png') for n in archive.namelist()))

    def test_joint_download_requires_local_token_and_registered_job(self):
        def get(path,token=True):
            h=object.__new__(Handler);h.server=types.SimpleNamespace(state=self.state);h.path=path;h.headers={'Host':'127.0.0.1'}
            if token:h.headers['X-App-Token']=self.state.token
            seen={};h.reply=lambda value,status=200:seen.update(status=status);h.stream_file=lambda p:seen.update(path=str(p),exists=p.is_file());h.do_GET();return seen
        self.assertEqual(get('/api/joint/joint_test/tables.zip',False)['status'],403)
        self.assertTrue(get('/api/joint/joint_test/tables.zip')['exists'])
        self.assertEqual(get('/api/joint/not-registered/tables.zip')['status'],400)
        self.assertEqual(get('/api/joint/joint_test/private.json')['status'],404)

    def test_every_batch_export_groups_one_physical_profile_across_periods(self):
        for index in range(1,5):
            source=self.out/f'section_{index:02d}';path=source/'point_table_export.json';value=json.loads(path.read_text())
            value['spec']['identity'].update(paper_id='Wang2020',profile_id='X7',source_stage=['early_miocene','late_miocene','present','end_late_miocene'][index-1]);path.write_text(json.dumps(value))
        for kind in ('points','joint','results'):
            packed=self.state.batches.package(self.bid,kind)
            self.assertEqual(packed['filename'],'Wang2020.zip')
            target=self.state.batches.download(self.bid,packed['url'].rsplit('/',1)[-1])
            with zipfile.ZipFile(target) as archive:
                self.assertIsNone(archive.testzip());self.assertEqual(len(archive.namelist()),len(set(archive.namelist())))
                self.assertTrue({'Wang2020/X7/'+period+'/点表.csv' for period in ['Early Miocene','Late Miocene','Present','End Late Miocene']}.issubset(archive.namelist()))
            self.assertEqual(self.state.batches.package(self.bid,kind)['filename'],'Wang2020.zip')

if __name__=='__main__':unittest.main(verbosity=2)
