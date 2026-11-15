"""Subpixel label midlines and bounded, local fault junction estimates.

These are estimates from the raster image, never original PDF endpoints.
No dip direction, deepest-point selection or prescribed ink color is used.
"""
from collections import defaultdict
import numpy as np


def contours(field, target, floor, excluded):
    """March zero crossings only where sediment meets bottom-connected air.

    Grid edges share a key, so adjacent cells join without nearest-point
    shortcuts. A saddle uses the mean sign (positive means sediment).
    """
    h,w=field.shape
    eligible=(target[:-1,:-1]|target[1:,:-1]|target[:-1,1:]|target[1:,1:])
    eligible &= (floor[:-1,:-1]|floor[1:,:-1]|floor[:-1,1:]|floor[1:,1:])
    eligible &= ~(excluded[:-1,:-1]|excluded[1:,:-1]|excluded[:-1,1:]|excluded[1:,1:])
    vertices={};edges=[];neighbors=defaultdict(list)
    for y,x in zip(*np.where(eligible)):
        p=[(x,y),(x+1,y),(x+1,y+1),(x,y+1)]
        v=[float(field[b,a]) for a,b in p]
        keys=[('h',int(x),int(y)),('v',int(x+1),int(y)),('h',int(x),int(y+1)),('v',int(x),int(y))]
        hit={}
        for i,j in ((0,1),(1,2),(2,3),(3,0)):
            if (v[i]>0)==(v[j]>0):continue
            t=v[i]/(v[i]-v[j]);key=keys[i]
            vertices[key]=np.array(p[i],float)+t*(np.array(p[j])-p[i]);hit[i]=key
        if len(hit)==2:pairs=[list(hit)]
        elif len(hit)==4:
            # Preserve the sign topology; do not connect opposite branches.
            pairs=[(0,1),(2,3)] if (v[0]>0)==(sum(v)>0) else [(0,3),(1,2)]
        else:continue
        for a,b in pairs:
            ka,kb=hit[a],hit[b];index=len(edges);edges.append((ka,kb))
            neighbors[ka].append(index);neighbors[kb].append(index)
    visited=set();paths=[]
    for first in [k for k in neighbors if len(neighbors[k])!=2]+list(neighbors):
        for initial in neighbors[first]:
            if initial in visited:continue
            points=[vertices[first]];key=first;edge=initial
            while edge not in visited:
                visited.add(edge);a,b=edges[edge];key=b if key==a else a;points.append(vertices[key])
                choices=[i for i in neighbors[key] if i not in visited]
                if len(neighbors[key])!=2 or not choices:break
                edge=choices[0]
            if len(points)>1:
                points=np.asarray(points)
                if tuple(points[0])>tuple(points[-1]):points=points[::-1]
                paths.append(points)
    return sorted(paths,key=lambda a:(a[0,0],a[0,1]))


def fit_line(points):
    """Robust local orthogonal fit; reject short or visibly curved evidence."""
    points=np.asarray(points,float)
    if len(points)<5:return None
    selected=points
    for _ in range(2):
        center=selected.mean(0);_,_,v=np.linalg.svd(selected-center,full_matrices=False);direction=v[0]
        distances=np.abs((points-center)@np.array([-direction[1],direction[0]]))
        selected=points[distances<=max(.5,float(np.quantile(distances,.8)))]
        if len(selected)<5:return None
    residual=float(np.sqrt(np.mean(((selected-center)@np.array([-direction[1],direction[0]]))**2)))
    span=float(np.ptp((selected-center)@direction))
    if span<4 or residual>1.:return None
    return center,direction,residual


def intersection(a,b):
    if a is None or b is None:return None
    matrix=np.column_stack([a[1],-b[1]])
    if abs(np.linalg.det(matrix))<.25:return None
    t=np.linalg.solve(matrix,b[0]-a[0])[0]
    return a[0]+t*a[1]


def at(mask,points):
    p=np.rint(points).astype(int);p[:,0]=p[:,0].clip(0,mask.shape[1]-1);p[:,1]=p[:,1].clip(0,mask.shape[0]-1)
    return mask[p[:,1],p[:,0]]


