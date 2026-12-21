"""Local recognition of framed, north-up maps with integer degree ticks and colored straight lines."""
import json
import math
from pathlib import Path
import re
import subprocess
import tempfile
import unicodedata

import numpy as np
from PIL import Image

from navigation.geometry import locate


def bands(mask):
    a = np.flatnonzero(np.diff(np.r_[False, mask, False]))
    return list(zip(a[::2].tolist(), a[1::2].tolist()))


def frame_axis(mask):
    # Two long parallel frame edges and inward ticks on both of them.
    edges = bands(mask.mean(axis=1) > .63)
    if len(edges) != 2:
        return []
    (a,b),(c,d) = edges
    if c-b < .58 * len(mask) or max(b-a,d-c) > 16:
        return []
    pad = max(5, round(len(mask)*.009))
    both = (mask[b:b+pad].mean(0) > .72) & (mask[c-pad:c].mean(0) > .72)
    inner = [(u+v-1)/2 for u,v in bands(both) if v-u <= 12]
    return [(a+b-1)/2, (c+d-1)/2], inner


def frame(im):
    dark = np.asarray(im).max(2) < 112
    vertical, horizontal = frame_axis(dark.T), frame_axis(dark)
    if not vertical or not horizontal:
        return
    def ticks(pair, inner):
        l,r = pair
        return [l]+[x for x in inner if l+.035*(r-l)<x<r-.035*(r-l)]+[r]
    xs = ticks(vertical[0],horizontal[1])
    ys = ticks(horizontal[0],vertical[1])
    if not all(3 <= len(ts) <= 9 and max(np.diff(ts)) < min(np.diff(ts))*1.12 for ts in (xs,ys)):
        return
    if min(xs[0],ys[0]) < 12:
        return
    return xs,ys


