"""Create three source distributions sharing the same code and dependencies."""
import argparse
from pathlib import Path
import zipfile
from package_toolkit import ROOT, include


def build(output):
    output = Path(output).resolve()
    if output.is_relative_to(ROOT):
        raise ValueError('Save distribution archives outside the source directory.')
    output.mkdir(parents=True, exist_ok=True)
    paths = sorted(p for p in ROOT.rglob('*') if include(p))
    archives = []
    for platform, extension in [('windows', '.cmd'), ('macos', '.command'), ('linux', '.sh')]:
        prefix = 'sedimentary-basal-boundary-toolkit-' + platform
        archive = output/(prefix+'.zip')
        with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as stream:
            for path in paths:
                relative = path.relative_to(ROOT).as_posix()
                info = zipfile.ZipInfo.from_file(path, prefix+'/'+relative)
                info.compress_type = zipfile.ZIP_DEFLATED
                if path.suffix in {'.sh', '.command'}:
                    info.create_system = 3
                    info.external_attr = 0o100755 << 16
                stream.writestr(info, path.read_bytes())
            for action in ['install', 'start', 'check']:
                if platform == 'windows':
                    content = '@echo off\r\ncall "%~dp0platforms\\windows\\'+action+'.cmd" %*\r\nexit /b %errorlevel%\r\n'
                else:
                    content = '#!/bin/sh\nROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)\nexec sh "$ROOT/platforms/'+platform+'/'+action+extension+'" "$@"\n'
                info = zipfile.ZipInfo(prefix+'/'+action+extension)
                info.create_system = 3
                info.external_attr = 0o100755 << 16
                info.compress_type = zipfile.ZIP_DEFLATED
                stream.writestr(info, content)
        with zipfile.ZipFile(archive) as stream:
            if stream.testzip():
                raise ValueError('Archive integrity check failed: '+str(archive))
        archives.append(str(archive))
    return archives


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    print('\n'.join(build(parser.parse_args().output)))
