"""Observed straight strokes in scanned location maps, independent of GPS.

Raster geometry only supplies candidates. An exact nearby survey label and
unambiguous path match are still required by survey_location.match_map.
"""
import math
import numpy as np


def consolidate(paths):
    result=[]
    for item in sorted(paths,key=lambda p:-math.dist(*p['points_px'])):
        a,b=np.asarray(item['points_px']);axis=(b-a)/np.linalg.norm(b-a);length=np.linalg.norm(b-a)
        duplicate=False
        for kept in result:
            c,d=np.asarray(kept['points_px']);vector=(d-c)/np.linalg.norm(d-c)
            if abs(axis@vector)<.9993:continue
            offsets=np.array([c-a,d-a]);normal=np.array([-axis[1],axis[0]])
            if np.max(np.abs(offsets@normal))>2.5:continue
            low,high=sorted(offsets@axis);overlap=max(0,min(length,high)-max(0,low))
            if overlap>=.8*min(length,high-low):duplicate=True;break
        if not duplicate:result.append(item)
    return result


def straight_strokes(rgb,minimum_length=90):
    a=np.asarray(rgb).astype('int16');chroma=a.max(axis=2)-a.min(axis=2)
    masks=[('colored', (chroma>50)&(a.min(axis=2)<160)),('neutral',(a.max(axis=2)<95)&(chroma<25))]
    result=[]
    for kind,mask in masks:
        yy,xx=np.nonzero(mask)
        if len(xx)<minimum_length:continue
        # Bound the Hough workload for dense scanned stipple/hatch maps.
        stride=max(1,math.ceil(len(xx)/50000));points=np.column_stack([xx[::stride],yy[::stride]])
        diagonal=math.ceil(math.hypot(*mask.shape));peaks=[]
        for angle in np.arange(0,180,.5):
            theta=math.radians(angle);normal=np.array([math.cos(theta),math.sin(theta)])
            rho=np.rint(points@normal).astype(int)+diagonal
            counts=np.bincount(rho,minlength=2*diagonal+1)
            for index in np.argpartition(counts,-min(4,len(counts)))[-4:]:
                if counts[index]>=max(22,minimum_length*.45/stride):peaks.append((int(counts[index]),angle,index-diagonal))
        accepted=[];all_points=np.column_stack([xx,yy])
        for score,angle,rho in sorted(peaks,reverse=True):
            theta=math.radians(angle);normal=np.array([math.cos(theta),math.sin(theta)]);direction=np.array([-normal[1],normal[0]])
            if any(abs(angle-other_angle)<2 and abs(rho-other_rho)<4 for other_angle,other_rho in accepted):continue
            selected=all_points[np.abs(all_points@normal-rho)<=1.5]
            t=selected@direction;positions=np.unique(np.rint(t).astype(int))
            if not len(positions):continue
            cuts=np.r_[0,np.flatnonzero(np.diff(positions)>5)+1,len(positions)]
            kept=False
            for start,end in zip(cuts,cuts[1:]):
                part=positions[start:end];length=int(part[-1]-part[0]) if len(part) else 0
                if length<minimum_length or len(part)/(length+1)<.92:continue
                values=selected[(t>=part[0]-1)&(t<=part[-1]+1)]
                center=values.mean(axis=0);_,_,vectors=np.linalg.svd(values-center,full_matrices=False);axis=vectors[0]
                along=(values-center)@axis;first=center+axis*along.min();last=center+axis*along.max()
                # Page/map frames alone cannot identify a survey. Axis-aligned
                # raster strokes are left out until a legend confirms them.
                delta=np.abs(last-first)
                if min(delta)<3:continue
                if any(max(np.linalg.norm(first-p[0]),np.linalg.norm(last-p[-1]))<8 or max(np.linalg.norm(first-p[-1]),np.linalg.norm(last-p[0]))<8 for p in [r['points_px'] for r in result]):continue
                color=np.median(a[values[:,1],values[:,0]],axis=0)/255
                result.append(dict(points_px=[first.tolist(),last.tolist()],color=color.tolist(),
                    raster_evidence=dict(method='continuous_raster_stroke',coverage=round(len(part)/(length+1),4),kind=kind)))
                kept=True
            if kept:accepted.append((angle,rho))
            if len(result)>=180:break
    return consolidate(result)


def unrotate_box(box,original_size,rotated_size,degrees):
    angle=math.radians(degrees);c,s=math.cos(angle),math.sin(angle)
    ox,oy=(np.array(original_size)-1)/2;rx,ry=(np.array(rotated_size)-1)/2
    corners=[]
    for x,y in [(box[0],box[1]),(box[0],box[3]),(box[2],box[1]),(box[2],box[3])]:
        x-=rx;y-=ry;corners.append((c*x-s*y+ox,s*x+c*y+oy))
    points=np.asarray(corners);return [float(points[:,0].min()),float(points[:,1].min()),float(points[:,0].max()),float(points[:,1].max())]
