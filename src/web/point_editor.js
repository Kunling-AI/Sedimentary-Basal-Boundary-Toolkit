/* All nodes are editable. Visible dots and pointer hit tolerance are independent. */
'use strict';
window.SedimentPointEditor={attach(body,s,ctx,source,data={}){
  const make=(tag,text)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;return n};
  const ns='http://www.w3.org/2000/svg',graph=JSON.parse(JSON.stringify(source));
  const accepted=e=>(e.status==='validated'||e.status==='manual_confirmed')&&e.accepted!==false;
  const unique=values=>{const seen=new Set();return values.filter(e=>{const k=[e.from_node,e.to_node].sort().join('|');if(seen.has(k))return false;seen.add(k);return true})};
  graph.pending=unique([...(graph.pending||[]),...(graph.edges||[]).filter(e=>!accepted(e))]);graph.edges=unique((graph.edges||[]).filter(accepted));graph.display_bridges=graph.display_bridges||[];
  const choices=new Map((data.choices||[]).map(p=>[p.point_id,p.node_id])),labels=new Map((data.choices||[]).map(p=>[p.node_id,p.point_id]));
  const byId=new Map(graph.nodes.map(n=>[n.node_id,n])),nodeMap=()=>byId;
  const ids=((data.choices||[]).length?data.choices:graph.nodes).map(p=>p.node_id).filter(id=>byId.has(id));
  const original=new Map(graph.nodes.map(n=>[n.node_id,[n.pixel_x,n.pixel_y]]));
  const deleted=new Set(graph.deleted_node_ids||[]);
  const history=[];let selected=[],mode='move',placing=false,drag=null,radius=.9;
  function reconcile(){const pending=new Set([...graph.pending,...graph.display_bridges].flatMap(e=>[e.from_node,e.to_node]));for(const n of graph.nodes){n.position_needs_review=false;n.position_review_marker=false;n.review_marker=false;n.position_review_reasons=[];n.region_needs_review=false;n.needs_review=n.connection_needs_review=pending.has(n.node_id);n.review_reasons=n.needs_review?['connection_unconfirmed']:[]}}
  reconcile();
  const tools=make('div');tools.className='profile-tools review-controls';const actions=make('div'),viewTools=make('div'),extras=make('details'),selectionTools=make('div');actions.className='editor-actions';viewTools.className='editor-view-tools';extras.className='editor-options';extras.append(make('summary','显示与选点'));selectionTools.className='profile-tools';extras.append(selectionTools);tools.append(actions,viewTools);body.append(tools,extras);
  const viewport=make('div');viewport.className='review-viewport';const stage=make('div');stage.className='image-stage postprocess-picks review-editor';
  const image=make('img');image.src=s.urls['original.png'];image.alt='全部提取点均可选中移动';
  const svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox',`0 0 ${s.width} ${s.height}`);svg.setAttribute('aria-label',s.key+' 全部点位置编辑器');svg.setAttribute('tabindex','0');
  stage.append(image,svg);viewport.append(stage);
  const status=make('p');status.className='point-edit-status';status.setAttribute('role','status');body.append(status,viewport);
  const help=make('p','点选后可拖动；方向键移动1原图像素，Shift＋方向键移动0.1像素；[ / ] 切换相邻点。Delete删除选中点，Ctrl/Cmd＋Z撤销。');help.className='hint';extras.append(help);
  function button(text,action,parent=actions){const b=make('button',text);b.type='button';b.addEventListener('click',action);parent.append(b);return b}
  const move=button('移动点',()=>{mode='move';placing=false;selected=selected.slice(0,1);render()});
  const place=button('点选新位置',()=>{if(selected.length!==1)return;mode='move';placing=true;render()});
  const pair=button('连接两点',()=>{mode='pair';placing=false;selected=[];render()});
  const remove=button('删除选中点',deleteSelected);remove.className='danger';
  function push(value){history.push(value);if(history.length>30)history.shift()}
  function capture(n){return {type:'move',id:n.node_id,x:n.pixel_x,y:n.pixel_y,modified:n.manual_modified}}
  function setPosition(n,x,y){n.pixel_x=Math.max(0,Math.min(s.width-.001,x));n.pixel_y=Math.max(0,Math.min(s.height-.001,y));n.manual_modified=true}
  function deleteSelected(){if(selected.length!==1||drag)return;const id=selected[0],index=graph.nodes.findIndex(n=>n.node_id===id);if(index<0)return;push({type:'delete',node:graph.nodes[index],index,edges:graph.edges,pending:graph.pending,bridges:graph.display_bridges});graph.nodes.splice(index,1);byId.delete(id);deleted.add(id);const keep=e=>e.from_node!==id&&e.to_node!==id;graph.edges=graph.edges.filter(keep);graph.pending=graph.pending.filter(keep);graph.display_bridges=graph.display_bridges.filter(keep);selected=[];placing=false;reconcile();render();svg.focus?.({preventScroll:true})}
  function undo(){const last=history.pop();if(!last)return;if(last.type==='move'){const n=nodeMap().get(last.id);n.pixel_x=last.x;n.pixel_y=last.y;if(last.modified===undefined)delete n.manual_modified;else n.manual_modified=last.modified;selected=[last.id]}else{if(last.type==='delete'){graph.nodes.splice(last.index,0,last.node);byId.set(last.node.node_id,last.node);deleted.delete(last.node.node_id);selected=[last.node.node_id]}else selected=[];graph.edges=last.edges;graph.pending=last.pending;graph.display_bridges=last.bridges;reconcile()}placing=false;drag=null;render()}
  const undoButton=button('撤销一步',undo);
  function reveal(){if(selected.length!==1)return;const n=nodeMap().get(selected[0]),b=viewport.getBoundingClientRect(),v=svg.getBoundingClientRect(),sc=scale();viewport.scrollTo?.({left:Math.max(0,(viewport.scrollLeft||0)+v.left+n.pixel_x*sc-b.left-b.width/2),top:Math.max(0,(viewport.scrollTop||0)+v.top+n.pixel_y*sc-b.top-b.height/2)})}
  const zoom=make('input');zoom.type='range';zoom.min=100;zoom.max=800;zoom.step=25;zoom.value='100';zoom.setAttribute('aria-label',s.key+' 编辑器放大');zoom.addEventListener('input',()=>{stage.style.width=zoom.value+'%';render();reveal()});
  const zoomLabel=make('label','放大');zoomLabel.append(zoom);viewTools.append(zoomLabel);
  const dots=make('input');dots.type='range';dots.min=.5;dots.max=2;dots.step=.1;dots.value=String(radius);dots.setAttribute('aria-label',s.key+' 点大小');dots.addEventListener('input',()=>{radius=Number(dots.value);render()});
  const sizeLabel=make('label','点大小');sizeLabel.append(dots);selectionTools.append(sizeLabel);
  const hide=make('input');hide.type='checkbox';hide.setAttribute('aria-label',s.key+' 隐藏其他点');hide.addEventListener('change',render);const hideLabel=make('label','隐藏其他点');hideLabel.append(hide);selectionTools.append(hideLabel);
  const exact=make('input');exact.type='text';exact.placeholder=(data.choices||[])[0]?.point_id||'点编号';exact.setAttribute('aria-label',s.key+' 选择点编号');exact.className='point-id-input';
  function selectId(){const id=choices.get(exact.value.trim())||exact.value.trim();if(!nodeMap().has(id)){status.textContent='未找到这个点，或该点已删除。未保存的删除可用撤销恢复。';return}selected=[id];mode='move';placing=false;render();reveal();svg.focus?.({preventScroll:true})}
  exact.addEventListener('keydown',event=>{if(event.key==='Enter'){event.preventDefault?.();selectId()}});selectionTools.append(exact);button('选择编号',selectId,selectionTools);
  const note=make('details');note.append(make('summary','修改说明（可选）'));const evidence=make('textarea');evidence.rows=2;note.append(evidence);extras.append(note);
  const save=button('保存修改',async()=>{save.disabled=true;try{await ctx.request('/api/postprocess/review',{job_id:ctx.job,section_key:s.key,confirmed:true,evidence:evidence.value||'',deleted_node_ids:[...deleted],nodes:graph.nodes.map(n=>({node_id:n.node_id,pixel_x:n.pixel_x,pixel_y:n.pixel_y,manual_modified:!!n.manual_modified,needs_review:!!n.needs_review,review_reasons:n.review_reasons||[]})),edges:graph.edges,pending:graph.pending});status.textContent='已保存，正在更新点表。';await ctx.onSaved(s.key)}catch(error){status.textContent=error.message;save.disabled=false}},tools);save.className='primary editor-save';
  function scale(){const w=svg.getBoundingClientRect().width;return w>0?w/s.width:1}
  function position(event){const b=svg.getBoundingClientRect();return [(event.clientX-b.left)*s.width/Math.max(b.width,1),(event.clientY-b.top)*s.height/Math.max(b.height,1)]}
  function nearest(p){let n=null,d=Infinity;const sc=scale();for(const candidate of graph.nodes){const value=Math.hypot(candidate.pixel_x-p[0],candidate.pixel_y-p[1])*sc;if(value<d){d=value;n=candidate}}return d<=12?n:null}
  function path(d,color,width=1,fill='none',layer=''){const p=document.createElementNS(ns,'path');for(const [k,v]of Object.entries({d,stroke:color,'stroke-width':width,fill,'vector-effect':'non-scaling-stroke','data-layer':layer}))p.setAttribute(k,v);svg.append(p)}
  function dot(n,r){return `M${n.pixel_x-r},${n.pixel_y}a${r},${r} 0 1,0 ${2*r},0a${r},${r} 0 1,0 ${-2*r},0`}
  function render(){
    svg.setAttribute('data-unsaved-edits',String(history.length>0));ctx.onDirty?.(history.length>0);
    svg.replaceChildren();const map=nodeMap(),sc=scale(),r=radius/sc;
    for(const [edges,color]of [[graph.edges,'#00b7d4'],[[...graph.pending,...graph.display_bridges],'#e02c28']])path(edges.map(e=>{const a=map.get(e.from_node),b=map.get(e.to_node);return a&&b?`M${a.pixel_x},${a.pixel_y}L${b.pixel_x},${b.pixel_y}`:''}).join(' '),color,1,'none','lines');
    if(!hide.checked)path(graph.nodes.filter(n=>!selected.includes(n.node_id)).map(n=>dot(n,r)).join(' '),'none',0,'#b523c5','points');
    for(const id of selected){const n=map.get(id);if(!n)continue;path(dot(n,r),'none',0,'#d97a00','selected-point');const a=7/sc,b=3/sc;path(`M${n.pixel_x-a},${n.pixel_y}h${a-b}M${n.pixel_x+b},${n.pixel_y}h${a-b}M${n.pixel_x},${n.pixel_y-a}v${a-b}M${n.pixel_x},${n.pixel_y+b}v${a-b}`,'#c16a00',1,'none','selection-crosshair')}
    move.setAttribute('aria-pressed',String(mode==='move'&&!placing));pair.setAttribute('aria-pressed',String(mode==='pair'));place.setAttribute('aria-pressed',String(placing));place.disabled=selected.length!==1;remove.disabled=selected.length!==1;undoButton.disabled=!history.length;
    const chosen=selected.map(id=>{const n=map.get(id),old=original.get(id);return (labels.get(id)||id)+' · x='+n.pixel_x.toFixed(3)+', y='+n.pixel_y.toFixed(3)+' · Δx='+(n.pixel_x-old[0]).toFixed(3)+', Δy='+(n.pixel_y-old[1]).toFixed(3)}).join('；');
    status.textContent=(placing?'请点击点的新位置。':mode==='pair'?'依次选择两个端点。':'')+(chosen?' '+chosen:' 点击选择点。')+(deleted.size?' 当前已删除 '+deleted.size+' 点，保留 '+graph.nodes.length+' 点。':'');
  }
  function connect(){const [a,b]=selected,same=e=>new Set([e.from_node,e.to_node]).has(a)&&new Set([e.from_node,e.to_node]).has(b);push({type:'links',edges:graph.edges.slice(),pending:graph.pending.slice(),bridges:graph.display_bridges.slice()});graph.edges=graph.edges.filter(e=>!same(e));graph.pending=graph.pending.filter(e=>!same(e));graph.display_bridges=graph.display_bridges.filter(e=>!same(e));graph.edges.push({from_node:a,to_node:b,accepted:true,status:'manual_confirmed',connection_kind:'human_confirmation'});reconcile();selected=[];render()}
  svg.addEventListener('pointerdown',event=>{
    if(event.button!==undefined&&event.button!==0)return;const p=position(event);svg.focus?.({preventScroll:true});
    if(placing&&selected.length===1){const n=nodeMap().get(selected[0]);push(capture(n));setPosition(n,...p);placing=false;render();return}
    const n=nearest(p);if(!n)return;
    if(mode==='pair'){if(!selected.includes(n.node_id))selected.push(n.node_id);if(selected.length===2)connect();else render();return}
    selected=[n.node_id];drag={node:n,pointer:p,x:n.pixel_x,y:n.pixel_y,moved:false};svg.setPointerCapture?.(event.pointerId);render();
  });
  svg.addEventListener('pointermove',event=>{if(!drag)return;const p=position(event),dx=p[0]-drag.pointer[0],dy=p[1]-drag.pointer[1];if(!drag.moved){if(Math.hypot(dx,dy)*scale()<3)return;push(capture(drag.node));drag.moved=true}setPosition(drag.node,drag.x+dx,drag.y+dy);render()});
  svg.addEventListener('pointerup',()=>{drag=null});svg.addEventListener('pointercancel',()=>{if(drag?.moved)undo();drag=null});
  svg.addEventListener('keydown',event=>{
    if(drag)return;
    if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='z'){event.preventDefault?.();undo();return}
    if(selected.length!==1)return;const id=selected[0],n=nodeMap().get(id);
    if(event.key==='Delete'||event.key==='Backspace'){event.preventDefault?.();if(!event.repeat)deleteSelected();return}
    if(event.key==='['||event.key===']'){const activeIds=ids.filter(id=>byId.has(id)),i=activeIds.indexOf(id),offset=event.key==='['?-1:1;if(activeIds.length)selected=[activeIds[(i+offset+activeIds.length)%activeIds.length]];event.preventDefault?.();render();reveal();return}
    const d={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]}[event.key];if(!d)return;event.preventDefault?.();const step=event.shiftKey ? 0.1 : 1;push(capture(n));setPosition(n,n.pixel_x+d[0]*step,n.pixel_y+d[1]*step);render();
  });
  image.addEventListener('load',render);if(typeof ResizeObserver!=='undefined')new ResizeObserver(render).observe(viewport);render();
  return {hasUnsavedChanges:()=>history.length>0};
}};
