"""Extraction process lifecycle and live heartbeat behavior."""
from contextlib import contextmanager
from pathlib import Path
import json
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from PIL import Image

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from services import extraction

TEST_ROOT=ROOT/'runtime/tests/extraction_process'
TEST_ROOT.mkdir(parents=True,exist_ok=True)


class ExtractionProcessTests(unittest.TestCase):
    def temporary(self):
        return tempfile.TemporaryDirectory(dir=TEST_ROOT)

    def job(self,root):
        out=root/'results';out.mkdir()
        image=root/'input.png';Image.new('RGB',(12,8),(123,45,67)).save(image)
        config=dict(mode='auto-raster',image=str(image))
        job=root/'job.json';job.write_text(json.dumps(config),encoding='utf-8')
        return job,config,out

    @contextmanager
    def child(self,root,out,body):
        script=root/'child.py'
        script.write_text('import json,sys,time\nfrom pathlib import Path\nout=Path(sys.argv[1])\n'+body,encoding='utf-8')
        original=subprocess.Popen;state=dict(processes=[],commands=[],streams=[])
        def start(command,**kwargs):
            state['commands'].append(command)
            state['streams'].extend([kwargs['stdout'],kwargs['stderr']])
            process=original([sys.executable,'-X','utf8','-B',str(script),str(out)],**kwargs)
            state['processes'].append(process)
            return process
        with mock.patch.object(extraction.subprocess,'Popen',side_effect=start):
            yield state

    def test_long_running_output_producer_emits_live_heartbeats_without_pipe_deadlock(self):
        with self.temporary() as tmp:
            root=Path(tmp);job,config,out=self.job(root)
            events=[];alive=[]
            body=("sys.stdout.write('o'*262144);sys.stdout.flush()\n"
                  "sys.stderr.write('e'*262144);sys.stderr.flush()\n"
                  "time.sleep(.3)\n"
                  "(out/'run_metadata.json').write_text(json.dumps({'pending_connection_count':0}))\n")
            with self.child(root,out,body) as state, \
                 mock.patch.object(extraction,'HEARTBEAT_INTERVAL_SECONDS',.03), \
                 mock.patch.object(extraction,'EXTRACTION_TIMEOUT_SECONDS',5), \
                 mock.patch.object(extraction,'package_result'):
                def progress(event):
                    events.append(event)
                    alive.append(state['processes'][0].poll() is None)
                result=extraction.execute(job,config,out,package_outputs=False,progress=progress)
            self.assertEqual(result['status'],'done')
            self.assertGreaterEqual(len(events),2)
            self.assertTrue(any(alive))
            self.assertTrue(all(event['kind']=='heartbeat' and event['heartbeat'] is True for event in events))
            self.assertTrue(all(not {'percent','stage','current','total','elapsed_seconds'}&set(event) for event in events))
            elapsed=[event['operation_elapsed_seconds'] for event in events]
            self.assertEqual(elapsed,sorted(elapsed))
            self.assertTrue(all(value>0 for value in elapsed))
            self.assertTrue(all(stream.closed for stream in state['streams']))
            self.assertEqual(state['processes'][0].returncode,0)

    def test_existing_api_keeps_normal_artifacts_and_optional_packaging(self):
        with self.temporary() as tmp:
            root=Path(tmp);job,config,out=self.job(root)
            body="(out/'run_metadata.json').write_text(json.dumps({'pending_connection_count':2}))\n"
            with self.child(root,out,body) as state,mock.patch.object(extraction,'package_result') as package:
                result=extraction.execute(job,config,out)
            self.assertEqual(result['status'],'done')
            self.assertIn('2 条待确认连接',result['message'])
            self.assertEqual((out/'job.json').read_bytes(),job.read_bytes())
            self.assertEqual(Image.open(out/'source_preview.png').getpixel((0,0)),(123,45,67))
            package.assert_called_once_with(out)
            self.assertTrue(state['commands'][0][-2:]==['--job',str(job)])
            self.assertIsNotNone(state['processes'][0].returncode)

    def test_child_error_preserves_the_final_stderr_message_and_is_reaped(self):
        with self.temporary() as tmp:
            root=Path(tmp);job,config,out=self.job(root)
            body="sys.stderr.write('earlier diagnostic\\n原图尺寸不正确\\n');sys.exit(7)\n"
            with self.child(root,out,body) as state,mock.patch.object(extraction,'package_result') as package:
                with self.assertRaisesRegex(ValueError,'^原图尺寸不正确$'):
                    extraction.execute(job,config,out)
            self.assertEqual(state['processes'][0].returncode,7)
            self.assertTrue(all(stream.closed for stream in state['streams']))
            self.assertFalse((out/'source_preview.png').exists())
            package.assert_not_called()

    def test_timeout_terminates_and_reaps_child_while_preserving_captured_output(self):
        with self.temporary() as tmp:
            root=Path(tmp);job,config,out=self.job(root)
            body="print('started',flush=True)\nsys.stderr.write('working\\n');sys.stderr.flush()\ntime.sleep(30)\n"
            with self.child(root,out,body) as state, \
                 mock.patch.object(extraction,'EXTRACTION_TIMEOUT_SECONDS',1), \
                 mock.patch.object(extraction,'HEARTBEAT_INTERVAL_SECONDS',.03):
                with self.assertRaises(subprocess.TimeoutExpired) as caught:
                    extraction.execute(job,config,out,progress=lambda event:None)
            self.assertEqual(caught.exception.timeout,1)
            self.assertIn(b'started',caught.exception.output)
            self.assertIn(b'working',caught.exception.stderr)
            process=state['processes'][0]
            self.assertIsNotNone(process.poll())
            self.assertNotEqual(process.wait(timeout=.1),0)
            self.assertTrue(all(stream.closed for stream in state['streams']))

    def test_callback_failure_does_not_leave_a_child_running(self):
        with self.temporary() as tmp:
            root=Path(tmp);job,config,out=self.job(root)
            with self.child(root,out,'time.sleep(30)\n') as state, \
                 mock.patch.object(extraction,'HEARTBEAT_INTERVAL_SECONDS',.03):
                with self.assertRaisesRegex(RuntimeError,'progress unavailable'):
                    extraction.execute(job,config,out,progress=mock.Mock(side_effect=RuntimeError('progress unavailable')))
            self.assertIsNotNone(state['processes'][0].poll())
            self.assertTrue(all(stream.closed for stream in state['streams']))


if __name__=='__main__':
    unittest.main()
