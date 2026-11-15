"""Manual point editing policy and image evidence for connection verification.

Automatic point anomaly classification is disabled. Source-image helpers remain
available for checking links; they never move points or confirm unseen geometry.
"""
from functools import lru_cache
from pathlib import Path
import copy,re
import numpy as np
from PIL import Image

VERSION='manual-point-editing-v2'
SOFT_REASON='thin_ink_near_interface'
CONNECTION_REASONS={'connection_unconfirmed'}


def _sample(array,xy,default=0):
    xy=np.rint(xy).astype(int);x,y=xy[...,0],xy[...,1]
    known=(x>=0)&(y>=0)&(x<array.shape[1])&(y<array.shape[0])
    values=array[np.clip(y,0,array.shape[0]-1),np.clip(x,0,array.shape[1]-1)]
    return np.where(known[...,None],values.astype(float),default) if array.ndim==3 else known&values.astype(bool)


@lru_cache(maxsize=12)
def _load(key):
    image,region,fill=key
    if not image or not region:return None
    with Image.open(image[0]) as im:rgb=np.asarray(im.convert('RGB')).copy()
    with Image.open(region[0]) as im:mask=np.asarray(im.convert('L'))>=128
    if mask.shape!=rgb.shape[:2]:return None
    visible=mask
    if fill:
        with Image.open(fill[0]) as im:visible=np.asarray(im.convert('L'))>=128
        if visible.shape!=mask.shape:return None
    return rgb,mask,visible


def _key(path):
    if not path:return None
    stat=path.stat();return str(path),stat.st_size,stat.st_mtime_ns


def evidence(source):
    source=Path(source)
    image=next((source/name for name in ('source_preview.png','input.png') if (source/name).is_file()),None)
    region=next((source/name for name in ('sediment_region_mask.png','auto_sediment_region.png') if (source/name).is_file()),None)
    fill=source/'adaptive_visible_fill.png'
    try:return _load((_key(image),_key(region),_key(fill) if fill.is_file() else None))
    except (OSError,ValueError):return None


def local_support(point,tangent,assets,background,*,stroke_half_width=.75):
    """Require readable fill/background pairs AND a consistent center stroke.

    Normal probes alone can step over a colored fault crossing. Checking the
    stroke at the point itself preserves that crossing as a local warning.
    No particular fault or sediment color is prescribed.
    """
    rgb,region,fill=assets;point=np.asarray(point,float);tangent=np.asarray(tangent,float)
    tangent/=max(np.linalg.norm(tangent),1e-12);normal=np.array([-tangent[1],tangent[0]])
    centers=point+np.arange(-3,4)[:,None]*tangent
    positive=np.zeros(7,bool);negative=np.zeros(7,bool)
    for distance in (2.,3.5,5.):
        a=centers+normal*distance;b=centers-normal*distance
        ar=_sample(region,a);br=_sample(region,b)
        ab=np.max(np.abs(_sample(rgb,a,default=-1000).astype(float)-background),axis=1)<=28
        bb=np.max(np.abs(_sample(rgb,b,default=-1000).astype(float)-background),axis=1)<=28
        positive|=ar&~br&_sample(fill,a)&bb
        negative|=br&~ar&_sample(fill,b)&ab
    pairs=positive if positive.sum()>=negative.sum() else negative
    # Locate the darkest observed stroke sample in a subpixel-width band.
    offsets=np.array([-.75,0.,.75]) if stroke_half_width==.75 else np.linspace(-stroke_half_width,stroke_half_width,11)
    strip=centers[:,None,:]+offsets[None,:,None]*normal
    colors=_sample(rgb,strip,default=255).astype(float)
    line=colors[np.arange(7),np.argmin(colors.mean(axis=2),axis=1)]
    typical=np.median(line[[0,1,5,6]],axis=0)
    stroke=np.max(np.abs(line-typical),axis=1)<=45
    stroke&=np.max(np.abs(line-background),axis=1)>=32
    good=pairs&stroke
    score=float(good.mean())
    return bool(good[3] and good.sum()>=6),dict(local_support=round(score,4),center_source_supported=bool(good[3]),
        probe_half_window_px=3,rule='continuous local stroke and consistent visible fill/background pairs')


def classify(graph,assets=None):
    """Disable point alerts while preserving independent connection review."""
    pending=set()
    for edge in graph.get('pending',[])+graph.get('display_bridges',[]):
        pending.update((edge.get('from_node'),edge.get('to_node')))
    for edge in graph.get('edges',[]):
        if edge.get('accepted',True) is False or edge.get('status') not in ('validated','manual_confirmed'):
            pending.update((edge.get('from_node'),edge.get('to_node')))
    for node in graph.get('nodes',[]):
        reasons=list(dict.fromkeys(node.get('review_reasons',[])))
        historical=[r for r in reasons if r not in CONNECTION_REASONS]
        if 'historical_position_review' not in node and (historical or node.get('position_needs_review')):
            node['historical_position_review']=dict(reasons=historical,automatic_detection_disabled=True)
        connection=node['node_id'] in pending or any(r in CONNECTION_REASONS for r in reasons)
        node.update(position_needs_review=False,position_review_marker=False,review_marker=False,
                    position_review_reasons=[],region_needs_review=False,
                    position_status='manual_editable',connection_needs_review=connection,needs_review=connection,
                    review_reasons=['connection_unconfirmed'] if connection else [])
    nodes=graph.get('nodes',[]);count=sum(n['connection_needs_review'] for n in nodes)
    graph.update(point_review_enabled=False,point_editing_mode='manual_all_points',position_review_regions=[],
                 review_confidence_version=VERSION)
    graph['review_confidence_summary']=dict(algorithm=VERSION,node_count=len(nodes),automatic_point_review=False,
        source_evidence_available=assets is not None,position_review_count=0,connection_review_point_count=count,
        connection_only_count=count,nearby_ink_waived_count=0,point_review_region_count=0)
    return graph


def assess(source,graph):
    # Do not load images or run point anomaly detection for interactive results.
    return classify(copy.deepcopy(graph))


def annotate_notes(text,node,labels=None):
    text=text.replace(' 本点位于待核对区域或未确认连接附近。','')
    text=re.sub(r' 待核对原因：[^。]*。','',text)
    text=re.sub(r'; (?:point_position_status|point_position_review|automatic_point_review|connection_review)=[^;]*','',text)
    text=re.sub(r'; (?:点位待核对：[^;]*|相邻连接待确认（独立于点位判断）|nearby_ink_warning_waived=[^;]*|原邻近墨迹警告经局部图像证据复核消除)','',text)
    text+='; point_position_status=manual_editable; automatic_point_review=disabled'
    text+='; connection_review='+str(node.get('connection_needs_review',False)).lower()
    return text
