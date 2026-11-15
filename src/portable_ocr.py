"""Local OCR adapters with the same word/rectangle contract on every OS."""
import csv
import io
import json
import os
from pathlib import Path
import shutil
import subprocess


def parse_tsv(value):
    words = []
    groups = {}
    for row in csv.DictReader(io.StringIO(value), delimiter='\t'):
        if row.get('level') != '5' or not row.get('text', '').strip():
            continue
        identity = ':'.join(row[k] for k in ('page_num', 'block_num', 'par_num', 'line_num'))
        word = dict(text=row['text'].strip(), x=float(row['left']), y=float(row['top']),
                    width=float(row['width']), height=float(row['height']), line_id=identity)
        words.append(word)
        groups.setdefault(identity, []).append(word)
    for line in groups.values():
        text = ' '.join(word['text'] for word in line)
        for word in line:
            word['line'] = text
    return dict(words=words, text='\n'.join(line[0]['line'] for line in groups.values()))


def recognize(path, windows_script=None, language=''):
    """Use native Windows OCR where available, otherwise Tesseract TSV."""
    native = Path(os.environ.get('SystemRoot', 'C:/Windows')) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    if os.name == 'nt' and native.is_file() and windows_script and Path(windows_script).is_file():
        command = [str(native), '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass',
                   '-File', str(windows_script), '-ImagePath', str(path)]
        if language:
            command += ['-Language', language]
        try:
            result = subprocess.run(command, capture_output=True, encoding='utf-8', errors='replace', timeout=45, check=True)
            return json.loads(result.stdout)
        except (subprocess.SubprocessError, ValueError):
            if not shutil.which('tesseract'):
                raise
    executable = shutil.which('tesseract')
    if not executable:
        raise RuntimeError('OCR requires Tesseract on PATH (or native Windows OCR). See docs/27_cross_platform.md.')
    languages = os.environ.get('TOOLKIT_OCR_LANG', 'eng')
    result = subprocess.run([executable, str(path), 'stdout', '-l', languages, 'tsv'],
                            capture_output=True, encoding='utf-8', errors='replace', timeout=45, check=True)
    return dict(parse_tsv(result.stdout), language=languages, backend='tesseract')
