"""All intersections, sediment-interface tests and validated nearest links.

Pixels are the sampling/connection metric. Physical coordinates use the job's
calibration. Region masks are semantic labels, never tests of the source RGB.
"""
from __future__ import annotations
import base64
import csv
from collections import defaultdict, deque
from io import BytesIO
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from pypdf import PdfReader
import extract_bottom_up as legacy
from annotation_geometry import crosses_exclusion, load_exclusion

VERSION='all-intersections-validated-nearest-v3'
REVIEW_REASONS={'connection_unconfirmed':'连线未通过分界检查或尚未配对',
                'frame_contact':'靠近图框，部分轮廓可能被遮住',
                'thin_ink_near_interface':'附近有外伸细线，需核对交会位置',
                'normal_trace_fit_insufficient':'正常底界太短、弯曲或与断层近乎平行，延伸依据不足',
                'extension_exceeds_local_support':'延伸交点偏移超过4像素，未自动采用',
                'extension_conflicts_with_region':'延伸位置与当前区域分界不一致，未自动采用',
                'fault_fit_unresolved':'断层局部拟合未确定',
                'point_moved':'人工移动后需重新核对连线'}
DEFAULTS={'probe_px':1.5,'boundary_tolerance_px':2.5,
          'minimum_interface_support':.8,'maximum_off_boundary_run_px':2.0,
          'maximum_trace_gap_px':2.1,'maximum_connection_px':60.0}


def locate(base,path):
    path=Path(path)
    return path if path.is_absolute() else (base/path).resolve()


def write_json(path,value):
    Path(path).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')


