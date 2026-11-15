from pathlib import Path
import json
import shutil
import zipfile

root=Path(__file__).resolve().parents[1];outputs=root/'outputs';app=outputs/'sediment_bottom_app'
engine=app/'engine';skill=outputs/'sediment-bottom-agent'
import sys
sys.path.insert(0,str(engine))
import point_table
files=['extract_fig9e.py','extract_bottom_up.py','run_agent.py','validated_bottom.py','validated_review.html','auto_prepare.py','centerline_geometry.py','auto_paper.py','ocr_words.ps1','point_table.py']
for name in files:
    shutil.copyfile(engine/name,skill/'scripts'/name)
    shutil.copyfile(engine/name,outputs/name)
out=outputs/'agent_example_v2'
meta=json.loads((out/'run_metadata.json').read_text(encoding='utf-8'))
meta['review_status']='visual_checked_pending_connections'
for name in ['run_metadata.json','metadata.json']:
    (out/name).write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding='utf-8')
notes=f'''# v3 本次核对记录

状态：已查看 PNG 叠加图；仍有 {meta['pending_connection_count']} 条候选连接需要确认。

- 来源：Yu 2026 Fig.9e，End Liulang Fm.；沿用原截图及已核对标定。
- 每道全部有效交点，沉积区方向不限；相邻道最近尝试，连接后检查区域分界。
- {meta['regular_trace_count']} 道，{meta['multi_intersection_trace_count']} 道有多个有效点；无有效点道数 {meta['regular_missing_count']}。
- 共 {meta['valid_point_count']} 个有效点，所有点均保留；{meta['valid_endpoint_count']}/{meta['endpoint_candidate_count']} 个已识别端点按原坐标保留。
- 左右沿框线已排除；图框内侧接近外缘的内部层界已清理。右端截止到真实黄色层外缘，未选入顶部界面。
- 最右侧 1 道落在图框遮挡区域，主动留空，不用图框像素补取；实际矢量终点单独采样。
- 46 个原始底界端点保持原坐标；边框之外的原有点没有改动。
- 青色为程序通过检查的边；红色虚线为待确认候选，不解释成已验证断层连接。
- 红圈原端点（原版第 684 点）在新图仍保留，node_id 以 verification.json 为准。
- 未加入构造插值点。{meta['polyline_count']} 个连接分支不是断层数量。
- 经纬度缺少可靠地理控制依据，留空。
- 尚未完成真实浏览器的页面显示核对；界面事件、独立开关、点选连接及导出有脚本验证。
'''
(out/'review_notes.md').write_text(notes,encoding='utf-8')
config=json.loads((outputs/'agent_jobs/yu_fig9e_v2.json').read_text(encoding='utf-8'))
config['out']=str(out.resolve());(out/'job.json').write_text(json.dumps(config,ensure_ascii=False,indent=2),encoding='utf-8')
example=app/'example';example.mkdir(exist_ok=True)
obsolete=example/'first_intersection_columns.csv'
if obsolete.exists():obsolete.unlink()
for path in out.iterdir():
    if path.is_file():shutil.copyfile(path,example/path.name)
point_table.package_result(example)
graph=json.loads((example/'graph.json').read_text(encoding='utf-8'))
keys=['continuous_point_count','regular_trace_count','regular_detected_count','regular_missing_count','frame_excluded_trace_count','unexplained_missing_trace_count',
      'geographic_start','depth_range_km','distance_range_km','review_status','pending_connection_count',
      'multi_intersection_trace_count','validated_connection_count','algorithm','point_table']
demo={'job':{'id':'example','status':'done','phase':'新版示例 · 红色连接待确认',
             'message':f"全部有效点已保留，{meta['pending_connection_count']} 条待确认候选已标红。",
             'summary':{k:meta.get(k) for k in keys},'files':sorted(p.name for p in example.iterdir() if p.is_file())},'graph':graph}
(app/'example-data.js').write_text('window.DEMO='+json.dumps(demo,ensure_ascii=False,separators=(',',':'))+';window.DEMO.points=window.DEMO.graph.nodes;',encoding='utf-8')
shutil.copyfile(point_table.package_result(out),outputs/'新版底界提取结果.zip')
with zipfile.ZipFile(outputs/'沉积底界智能体.zip','w',zipfile.ZIP_DEFLATED) as archive:
    for path in skill.rglob('*'):
        if path.is_file() and '__pycache__' not in path.parts:archive.write(path,str(path.relative_to(outputs)))
page=(app/'index.html').read_text(encoding='utf-8')
(root/'work/app_ui_check.js').write_text(page.split('<script>',1)[1].split('</script>',1)[0],encoding='utf-8')
print(json.dumps({'example_points':len(graph['nodes']),'pending_connections':len(graph['pending']),
                  'skill_files':files,'source':'agent_example_v2'},ensure_ascii=False))