def simplify_indices(points,tolerance):
    """Bounded polyline simplification; the whole removed arc is checked.

    Distance is to the finite segment, so a collinear backwards hook cannot
    hide beyond an endpoint. This is not per-column deepest-point selection.
    """
    p=np.asarray(points,float);keep={0,len(p)-1};stack=[(0,len(p)-1)]
    while stack:
        a,b=stack.pop()
        if b<=a+1:continue
        d=p[b]-p[a];length2=float(d@d)
        t=np.clip((p[a+1:b]-p[a])@d/max(length2,1e-15),0,1)
        distance=np.linalg.norm(p[a+1:b]-(p[a]+t[:,None]*d),axis=1)
        k=int(np.argmax(distance))+a+1
        if distance[k-a-1]>tolerance:
            keep.add(k);stack.extend([(a,k),(k,b)])
    return sorted(keep)


def sustained_bend(points):
    """Detect a broad departure from the chord, independently of axis/dip.

    Sample by travelled distance and use a five-pixel median. An isolated
    one-pixel hook should disappear; a shallow arc lasting six pixels must
    retain its shape even when its amplitude is below the cleanup tolerance.
    """
    p=np.asarray(points,float);chord=p[-1]-p[0];length=np.linalg.norm(chord)
    if len(p)<3 or length<1e-8:return False
    s=np.r_[0,np.cumsum(np.linalg.norm(np.diff(p,axis=0),axis=1))]
    if s[-1]<8:return False
    grid=np.linspace(0,s[-1],max(2,int(np.ceil(s[-1]))+1))
    normal=np.array([-chord[1],chord[0]])/length
    offsets=np.interp(grid,s,(p-p[0])@normal)
    left=np.searchsorted(grid,grid-2.5);right=np.searchsorted(grid,grid+2.5,side='right')
    filtered=np.array([np.median(offsets[a:b]) for a,b in zip(left,right)])
    for sign in (1,-1):
        active=sign*filtered>.35
        bounds=np.flatnonzero(np.diff(np.r_[False,active,False].astype(int)))
        if any(grid[b-1]-grid[a]>=6 for a,b in zip(bounds[::2],bounds[1::2])):return True
    return False


def smooth_raster_path(points,maximum_shift=.5,validate_segment=None,excluded=None):
    """Local quadratic raster denoising with fixed ends and bounded movement.

    Fit in travelled-distance coordinates, never y(x). Stable sharp turns
    remain fixed; disconnected sources are never joined. Every proposed link
    must still pass the caller's original sediment-interface checks.
    """
    p=np.asarray(points,float);q=p.copy();audit=[]
    if len(p)<7:return q,audit
    s=np.r_[0,np.cumsum(np.linalg.norm(np.diff(p,axis=0),axis=1))]
    if s[-1]<8:return q,audit
    grid=np.linspace(0,s[-1],max(2,int(np.ceil(s[-1]*2))+1))
    sampled=np.column_stack([np.interp(grid,s,p[:,axis]) for axis in (0,1)])
    def position(t):return np.array([np.interp(t,s,p[:,axis]) for axis in (0,1)])
    def valid(a,b):
        if excluded is not None:
            sample=a+np.linspace(0,1,max(2,int(np.linalg.norm(b-a)*2)+1))[:,None]*(b-a)
            if at(excluded,sample).any():return False
        return validate_segment is None or validate_segment(a,b)
    caps=np.broadcast_to(np.asarray(maximum_shift,float),(len(p),))
    for i in range(1,len(p)-1):
        if min(s[i],s[-1]-s[i])<3:continue
        left=p[i]-position(max(0,s[i]-4));right=position(min(s[-1],s[i]+4))-p[i]
        cosine=float(left@right)/max(np.linalg.norm(left)*np.linalg.norm(right),1e-12)
        if cosine<np.cos(np.deg2rad(35)):continue
        a,b=np.searchsorted(grid,[s[i]-4,s[i]+4]);t=grid[a:b]-s[i]
        if len(t)<5:continue
        weights=np.maximum(0,1-(t/4)**2)**2
        matrix=np.column_stack([np.ones_like(t),t,t*t])*np.sqrt(weights)[:,None]
        fitted=np.linalg.lstsq(matrix,sampled[a:b]*np.sqrt(weights)[:,None],rcond=None)[0][0]
        tangent=left+right;normal=np.array([-tangent[1],tangent[0]])/max(np.linalg.norm(tangent),1e-12)
        delta=normal*np.clip((fitted-p[i])@normal,-caps[i],caps[i]);candidate=p[i]+delta
        if np.linalg.norm(delta)<.02 or excluded is not None and at(excluded,candidate[None])[0]:continue
        if not(valid(p[i-1],candidate) and valid(candidate,p[i+1])):continue
        q[i]=candidate
    # Individually valid moves can interact. Revert rather than force any
    # resulting unsupported edge; this also preserves excluded-frame guards.
    if validate_segment is not None or excluded is not None:
        while True:
            bad={i for a in range(len(q)-1) if not valid(q[a],q[a+1]) for i in (a,a+1) if np.linalg.norm(q[i]-p[i])>1e-9}
            if not bad:break
            for i in bad:q[i]=p[i]
    for i in np.flatnonzero(np.linalg.norm(q-p,axis=1)>.01):
        audit.append(dict(vertex_index=int(i),before_px=p[i].tolist(),after_px=q[i].tolist(),
                          shift_px=float(np.linalg.norm(q[i]-p[i])),maximum_shift_px=float(caps[i])))
    return q,audit


