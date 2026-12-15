const fs=require('fs'),vm=require('vm'),assert=require('assert'),path=require('path');
const root=path.resolve(__dirname,'..'),html=fs.readFileSync(root+'/src/web/profiles.html','utf8');
class Element{
 constructor(tag){this.tag=tag;this.children=[];this.handlers={};this.attrs={};this.style={};this.value='';this.textContent='';this.classList={add(){}};this.contentWindow={}}
 append(...xs){this.children.push(...xs)}replaceChildren(...xs){this.children=xs}setAttribute(k,v){this.attrs[k]=v}addEventListener(k,f){this.handlers[k]=f}scrollIntoView(){}querySelectorAll(q){return walk(this).filter(e=>e.attrs['data-layer']===q.split('"')[1])}
}
function walk(e){return [e,...e.children.flatMap(walk)]}
const elements={};for(const m of html.matchAll(/id="([^"]+)"/g))elements[m[1]]=new Element(m[1]);elements.profileFilter.value='all';
let pending=false,navigationFocus=0;const events={},calls=[],mounts=[],identity={paper_id:'Synthetic',profile_id:'LineA',source_stage:'Stage A'};
const section=(key,status='done')=>({key,section_id:key,name:key,status,identity,point_review_enabled:false,valid_point_count:3,pending_connection_count:1,review_point_count:1,width:80,height:40,navigation:null,storage_path:'/synthetic/'+key,download_url:'/file/'+key+'/result.zip',point_table:'points.csv',joint_table:'joint_points/joint.csv',urls:{'original.png':'/file/'+key+'/original.png','graph.json':'/file/'+key+'/graph.json','comparison.png':'/file/'+key+'/comparison.png','points.csv':'/file/'+key+'/points.csv','joint_points/joint.csv':'/file/'+key+'/joint.csv'}});
let records=[section('section_01'),section('section_02'),section('section_03','failed')];records[2].reason='Synthetic failed stage';records[2].pending_connection_count=0;
records[0].axis_info={type:'unknown',coordinate_reference:'panel_boundaries',panel_origin_px:[8,4]};
records[0].axis_info.horizontal_scale_notice='水平比例尺为经纬度估算值，非原图标尺';
records[0].thin_layer_audit={guarded_point_count:2,ambiguous_point_count:1};records[0].edge_audit={sides:{left:{examined_point_count:2,verified_point_count:1,review_point_count:1},right:{examined_point_count:1,verified_point_count:1,review_point_count:0}}};records[0].urls['edge_point_audit.csv']='/file/section_01/edge_point_audit.csv';
records[0].route_markers=[{label:'S',point_id:'p1',pixel_x:10,pixel_y:10,longitude_deg_e:120,latitude_deg_n:30},{label:'E',point_id:'p3',pixel_x:30,pixel_y:20,longitude_deg_e:121,latitude_deg_n:31}];
records[0].point_navigation_summary={complete:true};records[1].point_navigation_summary={complete:false,approximate:true,status:'approximate'};
records[0].source_stage_evidence={resolved:true,period_title:'Early Miocene',method:'verified_exact_pdf_figure_six_panels'};
records[1].source_stage_evidence={resolved:false,reason:'原图标签被遮挡，缺少完整时期依据'};
records[0].review_confidence_summary={nearby_ink_waived_count:12,position_review_count:1,connection_only_count:1};
const graph={nodes:[{node_id:'a',pixel_x:10,pixel_y:10},{node_id:'b',pixel_x:20,pixel_y:20,needs_review:true,review_marker:true,position_review_marker:false,position_needs_review:false,connection_needs_review:true},{node_id:'c',pixel_x:30,pixel_y:20,needs_review:true,review_marker:false,position_review_marker:true,position_needs_review:true}],edges:[{from_node:'a',to_node:'b',status:'validated',accepted:true}],pending:[],display_bridges:[{from_node:'b',to_node:'c',display_only:true}],review_regions:[{review_region_id:'R1',representative_node_id:'b',point_count:2}]};
const env={document:{body:new Element('body'),querySelector:q=>q==='nav'?new Element('nav'):pending?new Element('dirty'):null,getElementById:id=>elements[id],createElement:t=>new Element(t),createElementNS:(n,t)=>new Element(t)},window:{addEventListener:(k,f)=>events[k]=f,parent:{postMessage:(...args)=>calls.push({post:args})}},location:{search:'?job=job1&embedded=1',pathname:'/profiles',origin:'http://127.0.0.1:8893'},URLSearchParams,decodeURIComponent,encodeURIComponent,Map,Array,JSON,Error,console,
 fetch:async(url,args)=>{
   calls.push({url,args});
   if(url==='/api/postprocess/origin'){const p=JSON.parse(args.body);records.find(s=>s.key===p.section_key).axis_info.panel_origin_px=p.panel_origin_px}
   if(url==='/api/postprocess/time-depth'){
     const p=JSON.parse(args.body);
     if(p.section_key==='section_02')return {ok:false,json:async()=>({error:'声速曲线未覆盖该剖面'})};
     records.find(s=>s.key===p.section_key).time_depth_status={conversion_confirmed:true};
   }
   return {ok:true,json:async()=>url==='/api/bootstrap'?{token:'local',per_section_results:true,automatic_navigation:true,editable_panel_origin:true}:url.startsWith('/api/profiles/')?{sections:records}:graph};
 }};
