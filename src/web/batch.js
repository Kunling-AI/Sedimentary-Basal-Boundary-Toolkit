'use strict';
(() => {
  const $=id=>document.getElementById(id), EXPECTED='zero-ends-native-contact-v64', CHUNK=4*1024*1024, PAGE_SIZE=50;
  const compatibleBuilds=new Set([EXPECTED,'auto-graticule-endpoints-v63','20261128-panel-boundary-zero-v62','20261128-original-axis-origins-v61','20261128-equivalent-geometry-acceleration-v60','20261127-simple-overview-fast-history-v59','20261127-per-paper-progress-v58','20261127-depth-first-confirmed-conversion-v57']);
  const supported=/\.(pdf|png|jpe?g|tiff?|bmp|zip)$/i;
  const labels={uploading:'正在上传',ready:'等待开始',queued:'等待处理',running:'正在处理',paused:'队列已暂停',
    done:'处理完成 · 请核对',partial:'部分成功 · 可重试',failed:'失败 · 可重试',skipped:'未选择处理'};
  let token='',current=null,selection=new Map(),edits=new Map(),working=false,uploading=false,pauseRequested=false,page=1,pdfByLabel=new Map(),pdfLabelById=new Map(),profilesJob='',supportsAdaptive=false,supportsLightweight=false;
  let rowCache=new Map(),renderedKeys='',renderedRows=[],polling=false,loadSequence=0,historySelection=0,historyLoading=false,pendingLoad=null;const observations=new Map();
  let supportsRerun=false,rerunOwner='',pendingRerun=null;const rerunIds=new Set();
  const eligibleForRerun=t=>['done','partial','failed'].includes(t.status);
  const rerunReady=()=>supportsRerun&&current?.launched&&['paused','done','partial','failed'].includes(current.status)&&!current.counts.running;
  const DIRECTORY_KEY='sediment_batch_directory_v1';let directory=[],directoryPromise=null,directoryUpdatedAt=0;
  const node=(tag,text,cls)=>{const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e};
  const fileKey=f=>(f.webkitRelativePath||f.name).replace(/\\/g,'/')+'\n'+f.size;
  function notice(title,detail='',error=false){$('noticeTitle').textContent=title;$('noticeDetail').textContent=detail;$('batchNotice').className='status-box'+(error?' error':'')}
  async function request(url,data,options={}){
    const headers={'X-App-Token':token,...options.headers},args={headers};
    if(data!==undefined){args.method='POST';headers['Content-Type']='application/json';args.body=JSON.stringify(data)}
    if(options.binary){args.method='POST';headers['Content-Type']='application/octet-stream';args.body=options.binary}
    const controller=options.controller||(data===undefined&&!options.binary&&typeof AbortController!=='undefined'?new AbortController():null);let timer=null,timedOut=false;
    if(controller){args.signal=controller.signal;if(typeof setTimeout==='function')timer=setTimeout(()=>{timedOut=true;controller.abort()},options.timeoutMs??30000)}
    try{
      const response=await fetch(url,args);
      let body;try{body=await response.json()}catch(error){if(error.name==='AbortError')throw error;throw Error('本地服务返回无效内容，请重新运行“打开工具合集.cmd”。')}
      if(!response.ok)throw Error(body.error||'本地请求未完成。');return body;
    }catch(error){if(timedOut)throw Error('读取超时，已保留当前显示内容；可重新选择批次重试。');throw error}
    finally{if(timer!==null&&typeof clearTimeout==='function')clearTimeout(timer)}
  }
  const endpoint=action=>'/api/batches/'+current.id+(action?'/'+action:'');
  function rows(){return (current?.tasks||[]).map(t=>({...t,...edits.get(t.id)}))}
  function updateBusy(value){
    working=value;$('chooseFiles').disabled=value;$('chooseFolder').disabled=value;
    $('uploadBatch').disabled=value||selection.size===0;$('pauseUpload').disabled=!uploading;
    if(current){drawControls();if(!value)drawRows()}
  }
  function choose(files){
    if(working)return;
    let ignored=0;
    for(const f of Array.from(files)){
      if(!supported.test(f.name)||!f.size){ignored++;continue}
      if(f.size>1024**3){notice('文件超过上限',f.name+' 超过 1GB，请拆分后再导入。',true);continue}
      selection.set(fileKey(f),f);
    }
    if(selection.size>2000){notice('文件数量超过上限','请分成多个批次，每批最多选择 2000 个文件。',true);$('uploadBatch').disabled=true;return}
    let pdf=0,image=0,zip=0,total=0;
    for(const f of selection.values()){total+=f.size;if(/\.pdf$/i.test(f.name))pdf++;else if(/\.zip$/i.test(f.name))zip++;else image++}
    historySelection++;loadSequence++;pendingLoad?.controller?.abort();pendingLoad=null;
    $('selectionInfo').textContent='已选择 '+selection.size+' 个文件：'+pdf+' 份 PDF、'+image+' 张图片、'+zip+' 个 ZIP，共 '+size(total)+(ignored?'；忽略 '+ignored+' 个其他文件':'')+'。';
    $('uploadBatch').disabled=selection.size===0;
    if(current?.launched){current=null;edits.clear();$('taskSection').hidden=true}
    $('batchMode').disabled=false;
    notice('文件已选择','点击上传，随后检查系统生成的论文与图片配对。');
  }
  function size(n){if(n>=1024**3)return (n/1024**3).toFixed(2)+' GB';if(n>=1024**2)return (n/1024**2).toFixed(1)+' MB';return Math.ceil(n/1024)+' KB'}
  function duration(seconds){const value=Math.max(0,Math.floor(seconds)),hours=Math.floor(value/3600),minutes=Math.floor(value%3600/60),rest=value%60;return hours?hours+'小时'+String(minutes).padStart(2,'0')+'分':minutes?minutes+'分'+String(rest).padStart(2,'0')+'秒':rest+'秒'}
  function finite(value){return typeof value==='number'&&Number.isFinite(value)}
  function clockTime(value){const date=new Date(value);return Number.isFinite(date.getTime())?date.toLocaleTimeString('zh-CN',{hour12:false,timeZone:'Asia/Shanghai'}):''}
  function taskProgress(task){
    const key=current.id+'/'+task.id,now=Date.now(),signature=task.status+'\n'+(task.message||''),previous=observations.get(key);
    const observed=previous?.attempt===task.attempt?previous:{attempt:task.attempt,firstSeen:now,lastChange:now,signature};
    if(task.status==='running'&&observed.status!=='running')observed.firstSeen=now;observed.status=task.status;
    if(observed.signature!==signature){observed.signature=signature;observed.lastChange=now}observations.set(key,observed);
    const progress=task.progress?.schema==='job-progress-v1'?task.progress:null;
    const paused=task.status==='paused'||current.status==='paused'&&task.status==='queued',state=paused?'paused':task.status;
    let stage=progress?.stage_label||'',currentCount=progress?.current,total=progress?.total,unit=progress?.unit||'',percent=finite(progress?.percent)?progress.percent:null;
    if(!progress||progress.stage==='pending'){
      const message=progress?.detail||task.message||'',pages=message.match(/正在检索论文第\s*(\d+)\s*\/\s*(\d+)\s*页/),panels=message.match(/正在提取\s*[^；\n]*?第\s*(\d+)\s*\/\s*(\d+)\s*条剖面/),figures=message.match(/(?:正在|已)处理.*?第\s*(\d+)\s*\/\s*(\d+)\s*幅图/);
      if(pages){stage='论文找图';currentCount=Number(pages[1]);total=Number(pages[2]);unit='页'}
      else if(panels){stage='剖面取点（当前图）';currentCount=Number(panels[1]);total=Number(panels[2]);unit='面板'}
      else if(figures){stage='图件处理';currentCount=Number(figures[1]);total=Number(figures[2]);unit='图'}
      else if(/查证.*(?:起点|测线)|自动.*定位|海图配准/.test(message))stage='测线起点与定位查证';
      else if(/打包|压缩/.test(message))stage='结果打包';
      else if(/整理|导出|保存结果/.test(message))stage='整理与保存结果';
      else if(/裁图|拆分|准备/.test(message))stage='准备与拆分图件';
      else if(task.status==='running')stage='提取处理中';
    }
    if(task.status==='done')percent=100;
    else if(['ready','queued','skipped','paused'].includes(state))percent=0;
    else if(percent!==null)percent=Math.max(0,Math.min(99,percent));
    if(!stage)stage=({ready:'等待开始',queued:'等待处理',paused:'队列已暂停',done:'全部处理阶段已完成',partial:'处理结束，部分结果待重试',failed:'处理失败',skipped:'未选择处理'}[state]||'等待阶段信息');
    const units={page:'页',pages:'页',figure:'图',figures:'图',panel:'面板',panels:'面板',section:'剖面',sections:'剖面',step:'步',items:'项'};
    unit=units[unit]||unit;
    const count=finite(currentCount)?(finite(total)&&total>0?currentCount+' / '+total:currentCount+' / 总量待确定')+' '+unit:'';
    const estimated=percent!==null&&percent<100&&['running','partial','failed'].includes(state);
    const overall=percent===null?'整体进度待估':estimated?'整体约 '+Math.round(percent)+'%':percent===100?'整体 100%':state==='paused'?'等待继续':state==='skipped'?'未开始处理':'尚未开始';
    const elapsed=finite(progress?.elapsed_seconds)?'已耗时 '+duration(progress.elapsed_seconds):task.status==='running'?'本页观察 '+duration((now-observed.firstSeen)/1000)+'（旧服务未提供总耗时）':'耗时未记录';
    const stageElapsed=finite(progress?.stage_elapsed_seconds)&&task.status==='running'?' · 本阶段 '+duration(progress.stage_elapsed_seconds):'';
    const updated=clockTime(progress?.last_update||'');
    const heartbeat=clockTime(progress?.heartbeat||'');
    const recent=progress?(updated?'最近阶段更新 '+updated:['ready','queued','paused','skipped'].includes(state)?'阶段更新：尚未开始':'阶段更新时间未记录'):task.status==='running'?'本页收到提示 '+clockTime(new Date(observed.lastChange).toISOString()):['ready','queued','paused','skipped'].includes(state)?'阶段更新：尚未开始':'阶段更新时间未记录';
    const activity=task.status==='running'?(current.status==='paused'?'当前仍在处理，完成后暂停下一项':'仍在处理，服务已响应'):paused?'已暂停后续队列；当前运行项继续处理':state==='partial'?'已结束，部分结果未完成':state==='failed'?'已停止，可查看提示并重试':state==='done'?'已完成，可核对结果':state==='queued'?'等待前序任务完成':'';
    return {state,stage,count,percent,overall,elapsed:elapsed+stageElapsed,recent:recent+(heartbeat?' · 心跳 '+heartbeat:''),activity,detail:progress?.detail||task.message||'',failed:finite(progress?.failed_count)&&progress.failed_count>0?'失败 '+progress.failed_count+' 项':''};
  }
  function progressView(name){
    const box=node('div',undefined,'task-progress'),heading=node('div',undefined,'task-progress-heading'),stage=node('strong'),count=node('span'),track=node('div',undefined,'task-progress-track'),fill=node('span',undefined,'task-progress-fill'),overall=node('span',undefined,'task-progress-value'),elapsed=node('span',undefined,'task-progress-meta'),recent=node('span',undefined,'task-progress-meta'),activity=node('span',undefined,'task-progress-meta');
    heading.append(stage,count);track.appendChild(fill);track.setAttribute('role','progressbar');track.setAttribute('aria-label',name+' 论文处理整体进度');track.setAttribute('aria-valuemin','0');track.setAttribute('aria-valuemax','100');box.append(heading,track,overall,elapsed,recent,activity);return {box,stage,count,track,fill,overall,elapsed,recent,activity};
  }
  function updateProgress(view,task){
    const info=taskProgress(task);view.box.className='task-progress '+info.state+(info.percent===null?' indeterminate':'');view.stage.textContent=info.stage;view.count.textContent=info.count;view.overall.textContent=info.overall+(info.failed?' · '+info.failed:'');view.elapsed.textContent=info.elapsed;view.recent.textContent=info.recent;view.activity.textContent=info.activity;
    view.fill.style.width=info.percent===null?'35%':info.percent+'%';view.track.setAttribute('aria-valuetext',[info.stage,info.count,info.overall,info.activity].filter(Boolean).join('；'));
    if(info.percent===null)view.track.removeAttribute('aria-valuenow');else view.track.setAttribute('aria-valuenow',String(info.percent));
  }
  function renderHistory(cached=false){
    const select=$('batchHistory'),selected=pendingLoad?.id||current?.id||select.value;select.replaceChildren();
    const first=node('option',cached?'历史目录缓存 · 正在后台更新…':'选择历史批次…');first.value='';select.appendChild(first);
    for(const batch of directory){const option=node('option',batch.name+' · '+batch.created_at+(cached?' · 目录缓存，状态待刷新':batch.status?' · '+(labels[batch.status]||batch.status):''));option.value=batch.id;select.appendChild(option)}
    if(selected&&!directory.some(batch=>batch.id===selected)){const option=node('option',current?.id===selected?current.name:selected);option.value=selected;select.appendChild(option)}
    select.value=selected||'';
  }
  function restoreDirectory(){
    try{const saved=JSON.parse(localStorage.getItem(DIRECTORY_KEY)||'null');if(saved?.schema==='batch-directory-v1'&&Array.isArray(saved.items))directory=saved.items.slice(0,100).filter(item=>typeof item.id==='string'&&/^[A-Za-z0-9_-]{1,150}$/.test(item.id)&&typeof item.name==='string').map(item=>({id:item.id,name:item.name.slice(0,160),created_at:String(item.created_at||'').slice(0,40)}))}catch{}
    if(directory.length)renderHistory(true);
  }
  async function refreshHistory(force=false){
    if(directoryPromise)return directoryPromise;
    if(!force&&directoryUpdatedAt&&Date.now()-directoryUpdatedAt<30000)return;
    directoryPromise=(async()=>{const data=await request('/api/batches',undefined,{timeoutMs:20000});if(!Array.isArray(data.batches))throw Error('历史目录格式无效，请重新展开批次列表重试。');directory=data.batches;directoryUpdatedAt=Date.now();renderHistory();try{localStorage.setItem(DIRECTORY_KEY,JSON.stringify({schema:'batch-directory-v1',items:directory.map(({id,name,created_at})=>({id,name,created_at}))}))}catch{}})();
    try{await directoryPromise}catch(error){const first=$('batchHistory').children[0];if(first)first.textContent=directory.length?'历史目录缓存 · 更新未完成，重新展开可重试':'目录读取未完成，重新展开可重试';throw error}finally{directoryPromise=null}
  }
  async function load(id,{light=false}={}){
    const sequence=++loadSequence;pendingLoad?.controller?.abort();const controller=typeof AbortController!=='undefined'?new AbortController():null;pendingLoad={sequence,id,controller};
    try{
      const batch=await request('/api/batches/'+id+(light&&supportsLightweight?'?navigation=0':''),undefined,{controller});
      if(sequence!==loadSequence)return current;
      if(batch.navigation_included===false&&current?.id===batch.id){const previous=new Map(current.tasks.map(task=>[task.id,task]));for(const task of batch.tasks){const old=previous.get(task.id);if(old?.job_id===task.job_id&&old?.attempt===task.attempt)for(const key of ['survey_starts','automatic_navigation_summary'])if(task[key]===undefined&&old[key]!==undefined)task[key]=old[key]}}
      current=batch;
      if(profilesJob&&!current.tasks.some(t=>t.job_id===profilesJob)){$('taskProfiles').hidden=true;$('profilesFrame').src='about:blank';profilesJob=''}
      try{localStorage.setItem('sediment_last_batch',id)}catch{}
      $('batchHistory').value=id;$('batchMode').value=current.mode||'auto-paper';draw();return current;
    }catch(error){if(sequence!==loadSequence)return current;$('batchHistory').value=current?.id||'';throw error}
    finally{if(pendingLoad?.sequence===sequence)pendingLoad=null}
  }
  function drawControls(){
    const ready=!current.launched&&!working;
    const eligible=current.tasks.filter(eligibleForRerun),chosen=eligible.filter(t=>rerunIds.has(t.id)),canRerun=rerunReady();
    $('rerunPanel').hidden=!current.launched||!supportsRerun;
    $('rerunSelected').disabled=working||!canRerun||!chosen.length;$('rerunAll').disabled=working||!canRerun||!eligible.length;
    $('rerunHint').textContent=canRerun?'可重跑 '+eligible.length+' 项，已勾选 '+chosen.length+' 项（跨页保留）。确认后会新建批次，不覆盖原结果或人工修改。“全部”包含其他页和被筛选隐藏的已处理项。':'原队列运行时不可批量重跑。请先暂停并等待当前任务结束。';
    $('selectReady').disabled=!ready;$('selectNone').disabled=!ready;
    $('startBatch').disabled=!ready||!rows().some(t=>t.selected);
    $('pauseQueue').disabled=working||!current.has_active||current.status==='paused';
    $('resumeQueue').disabled=working||current.status!=='paused';
    $('retryFailed').disabled=working||!current.launched||!current.tasks.some(t=>['failed','partial'].includes(t.status));
    const downloadDisabled=working||current.has_active||!current.tasks.some(t=>t.job_id);
    $('downloadResults').disabled=downloadDisabled;$('downloadJoint').disabled=downloadDisabled;
    $('batchMode').disabled=working||current.tasks.length>0;
  }
  function draw(){
    if(!current)return;
    if(rerunOwner!==current.id){rerunIds.clear();pendingRerun=null;rerunOwner=current.id;page=1}
    $('taskSection').hidden=!current.tasks.length;$('batchIdentity').textContent=current.name+' · '+current.id;
    const failed=current.files.filter(f=>f.state==='failed');
    $('fileErrorsBox').hidden=!failed.length;
    $('fileErrors').textContent=failed.map(f=>f.relative_path+'：'+f.error).join('\n');
    const merged=rows(),unpaired=merged.filter(t=>!t.pdf_id&&t.mode==='auto-paper').length;
    const selected=merged.filter(t=>t.selected).length;
    $('pairingHint').textContent=(current.mode==='auto-pdf'?'共 '+merged.length+' 篇论文，选中 '+selected+' 项。':'共 '+merged.length+' 张图，选中 '+selected+' 项。')+(unpaired?'其中 '+unpaired+' 项待配对，默认不处理；可在“对应论文 PDF”栏选择或输入清单中的文件。':(current.mode==='auto-pdf'?'请先运行，再核对找到的图号、页码与底界。':'所有整图任务均已找到对应论文。'))+(current.failed_files?' 有 '+current.failed_files+' 个文件上传或校验失败，可展开查看原因。':'');
    const chips=$('summaryChips');chips.replaceChildren();
    for(const [key,title] of [['queued','排队'],['running','处理中'],['done','完成'],['partial','部分成功'],['failed','失败'],['skipped','未选择']]){
      const chip=node('span',title);chip.appendChild(node('strong',current.counts[key]||0));chips.appendChild(chip);
    }
    pdfByLabel=new Map();pdfLabelById=new Map();const pdfs=current.files.filter(f=>f.kind==='pdf'&&f.state==='ready'),names=new Map();
    for(const f of pdfs)names.set(f.relative_path,(names.get(f.relative_path)||0)+1);
    $('pdfChoices').replaceChildren();
    for(const f of pdfs){
      const label=f.relative_path+(names.get(f.relative_path)>1?' ['+f.id.slice(-6)+']':'');
      pdfByLabel.set(label,f.id);pdfLabelById.set(f.id,label);const option=node('option');option.value=label;$('pdfChoices').appendChild(option);
    }
    drawRows();drawControls();
    if(!uploading&&!working)notice(labels[current.status]||current.status,
      current.status==='paused'?(current.pause_reason||'当前任务完成后暂停；点击“继续队列”处理剩余项。'):
      current.status==='ready'?'请检查论文或图片任务，点击“开始批量处理”。':
      current.has_active?'任务逐个运行，失败项不影响后续处理。':
      current.launched?'可逐项打开核对结果，或统一打包下载。':'可以继续上传尚未传完的文件。',current.status==='failed');
  }
  function drawRows(){
    if(!current)return;
    const query=$('taskSearch').value.trim().toLowerCase(),filter=$('taskFilter').value;
    const byId=new Map(current.files.map(f=>[f.id,f]));
    const visible=rows().filter(t=>{
      if(filter==='unpaired'&&(t.pdf_id||t.mode!=='auto-paper'))return false;
      if(filter==='failed'&&!['failed','partial'].includes(t.status))return false;
      if(filter==='active'&&!['queued','running'].includes(t.status))return false;
      if(filter==='done'&&t.status!=='done')return false;
      return [byId.get(t.image_id)?.relative_path,byId.get(t.pdf_id)?.relative_path,t.message].join(' ').toLowerCase().includes(query);
    });
    const pages=Math.max(1,Math.ceil(visible.length/PAGE_SIZE));page=Math.min(page,pages);
    const body=$('taskRows'),nextRows=[],nextCache=new Map(),slice=visible.slice((page-1)*PAGE_SIZE,page*PAGE_SIZE);
    for(const t of visible.slice((page-1)*PAGE_SIZE,page*PAGE_SIZE)){
      const sourceFile=byId.get(t.image_id)||byId.get(t.pdf_id);
      const rerunCheck=!!(supportsRerun&&current.launched),checkEnabled=rerunCheck?rerunReady()&&eligibleForRerun(t):!current.launched;
      const checked=rerunCheck?rerunIds.has(t.id):t.selected;
      const cacheKey=current.id+'/'+t.id,structure=JSON.stringify([t.image_id,t.pdf_id,t.mode,checked,checkEnabled,t.status,t.attempt,t.has_result,t.job_id,t.pair_reason,t.automatic_navigation_summary,(t.survey_starts||[]).length,current.launched,current.status==='paused',working,supportsAdaptive]),cached=rowCache.get(cacheKey);
      if(cached?.structure===structure){cached.message.textContent=t.progress?.detail||t.message||(!t.pdf_id&&t.mode==='auto-paper'?'请指定论文后再勾选。':'');updateProgress(cached.progress,t);nextRows.push(cached.tr);nextCache.set(cacheKey,cached);continue}
      const tr=node('tr'),checkCell=node('td'),check=node('input');check.type='checkbox';check.checked=checked;check.disabled=!checkEnabled||working;
      check.setAttribute('aria-label',(rerunCheck?'重新处理 ':'处理 ')+sourceFile.relative_path);
      check.addEventListener('change',()=>{if(rerunCheck){if(check.checked)rerunIds.add(t.id);else rerunIds.delete(t.id);drawControls()}else{edits.set(t.id,{...edits.get(t.id),selected:check.checked});draw()}});checkCell.appendChild(check);
      const picture=node('td');picture.appendChild(node('span',sourceFile.relative_path,'path'));
      picture.appendChild(node('span',t.mode==='auto-pdf'?'仅PDF：自动选图':t.mode==='auto-paper'?'整图自动拆分':'已裁剪剖面取点','hint'));
      const pdfCell=node('td'),input=node('input');input.className='pdf-pair';input.setAttribute('list','pdfChoices');
      input.setAttribute('aria-label','对应论文 '+sourceFile.relative_path);
      input.placeholder=t.mode==='auto-raster'?'可选：选择对应论文':'待配对：选择对应 PDF';input.value=pdfLabelById.get(t.pdf_id)||'';input.disabled=current.launched||working;
      input.addEventListener('change',()=>{
        const value=input.value.trim(),id=pdfByLabel.get(value)||null;
        if(value&&!id){input.value=pdfLabelById.get(t.pdf_id)||'';notice('未找到对应论文','请从已上传的 PDF 清单中选择。',true);return}
        edits.set(t.id,{...edits.get(t.id),pdf_id:id,selected:!!id||t.mode==='auto-raster'});draw();
      });
      if(t.mode==='auto-pdf')pdfCell.append(node('span','从本论文自动找图'),node('span',t.pair_reason,'task-message'));
      else pdfCell.append(input,node('span',t.pair_reason,'task-message'));
      const status=node('td'),paused=current.status==='paused'&&t.status==='queued',message=node('span',t.progress?.detail||t.message||(!t.pdf_id&&t.mode==='auto-paper'?'请指定论文后再勾选。':''),'task-message'),progress=progressView(sourceFile.relative_path);status.append(node('span',paused?'排队已暂停':labels[t.status]||t.status,'task-state '+(paused?'paused':t.status)),progress.box,message);updateProgress(progress,t);
      if(t.attempt)status.appendChild(node('span','第 '+t.attempt+' 次处理','hint'));
      const actions=node('td','', 'task-actions');
      if(t.has_result||['done','partial'].includes(t.status)){
        const link=node('a','查看剖面结果','button primary small-button');link.href='/profiles?job='+encodeURIComponent(t.job_id);link.addEventListener('click',e=>{if(e&&(e.ctrlKey||e.metaKey||e.shiftKey||e.altKey))return;e?.preventDefault?.();profilesJob=t.job_id;$('taskProfiles').hidden=false;$('profilesTaskLabel').textContent=sourceFile.relative_path+' · '+t.job_id;$('profilesFrame').src=link.href+'&embedded=1';$('profilesSeparate').href=link.href;$('taskProfiles').scrollIntoView?.({behavior:'smooth',block:'start'})});actions.appendChild(link);
        if(t.mode==='auto-pdf'){const source=node('a','核对选图','button small-button');source.href='/results/'+encodeURIComponent(t.job_id)+'/pdf_discovery_review.html';source.target='_blank';source.rel='noopener';actions.appendChild(source)}
        if(supportsAdaptive){const recalc=node('button','重新计算','small-button');recalc.type='button';recalc.disabled=working||current.has_active;recalc.addEventListener('click',()=>act('正在安排重新计算…',async()=>{current=await request(endpoint('reprocess'),{task_ids:[t.id]});draw()}));actions.appendChild(recalc)}
        const auto=t.automatic_navigation_summary,count=(t.survey_starts||[]).length;status.appendChild(node('span',auto?'起点已自动查证：'+auto.located_count+' 条确定，'+(auto.approximate_count?auto.approximate_count+' 条估算，':'')+auto.unresolved_count+' 条未确定；依据及原因随最终点表导出。':count?'已复用有依据的起点记录。':'测线起点会随取点自动查证，无需单独操作。','task-message'));
      }
      if(['failed','partial'].includes(t.status)){
        const retry=node('button','重试此项','small-button');retry.type='button';retry.disabled=working;
        retry.addEventListener('click',()=>act('正在安排重试…',async()=>{current=await request(endpoint('retry'),{task_ids:[t.id]});draw()}));actions.appendChild(retry);
      }
      tr.append(checkCell,picture,pdfCell,status,actions);nextRows.push(tr);nextCache.set(cacheKey,{tr,structure,message,progress});
    }
    const keys=JSON.stringify([current.id,...slice.map(task=>task.id)]);
    if(keys!==renderedKeys){if(!nextRows.length){const tr=node('tr'),td=node('td','没有符合条件的任务。');td.colSpan=5;tr.appendChild(td);nextRows.push(tr)}body.replaceChildren(...nextRows)}
    else for(let index=0;index<nextRows.length;index++)if(nextRows[index]!==renderedRows[index])body.replaceChild(nextRows[index],renderedRows[index]);
    rowCache=nextCache;renderedRows=nextRows;renderedKeys=keys;
    $('pageInfo').textContent='第 '+page+' / '+pages+' 页 · '+visible.length+' 项，每页 '+PAGE_SIZE+' 项';
    $('previousPage').disabled=page<=1;$('nextPage').disabled=page>=pages;
  }
  async function act(title,fn){
    if(working)return;loadSequence++;pendingLoad?.controller?.abort();pendingLoad=null;updateBusy(true);notice(title);
    try{await fn()}catch(error){notice('操作未完成',error.message,true)}
    finally{updateBusy(false)}
  }
  async function upload(){
    if(working||!selection.size)return;
    historySelection++;loadSequence++;pendingLoad?.controller?.abort();pendingLoad=null;
    const chosenMode=$('batchMode').value;pauseRequested=false;uploading=true;updateBusy(true);$('uploadProgressBox').hidden=false;$('pauseUpload').disabled=false;
    try{
      const boot=await request('/api/bootstrap');token=boot.token;supportsAdaptive=!!boot.adaptive_thin_edges;supportsLightweight=boot.batch_lightweight_snapshots===true;
      if(!boot.bulk_import||!compatibleBuilds.has(boot.app_build))throw Error('当前连接的不是批量导入版，请重新运行“打开工具合集.cmd”。');
      if(current)current=await request('/api/batches/'+current.id);
      const pending=current?.files.filter(f=>f.state==='uploading')||[];
      const canResume=current&&!current.launched&&current.status==='uploading'&&pending.length>0&&pending.every(f=>selection.has(f.relative_path+'\n'+f.size));
      if(!canResume){
        const files=Array.from(selection.values()).map(f=>({name:f.name,relative_path:f.webkitRelativePath||f.name,size:f.size,last_modified:f.lastModified||0}));
        current=await request('/api/batches',{name:$('batchName').value,mode:chosenMode,files});edits.clear();
        try{localStorage.setItem('sediment_last_batch',current.id)}catch{}
      }
      const originals=current.files.filter(f=>f.state==='uploading'),total=originals.reduce((n,f)=>n+f.size,0);
      let completed=0;notice('正在批量上传',chosenMode==='auto-pdf'?'只需论文PDF；上传后生成论文任务。':'上传完成后自动生成配对清单。');
      for(let index=0;index<originals.length;index++){
        const f=originals[index],file=selection.get(f.relative_path+'\n'+f.size);
        if(!file)throw Error('请重新选择尚未传完的文件：'+f.relative_path);
        let offset=f.offset;
        $('uploadFileName').textContent='文件 '+(index+1)+' / '+originals.length+' · '+f.relative_path;
        while(offset<f.size&&!pauseRequested){
          const part=file.slice(offset,Math.min(offset+CHUNK,f.size));
          try{
            const reply=await request(endpoint('files/'+f.id+'/chunk'),undefined,{binary:part,headers:{'X-Upload-Offset':String(offset)}});
            offset=reply.offset;
          }catch(error){
            const server=await request('/api/batches/'+current.id);offset=server.files.find(x=>x.id===f.id).offset;
            current=server;throw Error(error.message+' 已收到的部分已保留，点击上传可继续。');
          }
          $('uploadProgress').value=100*(completed+offset)/Math.max(1,total);
          $('uploadDetail').textContent=size(completed+offset)+' / '+size(total);
        }
        if(pauseRequested)break;
        if(f.kind==='archive')notice('正在展开 ZIP',f.relative_path+'：提取其中的 PDF 和剖面图片。');
        try{await request(endpoint('files/'+f.id+'/commit'),{})}
        catch(error){notice('一个文件未通过检查',f.relative_path+'：'+error.message+'；继续上传其他文件。',true)}
        completed+=f.size;
      }
      await load(current.id);
      if(pauseRequested)notice('上传已暂停','已接收的数据保留，点击上传可继续。');
      else{
        current=await request(endpoint('plan'),{mode:current.mode||chosenMode});edits.clear();draw();
        notice('任务清单已生成',current.mode==='auto-pdf'?'点击“开始批量处理”，程序将在每篇论文中检索、裁图并提取底界。':'请检查对应论文，再点击“开始批量处理”。');
      }
      refreshHistory(true).catch(()=>{});
    }catch(error){notice('上传未完成',error.message,true)}
    finally{uploading=false;$('pauseUpload').disabled=true;updateBusy(false)}
  }
  async function download(kind){
    await act('正在打包下载…',async()=>{
      const boot=await request('/api/bootstrap');
      if(boot.app_build!==EXPECTED&&boot.app_build!=='auto-graticule-endpoints-v63')throw Error('请在当前论文处理结束后重新启动服务，再使用自动测线配准导出。');
      const result=await request(endpoint('package'),{kind});
      const link=node('a',kind==='joint'?'下载最终点表 ZIP':'下载已生成的核对结果 ZIP','button');
      link.href=result.url;link.download=result.filename;$('downloadLinks').appendChild(link);link.click();
      notice('下载包已生成','包含每项独立结果及批次状态汇总；如未自动下载，可点击下方链接。');
    });
  }
  $('newBatch').addEventListener('click',()=>{if(working)return;historySelection++;loadSequence++;pendingLoad?.controller?.abort();pendingLoad=null;selection.clear();current=null;edits.clear();page=1;$('taskSection').hidden=true;$('taskProfiles').hidden=true;$('profilesFrame').src='about:blank';profilesJob='';$('uploadProgressBox').hidden=true;$('fileInput').value='';$('folderInput').value='';$('selectionInfo').textContent='已清空当前选择，已有批次及结果仍保留。';$('batchMode').disabled=false;$('uploadBatch').disabled=true;try{localStorage.removeItem('sediment_last_batch')}catch{}notice('准备新批次','请选择要导入的文件、文件夹或 ZIP。')});
  $('chooseFiles').addEventListener('click',()=>$('fileInput').click());$('chooseFolder').addEventListener('click',()=>$('folderInput').click());
  $('fileInput').addEventListener('change',()=>choose($('fileInput').files));$('folderInput').addEventListener('change',()=>choose($('folderInput').files));
  $('dropzone').addEventListener('dragover',e=>{e.preventDefault();$('dropzone').classList.add('drag')});
  $('dropzone').addEventListener('dragleave',()=>$('dropzone').classList.remove('drag'));
  $('dropzone').addEventListener('drop',e=>{e.preventDefault();$('dropzone').classList.remove('drag');choose(e.dataTransfer.files)});
  $('uploadBatch').addEventListener('click',upload);
  $('pauseUpload').addEventListener('click',()=>{pauseRequested=true;$('pauseUpload').disabled=true;notice('正在暂停上传','当前分块结束后暂停。')});
  $('selectReady').addEventListener('click',()=>{for(const t of rows())edits.set(t.id,{...edits.get(t.id),selected:!!t.pdf_id||t.mode==='auto-raster'});draw()});
  $('selectNone').addEventListener('click',()=>{for(const t of rows())edits.set(t.id,{...edits.get(t.id),selected:false});draw()});
  $('startBatch').addEventListener('click',()=>act('正在加入处理队列…',async()=>{
    if(edits.size){current=await request(endpoint('assign'),{tasks:rows().map(t=>({id:t.id,pdf_id:t.pdf_id,selected:t.selected}))});edits.clear()}
    current=await request(endpoint('start'),{});draw();refreshHistory(true).catch(()=>{});
  }));
  for(const [id,action] of [['pauseQueue','pause'],['resumeQueue','resume'],['retryFailed','retry']])
    $(id).addEventListener('click',()=>act('正在更新队列…',async()=>{current=await request(endpoint(action),{});draw()}));
  for(const [button,all] of [['rerunSelected',false],['rerunAll',true]])$(button).addEventListener('click',async()=>{
    if(working||!rerunReady())return;
    const ids=current.tasks.filter(t=>eligibleForRerun(t)&&(all||rerunIds.has(t.id))).map(t=>t.id);
    if(!ids.length||!window.confirm('将按当前规则重新处理「'+current.name+'」中的 '+ids.length+' 项'+(all?'（全部页，不受筛选限制）':'（仅勾选项）')+'。\n复用原文件，新结果另存；旧结果和人工核对保留在原批次，不会带入新结果。新结果会占用磁盘空间。确认开始？'))return;
    const scope=JSON.stringify([current.id,ids]);if(pendingRerun?.scope!==scope)pendingRerun={scope,key:crypto.randomUUID()};
    await act('正在创建重跑批次…',async()=>{
      const result=await request(endpoint('rerun-batch'),{task_ids:ids,request_id:pendingRerun.key,confirmed:true});
      $('taskSearch').value='';$('taskFilter').value='all';$('downloadLinks').replaceChildren();edits.clear();
      await load(result.id,{light:true});refreshHistory(true).catch(()=>{});notice('已新建重跑批次',result.count+' 项已安排处理。可在此查看每篇进度；原批次保持不变。');
    });
  });
  $('batchHistory').addEventListener('change',async()=>{
    const id=$('batchHistory').value;if(!id)return;
    if(working&&!historyLoading){$('batchHistory').value=current?.id||'';return}
    const selected=++historySelection;historyLoading=true;updateBusy(true);notice('正在读取批次…');
    try{edits.clear();selection.clear();await load(id,{light:true})}catch(error){if(selected===historySelection)notice('操作未完成',error.message,true)}
    finally{if(selected===historySelection){historyLoading=false;updateBusy(false)}}
  });
  $('batchHistory').addEventListener('focus',()=>{if(token)refreshHistory().catch(()=>{})});
  $('taskSearch').addEventListener('input',()=>{page=1;drawRows()});$('taskFilter').addEventListener('change',()=>{page=1;drawRows()});
  $('previousPage').addEventListener('click',()=>{page=Math.max(1,page-1);drawRows()});$('nextPage').addEventListener('click',()=>{page++;drawRows()});
  $('downloadJoint').addEventListener('click',()=>download('joint'));$('downloadResults').addEventListener('click',()=>download('results'));
  $('closeProfiles').addEventListener('click',()=>{$('taskProfiles').hidden=true});
  if(typeof window!=='undefined')window.addEventListener('message',event=>{
    if(event.origin!==location.origin||event.source!==$('profilesFrame').contentWindow||event.data?.type!=='sediment-profile-updated'||event.data.job_id!==profilesJob)return;
    $('downloadLinks').replaceChildren();if(current&&!working)act('起点已保存，正在更新任务…',async()=>{await load(current.id);notice('起点和拐点已关联','点击“下载联合点表”，获取对应点经纬度和后处理后的最新17列结果。')});
  });
  async function init(){
    const initialSelection=historySelection;let initialError=false;
    try{
      const boot=await request('/api/bootstrap');token=boot.token;supportsAdaptive=!!boot.adaptive_thin_edges;supportsLightweight=boot.batch_lightweight_snapshots===true;
      supportsRerun=boot.batch_rerun===true;
      if(!boot.bulk_import||!compatibleBuilds.has(boot.app_build))throw Error('当前服务版本较旧，请重新运行“打开工具合集.cmd”。');
      notice('正在读取批次记录','正在读取历史批次；数据较多时可能需要一些时间。');
      restoreDirectory();const history=refreshHistory(true).catch(error=>{initialError=true;if(!current&&initialSelection===historySelection)notice('历史目录暂未读完',error.message,true)});let last='';try{last=localStorage.getItem('sediment_last_batch')||''}catch{}
      if(last&&initialSelection===historySelection){try{await load(last,{light:true})}catch(error){initialError=true;if(initialSelection===historySelection)notice('上次批次暂时无法读取',error.message,true)}}
      await history;
      if(!current&&!initialError&&initialSelection===historySelection)notice('准备导入','选好文件后上传，再检查配对清单。');
    }catch(error){notice('本地服务未连接',error.message,true)}
  }
  setInterval(async()=>{
    if(!current?.launched||!current.has_active||working||polling)return;
    polling=true;
    try{await load(current.id,{light:true})}catch(error){notice('队列状态暂时无法读取',error.message,true)}finally{polling=false}
  },1800);
  init();
})();
