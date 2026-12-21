"""Per-section coordinate bindings and TWT conversion; source results are immutable."""
from pathlib import Path
from datetime import datetime,timezone
from navigation import framed_map,printed_grid
from navigation.regional_estimate import METHOD as REGIONAL_METHOD,QUALITY as REGIONAL_QUALITY
import copy,csv,hashlib,html,json,math,re,secrets,threading
import numpy as np
from PIL import Image
from navigation.geometry import coordinate,mercator
from .results import read_json,point_table_file,table_tools
from .joint_export import source_hash,matched_record,analysis_allows,user_reviewed,section_fingerprint
from .axis_types import detect,is_twt_axis
from .liu_chainage import selected_line, map_calibration, METHOD as MAP_CHAINAGE
from .route_scale import geographic_scale, METHOD as ROUTE_SCALE
from .time_depth import VelocityCurve,number,parse_ticks
from .length_calibration import reviewed_depth,reviewed_distance,review_image,completeness
from .shared_boundary import reviewed as reviewed_shared,append_routes,note as shared_note
from .review_confidence import assess as assess_review,annotate_notes,VERSION as REVIEW_VERSION
from .boundary_connections import assess as assess_connections,VERSION as CONNECTION_VERSION
from .directional_sampling import resample,parameters as sampling_parameters,DEFAULTS as SAMPLING_DEFAULTS,VERSION as SAMPLING_VERSION
from .reference_curve import RasterEvidence
from .automatic_endpoints import binding as automatic_endpoint_binding,VERSION as ENDPOINT_VERSION,METHOD as ENDPOINT_METHOD
from .exposed_basement import complete as complete_exposed,VERSION as EXPOSED_VERSION,PREFIX as EXPOSED_PREFIX
from . import zero_depth_ends

CONVERSION_POLICY='explicit_after_extraction_v1'
REVIEW_LINK_FIELDS=('from_node','to_node','status','connection_kind','reason','support','boundary_relation')
MANUAL_POINT_PREFIX='MP_'
MANUAL_POINT_KIND='manual_added'


def editor_geometry(graph):
    node_fields=('node_id','pixel_x','pixel_y','manual_modified')
    link_fields=(*REVIEW_LINK_FIELDS,'accepted')
    return {
        'nodes':[{field:node[field] for field in node_fields if field in node} for node in graph['nodes']],
        **{name:[{field:edge[field] for field in link_fields if field in edge}
                 for edge in graph.get(name,())] for name in ('edges','pending','display_bridges')},
        'deleted_node_ids':graph.get('deleted_node_ids',[]),
    }


def boundary_reference(source,spec,axis):
    config=read_json(source/'job.json') if (source/'job.json').is_file() else {}
    metadata=read_json(source/'run_metadata.json') if (source/'run_metadata.json').is_file() else {}
    tables=table_tools()
    frame=tables.panel_frame(config,metadata) or tables.panel_frame(spec,{})
    origin=axis.get('panel_origin_px') or (frame[:2] if frame else None)
    # Standalone imported tables may contain physical observations only, with no extraction geometry.
    if not (origin or config.get('mode') or tables.automatic_panel(config) or spec.get('schema') or metadata.get('algorithm')):return None
    evidence=config.get('automatic_calibration') or metadata.get('automatic_calibration') or {}
    scale=tables.distance_scale(evidence.get('accepted_scale'))
    if scale is None and not tables.automatic_panel(config):scale=spec.get('x_km_per_px')
    # The archived 9f crop has a legible 0–10 km ruler at figure x=678..796.
    if scale is None and any(s.get('bar')==[678,796,883] for s in evidence.get('scale_evidence',[])) and (source/'input.png').is_file():
        if hashlib.sha256((source/'input.png').read_bytes()).hexdigest()=='32e43d30c7440a299df78abe4bb9018d4375628aa424cf7aae4f715bca8ff786':
            scale=10/118
    direct=spec.get('depth_km_per_px') if not tables.unsupported_depth_origin(evidence) and spec.get('depth_method')=='direct_depth' else None
    if axis.get('depth_calibration'):direct=axis['depth_calibration']['linear_fit_km'][0]
    if axis.get('distance_calibration'):scale=abs(axis['distance_calibration']['linear_fit_km'][0])
    return dict(origin_px=origin,frame_px=frame,x_km_per_px=abs(scale) if origin and scale is not None else None,depth_km_per_px=direct if origin else None)


def validate_panel_origin(source,origin,*,require_image=False):
    if not isinstance(origin,list) or len(origin)!=2 or not all(table_tools().number(v) and v>=0 for v in origin):
        raise ValueError('请填写有效的原点像素 X、Y。')
    image=next((source/name for name in ('source_preview.png','input.png') if (source/name).is_file()),None)
    if image:
        with Image.open(image) as panel:
            if origin[0]>=panel.width or origin[1]>=panel.height:raise ValueError('原点超出剖面图范围。')
    elif require_image:raise ValueError('缺少本剖面的原图，无法核对原点。')
    return origin


def horizontal_reference(source,spec,axis,record,navigation,markers):
    reference=boundary_reference(source,spec,axis)
    if axis.get('type')=='time' and axis.get('axis')=='x':
        return axis,dict(reference,x_km_per_px=None) if reference else None
    if axis.get('distance_calibration') or reference is None or reference['x_km_per_px'] is not None:
        return axis,reference
    estimate,notice=geographic_scale(record,navigation,markers,reference.get('origin_px'),reference.get('frame_px'))
    axis=dict(axis,horizontal_scale_notice=notice)
    if estimate:
        axis['distance_calibration']=estimate
        reference=dict(reference,x_km_per_px=estimate['linear_fit_km'][0])
    return axis,reference


def origin_review(source):
    config=read_json(source/'job.json') if (source/'job.json').is_file() else {}
    evidence=config.get('automatic_calibration') or (read_json(source/'run_metadata.json').get('automatic_calibration',{}) if (source/'run_metadata.json').is_file() else {})
    tables=table_tools()
    return (tables.automatic_panel(config) and tables.printed_distance_origin(evidence.get('accepted_scale')) is None,
            tables.unsupported_depth_origin(evidence))


def finite_depth(row):
    if row.get('depth_km') in ('',None):return False
    try:return not isinstance(row['depth_km'],bool) and math.isfinite(float(row['depth_km']))
    except (TypeError,ValueError):return False


def converted_boundary_depth(curve,axis,reference,config):
    if reference is None:return 0.
    origin=reference.get('origin_px')
    if not origin:return None
    if axis['axis']=='y':
        slope,intercept=axis['linear_fit']
        seconds=(origin[1]*slope+intercept)/(1000 if axis['unit']=='ms' else 1)
    else:
        seconds=config.get('top_twt_s')
        if seconds is None:return None
    return curve.depth(seconds-config['time_datum_s'])


def write_json(path,value):
    path.parent.mkdir(parents=True,exist_ok=True);temp=path.with_name(path.name+'.'+secrets.token_hex(6)+'.tmp')
    try:temp.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8');temp.replace(path)
    finally:
        if temp.exists():temp.unlink()


def table(path,rows,fields):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)


def node_for(row):
    m=re.search(r'(?:^|\s)node_id=([^;\s]+)',row.get('notes',''));return m[1] if m else ''


def ordered_graph(graph):
    graph['nodes'].sort(key=lambda n:(n['pixel_x'],n['pixel_y'],n['node_id']))
    graph['point_order']='left_to_right; equal-x vertical samples retain all depths'
    return graph


def section_config(source):
    path=source/'job.json'
    return read_json(path) if path.is_file() else {}


def ranked_points(graph):
    ordered=sorted(graph['nodes'],key=lambda n:(n['pixel_x'],n['pixel_y'],n['node_id']))
    return [dict(point_id=f'P{i:04d}',node_id=n['node_id'],pixel_x=n['pixel_x'],pixel_y=n['pixel_y'])
            for i,n in enumerate(ordered,1)]


def before_review_table(source,raw,reference,horizontal,target):
    """Project original pick locations into a separate download, leaving extraction files intact."""
    with (source/point_table_file(source)).open(encoding='utf-8-sig',newline='') as stream:
        reader=csv.DictReader(stream);fields=reader.fieldnames;by_node={node_for(row):row for row in reader}
    rows=[]
    for pick in ranked_points(raw):
        row=by_node[pick['node_id']]
        row['point_id']=pick['point_id']
        if horizontal and reference and reference['x_km_per_px'] is not None:
            row['chainage_km']=format((pick['pixel_x']-reference['origin_px'][0])*reference['x_km_per_px'],'.9g')
            row['x_type']='chainage_km'
            row['notes']=row['notes'].replace('绘图区边界或横向比例待核对，里程留空。','')+'; horizontal_origin='+horizontal['source']+'; '+horizontal.get('evidence','')
            if horizontal['source']==ROUTE_SCALE and not min(horizontal['endpoint_x_px'])<=pick['pixel_x']<=max(horizontal['endpoint_x_px']):
                row.update(chainage_km='',x_type='unscaled_pending_review');row['notes']+='；此点在测线对应端点以外，里程不作外推。'
        rows.append(row)
    table(target,rows,fields)


