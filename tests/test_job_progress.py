"""Structured progress, immutable attempt history and honest terminal states."""
from pathlib import Path
import json,sys,tempfile,threading,types,unittest
from unittest.mock import Mock,patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from batch_import.job_progress import JobProgress,read_progress,status_snapshot
from batch_import.manager import BatchManager
from services.state import State
from services.navigation_service import NavigationService
import test_bulk_import as bulk

TEST_ROOT=ROOT/'runtime/tests/job_progress';TEST_ROOT.mkdir(parents=True,exist_ok=True)


class ProgressTests(unittest.TestCase):
    def setUp(self):
        self.temporary=tempfile.TemporaryDirectory(dir=TEST_ROOT);self.root=Path(self.temporary.name)
    def tearDown(self):self.temporary.cleanup()

    def test_stage_counts_are_measured_but_overall_percent_is_estimated(self):
        progress=JobProgress(self.root/'progress.json')
        snapshot=progress.update(dict(stage='discovery',current=5,total=10,unit='页',detail='检查第5页'))
        self.assertEqual(snapshot['percent'],10);self.assertEqual(snapshot['stage_percent'],50)
        self.assertTrue(snapshot['estimated']);self.assertFalse(snapshot['indeterminate'])
        snapshot=progress.update(dict(stage='extraction',current=2,total=4,unit='剖面'))
        self.assertEqual(snapshot['percent'],58.5);self.assertEqual(snapshot['current'],2)
        self.assertLess(progress.update(dict(stage='organizing',current=2,total=2))['percent'],100)
        final=progress.finish('done','全部收尾完成')
        self.assertEqual(final['percent'],100);self.assertEqual(final['stage'],'completed');self.assertFalse(final['active'])
        self.assertEqual(json.loads((self.root/'progress.json').read_text())['status'],'done')

    def test_unknown_work_does_not_invent_a_percentage_or_clobber_heartbeat_counts(self):
        progress=JobProgress(self.root/'progress.json')
        self.assertIsNone(progress.update(dict(stage='navigation',detail='正在查证测线位置'))['percent'])
        self.assertTrue(progress.snapshot()['indeterminate'])
        before=progress.update(dict(stage='extraction',current=1,total=3,detail='Fig3 / 第2条剖面'))
        after=progress.update(dict(kind='heartbeat',heartbeat=True,detail='子进程忙碌',current=99,total=99,operation_elapsed_seconds=1000))
        self.assertEqual(after['current'],1);self.assertEqual(after['total'],3);self.assertEqual(after['detail'],'子进程忙碌')
        self.assertEqual(after['last_update'],before['last_update']);self.assertLess(after['elapsed_seconds'],1000)
        heartbeat=progress.update(dict(kind='heartbeat'))
        self.assertEqual(heartbeat['detail'],'子进程忙碌');self.assertEqual(heartbeat['last_update'],before['last_update'])
        legacy=progress.update('仍在读取这条剖面');self.assertEqual(legacy['stage'],'extraction');self.assertEqual(legacy['current'],1)

    def test_failures_partial_results_and_reserved_completed_stage_never_show_100(self):
        for outcome in ('failed','partial'):
            progress=JobProgress(self.root/(outcome+'.json'))
            progress.update(dict(stage='organizing',current=2,total=2))
            self.assertLess(progress.update(dict(stage='completed',current=1,total=1))['percent'],100)
            snapshot=progress.finish(outcome,'仍有未完成项目',failed_count=2)
            self.assertLess(snapshot['percent'],100);self.assertEqual(snapshot['failed_count'],2)
            self.assertTrue(snapshot['terminal']);self.assertFalse(snapshot['active'])

    def test_counts_do_not_regress_overall_estimate_and_only_substantive_updates_change_last_update(self):
        progress=JobProgress(self.root/'progress.json')
        first=progress.update(dict(stage='extraction',current=4,total=5))
        second=progress.update(dict(stage='preparing',current=1,total=3))
        self.assertGreaterEqual(second['percent'],first['percent'])
        self.assertEqual(second['stage'],'preparing')

    def test_persistence_is_per_attempt_and_throttled_between_stages(self):
        clock=[100.]
        with patch('batch_import.job_progress.time.monotonic',side_effect=lambda:clock[0]):
            progress=JobProgress(self.root/'attempt/progress.json')
            for current in range(20):progress.update(dict(stage='discovery',current=current,total=100))
            saved=json.loads(progress.path.read_text());self.assertIsNone(saved['current'])
            clock[0]+=3;progress.update(dict(stage='discovery',current=20,total=100))
            self.assertEqual(json.loads(progress.path.read_text())['current'],20)
            progress.update(dict(stage='extraction',current=0,total=4))
            self.assertEqual(json.loads(progress.path.read_text())['stage'],'extraction')
            progress.finish('partial')
            self.assertFalse(json.loads(progress.path.read_text())['active'])
        self.assertEqual(list(self.root.rglob('manifest.json')),[])

    def test_restored_terminal_snapshots_and_waiting_attempts_are_not_active(self):
        progress=JobProgress(self.root/'progress.json','extraction')
        progress.update(dict(current=1,total=2));original=progress.path.read_bytes()
        restored=read_progress(progress.path,'failed','上次服务运行中断')
        self.assertFalse(restored['active']);self.assertTrue(restored['terminal']);self.assertEqual(restored['stage'],'extraction')
        self.assertEqual(progress.path.read_bytes(),original)
        for status in ('queued','paused','ready'):
            waiting=status_snapshot(progress.finish('done'),status)
            self.assertIsNone(waiting['percent']);self.assertIsNone(waiting['current']);self.assertFalse(waiting['active'])

    def test_legacy_finished_jobs_do_not_claim_zero_runtime_without_a_start_record(self):
        for status in ('done','partial','failed'):
            snapshot=status_snapshot(None,status)
            self.assertIsNone(snapshot['elapsed_seconds']);self.assertIsNone(snapshot['stage_elapsed_seconds'])
            self.assertFalse(snapshot['active'])
        self.assertEqual(status_snapshot(None,'queued')['elapsed_seconds'],0)
        legacy=dict(schema='job-progress-v1',stage='completed',elapsed_seconds=0,stage_elapsed_seconds=0)
        self.assertIsNone(status_snapshot(legacy,'done')['elapsed_seconds'])


