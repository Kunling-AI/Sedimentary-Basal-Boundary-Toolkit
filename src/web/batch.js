'use strict';
(() => {
  const $=id=>document.getElementById(id), EXPECTED='20261114-paper-survey-location-v50', CHUNK=4*1024*1024, PAGE_SIZE=50;
  const compatibleBuilds=new Set([EXPECTED]);
  const supported=/\.(pdf|png|jpe?g|tiff?|bmp|zip)$/i;
  const labels={uploading:'正在上传',ready:'等待开始',queued:'等待处理',running:'正在处理',paused:'队列已暂停',
    done:'处理完成 · 请核对',partial:'部分成功 · 可重试',failed:'失败 · 可重试',skipped:'未选择处理'};
  let token='',current=null,selection=new Map(),edits=new Map(),working=false,uploading=false,pauseRequested=false,page=1,pdfByLabel=new Map(),pdfLabelById=new Map(),profilesJob='',supportsAdaptive=false;
  const node=(tag,text,cls)=>{const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e};
  const fileKey=f=>(f.webkitRelativePath||f.name).replace(/\\/g,'/')+'\n'+f.size;
  function notice(title,detail='',error=false){$('noticeTitle').textContent=title;$('noticeDetail').textContent=detail;$('batchNotice').className='status-box'+(error?' error':'')}
  async function request(url,data,options={}){
    const headers={'X-App-Token':token,...options.headers},args={headers};
    if(data!==undefined){args.method='POST';headers['Content-Type']='application/json';args.body=JSON.stringify(data)}
    if(options.binary){args.method='POST';headers['Content-Type']='application/octet-stream';args.body=options.binary}
    const response=await fetch(url,args);
    let body;try{body=await response.json()}catch{throw Error('本地服务返回无效内容，请重新运行“打开工具合集.cmd”。')}
    if(!response.ok)throw Error(body.error||'本地请求未完成。');
    return body;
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
    $('selectionInfo').textContent='已选择 '+selection.size+' 个文件：'+pdf+' 份 PDF、'+image+' 张图片、'+zip+' 个 ZIP，共 '+size(total)+(ignored?'；忽略 '+ignored+' 个其他文件':'')+'。';
    $('uploadBatch').disabled=selection.size===0;
    if(current?.launched){current=null;edits.clear();$('taskSection').hidden=true}
    $('batchMode').disabled=false;
    notice('文件已选择','点击上传，随后检查系统生成的论文与图片配对。');
  }
  function size(n){if(n>=1024**3)return (n/1024**3).toFixed(2)+' GB';if(n>=1024**2)return (n/1024**2).toFixed(1)+' MB';return Math.ceil(n/1024)+' KB'}
  async function refreshHistory(){
    const data=await request('/api/batches');const select=$('batchHistory');select.replaceChildren();
    const first=node('option','选择历史批次…');first.value='';select.appendChild(first);
    for(const b of data.batches){const option=node('option',b.name+' · '+b.created_at+' · '+(labels[b.status]||b.status));option.value=b.id;select.appendChild(option)}
    if(current)select.value=current.id;
  }
  async function load(id){
    current=await request('/api/batches/'+id);
    if(profilesJob&&!current.tasks.some(t=>t.job_id===profilesJob)){$('taskProfiles').hidden=true;$('profilesFrame').src='about:blank';profilesJob=''}
    try{localStorage.setItem('sediment_last_batch',id)}catch{}
    $('batchMode').value=current.mode||'auto-paper';draw();
    return current;
  }
  function drawControls(){
    const ready=!current.launched&&!working;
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
    $('taskSection').hidden=!current.tasks.length;$('batchIdentity').textContent=current.name+' · '+current.id;
    const failed=current.files.filter(f=>f.state==='failed');
    $('fileErrorsBox').hidden=!failed.length;
    $('fileErrors').textContent=failed.map(f=>f.relative_path+'：'+f.error).join('\n');
    const merged=rows(),unpaired=merged.filter(t=>!t.pdf_id&&t.mode==='auto-paper').length;
    const selected=merged.filter(t=>t.selected).length;
    $('pairingHint').textContent=(current.mode==='auto-pdf'?'共 '+merged.length+' 篇论文，选中 '+selected+' 项。每篇自动检索图注并裁出恢复剖面，无需额外图片。':'共 '+merged.length+' 张图，选中 '+selected+' 项。')+(unpaired?'其中 '+unpaired+' 项待配对，默认不处理；可在“对应论文 PDF”栏选择或输入清单中的文件。':(current.mode==='auto-pdf'?'请先运行，再核对找到的图号、页码与底界。':'所有整图任务均已找到对应论文。'))+(current.failed_files?' 有 '+current.failed_files+' 个文件上传或校验失败，可展开查看原因。':'');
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
      current.status==='paused'?'当前任务完成后暂停；点击“继续队列”处理剩余项。':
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
    const body=$('taskRows');body.replaceChildren();
    for(const t of visible.slice((page-1)*PAGE_SIZE,page*PAGE_SIZE)){
      const sourceFile=byId.get(t.image_id)||byId.get(t.pdf_id);
      const tr=node('tr'),checkCell=node('td'),check=node('input');check.type='checkbox';check.checked=t.selected;check.disabled=current.launched||working;
      check.setAttribute('aria-label','处理 '+sourceFile.relative_path);
      check.addEventListener('change',()=>{edits.set(t.id,{...edits.get(t.id),selected:check.checked});draw()});checkCell.appendChild(check);
      const picture=node('td');picture.appendChild(node('span',sourceFile.relative_path,'path'));
      picture.appendChild(node('span',t.mode==='auto-pdf'?'仅PDF：自动查找恢复剖面':t.mode==='auto-paper'?'整图自动拆分':'已裁剪剖面取点','hint'));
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
      const status=node('td');status.append(node('span',labels[t.status]||t.status,'task-state '+t.status),node('span',t.message||(!t.pdf_id&&t.mode==='auto-paper'?'请指定论文后再勾选。':''),'task-message'));
      if(t.attempt)status.appendChild(node('span','第 '+t.attempt+' 次处理','hint'));
      const actions=node('td','', 'task-actions');
      if(t.has_result||['done','partial'].includes(t.status)){
        const link=node('a','查看剖面结果','button primary small-button');link.href='/profiles?job='+encodeURIComponent(t.job_id);link.addEventListener('click',e=>{if(e&&(e.ctrlKey||e.metaKey||e.shiftKey||e.altKey))return;e?.preventDefault?.();profilesJob=t.job_id;$('taskProfiles').hidden=false;$('profilesTaskLabel').textContent=sourceFile.relative_path+' · '+t.job_id;$('profilesFrame').src=link.href+'&embedded=1';$('profilesSeparate').href=link.href;$('taskProfiles').scrollIntoView?.({behavior:'smooth',block:'start'})});actions.appendChild(link);
        if(t.mode==='auto-pdf'){const source=node('a','核对选图','button small-button');source.href='/results/'+encodeURIComponent(t.job_id)+'/pdf_discovery_review.html';source.target='_blank';source.rel='noopener';actions.appendChild(source)}
        if(supportsAdaptive){const recalc=node('button','按新规则重算','small-button');recalc.type='button';recalc.disabled=working||current.has_active;recalc.addEventListener('click',()=>act('正在安排薄层与边框重新提取…',async()=>{current=await request(endpoint('reprocess'),{task_ids:[t.id]});draw()}));actions.appendChild(recalc)}
        const auto=t.automatic_navigation_summary,count=(t.survey_starts||[]).length;status.appendChild(node('span',auto?'起点已自动查证：'+auto.located_count+' 条确定，'+(auto.approximate_count?auto.approximate_count+' 条估算，':'')+auto.unresolved_count+' 条未确定；依据及原因随最终点表导出。':count?'已复用有依据的起点记录。':'测线起点会随取点自动查证，无需单独操作。','task-message'));
      }
      if(['failed','partial'].includes(t.status)){
        const retry=node('button','重试此项','small-button');retry.type='button';retry.disabled=working;
        retry.addEventListener('click',()=>act('正在安排重试…',async()=>{current=await request(endpoint('retry'),{task_ids:[t.id]});draw()}));actions.appendChild(retry);
      }
      tr.append(checkCell,picture,pdfCell,status,actions);body.appendChild(tr);
    }
    if(!visible.length){const tr=node('tr'),td=node('td','没有符合条件的任务。');td.colSpan=5;tr.appendChild(td);body.appendChild(tr)}
    $('pageInfo').textContent='第 '+page+' / '+pages+' 页 · '+visible.length+' 项，每页 '+PAGE_SIZE+' 项';
    $('previousPage').disabled=page<=1;$('nextPage').disabled=page>=pages;
  }
  async function act(title,fn){
    if(working)return;updateBusy(true);notice(title);
    try{await fn()}catch(error){notice('操作未完成',error.message,true)}
    finally{updateBusy(false)}
  }
  async function upload(){
    if(working||!selection.size)return;
    const chosenMode=$('batchMode').value;pauseRequested=false;uploading=true;updateBusy(true);$('uploadProgressBox').hidden=false;$('pauseUpload').disabled=false;
    try{
      const boot=await request('/api/bootstrap');token=boot.token;supportsAdaptive=!!boot.adaptive_thin_edges;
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
      await refreshHistory();
    }catch(error){notice('上传未完成',error.message,true)}
    finally{uploading=false;$('pauseUpload').disabled=true;updateBusy(false)}
  }
  async function download(kind){
    await act('正在打包下载…',async()=>{
      const result=await request(endpoint('package'),{kind});
      const link=node('a',kind==='joint'?'下载最终点表 ZIP':'下载已生成的核对结果 ZIP','button');
      link.href=result.url;link.download=result.filename;$('downloadLinks').appendChild(link);link.click();
      notice('下载包已生成','包含每项独立结果及批次状态汇总；如未自动下载，可点击下方链接。');
    });
  }
  $('newBatch').addEventListener('click',()=>{if(working)return;selection.clear();current=null;edits.clear();page=1;$('taskSection').hidden=true;$('taskProfiles').hidden=true;$('profilesFrame').src='about:blank';profilesJob='';$('uploadProgressBox').hidden=true;$('fileInput').value='';$('folderInput').value='';$('selectionInfo').textContent='已清空当前选择，已有批次及结果仍保留。';$('batchMode').disabled=false;$('uploadBatch').disabled=true;try{localStorage.removeItem('sediment_last_batch')}catch{}notice('准备新批次','请选择要导入的文件、文件夹或 ZIP。')});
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
    current=await request(endpoint('start'),{});draw();await refreshHistory();
  }));
  for(const [id,action] of [['pauseQueue','pause'],['resumeQueue','resume'],['retryFailed','retry']])
    $(id).addEventListener('click',()=>act('正在更新队列…',async()=>{current=await request(endpoint(action),{});draw()}));
  $('batchHistory').addEventListener('change',()=>{const id=$('batchHistory').value;if(id)act('正在读取批次…',async()=>{edits.clear();selection.clear();await load(id)})});
  $('taskSearch').addEventListener('input',()=>{page=1;drawRows()});$('taskFilter').addEventListener('change',()=>{page=1;drawRows()});
  $('previousPage').addEventListener('click',()=>{page=Math.max(1,page-1);drawRows()});$('nextPage').addEventListener('click',()=>{page++;drawRows()});
  $('downloadJoint').addEventListener('click',()=>download('joint'));$('downloadResults').addEventListener('click',()=>download('results'));
  $('closeProfiles').addEventListener('click',()=>{$('taskProfiles').hidden=true});
  if(typeof window!=='undefined')window.addEventListener('message',event=>{
    if(event.origin!==location.origin||event.source!==$('profilesFrame').contentWindow||event.data?.type!=='sediment-profile-updated'||event.data.job_id!==profilesJob)return;
    $('downloadLinks').replaceChildren();if(current&&!working)act('起点已保存，正在更新任务…',async()=>{await load(current.id);notice('起点和拐点已关联','点击“下载联合点表”，获取对应点经纬度和后处理后的最新17列结果。')});
  });
  async function init(){
    try{
      const boot=await request('/api/bootstrap');token=boot.token;supportsAdaptive=!!boot.adaptive_thin_edges;
      if(!boot.bulk_import||!compatibleBuilds.has(boot.app_build))throw Error('当前服务版本较旧，请重新运行“打开工具合集.cmd”。');
      await refreshHistory();let last='';try{last=localStorage.getItem('sediment_last_batch')||''}catch{}
      if(last){try{await load(last)}catch{}}
    }catch(error){notice('本地服务未连接',error.message,true)}
  }
  setInterval(async()=>{
    if(!current?.launched||!current.has_active||working)return;
    try{await load(current.id)}catch(error){notice('队列状态暂时无法读取',error.message,true)}
  },1800);
  init();
})();
