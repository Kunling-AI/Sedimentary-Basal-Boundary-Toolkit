"""Shared setup, launcher and checks for source installations on all platforms."""
import argparse
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def environment_python(root=ROOT):
    return root / '.venv' / ('Scripts/python.exe' if sys.platform == 'win32' else 'bin/python')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['setup', 'start', 'check', 'doctor'])
    parser.add_argument('--port', type=int)
    parser.add_argument('--no-browser', action='store_true')
    args = parser.parse_args()
    if sys.version_info < (3, 10):
        parser.error('Python 3.10 or newer is required; Python 3.12 is recommended.')
    python = environment_python()
    if args.action == 'doctor':
        print(json.dumps(dict(platform=sys.platform, python=sys.version.split()[0],
              local_environment=python.is_file(), tesseract=shutil.which('tesseract'),
              optional_poppler=shutil.which('pdftoppm'),
              modules={name: importlib.util.find_spec(name) is not None for name in
                       ['numpy', 'PIL', 'pypdf', 'pdfplumber', 'pypdfium2']},
              persistent_api_key_storage=sys.platform == 'win32'), indent=2))
        return 0
    if args.action == 'setup':
        if not python.is_file():
            subprocess.run([sys.executable, '-m', 'venv', str(ROOT / '.venv')], check=True)
        subprocess.run([str(python), '-X', 'utf8', '-m', 'pip', 'install', '--disable-pip-version-check',
                        '-r', str(ROOT / 'requirements.txt'), '-r', str(ROOT / 'requirements-test.txt')], check=True)
        subprocess.run([str(python), '-c', 'import numpy,PIL,pypdf,pdfplumber,pypdfium2,reportlab'], check=True)
        print('Setup complete. Run the start script for your platform.')
        if sys.platform != 'win32' and not shutil.which('tesseract'):
            print('For scanned figures and axis OCR, install Tesseract. See docs/27_cross_platform.md.')
        return 0
    if not python.is_file():
        parser.error('Local environment is missing. Run the setup script first.')
    if args.action == 'check':
        command = [str(python), '-X', 'utf8', '-B', str(ROOT / 'tools/run_checks.py')]
    else:
        command = [str(python), '-X', 'utf8', '-B', str(ROOT / 'src/app.py'), '--auto-port']
        if args.port is not None:
            command += ['--port', str(args.port)]
        if not args.no_browser:
            command += ['--open-browser']
    return subprocess.run(command, cwd=ROOT).returncode


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except subprocess.CalledProcessError as error:
        print('Command failed. Check the output above and retry.', file=sys.stderr)
        raise SystemExit(error.returncode)
    except KeyboardInterrupt:
        raise SystemExit(130)
