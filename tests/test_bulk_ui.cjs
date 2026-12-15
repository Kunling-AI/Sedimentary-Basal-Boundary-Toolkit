const fs=require('fs'),vm=require('vm'),assert=require('assert'),path=require('path');
const root=path.resolve(__dirname,'..'),html=fs.readFileSync(root+'/src/web/batch.html','utf8');
class Element{
  constructor(id){this.id=id;this.value='';this.textContent='';this.children=[];this.handlers={};this.disabled=false;this.hidden=false;this.checked=false;this.files=[];this.style={};this.classList={add(){},remove(){}};this.attrs={}}
  appendChild(x){this.children.push(x)}append(...x){this.children.push(...x)}replaceChildren(...children){this.children=[...children]}replaceChild(next,old){this.children[this.children.indexOf(old)]=next}
  addEventListener(k,f){this.handlers[k]=f}setAttribute(k,v){this.attrs[k]=v}removeAttribute(k){delete this.attrs[k]}
  click(){this.clicked=true;if(this.handlers.click)return this.handlers.click()}
}
const elements={};for(const hit of html.matchAll(/id="([^"]+)"/g))elements[hit[1]]=new Element(hit[1]);
elements.batchMode.value='auto-paper';elements.taskFilter.value='all';
const calls=[];let server=null,poll,confirmed=false;
function publicBatch(){const counts={};for(const status of ['ready','queued','running','done','partial','failed','skipped'])counts[status]=server.tasks.filter(t=>t.status===status).length;
return {...server,counts,has_active:server.tasks.some(t=>['queued','running'].includes(t.status)),failed_files:0}}
const fetch=async(url,args={})=>{
  const binary=args.headers?.['Content-Type']==='application/octet-stream',data=args.body&&!binary?JSON.parse(args.body):null;
  calls.push({url,data,binary,args});
  let value;
  if(url==='/api/bootstrap')value={token:'local',bulk_import:true,batch_rerun:true,adaptive_thin_edges:true,app_build:JSON.parse(fs.readFileSync(root+'/config/application.json','utf8')).app_build};
  else if(url==='/api/batches'&&!data)value={batches:[]};
  else if(url==='/api/batches'){
    server={id:'batch',name:'test',mode:data.mode,status:'uploading',launched:false,tasks:[],files:data.files.map((f,i)=>({...f,id:'f'+i,kind:f.name.endsWith('.pdf')?'pdf':'image',state:'uploading',offset:0}))};value=publicBatch();
  }else if(url==='/api/batches/batch'||url==='/api/batches/rerun')value=publicBatch();
  else if(url.endsWith('/rerun-batch')){server={...server,id:'rerun',status:'queued',tasks:server.tasks.filter(t=>data.task_ids.includes(t.id)).map(t=>({...t,status:'queued',job_id:null}))};value={id:'rerun',count:server.tasks.length}}
  else if(url.endsWith('/chunk')){
    const id=url.split('/')[5],f=server.files.find(f=>f.id===id);
    assert.equal(Number(args.headers['X-Upload-Offset']),f.offset);assert(args.body.size<=4*1024*1024);
    f.offset+=args.body.size;value={offset:f.offset};
  }else if(url.endsWith('/commit')){server.files.find(f=>f.id===url.split('/')[5]).state='ready';value={state:'ready'}}
  else if(url.endsWith('/plan')){
    assert.equal(data.mode,'auto-raster');server.mode=data.mode;server.status='ready';
    server.tasks=server.files.filter(f=>f.kind==='image').map((f,i)=>({id:'t'+i,image_id:f.id,pdf_id:'f0',selected:true,status:'ready',attempt:0,mode:data.mode,pair_reason:'test',message:''}));
    value=publicBatch();
  }else if(url.endsWith('/assign')){
    for(const row of data.tasks)Object.assign(server.tasks.find(t=>t.id===row.id),row);value=publicBatch();
  }else if(url.endsWith('/start')){
    server.launched=true;server.status='queued';for(const t of server.tasks)t.status=t.selected?'queued':'skipped';value=publicBatch();
  }else if(url.endsWith('/pause')){server.status='paused';value=publicBatch()}
  else if(url.endsWith('/resume')){server.status='queued';value=publicBatch()}
  else if(url.endsWith('/retry')){server.status='queued';for(const t of server.tasks)if(['failed','partial'].includes(t.status))t.status='queued';value=publicBatch()}
  else if(url.endsWith('/reprocess')){for(const t of server.tasks)if(data.task_ids.includes(t.id))t.status='queued';server.status='queued';value=publicBatch()}
  else if(url.endsWith('/package'))value={url:'/batch-results/batch/points_1.zip',filename:'all.zip'};
  else throw Error(url);
  return {ok:true,json:async()=>JSON.parse(JSON.stringify(value))};
};
const storage=new Map();
const env={document:{getElementById:id=>elements[id],createElement:tag=>new Element(tag)},fetch,localStorage:{getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)},
  window:{addEventListener(){},confirm:()=>confirmed},crypto:require('crypto'),setInterval:fn=>{poll=fn},Map,Array,String,Number,Math,JSON,Error,Promise,console,encodeURIComponent};
