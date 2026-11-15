"""Offline bulk ingestion / queue / recovery tests. No model API calls."""
from pathlib import Path
import base64,importlib.util,io,json,sys,tempfile,threading,time,types,unittest,zipfile
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from PIL import Image
from batch_import.manager import BatchManager,CHUNK,MAX_FILE
from batch_import.pairing import make_tasks
TEST_ROOT=ROOT/'runtime/tests/bulk';TEST_ROOT.mkdir(parents=True,exist_ok=True)
def temporary():
    t=tempfile.TemporaryDirectory(dir=TEST_ROOT)
    assert Path(t.name).resolve().is_relative_to(TEST_ROOT.resolve())
    return t
def png():
    b=io.BytesIO();Image.new('RGB',(16,16),'white').save(b,format='PNG');return b.getvalue()
PDF=b'%PDF-1.4\nfake-for-ingestion-tests\n'
class FakeState:
    def __init__(self,root):self.data=Path(root);self.jobs={};self.calls=[];self.by_image={};self.active=0;self.max_active=0
    def run_paths(self,image,pdf,directory,name,mode,ident):
        self.active+=1;self.max_active=max(self.max_active,self.active)
        try:
            key=str(image);self.by_image[key]=self.by_image.get(key,0)+1;self.calls.append(name)
            time.sleep(.015);directory.mkdir(parents=True,exist_ok=True)
            if 'bad' in name and self.by_image[key]==1:raise ValueError('模拟此项首次失败')
            out=directory/'results';out.mkdir()
            (out/'same.csv').write_text('paper_id,depth_km\nX,1\n')
            (out/'point_table_export.json').write_text(json.dumps({'spec':{'filename':'same.csv'}}))
            (out/'run_metadata.json').write_text('{}')
            job={'id':ident,'out':out,'status':'done','message':'已生成候选'};self.jobs[ident]=job;return job
        finally:self.active-=1
    def public(self,job):return {'section_count':1,'success_count':1}
def add(manager,files,mode='auto-paper'):
    b=manager.create({'files':[{'relative_path':name,'size':len(raw)} for name,raw in files],'mode':mode})
    for a,(_,raw) in zip(b['files'],files):
        manager.chunk(b['id'],a['id'],0,raw);manager.commit(b['id'],a['id'])
    return manager.plan(b['id'],{'mode':mode})
def wait_done(manager,ident,timeout=5):
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        b=manager.public(ident)
        if not b['has_active']:return b
        time.sleep(.02)
    raise AssertionError('Queue did not finish')
