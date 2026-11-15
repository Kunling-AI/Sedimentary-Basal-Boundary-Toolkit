"""Resample existing accepted paths with separate image-x and image-y spacing.

Raster evidence can first clean subpixel noise in automatic reference curves.
This never infers a new geological connection. Pending links and display-only
bridges retain their endpoints and their review status.
"""
import copy,hashlib,json,math,re
from collections import defaultdict
import numpy as np

VERSION='directional-path-sampling-v4-reference'
DEFAULTS=dict(horizontal_step_px=2.5,vertical_step_px=2.5)
MAX_POINTS=150000
REFERENCE_ERROR=.25
AUTO_KINDS={'estimated_centerline_corner','estimated_centerline_endpoint','coincident_vertical_endpoint'}


def parameters(value):
    result={}
    for key,limits in [('horizontal_step_px',(1.,2.5)),('vertical_step_px',(1.,2.5))]:
        number=value.get(key,DEFAULTS[key])
        if isinstance(number,bool) or not isinstance(number,(int,float)) or not math.isfinite(number) or not limits[0]<=number<=limits[1]:
            raise ValueError('水平和竖直采样间距都须在1–2.5个原图像素之间。')
        result[key]=float(number)
    return result


def _point(points,arc,value):
    return np.array([np.interp(value,arc,points[:,axis]) for axis in (0,1)])


def _corners(points):
    """Keep supported sharp turns, not every one-pixel automatic corner tag."""
    arc=np.r_[0,np.cumsum(np.linalg.norm(np.diff(points,axis=0),axis=1))];candidates=[]
    for i in range(1,len(points)-1):
        a,b=points[i]-points[i-1],points[i+1]-points[i]
        na,nb=np.linalg.norm(a),np.linalg.norm(b)
        if min(na,nb)<1e-6:continue
        sharp=float(a@b)/(na*nb)
        if sharp>=math.cos(math.radians(30)):continue
        left=points[i]-_point(points,arc,max(0,arc[i]-4))
        right=_point(points,arc,min(arc[-1],arc[i]+4))-points[i]
        if min(np.linalg.norm(left),np.linalg.norm(right))<.5:continue
        broad=float(left@right)/(np.linalg.norm(left)*np.linalg.norm(right))
        if broad<math.cos(math.radians(35)):
            sign=1 if left[0]*right[1]-left[1]*right[0]>=0 else -1
            candidates.append((sharp,broad,i,sign))
    kept=[]
    for _,_,i,sign in sorted(candidates):
        if not any(other_sign==sign and abs(arc[i]-arc[j])<2 for j,other_sign in kept):kept.append((i,sign))
    return sorted(i for i,_ in kept)


def _error(points,arc,start,end):
    """Exact maximum source-vertex distance to a finite proposed chord."""
    lo=np.searchsorted(arc,start+1e-9,side='right');hi=np.searchsorted(arc,end-1e-9)
    if hi<=lo:return 0.,None
    a,b=_point(points,arc,start),_point(points,arc,end);v=b-a;q=points[lo:hi]
    t=np.clip((q-a)@v/max(float(v@v),1e-20),0,1)
    distances=np.linalg.norm(q-(a+t[:,None]*v),axis=1);i=int(np.argmax(distances))
    return float(distances[i]),float(arc[lo+i])


def _redistribute(points,arc,ordered,locked,index,peak):
    if index<=0 or index>=len(ordered)-1 or ordered[index] in locked:return None
    lo=max(0,index-4);hi=min(len(ordered)-1,index+4)
    lo=max((j for j in range(lo,index) if ordered[j] in locked),default=lo)
    hi=min((j for j in range(index+1,hi+1) if ordered[j] in locked),default=hi)
    if not ordered[lo]<peak<ordered[hi]:return None
    left=np.linspace(ordered[lo],peak,index-lo+1);right=np.linspace(peak,ordered[hi],hi-index+1)
    changed=np.r_[left,right[1:]];gaps=np.diff(changed)
    if min(gaps)<.6-1e-9 or max(gaps)>1.1+1e-9:return None
    if any(_error(points,arc,a,b)[0]>REFERENCE_ERROR+1e-8 for a,b in zip(changed[:-1],changed[1:])):return None
    return lo,hi,changed.tolist()


