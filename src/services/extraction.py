"""Run one deterministic extraction and package its files.

Returns the terminal public status; the caller owns job registration and locks.
Neither HTTP handling nor batch selection belongs in this module.
"""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from PIL import Image
from toolkit_config import ENGINE
from .results import package_result, read_json

EXTRACTION_TIMEOUT_SECONDS=600
HEARTBEAT_INTERVAL_SECONDS=2


def run_command(command,progress):
    with tempfile.TemporaryFile() as stdout,tempfile.TemporaryFile() as stderr:
        process=subprocess.Popen(command,stdout=stdout,stderr=stderr)
        started=time.monotonic()
        try:
            while True:
                remaining=EXTRACTION_TIMEOUT_SECONDS-(time.monotonic()-started)
                if remaining<=0:raise subprocess.TimeoutExpired(command,EXTRACTION_TIMEOUT_SECONDS)
                try:
                    process.wait(timeout=min(HEARTBEAT_INTERVAL_SECONDS,remaining))
                    break
                except subprocess.TimeoutExpired:
                    elapsed=time.monotonic()-started
                    if elapsed>=EXTRACTION_TIMEOUT_SECONDS:raise
                    if progress:
                        progress(dict(kind='heartbeat',heartbeat=True,detail='正在处理当前面板',
                                      operation_elapsed_seconds=elapsed))
        except BaseException as error:
            if process.poll() is None:process.kill()
            process.wait()
            if isinstance(error,subprocess.TimeoutExpired):
                stdout.seek(0);stderr.seek(0)
                raise subprocess.TimeoutExpired(command,EXTRACTION_TIMEOUT_SECONDS,
                                                output=stdout.read(),stderr=stderr.read()) from None
            raise
        stderr.seek(0)
        return process.returncode,stderr.read().decode('utf-8',errors='replace')


def execute(job_file, config, out, package_outputs=True, progress=None):
    command=[sys.executable,'-X','utf8','-B',str(Path(__file__).with_name('adaptive_runner.py')),'--job',str(job_file)]
    returncode,stderr=run_command(command,progress)
    if returncode:
        lines=stderr.strip().splitlines()
        raise ValueError(lines[-1] if lines else '提取失败，请检查输入和标定。')
    Image.open(config['image']).convert('RGB').save(out/'source_preview.png')
    if Path(job_file).resolve()!=(out/'job.json').resolve():shutil.copyfile(job_file,out/'job.json')
    if package_outputs:package_result(out)
    if (out/'batch.json').is_file():
        batch=read_json(out/'batch.json')
        return dict(status='done',phase='自动拆分完成 · 待核对',
            message=('图框不明确，按单张尝试，不能确认已拆全。' if 'fallback' in batch.get('split_method','') else '')+
                    f"识别 {batch['section_count']} 条剖面，{batch['success_count']} 条已生成自动底界候选；刻度识别不充分时仅保留像素坐标。")
    meta=read_json(out/'run_metadata.json');count=meta.get('pending_connection_count',0)
    note='自动区域及底界是候选，请核对尖角和断层交点。' if config['mode']=='auto-raster' else ''
    return dict(status='done',phase='自动候选完成 · 待核对' if note else '提取完成 · 待核对',
                              message=f'{note}全部有效点已保留，{count} 条待确认连接已标红。')