class StateProgressTests(unittest.TestCase):
    def setUp(self):
        self.temporary=tempfile.TemporaryDirectory(dir=TEST_ROOT);self.root=Path(self.temporary.name)
        self.state=State(self.root);self.assets=self.root/'batches/assets';self.assets.mkdir(parents=True)
        self.pdf=self.assets/'paper.pdf';self.pdf.write_bytes(b'%PDF-1.4 synthetic fixture')
        self.directory=self.root/'batches/task/attempt_1'
    def tearDown(self):self.state.close();self.temporary.cleanup()

    def document(self,success=1,total=1):
        def run(pdf,directory,name,progress):
            out=directory/'results';out.mkdir()
            for current in range(1,11):progress(dict(stage='discovery',current=current,total=10,unit='页',detail='读取论文第'+str(current)+'页'))
            progress('旧字符串回调继续兼容')
            progress(dict(stage='packaging',current=1,total=1,detail='提取文件已打包'))
            batch=dict(figure_count=1,section_count=total,success_count=success,sections=[],document_incomplete=success<total)
            (out/'batch.json').write_text(json.dumps(batch));return batch
        return run

    def test_structured_state_callbacks_remain_running_until_navigation_and_organization_finish(self):
        observed=[]
        def organize(ident):
            public=self.state.public(self.state.jobs[ident]);observed.append(public)
            self.assertEqual(public['status'],'running');self.assertEqual(public['progress']['stage'],'organizing')
            self.assertLess(public['progress']['percent'],100)
        with patch('services.state.run_pdf_document',side_effect=self.document()),patch.object(self.state.automatic_navigation,'ensure',return_value=dict(located_count=0,approximate_count=0,unresolved_count=1)),patch.object(self.state.postprocessing,'initialize_sampling_for_new_job'),patch.object(self.state.profile_results,'prepare',side_effect=organize),patch.object(self.state.batches,'_save',side_effect=AssertionError('Per-page callbacks must not rewrite batch manifest')):
            job=self.state.run_pdf(self.pdf,self.directory,'Synthetic','progress_test')
        public=self.state.public(job);self.assertEqual(public['progress']['percent'],100);self.assertEqual(public['status'],'done')
        self.assertTrue(observed);self.assertTrue((self.directory/'progress.json').is_file());self.assertFalse(public['progress']['active'])

    def test_partial_pdf_and_organizing_failure_remain_below_complete(self):
        with patch('services.state.run_pdf_document',side_effect=self.document(1,2)),patch.object(self.state.automatic_navigation,'ensure',return_value=dict(located_count=0,approximate_count=0,unresolved_count=1)),patch.object(self.state.postprocessing,'initialize_sampling_for_new_job'),patch.object(self.state.profile_results,'prepare',side_effect=ValueError('核对图未生成')):
            job=self.state.run_pdf(self.pdf,self.directory,'Synthetic','partial_test')
        progress=self.state.public(job)['progress']
        self.assertEqual(progress['status'],'partial');self.assertLess(progress['percent'],100);self.assertEqual(progress['failed_count'],1)
        self.assertFalse(progress['active']);self.assertIn('organization_error',job)

    def test_document_exception_ends_heartbeat_and_persists_failure(self):
        with patch('services.state.run_pdf_document',side_effect=ValueError('PDF损坏')):
            job=self.state.run_pdf(self.pdf,self.directory,'Synthetic','failed_test')
        self.assertEqual(job['status'],'failed');self.assertFalse(job['progress']['active']);self.assertIsNone(job['progress']['percent'])
        saved=json.loads((self.directory/'progress.json').read_text());self.assertEqual(saved['status'],'failed')
        self.assertNotIn(job['id'],self.state.progress_stops)

    def test_legacy_partial_output_without_progress_is_not_reported_as_100_percent(self):
        out=self.directory/'results';out.mkdir(parents=True)
        (out/'batch.json').write_text(json.dumps(dict(section_count=2,success_count=1,sections=[],document_incomplete=True)))
        job=dict(id='legacy_partial',status='done',out=out,message='保留已有候选')
        snapshot=self.state.progress_for_job(job)
        self.assertEqual(snapshot['status'],'partial');self.assertNotEqual(snapshot['percent'],100)
        self.assertFalse(snapshot['active'])
        job['progress']=dict(snapshot,started_at='2026-01-01T00:00:00+00:00',elapsed_seconds=42,stage_elapsed_seconds=3)
        with patch('batch_import.job_progress.time.monotonic',return_value=999999):restored=self.state.public(job)['progress']
        self.assertFalse(restored['active']);self.assertEqual(restored['elapsed_seconds'],42)