vm.createContext(env);
const tick=()=>new Promise(r=>setImmediate(r));
function file(name,size,relative=name){return {name,size,webkitRelativePath:relative,lastModified:1,slice:(a,b)=>({size:b-a})}}
(async()=>{
  vm.runInContext(fs.readFileSync(root+'/src/web/batch.js','utf8'),env);await tick();await tick();
  assert(!elements.downloadPoints);assert(!html.includes('原始提取点表'));for(const hit of fs.readFileSync(root+'/src/web/batch.js','utf8').matchAll(/\$\('([^']+)'\)/g))assert(elements[hit[1]],'missing control '+hit[1]);
  assert(!calls.some(x=>x.data));assert(html.includes('webkitdirectory'));assert(html.includes('multiple'));
  elements.fileInput.files=[file('paper.pdf',100,'A/paper.pdf'),file('one.png',4*1024*1024+100,'A/one.png'),file('two.png',100,'A/two.png')];
  elements.fileInput.handlers.change();assert.equal(elements.uploadBatch.disabled,false);
  elements.batchMode.value='auto-raster';await elements.uploadBatch.handlers.click();await tick();
  assert.equal(server.mode,'auto-raster');assert.equal(server.tasks.length,2);
  assert(calls.some(c=>c.binary));assert(!calls.some(c=>c.data&&('files' in c.data)&&c.data.files.some(f=>'data' in f)));
  assert.equal(calls.filter(c=>c.binary&&c.url.includes('/f1/')).length,2);
  assert.equal(elements.taskRows.children[0].children[2].children[0].disabled,false,'pairing remains editable after upload');
  assert.equal(elements.startBatch.disabled,false);
  await elements.startBatch.handlers.click();await tick();assert(server.launched);assert(elements.downloadJoint.disabled&&elements.downloadResults.disabled);
  await elements.pauseQueue.handlers.click();assert.equal(server.status,'paused');
  await elements.resumeQueue.handlers.click();assert.equal(server.status,'queued');
  server.tasks[0].status='failed';server.tasks[1].status='done';server.tasks[1].job_id='job2';server.status='partial';
  await poll();assert.equal(elements.retryFailed.disabled,false);
  await elements.retryFailed.handlers.click();assert.equal(server.tasks[0].status,'queued');assert.equal(server.tasks[1].status,'done');
  server.tasks[0].status='done';server.tasks[0].job_id='job1';server.status='done';await poll();
  server.tasks[0].mode='auto-pdf';elements.batchHistory.value='batch';await elements.batchHistory.handlers.change();await tick();
  const actions=elements.taskRows.children[0].children[4];assert.equal(actions.className,'task-actions');
  assert.deepEqual(actions.children.map(e=>e.textContent),['查看剖面结果','核对选图','重新计算']);
  assert(fs.readFileSync(root+'/使用说明_先读我.txt','utf8').includes('点击「重新计算」'));
  assert(actions.children[0].className.includes('primary'));assert(html.includes('margin-bottom:10px'));
  let prevented=false;actions.children[0].handlers.click({preventDefault(){prevented=true}});
  assert(prevented);assert.equal(elements.taskProfiles.hidden,false);assert.equal(elements.profilesFrame.src,'/profiles?job=job1&embedded=1');assert.equal(elements.profilesSeparate.href,'/profiles?job=job1');
  prevented=false;actions.children[0].handlers.click({ctrlKey:true,preventDefault(){prevented=true}});assert(!prevented,'modifier click preserves native new-tab navigation');
  assert.equal(actions.children[1].href,'/results/job1/pdf_discovery_review.html');
  elements.closeProfiles.handlers.click();assert.equal(elements.taskProfiles.hidden,true);
  assert(!elements.downloadJoint.disabled&&!elements.downloadResults.disabled);await elements.downloadJoint.handlers.click();await elements.downloadResults.handlers.click();assert(calls.some(c=>c.data?.kind==='joint'));assert(calls.some(c=>c.data?.kind==='results'));assert(!calls.some(c=>c.data?.kind==='points'));assert(elements.downloadLinks.children.every(link=>link.clicked));
  const reprocess=elements.taskRows.children[0].children.flatMap(e=>e.children).find(e=>e.textContent==='重新计算');assert(reprocess&&!reprocess.disabled);await reprocess.handlers.click();assert(calls.some(c=>c.url.endsWith('/reprocess')&&c.data.task_ids[0]==='t0'));assert.equal(server.tasks[0].status,'queued');assert.equal(server.tasks[1].status,'done');
  // Large task lists render 50 rows at a time instead of thousands of form controls.
  server.tasks=Array.from({length:301},(_,i)=>({...server.tasks[i%2],id:'many'+i}));server.tasks[0].status='queued';server.status='running';
  // Force a load through the persisted batch history selection.
  elements.batchHistory.value='batch';await elements.batchHistory.handlers.change();await tick();
  assert.equal(elements.taskRows.children.length,50);
  elements.nextPage.handlers.click();assert(elements.pageInfo.textContent.includes('2 / 7'));
  assert(elements.rerunAll.disabled);server.status='paused';await elements.batchHistory.handlers.change();await tick();
  const checkbox=elements.taskRows.children[1].children[0].children[0];checkbox.checked=true;checkbox.handlers.change();assert(!elements.rerunSelected.disabled);
  await elements.rerunAll.handlers.click();assert(!calls.some(c=>c.url.endsWith('/rerun-batch')),'cancel must not queue anything');
  elements.previousPage.handlers.click();confirmed=true;await elements.rerunSelected.handlers.click();
  const sent=calls.find(c=>c.url.endsWith('/rerun-batch'));assert.deepEqual(sent.data.task_ids,['many51']);assert(sent.data.confirmed);assert.equal(server.tasks.length,1);
  assert.equal(storage.get('sediment_last_batch'),'rerun');assert(elements.rerunSelected.disabled);
  const statuses=['done','partial','failed','queued','skipped'];server.tasks=Array.from({length:126},(_,index)=>({...server.tasks[0],id:'scope'+index,status:statuses[index%statuses.length]}));
  server.status='paused';elements.batchHistory.value='rerun';await elements.batchHistory.handlers.change();await tick();
  elements.taskSearch.value='no-match';elements.taskSearch.handlers.input();const expected=server.tasks.filter(task=>['done','partial','failed'].includes(task.status)).map(task=>task.id);
  await elements.rerunAll.handlers.click();assert.deepEqual(calls.filter(call=>call.url.endsWith('/rerun-batch')).at(-1).data.task_ids,expected);
  elements.newBatch.handlers.click();assert.equal(elements.taskSection.hidden,true);assert.equal(elements.uploadBatch.disabled,true);
  console.log('PASS bulk UI: folder/multi-file input, bounded binary chunks, cropped mode preserved, editable pairing, queue controls, retry, download and 50-row pagination.');
})().catch(e=>{console.error(e);process.exitCode=1});
