from pathlib import Path
root=Path(__file__).resolve().parents[1];app=root/'outputs/sediment_bottom_app';path=app/'index.html';text=path.read_text(encoding='utf-8')
def change(old,new):
    global text
    assert old in text,old[:120];text=text.replace(old,new)
change('本地工作台 · v2.2 · 裁剪后自动取点','本地工作台 · v3 · 整图自动提取')
change('裁剪 / 自动取点</button>','整图自动取点</button>')
change('上传已裁好的剖面图，或先预览论文页再框选裁剪。自动结果为候选，需要核对。','只需上传论文 PDF 和整张剖面图，程序自动拆分各条剖面、识别刻度并提取底界。')
change('<select id="inputType"><option value="auto-raster" selected>','<select id="inputType"><option value="auto-paper" selected>整图自动拆分并提取（推荐）</option><option value="auto-raster">')
change('<div class="field"><label for="jobFile">','<div class="field" id="jobRow"><label for="jobFile">')
change('<h3>2 · 范围与标定</h3>','<div id="advancedParameters"><h3>2 · 范围与标定</h3>')
change('可用预览上方按钮在图中点选范围和标定位置。</p></div>','可用预览上方按钮在图中点选范围和标定位置。</p></div></div>')
change('<div class="canvas-wrap" id="canvasWrap">','<div id="batchResults" class="tools" hidden></div><div class="canvas-wrap" id="canvasWrap">')
change("loadedJob=null,points=[]", "loadedJob=null,loadedSection=null,points=[]")
change("$('sedimentRow').hidden=mode==='auto-raster';$('automaticOptions').hidden=mode!=='auto-raster'", "$('sedimentRow').hidden=mode==='auto-raster'||mode==='auto-paper';$('automaticOptions').hidden=mode!=='auto-raster';for(const id of ['pdfControls','jobRow','advancedParameters','cropImage','pickRoi','pickOrigin','pickScale','pickDepth'])$(id).hidden=mode==='auto-paper';$('run').textContent=mode==='auto-paper'?'自动拆分并提取底界':'运行底界提取'")
change("function settings(){const common=", "function settings(){if($('inputType').value==='auto-paper')return {image_provenance:imageProvenance};const common=")
change("loadedJob=job.id;const summary=job.summary;", "if(job.sections){renderBatch(job);return}loadedJob=job.id;loadedSection=job.section||null;const summary=job.summary;")
change("const base=offline?'example/':'/results/'+job.id+'/';", "const base=offline?'example/':'/results/'+job.id+'/'+(job.section?job.section+'/':'');")
change("'/results/'+loadedJob+'/bottom_review.html'", "'/results/'+loadedJob+'/'+(loadedSection?loadedSection+'/':'')+'bottom_review.html'")
change("await attach(payload,'pdf','pdf',preset);", "await attach(payload,'pdf','pdf',preset||payload.mode==='auto-paper');")
change("if(payload.mode!=='auto-raster'){", "if(!['auto-raster','auto-paper'].includes(payload.mode)){")
change("$('imageFile').onchange=async()=>{", "$('imageFile').onchange=async()=>{$('batchResults').hidden=true;")
anchor="async function monitor(id)"
insert="""function renderBatch(job){const panel=$('batchResults');panel.hidden=false;panel.replaceChildren();const title=document.createElement('strong');title.textContent=`自动分出 ${job.section_count} 条剖面 · 成功 ${job.success_count} 条`;panel.appendChild(title);for(const section of job.sections){const button=document.createElement('button');button.className='secondary';button.textContent=section.name+(section.status==='done'?(section.summary.physical_calibrated?' · 自动标定 km':' · 像素坐标'):' · 待检查');button.onclick=()=>section.status==='done'?renderJob({id:job.id,section:section.id,summary:section.summary,files:section.files,phase:section.name+' · 自动候选',message:'区域、底界及自动标定需核对。'}):error(section.reason);panel.appendChild(button)}const link=document.createElement('a');link.textContent='下载全部剖面结果';link.href='/results/'+job.id+'/result.zip?download=1';panel.appendChild(link);const first=job.sections.find(s=>s.status==='done');if(first)renderJob({id:job.id,section:first.id,summary:first.summary,files:first.files,phase:first.name+' · 自动候选',message:'区域、底界及自动标定需核对。'});else error('没有成功的自动候选，请查看批次记录。')}
"""
change(anchor,insert+anchor)
# Default to the simple two-file workflow. The historical prepared example is
# still available through its separate button; it does not pre-fill user data.
change("$('inputType').onchange();", "$('inputType').onchange();setMode(false);")
path.write_text(text,encoding='utf-8')
for file in [app/'engine/validated_bottom.py',app/'app.py',app/'start.ps1']:
    text=file.read_text(encoding='utf-8').replace('all-intersections-validated-nearest-v2.2','all-intersections-validated-nearest-v3').replace('all-intersections-validated-nearest-v2.1','all-intersections-validated-nearest-v3')
    file.write_text(text,encoding='utf-8')
(root/'work/app_ui_check.js').write_text((app/'index.html').read_text(encoding='utf-8').split('<script>',1)[1].split('</script>',1)[0],encoding='utf-8')
print('Default workflow simplified to PDF + full image + one run button; batch section switching added.')
