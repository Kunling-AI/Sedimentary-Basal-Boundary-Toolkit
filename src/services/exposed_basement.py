"""Observed exposed-basement traces that coincide with a panel's upper edge.

This semantic exception is scoped to the verified Cukur restored sections.
A repeated basement hatch, absence of sediment and continuous original ink
are required. It never turns an arbitrary drawing frame into a basal horizon.
"""
import copy,hashlib,heapq,math
from pathlib import Path

import numpy as np
from PIL import Image,ImageFilter
from engine.cukur_source import REFERENCE_SHA as PDF_SHA, RESTORATION_COPIES
from engine.annotation_geometry import crosses_exclusion,load_exclusion

VERSION='exposed-basement-interior-connections-v2'
PREFIX='XB_'


def applicable(config,sha=None):
    provenance=config.get('image_provenance',{})
    source_sha=provenance.get('source_pdf_sha256')
    return (source_sha in RESTORATION_COPIES and (sha is None or sha==source_sha)
            and provenance.get('source_figure_id') in {'Fig19','Fig20','Fig21'})


def evidence(rgb,frame):
    h,w=rgb.shape[:2];left,top,right,bottom=map(round,frame)
    if not (0<=left<right<w and 0<=top<bottom<h):return None
    ink=(rgb.max(axis=2)<185)&(np.ptp(rgb.astype('int16'),axis=2)<45)
    rows=range(max(0,top-2),min(h,top+4))
    coverage=[float(ink[y,left:right+1].mean()) for y in rows]
    y=list(rows)[int(np.argmax(coverage))]
    if max(coverage)<.92:return None
    # Uniform neutral gray is sediment in these verified restored figures;
    # isolated gray hatch strokes cannot provide a homogeneous 3x3 patch.
    gray=Image.fromarray(np.rint(rgb.mean(axis=2)).astype('uint8'))
    low=np.asarray(gray.filter(ImageFilter.MinFilter(3)),dtype='int16')
    high=np.asarray(gray.filter(ImageFilter.MaxFilter(3)),dtype='int16')
    fill=(low>70)&(high<244)&(high-low<18)&(np.ptp(rgb.astype('int16'),axis=2)<16)
    # A plus-pattern cross has four arms and clear diagonal corners. Long
    # frame strokes and inclined faults alone do not satisfy this test.
    crosses=np.zeros((h,w),bool)
    if h>8 and w>8:
        crosses[3:-3,3:-3]=(ink[3:-3,3:-3]&ink[:-6,3:-3]&ink[6:,3:-3]&ink[3:-3,:-6]&ink[3:-3,6:]
            &~ink[:-6,:-6]&~ink[:-6,6:]&~ink[6:,:-6]&~ink[6:,6:])
    return dict(y=float(y),ink=ink,fill=fill,crosses=crosses,frame=[left,top,right,bottom])


