/* Paper-to-chart registration; coordinates are always calculated by the server. */
'use strict';
(() => {
  const $=id=>document.getElementById(id);
  const pageParams=new URLSearchParams(location.search),embedded=pageParams.get('embedded')==='1';
  if(embedded){document.querySelector('nav').hidden=true;document.querySelector('footer').hidden=true;}
  let token='',reference=null,controls=[],start=null,turns=[],end=null,pending=null,estimate=null,busy=false,provider=null,jobs=[],chartReady=false,auditUrl=null,revision=0,appReady=false;
  function status(message,error=false){$('geoStatus').textContent=message;$('geoStatus').className='geo-status'+(error?' error':'')}
  const chart=new GeoChart.ChartMap($('geoMap'),{
    onSelect:c=>{if(!pending)return status('先在论文位置图选择对应点，再在海图上选择同一地点。');addControl(c,'online_chart_tie_point')},
    onStatus:s=>{chartReady=!!s.base_loaded;$('chartStatus').textContent=chartReady?(s.error==='overlay'?'在线底图已加载，海标叠加暂不可用；可用经纬网和岸线核对。':'在线参考底图已加载。拖动平移，点击选择对应地点。'):'在线底图尚未加载成功，请检查网络后重试。';buttons()}
  });
  async function request(url,data){
    const args={headers:{'X-App-Token':token}};
    if(data!==undefined){args.method='POST';args.headers['Content-Type']='application/json';args.body=JSON.stringify(data)}
    const response=await fetch(url,args);let value;
    try{value=await response.json()}catch{throw Error('本地服务返回无效内容，请重新打开工具合集。')}
    if(!response.ok)throw Error(value.error||'请求失败。');return value;
  }
  function buttons(){
    for(const id of ['loadPaper','loadExample','connectChart','refreshGeoRecords'])$(id).disabled=busy||!appReady;
    $('connectChart').disabled=busy||!provider||!appReady;
    if(pageParams.has('section')){$('loadExample').disabled=true;$('geoPdf').disabled=true;}
    $('changeGeoPage').disabled=busy||!reference;$('estimateStart').disabled=busy||controls.length<4||!start||!end;
    $('saveGeoStart').disabled=busy||!end||!estimate?.geometry_acceptable||!$('directionConfirmed').checked||!$('chartReviewed').checked||!chartReady;
  }
  async function act(fn){if(busy)return;busy=true;buttons();try{await fn()}catch(e){status(e.message,true)}finally{busy=false;buttons()}}
  function invalidate(){revision++;estimate=null;$('geoEstimate').textContent='点位已改变，请重新计算';$('geoResidual').textContent='';$('geoIssues').replaceChildren();$('directionConfirmed').checked=false;$('chartReviewed').checked=false;chart.setMarkers(controls,null);chart.setRoute([]);renderRoute();buttons()}
  function marks(){
    const svg=$('geoMarks');svg.replaceChildren();if(!reference)return;
    svg.setAttribute('viewBox',`0 0 ${reference.width} ${reference.height}`);const ns='http://www.w3.org/2000/svg',r=Math.max(10,reference.width/160);
    function point(p,label,color){const c=document.createElementNS(ns,'circle');for(const [k,v]of Object.entries({cx:p.x,cy:p.y,r,fill:color,stroke:'white','stroke-width':4}))c.setAttribute(k,v);const t=document.createElementNS(ns,'text');for(const [k,v]of Object.entries({x:p.x+r+6,y:p.y-r,fill:color,'font-size':Math.max(24,reference.width/70),'paint-order':'stroke',stroke:'white','stroke-width':3}))t.setAttribute(k,v);t.textContent=label;svg.append(c,t)}
    const route=[...(start?[start]:[]),...turns,...(end?[end]:[])];if(route.length>1){const line=document.createElementNS(ns,'polyline');line.setAttribute('points',route.map(p=>p.x+','+p.y).join(' '));line.setAttribute('stroke','#ad37c6');line.setAttribute('stroke-width',Math.max(3,reference.width/600));line.setAttribute('fill','none');svg.append(line)}
    controls.forEach((c,i)=>point(c,String(i+1),'#008c70'));if(start)point(start,'START','#ba167b');turns.forEach((p,i)=>point(p,'TURN '+(i+1),'#bd7600'));if(end)point(end,'END','#6b35ae');if(pending)point(pending,'?','#c67c00');
    $('sourcePick').textContent=pending?`已选原图对应点 (${pending.x.toFixed(1)}, ${pending.y.toFixed(1)})；现在给它命名，并在海图上点同一地点。`:start?`已选起点像素 (${start.x.toFixed(1)}, ${start.y.toFixed(1)})。`:'选择论文图中的对应地点。';
  }
  function renderRoute(){
    const host=$('routeSummary');host.replaceChildren();
    const route=[...(start?[{...start,role:'起点'}]:[]),...turns.map((p,i)=>({...p,role:'拐点 '+(i+1)})),...(end?[{...end,role:'终点'}]:[])];
    if(!route.length){host.textContent='尚未选择测线路线。';return}
    route.forEach((p,i)=>{const row=document.createElement('p'),computed=estimate?.route_points?.[i];row.textContent=p.role+'：原图 ('+p.x.toFixed(1)+', '+p.y.toFixed(1)+')'+(computed?' · '+computed.longitude_deg_e.toFixed(6)+', '+computed.latitude_deg_n.toFixed(6)+' · WGS84'+(computed.geometry_acceptable?' · 通过几何检查':' · 此点待核对'):' · 待配准');host.append(row)});
  }
  $('undoRoutePoint').addEventListener('click',()=>{if(end)end=null;else if(turns.length)turns.pop();else start=null;invalidate();marks()});
  function selectedTarget(){const job=jobs.find(j=>j.id===$('geoJob').value);return job?.profiles.find(p=>p.target_key===$('geoTarget').value)}
  function renderControls(){
    $('controlRows').replaceChildren();$('controlCount').textContent=controls.length+' / 至少4个';
    controls.forEach((c,i)=>{const row=document.createElement('tr');
      for(const key of ['label','pixel','longitude','latitude','remove']){const cell=document.createElement('td');
        if(key==='pixel')cell.textContent=c.x.toFixed(1)+' / '+c.y.toFixed(1);
        else if(key==='remove'){const b=document.createElement('button');b.textContent='删除';b.addEventListener('click',()=>{controls.splice(i,1);invalidate();renderControls();marks()});cell.append(b)}
        else{const input=document.createElement('input');input.className=key==='label'?'name':'';input.value=key==='label'?c[key]:c[key].toFixed(7);input.setAttribute('aria-label','对应点'+(i+1)+key);input.addEventListener('change',()=>{if(key==='label')c[key]=input.value;else{const n=Number(input.value);if(!input.value.trim()||!Number.isFinite(n))return status('请输入有效坐标。',true);c[key]=n}invalidate();marks();chart.setMarkers(controls,null)});cell.append(input)}row.append(cell)}$('controlRows').append(row)});
    chart.setMarkers(controls,estimate);buttons();
  }
  function addControl(c,source){
    if(!pending)return status('请先点选原图的对应点。',true);const label=$('controlLabel').value.trim();if(!label)return status('请先填写可复查的对应点名称，例如某个岛的尖端或经纬网交点。',true);
    if(!Number.isFinite(c.longitude)||!Number.isFinite(c.latitude)||Math.abs(c.longitude)>180||Math.abs(c.latitude)>85)return status('经纬度无效，不能作为对应点。',true);
    controls.push({...pending,...c,label,coordinate_source:source});pending=null;$('controlLabel').value='';invalidate();renderControls();marks();status('对应点已添加。继续选择能包围整条路线所有节点的独立对应地点。');
  }
  $('geoReference').addEventListener('click',e=>{
    if(!reference||busy)return;const rect=e.currentTarget.getBoundingClientRect();const p={x:(e.clientX-rect.left)*reference.width/rect.width,y:(e.clientY-rect.top)*reference.height/rect.height};
    const mode=$('sourceMode').value;if(mode==='start'){start=p;pending=null}else if(mode==='turn'){if(!start)return status('先选原测线起点，再按路线顺序添加拐点。',true);if(turns.length>=50)return status('最多添加50个拐点。',true);turns.push(p);pending=null}else if(mode==='end'){if(!start)return status('请先选起点。',true);end=p;pending=null}else pending=p;invalidate();marks();buttons();
  });
  function applyReference(value){
    reference=value;controls=[];turns=[];end=null;start=pending=estimate=null;$('referenceStage').hidden=false;$('sourceEmpty').hidden=true;$('geoReference').src=value.image_url;
    $('referenceIdentity').textContent='论文第 '+value.reference_page+' 页';$('geoPage').value=value.reference_page;$('geoPage').max=value.document_clues.page_count;
    $('geoClues').hidden=false;$('geoClues').textContent='自动找到的位置图候选页：'+value.document_clues.candidate_pages.map(p=>p.page).join('、')+'。'+value.document_clues.note;
    $('geoEstimate').textContent='等待至少4个对应点及起点';$('geoResidual').textContent='';$('geoIssues').replaceChildren();$('geoDownloads').replaceChildren();$('geoAuditImage').hidden=true;invalidate();renderControls();marks();status('已载入论文页面。先核实测线代号和方向，再选择真实对应地点。没有共同地点或经纬网时，请补充导航资料。');
  }
  async function pdfFile(file){if(file.size>60*1024*1024)throw Error('定位入口单份PDF限60MB；已有批量任务可直接复用原论文。');return new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve({name:file.name,data:reader.result.split(',')[1]});reader.onerror=reject;reader.readAsDataURL(file)})}
  function identityForJob(){
    const job=jobs.find(j=>j.id===$('geoJob').value);$('geoTarget').replaceChildren();
    for(const target of job?.profiles||[]){const option=document.createElement('option');option.value=target.target_key;option.textContent=(target.source_figure_id||target.profile_id)+' · '+(target.section_id||'剖面1')+' · '+(target.source_stage||'阶段待核对')+' · '+target.profile_id;$('geoTarget').append(option)}
    const requestedSection=pageParams.get('section');const target=job?.profiles.find(p=>p.section_ids.includes(requestedSection));if(target)$('geoTarget').value=target.target_key;$('geoTarget').disabled=!!target;$('geoJob').disabled=!!target;
    const identity=selectedTarget();$('geoPaper').value=identity?.paper_id||'';$('geoProfile').value=identity?.profile_id||'';
  }
  $('geoTarget').addEventListener('change',()=>{const target=selectedTarget();$('geoPaper').value=target?.paper_id||'';$('geoProfile').value=target?.profile_id||'';start=null;turns=[];end=null;invalidate();marks();status('已切换剖面/阶段，请重新选择这条测线的起点和拐点。')});
  $('geoJob').addEventListener('change',()=>{$('geoPdf').value='';identityForJob();reference=null;controls=[];turns=[];end=null;start=pending=null;$('referenceStage').hidden=true;$('sourceEmpty').hidden=false;invalidate();renderControls();marks()});
  $('geoPdf').addEventListener('change',()=>{if($('geoPdf').files.length){$('geoJob').value='';identityForJob();$('geoPaper').value='';$('geoProfile').value=''}});
  $('loadPaper').addEventListener('click',()=>act(async()=>{status('正在读取论文和位置图线索…');const file=$('geoPdf').files[0];const payload=file?{pdf:await pdfFile(file)}:{job_id:$('geoJob').value};applyReference(await request('/api/navigation/load',payload))}));
  $('loadExample').addEventListener('click',()=>act(async()=>{status('正在读取本论文的位置图；不会预填推测经纬度。');$('geoJob').value=jobs.some(j=>j.id==='auto-example')?'auto-example':'';identityForJob();applyReference(await request('/api/navigation/load',{use_example:true,job_id:$('geoJob').value}))}));
  $('changeGeoPage').addEventListener('click',()=>act(async()=>{applyReference(await request('/api/navigation/page',{reference_id:reference.reference_id,page:Number($('geoPage').value)}))}));
  $('sourceZoom').addEventListener('change',()=>{$('referenceStage').style.width=$('sourceZoom').value+'%'});
  $('connectChart').addEventListener('click',()=>{chartReady=false;chart.connect(provider);status('正在加载当前视窗的公开航海参考图；不会上传论文。')});
  $('chartZoomIn').addEventListener('click',()=>chart.zoomBy(1));$('chartZoomOut').addEventListener('click',()=>chart.zoomBy(-1));
  function typed(){if(!$('typedLon').value.trim()||!$('typedLat').value.trim())throw Error('请填写两个已核实的经纬度。');const longitude=Number($('typedLon').value),latitude=Number($('typedLat').value);if(!Number.isFinite(longitude)||!Number.isFinite(latitude)||Math.abs(longitude)>180||Math.abs(latitude)>85)throw Error('经纬度超出范围。');return {longitude,latitude}}
  $('addTypedControl').addEventListener('click',()=>{try{addControl(typed(),'published_graticule_or_verified_navigation')}catch(e){status(e.message,true)}});
  $('moveChart').addEventListener('click',()=>{try{const c=typed();chart.setView(c.longitude,c.latitude,10)}catch(e){status(e.message,true)}});
  $('clearGeoPoints').addEventListener('click',()=>{controls=[];turns=[];end=null;start=pending=null;invalidate();renderControls();marks()});
  const payload=()=>({reference_id:reference?.reference_id,controls,start,turns,end,require_end:true,pixel_error:Number($('pixelError').value),max_error_m:Number($('maxGeoError').value)});
  for(const id of ['pixelError','maxGeoError'])$(id).addEventListener('change',invalidate);
  for(const id of ['directionConfirmed','chartReviewed'])$(id).addEventListener('change',buttons);
  $('estimateStart').addEventListener('click',()=>act(async()=>{
    const version=revision,value=await request('/api/navigation/estimate',payload());if(version!==revision)return status('计算时点位已变化，请重新计算。',true);estimate=value;$('geoEstimate').textContent=Math.abs(estimate.longitude_deg_e).toFixed(6)+(estimate.longitude_deg_e>=0?'° E，':'° W，')+Math.abs(estimate.latitude_deg_n).toFixed(6)+(estimate.latitude_deg_n>=0?'° N':'° S');
    $('geoResidual').textContent='配准误差估计约 '+estimate.estimated_registration_error_m+' 米；留一法最大误差 '+estimate.leave_one_out_max_m+' 米。'+estimate.accuracy_note;
    $('geoIssues').replaceChildren();const labels={start_outside_control_hull:'起点或某个路线点超出对应点包围范围，请查看路线点清单并补点。',registration_error_exceeds_threshold:'配准误差超过当前阈值，请检查地点是否对应、点位分布与坐标系。'};
    for(const issue of estimate.issues){const li=document.createElement('li');li.textContent=labels[issue]||issue;$('geoIssues').append(li)}
    chart.setMarkers(controls,estimate);chart.setRoute(estimate.route_points||[]);renderRoute();chart.setView(estimate.longitude_deg_e,estimate.latitude_deg_n);status(estimate.geometry_acceptable?'已算出起点候选。请检查方向、原图与海图，确认后保存。':'候选未通过几何检查，暂不能保存为已核对结果。',!estimate.geometry_acceptable);
  }));
  async function download(url,name){const response=await fetch(url+'?download=1',{headers:{'X-App-Token':token}});if(!response.ok)throw Error('定位文件下载失败。');const blob=await response.blob(),link=document.createElement('a'),u=URL.createObjectURL(blob);link.href=u;link.download=name;link.click();setTimeout(()=>URL.revokeObjectURL(u),20000)}
  function resultButtons(record,host){for(const [file,label]of [['profile_start.csv','下载起点CSV'],['profile_start.geojson','下载GeoJSON'],['profile_route.csv','下载路线拐点CSV'],['profile_route.geojson','下载路线GeoJSON'],['record.json','下载配准依据'],['location_overlay.png','下载原图核对']]){const b=document.createElement('button');b.className='button';b.textContent=label;b.addEventListener('click',()=>act(()=>download(record.downloads[file],record.record_id+'_'+file)));host.append(b)}}
  $('saveGeoStart').addEventListener('click',()=>act(async()=>{
    const record=await request('/api/navigation/save',{...payload(),paper_id:$('geoPaper').value.trim(),profile_id:$('geoProfile').value.trim(),target_section_ids:selectedTarget()?.section_ids,provider_id:'openseamap',direction_confirmed:$('directionConfirmed').checked,chart_reviewed:$('chartReviewed').checked,direction_evidence:$('directionEvidence').value.trim()});
    $('geoDownloads').replaceChildren();resultButtons(record,$('geoDownloads'));
    const response=await fetch(record.downloads['location_overlay.png'],{headers:{'X-App-Token':token}});if(response.ok){if(auditUrl)URL.revokeObjectURL(auditUrl);auditUrl=URL.createObjectURL(await response.blob());$('geoAuditImage').src=auditUrl;$('geoAuditImage').hidden=false}
    status('起点、终点和拐点坐标已保存。请返回本剖面，在“海图定位”面板为每个节点选择对应点编号，保存后坐标才会写入17列点表。');if(reference.job_id){const sectionKey=selectedTarget()?.section_id||'root';$('backToProfile').href='/profiles?job='+encodeURIComponent(reference.job_id)+'&section='+encodeURIComponent(sectionKey);$('backToProfile').target=embedded?'_parent':'_self';if(embedded)window.parent.postMessage({type:'sediment-navigation-saved',job_id:reference.job_id,section_key:sectionKey},location.origin)}await records();
  }));
  async function records(){const data=await request('/api/navigation/records');$('geoRecords').replaceChildren();if(!data.records.length){$('geoRecords').textContent='尚未保存定位记录。';return}for(const r of data.records){const box=document.createElement('div');box.className='geo-record';const p=document.createElement('p');p.textContent=`${r.paper_id} · ${r.profile_id}：${r.longitude_deg_e.toFixed(6)}, ${r.latitude_deg_n.toFixed(6)} · WGS84 · ${r.turn_count||0} 个拐点 · 配准误差估计 ${r.estimated_registration_error_m} m`;const a=document.createElement('div');a.className='geo-actions';resultButtons(r,a);box.append(p,a);$('geoRecords').append(box)}}
  $('refreshGeoRecords').addEventListener('click',()=>act(records));
  $('downloadGeoRecords').addEventListener('click',()=>act(()=>download('/api/navigation/records.csv','profile_starts.csv')));
  buttons();
  (async()=>{try{const boot=await request('/api/bootstrap');if(!boot.geolocation||!boot.survey_route_points||!boot.joint_point_export)throw Error('当前是旧版服务，请重新双击“打开工具合集.cmd”。');token=boot.token;const [p,j]=await Promise.all([request('/api/navigation/providers'),request('/api/navigation/jobs'+(pageParams.get('job')?'?job='+encodeURIComponent(pageParams.get('job')):''))]);provider=p.providers.find(x=>x.id==='openseamap');jobs=j.jobs;for(const job of jobs){const o=document.createElement('option');o.value=job.id;o.textContent=job.id+' · '+job.profiles.length+' 条剖面/阶段';$('geoJob').append(o)}const requested=new URLSearchParams(location.search).get('job');if(pageParams.has('section')&&!jobs.some(j=>j.id===requested&&j.profiles.some(p=>p.section_ids.includes(pageParams.get('section')))))throw Error('这条剖面没有可定位的有效结果。');if(jobs.some(j=>j.id===requested)){$('geoJob').value=requested;identityForJob()}await records();appReady=true;if(requested&&pageParams.has('section')){const key=pageParams.get('section'),nav=await request('/api/postprocess/'+encodeURIComponent(requested)+'/'+key);applyReference(await request('/api/navigation/load',{job_id:requested,page:nav.reference_page||undefined}));const route=nav.route_points||[];if(route.length)chart.setView(route.reduce((v,p)=>v+p.longitude_deg_e,0)/route.length,route.reduce((v,p)=>v+p.latitude_deg_n,0)/route.length,7);chart.connect(provider);$('backToProfile').href='/profiles?job='+encodeURIComponent(requested)+'&section='+encodeURIComponent(key);$('backToProfile').target=embedded?'_parent':'_self'}else status('准备就绪：先载入论文，再选择原图与海图上的对应地点。')}catch(e){status(e.message,true)}finally{buttons()}})();
})();
