"""Prepare reviewable raster candidates from a cropped, filled section image.

This estimates marked sediment against a fairly uniform unmarked background.
It does not infer lithology from a particular fill color or claim to interpret
an arbitrary unfilled seismic section. All generated masks remain auditable.
"""
from pathlib import Path
import json,math
import numpy as np
from PIL import Image,ImageFilter
import centerline_geometry


def runs(row):
    padded=np.r_[False,row,False].astype('int8');delta=np.diff(padded)
    return list(zip(np.flatnonzero(delta==1),np.flatnonzero(delta==-1)-1))


def labels(mask):
    """Eight-connected run-length labeling, without scipy/OpenCV."""
    parent=[0];area=[0];rows=[];previous=[]
    def root(i):
        while parent[i]!=i:parent[i]=parent[parent[i]];i=parent[i]
        return i
    def join(a,b):
        a,b=root(a),root(b)
        if a!=b:parent[b]=a;area[a]+=area[b]
    for y,row in enumerate(mask):
        current=[];start_index=0
        for start,end in runs(row):
            ident=len(parent);parent.append(ident);area.append(int(end-start+1))
            while start_index<len(previous) and previous[start_index][1]<start-1:start_index+=1
            k=start_index
            while k<len(previous) and previous[k][0]<=end+1:
                join(ident,previous[k][2]);k+=1
            current.append((int(start),int(end),ident));rows.append((y,int(start),int(end),ident))
        previous=current
    result=np.zeros(mask.shape,dtype='int32');sizes={}
    for y,start,end,ident in rows:
        r=root(ident);result[y,start:end+1]=r;sizes[r]=area[r]
    return result,sizes


def morph(mask,radius,operation):
    filt=ImageFilter.MinFilter if operation=='erode' else ImageFilter.MaxFilter
    return np.asarray(Image.fromarray(mask.astype('uint8')*255).filter(filt(radius*2+1)))>0