def components(mask, gap):
    # Join fragments of one thick ink stroke across narrow crossings.
    yy,xx = np.where(mask)
    if len(xx)<50 or len(xx)>min(150000, mask.size*.08):
        return
    bins = {}
    for i,cell in enumerate(zip((xx//gap).tolist(),(yy//gap).tolist())):
        bins.setdefault(cell,[]).append(i)
    while bins:
        cell,indices = bins.popitem()
        stack = [cell]
        while stack:
            x,y = stack.pop()
            for a in (x-1,x,x+1):
                for b in (y-1,y,y+1):
                    extra = bins.pop((a,b),None)
                    if extra:
                        stack.append((a,b))
                        indices.extend(extra)
        if len(indices)>50:
            yield np.column_stack((xx[indices],yy[indices]))


def line_candidates(im, xs, ys):
    rgb = np.asarray(im,dtype=np.int16)
    side = min(xs[-1]-xs[0],ys[-1]-ys[0])
    for channel in (1,2,0):
        mask = rgb[:,:,channel] - np.maximum(rgb[:,:,(channel+1)%3],rgb[:,:,(channel+2)%3]) > 50
        mask[:math.ceil(ys[0])] = mask[math.ceil(ys[-1]):] = False
        mask[:,:math.ceil(xs[0])] = mask[:,math.ceil(xs[-1]):] = False
        for pts in components(mask,max(3,round(side*.008))):
            center = pts.mean(0)
            if np.ptp(pts,axis=0).max() < .07*side:
                continue
            vec = np.linalg.svd(pts-center,full_matrices=False)[2][0]
            if vec[0]<0:
                vec = -vec
            along = (pts-center) @ vec
            off = (pts-center) @ np.array([-vec[1],vec[0]])
            length = np.ptp(along)
            width = np.ptp(np.quantile(off,[.005,.995]))
            coverage = len(np.unique(np.floor(along)))/(length+1)
            if length < side*.08 or width > .07*length or coverage < .84 or np.max(np.diff(np.sort(along))) > length*.10:
                continue
            ends = [center+vec*v for v in (along.min(),along.max())]
            yield dict(ends=[p.tolist() for p in ends],width=float(width),coverage=float(coverage),
                       angle=math.degrees(math.atan2(vec[1],vec[0])))


def label_tiles(im,xs,ys,routes):
    # Each row in the contact sheet stays associated with its own source position.
    left,top = int(xs[0])-2,int(ys[0])-2
    step = int(min(np.diff(xs))*.38)
    for i,x in enumerate(xs):
        yield 'x'+str(i),im.crop((max(0,int(x)-step),0,min(im.width,int(x)+step),top))
    pad = min(int(min(np.diff(ys))*.25),int(1.14*top))
    for i,y in enumerate(ys):
        yield 'y'+str(i),im.crop((0,max(0,int(y)-pad),left,min(im.height,int(y)+pad)))
    # The isolated latitude hemisphere is often dropped by single-character OCR.
    # Reassemble the printed first tick and its suffix as one OCR token.
    suffix = im.crop((0,round(ys[0])+pad,left,round(ys[0]+(ys[1]-ys[0])*.48)))
    sy,sx = np.where(np.asarray(suffix).max(2)<120)
    if len(sx):
        suffix=suffix.crop((int(min(sx)),int(min(sy)),int(max(sx))+1,int(max(sy))+1))
        strip=Image.new('RGB',(2*left,2*pad),'white')
        strip.paste(im.crop((0,int(ys[0])-2,left,round(ys[0])+pad)),(0,pad-int(top*.48)))
        strip.paste(suffix,(left+1,pad-suffix.height//2))
        yield 'north',strip
    r = max(42,round(min(im.size)*.10))
    for j,route in enumerate(routes):
        for k,(x,y) in enumerate(route['ends']):
            x,y=round(x),round(y)
            square = im.crop((x-r,y-r,x+r,y+r))
            for delta in (-3,3):
                placed = square.rotate(route['angle']+delta,fillcolor='white',resample=Image.Resampling.BICUBIC)
                l,h = int(.73*r),int(.245*r)
                crop = placed.crop((r-l if k==0 else r+4,r-h,r-4 if k==0 else r+l,r+h))
                yield 'r%d.%d.%d'%(j,k,delta),crop


def read_tiles(tiles, script):
    tiles=list(tiles)
    result={}
    for offset in range(0,len(tiles),40):
        part=tiles[offset:offset+40]
        w,h=460,200
        out=Image.new('RGB',(w*4,h*math.ceil(len(part)/4)),'white')
        for i,(key,crop) in enumerate(part):
            arr=np.asarray(crop).max(2)
            yy,xx=np.where(arr<125)
            if not len(xx):
                continue
            if not key.startswith('r'):
                crop=crop.crop((int(min(xx)),int(min(yy)),int(max(xx))+1,int(max(yy))+1))
            scale=min((w-60)/crop.width,(h-44)/crop.height,4 if key.startswith('r') else 2.7)
            resized=crop.resize((round(crop.width*scale),round(crop.height*scale)),Image.Resampling.BICUBIC)
            out.paste(resized,((i%4)*w+30,(i//4)*h+(h-resized.height)//2))
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/'labels.png'
            out.save(f)
            cmd=['powershell.exe','-NoProfile','-ExecutionPolicy','Bypass','-File',str(script),
                 '-ImagePath',str(f),'-Language','en-US']
            run=subprocess.run(cmd,capture_output=True,timeout=25,check=True)
            words=json.loads(run.stdout)['words']
        for i,(key,_) in enumerate(part):
            items=[v for v in words if int((v['x']+v['width']/2)//w)==i%4 and int((v['y']+v['height']/2)//h)==i//4]
            raw=''.join(v['text'] for v in sorted(items,key=lambda o:o['x']))
            result[key]=unicodedata.normalize('NFKC',raw).upper()
    return result


VERSION='framed-degree-endpoints-v1'
METHOD='automatic_raster_graticule_endpoints'
QUALITY='raster_graticule_estimate'


def controls_from_ticks(xs,ys,labels):
    values=[]
    for prefix,ticks,hemis in [('x',xs,'EW'),('y',ys,'NS')]:
        numbers=[]
        signs=set()
        degree_count=0
        for i in range(len(ticks)):
            raw=labels[prefix+str(i)]
            m=re.fullmatch(r'(\d{1,3})([°º。˚]?)(['+hemis+r']?)',raw)
            if not m:
                return
            numbers.append(int(m[1]))
            degree_count+=bool(m[2])
            if m[3]:
                signs.add(m[3])
        if prefix=='y':
            m=re.fullmatch(str(numbers[0])+r'[^A-Z0-9]{0,2}([NS])',labels.get('north',''))
            if m:
                signs.add(m[1])
        if len(signs)!=1 or degree_count<2:
            return
        sign=-1 if signs.pop() in 'WS' else 1
        steps=np.diff(numbers)*sign
        if len(set(steps))!=1 or steps[0]*(1 if prefix=='x' else -1)<=0:
            return
        values.append([v*sign for v in numbers])
    lons,lats=values
    return [dict(x=x,y=y,longitude=lon,latitude=lat)
            for x,lon in zip(xs,lons) for y,lat in zip(ys,lats)
            if x in (xs[0],xs[-1]) or y in (ys[0],ys[-1])]


def line_evidence(pages,profile):
    # Match the actual line's sentence only. Never infer direction from page order.
    if not re.fullmatch(r'[A-Z]{1,8}\d{1,6}',profile):
        return
    directions={'西北':'NW','东南':'SE','东北':'NE','西南':'SW','西':'W','东':'E','北':'N','南':'S'}
    directions.update({v:v for v in directions.values()})
    direction='|'.join(sorted(directions,key=len,reverse=True))
    anchor=r'(?<![A-Z0-9])'+re.escape(profile)+r'(?![A-Z0-9])'
    patterns=[
        re.compile(anchor+r'(?:测线)?(?:剖面)?(?:全长|长度|长)[:为约]?(\d+(?:\.\d+)?)(?:KM|千米|公里)[,、。]?('+direction+r')端(?:始于|起于|为起点|为起始点)'),
        re.compile(anchor+r'\s+(?:IS\s+)?(\d+(?:\.\d+)?)\s*KM(?:\s+LONG)?(?:,\s*|\s+AND\s+|\s+)(?:STARTS|STARTING|BEGINS)\s+(?:IN|AT|FROM)\s+(?:THE\s+)?('+direction+r')\b'),
    ]
    hits={}
    for page in pages:
        text=unicodedata.normalize('NFKC',page.get('text','')).upper()
        for line in text.splitlines():
            for pattern,content in zip(patterns,(re.sub(r'\s+','',line),line)):
                for m in pattern.finditer(content):
                    hits[(float(m[1]),directions[m[2]])]=dict(page=page['page'],text=m[0])
    if len(hits)==1:
        (length,start),source=next(iter(hits.items()))
        if 0 < length < 3000:
            return dict(profile=profile,length_km=length,start=start,source=source)


def recognize(im,script):
    bounds=frame(im)
    if not bounds:
        return {}
    xs,ys=bounds
    lines=list(line_candidates(im,xs,ys))
    if not 1<=len(lines)<=16:
        return {}
    labels=read_tiles(label_tiles(im,xs,ys,lines),script)
    controls=controls_from_ticks(xs,ys,labels)
    return dict(size=list(im.size),lines=lines,observations=labels,controls=controls)


def label_agrees(raw,profile):
    # Only a digit position may repair the common OCR 0/O ambiguity.
    name=re.fullmatch(r'([A-Z]+)(\d+)',profile)
    return bool(name and raw.startswith(name[1]) and raw[len(name[1]):].replace('O','0')==name[2])


def match_line(data,info,box,page,direction,segment_km):
    profile=info['profile']
    if not data:
        return None,'frame_or_lines_missing'
    if not data['controls']:
        return None,'insufficient_readable_graticule_ticks'
    obs=data['observations']
    hits=[]
    for index,line in enumerate(data['lines']):
        for side in (0,1):
            seen=[v for k,v in obs.items() if k.startswith(f'r{index}.{side}.')]
            if sum(label_agrees(v,profile) for v in seen)>=2:
                hits.append((line,side,seen))
    if len(hits)!=1:
        return None,'map_line_label_not_unique' if hits else 'raster_survey_label_unreadable'
    line,side,seen=hits[0]
    w,h=data['size']
    l,t,r,b=box
    def pdf(p):
        return [l+(p[0]+.5)*(r-l)/w,t+(p[1]+.5)*(b-t)/h]
    ends=line['ends']
    d=info['start']
    if direction and direction.get('left')!=d:
        return None,'map_line_and_section_direction_disagree'
    vector=np.array([int('E' in d)-int('W' in d),int('S' in d)-int('N' in d)])
    delta=np.subtract(ends[0],ends[1])
    cosine=float(delta@vector)/(np.linalg.norm(delta)*np.linalg.norm(vector))
    if abs(cosine)<.92:
        return None,'map_line_and_section_direction_disagree'
    ordered=ends if cosine>0 else ends[::-1]
    points=[]
    pixel_error=max(2,line['width']/2)
    for i,(x,y) in enumerate(ordered):
        try:
            result=locate(data['controls'],dict(x=x,y=y),w,h,pixel_error)
        except ValueError:
            return None,'map_registration_failed'
        if not result['geometry_acceptable']:
            return None,'map_registration_failed'
        px,py=pdf((x,y))
        points.append(dict(point_order=i,point_role=('start','end')[i],x=px,y=py,
                           longitude_deg_e=result['longitude_deg_e'],latitude_deg_n=result['latitude_deg_n'],
                           estimated_registration_error_m=result['estimated_registration_error_m']))
    length=segment_km(*[(p['longitude_deg_e'],p['latitude_deg_n']) for p in points])
    if abs(length/info['length_km']-1)>.05:
        return None,'survey_length_mismatch'
    evidence=dict(model=VERSION,profile=profile,source=info['source'],direction=d,reference_length_km=info['length_km'],
                  length_km=round(length,5),length_difference_pct=round(abs(length/info['length_km']-1)*100,3),
                  control_count=len(data['controls']),controls=data['controls'],tick_ocr={k:v for k,v in obs.items() if not k.startswith('r')},
                  image_bbox_pdf=box,image_size=data['size'],endpoints_px=ordered,observed_labels=seen,
                  pixel_error=pixel_error,leave_one_out_max_m=result['leave_one_out_max_m'],stroke_coverage=line['coverage'],
                  absolute_position_accuracy_m=None,coordinate_status='approximate')
    estimate=dict(method=METHOD,datum='published_geographic_graticule',coordinate_crs='published_geographic_graticule',
                  coordinate_quality=QUALITY,route_points=points,page=page,point_interpolation=None,
                  estimated_registration_error_m=result['estimated_registration_error_m'],evidence=evidence)
    angle=math.radians(line['angle'])
    p=np.array(ends[side])
    middle=p+(.038*min(w,h)*(1 if side else -1))*np.array([math.cos(angle),math.sin(angle)])
    a=.027*min(w,h)
    return dict(page=page,label=profile,label_text=seen[0],label_source='rotated_endpoint_ocr',
                label_bbox=pdf(middle-a)+pdf(middle+a),label_observation=seen,
                path_pdf_points=[pdf(p) for p in ordered],direction_confirmed=True,method=METHOD,
                direction_evidence=info,geographic_coordinates_inferred=True,estimate=estimate),None


def accepts_span(rows, length_km):
    """Require measured coverage at both extrema; shortening must not shift a modern endpoint."""
    if len(rows)<2 or not math.isfinite(length_km) or length_km<=0:
        return False
    try:
        x0,x1=[float(row['chainage_km']) for row in (rows[0],rows[-1])]
    except (KeyError,ValueError,TypeError):
        return False
    return (all(r.get('x_type')=='chainage_km' for r in (rows[0],rows[-1]))
            and 0 <= x0 <= .01*length_km and abs(x1/length_km-1)<=.01)


def profile_matches(folder, spec, estimate):
    import csv
    table=folder/Path(spec['filename']).name
    with table.open(encoding='utf-8-sig',newline='') as stream:
        rows=csv.DictReader(stream)
        first=last=next(rows,None)
        if not first:
            return False
        for last in rows:
            pass
    return accepts_span([first,last],estimate['evidence']['reference_length_km'])


def valid_record(record):
    evidence=record.get('evidence') or {}
    return (isinstance(evidence,dict) and record.get('datum')=='published_geographic_graticule'
            and record.get('coordinate_quality')==QUALITY and evidence.get('model')==VERSION
            and evidence.get('profile')==record.get('resolved_profile_id')
            and evidence.get('control_count',0)>=4 and 0<=evidence.get('length_difference_pct',100)<=5
            and 0<record.get('estimated_registration_error_m',0)<=2000
            and not record.get('point_interpolation')
            and [p.get('point_role') for p in record.get('route_points',[])]==['start','end'])