class BatchProgressTests(unittest.TestCase):
    def setUp(self):
        self.temporary=tempfile.TemporaryDirectory(dir=TEST_ROOT);self.root=Path(self.temporary.name)
        self.state=bulk.FakeState(self.root);self.manager=BatchManager(self.state,worker=False)
    def tearDown(self):self.manager.close();self.temporary.cleanup()

    def test_pause_and_retry_reset_visible_progress_but_preserve_attempt_files(self):
        batch=bulk.add(self.manager,[('paper.pdf',bulk.PDF),('figure.png',bulk.png())])
        self.manager.start(batch['id']);self.manager.control(batch['id'],'pause',{})
        row=self.manager.public(batch['id'])['tasks'][0]
        self.assertEqual(row['progress']['status'],'paused');self.assertIsNone(row['progress']['percent'])
        task=self.manager.batches[batch['id']]['tasks'][0]
        task.update(status='partial',attempt=1,progress=status_snapshot(None,'done'))
        self.manager.control(batch['id'],'retry',{})
        row=self.manager.public(batch['id'])['tasks'][0]
        self.assertEqual(row['status'],'queued');self.assertEqual(row['attempt'],1);self.assertIsNone(row['progress']['percent'])

    def test_restart_does_not_resurrect_incomplete_outputs_as_an_active_or_done_job(self):
        batch=bulk.add(self.manager,[('paper.pdf',bulk.PDF),('figure.png',bulk.png())])
        task=self.manager.batches[batch['id']]['tasks'][0]
        task.update(status='running',attempt=1,job_id='interrupted',job_relative='tasks/'+task['id']+'/attempt_1')
        folder=self.manager._folder(batch['id'])/task['job_relative'];out=folder/'results';out.mkdir(parents=True)
        (out/'batch.json').write_text(json.dumps(dict(section_count=1,success_count=1,sections=[])))
        progress=JobProgress(folder/'progress.json');progress.update(dict(stage='extraction',current=1,total=2))
        original=(folder/'progress.json').read_bytes();self.manager.batches[batch['id']]['status']='running';self.manager._save(self.manager.batches[batch['id']])
        restored=BatchManager(bulk.FakeState(self.root),worker=False)
        row=restored.public(batch['id'])['tasks'][0]
        self.assertEqual(row['status'],'failed');self.assertFalse(row['progress']['active']);self.assertFalse(row['has_result'])
        self.assertEqual(restored.state.jobs['interrupted']['status'],'failed');self.assertEqual(row['progress']['stage'],'extraction')
        self.assertEqual(restored.public(batch['id'])['status'],'failed');self.assertEqual((folder/'progress.json').read_bytes(),original)
        restored.close()

    def test_running_row_forwards_live_stage_counts_and_not_the_last_manifest_message(self):
        batch=bulk.add(self.manager,[('paper.pdf',bulk.PDF),('figure.png',bulk.png())])
        task=self.manager.batches[batch['id']]['tasks'][0];task.update(status='running',job_id='live')
        progress=JobProgress(self.root/'attempt/progress.json');snapshot=progress.update(dict(stage='discovery',current=7,total=30,unit='页',detail='当前第7页'))
        self.state.jobs['live']=dict(id='live',status='running',message='上次已保存的旧消息',progress=snapshot)
        row=self.manager.public(batch['id'])['tasks'][0]
        self.assertEqual(row['message'],'当前第7页');self.assertEqual(row['progress']['current'],7);self.assertEqual(row['progress']['total'],30)
        self.assertEqual(row['progress']['unit'],'页');self.assertTrue(row['progress']['active'])
        self.state.jobs['live']['progress']=progress.update(dict(kind='heartbeat',detail='本面板已运行12秒'))
        row=self.manager.public(batch['id'])['tasks'][0]
        self.assertEqual(row['message'],'本面板已运行12秒');self.assertEqual(row['progress']['detail'],'本面板已运行12秒')
        self.assertEqual(row['progress']['current'],7)

    def test_slow_navigation_poll_does_not_hold_queue_lock_or_block_pause_response(self):
        batch=bulk.add(self.manager,[('paper.pdf',bulk.PDF),('figure.png',bulk.png())]);self.manager.start(batch['id'])
        task=self.manager.batches[batch['id']]['tasks'][0]
        task.update(status='running',job_id='live',job_relative='tasks/private/attempt_1',selection_audit=dict(labels=['original']))
        self.state.jobs['live']=dict(id='live',status='running',message='正在处理')
        entered=threading.Event();release=threading.Event();actions_done=threading.Event();seen={};errors=[]
        def slow_navigation(ident):
            entered.set()
            if not release.wait(5):raise AssertionError('Navigation fixture was not released')
            return []
        self.state.navigation=types.SimpleNamespace(starts_for_job=slow_navigation)
        def polling():
            try:seen['poll']=self.manager.public(batch['id'])
            except Exception as error:errors.append(error)
        def actions():
            try:
                seen['listing']=self.manager.listing()
                seen['pause']=self.manager.control(batch['id'],'pause',{})
            except Exception as error:errors.append(error)
            finally:actions_done.set()
        poll=threading.Thread(target=polling);controls=threading.Thread(target=actions);poll.start()
        try:
            self.assertTrue(entered.wait(2))
            controls.start();self.assertTrue(actions_done.wait(1),'Queue listing/control waited on navigation I/O')
            self.assertEqual(seen['pause']['status'],'paused');self.assertFalse(release.is_set())
            with self.manager.cv:task['selection_audit']['labels'].append('changed after snapshot')
        finally:
            release.set();poll.join(2)
            if controls.ident is not None:controls.join(2)
        self.assertFalse(errors);self.assertFalse(poll.is_alive())
        row=seen['poll']['tasks'][0]
        self.assertEqual(row['selection_audit']['labels'],['original']);self.assertNotIn('job_relative',row)
        self.assertEqual(seen['poll']['status'],'queued')

    def test_ready_offsets_use_validated_size_but_keep_path_safety_checks(self):
        batch=bulk.add(self.manager,[('paper.pdf',bulk.PDF),('figure.png',bulk.png())])
        path=Mock();path.stat.side_effect=AssertionError('Ready asset offsets must use the already validated size')
        with patch.object(self.manager,'_path',return_value=path) as validate:
            snapshot=self.manager.public(batch['id'])
            self.assertEqual(validate.call_count,2);path.stat.assert_not_called()
        self.assertTrue(all(asset['offset']==asset['size'] for asset in snapshot['files']))
        self.manager.batches[batch['id']]['assets'][0]['path']='../../outside.pdf'
        with self.assertRaisesRegex(ValueError,'地址'):self.manager.public(batch['id'])

    def test_batch_navigation_queries_only_registered_jobs_once(self):
        batch=bulk.add(self.manager,[('one.pdf',bulk.PDF),('two.pdf',bulk.PDF),('three.pdf',bulk.PDF)],'auto-pdf')
        for index,task in enumerate(self.manager.batches[batch['id']]['tasks'][:2]):
            task.update(status='done',job_id='job_'+str(index))
            self.state.jobs[task['job_id']]=dict(id=task['job_id'],status='done',message='已处理')
        lookup=Mock(return_value={'job_0':[],'job_1':[dict(profile_id='L1')]})
        self.state.navigation=types.SimpleNamespace(starts_for_jobs=lookup)
        snapshot=self.manager.public(batch['id'])
        lookup.assert_called_once_with(['job_0','job_1'])
        self.assertNotIn('survey_starts',snapshot['tasks'][2])
        self.assertEqual(snapshot['tasks'][1]['survey_starts'],[dict(profile_id='L1')])