class BulkTests(unittest.TestCase):
    def test_pairing_is_conservative(self):
        assets=[{'id':'f_'+str(i),'relative_path':p,'kind':k,'state':'ready'} for i,(p,k) in enumerate([
            ('A/paper.pdf','pdf'),('B/paper.pdf','pdf'),('A/fig.png','image'),('B/sub/fig.png','image'),('loose.png','image')])]
        tasks=make_tasks(assets,'auto-paper')
        self.assertEqual(tasks[0]['pdf_id'],'f_0');self.assertEqual(tasks[1]['pdf_id'],'f_1')
        self.assertIsNone(tasks[2]['pdf_id']);self.assertFalse(tasks[2]['selected'])
        extras=[{'id':'f_a','relative_path':'Yu2026.pdf','kind':'pdf','state':'ready'},
                {'id':'f_b','relative_path':'Yu20260.pdf','kind':'pdf','state':'ready'},
                {'id':'f_i','relative_path':'Yu2026_Fig9.png','kind':'image','state':'ready'}]
        self.assertEqual(make_tasks(extras,'auto-paper')[0]['pdf_id'],'f_a')
    def test_chunk_resume_and_size_bounds(self):
        with temporary() as tmp:
            state=FakeState(tmp);m=BatchManager(state,worker=False)
            b=m.create({'files':[{'name':'paper.pdf','size':len(PDF)}]});a=b['files'][0]
            m.chunk(b['id'],a['id'],0,PDF[:6])
            with self.assertRaises(ValueError):m.chunk(b['id'],a['id'],0,PDF[6:])
            again=BatchManager(FakeState(tmp),worker=False)
            self.assertEqual(again.public(b['id'])['files'][0]['offset'],6)
            again.chunk(b['id'],a['id'],6,PDF[6:]);again.commit(b['id'],a['id'])
            self.assertEqual(again.public(b['id'])['files'][0]['state'],'ready')
            with self.assertRaises(ValueError):again.chunk(b['id'],a['id'],len(PDF),b'x')
            with self.assertRaises(ValueError):m.create({'files':[{'name':'huge.pdf','size':MAX_FILE+1}]})
    def test_zip_folder_import_and_traversal(self):
        with temporary() as tmp:
            m=BatchManager(FakeState(tmp),worker=False);buf=io.BytesIO()
            with zipfile.ZipFile(buf,'w') as z:
                z.writestr('A/paper.pdf',PDF);z.writestr('A/fig.png',png());z.writestr('B/paper.pdf',PDF);z.writestr('B/fig.png',png())
            data=buf.getvalue();b=m.create({'files':[{'name':'papers.zip','size':len(data)}]});a=b['files'][0]
            m.chunk(b['id'],a['id'],0,data);m.commit(b['id'],a['id']);b=m.plan(b['id'],{'mode':'auto-paper'})
            self.assertEqual(len(b['tasks']),2);self.assertTrue(all(t['selected'] for t in b['tasks']))
            self.assertNotEqual(b['tasks'][0]['pdf_id'],b['tasks'][1]['pdf_id'])
            bad=io.BytesIO()
            with zipfile.ZipFile(bad,'w') as z:z.writestr('../escape.pdf',PDF)
            raw=bad.getvalue();b=m.create({'files':[{'name':'bad.zip','size':len(raw)}]});a=b['files'][0]
            m.chunk(b['id'],a['id'],0,raw)
            with self.assertRaises(ValueError):m.commit(b['id'],a['id'])
            self.assertFalse((Path(tmp)/'escape.pdf').exists())
    def test_one_failure_continues_retry_only_failed_and_no_name_collision(self):
        with temporary() as tmp:
            state=FakeState(tmp);m=BatchManager(state)
            b=add(m,[('bad/paper.pdf',PDF),('bad/fig.png',png()),('good/paper.pdf',PDF),('good/fig.png',png())])
            # 'bad' must be present in the display name to exercise the fake failure.
            with m.cv:
                bad_pdf=m._asset(m.batches[b['id']],b['tasks'][0]['pdf_id'])
                bad_pdf['relative_path']='bad/bad_paper.pdf'
            m.start(b['id']);done=wait_done(m,b['id'])
            self.assertEqual(done['counts']['failed'],1);self.assertEqual(done['counts']['done'],1)
            self.assertEqual(state.max_active,1);good_calls=len(state.calls)
            m.control(b['id'],'retry',{});done=wait_done(m,b['id'])
            self.assertEqual(done['counts']['done'],2);self.assertEqual(len(state.calls),good_calls+1)
            attempts=[t['attempt'] for t in done['tasks']];self.assertEqual(attempts,[2,1])
            packed=m.package(b['id'],'points')
            archive=m.download(b['id'],packed['url'].rsplit('/',1)[-1])
            with zipfile.ZipFile(archive) as z:
                csvs=[n for n in z.namelist() if n.endswith('/点表.csv')]
                self.assertEqual(len(csvs),2);self.assertEqual(len(set(csvs)),2)
                self.assertIn('批次处理汇总.csv',z.namelist())
                self.assertFalse(any('private/' in n or n.endswith('.pdf') for n in z.namelist()))
            recovered=BatchManager(FakeState(tmp),worker=False)
            self.assertEqual(recovered.public(b['id'])['counts']['done'],2)
            self.assertTrue(recovered.state.jobs)
            m.close()
    def test_reprocess_done_task_preserves_previous_attempt(self):
        with temporary() as tmp:
            state=FakeState(tmp);m=BatchManager(state)
            try:
                b=add(m,[('p.pdf',PDF),('fig.png',png())]);m.start(b['id']);done=wait_done(m,b['id']);task=done['tasks'][0]
                original_job=task['job_id'];original=state.jobs[original_job]['out'];before=(original/'same.csv').read_bytes()
                with self.assertRaises(ValueError):m.control(b['id'],'retry',{})
                self.assertEqual(m.public(b['id'])['tasks'][0]['attempt'],1)
                m.control(b['id'],'reprocess',{'task_ids':[task['id']]});done=wait_done(m,b['id']);again=done['tasks'][0]
                self.assertEqual(again['status'],'done');self.assertEqual(again['attempt'],2);self.assertNotEqual(again['job_id'],original_job)
                self.assertEqual((original/'same.csv').read_bytes(),before);self.assertNotEqual(state.jobs[again['job_id']]['out'],original)
            finally:m.close()
    def test_pause_resume_and_restart_do_not_autorun(self):
        with temporary() as tmp:
            m=BatchManager(FakeState(tmp),worker=False);b=add(m,[('p.pdf',PDF),('fig.png',png())])
            m.start(b['id']);m.control(b['id'],'pause',{});self.assertEqual(m.public(b['id'])['status'],'paused')
            recovered=BatchManager(FakeState(tmp),worker=False)
            self.assertEqual(recovered.public(b['id'])['status'],'paused')
            recovered.control(b['id'],'resume',{});self.assertEqual(recovered.public(b['id'])['counts']['queued'],1)
    def test_image_only_and_large_manifest_do_not_require_pdf_or_body_buffer(self):
        with temporary() as tmp:
            m=BatchManager(FakeState(tmp),worker=False);b=add(m,[('cropped.png',png())],'auto-raster')
            self.assertTrue(b['tasks'][0]['selected']);self.assertIsNone(b['tasks'][0]['pdf_id'])
            m.start(b['id'])
            bulk=m.create({'files':[{'name':f'paper_{i}.pdf','size':1024**2} for i in range(1000)]})
            self.assertEqual(len(bulk['files']),1000)
            self.assertFalse(any((m._folder(bulk['id'])/'assets').iterdir()))
    def test_manual_pair_required_before_launch(self):
        with temporary() as tmp:
            m=BatchManager(FakeState(tmp),worker=False)
            b=add(m,[('p1.pdf',PDF),('p2.pdf',PDF),('figure.png',png())]);t=b['tasks'][0]
            self.assertFalse(t['selected'])
            with self.assertRaises(ValueError):m.start(b['id'])
            pdf=b['files'][0]['id'];m.assign(b['id'],{'tasks':[{'id':t['id'],'pdf_id':pdf,'selected':True}]})
            m.start(b['id']);self.assertEqual(m.public(b['id'])['counts']['queued'],1)
