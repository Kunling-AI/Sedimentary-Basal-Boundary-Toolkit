"""Run one deterministic extraction and package its files.

Returns the terminal public status; the caller owns job registration and locks.
Neither HTTP handling nor batch selection belongs in this module.
"""
from pathlib import Path
import shutil
import subprocess
import sys
from PIL import Image
from toolkit_config import ENGINE
from .results import package_result, read_json


def execute(job_file, config, out, package_outputs=True):
    command=[sys.executable,'-X','utf8','-B',str(Path(__file__).with_name('adaptive_runner.py')),'--job',str(job_file)]
    completed=subprocess.run(command,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=600)
    if completed.returncode:
        lines=completed.stderr.strip().splitlines()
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
