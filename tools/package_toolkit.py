"""Make a shareable archive. Always exclude runtime, keys and caches."""
from pathlib import Path
import argparse,json,os,zipfile
ROOT=Path(__file__).resolve().parents[1]
PRIVATE_DIRS=frozenset(('runtime','.git','.codex','.venv','venv','tmp','__pycache__','.pytest_cache'))
PRIVATE_SUFFIXES=frozenset(('.pyc','.key','.pem','.dpapi','.db','.sqlite','.sqlite3'))
def include(path):
    relative=path.relative_to(ROOT)
    return (not any(part.casefold() in PRIVATE_DIRS for part in relative.parts) and
            path.suffix.casefold() not in PRIVATE_SUFFIXES and not path.name.casefold().startswith('.env') and
            path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(ROOT.resolve()))
def public_files():
    """Do not walk user batches, virtual environments or linked directories."""
    def fail(error):
        raise error
    for folder, directories, names in os.walk(ROOT, onerror=fail):
        base = Path(folder)
        directories[:] = [n for n in directories if n.casefold() not in PRIVATE_DIRS
                          and not n.casefold().startswith('.env') and not (base/n).is_symlink()
                          and not getattr(os.path,'isjunction',lambda _:False)(base/n)
                          and (base/n).resolve().is_relative_to(ROOT.resolve())]
        for name in names:
            file = base/name
            if include(file):
                yield file


def package(output):
    output=Path(output).resolve()
    if output.is_relative_to(ROOT):raise ValueError('分享 ZIP 请保存在合集目录之外，避免把自身打包。')
    output.parent.mkdir(parents=True,exist_ok=True)
    files=sorted(public_files())
    temp=output.with_suffix('.partial')
    try:
        with zipfile.ZipFile(temp,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as archive:
            for path in files:archive.write(path,'沉积底界工具合集/'+path.relative_to(ROOT).as_posix())
        with zipfile.ZipFile(temp) as archive:
            if archive.testzip() is not None:raise ValueError('分享包校验失败。')
            if any(PRIVATE_DIRS.intersection(p.casefold() for p in Path(name).parts) for name in archive.namelist()):
                raise ValueError('分享包中出现私有运行文件。')
        temp.replace(output)
    finally:
        if temp.exists():temp.unlink()
    return {'archive':str(output),'files':len(files),'bytes':output.stat().st_size,'runtime_excluded':True}
if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',type=Path,default=ROOT.parent/'沉积底界工具合集_分享.zip')
    print(json.dumps(package(parser.parse_args().output),ensure_ascii=False))

