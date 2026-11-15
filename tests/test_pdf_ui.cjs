const fs=require('fs'),vm=require('vm'),assert=require('assert'),path=require('path');
const root=path.resolve(__dirname,'..'),html=fs.readFileSync(root+'/src/web/batch.html','utf8');
class Element{
  constructor(id){this.id=id;this.value='';this.textContent='';this.children=[];this.handlers={};this.disabled=false;this.hidden=false;this.checked=false;this.files=[];this.classList={add(){},remove(){}};this.attrs={}}
  appendChild(x){this.children.push(x)}append(...x){this.children.push(...x)}replaceChildren(){this.children=[]}
  addEventListener(k,f){this.handlers[k]=f}setAttribute(k,v){this.attrs[k]=v}
  click(){this.clicked=true;if(this.handlers.click)return this.handlers.click()}
}
const elements={};for(const hit of html.matchAll(/id="([^"]+)"/g))elements[hit[1]]=new Element(hit[1]);
elements.batchMode.value='auto-pdf';elements.taskFilter.value='all';
const calls=[];let server=null,poll;
function publicBatch(){const counts={};for(const status of ['ready','queued','running','done','partial','failed','skipped'])counts[status]=server.tasks.filter(t=>t.status===status).length;
return {...server,counts,has_active:server.tasks.some(t=>['queued','running'].includes(t.status)),failed_files:0}}
const fetch=async(url,args={})=>{
  const binary=args.headers?.['Content-Type']==='application/octet-stream',data=args.body&&!binary?JSON.parse(args.body):null;
  calls.push({url,data,binary,args});
  let value;
  if(url==='/api/bootstrap')value={token:'local',bulk_import:true,app_build:JSON.parse(fs.readFileSync(root+'/config/application.json','utf8')).app_build};
  else if(url==='/api/batches'&&!data)value={batches:[]};
  else if(url==='/api/batches'){
    server={id:'batch',name:'test',mode:data.mode,status:'uploading',launched:false,tasks:[],files:data.files.map((f,i)=>({...f,id:'f'+i,kind:f.name.endsWith('.pdf')?'pdf':'image',state:'uploading',offset:0}))};value=publicBatch();
  }else if(url==='/api/batches/batch')value=publicBatch();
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
const env={window:{addEventListener:(name,fn)=>windowEvents[name]=fn},location:{origin:'http://127.0.0.1:8892'},document:{getElementById:id=>elements[id],createElement:tag=>new Element(tag)},fetch,localStorage:{getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)},
  setInterval:fn=>{poll=fn},Map,Array,String,Number,Math,JSON,Error,Promise,console,encodeURIComponent};
vm.createContext(env);
const tick=()=>new Promise(r=>setImmediate(r));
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
  server.tasks[0].status='failed';server.tasks[1].status='done';server.tasks[1].job_id='job2';server.status='partial';
  await poll();assert.equal(elements.retryFailed.disabled,false);
  await elements.retryFailed.handlers.click();assert.equal(server.tasks[0].status,'queued');assert.equal(server.tasks[1].status,'done');
  server.tasks[0].status='done';server.tasks[0].job_id='job1';server.status='done';await poll();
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
  elements.newBatch.handlers.click();assert.equal(elements.taskSection.hidden,true);assert.equal(elements.uploadBatch.disabled,true);
  console.log('PASS PDF-only UI: PDF files without images, document task rows, queue controls, source-figure review, result downloads and pagination.');
})().catch(e=>{console.error(e);process.exitCode=1});