def route_points(record):
    if not record:return []
    return record.get('route_points') or [dict(point_role='start',longitude_deg_e=record['longitude_deg_e'],latitude_deg_n=record['latitude_deg_n'])]


def label(point,order):
    return 'S' if point.get('point_role')=='start' else 'E' if point.get('point_role')=='end' else 'T'+str(order)


def route_svg(record,bindings,path):
    route=route_points(record);world=np.array([mercator(*coordinate(p['longitude_deg_e'],p['latitude_deg_n'])) for p in route]);low=world.min(axis=0);span=np.ptp(world,axis=0);scale=min(680/max(span[0],1),310/max(span[1],1));xy=(world-low)*scale;xy[:,0]+=70;xy[:,1]=380-xy[:,1]
    e=lambda value:html.escape(str(value),quote=True)
    title='Published map route - estimated endpoints only' if record.get('coordinate_quality') in (framed_map.QUALITY,printed_grid.QUALITY) else 'Published map route coordinates - approximate graticule interpolation' if record.get('datum')=='published_geographic_graticule' else 'WGS84 route coordinates - schematic, verify against source map'
    height=max(560,460+len(route)*20)
    parts=[f'<svg xmlns="http://www.w3.org/2000/svg" width="900" height="{height}" viewBox="0 0 900 {height}"><rect width="900" height="{height}" fill="#f4f8fa"/><text x="24" y="30" font-family="sans-serif" font-size="19">{title}</text>']
    if len(route)>1:parts.append('<polyline fill="none" stroke="#008b9f" stroke-width="3" points="'+' '.join(f'{p[0]:.2f},{p[1]:.2f}' for p in xy)+'"/>')
    for i,(point,p) in enumerate(zip(route,xy)):
        name=label(point,i);color='#bb238d' if i==0 else '#da8100';bind=bindings.get(i,{})
        parts.append(f'<circle cx="{p[0]:.2f}" cy="{p[1]:.2f}" r="7" fill="{color}" stroke="white" stroke-width="2"/><text x="{p[0]+10:.2f}" y="{p[1]-10:.2f}" font-family="sans-serif" font-size="16">{name}</text>')
        parts.append(f'<text x="24" y="{430+i*19}" font-family="sans-serif" font-size="14">{name}: {point["longitude_deg_e"]:.8f}, {point["latitude_deg_n"]:.8f} — {e(bind.get("point_id") or "unmatched")}</text>')
    parts.append('</svg>');path.write_text(''.join(parts),encoding='utf-8')


def depth_svg(rows,path):
    good=[r for r in rows if r['status']=='converted'];parts=['<svg xmlns="http://www.w3.org/2000/svg" width="900" height="470" viewBox="0 0 900 470"><rect width="900" height="470" fill="white"/><text x="30" y="30" font-family="sans-serif" font-size="18">TWT to depth — interval velocity, 1-D vertical model</text>']
    if good:
        ts=np.array([r['twt_ms'] for r in good]);zs=np.array([r['depth_m'] for r in good]);lo=ts.min();hi=ts.max();a=zs.min();b=zs.max()
        parts.append('<path d="M70 60V400H840" fill="none" stroke="#334d59"/>')
        for r in good:
            x=70+(r['twt_ms']-lo)/max(hi-lo,1e-9)*750;y=70+(r['depth_m']-a)/max(b-a,1e-9)*310;parts.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="2" fill="#008c9e"/>')
        parts.append(f'<text x="70" y="430" font-family="sans-serif">TWT milliseconds: {lo:.6g} to {hi:.6g}</text><text x="70" y="455" font-family="sans-serif">Depth metres, positive down: {a:.6g} to {b:.6g}</text>')
    parts.append('</svg>');path.write_text(''.join(parts),encoding='utf-8')


