"""Adaptive visible-label preparation and frame evidence for automatic raster jobs.

This worker reuses the preserved geometric engine. It learns source colors,
protects thin observations, caps corrections by local visible layer thickness,
and excludes only actual frame strokes. No per-column deepest-point rule.
"""
from pathlib import Path
import csv,json,math
import numpy as np
from PIL import Image,ImageFilter
from .results import preparation_tools,read_json
from .shared_boundary import detect as detect_shared,append_routes,REASON,LABEL
from .review_confidence import classify as classify_review
from .boundary_connections import reconnect
from . import annotation_ink
from engine.annotation_geometry import crosses_exclusion, load_exclusion
from .stroke_thickness import local_thickness
from engine.cukur_source import REFERENCE_SHA as CUKUR_PDF_SHA256, RESTORATION_COPIES

REVISION='20261221-native-contact-v11'
T=preparation_tools();morph=T.region.morph;labels=T.region.labels
REVIEW_LABELS={'thin_layer_overlap':'薄层或上下描线过近，局部位置仍需核对',
 'edge_contact_occluded':'底界靠近已识别图框，部分像素可能被遮挡',
 'edge_interface_ambiguous':'边缘两侧区域依据不足，保留候选待核对',
 'edge_frame_ink_suspect':'候选接触图框墨迹，需核对真实交点',REASON:LABEL}

def write_json(path,value):path.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')