env.window.SedimentPostprocess={attach:(body,s,ctx)=>{const input=new Element('input');input.value='saved';body.append(input);mounts.push({kind:'edit',body,input,ctx})}};
env.window.SedimentRouteBinding={attach:(body,s,ctx)=>{body.append(new Element('coordinates'));mounts.push({kind:'navigation',body,ctx});ctx.registerFocus(()=>navigationFocus++)}};
vm.createContext(env);const tick=()=>new Promise(r=>setImmediate(r));
(async()=>{
 vm.runInContext(fs.readFileSync(root+'/src/web/profiles.js','utf8'),env);await tick();await tick();
 assert.equal(walk(elements.profileCards).filter(e=>e.className==='profile-card').length,3);assert(elements.profileSummary.textContent.includes('3 条'));assert(elements.profileSummary.textContent.includes('估算定位 1'));assert(walk(elements.profileCards).some(e=>e.textContent==='估算定位 · 待核实'));
 const first=walk(elements.profileCards).find(e=>e.className==='profile-card'),items=walk(first);assert(items.some(e=>e.textContent==='原图'));assert(items.some(e=>e.textContent==='描线'));
 assert(items.some(e=>e.textContent===records[0].axis_info.horizontal_scale_notice));
 assert(items.some(e=>e.textContent==='恢复阶段：Early Miocene'));assert(items.some(e=>e.textContent.includes('已核实原PDF、图号和六幅分图布局')));
 const secondItems=walk(walk(elements.profileCards).filter(e=>e.className==='profile-card')[1]);assert(secondItems.some(e=>e.textContent==='恢复阶段：时期待核实'));assert(secondItems.some(e=>e.textContent.includes('原图标签被遮挡')));
 assert.equal(items.filter(e=>e.tag==='img').length,2);assert(items.filter(e=>e.tag==='img').every(e=>e.src==='/file/section_01/original.png'));
 assert(items.some(e=>e.attrs.stroke==='#00b7d4'));assert(items.some(e=>e.attrs.stroke==='#e02c28'));
 const dots=items.find(e=>e.attrs['data-layer']==='points');
 assert.equal(dots.attrs.stroke,'#b523c5');assert.equal(Number(dots.attrs['stroke-width']),3);
 assert.equal(dots.attrs['vector-effect'],'non-scaling-stroke');assert.equal(dots.attrs['stroke-linecap'],'round');
 assert(dots.attrs.d.includes('M20,20h0'),'larger markers stay centered on their original coordinates');
 assert(items.some(e=>e.attrs['data-layer']==='review'&&String(e.attrs.d).includes('M20,20L30,20')));
 assert(!items.some(e=>e.attrs['data-layer']==='review'&&String(e.attrs.d).includes('a2.5,')),'legacy point flags must never draw red rings');
 assert(!items.some(e=>e.attrs['data-layer']==='review'&&String(e.attrs.d).includes('M17.5,20')),'connection-only point must not inherit a red circle');
 assert(!items.some(e=>e.textContent.includes('自动点位异常标记已关闭')));assert(elements.profileStatus.hidden);assert.equal(mounts.length,0,'editing tools load only when their tab is opened');
 assert(items.some(e=>e.attrs['data-layer']==='navigation'&&e.textContent.includes('S p1 · 120.000000, 30.000000')));assert(items.some(e=>e.attrs['data-layer']==='navigation'&&e.textContent.includes('E p3 · 121.000000, 31.000000')));
 assert(items.some(e=>e.textContent==='论文与核对记录'));assert(items.some(e=>e.href==='/file/section_01/edge_point_audit.csv?download=1'));assert(!items.some(e=>e.textContent.includes('点位待核对')));

 const points=items.find(e=>e.attrs['aria-label']==='section_01 紫红点位');points.checked=false;points.handlers.change();assert(items.some(e=>e.attrs['data-layer']==='points'&&e.style.display==='none'));
 const zoom=items.find(e=>e.attrs['aria-label']==='section_01 同步放大');zoom.value=200;zoom.handlers.input();assert(items.some(e=>e.className==='comparison-pair'&&e.style.width==='200%'));
 assert(!items.some(e=>e.textContent==='定位本剖面的起点 / 拐点'));assert(!items.some(e=>e.textContent==='下载点表'||e.textContent==='点表草稿'));assert(!items.some(e=>e.href==='/file/section_01/points.csv?download=1'));assert(!items.some(e=>e.textContent.includes('原始提取点表')));assert(!items.some(e=>e.href==='/file/section_01/result.zip'));assert(!items.some(e=>e.textContent==='对比图'||e.textContent==='结果包'));assert(!items.some(e=>e.href==='/file/section_01/joint.csv?download=1'||e.href==='/file/section_01/comparison.png?download=1'));assert(items.some(e=>e.textContent.includes('定位依据')));
 const tabs=items.filter(e=>e.attrs.role==='tab'),panels=items.filter(e=>e.attrs.role==='tabpanel');assert.deepEqual(tabs.map(e=>e.textContent),['对比','取点','经纬度']);assert.equal(panels.filter(p=>!p.hidden).length,1);assert.equal(tabs.filter(t=>t.attrs['aria-selected']==='true').length,1);
 tabs[1].handlers.click();assert.equal(mounts.length,1);assert(mounts[0].ctx.inline);mounts[0].input.value='unsaved selection';mounts[0].ctx.onDirty(true);pending=true;assert.equal(tabs[1].attrs['data-dirty'],'true');const writesBefore=calls.length;await assert.rejects(mounts[0].ctx.request('/api/navigation/measure',{}),/请先保存/);await elements.refreshProfiles.handlers.click();assert.equal(calls.length,writesBefore,'a conflicting save or refresh must not discard point edits');pending=false;mounts[0].ctx.onDirty(false);assert.equal(panels.filter(p=>!p.hidden)[0],panels[1]);
 tabs[0].handlers.click();tabs[1].handlers.click();assert.equal(mounts.length,1,'switching tabs must not recreate the editor');assert.equal(mounts[0].input.value,'unsaved selection');
 let prevented=false;tabs[1].handlers.keydown({key:'ArrowRight',preventDefault(){prevented=true}});assert(prevented);assert.equal(mounts.length,2);assert.equal(mounts[1].kind,'navigation');assert.equal(tabs[2].attrs['aria-selected'],'true');
 tabs[2].handlers.keydown({key:'Home',preventDefault(){}});assert.equal(tabs[0].attrs['aria-selected'],'true');await tick();assert.equal(navigationFocus,0,'a late hidden navigation tool must not steal page position');tabs[2].handlers.click();await tick();assert.equal(navigationFocus,1,'reopening navigation focuses the already mounted map');tabs[0].handlers.click();tabs[2].handlers.click();await tick();assert.equal(navigationFocus,2);assert.equal(mounts.filter(m=>m.kind==='navigation').length,1);tabs[1].handlers.click();await elements.refreshProfiles.handlers.click();await tick();await tick();const restored=walk(elements.profileCards).find(e=>e.className==='profile-card');assert.equal(walk(restored).find(e=>e.attrs.role==='tab'&&e.attrs['aria-selected']==='true').textContent,'取点','saving/refreshing keeps the active workspace');
 assert(!html.includes('每条剖面独立保存'));assert(!html.includes('<footer'));assert(html.includes('aria-label="筛选剖面"'));assert(!items.some(e=>String(e.textContent||'').startsWith('独立保存位置：')));
 const current=()=>walk(elements.profileCards).find(e=>e.id==='section_01');
 const compareTab=walk(current()).find(e=>e.attrs.role==='tab'&&e.textContent==='对比');compareTab.handlers.click();
 const ui=walk(current()),control=t=>ui.find(e=>e.tag==='button'&&e.textContent===t);
 const markers=ui.filter(e=>e.className==='origin-marker');assert.equal(markers.length,2);assert(markers.every(m=>m.style.left==='10%'&&m.style.top==='10%'));
 const stage=ui.find(e=>e.className==='image-stage'),x=ui.find(e=>e.attrs['aria-label']==='section_01 原点 X'),y=ui.find(e=>e.attrs['aria-label']==='section_01 原点 Y');
 stage.getBoundingClientRect=()=>({left:-30,top:25,width:160,height:80});
 control('调整原点').handlers.click();stage.handlers.click({clientX:10,clientY:55});assert.equal(x.value,'20');assert.equal(y.value,'15');
 assert(markers.every(m=>m.style.left==='25%'&&m.style.top==='37.5%'));
 control('取消').handlers.click();assert(markers.every(m=>m.style.left==='10%'));assert(!calls.some(c=>c.url==='/api/postprocess/origin'));
 control('调整原点').handlers.click();x.value='80';x.handlers.input();assert(control('保存原点').disabled);
 x.value='';x.handlers.input();assert(control('保存原点').disabled);
 x.value='0';y.value='0.5';x.handlers.input();assert(!control('保存原点').disabled);
 await control('保存原点').handlers.click();
 const saved=JSON.parse(calls.find(c=>c.url==='/api/postprocess/origin').args.body);assert.deepEqual(saved,{job_id:'job1',section_key:'section_01',panel_origin_px:[0,0.5],confirmed:true,expected_origin_px:[8,4]});
 assert(walk(current()).filter(e=>e.className==='origin-marker').every(m=>m.style.left==='0%'&&m.style.top==='1.25%'));
 elements.profileFilter.value='failed';elements.profileFilter.handlers.change();assert.equal(walk(elements.profileCards).filter(e=>e.className==='profile-card').length,1);assert(walk(elements.profileCards.children[0]).some(e=>e.textContent.includes('Synthetic failed stage')));
 assert(!fs.readFileSync(root+'/src/web/batch.html','utf8').includes('/single'));assert(!fs.readFileSync(root+'/src/web/batch.js','utf8').includes('/single'));
 assert(html.includes('/geolocation'));assert(html.includes('/assets/route-binding.js'));assert(!html.includes('profileNavigationFrame'));
 elements.profileFilter.value='all';env.location.search='?job=job1&section=section_02&view=navigation';const beforeMounts=mounts.length;vm.runInContext(fs.readFileSync(root+'/src/web/profiles.js','utf8'),env);await tick();await tick();const linked=walk(elements.profileCards).find(e=>e.id==='section_02');assert(linked.open);assert.equal(walk(linked).find(e=>e.attrs.role==='tab'&&e.attrs['aria-selected']==='true').textContent,'经纬度');assert.equal(mounts.length,beforeMounts+1,'direct map link loads only the requested section navigation tool');
 // The batch tool selects eligible panels across the task and keeps per-panel failures visible.
 const twt={type:'time',axis:'y',calibrated:true,travel_time_kind:'twt'};
 records[0].axis_info=twt;records[1].axis_info={...twt,axis:'x'};
 records.push({...section('section_04'),axis_info:{...twt,travel_time_kind:'owt'}},
   {...section('section_05'),axis_info:twt,time_depth_status:{conversion_confirmed:true}},
   {...section('section_06'),axis_info:{...twt,calibrated:false}},
   {...section('section_07'),axis_info:{type:'distance'}},
   {...section('section_08'),axis_info:twt,data_completeness:{depth_missing_count:0}},
   {...section('section_09'),axis_info:twt});
 await elements.refreshProfiles.handlers.click();
 const {batchDepth,batchDepthSections,batchDepthAll,batchDepthClear,batchDepthCount,batchDepthFile,batchDepthCurve,
   batchDepthConfirm,batchDepthDatum,batchDepthReference,batchDepthTopLabel,batchDepthTop,batchDepthRun,batchDepthStatus}=elements;
 const picks=()=>walk(batchDepthSections).filter(e=>e.type==='checkbox');
 assert.equal(batchDepth.hidden,false);assert.deepEqual(picks().map(e=>e.disabled),[false,false,true,true,false,true,true,true,false]);
 batchDepthAll.handlers.click();assert.equal(batchDepthCount.textContent,'已选 3 条');assert.equal(batchDepthTopLabel.hidden,false);
 batchDepthClear.handlers.click();assert.equal(batchDepthCount.textContent,'已选 0 条');assert(batchDepthTopLabel.hidden);
 batchDepthAll.handlers.click();
 const curve='twt_ms,velocity_m_s\n0,2000\n2000,2000';
 batchDepthFile.files=[{size:curve.length,name:'interval.csv',text:async()=>curve}];await batchDepthFile.handlers.change();
 assert.equal(batchDepthCurve.value,curve);assert(batchDepthRun.disabled);
 batchDepthDatum.value='0.2';batchDepthReference.value='10';batchDepthConfirm.checked=true;batchDepthConfirm.handlers.change();
 assert(batchDepthRun.disabled,'selected horizontal time axis needs a shared top TWT');
 batchDepthTop.value='0.3';batchDepthTop.handlers.input();assert(!batchDepthConfirm.checked);
 batchDepthConfirm.checked=true;batchDepthConfirm.handlers.change();assert(!batchDepthRun.disabled);
 pending=true;await batchDepthRun.handlers.click();assert(batchDepthStatus.textContent.includes('请先保存'));
 assert(!calls.some(c=>c.url==='/api/postprocess/time-depth'));pending=false;
 const readBefore=calls.filter(c=>c.url.startsWith('/api/profiles/')).length;
 await batchDepthRun.handlers.click();
 const writes=calls.filter(c=>c.url==='/api/postprocess/time-depth').map(c=>JSON.parse(c.args.body));
 const shared={job_id:'job1',confirmed:true,conversion_confirmed:true,curve_csv:curve,curve_name:'interval.csv',velocity_kind:'interval',time_datum_s:.2,reference_depth_m:10};
 assert.deepEqual(writes,[{...shared,section_key:'section_01'},{...shared,section_key:'section_02',top_twt_s:.3},{...shared,section_key:'section_09'}]);
 assert.equal(calls.filter(c=>c.url.startsWith('/api/profiles/')).length,readBefore+1);
 assert(batchDepthStatus.textContent.includes('已更新 2 条剖面，1 条未更新'));
 assert(walk(batchDepthSections).some(e=>e.textContent==='声速曲线未覆盖该剖面'));
 assert.deepEqual(picks().map(e=>e.checked),[false,true,false,false,false,false,false,false,false]);
 assert(batchDepthRun.disabled);assert(!elements.profileCards.inert);
 console.log('PASS per-section UI and grouped TWT conversion with eligibility, confirmation and partial-failure reporting.');
})().catch(e=>{console.error(e);process.exitCode=1});
