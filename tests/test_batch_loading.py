"""Lightweight history snapshots avoid navigation and result-file work."""
from pathlib import Path
import sys,tempfile,threading,types,unittest
from unittest.mock import Mock,patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from batch_import.manager import BatchManager
from batch_import.job_progress import JobProgress
from server.handler import Handler
import test_bulk_import as fixtures

TEST_ROOT=ROOT/'runtime/tests/batch_loading';TEST_ROOT.mkdir(parents=True,exist_ok=True)


class BatchLoadingTests(unittest.TestCase):
    def setUp(self):
        self.temporary=tempfile.TemporaryDirectory(dir=TEST_ROOT);self.root=Path(self.temporary.name)
        self.state=fixtures.FakeState(self.root);self.manager=BatchManager(self.state,worker=False)
    def tearDown(self):self.manager.close();self.temporary.cleanup()

    def test_light_snapshot_uses_live_progress_without_navigation_or_result_reads(self):
        batch=fixtures.add(self.manager,[('paper.pdf',fixtures.PDF)],'auto-pdf')
        task=self.manager.batches[batch['id']]['tasks'][0];task.update(status='running',job_id='live')
        tracker=JobProgress(self.root/'attempt/progress.json');tracker.update(dict(stage='discovery',current=12,total=20,unit='页'))
        self.state.jobs['live']=dict(id='live',status='running',message='正在查图')
        self.state.progress_trackers={'live':tracker}
        self.state.progress_for_job=Mock(side_effect=AssertionError('Light snapshots must not read result JSON'))
        navigation=Mock(side_effect=AssertionError('Light snapshots must not wait on navigation'))
        self.state.navigation=types.SimpleNamespace(starts_for_jobs=navigation)
        snapshot=self.manager.public(batch['id'],include_navigation=False)
        self.assertTrue(snapshot['lightweight']);self.assertFalse(snapshot['navigation_included'])
        self.assertEqual(snapshot['tasks'][0]['progress']['current'],12)
        self.assertEqual(snapshot['tasks'][0]['progress']['total'],20)
        self.assertNotIn('survey_starts',snapshot['tasks'][0]);navigation.assert_not_called();self.state.progress_for_job.assert_not_called()

    def test_many_ready_assets_share_one_batch_path_validation(self):
        batch=self.manager.create(dict(mode='auto-pdf',files=[dict(name=f'paper_{index}.pdf',size=len(fixtures.PDF)) for index in range(530)]))
        for asset in self.manager.batches[batch['id']]['assets']:asset['state']='ready'
        with patch.object(self.manager,'_folder',wraps=self.manager._folder) as resolve_folder:
            snapshot=self.manager.public(batch['id'],include_navigation=False)
        self.assertEqual(resolve_folder.call_count,1)
        self.assertEqual(len(snapshot['files']),530)
        self.assertTrue(all(asset['offset']==asset['size'] for asset in snapshot['files']))
        self.manager.batches[batch['id']]['assets'][0]['path']='../../outside.pdf'
        with self.assertRaisesRegex(ValueError,'地址'):self.manager.public(batch['id'],include_navigation=False)

    def test_light_snapshot_keeps_actual_upload_offsets(self):
        batch=self.manager.create(dict(files=[dict(name='paper.pdf',size=len(fixtures.PDF))]))
        asset=batch['files'][0];self.manager.chunk(batch['id'],asset['id'],0,fixtures.PDF[:7])
        self.assertEqual(self.manager.public(batch['id'],include_navigation=False)['files'][0]['offset'],7)

    def test_light_snapshot_returns_while_full_snapshot_waits_for_navigation(self):
        batch=fixtures.add(self.manager,[('paper.pdf',fixtures.PDF)],'auto-pdf')
        task=self.manager.batches[batch['id']]['tasks'][0];task.update(status='done',job_id='done')
        self.state.jobs['done']=dict(id='done',status='done',message='已处理')
        entered=threading.Event();release=threading.Event();finished=threading.Event();seen={};errors=[]
        def navigation(ids):
            entered.set()
            if not release.wait(5):raise AssertionError('Navigation fixture not released')
            return {'done':[]}
        self.state.navigation=types.SimpleNamespace(starts_for_jobs=navigation)
        def full():
            try:seen['full']=self.manager.public(batch['id'])
            except Exception as error:errors.append(error)
        def light():
            try:seen['light']=self.manager.public(batch['id'],include_navigation=False)
            except Exception as error:errors.append(error)
            finally:finished.set()
        full_thread=threading.Thread(target=full);light_thread=threading.Thread(target=light);full_thread.start()
        try:
            self.assertTrue(entered.wait(2));light_thread.start()
            self.assertTrue(finished.wait(1));self.assertFalse(release.is_set())
        finally:
            release.set();full_thread.join(2)
            if light_thread.ident is not None:light_thread.join(2)
        self.assertFalse(errors);self.assertTrue(seen['light']['tasks'][0]['has_result'])
        self.assertTrue(seen['full']['navigation_included']);self.assertIn('survey_starts',seen['full']['tasks'][0])


class SnapshotRouteTests(unittest.TestCase):
    def request(self,path,authenticated=True):
        manager=types.SimpleNamespace(public=Mock(return_value=dict(tasks=[],files=[],counts={})))
        state=types.SimpleNamespace(data=ROOT/'runtime',token='test-token',batches=manager,jobs={},model_api=types.SimpleNamespace(public=lambda:{}))
        handler=object.__new__(Handler);handler.path=path;handler.server=types.SimpleNamespace(state=state)
        handler.headers={'Host':'127.0.0.1'}
        if authenticated:handler.headers['X-App-Token']=state.token
        seen={};handler.reply=lambda value,status=200:seen.update(value=value,status=status)
        handler.do_GET();return seen,manager

    def test_query_is_opt_in_and_legacy_default_keeps_navigation(self):
        for path,navigation in [('/api/batches/example',True),('/api/batches/example?navigation=0',False)]:
            seen,manager=self.request(path)
            self.assertEqual(seen['status'],200);manager.public.assert_called_once_with('example',include_navigation=navigation)
        seen,manager=self.request('/api/batches/example?navigation=0',authenticated=False)
        self.assertEqual(seen['status'],403);manager.public.assert_not_called()

    def test_bootstrap_advertises_lightweight_snapshots_for_capability_detection(self):
        seen,_=self.request('/api/bootstrap')
        self.assertTrue(seen['value']['batch_lightweight_snapshots'])
        self.assertEqual(seen['value']['data_root'],str(ROOT/'runtime'))


if __name__=='__main__':unittest.main(verbosity=2)
