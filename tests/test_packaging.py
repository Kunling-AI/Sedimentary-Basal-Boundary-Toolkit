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
