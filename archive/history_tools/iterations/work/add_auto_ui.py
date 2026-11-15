from pathlib import Path
root=Path(__file__).resolve().parents[1];app=root/'outputs/sediment_bottom_app'
path=app/'index.html';text=path.read_text(encoding='utf-8')
def replace(old,new):
    global text
    assert old in text,old[:120]
    text=text.replace(old,new)
replace('本地工作台 · v2.1 · 边框清理','本地工作台 · v2.2 · 裁剪后自动取点')
replace('<button id="newMode">新剖面</button>','<button id="newMode">裁剪 / 自动取点</button>')
replace('新论文先由 Codex 智能体识别有效底边和标定。这里运行已经准备好的边界数据。','上传已裁好的剖面图，或先预览论文页再框选裁剪。自动结果为候选，需要核对。')
replace('<label for="inputType">有效边界输入</label>','<div id="pdfControls"><div class="grid"><label>论文页码<input id="pdfPage" type="number" min="1" value="1"></label><button type="button" class="secondary" id="previewPdf">预览所选论文页</button></div><p class="note">选择上方 PDF，预览后点击“点选扫描框”，再点击“裁剪所选范围”。</p></div><label for="inputType">处理方式</label>')
replace('<select id="inputType"><option value="raster-mask">','<select id="inputType"><option value="auto-raster" selected>裁剪图自动识别底界</option><option value="raster-mask">')
replace('<div class="field"><label for="sedimentFile">','<div class="field" id="sedimentRow"><label for="sedimentFile">')
replace('<div class="field"><label for="jobFile">','<div id="automaticOptions"><p class="tip">适用于有填色或灰度填充、背景较均匀的剖面。请保留底界下方空白；细小尖角仍需核对。</p><details><summary>自动识别参数（通常无需调整）</summary><div class="grid"><label>背景差异阈值<input id="autoContrast" type="number" min="5" max="120" value="24"></label><label>细线清理半径 px<input id="autoRadius" type="number" min="1" max="8" value="3"></label></div></details><label class="note"><input id="calibrated" type="checkbox"> 已核实比例尺和深度刻度，换算为 km</label><p class="note">未勾选时仅导出像素坐标，不生成公里数。</p></div><div class="field"><label for="jobFile">')
replace('<button class="secondary" id="pickOrigin">','<button class="secondary" id="cropImage">裁剪所选范围</button><button class="secondary" id="pickOrigin">')
replace("importedReference=null;const ctx=", "importedReference=null,currentImageUpload=null,imageProvenance={},previewNeedsCrop=false;const ctx=")
replace("$('inputType').onchange=()=>{$('candidateRow').hidden=$('inputType').value!=='vector-candidates';$('maskRow').hidden=$('inputType').value!=='raster-mask'};",
"$('inputType').onchange=()=>{const mode=$('inputType').value;$('candidateRow').hidden=mode!=='vector-candidates';$('maskRow').hidden=mode!=='raster-mask';$('sedimentRow').hidden=mode==='auto-raster';$('automaticOptions').hidden=mode!=='auto-raster'};$('inputType').onchange();")
replace("$('imageFile').onchange=async()=>{if(!$('imageFile').files[0])return;", "$('imageFile').onchange=async()=>{if(!$('imageFile').files[0])return;currentImageUpload=null;previewNeedsCrop=false;imageProvenance={source_kind:'uploaded_image',source_name:$('imageFile').files[0].name,crop_origin_px:[0,0]};")
replace("const ticks=[[num('depthY1')", "const common={...extraSettings,roi_px:['left','top','right','bottom'].map(num),restoration_stage:$('stage').value,image_provenance:imageProvenance};if($('inputType').value==='auto-raster'){common.automatic={background_difference:num('autoContrast'),thin_line_radius_px:num('autoRadius')};if(!$('calibrated').checked)return {...common,coordinate_units:'pixel'}}const ticks=[[num('depthY1')")
replace("return {...extraSettings,roi_px:['left','top','right','bottom'].map(num),restoration_stage:$('stage').value,calibration:","return {...common,coordinate_units:'km',calibration:")
replace("'frame_px','frame_margin_px']", "'frame_px','frame_margin_px','automatic','coordinate_units']")
replace("if(['raster-mask','vector-candidates'].includes(j.mode))", "if(j.automatic){$('autoContrast').value=j.automatic.background_difference??24;$('autoRadius').value=j.automatic.thin_line_radius_px??3}$('calibrated').checked=j.coordinate_units!=='pixel';if(['raster-mask','vector-candidates','auto-raster'].includes(j.mode))")
# Pixel-only jobs have no calibration and must still import successfully.
replace("const c=j.calibration;if(!j.roi_px||!c)throw Error('参数文件缺少 roi_px 或 calibration。');", "const c=j.calibration||{x_origin_px:j.roi_px?.[0]??0,scale_bar_px:[0,100],scale_bar_km:10,depth_ticks:[[0,0],[100,10]]};if(!j.roi_px)throw Error('参数文件缺少 roi_px。');")
replace("async function attach(payload,key,id,required){const file=", "async function attach(payload,key,id,required){if(key==='image'&&currentImageUpload){payload.files.image=currentImageUpload;return}const file=")
replace("${(+nearest.distance_km).toFixed(3)} km · 深度 ${(+nearest.depth_km).toFixed(3)} km", "${nearest.distance_km==null?'未标定':(+nearest.distance_km).toFixed(3)+' km'} · 深度 ${nearest.depth_km==null?'未标定':(+nearest.depth_km).toFixed(3)+' km'} · x ${(+nearest.pixel_x).toFixed(1)} / y ${(+nearest.pixel_y).toFixed(1)} px")
replace("const files=[['bottom_points.csv'", "const files=[['auto_sediment_region.png','自动沉积区标识'],['auto_boundary.png','自动候选边界'],['automatic_preparation.json','自动识别说明'],['bottom_points.csv'")
replace("status(job.phase,job.message,'done');", "status(job.phase,job.message+(summary.physical_calibrated===false?' 未标定：仅像素坐标。':''),'done');")
replace("if(!payload.use_example){await attach(payload,'image'", "if(!payload.use_example){if(previewNeedsCrop)throw Error('请先框选单个恢复剖面，再点击“裁剪所选范围”。');await attach(payload,'image'")
replace("await attach(payload,'sediment','sedimentFile',true);await attach(payload,payload.mode", "if(payload.mode!=='auto-raster'){await attach(payload,'sediment','sedimentFile',true);await attach(payload,payload.mode")
replace("'candidatesFile',true)}}status('正在读取文件'", "'candidatesFile',true)}}}status('正在读取文件'")
insert="""
function clearResult(){points=[];loadedGraph=null;loadedJob=null;pick=null;picked=[];$('openReview').disabled=true;$('metrics').hidden=true;$('downloads').innerHTML='';$('reviewFrame').style.display='none';$('canvasWrap').hidden=false}
function resetImageBounds(){ $('left').value=0;$('top').value=0;$('right').value=sourceImage.width-1;$('bottom').value=sourceImage.height-1;extraSettings={};importedTicks=null;$('calibrated').checked=false;paint() }
$('previewPdf').onclick=async()=>{try{const file=$('pdf').files[0];if(!file)throw Error('请先选择论文 PDF。');const page=num('pdfPage');if(!Number.isInteger(page)||page<1)throw Error('请输入有效页码。');$('previewPdf').disabled=true;status('正在生成论文页预览','完成后框选一个恢复剖面。','running');const result=await api('/api/pdf-preview',{method:'POST',headers:{'Content-Type':'application/json','X-App-Token':token},body:JSON.stringify({pdf:await encode(file),page})});clearResult();currentImageUpload=null;imageProvenance={source_kind:'pdf_render',pdf_name:result.pdf_name,pdf_page:result.page,render_dpi:result.render_dpi,crop_origin_px:[0,0]};previewNeedsCrop=true;await loadImage(result.url);resetImageBounds();error('');status('论文页面已加载',`第 ${result.page} / ${result.page_count} 页。点选扫描框，再裁剪所选范围。`)}catch(e){error(e.message);status('论文预览未完成',e.message,'failed')}finally{$('previewPdf').disabled=false}};
$('cropImage').onclick=async()=>{try{if(preset||!sourceImage.width)throw Error('请在“裁剪 / 自动取点”中加载图片或论文页。');const left=Math.max(0,Math.floor(num('left'))),top=Math.max(0,Math.floor(num('top'))),right=Math.min(sourceImage.width,Math.floor(num('right'))+1),bottom=Math.min(sourceImage.height,Math.floor(num('bottom'))+1);if(right-left<20||bottom-top<20)throw Error('裁剪范围过小，请重新框选。');if(previewNeedsCrop&&right-left>=sourceImage.width*.98&&bottom-top>=sourceImage.height*.98)throw Error('请先点选扫描框，框住一个恢复剖面。');const crop=document.createElement('canvas');crop.width=right-left;crop.height=bottom-top;crop.getContext('2d').drawImage(sourceImage,left,top,crop.width,crop.height,0,0,crop.width,crop.height);const url=crop.toDataURL('image/png');currentImageUpload={name:'section_crop.png',data:url.split(',')[1]};const origin=imageProvenance.crop_origin_px||[0,0];imageProvenance={...imageProvenance,crop_origin_px:[origin[0]+left,origin[1]+top],crop_size_px:[crop.width,crop.height]};previewNeedsCrop=false;clearResult();await loadImage(url);resetImageBounds();error('');status('裁剪完成',`${crop.width} × ${crop.height} px。可直接运行自动取点；如需公里坐标，请核实标定。`)}catch(e){error(e.message)}};
"""
replace("$('loadExample').onclick=",insert+"\n$('loadExample').onclick=")
path.write_text(text,encoding='utf-8')

