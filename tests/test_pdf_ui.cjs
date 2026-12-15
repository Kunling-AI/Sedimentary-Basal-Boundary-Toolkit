const fs=require('fs'),vm=require('vm'),assert=require('assert'),path=require('path');
const root=path.resolve(__dirname,'..'),html=fs.readFileSync(root+'/src/web/batch.html','utf8');
class Element{
  constructor(id){this.id=id;this.value='';this.textContent='';this.children=[];this.handlers={};this.disabled=false;this.hidden=false;this.checked=false;this.files=[];this.style={};this.classList={add(){},remove(){}};this.attrs={}}
  appendChild(x){this.children.push(x)}append(...x){this.children.push(...x)}replaceChildren(...children){this.children=[...children]}replaceChild(next,old){this.children[this.children.indexOf(old)]=next}
  addEventListener(k,f){this.handlers[k]=f}setAttribute(k,v){this.attrs[k]=v}removeAttribute(k){delete this.attrs[k]}
  click(){this.clicked=true;if(this.handlers.click)return this.handlers.click()}
}
const elements={};for(const hit of html.matchAll(/id="([^"]+)"/g))elements[hit[1]]=new Element(hit[1]);
elements.batchMode.value='auto-pdf';elements.taskFilter.value='all';
const calls=[],customLoads=new Map();let server=null,poll,batchGate=null;
function waitFor(promise,signal){if(!signal)return promise;return new Promise((resolve,reject)=>{const abort=()=>reject(Object.assign(Error('Aborted test request'),{name:'AbortError'}));if(signal.aborted){abort();return}signal.addEventListener('abort',abort,{once:true});promise.then(value=>{signal.removeEventListener('abort',abort);resolve(value)},error=>{signal.removeEventListener('abort',abort);reject(error)})})}
function publicBatch(){const counts={};for(const status of ['ready','queued','running','done','partial','failed','skipped'])counts[status]=server.tasks.filter(t=>t.status===status).length;
return {...server,counts,has_active:server.tasks.some(t=>['queued','running'].includes(t.status)),failed_files:0}}
const fetch=async(url,args={})=>{
  const binary=args.headers?.['Content-Type']==='application/octet-stream',data=args.body&&!binary?JSON.parse(args.body):null;
  calls.push({url,data,binary,args});
  if(customLoads.has(url)){const value=await waitFor(customLoads.get(url),args.signal);return {ok:true,json:async()=>JSON.parse(JSON.stringify(value))}}
  let value;
  if(url==='/api/bootstrap')value={token:'local',bulk_import:true,app_build:JSON.parse(fs.readFileSync(root+'/config/application.json','utf8')).app_build};
  else if(url==='/api/batches'&&!data)value={batches:[]};
  else if(url==='/api/batches'){
    server={id:'batch',name:'test',mode:data.mode,status:'uploading',launched:false,tasks:[],files:data.files.map((f,i)=>({...f,id:'f'+i,kind:f.name.endsWith('.pdf')?'pdf':'image',state:'uploading',offset:0}))};value=publicBatch();
  }else if(url==='/api/batches/batch'){if(batchGate)await waitFor(batchGate,args.signal);value=publicBatch()}
  else if(url.endsWith('/chunk')){
    const id=url.split('/')[5],f=server.files.find(f=>f.id===id);
    assert.equal(Number(args.headers['X-Upload-Offset']),f.offset);assert(args.body.size<=4*1024*1024);
    f.offset+=args.body.size;value={offset:f.offset};
  }else if(url.endsWith('/commit')){server.files.find(f=>f.id===url.split('/')[5]).state='ready';value={state:'ready'}}
  else if(url.endsWith('/plan')){
    assert.equal(data.mode,'auto-pdf');server.mode=data.mode;server.status='ready';
    server.tasks=server.files.filter(f=>f.kind==='pdf').map((f,i)=>({id:'t'+i,image_id:null,pdf_id:f.id,selected:true,status:'ready',attempt:0,mode:data.mode,pair_reason:'test',message:''}));
    value=publicBatch();
  }else if(url.endsWith('/assign')){
    for(const row of data.tasks)Object.assign(server.tasks.find(t=>t.id===row.id),row);value=publicBatch();
  }else if(url.endsWith('/start')){
    server.launched=true;server.status='queued';for(const t of server.tasks)t.status=t.selected?'queued':'skipped';value=publicBatch();
  }else if(url.endsWith('/pause')){server.status='paused';value=publicBatch()}
  else if(url.endsWith('/resume')){server.status='queued';value=publicBatch()}
  else if(url.endsWith('/retry')){server.status='queued';for(const t of server.tasks)if(['failed','partial'].includes(t.status))t.status='queued';value=publicBatch()}
  else if(url.endsWith('/package'))value={url:'/batch-results/batch/points_1.zip',filename:'all.zip'};
  else throw Error(url);
  return {ok:true,json:async()=>JSON.parse(JSON.stringify(value))};
};
const storage=new Map(),windowEvents={};elements.profilesFrame.contentWindow={};
const timers=new Map();let timerSequence=0;
const env={window:{addEventListener:(name,fn)=>windowEvents[name]=fn},location:{origin:'http://127.0.0.1:8892'},document:{getElementById:id=>elements[id],createElement:tag=>new Element(tag)},fetch,localStorage:{getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)},
  setInterval:fn=>{poll=fn},AbortController,setTimeout:(callback,delay)=>{const id=++timerSequence;timers.set(id,{callback,delay});return id},clearTimeout:id=>timers.delete(id),Map,Array,String,Number,Math,JSON,Error,Promise,console,encodeURIComponent};
