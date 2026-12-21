/* Independent section records; reviewed geometry is saved as a non-destructive revision. */
'use strict';
(() => {
  const $=id=>document.getElementById(id),params=new URLSearchParams(location.search),parts=location.pathname.split('/');
  const job=params.get('job')||(parts[1]==='results'?decodeURIComponent(parts[2]||''):'');
  const embedded=params.get('embedded')==='1';if(embedded){document.body.classList.add('embedded');document.querySelector('nav').hidden=true}
  let token='',data=null,supportsOriginalAxis=false,supportsOriginEdit=false,originEditor=null,lastFilter='all';const activeViews=new Map();
  const el=(tag,text,cls)=>{const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e};
  async function request(url,value){if(url==='/api/postprocess/axis'&&!supportsOriginalAxis)throw Error('请在当前论文处理结束后重新启动服务，再保存边界和刻度。');if(value!==undefined&&originEditor&&url!=='/api/postprocess/origin')throw Error('请先保存或取消正在调整的原点。');const args={headers:{'X-App-Token':token}};if(value!==undefined){args.method='POST';args.headers['Content-Type']='application/json';args.body=JSON.stringify(value)}const r=await fetch(url,args);const v=await r.json();if(!r.ok)throw Error(v.error||'无法读取剖面');return v}
  function message(text,error=false){$('profileStatus').textContent=text;$('profileStatus').className='status-box'+(error?' error':'');$('profileStatus').hidden=!text}
  const clean=v=>v||'原文依据尚待核对';
  function link(text,url,download=false){const a=el('a',text);a.href=url;if(download)a.setAttribute('download','');else{a.target='_blank';a.rel='noopener'}return a}
  const depthSelection=new Set(),depthOutcomes=new Map();
  let depthRows=[],depthRunning=false,curveName='velocity.csv';
  const depthConfirm=$('batchDepthConfirm'),depthCurve=$('batchDepthCurve'),depthUpload=$('batchDepthFile');
  const depthRun=$('batchDepthRun'),depthDatum=$('batchDepthDatum'),depthReference=$('batchDepthReference'),depthTop=$('batchDepthTop');

  function depthUnavailable(s){
    if(s.status!=='done'||!s.valid_point_count)return '暂无可用的提取点';
    const axis=s.axis_info;
    if(axis?.type!=='time')return axis?.type==='distance'?'距离型剖面':'轴类型待核对';
    if(axis.travel_time_kind==='owt')return '单程走时';
    if(!axis.calibrated)return '时间刻度待标定';
    if(s.data_completeness?.depth_missing_count===0&&!depthConverted(s))return '已有完整深度';
    return '';
  }
  function depthConverted(s){
    return depthOutcomes.get(s.key)?.ok===true||s.time_depth_status?.conversion_confirmed===true;
  }
  function selectedDepthRows(){return depthRows.filter(({section,check})=>check.checked&&!check.disabled).map(({section})=>section)}
  function depthNumber(input){return input.value.trim()&&Number.isFinite(Number(input.value))}
  function updateDepthControls(){
    const selected=selectedDepthRows(),horizontal=selected.some(s=>s.axis_info.axis==='x');
    $('batchDepthCount').textContent='已选 '+selected.length+' 条';
    $('batchDepthTopLabel').hidden=!horizontal;
    $('batchDepthAll').disabled=!depthRows.some(({section,check})=>!check.disabled&&!depthConverted(section));
    $('batchDepthClear').disabled=!selected.length;
    depthRun.disabled=depthRunning||!selected.length||!depthConfirm.checked||!depthCurve.value.trim()||!depthNumber(depthDatum)||!depthNumber(depthReference)||horizontal&&!depthNumber(depthTop);
  }
  function depthInputsChanged(){depthConfirm.checked=false;updateDepthControls()}
  function renderDepthSections(){
    const list=$('batchDepthSections');list.replaceChildren();
    depthRows=data.sections.map(section=>{
      const identity=section.identity||{},stage=section.source_stage_evidence;
      const title=[identity.profile_id||section.source_figure_id||section.name||section.key,
        stage?.period_title||identity.source_stage,section.source_pdf_page?'PDF 第 '+section.source_pdf_page+' 页':null].filter(Boolean).join(' · ');
      const check=el('input');check.type='checkbox';check.setAttribute('aria-label',title);
      const unavailable=depthUnavailable(section),outcome=depthOutcomes.get(section.key);
      check.disabled=!!unavailable;check.checked=!check.disabled&&depthSelection.has(section.key);
      if(check.disabled)depthSelection.delete(section.key);
      const state=el('span',outcome?.text||unavailable||(depthConverted(section)?'已换算，可重新计算':'可换算'),outcome?.ok===false?'error-text':'hint');
      const description=el('span',title);description.append(state);
      const label=el('label');label.append(check,description);list.append(label);
      check.addEventListener('change',()=>{if(check.checked)depthSelection.add(section.key);else depthSelection.delete(section.key);depthInputsChanged()});
      return {section,check,state};
    });
    $('batchDepth').hidden=!depthRows.length;
    depthInputsChanged();
  }
  $('batchDepthAll').addEventListener('click',()=>{
    for(const {section,check} of depthRows){
      if(check.disabled||depthConverted(section))continue;
      check.checked=true;depthSelection.add(section.key);
    }
    depthInputsChanged();
  });
  $('batchDepthClear').addEventListener('click',()=>{
    depthSelection.clear();for(const {check} of depthRows)check.checked=false;
    depthInputsChanged();
  });
  function depthStatus(text,error=false){
    const status=$('batchDepthStatus');status.hidden=false;status.textContent=text;status.className=error?'error-text':'';
  }
  for(const input of [depthCurve,depthDatum,depthReference,depthTop])input.addEventListener('input',depthInputsChanged);
  depthConfirm.addEventListener('change',updateDepthControls);
  depthUpload.addEventListener('change',async()=>{
    depthInputsChanged();const file=depthUpload.files[0];if(!file)return;
    try{
      if(file.size>1024*1024)throw Error('层速度 CSV 最大为 1 MB。');
      const contents=await file.text();if(depthUpload.files[0]!==file)return;
      depthCurve.value=contents;curveName=file.name;depthInputsChanged();depthStatus('已导入 '+file.name);
    }catch(error){depthStatus(error.message,true)}
  });
  depthRun.addEventListener('click',async()=>{
    if(depthRun.disabled||depthRunning)return;
    if(originEditor)return depthStatus('请先保存或取消正在调整的原点。',true);
    if(document.querySelector('[data-unsaved-edits="true"]'))return depthStatus('请先保存或撤销未保存的点位修改。',true);
    const selected=selectedDepthRows(),fields=$('batchDepthFields'),cards=$('profileCards');
    const openKey=[...cards.querySelectorAll('.profile-card[open]')][0]?.id;
    const common={job_id:job,confirmed:true,conversion_confirmed:true,curve_csv:depthCurve.value,curve_name:curveName,
      velocity_kind:'interval',time_datum_s:Number(depthDatum.value),reference_depth_m:Number(depthReference.value)};
    const top=Number(depthTop.value);
    depthRunning=true;fields.disabled=true;cards.inert=true;$('profileFilter').disabled=$('refreshProfiles').disabled=true;
    let saved=0;
    try{
      for(const [index,section] of selected.entries()){
        depthStatus('正在计算 '+(index+1)+' / '+selected.length+' 条剖面…');
        let outcome;
        try{
          const payload={...common,section_key:section.key};if(section.axis_info.axis==='x')payload.top_twt_s=top;
          await request('/api/postprocess/time-depth',payload);
          saved++;depthSelection.delete(section.key);outcome={ok:true,text:'已更新深度'};
        }catch(error){outcome={ok:false,text:error.message}}
        depthOutcomes.set(section.key,outcome);
        const row=depthRows.find(({section:s})=>s.key===section.key);
        row.state.textContent=outcome.text;row.state.className=outcome.ok?'hint':'error-text';
      }
      if(saved)await refresh(openKey);
      const failed=selected.length-saved;
      depthStatus('已更新 '+saved+' 条剖面'+(failed?'，'+failed+' 条未更新，请查看列表中的原因。':'。'),!!failed);
    }finally{
      depthRunning=false;fields.disabled=false;cards.inert=false;$('profileFilter').disabled=$('refreshProfiles').disabled=false;
      renderDepthSections();
    }
  });
  function originOf(s){
    const axis=s.axis_info||{};
    return axis.coordinate_reference==='panel_boundaries'?axis.panel_origin_px:axis.panel_origin_px??s.screenshot_axes?.origin_px;
  }
  function originDescription(s){
    const axes=s.screenshot_axes||{},axis=s.axis_info||{},point=originOf(s);
    if(!point)return '计算原点待确定。请在「对比」中标出绘图区左边界与上边界的交点。';
    const boundary=axis.coordinate_reference==='panel_boundaries';
    const x=boundary?axis.x_km_per_px:axes.right_km_per_px,z=boundary?axis.depth_km_per_px:axes.down_depth_km_per_px;
    const rate=(v,unit)=>Number(v.toPrecision(6))+' '+unit+'/px';
    const vertical=Number.isFinite(z)?rate(z*1000,'m'):Number.isFinite(axes.down_source_s_per_px)?rate(axes.down_source_s_per_px,'s'):'待核对';
    const estimated=axis.distance_calibration?.is_estimate||axis.distance_calibration?.source==='published_fig1_map_chainage_estimate';
    return '计算原点 O 对应原图像素 ('+point.join(', ')+')。里程向右 '+(Number.isFinite(x)?(estimated?'约 ':'')+rate(x,'km')+(estimated?'（经纬度估算）':''):'待核对')+'，纵向向下 '+vertical+'。';
  }
  function originMarker(stage,s){
    const mark=el('span',undefined,'origin-marker');
    mark.setAttribute('aria-hidden','true');stage.append(mark);
    function place(point){
      mark.hidden=!Array.isArray(point)||point.length!==2||!point.every(Number.isFinite);
      if(mark.hidden)return;
      mark.style.left=(100*point[0]/s.width)+'%';mark.style.top=(100*point[1]/s.height)+'%';
    }
    place(originOf(s));return place;
  }
  function originControls(panel,tools,stages,s,ctx,description){
    let saved=originOf(s)??null;
    const markers=stages.map(stage=>originMarker(stage,s));
    const toggle=el('button','调整原点'),form=el('div',undefined,'origin-form'),status=el('span',undefined,'hint');
    toggle.type='button';toggle.setAttribute('aria-expanded','false');status.setAttribute('role','status');
    form.hidden=true;tools.append(toggle);panel.append(form);
    const fields=['X','Y'].map(axis=>{
      const label=el('label',axis+'（px）'),input=el('input');input.type='number';input.min=0;input.step='any';
      input.setAttribute('aria-label',s.key+' 原点 '+axis);label.append(input);form.append(label);return input;
    });
    const save=el('button','保存原点'),cancel=el('button','取消');save.type=cancel.type='button';form.append(save,cancel,status);
    let saving=false;
    function preview(){
      const point=fields.map(f=>f.value.trim()===''?NaN:Number(f.value));
      const valid=point.every((v,i)=>Number.isFinite(v)&&v>=0&&v<(i?s.height:s.width));
      for(const place of markers)place(valid?point:null);
      save.disabled=!valid||!!saved&&point.every((v,i)=>v===saved[i]);
      status.textContent=valid?'可在原图或描线上点选边界交点，也可输入原图像素。':'请在图上点选边界交点，或输入图内的 X、Y 像素。';
    }
    function edit(open){
      form.hidden=!open;toggle.setAttribute('aria-expanded',String(open));toggle.hidden=open;
      originEditor=open?s.key:null;
      for(const stage of stages)stage.setAttribute('data-pick-origin',String(open));
      if(open){fields.forEach((f,i)=>f.value=saved?String(saved[i]):'');preview();fields[0].focus?.({preventScroll:true})}
      else{for(const place of markers)place(saved)}
    }
    if(!s.axis_info&&supportsOriginEdit){
      toggle.disabled=true;
      ctx.request('/api/postprocess/'+encodeURIComponent(job)+'/'+s.key).then(data=>{
        if(!data.axis_info)return;
        s.axis_info=data.axis_info;saved=originOf(s)??null;
        for(const place of markers)place(saved);
        description.textContent=originDescription(s);
      }).catch(error=>message(error.message,true)).finally(()=>{toggle.disabled=false});
    }
    toggle.addEventListener('click',()=>{
      if(!supportsOriginEdit)return message('当前服务需要重新启动才能保存原点。',true);
      if(originEditor)return message('请先保存或取消正在调整的原点。',true);
      if(ctx.hasUnsavedEdits())return message('请先保存或撤销取点修改。',true);
      message('');edit(true);
    });
    for(const input of fields)input.addEventListener('input',preview);
    for(const stage of stages)stage.addEventListener('click',event=>{
      if(form.hidden||saving)return;
      const box=stage.getBoundingClientRect();
      if(box.width<=0||box.height<=0)return;
      const values=[(event.clientX-box.left)*s.width/box.width,(event.clientY-box.top)*s.height/box.height];
      fields.forEach((f,i)=>f.value=String(Math.max(0,Math.min((i?s.height:s.width)-1,Math.round(values[i])))));preview();
    });
    cancel.addEventListener('click',()=>{edit(false);message('');toggle.focus?.()});
    save.addEventListener('click',async()=>{
      if(save.disabled||saving)return;
      saving=true;save.disabled=cancel.disabled=true;fields.forEach(f=>f.disabled=true);status.textContent='正在保存…';
      try{
        const payload={job_id:job,section_key:s.key,panel_origin_px:fields.map(f=>Number(f.value)),confirmed:true};
        if(s.axis_info?.coordinate_reference==='panel_boundaries')payload.expected_origin_px=saved;
        await ctx.request('/api/postprocess/origin',payload);
        saved=payload.panel_origin_px;s.axis_info={...s.axis_info,panel_origin_px:saved};
        description.textContent=originDescription(s);edit(false);toggle.disabled=true;
        await ctx.onSaved(s.key);
      }catch(error){preview();status.textContent=error.message}
      finally{saving=false;toggle.disabled=cancel.disabled=false;fields.forEach(f=>f.disabled=false)}
    });
  }
  function svgGeometry(svg,graph,s){
    const ns='http://www.w3.org/2000/svg',nodes=new Map(graph.nodes.map(n=>[n.node_id,n]));svg.setAttribute('viewBox',`0 0 ${s.width} ${s.height}`);
    function edges(items){return items.map(e=>{const a=nodes.get(e.from_node),b=nodes.get(e.to_node);return a&&b?`M${a.pixel_x},${a.pixel_y}L${b.pixel_x},${b.pixel_y}`:''}).join(' ')}
    function path(d,color,width,kind,fill='none'){const p=document.createElementNS(ns,'path');p.setAttribute('d',d);p.setAttribute('stroke',color);p.setAttribute('stroke-width',width);p.setAttribute('stroke-linecap','round');p.setAttribute('stroke-linejoin','round');p.setAttribute('fill',fill);p.setAttribute('data-layer',kind);svg.append(p);return p}
    path(edges(graph.edges.filter(e=>(e.status==='validated'||e.status==='manual_confirmed')&&e.accepted!==false)),'#00b7d4',1.3,'lines');
    path(edges(graph.edges.filter(e=>e.boundary_relation==='top_bottom_coincident'&&e.accepted!==false)),'#d56800',2,'lines');
    path(edges([...(graph.pending||[]),...(graph.display_bridges||[])]),'#e02c28',1.3,'review');
    const dots=graph.nodes.map(n=>`M${n.pixel_x},${n.pixel_y}h0`).join(' ');
    path(dots,'#b523c5',3,'points').setAttribute('vector-effect','non-scaling-stroke');
    for(const marker of s.route_markers||[]){const circle=document.createElementNS(ns,'circle');for(const [key,value]of Object.entries({cx:marker.pixel_x,cy:marker.pixel_y,r:5,fill:'#087b3d',stroke:'white','stroke-width':1.5,'data-layer':'navigation'}))circle.setAttribute(key,value);const text=document.createElementNS(ns,'text');for(const [key,value]of Object.entries({x:Math.max(3,Math.min(marker.pixel_x+8,s.width-200)),y:Math.max(12,marker.pixel_y-8),'font-size':Math.max(11,s.width/130),fill:'#086b35',stroke:'white','stroke-width':2,'paint-order':'stroke','data-layer':'navigation'}))text.setAttribute(key,value);text.textContent=marker.label+' '+marker.point_id+' · '+marker.longitude_deg_e.toFixed(6)+', '+marker.latitude_deg_n.toFixed(6);svg.append(circle,text)}
  }
  function card(s,index,openKey){
    const id=s.identity||{},stage=s.source_stage_evidence,stageText=stage?(stage.resolved?stage.period_title:'时期待核实'):id.source_stage;
    const detail=el('details',undefined,'profile-card'),sum=el('summary'),heading=el('div');
    heading.append(el('h2',(id.profile_id||s.source_figure_id||s.name||s.key)+(stageText?' · '+stageText:'')),el('span',[id.paper_id,s.source_figure_id,s.printed_page?'论文第 '+s.printed_page+' 页':null,s.source_pdf_page?'PDF 第 '+s.source_pdf_page+' 页':null].filter(Boolean).join(' · '),'hint'));
    sum.append(heading,el('span',s.status==='done'?'待复核':'提取失败','profile-badge'+(s.status==='done'?'':' failed')));detail.append(sum);detail.id=s.key;detail.open=openKey?s.key===openKey:index===0;
    const body=el('div',undefined,'profile-body'),metrics=el('div',undefined,'profile-metrics'),complete=s.data_completeness,q=s.sampling_summary;
    const originSummary=el('p',undefined,'hint');
    if(s.status==='done'){
      metrics.append(el('span',s.valid_point_count+' 点'));
      if(s.zero_depth_ends?.added_count)metrics.append(el('span','含零深度补点 '+s.zero_depth_ends.added_count+' 个'));
      if(q)metrics.append(el('span','点距 '+(typeof q.spacing_median_px==='number'?q.spacing_median_px.toFixed(2):q.horizontal_step_px)+' px'));
      if(complete)metrics.append(el('span','深度已填 '+complete.depth_populated_count+'/'+complete.point_count,complete.depth_missing_count?'metric-pending':''));
      metrics.append(el('span',s.point_navigation_summary?.approximate?'估算定位 · 待核实':s.point_navigation_summary?.complete?'定位已完成':'定位待完成',s.point_navigation_summary?.complete?'':'metric-pending'));
      if(s.pending_connection_count)metrics.append(el('span',s.pending_connection_count+' 条待确认连接','metric-pending'));
      if(s.deleted_point_count)metrics.append(el('span','已删除 '+s.deleted_point_count+' 点'));
      body.append(metrics);
      const distance=s.axis_info?.distance_calibration;
      if(s.axis_info?.horizontal_scale_notice)body.append(el('p',s.axis_info.horizontal_scale_notice,'status-box'));
      if(distance?.source==='published_fig1_map_chainage_estimate'){
        body.append(el('p','图 1 测线 '+distance.line+' 约 '+Math.round(distance.map_length_km)+' km。'+distance.evidence,'hint'));
      }
      if(s.urls['postprocess/points_before_review.csv']){
        const tables=el('div',undefined,'profile-tools');
        tables.append(link('提取时点表（已标定）',s.urls['postprocess/points_before_review.csv']+'?download=1',true));
        if(s.joint_table)tables.append(link('当前修订点表',s.urls[s.joint_table]+'?download=1',true));
        body.append(tables);
      }
      originSummary.textContent=originDescription(s);body.append(originSummary);
    }
    if(s.status!=='done')body.append(el('p',s.reason||'未生成有效点表，请核对原图。','profile-warning profile-failed'));
    if(complete?.depth_missing_count)body.append(el('p',complete.depth_missing_count+' 个点缺少深度，请核对刻度。','profile-warning'));
    if(complete?.depth_above_zero_count)body.append(el('p',complete.depth_above_zero_count+' 个点位于零深度线以上，请核对。','profile-warning'));
    if(s.line_continuity&&!s.line_continuity.display_connected)body.append(el('p',s.line_continuity.display_component_count+' 处未连通，请核对缺口。','profile-warning'));
    if(s.unexplained_missing_trace_count)body.append(el('p','存在未解释的漏采道，请核对原图。','profile-warning'));
    const tabs=el('div',undefined,'profile-tabs'),workspace=el('div',undefined,'profile-workspace'),panels=new Map(),buttons=new Map(),mounted=new Set(),focusHandlers=new Map();tabs.setAttribute('role','tablist');tabs.setAttribute('aria-label',s.key+' 查看方式');
    const modes=s.status==='done'?[['compare','对比'],['edit','取点'],['navigation','经纬度']]:[['compare','对比']];
    function compare(panel,ctx){
      if(!s.urls['original.png']){panel.append(el('p','没有可用原图。','hint'));return}
      const tools=el('div',undefined,'profile-tools'),scroll=el('div',undefined,'comparison-scroll'),pair=el('div',undefined,'comparison-pair'),stages=[];let svg=null;
      for(const label of ['原图','描线']){const figure=el('figure'),imageStage=el('div',undefined,'image-stage'),img=el('img');img.src=s.urls['original.png'];img.alt=s.name+' · '+label;img.loading='lazy';img.width=s.width;img.height=s.height;imageStage.append(img);stages.push(imageStage);if(label==='描线'&&s.urls['graph.json']){svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('aria-label','青色连线、紫红点位、红色待确认连线');imageStage.append(svg)}figure.append(el('figcaption',label),imageStage);pair.append(figure)}scroll.append(pair);
      for(const [kind,label,accessible]of [['lines','连线','青色连线'],['points','取点','紫红点位'],['review','待确认','待确认连线'],['navigation','定位','起终点与拐点']]){const l=el('label',undefined,'layer-toggle'),c=el('input'),swatch=el('span',undefined,'layer-swatch');c.type='checkbox';c.checked=true;c.setAttribute('aria-label',s.key+' '+accessible);swatch.setAttribute('data-kind',kind);swatch.setAttribute('aria-hidden','true');l.append(c,swatch,el('span',label));tools.append(l);c.addEventListener('change',()=>{svg?.querySelectorAll('[data-layer="'+kind+'"]').forEach(p=>p.style.display=c.checked?'':'none')})}
      const zoom=el('input'),zl=el('label','放大');zoom.type='range';zoom.min=100;zoom.max=400;zoom.step=25;zoom.value=100;zoom.setAttribute('aria-label',s.key+' 同步放大');zl.append(zoom);tools.append(zl);zoom.addEventListener('input',()=>pair.style.width=zoom.value+'%');panel.append(tools);if(s.status==='done'&&s.urls['graph.json'])originControls(panel,tools,stages,s,ctx,originSummary);panel.append(scroll);
      if(svg)request(s.urls['graph.json']).then(graph=>svgGeometry(svg,graph,s)).catch(error=>panel.append(el('p','描线载入失败：'+error.message,'profile-warning')));
    }
    function focusWorkspace(kind){const run=()=>{if(detail.open&&detail.isConnected!==false&&activeViews.get(s.key)===kind)focusHandlers.get(kind)?.()};if(window.requestAnimationFrame)window.requestAnimationFrame(run);else Promise.resolve().then(run)}
    function activate(kind,focus=false){
      if(originEditor===s.key&&kind!=='compare')return message('请先保存或取消正在调整的原点。',true);
      activeViews.set(s.key,kind);
      originSummary.hidden=kind==='edit';
      for(const [key,panel]of panels){const selected=key===kind;panel.hidden=!selected;buttons.get(key).setAttribute('aria-selected',String(selected));buttons.get(key).tabIndex=selected?0:-1}
      if(focus)buttons.get(kind).focus?.();
      if(!detail.open)return;if(mounted.has(kind)){focusWorkspace(kind);return}mounted.add(kind);
      const hasUnsaved=()=>!!document.querySelector('[data-unsaved-edits="true"]');const panel=panels.get(kind),context={job,request:async(url,value)=>{if(value!==undefined&&(url.startsWith('/api/postprocess/')||['/api/navigation/measure','/api/navigation/save','/api/navigation/reuse'].includes(url))&&!url.endsWith('/review')&&hasUnsaved())throw Error('请先保存或撤销取点修改。');return request(url,value)},onSaved:refresh,inline:true,allSections:data.sections,hasUnsavedEdits:hasUnsaved,onDirty:dirty=>{const tab=buttons.get('edit');tab?.setAttribute('data-dirty',String(dirty));tab?.setAttribute('aria-label',dirty?'取点，有未保存的修改':'取点')}};
      context.registerFocus=callback=>{focusHandlers.set(kind,callback);focusWorkspace(kind)};
      if(kind==='compare')compare(panel,context);
      else if(kind==='edit'&&window.SedimentPostprocess)window.SedimentPostprocess.attach(panel,s,context);
      else if(kind==='navigation'&&window.SedimentRouteBinding)window.SedimentRouteBinding.attach(panel,s,context);
      else panel.append(el('p','工具未加载，请刷新页面。','profile-warning'));
    }
    for(const [kind,label]of modes){const button=el('button',label,'profile-tab'),panel=el('section',undefined,'profile-view');button.type='button';button.id=s.key+'-tab-'+kind;button.setAttribute('role','tab');button.setAttribute('aria-controls',s.key+'-view-'+kind);panel.id=s.key+'-view-'+kind;panel.setAttribute('role','tabpanel');panel.setAttribute('aria-labelledby',button.id);button.addEventListener('click',()=>activate(kind));button.addEventListener('keydown',event=>{const i=modes.findIndex(v=>v[0]===kind),next=event.key==='Home'?0:event.key==='End'?modes.length-1:event.key==='ArrowRight'?(i+1)%modes.length:event.key==='ArrowLeft'?(i-1+modes.length)%modes.length:null;if(next!==null){event.preventDefault?.();activate(modes[next][0],true)}});buttons.set(kind,button);panels.set(kind,panel);tabs.append(button);workspace.append(panel)}
    body.append(tabs,workspace);let active=activeViews.get(s.key)||(detail.open&&params.get('view')==='navigation'?'navigation':'compare');if(!panels.has(active))active='compare';activate(active);detail.addEventListener('toggle',()=>{if(detail.open)activate(activeViews.get(s.key)||'compare')});
    const records=el('details',undefined,'profile-evidence'),meta=el('div',undefined,'profile-meta');records.append(el('summary','论文与核对记录'));
    for(const [name,value]of [['文献编号',id.paper_id],['原文剖面代号',id.profile_id],['恢复阶段',stageText],['界面名称',id.horizon_name],['界面类型',id.horizon_type],['论文页码',s.source_pdf_page]])meta.append(el('p',name+'：'+clean(value)));
    if(stage?.original_label&&stage.original_label!==stageText)meta.append(el('p','原图阶段标签　'+stage.original_label));
    records.append(meta);
    if(stage)records.append(el('p',stage.resolved?'时期依据：'+(stage.method==='verified_exact_pdf_figure_six_panels'?'已核实原PDF、图号和六幅分图布局':stage.method==='user_reviewed'?'人工核实':'本剖面标签或提供的阶段元数据'):'时期尚未填写的原因：'+stage.reason,'hint'));
    const origin=s.navigation,end=origin?.route_points?.find(p=>p.point_role==='end'),auto=s.automatic_navigation||{};
    if(origin)records.append(el('p','起点：'+origin.longitude_deg_e.toFixed(6)+', '+origin.latitude_deg_n.toFixed(6)+' · '+origin.navigation_method,'hint'));
    else records.append(el('p','定位依据：'+((auto.reasons||[]).join(' ')||'尚未取得可验证的原始测线坐标。'),'hint'));
    if(end)records.append(el('p','终点：'+end.longitude_deg_e.toFixed(6)+', '+end.latitude_deg_n.toFixed(6),'hint'));
    if(s.urls['navigation_analysis.json'])records.append(link('定位核查记录',s.urls['navigation_analysis.json']));
    if(complete?.depth_missing_reason)records.append(el('p',complete.depth_missing_reason,'hint'));
    if(s.connection_repair?.repaired_count)records.append(el('p','按原图证据恢复 '+s.connection_repair.repaired_count+' 段连接。','hint'));
    if(s.edge_audit){for(const side of ['left','right']){const a=s.edge_audit.sides[side];records.append(el('p',(side==='left'?'左':'右')+'边框：检查 '+a.examined_point_count+' 点，通过 '+a.verified_point_count+' 点。','hint'))}if(s.urls['edge_point_audit.csv'])records.append(link('边缘检查记录',s.urls['edge_point_audit.csv']+'?download=1',true))}
    if(s.thin_layer_audit)records.append(el('p','薄层保护：'+s.thin_layer_audit.guarded_point_count+' 点。','hint'));
    if(s.shared_boundary_summary)records.append(el('p','上下边界重合 '+s.shared_boundary_summary.segment_count+' 段；重合不代表深度为0。','hint'));
    body.append(records);detail.append(body);return detail;
  }
  function draw(openKey){
    renderDepthSections();
    if(typeof openKey!=='string')openKey=data.sections.find(s=>s.status==='done')?.key||null;
    const f=$('profileFilter').value,visible=data.sections.filter(s=>f==='all'||f==='done'&&s.status==='done'||f==='failed'&&s.status!=='done'||f==='pending'&&s.pending_connection_count>0);lastFilter=f;$('profileCards').replaceChildren();let index=0;
    const groups=[['time','时间剖面'],['distance','距离剖面'],['unknown','轴类型待确认']].map(([kind,title])=>({title,sections:visible.filter(s=>(s.axis_info?.type||'unknown')===kind)})).filter(g=>g.sections.length);
    for(const {title,sections}of groups){const group=el('section',undefined,'profile-axis-group');if(groups.length>1)group.append(el('h2',title+' · '+sections.length));for(const s of sections)group.append(card(s,index++,openKey));$('profileCards').append(group)}
    const successful=data.sections.filter(s=>s.status==='done'),complete=successful.filter(s=>s.point_navigation_summary?.complete).length;$('profileSummary').textContent=data.sections.length+' 条剖面 · 定位完成 '+complete+'/'+successful.length+(successful.some(s=>s.point_navigation_summary?.approximate)?' · 估算定位 '+successful.filter(s=>s.point_navigation_summary?.approximate).length:'');
    if(!visible.length)$('profileCards').append(el('p','没有符合条件的剖面。','hint'));
  }
  async function refresh(openKey){if(typeof openKey!=='string')openKey=null;if(!job)return message('请从批量提取任务点击“按剖面查看结果”。',true);try{data=await request('/api/profiles/'+encodeURIComponent(job));draw(openKey);message('')}catch(e){message(e.message,true)}}
  $('profileFilter').addEventListener('change',()=>{if(originEditor){$('profileFilter').value=lastFilter;return message('请先保存或取消正在调整的原点。',true)}draw()});$('refreshProfiles').addEventListener('click',()=>originEditor?message('请先保存或取消正在调整的原点。',true):document.querySelector('[data-unsaved-edits="true"]')?message('请先保存或撤销取点修改。',true):refresh());
  window.addEventListener('message',event=>{if(!depthRunning&&!originEditor&&event.origin===location.origin&&event.data?.type==='sediment-navigation-saved'&&event.data.job_id===job)refresh(event.data.section_key)});
  (async()=>{try{const boot=await request('/api/bootstrap');token=boot.token;supportsOriginalAxis=boot.panel_boundary_zero===true;supportsOriginEdit=boot.editable_panel_origin===true;if(!boot.per_section_results||!boot.automatic_navigation)throw Error('服务版本较旧，请重新运行“打开工具合集.cmd”。');await refresh(params.get('section'))}catch(e){message(e.message,true)}})();
})();
