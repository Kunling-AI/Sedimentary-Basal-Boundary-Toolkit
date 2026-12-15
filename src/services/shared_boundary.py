"""Observed or reviewed shared top/basal traces, without inventing layer fill.

Zero sediment thickness is a boundary relation; it is never zero depth.
Automatic recovery requires two tapering tips and unbroken source ink.
"""
import copy,math
from collections import defaultdict
import numpy as np

RELATION='top_bottom_coincident'
REASON='shared_boundary_candidate'
LABEL='上下边界重合候选，需核对尖灭及共用界线'


def detect(rgb,fill,excluded,roi,paths):
    left,top,right,bottom=map(round,roi);h,w=fill.shape
    occupied=fill.any(axis=0);ink=(rgb.max(axis=2)<180)&(np.ptp(rgb.astype(float),axis=2)<45)&~excluded
    spans={}
    for x in np.flatnonzero(occupied):
        ys=np.flatnonzero(fill[:,x]);spans[int(x)]=(int(ys[0]),int(ys[-1]))
    # A taper is often a vertex of a closed contour, rather than its stored
    # first/last point. Inspect the contour locally around each fill tip.
    vertices=np.concatenate(paths) if paths else np.empty((0,2))
    routes=[];x=left
    while x<=right:
        if occupied[x]:x+=1;continue
        a=x
        while x<=right and not occupied[x]:x+=1
        b=x-1
        if b-a<5 or a<=left+3 or b>=right-3:continue
        anchors=[];valid=True
        for column,direction in ((a-1,-1),(b+1,1)):
            lo,hi=spans[column]
            # Both sides must visibly taper, rather than a missing patch in a
            # uniformly thin bed, an annotation, or an unrelated top surface.
            widths=[spans[q][1]-spans[q][0]+1 for q in range(max(left,column-24),min(right,column+24)+1)
                    if q in spans and 4<=(q-column)*direction<=24]
            if hi-lo>5 or not widths or max(widths)<max(8,(hi-lo+1)*2):valid=False;break
            center=np.array([column,(lo+hi)/2])
            local=vertices[np.abs(vertices[:,0]-column)<=4]
            if not len(local):valid=False;break
            distances=np.linalg.norm(local-center,axis=1);index=int(np.argmin(distances))
            if distances[index]>4:valid=False;break
            anchors.append(local[index])
        if not valid:continue
        p,q=anchors
        if p[0]>=q[0] or abs(q[1]-p[1])>max(12,(q[0]-p[0])*.5):continue
        trace=[];previous=p[1]
        for column in range(a,b+1):
            expected=p[1]+(q[1]-p[1])*(column-p[0])/(q[0]-p[0])
            lo=max(top+2,round(min(previous,expected))-4);hi=min(bottom-2,round(max(previous,expected))+4)
            yy=np.flatnonzero(ink[lo:hi+1,column])+lo
            runs=np.split(yy,np.flatnonzero(np.diff(yy)>1)+1)
            centers=[float((r[0]+r[-1])/2) for r in runs if 0<len(r)<=5]
            choices=[y for y in centers if abs(y-previous)<=2.5 and abs(y-expected)<=5]
            if len(choices)!=1:valid=False;break
            previous=choices[0];trace.append([float(column),previous])
        if not valid or abs(previous-q[1])>3:continue
        points=[p.tolist(),*trace,q.tolist()]
        # No erasure may be bridged, including the short taper-to-ink join.
        for u,v in zip(points[:-1],points[1:]):
            samples=np.asarray(u)+np.linspace(0,1,max(2,math.ceil(math.dist(u,v)*2)+1))[:,None]*(np.asarray(v)-u)
            xy=np.rint(samples).astype(int)
            if excluded[xy[:,1],xy[:,0]].any():valid=False;break
            if any(not ink[max(0,y-1):min(h,y+2),max(0,c-1):min(w,c+2)].any() for c,y in xy):valid=False;break
        if valid:routes.append(dict(id=f'auto_shared_{len(routes)+1:03d}',points_px=points,
            evidence='two visible tapering sediment tips and continuous neutral source stroke; geological relation requires review',method='observed_pinchout_trace'))
    return routes