def detect_frame(rgb,roi):
    left,top,right,bottom=[round(v) for v in roi]
    # A black rectangular frame is a long thin stroke, not a sediment color.
    dark=np.max(rgb,axis=2)<75;crop=dark[top:bottom+1,left:right+1]
    strong=crop.mean(axis=0)>.6;groups=runs(strong)
    choices=[(int((a+b)//2),int(b-a+1)) for a,b in groups if b-a+1<=12]
    near_left=[x for x,width in choices if x<crop.shape[1]*.22]
    near_right=[x for x,width in choices if x>crop.shape[1]*.78]
    if not near_left or not near_right:return None
    x1,x2=min(near_left)+left,max(near_right)+left
    vertical=dark[top:bottom+1,x1]&dark[top:bottom+1,x2]
    spans=runs(vertical)
    if not spans:return None
    a,b=max(spans,key=lambda pair:pair[1]-pair[0])
    if b-a<crop.shape[0]*.55:return None
    frame=[x1,a+top,x2,b+top]
    # Both horizontal edges must be supported by an actual frame stroke.
    if any(dark[y,x1:x2+1].mean()<.65 for y in (frame[1],frame[3])):return None
    return [int(v) for v in frame]


def frame_strokes(rgb,frame,roi,margin=3):
    """Mask only image-supported frame ink, rather than entire edge bands."""
    mask=np.zeros(rgb.shape[:2],dtype=bool);record={'columns':[],'rows':[]}
    if frame is None:return mask,record
    dark=rgb.max(axis=2)<85;left,top,right,bottom=[round(v) for v in roi]
    for x in (round(frame[0]),round(frame[2])):
        columns=np.arange(max(left,x-margin),min(right,x+margin)+1)
        scores=dark[top:bottom+1,columns].mean(axis=0)
        for column in columns[scores>=.75]:
            mask[top:bottom+1,column]=dark[top:bottom+1,column];record['columns'].append(int(column))
    for y in (round(frame[1]),round(frame[3])):
        rows=np.arange(max(top,y-margin),min(bottom,y+margin)+1)
        scores=dark[rows,left:right+1].mean(axis=1)
        for row in rows[scores>=.75]:
            mask[row,left:right+1]=dark[row,left:right+1];record['rows'].append(int(row))
    record.update(pixel_count=int(mask.sum()),rule='long frame strokes supported by original dark pixels; no blanket column removal')
    return mask,record


def refine_corners(rgb,foreground,core,radius,contrast,frame_mask,background,field_out=None):
    """Recover filled corners in a bounded band using colors learned in wide
    uniform interiors. No sediment/fault hue is prescribed. A color also seen
    as thin distant ink is ambiguous and is not used to extend the region.
    """
    window=max(3,radius)*2+1;uniform=np.ones(core.shape,dtype=bool)
    for channel in range(3):
        plane=Image.fromarray(rgb[:,:,channel]);low=np.asarray(plane.filter(ImageFilter.MinFilter(window)),dtype='int16')
        high=np.asarray(plane.filter(ImageFilter.MaxFilter(window)),dtype='int16')
        uniform &= high-low<=18
    seeds=morph(foreground,max(3,radius),'erode')&uniform
    values=rgb[seeds]
    if not len(values):
        if field_out is not None:field_out['signed']=np.where(core,1.,-1.).astype('float32')
        return core,{'recovered_pixel_count':0,'safe_fill_colors':0,'ambiguous_colors':0}
    codes=(values.astype('int32')//16)@[256,16,1];ids,counts=np.unique(codes,return_counts=True)
    chosen=ids[np.argsort(counts)[::-1]];threshold=max(20,int(core.sum()*.0003))
    frequencies=dict(zip(ids,counts));chosen=[i for i in chosen if frequencies[i]>=threshold][:48]
    band=morph(core,2*radius+2,'dilate');safe=[];ambiguous=[]
    tolerance=max(10.,min(22.,contrast*.65))
    data=rgb.astype('int16')
    # Learn the centers of actual distant line components. Anti-aliased gray
    # pixels on black text are not evidence that a gray sediment fill is ink.
    distant=foreground&~band&~morph(frame_mask,2,'dilate')
    ink_labels,ink_sizes=labels(distant);ink_colors=[]
    for key,area in sorted(ink_sizes.items(),key=lambda item:item[1],reverse=True)[:80]:
        if area<8:continue
        pixels=rgb[ink_labels==key];strength=np.max(np.abs(pixels.astype('int16')-background),axis=1)
        ink_colors.append(np.median(pixels[strength>=np.quantile(strength,.75)],axis=0))
    if frame_mask.any():ink_colors.append(np.median(rgb[frame_mask],axis=0))
    fill=np.zeros_like(core);ambiguous_mask=np.zeros_like(core)
    for ident in chosen:
        center=np.median(values[codes==ident],axis=0)
        match=(np.max(np.abs(data-center),axis=2)<=tolerance)&foreground
        if any(np.max(np.abs(center-color))<=tolerance for color in ink_colors):
            ambiguous.append({'rgb':center.tolist(),'reason':'matches a distant line component'});ambiguous_mask|=match;continue
        fill|=match&band;safe.append(center.tolist())
    # Reconstruct visible fill from broad interior seeds. Gray antialiasing
    # outside a black outline may match a gray fill numerically, but it is a
    # detached thin component and must not become a second parallel boundary.
    fill_labels,_=labels(fill)
    seed_ids=np.unique(fill_labels[fill&morph(core,radius+2,'erode')]);seed_ids=seed_ids[seed_ids>0]
    fill &= np.isin(fill_labels,seed_ids)
    # Classify the narrow uncertain stroke between visible fill and visible
    # background by its local distances to those two labels. This places the
    # boundary near the stroke center and rejects the extension below it.
    # Reclassifying the whole band together avoids disconnected outline fringes.
    reach=2*radius+2
    known_background=(np.max(np.abs(data-background),axis=2)<=max(8.,contrast*.5))&~frame_mask
    eligible=morph(core,reach,'dilate')&~morph(core,reach,'erode')&morph(fill,reach,'dilate')&~ambiguous_mask&~frame_mask
    yy,xx=np.where(eligible);df=np.full(len(yy),np.inf);db=np.full(len(yy),np.inf)
    padded_fill=np.pad(fill,reach);padded_bg=np.pad(known_background,reach)
    offsets=sorted((dx*dx+dy*dy,dy,dx) for dy in range(-reach,reach+1) for dx in range(-reach,reach+1) if dx*dx+dy*dy<=reach*reach)
    for squared,dy,dx in offsets:
        for distance,mask in ((df,padded_fill),(db,padded_bg)):
            unknown=np.flatnonzero(~np.isfinite(distance))
            if len(unknown):
                selected=unknown[mask[yy[unknown]+reach+dy,xx[unknown]+reach+dx]]
                distance[selected]=squared
        if np.isfinite(df).all() and np.isfinite(db).all():break
    old=core[yy,xx];decision=old.copy()
    both=np.isfinite(df)&np.isfinite(db)
    decision[both]=(df[both]<db[both])|((df[both]==db[both])&old[both])
    decision[fill[yy,xx]]=True;decision[known_background[yy,xx]]=False
    refined=core.copy();refined[yy,xx]=decision
    if field_out is not None:
        signed=np.where(refined,1.,-1.).astype('float32')
        # Keep the distances before binarization. Their zero crossing is
        # between the two visible labels, rather than at a filled pixel center.
        values=np.sqrt(db[both])-np.sqrt(df[both])
        signed[yy[both],xx[both]]=np.where(decision[both],1.,-1.)*np.maximum(np.abs(values),1e-4)
        field_out['signed']=signed
    added=refined&~core;removed=core&~refined
    return refined,{'recovered_pixel_count':int(added.sum()),'trimmed_ink_pixel_count':int(removed.sum()),
                    'safe_fill_colors':len(safe),'learned_fill_colors_rgb':safe,'ambiguous_colors':len(ambiguous),
                    'ambiguous_color_details':ambiguous,'maximum_recovery_band_px':reach,
                    'rule':'local nearest visible fill/background labels inside a bounded stroke band; frame ink and same-color ambiguity are not extrapolated'}



def prepare(config,base,out):
    def locate(value):
        p=Path(value);return p if p.is_absolute() else (base/p).resolve()
    image=Image.open(locate(config['image'])).convert('RGB');rgb=np.asarray(image)
    roi=config.get('roi_px',[0,0,image.width-1,image.height-1]);r=np.asarray(roi,dtype=float)
    if (r.shape!=(4,) or not np.isfinite(r).all() or r[0]<0 or r[1]<0 or r[2]>=image.width or r[3]>=image.height or
        r[0]>=r[2] or r[1]>=r[3]):raise ValueError('请设置图像内有效的扫描范围。')
    settings=config.get('automatic',{});contrast=float(settings.get('background_difference',24))
    if not math.isfinite(contrast) or not 5<=contrast<=120:raise ValueError('自动背景差异阈值应在 5-120 之间。')
    detected=detect_frame(rgb,roi) if config.get('frame_px') is None else None
    frame=config.get('frame_px',detected);roi=frame or roi
    left,top,right,bottom=[round(v) for v in roi]
    patch=rgb[top:bottom+1,left:right+1]
    border=np.concatenate([patch[:max(1,len(patch)//20)].reshape(-1,3),patch[-max(1,len(patch)//8):].reshape(-1,3),
                           patch[:,:max(1,patch.shape[1]//25)].reshape(-1,3),patch[:,-max(1,patch.shape[1]//25):].reshape(-1,3)])
    bins=border.astype('int32')//16;codes=bins[:,0]*256+bins[:,1]*16+bins[:,2]
    common=int(np.bincount(codes,minlength=4096).argmax());background=np.median(border[codes==common],axis=0)
    foreground=np.max(np.abs(rgb.astype('float32')-background),axis=2)>contrast
    allowed=np.zeros(foreground.shape,dtype=bool);allowed[top:bottom+1,left:right+1]=True
    foreground &= allowed
    frame_mask,frame_report=frame_strokes(rgb,frame,roi,int(math.ceil(float(config.get('frame_margin_px',3)))))
    foreground &= ~frame_mask
    radius=int(settings.get('thin_line_radius_px',max(3,min(8,round(min(right-left,bottom-top)*.0045)))))
    if not 1<=radius<=8:raise ValueError('细线清理半径应在 1-8 像素之间。')
    # Opening finds broad interiors. Restore eligible corners from the source
    # image afterwards, instead of accepting the opened shape as the boundary.
    clean=morph(morph(foreground,radius,'erode'),radius,'dilate') & allowed
    lab,sizes=labels(clean)
    threshold=max(30,int(allowed.sum()*.0008));keep=[i for i,area in sizes.items() if area>=threshold]
    if not keep:raise ValueError('没有找到足够大的标识沉积区；请检查裁剪范围，或改用已准备的区域标识图。')
    core=np.isin(lab,keep)
    field_out={}
    region,refinement=refine_corners(rgb,foreground,core,radius,contrast,frame_mask,background,field_out)
    region &= allowed&~frame_mask;coverage=float(region.sum()/allowed.sum())
    if coverage<.03 or coverage>.97:raise ValueError('自动沉积区面积异常；请在底界下方保留空白，或改用手动区域标识。')
    inner=allowed&~frame_mask
    air,air_sizes=labels(inner&~region)
    seed_ids=np.array([],dtype='int32')
    for y in range(bottom,max(top,bottom-max(8,radius*2+2)),-1):
        candidates=air[y,left:right+1];candidates=candidates[candidates>0]
        if len(candidates)>max(5,(right-left)*.15):seed_ids=np.unique(candidates);break
    if not len(seed_ids):raise ValueError('底界下方没有可连通的背景空白；请扩大裁剪范围。')
    floor=np.isin(air,seed_ids);adjacent=np.zeros_like(floor)
    adjacent[1:] |= floor[:-1];adjacent[:-1] |= floor[1:];adjacent[:,1:] |= floor[:,:-1];adjacent[:,:-1] |= floor[:,1:]
    target=region&adjacent&inner;target[:top+1]=False
    if target.sum()<20:raise ValueError('未找到可靠的沉积区与下方背景分界，请核对裁剪或使用区域标识模式。')
    region_path=out/'auto_sediment_region.png';boundary_path=out/'auto_boundary.png'
    Image.fromarray(region.astype('uint8')*255).save(region_path)
    Image.fromarray(np.where(target,0,255).astype('uint8')).save(boundary_path)
    frame_path=out/'auto_frame_exclusion_mask.png'
    Image.fromarray(frame_mask.astype('uint8')*255).save(frame_path)
    # The expected outer half of a drawn boundary stroke is not itself a
    # warning. Flag long thin extensions near the contact, rather than turning
    # every refined black outline into a row of red review circles.
    distant_ink=foreground&~morph(region,max(2,radius),'dilate')
    disturbance=morph(distant_ink,radius+1,'dilate')
    frame_contact=morph(frame_mask,1,'dilate')&morph(target,2,'dilate')
    changed=disturbance&morph(target,2,'dilate')
    signed=field_out['signed'];signed=np.where(region,1.,-1.)*np.maximum(np.abs(signed),1e-4)
    paths=centerline_geometry.contours(signed,target,floor,frame_mask|~allowed)
    import validated_bottom
    limits=dict(validated_bottom.DEFAULTS,maximum_connection_px=float(np.hypot(*region.shape)))
    check_boundary=morph(target,3,'dilate')
    def supported(a,b):
        if np.linalg.norm(b-a)<1e-6:return True
        result=validated_bottom.validate_link(a,b,region,check_boundary,limits)
        return result['accepted'] and result['support']>=.999999
    sources,fault_audit=centerline_geometry.constrain_faults(paths,disturbance,maximum_shift=4.,validate_segment=supported)
    if not sources:raise ValueError('未找到可核对的线条中心，请检查沉积区与下方背景。')
    (out/'auto_centerline_before_cleanup.json').write_text(json.dumps({'boundaries':sources},ensure_ascii=False),encoding='utf-8')
    cleanup_evidence=morph(disturbance|frame_contact,5,'dilate')
    sources,cleanup_audit=centerline_geometry.clean_micro_bends(sources,cleanup_evidence,frame_mask|~allowed,tolerance=1.5)
    tip_adjustments=[{'before_px':v['before_px'][-1],'after_px':v['after_tip_px']} for v in cleanup_audit if v['kind']=='visible_tip_alignment']
    (out/'micro_bend_cleanup_audit.json').write_text(json.dumps(cleanup_audit,ensure_ascii=False,indent=2),encoding='utf-8')
    candidate_path=out/'auto_centerline_candidates.json'
    candidate_path.write_text(json.dumps({'boundaries':sources},ensure_ascii=False),encoding='utf-8')
    (out/'fault_junction_audit.json').write_text(json.dumps(fault_audit,ensure_ascii=False,indent=2),encoding='utf-8')
    # A constrained junction remains an estimate; its reason is separate from
    # unresolved local fits and contact with an occluding frame.
    changed |= frame_contact
    Image.fromarray(changed.astype('uint8')*255).save(out/'auto_uncertain_mask.png')
    Image.fromarray(frame_contact.astype('uint8')*255).save(out/'auto_frame_contact_mask.png')
    report={'method':'wide-region seeds, source-pixel corner refinement, actual frame ink exclusion and bottom-connected background',
            'revision':'20261018-micro-bends',
            'background_rgb_estimate':background.tolist(),'background_difference':contrast,'thin_line_radius_px':radius,
            'detected_frame_px':detected,'used_frame_px':frame,'roi_px':roi,'sediment_fraction':coverage,
            'candidate_pixel_count':int(target.sum()),'automatic_region_requires_review':True,
            'corner_refinement':refinement,'frame_strokes':frame_report,'frame_contacts_require_review':True,
            'point_position_rule':'subpixel zero crossing of local sediment/background distances; centered between visible labels',
            'fault_junction_rule':'extend each adjacent normal trace separately; cap fault trace only when both fits are locally supported within 4 px',
            'fault_junctions':fault_audit,'constrained_fault_count':sum(bool(v.get('applied')) for v in fault_audit),
            'micro_bend_cleanup':{'tolerance_px':1.5,'all_sources_scanned':len(sources),
                'junction_and_visible_tip_maximum_shift_px':4.,
                'simplified_arc_count':sum(v['kind']=='bounded_micro_bend_removal' for v in cleanup_audit),
                'aligned_visible_tip_count':sum(v['kind']=='visible_tip_alignment' for v in cleanup_audit),
                'collapsed_junction_step_count':sum(v['kind']=='junction_micro_step_collapse' for v in cleanup_audit),
                'visible_tip_adjustments':tip_adjustments,
                'removed_vertex_count':sum(v.get('removed_vertex_count',0) for v in cleanup_audit),
                'rule':'bounded finite-segment simplification near ink/frame evidence; preserve existing junction endpoints and larger bends; never bridge frame ink'},
            'limits':['Filled or densely marked sections against a uniform background only.',
                      'Occluded or color-ambiguous corners still require review; no promise to retain all native fault tips.',
                      'No fixed sediment hue; background appearance and geometry still affect the estimate.',
                      'The target is the interface bordering bottom-connected background, not a per-column maximum.']}
    (out/'automatic_preparation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    prepared=dict(config,mode='vector-candidates',roi_px=roi,sediment_mask=str(region_path.resolve()),boundary_mask=str(boundary_path.resolve()),
                  candidates=str(candidate_path.resolve()),
                  auto_report=report,auto_uncertain_mask=str((out/'auto_uncertain_mask.png').resolve()),
                  auto_frame_contact_mask=str((out/'auto_frame_contact_mask.png').resolve()),
                  auto_frame_exclusion_mask=str(frame_path.resolve()))
    if frame is not None:prepared['frame_px']=frame
    return prepared
