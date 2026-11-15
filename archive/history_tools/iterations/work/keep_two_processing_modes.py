from pathlib import Path
import re

root=Path(__file__).resolve().parents[1];outputs=root/'outputs';app=outputs/'sediment_bottom_app'
page=app/'index.html';text=page.read_text(encoding='utf-8')
old='<option value="raster-mask">已清理的二值边界图</option><option value="vector-candidates">智能体导出的候选线 JSON</option>'
assert old in text;text=text.replace(old,'')
for ident in ('maskRow','candidateRow','sedimentRow'):
    text,count=re.subn(r'^<div class="field" id="'+ident+r'"[^\n]*\n','',text,flags=re.M)
    assert count==1,(ident,count)
old="$('inputType').onchange=()=>{const mode=$('inputType').value;$('candidateRow').hidden=mode!=='vector-candidates';$('maskRow').hidden=mode!=='raster-mask';$('sedimentRow').hidden=mode==='auto-raster'||mode==='auto-paper';$('automaticOptions').hidden=mode!=='auto-raster';for(const id of ['pdfControls','jobRow','advancedParameters','cropImage','pickRoi','pickOrigin','pickScale','pickDepth'])$(id).hidden=mode==='auto-paper';$('run').textContent=mode==='auto-paper'?'自动拆分并提取底界':'运行底界提取'}"
new="$('inputType').onchange=()=>{const single=$('inputType').value==='auto-raster';$('automaticOptions').hidden=!single;for(const id of ['pdfControls','jobRow','advancedParameters','cropImage','pickRoi','pickOrigin','pickScale','pickDepth'])$(id).hidden=!single;$('run').textContent=single?'运行底界提取':'自动拆分并提取底界'}"
assert old in text;text=text.replace(old,new)
text=text.replace('导入智能体参数 JSON（可选）','导入标定参数（可选）')
old="const j=JSON.parse(await file.text());const c=j.calibration||"
new="const j=JSON.parse(await file.text());if(j.mode&&j.mode!=='auto-raster')throw Error('此处仅导入裁剪图自动识别的标定参数。');const c=j.calibration||"
assert old in text;text=text.replace(old,new)
text=text.replace("['exclusions','fault_ranges_px','mask_foreground','mask_threshold','connection_step_km','validation','sediment_foreground','frame_px','frame_margin_px','automatic','coordinate_units']", "['validation','frame_px','frame_margin_px','automatic','coordinate_units']")
old="if(['raster-mask','vector-candidates','auto-raster'].includes(j.mode))"
assert old in text;text=text.replace(old,"if(j.mode==='auto-raster')")
text=text.replace('请再选择对应的截图和有效边界文件。','请再选择对应的裁剪剖面图。')
old="if(!preset){payload.settings=settings();if(!['auto-raster','auto-paper'].includes(payload.mode)){await attach(payload,'sediment','sedimentFile',true);await attach(payload,payload.mode==='raster-mask'?'mask':'candidates',payload.mode==='raster-mask'?'maskFile':'candidatesFile',true)}}"
assert old in text;text=text.replace(old,"if(!preset){payload.settings=settings()}")
old="if(!payload.use_example){if(previewNeedsCrop)"
assert old in text;text=text.replace(old,"if(!preset&&!['auto-paper','auto-raster'].includes(payload.mode))throw Error('请选择整图自动提取或裁剪图自动识别。');if(!payload.use_example){if(previewNeedsCrop)")
text=text.replace('本地工作台 · v3 · 整图自动提取','本地工作台 · v3 · 两种自动方式')
page.write_text(text,encoding='utf-8')
(root/'work/app_ui_check.js').write_text(text.split('<script>',1)[1].split('</script>',1)[0],encoding='utf-8')
for path in [app/'app.py',app/'start.ps1']:
    text=path.read_text(encoding='utf-8').replace('20261017-two-files-v3-final','20261017-two-modes-v3')
    path.write_text(text,encoding='utf-8')
for path in [app/'使用说明.md',outputs/'智能体使用说明.md']:
    text=path.read_text(encoding='utf-8').replace('v3 · 整图自动提取','v3 · 两种自动方式')
    text=text.replace('## 高级选项','## 第二种：裁剪图自动识别底界')
    old='“裁剪图自动识别底界”可上传单张裁剪图，也可以预览论文页后框选裁剪；不标定则只输出像素。其余“已准备的边界图 / 候选线 JSON”保留原有人工准备工作流。普通整图流程不需要这些高级资料。'
    new='页面仅保留两种处理方式：“整图自动拆分并提取”和“裁剪图自动识别底界”。第二种可上传单张裁剪图，也可以预览论文页后框选裁剪；不标定则只输出像素，需要换算公里时再确认标定。无需上传二值边界图、候选线或沉积区标识图。'
    assert old in text;text=text.replace(old,new);path.write_text(text,encoding='utf-8')
path=root/'work/test_auto_ui.cjs';text=path.read_text(encoding='utf-8')
text=text.replace("assert.equal(elements.sedimentRow.hidden,true);assert.equal(elements.maskRow.hidden,true);", "assert(!elements.sedimentRow&&!elements.maskRow&&!elements.candidateRow);assert.deepEqual([...page.matchAll(/<option value=\"([^\"]+)\"/g)].map(m=>m[1]),['auto-paper','auto-raster']);")
path.write_text(text,encoding='utf-8')
path=root/'work/test_app_ui.cjs';text=path.read_text(encoding='utf-8').replace("inputType.value='raster-mask'", "inputType.value='auto-raster'").replace("mode:'raster-mask'", "mode:'auto-raster'")
path.write_text(text,encoding='utf-8')
path=root/'work/package_v2_release.py';text=path.read_text(encoding='utf-8')
old="'ui_checks':['main page independent point/line toggles and new pending links'"
new="'available_processing_modes':['auto-paper','auto-raster'],\n        'ui_checks':['only two automatic processing choices; manual boundary upload controls removed','main page independent point/line toggles and new pending links'"
assert old in text;text=text.replace(old,new);path.write_text(text,encoding='utf-8')
print('Kept exactly two processing choices; removed manual boundary upload controls and updated both guides.')
