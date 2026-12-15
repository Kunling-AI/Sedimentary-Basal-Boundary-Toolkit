"""Shareable files and the recipient's first-run environment, without credentials."""
import json,os,shutil,subprocess,sys,tempfile,unittest,zipfile
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'tools'))
import package_toolkit
POWERSHELL=shutil.which('powershell.exe')


class PackagingTests(unittest.TestCase):
    def setUp(self):
        base=ROOT/'runtime/tests/packaging';base.mkdir(parents=True,exist_ok=True)
        self.temporary=tempfile.TemporaryDirectory(dir=base);self.base=Path(self.temporary.name);self.project=self.base/'recipient folder';self.project.mkdir()
    def tearDown(self):self.temporary.cleanup()
    def write(self,name,value='fixture'):
        path=self.project/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(value,encoding='utf-8');return path

    def test_package_excludes_local_environments_private_state_and_case_variants(self):
        public=['start.ps1','tools/setup_environment.ps1','requirements.txt','docs/guide.txt']
        for name in public:self.write(name)
        for name in ['runtime/private/config.json','Runtime/task.pdf','.venv/Lib/installed.py','venv/python.exe','tmp/paper.png','nested/.git/config','nested/.codex/settings.json','src/__pycache__/module.pyc','.ENV','.env.local','private.DPAPI','key.PEM','state.sqlite3']:
            self.write(name)
        output=self.base/'share.zip'
        with patch.object(package_toolkit,'ROOT',self.project):
            package_toolkit.package(output)
            with self.assertRaises(ValueError):package_toolkit.package(self.project/'bad.zip')
        with zipfile.ZipFile(output) as archive:
            self.assertEqual(set(archive.namelist()),{'沉积底界工具合集/'+name for name in public});self.assertIsNone(archive.testzip())

    def test_manifest_and_archive_apply_the_same_private_file_policy(self):
        for name in ['package_toolkit.py','generate_manifest.py']:
            target=self.project/'tools'/name;target.parent.mkdir(exist_ok=True);shutil.copyfile(ROOT/'tools'/name,target)
        self.write('requirements.txt');self.write('.venv/Scripts/python.exe');self.write('tmp/imported.pdf');self.write('runtime/config.json')
        completed=subprocess.run([sys.executable,'-B',str(self.project/'tools/generate_manifest.py')],capture_output=True,text=True,timeout=20)
        self.assertEqual(completed.returncode,0,completed.stderr)
        manifest=json.loads((self.project/'MANIFEST.json').read_text(encoding='utf-8'))
        with patch.object(package_toolkit,'ROOT',self.project):package_toolkit.package(self.base/'consistent.zip')
        with zipfile.ZipFile(self.base/'consistent.zip') as archive:
            self.assertEqual(set(archive.namelist()),{'沉积底界工具合集/'+item['path'] for item in manifest['files']}|{'沉积底界工具合集/MANIFEST.json'})

    def launcher(self,mode,expected_code=0):
        shutil.copyfile(ROOT/'start.ps1',self.project/'start.ps1')
        config=json.loads((ROOT/'config/application.json').read_text(encoding='utf-8'))
        self.write('config/application.json',json.dumps(config))
        wrapper=self.base/'launcher_fixture.ps1'
        wrapper.write_text('''param([string]$ProjectDirectory,[string]$Mode)
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$script:requests = @()
$script:starts = @()
$script:settings = Get-Content -LiteralPath (Join-Path $ProjectDirectory 'config/application.json') -Raw | ConvertFrom-Json
function Invoke-RestMethod {
    param($Uri,$TimeoutSec)
    $script:requests += [string]$Uri
    if ($Mode -eq 'late' -and $script:requests.Count -eq 1) { throw 'No service during the first probe' }
    $serviceRoot = $ProjectDirectory
    if ($Mode -eq 'foreign' -and $Uri -eq ('http://127.0.0.1:' + $script:settings.default_port + '/api/bootstrap')) {
        $serviceRoot = Join-Path $ProjectDirectory 'another-project'
    }
    $build = if ($Mode -eq 'current') { $script:settings.app_build } elseif ($Mode -eq 'unsupported') { '20261101-legacy-v54' } else { '20261127-running-v57' }
    $engine = if ($Mode -eq 'engine') { 'incompatible-engine' } else { $script:settings.engine_version }
    $reply = @{app=$script:settings.app_id;engine_version=$engine;app_build=$build;project_root=$serviceRoot}
    if ($Mode -in @('current','data','unsupported','engine')) { $reply.data_root = Join-Path $ProjectDirectory 'runtime' }
    if ($Mode -eq 'data' -and $Uri -eq ('http://127.0.0.1:' + $script:settings.default_port + '/api/bootstrap')) {
        $reply.data_root = Join-Path $ProjectDirectory 'different-data'
    }
    return [pscustomobject]$reply
}
function Start-Process {
    param($FilePath)
    $script:starts += [string]$FilePath
    Set-Content -LiteralPath (Join-Path $ProjectDirectory 'process-start-attempt.txt') -Value $FilePath
    throw 'The launcher must not start any process in a reuse scenario'
}
. (Join-Path $ProjectDirectory 'start.ps1') -NoBrowser -Extract:($Mode -eq 'extract')
if ($LASTEXITCODE) { exit $LASTEXITCODE }
@{requests=$script:requests;starts=$script:starts} | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $ProjectDirectory 'launcher_calls.json') -Encoding UTF8
''',encoding='utf-8-sig')
        completed=subprocess.run([POWERSHELL,'-NoProfile','-ExecutionPolicy','Bypass','-File',str(wrapper),
                                  '-ProjectDirectory',str(self.project),'-Mode',mode],
                                 capture_output=True,text=True,encoding='utf-8-sig',errors='replace',timeout=20)
        self.assertEqual(completed.returncode,expected_code,completed.stdout+completed.stderr)
        self.assertFalse((self.project/'process-start-attempt.txt').exists())
        if expected_code:
            self.assertFalse((self.project/'runtime/current-service.json').exists())
            self.assertFalse((self.project/'runtime/server.pid').exists())
            return completed,None,None,config
        calls=json.loads((self.project/'launcher_calls.json').read_text(encoding='utf-8-sig'))
        service=json.loads((self.project/'runtime/current-service.json').read_text(encoding='utf-8-sig'))
        self.assertEqual(calls['starts'],[])
        self.assertFalse((self.project/'runtime/server.pid').exists())
        return completed,calls,service,config

    @unittest.skipUnless(POWERSHELL,'Windows PowerShell required')
    def test_launcher_reuses_same_project_even_when_the_running_build_is_older(self):
        for mode in ['old','late','current']:
            with self.subTest(mode=mode):
                completed,calls,service,config=self.launcher(mode)
                url='http://127.0.0.1:'+str(config['default_port'])
                self.assertEqual(service['url'],url)
                self.assertTrue(all(request==url+'/api/bootstrap' for request in calls['requests']))
                self.assertEqual(len(calls['requests']),2 if mode=='late' else 1)
                self.assertEqual(service['app_build'],config['app_build'] if mode=='current' else '20261127-running-v57')
                self.assertEqual('界面已更新；后端更新需当前任务完成并关闭旧服务后重开' in completed.stdout,mode!='current')

    @unittest.skipUnless(POWERSHELL,'Windows PowerShell required')
    def test_launcher_preserves_fixed_address_when_another_project_or_data_root_owns_it(self):
        for mode in ['foreign','data']:
            with self.subTest(mode=mode):
                completed,_,_,_=self.launcher(mode,expected_code=1)
                self.assertIn('未更换端口',completed.stdout)

    @unittest.skipUnless(POWERSHELL,'Windows PowerShell required')
    def test_extract_launcher_opens_the_extraction_route_at_the_fixed_bookmark(self):
        completed,calls,service,config=self.launcher('extract')
        self.assertEqual(config['default_port'],8899)
        self.assertIn('http://127.0.0.1:8899/extract',completed.stdout.splitlines())
        self.assertEqual(service['url'],'http://127.0.0.1:8899')
        self.assertEqual(calls['requests'],[service['url']+'/api/bootstrap'])
        self.assertIn('-Extract',(ROOT/'打开提取网页.cmd').read_text('ascii'))

    @unittest.skipUnless(POWERSHELL,'Windows PowerShell required')
    def test_launcher_blocks_incompatible_services_from_sharing_the_same_runtime(self):
        for mode in ['unsupported','engine']:
            with self.subTest(mode=mode):
                completed,_,_,_=self.launcher(mode,expected_code=1)
                self.assertIn('当前任务完成并关闭旧服务后重开',completed.stdout)

    @unittest.skipUnless(POWERSHELL,'Windows PowerShell required')
    def test_missing_explicit_python_reports_failure_without_creating_environment(self):
        script=self.project/'tools/setup_environment.ps1';script.parent.mkdir();shutil.copyfile(ROOT/'tools/setup_environment.ps1',script)
        completed=subprocess.run([POWERSHELL,'-NoProfile','-ExecutionPolicy','Bypass','-File',str(script),'-NoPause','-PythonPath',str(self.project/'missing.exe')],capture_output=True,text=True,timeout=15)
        self.assertEqual(completed.returncode,1);self.assertIn('selected Python',completed.stdout);self.assertFalse((self.project/'.venv').exists())

    @unittest.skipUnless(POWERSHELL,'Windows PowerShell required')
    def test_existing_local_environment_can_be_verified_without_global_installs_or_network(self):
        script=self.project/'tools/setup_environment.ps1';script.parent.mkdir();shutil.copyfile(ROOT/'tools/setup_environment.ps1',script)
        for name in ['requirements.txt','requirements-test.txt']:self.write(name,'')
        # Borrow the already installed test dependencies. pip receives empty
        # requirements and PIP_NO_INDEX, so this test never downloads packages.
        created=subprocess.run([sys.executable,'-m','venv','--system-site-packages',str(self.project/'.venv')],capture_output=True,text=True,timeout=45)
        self.assertEqual(created.returncode,0,created.stderr)
        env=dict(os.environ,PIP_NO_INDEX='1',PIP_DISABLE_PIP_VERSION_CHECK='1')
        completed=subprocess.run([POWERSHELL,'-NoProfile','-ExecutionPolicy','Bypass','-File',str(script),'-NoPause'],capture_output=True,text=True,env=env,timeout=45)
        self.assertEqual(completed.returncode,0,completed.stdout+completed.stderr);self.assertIn('Setup complete',completed.stdout)
        self.assertFalse((self.project/'runtime').exists())


if __name__=='__main__':unittest.main()
