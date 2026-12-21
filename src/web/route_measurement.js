/* Measured chart coordinate + reviewed source node -> one final CSV row. */
'use strict';
window.SedimentRouteMeasurement={async attach(box,s,ctx,data){
  const e=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n};
  const input=(label,value='')=>{const n=e('input');n.value=String(value);n.setAttribute('aria-label',s.key+' '+label);return n};
  const button=(name,fn,parent=box)=>{const b=e('button',name);b.type='button';b.addEventListener('click',fn);parent.append(b);return b};
  const status=e('p','请定位起点和终点。','measurement-status');status.setAttribute('role','status');
  box.append(status);
  const choices=new Map((data.choices||[]).map(p=>[p.point_id,p])),ns='http://www.w3.org/2000/svg';
  let rows=[],activeGeo=null,activePoint=null,ready=false,chart,provider,connecting=null,sourceMode=data.default_coordinate_source||'automatic_endpoints';
  const mode=e('select');mode.setAttribute('aria-label',s.key+' 坐标来源');
  for(const [v,t]of [['automatic_endpoints','自动定位边缘两点'],['chart_pick','手动海图测量（高级）'],['known_coordinates','填写已有经纬度']]){const o=e('option',t);o.value=v;mode.append(o)}mode.value=sourceMode;
  const framed=['raster_graticule_estimate','vector_graticule_estimate'].includes(data.coordinate_quality),approximate=framed||data.coordinate_quality==='regional_sketch_estimate',digits=approximate?3:6;
  const allowance=data.estimated_registration_error_m??data.navigation_binding?.estimated_registration_error_m;
  const approximationText=framed?'位置图自动配准 · 仅估算两端'+(Number.isFinite(allowance)?' · 图内误差约 '+(allowance/1000).toFixed(2)+' km':'')+' · 非实测航迹，待核实':'区域图估算定位'+(Number.isFinite(allowance)?' · 约 '+Math.round(allowance/1000)+' km 保守误差范围':'')+' · 非实测航迹，待核实';
  const savedRoute=data.route_points||[],completeRoute=savedRoute.length>=2&&savedRoute[0].point_role==='start'&&savedRoute[savedRoute.length-1].point_role==='end';
  if(completeRoute){const o=e('option','使用已保存的路线坐标');o.value='saved_route';mode.append(o);if(sourceMode==='chart_pick')mode.value=sourceMode='saved_route';}
  const endpointSummary=e('div',undefined,'measurement-endpoints');endpointSummary.setAttribute('aria-label',s.key+' 起终点定位');box.append(endpointSummary);
  const tools=e('div',undefined,'measurement-tools');tools.append(e('span','坐标来源'),mode);box.append(tools);
  if(s.urls?.['survey_location.png']){const link=e('a','原文测线位置');link.href=s.urls['survey_location.png'];link.target='_blank';link.rel='noopener';tools.append(link)}
  const candidate=s.automatic_navigation?.paper_survey_location?.match?.estimate;
  const partial=!!(s.automatic_navigation?.estimate_only && candidate?.route_points?.length===2);
  if(partial || (framed && candidate)){
    const info=candidate.evidence;
    const label=partial?'原测线估值，未写入本期剖面':'图上测线估值';
    const coords=candidate.route_points.map(p=>p.longitude_deg_e.toFixed(3)+'°, '+p.latitude_deg_n.toFixed(3)+'°').join(' → ');
    box.append(e('p',label+'（经度、纬度） '+coords+'。PDF 第 '+candidate.page+' 页，'+info.control_count+' 个控制点，图上全长 '+info.length_km.toFixed(2)+' km，原文 '+info.reference_length_km+' km。','hint'));
  }
  const missingLocation=e('section',undefined,'measurement-location-missing');missingLocation.hidden=true;missingLocation.setAttribute('role','status');missingLocation.append(e('strong',partial?'本剖面的端点对应关系待核对':'测线尚未取得地理坐标'));
  const issues=e('ul'),bindingState=data.navigation_binding?.status;
  const reasons=bindingState==='geometry_changed'?['剖面点位已修改，旧坐标对应已失效，需要重新核对。']:bindingState==='profile_extrema_missing'?['当前剖面缺少两个可识别的边缘点。']:(s.automatic_navigation?.reasons||[]).filter(value=>typeof value==='string'&&value.trim());
  for(const reason of new Set(reasons.length?reasons:['已识别剖面边缘点，但缺少可对应此测线的经纬度依据。']))issues.append(e('li',reason));missingLocation.append(issues);
  const reference=e('a','查看本论文的位置图');reference.href='/geolocation?job='+encodeURIComponent(ctx.job)+'&section='+encodeURIComponent(s.key);reference.target='_blank';reference.rel='noopener';missingLocation.append(reference);box.append(missingLocation);
  const mapWrap=e('details',undefined,'measurement-map-panel');mapWrap.open=true;mapWrap.append(e('summary','海图取经纬度'));box.append(mapWrap);
  mapWrap.open=true;
  const mapTools=e('div',undefined,'measurement-tools'),mapStatus=e('p','正在连接海图…','hint'),host=e('div',undefined,'geo-map measurement-map');host.setAttribute('aria-label',s.key+' 海图测量');mapStatus.setAttribute('role','status');const estimateNotice=e('p',approximationText,'measurement-estimate');estimateNotice.hidden=!approximate;mapWrap.append(mapTools,estimateNotice,mapStatus,host);
  async function loadChart(retry=false){
    if(sourceMode==='automatic_endpoints'&&!rows.some(located)){mapStatus.textContent='尚无测线坐标，未加载海图。';return}
    if(connecting)return connecting;
    if(!chart){mapStatus.textContent='海图组件未加载，请刷新页面。';return}
    if(chart.enabled&&!retry)return;
    ready=false;mapStatus.textContent='正在连接海图…';reload.disabled=true;
    connecting=(async()=>{try{
      if(!provider){const result=await ctx.request('/api/navigation/providers');provider=result.providers.find(p=>p.id==='openseamap');if(!provider)throw Error('没有可用的海图配置。')}
      chart.connect(provider);
    }catch(error){mapStatus.textContent='海图连接失败：'+error.message+' 点击“重新加载海图”重试。'}})().finally(()=>{reload.disabled=false;connecting=null});
    return connecting;
  }
  const reload=button('重新加载海图',()=>loadChart(true),mapTools);
  button('＋',()=>chart?.zoomBy(1),mapTools);button('−',()=>chart?.zoomBy(-1),mapTools);
  const centerLon=input('海图中心经度'),centerLat=input('海图中心纬度'),centerTools=e('div',undefined,'measurement-tools');centerLon.type=centerLat.type='number';centerLon.placeholder='中心经度';centerLat.placeholder='中心纬度';centerTools.append(centerLon,centerLat);
  button('移动地图',()=>{const lon=Number(centerLon.value),lat=Number(centerLat.value);if(!centerLon.value.trim()||!centerLat.value.trim()||!Number.isFinite(lon)||!Number.isFinite(lat)||Math.abs(lon)>180||Math.abs(lat)>85)return status.textContent='请填写有效的视窗中心经纬度。';chart?.setView(lon,lat,9)},centerTools);
  button('显示全线',async()=>{mapWrap.open=true;await loadChart();if(!chart?.fitRoute())status.textContent='尚无已定位节点，请先设置起点和终点。'},mapTools);
  const fields=e('details');fields.append(e('summary','坐标与剖面点'));const table=e('div',undefined,'measurement-rows');fields.append(table,centerTools);box.append(fields);
  const list=e('datalist');list.id='measured-points-'+s.key;for(const p of choices.values()){const option=e('option',p.point_id);option.value=p.point_id;list.append(option)}box.append(list);
  function name(r){const i=rows.indexOf(r);return i===0?'S 起点':i===rows.length-1?'E 终点':'T'+i+' 拐点'}
  function located(r){return r&&r.lon.value.trim()!==''&&r.lat.value.trim()!==''&&Number.isFinite(Number(r.lon.value))&&Number.isFinite(Number(r.lat.value))&&Math.abs(Number(r.lon.value))<=180&&Math.abs(Number(r.lat.value))<=85}
  async function pick(r){activeGeo=r;mode.value=sourceMode='chart_pick';mapWrap.open=true;redraw();await loadChart();status.textContent=ready?'请在海图上点击 '+name(r)+' 的真实位置。':'正在准备海图，请待底图加载后点击 '+name(r)+' 的位置。'}
  async function focus(r){if(!located(r)){if(sourceMode==='automatic_endpoints'){status.textContent='已识别边缘点，但缺少真实经纬度配准依据，无法地理定位。';return}return pick(r)}activeGeo=null;mapWrap.open=true;await loadChart();chart?.setView(Number(r.lon.value),Number(r.lat.value),10);status.textContent=name(r)+' 已居中显示。';redraw()}
  function bind(r){activePoint=r;status.textContent='请点击下方剖面中 '+name(r)+' 对应的紫红点。';viewport.scrollIntoView?.({block:'start',behavior:'smooth'})}
  function redraw(){
    const unavailable=sourceMode==='automatic_endpoints'&&!rows.some(located);mapWrap.hidden=unavailable;missingLocation.hidden=!unavailable;
    endpointSummary.replaceChildren();
    for(const r of [rows[0],rows[rows.length-1]]){
      const card=e('section',undefined,'measurement-endpoint');card.dataset.role=r===rows[0]?'start':'end';card.dataset.located=String(located(r));card.dataset.active=String(activeGeo===r);card.append(e('strong',name(r)));
      const position=e('output',located(r)?Math.abs(Number(r.lon.value)).toFixed(digits)+'°'+(Number(r.lon.value)<0?'W':'E')+'，'+Math.abs(Number(r.lat.value)).toFixed(digits)+'°'+(Number(r.lat.value)<0?'S':'N'):'尚未定位');card.append(position);
      const pick=choices.get(r.pid.value.trim());card.append(e('span',pick?'剖面点 '+pick.point_id+' · 像素 '+Number(pick.pixel_x).toFixed(2)+', '+Number(pick.pixel_y).toFixed(2):located(r)?'待选择剖面对应点':sourceMode==='automatic_endpoints'?'缺少地理配准依据':'在海图上设置真实位置','endpoint-binding'));
      const actions=e('div',undefined,'measurement-tools');const locate=button(r===rows[0]?'定位起点':'定位终点',()=>focus(r),actions);locate.disabled=sourceMode==='automatic_endpoints'&&!located(r);if(locate.disabled)locate.title='尚无经纬度，暂不能在地图定位';if(sourceMode!=='automatic_endpoints'){if(located(r))button('重新取点',()=>pick(r),actions);button('选择剖面点',()=>bind(r),actions)}card.append(actions);endpointSummary.append(card);
    }
    svg.replaceChildren();for(const p of choices.values()){const c=document.createElementNS(ns,'circle');for(const [k,v]of Object.entries({cx:p.pixel_x,cy:p.pixel_y,r:.8,fill:'#b523c5'}))c.setAttribute(k,v);svg.append(c)}
    rows.forEach((r,i)=>{const p=choices.get(r.pid.value.trim());if(!p)return;const c=document.createElementNS(ns,'circle'),t=document.createElementNS(ns,'text');for(const [k,v]of Object.entries({cx:p.pixel_x,cy:p.pixel_y,r:5,fill:'#087b3d',stroke:'white'}))c.setAttribute(k,v);t.setAttribute('x',Math.max(3,Math.min(p.pixel_x+7,s.width-100)));t.setAttribute('y',Math.max(12,p.pixel_y-7));t.setAttribute('font-size',12);t.setAttribute('fill','#086b35');t.textContent=(i===0?'S':i===rows.length-1?'E':'T'+i)+' '+p.point_id;svg.append(c,t)});
    const route=rows.flatMap((r,i)=>located(r)?[{point_role:i===0?'start':i===rows.length-1?'end':'turn',point_order:i,break_before:i>0&&!located(rows[i-1]),longitude_deg_e:Number(r.lon.value),latitude_deg_n:Number(r.lat.value)}]:[]);chart?.setRoute(route);
  }
  function row(old={},assignment=''){
    const r={lon:input('经度',old.longitude_deg_e??''),lat:input('纬度',old.latitude_deg_n??''),pid:input('对应点',assignment)};
    r.lon.type=r.lat.type='number';r.lon.step=r.lat.step='any';r.lon.placeholder='经度 E';r.lat.placeholder='纬度 N';r.pid.placeholder='剖面点编号';r.pid.setAttribute('list',list.id);
    for(const n of [r.lon,r.lat,r.pid])n.addEventListener('input',redraw);return r;
  }
  const route=savedRoute,bindings=data.navigation_binding?.assignments||[],entry=(p,i)=>row(p,bindings.find(a=>a.route_order===i)?.point_id||'');
  const startIndex=route.findIndex(p=>p.point_role==='start'),endIndex=route.findIndex(p=>p.point_role==='end');
  function initialRows(){
    const result=[startIndex>=0?entry(route[startIndex],startIndex):row(),...route.flatMap((p,i)=>p.point_role==='turn'?[entry(p,i)]:[]),endIndex>=0?entry(route[endIndex],endIndex):row()];
    if(sourceMode==='automatic_endpoints')for(const endpoint of data.navigation_binding?.endpoints||[]){const r=endpoint.point_role==='start'?result[0]:result[result.length-1];r.pid.value=endpoint.point_id;r.lon.value=endpoint.longitude_deg_e==null?'':String(endpoint.longitude_deg_e);r.lat.value=endpoint.latitude_deg_n==null?'':String(endpoint.latitude_deg_n)}
    return result;
  }
  rows=initialRows();
  function renderRows(){table.replaceChildren();for(const r of rows){const line=e('div',undefined,'measurement-row');line.append(e('strong',name(r)));for(const [field,label]of [[r.lon,'经度'],[r.lat,'纬度'],[r.pid,'对应点']]){field.setAttribute('aria-label',s.key+' '+name(r)+' '+label);line.append(field)}
    button('取坐标',()=>pick(r),line);
    button('选剖面点',()=>bind(r),line);
    if(rows.indexOf(r)>0&&rows.indexOf(r)<rows.length-1)button('移除此拐点',()=>{rows=rows.filter(x=>x!==r);if(activeGeo===r)activeGeo=null;if(activePoint===r)activePoint=null;renderRows();redraw()},line);table.append(line)}
  }
  const addTurn=button('添加拐点',()=>{if(rows.length>=52)return status.textContent='最多50个拐点。';rows.splice(rows.length-1,0,row());renderRows();redraw()});
  const viewport=e('div',undefined,'measurement-preview-scroll'),stage=e('div',undefined,'image-stage route-point-picker'),image=e('img');image.src=s.urls['original.png'];image.alt='选取起点、终点、拐点在剖面上的对应点';const svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox',`0 0 ${s.width} ${s.height}`);svg.setAttribute('aria-label',s.key+' 简易路线对应图');stage.append(image,svg);viewport.append(stage);box.append(viewport);
  svg.addEventListener('click',event=>{if(!activePoint)return status.textContent='先点击某一行的“选剖面点”。';const b=svg.getBoundingClientRect(),x=(event.clientX-b.left)*s.width/Math.max(b.width,1),y=(event.clientY-b.top)*s.height/Math.max(b.height,1);let best,d=Infinity;for(const p of choices.values()){const n=Math.hypot(p.pixel_x-x,p.pixel_y-y);if(n<d){d=n;best=p}}if(!best||d>Math.max(8,s.width/90))return status.textContent='附近没有提取点，请放大或检查剖面端点。';activePoint.pid.value=best.point_id;status.textContent=name(activePoint)+' 已对应 '+best.point_id;activePoint=null;redraw()});
  if(window.GeoChart){chart=new window.GeoChart.ChartMap(host,{onSelect:c=>{if(sourceMode==='automatic_endpoints')return;if(!ready)return status.textContent='底图正在加载，请稍候再取坐标。';if(!activeGeo)return status.textContent='点击“定位起点 / 定位终点”或某行“取坐标”。';const r=activeGeo;r.lon.value=c.longitude.toFixed(7);r.lat.value=c.latitude.toFixed(7);activeGeo=rows.slice(rows.indexOf(r)+1).find(p=>!located(p))||null;activePoint=r;status.textContent=name(r)+' 坐标已取得；'+(activeGeo?'继续在海图点击 '+name(activeGeo)+'，再选择剖面对应点。':'请在下方剖面选择对应点。');redraw();if(!activeGeo)chart?.fitRoute()},onStatus:s=>{
    ready=!!s.base_loaded;
    mapStatus.textContent=!s.connected?'正在连接海图…':s.base_pending&&!ready?'正在加载海图底图…':!ready?'底图加载失败，请点击“重新加载海图”检查连接。':s.base_pending||s.base_failed?(sourceMode==='automatic_endpoints'?'底图部分加载；经纬网与已有定位仍显示。':'海图部分加载；请在有底图的位置取点。'):s.overlay_failed?'底图已加载；航海标记图层暂不可用。':sourceMode==='automatic_endpoints'?'经纬网底图已加载。':'海图已加载，选择节点后点击海图取坐标。';
    if(s.selection_blocked&&sourceMode!=='automatic_endpoints')status.textContent=s.selection_state==='0'?'点击位置的底图不可用，请重新加载海图后再取点。':'点击位置的底图正在加载，请稍候再取点。';
  }})}
  else mapStatus.textContent='海图组件未加载，可以填写已有经纬度。';
  mode.addEventListener('change',()=>{sourceMode=mode.value;if(sourceMode==='automatic_endpoints'){rows=initialRows();renderRows()}fields.open=sourceMode==='known_coordinates';mapWrap.open=true;activeGeo=sourceMode==='chart_pick'?rows.find(r=>!located(r))||null:null;automaticMode();redraw();if(rows.some(located))chart?.fitRoute();return loadChart()});
  const evidence=e('textarea');evidence.rows=2;evidence.value=data.navigation_binding?.evidence||'';evidence.placeholder='说明原文图号、方向及取点位置，例如：Fig2中Line1的NW端为起点，已对照岛岸线核对。';evidence.setAttribute('aria-label',s.key+' 测量依据');box.append(evidence);
  const confirmed=e('input');confirmed.type='checkbox';const label=e('label','已核对位置、方向和每个节点对应的剖面点');label.append(confirmed);box.append(label);
  const save=button('保存坐标并写入点表',async()=>{if(sourceMode==='automatic_endpoints')return;save.disabled=true;try{if(!confirmed.checked)throw Error('请先勾选位置与对应点确认。');if(sourceMode==='chart_pick'&&!ready)throw Error('海图尚未加载成功；请重试，或使用有依据的已有坐标。');const points=rows.map((r,i)=>{const p=choices.get(r.pid.value.trim());if(!p||!r.lon.value.trim()||!r.lat.value.trim())throw Error('请补齐每一行的经纬度和对应点。');return {...p,point_role:i===0?'start':i===rows.length-1?'end':'turn',longitude_deg_e:Number(r.lon.value),latitude_deg_n:Number(r.lat.value)}});
    if(sourceMode==='saved_route'){if(points.length!==route.length||points.some((p,i)=>p.longitude_deg_e!==route[i].longitude_deg_e||p.latitude_deg_n!==route[i].latitude_deg_n))throw Error('路线坐标已变化，请选择海图测量或填写已有经纬度。');await ctx.request('/api/postprocess/navigation',{job_id:ctx.job,section_key:s.key,record_id:data.record_id,assignments:points.map((p,i)=>({point_id:p.point_id,route_order:i})),confirmed:true,coordinates_reviewed:true,require_complete:true,evidence:evidence.value});}
    else await ctx.request('/api/navigation/measure',{job_id:ctx.job,section_key:s.key,geometry_fingerprint:data.geometry_fingerprint,points,coordinate_source:sourceMode,evidence:evidence.value,confirmed:true});status.textContent='已写入对应点行，正在刷新最终点表。';await ctx.onSaved(s.key)}catch(error){status.textContent=error.message;save.disabled=false}});
  function automaticMode(){const automatic=sourceMode==='automatic_endpoints';for(const n of [fields,addTurn,evidence,label,save])n.hidden=automatic;if(automatic){const pair=[rows[0],rows[rows.length-1]];status.textContent=approximate&&pair.every(located)?approximationText:pair.every(located)&&pair.every(r=>choices.has(r.pid.value.trim()))?'已自动对应边缘两点，现有测线经纬度同步到最终点表，无需手动保存。':pair.every(located)?'已有测线坐标，但当前剖面缺少有效的端点对应。':partial?'原测线已估算，本幅剖面范围待核对。':'当前测线尚无可用地理坐标，暂不能在地图上显示。'}}
  box.append(e('p','仅S、T、E对应行填写两列经纬度；不会向整条恢复剖面插值。','hint'));renderRows();redraw();automaticMode();
  activeGeo=sourceMode==='chart_pick'?rows.find(r=>!located(r))||null:null;redraw();
  if(activeGeo)status.textContent='请在海图点击 '+name(activeGeo)+'；起点、终点分别标记为 S、E。';
  if(rows.some(located))chart?.fitRoute();await loadChart();
  ctx.registerFocus?.(()=>{const hasRoute=rows.some(located);if(hasRoute){mapWrap.open=true;chart?.fitRoute()}(hasRoute?mapWrap:box).scrollIntoView?.({block:'start',behavior:'auto'})});
}};