def clean_micro_bends(sources,evidence,excluded,tolerance=1.5,fixed_endpoints=()):
    """Remove raster microdetours everywhere in the prepared target sources.

    Simplification is local to ink/frame evidence. It preserves existing
    junction endpoints and sustained curvature. The larger noise allowance
    applies only at actual ink evidence, never to a whole neighboring arc.
    Near a frame, the last visible tip is projected onto the adjacent stable
    trace, without extending its along-trace extent or entering frame ink.
    Every altered arc is recorded; the raw candidates are saved by the caller.
    """
    result=[];audit=[];fixed={tuple(np.round(point,7)) for point in fixed_endpoints}
    degrees=defaultdict(int)
    for source in sources:
        for endpoint in (source['points_px'][0],source['points_px'][-1]):degrees[tuple(np.round(endpoint,7))]+=1
    for source in sources:
        p=np.asarray(source['points_px'],float).copy();original=p.copy()
        # A frame must not drag the last few pixels sideways. Fit only the
        # stable visible part before the tip, and project, never extrapolate.
        for reverse in (False,True):
            q=p[::-1].copy() if reverse else p.copy()
            if degrees[tuple(np.round(q[-1],7))]!=1:continue
            if tuple(np.round(q[-1],7)) in fixed:continue
            if not at(evidence,q[-1:])[0]:continue
            s=np.r_[0,np.cumsum(np.linalg.norm(np.diff(q,axis=0),axis=1))];back=s[-1]-s
            line=fit_line(q[(back>=4)&(back<=18)])
            if line is None:continue
            # Only a terminal near-straight stroke is eligible; a true
            # terminating bed/fault corner is not flattened into its neighbor.
            center,direction,_=line
            offsets=(q-center)@direction;projection=center+offsets[:,None]*direction
            band=back<=4
            shift=np.linalg.norm(projection[band]-q[band],axis=1)
            if not len(shift) or shift.max()>4. or at(excluded,projection[band]).any():continue
            if np.linalg.norm(q[-1]-projection[-1])<.05:continue
            q[band]=projection[band]
            audit.append({'source_id':source['id'],'kind':'visible_tip_alignment','before_px':p[::-1].tolist() if reverse else p.tolist(),
                          'after_tip_px':q[-1].tolist(),'maximum_shift_px':float(shift.max()),'tolerance_px':4.})
            p=q[::-1] if reverse else q
        selected=simplify_indices(p,tolerance);refined=[0];curve_anchors=set()
        for a,b in zip(selected[:-1],selected[1:]):
            arc=p[a:b+1];chord=p[b]-p[a]
            if b<=a+1 or not at(evidence,arc).any():
                refined.append(b);continue
            t=np.clip((arc-p[a])@chord/max(float(chord@chord),1e-15),0,1)
            distances=np.linalg.norm(arc-(p[a]+t[:,None]*chord),axis=1)
            curved=sustained_bend(arc)
            # An endpoint touching a fault is not evidence that the entire
            # normal trace is noise. Keep off-ink geometry to subpixel error.
            off_ink=bool(np.any((distances>min(.25,tolerance))&~at(evidence,arc)))
            indices=simplify_indices(arc,min(.25,tolerance)) if curved or off_ink else [0,b-a]
            refined.extend(a+i for i in indices[1:])
            if curved:
                curve_anchors.update(a+i for i in indices)
                audit.append({'source_id':source['id'],'kind':'sustained_curvature_preserved',
                    'before_px':arc.tolist(),'after_px':arc[indices].tolist(),
                    'tolerance_px':min(.25,tolerance),'retained_vertex_count':len(indices)})
        selected=refined;clean=[p[0]]
        for a,b in zip(selected[:-1],selected[1:]):
            if b==a+1:clean.append(p[b]);continue
            arc=p[a:b+1]
            # Keep genuine small features away from the affected ink/frame
            # neighborhood; inspect every source rather than only steep runs.
            if not at(evidence,arc).any():clean.extend(p[a+1:b+1]);continue
            chord=p[b]-p[a];t=np.clip((arc-p[a])@chord/max(float(chord@chord),1e-15),0,1)
            error=float(np.linalg.norm(arc-(p[a]+t[:,None]*chord),axis=1).max())
            # Never bridge an excluded frame stroke or an unobserved gap.
            sample=p[a]+np.linspace(0,1,max(2,int(np.linalg.norm(chord)*2)+1))[:,None]*chord
            if at(excluded,sample).any():clean.extend(p[a+1:b+1]);continue
            clean.append(p[b]);audit.append({'source_id':source['id'],'kind':'bounded_micro_bend_removal',
                'before_px':arc.tolist(),'after_px':[p[a].tolist(),p[b].tolist()],
                'maximum_deviation_px':error,'tolerance_px':tolerance,'removed_vertex_count':b-a-1})
        cleaned=np.asarray(clean)
        cleaned=cleaned[np.r_[True,np.linalg.norm(np.diff(cleaned,axis=0),axis=1)>1e-7]]
        # A short bevel between two long legs is the user's unwanted little
        # turn. Replace its two corners with the intersection of those legs.
        # Parallel legs (a real small fault throw) are deliberately retained.
        protected={tuple(p[i]) for i in curve_anchors}
        index=1
        while index+2<len(cleaned):
            a,b,c,d=cleaned[index-1:index+3];u=b-a;v=d-c
            lu,lv=np.linalg.norm(u),np.linalg.norm(v)
            short=np.linalg.norm(c-b)<=5. and tuple(b) not in protected and tuple(c) not in protected
            sine=abs(np.linalg.det(np.array([u/max(lu,1e-9),v/max(lv,1e-9)])))
            cross=intersection((a,u/max(lu,1e-9),0),(c,v/max(lv,1e-9),0)) if min(lu,lv)>=6 and sine>=.35 and short else None
            if cross is not None and max(np.linalg.norm(cross-b),np.linalg.norm(cross-c))<=4. and at(evidence,np.array([b,c])).any():
                candidate=np.array([a,cross,d]);sample=[]
                for start,end in zip(candidate[:-1],candidate[1:]):sample.extend(start+np.linspace(0,1,max(2,int(np.linalg.norm(end-start)*2)+1))[:,None]*(end-start))
                if not at(excluded,np.asarray(sample)).any():
                    audit.append({'source_id':source['id'],'kind':'junction_micro_step_collapse',
                        'before_px':[b.tolist(),c.tolist()],'after_px':cross.tolist(),
                        'maximum_shift_px':float(max(np.linalg.norm(cross-b),np.linalg.norm(cross-c))),'tolerance_px':4.})
                    cleaned=np.concatenate([cleaned[:index],cross[None],cleaned[index+2:]])
                    index=max(1,index-1);continue
            index+=1
        if len(cleaned)<2:cleaned=original[[0,-1]]
        corners=[]
        for i in range(1,len(cleaned)-1):
            u=cleaned[i]-cleaned[i-1];v=cleaned[i+1]-cleaned[i]
            cosine=float(u@v)/max(np.linalg.norm(u)*np.linalg.norm(v),1e-12)
            if cosine<np.cos(np.deg2rad(10)) and at(evidence,cleaned[i:i+1])[0]:corners.append(cleaned[i].tolist())
        result.append(dict(source,points_px=cleaned.tolist(),mandatory_points_px=corners,micro_bend_cleanup=True))
    return result,audit