class NavigationBatchLookupTests(unittest.TestCase):
    def test_bulk_lookup_preserves_single_job_deduplication_and_scans_store_once(self):
        base=dict(paper_id='Synthetic',profile_id='L1',longitude_deg_e=120.,latitude_deg_n=20.,
                  coordinate_role='modern_original_survey_start',review_status='user_reviewed_registration_estimate',
                  estimated_registration_error_m=10,target_section_ids=['section_01'])
        records=[dict(base,job_id='first',record_id='newest',turn_count=2),
                 dict(base,job_id='first',record_id='older'),dict(base,job_id='second',record_id='second'),
                 dict(base,job_id='unrequested',record_id='ignored')]
        service=object.__new__(NavigationService);listing=Mock(return_value=records);service.store=types.SimpleNamespace(listing=listing)
        grouped=service.starts_for_jobs(['first','second',None])
        listing.assert_called_once_with(limit=None)
        self.assertEqual(set(grouped),{'first','second'});self.assertEqual(grouped['first'][0]['record_id'],'newest')
        self.assertEqual(grouped['first'][0]['turn_count'],2)
        self.assertEqual(service.starts_for_job('first'),grouped['first'])
        listing.reset_mock();self.assertEqual(service.starts_for_jobs([]),{});listing.assert_not_called()


if __name__=='__main__':unittest.main(verbosity=2)
