"""Per-section coordinate bindings and TWT conversion; source results are immutable."""
from pathlib import Path
from navigation.regional_estimate import METHOD as REGIONAL_METHOD,QUALITY as REGIONAL_QUALITY
import copy,csv,hashlib,html,json,math,re,secrets,threading
import numpy as np
from PIL import Image
from navigation.geometry import coordinate,mercator
from .results import read_json,point_table_file
from .joint_export import source_hash,matched_record,analysis_allows,user_reviewed,section_fingerprint
from .axis_types import detect
from .time_depth import VelocityCurve,number,parse_ticks
from .length_calibration import reviewed_depth,review_image,completeness
from .shared_boundary import reviewed as reviewed_shared,append_routes,note as shared_note
from .review_confidence import assess as assess_review,annotate_notes,VERSION as REVIEW_VERSION
from .boundary_connections import assess as assess_connections,VERSION as CONNECTION_VERSION
from .directional_sampling import resample,parameters as sampling_parameters,DEFAULTS as SAMPLING_DEFAULTS,VERSION as SAMPLING_VERSION
from .reference_curve import RasterEvidence
from .automatic_endpoints import binding as automatic_endpoint_binding,VERSION as ENDPOINT_VERSION,METHOD as ENDPOINT_METHOD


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


def route_points(record):
    if not record:return []
    return record.get('route_points') or [dict(point_role='start',longitude_deg_e=record['longitude_deg_e'],latitude_deg_n=record['latitude_deg_n'])]


def label(point,order):
    return 'S' if point.get('point_role')=='start' else 'E' if point.get('point_role')=='end' else 'T'+str(order)


