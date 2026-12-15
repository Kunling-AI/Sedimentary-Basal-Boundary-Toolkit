const fs=require('fs'),vm=require('vm'),assert=require('assert'),path=require('path');
const root=path.resolve(__dirname,'..');let factor=1;
class E{
 constructor(tag){this.tag=tag;this.children=[];this.handlers={};this.attrs={};this.style={};this.value='';this.checked=false;this.textContent=''}
 append(...xs){this.children.push(...xs)}replaceChildren(...xs){this.children=xs}setAttribute(k,v){this.attrs[k]=v}addEventListener(k,f){this.handlers[k]=f}
 getBoundingClientRect(){return {left:0,top:0,width:100*factor,height:80*factor}}focus(){}setPointerCapture(){}scrollTo(value){this.lastScroll=value}
}
const walk=e=>[e,...e.children.flatMap(walk)];
const env={window:{},document:{createElement:t=>new E(t),createElementNS:(_,t)=>new E(t)},console};vm.createContext(env);vm.runInContext(fs.readFileSync(root+'/src/web/point_editor.js','utf8'),env);
const graph={nodes:[{node_id:'a',pixel_x:10,pixel_y:20,position_review_marker:true,needs_review:true,review_reasons:['frame_contact']},{node_id:'b',pixel_x:40,pixel_y:30},{node_id:'c',pixel_x:41,pixel_y:30}],edges:[{from_node:'b',to_node:'c',accepted:true,status:'validated'}],pending:[{from_node:'a',to_node:'b',status:'pending_review'}],display_bridges:[]};
const original=JSON.stringify(graph),calls=[];let refreshes=0;
const body=new E('body');env.window.SedimentPointEditor.attach(body,{key:'s1',width:100,height:80,urls:{'original.png':'/image'}},{job:'fixture',request:async(url,payload)=>calls.push({url,payload}),onSaved:async()=>refreshes++},graph,{choices:[{point_id:'p01',node_id:'a'},{point_id:'p02',node_id:'b'},{point_id:'p03',node_id:'c'}]});
const find=text=>walk(body).find(e=>e.textContent===text),aria=text=>walk(body).find(e=>e.attrs['aria-label']==='s1 '+text),svg=aria('全部点位置编辑器');
const pointer=(type,x,y)=>svg.handlers[type]({clientX:x*factor,clientY:y*factor,pointerId:1,button:0});
const key=(value,extra={})=>svg.handlers.keydown({key:value,preventDefault(){},...extra});
const select=id=>{aria('选择点编号').value=id;find('选择编号').handlers.click()};
const layer=name=>svg.children.find(e=>e.attrs['data-layer']===name);
const radius=p=>Number(p.attrs.d.match(/a([0-9.e+-]+),/)[1]);
const save=async()=>{await find('保存修改').handlers.click();return calls.at(-1).payload};
const undo=()=>find('撤销一步').handlers.click();
(async()=>{
 let p=await save();assert.equal(p.nodes.length,3);assert(!p.nodes[0].review_reasons.includes('frame_contact'));assert(!walk(body).some(e=>e.tag==='circle'));assert(!find('确认点'));
 assert.equal(radius(layer('points')),1.5);assert.equal(Number(aria('点大小').max),2.5);
 // A small visible point is selectable 10 CSS px away. Clicking alone changes no geometry.
 aria('点大小').value='.5';aria('点大小').handlers.input();pointer('pointerdown',20,20);pointer('pointerup',20,20);p=await save();assert.equal(p.nodes[0].pixel_x,10);assert(!p.nodes[0].manual_modified);assert(layer('selection-crosshair'));assert.equal(radius(layer('points')),radius(layer('selected-point')));
 // Preserve click offset; movements below 3 CSS px do not cause accidental shifts.
 pointer('pointerdown',17,20);pointer('pointermove',18,20);pointer('pointerup',18,20);p=await save();assert.equal(p.nodes[0].pixel_x,10);assert(!p.nodes[0].manual_modified);
 pointer('pointerdown',17,20);pointer('pointermove',20,24);pointer('pointerup',20,24);p=await save();assert.equal(p.nodes[0].pixel_x,13);assert.equal(p.nodes[0].pixel_y,24);assert(p.nodes[0].manual_modified);assert.equal(p.nodes[1].pixel_x,40);undo();p=await save();assert.equal(p.nodes[0].pixel_x,10);assert(!p.nodes[0].manual_modified);
 // Healthy points and tightly spaced adjacent points are independently editable by ID/keyboard.
 select('p02');key('ArrowRight');key('ArrowDown',{shiftKey:true});p=await save();assert.equal(p.nodes[1].pixel_x,41);assert.equal(p.nodes[1].pixel_y,30.1);assert.equal(p.nodes[2].pixel_x,41);undo();undo();key(']');key('ArrowUp');p=await save();assert.equal(p.nodes[2].pixel_y,29);assert.equal(p.nodes[1].pixel_y,30);key('z',{ctrlKey:true});
 // Zoom and point radius never move coordinates, and visual radius stays constant in CSS pixels.
 factor=4;aria('编辑器放大').value='400';aria('编辑器放大').handlers.input();assert.equal(radius(layer('selected-point')),.125);assert.equal(radius(layer('points')),.125);p=await save();assert.equal(p.nodes[2].pixel_y,30);assert(!p.nodes[2].manual_modified);
 aria('隐藏其他点').checked=true;aria('隐藏其他点').handlers.change();assert(!layer('points'));assert(layer('selected-point'));aria('隐藏其他点').checked=false;aria('隐藏其他点').handlers.change();
 select('p03');assert(walk(body).find(e=>e.className==='review-viewport').lastScroll,'ID selection should reveal the selected point');find('点选新位置').handlers.click();pointer('pointerdown',70.25,55.5);p=await save();assert.equal(p.nodes[2].pixel_x,70.25);assert.equal(p.nodes[2].pixel_y,55.5);undo();
 // Drag cancellation restores the previous operation, without moving another point.
 select('p02');pointer('pointerdown',40,30);pointer('pointermove',43,35);svg.handlers.pointercancel();p=await save();assert.equal(p.nodes[1].pixel_x,40);assert.equal(p.nodes[1].pixel_y,30);
 select('a');find('点选新位置').handlers.click();pointer('pointerdown',-10,200);p=await save();assert.equal(p.nodes[0].pixel_x,0);assert(p.nodes[0].pixel_y<80);undo();
 // Link review remains independent of point editing and is undoable.
 find('连接两点').handlers.click();pointer('pointerdown',10,20);pointer('pointerdown',40,30);p=await save();assert.equal(p.pending.length,0);assert(p.edges.some(e=>e.status==='manual_confirmed'));assert(!p.nodes[0].needs_review);undo();p=await save();assert.equal(p.pending.length,1);assert(p.nodes[0].needs_review);assert.deepEqual(p.nodes.map(n=>[n.node_id,n.pixel_x,n.pixel_y]),[['a',10,20],['b',40,30],['c',41,30]]);
 // Adding uses original-image coordinates even while zoomed in. Links are explicit.
 const add=find('添加点');add.handlers.click();assert.equal(add.attrs['aria-pressed'],'true');
 pointer('pointerdown',24.5,55.25);pointer('pointerdown',28,54);
 p=await save();assert.deepEqual(p.added_node_ids,['MP_1','MP_2']);
 assert.deepEqual(p.nodes.slice(-2).map(n=>[n.pixel_x,n.pixel_y,n.manual_modified]),[[24.5,55.25,true],[28,54,true]]);
 assert.equal(p.edges.length,1);assert.equal(p.pending.length,1);assert(layer('selection-crosshair'));
 key('Delete');p=await save();assert.deepEqual(p.added_node_ids,['MP_1']);assert.deepEqual(p.deleted_node_ids,[]);
 undo();undo();find('连接两点').handlers.click();pointer('pointerdown',10,20);pointer('pointerdown',24.5,55.25);
 p=await save();assert(p.edges.some(e=>e.to_node==='MP_1'&&e.status==='manual_confirmed'));
 undo();undo();p=await save();assert.deepEqual(p.added_node_ids,[]);assert.equal(p.nodes.length,3);
 assert.equal(JSON.stringify(graph),original,'editor must never mutate source extraction');assert(refreshes>10);
 // Deletion removes only the selected node and its incident links. Undo restores exact order and geometry.
 assert(!walk(body).some(e=>e.className==='hint point-editor-legend'));assert(walk(body).some(e=>e.className==='editor-options'&&!e.open),'secondary selection controls start collapsed');assert(walk(body).some(e=>e.className==='editor-actions'));assert(walk(body).some(e=>e.className==='primary editor-save'));
 const remove=find('删除选中点（D）');assert.equal(remove.attrs['aria-keyshortcuts'],'D Delete Backspace');
 select('p02');remove.handlers.click();p=await save();assert.deepEqual(p.deleted_node_ids,['b']);assert.deepEqual(p.nodes.map(n=>n.node_id),['a','c']);assert.equal(p.edges.length,0);assert.equal(p.pending.length,0);assert(!layer('selected-point'));assert(remove.disabled);
 select('p02');assert(walk(body).some(e=>e.textContent.includes('该点已删除')));key('z',{ctrlKey:true});p=await save();assert.deepEqual(p.deleted_node_ids,[]);assert.deepEqual(p.nodes.map(n=>n.node_id),['a','b','c']);assert.equal(p.edges.length,1);assert.equal(p.pending.length,1);
 select('p03');key('Delete');p=await save();assert.deepEqual(p.nodes.map(n=>n.node_id),['a','b']);assert.deepEqual(p.deleted_node_ids,['c']);key('z',{ctrlKey:true});select('p02');key('Backspace');select('p01');key(']');key('ArrowUp');p=await save();assert.deepEqual(p.deleted_node_ids,['b']);assert.equal(p.nodes.find(n=>n.node_id==='c').pixel_y,29);undo();undo();p=await save();assert.deepEqual(p.deleted_node_ids,[]);assert.equal(JSON.stringify(graph),original);
 // D works after a mouse pick and from the action toolbar. Typing, repeats and modified shortcuts leave the selection intact.
 pointer('pointerdown',40,30);key('d');pointer('pointerup',40,30);
 for(const options of [{repeat:true},{ctrlKey:true},{metaKey:true},{altKey:true},{shiftKey:true},{isComposing:true}])key('d',options);
 aria('选择点编号').handlers.keydown({key:'d'});p=await save();assert.deepEqual(p.deleted_node_ids,[]);
 let prevented=false;key('d',{preventDefault(){prevented=true}});assert(prevented);key('d');p=await save();assert.deepEqual(p.deleted_node_ids,['b']);
 key('z',{ctrlKey:true});const toolbar=walk(body).find(e=>e.className==='editor-actions');
 toolbar.handlers.keydown({key:'D',preventDefault(){}});p=await save();assert.deepEqual(p.deleted_node_ids,['b']);assert.equal(p.edges.length,0);
 undo();p=await save();assert.deepEqual(p.deleted_node_ids,[]);assert.equal(p.edges.length,1);assert.equal(p.pending.length,1);
 // Previously saved deletion IDs remain in later payloads, even though their nodes are no longer visible.
 const reloaded=new E('body'),later=[];env.window.SedimentPointEditor.attach(reloaded,{key:'s2',width:100,height:80,urls:{'original.png':'/image'}},{job:'fixture',request:async(_,value)=>later.push(value),onSaved:async()=>{}},{nodes:[graph.nodes[0]],edges:[],pending:[],deleted_node_ids:['b','c']});await walk(reloaded).find(e=>e.textContent==='保存修改').handlers.click();assert.deepEqual(later[0].deleted_node_ids,['b','c']);
 // The published Liu panels use live left-to-right ranks. Crossing and deletion
 // change labels, while the save payload still refers to the original nodes.
 const rankedBody=new E('body'),rankedSaves=[];
 env.window.SedimentPointEditor.attach(rankedBody,{key:'liu',width:100,height:80,urls:{'original.png':'/image'}},
   {job:'fixture',request:async(_,value)=>rankedSaves.push(value),onSaved:async()=>{}},graph,{axis_info:{point_numbering:'left_to_right_P'}});
 const get=label=>walk(rankedBody).find(e=>e.textContent===label);
 const editor=walk(rankedBody).find(e=>e.tag==='svg'),entry=walk(rankedBody).find(e=>e.attrs['aria-label']==='liu 选择点编号');
 const status=walk(rankedBody).find(e=>e.className==='point-edit-status');
 entry.value='P0001';get('选择编号').handlers.click();get('点选新位置').handlers.click();
 editor.handlers.pointerdown({clientX:60*factor,clientY:20*factor,button:0});
 assert(status.textContent.includes('P0003'));get('删除选中点（D）').handlers.click();
 entry.value='P0001';get('选择编号').handlers.click();assert(status.textContent.includes('x=40.000'));
 await get('保存修改').handlers.click();assert.deepEqual(rankedSaves[0].deleted_node_ids,['a']);
 get('撤销一步').handlers.click();assert(status.textContent.includes('P0003'));get('撤销一步').handlers.click();assert(status.textContent.includes('P0001'));
 console.log('PASS all-point editor: tolerant selection, no click jump, stable small dots, zoom, dense-node cycling, precise moves, cancellation, undo and saving.');
})().catch(e=>{console.error(e);process.exitCode=1});