class PostprocessingService:
    def __init__(self,state):
        self.state=state;self.root=state.data/'postprocessing';self.root.mkdir(exist_ok=True);self.lock=threading.RLock();self.axis_cache={}

    def inputs(self,ident,key):
        if not isinstance(ident,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,150}',ident) or not re.fullmatch(r'root|section_\d{2,4}',key):raise ValueError('任务或剖面编号无效。')
        with self.state.lock:job=self.state.jobs.get(ident)
        if not job or job['status']!='done':raise ValueError('请先完成提取。')
        source=job['out']/('' if key=='root' else key);name=point_table_file(source)
        if not name or not (source/'graph.json').is_file():raise ValueError('本剖面没有有效点表和节点。')
        graph=read_json(source/'graph.json');spec=read_json(source/'point_table_export.json')['spec']
        return job,source,graph,spec

    def basis(self,job,source):
        h=hashlib.sha256(b'point-postprocessing-v1')
        for name in ['graph.json','point_table_export.json','job.json',point_table_file(source)]:
            p=source/name
            if p.is_file():h.update(p.read_bytes())
        h.update(source_hash(job).encode());return h.hexdigest()

    def settings(self,job,source):
        key='root' if source==job['out'] else source.name;p=self.root/job['id']/key/'current.json'
        result=read_json(p) if p.is_file() else {}
        return result if result.get('basis')==self.basis(job,source) else {}

    def geometry_base(self,raw,settings):
        if settings.get('sampling'):
            result=copy.deepcopy(settings['sampling']['graph'])
        else:
            result=copy.deepcopy(raw)
            if settings.get('shared_boundaries'):append_routes(result,settings['shared_boundaries'],manual=True)
        result['nodes'].extend(copy.deepcopy(settings.get('review',{}).get('added_nodes',[])))
        return result

    def retain_point_labels(self,source,graph):
        """Keep existing labels when automatic observations add new nodes."""
        nodes={n['node_id']:n for n in graph['nodes']}
        for choice in self.choices(source,graph):nodes[choice['node_id']].setdefault('export_point_id',choice['point_id'])
        return graph

    def initialize_sampling_for_new_job(self,ident):
        job=self.state.jobs[ident];out=job['out'];sections=sorted(out.glob('section_*/graph.json'))
        if not sections and (out/'graph.json').is_file():sections=[out/'graph.json']
        for path in sections:
            source=path.parent;key='root' if source==out else source.name
            if not point_table_file(source) or self.settings(job,source).get('sampling'):continue
            if len(read_json(path).get('nodes',[]))<2:continue
            self.save('sampling',dict(job_id=ident,section_key=key,confirmed=True,automatic_initialization=True,**SAMPLING_DEFAULTS),return_view=False)

    def effective_graph(self,job,source,graph=None,settings=None,*,include_zero_ends=True):
        settings=self.settings(job,source) if settings is None else settings
        result=self._edited_graph(job,source,graph,settings)
        # Compute after sampling, so an endpoint cannot move the ordinary
        # picks or consume their IDs. A user's geometry always takes priority.
        if not include_zero_ends or settings.get('review') or settings.get('shared_boundaries'):
            return result
        spec_path=source/'point_table_export.json'
        if not spec_path.is_file():return result
        spec=read_json(spec_path).get('spec',{})
        frame=section_config(source).get('frame_px') or spec.get('frame_px')
        step=settings.get('sampling',{}).get('parameters',SAMPLING_DEFAULTS)['horizontal_step_px']
        return zero_depth_ends.complete(source,result,frame,spec,lambda:self.axis(job,source,result,settings),step)

    def _edited_graph(self,job,source,graph,settings):
        """Apply a reviewed geometry revision without mutating extraction output."""
        graph=read_json(source/'graph.json') if graph is None else graph
        settings=self.settings(job,source) if settings is None else settings
        review=settings.get('review')
        shared=settings.get('shared_boundaries')
        sampling=settings.get('sampling')
        if not review and not shared and not sampling:return ordered_graph(assess_review(source,assess_connections(source,complete_exposed(source,graph,source_hash(job)))))
        # Recreate automatic observed additions before applying the saved
        # review. Otherwise editing an added point would drop it on reload.
        result=self.geometry_base(graph,settings)
        if result.get('exposed_basement_audit'):self.retain_point_labels(source,result)
        result=complete_exposed(source,result,source_hash(job))
        if result.get('exposed_basement_audit'):self.retain_point_labels(source,result)
        if not review:return ordered_graph(assess_review(source,assess_connections(source,result,manual_review=bool(sampling))))
        # Assign shared-point labels before filtering so deleting earlier points
        # cannot renumber the surviving rows or reuse an old route-point label.
        if shared and not sampling:
            all_nodes={n['node_id']:n for n in result['nodes']}
            for pick in self.choices(source,result):
                if pick['node_id'].startswith('SH_manual_shared_'):
                    all_nodes[pick['node_id']]['export_point_id']=pick['point_id']
        deleted=set(review.get('deleted_node_ids',[]));result['deleted_node_ids']=sorted(deleted)
        result['nodes']=[n for n in result['nodes'] if n['node_id'] not in deleted]
        active={n['node_id'] for n in result['nodes']}
        def active_links(values):return [e for e in values if e['from_node'] in active and e['to_node'] in active]
        updates={n['node_id']:n for n in review.get('nodes',[])}
        for node in result.get('nodes',[]):
            saved=updates.get(node.get('node_id'))
            if saved:
                for key in ('pixel_x','pixel_y','manual_modified','needs_review','review_reasons'):
                    if key in saved:node[key]=copy.deepcopy(saved[key])
        shared_edges=active_links([e for e in result.get('edges',[]) if e.get('connection_kind')=='shared_boundary_trace'])
        result['edges']=active_links(copy.deepcopy(review.get('edges',result.get('edges',[]))))
        pairs={frozenset((e['from_node'],e['to_node'])) for e in result['edges']}
        result['edges'].extend(e for e in shared_edges if frozenset((e['from_node'],e['to_node'])) not in pairs)
        result['pending']=active_links(copy.deepcopy(review.get('pending',result.get('pending',[]))))
        confirmed={frozenset((e['from_node'],e['to_node'])) for e in result['edges']
                   if e.get('accepted',True) and e.get('status') in ('validated','manual_confirmed')}
        result['display_bridges']=[e for e in active_links(result.get('display_bridges',[]))
                                  if frozenset((e['from_node'],e['to_node'])) not in confirmed]
        if result.get('shared_boundary_summary'):
            result['shared_boundary_summary']['point_count']=sum(n.get('boundary_relation')=='top_bottom_coincident' for n in result['nodes'])
        result['review_status']='user_reviewed_geometry';result['review_evidence']=review.get('evidence','')
        return ordered_graph(assess_review(source,assess_connections(source,result,manual_review=True)))

    def _review(self,payload,source,graph,previous_additions=()):
        nodes=payload.get('nodes');base_ids={n.get('node_id') for n in graph.get('nodes',[])}
        known=base_ids|set(graph.get('deleted_node_ids',[]))
        removed=payload.get('deleted_node_ids',[])
        if not isinstance(removed,list) or len(removed)>len(known) or any(not isinstance(n,str) or n not in known for n in removed) or len(set(removed))!=len(removed):raise ValueError('删除点编号无效、重复或不属于本剖面。')
        added_ids=payload.get('added_node_ids',[])
        if not isinstance(added_ids,list) or any(not isinstance(n,str) or not re.fullmatch(r'MP_[1-9][0-9]{0,8}',n) for n in added_ids):
            raise ValueError('新增点编号无效。')
        added=set(added_ids)
        if len(added)!=len(added_ids) or added&known:
            raise ValueError('新增点编号重复或已保存，请刷新后核对。')
        deleted=set(removed);active=(known-deleted)|added
        if not active<=base_ids|added:raise ValueError('历史删除点不属于当前采样版本；请撤销密度调整后再恢复。')
        if not isinstance(nodes,list) or len(nodes)!=len(active):raise ValueError('须提交全部保留点、新增点和删除编号，请刷新后重试。')
        image=next((source/name for name in ('input.png','source_preview.png') if (source/name).is_file()),None);size=None
        if image:
            with Image.open(image) as im:size=im.size
        if added and not size:raise ValueError('缺少原图，无法核对新增点的位置。')
        additions=list(previous_additions)
        saved=[];seen=set()
        for node in nodes:
            if not isinstance(node,dict):raise ValueError('点数据格式无效。')
            ident=node.get('node_id');x=node.get('pixel_x');y=node.get('pixel_y')
            if not isinstance(ident,str) or ident not in active or ident in seen:raise ValueError('点编号缺失、重复、已删除或不属于本剖面。')
            if isinstance(x,bool) or isinstance(y,bool) or not isinstance(x,(int,float)) or not isinstance(y,(int,float)) or not math.isfinite(x) or not math.isfinite(y):raise ValueError('点坐标必须是有限数字。')
            if x<0 or y<0 or x>10000000 or y>10000000 or size and not (x<size[0] and y<size[1]):raise ValueError('修改后的点超出本剖面图像范围。')
            reasons=node.get('review_reasons',[])
            if not isinstance(reasons,list) or len(reasons)>30 or any(not isinstance(r,str) or len(r)>100 for r in reasons):raise ValueError('待确认原因格式无效。')
            position=dict(node_id=ident,pixel_x=float(x),pixel_y=float(y))
            if ident in added:
                additions.append(dict(position,point_kind=MANUAL_POINT_KIND,manual_modified=True,
                                      export_point_id='m'+ident[len(MANUAL_POINT_PREFIX):].zfill(4)))
            seen.add(ident);saved.append(dict(position,manual_modified=ident.startswith(MANUAL_POINT_PREFIX) or bool(node.get('manual_modified')),needs_review=bool(node.get('needs_review')),review_reasons=reasons))
        if seen!=active:raise ValueError('保存结果缺少未删除点。')
        def links(name,allowed):
            values=payload.get(name);result=[];pairs=set()
            if not isinstance(values,list) or len(values)>max(20,(len(known)+len(added))*4):raise ValueError('连接数量或格式无效。')
            for edge in values:
                a=edge.get('from_node');b=edge.get('to_node');status=edge.get('status')
                pair=tuple(sorted((a,b))) if isinstance(a,str) and isinstance(b,str) else ()
                if a not in active or b not in active or a==b or pair in pairs or status not in allowed:raise ValueError('连接端点、状态或重复关系无效；不能连接已删除点。')
                pairs.add(pair);item=dict(from_node=a,to_node=b,status=status)
                for key in REVIEW_LINK_FIELDS[3:]:
                    value=edge.get(key)
                    if isinstance(value,(str,int,float,bool)) and len(str(value))<=500:item[key]=value
                if name=='edges':item['accepted']=True
                result.append(item)
            return result,pairs
        edges,accepted=links('edges',{'validated','manual_confirmed'})
        pending,pending_pairs=links('pending',{'pending_review','pending_moved','pending_replaced'})
        if accepted&pending_pairs:raise ValueError('同一对点不能同时是已确认和待确认连接。')
        result=dict(nodes=saved,deleted_node_ids=sorted(deleted),edges=edges,pending=pending,evidence=str(payload.get('evidence','')).strip()[:2000],method='user_reviewed_geometry')
        if additions:result['added_nodes']=additions
        return result

    def signature(self,ident):
        h=hashlib.sha256(('postprocessing-v20:survey-route-scale:'+CONVERSION_POLICY+SAMPLING_VERSION+REVIEW_VERSION+CONNECTION_VERSION+ENDPOINT_VERSION+EXPOSED_VERSION).encode())
        h.update(b'default-twt-time-axis-v1')
        h.update(zero_depth_ends.VERSION.encode())
        job=self.state.jobs.get(ident)
        if job and any(selected_line(section_config(path.parent)) for path in sorted(job['out'].glob('section_*/job.json'))):
            h.update(b'liu-fig1-chainage-ranked-points-v1')
        for p in sorted((self.root/ident).glob('*/current.json')):h.update(p.read_bytes())
        return h.hexdigest()

    def axis(self,job,source,graph,settings=None):
        settings=self.settings(job,source) if settings is None else settings
        axis=self._base_axis(job,source,graph,settings)
        if 'panel_origin_px' in settings:
            return dict(axis,panel_origin_px=settings['panel_origin_px'])
        return axis

    def _base_axis(self,job,source,graph,settings):
        config=section_config(source);line=selected_line(config)
        def with_map_scale(axis):
            if not line or axis.get('distance_calibration') or axis.get('type')=='time' and axis.get('axis')=='x':return axis
            spec=read_json(source/'point_table_export.json')['spec']
            original=boundary_reference(source,spec,axis)
            if original and original['x_km_per_px'] is not None:return axis
            calibration=map_calibration(line,spec.get('frame_px'))
            return dict(axis,distance_calibration=calibration) if calibration else axis
        if settings.get('axis'):return with_map_scale(settings['axis'])
        basis=self.basis(job,source)
        if basis in self.axis_cache:return self.axis_cache[basis]
        words=None;prov=config.get('image_provenance',{})
        if prov.get('pdf_page'):
            try:
                pdf=self.state.automatic_navigation.source(job)
                if pdf:words=next((p['words'] for p in self.state.automatic_navigation.document(pdf,source_hash(job)) if p['page']==prov['pdf_page']),None)
            except (ValueError,OSError):pass
        result=with_map_scale(detect(source,graph,words));self.axis_cache[basis]=result;return result

    def conversion_fingerprint(self,job,source,graph,axis,config):
        data=dict(policy=CONVERSION_POLICY,coordinate_reference='panel_boundaries',source_basis=self.basis(job,source),axis=axis,
                  nodes=sorted([[node['node_id'],float(node['pixel_x']),float(node['pixel_y'])] for node in graph['nodes']]),
                  parameters={key:config.get(key) for key in ('curve_csv','velocity_kind','reference_depth_m','time_datum_s','top_twt_s')})
        return hashlib.sha256(json.dumps(data,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode('utf-8')).hexdigest()

    def conversion_state(self,job,source,graph,axis,settings):
        config=settings.get('time_depth')
        if not config:return dict(status='not_configured',conversion_confirmed=False,requires_confirmation=False,has_saved_velocity=False,reason='velocity_not_saved')
        proof=config.get('confirmation',{})
        explicit=config.get('conversion_confirmed') is True and proof.get('policy')==CONVERSION_POLICY
        matched=explicit and proof.get('fingerprint')==self.conversion_fingerprint(job,source,graph,axis,config)
        ready=job.get('status')=='done' and is_twt_axis(axis) and axis.get('calibrated') is True
        confirmed=bool(matched and ready)
        reason='explicit_confirmation_valid' if confirmed else 'inputs_changed' if explicit else 'explicit_confirmation_required'
        if not ready:reason='extraction_or_time_axis_not_ready'
        return dict(status='confirmed' if confirmed else 'awaiting_confirmation',conversion_confirmed=confirmed,
                    requires_confirmation=not confirmed,has_saved_velocity=bool(config.get('curve_csv')),reason=reason,
                    confirmed_at=proof.get('confirmed_at') if confirmed else None)

    def direct_depth_nodes(self,source,graph,spec,axis):
        boundary=boundary_reference(source,spec,axis)
        if boundary:return {n['node_id'] for n in graph['nodes']} if boundary['depth_km_per_px'] else set()
        if origin_review(source)[1]:return set()
        if spec.get('depth_method')=='direct_depth' and spec.get('depth_km_per_px') is not None and spec.get('depth_zero_px') is not None:
            return {node['node_id'] for node in graph['nodes']}
        original=read_json(source/'graph.json');original={node['node_id']:node for node in original['nodes']}
        with (source/point_table_file(source)).open(encoding='utf-8-sig',newline='') as stream:
            direct={node_for(row) for row in csv.DictReader(stream) if row.get('depth_method')=='direct_depth' and finite_depth(row)}
        return {node['node_id'] for node in graph['nodes'] if node['node_id'] in direct and node['node_id'] in original
                and all(node['pixel_'+axis_name]==original[node['node_id']]['pixel_'+axis_name] for axis_name in ('x','y'))}

    def record(self,job,source,spec):
        section='' if source==job['out'] else source.name
        r=matched_record(self.state.navigation.store.listing(limit=None),job['id'],spec.get('identity',{}),section,source_hash(job),source)
        p=source/'navigation_analysis.json';analysis=read_json(p) if p.is_file() else {}
        if not analysis_allows(r,analysis):return None
        return r

    def choices(self,source,graph):
        if selected_line(section_config(source)):return ranked_points(graph)
        return self.legacy_choices(source,graph)

    def legacy_choices(self,source,graph):
        nodes={n['node_id']:n for n in graph['nodes']};result=[];reserved=set()
        with (source/point_table_file(source)).open(encoding='utf-8-sig',newline='') as f:
            for row in csv.DictReader(f):
                reserved.add(row['point_id'])
                ident=node_for(row)
                if ident in nodes:result.append(dict(point_id=row['point_id'],node_id=ident,pixel_x=nodes[ident]['pixel_x'],pixel_y=nodes[ident]['pixel_y']))
        used={p['node_id'] for p in result};pids=reserved|{p['point_id'] for p in result}|{n['export_point_id'] for n in graph['nodes'] if n.get('export_point_id')};index=len(result)+1
        for node in graph['nodes']:
            if node['node_id'] in used or not node['node_id'].startswith(('SH_manual_shared_','RS_',EXPOSED_PREFIX,MANUAL_POINT_PREFIX,zero_depth_ends.PREFIX)):continue
            pid=node.get('export_point_id')
            if not pid:
                while f'p{index:04d}' in pids:index+=1
                pid=f'p{index:04d}';index+=1
            pids.add(pid)
            result.append(dict(point_id=pid,node_id=node['node_id'],pixel_x=node['pixel_x'],pixel_y=node['pixel_y']))
        result.sort(key=lambda p:(p['pixel_x'],p['pixel_y'],p['node_id']))
        return result

    def public(self,ident,key,*,include_editor=False):
        job,source,raw,spec=self.inputs(ident,key);settings=self.settings(job,source);graph=self.effective_graph(job,source,raw,settings);record=self.record(job,source,spec);axis=self.axis(job,source,graph,settings)
        binding=self.endpoint_binding(job,source,record,settings,graph)
        summary,markers=self.navigation_state(job,source,record,settings,graph)
        conversion=self.conversion_state(job,source,graph,axis,settings)
        axis,reference=horizontal_reference(source,spec,axis,record,summary,markers)
        if reference:axis=dict(axis,panel_origin_px=reference['origin_px'],coordinate_reference='panel_boundaries',x_km_per_px=reference['x_km_per_px'],depth_km_per_px=reference['depth_km_per_px'])
        if selected_line(section_config(source)):axis=dict(axis,point_numbering='left_to_right_P')
        view=dict(job_id=ident,section_key=key,geometry_fingerprint=section_fingerprint(source),axis_info=axis,choices=self.choices(source,graph),route_points=route_points(record),record_id=record['record_id'] if record else None,navigation_binding=binding,point_navigation_summary=summary,route_markers=markers,reusable_routes=self.state.navigation.reusable_routes(job,source,spec),reference_page=record.get('reference_page') if record else None,coordinate_quality=record.get('coordinate_quality') if record else None,estimated_registration_error_m=record.get('estimated_registration_error_m') if record else None,review_saved=bool(settings.get('review')),review_confidence_summary=graph.get('review_confidence_summary'),shared_boundaries=settings.get('shared_boundaries',[]),shared_boundary_summary=graph.get('shared_boundary_summary'),sampling=settings.get('sampling',{}).get('parameters',SAMPLING_DEFAULTS),sampling_summary=graph.get('sampling_summary'),sampling_undo_available='sampling_undo' in settings,time_depth_settings={k:v for k,v in settings.get('time_depth',{}).items() if k!='curve_csv'},time_depth_curve_csv=settings.get('time_depth',{}).get('curve_csv',''),time_depth_status=conversion)
        if graph.get('zero_depth_ends'):view['zero_depth_ends']=graph['zero_depth_ends']
        if include_editor:
            view['editor_graph']=editor_geometry(graph)
        return view

    def endpoint_binding(self,job,source,record,settings,graph):
        saved=settings.get('navigation',{})
        if record and saved.get('assignments'):
            if selected_line(section_config(source)):
                current={p['node_id']:p for p in ranked_points(graph)}
                saved=dict(saved,assignments=[dict(a,**current[a['node_id']]) for a in saved['assignments'] if a.get('node_id') in current])
            if saved.get('record_id')==record['record_id']:return saved
            if saved.get('record_id') and saved['record_id'] in [record.get('supersedes_record_id'),*record.get('supersedes_record_ids',[])]:
                return dict(saved,record_id=record['record_id'],binding_reused_from_record_id=saved['record_id'])
        result=automatic_endpoint_binding(self.choices(source,graph),record,section_config(source).get('frame_px'))
        key='root' if source==job['out'] else source.name;path=self.root/job['id']/key/'current.json'
        stale=not settings and path.is_file() and read_json(path).get('basis')!=self.basis(job,source)
        added_geometry=any(n.get('point_kind')==MANUAL_POINT_KIND for n in graph.get('nodes',[]))
        if stale or added_geometry or settings.get('review') and (graph.get('deleted_node_ids') or any(n.get('manual_modified') for n in graph.get('nodes',[]))):
            result.update(assignments=[],source_validated=False,status='geometry_changed')
            for p in result['endpoints']:p.update(longitude_deg_e=None,latitude_deg_n=None,status='geometry_changed')
        return result

    def navigation_state(self,job,source,record,settings=None,graph=None):
        settings=self.settings(job,source) if settings is None else settings
        graph=self.effective_graph(job,source,settings=settings) if graph is None else graph
        route=route_points(record);binding=self.endpoint_binding(job,source,record,settings,graph);markers=[]
        choices={p['point_id']:p for p in self.choices(source,graph)} if graph.get('nodes') else {}
        if record and binding.get('record_id')==record['record_id']:
            for assignment in binding.get('assignments',[]):
                order=assignment['route_order'];pick=choices.get(assignment['point_id'])
                if pick and pick['node_id']==assignment['node_id'] and 0<=order<len(route):
                    point=route[order];markers.append(dict(pick,route_order=order,label=label(point,order),point_role=point['point_role'],longitude_deg_e=point['longitude_deg_e'],latitude_deg_n=point['latitude_deg_n'],binding_method=binding.get('method','user_reviewed_route_vertex_binding')))
        has_start=bool(route) and route[0].get('point_role')=='start';has_end=bool(route) and route[-1].get('point_role')=='end'
        reviewed=bool(record and (user_reviewed(record) or binding.get('coordinates_reviewed')))
        validated=reviewed or binding.get('source_validated',False)
        bound_complete=has_start and has_end and len(markers)==len(route) and validated
        approximate=bool(record and record.get('coordinate_quality') in (REGIONAL_QUALITY,framed_map.QUALITY,printed_grid.QUALITY))
        complete=bound_complete and not approximate
        status='approximate' if bound_complete and approximate else 'complete' if complete else 'route_missing' if not route else 'endpoint_missing' if not (has_start and has_end) else 'binding_pending'
        return dict(route_vertex_count=len(route),bound_vertex_count=len(markers),unmatched_vertex_count=len(route)-len(markers),has_start=has_start,has_end=has_end,coordinates_reviewed=reviewed,coordinates_validated=bool(validated and not approximate),binding_coordinates_reviewed=binding.get('coordinates_reviewed') is True,approximate=approximate,binding_method=binding.get('method'),complete=complete,status=status,interpolated_point_count=0,coordinate_quality=record.get('coordinate_quality') if record else None),sorted(markers,key=lambda p:p['route_order'])

    def save(self,kind,payload,*,return_view=True):
        with self.lock:
            ident=payload.get('job_id');key=payload.get('section_key');job,source,raw,spec=self.inputs(ident,key);current=self.settings(job,source)
            graph=self.effective_graph(job,source,raw,current,include_zero_ends=kind not in ('sampling','shared-boundary'))
            if payload.get('confirmed') is not True:raise ValueError('请先核对并确认本剖面的设置。')
            if kind in ('origin','axis') and 'expected_origin_px' in payload:
                reference=boundary_reference(source,spec,self.axis(job,source,graph,current)) or {}
                if payload['expected_origin_px']!=reference.get('origin_px'):
                    raise ValueError('原点已在其他页面更改，请刷新后重新核对。')
            if kind=='review':
                full=self.geometry_base(raw,current)
                previous=list(current.get('review',{}).get('added_nodes',[]))
                if graph.get('zero_depth_ends'):
                    derived=[n for n in graph['nodes'] if n['node_id'].startswith(zero_depth_ends.PREFIX)]
                    full['nodes'].extend(derived)
                    previous.extend(derived)
                current['review']=self._review(payload,source,full,previous)
                before={n['node_id']:(n['pixel_x'],n['pixel_y']) for n in graph['nodes']}
                after={n['node_id']:(n['pixel_x'],n['pixel_y']) for n in current['review']['nodes']}
                if before!=after:current.pop('navigation',None)
            elif kind=='sampling':
                params=sampling_parameters(payload)
                working=copy.deepcopy(graph);labels={p['node_id']:p['point_id'] for p in self.choices(source,graph)}
                for node in working['nodes']:
                    if node['node_id'] in labels:node['export_point_id']=labels[node['node_id']]
                protected=[a['node_id'] for a in current.get('navigation',{}).get('assignments',[])]
                sampled=resample(working,params,protected,RasterEvidence.load(source,working))
                current['sampling_undo']={k:copy.deepcopy(current[k]) for k in ('sampling','review','navigation','shared_boundaries') if k in current}
                current['sampling']=dict(parameters=params,graph=sampled,automatic_initialization=payload.get('automatic_initialization') is True);current.pop('review',None)
            elif kind=='sampling-undo':
                previous=current.pop('sampling_undo',None)
                if previous is None:raise ValueError('没有可撤销的密度调整。')
                for k in ('sampling','review','navigation','shared_boundaries'):current.pop(k,None)
                current.update(previous)
            elif kind=='shared-boundary':
                image=next((source/name for name in ('input.png','source_preview.png') if (source/name).is_file()),None)
                if image is None:raise ValueError('缺少原图，不能保存重合段。')
                with Image.open(image) as im:size=im.size
                routes=reviewed_shared(payload,size)
                if current.get('sampling'):
                    working=copy.deepcopy(graph);removed={n['node_id'] for n in working['nodes'] if n['node_id'].startswith('SH_manual_shared_') or any(p.startswith('SH_manual_shared_') for p in n.get('sampling_parents',[]))}
                    manual={n['node_id'] for n in working['nodes'] if n.get('boundary_relation_source')=='user_reviewed_shared_boundary'}
                    working['nodes']=[n for n in working['nodes'] if n['node_id'] not in removed]
                    for n in working['nodes']:
                        if n['node_id'] in manual:
                            for k in ('boundary_relation','boundary_evidence','boundary_relation_source'):n.pop(k,None)
                    for group in ('edges','pending','display_bridges'):
                        working[group]=[e for e in working.get(group,[]) if e['from_node'] not in removed and e['to_node'] not in removed and not (e.get('connection_kind')=='shared_boundary_trace' and (e['from_node'] in manual or e['to_node'] in manual))]
                    working['shared_boundary_routes']=[r for r in working.get('shared_boundary_routes',[]) if r.get('method')!='user_reviewed_shared_boundary']
                    working['deleted_node_ids']=[n for n in working.get('deleted_node_ids',[]) if n not in removed and not n.startswith('SH_manual_shared_')]
                    append_routes(working,routes,manual=True)
                    if working.get('sampling_summary'):working['sampling_summary'].update(output_point_count=len(working['nodes']),manual_shared_boundary_modified=True)
                    current['sampling']['graph']=working;current.pop('review',None)
                # Existing ordinary-node corrections survive a replacement;
                # removed/retraced shared IDs and their links must not survive.
                allowed={n['node_id'] for n in append_routes(copy.deepcopy(raw),routes,manual=True)['nodes']}
                if current.get('review'):
                    review=current['review'];allowed.update(n['node_id'] for n in review.get('added_nodes',[]))
                    review['nodes']=[n for n in review['nodes'] if n['node_id'] in allowed and not n['node_id'].startswith('SH_manual_shared_')]
                    review['deleted_node_ids']=[n for n in review.get('deleted_node_ids',[]) if n in allowed and not n.startswith('SH_manual_shared_')]
                    for group in ('edges','pending'):review[group]=[e for e in review[group] if e['from_node'] in allowed and e['to_node'] in allowed and e.get('connection_kind')!='shared_boundary_trace' and not any(e[k].startswith('SH_manual_shared_') for k in ('from_node','to_node'))]
                current['shared_boundaries']=routes;current.pop('navigation',None)
            elif kind=='origin':
                current['panel_origin_px']=validate_panel_origin(source,payload.get('panel_origin_px'),require_image=True)
            elif kind=='axis':
                category=payload.get('type')
                if category not in ('time','distance','unknown'):raise ValueError('轴类型无效。')
                value=dict(type=category,source='user_reviewed_axis')
                origin=payload.get('panel_origin_px',current.get('axis',{}).get('panel_origin_px'))
                if origin is not None:
                    value['panel_origin_px']=validate_panel_origin(source,origin)
                    if 'panel_origin_px' in payload and 'panel_origin_px' in current:
                        current['panel_origin_px']=origin
                if category=='time':
                    axis=payload.get('axis');unit=payload.get('unit')
                    if axis not in ('x','y') or unit not in ('s','ms'):raise ValueError('请选择时间轴方向和秒/毫秒单位。')
                    travel_time_kind=payload.get('travel_time_kind') or self.axis(job,source,graph,current).get('travel_time_kind','twt')
                    if travel_time_kind not in ('twt','owt'):raise ValueError('请选择单程或双程走时。')
                    ticks,fit,error=parse_ticks(payload.get('ticks_px'));value.update(axis=axis,unit=unit,ticks_px=ticks,linear_fit=fit,fit_max_error=error,calibrated=True,travel_time_kind=travel_time_kind)
                if category=='distance' and payload.get('depth_ticks_px'):
                    value['depth_calibration']=reviewed_depth(payload,source)
                elif category=='distance':
                    detected=detect(source,graph)
                    if detected.get('type')=='distance' and detected.get('depth_calibration'):value['depth_calibration']=detected['depth_calibration']
                if payload.get('distance_ticks_px'):
                    if category=='time' and value['axis']=='x':raise ValueError('横轴已确认为TWT，请把距离刻度留空。')
                    value['distance_calibration']=reviewed_distance(payload,source)
                elif 'distance_ticks_px' not in payload and not (category=='time' and value['axis']=='x'):
                    previous=current.get('axis',{}).get('distance_calibration')
                    if previous:value['distance_calibration']=previous
                current['axis']=value
            elif kind=='navigation':
                record=self.record(job,source,spec)
                if not record:raise ValueError('尚无已查证的测线路线坐标，请保留未对应。')
                if payload.get('record_id') and payload['record_id']!=record['record_id']:raise ValueError('测线路线已更新，请刷新后重新对应。')
                choices={p['point_id']:p for p in self.choices(source,graph)};route=route_points(record);assigned=payload.get('assignments');used=set();items=[]
                if selected_line(section_config(source)) and isinstance(assigned,list) and any(str(a.get('point_id','')).startswith('p') for a in assigned):
                    by_node={p['node_id']:p for p in choices.values()}
                    for old in self.legacy_choices(source,graph):
                        if old['point_id'].startswith('p') and old['node_id'] in by_node:
                            choices[old['point_id']]=by_node[old['node_id']]
                if not isinstance(assigned,list) or len(assigned)>len(route):raise ValueError('路线对应关系无效。')
                orders=set()
                for item in assigned:
                    order=item.get('route_order');pid=item.get('point_id');pick=choices.get(pid)
                    if type(order)!=int or not 0<=order<len(route) or order in orders or not pick or pick['node_id'] in used:raise ValueError('路线序号或对应点无效、重复；请按位置图和剖面核对。')
                    coordinate(route[order]['longitude_deg_e'],route[order]['latitude_deg_n']);orders.add(order);used.add(pick['node_id']);items.append(dict(pick,route_order=order))
                if payload.get('require_complete'):
                    if not route or route[0].get('point_role')!='start' or route[-1].get('point_role')!='end':raise ValueError('测线路线缺少起点或终点，请先在海图定位中补齐。')
                    if len(orders)!=len(route):raise ValueError('请为起点、终点及每个拐点选择对应的剖面点；无法对应时需补充裁图或导航依据。')
                    if payload.get('coordinates_reviewed') is not True:raise ValueError('请先核对海图坐标和剖面点的对应关系。')
                current['navigation']=dict(record_id=record['record_id'],assignments=items,coordinates_reviewed=payload.get('coordinates_reviewed') is True,method='user_reviewed_route_vertex_binding',evidence=str(payload.get('evidence','')).strip()[:2000])
            elif kind=='time-depth':
                axis=self.axis(job,source,graph,current)
                explicit=payload.get('conversion_confirmed',False)
                if not isinstance(explicit,bool):raise ValueError('时深计算确认必须是明确的布尔值。')
                if axis.get('travel_time_kind')=='owt':
                    raise ValueError('原轴为单程走时，不能使用双程走时换算。')
                if explicit and (not is_twt_axis(axis) or not axis.get('calibrated')):raise ValueError('仅提取完成且已标定的TWT时间型剖面可以在明确确认后进行时深转换。')
                reference=number(payload.get('reference_depth_m',0),'参考深度');datum=number(payload.get('time_datum_s',0),'TWT基准秒')
                curve=VelocityCurve(payload.get('curve_csv'),payload.get('velocity_kind','interval'),reference)
                config=dict(curve_csv=curve.original_text,velocity_kind='interval',reference_depth_m=reference,time_datum_s=datum,curve_name=Path(str(payload.get('curve_name','velocity.csv')).replace('\\','/')).name[:120],curve_sha256=curve.sha256,conversion_confirmed=explicit)
                if payload.get('top_twt_s') is not None:config['top_twt_s']=number(payload['top_twt_s'],'上边界双程走时（秒）')
                if explicit:
                    direct=self.direct_depth_nodes(source,graph,spec,axis)
                    candidates=[node for node in graph['nodes'] if node['node_id'] not in direct]
                    if not candidates:raise ValueError('本剖面各点已有可靠的原文直接深度，无需时深转换。')
                    boundary=boundary_reference(source,spec,axis)
                    if converted_boundary_depth(curve,axis,boundary,config) is None:
                        raise ValueError('换算深度需确定绘图区上边界对应的双程走时，并使声速曲线覆盖该走时。')
                    eligible=[curve.depth((axis['linear_fit'][0]*node['pixel_'+axis['axis']]+axis['linear_fit'][1])/(1000 if axis['unit']=='ms' else 1)-datum) for node in candidates]
                    if not any(value is not None for value in eligible):raise ValueError('声速曲线的时间范围没有覆盖任何已提取点，未保存转换。')
                    config['confirmation']=dict(policy=CONVERSION_POLICY,source_basis=self.basis(job,source),fingerprint=self.conversion_fingerprint(job,source,graph,axis,config),confirmed_at=datetime.now(timezone.utc).isoformat())
                current['time_depth']=config
            else:raise ValueError('后处理功能不存在。')
            current.update(basis=self.basis(job,source),revision=secrets.token_hex(12));folder=self.root/ident/key;write_json(folder/('revision_'+current['revision']+'.json'),current);write_json(folder/'current.json',current)
            if return_view:
                return self.public(ident,key)

    def transform(self,job,source,record,rows,columns,target):
        raw=read_json(source/'graph.json') if (source/'graph.json').is_file() else {'nodes':[]};settings=self.settings(job,source);graph=self.effective_graph(job,source,raw,settings);axis=self.axis(job,source,graph,settings);nodes={n['node_id']:n for n in graph.get('nodes',[])};files=[];meta=dict(axis_info=axis,geometry_review_saved=bool(settings.get('review')),sampling_applied=bool(settings.get('sampling')),shared_boundary_summary=graph.get('shared_boundary_summary'))
        spec=read_json(source/'point_table_export.json').get('spec',{}) if (source/'point_table_export.json').is_file() else {}
        conversion=self.conversion_state(job,source,graph,axis,settings)
        navigation,markers=self.navigation_state(job,source,record,settings,graph)
        axis,reference=horizontal_reference(source,spec,axis,record,navigation,markers)
        missing_x_origin,bad_depth_origin=origin_review(source)
        if missing_x_origin:spec.update(x_type='unscaled_pending_review',x_km_per_px=None,x_left_px=None)
        if bad_depth_origin:spec.update(depth_zero_px=None,depth_km_per_px=None,depth_method='')
        if reference:
            origin=reference['origin_px']
            spec.update(x_left_px=origin[0] if origin else None,depth_zero_px=origin[1] if origin else None,
                        x_km_per_px=reference['x_km_per_px'],depth_km_per_px=reference['depth_km_per_px'],
                        x_type='chainage_km' if reference['x_km_per_px'] else 'unscaled_pending_review')
            meta['axis_info']=dict(axis,panel_origin_px=origin,coordinate_reference='panel_boundaries',
                                   x_km_per_px=reference['x_km_per_px'],depth_km_per_px=reference['depth_km_per_px'])
        horizontal=axis.get('distance_calibration')
        ranked=bool(selected_line(section_config(source)))
        if ranked:
            before_review_table(source,raw,reference,horizontal,target/'points_before_review.csv')
            files.append('points_before_review.csv')
        deleted=set(graph.get('deleted_node_ids',[]))
        suppressed=set(graph.get('sampling_suppressed_node_ids',[]));rows=[row for row in rows if node_for(row) not in deleted|suppressed]
        existing={node_for(row) for row in rows};choices={p['node_id']:p for p in self.choices(source,graph)}
        for node in graph.get('nodes',[]):
            if node['node_id'] in existing or not node['node_id'].startswith(('SH_manual_shared_','RS_',EXPOSED_PREFIX,MANUAL_POINT_PREFIX,zero_depth_ends.PREFIX)):continue
            row={key:'' for key in columns};row.update(spec.get('identity',{}));row.update(point_id=choices[node['node_id']]['point_id'],
                x_type=spec.get('x_type','unscaled_pending_review'),notes='node_id='+node['node_id']+'; geometry_source='+('directional_sampling' if node['node_id'].startswith('RS_') else 'observed_exposed_basement' if node['node_id'].startswith(EXPOSED_PREFIX) else 'user_reviewed_shared_boundary'))
            if node.get('point_kind')==MANUAL_POINT_KIND:
                row['notes']='node_id='+node['node_id']+'; point_origin=manual_addition'
            elif node.get('point_kind')==zero_depth_ends.KIND:
                row['notes']='node_id='+node['node_id']+'; point_origin=observed_zero_depth; edge='+node['node_id'].split('_')[1]
            if spec.get('x_km_per_px') is not None and spec.get('x_left_px') is not None:row['chainage_km']=(node['pixel_x']-spec['x_left_px'])*spec['x_km_per_px']
            if spec.get('depth_km_per_px') is not None and spec.get('depth_zero_px') is not None:
                row['depth_km']=(node['pixel_y']-spec['depth_zero_px'])*spec['depth_km_per_px'];row['depth_method']=spec.get('depth_method') or 'direct_depth'
            # Use the resolved identity of the final table, when available.
            if rows:
                for key in ('paper_id','figure_id','profile_id','source_type','source_stage','horizon_name','horizon_type'):row[key]=rows[0].get(key,row.get(key,''))
            rows.append(row)
        rows.sort(key=lambda r:(nodes.get(node_for(r),{}).get('pixel_x',float('inf')),nodes.get(node_for(r),{}).get('pixel_y',float('inf')),node_for(r)))
        if ranked:
            for row in rows:
                pick=choices.get(node_for(row))
                if pick:row['point_id']=pick['point_id']
        matched={p['node_id']:p for p in markers}
        route=route_points(record);nav_audit=[];converted=[];curve=None
        meta['time_depth_status']=conversion
        boundary_depth=None
        if conversion['conversion_confirmed']:
            config=settings['time_depth'];curve=VelocityCurve(config['curve_csv'],'interval',config['reference_depth_m'])
            boundary_depth=converted_boundary_depth(curve,axis,reference,config)
        out_columns=list(columns)
        depth_axis=axis.get('depth_calibration') if axis.get('type')=='distance' else None
        if bad_depth_origin and (depth_axis or {}).get('source')!='user_reviewed_depth_ticks':depth_axis=None
        raw_nodes={node['node_id']:node for node in raw.get('nodes',[])}
        for row in rows:
            if missing_x_origin and not reference:
                row['chainage_km']='';row['x_type']='unscaled_pending_review'
                if not horizontal:row['notes']+='; horizontal_origin=awaiting_source_axis_review'
            if bad_depth_origin and not reference:
                row['depth_km']='';row['depth_method']=''
                if not depth_axis:row['notes']+='; depth_origin=awaiting_source_axis_review'
            # The final table annotates route vertices only. Existing dense
            # point-navigation values in the source must not leak into other rows.
            row['longitude_deg_e']='';row['latitude_deg_n']='';row['navigation_method']='not_georeferenced'
            if axis.get('type')=='time' and axis.get('axis')=='x':
                row['notes']+='; original_horizontal_field=chainage_km; original_horizontal_value='+str(row.get('chainage_km',''))
                row['chainage_km']='';row['x_type']='unscaled_pending_review'
            ident=node_for(row);node=nodes.get(ident);assignment=matched.get(ident)
            if node and 'position_status' in node:row['notes']=annotate_notes(row['notes'],node,graph.get('review_reason_labels'))
            if node and node.get('boundary_relation') and 'boundary_relation=top_bottom_coincident' not in row['notes']:row['notes']+=shared_note(node)
            if node and (settings.get('review') or settings.get('sampling') or graph.get('exposed_basement_audit')):
                xfield=spec.get('x_type')
                if xfield:
                    scale=spec.get('x_km_per_px')
                    x_origin=spec.get('x_left_px')
                    if not (axis.get('type')=='time' and axis.get('axis')=='x'):
                        row['chainage_km']=(format((node['pixel_x']-x_origin)*scale,'.9g') if scale is not None and x_origin is not None else '')
                if spec.get('depth_km_per_px') is not None and spec.get('depth_zero_px') is not None:
                    z=(node['pixel_y']-float(spec['depth_zero_px']))*float(spec['depth_km_per_px']);row['depth_km']=format(0. if abs(z)<1e-12 else z,'.9g');row['depth_method']=spec.get('depth_method') or 'direct_depth'
                row['notes']+='; geometry_source='+('user_reviewed' if settings.get('review') else 'directional_sampling')+'; reviewed_pixel=('+format(node['pixel_x'],'.9g')+','+format(node['pixel_y'],'.9g')+')'
            if node and node.get('sampling_origin'):row['notes']+='; sampling_origin='+node['sampling_origin']+'; sampling_parents='+'|'.join(node.get('sampling_parents',[]))
            if horizontal and node and not (axis.get('type')=='time' and axis.get('axis')=='x'):
                slope,intercept=horizontal['linear_fit_km'];distance=slope*node['pixel_x']+intercept
                row['chainage_km']=format(0. if abs(distance)<1e-12 else distance,'.9g');row['x_type']='chainage_km'
                row['notes']+='; horizontal_origin='+horizontal.get('source','user_reviewed_distance_ticks')
                if horizontal.get('source') in (MAP_CHAINAGE,ROUTE_SCALE):
                    row['notes']=row['notes'].replace('绘图区边界或横向比例待核对，里程留空。','')+'; '+horizontal['evidence']
            if depth_axis and node:
                slope,intercept=depth_axis['linear_fit_km'];z=slope*node['pixel_y']+intercept
                row['notes']+='; original_depth_km='+str(row.get('depth_km',''))+'; depth_axis_source='+depth_axis.get('source','user_reviewed_depth_ticks')+'; original_depth_unit='+depth_axis['unit']
                row['depth_km']=format(0. if abs(z)<1e-12 else z,'.9g');row['depth_method']='direct_depth'
            if reference:
                xscale=reference['x_km_per_px'];zscale=reference['depth_km_per_px']
                has_distance=node is not None and xscale is not None and not (axis.get('type')=='time' and axis.get('axis')=='x')
                has_depth=node is not None and zscale is not None
                row['chainage_km']=format((node['pixel_x']-origin[0])*xscale,'.9g') if has_distance else ''
                row['x_type']='chainage_km' if has_distance else 'unscaled_pending_review'
                row['depth_km']=format((node['pixel_y']-origin[1])*zscale,'.9g') if has_depth else ''
                row['depth_method']='direct_depth' if has_depth else ''
                if spec.get('coordinate_reference')!='panel_boundaries':
                    row['notes']='历史提取记录：'+row['notes']
                row['notes']+='；本次点表以绘图区左上角起算，里程向右增大，深度向下增大。 coordinate_reference=panel_boundaries; panel_origin_px='+str(origin)
            if node and horizontal and horizontal.get('source')==ROUTE_SCALE:
                low,high=sorted(horizontal['endpoint_x_px'])
                if not low<=node['pixel_x']<=high:
                    row.update(chainage_km='',x_type='unscaled_pending_review')
                    row['notes']+='；此点在测线对应端点以外，里程不作外推。'
            if node and row.get('depth_method')=='direct_depth' and finite_depth(row) and not depth_axis:
                source_node=raw_nodes.get(ident)
                moved=source_node and any(node['pixel_'+axis_name]!=source_node['pixel_'+axis_name] for axis_name in ('x','y'))
                if moved and (spec.get('depth_km_per_px') is None or spec.get('depth_zero_px') is None):
                    row['notes']+='; direct_depth_status=geometry_changed_requires_depth_calibration';row['depth_km']='';row['depth_method']=''
            if assignment and route[assignment['route_order']].get('point_role') in ('start','turn','end'):
                point=route[assignment['route_order']];row['longitude_deg_e']=format(point['longitude_deg_e'],'.8f');row['latitude_deg_n']=format(point['latitude_deg_n'],'.8f');row['navigation_method']=record.get('navigation_method','chart_direct_measurement') if record.get('review_status')=='user_reviewed_chart_measurement' else 'published_line_map'
                if record.get('coordinate_quality') in (framed_map.QUALITY,printed_grid.QUALITY):
                    row['longitude_deg_e']=format(point['longitude_deg_e'],'.3f')
                    row['latitude_deg_n']=format(point['latitude_deg_n'],'.3f')
                    row['notes']=row['notes'].replace('无可靠导航或测线配准依据，经纬度留空。','')
                    row['notes']+='; coordinate_status=approximate; 图框配准端点估值，非实测航迹，待核实。'
                if record.get('coordinate_quality')==REGIONAL_QUALITY:
                    row['longitude_deg_e']=format(point['longitude_deg_e'],'.3f');row['latitude_deg_n']=format(point['latitude_deg_n'],'.3f');row['navigation_method']=REGIONAL_METHOD
                    row['notes']=row['notes'].replace('无可靠导航或测线配准依据，经纬度留空。','区域示意图估算定位，非原始航迹坐标。')
                    row['notes']+='; coordinate_status=approximate; uncertainty_kind=conservative_allowance_not_confidence_interval; profile_extent_correspondence=schematic'
                row['notes']+='; route_point_role='+point['point_role']+'; route_point_order='+str(assignment['route_order'])+'; route_node_binding='+('automatic_profile_extrema' if assignment.get('binding_method')==ENDPOINT_METHOD else 'user_reviewed')+'; route_record_id='+record['record_id']
                row['notes']+='; final_navigation_status=bound_route_vertex; route_coordinate_source='+record.get('navigation_method','')+'; coordinate_quality='+str(record.get('coordinate_quality') or record.get('review_status',''))+'; estimated_registration_error_m='+str(record.get('estimated_registration_error_m',''))
            # A verified zero-line pick reads zero directly, even before a
            # velocity model is imported. Never zero a moved or unknown pick.
            zero_pick=bool(node and node.get('point_kind')==zero_depth_ends.KIND
                and not node.get('manual_modified') and reference and reference.get('origin_px')
                and node['pixel_y']==reference['origin_px'][1]
                and zero_depth_ends.zero_at_top(axis,spec,reference['frame_px']))
            if zero_pick:
                row.update(depth_km='0',depth_method='direct_depth')
            if axis.get('travel_time_kind')=='owt':
                row['twt_ms']=''
                if row.get('depth_method')=='TWT_converted':
                    row.update(depth_km='',depth_method='')
                if axis.get('calibrated') and node:
                    original=axis['linear_fit'][0]*node['pixel_'+axis['axis']]+axis['linear_fit'][1]
                    row['notes']+='; original_travel_time='+format(original,'.9g')+'; original_time_unit='+axis['unit']+'; travel_time_kind=owt'
            if is_twt_axis(axis) and axis.get('calibrated') and node:
                raw=axis['linear_fit'][0]*node['pixel_'+axis['axis']]+axis['linear_fit'][1];t=raw/(1000 if axis['unit']=='ms' else 1)
                if zero_pick or abs(t)<1e-12:t=0.;raw=0.
                milliseconds=t*1000
                row['twt_ms']=format(milliseconds,'.9g')
                direct=row.get('depth_method')=='direct_depth' and finite_depth(row)
                row['notes']+='; original_depth_km='+str(row.get('depth_km',''))
                if not direct:row['depth_km']='';row['depth_method']=''
                row['notes']+='; original_twt='+format(raw,'.9g')+'; original_time_unit='+axis['unit']+'; twt_ms='+format(milliseconds,'.9g')+'; time_axis='+axis['axis']
                if axis.get('travel_time_assumed'):
                    row['notes']+='; travel_time_assumption=default_twt'
                z=float(row['depth_km'])*1000 if direct else curve.depth(t-settings['time_depth']['time_datum_s']) if curve else None
                if z is not None and not direct:z=z-boundary_depth if boundary_depth is not None else None
                status='direct_depth_preferred' if direct else 'converted' if z is not None else 'outside_velocity_curve' if curve else 'awaiting_confirmation' if settings.get('time_depth') else 'not_converted'
                if z is not None and not direct:row['depth_km']=format(z/1000,'.9g');row['depth_method']='TWT_converted'
                row['notes']+='; time_depth_status='+status
                if curve and not direct:row['notes']+='; velocity_curve_sha256='+curve.sha256+'; time_datum_s='+str(settings['time_depth']['time_datum_s'])
                converted.append(dict(point_id=row['point_id'],node_id=ident,pixel_x=node['pixel_x'],pixel_y=node['pixel_y'],original_time=raw,original_time_unit=axis['unit'],twt_ms=milliseconds,depth_m=z if z is not None else '',status=status))
        if record:
            assignments={a['route_order']:a for a in matched.values()}
            for i,p in enumerate(route):
                pick=assignments.get(i,{})
                nav_audit.append(dict(route_order=i,label=label(p,i),point_role=p['point_role'],longitude_deg_e=p['longitude_deg_e'],latitude_deg_n=p['latitude_deg_n'],point_id=pick.get('point_id',''),node_id=pick.get('node_id',''),status='bound' if pick else 'unmatched',binding_method=pick.get('binding_method','')))
            table(target/'route_point_bindings.csv',nav_audit,list(nav_audit[0]));route_svg(record,assignments,target/'route_review.svg');files+=['route_point_bindings.csv','route_review.svg']
        meta['point_navigation_summary']=navigation;meta['route_markers']=markers
        endpoint_binding=self.endpoint_binding(job,source,record,settings,graph)
        if endpoint_binding.get('method')==ENDPOINT_METHOD:
            write_json(target/'automatic_endpoint_binding.json',endpoint_binding);files.append('automatic_endpoint_binding.json')
        meta['deleted_point_count']=len(deleted)
        meta['sampling_summary']=graph.get('sampling_summary')
        if graph.get('sampling_summary'):
            write_json(target/'directional_sampling_audit.json',dict(summary=graph['sampling_summary'],reference_curve=graph.get('reference_curve_audit'),suppressed_node_ids=sorted(suppressed),samples=[dict(node_id=n['node_id'],pixel_x=n['pixel_x'],pixel_y=n['pixel_y'],parents=n.get('sampling_parents')) for n in graph['nodes']]));files.append('directional_sampling_audit.json')
        if deleted:
            write_json(target/'point_deletion_audit.json',dict(deleted_node_ids=sorted(deleted),deleted_count=len(deleted),remaining_count=len(nodes),method='user_explicit_point_deletion',source_preserved=True,automatic_neighbor_connection=False));files.append('point_deletion_audit.json')
        meta['review_confidence_summary']=graph.get('review_confidence_summary')
        if graph.get('connection_repair'):
            meta['connection_repair']=graph['connection_repair']
            write_json(target/'connection_repair_audit.json',graph['connection_repair']);files.append('connection_repair_audit.json')
        if graph.get('review_confidence_summary'):
            write_json(target/'review_confidence_audit.json',dict(summary=graph['review_confidence_summary'],nodes=[{k:n.get(k) for k in ('node_id','pixel_x','pixel_y','position_review_reasons','review_reasons','position_status','position_needs_review','connection_needs_review','review_suppressed_reasons','local_position_evidence')} for n in graph['nodes']]));files.append('review_confidence_audit.json')
        if graph.get('shared_boundary_routes'):
            write_json(target/'shared_boundary_audit.json',dict(summary=graph.get('shared_boundary_summary'),routes=graph['shared_boundary_routes']));files.append('shared_boundary_audit.json')
        if converted:
            table(target/'time_depth_points.csv',converted,list(converted[0]));files.append('time_depth_points.csv')
        if curve:
            (target/'velocity_curve.csv').write_text(curve.original_text,encoding='utf-8-sig');depth_svg(converted,target/'time_depth_review.svg');summary=dict(curve.metadata(),converted_count=sum(r['status']=='converted' for r in converted),direct_depth_preferred_count=sum(r['status']=='direct_depth_preferred' for r in converted),out_of_range_count=sum(r['status']=='outside_velocity_curve' for r in converted),time_datum_s=settings['time_depth']['time_datum_s'],curve_name=settings['time_depth']['curve_name'],confirmation=settings['time_depth']['confirmation']);write_json(target/'time_depth_conversion.json',summary);files+=['velocity_curve.csv','time_depth_review.svg','time_depth_conversion.json'];meta['time_depth_summary']=summary
        write_json(target/'time_depth_status.json',conversion);files.append('time_depth_status.json')
        if review_image(source,target/'source_axis_review.png',depth_axis):files.append('source_axis_review.png')
        meta['data_completeness']=completeness(rows,axis,record,navigation)
        for row in rows:
            if row.get('depth_km','') in ('',None):row['notes']+='; depth_status=not_calibrated_or_not_converted'
            elif float(row['depth_km'])<0:row['notes']+='; depth_status=above_zero_reference_needs_review'
        write_json(target/'data_completeness.json',meta['data_completeness']);files.append('data_completeness.json')
        if graph.get('zero_depth_ends'):meta['zero_depth_ends']=graph['zero_depth_ends']
        if graph.get('exposed_basement_audit'):
            write_json(target/'exposed_basement_audit.json',graph['exposed_basement_audit']);files.append('exposed_basement_audit.json');meta['exposed_basement_audit']=graph['exposed_basement_audit']
        meta['files']=files;write_json(target/'postprocessing.json',meta);files.append('postprocessing.json');return rows,out_columns,meta
