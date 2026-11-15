const fs=require('fs'),vm=require('vm'),assert=require('assert'),path=require('path');
const root=path.resolve(__dirname,'..');
class E{constructor(tag){this.tag=tag;this.children=[];this.handlers={};this.attrs={};this.value='';this.checked=false;this.style={}}
append(...v){this.children.push(...v)}replaceChildren(...v){this.children=v}setAttribute(k,v){this.attrs[k]=v}addEventListener(k,v){this.handlers[k]=v}getBoundingClientRect(){return {left:0,top:0,width:300,height:120}}}
const walk=n=>[n,...n.children.flatMap(walk)];
const env={window:{},document:{createElement:t=>new E(t),createElementNS:(ns,t)=>new E(t)},Map,Set,Number,Error,encodeURIComponent,console};
vm.createContext(env);vm.runInContext(fs.readFileSync(root+'/src/web/route_binding.js','utf8'),env);
const route=[{point_role:'start',longitude_deg_e:120,latitude_deg_n:30},{point_role:'turn',longitude_deg_e:120.1,latitude_deg_n:30.1},{point_role:'turn',longitude_deg_e:120.2,latitude_deg_n:30.2},{point_role:'end',longitude_deg_e:120.3,latitude_deg_n:30.3}];
const datum={route_points:route,record_id:'nav_fixture',point_navigation_summary:{has_start:true,has_end:true,complete:false},choices:Array.from({length:5},(_,i)=>({point_id:'p'+(i+1),node_id:String.fromCharCode(65+i),pixel_x:20+i*50,pixel_y:40})),navigation_binding:{assignments:[{route_order:0,point_id:'p1'}]}};
const section={status:'done',key:'section_01',width:300,height:120,urls:{'graph.json':'/graph','original.png':'/original'}};
(async()=>{
 const calls=[];let refresh=0;const ctx={job:'job1',request:async(url,payload)=>{calls.push({url,payload});return datum},onSaved:async()=>refresh++};
 const body=new E('body');env.window.SedimentRouteBinding.attach(body,section,ctx);const panel=body.children[0];panel.open=true;await panel.handlers.toggle();let items=walk(body);
 assert(items.some(n=>n.textContent==='1 · 打开海图，核对起点、终点及拐点'));
 await items.find(n=>n.textContent==='1 · 打开海图，核对起点、终点及拐点').handlers.click();items=walk(body);
 assert(items.some(n=>n.tag==='iframe'&&n.src==='/geolocation?job=job1&section=section_01&embedded=1'));
 assert.equal(items.find(n=>n.attrs['aria-label']==='section_01 S 对应点编号').value,'p1');
 const svg=items.find(n=>n.attrs['aria-label']==='section_01 起终点与拐点对应图');
 for(const [name,x] of [['T1',70],['T2',170],['E',220]]){items.find(n=>n.textContent===name+' 在图上选点').handlers.click();svg.handlers.click({clientX:x,clientY:40});}
 const save=items.find(n=>n.textContent==='3 · 保存对应关系并更新点表');await save.handlers.click();assert(!calls.some(c=>c.payload),'unchecked correspondence must not save');
 items.find(n=>n.textContent==='已对照海图与原文核对全部节点坐标及剖面点对应关系').children[0].checked=true;await save.handlers.click();
 const saved=calls.find(c=>c.url==='/api/postprocess/navigation');assert(saved);assert.equal(saved.payload.require_complete,true);assert.equal(saved.payload.coordinates_reviewed,true);assert.equal(saved.payload.record_id,'nav_fixture');
 assert.equal(JSON.stringify(saved.payload.assignments.map(p=>p.point_id)),JSON.stringify(['p1','p2','p4','p5']));assert.equal(refresh,1);
 assert(walk(svg).some(n=>String(n.textContent||'').includes('E p5 · 120.300000, 30.300000')));
 const reused=new E('body');env.window.SedimentRouteBinding.attach(reused,section,{...ctx,request:async(url,payload)=>{calls.push({url,payload});return {...datum,reusable_routes:[{record_id:'reviewed-other-phase',profile_id:'Line-A'}]}}});reused.children[0].open=true;await reused.children[0].handlers.toggle();await walk(reused).find(n=>n.textContent==='复用本测线已核对的海图路线（Line-A）').handlers.click();const reuse=calls.find(c=>c.url==='/api/navigation/reuse');assert(reuse);assert.equal(reuse.payload.section_key,'section_01');assert.equal(reuse.payload.record_id,'reviewed-other-phase');assert(!reuse.payload.assignments);assert.equal(refresh,2);
 const empty=new E('body');env.window.SedimentRouteBinding.attach(empty,section,{...ctx,request:async()=>({...datum,route_points:[],point_navigation_summary:{}})});empty.children[0].open=true;await empty.children[0].handlers.toggle();assert(walk(empty).some(n=>String(n.textContent||'').includes('尚未取得路线坐标')));assert(!walk(empty).some(n=>n.textContent==='3 · 保存对应关系并更新点表'));
 const inline=new E('body'),inlineCalls=[];let measured=0;env.window.SedimentRouteMeasurement={async attach(box){measured++;box.append(new E('measurement'))}};
 env.window.SedimentRouteBinding.attach(inline,section,{...ctx,inline:true,request:async(url,payload)=>{inlineCalls.push({url,payload});return datum}});await new Promise(r=>setImmediate(r));
 assert.equal(inline.children[0].tag,'section');assert(!inline.children[0].handlers.toggle);assert.equal(measured,1);assert(inlineCalls.every(c=>c.payload===undefined));assert(walk(inline).some(n=>n.tag==='measurement'));
 console.log('PASS route binding UI: inline chart workspace, restored saved point IDs, click-to-bind S/T/E, confirmed complete save, labels and missing-route state.');
})().catch(e=>{console.error(e);process.exitCode=1});
