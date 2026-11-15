from pathlib import Path
import ast
import json
import zipfile

root=Path(__file__).resolve().parents[1];outputs=root/'outputs';app=outputs/'sediment_bottom_app'
figure=json.loads((outputs/'agent_example_v2/verification.json').read_text(encoding='utf-8'))
unit=json.loads((root/'work/validated_tests/test_report.json').read_text(encoding='utf-8'))
submission=json.loads((root/'work/validated_tests/app_submission_report.json').read_text(encoding='utf-8'))
for directory in [app/'engine',outputs/'sediment-bottom-agent/scripts']:
    for path in directory.glob('*.py'):ast.parse(path.read_text(encoding='utf-8'))
source=(outputs/'sediment-bottom-agent/SKILL.md').read_text(encoding='utf-8')
assert source.startswith('---\nname: sediment-bottom-agent\ndescription: "')
assert 'all-intersections-validated-nearest-v3' in source
assert (outputs/'sediment-bottom-agent/references/processing.md').exists()
report={'algorithm':figure['algorithm'],'real_figure':figure,'synthetic_checks':unit,'app_integration':submission,
        'frame_exclusion_checks':json.loads((root/'work/frame_check/tests.json').read_text(encoding='utf-8')),
        'frame_correction_comparison':json.loads((outputs/'agent_example_v2/frame_correction_check.json').read_text(encoding='utf-8')),
        'automatic_paper':json.loads((root/'work/automatic_tests/app_report.json').read_text(encoding='utf-8')),
        'automatic_single_crop':json.loads((root/'work/automatic_tests/report.json').read_text(encoding='utf-8')),
        'available_processing_modes':['auto-paper','auto-raster'],
        'point_table_export':json.loads((outputs/'点坐标表导出验证.json').read_text(encoding='utf-8')),
        'point_table_checks':json.loads((root/'work/point_table_tests.json').read_text(encoding='utf-8')),
        'service_version_sync':json.loads((outputs/'网页版本修复验证.json').read_text(encoding='utf-8')) if (outputs/'网页版本修复验证.json').exists() else None,
        'fault_edge_refinement':json.loads((outputs/'断层与边缘修正验证.json').read_text(encoding='utf-8')) if (outputs/'断层与边缘修正验证.json').exists() else None,
        'fault_edge_live_web':json.loads((outputs/'断层边缘网页复测.json').read_text(encoding='utf-8')) if (outputs/'断层边缘网页复测.json').exists() else None,
        'centered_junctions':json.loads((outputs/'中心定位与断层约束验证.json').read_text(encoding='utf-8')) if (outputs/'中心定位与断层约束验证.json').exists() else None,
        'centered_junctions_live_web':json.loads((outputs/'中心定位网页复测.json').read_text(encoding='utf-8')) if (outputs/'中心定位网页复测.json').exists() else None,
        'micro_bend_cleanup':json.loads((outputs/'小回折清理验证.json').read_text(encoding='utf-8')) if (outputs/'小回折清理验证.json').exists() else None,
        'micro_bend_live_web':json.loads((outputs/'小回折网页复测.json').read_text(encoding='utf-8')) if (outputs/'小回折网页复测.json').exists() else None,
        'manual_reference_table_contract':json.loads((outputs/'手动样表格式核对.json').read_text(encoding='utf-8')) if (outputs/'手动样表格式核对.json').exists() else None,
        'literature_metadata':json.loads((outputs/'论文元数据核实记录.json').read_text(encoding='utf-8')) if (outputs/'论文元数据核实记录.json').exists() else None,
        'literature_metadata_web':json.loads((outputs/'论文元数据网页验证.json').read_text(encoding='utf-8')) if (outputs/'论文元数据网页验证.json').exists() else None,
        'ui_checks':['only two automatic processing choices; manual boundary upload controls removed','main page independent point/line toggles and new pending links','review page drag invalidates links',
                     'manual point pairing and complete point/edge/JSON export','imported calibration ticks preserved'],
        'launcher_check':'PowerShell syntax passed; desktop browser launch and alternate-port path not visually verified',
        'browser_visual_check':'Not completed in Codex browser; generated overlay PNG inspected separately.',
        'skill_validation':'Front matter, references and Python AST checked; bundled YAML validator unavailable without PyYAML.',
        'limits':'Automatic pipeline tested on 6 restored sections in this paper. Automatic labels, tiny corners and inferred calibration require review; native 46/46 endpoint proof applies only to the configured Fig.9e vector adapter.'}
(outputs/'页面验证记录.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
paths=[outputs/'打开底界提取页面.cmd',outputs/'智能体使用说明.md',outputs/'页面验证记录.json']
paths.extend([outputs/'点坐标导出规范.json',outputs/'点坐标表导出验证.json',outputs/'各剖面点坐标表.zip'])
if (outputs/'网页版本修复验证.json').exists():paths.append(outputs/'网页版本修复验证.json')
for name in ['断层与边缘修正验证.json','断层与边缘修正对比.png','断层边缘网页复测.json','中心定位与断层约束验证.json','中心定位与断层约束对比.png','中心定位网页复测.json','小回折清理验证.json','小回折清理前后对比.png','小回折网页复测.json']:
    if (outputs/name).exists():paths.append(outputs/name)
for name in ['手动样表格式核对.json','按手动样表_六剖面标准CSV.zip','论文元数据核实记录.json','论文元数据网页验证.json','论文信息核实说明.md','论文核实_六剖面标准CSV.zip']:
    if (outputs/name).exists():paths.append(outputs/name)
if (outputs/'智能体安装状态.json').exists():paths.append(outputs/'智能体安装状态.json')
for directory in [app,outputs/'sediment-bottom-agent']:
    paths.extend(p for p in directory.rglob('*') if p.is_file() and not any(k in ('data','__pycache__') for k in p.relative_to(directory).parts))
target=outputs/'沉积底界智能体_页面版.zip'
with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as archive:
    for path in paths:archive.write(path,str(path.relative_to(outputs)))
for path in [target,outputs/'沉积底界智能体.zip',outputs/'新版底界提取结果.zip',app/'example/result.zip']:
    with zipfile.ZipFile(path) as archive:assert archive.testzip() is None,path
with zipfile.ZipFile(target) as archive:
    names=set(archive.namelist());assert 'sediment_bottom_app/engine/validated_bottom.py' in names
    assert 'sediment_bottom_app/example/graph.json' in names
    assert not any('/data/' in name or '__pycache__' in name for name in names)
print(json.dumps({'bundle':str(target),'size_bytes':target.stat().st_size,'files':len(paths),
                  'algorithm':figure['algorithm'],'valid_points':figure['valid_point_count'],
                  'pending_connections':figure['pending_connection_count']},ensure_ascii=False))