vm.createContext(env);
const tick=()=>new Promise(r=>setImmediate(r));
const walk=element=>[element,...element.children.flatMap(walk)];
const progressBar=index=>walk(elements.taskRows.children[index]).find(element=>element.attrs.role==='progressbar');
function file(name,size,relative=name){return {name,size,webkitRelativePath:relative,lastModified:1,slice:(a,b)=>({size:b-a})}}
(async()=>{
  vm.runInContext(fs.readFileSync(root+'/src/web/batch.js','utf8'),env);await tick();await tick();
  assert(!calls.some(x=>x.data));assert(html.includes('webkitdirectory'));assert(html.includes('multiple'));
  elements.fileInput.files=[file('paper_a.pdf',100,'A/paper_a.pdf'),file('paper_b.pdf',4*1024*1024+100,'B/paper_b.pdf')];
  elements.fileInput.handlers.change();assert.equal(elements.uploadBatch.disabled,false);
  elements.batchMode.value='auto-pdf';await elements.uploadBatch.handlers.click();await tick();
  assert.equal(server.mode,'auto-pdf');assert.equal(server.tasks.length,2);
  assert(calls.some(c=>c.binary));assert(!calls.some(c=>c.data&&('files' in c.data)&&c.data.files.some(f=>'data' in f)));
  assert.equal(calls.filter(c=>c.binary&&c.url.includes('/f1/')).length,2);
  assert(elements.taskRows.children[0].children[2].children[0].textContent.includes('从本论文自动找图'));
  assert(server.tasks.every(t=>t.image_id===null&&t.pdf_id));
  assert.equal(elements.startBatch.disabled,false);
  await elements.startBatch.handlers.click();await tick();assert(server.launched);
  await elements.pauseQueue.handlers.click();assert.equal(server.status,'paused');
  await elements.resumeQueue.handlers.click();assert.equal(server.status,'queued');
  server.status='running';server.tasks[0].status='running';server.tasks[0].message='正在检索论文第 12/80 页';server.tasks[0].progress={schema:'job-progress-v1',stage:'discovery',stage_label:'论文找图',current:12,total:80,unit:'pages',percent:3,stage_percent:15,estimated:true,indeterminate:false,elapsed_seconds:123,stage_elapsed_seconds:105,last_update:'2026-11-27T10:02:03Z',heartbeat:'2026-11-27T10:02:05Z',detail:'正在检索论文第 12/80 页',failed_count:0};await poll();
  const activeRow=elements.taskRows.children[0],activeCheckbox=activeRow.children[0].children[0],activeTrack=progressBar(0);assert.equal(activeTrack.attrs['aria-valuenow'],'3');assert(activeTrack.attrs['aria-label'].includes('A/paper_a.pdf'));assert(walk(activeRow).some(element=>element.textContent==='12 / 80 页'));assert(walk(activeRow).some(element=>String(element.textContent).includes('已耗时 2分03秒')));assert(walk(activeRow).some(element=>String(element.textContent).includes('最近阶段更新 18:02:03')));
  const batchReads=()=>calls.filter(call=>call.url==='/api/batches/batch').length;let releasePoll;batchGate=new Promise(resolve=>{releasePoll=resolve});const beforeSlow=batchReads(),slowPoll=poll();await tick();await poll();await poll();assert.equal(batchReads(),beforeSlow+1,'overlapping polling ticks share one in-flight request');assert.strictEqual(elements.taskRows.children[0],activeRow);batchGate=null;releasePoll();await slowPoll;
  let rejectPoll;batchGate=new Promise((resolve,reject)=>{rejectPoll=reject});const failingPoll=poll();await tick();batchGate=null;rejectPoll(Error('Deferred polling failure'));await failingPoll;assert.strictEqual(elements.taskRows.children[0],activeRow,'failed polls preserve the last displayed progress');assert.equal(progressBar(0).attrs['aria-valuenow'],'3');const beforeRecovery=batchReads();await poll();assert.equal(batchReads(),beforeRecovery+1,'polling resumes after a rejected request');
  batchGate=new Promise(()=>{});const timedPoll=poll();await tick();const timeoutTimer=[...timers.values()].find(timer=>timer.delay===30000);assert(timeoutTimer);timeoutTimer.callback();await timedPoll;batchGate=null;assert.equal(progressBar(0).attrs['aria-valuenow'],'3');assert(elements.noticeDetail.textContent.includes('读取超时'));assert.equal(timers.size,0,'read timeout clears its timer');await poll();
  server.tasks[0].progress.elapsed_seconds=9000;server.tasks[0].progress.heartbeat='2026-11-27T10:02:08Z';await poll();assert.strictEqual(elements.taskRows.children[0],activeRow,'heartbeat polling keeps the same row');assert.strictEqual(elements.taskRows.children[0].children[0].children[0],activeCheckbox,'polling preserves focused controls');assert.strictEqual(progressBar(0),activeTrack);assert.equal(activeTrack.attrs['aria-valuenow'],'3','elapsed time must not increase the percentage');
  await elements.pauseQueue.handlers.click();assert.equal(server.tasks[0].status,'running');assert(walk(elements.taskRows.children[0]).some(element=>String(element.textContent).includes('当前仍在处理，完成后暂停下一项')));assert(walk(elements.taskRows.children[1]).some(element=>element.textContent==='排队已暂停'));await elements.resumeQueue.handlers.click();
  delete server.tasks[0].progress;server.tasks[0].message='正在自动查证测线起点';await poll();assert(!('aria-valuenow' in progressBar(0).attrs),'legacy navigation remains indeterminate');assert(walk(elements.taskRows.children[0]).some(element=>element.textContent==='测线起点与定位查证'));assert(!walk(elements.taskRows.children[0]).some(element=>element.textContent==='整体约 99%'));assert(walk(elements.taskRows.children[0]).some(element=>String(element.textContent).startsWith('本页收到提示 ')));
  server.tasks[0].message='正在检索论文第 7/20 页';await poll();assert(walk(elements.taskRows.children[0]).some(element=>element.textContent==='7 / 20 页'));assert(!('aria-valuenow' in progressBar(0).attrs));server.tasks[0].message='已找到 6 幅图；正在提取 Fig4 第 2/5 条剖面';await poll();assert(walk(elements.taskRows.children[0]).some(element=>element.textContent==='2 / 5 面板'));
  server.tasks[0].status='partial';server.tasks[0].progress={schema:'job-progress-v1',stage_label:'整理与保存结果',percent:100,failed_count:2,last_update:null};await poll();assert.equal(progressBar(0).attrs['aria-valuenow'],'99','partial results never display 100%');assert(walk(elements.taskRows.children[0]).some(element=>String(element.textContent).includes('失败 2 项')));assert(walk(elements.taskRows.children[0]).some(element=>element.textContent==='阶段更新时间未记录'),'missing structured update time is never replaced by a browser observation');
  server.tasks[0].status='failed';server.tasks[1].status='done';server.tasks[1].job_id='job2';server.status='partial';
  await poll();assert.equal(elements.retryFailed.disabled,false);
  await elements.retryFailed.handlers.click();assert.equal(server.tasks[0].status,'queued');assert.equal(server.tasks[1].status,'done');
  server.tasks[0].status='done';server.tasks[0].job_id='job1';server.status='done';await poll();
  assert.equal(progressBar(0).attrs['aria-valuenow'],'100');const completedLink=elements.taskRows.children[0].children[4].children[0];elements.batchHistory.value='batch';await elements.batchHistory.handlers.change();await tick();const reloadedLink=elements.taskRows.children[0].children[4].children[0];await poll();assert.strictEqual(elements.taskRows.children[0].children[4].children[0],reloadedLink,'completed links remain stable without an action change');assert(completedLink.href===reloadedLink.href);assert(html.includes('prefers-reduced-motion'));
  assert(elements.taskRows.children[0].children[4].children.some(e=>e.href?.includes('/profiles?job=')));
  assert(elements.taskRows.children[0].children[4].children.some(e=>e.href?.includes('/pdf_discovery_review.html')));
  assert(!elements.downloadPoints);assert(!html.includes('原始提取点表'));await elements.downloadResults.handlers.click();assert(calls.some(c=>c.data?.kind==='results'));assert(!calls.some(c=>c.data?.kind==='points'));assert(elements.downloadLinks.children[0].clicked);
  const originLink=elements.taskRows.children[0].children[4].children.find(e=>e.href?.startsWith('/profiles?'));
  originLink.click();assert.equal(elements.taskProfiles.hidden,false);assert(elements.profilesFrame.src.includes('job=job1&embedded=1'));
  await elements.downloadJoint.handlers.click();assert(calls.some(c=>c.data?.kind==='joint'));assert(elements.downloadLinks.children.at(-1).clicked);
  const beforeMessages=calls.length;
  windowEvents.message({origin:'https://foreign.example',source:elements.profilesFrame.contentWindow,data:{type:'sediment-profile-updated',job_id:'job1'}});
  assert.equal(calls.length,beforeMessages);
  windowEvents.message({origin:'http://127.0.0.1:8892',source:elements.profilesFrame.contentWindow,data:{type:'sediment-profile-updated',job_id:'job1'}});
  await tick();await tick();assert(calls.length>beforeMessages);assert.equal(elements.downloadLinks.children.length,0);
  elements.closeProfiles.click();assert.equal(elements.taskProfiles.hidden,true);

  // Large task lists render 50 rows at a time instead of thousands of form controls.
  server.tasks=Array.from({length:301},(_,i)=>({...server.tasks[i%2],id:'many'+i}));server.tasks[0].status='queued';server.status='running';
  // Force a load through the persisted batch history selection.
  elements.batchHistory.value='batch';await elements.batchHistory.handlers.change();await tick();
  assert.equal(elements.taskRows.children.length,50);
  elements.nextPage.handlers.click();assert(elements.pageInfo.textContent.includes('2 / 7'));
  const historyBatch=publicBatch();let releaseOlder,releaseNewer;
  customLoads.set('/api/batches/history_old',new Promise(resolve=>{releaseOlder=resolve}));customLoads.set('/api/batches/history_new',new Promise(resolve=>{releaseNewer=resolve}));
  elements.batchHistory.value='history_old';const olderSelection=elements.batchHistory.handlers.change();await tick();elements.batchHistory.value='history_new';const newerSelection=elements.batchHistory.handlers.change();await tick();
  assert(calls.find(call=>call.url==='/api/batches/history_old').args.signal.aborted,'switching history cancels the previous read');releaseNewer({...historyBatch,id:'history_new',name:'Newest chosen batch'});await newerSelection;assert(elements.batchIdentity.textContent.includes('history_new'));assert.equal(elements.batchHistory.value,'history_new');
  releaseOlder({...historyBatch,id:'history_old',name:'Older delayed batch'});await olderSelection;assert(elements.batchIdentity.textContent.includes('history_new'),'a late older response must not replace the newest selection');assert.equal(elements.batchHistory.value,'history_new');assert.equal(storage.get('sediment_last_batch'),'history_new');
  elements.newBatch.handlers.click();assert.equal(elements.taskSection.hidden,true);assert.equal(elements.uploadBatch.disabled,true);
  const startupElements={};for(const hit of html.matchAll(/id="([^"]+)"/g))startupElements[hit[1]]=new Element(hit[1]);startupElements.taskFilter.value='all';const startupCalls=[],startupRequests=[],startupStorage=new Map([['sediment_last_batch','default_old'],['sediment_batch_directory_v1',JSON.stringify({schema:'batch-directory-v1',items:[{id:'default_old',name:'Cached directory only',created_at:'2026-11-26',status:'done'}]})]]);let releaseHistory,releaseDefault;
  const delayedHistory=new Promise(resolve=>{releaseHistory=resolve}),delayedDefault=new Promise(resolve=>{releaseDefault=resolve}),startupBatch={...historyBatch,id:'manual_new',name:'Manually chosen during startup',tasks:historyBatch.tasks.map((task,index)=>index===0?{...task,status:'done',has_result:true,survey_starts:[{longitude_deg_e:120,latitude_deg_n:30}],automatic_navigation_summary:{located_count:1,unresolved_count:0}}:index===1?{...task,status:'queued'}:task)};let startupSnapshot=startupBatch,startupPoll;
  const startupFetch=async(url,args={})=>{startupCalls.push(url);startupRequests.push({url,args});let value;if(url==='/api/bootstrap')value={token:'test',bulk_import:true,batch_lightweight_snapshots:true,app_build:JSON.parse(fs.readFileSync(root+'/config/application.json','utf8')).app_build};else if(url==='/api/batches')value=await waitFor(delayedHistory,args.signal);else if(url==='/api/batches/default_old?navigation=0')value=await waitFor(delayedDefault,args.signal);else if(url==='/api/batches/manual_new?navigation=0')value=startupSnapshot;else throw Error('Unexpected startup restore: '+url);return {ok:true,json:async()=>JSON.parse(JSON.stringify(value))}};
  const startupEnv={...env,window:{addEventListener(){}},document:{getElementById:id=>startupElements[id],createElement:tag=>new Element(tag)},fetch:startupFetch,setInterval:callback=>{startupPoll=callback},localStorage:{getItem:key=>startupStorage.get(key),setItem:(key,value)=>startupStorage.set(key,value),removeItem:key=>startupStorage.delete(key)}};
  vm.createContext(startupEnv);vm.runInContext(fs.readFileSync(root+'/src/web/batch.js','utf8'),startupEnv);await tick();await tick();assert.equal(startupElements.noticeTitle.textContent,'正在读取批次记录');assert(startupCalls.includes('/api/batches/default_old?navigation=0'),'last batch restoration starts before the directory finishes');assert(startupElements.batchHistory.children.some(option=>option.textContent.includes('目录缓存，状态待刷新')));assert(!startupElements.batchHistory.children.some(option=>option.textContent.includes('处理完成')),'directory cache never asserts cached task success');assert.equal(startupElements.taskRows.children.length,0,'directory cache does not create result rows');
  startupElements.batchHistory.value='manual_new';await startupElements.batchHistory.handlers.change();assert(startupElements.batchIdentity.textContent.includes('manual_new'),'a chosen batch displays while the directory request is still pending');assert(startupRequests.find(call=>call.url==='/api/batches/default_old?navigation=0').args.signal.aborted);releaseDefault({...historyBatch,id:'default_old',name:'Late default restore'});releaseHistory({batches:[{id:'manual_new',name:'Manual',created_at:'2026-11-27',status:'running'},{id:'default_old',name:'Old',created_at:'2026-11-26',status:'done'}]});await tick();await tick();assert.equal(startupCalls.filter(url=>url==='/api/batches/manual_new?navigation=0').length,1,'startup must not reissue a restore after a manual selection');assert(startupElements.batchIdentity.textContent.includes('manual_new'));assert.equal(startupElements.batchHistory.value,'manual_new');const cachedDirectory=JSON.parse(startupStorage.get('sediment_batch_directory_v1'));assert(cachedDirectory.items.every(item=>!('status' in item)&&!('tasks' in item)));const beforeFocus=startupCalls.length;startupElements.batchHistory.handlers.focus();await tick();assert.equal(startupCalls.length,beforeFocus,'fresh history directories are reused without another read');assert.equal(timers.size,0,'completed and cancelled reads clear timers');
  startupSnapshot={...startupBatch,lightweight:true,navigation_included:false,tasks:startupBatch.tasks.map(({survey_starts,automatic_navigation_summary,...task})=>task)};await startupPoll();assert(walk(startupElements.taskRows.children[0]).some(element=>String(element.textContent).includes('起点已自动查证：1 条确定')),'light snapshots do not erase known navigation fields');startupSnapshot.tasks[0]={...startupSnapshot.tasks[0],attempt:99,job_id:'new_attempt'};await startupPoll();assert(!walk(startupElements.taskRows.children[0]).some(element=>String(element.textContent).includes('起点已自动查证：1 条确定')),'a new attempt does not inherit navigation from an old job');assert(startupCalls.filter(url=>url.includes('manual_new')).every(url=>url.endsWith('?navigation=0')));assert.equal(timers.size,0);
  console.log('PASS PDF-only UI: PDF files without images, document task rows, queue controls, source-figure review, result downloads and pagination.');
})().catch(e=>{console.error(e);process.exitCode=1});