def bare_interval(data,a,b,depth=None):
    left,top,right,bottom=data['frame'];y=round(data['y']);a=max(left+4,math.ceil(a)+4);b=min(right-4,math.floor(b)-4)
    y0=y+9;y1=min(bottom-12,max(y+115,math.ceil(depth)) if depth is not None else y+115)
    if b-a<12 or y1-y0<12:return False
    fill=data['fill'][y0:y1,a:b+1]
    if fill.mean()>.012:return False
    cy,cx=np.nonzero(data['crosses'][y0:y1,a:b+1])
    return len(cx)>=max(4,(b-a)//70) and np.ptp(cx)>=.6*(b-a)


def connector(data,start,end,direction):
    """Shortest path through actual neutral ink; no white-pixel bridge."""
    ink=data['ink'];h,w=ink.shape
    def snap(point):
        x,y=map(round,point);choices=[(math.hypot(c-point[0],r-point[1]),c,r) for r in range(max(0,y-2),min(h,y+3)) for c in range(max(0,x-2),min(w,x+3)) if ink[r,c]]
        return min(choices)[1:] if choices else None
    first,last=snap(start),snap(end)
    if first is None or last is None:return None
    xmin=max(0,min(first[0],last[0])-4);xmax=min(w-1,max(first[0],last[0])+4)
    ymin=max(0,min(first[1],last[1])-4);ymax=min(h-1,max(first[1],last[1])+4)
    if ymax-ymin>512:return None
    queue=[(0.,first)];cost={first:0.};previous={}
    while queue:
        score,p=heapq.heappop(queue)
        if score!=cost[p]:continue
        for dx,dy in ((direction,-1),(direction,0),(direction,1),(0,-1),(0,1)):
            q=(p[0]+dx,p[1]+dy)
            if not (xmin<=q[0]<=xmax and ymin<=q[1]<=ymax and ink[q[1],q[0]]):continue
            value=score+math.hypot(dx,dy)
            if value<cost.get(q,float('inf')):cost[q]=value;previous[q]=p;heapq.heappush(queue,(value,q))
    targets=[(math.dist(p,end),score,p) for p,score in cost.items() if math.dist(p,end)<=3]
    if not targets:return None
    _,_,p=min(targets);route=[p]
    while p!=first:p=previous[p];route.append(p)
    return [list(start),*[list(map(float,q)) for q in reversed(route)]]


def routes(rgb,frame,nodes,allow_full=False,excluded=None):
    data=evidence(rgb,frame)
    if data is None:return []
    if excluded is not None:data['ink']&=~excluded
    left,top,right,bottom=data['frame'];y=data['y'];result=[]
    def flat(a,b):
        if b-a<5:return None
        # Even a narrow erased interval remains a real gap.
        if not data['ink'][round(y),math.ceil(a):math.floor(b)+1].all():return None
        return [[float(x),y] for x in range(math.ceil(a),math.floor(b)+1)]
    if not nodes:
        if allow_full and bare_interval(data,left,right) and data['fill'][round(y)+6:min(bottom,round(y)+115),left:right+1].mean()<.001:
            visible=np.flatnonzero(data['ink'][round(y),left:right+1])+left
            runs=np.split(visible,np.flatnonzero(np.diff(visible)>1)+1)
            for run in runs:
                if len(run)>=12:result.append(dict(id=f'full{len(result)+1:03d}',points_px=[[float(x),y] for x in run],baseline_y=y,method='observed_exposed_basement'))
        return result
    for side,endpoint,boundary,direction in [('left',min(nodes,key=lambda n:n['pixel_x']),left,1),('right',max(nodes,key=lambda n:n['pixel_x']),right,-1)]:
        x,end_y=endpoint['pixel_x'],endpoint['pixel_y'];a,b=sorted((boundary,x))
        if b-a<20 or abs(end_y-y)>96 or not bare_interval(data,a,b):continue
        anchor=float(round(max(a,min(b,x-direction*32))));line=flat(a,anchor) if direction==1 else flat(anchor,b)
        if not line:continue
        join=connector(data,[anchor,y],[x,end_y],direction)
        if join is None:continue
        points=line+join if direction==1 else list(reversed(join))+line
        # Collapse duplicate joins while preserving vertical positions.
        clean=[]
        for point in points:
            if not clean or math.dist(clean[-1],point)>.01:clean.append(point)
        corrected=clean[-1] if direction==1 else clean[0]
        result.append(dict(id=side,points_px=clean,baseline_y=y,anchor_node_id=endpoint['node_id'],
            anchor_before_px=[float(x),float(end_y)],anchor_after_px=corrected,method='observed_exposed_basement'))
    # Interior exposed intervals need BOTH flanks, including their vertical
    # contacts. A global left/right-extrema check cannot find these intervals.
    ordered=sorted(nodes,key=lambda n:(n['pixel_x'],n['pixel_y'],n['node_id']))
    for first,last in zip(ordered,ordered[1:]):
        a,b=first['pixel_x'],last['pixel_x'];gap=b-a
        if gap<20 or any(n.get('manual_modified') for n in (first,last)):continue
        clearance=min(24.,max(4.,(gap-20)/4))
        if not bare_interval(data,a+clearance,b-clearance,depth=max(first['pixel_y'],last['pixel_y'])+12):continue
        reach=min(32.,max(4.,(gap-12)/2));left_anchor=float(round(a+reach));right_anchor=float(round(b-reach))
        line=flat(left_anchor,right_anchor)
        if not line:continue
        before_first=[float(a),float(first['pixel_y'])];before_last=[float(b),float(last['pixel_y'])]
        left_join=connector(data,[left_anchor,y],before_first,-1)
        right_join=connector(data,[right_anchor,y],before_last,1)
        if left_join is None or right_join is None:continue
        points=[*reversed(left_join),*line,*right_join];clean=[]
        for p in points:
            if not clean or math.dist(clean[-1],p)>.01:clean.append(p)
        key=hashlib.sha256((first['node_id']+'|'+last['node_id']).encode()).hexdigest()[:12]
        result.append(dict(id='middle_'+key,points_px=clean,baseline_y=y,
            start_node_id=first['node_id'],end_node_id=last['node_id'],
            anchor_adjustments=[dict(node_id=first['node_id'],before_px=before_first,after_px=clean[0]),
                                dict(node_id=last['node_id'],before_px=before_last,after_px=clean[-1])],
            method='observed_exposed_basement',connection_scope='both_existing_curve_ends'))
    return result


def apply_routes(graph,observed,spacing=2.5,excluded=None):
    result=copy.deepcopy(graph);existing={n['node_id'] for n in result['nodes']}
    previous=result.get('exposed_basement_audit',{})
    previous_routes=previous.get('routes',[]);known={r['id'] for r in previous_routes}
    observed=[r for r in observed if r['id'] not in known and not any(n.get('source_segment_id')==PREFIX+r['id'] for n in result['nodes'])]
    if not observed:return result
    resolved_pairs=set();accepted=[]
    for route in observed:
        points=np.asarray(route['points_px'],float);lengths=np.r_[0,np.cumsum(np.linalg.norm(np.diff(points,axis=0),axis=1))]
        count=max(1,math.ceil(lengths[-1]/spacing));positions=np.linspace(0,lengths[-1],count+1)
        samples=np.column_stack([np.interp(positions,lengths,points[:,i]) for i in range(2)])
        if excluded is not None and any(crosses_exclusion(excluded,a,b) for a,b in zip(samples[:-1],samples[1:])):continue
        accepted.append(route)
        anchors={}
        if route.get('anchor_node_id'):
            anchor=next(n for n in result['nodes'] if n['node_id']==route['anchor_node_id'])
            anchor.update(pixel_x=route['anchor_after_px'][0],pixel_y=route['anchor_after_px'][1],boundary_extension_source=route['method'])
            anchors['end' if route['id']=='left' else 'start']=route['anchor_node_id']
        for role,field in [('start','start_node_id'),('end','end_node_id')]:
            if not route.get(field):continue
            key=route[field];anchors[role]=key;anchor=next(n for n in result['nodes'] if n['node_id']==key)
            point=route['points_px'][0 if role=='start' else -1]
            anchor.update(pixel_x=point[0],pixel_y=point[1],boundary_extension_source=route['method'])
        chain=[]
        for i,(x,y) in enumerate(samples):
            role='start' if i==0 else 'end' if i==len(samples)-1 else None
            if role in anchors:
                chain.append(anchors[role]);continue
            key=f'{PREFIX}{route["id"]}_{i:05d}';node=dict(node_id=key,pixel_x=float(x),pixel_y=float(y),point_id=len(result['nodes'])+1,
                polyline_id=PREFIX+route['id'],point_kind='observed_exposed_basement',source_segment_id=PREFIX+route['id'],
                needs_review=False,review_reasons=[],boundary_extension_source=route['method'])
            if abs(y-route['baseline_y'])<1e-6:
                node.update(boundary_relation='top_bottom_coincident',boundary_relation_source='observed_exposed_basement',
                    boundary_evidence='原文恢复剖面中基底花纹到达上缘；无沉积填充，水平共用边界与已提取底界通过连续原图墨迹相接。')
            result['nodes'].append(node);chain.append(key)
        for a,b in zip(chain,chain[1:]):result.setdefault('edges',[]).append(dict(from_node=a,to_node=b,status='validated',accepted=True,connection_kind='observed_exposed_basement',support=1.))
        result.setdefault('chains',[]).append(chain)
        if 'start' in anchors and 'end' in anchors:resolved_pairs.add(frozenset(anchors.values()))
    if not accepted:return result
    result['pending']=[p for p in result.get('pending',[]) if frozenset((p['from_node'],p['to_node'])) not in resolved_pairs]
    result['display_bridges']=[p for p in result.get('display_bridges',[]) if frozenset((p['from_node'],p['to_node'])) not in resolved_pairs]
    result['nodes'].sort(key=lambda n:(n['pixel_x'],n['pixel_y'],n['node_id']))
    result['exposed_basement_audit']=dict(version=VERSION,read_direction='left_to_right',routes=previous_routes+accepted,
        added_point_count=previous.get('added_point_count',0)+len(result['nodes'])-len(existing),
        interior_connection_count=previous.get('interior_connection_count',0)+len(resolved_pairs),
        rule='exact-paper semantic scope, repeated basement hatch, absent sediment and unbroken neutral source ink; original node IDs retained')
    return result


def complete(source,graph,sha=None):
    """Read-only repair for an old successful extraction; preserve its files."""
    import json
    config_path=Path(source)/'job.json'
    if not config_path.is_file():return graph
    config=json.loads(config_path.read_text(encoding='utf-8'))
    if not applicable(config,sha) or graph.get('exposed_basement_audit',{}).get('version')==VERSION or any(n.get('manual_modified') for n in graph['nodes']):return graph
    image=next((Path(source)/n for n in ('source_preview.png','input.png') if (Path(source)/n).is_file()),None)
    frame=config.get('frame_px') or config.get('roi_px')
    if image is None or not frame:return graph
    with Image.open(image) as im:rgb=np.asarray(im.convert('RGB'))
    mask=Path(source)/'auto_annotation_exclusion_mask.png'
    excluded=load_exclusion(mask) if mask.is_file() else None
    result=apply_routes(graph,routes(rgb,frame,graph['nodes'],excluded=excluded),excluded=excluded)
    if result.get('calibration') and result.get('exposed_basement_audit',{}).get('version')==VERSION:
        from .results import preparation_tools
        physical=preparation_tools().validated.physical
        for n in result['nodes']:
            if n.get('boundary_extension_source'):
                n.update(physical([n['pixel_x'],n['pixel_y']],result['calibration']))
                n['depth_m']=n['depth_km']*1000 if n.get('depth_km') is not None else None
    return result


def finalize(config,base,out,meta,calibration):
    """Attach observed frame-coincident contacts before a new table is written."""
    import json
    from .results import preparation_tools
    tools=preparation_tools();out=Path(out);path=out/'graph.json'
    if not applicable(config):return meta
    graph=json.loads(path.read_text(encoding='utf-8'))
    image=Image.open(out/'source_preview.png').convert('RGB')
    excluded=load_exclusion(config.get('auto_annotation_exclusion_mask'))
    found=routes(np.asarray(image),config.get('frame_px') or config['roi_px'],graph['nodes'],excluded=excluded)
    graph=apply_routes(graph,found,excluded=excluded)
    applied={r['id'] for r in graph.get('exposed_basement_audit',{}).get('routes',[])}
    found=[r for r in found if r['id'] in applied]
    if not found:return meta
    for node in graph['nodes']:
        if node.get('boundary_extension_source'):
            node.update(tools.validated.physical([node['pixel_x'],node['pixel_y']],graph['calibration']))
            node['depth_m']=node['depth_km']*1000 if node.get('depth_km') is not None else None
    meta.update(valid_point_count=len(graph['nodes']),continuous_point_count=len(graph['nodes']),validated_connection_count=len(graph['edges']),exposed_basement_audit=graph['exposed_basement_audit'])
    import csv
    summary_path=out/'trace_summary.csv'
    if summary_path.is_file():
        with summary_path.open(encoding='utf-8-sig',newline='') as stream:reader=csv.DictReader(stream);fields=list(reader.fieldnames);summaries=list(reader)
        for row in summaries:
            x=float(row['pixel_x'])
            if any(min(p[0] for p in r['points_px'])<=x<=max(p[0] for p in r['points_px']) for r in found):
                row['valid_intersection_count']=max(1,int(row['valid_intersection_count']));row['candidate_intersection_count']=max(1,int(row.get('candidate_intersection_count',0)));row['frame_guard']=False
        tools.validated.table(summary_path,summaries,fields)
        meta['unexplained_missing_trace_count']=sum(int(r['valid_intersection_count'])==0 and r.get('frame_guard') not in (True,'True','true','1') for r in summaries)
    path.write_text(json.dumps(graph,ensure_ascii=False,indent=2),encoding='utf-8')
    return meta


def emit_full(config,base,out,calibration):
    """A genuine horizontal-only profile has zero fill, not a fabricated bed."""
    import json
    from .results import preparation_tools
    tools=preparation_tools();out=Path(out);image_path=Path(config['image'])
    if not image_path.is_absolute():image_path=Path(base)/image_path
    image=Image.open(image_path).convert('RGB');image.save(out/'source_preview.png');cal=calibration(config)
    graph=dict(algorithm=VERSION,nodes=[],edges=[],pending=[],chains=[],calibration=cal,validation=dict(tools.validated.DEFAULTS),
        image_provenance=config.get('image_provenance',{}),review_reason_labels={},review_status='awaiting_visual_review',automatic_preparation=config['auto_report'])
    excluded=load_exclusion(config.get('auto_annotation_exclusion_mask'))
    graph=apply_routes(graph,config['auto_report']['exposed_routes'],excluded=excluded)
    for n in graph['nodes']:
        n.update(tools.validated.physical([n['pixel_x'],n['pixel_y']],cal));n['depth_m']=n['depth_km']*1000 if n.get('depth_km') is not None else None
    tools.validated.add_display_metadata(graph,excluded)
    # No gray sediment mask is invented for a zero-thickness interpretation.
    Image.new('L',image.size,0).save(out/'sediment_region_mask.png')
    Image.new('L',image.size,0).save(out/'adaptive_visible_fill.png')
    from PIL import ImageDraw
    mask=Image.new('L',image.size,255);draw=ImageDraw.Draw(mask)
    for route in config['auto_report']['exposed_routes']:draw.line([tuple(p) for p in route['points_px']],fill=0,width=1)
    mask.save(out/'prepared_boundary_mask.png')
    for name in ('bottom_points.csv','bottom_continuous.csv'):tools.validated.table(out/name,graph['nodes'],['node_id','pixel_x','pixel_y','distance_km','depth_km'])
    tools.validated.table(out/'connections.csv',graph['edges'],['from_node','to_node','status'])
    tools.validated.table(out/'unresolved_connections.csv',graph['pending'],['from_node','to_node','status','reason'])
    tools.validated.table(out/'trace_summary.csv',[dict(pixel_x=n['pixel_x'],valid_intersection_count=1,candidate_intersection_count=1,frame_guard=False) for n in graph['nodes']],['pixel_x','valid_intersection_count','candidate_intersection_count','frame_guard'])
    meta=dict(algorithm=VERSION,valid_point_count=len(graph['nodes']),continuous_point_count=len(graph['nodes']),
        validated_connection_count=len(graph['edges']),pending_connection_count=0,polyline_count=len(graph['chains']),
        unexplained_missing_trace_count=0,constructed_point_count=0,all_valid_points_preserved=True,
        calibration=cal,physical_calibrated=cal.get('physical_calibrated',True),coordinate_units=cal.get('coordinate_units','km'),
        image_provenance=config.get('image_provenance',{}),preparation=dict(frame_px=config.get('frame_px'),roi_px=config['roi_px']),
        automatic_preparation=config['auto_report'],exposed_basement_audit=graph['exposed_basement_audit'],review_status='awaiting_visual_review')
    for name,value in [('graph.json',graph),('metadata.json',meta)]:
        (out/name).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
    return meta