def table(path,rows,empty_fields):
    fields=list(dict.fromkeys([*empty_fields,*(key for row in rows for key in row)]))
    with Path(path).open('w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.DictWriter(stream,fields,extrasaction='ignore');writer.writeheader();writer.writerows(rows)


def sample_region(region,xy):
    xy=np.asarray(xy,dtype=float); shape=xy.shape[:-1]
    x=np.rint(xy[...,0]).astype(int).ravel(); y=np.rint(xy[...,1]).astype(int).ravel()
    good=(x>=0)&(x<region.shape[1])&(y>=0)&(y<region.shape[0]); result=np.zeros(len(x),dtype=bool)
    result[good]=region[y[good],x[good]]
    return result.reshape(shape)


def interface_scores(region,points,normals,options):
    points=np.asarray(points,dtype=float); normals=np.asarray(normals,dtype=float)
    result=np.zeros(len(points),dtype=bool)
    for distance in (options['probe_px'],options['boundary_tolerance_px']):
        a=points+normals*distance;b=points-normals*distance
        known=np.all((a>=[0,0])&(a<=[region.shape[1]-1,region.shape[0]-1])&
                     (b>=[0,0])&(b<=[region.shape[1]-1,region.shape[0]-1]),axis=1)
        above=sample_region(region,a);below=sample_region(region,b)
        result |= (above!=below)&known
    return result


def point_is_interface(region,p,options,normal=None):
    # At a sharp corner the empty wedge need not lie exactly above/below or
    # left/right. Test a small ring as well as the supplied curve normal.
    normals=[[math.cos(t),math.sin(t)] for t in np.linspace(0,math.pi,16,endpoint=False)]
    if normal is not None:normals.insert(0,normal)
    return bool(interface_scores(region,np.repeat([p],len(normals),axis=0),normals,options).any())


def validate_link(a,b,region,boundary,options):
    a=np.asarray(a,dtype=float);b=np.asarray(b,dtype=float);delta=b-a
    length=float(np.linalg.norm(delta))
    if length<1e-9:return {'accepted':False,'reason':'duplicate_position','support':0.,'length_px':length}
    if length>options['maximum_connection_px']:
        return {'accepted':False,'reason':'connection_too_long','support':0.,'length_px':length}
    count=max(3,int(math.ceil(length/.5))+1)
    points=a+(b-a)*np.linspace(0,1,count)[:,None]
    normal=np.array([-delta[1],delta[0]])/length
    valid=interface_scores(region,points,np.repeat([normal],count,axis=0),options)
    # A semantic interface and proximity to the prepared target boundary are
    # both necessary; this excludes internal contacts, empty-space shortcuts,
    # and a nearby unrelated outer boundary.
    valid &= sample_region(boundary,points)
    support=float(valid.mean()); longest=run=0
    for item in valid:
        run=0 if item else run+1;longest=max(longest,run)
    missing_run=longest*length/(count-1)
    accepted=support>=options['minimum_interface_support'] and missing_run<=options['maximum_off_boundary_run_px']
    return {'accepted':bool(accepted),'reason':'interface_validated' if accepted else 'leaves_target_interface',
            'support':round(support,6),'longest_off_boundary_px':round(missing_run,5),'length_px':round(length,5)}


def all_vector_hits(sources,x,top,bottom):
    """Keep every crossing; a coincident vertical interval keeps both ends."""
    hits=[]
    for source in sources:
        v=np.asarray(source['points_px'],dtype=float)
        a,b=v[:-1],v[1:]; delta=b-a
        selected=np.flatnonzero((x>=np.minimum(a[:,0],b[:,0])-1e-8)&(x<=np.maximum(a[:,0],b[:,0])+1e-8))
        seen=set()
        for i in selected:
            dx,dy=delta[i]
            if abs(dx)<1e-10:
                if abs(x-a[i,0])>1e-8:continue
                ys=[a[i,1],b[i,1]]
            else:
                t=(x-a[i,0])/dx;ys=[a[i,1]+t*dy]
            length=math.hypot(dx,dy)
            if length<1e-12:continue
            for y in ys:
                if not top-1e-8<=y<=bottom+1e-8 or round(float(y),7) in seen:continue
                seen.add(round(float(y),7))
                hits.append({'pixel_x':float(x),'pixel_y':float(y),'source_segment_id':source['id'],
                             'source_path_id':source.get('source_path_id',''),'source_subpath_id':source.get('source_subpath_id',''),
                             'normal':[-dy/length,dx/length],'kind':'coincident_vertical_endpoint' if abs(dx)<1e-10 else 'vertical_intersection',
                             'preferred':source.get('preferred',False)})
    return hits


def raster_hits(boundary,x,top,bottom):
    column=boundary[:,int(round(x))].copy();column[:math.ceil(top)]=False;column[math.floor(bottom)+1:]=False
    padded=np.r_[False,column,False].astype(int);starts=np.flatnonzero(np.diff(padded)==1);ends=np.flatnonzero(np.diff(padded)==-1)-1
    result=[]
    for start,end in zip(starts,ends):
        ys=[float(start),float(end)] if end-start>=6 else [(start+end)/2]
        for y in ys:result.append({'pixel_x':float(x),'pixel_y':float(y),'source_segment_id':'prepared_raster',
                                  'normal':None,'kind':'vertical_interval_endpoint' if len(ys)==2 else 'vertical_intersection'})
    return result


def draw_sources(sources,size,width=1):
    image=Image.new('L',size,0);draw=ImageDraw.Draw(image)
    for source in sources:draw.line([tuple(p) for p in source['points_px']],fill=255,width=width)
    return np.asarray(image)>0


def grow(mask,radius):
    return np.asarray(Image.fromarray(mask.astype('uint8')*255).filter(ImageFilter.MaxFilter(2*radius+1)))>0


def frame_aligned(a,b,frame,margin=3.):
    """A near-vertical segment lying along a declared left/right frame wall.

    A real basal curve may meet a wall. Only the wall-following segment is
    excluded; the meeting point and a steep edge away from the wall survive.
    """
    a=np.asarray(a,dtype=float);b=np.asarray(b,dtype=float);delta=b-a
    length=float(np.linalg.norm(delta))
    return length>1e-8 and abs(delta[0])/length<=.05 and any(
        max(abs(a[0]-wall),abs(b[0]-wall))<=margin for wall in (frame[0],frame[2]))


def remove_frame_segments(sources,frame,margin=3.):
    cleaned=[];excluded=[]
    for source in sources:
        run=[];parts=[]
        for a,b in zip(source['points_px'][:-1],source['points_px'][1:]):
            if frame_aligned(a,b,frame,margin):
                excluded.append({'source_segment_id':source['id'],'points_px':[a,b]})
                if len(run)>1:parts.append(run)
                run=[]
            else:
                if not run:run=[a]
                run.append(b)
        if len(run)>1:parts.append(run)
        for index,points in enumerate(parts):
            ident=source['id'] if len(parts)==1 else source['id']+f'_framepart{index+1}'
            cleaned.append(dict(source,id=ident,points_px=points))
    return cleaned,excluded


def frame_guard_mask(size,frame,margin=3.):
    """Raster fallback cannot resolve an interface hidden by the frame ink."""
    xx=np.arange(size[0]);columns=(np.abs(xx-frame[0])<=margin)|(np.abs(xx-frame[2])<=margin)
    return np.broadcast_to(columns,(size[1],size[0])).copy()


def validate_frame(frame,margin,size):
    frame=np.asarray(frame,dtype=float)
    if (frame.shape!=(4,) or not np.isfinite(frame).all() or
        frame[0]<0 or frame[1]<0 or frame[2]>=size[0] or frame[3]>=size[1] or
        frame[0]>=frame[2] or frame[1]>=frame[3]):
        raise ValueError('frame_px must be a finite rectangle inside the image.')
    if not math.isfinite(margin) or margin<=0 or margin>=(frame[2]-frame[0])/2:
        raise ValueError('frame_margin_px must be positive and narrower than half the frame.')


def seeded_components(mask,seeds):
    """Keep target components touched by the prepared basal strokes."""
    h,w=mask.shape; remaining=mask.copy();keep=np.zeros_like(mask);seed_mask=np.zeros_like(mask)
    for x,y in seeds:
        x,y=round(x),round(y)
        seed_mask[max(0,y-3):min(h,y+4),max(0,x-3):min(w,x+4)]=True
    for sy,sx in zip(*np.where(mask&seed_mask)):
        if not remaining[sy,sx]:continue
        remaining[sy,sx]=False;queue=deque([(int(sx),int(sy))])
        while queue:
            x,y=queue.popleft();keep[y,x]=True
            for yy in range(max(0,y-1),min(h,y+2)):
                for xx in range(max(0,x-1),min(w,x+2)):
                    if remaining[yy,xx]:remaining[yy,xx]=False;queue.append((xx,yy))
    return keep


def prepare_pdf(config,base,image,options):
    reader=PdfReader(locate(base,config['pdf']))
    paths=legacy.utils.parse_form(reader.pages[8]['/Resources']['/XObject']['/I10'].get_object(),reader)
    cal=legacy.utils.calibrate(paths,image);tf=cal['form_to_screenshot']
    basal,_,_,_=legacy.prepare_valid_boundaries(paths,legacy.utils.PANEL,legacy.utils.FIGURE_WIDTH,legacy.utils.FIGURE_HEIGHT)
    # The old large-polygon threshold omitted narrow sediment wedges. They
    # matter for a two-sided test even though a deepest-only scan hid the gap.
    # Smaller isolated lettering is kept away by target-component preparation.
    mask,scale,included=legacy.layer_geometry_mask(paths,legacy.utils.PANEL,
             legacy.utils.FIGURE_WIDTH,legacy.utils.FIGURE_HEIGHT,min_area_fraction=.00005)
    outlines=legacy.layer_outline_sources(paths,included)
    yy,xx=np.indices((image.height,image.width));fx=(xx-tf['tx'])/tf['sx'];fy=(yy-tf['ty'])/tf['sy']
    ix=np.clip(np.rint(fx*scale).astype(int),0,mask.shape[1]-1);iy=np.clip(np.rint(fy*scale).astype(int),0,mask.shape[0]-1)
    region=mask[iy,ix].astype(bool)
    # Independently drawn adjacent PDF fills can leave a subpixel seam after
    # registration. A single-pixel hole is not a separate sediment-free band.
    region=np.asarray(Image.fromarray(region.astype('uint8')*255).filter(ImageFilter.MedianFilter(3)))>=128
    panel=legacy.utils.PANEL
    roi=[cal['form_left_x']*tf['sx']+tf['tx'],panel[1]*tf['sy']+tf['ty'],
         panel[2]*tf['sx']+tf['tx'],panel[3]*tf['sy']+tf['ty']]
    cal.update(form_zero_depth_y=panel[1],depth_reference='panel top boundary; positive downward',
               distance_km_per_form_unit=abs(cal['distance_km_per_form_unit']))
    def project(points):return (np.asarray(points)*[tf['sx'],tf['sy']]+[tf['tx'],tf['ty']]).tolist()
    references=[]
    for source in basal:
        points=legacy.utils.clip_left(source['points_form'],cal['form_left_x']).tolist()
        references.append({'id':source['source_segment_id'],'points_px':project(points),'preferred':True,
                           'source_path_id':source['path_id'],'source_subpath_id':source['subpath_id']})
    padded=np.pad(region,1,constant_values=False)
    interior=padded[1:-1,:-2]&padded[1:-1,2:]&padded[:-2,1:-1]&padded[2:,1:-1]
    interface=region&~interior
    # Disconnect artificial crop walls from the top surface. The geometry of
    # the actual end points is retained separately in the vector sources.
    guard=frame_guard_mask(image.size,roi)
    interface[guard]=False
    interface[:math.ceil(roi[1])+4,:]=False
    seeds=[p for source in references for p in source['points_px']]
    target=seeded_components(interface,seeds)
    if not target.any():raise ValueError('No target boundary component found.')
    # Restore the explicitly prepared basal strokes at the crop margin. They
    # do not include the artificial vertical crop wall or the top surface.
    target |= draw_sources(references,image.size)
    allowed=grow(target,3)
    # Exterior edges are classified on their two normal sides, so steep and
    # upward-facing reentrant edges remain eligible. ROI cut walls are removed.
    edges=[];excluded=[];rejected_internal=[]
    for source in outlines:
        v=np.asarray(project(source['points_form']))
        for i,(a,b) in enumerate(zip(v[:-1],v[1:])):
            d=b-a;length=float(np.linalg.norm(d))
            if length<1e-7:continue
            if frame_aligned(a,b,roi):
                excluded.append({'source_segment_id':source['source_segment_id']+'_'+str(i),
                                 'points_px':[a.tolist(),b.tolist()]})
                continue
            samples=a+(b-a)*np.linspace(0,1,7)[:,None]
            if sample_region(allowed,samples).mean()>=.6:
                # A wide proximity band alone admitted internal contacts where
                # they approach the exterior near the right wall. The outline
                # itself must separate the union on its own normal, at less
                # than one pixel, throughout most of this native segment.
                normal=np.array([-d[1],d[0]])/length
                probes=a+(b-a)*np.linspace(.1,.9,9)[:,None]
                local=sample_region(region,probes+normal*.75)!=sample_region(region,probes-normal*.75)
                near_wall=any(min(abs(a[0]-wall),abs(b[0]-wall))<=40 for wall in (roi[0],roi[2]))
                # This tighter preparation is local to the frame. Elsewhere
                # native stroke/fill offsets need the existing wider tests;
                # narrowing those tests would replace genuine fault tips.
                if near_wall and local.mean()<.8:
                    rejected_internal.append({'source_segment_id':source['source_segment_id']+'_'+str(i),
                                              'points_px':[a.tolist(),b.tolist()],
                                              'normal_interface_support':float(local.mean())})
                    continue
                edges.append({'id':source['source_segment_id']+'_'+str(i),'points_px':[a.tolist(),b.tolist()]})
    sources=references+edges
    # Restore genuine vector edges up to their endpoint; do not restore any
    # wall-following segment or infer a missing endpoint from frame pixels.
    edge_restorations=[s for s in edges if any(min(abs(p[0]-wall) for p in s['points_px'])<=40 for wall in (roi[0],roi[2]))]
    target |= draw_sources(edge_restorations,image.size)
    boundary=grow(target,math.ceil(options['boundary_tolerance_px']))
    return sources,region,boundary,cal,roi,{'layer_polygon_count':len(included),'source_boundary_count':len(references),
             'frame_px':roi,'frame_guard_half_width_px':3.,'frame_segments_excluded':excluded,
             'strict_outline_frame_neighborhood_px':40.,
             'nearby_internal_segments_rejected':len(rejected_internal),'rejected_internal_segments':rejected_internal,
             'preparation':'PDF layer polygons without RGB classification; 3x3 median removes subpixel fill seams; target components seeded by prepared basal strokes; frame-following segments removed and native outline normals checked at 0.75 px',
             'scope':'Yu Fig.9e adapter; a new paper requires its own target-boundary preparation.'}


def prepare_generic(config,base,image,options,cal):
    roi=np.asarray(config['roi_px'],dtype=float)
    if roi.shape!=(4,) or not np.isfinite(roi).all() or roi[0]<0 or roi[1]<0 or roi[2]>=image.width or roi[3]>=image.height or roi[0]>=roi[2] or roi[1]>=roi[3]:
        raise ValueError('roi_px must be inside the source image.')
    if not config.get('sediment_mask'):
        raise ValueError('新逻辑需要沉积区标识图 sediment_mask：白色为沉积区，黑色为非沉积区；不能仅凭边界墨迹判断。')
    if config.get('frame_px') is not None:
        validate_frame(config['frame_px'],float(config.get('frame_margin_px',3)),image.size)
    mask=Image.open(locate(base,config['sediment_mask'])).convert('L')
    if mask.size!=image.size:raise ValueError('Sediment region mask size differs from source image.')
    region=np.asarray(mask)>=128
    if config.get('sediment_foreground','light')=='dark':region=~region
    sources=[];excluded_frame=[]
    if config['mode']=='vector-candidates':
        entries=json.loads(locate(base,config['candidates']).read_text(encoding='utf-8-sig'))['boundaries'];ids=set()
        for i,item in enumerate(entries):
            points=np.asarray(item['points_px'],dtype=float);sid=item.get('id',f'S{i+1:02d}')
            if points.ndim!=2 or points.shape[1]!=2 or len(points)<2 or not np.isfinite(points).all():raise ValueError('Invalid candidate polyline.')
            if sid in ids:raise ValueError('Candidate IDs must be unique.')
            ids.add(sid);sources.append({'id':sid,'points_px':points.tolist(),'preferred':True,
                                        'coordinate_origin':item.get('coordinate_origin','user_prepared'),
                                        'mandatory_points_px':item.get('mandatory_points_px',[]) if config.get('auto_report') else []})
        if not sources:raise ValueError('No candidate boundaries supplied.')
        if config.get('frame_px') is not None and not config.get('auto_frame_exclusion_mask'):
            sources,excluded_frame=remove_frame_segments(sources,config['frame_px'],float(config.get('frame_margin_px',3)))
            if not sources:raise ValueError('Only frame segments remain; check target candidates.')
        ink=draw_sources(sources,image.size)
    else:
        ink_image=Image.open(locate(base,config['boundary_mask'])).convert('L')
        if ink_image.size!=image.size:raise ValueError('Boundary mask size differs from source image.')
        ink=np.asarray(ink_image)<config.get('mask_threshold',128)
        if config.get('mask_foreground','dark')=='light':ink=~ink
        excluded=Image.new('L',image.size);draw=ImageDraw.Draw(excluded)
        exclusions=config.get('exclusions',{})
        for polygon in exclusions.get('polygons_px',[]):draw.polygon([tuple(p) for p in polygon],fill=255)
        for line in exclusions.get('lines_px',[]):draw.line([tuple(p) for p in line['points']],fill=255,width=max(1,round(line['width_px'])))
        ink &= np.asarray(excluded)==0
        if config.get('exclude_mask'):
            extra=Image.open(locate(base,config['exclude_mask'])).convert('L')
            if extra.size!=image.size:raise ValueError('Exclusion mask size differs from source image.')
            ink &= np.asarray(extra)<128
        if config.get('auto_frame_exclusion_mask'):
            frame_image=Image.open(locate(base,config['auto_frame_exclusion_mask'])).convert('L')
            if frame_image.size!=image.size:raise ValueError('Frame ink mask size differs from source image.')
            ink &= np.asarray(frame_image)<128
        elif config.get('frame_px') is not None:
            ink &= ~frame_guard_mask(image.size,config['frame_px'],float(config.get('frame_margin_px',3)))
    return sources,region,grow(ink,math.ceil(options['boundary_tolerance_px'])),cal,roi.tolist(),{
        'preparation':'user-prepared target boundaries and explicit sediment region mask',
        'frame_px':config.get('frame_px'),'frame_guard_half_width_px':float(config.get('frame_margin_px',3)),
        'frame_segments_excluded':excluded_frame,
        'frame_exclusion_mode':'detected_frame_ink' if config.get('auto_frame_exclusion_mask') else 'guard_band'},ink


def nearest_connections(nodes,region,boundary,options,excluded=None):
    groups=defaultdict(list)
    for node in nodes:groups[round(node['pixel_x'],7)].append(node)
    xs=sorted(groups);edges=[];attempts=[];pending=[];incoming=set();outgoing=set()
    def blocked(a,b):
        return crosses_exclusion(excluded,(a['pixel_x'],a['pixel_y']),(b['pixel_x'],b['pixel_y']))
    def pair(left,right,kind):
        candidates=sorted((math.hypot(a['pixel_x']-b['pixel_x'],a['pixel_y']-b['pixel_y']),a['node_id'],b['node_id'],a,b)
                          for a in left for b in right if a['node_id']!=b['node_id'])
        for _,aid,bid,a,b in candidates:
            if aid in outgoing or bid in incoming or blocked(a,b):continue
            result=validate_link([a['pixel_x'],a['pixel_y']],[b['pixel_x'],b['pixel_y']],region,boundary,options)
            record=dict(from_node=aid,to_node=bid,connection_kind=kind,**result);attempts.append(record)
            if result['accepted']:
                edges.append(dict(record,status='validated'));outgoing.add(aid);incoming.add(bid)
        for a in left:
            if a['node_id'] in outgoing or not right:continue
            b=min(right,key=lambda b:math.hypot(a['pixel_x']-b['pixel_x'],a['pixel_y']-b['pixel_y']))
            if blocked(a,b):continue
            pending.append({'from_node':a['node_id'],'to_node':b['node_id'],'status':'pending_review','reason':'no_valid_nearest_connection'})
        for b in right:
            if b['node_id'] in incoming or not left:continue
            a=min(left,key=lambda a:math.hypot(a['pixel_x']-b['pixel_x'],a['pixel_y']-b['pixel_y']))
            if blocked(a,b):continue
            pending.append({'from_node':a['node_id'],'to_node':b['node_id'],'status':'pending_review','reason':'unmatched_candidate'})
    # Coincident vertical edges may legitimately contribute several points on
    # one ray. Only adjacent points whose joining edge passes validation link.
    for x in xs:
        group=sorted(groups[x],key=lambda n:n['pixel_y'])
        for a,b in zip(group[:-1],group[1:]):
            if blocked(a,b):continue
            result=validate_link([x,a['pixel_y']],[x,b['pixel_y']],region,boundary,options)
            if result['accepted']:
                edges.append(dict(from_node=a['node_id'],to_node=b['node_id'],connection_kind='same_trace_vertical',status='validated',**result))
                outgoing.add(a['node_id']);incoming.add(b['node_id'])
    for a,b in zip(xs[:-1],xs[1:]):
        if b-a<=options['maximum_trace_gap_px']:pair(groups[a],groups[b],'adjacent_trace_nearest')
        # A missing trace interval is a chain break, not evidence for a line.
        # Do not draw a red diagonal between unrelated components; reviewers
        # can explicitly pair endpoints later when the source image supports it.
    unique={tuple(sorted((p['from_node'],p['to_node']))):p for p in pending}
    pending=[p for p in unique.values() if not any({p['from_node'],p['to_node']}=={e['from_node'],e['to_node']} for e in edges)]
    return edges,attempts,pending


def assign_chains(nodes,edges,pending):
    by_id={n['node_id']:n for n in nodes};next_node={e['from_node']:e['to_node'] for e in edges};previous={e['to_node'] for e in edges}
    visited=set();ordered=[];chains=[]
    for first in [n for n in nodes if n['node_id'] not in previous]+nodes:
        if first['node_id'] in visited:continue
        chain=[];node=first
        while node['node_id'] not in visited:
            visited.add(node['node_id']);chain.append(node)
            if node['node_id'] not in next_node:break
            node=by_id[next_node[node['node_id']]]
        ident=f'C{len(chains)+1:03d}';chains.append([n['node_id'] for n in chain])
        for n in chain:n['polyline_id']=ident
        ordered.extend(chain)
    review={p[key] for p in pending for key in ('from_node','to_node')}
    for n in ordered:n['needs_review']=n['node_id'] in review
    return ordered,chains


def add_display_metadata(graph,excluded=None):
    """Summarise review runs and bridge only short display gaps.

    Core validated/pending edges are not changed.  The extra bridges make a
    visually continuous candidate across short raster/fault interruptions,
    while their ``display_only`` flag prevents them from becoming geological
    evidence or exported topology.  One marker per connected review run avoids
    painting hundreds of consecutive red circles over the same interval.
    """
    nodes={n['node_id']:n for n in graph.get('nodes',[])}
    if not nodes:
        graph['review_regions']=[];graph['display_bridges']=[];return graph
    links=list(graph.get('edges',[]))+list(graph.get('pending',[]))
    parent={key:key for key in nodes}
    def root(key):
        while parent[key]!=key:
            parent[key]=parent[parent[key]];key=parent[key]
        return key
    def union(a,b):
        a,b=root(a),root(b)
        if a!=b:parent[b]=a
    degree=defaultdict(int)
    for edge in links:
        a,b=edge.get('from_node'),edge.get('to_node')
        if a in nodes and b in nodes:
            union(a,b);degree[a]+=1;degree[b]+=1
    span=max(n['pixel_x'] for n in nodes.values())-min(n['pixel_x'] for n in nodes.values())
    limit=max(12.,min(120.,span*.08));bridges=[]
    allow_display_bridges=not (graph.get('automatic_preparation') or {}).get('visible_stroke_only')
    while allow_display_bridges:
        components=defaultdict(list)
        for key in nodes:components[root(key)].append(key)
        if len(components)<=1:break
        candidates={};ranges={}
        for component,keys in components.items():
            endpoints=[key for key in keys if degree[key]<=1] or keys
            extrema=[]
            for selector in (lambda k:nodes[k]['pixel_x'],lambda k:-nodes[k]['pixel_x'],lambda k:nodes[k]['pixel_y'],lambda k:-nodes[k]['pixel_y']):
                extrema.append(min(endpoints,key=selector))
            candidates[component]=list(dict.fromkeys(extrema));ranges[component]=(min(nodes[key]['pixel_x'] for key in keys),max(nodes[key]['pixel_x'] for key in keys))
        best=None
        groups=list(components)
        for i,a in enumerate(groups):
            for b in groups[i+1:]:
                left,right=(a,b) if ranges[a][1]<=ranges[b][0] else (b,a)
                horizontal_gap=ranges[right][0]-ranges[left][1]
                aligned=0<=horizontal_gap<=max(12.,span*.012)
                left_edge=max(components[left],key=lambda key:nodes[key]['pixel_x']);right_edge=min(components[right],key=lambda key:nodes[key]['pixel_x'])
                pairs=[(left_edge,right_edge)] if aligned else [(aid,bid) for aid in candidates[a] for bid in candidates[b]]
                for aid,bid in pairs:
                        an,bn=nodes[aid],nodes[bid];distance=math.hypot(an['pixel_x']-bn['pixel_x'],an['pixel_y']-bn['pixel_y'])
                        if distance>limit and not aligned:continue
                        if crosses_exclusion(excluded,(an['pixel_x'],an['pixel_y']),(bn['pixel_x'],bn['pixel_y'])):continue
                        value=(0 if aligned else 1,horizontal_gap if aligned else distance,distance,aid,bid)
                        if best is None or value<best:best=value
        if best is None:break
        aligned,_,distance,a,b=best
        if nodes[a]['pixel_x']>nodes[b]['pixel_x']:(a,b)=(b,a)
        bridges.append(dict(from_node=a,to_node=b,status='pending_review',reason='short_horizontal_gap' if aligned==0 else 'short_display_gap',
                            connection_kind='display_only_short_gap',display_only=True,length_px=round(distance,6)))
        degree[a]+=1;degree[b]+=1;union(a,b)
    graph['display_bridges']=bridges

    review={key for key,node in nodes.items() if node.get('needs_review')}
    review_parent={key:key for key in review}
    def review_root(key):
        while review_parent[key]!=key:
            review_parent[key]=review_parent[review_parent[key]];key=review_parent[key]
        return key
    def review_union(a,b):
        a,b=review_root(a),review_root(b)
        if a!=b:review_parent[b]=a
    for edge in links+bridges:
        a,b=edge.get('from_node'),edge.get('to_node')
        if a in review and b in review:review_union(a,b)
    by_chain=defaultdict(list)
    for key in review:by_chain[nodes[key].get('polyline_id','')].append(key)
    for keys in by_chain.values():
        keys.sort(key=lambda key:(nodes[key]['pixel_x'],nodes[key]['pixel_y']))
        for a,b in zip(keys[:-1],keys[1:]):
            an,bn=nodes[a],nodes[b]
            if math.hypot(an['pixel_x']-bn['pixel_x'],an['pixel_y']-bn['pixel_y'])<=6:review_union(a,b)
    regions=defaultdict(list)
    for key in review:regions[review_root(key)].append(key)
    result=[]
    for index,keys in enumerate(sorted(regions.values(),key=lambda values:min(nodes[k]['pixel_x'] for k in values)),1):
        ordered=sorted(keys,key=lambda key:(nodes[key]['pixel_x'],nodes[key]['pixel_y']));representative=ordered[len(ordered)//2]
        reasons=sorted({reason for key in keys for reason in nodes[key].get('review_reasons',[])})
        ident=f'R{index:04d}'
        for key in keys:nodes[key]['review_marker']=key==representative;nodes[key]['review_region_id']=ident
        result.append(dict(review_region_id=ident,representative_node_id=representative,point_count=len(keys),
                           from_node=ordered[0],to_node=ordered[-1],review_reasons=reasons))
    for key in set(nodes)-review:nodes[key]['review_marker']=False;nodes[key].pop('review_region_id',None)
    graph['review_regions']=result
    return graph


def physical(p,cal):
    tf=cal['form_to_screenshot'];fx=(p[0]-tf['tx'])/tf['sx'];fy=(p[1]-tf['ty'])/tf['sy']
    calibrated=cal.get('physical_calibrated',True);provenance=cal.get('image_provenance',{});origin=provenance.get('crop_origin_px',[0,0])
    result={'distance_km':(fx-cal['form_left_x'])*cal['distance_km_per_form_unit'] if calibrated else None,
            'depth_km':(fy-cal['form_zero_depth_y'])*cal['depth_km_per_form_unit'] if calibrated else None,
            'relative_x_px':p[0]-(cal['form_left_x']*tf['sx']+tf['tx']),
            'relative_y_px':p[1]-(cal['form_zero_depth_y']*tf['sy']+tf['ty']),
            'source_pixel_x':p[0]+origin[0],'source_pixel_y':p[1]+origin[1],'form_x':fx,'form_y':fy}
    if provenance.get('render_dpi'):
        result.update(rendered_page_x_pt=result['source_pixel_x']*72/provenance['render_dpi'],
                      rendered_page_y_pt=result['source_pixel_y']*72/provenance['render_dpi'],pdf_page=provenance.get('pdf_page'))
    return result


def run(config,base,out,calibration):
    image=Image.open(locate(base,config['image'])).convert('RGB');options=dict(DEFAULTS,**config.get('validation',{}))
    for key,value in options.items():
        if not isinstance(value,(int,float)) or not math.isfinite(value) or value<=0:raise ValueError('Invalid validation option: '+key)
    if options['minimum_interface_support']>1:raise ValueError('minimum_interface_support must be <= 1.')
    if config['mode']=='yu-fig9e':
        sources,region,boundary,cal,roi,info=prepare_pdf(config,base,image,options);ink=None
    else:
        sources,region,boundary,cal,roi,info,ink=prepare_generic(config,base,image,options,calibration(config))
    path=config.get('auto_annotation_exclusion_mask')
    excluded=load_exclusion(locate(base,path)) if path else None
    if excluded is not None and excluded.shape!=region.shape:
        raise ValueError('注释排除区域与剖面图的尺寸不一致。')
    step=float(config.get('step_px',1))
    if not math.isfinite(step) or step<=0:raise ValueError('step_px must be positive.')
    if not sources and not step.is_integer():raise ValueError('Raster step_px must be an integer.')
    for source in sources:
        source['_min_x']=min(p[0] for p in source['points_px']);source['_max_x']=max(p[0] for p in source['points_px'])
    regular=np.unique(np.r_[roi[0],np.arange(math.ceil(roi[0]),math.floor(roi[2])+1e-9,step)])
    endpoints=[dict(pixel_x=float(p[0]),pixel_y=float(p[1]),source_segment_id=s['id'],normal=None,
                    kind='estimated_centerline_endpoint' if config.get('auto_report') else 'source_endpoint',preferred=True,source_path_id=s.get('source_path_id',''),
                    source_subpath_id=s.get('source_subpath_id','')) for s in sources if s.get('preferred') for p in (s['points_px'][0],s['points_px'][-1])
               if roi[0]-1e-7<=p[0]<=roi[2]+1e-7 and roi[1]-1e-7<=p[1]<=roi[3]+1e-7]
    endpoints.extend(dict(pixel_x=float(p[0]),pixel_y=float(p[1]),source_segment_id=s['id'],normal=None,
                          kind='estimated_centerline_corner',preferred=True)
                     for s in sources for p in s.get('mandatory_points_px',[])
                     if roi[0]<=p[0]<=roi[2] and roi[1]<=p[1]<=roi[3])
    extremes=[]
    if sources:extremes=[max(roi[0],min(s['_min_x'] for s in sources)),min(roi[2],max(s['_max_x'] for s in sources))]
    xs=np.unique(np.r_[regular,[p['pixel_x'] for p in endpoints],extremes])
    all_rows=[];nodes=[];summary=[];endpoint_audit=[];node_lookup={}
    for trace,x in enumerate(xs,1):
        active=[s for s in sources if s['_min_x']-1e-8<=x<=s['_max_x']+1e-8]
        hits=all_vector_hits(active,x,roi[1],roi[3]) if sources else raster_hits(ink,x,roi[1],roi[3])
        in_frame_guard=any(abs(x-wall)<=info.get('frame_guard_half_width_px',3) for wall in
                           (info['frame_px'][0],info['frame_px'][2])) if info.get('frame_px') is not None else False
        adjusted_tip=False
        if info.get('frame_px') is not None:
            for tip in config.get('auto_report',{}).get('micro_bend_cleanup',{}).get('visible_tip_adjustments',[]):
                old,new=tip['before_px'],tip['after_px']
                if min(abs(old[0]-wall) for wall in (info['frame_px'][0],info['frame_px'][2]))<=7 and min(old[0],new[0])-1e-7<=x<=max(old[0],new[0])+1e-7:
                    adjusted_tip=True
        if sources and not hits and config['mode']=='yu-fig9e' and not in_frame_guard:
            # A raster fallback is used only for a genuine target interface
            # when PDF path rounding leaves no vector crossing on this ray.
            tight=np.asarray(Image.fromarray(boundary.astype('uint8')*255).filter(ImageFilter.MinFilter(7)))>0
            hits=raster_hits(tight,x,roi[1],roi[3])
            for hit in hits:hit['kind']='region_boundary_fallback'
        # In this PDF adapter the original basal stroke is a second rendering
        # of the same layer edge. Prefer its center to the duplicate fill edge.
        if config['mode']=='yu-fig9e':
            preferred=[p for p in hits if p.get('preferred') and
                       point_is_interface(region,[p['pixel_x'],p['pixel_y']],options,p.get('normal'))]
            hits=[p for p in hits if p.get('preferred') or not any(abs(p['pixel_y']-q['pixel_y'])<=2.5 for q in preferred)]
        hits.extend(p for p in endpoints if abs(p['pixel_x']-x)<1e-7)
        unique={}
        for hit in sorted(hits,key=lambda h:h['kind'] in ('source_endpoint','estimated_centerline_endpoint','estimated_centerline_corner')):
            unique[(round(hit['pixel_x'],7),round(hit['pixel_y'],7))]=hit
        accepted=0
        for intersection,hit in enumerate(sorted(unique.values(),key=lambda h:h['pixel_y']),1):
            p=[hit['pixel_x'],hit['pixel_y']]
            occluded=excluded is not None and bool(sample_region(excluded,[p])[0])
            valid=not occluded and point_is_interface(region,p,options,hit.get('normal')) and bool(sample_region(boundary,[p])[0])
            row={k:v for k,v in hit.items() if k not in ('normal','preferred','kind')}
            row.update(trace_id=trace,intersection_id=intersection,point_kind=hit['kind'],
                       status='excluded_annotation' if occluded else 'valid_interface' if valid else 'rejected_no_region_transition',**physical(p,cal))
            if valid:
                key=(round(p[0],7),round(p[1],7))
                if key not in node_lookup:
                    node=dict(row,node_id=f'N{len(nodes)+1:06d}',point_id=len(nodes)+1,
                              incoming_edge_kind='validated_interface',connector_id='')
                    node['depth_m']=node['depth_km']*1000 if node['depth_km'] is not None else None
                    if config.get('auto_report'):node['automatic_estimate']=True
                    nodes.append(node);node_lookup[key]=node
                row['node_id']=node_lookup[key]['node_id'];accepted+=1
            all_rows.append(row)
            if hit['kind'] in ('source_endpoint','estimated_centerline_endpoint','estimated_centerline_corner'):endpoint_audit.append(dict(row))
        if not unique:all_rows.append({'trace_id':trace,'pixel_x':float(x),
                                      'status':'excluded_adjusted_visible_tip' if adjusted_tip else 'excluded_frame_no_candidate' if in_frame_guard else 'no_candidate_intersection'})
        summary.append({'trace_id':trace,'pixel_x':float(x),'candidate_intersection_count':len(unique),
                        'valid_intersection_count':accepted,'regular_trace':bool(np.any(np.abs(regular-x)<1e-7)),
                        'frame_guard':in_frame_guard,'adjusted_visible_tip':adjusted_tip})
    if len(nodes)<2:raise ValueError('Fewer than two valid interface points; check target boundaries and sediment mask.')
    options['maximum_trace_gap_px']=max(options['maximum_trace_gap_px'],step*1.1)
    edges,attempts,pending=nearest_connections(nodes,region,boundary,options,excluded)
    nodes,chains=assign_chains(nodes,edges,pending)
    pending_ids={p[key] for p in pending for key in ('from_node','to_node')}
    for node in nodes:node['review_reasons']=['connection_unconfirmed'] if node['node_id'] in pending_ids else []
    if config.get('auto_uncertain_mask'):
        uncertain=np.asarray(Image.open(locate(base,config['auto_uncertain_mask'])))>=128
        contact=np.asarray(Image.open(locate(base,config['auto_frame_contact_mask'])))>=128 if config.get('auto_frame_contact_mask') else np.zeros_like(uncertain)
        for node in nodes:
            p=[[node['pixel_x'],node['pixel_y']]]
            node['region_needs_review']=bool(sample_region(uncertain,p)[0])
            if bool(sample_region(contact,p)[0]):node['review_reasons'].append('frame_contact')
            elif node['region_needs_review']:node['review_reasons'].append('thin_ink_near_interface')
            node['needs_review'] |= node['region_needs_review']
            for fault in config.get('auto_report',{}).get('fault_junctions',[]):
                for endpoint in fault['endpoints']:
                    if not fault.get('applied') and math.dist(p[0],endpoint['point_px'])<=3:
                        node['review_reasons'].append(endpoint.get('reason') or fault.get('not_applied_reason') or 'fault_fit_unresolved')
                        node['region_needs_review']=node['needs_review']=True
            node['review_reasons']=list(dict.fromkeys(node['review_reasons']))
    assert len({n['node_id'] for n in nodes})==len(node_lookup),'A valid point was lost during connection.'
    for row in endpoint_audit:
        if row['status']=='valid_interface':assert row['node_id'] in {n['node_id'] for n in nodes}
    graph={'algorithm':VERSION,'nodes':nodes,'edges':edges,'pending':pending,'chains':chains,'calibration':cal,
           'review_reason_labels':REVIEW_REASONS,
           'validation':options,'name':config.get('name','沉积底界'),'restoration_stage':config.get('restoration_stage',''),
           'automatic_preparation':config.get('auto_report'),'image_provenance':config.get('image_provenance',{})}
    add_display_metadata(graph,excluded)
    table(out/'all_intersections.csv',all_rows,['trace_id','intersection_id','status','node_id','pixel_x','pixel_y'])
    table(out/'trace_summary.csv',summary,['trace_id','pixel_x','candidate_intersection_count','valid_intersection_count'])
    table(out/'bottom_points.csv',nodes,['node_id','polyline_id','point_id','pixel_x','pixel_y','distance_km','depth_km','point_kind','needs_review'])
    table(out/'bottom_continuous.csv',nodes,['polyline_id','point_id','pixel_x','pixel_y','distance_km','depth_km'])
    table(out/'connections.csv',edges,['from_node','to_node','status','support','length_px'])
    table(out/'connection_attempts.csv',attempts,['from_node','to_node','accepted','reason','support'])
    table(out/'unresolved_connections.csv',pending,['from_node','to_node','status','reason'])
    table(out/'endpoint_audit.csv',endpoint_audit,['source_segment_id','pixel_x','pixel_y','status','node_id'])
    Image.fromarray(region.astype('uint8')*255).save(out/'sediment_region_mask.png')
    Image.fromarray(np.where(boundary,0,255).astype('uint8')).save(out/'prepared_boundary_mask.png')
    if info.get('frame_px') is not None:
        if config.get('auto_frame_exclusion_mask'):
            Image.open(locate(base,config['auto_frame_exclusion_mask'])).convert('L').save(out/'frame_guard_mask.png')
        else:Image.fromarray(frame_guard_mask(image.size,info['frame_px'],info['frame_guard_half_width_px']).astype('uint8')*255).save(out/'frame_guard_mask.png')
    write_json(out/'frame_exclusion_audit.json',{'frame_px':info.get('frame_px'),
               'guard_half_width_px':info.get('frame_guard_half_width_px'),
               'excluded_segments':info.get('frame_segments_excluded',[]),
               'nearby_internal_segments_rejected':info.get('nearby_internal_segments_rejected',0),
               'rejected_internal_segments':info.get('rejected_internal_segments',[]),
               'mode':info.get('frame_exclusion_mode','guard_band'),
               'rule':'Automatic raster excludes only detected frame ink; generic masks retain the declared guard band. No extrapolation behind occluding frame ink.'})
    image.save(out/'source_preview.png');write_json(out/'graph.json',graph)
    render(image,graph,out)
    regular_summary=[r for r in summary if r['regular_trace']]
    meta={'algorithm':VERSION,'regular_trace_count':len(regular_summary),
          'regular_detected_count':sum(r['valid_intersection_count']>0 for r in regular_summary),
          'regular_missing_count':sum(r['valid_intersection_count']==0 for r in regular_summary),
          'frame_excluded_trace_count':sum(r['valid_intersection_count']==0 and r['frame_guard'] and not r['adjusted_visible_tip'] for r in regular_summary),
          'adjusted_visible_tip_trace_count':sum(r['valid_intersection_count']==0 and r['adjusted_visible_tip'] for r in regular_summary),
          'unexplained_missing_trace_count':sum(r['valid_intersection_count']==0 and not r['frame_guard'] and not r['adjusted_visible_tip'] for r in regular_summary),
          'multi_intersection_trace_count':sum(r['valid_intersection_count']>1 for r in regular_summary),
          'valid_point_count':len(nodes),'continuous_point_count':len(nodes),'validated_connection_count':len(edges),
          'pending_connection_count':len(pending),'polyline_count':len(chains),'constructed_point_count':0,
          'endpoint_candidate_count':len(endpoint_audit),'valid_endpoint_count':sum(r['status']=='valid_interface' for r in endpoint_audit),
          'all_valid_points_preserved':True,'validation':options,'calibration':cal,
          'physical_calibrated':cal.get('physical_calibrated',True),'coordinate_units':cal.get('coordinate_units','km'),
          'image_provenance':config.get('image_provenance',{}),'automatic_preparation':config.get('auto_report'),
          'distance_range_km':[min(n['distance_km'] for n in nodes),max(n['distance_km'] for n in nodes)] if cal.get('physical_calibrated',True) else None,
          'depth_range_km':[min(n['depth_km'] for n in nodes),max(n['depth_km'] for n in nodes)] if cal.get('physical_calibrated',True) else None,
          'geographic_start':config.get('geographic_start',{'longitude':None,'latitude':None}),
          'review_status':'awaiting_visual_review','preparation':info,
          'limits':['All crossings of prepared target boundaries are tested; unseen or unprepared horizons cannot be inferred.',
                    'Either region orientation is eligible. Target preparation excludes unrelated top surfaces.',
                    'Links that fail validation remain pending; disconnected points are retained without forced interpolation.',
                    'Distances for nearest pairing and validation thresholds are in original image pixels.']}
    write_json(out/'metadata.json',meta)
    return meta


def render(image,graph,out):
    nodes={n['node_id']:n for n in graph['nodes']};overlay=image.copy();draw=ImageDraw.Draw(overlay)
    for edge in graph['edges']:
        a,b=(nodes[edge[k]] for k in ('from_node','to_node'));points=[(a['pixel_x'],a['pixel_y']),(b['pixel_x'],b['pixel_y'])]
        draw.line(points,fill='white',width=5);draw.line(points,fill='#00afe1',width=2)
    for edge in graph['pending']+graph.get('display_bridges',[]):
        a,b=(nodes[edge[k]] for k in ('from_node','to_node'));p=np.array([a['pixel_x'],a['pixel_y']]);q=np.array([b['pixel_x'],b['pixel_y']]);length=np.linalg.norm(q-p)
        for start in np.arange(0,max(length,1),8):
            draw.line([tuple(p+(q-p)*min(start/max(length,1e-9),1)),tuple(p+(q-p)*min((start+4)/max(length,1e-9),1))],fill='#e43b48',width=2)
    for node in graph['nodes']:
        if node.get('position_review_marker',node.get('review_marker',node.get('needs_review',False))):
            x,y=node['pixel_x'],node['pixel_y'];draw.ellipse([x-3,y-3,x+3,y+3],outline='#e43b48',width=1)
    overlay.save(out/'bottom_overlay.png')
    stream=BytesIO();image.save(stream,format='JPEG',quality=95)
    data='data:image/jpeg;base64,'+base64.b64encode(stream.getvalue()).decode()
    template=Path(__file__).with_name('validated_review.html').read_text(encoding='utf-8')
    script=json.dumps(graph,ensure_ascii=False,separators=(',',':')).replace('<','\\u003c')
    (out/'bottom_review.html').write_text(template.replace('__GRAPH__',script).replace('__IMAGE__',data),encoding='utf-8')
    cal=graph['calibration'];unit='km' if cal.get('physical_calibrated',True) else 'px'
    xfield,yfield=('distance_km','depth_km') if unit=='km' else ('relative_x_px','relative_y_px')
    dist=[n[xfield] for n in nodes.values()];depth=[n[yfield] for n in nodes.values()]
    lo,hi=min(dist),max(dist);top,bottom=min(depth),max(depth)
    def project(n):return 60+(n[xfield]-lo)/max(hi-lo,1e-9)*1080,40+(n[yfield]-top)/max(bottom-top,1e-9)*310
    lines=[]
    for key,color,dash in [('edges','#008eae',''),('pending','#e43b48','stroke-dasharray="4 3"')]:
        for edge in graph[key]:
            a,b=(project(nodes[edge[k]]) for k in ('from_node','to_node'))
            lines.append(f'<line x1="{a[0]:.3f}" y1="{a[1]:.3f}" x2="{b[0]:.3f}" y2="{b[1]:.3f}" stroke="{color}" {dash}/>')
    svg=f'<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="410"><rect width="100%" height="100%" fill="white"/>{"".join(lines)}<text x="60" y="390">X {lo:.3f}–{hi:.3f} {unit}; Y {top:.3f}–{bottom:.3f} {unit} (down). Red: pending connection.</text></svg>'
    (out/'bottom_depth.svg').write_text(svg,encoding='utf-8')