def _targets(points,arc,anchors):
    # Only indispensable corners divide the grid. Curve-control vertices do
    # not restart sampling; the remainder is spread over the whole interval.
    locked={float(arc[i]) for i in anchors};positions=set(locked)
    for a,b in zip(anchors[:-1],anchors[1:]):
        length=float(arc[b]-arc[a]);count=max(1,int(math.floor(length+.5)))
        if length/count>1.1+1e-9:count=max(count,math.ceil(length/1.1-1e-9))
        if count>MAX_POINTS:raise ValueError('调整后点数超过150000，请增大采样间距。')
        positions.update(float(t) for t in np.linspace(arc[a],arc[b],count+1))
    ordered=sorted(positions);refined=set();redistributed=0;index=0
    while index+1<len(ordered):
        a,b=ordered[index:index+2];error,middle=_error(points,arc,a,b)
        if error>REFERENCE_ERROR+1e-8:
            for candidate in sorted((index,index+1),key=lambda i:abs(ordered[i]-middle)):
                moved=_redistribute(points,arc,ordered,locked,candidate,middle)
                if moved is not None:
                    lo,hi,changed=moved;ordered[lo:hi+1]=changed;refined.intersection_update(ordered)
                    refined.add(middle);redistributed+=1;index=hi;break
            else:
                ordered.insert(index+1,middle);refined.add(middle)
                if len(ordered)>MAX_POINTS:raise ValueError('调整后点数超过150000，请增大采样间距。')
        else:index+=1
    # Remove redundant ordinary samples near required shape points. Fixed
    # points stay fixed; up to 10% extra travel avoids a tiny leftover gap.
    merged=0
    while True:
        candidates=sorted((min(ordered[i]-ordered[i-1],ordered[i+1]-ordered[i]),i)
                          for i in range(1,len(ordered)-1) if ordered[i] not in locked)
        removable=next((i for gap,i in candidates if gap<.6 and ordered[i+1]-ordered[i-1]<=1.1+1e-9
                        and _error(points,arc,ordered[i-1],ordered[i+1])[0]<=REFERENCE_ERROR+1e-8),None)
        if removable is None:break
        ordered.pop(removable);merged+=1
    return ordered,locked,refined&set(ordered),merged,redistributed


