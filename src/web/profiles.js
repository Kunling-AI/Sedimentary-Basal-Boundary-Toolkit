/* Independent section records; reviewed geometry is saved as a non-destructive revision. */
'use strict';
(() => {
  const $=id=>document.getElementById(id),params=new URLSearchParams(location.search),parts=location.pathname.split('/');
  const job=params.get('job')||(parts[1]==='results'?decodeURIComponent(parts[2]||''):'');
  const embedded=params.get('embedded')==='1';if(embedded){document.body.classList.add('embedded');document.querySelector('nav').hidden=true}
  let token='',data=null;const activeViews=new Map();
  const el=(tag,text,cls)=>{const e=document.createElement(tag);if(text!==undefined)e.textContent=text;if(cls)e.className=cls;return e};
  async function request(url,value){const args={headers:{'X-App-Token':token}};if(value!==undefined){args.method='POST';args.headers['Content-Type']='application/json';args.body=JSON.stringify(value)}const r=await fetch(url,args);const v=await r.json();if(!r.ok)throw Error(v.error||'无法读取剖面');return v}
  function message(text,error=false){$('profileStatus').textContent=text;$('profileStatus').className='status-box'+(error?' error':'');$('profileStatus').hidden=!text}
  const clean=v=>v||'原文依据尚待核对';
  function link(text,url,download=false){const a=el('a',text);a.href=url;if(download)a.setAttribute('download','');else{a.target='_blank';a.rel='noopener'}return a}
  function svgGeometry(svg,graph,s){
    const ns='http://www.w3.org/2000/svg',nodes=new Map(graph.nodes.map(n=>[n.node_id,n]));svg.setAttribute('viewBox',`0 0 ${s.width} ${s.height}`);
    function edges(items){return items.map(e=>{const a=nodes.get(e.from_node),b=nodes.get(e.to_node);return a&&b?`M${a.pixel_x},${a.pixel_y}L${b.pixel_x},${b.pixel_y}`:''}).join(' ')}
    function path(d,color,width,kind,fill='none'){const p=document.createElementNS(ns,'path');p.setAttribute('d',d);p.setAttribute('stroke',color);p.setAttribute('stroke-width',width);p.setAttribute('stroke-linecap','round');p.setAttribute('stroke-linejoin','round');p.setAttribute('fill',fill);p.setAttribute('data-layer',kind);svg.append(p);return p}
    path(edges(graph.edges.filter(e=>(e.status==='validated'||e.status==='manual_confirmed')&&e.accepted!==false)),'#00b7d4',1.3,'lines');
    path(edges(graph.edges.filter(e=>e.boundary_relation==='top_bottom_coincident'&&e.accepted!==false)),'#d56800',2,'lines');
    path(edges([...(graph.pending||[]),...(graph.display_bridges||[])]),'#e02c28',1.3,'review');
    const dots=(values,r)=>values.map(n=>`M${n.pixel_x-r},${n.pixel_y}a${r},${r} 0 1,0 ${r*2},0a${r},${r} 0 1,0 -${r*2},0`).join(' ');
    path(dots(graph.nodes,.65),'none',0,'points','#b523c5');
    for(const marker of s.route_markers||[]){const circle=document.createElementNS(ns,'circle');for(const [key,value]of Object.entries({cx:marker.pixel_x,cy:marker.pixel_y,r:5,fill:'#087b3d',stroke:'white','stroke-width':1.5,'data-layer':'navigation'}))circle.setAttribute(key,value);const text=document.createElementNS(ns,'text');for(const [key,value]of Object.entries({x:Math.max(3,Math.min(marker.pixel_x+8,s.width-200)),y:Math.max(12,marker.pixel_y-8),'font-size':Math.max(11,s.width/130),fill:'#086b35',stroke:'white','stroke-width':2,'paint-order':'stroke','data-layer':'navigation'}))text.setAttribute(key,value);text.textContent=marker.label+' '+marker.point_id+' · '+marker.longitude_deg_e.toFixed(6)+', '+marker.latitude_deg_n.toFixed(6);svg.append(circle,text)}
  }
  function card(s,index,openKey){
    const id=s.identity||{},stage=s.source_stage_evidence,stageText=stage?(stage.resolved?stage.period_title:'时期待核实'):id.source_stage;
    const detail=el('details',undefined,'profile-card'),sum=el('summary'),heading=el('div');
    heading.append(el('h2',(id.profile_id||s.source_figure_id||s.name||s.key)+(stageText?' · '+stageText:'')),el('span',[id.paper_id,s.source_pdf_page?'第 '+s.source_pdf_page+' 页':null].filter(Boolean).join(' · '),'hint'));
    sum.append(heading,el('span',s.status==='done'?'待复核':'提取失败','profile-badge'+(s.status==='done'?'':' failed')));detail.append(sum);detail.id=s.key;detail.open=openKey?s.key===openKey:index===0;
    const body=el('div',undefined,'profile-body'),metrics=el('div',undefined,'profile-metrics'),complete=s.data_completeness,q=s.sampling_summary;
    if(s.status==='done'){
      metrics.append(el('span',s.valid_point_count+' 点'));
      if(q)metrics.append(el('span','点距 '+(typeof q.spacing_median_px==='number'?q.spacing_median_px.toFixed(2):q.horizontal_step_px)+' px'));
      if(complete)metrics.append(el('span','深度已填 '+complete.depth_populated_count+'/'+complete.point_count,complete.depth_missing_count?'metric-pending':''));
      metrics.append(el('span',s.point_navigation_summary?.approximate?'估算定位 · 待核实':s.point_navigation_summary?.complete?'定位已完成':'定位待完成',s.point_navigation_summary?.complete?'':'metric-pending'));
      if(s.pending_connection_count)metrics.append(el('span',s.pending_connection_count+' 条待确认连接','metric-pending'));
      if(s.deleted_point_count)metrics.append(el('span','已删除 '+s.deleted_point_count+' 点'));
      body.append(metrics);
    }
    if(s.status!=='done')body.append(el('p',s.reason||'未生成有效点表，请核对原图。','profile-warning profile-failed'));
    if(complete?.depth_missing_count)body.append(el('p',complete.depth_missing_count+' 个点缺少深度，请核对刻度。','profile-warning'));
    if(complete?.depth_above_zero_count)body.append(el('p',complete.depth_above_zero_count+' 个点位于零深度线以上，请核对。','profile-warning'));
    if(s.line_continuity&&!s.line_continuity.display_connected)body.append(el('p',s.line_continuity.display_component_count+' 处未连通，请核对缺口。','profile-warning'));
    if(s.unexplained_missing_trace_count)body.append(el('p','存在未解释的漏采道，请核对原图。','profile-warning'));
    const tabs=el('div',undefined,'profile-tabs'),workspace=el('div',undefined,'profile-workspace'),panels=new Map(),buttons=new Map(),mounted=new Set(),focusHandlers=new Map();tabs.setAttribute('role','tablist');tabs.setAttribute('aria-label',s.key+' 查看方式');
    const modes=s.status==='done'?[['compare','对比'],['edit','取点'],['navigation','经纬度']]:[['compare','对比']];
    function compare(panel){
      if(!s.urls['original.png']){panel.append(el('p','没有可用原图。','hint'));return}
      const tools=el('div',undefined,'profile-tools'),scroll=el('div',undefined,'comparison-scroll'),pair=el('div',undefined,'comparison-pair');let svg=null;
      for(const label of ['原图','描线']){const figure=el('figure'),imageStage=el('div',undefined,'image-stage'),img=el('img');img.src=s.urls['original.png'];img.alt=s.name+' · '+label;img.loading='lazy';img.width=s.width;img.height=s.height;imageStage.append(img);if(label==='描线'&&s.urls['graph.json']){svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('aria-label','青色连线、紫红点位、红色待确认连线');imageStage.append(svg)}figure.append(el('figcaption',label),imageStage);pair.append(figure)}scroll.append(pair);
      for(const [kind,label,accessible]of [['lines','连线','青色连线'],['points','取点','紫红点位'],['review','待确认','待确认连线'],['navigation','定位','起终点与拐点']]){const l=el('label',undefined,'layer-toggle'),c=el('input'),swatch=el('span',undefined,'layer-swatch');c.type='checkbox';c.checked=true;c.setAttribute('aria-label',s.key+' '+accessible);swatch.setAttribute('data-kind',kind);swatch.setAttribute('aria-hidden','true');l.append(c,swatch,el('span',label));tools.append(l);c.addEventListener('change',()=>{svg?.querySelectorAll('[data-layer="'+kind+'"]').forEach(p=>p.style.display=c.checked?'':'none')})}
      const zoom=el('input'),zl=el('label','放大');zoom.type='range';zoom.min=100;zoom.max=400;zoom.step=25;zoom.value=100;zoom.setAttribute('aria-label',s.key+' 同步放大');zl.append(zoom);tools.append(zl);zoom.addEventListener('input',()=>pair.style.width=zoom.value+'%');panel.append(tools,scroll);
      if(svg)request(s.urls['graph.json']).then(graph=>svgGeometry(svg,graph,s)).catch(error=>panel.append(el('p','描线载入失败：'+error.message,'profile-warning')));
    }
    function focusWorkspace(kind){const run=()=>{if(detail.open&&detail.isConnected!==false&&activeViews.get(s.key)===kind)focusHandlers.get(kind)?.()};if(window.requestAnimationFrame)window.requestAnimationFrame(run);else Promise.resolve().then(run)}
    function activate(kind,focus=false){
      activeViews.set(s.key,kind);
      for(const [key,panel]of panels){const selected=key===kind;panel.hidden=!selected;buttons.get(key).setAttribute('aria-selected',String(selected));buttons.get(key).tabIndex=selected?0:-1}
      if(focus)buttons.get(kind).focus?.();
      if(!detail.open)return;if(mounted.has(kind)){focusWorkspace(kind);return}mounted.add(kind);
      const hasUnsaved=()=>!!document.querySelector('[data-unsaved-edits="true"]');const panel=panels.get(kind),context={job,request:async(url,value)=>{if(value!==undefined&&(url.startsWith('/api/postprocess/')||['/api/navigation/measure','/api/navigation/save','/api/navigation/reuse'].includes(url))&&!url.endsWith('/review')&&hasUnsaved())throw Error('请先保存或撤销取点修改。');return request(url,value)},onSaved:refresh,inline:true,allSections:data.sections,hasUnsavedEdits:hasUnsaved,onDirty:dirty=>{const tab=buttons.get('edit');tab?.setAttribute('data-dirty',String(dirty));tab?.setAttribute('aria-label',dirty?'取点，有未保存的修改':'取点')}};
      context.registerFocus=callback=>{focusHandlers.set(kind,callback);focusWorkspace(kind)};
      if(kind==='compare')compare(panel);
      else if(kind==='edit'&&window.SedimentPostprocess)window.SedimentPostprocess.attach(panel,s,context);
      else if(kind==='navigation'&&window.SedimentRouteBinding)window.SedimentRouteBinding.attach(panel,s,context);
      else panel.append(el('p','工具未加载，请刷新页面。','profile-warning'));
    }
    for(const [kind,label]of modes){const button=el('button',label,'profile-tab'),panel=el('section',undefined,'profile-view');button.type='button';button.id=s.key+'-tab-'+kind;button.setAttribute('role','tab');button.setAttribute('aria-controls',s.key+'-view-'+kind);panel.id=s.key+'-view-'+kind;panel.setAttribute('role','tabpanel');panel.setAttribute('aria-labelledby',button.id);button.addEventListener('click',()=>activate(kind));button.addEventListener('keydown',event=>{const i=modes.findIndex(v=>v[0]===kind),next=event.key==='Home'?0:event.key==='End'?modes.length-1:event.key==='ArrowRight'?(i+1)%modes.length:event.key==='ArrowLeft'?(i-1+modes.length)%modes.length:null;if(next!==null){event.preventDefault?.();activate(modes[next][0],true)}});buttons.set(kind,button);panels.set(kind,panel);tabs.append(button);workspace.append(panel)}
    body.append(tabs,workspace);let active=activeViews.get(s.key)||(detail.open&&params.get('view')==='navigation'?'navigation':'compare');if(!panels.has(active))active='compare';activate(active);detail.addEventListener('toggle',()=>{if(detail.open)activate(activeViews.get(s.key)||'compare')});
    const records=el('details',undefined,'profile-evidence'),meta=el('div',undefined,'profile-meta');records.append(el('summary','论文与核对记录'));
    for(const [name,value]of [['文献编号',id.paper_id],['原文剖面代号',id.profile_id],['恢复阶段',stageText],['界面名称',id.horizon_name],['界面类型',id.horizon_type],['论文页码',s.source_pdf_page]])meta.append(el('p',name+'：'+clean(value)));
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
    if(typeof openKey!=='string')openKey=data.sections.find(s=>s.status==='done')?.key||null;
    const f=$('profileFilter').value,visible=data.sections.filter(s=>f==='all'||f==='done'&&s.status==='done'||f==='failed'&&s.status!=='done'||f==='pending'&&s.pending_connection_count>0);$('profileCards').replaceChildren();let index=0;
    const groups=[['time','时间剖面 · TWT'],['distance','距离剖面'],['unknown','轴类型待确认']].map(([kind,title])=>({title,sections:visible.filter(s=>(s.axis_info?.type||'unknown')===kind)})).filter(g=>g.sections.length);
    for(const {title,sections}of groups){const group=el('section',undefined,'profile-axis-group');if(groups.length>1)group.append(el('h2',title+' · '+sections.length));for(const s of sections)group.append(card(s,index++,openKey));$('profileCards').append(group)}
    const successful=data.sections.filter(s=>s.status==='done'),complete=successful.filter(s=>s.point_navigation_summary?.complete).length;$('profileSummary').textContent=data.sections.length+' 条剖面 · 定位完成 '+complete+'/'+successful.length+(successful.some(s=>s.point_navigation_summary?.approximate)?' · 估算定位 '+successful.filter(s=>s.point_navigation_summary?.approximate).length:'');
    if(!visible.length)$('profileCards').append(el('p','没有符合条件的剖面。','hint'));
  }
  async function refresh(openKey){if(typeof openKey!=='string')openKey=null;if(!job)return message('请从批量提取任务点击“按剖面查看结果”。',true);try{data=await request('/api/profiles/'+encodeURIComponent(job));draw(openKey);message('')}catch(e){message(e.message,true)}}
  $('profileFilter').addEventListener('change',draw);$('refreshProfiles').addEventListener('click',()=>document.querySelector('[data-unsaved-edits="true"]')?message('请先保存或撤销取点修改。',true):refresh());
  window.addEventListener('message',event=>{if(event.origin===location.origin&&event.data?.type==='sediment-navigation-saved'&&event.data.job_id===job)refresh(event.data.section_key)});
  (async()=>{try{const boot=await request('/api/bootstrap');token=boot.token;if(!boot.per_section_results||!boot.automatic_navigation)throw Error('服务版本较旧，请重新运行“打开工具合集.cmd”。');await refresh(params.get('section'))}catch(e){message(e.message,true)}})();
})();
