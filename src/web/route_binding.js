/* One route vertex -> one source node -> one row in the fixed 17-column CSV. */
'use strict';
window.SedimentRouteBinding={attach(body,s,ctx){
  if(s.status!=='done'||!s.urls['graph.json'])return;
  const e=(tag,text)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;return n};
  const summary=s.point_navigation_summary||{},panel=e(ctx.inline?'section':'details');panel.className='route-binding-panel'+(ctx.inline?' workspace-inline':'');
  if(!ctx.inline)panel.append(e('summary','经纬度测量'));body.append(panel);
  let loaded=false;
  const load=async()=>{
    if((!ctx.inline&&!panel.open)||loaded)return;loaded=true;
    let box=e('div');const status=e('p','正在读取路线和对应点…');box.className='postprocess-body';panel.append(box,status);
    try{
      const data=await ctx.request('/api/postprocess/'+encodeURIComponent(ctx.job)+'/'+s.key),route=data.route_points||[],state=data.point_navigation_summary||{};
      if(window.SedimentRouteMeasurement){await window.SedimentRouteMeasurement.attach(box,s,ctx,data);const advanced=e('details');advanced.append(e('summary','位置图配准与旧路线绑定（高级）'));const legacy=e('div');advanced.append(legacy);box.append(advanced);box=legacy;status.textContent='';}
      status.textContent=window.SedimentRouteMeasurement?'':state.complete?'起点、终点和全部拐点已保存到对应点行。':'先核对海图路线，再在下图选出每个路线节点对应的剖面点。';
      const url='/geolocation?job='+encodeURIComponent(ctx.job)+'&section='+encodeURIComponent(s.key)+'&embedded=1';
      const mapButton=e('button','1 · 打开海图，核对起点、终点及拐点');mapButton.type='button';box.append(mapButton);
      const mapHost=e('div');mapHost.hidden=true;box.append(mapHost);let frame;
      mapButton.addEventListener('click',()=>{mapHost.hidden=!mapHost.hidden;if(!frame){frame=e('iframe');frame.src=url;frame.title='本剖面海图起点、终点与拐点定位';frame.className='route-map-frame';mapHost.append(frame)}});
      const external=e('a','在独立页面打开海图');external.href=url.replace('&embedded=1','');external.target='_blank';external.rel='noopener';box.append(external);
      const reusable=(data.reusable_routes||[])[0];if(reusable){const reuse=e('button','复用本测线已核对的海图路线（'+reusable.profile_id+'）');reuse.type='button';box.append(reuse);reuse.addEventListener('click',async()=>{reuse.disabled=true;try{await ctx.request('/api/navigation/reuse',{job_id:ctx.job,section_key:s.key,record_id:reusable.record_id,confirmed:true});await ctx.onSaved(s.key)}catch(error){status.textContent=error.message;reuse.disabled=false}});box.append(e('p','只复用同一论文、同一测线的坐标；本时期对应点仍需逐个核对。'))}
      box.append(e('p','2 · 选择对应点。S=测线起点，T1/T2=地图上的测线转折，E=测线终点。点击下方“在图上选点”，再点击剖面上对应的紫红点；也可填写点编号。'));
      if(!route.length){box.append(e('p','尚未取得路线坐标。请先打开海图，复用本任务论文的位置图进行配准并保存路线。'));return}
      if(!state.has_end)box.append(e('p','当前路线缺少终点，请在海图定位中补齐后刷新。'));
      const quality=e('p',data.coordinate_quality==='map_derived_approximate'?'当前为论文区域图近似坐标，请对照海图核对并保留其误差说明。':'坐标来源和配准误差见海图定位记录。');box.append(quality);
      const choices=new Map((data.choices||[]).map(p=>[p.point_id,p])),bindings=data.navigation_binding?.assignments||[],inputs=[];
      const list=e('datalist');list.id='route-choices-'+s.key;
      for(const p of choices.values()){const o=e('option',p.point_id+' · x='+p.pixel_x.toFixed(2)+', y='+p.pixel_y.toFixed(2));o.value=p.point_id;list.append(o)}box.append(list);
      let active=null;const prompt=e('p','先选择要标注的路线节点。');
      for(let i=0;i<route.length;i++){
        const p=route[i],name=p.point_role==='start'?'S':p.point_role==='end'?'E':'T'+i,row=e('div');row.className='route-binding-row';
        const label=e('label',name+' · 经度 '+p.longitude_deg_e.toFixed(6)+'，纬度 '+p.latitude_deg_n.toFixed(6)),input=e('input');input.value=bindings.find(a=>a.route_order===i)?.point_id||'';input.setAttribute('list',list.id);input.setAttribute('aria-label',s.key+' '+name+' 对应点编号');label.append(input);
        const pick=e('button',name+' 在图上选点');pick.type='button';pick.addEventListener('click',()=>{active=i;prompt.textContent='现在点击剖面上对应 '+name+' 的已提取点。'});
        row.append(label,pick);box.append(row);inputs.push({input,order:i,name});
      }
      const preview=e('div');preview.className='image-stage route-point-picker';const image=e('img');image.src=s.urls['original.png'];image.alt='选择测线起点、终点和拐点对应的剖面点';
      const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox',`0 0 ${s.width} ${s.height}`);svg.setAttribute('aria-label',s.key+' 起终点与拐点对应图');preview.append(image,svg);box.append(prompt,preview);
      function draw(){
        svg.replaceChildren();for(const p of choices.values()){const dot=document.createElementNS(ns,'circle');dot.setAttribute('cx',p.pixel_x);dot.setAttribute('cy',p.pixel_y);dot.setAttribute('r',1);dot.setAttribute('fill','#b523c5');svg.append(dot)}
        for(const r of inputs){const p=choices.get(r.input.value.trim());if(!p)continue;const dot=document.createElementNS(ns,'circle');dot.setAttribute('cx',p.pixel_x);dot.setAttribute('cy',p.pixel_y);dot.setAttribute('r',5);dot.setAttribute('fill','#087b3d');dot.setAttribute('stroke','white');svg.append(dot);
          const text=document.createElementNS(ns,'text'),point=route[r.order];text.setAttribute('x',Math.max(3,Math.min(p.pixel_x+8,s.width-200)));text.setAttribute('y',Math.max(12,p.pixel_y-8));text.setAttribute('font-size',Math.max(11,s.width/130));text.setAttribute('fill','#086b35');text.setAttribute('paint-order','stroke');text.setAttribute('stroke','white');text.setAttribute('stroke-width',2);text.textContent=r.name+' '+p.point_id+' · '+point.longitude_deg_e.toFixed(6)+', '+point.latitude_deg_n.toFixed(6);svg.append(text)}
      }
      for(const r of inputs)r.input.addEventListener('input',draw);
      svg.addEventListener('click',event=>{if(active===null){prompt.textContent='先点击某个节点旁的“在图上选点”。';return}const rect=svg.getBoundingClientRect(),x=(event.clientX-rect.left)*s.width/rect.width,y=(event.clientY-rect.top)*s.height/rect.height;let best=null,distance=Infinity;for(const p of choices.values()){const d=Math.hypot(p.pixel_x-x,p.pixel_y-y);if(d<distance){distance=d;best=p}}if(!best||distance>Math.max(8,s.width/90)){prompt.textContent='点击位置附近没有已提取点，请放大核对；缺失的端点需要补充裁图或取点。';return}inputs[active].input.value=best.point_id;prompt.textContent=inputs[active].name+' 已选择 '+best.point_id+'，保存前请核对位置。';draw()});draw();
      const evidence=e('textarea');evidence.rows=2;evidence.value=data.navigation_binding?.evidence||'';evidence.placeholder='记录对应依据，例如原文里程、炮点/CDP、方位与图号';box.append(evidence);
      const check=e('input');check.type='checkbox';const confirmed=e('label','已对照海图与原文核对全部节点坐标及剖面点对应关系');confirmed.append(check);box.append(confirmed);
      const save=e('button','3 · 保存对应关系并更新点表');save.type='button';box.append(save);
      save.addEventListener('click',async()=>{save.disabled=true;try{
        if(!check.checked)throw Error('请先核对并勾选全部节点确认。');
        if(!state.has_start||!state.has_end)throw Error('请先在海图定位中补齐起点和终点。');
        if(inputs.some(r=>!choices.has(r.input.value.trim())))throw Error('请为每个起点、终点及拐点选择有效的对应点编号。');
        if(new Set(inputs.map(r=>r.input.value.trim())).size!==inputs.length)throw Error('不同路线节点不能绑定同一个剖面点。');
        await ctx.request('/api/postprocess/navigation',{job_id:ctx.job,section_key:s.key,record_id:data.record_id,confirmed:true,coordinates_reviewed:true,require_complete:true,evidence:evidence.value,assignments:inputs.map(r=>({route_order:r.order,point_id:r.input.value.trim()}))});
        status.textContent='已保存；正在更新节点标注和最终17列点表。';await ctx.onSaved(s.key);
      }catch(error){status.textContent=error.message;save.disabled=false}});
      if(s.urls['postprocess/route_point_bindings.csv']){const audit=e('a','下载起终点与拐点对应核对表');audit.href=s.urls['postprocess/route_point_bindings.csv']+'?download=1';audit.setAttribute('download','');box.append(audit)}
      box.append(e('p','最终表固定17列。只在已核对节点对应行写 longitude_deg_e 与 latitude_deg_n；节点类型保存在 notes，其他点的经纬度留空。'));
    }catch(error){status.textContent=error.message;loaded=false}
  };
  if(ctx.inline)load();else{panel.addEventListener('toggle',load);if(ctx.open)panel.open=true;}
}};