def reviewed(payload,size):
    values=payload.get('routes')
    if not isinstance(values,list) or len(values)>30:raise ValueError('重合段须为列表，最多30段。')
    result=[];total=0
    for i,route in enumerate(values,1):
        points=route.get('points_px');evidence=str(route.get('evidence','')).strip()
        if not isinstance(points,list) or not 2<=len(points)<=1000:raise ValueError('每个重合段至少描两个点，最多1000点。')
        if not evidence or len(evidence)>2000:raise ValueError('请填写重合段的地质判断或原图依据。')
        clean=[]
        for point in points:
            if not isinstance(point,list) or len(point)!=2 or any(type(v) not in (int,float) or not math.isfinite(v) for v in point):raise ValueError('重合段坐标须为有限数字。')
            x,y=map(float,point)
            if not (0<=x<size[0] and 0<=y<size[1]):raise ValueError('重合段超出原图范围。')
            if clean and math.dist(clean[-1],[x,y])<.01:raise ValueError('重合段不能包含重复的相邻点。')
            clean.append([x,y])
        total+=sum(math.ceil(math.dist(a,b)) for a,b in zip(clean[:-1],clean[1:]))+1
        if total>20000:raise ValueError('重合段过长，请分段核对后保存（最多20000个采样点）。')
        result.append(dict(id=f'manual_shared_{i:03d}',points_px=clean,evidence=evidence,method='user_reviewed_shared_boundary'))
    return result


def append_routes(graph,routes,manual=False):
    """Append stable IDs; reuse only genuinely coincident existing positions."""
    grid=defaultdict(list)
    for node in graph['nodes']:grid[(round(node['pixel_x']),round(node['pixel_y']))].append(node)
    edge_pairs={frozenset((e['from_node'],e['to_node'])) for e in graph.get('edges',[])}
    for route in routes:
        sequence=[];samples=[]
        for a,b in zip(route['points_px'][:-1],route['points_px'][1:]):
            count=max(1,math.ceil(math.dist(a,b)))
            samples.extend((np.asarray(a)+(np.asarray(b)-a)*t).tolist() for t in np.linspace(0,1,count,endpoint=False))
        samples.append(route['points_px'][-1])
        for index,(x,y) in enumerate(samples):
            candidates=[n for dx in (-1,0,1) for dy in (-1,0,1) for n in grid[(round(x)+dx,round(y)+dy)]
                        if math.hypot(n['pixel_x']-x,n['pixel_y']-y)<.01]
            node=candidates[0] if candidates else None
            if node is None:
                node=dict(node_id=f'SH_{route["id"]}_{index:05d}',pixel_x=x,pixel_y=y,point_id=len(graph['nodes'])+1,
                    polyline_id=route['id'],source_segment_id=route['id'],point_kind='shared_boundary_sample',manual_modified=manual,
                    needs_review=not manual,review_reasons=[] if manual else [REASON],distance_km=None,depth_km=None,depth_m=None)
                graph['nodes'].append(node);grid[(round(x),round(y))].append(node)
            node.update(boundary_relation=RELATION,boundary_evidence=route['evidence'],boundary_relation_source=route['method'])
            sequence.append(node['node_id'])
        for a,b in zip(sequence[:-1],sequence[1:]):
            pair=frozenset((a,b))
            if a!=b and pair not in edge_pairs:
                graph.setdefault('edges',[]).append(dict(from_node=a,to_node=b,accepted=True,status='manual_confirmed' if manual else 'validated',
                    connection_kind='shared_boundary_trace',boundary_relation=RELATION));edge_pairs.add(pair)
    graph['pending']=[e for e in graph.get('pending',[]) if frozenset((e['from_node'],e['to_node'])) not in edge_pairs]
    graph.setdefault('review_reason_labels',{})[REASON]=LABEL
    graph.setdefault('shared_boundary_routes',[]).extend(copy.deepcopy(routes))
    graph['shared_boundary_summary']=dict(segment_count=len(graph['shared_boundary_routes']),
        point_count=sum(n.get('boundary_relation')==RELATION for n in graph['nodes']),relation=RELATION,
        note='上下界面重合不等于深度为0；深度与时间仍按原图标定。')
    return graph


def note(node):
    if node.get('boundary_relation')!=RELATION:return ''
    return ('; boundary_relation='+RELATION+'; sediment_thickness=zero_or_below_image_resolution'
        '; boundary_relation_source='+node.get('boundary_relation_source','')+'; 上下边界重合；不另造下方底界；'
        '重合不代表深度为0；依据：'+node.get('boundary_evidence',''))