class RouteTests(unittest.TestCase):
    def test_archive_response_keeps_short_author_year_filename(self):
        from server.handler import Handler
        from urllib.parse import quote
        with temporary() as tmp:
            path=Path(tmp)/'results_123_internal_cache.zip';path.write_bytes(b'PK-fixture')
            h=object.__new__(Handler);h.wfile=io.BytesIO();headers={};h.send_response=lambda status:None
            h.send_header=lambda key,value:headers.update({key:value});h.end_headers=lambda:None
            h.stream_file(path,'张三2020.zip')
            self.assertIn("filename*=UTF-8''"+quote('张三2020.zip'),headers['Content-Disposition'])
            self.assertNotIn(path.name,headers['Content-Disposition']);self.assertEqual(h.wfile.getvalue(),path.read_bytes())

    def test_binary_routes_auth_and_file_privacy(self):
        spec=importlib.util.spec_from_file_location('bulk_app',ROOT/'src/app.py');app=importlib.util.module_from_spec(spec);spec.loader.exec_module(app)
        with temporary() as tmp:
            state=app.State(Path(tmp))
            def post(path,body,authenticated=True,offset=None,binary=False):
                handler=object.__new__(app.Handler);handler.path=path;handler.server=types.SimpleNamespace(state=state,server_port=8892)
                raw=body if binary else json.dumps(body).encode()
                handler.headers={'Host':'127.0.0.1','Content-Length':str(len(raw))}
                if authenticated:handler.headers['X-App-Token']=state.token
                if offset is not None:handler.headers['X-Upload-Offset']=str(offset)
                handler.rfile=io.BytesIO(raw);seen={};handler.reply=lambda value,status=200:seen.update(status=status,value=value)
                handler.do_POST();return seen
            self.assertEqual(post('/api/batches',{'files':[]},False)['status'],403)
            created=post('/api/batches',{'files':[{'name':'figure.png','size':len(png())}],'mode':'auto-raster'})
            self.assertEqual(created['status'],201)
            b=created['value'];a=b['files'][0];url='/api/batches/'+b['id']+'/files/'+a['id']
            self.assertEqual(post(url+'/chunk',png(),offset=0,binary=True)['status'],200)
            self.assertEqual(post(url+'/commit',{})['status'],200)
            self.assertEqual(post('/api/batches/'+b['id']+'/plan',{'mode':'auto-raster'})['status'],200)
            state.batches.close()
if __name__=='__main__':unittest.main(verbosity=2)

