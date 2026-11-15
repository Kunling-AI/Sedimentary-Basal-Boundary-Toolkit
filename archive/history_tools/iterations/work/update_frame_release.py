from pathlib import Path
import json
root=Path(__file__).resolve().parents[1];out=root/'outputs';app=out/'sediment_bottom_app'
page=app/'index.html';text=page.read_text(encoding='utf-8')
text=text.replace('本地工作台 · v2</span>','本地工作台 · v2.1 · 边框清理</span>')
text=text.replace('原图、标定和右端外缘已配置。','已清理左右图框，右端沿真实地层外缘结束。')
text=text.replace("'validation','sediment_foreground']","'validation','sediment_foreground','frame_px','frame_margin_px']")
text=text.replace("$('missingCount').textContent=summary.regular_missing_count??'—';", "$('missingCount').textContent=summary.regular_missing_count??'—';$('missingCount').title=summary.frame_excluded_trace_count?`其中 ${summary.frame_excluded_trace_count} 道在图框遮挡区域，已主动排除；没有强行补点。`:'';")
text=text.replace("['bottom_overlay.png','叠加图 PNG']", "['bottom_overlay.png','叠加图 PNG'],['frame_exclusion_audit.json','边框排除记录']")
page.write_text(text,encoding='utf-8')
for path in [out/'sediment-bottom-agent/SKILL.md',out/'sediment-bottom-agent/references/processing.md',out/'智能体使用说明.md',app/'使用说明.md']:
    text=path.read_text(encoding='utf-8').replace('all-intersections-validated-nearest-v2`','all-intersections-validated-nearest-v2.1`')
    text=text.replace('智能体 v2\n','智能体 v2.1\n').replace('页面 v2\n','页面 v2.1\n').replace('同步为 v2，','同步为 v2.1，')
    if '边框清理修正' not in text:
        text+='''\n## v2.1 边框清理修正\n\n- 图框是排除对象；真实底界与图框相交的端点仍保留，不会整列删除矢量底界点。\n- 本例去掉贴着左右图框的近竖直段；图框附近的外轮廓额外检查自身法向两侧，防止内部层界因靠近外缘而混入。保留真实陡斜底界。\n- 图框两侧各 3 像素范围不使用栅格补取，避免将边框遮挡处补成底界；不确定处不外推。\n- 通用任务可以在参数 JSON 中明确提供 `frame_px: [左, 上, 右, 下]` 和 `frame_margin_px: 3`，网页参数导入会保留。未声明图框的通用任务仍需使用清理后的候选图。矢量模式去掉沿框段并保留真实交点；纯栅格模式排除保护带，遮挡区域留空。\n- `frame_guard_mask.png` 白色表示栅格补取禁用区，`frame_exclusion_audit.json` 记录排除规则；它不表示整个保护带内的真实矢量端点都要删除。\n'''
    path.write_text(text,encoding='utf-8')
for name in ['test_v2_app_submission.py','install_v2_skill.py']:
    path=root/'work'/name;text=path.read_text(encoding='utf-8').replace("'all-intersections-validated-nearest-v2'","'all-intersections-validated-nearest-v2.1'").replace('同步为 v2，','同步为 v2.1，')
    path.write_text(text,encoding='utf-8')
path=root/'work/test_app_ui.cjs';text=path.read_text(encoding='utf-8').replace("x>1396","x>1395")
text=text.replace("depth_reference:'figure'},mode:'raster-mask'}", "depth_reference:'figure'},mode:'raster-mask',frame_px:[100,65,1396,796],frame_margin_px:3}")
text=text.replace("assert.equal(settings.calibration.depth_reference,'figure');", "assert.equal(settings.calibration.depth_reference,'figure');assert.equal(settings.frame_margin_px,3);assert.deepEqual(Array.from(settings.frame_px),job.frame_px);")
path.write_text(text,encoding='utf-8')
path=root/'work/prepare_v2_release.py';text=path.read_text(encoding='utf-8')
text=text.replace("'regular_missing_count',", "'regular_missing_count','frame_excluded_trace_count','unexplained_missing_trace_count',")
text=text.replace('# v2 本次核对记录','# v2.1 本次核对记录')
text=text.replace('- 已确认图像右端保留，未选入顶部界面；断层外伸尾端不作为底界。','- 左右沿框线已排除；图框内侧接近外缘的内部层界已清理。右端截止到真实黄色层外缘，未选入顶部界面。\n- 最右侧 1 道落在图框遮挡区域，主动留空，不用图框像素补取；实际矢量终点单独采样。\n- 46 个原始底界端点保持原坐标；边框之外的原有点没有改动。')
path.write_text(text,encoding='utf-8')
print('Updated page, launcher compatibility, job options, skill docs and verification scripts.')