path=app/'engine/validated_review.html';text=path.read_text(encoding='utf-8')
replace('<section id="readout">','<section id="autoNotice" class="note"></section><section id="readout">')
replace("const accepted=e=>e.status==='validated'||e.status==='manual_confirmed';", "const accepted=e=>e.status==='validated'||e.status==='manual_confirmed';const calibrated=cal.physical_calibrated!==false,unit=calibrated?'km':'px';$('autoNotice').textContent=graph.automatic_preparation?'自动区域与底界仅为候选。请核对尖角、断层交点和图框；细线清理可能改变小尺度细节。'+(calibrated?'':' 当前未标定，坐标单位为像素。'):'';")
replace("${c.s.toFixed(3)} km · 深度 ${c.z.toFixed(3)} km", "${c.s.toFixed(3)} ${unit} · ${calibrated?'深度':'相对 y'} ${c.z.toFixed(3)} ${unit}")
replace("const ids=new Set(pendingEdges().flatMap(e=>[e.from_node,e.to_node]));", "const ids=new Set([...pendingEdges().flatMap(e=>[e.from_node,e.to_node]),...graph.nodes.filter(n=>n.region_needs_review).map(n=>n.node_id)]);")
replace("needs_review:reviewIds.has(n.node_id)","needs_review:reviewIds.has(n.node_id)||!!n.region_needs_review")
replace("distance_km:c.s,depth_km:c.z,depth_m:c.z*1000", "distance_km:calibrated?c.s:null,depth_km:calibrated?c.z:null,depth_m:calibrated?c.z*1000:null,relative_x_px:n.pixel_x-(cal.form_left_x*cal.form_to_screenshot.sx+cal.form_to_screenshot.tx),relative_y_px:n.pixel_y-(cal.form_zero_depth_y*cal.form_to_screenshot.sy+cal.form_to_screenshot.ty),source_pixel_x:n.pixel_x+(graph.image_provenance?.crop_origin_px?.[0]||0),source_pixel_y:n.pixel_y+(graph.image_provenance?.crop_origin_px?.[1]||0)")
replace("'pixel_y','distance_km'", "'pixel_y','source_pixel_x','source_pixel_y','relative_x_px','relative_y_px','distance_km'")
replace("'source_segment_id','manual_modified'", "'source_segment_id','manual_modified','automatic_estimate','region_needs_review'")
path.write_text(text,encoding='utf-8')
(root/'work/app_ui_check.js').write_text((app/'index.html').read_text(encoding='utf-8').split('<script>',1)[1].split('</script>',1)[0],encoding='utf-8')
print('Added automatic-image mode, PDF preview, crop action, pixel-only output and review notices.')
