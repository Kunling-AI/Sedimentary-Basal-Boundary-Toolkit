import ast
import json
from pathlib import Path
import zipfile

root=Path(__file__).resolve().parents[1]; outputs=root/'outputs'; app=outputs/'sediment_bottom_app'
for path in app.rglob('*.py'):
    if 'data' not in path.relative_to(app).parts: ast.parse(path.read_text(encoding='utf-8'))
report=json.loads((root/'work/local_app_test_report.json').read_text(encoding='utf-8'))
report.update({'engine':'sediment-bottom-agent',
               'checks':['真实 PDF 经 HTTP 提交并完成提取','新图和候选线经上传接口运行',
                         '输出 ZIP 校验通过','本地操作令牌和文件路径限制通过',
                         '离线示例预览与右端绘线逻辑通过','点选参数与多刻度导入逻辑通过',
                         '主页面与核对页的点线独立开关四种组合通过',
                         '点位使用紫红色，拖动修正与 CSV 导出回归通过'],
               'browser_visual_check':'未完成；Codex 内置浏览器未连通本地服务。',
               'launcher':'启动与健康检查已运行；双击后的默认浏览器显示仍待用户本机检查。',
               'scope':'当前论文有专用配置；其他论文需要 Codex 准备有效边界与本次标定。'})
(outputs/'页面验证记录.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
deliverables=[outputs/'打开底界提取页面.cmd',outputs/'智能体使用说明.md',outputs/'页面验证记录.json']
for directory in [app,outputs/'sediment-bottom-agent']:
    deliverables.extend(p for p in directory.rglob('*') if p.is_file()
                        and not any(part in ('data','__pycache__') for part in p.relative_to(directory).parts))
target=outputs/'沉积底界智能体_页面版.zip'
with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as archive:
    for path in deliverables: archive.write(path,str(path.relative_to(outputs)))
with zipfile.ZipFile(target) as archive:
    assert archive.testzip() is None
    assert 'sediment_bottom_app/engine/run_agent.py' in archive.namelist()
    assert 'sediment_bottom_app/example/source_preview.png' in archive.namelist()
    assert 'sediment_bottom_app/example-data.js' in archive.namelist()
print(json.dumps({'bundle':str(target),'size_bytes':target.stat().st_size,'files':len(deliverables)},ensure_ascii=False))
