"""Numbered PDF survey strokes on maps with a shared hemisphere per axis."""
import math
import re
import numpy as np
from .automatic import DIRECTIONS, OTHER_DATUM

QUALITY='vector_graticule_estimate'
METHOD='published_numbered_vector_endpoints'


def valid_record(record):
    evidence=record.get('evidence')
    if not isinstance(evidence,dict):return False
    fits=evidence.get('grid_fits') or []
    return (record.get('datum')=='published_geographic_graticule'
            and record.get('coordinate_quality')==QUALITY
            and evidence.get('profile')==str(record.get('resolved_profile_id','')).upper()
            and len(fits)==2 and all(len(f.get('pixels',[]))>=3 and f.get('residual_pt',2)<=1.2 for f in fits)
            and not record.get('point_interpolation')
            and [p.get('point_role') for p in record.get('route_points',[])]==['start','end'])


def group_direction(figure):
    # Do not interpret N and E inside a restoration as compass directions.
    frames=figure.get('native_frames_pt') or []
    if not frames or figure.get('page_rotation_clockwise'):return None
    x0,top,x1,_=frames[0]
    if any(abs(a-x0)+abs(b-x1)>.1*(x1-x0) for a,_,b,_ in frames):return None
    labels=set()
    for w in figure.get('axis_words_pt',[]):
        name=w['text'].strip().upper()
        x=((w['x0']+w['x1'])/2-x0)/(x1-x0)
        if name in ('NE','NW','SE','SW') and top-16<=(w['top']+w['bottom'])/2<=top and 0<=x<=1:
            if x<.2 or x>.8:labels.add(name if x>.8 else name.translate(str.maketrans('NSEW','SNWE')))
    if len(labels)==1:
        right=labels.pop()
        return dict(left=right.translate(str.maketrans('NSEW','SNWE')),right=right,
                    evidence='Printed compass at top of aligned panels, opposite end inferred')


def numbered_labels(chars):
    # PDF drawing order can put the next, unrelated number right after a label.
    # Break at changes in orientation or a discontinuity on the text baseline.
    runs=[]
    for c in chars:
        m=c.get('matrix')
        if not m or len(c['text'])!=1 or not c['text'].isascii():
            runs.append([])
            continue
        prev=runs[-1][-1]['matrix'] if runs and runs[-1] else None
        if not prev or m[:2]!=prev[:2] or math.dist(m[4:],prev[4:])>12:
            runs.append([])
        runs[-1].append(c)
    result=[]
    for run in runs:
        for match in re.finditer(r'\bLine\s*(\d{1,4})\b',''.join(c['text'] for c in run),re.I):
            group=run[match.start():match.end()]
            a,b=group[0]['matrix'][:2]
            if not math.hypot(a,b):continue
            result.append(dict(name='Line '+match[1],axis=[a,-b],
                bbox=[min(c['x0'] for c in group),min(c['top'] for c in group),
                      max(c['x1'] for c in group),max(c['bottom'] for c in group)]))
    return result


def fit_axis(ticks,index):
    letters='EW' if index==0 else 'NS'
    anchors=[t for t in ticks if t[3] and t[3] in letters]
    if not anchors or len({t[3] for t in anchors})!=1:return None
    anchor=anchors[0]
    if any(abs(t[1-index]-anchor[1-index])>5 for t in anchors):return None
    sign=-1 if anchor[3] in 'WS' else 1
    pairs=sorted((t[index],sign*t[2]) for t in ticks if abs(t[1-index]-anchor[1-index])<=5
                 and t[3] in ('',anchor[3]))
    if len(pairs)<3:return None
    pixels,values=np.array(pairs).T
    if np.ptp(pixels)<50 or len(set(values))!=len(values) or max(abs(values))>(180,90)[index]:return None
    slope,intercept=np.polyfit(pixels,values,1)
    if slope*(-1 if index else 1)<=0:return None
    residual=float(max(abs((values-intercept)/slope-pixels)))
    if residual>1.2:return None
    return dict(pixels=pixels.tolist(),values=values.tolist(),slope=float(slope),intercept=float(intercept),
                residual_pt=residual,hemisphere=anchor[3])


def match(page,profile,direction):
    if not direction or OTHER_DATUM.search(page['text']):return None
    labels=[l for l in page.get('numbered_labels',[]) if l['name'].casefold()==profile.casefold()]
    if len(labels)!=1:return None
    label=labels[0];center=np.mean(np.reshape(label['bbox'],(2,2)),axis=0)
    axis=np.array(label['axis']);axis=axis/np.linalg.norm(axis)
    ticks=[]
    for w in page['words']:
        m=re.fullmatch(r'(\d{1,3}(?:\.\d+)?)°([EWNS]?)',w['text'])
        if m:ticks.append(((w['x0']+w['x1'])/2,(w['top']+w['bottom'])/2,float(m[1]),m[2]))
    fits=[fit_axis(ticks,i) for i in (0,1)]
    if not all(fits):return None
    candidates=[]
    for path in page['survey_paths']:
        if path['dashed'] or len(path['points'])!=2:continue
        a,b=np.array(path['points']);length=np.linalg.norm(b-a)
        if length<20:continue
        unit=(b-a)/length
        if abs(unit@axis)<.99:continue
        along=(center-a)@unit
        if not 0<=along<=length or np.linalg.norm(center-a-along*unit)>6:continue
        if any(not fit['pixels'][0]<=p[i]<=fit['pixels'][-1] for p in (a,b) for i,fit in enumerate(fits)):continue
        candidates.append((a,b))
    if len(candidates)!=1:return None
    a,b=candidates[0];right=DIRECTIONS[direction['right']]
    heading=(b-a)*[f['slope'] for f in fits]
    if abs(heading@right)<.9*np.linalg.norm(heading)*np.linalg.norm(right):return None
    if heading@right<0:a,b=b,a
    points=[a.tolist(),b.tolist()]
    # One PDF point of reading uncertainty plus the maximum grid fit residual.
    error=round(111320*math.hypot(*(abs(f['slope'])*(1+f['residual_pt']) for f in fits)))
    route=[]
    for order,(x,y) in enumerate(points):
        lon,lat=[f['slope']*p+f['intercept'] for f,p in zip(fits,(x,y))]
        route.append(dict(x=x,y=y,longitude_deg_e=lon,latitude_deg_n=lat,point_order=order,
                          point_role=('start','end')[order],estimated_registration_error_m=error))
    evidence=dict(profile=profile.upper(),direction=direction,grid_fits=fits,label=label)
    estimate=dict(method=METHOD,page=page['page'],route_points=route,coordinate_quality=QUALITY,
                  datum='published_geographic_graticule',coordinate_crs='longitude_latitude_degrees',
                  estimated_registration_error_m=error,evidence=evidence,point_interpolation=None)
    return dict(page=page['page'],label=profile,label_text=label['name'],label_bbox=label['bbox'],
                label_source='pdf_glyphs',direction_confirmed=True,direction_evidence=direction,
                path_pdf_points=points,estimate=estimate,method=METHOD)