def route_svg(record,bindings,path):
    route=route_points(record);world=np.array([mercator(*coordinate(p['longitude_deg_e'],p['latitude_deg_n'])) for p in route]);low=world.min(axis=0);span=np.ptp(world,axis=0);scale=min(680/max(span[0],1),310/max(span[1],1));xy=(world-low)*scale;xy[:,0]+=70;xy[:,1]=380-xy[:,1]
    e=lambda value:html.escape(str(value),quote=True)
    title='Published map route coordinates - approximate graticule interpolation' if record.get('datum')=='published_geographic_graticule' else 'WGS84 route coordinates - schematic, verify against source map'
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
        if settings.get('sampling'):return copy.deepcopy(settings['sampling']['graph'])
        result=copy.deepcopy(raw)
        if settings.get('shared_boundaries'):append_routes(result,settings['shared_boundaries'],manual=True)
        return result

    def initialize_sampling_for_new_job(self,ident):
        job=self.state.jobs[ident];out=job['out'];sections=sorted(out.glob('section_*/graph.json'))
        if not sections and (out/'graph.json').is_file():sections=[out/'graph.json']
        for path in sections:
            source=path.parent;key='root' if source==out else source.name
            if not point_table_file(source) or self.settings(job,source).get('sampling'):continue
            if len(read_json(path).get('nodes',[]))<2:continue
            self.save('sampling',dict(job_id=ident,section_key=key,confirmed=True,**SAMPLING_DEFAULTS))

    def effective_graph(self,job,source,graph=None,settings=None):
        """Apply a reviewed geometry revision without mutating extraction output."""
        graph=read_json(source/'graph.json') if graph is None else graph
        settings=self.settings(job,source) if settings is None else settings
        review=settings.get('review')
        shared=settings.get('shared_boundaries')
        sampling=settings.get('sampling')
        if not review and not shared and not sampling:return assess_review(source,assess_connections(source,graph))
        result=self.geometry_base(graph,settings)
        if not review:return assess_review(source,assess_connections(source,result,manual_review=bool(sampling)))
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
        return assess_review(source,assess_connections(source,result,manual_review=True))

    def _review(self,payload,source,graph):
        nodes=payload.get('nodes');base_ids={n.get('node_id') for n in graph.get('nodes',[])}
        known=base_ids|set(graph.get('deleted_node_ids',[]))
        removed=payload.get('deleted_node_ids',[])
        if not isinstance(removed,list) or len(removed)>len(known) or any(not isinstance(n,str) or n not in known for n in removed) or len(set(removed))!=len(removed):raise ValueError('删除点编号无效、重复或不属于本剖面。')
        deleted=set(removed);active=known-deleted
        if not active<=base_ids:raise ValueError('历史删除点不属于当前采样版本；请撤销密度调整后再恢复。')
        if not isinstance(nodes,list) or len(nodes)!=len(active):raise ValueError('保留点和明确删除点必须完整对应原始点；请刷新后重试。')
        image=next((source/name for name in ('input.png','source_preview.png') if (source/name).is_file()),None);size=None
        if image:
            with Image.open(image) as im:size=im.size
        saved=[];seen=set()
        for node in nodes:
            ident=node.get('node_id');x=node.get('pixel_x');y=node.get('pixel_y')
            if ident not in active or ident in seen:raise ValueError('点编号缺失、重复、已删除或不属于本剖面。')
            if isinstance(x,bool) or isinstance(y,bool) or not isinstance(x,(int,float)) or not isinstance(y,(int,float)) or not math.isfinite(x) or not math.isfinite(y):raise ValueError('点坐标必须是有限数字。')
            if x<0 or y<0 or x>10000000 or y>10000000 or size and not (x<size[0] and y<size[1]):raise ValueError('修改后的点超出本剖面图像范围。')
            reasons=node.get('review_reasons',[])
            if not isinstance(reasons,list) or len(reasons)>30 or any(not isinstance(r,str) or len(r)>100 for r in reasons):raise ValueError('待确认原因格式无效。')
            seen.add(ident);saved.append(dict(node_id=ident,pixel_x=float(x),pixel_y=float(y),manual_modified=bool(node.get('manual_modified')),needs_review=bool(node.get('needs_review')),review_reasons=reasons))
        if seen!=active:raise ValueError('保存结果缺少未删除点。')
        def links(name,allowed):
            values=payload.get(name);result=[];pairs=set()
            if not isinstance(values,list) or len(values)>max(20,len(known)*4):raise ValueError('连接数量或格式无效。')
            for edge in values:
                a=edge.get('from_node');b=edge.get('to_node');status=edge.get('status')
                pair=tuple(sorted((a,b))) if isinstance(a,str) and isinstance(b,str) else ()
                if a not in active or b not in active or a==b or pair in pairs or status not in allowed:raise ValueError('连接端点、状态或重复关系无效；不能连接已删除点。')
                pairs.add(pair);item=dict(from_node=a,to_node=b,status=status)
                for key in ('connection_kind','reason','support','boundary_relation'):
                    value=edge.get(key)
                    if isinstance(value,(str,int,float,bool)) and len(str(value))<=500:item[key]=value
                if name=='edges':item['accepted']=True
                result.append(item)
            return result,pairs
        edges,accepted=links('edges',{'validated','manual_confirmed'})
        pending,pending_pairs=links('pending',{'pending_review','pending_moved','pending_replaced'})
        if accepted&pending_pairs:raise ValueError('同一对点不能同时是已确认和待确认连接。')
        return dict(nodes=saved,deleted_node_ids=sorted(deleted),edges=edges,pending=pending,evidence=str(payload.get('evidence','')).strip()[:2000],method='user_reviewed_geometry')

    def signature(self,ident):
        h=hashlib.sha256(('postprocessing-v12:'+SAMPLING_VERSION+REVIEW_VERSION+CONNECTION_VERSION+ENDPOINT_VERSION).encode())
        for p in sorted((self.root/ident).glob('*/current.json')):h.update(p.read_bytes())
        return h.hexdigest()

    def axis(self,job,source,graph,settings=None):
        settings=self.settings(job,source) if settings is None else settings
        if settings.get('axis'):return settings['axis']
        basis=self.basis(job,source)
        if basis in self.axis_cache:return self.axis_cache[basis]
        words=None;config=read_json(source/'job.json') if (source/'job.json').is_file() else {};prov=config.get('image_provenance',{})
        if prov.get('pdf_page'):
            try:
                pdf=self.state.automatic_navigation.source(job)
                if pdf:words=next((p['words'] for p in self.state.automatic_navigation.document(pdf,source_hash(job)) if p['page']==prov['pdf_page']),None)
            except (ValueError,OSError):pass
        result=detect(source,graph,words);self.axis_cache[basis]=result;return result

    def record(self,job,source,spec):
        section='' if source==job['out'] else source.name
        r=matched_record(self.state.navigation.store.listing(limit=None),job['id'],spec.get('identity',{}),section,source_hash(job),source)
        p=source/'navigation_analysis.json';analysis=read_json(p) if p.is_file() else {}
        if not analysis_allows(r,analysis):return None
        return r

    def choices(self,source,graph):
        nodes={n['node_id']:n for n in graph['nodes']};result=[];reserved=set()
        with (source/point_table_file(source)).open(encoding='utf-8-sig',newline='') as f:
            for row in csv.DictReader(f):
                reserved.add(row['point_id'])
                ident=node_for(row)
                if ident in nodes:result.append(dict(point_id=row['point_id'],node_id=ident,pixel_x=nodes[ident]['pixel_x'],pixel_y=nodes[ident]['pixel_y']))
        used={p['node_id'] for p in result};pids=reserved|{p['point_id'] for p in result};index=len(result)+1
        for node in graph['nodes']:
            if node['node_id'] in used or not node['node_id'].startswith(('SH_manual_shared_','RS_')):continue
            pid=node.get('export_point_id')
            if not pid:
                while f'p{index:04d}' in pids:index+=1
                pid=f'p{index:04d}';index+=1
            pids.add(pid)
            result.append(dict(point_id=pid,node_id=node['node_id'],pixel_x=node['pixel_x'],pixel_y=node['pixel_y']))
        if graph.get('sampling_summary'):
            ranks={n['node_id']:i for i,n in enumerate(graph['nodes'])};result.sort(key=lambda p:ranks[p['node_id']])
        return result

    def public(self,ident,key):
        job,source,raw,spec=self.inputs(ident,key);settings=self.settings(job,source);graph=self.effective_graph(job,source,raw,settings);record=self.record(job,source,spec);axis=self.axis(job,source,graph,settings)
        binding=self.endpoint_binding(job,source,record,settings,graph)
        summary,markers=self.navigation_state(job,source,record,settings,graph)
        return dict(job_id=ident,section_key=key,geometry_fingerprint=section_fingerprint(source),axis_info=axis,choices=self.choices(source,graph),route_points=route_points(record),record_id=record['record_id'] if record else None,navigation_binding=binding,point_navigation_summary=summary,route_markers=markers,reusable_routes=self.state.navigation.reusable_routes(job,source,spec),reference_page=record.get('reference_page') if record else None,coordinate_quality=record.get('coordinate_quality') if record else None,estimated_registration_error_m=record.get('estimated_registration_error_m') if record else None,review_saved=bool(settings.get('review')),review_confidence_summary=graph.get('review_confidence_summary'),shared_boundaries=settings.get('shared_boundaries',[]),shared_boundary_summary=graph.get('shared_boundary_summary'),sampling=settings.get('sampling',{}).get('parameters',SAMPLING_DEFAULTS),sampling_summary=graph.get('sampling_summary'),sampling_undo_available='sampling_undo' in settings,time_depth_settings={k:v for k,v in settings.get('time_depth',{}).items() if k!='curve_csv'})

    def endpoint_binding(self,job,source,record,settings,graph):
        saved=settings.get('navigation',{})
        if record and saved.get('assignments'):
            if saved.get('record_id')==record['record_id']:return saved
            if saved.get('record_id') and saved['record_id'] in [record.get('supersedes_record_id'),*record.get('supersedes_record_ids',[])]:
                return dict(saved,record_id=record['record_id'],binding_reused_from_record_id=saved['record_id'])
        result=automatic_endpoint_binding(self.choices(source,graph),record)
        key='root' if source==job['out'] else source.name;path=self.root/job['id']/key/'current.json'
        stale=not settings and path.is_file() and read_json(path).get('basis')!=self.basis(job,source)
        if stale or settings.get('review') and (graph.get('deleted_node_ids') or any(n.get('manual_modified') for n in graph.get('nodes',[]))):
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
        approximate=bool(record and record.get('coordinate_quality')==REGIONAL_QUALITY)
        complete=bound_complete and not approximate
        status='approximate' if bound_complete and approximate else 'complete' if complete else 'route_missing' if not route else 'endpoint_missing' if not (has_start and has_end) else 'binding_pending'
        return dict(route_vertex_count=len(route),bound_vertex_count=len(markers),unmatched_vertex_count=len(route)-len(markers),has_start=has_start,has_end=has_end,coordinates_reviewed=reviewed,coordinates_validated=bool(validated and not approximate),approximate=approximate,binding_method=binding.get('method'),complete=complete,status=status,interpolated_point_count=0,coordinate_quality=record.get('coordinate_quality') if record else None),sorted(markers,key=lambda p:p['route_order'])

    def save(self,kind,payload):
        with self.lock:
            ident=payload.get('job_id');key=payload.get('section_key');job,source,raw,spec=self.inputs(ident,key);current=self.settings(job,source);graph=self.effective_graph(job,source,raw,current)
            if payload.get('confirmed') is not True:raise ValueError('请先核对并确认本剖面的设置。')
            if kind=='review':
                full=self.geometry_base(raw,current)
                current['review']=self._review(payload,source,full)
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
                current['sampling']=dict(parameters=params,graph=sampled);current.pop('review',None)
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
                    review=current['review'];review['nodes']=[n for n in review['nodes'] if n['node_id'] in allowed and not n['node_id'].startswith('SH_manual_shared_')]
                    review['deleted_node_ids']=[n for n in review.get('deleted_node_ids',[]) if n in allowed and not n.startswith('SH_manual_shared_')]
                    for group in ('edges','pending'):review[group]=[e for e in review[group] if e['from_node'] in allowed and e['to_node'] in allowed and e.get('connection_kind')!='shared_boundary_trace' and not any(e[k].startswith('SH_manual_shared_') for k in ('from_node','to_node'))]
                current['shared_boundaries']=routes;current.pop('navigation',None)
            elif kind=='axis':
                category=payload.get('type')
                if category not in ('time','distance','unknown'):raise ValueError('轴类型无效。')
                value=dict(type=category,source='user_reviewed_axis')
                if category=='time':
                    axis=payload.get('axis');unit=payload.get('unit')
                    if axis not in ('x','y') or unit not in ('s','ms'):raise ValueError('请选择时间轴方向和秒/毫秒单位。')
                    ticks,fit,error=parse_ticks(payload.get('ticks_px'));value.update(axis=axis,unit=unit,ticks_px=ticks,linear_fit=fit,fit_max_error=error,calibrated=True,travel_time_kind='twt')
                if category=='distance' and payload.get('depth_ticks_px'):
                    value['depth_calibration']=reviewed_depth(payload,source)
                current['axis']=value;current.pop('time_depth',None)
            elif kind=='navigation':
                record=self.record(job,source,spec)
                if not record:raise ValueError('尚无已查证的测线路线坐标，请保留未对应。')
                if payload.get('record_id') and payload['record_id']!=record['record_id']:raise ValueError('测线路线已更新，请刷新后重新对应。')
                choices={p['point_id']:p for p in self.choices(source,graph)};route=route_points(record);assigned=payload.get('assignments');used=set();items=[]
                if not isinstance(assigned,list) or len(assigned)>len(route):raise ValueError('路线对应关系无效。')
                orders=set()
                for item in assigned:
                    order=item.get('route_order');pid=item.get('point_id');pick=choices.get(pid)
                    if type(order)!=int or not 0<=order<len(route) or order in orders or not pick or pid in used:raise ValueError('路线序号或对应点无效、重复；请按位置图和剖面核对。')
                    coordinate(route[order]['longitude_deg_e'],route[order]['latitude_deg_n']);orders.add(order);used.add(pid);items.append(dict(pick,route_order=order))
                if payload.get('require_complete'):
                    if not route or route[0].get('point_role')!='start' or route[-1].get('point_role')!='end':raise ValueError('测线路线缺少起点或终点，请先在海图定位中补齐。')
                    if len(orders)!=len(route):raise ValueError('请为起点、终点及每个拐点选择对应的剖面点；无法对应时需补充裁图或导航依据。')
                    if payload.get('coordinates_reviewed') is not True:raise ValueError('请先核对海图坐标和剖面点的对应关系。')
                current['navigation']=dict(record_id=record['record_id'],assignments=items,coordinates_reviewed=payload.get('coordinates_reviewed') is True,method='user_reviewed_route_vertex_binding',evidence=str(payload.get('evidence','')).strip()[:2000])
            elif kind=='time-depth':
                axis=self.axis(job,source,graph,current)
                if axis.get('type')!='time' or not axis.get('calibrated'):raise ValueError('仅已确认且已标定的TWT时间型剖面可以进行时深转换。')
                reference=number(payload.get('reference_depth_m',0),'参考深度');datum=number(payload.get('time_datum_s',0),'TWT基准秒')
                curve=VelocityCurve(payload.get('curve_csv'),payload.get('velocity_kind','interval'),reference)
                eligible=[curve.depth((axis['linear_fit'][0]*n['pixel_'+axis['axis']]+axis['linear_fit'][1])/(1000 if axis['unit']=='ms' else 1)-datum) for n in graph['nodes']]
                if not any(v is not None for v in eligible):raise ValueError('声速曲线的时间范围没有覆盖任何已提取点，未保存转换。')
                current['time_depth']=dict(curve_csv=curve.original_text,velocity_kind='interval',reference_depth_m=reference,time_datum_s=datum,curve_name=Path(str(payload.get('curve_name','velocity.csv')).replace('\\','/')).name[:120],curve_sha256=curve.sha256)
            else:raise ValueError('后处理功能不存在。')
            current.update(basis=self.basis(job,source),revision=secrets.token_hex(12));folder=self.root/ident/key;write_json(folder/('revision_'+current['revision']+'.json'),current);write_json(folder/'current.json',current)
            return self.public(ident,key)

    def transform(self,job,source,record,rows,columns,target):
        raw=read_json(source/'graph.json') if (source/'graph.json').is_file() else {'nodes':[]};settings=self.settings(job,source);graph=self.effective_graph(job,source,raw,settings);axis=self.axis(job,source,graph,settings);nodes={n['node_id']:n for n in graph.get('nodes',[])};files=[];meta=dict(axis_info=axis,geometry_review_saved=bool(settings.get('review')),sampling_applied=bool(settings.get('sampling')),shared_boundary_summary=graph.get('shared_boundary_summary'))
        spec=read_json(source/'point_table_export.json').get('spec',{}) if (source/'point_table_export.json').is_file() else {}
        deleted=set(graph.get('deleted_node_ids',[]))
        suppressed=set(graph.get('sampling_suppressed_node_ids',[]));rows=[row for row in rows if node_for(row) not in deleted|suppressed]
        existing={node_for(row) for row in rows};choices={p['node_id']:p for p in self.choices(source,graph)}
        for node in graph.get('nodes',[]):
            if node['node_id'] in existing or not node['node_id'].startswith(('SH_manual_shared_','RS_')):continue
            row={key:'' for key in columns};row.update(spec.get('identity',{}));row.update(point_id=choices[node['node_id']]['point_id'],
                x_type=spec.get('x_type','unscaled_pending_review'),notes='node_id='+node['node_id']+'; geometry_source='+('directional_sampling' if node['node_id'].startswith('RS_') else 'user_reviewed_shared_boundary'))
            if spec.get('x_km_per_px') is not None:row['chainage_km']=(node['pixel_x']-float(spec.get('x_left_px',0)))*spec['x_km_per_px']
            if spec.get('depth_km_per_px') is not None and spec.get('depth_zero_px') is not None:
                row['depth_km']=(node['pixel_y']-spec['depth_zero_px'])*spec['depth_km_per_px'];row['depth_method']=spec.get('depth_method') or 'direct_depth'
            # Use the resolved identity of the final table, when available.
            if rows:
                for key in ('paper_id','figure_id','profile_id','source_type','source_stage','horizon_name','horizon_type'):row[key]=rows[0].get(key,row.get(key,''))
            rows.append(row)
        if settings.get('sampling'):
            ranks={n['node_id']:i for i,n in enumerate(graph['nodes'])};rows.sort(key=lambda r:ranks.get(node_for(r),len(ranks)))
        navigation,markers=self.navigation_state(job,source,record,settings,graph);matched={p['node_id']:p for p in markers}
        route=route_points(record);nav_audit=[];converted=[];curve=None
        if axis.get('type')=='time' and settings.get('time_depth'):
            config=settings['time_depth'];curve=VelocityCurve(config['curve_csv'],'interval',config['reference_depth_m'])
        out_columns=list(columns)
        depth_axis=axis.get('depth_calibration') if axis.get('type')=='distance' else None
        for row in rows:
            # The final table annotates route vertices only. Existing dense
            # point-navigation values in the source must not leak into other rows.
            row['longitude_deg_e']='';row['latitude_deg_n']='';row['navigation_method']='not_georeferenced'
            if axis.get('type')=='time' and axis.get('axis')=='x':
                row['notes']+='; original_horizontal_field=chainage_km; original_horizontal_value='+str(row.get('chainage_km',''))
                row['chainage_km']='';row['x_type']='unscaled_pending_review'
            ident=node_for(row);node=nodes.get(ident);assignment=matched.get(ident)
            if node and 'position_status' in node:row['notes']=annotate_notes(row['notes'],node,graph.get('review_reason_labels'))
            if node and node.get('boundary_relation') and 'boundary_relation=top_bottom_coincident' not in row['notes']:row['notes']+=shared_note(node)
            if node and (settings.get('review') or settings.get('sampling')):
                xfield=spec.get('x_type')
                if xfield:
                    scale=spec.get('x_km_per_px')
                    row['chainage_km']=(format((node['pixel_x']-float(spec.get('x_left_px',0)))*scale,'.9g') if scale is not None else '')
                if spec.get('depth_km_per_px') is not None and spec.get('depth_zero_px') is not None:
                    z=(node['pixel_y']-float(spec['depth_zero_px']))*float(spec['depth_km_per_px']);row['depth_km']=format(0. if abs(z)<1e-12 else z,'.9g');row['depth_method']=spec.get('depth_method') or 'direct_depth'
                row['notes']+='; geometry_source='+('user_reviewed' if settings.get('review') else 'directional_sampling')+'; reviewed_pixel=('+format(node['pixel_x'],'.9g')+','+format(node['pixel_y'],'.9g')+')'
            if node and node.get('sampling_origin'):row['notes']+='; sampling_origin='+node['sampling_origin']+'; sampling_parents='+'|'.join(node.get('sampling_parents',[]))
            if depth_axis and node:
                slope,intercept=depth_axis['linear_fit_km'];z=slope*node['pixel_y']+intercept
                row['notes']+='; original_depth_km='+str(row.get('depth_km',''))+'; depth_axis_source=user_reviewed_depth_ticks; original_depth_unit='+depth_axis['unit']
                row['depth_km']=format(0. if abs(z)<1e-12 else z,'.9g');row['depth_method']='direct_depth'
            if assignment and route[assignment['route_order']].get('point_role') in ('start','turn','end'):
                point=route[assignment['route_order']];row['longitude_deg_e']=format(point['longitude_deg_e'],'.8f');row['latitude_deg_n']=format(point['latitude_deg_n'],'.8f');row['navigation_method']=record.get('navigation_method','chart_direct_measurement') if record.get('review_status')=='user_reviewed_chart_measurement' else 'published_line_map'
                if record.get('coordinate_quality')==REGIONAL_QUALITY:
                    row['longitude_deg_e']=format(point['longitude_deg_e'],'.3f');row['latitude_deg_n']=format(point['latitude_deg_n'],'.3f');row['navigation_method']=REGIONAL_METHOD
                    row['notes']=row['notes'].replace('无可靠导航或测线配准依据，经纬度留空。','区域示意图估算定位，非原始航迹坐标。')
                    row['notes']+='; coordinate_status=approximate; uncertainty_kind=conservative_allowance_not_confidence_interval; profile_extent_correspondence=schematic'
                row['notes']+='; route_point_role='+point['point_role']+'; route_point_order='+str(assignment['route_order'])+'; route_node_binding='+('automatic_profile_extrema' if assignment.get('binding_method')==ENDPOINT_METHOD else 'user_reviewed')+'; route_record_id='+record['record_id']
                row['notes']+='; final_navigation_status=bound_route_vertex; route_coordinate_source='+record.get('navigation_method','')+'; coordinate_quality='+str(record.get('coordinate_quality') or record.get('review_status',''))+'; estimated_registration_error_m='+str(record.get('estimated_registration_error_m',''))
            if axis.get('type')=='time' and axis.get('calibrated') and node:
                raw=axis['linear_fit'][0]*node['pixel_'+axis['axis']]+axis['linear_fit'][1];t=raw/(1000 if axis['unit']=='ms' else 1)
                if abs(t)<1e-12:t=0.;raw=0.
                milliseconds=t*1000
                row['twt_ms']=format(milliseconds,'.9g')
                row['notes']+='; original_depth_km='+str(row.get('depth_km',''));row['depth_km']='';row['depth_method']=''
                row['notes']+='; original_twt='+format(raw,'.9g')+'; original_time_unit='+axis['unit']+'; twt_ms='+format(milliseconds,'.9g')+'; time_axis='+axis['axis']
                z=curve.depth(t-settings['time_depth']['time_datum_s']) if curve else None;status='converted' if z is not None else 'outside_velocity_curve' if curve else 'not_converted'
                if z is not None:row['depth_km']=format(z/1000,'.9g');row['depth_method']='TWT_converted'
                if curve:row['notes']+='; time_depth_status='+status+'; velocity_curve_sha256='+curve.sha256+'; time_datum_s='+str(settings['time_depth']['time_datum_s'])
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
            (target/'velocity_curve.csv').write_text(curve.original_text,encoding='utf-8-sig');depth_svg(converted,target/'time_depth_review.svg');summary=dict(curve.metadata(),converted_count=sum(r['status']=='converted' for r in converted),out_of_range_count=sum(r['status']=='outside_velocity_curve' for r in converted),time_datum_s=settings['time_depth']['time_datum_s'],curve_name=settings['time_depth']['curve_name']);write_json(target/'time_depth_conversion.json',summary);files+=['velocity_curve.csv','time_depth_review.svg','time_depth_conversion.json'];meta['time_depth_summary']=summary
        if review_image(source,target/'source_axis_review.png',depth_axis):files.append('source_axis_review.png')
        meta['data_completeness']=completeness(rows,axis,record,navigation)
        for row in rows:
            if row.get('depth_km','') in ('',None):row['notes']+='; depth_status=not_calibrated_or_not_converted'
            elif float(row['depth_km'])<0:row['notes']+='; depth_status=above_zero_reference_needs_review'
        write_json(target/'data_completeness.json',meta['data_completeness']);files.append('data_completeness.json')
        meta['files']=files;write_json(target/'postprocessing.json',meta);files.append('postprocessing.json');return rows,out_columns,meta