def _fingerprint(graph,protected):
    geometry=dict(nodes=[(n['node_id'],n['pixel_x'],n['pixel_y'],n.get('point_kind'),n.get('manual_modified',False),n.get('boundary_relation')) for n in graph.get('nodes',[])],
                  protected=sorted(protected),links=[(group,e.get('from_node'),e.get('to_node'),e.get('status'),e.get('accepted',True),e.get('boundary_relation'))
                  for group in ('edges','pending','display_bridges') for e in graph.get(group,[])])
    return hashlib.sha256(json.dumps(geometry,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def resample(source,value=None,protected=(),evidence=None):
    settings=parameters(value or {});graph=copy.deepcopy(source)
    protected=set(protected);previous=graph.get('sampling_summary',{})
    signature=evidence.signature if evidence else None
    unchanged=previous.get('algorithm')==VERSION and graph.get('sampling_geometry_fingerprint')==_fingerprint(graph,protected)
    same_reference=graph.get('sampling_reference_source_signature')==signature
    if unchanged and same_reference and all(previous.get(k)==v for k,v in settings.items()):return graph
    input_count=len(graph.get('nodes',[]));input_reserved=set(graph.get('sampling_reserved_point_ids',[]))
    input_suppressed=set(graph.get('sampling_suppressed_node_ids',[]));reference=graph.get('sampling_reference_graph')
    reuse=bool(evidence and unchanged and same_reference and reference and protected<={n['node_id'] for n in reference['nodes']})
    if reuse:
        graph=copy.deepcopy(reference)
        graph['reference_curve_audit']=copy.deepcopy(source['reference_curve_audit'])
        graph['reference_curve_audit']['reused']=True
    else:
        graph.pop('sampling_reference_graph',None);graph.pop('reference_curve_audit',None)
    graph['sampling_reserved_point_ids']=sorted(input_reserved|set(graph.get('sampling_reserved_point_ids',[])))
    graph['sampling_suppressed_node_ids']=sorted(input_suppressed|set(graph.get('sampling_suppressed_node_ids',[])))
    nodes={n['node_id']:n for n in graph.get('nodes',[])};order={key:i for i,key in enumerate(nodes)}
    reserved=set(graph.get('sampling_reserved_point_ids',[]))|{n['export_point_id'] for n in nodes.values() if n.get('export_point_id')}
    label_number=max((int(s[1:]) for s in reserved if re.fullmatch(r's\d+',s)),default=0)
    edges=graph.get('edges',[]);accepted=[];untouched=[];adj=defaultdict(list)
    for edge in edges:
        if edge.get('accepted',True) and edge.get('status') in ('validated','manual_confirmed') and edge.get('from_node') in nodes and edge.get('to_node') in nodes:
            i=len(accepted);accepted.append(edge);adj[edge['from_node']].append(i);adj[edge['to_node']].append(i)
        else:untouched.append(edge)
    pinned=set(protected)
    for n in nodes.values():
        kind=n.get('point_kind','')
        if n.get('manual_modified') or kind not in AUTO_KINDS and any(word in kind for word in ('endpoint','corner')):pinned.add(n['node_id'])
    for e in graph.get('pending',[])+graph.get('display_bridges',[])+untouched:
        pinned.update((e.get('from_node'),e.get('to_node')))
    for key in nodes:
        incident=adj[key]
        classes={(accepted[i].get('status'),accepted[i].get('boundary_relation')) for i in incident}
        if len(incident)!=2 or len(classes)>1:pinned.add(key)
    for e in accepted:
        if e['status']=='manual_confirmed':pinned.update((e['from_node'],e['to_node']))
    used=set();paths=[]
    def walk(first,edge_index):
        chain=[first];links=[];key=first
        while edge_index not in used:
            used.add(edge_index);edge=accepted[edge_index];other=edge['to_node'] if edge['from_node']==key else edge['from_node']
            links.append(edge);chain.append(other)
            if other in pinned or other==first:break
            remaining=[i for i in adj[other] if i not in used]
            if not remaining:break
            key=other;edge_index=remaining[0]
        return chain,links
    for key in nodes:
        if key in pinned:
            for i in adj[key]:
                if i not in used:paths.append(walk(key,i))
    for i,e in enumerate(accepted):
        if i not in used:paths.append(walk(e['from_node'],i))
    kept={key for key in nodes if not adj[key]};created={};positions={};result_edges=copy.deepcopy(untouched);chains=[]
    h,v=settings['horizontal_step_px'],settings['vertical_step_px'];necessary=set(pinned);sharp_ids=set();curve_ids=set();merged=0;redistributed_count=0
    reference_changes=[];reference_anchor_ids=set()
    for chain,links in paths:
        points=np.array([[nodes[k]['pixel_x'],nodes[k]['pixel_y']] for k in chain],float)
        if evidence and not reuse:
            points,anchors,changes,observed=evidence.refine(points,[nodes[k] for k in chain])
            reference_changes.extend(changes);reference_anchor_ids.update(chain[i] for i in anchors)
            for i,key in enumerate(chain):
                nodes[key].update(pixel_x=float(points[i,0]),pixel_y=float(points[i,1]),reference_input_pixel=observed[i].tolist())
        length=np.linalg.norm(np.diff(points,axis=0)/[h,v],axis=1);arc=np.r_[0,np.cumsum(length)]
        if arc[-1]<1e-8:
            kept.update(chain);result_edges.extend(copy.deepcopy(links));chains.append(chain);continue
        corners=[] if evidence else _corners(points)
        extra=(set(source.get('reference_curve_audit',{}).get('anchor_node_ids',[])) if reuse else reference_anchor_ids)
        anchors=sorted({0,len(chain)-1,*corners,*(i for i,k in enumerate(chain) if k in extra)})
        sharp_ids.update(chain[i] for i in anchors[1:-1]);necessary.update(chain[i] for i in anchors)
        targets,locked,refined,removed,redistributed=_targets(points,arc,anchors);merged+=removed;redistributed_count+=redistributed
        exact={float(arc[i]):chain[i] for i in anchors};samples=[]
        for target in targets:
            slot=int(np.searchsorted(arc,target));nearest=min((max(0,slot-1),min(len(arc)-1,slot)),key=lambda k:abs(arc[k]-target))
            if target in exact:
                key=exact[target];kept.add(key)
            elif abs(arc[nearest]-target)<1e-7:
                key=chain[nearest];kept.add(key)
            else:
                i=min(len(length)-1,max(0,int(np.searchsorted(arc,target,side='right')-1)))
                fraction=float((target-arc[i])/max(length[i],1e-20));a,b=chain[i:i+2]
                xy=points[i]+fraction*(points[i+1]-points[i])
                token=hashlib.sha256((a+'|'+b+'|'+','.join(format(float(c),'.12g') for c in xy)).encode()).hexdigest()[:16]
                key='RS_'+token
                old=created.get(key) or nodes.get(key)
                pid=old.get('export_point_id') if old else None
                if not pid:
                    label_number+=1;pid=f's{label_number:05d}'
                    while pid in reserved:label_number+=1;pid=f's{label_number:05d}'
                reserved.add(pid)
                node=copy.deepcopy(nodes[a]);node.update(node_id=key,pixel_x=float(xy[0]),pixel_y=float(xy[1]),
                    point_kind='directional_resampled',manual_modified=False,export_point_id=pid,
                    sampling_parents=[a,b],sampling_fraction=fraction,sampling_origin='existing_accepted_edge',
                    distance_km=None,depth_km=None,depth_m=None)
                if evidence:
                    original_a=np.asarray(nodes[a].get('reference_input_pixel',points[i]),float)
                    original_b=np.asarray(nodes[b].get('reference_input_pixel',points[i+1]),float)
                    node.update(reference_input_pixel=(original_a+fraction*(original_b-original_a)).tolist(),sampling_origin='image_supported_reference_curve')
                for name in ('longitude_deg_e','latitude_deg_n','navigation_method','historical_position_review','sampling_preservation_reason'):node.pop(name,None)
                if nodes[a].get('boundary_relation')!=nodes[b].get('boundary_relation'):
                    for name in ('boundary_relation','boundary_evidence','boundary_relation_source'):node.pop(name,None)
                created[key]=node;positions[key]=order[a]+fraction*(order[b]-order[a])
            if target in refined:curve_ids.add(key)
            samples.append(key)
            if len(created)+len(kept)>MAX_POINTS:raise ValueError('调整后点数超过150000，请增大采样间距。')
        for index,(a,b) in enumerate(zip(samples[:-1],samples[1:])):
            if a==b:continue
            begin=min(len(links)-1,max(0,int(np.searchsorted(arc,targets[index],side='right')-1)))
            end=min(len(links),max(begin+1,int(np.searchsorted(arc,targets[index+1],side='left'))))
            if end-begin==1 and (a,b)==(chain[begin],chain[begin+1]):
                edge=copy.deepcopy(links[begin])
            else:
                edge=copy.deepcopy(links[begin]);edge.update(from_node=a,to_node=b,connection_kind='directional_resampling',sampling_source_edge_count=end-begin,
                    sampling_reference_error_limit_px=REFERENCE_ERROR)
            start,end=_point(points,arc,targets[index]),_point(points,arc,targets[index+1])
            edge.update(from_node=a,to_node=b)
            edge['length_px']=float(np.linalg.norm(end-start))
            result_edges.append(edge)
        chains.append(samples)
    if evidence:
        if not reuse:
            graph['reference_curve_audit']=dict(algorithm=evidence.version,source_signature=signature,reused=False,
                maximum_shift_px=evidence.maximum_shift,changes=reference_changes,anchor_node_ids=sorted(reference_anchor_ids))
        # Cache the cleaned curve, not the sampled output. Changing density must
        # not smooth the same observations repeatedly or accumulate drift.
        reference=copy.deepcopy({k:v for k,v in graph.items() if not k.startswith('sampling_') and k!='reference_curve_audit'})
        reference['nodes']=copy.deepcopy(list(nodes.values()))
        graph['sampling_reference_graph']=reference
    graph['sampling_reference_source_signature']=signature
    result={key:nodes[key] for key in kept};result.update(created)
    graph['nodes']=[result[key] for key in sorted(result,key=lambda key:(order[key] if key in order else positions[key],key))]
    for n in graph['nodes']:
        key=n['node_id'];n.pop('sampling_preservation_reason',None)
        if key in pinned:n['sampling_preservation_reason']='manual_navigation_or_topology'
        elif key in sharp_ids:n['sampling_preservation_reason']='stable_corner'
        elif key in curve_ids:n['sampling_preservation_reason']='curve_fidelity'
    graph['edges']=result_edges;graph['chains']=chains
    removed=set(nodes)-kept
    graph['sampling_suppressed_node_ids']=sorted((set(graph.get('sampling_suppressed_node_ids',[]))|removed)-set(result))
    graph['sampling_reserved_point_ids']=sorted(reserved)
    graph['sampling_summary']=dict(algorithm=VERSION,**settings,input_point_count=input_count,output_point_count=len(result),
        removed_point_count=len(removed),added_point_count=len(created),protected_point_count=len(necessary&set(result)),
        hard_protected_point_count=len(pinned&set(result)),stable_corner_count=len(sharp_ids),curve_refinement_point_count=len(curve_ids),close_neighbor_merge_count=merged,
        redistributed_curve_sample_count=redistributed_count,
        released_automatic_corner_count=sum(n.get('point_kind') in AUTO_KINDS and key not in necessary for key,n in nodes.items()),
        interpolation='image_supported_reference_curve' if evidence else 'existing_accepted_edges_only',
        reference_adjusted_point_count=len(graph.get('reference_curve_audit',{}).get('changes',[])),
        maximum_reference_adjustment_px=evidence.maximum_shift if evidence else 0.,reference_curve_reused=reuse,
        spacing_method='continuous_path_arclength',maximum_reference_error_px=REFERENCE_ERROR,maximum_spacing_ratio=1.1,geographic_interpolation=False)
    gaps=[];ratios=[]
    for edge in result_edges:
        if edge.get('accepted',True) and edge.get('status') in ('validated','manual_confirmed') and edge.get('from_node') in result and edge.get('to_node') in result:
            a,b=result[edge['from_node']],result[edge['to_node']];delta=np.array([b['pixel_x']-a['pixel_x'],b['pixel_y']-a['pixel_y']])
            gaps.append(float(np.linalg.norm(delta)));ratios.append(float(np.linalg.norm(delta/[h,v])))
    if gaps:graph['sampling_summary'].update(spacing_min_px=min(gaps),spacing_median_px=float(np.median(gaps)),spacing_max_px=max(gaps),
        short_edge_count=sum(r<.4 for r in ratios),near_target_edge_count=sum(.85<=r<=1.1+1e-8 for r in ratios),accepted_edge_count=len(gaps))
    graph['position_review_regions']=[]
    if graph.get('shared_boundary_summary'):graph['shared_boundary_summary']['point_count']=sum(n.get('boundary_relation')=='top_bottom_coincident' for n in graph['nodes'])
    graph['sampling_geometry_fingerprint']=_fingerprint(graph,protected)
    return graph