def constrain_faults(paths,disturbance,maximum_shift=4.,validate_segment=None):
    """Extend each adjacent normal trace separately to a short fault trace.

    Accepted intersections cap projection onto that trace. Reversed throw
    works identically. A missing/curved side is left in place for review;
    it is never replaced by an average of the two displaced levels.
    """
    sources=[];audit=[]
    for path_index,original in enumerate(paths):
        p=original.copy();s=np.r_[0,np.cumsum(np.linalg.norm(np.diff(p,axis=0),axis=1))]
        if len(p)<7:pieces=[(p,[])]
        else:
            # Estimate dip over a short arc to avoid one-pixel staircase dip.
            lo=np.searchsorted(s,np.maximum(s-2.5,0));hi=np.minimum(len(p)-1,np.searchsorted(s,np.minimum(s+2.5,s[-1])))
            tangent=p[hi]-p[lo];steep=np.abs(tangent[:,1])>2.2*np.maximum(np.abs(tangent[:,0]),.01)
            ends=np.flatnonzero(np.diff(np.r_[False,steep,False].astype(int)))
            edits=[]
            for start,stop in zip(ends[::2],ends[1::2]):
                end=stop-1
                if s[end]-s[start]<6 or not at(disturbance,p[max(0,start-3):min(len(p),end+4)]).any():continue
                fault=fit_line(p[(s>=s[start]+1)&(s<=s[end]-1)])
                if fault is None:continue
                sides=[]
                for anchor,side in ((start,-1),(end,1)):
                    offset=(s-s[anchor])*side
                    normal_points=p[(offset>=3)&(offset<=18)&~steep]
                    normal=fit_line(normal_points)
                    cross=intersection(normal,fault)
                    reason=None
                    if cross is None:reason='normal_trace_fit_insufficient'
                    elif np.linalg.norm(cross-p[anchor])>maximum_shift:reason='extension_exceeds_local_support'
                    sides.append({'index':anchor,'point':cross if reason is None else p[anchor],
                                  'accepted':reason is None,'reason':reason,
                                  'shift_px':float(np.linalg.norm(cross-p[anchor])) if cross is not None else None})
                record={'path_index':path_index,'original_endpoints_px':p[[start,end]].tolist(),
                        'endpoints':[dict(point_px=v['point'].tolist(),accepted=v['accepted'],reason=v['reason'],shift_px=v['shift_px']) for v in sides],
                        'maximum_shift_px':maximum_shift,'fault_fit_residual_px':fault[2]}
                audit.append(record)
                # Two supported, separate extensions are necessary for a cap.
                if not all(v['accepted'] for v in sides):continue
                a,b=[v['point'] for v in sides];delta=b-a;length=np.linalg.norm(delta)
                if length<4 or np.dot(delta,p[end]-p[start])<=0:continue
                direction=delta/length;projected=(p[start:end+1]-a)@direction
                fitted=a+np.clip(projected,0,length)[:,None]*direction
                fitted[0]=a;fitted[-1]=b
                # No large displacement of the visible trace is permitted.
                if np.max(np.linalg.norm(fitted-p[start:end+1],axis=1))>maximum_shift:continue
                left=max(0,int(np.searchsorted(s,s[start]-3))-1)
                right=min(len(p)-1,int(np.searchsorted(s,s[end]+3)))
                if edits and left<=edits[-1][1]:continue
                if validate_segment is not None and not all(validate_segment(c,d) for c,d in ((p[left],a),(a,b),(b,p[right]))):
                    record['not_applied_reason']='extension_conflicts_with_region';continue
                # Replace only the tiny rounded junction neighborhoods as
                # well. Otherwise moving the cap can leave a backwards hook
                # into the very corner being corrected.
                edits.append((left,right,a,b));record['applied']=True
            pieces=[];cursor=0;prefix=[]
            for left,right,a,b in edits:
                pieces.append((np.asarray([*prefix,*p[cursor:left+1],a]),[]))
                pieces.append((np.asarray([a,b]),[]));cursor=right;prefix=[b]
            pieces.append((np.asarray([*prefix,*p[cursor:]]),[]))
        for points,_ in pieces:
            # Collapsed vertices at the cap must not create duplicate nodes.
            points=points[np.r_[True,np.linalg.norm(np.diff(points,axis=0),axis=1)>1e-7]]
            if len(points)<2:continue
            sources.append({'id':f'auto_center_{len(sources)+1:04d}','points_px':points.tolist(),
                            'coordinate_origin':'estimated_stroke_center','preferred':True})
    return sources,audit
