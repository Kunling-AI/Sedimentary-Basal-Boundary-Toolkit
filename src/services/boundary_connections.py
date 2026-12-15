"""Recover omitted links on an observed source stroke; never move samples.

The narrow semantic probes used during extraction can both hit thick ink.
Recheck only consecutive samples on the same prepared source path, with
positive RGB stroke and visible fill/background evidence at every half pixel.
No cross-path nearest-neighbour bridge or geological interpolation is allowed.
"""
from collections import defaultdict
from pathlib import Path
import copy,json,math
import numpy as np
from .review_confidence import evidence,local_support
from engine.annotation_geometry import crosses_exclusion,load_exclusion

VERSION='source-stroke-connections-v1'
GUARDED={'point_moved','frame_contact','edge_frame_ink_suspect','edge_contact_occluded',
         'thin_layer_overlap','shared_boundary_candidate','fault_fit_unresolved',
         'normal_trace_fit_insufficient','extension_exceeds_local_support','extension_conflicts_with_region'}


def _ordered(nodes,path):
    """Use path arc length, preserving vertical, reverse and folded geometry."""
    path=np.asarray(path,float)
    if path.ndim!=2 or path.shape[1]!=2 or len(path)<2 or not np.isfinite(path).all():return []
    a=path[:-1];v=np.diff(path,axis=0);length=np.linalg.norm(v,axis=1);arc=np.r_[0,np.cumsum(length)]
    result=[]
    for n in nodes:
        q=np.array([n['pixel_x'],n['pixel_y']]);t=np.clip(np.sum((q-a)*v,axis=1)/np.maximum(length**2,1e-12),0,1)
        distances=np.linalg.norm(a+t[:,None]*v-q,axis=1);i=int(np.argmin(distances))
        if distances[i]>.75:continue
        position=arc[i]+t[i]*length[i]
        # A crossing has several possible path positions. Leave it for review.
        near=np.flatnonzero(distances<=distances[i]+.05)
        if any(abs(arc[k]+t[k]*length[k]-position)>2 for k in near):continue
        result.append((float(position),n))
    return sorted(result,key=lambda item:(item[0],item[1]['node_id']))


def reconnect(graph,assets,sources,*,manual_review=False,excluded=None):
    """Update a working graph's links only, retaining IDs, positions and order."""
    previous=graph.get('connection_repair',{})
    if not manual_review and previous.get('algorithm')==VERSION:return graph
    summary=dict(algorithm=VERSION,source_evidence_available=assets is not None,checked_count=0,
                 repaired_count=0,repairs=[],maximum_gap_px=12,manual_review_preserved=manual_review,
                 note='仅恢复同一原始路径上有连续笔画及两侧填充/背景依据的短连接；点坐标和人工修改保持。')
    graph['connection_repair']=summary
    if manual_review and previous:summary['historical_extraction_repair_count']=previous.get('repaired_count',0)
    if assets is None or manual_review:return graph
    nodes={n['node_id']:n for n in graph.get('nodes',[])};groups=defaultdict(list)
    for n in nodes.values():groups[n.get('source_segment_id')].append(n)
    edges=graph.setdefault('edges',[]);pairs={frozenset((e['from_node'],e['to_node'])) for e in edges}
    degree=defaultdict(int);parent={key:key for key in nodes}
    def root(k):
        while parent[k]!=k:parent[k]=parent[parent[k]];k=parent[k]
        return k
    for e in edges:
        a,b=e['from_node'],e['to_node']
        if a in nodes and b in nodes:
            degree[a]+=1;degree[b]+=1;parent[root(a)]=root(b)
    background=(graph.get('automatic_preparation') or {}).get('background_rgb_estimate')
    if background is None:return graph
    background=np.asarray(background,float);candidates=[]
    for source in sources:
        ordered=_ordered(groups.get(source.get('id'),[]),source.get('points_px',[]))
        for (s,a),(t,b) in zip(ordered[:-1],ordered[1:]):
            delta=np.array([b['pixel_x']-a['pixel_x'],b['pixel_y']-a['pixel_y']]);distance=float(np.linalg.norm(delta))
            if .05<distance<=12 and t-s<=distance*1.05+.25:candidates.append((distance,a['node_id'],b['node_id'],delta))
    repaired=set()
    for distance,aid,bid,delta in sorted(candidates,key=lambda c:c[:3]):
        pair=frozenset((aid,bid));a,b=nodes[aid],nodes[bid]
        if pair in pairs or degree[aid]>=2 or degree[bid]>=2 or root(aid)==root(bid):continue
        if any(n.get('manual_modified') or n.get('boundary_relation') or GUARDED.intersection(n.get('review_reasons',[])) for n in (a,b)):continue
        summary['checked_count']+=1
        start=np.array([a['pixel_x'],a['pixel_y']]);scores=[]
        if crosses_exclusion(excluded,start,start+delta):continue
        for q in start+np.linspace(0,1,max(3,math.ceil(distance/.5)+1))[:,None]*delta:
            ok,detail=local_support(q,delta,assets,background,stroke_half_width=1.25)
            if not ok:break
            scores.append(detail['local_support'])
        else:
            record=dict(from_node=aid,to_node=bid,source_segment_id=a.get('source_segment_id'),
                        length_px=round(distance,6),minimum_local_support=min(scores),
                        rule='same source path, continuous stroke and visible fill/background pairs')
            edges.append(dict(record,connection_kind='source_stroke_revalidated',status='validated',accepted=True,support=min(scores)))
            summary['repairs'].append(record);pairs.add(pair);repaired.add(pair)
            parent[root(aid)]=root(bid);degree[aid]+=1;degree[bid]+=1
    graph['pending']=[p for p in graph.get('pending',[]) if frozenset((p['from_node'],p['to_node'])) not in repaired]
    # Display-only links inside a newly connected component are now redundant.
    graph['display_bridges']=[p for p in graph.get('display_bridges',[]) if p['from_node'] in parent and p['to_node'] in parent and root(p['from_node'])!=root(p['to_node'])]
    unresolved={p[k] for p in graph['pending']+graph['display_bridges'] for k in ('from_node','to_node')}
    touched={k for pair in repaired for k in pair}
    for k in touched-unresolved:
        node=nodes[k];reasons=node.get('review_reasons',[])
        node['review_reasons']=[r for r in reasons if r!='connection_unconfirmed']
        if reasons and not node['review_reasons']:node['needs_review']=False
    summary['repaired_count']=len(summary['repairs'])
    return graph


def assess(source,graph,*,manual_review=False):
    result=copy.deepcopy(graph);path=Path(source)/'auto_centerline_candidates.json';sources=[]
    try:
        if path.is_file():sources=json.loads(path.read_text(encoding='utf-8'))['boundaries']
    except (OSError,ValueError,KeyError):pass
    mask=Path(source)/'auto_annotation_exclusion_mask.png'
    return reconnect(result,evidence(source),sources,manual_review=manual_review,
                     excluded=load_exclusion(mask) if mask.is_file() else None)
