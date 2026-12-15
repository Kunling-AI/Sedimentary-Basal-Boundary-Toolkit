/* Post-extraction controls, scoped to one section and its immutable source nodes. */
'use strict';
window.SedimentPostprocess={attach(body,s,ctx){
  if(s.status!=='done'||!s.urls['graph.json'])return;
  const e=(tag,text)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;return n};
  const panel=e(ctx.inline?'section':'details');panel.className='postprocess-panel'+(ctx.inline?' workspace-inline':'');if(!ctx.inline)panel.append(e('summary','手动修改全部点与连线'));body.append(panel);
  let loaded=false;
  const send=(kind,value)=>ctx.request('/api/postprocess/'+kind,{job_id:ctx.job,section_key:s.key,...value});
  const load=async()=>{
    if((!ctx.inline&&!panel.open)||loaded)return;loaded=true;
    const content=e('div'),status=e('p','正在读取本剖面的点位与设置…');
    let box=content;content.className='postprocess-body';panel.append(content,status);
    try{
      const data=await ctx.request('/api/postprocess/'+encodeURIComponent(ctx.job)+'/'+s.key+'?editor=1');
      const graph=data.editor_graph??await ctx.request(s.urls['graph.json']);
      const axis=data.axis_info||{};status.textContent='';
      function field(label,node){const l=e('label',label);l.append(node);box.append(l);return node}
      function input(type,value){const n=e('input');n.type=type;n.value=value;return n}
      function options(items,value){const n=e('select');for(const [v,t]of items){const o=e('option',t);o.value=v;n.append(o)}n.value=value;return n}
      function confirm(text,parent=box){const n=input('checkbox','');const l=e('label',text);l.className='postprocess-confirm';l.append(n);parent.append(l);return n}
      function button(label,action,parent=box,savedMessage='已保存，正在更新对应点表和核对图。'){const b=e('button',label);b.type='button';parent.append(b);b.addEventListener('click',async()=>{b.disabled=true;try{await action();status.textContent=savedMessage;await ctx.onSaved(s.key)}catch(error){status.textContent=error.message;b.disabled=false}});return b}
      let editor=null;const density=e('details');density.className='density-panel';density.append(e('summary','点距'));box.append(density);
      const densityTools=e('div');densityTools.className='profile-tools density-tools';density.append(densityTools);
      const spacing=(label,key,value)=>{const n=input('number',value);n.min=1;n.max=2.5;n.step=.25;n.setAttribute('aria-label',s.key+' '+label);n.style.width='90px';const l=e('label',label);l.append(n);densityTools.append(l);return n};
      const hx=spacing('水平间距（原图像素）','horizontal_step_px',data.sampling?.horizontal_step_px??2.5),vy=spacing('竖直间距（原图像素）','vertical_step_px',data.sampling?.vertical_step_px??2.5);
      density.append(e('p','目标间距为1–2.5原图像素；拐点附近可更密。'));
      function densityReady(){if(editor?.hasUnsavedChanges()||ctx.hasUnsavedEdits?.())throw Error('请先保存或撤销未保存的点位修改，再调整取点密度。')}
      const densityValues=()=>({horizontal_step_px:Number(hx.value),vertical_step_px:Number(vy.value)});
      button('应用到本剖面',async()=>{densityReady();await send('sampling',densityValues())},densityTools);
      if(ctx.allSections?.length)button('应用到本任务全部剖面',async()=>{densityReady();const sections=ctx.allSections.filter(p=>p.status==='done'&&p.valid_point_count>1);for(let i=0;i<sections.length;i++){status.textContent='正在调整取点密度 '+(i+1)+' / '+sections.length;await ctx.request('/api/postprocess/sampling',{job_id:ctx.job,section_key:sections[i].key,confirmed:true,...densityValues()})}},densityTools);
      const restore=button('撤销上次密度调整',async()=>{densityReady();await send('sampling-undo',{})},densityTools);restore.disabled=!data.sampling_undo_available;
      density.append(e('p','撤销密度调整会恢复调整前的点位、连线和定位对应；该次调整之后保存的点位修改也会一并撤回。','hint'));
      if(Array.isArray(graph?.nodes)&&s.urls['original.png']&&window.SedimentPointEditor)editor=window.SedimentPointEditor.attach(box,s,ctx,graph,data);
      else box.append(e('p','本剖面缺少原图、点位数据或编辑器。'));
      const advanced=e('details');advanced.className='postprocess-advanced';advanced.append(e('summary','刻度、深度与重合段'));const advancedBox=e('div');advanced.append(advancedBox);box.append(advanced);box=advancedBox;
      if(s.urls['original.png']){
        const shared=e('details');shared.append(e('summary','记录上下边界重合段（尖灭 / 零厚度）'));box.append(shared);
        shared.append(e('p','当目标底界与顶界共用同一条可见线时，沿共用界线点选端点和弯折点；不要另画一条更深的底界。重合表示沉积层厚度为零或低于图像分辨率，深度仍读取原图刻度。图框和无依据空白不自动补线。已有任务可直接补记，无需重跑。'));
        const stage=e('div');stage.className='image-stage postprocess-picks review-editor';const image=e('img');image.src=s.urls['original.png'];image.alt='沿原图描绘上下边界重合段';const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('viewBox',`0 0 ${s.width} ${s.height}`);svg.setAttribute('aria-label',s.key+' 描绘上下边界重合段');stage.append(image,svg);shared.append(stage);
        let routes=JSON.parse(JSON.stringify(data.shared_boundaries||[])),draft=[],drawing=false;
        const list=e('div'),hint=e('p'),coordinates=e('textarea'),evidence=e('textarea');coordinates.rows=4;coordinates.setAttribute('aria-label',s.key+' 重合段像素坐标');coordinates.placeholder='每行：像素x,像素y；也可在上图依次点选';evidence.rows=2;evidence.setAttribute('aria-label',s.key+' 重合段依据');evidence.placeholder='例如：该段上下界线在尖灭处合并，沿同一条原图实线延续';
        const controls=e('div');controls.className='profile-tools';shared.append(controls,hint,list);
        for(const [label,node]of [['描点坐标',coordinates],['重合判断依据（必填）',evidence]]){const l=e('label',label);l.append(node);shared.append(l)}
        function localButton(text,action,parent=controls){const b=e('button',text);b.type='button';parent.append(b);b.addEventListener('click',action);return b}
        function renderShared(){svg.replaceChildren();for(const [points,color]of [...routes.map(r=>[r.points_px,'#d56800']),[draft,'#9b2aaf']]){if(!points.length)continue;const line=document.createElementNS('http://www.w3.org/2000/svg','polyline');line.setAttribute('points',points.map(p=>p.join(',')).join(' '));line.setAttribute('fill','none');line.setAttribute('stroke',color);line.setAttribute('stroke-width',2);svg.append(line);for(const p of points){const c=document.createElementNS('http://www.w3.org/2000/svg','circle');c.setAttribute('cx',p[0]);c.setAttribute('cy',p[1]);c.setAttribute('r',2.5);c.setAttribute('fill',color);svg.append(c)}}hint.textContent=(drawing?'描绘中：依次点选原图。':'点击“开始描绘重合段”后在原图描点。')+' 人工记录 '+routes.length+' 段；当前 '+draft.length+' 个描点。';list.replaceChildren();routes.forEach((r,i)=>{const row=e('p','第 '+(i+1)+' 段：'+r.points_px.length+' 个描点；'+r.evidence+' ');localButton('删除第 '+(i+1)+' 段',()=>{routes.splice(i,1);renderShared()},row);list.append(row)})}
        function setCoordinates(){coordinates.value=draft.map(p=>p.join(',')).join('\n')}
        localButton('开始描绘重合段',()=>{drawing=true;draft=[];setCoordinates();renderShared()});
        localButton('撤销最后一个描点',()=>{draft.pop();setCoordinates();renderShared()});
        svg.addEventListener('pointerdown',event=>{if(!drawing)return;const rect=svg.getBoundingClientRect();const p=[(event.clientX-rect.left)*s.width/Math.max(1,rect.width),(event.clientY-rect.top)*s.height/Math.max(1,rect.height)];if(p[0]<0||p[1]<0||p[0]>=s.width||p[1]>=s.height)return;draft.push(p.map(v=>Math.round(v*1000)/1000));setCoordinates();renderShared()});
        localButton('加入此重合段',()=>{const points=coordinates.value.trim().split(/\r?\n/).map(row=>row.split(/[,，\s]+/).map(Number));if(points.length<2||points.some(p=>p.length!==2||p.some(v=>!Number.isFinite(v)))||!evidence.value.trim()){hint.textContent='至少描两个有效点，并填写原图或地质判断依据。';return}routes.push({points_px:points,evidence:evidence.value.trim()});draft=[];drawing=false;setCoordinates();evidence.value='';renderShared()});
        const sharedOk=confirm('已核对这些段确为上下边界重合，且描点间沿原图共用界线连续',shared);
        button('保存重合段并更新点表',async()=>{if(!sharedOk.checked)throw Error('请先核对共用界线并勾选确认。');if(draft.length||coordinates.value.trim())throw Error('当前描点尚未加入，请先点击“加入此重合段”。');await send('shared-boundary',{routes,confirmed:true})},shared);renderShared();
      }
      const emptyNotice=e('div');emptyNotice.className='status-box';emptyNotice.append(e('p','以绘图区左上角为零，里程向右增大，深度向下增大。边界或对应比例缺失时，相应数值留空。直接深度优先，TWT原值始终保留。时间剖面待提取完成并确认数据后再换算深度。经纬度只写入有原文路线依据且已绑定的路线点。'));box.append(emptyNotice);
      const oneWay=axis.travel_time_kind==='owt';
      const timeLabel=oneWay?'时间型（单程）':axis.travel_time_assumed?'时间型（默认双程）':'时间型（双程）';
      box.append(e('h3','轴类型与刻度核对'),e('p','当前分组：'+({time:timeLabel,distance:'距离型',unknown:'轴类型待确认'}[axis.type]||'待确认')+'。'+(axis.reason||'')+' 类型依据：'+({source_pdf_panel_time_ticks:'原图纵轴刻度',source_pdf_axis_words:'原PDF轴边文字',axis_label_ocr:'原图轴单位OCR',user_reviewed_axis:'人工核对的坐标轴',synthetic_fixture_known_axis:'合成演示的已知坐标轴',length_axis_or_depth_calibration:'长度轴或深度标定'}[axis.source]||'轴依据仍需核对')));
      const sourceAxis=s.urls['postprocess/source_axis_review.png'];if(sourceAxis){const a=e('a','查看原图刻度、比例尺和本剖面位置（可放大）');a.href=sourceAxis;a.target='_blank';a.rel='noopener';box.append(a)}
      const edit=e('details');edit.append(e('summary','核对或修正原图距离 / 深度 / 时间刻度'));box.append(edit);const editBody=e('div');edit.append(editBody);
      const boundary=e('input');boundary.placeholder='原点 x,原点 y';boundary.value=(axis.panel_origin_px||[]).join(',');const boundaryLabel=e('label','绘图区左上角（本面板像素）');boundaryLabel.append(boundary);editBody.append(boundaryLabel);
      const type=options([['unknown','轴类型待确认'],['distance','距离型'],['time','时间型']],axis.type||'unknown'),direction=options([['x','横轴为时间'],['y','纵轴为时间']],axis.axis||'x'),unit=options([['ms','毫秒 ms'],['s','秒 s']],axis.unit||'ms'),ticks=e('textarea');ticks.rows=4;ticks.value=(axis.ticks_px||[]).map(t=>t.join(',')).join('\n');ticks.placeholder='每行：原图像素坐标,时间刻度\n例如横轴就填像素x，纵轴填像素y';
      const travelTime=options([['twt','双程走时（默认）'],['owt','原文明确为单程走时']],axis.travel_time_kind||'twt');
      for(const [name,node]of [['剖面类型',type],['时间轴方向',direction],['走时类型',travelTime],['时间单位',unit],['时间刻度（至少两组；手工核对）',ticks]]){const l=e('label',name);l.append(node);editBody.append(l)}
      const distance=axis.distance_calibration||{},distanceUnit=options([['km','原图刻度为千米 km'],['m','原图刻度为米 m']],distance.unit||'km'),distanceTicks=e('textarea');distanceTicks.rows=4;distanceTicks.value=(distance.is_estimate||distance.source==='published_fig1_map_chainage_estimate'?[]:distance.ticks_px||[]).map(t=>t.join(',')).join('\n');distanceTicks.placeholder='每行：本剖面的像素x,原图距离刻度\n例如 45,20 和 145,30';
      if(axis.horizontal_scale_notice)box.append(e('p',axis.horizontal_scale_notice));
      editBody.append(e('p','横向可用比例尺的两端，或两组原图刻度来求每像素的距离。'));
      for(const [name,node]of [['原图距离单位',distanceUnit],['距离刻度（至少两组）',distanceTicks]]){const l=e('label',name);l.append(node);editBody.append(l)}
      const depth=axis.depth_calibration||{},depthUnit=options([['m','原图刻度为米 m'],['km','原图刻度为千米 km']],depth.unit||'m'),depthTicks=e('textarea'),depthEvidence=e('textarea');depthTicks.rows=4;depthTicks.value=(depth.ticks_px||[]).map(t=>t.join(',')).join('\n');depthTicks.placeholder='每行：本剖面原图的像素y,刻度值\n例如 5,0 和 105,5000；原单位选米，导出自动为千米';depthTicks.setAttribute('aria-label',s.key+' 深度刻度');depthEvidence.value=depth.evidence||'';depthEvidence.rows=2;
      editBody.append(e('p','距离型可单独补算深度，不要求先有横向比例尺。填写至少两组核对过的深度刻度；像素y采用本剖面原图坐标。未填写深度刻度时仅保存类型。'));
      for(const [name,node]of [['原图深度单位',depthUnit],['深度刻度（至少两组）',depthTicks],['深度单位及刻度核对依据',depthEvidence]]){const l=e('label',name);l.append(node);editBody.append(l)}
      const axisOk=confirm('已对照原图核对类型、轴方向、单位和刻度',editBody);
      button('保存类型与刻度',async()=>{if(!axisOk.checked)throw Error('请先核对并勾选确认。');const parse=text=>text.trim()?text.trim().split(/\r?\n/).map(t=>t.trim().split(/[,，\s]+/).map(part=>part===''?NaN:Number(part))):[];const values=parse(ticks.value),depthValues=parse(depthTicks.value),distanceValues=parse(distanceTicks.value);if([...values,...depthValues,...distanceValues].some(p=>p.length!==2||p.some(v=>!Number.isFinite(v))))throw Error('每行须为两个有效数字。');const payload={type:type.value,axis:direction.value,unit:unit.value,travel_time_kind:travelTime.value,ticks_px:values,depth_unit:depthUnit.value,depth_ticks_px:depthValues,depth_evidence:depthEvidence.value,confirmed:true};if(boundary.value.trim()&&boundary.value.trim()!==(axis.panel_origin_px||[]).join(',')){const pair=parse(boundary.value);if(pair.length!==1||pair[0].length!==2||!pair[0].every(Number.isFinite))throw Error('请填写原点 x,原点 y。');payload.panel_origin_px=pair[0];payload.expected_origin_px=axis.panel_origin_px??null}if(distanceValues.length||distance.ticks_px?.length)Object.assign(payload,{distance_unit:distanceUnit.value,distance_ticks_px:distanceValues});await send('axis',payload)},editBody);
      if(oneWay)box.append(e('p','原图为单程走时，保留原始读数，当前不使用双程走时公式换算。'));
      if(axis.type==='time'&&!oneWay){
        const old=data.time_depth_settings||{},conversionStatus=data.time_depth_status||{};
        box.append(e('h3','声速曲线转深度（TWT）'),e('p','先完成提取并核对点线、时间刻度和声速基准，再单独确认计算。仅转换缺少原文深度的时间剖面点；保留TWT原值和已有直接深度。导入或保存CSV不会计算深度。支持 twt_s,velocity_m_s；twt_ms,velocity_m_s；或 depth_m,velocity_m_s。时间曲线从相对TWT=0开始；深度曲线从参考深度开始。仅作一维垂直传播换算。'));
        box.append(e('p','换算状态：'+({not_configured:'尚未保存声速参数',awaiting_confirmation:'参数已保存，等待人工确认计算',confirmed:'当前点位、刻度和声速参数已确认计算'}[conversionStatus.status]||(old.curve_name?'已有声速参数，等待重新确认计算':'尚未保存声速参数'))+'。'+(conversionStatus.reason||'')));
        const upload=e('input');upload.type='file';upload.accept='.csv,text/csv';upload.setAttribute('aria-label',s.key+' 声速曲线CSV');field('导入声速曲线CSV',upload);
        const text=e('textarea');text.rows=5;text.value=data.time_depth_curve_csv??old.curve_csv??'';text.placeholder='粘贴自己的声速数据；单位为m/s，不能直接使用RMS或叠加速度。';text.setAttribute('aria-label',s.key+' 声速曲线数据');field('曲线数据（可粘贴）',text);let filename=old.curve_name||'velocity.csv';
        const datum=field('TWT基准（秒，从原图时间中扣除）',input('number',old.time_datum_s??0)),reference=field('参考深度（米，向下为正）',input('number',old.reference_depth_m??0));datum.step='any';reference.step='any';
        const topTime=axis.axis==='x'?field('绘图区上边界对应的双程走时（秒）',input('number',old.top_twt_s??'')):null;if(topTime)topTime.step='any';
        const ok=confirm('已确认这是层速度 / 区间声速，曲线与本剖面介质及时间基准对应');
        const extractionOk=confirm('提取已完成，我确认点线、时间刻度、声速曲线及基准，并进行最终时深计算');
        if(!axis.calibrated)box.append(e('p','时间轴尚未标定，请先核对上方刻度；当前不能计算深度。'));
        const curveValues=()=>{if(!text.value.trim())throw Error('请导入或粘贴声速曲线。');if(!String(datum.value).trim()||!String(reference.value).trim()||!Number.isFinite(Number(datum.value))||!Number.isFinite(Number(reference.value)))throw Error('请填写有效的时间基准和参考深度。');return {...(topTime&&String(topTime.value).trim()?{top_twt_s:Number(topTime.value)}:{}),curve_csv:text.value,curve_name:filename,velocity_kind:'interval',time_datum_s:Number(datum.value),reference_depth_m:Number(reference.value),confirmed:true}};
        button('保存层速度参数（不计算）',async()=>{await send('time-depth',{...curveValues(),conversion_confirmed:false})},box,'层速度参数已保存，等待人工确认后计算深度。');
        const run=button('确认数据并计算深度',async()=>{if(!axis.calibrated)throw Error('请先核对并保存时间刻度。');if(!ok.checked||!extractionOk.checked)throw Error('请先确认提取结果、声速类型、时间刻度和基准。');if(editor?.hasUnsavedChanges()||ctx.hasUnsavedEdits?.())throw Error('请先保存或撤销未保存的点位修改，再确认计算深度。');await send('time-depth',{...curveValues(),conversion_confirmed:true})},box,'已确认深度计算，正在更新对应点表和核对图。');
        const updateConversionReady=()=>{run.disabled=!axis.calibrated||!ok.checked||!extractionOk.checked};
        const invalidateConversion=()=>{extractionOk.checked=false;updateConversionReady();status.textContent='声速参数或基准已编辑，请重新核对并确认计算；当前修改尚未保存。'};
        for(const node of [text,datum,reference])node.addEventListener('input',invalidateConversion);
        for(const node of [ok,extractionOk])node.addEventListener('change',updateConversionReady);
        upload.addEventListener('change',async()=>{try{const f=upload.files[0];if(!f)return;if(f.size>1024*1024)throw Error('曲线文件超过1MB。');text.value=await f.text();filename=f.name;invalidateConversion();status.textContent='已载入 '+f.name+'，尚未保存或计算；请核对数据和基准。'}catch(error){status.textContent=error.message}});
        updateConversionReady();
        if(s.time_depth_summary)box.append(e('p','本次已换算 '+s.time_depth_summary.converted_count+' 点；超出曲线范围 '+s.time_depth_summary.out_of_range_count+' 点（深度留空）。'));
        for(const name of ['time_depth_points.csv','velocity_curve.csv','time_depth_conversion.json','time_depth_review.svg']){const url=s.urls['postprocess/'+name];if(url){const a=e('a','下载 '+name);a.href=url+'?download=1';a.setAttribute('download','');box.append(a)}}
        if(s.urls['postprocess/time_depth_review.svg']){const img=e('img');img.src=s.urls['postprocess/time_depth_review.svg'];img.alt='TWT与换算深度核对图';img.className='postprocess-image';box.append(img)}
      }
      if(window.SedimentRouteBinding)return;
      box.append(e('h3','起点 / 拐点经纬度与对应点核对'));
      const route=data.route_points||[];
      if(!route.length){box.append(e('p','尚无经原文查证的测线路线坐标。本剖面经纬度保持未确定，不能凭恢复距离推算现代位置。'));return}
      const map=s.urls['navigation/location_overlay.png'];if(map){const img=e('img');img.src=map;img.alt='原文定位依据：位置图或明确坐标文字';img.className='postprocess-image';box.append(e('p','原文定位依据图：核对测线、方向及坐标文字；有地图时同时检查转折位置。'),img)}else box.append(e('p','未取得原文位置图叠加，以下仅为坐标路线示意，请结合原文核对。'));
      const diagram=s.urls['postprocess/route_review.svg'];if(diagram){const img=e('img');img.src=diagram;img.alt='起点拐点经纬度与对应点编号示意';img.className='postprocess-image';box.append(img)}
      const hint=e('p','S=起点，T=测线路线拐点，E=终点。输入对应的已提取点编号；没有对应依据可留空。保存后，只有起点、拐点、终点对应行填经纬度，其余点行两栏全部留空。');box.append(hint);
      const choices=new Map(data.choices.map(p=>[p.point_id,p])),inputs=[],bindings=data.navigation_binding?.assignments||[];
      const list=e('datalist');list.id='point-choices-'+s.key;for(const p of data.choices){const o=e('option',p.point_id+' · x='+p.pixel_x.toFixed(2)+', y='+p.pixel_y.toFixed(2));o.value=p.point_id;list.append(o)}box.append(list);
      for(let i=0;i<route.length;i++){const p=route[i],name=p.point_role==='start'?'S':p.point_role==='end'?'E':'T'+i,entry=input('text',bindings.find(a=>a.route_order===i)?.point_id||'');entry.setAttribute('list',list.id);entry.setAttribute('aria-label',s.key+' '+name+' 对应点编号');const l=e('label',name+' · '+p.longitude_deg_e.toFixed(8)+', '+p.latitude_deg_n.toFixed(8)+' → 对应点');l.append(entry);box.append(l);inputs.push({entry,order:i,name})}
      const preview=e('div');preview.className='image-stage postprocess-picks';const im=e('img');im.src=s.urls['original.png'];im.alt='剖面上与地图起点拐点对应的已提取点';const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('viewBox',`0 0 ${s.width} ${s.height}`);preview.append(im,svg);box.append(preview);
      const draw=()=>{svg.replaceChildren();for(const r of inputs){const p=choices.get(r.entry.value.trim());if(!p)continue;const circle=document.createElementNS('http://www.w3.org/2000/svg','circle');circle.setAttribute('cx',p.pixel_x);circle.setAttribute('cy',p.pixel_y);circle.setAttribute('r',3);circle.setAttribute('fill','#f28a00');const text=document.createElementNS('http://www.w3.org/2000/svg','text');text.setAttribute('x',p.pixel_x+4);text.setAttribute('y',p.pixel_y-4);text.setAttribute('font-size',9);text.setAttribute('fill','#9a3600');text.textContent=r.name+' '+p.point_id;svg.append(circle,text)}};for(const r of inputs)r.entry.addEventListener('input',draw);draw();
      const evidence=e('textarea');evidence.rows=2;evidence.value=data.navigation_binding?.evidence||'';field('对应依据（例如原文炮点/CDP、明确标识或已核对的位置）',evidence);
      const ok=confirm('已对照原文位置图与剖面，确认所填点编号的对应关系');
      button('把起点 / 拐点经纬度写入对应点行',async()=>{if(!ok.checked)throw Error('请先核对并勾选对应关系确认。');if(inputs.some(r=>r.entry.value.trim()&&!choices.has(r.entry.value.trim())))throw Error('对应点编号不在本剖面的点表中。');await send('navigation',{assignments:inputs.filter(r=>r.entry.value.trim()).map(r=>({route_order:r.order,point_id:r.entry.value.trim()})),evidence:evidence.value,confirmed:true})});
    }catch(error){
      content.replaceChildren();
      status.textContent='取点编辑加载失败：'+error.message+' ';
      const retry=e('button','重新加载取点');retry.type='button';status.append(retry);
      retry.addEventListener('click',()=>{content.remove();status.remove();loaded=false;load()});
    }
  };
  if(ctx.inline)load();else{panel.addEventListener('toggle',load);if(ctx.open)panel.open=true;}
}};