def frame_evidence(rgb,frame,roi,background):
    mask,legacy=T.region.frame_strokes(rgb,frame,roi,3);records=[]
    if frame is None:return mask,dict(legacy,adaptive_strokes=records)
    left,top,right,bottom=map(round,roi)
    # Consistent non-background ink over a long declared edge, with cross-edge
    # support. A nearby steep sediment boundary alone is not frame evidence.
    for axis,center,lo,hi,side in [('v',frame[0],top,bottom,'left'),('v',frame[2],top,bottom,'right'),('h',frame[1],left,right,'top'),('h',frame[3],left,right,'bottom')]:
        limit=rgb.shape[1] if axis=='v' else rgb.shape[0]
        for pos in range(max(0,round(center)-2),min(limit,round(center)+3)):
            pixels=rgb[lo:hi+1,pos] if axis=='v' else rgb[pos,lo:hi+1]
            codes=(pixels.astype('int32')//16)@np.array([256,16,1]);ids,counts=np.unique(codes,return_counts=True)
            ident=ids[np.argmax(counts)];color=np.median(pixels[codes==ident],axis=0)
            if np.max(np.abs(color-background))<16:continue
            supported=np.max(np.abs(pixels.astype(float)-color),axis=1)<=20
            locations=np.flatnonzero(supported)
            if supported.mean()<.65 or not len(locations) or np.ptp(locations)<.75*(hi-lo):continue
            if axis=='v':
                begin=max(0,round(center)-4);end=min(rgb.shape[1],round(center)+5)
                med=np.median(rgb[lo:hi+1,begin:end].astype(float),axis=0);contrast=np.max(np.abs(med-background),axis=1);peak=int(np.argmax(contrast));maximum=contrast[peak]
                # A frame is a narrow contrast ridge. A broad, steep sediment
                # body beside the border is not removed as a frame column.
                if maximum<20 or contrast[0]>.65*maximum or contrast[-1]>.65*maximum or abs(pos-(begin+peak))>1 or np.max(np.abs(color-background))<maximum*.2:continue
            if axis=='h' and pos!=round(center):
                begin=max(0,round(center)-4);end=min(rgb.shape[0],round(center)+5)
                med=np.median(rgb[begin:end,left:right+1].astype(float),axis=1);contrast=np.max(np.abs(med-background),axis=1);peak=int(np.argmax(contrast));maximum=contrast[peak]
                # If a bed has the frame's color, an adjacent broad fill is
                # not another frame stroke. Off-center rows need a narrow ridge.
                if maximum<20 or contrast[0]>.65*maximum or contrast[-1]>.65*maximum or abs(pos-(begin+peak))>1:continue
            # Require a matching horizontal/vertical frame junction at one end.
            cross=False
            for anchor in [lo,hi]:
                cross_pixels=rgb[max(0,anchor-1):min(rgb.shape[0],anchor+2),left:right+1] if axis=='v' else rgb[top:bottom+1,max(0,anchor-1):min(rgb.shape[1],anchor+2)]
                if cross_pixels.size and (np.max(np.abs(cross_pixels.astype(float)-color),axis=2)<=22).mean()>.2:cross=True
            if not cross and axis=='v':
                for anchor in [top,bottom]:
                    band=rgb[max(0,round(anchor)-3):min(rgb.shape[0],round(anchor)+4),left:right+1].astype(float)
                    if not band.size:continue
                    ink=(np.max(np.abs(band-background),axis=2)>20)&(np.ptp(band,axis=2)<60)&(band.mean(axis=2)<180)
                    if np.max(ink.mean(axis=1))>.6:cross=True;break
            if not cross:continue
            if axis=='v':mask[lo:hi+1,pos]|=supported
            else:mask[pos,lo:hi+1]|=supported
            records.append(dict(side=side,axis=axis,position_px=pos,ink_rgb=color.tolist(),support=float(supported.mean())))
    return mask,dict(legacy,adaptive_strokes=records,pixel_count=int(mask.sum()),rule='observed long coherent frame ink; no whole-column deletion')


def component_pixels(lab,sizes,minimum):
    """Group labelled coordinates once, avoiding a full-image scan per speck."""
    flat=np.flatnonzero(lab);order=np.argsort(lab.ravel()[flat],kind='stable');flat=flat[order]
    ids=lab.ravel()[flat];cuts=np.r_[0,np.flatnonzero(np.diff(ids))+1,len(flat)]
    for a,b in zip(cuts[:-1],cuts[1:]):
        if b-a<minimum:continue
        key=int(ids[a]);pixels=flat[a:b];yield key,int(sizes[key]),np.divmod(pixels,lab.shape[1])


def known_basal_pattern(config):
    provenance=config.get('image_provenance',{})
    return (provenance.get('source_pdf_sha256') in RESTORATION_COPIES and
            provenance.get('source_figure_id') in {'Fig19','Fig20','Fig21'})


def filter_known_gray_sediment(rgb,region,visible,allowed,frame_mask,seed_audit,background,contrast,roi,field_out=None):
    """For the verified Cukur figures, keep broad achromatic sediment fills.

    The paper uses gray sediment packages over a repeated plus-pattern
    basement. Black letters, faults and hatch strokes are ink, not sediment.
    This adapter is fingerprint-scoped so the convention cannot leak into an
    unrelated paper.
    """
    shades=[]
    for item in seed_audit:
        color=np.asarray(item['rgb'],float);brightness=float(color.mean())
        if np.ptp(color)<=12 and 50<=brightness<=235 and np.max(np.abs(color-background))>contrast:
            if not any(np.max(np.abs(color-other))<=6 for other in shades):shades.append(color)
    if not shades:return region,visible,{'applied':False,'reason':'no_verified_gray_fill_shades'}
    data=rgb.astype(float);anchor=np.zeros(region.shape,bool);tolerance=max(8.,min(16.,contrast*.55))
    for color in shades:anchor|=np.max(np.abs(data-color),axis=2)<=tolerance
    anchor&=visible&allowed&~frame_mask
    lab,sizes=labels(region);keep=[];components=[];minimum_width=max(10,round((roi[2]-roi[0])*.004))
    for ident,area,(yy,xx) in component_pixels(lab,sizes,8):
        anchored=int(anchor[yy,xx].sum());width=int(np.ptp(xx)+1);median=float(np.median(rgb[yy,xx].mean(axis=1)))
        accepted=anchored>=max(8,round(area*.015)) and width>=minimum_width and median>=48
        components.append({'component_id':ident,'area_px':area,'gray_anchor_px':anchored,'span_x_px':width,
                           'median_brightness':round(median,3),'accepted':accepted})
        if accepted:keep.append(ident)
    filtered=np.isin(lab,keep)&allowed&~frame_mask
    # Connectivity to a gray body does not turn an attached black fault tail
    # into sediment. Rebuild from coherent visible fill, excluding thin gray
    # antialias fringes on faults, letters and the repeated basement hatch.
    gray=np.zeros_like(region)
    for color in shades:gray|=np.max(np.abs(data-color),axis=2)<=tolerance
    gray&=filtered
    interior=morph(gray,1,'erode')
    cores,core_sizes=labels(interior)
    core_ids=[ident for ident,area,(yy,xx) in component_pixels(cores,core_sizes,6) if np.ptp(xx)>=2]
    interior=np.isin(cores,core_ids)
    coherent=gray&morph(interior,2,'dilate')
    reach=4;reconstructed=filtered&morph(coherent,reach,'dilate')
    background_label=(np.max(np.abs(data-background),axis=2)<=max(8.,contrast*.5))&allowed&~frame_mask
    yy,xx=np.nonzero(reconstructed&~coherent)
    df=np.full(len(yy),np.inf);db=df.copy()
    for squared,dy,dx in sorted((dx*dx+dy*dy,dy,dx) for dy in range(-reach,reach+1) for dx in range(-reach,reach+1) if dx*dx+dy*dy<=reach*reach):
        sy=np.clip(yy+dy,0,len(region)-1);sx=np.clip(xx+dx,0,region.shape[1]-1)
        df[~np.isfinite(df)&coherent[sy,sx]]=squared
        db[~np.isfinite(db)&background_label[sy,sx]]=squared
    both=np.isfinite(df)&np.isfinite(db)
    reconstructed[yy[both],xx[both]]=df[both]<=db[both]
    reconstructed&=~background_label
    if field_out is not None:
        signed=np.where(reconstructed,1.,-1.).astype('float32')
        signed[yy[both],xx[both]]=np.where(reconstructed[yy[both],xx[both]],1.,-1.)*np.maximum(np.abs(np.sqrt(db[both])-np.sqrt(df[both])),1e-4)
        field_out.update(signed=signed,visible_fill=coherent&reconstructed)
    contact_audit=dict(rejected_attached_ink_pixel_count=int((filtered&~reconstructed).sum()),
        coherent_fill_pixel_count=int(coherent.sum()),maximum_local_stroke_band_px=reach,
        rule='local coherent material fill and background labels; component connectivity alone never authorizes fault tails')
    return reconstructed,coherent&reconstructed,{'applied':True,'paper_rule':'gray sediment union above plus-pattern basement',
        'accepted_gray_shades_rgb':[color.tolist() for color in shades],'component_count':len(components),
        'accepted_component_count':len(keep),'removed_region_pixel_count':int((region&~filtered).sum()),
        'components':components,'material_contact_reconstruction':contact_audit,
        'text_hatch_rule':'dark letters, label boxes, faults and plus strokes are never sediment seeds'}


def basal_contact_target(region,floor,inner,top):
    """Keep a lower contact with sustained basement below, not a thin ink gap."""
    h,w=region.shape
    def shifted(mask,dy,dx):
        result=np.zeros_like(mask);y1=max(0,-dy);y2=min(h,h-dy);x1=max(0,-dx);x2=min(w,w-dx)
        result[y1:y2,x1:x2]=mask[y1+dy:y2+dy,x1+dx:x2+dx];return result
    near=np.zeros(region.shape,np.int16);near_count=0
    for dy in (1,2,3):
        for dx in range(-2,3):near+=shifted(floor,dy,dx);near_count+=1
    deep=np.zeros(region.shape,np.int16);deep_count=0
    # Look beyond a label box or a thin internal horizon. A true basement
    # remains bottom-connected well below the contact; a white annotation box
    # or fault corridor does not occupy this wider/deeper window.
    for dy in range(8,25,2):
        for dx in range(-5,6):deep+=shifted(floor,dy,dx);deep_count+=1
    above=np.zeros(region.shape,np.int16);above_count=0
    for dy in range(1,6):
        for dx in range(-2,3):above+=shifted(region,-dy,dx);above_count+=1
    target=region&inner&(near>=math.ceil(near_count*.20))&(deep>=math.ceil(deep_count*.42))&(above>=math.ceil(above_count*.16))
    target[:top+1]=False
    return target,{'near_below_minimum_fraction':.20,'deep_below_minimum_fraction':.42,'deep_below_probe_px':[8,24],
        'sediment_above_minimum_fraction':.16,'rule':'sediment above and sustained bottom-connected basement below; reject internal ink and vertical sides'}


def annotation_box_mask(rgb,roi):
    """Locate compact white label interiors bounded by dark rectangular ink."""
    bright=rgb.min(axis=2)>235;lab,sizes=labels(bright);mask=np.zeros(bright.shape,bool);records=[]
    left,top,right,bottom=map(round,roi);dark=rgb.max(axis=2)<95
    for ident,area,(yy,xx) in component_pixels(lab,sizes,30):
        x1,x2=int(xx.min()),int(xx.max());y1,y2=int(yy.min()),int(yy.max());width=x2-x1+1;height=y2-y1+1
        density=area/max(1,width*height)
        small=18<=width<=max(140,round((right-left)*.09)) and 8<=height<=45 and width>=height*1.45 and density>=.22
        legend=(right-left)*.12<=width<=(right-left)*.45 and (bottom-top)*.20<=height<=(bottom-top)*.85 and .8<=width/max(height,1)<=3 and density>=.35
        if not (small or legend):continue
        pad=4;xa=max(left,x1-pad);xb=min(right,x2+pad);ya=max(top,y1-pad);yb=min(bottom,y2+pad)
        sides=[dark[max(0,y1-3):min(dark.shape[0],y1+2),xa:xb+1].mean(),dark[max(0,y2-1):min(dark.shape[0],y2+4),xa:xb+1].mean(),
               dark[ya:yb+1,max(0,x1-3):min(dark.shape[1],x1+2)].mean(),dark[ya:yb+1,max(0,x2-1):min(dark.shape[1],x2+4)].mean()]
        if sum(value>=.08 for value in sides)<2:continue
        mask[ya:yb+1,xa:xb+1]=True;records.append({'box_px':[xa,ya,xb,yb],'kind':'legend' if legend else 'label',
            'bright_interior_px':area,'interior_density':round(density,4),'dark_side_support':[round(float(v),4) for v in sides]})
    return mask,{'box_count':len(records),'boxes':records,'rule':'compact bright interiors with at least two dark rectangular sides; excluded as annotation labels'}


def bottom_legend_mask(rgb,roi):
    """Exclude a large legend that is cropped into the bottom of a panel.

    The verified Cukur present-day panel contains an open-bottom legend whose
    gray swatches resemble sediment.  Its long top rule and two sustained side
    rules are observable evidence for the whole occluding box.  This detector
    is used only by the PDF-fingerprint-scoped semantic adapter.
    """
    left,top,right,bottom=map(round,roi);width=right-left+1;height=bottom-top+1
    dark=rgb.max(axis=2)<200;mask=np.zeros(dark.shape,bool);records=[]
    minimum_width=max(40,round(width*.12));maximum_width=round(width*.45)
    minimum_depth=max(20,round(height*.15));start=top+round(height*.50)
    candidates=[]
    for y in range(start,bottom-minimum_depth+2):
        row=dark[y,left:right+1]
        for a,b in T.region.runs(row):
            x1=int(left+a);x2=int(left+b);span=x2-x1+1;depth=bottom-y+1
            if not minimum_width<=span<=maximum_width or depth<minimum_depth:continue
            xa=max(left,x1-3);xb=min(right,x1+3);xc=max(left,x2-3);xd=min(right,x2+3)
            left_support=float(dark[y:bottom+1,xa:xb+1].mean())
            right_support=float(dark[y:bottom+1,xc:xd+1].mean())
            if min(left_support,right_support)<.18:continue
            candidates.append((y,x1,x2,left_support,right_support))
    for y,x1,x2,left_support,right_support in candidates:
        if any(abs(y-r['box_px'][1])<=4 and abs(x1-r['box_px'][0])<=8 and abs(x2-r['box_px'][2])<=8 for r in records):continue
        pad=4;xa=max(left,x1-pad);xb=min(right,x2+pad);ya=max(top,y-pad)
        mask[ya:bottom+1,xa:xb+1]=True
        records.append({'box_px':[xa,ya,xb,bottom],'kind':'bottom_legend',
            'top_rule_width_px':x2-x1+1,'left_side_support':round(left_support,4),
            'right_side_support':round(right_support,4)})
    return mask,{'box_count':len(records),'boxes':records,
        'rule':'long lower-panel top rule plus two sustained side rules; exclude the whole bottom-cropped legend'}


def remove_vertical_target_runs(target,maximum_run=6):
    filtered=target.copy();removed=0;runs_removed=0
    for x in range(target.shape[1]):
        for y1,y2 in T.region.runs(target[:,x]):
            if y2-y1+1>maximum_run:
                removed+=int(filtered[y1:y2+1,x].sum());filtered[y1:y2+1,x]=False;runs_removed+=1
    return filtered,{'maximum_vertical_run_px':maximum_run,'removed_pixel_count':removed,'removed_run_count':runs_removed,
        'rule':'long same-column candidate runs are fault walls, not the single-valued basal contact'}


def split_near_vertical_faults(paths,maximum_vertical_ratio=2.5):
    """Break known basal contacts at fault-like vertical strokes."""
    result=[];removed=0
    for path in paths:
        start=0
        for index,delta in enumerate(np.diff(path,axis=0)):
            if abs(delta[1])>maximum_vertical_ratio*max(abs(delta[0]),.15) and abs(delta[1])>.8:
                if index+1-start>=2 and np.ptp(path[start:index+1,0])>=1:result.append(path[start:index+1])
                start=index+1;removed+=1
        if len(path)-start>=2 and np.ptp(path[start:,0])>=1:result.append(path[start:])
    return result,{'maximum_vertical_to_horizontal_ratio':maximum_vertical_ratio,'removed_fault_like_segment_count':removed,
        'rule':'near-vertical fault strokes break the basal contact; they are not converted into bottom segments'}


def learning_seeds(rgb,foreground,wide,frame_mask):
    uniform=np.ones(foreground.shape,dtype=bool)
    for c in range(3):
        plane=Image.fromarray(rgb[:,:,c]);low=np.asarray(plane.filter(ImageFilter.MinFilter(3)),dtype='int16');high=np.asarray(plane.filter(ImageFilter.MaxFilter(3)),dtype='int16');uniform &= high-low<=18
    possible=morph(foreground,1,'erode')&uniform&~morph(frame_mask,1,'dilate')
    codes=(rgb.astype('int32')//16)@np.array([256,16,1]);seed=np.zeros_like(foreground);audit=[]
    ids,counts=np.unique(codes[possible],return_counts=True)
    for ident,count in sorted(zip(ids,counts),key=lambda row:-row[1])[:64]:
        if count<8:continue
        candidates=possible&(codes==ident);lab,sizes=labels(candidates)
        for key,area,(yy,xx) in component_pixels(lab,sizes,8):
            width=np.ptp(xx)+1;height=np.ptp(yy)+1
            broad=bool((wide[yy,xx]).sum()>=8 and area>=16)
            center=np.median(rgb[yy,xx],axis=0)
            coherent=width>=16 and width>=height*.7 and len(np.unique(xx))>=12
            if broad or coherent:
                seed[yy,xx]=True;audit.append(dict(rgb=center.tolist(),seed_pixels=int(area),span_x_px=int(width),span_y_px=int(height),kind='wide_interior' if broad else 'thin_coherent_interior'))
    return seed,audit


def anchor_visible_stroke(paths,region,fill,rgb,frame_mask,foreground,supported):
    result=[];audit=[];ink=foreground&~fill&~frame_mask;h,w=ink.shape
    for number,path in enumerate(paths):
        q=path.copy()
        for i,p in enumerate(path):
            tangent=path[min(len(path)-1,i+2)]-path[max(0,i-2)];length=np.linalg.norm(tangent)
            if length<1e-8:continue
            x,y=np.rint(p).astype(int)
            if frame_mask[max(0,y-2):y+3,max(0,x-2):x+3].any():continue
            thickness,visible=local_thickness(p,tangent,fill,rgb,region)
            if not visible:continue
            cap=min(.75,max(.25,thickness/4));normal=np.array([-tangent[1],tangent[0]])/length;choices=[];seen=set()
            for d in np.arange(-1.01,1.02,.25):
                a,b=np.rint(p+normal*d).astype(int)
                if (a,b) in seen or not(0<=a<w and 0<=b<h) or not ink[b,a]:continue
                seen.add((a,b));brightness=float(rgb[b,a].mean())
                if brightness>185:continue
                delta=float(np.dot(np.array([a,b])-p,normal));choices.append((brightness+abs(delta)*8,delta))
            if not choices:continue
            _,delta=min(choices);delta=float(np.clip(delta,-cap,cap));new=p+normal*delta
            if abs(delta)<.02:continue
            before=path[max(0,i-1)];after=path[min(len(path)-1,i+1)]
            if not supported(before,new) or not supported(new,after):continue
            q[i]=new;audit.append(dict(path_index=number,vertex_index=i,before_px=p.tolist(),after_px=new.tolist(),shift_px=abs(delta),maximum_shift_px=cap,local_thickness_px=thickness))
        result.append(q)
    return result,audit


def smooth_visible_stroke(paths,region,fill,rgb,excluded,supported):
    result=[];audit=[]
    for path_index,path in enumerate(paths):
        tangent=np.gradient(path,axis=0)
        caps=np.array([min(.5,local_thickness(p,v,fill,rgb,region)[0]/4) for p,v in zip(path,tangent)])
        q,changes=T.geometry.smooth_raster_path(path,caps,validate_segment=supported,excluded=excluded)
        result.append(q)
        audit.extend(dict(change,path_index=path_index) for change in changes)
    return result,audit


def protected_sources(paths,disturbance,evidence,excluded,region,fill,rgb,supported,frame_mask):
    sources=[];faults=[];cleanup=[];budgets=[];rejected=[]
    for path_index,path in enumerate(paths):
        if len(path)<2:continue
        tangent=np.gradient(path,axis=0);measure=[local_thickness(p,v,fill,rgb,region) for p,v in zip(path,tangent)]
        thickness=np.array([m[0] for m in measure]);thin=thickness<8
        # A local median prevents alternating one-vertex processing modes.
        if len(thin)>4:thin=np.array([np.median(thin[max(0,i-2):i+3])>=.5 for i in range(len(thin))])
        transitions=np.flatnonzero(np.diff(thin.astype(int)))+1;cuts=[0,*transitions.tolist(),len(path)-1]
        for a,b in zip(cuts[:-1],cuts[1:]):
            if b<=a:continue
            part=path[a:b+1];minimum=float(np.quantile(thickness[a:b+1],.2));is_thin=bool(thin[min(a+1,len(thin)-1)])
            cap=min(1.,max(.25,minimum/4)) if is_thin else 4.
            constrained,fa=T.geometry.constrain_faults([part],disturbance,maximum_shift=cap,validate_segment=supported)
            for f in fa:f['source_path_index']=path_index
            faults+=fa
            if is_thin:
                cleaned=[]
                for src in constrained:
                    p=np.array(src['points_px']);tolerance=min(.35,cap*.5);indices=T.geometry.simplify_indices(p,tolerance);kept=[0]
                    for i,j in zip(indices[:-1],indices[1:]):
                        if all(supported(p[k],p[k+1]) for k in range(i,j)) and supported(p[i],p[j]):kept.append(j)
                        else:kept.extend(range(i+1,j+1))
                    q=p[sorted(set(kept))]
                    cleaned.append(dict(src,points_px=q.tolist(),mandatory_points_px=[q[0].tolist(),q[-1].tolist()],thin_layer_protected=True))
                    cleanup.append(dict(kind='thin_layer_bounded_simplification',tolerance_px=tolerance,maximum_endpoint_shift_px=0.,maximum_fault_shift_px=cap,removed_vertex_count=len(p)-len(q)))
            else:
                # Thickness partitions are internal junctions of one observed
                # contour, not isolated visible tips. Never project each side
                # independently: that creates overlapping loops and steps.
                fixed=[part[0]] if a>0 else []
                if b<len(path)-1:fixed.append(part[-1])
                cleaned,ca=T.geometry.clean_micro_bends(constrained,evidence,excluded,tolerance=1.5,fixed_endpoints=fixed);cleanup+=ca
            for src in cleaned:
                # Remove only source segments aligned with actual frame ink.
                p=np.asarray(src['points_px']);parts=[];start=0
                for i in range(len(p)-1):
                    delta=p[i+1]-p[i];mid=(p[i]+p[i+1])/2;x,y=np.rint(mid).astype(int)
                    on_ink=0<=x<frame_mask.shape[1] and 0<=y<frame_mask.shape[0] and frame_mask[max(0,y-1):y+2,max(0,x-1):x+2].any()
                    vertical=abs(delta[1])>2.2*max(abs(delta[0]),.01)
                    # contours adjacent to a removed frame column have no
                    # readable normal pair; preserve the incoming contact tip.
                    pair_supported=False
                    if vertical:
                        normal=np.array([-delta[1],delta[0]])/max(np.linalg.norm(delta),1e-9)
                        for d in [.5,.75,1.,1.25]:
                            u=mid+normal*d;v=mid-normal*d
                            ux,uy=np.rint(u).astype(int);vx,vy=np.rint(v).astype(int)
                            if 0<=ux<region.shape[1] and 0<=vx<region.shape[1] and 0<=uy<region.shape[0] and 0<=vy<region.shape[0] and not excluded[uy,ux] and not excluded[vy,vx] and region[uy,ux]!=region[vy,vx]:pair_supported=True;break
                    if on_ink and vertical and not pair_supported:
                        if i>start:parts.append(p[start:i+1])
                        rejected.append(dict(source_path_index=path_index,from_px=p[i].tolist(),to_px=p[i+1].tolist(),reason='frame_parallel_ink_without_two_sided_interface'));start=i+1
                if len(p)-start>=2:parts.append(p[start:])
                for q in parts:
                    ident='adaptive_center_'+str(len(sources)+1).zfill(5)
                    corners=[q[0].tolist(),q[-1].tolist()]
                    corners += [v for v in src.get('mandatory_points_px',[]) if np.min(np.linalg.norm(q-np.asarray(v),axis=1))<1e-6]
                    for j in range(1,len(q)-1):
                        u=q[j]-q[j-1];v=q[j+1]-q[j];cosine=np.dot(u,v)/max(np.linalg.norm(u)*np.linalg.norm(v),1e-12)
                        if cosine<np.cos(np.deg2rad(10)):corners.append(q[j].tolist())
                    sources.append(dict(src,id=ident,points_px=q.tolist(),mandatory_points_px=corners,thin_layer_protected=is_thin))
                    budgets.append(dict(source_id=ident,thin_layer=is_thin,local_thickness_px=minimum,maximum_fault_shift_px=cap,cleanup_tolerance_px=min(.35,cap*.5) if is_thin else 1.5))
    return sources,faults,cleanup,budgets,rejected

def refine_labels(rgb,foreground,core,radius,contrast,frame_mask,background,field_out=None,seed_mask=None):
    """Recover source-supported corners in a bounded band using locally
    coherent visible-label anchors, including thin color bands. No sediment/fault hue is prescribed. A color also seen
    as thin distant ink is ambiguous and is not used to extend the region.
    """
    window=3;uniform=np.ones(core.shape,dtype=bool)
    for channel in range(3):
        plane=Image.fromarray(rgb[:,:,channel]);low=np.asarray(plane.filter(ImageFilter.MinFilter(window)),dtype='int16')
        high=np.asarray(plane.filter(ImageFilter.MaxFilter(window)),dtype='int16')
        uniform &= high-low<=18
    seeds=(seed_mask if seed_mask is not None else morph(foreground,1,'erode'))&~frame_mask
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
    seed_ids=np.unique(fill_labels[fill&seeds]);seed_ids=seed_ids[seed_ids>0]
    fill &= np.isin(fill_labels,seed_ids)
    if field_out is not None:field_out['visible_fill']=fill.copy()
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
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    def locate(value):
        path=Path(value);return path if path.is_absolute() else Path(base)/path
    image=Image.open(locate(config['image'])).convert('RGB');rgb=np.asarray(image);h,w=rgb.shape[:2]
    roi=np.asarray(config.get('roi_px',[0,0,w-1,h-1]),float)
    if roi.shape!=(4,) or not np.isfinite(roi).all() or roi[0]<0 or roi[1]<0 or roi[2]>=w or roi[3]>=h or roi[0]>=roi[2] or roi[1]>=roi[3]:raise ValueError('扫描范围必须位于原图内。')
    settings=config.get('automatic',{});contrast=float(settings.get('background_difference',24))
    if not math.isfinite(contrast) or not 5<=contrast<=120:raise ValueError('自动背景差异阈值应在5–120之间。')
    radius=int(settings.get('thin_line_radius_px',max(3,min(8,round(min(roi[2]-roi[0],roi[3]-roi[1])*.0045)))))
    if not 1<=radius<=8:raise ValueError('清理半径应在1–8像素之间。')
    frame=config.get('frame_px') or T.region.detect_frame(rgb,roi)
    if frame is not None:roi=np.asarray(frame,float)
    annotation_mask,symbol_report=annotation_ink.detect(rgb,roi,config.get('annotation_boxes_px',()))
    annotation_path=out/'auto_annotation_exclusion_mask.png'
    from .exposed_basement import applicable as exposed_applicable,routes as exposed_routes
    if frame is not None and exposed_applicable(config):
        full=exposed_routes(rgb,frame,[],allow_full=True,excluded=annotation_mask)
        if full:
            annotation_ink.save_mask(annotation_path,annotation_mask)
            return dict(config,roi_px=roi.tolist(),frame_px=list(frame),auto_annotation_exclusion_mask=str(annotation_path.resolve()),auto_report=dict(revision=REVISION,exposed_only=True,annotation_filter=symbol_report,
                exposed_routes=full,method='observed frame-coincident exposed basement; zero sediment fill',
                rule='verified paper and basement hatch; only continuous source ink is sampled; labels remain gaps'))
    left,top,right,bottom=map(round,roi);allowed=np.zeros((h,w),bool);allowed[top:bottom+1,left:right+1]=True
    patch=rgb[top:bottom+1,left:right+1];border=np.concatenate([patch[:max(1,len(patch)//20)].reshape(-1,3),patch[-max(1,len(patch)//8):].reshape(-1,3),patch[:,:max(1,patch.shape[1]//25)].reshape(-1,3),patch[:,-max(1,patch.shape[1]//25):].reshape(-1,3)])
    codes=(border.astype('int32')//16)@np.array([256,16,1]);common=np.bincount(codes,minlength=4096).argmax();background=np.median(border[codes==common],axis=0)
    foreground=(np.max(np.abs(rgb.astype(float)-background),axis=2)>contrast)&allowed
    frame_mask,frame_report=frame_evidence(rgb,frame,roi,background);foreground&=~frame_mask
    wide=morph(morph(foreground,radius,'erode'),radius,'dilate')&allowed&~frame_mask
    lab,sizes=labels(wide);keep=[]
    for ident,area,(yy,xx) in component_pixels(lab,sizes,max(30,int(allowed.sum()*.0008))):
        if len(xx) and np.ptp(xx)>=12:keep.append(ident)
    wide=np.isin(lab,keep)
    seeds,seed_audit=learning_seeds(rgb,foreground,wide,frame_mask)
    # Compression creates many detached patches of the same learned color.
    # Reuse one observed prototype per color bin rather than rescan the full
    # image for every patch; keep the per-component audit unchanged.
    prototypes={}
    for item in seed_audit:
        key=tuple(int(v)//16 for v in item['rgb'])
        if key not in prototypes or item['seed_pixels']>prototypes[key]['seed_pixels']:prototypes[key]=item
    visible=np.zeros((h,w),bool);data=rgb.astype(float);tolerance=max(10.,min(22.,contrast*.65))
    for seed in prototypes.values():visible|=(np.max(np.abs(data-seed['rgb']),axis=2)<=tolerance)&foreground
    vl,_=labels(visible);seed_ids=np.unique(vl[seeds]);seed_ids=seed_ids[seed_ids>0];visible&=np.isin(vl,seed_ids)
    small=morph(morph(foreground,1,'erode'),1,'dilate')&allowed&~frame_mask
    chroma=data-data.min(axis=2,keepdims=True);strength=chroma.max(axis=2);unit=chroma/np.maximum(np.linalg.norm(chroma,axis=2,keepdims=True),1e-9)
    family_components=0;family_directions=[]
    for evidence in prototypes.values():
        color=np.array(evidence['rgb']);direction=color-color.min()
        if direction.max()<40:continue
        minimum_chroma=max(35.,float(direction.max())*.4)
        direction=direction/max(np.linalg.norm(direction),1e-9)
        if any(np.dot(direction,prior)>.995 and abs(minimum_chroma-threshold)<8 for prior,threshold in family_directions):continue
        family_directions.append((direction,minimum_chroma))
        family=(np.sum(unit*direction,axis=2)>.99)&(strength>=minimum_chroma)&foreground&~frame_mask
        lab,sizes=labels(family)
        for ident,area,(yy,xx) in component_pixels(lab,sizes,12):
            span=np.ptp(xx)+1
            if span<16 or span<(np.ptp(yy)+1)*.7:continue
            visible[yy,xx]=True;family_components+=1
            # These observed samples provide thin-region anchors even when no
            # 3x3 pure patch survives, without inventing missing image pixels.
            seeds[yy,xx]=True
    core=(wide|visible|(small&morph(visible,1,'dilate')))&allowed&~frame_mask
    field={};region,refinement=refine_labels(rgb,foreground,core,radius,contrast,frame_mask,background,field,seed_mask=seeds)
    # An internal ink separator with sediment on both sides belongs to the
    # aggregate sediment region. Fill only observed non-background ink, not
    # white bays, gaps or an interpolated boundary.
    for dy,dx in [(1,0),(0,1),(1,1),(1,-1),(2,0),(2,1),(2,-1)]:
        a=np.zeros_like(region);b=np.zeros_like(region)
        ya=slice(max(0,dy),min(h,h+dy));yb=slice(max(0,-dy),min(h,h-dy));xa=slice(max(0,dx),min(w,w+dx));xb=slice(max(0,-dx),min(w,w-dx))
        a[ya,xa]=region[yb,xb];b[yb,xb]=region[ya,xa]
        region|=foreground&a&b&~frame_mask
    region&=allowed&~frame_mask;semantic_report=None
    if known_basal_pattern(config):
        region,visible,semantic_report=filter_known_gray_sediment(rgb,region,visible,allowed,frame_mask,seed_audit,background,contrast,roi,field)
    coverage=float(region.sum()/max(1,allowed.sum()))
    thin_seed_count=sum(a['kind']=='thin_coherent_interior' for a in seed_audit)+family_components
    low_coverage=coverage<.03
    enough_visible=int(visible.sum())>=20 and sum(a['span_x_px'] for a in seed_audit)>=16
    report=dict(revision=REVISION,method='locally coherent 3x3 visible-fill seeds plus preserved broad interiors',roi_px=roi.tolist(),frame_px=frame,
        background_rgb_estimate=background.tolist(),background_difference=contrast,thin_line_radius_px=radius,learning_window_px=3,
        sediment_fraction=coverage,low_coverage_thin_candidate=low_coverage,thin_seed_component_count=thin_seed_count,color_family_component_count=family_components,seed_evidence=seed_audit,
        corner_refinement=refinement,frame_strokes=frame_report,automatic_region_requires_review=True,
        known_semantic_adapter=semantic_report)
    write_json(out/'thin_layer_preparation.json',report)
    if coverage>.97 or not enough_visible or (low_coverage and thin_seed_count==0):raise ValueError('薄层区域缺少连续可见填充依据；保留原图和薄层核查记录，未强行取点。')
    inner=allowed&~frame_mask;air,_=labels(inner&~region);bottom_ids=[]
    for y in range(bottom,max(top,bottom-12),-1):
        values=air[y,left:right+1];values=values[values>0]
        if len(values)>max(5,(right-left)*.15):bottom_ids=np.unique(values);break
    if not len(bottom_ids):raise ValueError('底部背景不连通；请核对裁剪，薄层核查记录已保留。')
    floor=np.isin(air,bottom_ids);adjacent=np.zeros_like(floor);adjacent[1:]|=floor[:-1];adjacent[:-1]|=floor[1:];adjacent[:,1:]|=floor[:,:-1];adjacent[:,:-1]|=floor[:,1:]
    report['annotation_filter']=symbol_report
    contour_floor=floor
    if semantic_report and semantic_report.get('applied'):
        # Plus-pattern ink can fragment the bottom-connected white basement
        # label.  For this verified convention, use every observed non-sediment
        # pixel as local basement evidence; the deep probe and annotation masks
        # still reject text, internal horizons and legend swatches.
        present_stage=str(config.get('export_metadata',{}).get('source_stage','')).strip().lower()=='present'
        if present_stage:contour_floor=inner&~region
        target,contact_report=basal_contact_target(region,contour_floor,inner,top)
        boxes,annotation_report=annotation_box_mask(rgb,roi)
        annotation_mask|=boxes
        if present_stage:legend_mask,legend_report=bottom_legend_mask(rgb,roi)
        else:legend_mask=np.zeros_like(region);legend_report={'box_count':0,'boxes':[],'rule':'not applied: source_stage is not present'}
        annotation_mask|=legend_mask;target&=~annotation_mask
        # A material-supported steep contact is still a bottom boundary.
        # Angle/column filters also erased real fault throws and exposed
        # contacts, without stopping slanted black fault tails.
        vertical_target_report={'applied':False,'rule':'material contact reconstruction replaces blanket vertical-run deletion'}
        report['basal_contact_filter']=contact_report
        report['annotation_box_filter']=annotation_report
        report['bottom_legend_filter']=legend_report
        report['present_stage_bottom_background']=present_stage
        report['vertical_target_filter']=vertical_target_report
    else:
        target=region&adjacent&inner;target[:top+1]=False
    target&=~annotation_mask
    if target.sum()<8:raise ValueError('可见目标分界不足，未用图框代替底界。')
    fill=(field.get('visible_fill',visible)|visible)&region
    Image.fromarray(fill.astype('uint8')*255).save(out/'adaptive_visible_fill.png')
    distant=foreground&~morph(region,max(2,radius),'dilate');disturbance=morph(distant,radius+1,'dilate');contact=morph(frame_mask,1,'dilate')&morph(target,2,'dilate')
    signed=np.where(region,1.,-1.)*np.maximum(np.abs(field['signed']),1e-4)
    excluded=frame_mask|annotation_mask|~allowed;paths=T.geometry.contours(signed,target,contour_floor,excluded)
    if semantic_report and semantic_report.get('applied'):
        report['vertical_fault_filter']={'applied':False,'rule':'retain steep contacts supported by sediment fill and basement'}
    limits=dict(T.validated.DEFAULTS,probe_px=.75,boundary_tolerance_px=1.25,maximum_connection_px=float(np.hypot(h,w)))
    boundary=morph(target,2,'dilate')
    excluded_ink=annotation_mask if annotation_mask.any() else None
    def supported(a,b):
        if crosses_exclusion(excluded_ink,a,b):return False
        if np.linalg.norm(b-a)<1e-6:return True
        check=T.validated.validate_link(a,b,region,boundary,limits)
        return check['accepted'] and check['support']>=.999999
    paths,anchor_audit=anchor_visible_stroke(paths,region,fill,rgb,frame_mask|annotation_mask,foreground,supported)
    write_json(out/'auto_centerline_before_smoothing.json',dict(boundaries=[dict(id='raw_'+str(i),points_px=p.tolist()) for i,p in enumerate(paths)]))
    paths,smoothing_audit=smooth_visible_stroke(paths,region,fill,rgb,excluded,supported)
    write_json(out/'raster_smoothing_audit.json',dict(method='bounded_local_quadratic',window_radius_px=4.,maximum_shift_px=.5,thin_layer_fraction=.25,changes=smoothing_audit))
    shared_routes=detect_shared(rgb,fill,excluded,roi,paths)
    report['shared_boundary_routes']=shared_routes
    report['shared_boundary_rule']='retain observed shared strokes between two tapering tips; no invented sediment fill or zero depth'
    write_json(out/'thin_stroke_anchor_audit.json',anchor_audit)
    raw=[dict(id='raw_'+str(i),points_px=p.tolist()) for i,p in enumerate(paths)];write_json(out/'auto_centerline_before_cleanup.json',dict(boundaries=raw))
    sources,faults,cleanup,budgets,rejected=protected_sources(paths,disturbance,morph(disturbance|contact,5,'dilate'),excluded,region,fill,rgb,supported,frame_mask)
    if not sources:raise ValueError('排除图框后未取得可靠底界，核查候选已保留。')
    if config.get('word_strokes_px') and not semantic_report:
        report['native_contacts']=annotation_ink.recover_contacts(
            config['word_strokes_px'], sources, region, floor, fill, target,
            annotation_mask, frame_mask, symbol_report.get('arrow_boxes_px', ()))
    report.update(candidate_pixel_count=int(target.sum()),point_position_rule='zero crossing between observed sediment fill and bottom-connected background',
        stroke_anchor_count=len(anchor_audit),maximum_stroke_anchor_shift_px=.75,raster_smoothing=dict(method='bounded_local_quadratic',maximum_shift_px=.5,changed_point_count=len(smoothing_audit),sharp_corners_protected=True,partition_endpoints_fixed=True),fault_junctions=faults,constrained_fault_count=sum(bool(a.get('applied')) for a in faults),thin_layer_budgets=budgets,
        thin_protected_source_count=sum(a['thin_layer'] for a in budgets),frame_segment_exclusions=rejected,
        micro_bend_cleanup=dict(tolerance_px=1.5,curve_tolerance_px=.25,sustained_curvature_guard=True,local_ink_evidence_required=True,thin_tolerance_max_px=.35,thin_tip_projection=False,visible_tip_adjustments=[dict(before_px=a['before_px'][-1],after_px=a['after_tip_px']) for a in cleanup if a['kind']=='visible_tip_alignment']),
        limits=['Raster estimates require review.','No fixed sediment hue.','Unobserved coincidences require reviewed tracing; visible shared candidates are recorded.','All valid trace crossings are retained; no maximum-y filtering.'])
    write_json(out/'automatic_preparation.json',report);write_json(out/'thin_layer_preparation.json',report)
    write_json(out/'auto_centerline_candidates.json',dict(boundaries=sources));write_json(out/'micro_bend_cleanup_audit.json',cleanup);write_json(out/'fault_junction_audit.json',faults)
    masks={'auto_sediment_region.png':region,'auto_frame_exclusion_mask.png':frame_mask,'auto_uncertain_mask.png':morph(disturbance,radius+1,'dilate')&morph(target,2,'dilate')|contact,'auto_frame_contact_mask.png':contact,
           'auto_annotation_exclusion_mask.png':annotation_mask}
    for name,mask in masks.items():Image.fromarray(mask.astype('uint8')*255).save(out/name)
    Image.fromarray(np.where(target,0,255).astype('uint8')).save(out/'auto_boundary.png')
    prepared=dict(config,mode='vector-candidates',roi_px=roi.tolist(),sediment_mask=str((out/'auto_sediment_region.png').resolve()),boundary_mask=str((out/'auto_boundary.png').resolve()),candidates=str((out/'auto_centerline_candidates.json').resolve()),auto_report=report,
        auto_uncertain_mask=str((out/'auto_uncertain_mask.png').resolve()),auto_frame_contact_mask=str((out/'auto_frame_contact_mask.png').resolve()),auto_frame_exclusion_mask=str((out/'auto_frame_exclusion_mask.png').resolve()),
        validation=dict(config.get('validation',{}),probe_px=.75,boundary_tolerance_px=1.25))
    prepared['auto_annotation_exclusion_mask']=str(annotation_path.resolve())
    if frame is not None:prepared['frame_px']=frame
    return prepared


def audit_nodes(config,base,out,meta):
    out=Path(out);graph=read_json(out/'graph.json');report=config['auto_report'];image=Image.open(out/'source_preview.png').convert('RGB');rgb=np.asarray(image)
    region=np.asarray(Image.open(out/'sediment_region_mask.png'))>=128;fill=np.asarray(Image.open(out/'adaptive_visible_fill.png'))>=128;frame_mask=np.asarray(Image.open(out/'auto_frame_exclusion_mask.png'))>=128
    sources={s['id']:np.asarray(s['points_px']) for s in read_json(out/'auto_centerline_candidates.json')['boundaries']};roi=config['roi_px'];frame=config.get('frame_px',roi);rows=[];thin_rows=[]
    def inside(q):return roi[0]<=q[0]<=roi[2] and roi[1]<=q[1]<=roi[3]
    def get(mask,q):
        x,y=np.rint(q).astype(int);return 0<=x<mask.shape[1] and 0<=y<mask.shape[0] and bool(mask[y,x])
    def normal_at(node):
        points=sources.get(node.get('source_segment_id'))
        if points is None or len(points)<2:return np.array([1.,0.])
        q=np.array([node['pixel_x'],node['pixel_y']]);a=points[:-1];b=points[1:];v=b-a;t=np.clip(np.sum((q-a)*v,axis=1)/np.maximum(np.sum(v*v,axis=1),1e-12),0,1);i=np.argmin(np.sum((a+t[:,None]*v-q)**2,axis=1));return v[i]
    for n in graph['nodes']:
        point=np.array([n['pixel_x'],n['pixel_y']]);tangent=normal_at(n);thickness,visible=local_thickness(point,tangent,fill,rgb,region)
        n['thin_layer_guard']=thickness<8;n['local_visible_thickness_px']=round(thickness,3)
        reasons=n.setdefault('review_reasons',[])
        if thickness<1.5 or not visible:reasons.append('thin_layer_overlap');n['needs_review']=True
        for side,x in [('left',frame[0]),('right',frame[2])]:
            if abs(point[0]-x)>6:continue
            length=np.linalg.norm(tangent);normal=np.array([-tangent[1],tangent[0]])/max(length,1e-9);verified=False
            for d in [.5,.75,1.,1.25]:
                a=point+normal*d;b=point-normal*d
                if inside(a) and inside(b) and not get(frame_mask,a) and not get(frame_mask,b) and get(region,a)!=get(region,b):verified=True;break
            on_frame=get(frame_mask,point);contact=False
            for dx in [-1,0,1]:
                if get(frame_mask,point+[dx,0]):contact=True
            columns=[a['position_px'] for a in report.get('frame_strokes',{}).get('adaptive_strokes',[]) if a.get('side')==side and a.get('axis')=='v']
            contact |= any(abs(point[0]-column)<=1.5 for column in columns)
            status='verified_interface' if verified and not on_frame and not contact else 'frame_contact_review' if contact else 'edge_interface_review'
            if status!='verified_interface':
                reasons.append('edge_frame_ink_suspect' if on_frame else 'edge_contact_occluded' if contact else 'edge_interface_ambiguous');n['needs_review']=True
            rows.append(dict(side=side,node_id=n['node_id'],pixel_x=n['pixel_x'],pixel_y=n['pixel_y'],status=status,two_sided_interface=verified,frame_ink_at_point=on_frame,local_visible_thickness_px=thickness))
        n['review_reasons']=list(dict.fromkeys(reasons))
        if thickness<8:thin_rows.append(dict(node_id=n['node_id'],pixel_x=n['pixel_x'],pixel_y=n['pixel_y'],local_visible_thickness_px=thickness,visible_fill_supported=visible,needs_review=n.get('needs_review',False)))
    summaries={}
    boundary=np.asarray(Image.open(out/'auto_boundary.png'))<128
    for side,x in [('left',frame[0]),('right',frame[2])]:
        selected=[r for r in rows if r['side']==side];lo=max(0,round(x)-6);hi=min(region.shape[1],round(x)+7);count=int(boundary[:,lo:hi].sum())
        summaries[side]=dict(examined_point_count=len(selected),verified_point_count=sum(r['status']=='verified_interface' for r in selected),review_point_count=sum(r['status']!='verified_interface' for r in selected),visible_target_pixel_count=count,
            status='needs_review' if any(r['status']!='verified_interface' for r in selected) or (count and not selected) else 'checked_visible_interface' if selected else 'no_visible_target')
    audit=dict(schema='sediment-edge-audit-v1',frame_px=list(frame),edge_band_px=6,sides=summaries,excluded_segment_count=len(report.get('frame_segment_exclusions',[])),excluded_segments=report.get('frame_segment_exclusions',[]),note='Only observed frame ink is excluded; visible geological tips remain, occluded contacts require review.')
    thin=dict(schema='sediment-thin-layer-audit-v1',guarded_point_count=len(thin_rows),ambiguous_point_count=sum('thin_layer_overlap' in n['review_reasons'] for n in graph['nodes']),protected_source_count=report['thin_protected_source_count'],learning_window_px=3,thin_tip_projection=False)
    graph.update(edge_audit=audit,thin_layer_audit=thin);graph['review_reason_labels'].update(REVIEW_LABELS)
    shared=report.get('shared_boundary_routes',[])
    if shared:
        previous_ids={n['node_id'] for n in graph['nodes']}
        append_routes(graph,shared)
        for node in graph['nodes']:
            if node.get('point_kind')=='shared_boundary_sample':
                node.update(T.validated.physical([node['pixel_x'],node['pixel_y']],graph['calibration']))
                node['depth_m']=node['depth_km']*1000 if node['depth_km'] is not None else None
        meta.update(valid_point_count=len(graph['nodes']),continuous_point_count=len(graph['nodes']),
                    validated_connection_count=len(graph['edges']),shared_boundary_summary=graph['shared_boundary_summary'])
        # Preserve extraction order and point IDs. New shared samples are
        # appended; no ordinary point is silently removed or renumbered.
        graph['chains'].extend([n['node_id'] for n in graph['nodes'] if n.get('source_segment_id')==r['id']] for r in shared)
        added=[n for n in graph['nodes'] if n['node_id'] not in previous_ids]
        # The diagnostic trace report must agree with the recovered graph,
        # rather than still reporting this observed interval as missing.
        with (out/'trace_summary.csv').open(encoding='utf-8-sig',newline='') as stream:trace_rows=list(csv.DictReader(stream))
        added_counts={}
        for node in added:
            x=round(node['pixel_x'],7);added_counts[x]=added_counts.get(x,0)+1
        for row in trace_rows:
            count=added_counts.get(round(float(row['pixel_x']),7),0)
            if count:
                row['valid_intersection_count']=int(row['valid_intersection_count'])+count
                row['candidate_intersection_count']=int(row['candidate_intersection_count'])+count
        T.validated.table(out/'trace_summary.csv',trace_rows,['trace_id','pixel_x','candidate_intersection_count','valid_intersection_count'])
        regular=[r for r in trace_rows if r.get('regular_trace') in (True,'True','true','1')]
        if regular:
            meta['regular_detected_count']=sum(int(r['valid_intersection_count'])>0 for r in regular)
            meta['regular_missing_count']=sum(int(r['valid_intersection_count'])==0 for r in regular)
            meta['multi_intersection_trace_count']=sum(int(r['valid_intersection_count'])>1 for r in regular)
            meta['unexplained_missing_trace_count']=sum(int(r['valid_intersection_count'])==0 and r.get('frame_guard') not in (True,'True','true','1') and r.get('adjusted_visible_tip') not in (True,'True','true','1') for r in regular)
        with (out/'all_intersections.csv').open(encoding='utf-8-sig',newline='') as stream:intersections=list(csv.DictReader(stream))
        intersections.extend(dict(n,status='valid_shared_boundary',trace_id='shared',intersection_id=i) for i,n in enumerate(added,1))
        T.validated.table(out/'all_intersections.csv',intersections,['trace_id','intersection_id','status','node_id','pixel_x','pixel_y'])
    excluded=load_exclusion(config.get('auto_annotation_exclusion_mask'))
    reconnect(graph,(rgb,region,fill),read_json(out/'auto_centerline_candidates.json')['boundaries'],excluded=excluded)
    T.validated.add_display_metadata(graph,excluded);classify_review(graph,(rgb,region,fill))
    meta.update(validated_connection_count=len(graph['edges']),pending_connection_count=len(graph['pending']),connection_repair=graph['connection_repair'])
    write_json(out/'connection_repair_audit.json',graph['connection_repair'])
    T.validated.table(out/'connections.csv',graph['edges'],['from_node','to_node','status','support','length_px'])
    T.validated.table(out/'unresolved_connections.csv',graph['pending'],['from_node','to_node','status','reason'])
    meta.update(edge_audit=audit,thin_layer_audit=thin,review_confidence_summary=graph['review_confidence_summary'],review_region_count=len(graph.get('position_review_regions',[])),display_bridge_count=len(graph.get('display_bridges',[])))
    write_json(out/'edge_audit.json',audit);T.validated.table(out/'edge_point_audit.csv',rows,['side','node_id','pixel_x','pixel_y','status','two_sided_interface','frame_ink_at_point','local_visible_thickness_px'])
    write_json(out/'thin_layer_audit.json',thin);T.validated.table(out/'thin_layer_point_audit.csv',thin_rows,['node_id','pixel_x','pixel_y','local_visible_thickness_px','visible_fill_supported','needs_review'])
    write_json(out/'graph.json',graph);T.validated.table(out/'bottom_points.csv',graph['nodes'],['node_id','polyline_id','point_id','pixel_x','pixel_y','distance_km','depth_km','point_kind','needs_review'])
    return meta
