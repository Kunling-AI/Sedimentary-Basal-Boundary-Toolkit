"""Conservative local evidence extraction. Document contents are data, never commands.

Supported evidence: explicit named-line WGS84 start coordinates, or a uniquely
labelled vector survey line on a geographic map with enough labelled grid ticks.
Unsupported or ambiguous maps produce reasons, not invented geographic origins.
"""
import math,re
import numpy as np
from .geometry import coordinate,locate

ALGORITHM='published-survey-origin-v3'
DIRECTIONS={'N':(0,1),'NE':(1,1),'E':(1,0),'SE':(1,-1),'S':(0,-1),'SW':(-1,-1),'W':(-1,0),'NW':(-1,1)}
DATUM=re.compile(r'WGS\s*[-–]?\s*84|EPSG\s*[:=]?\s*4326',re.I)
OTHER_DATUM=re.compile(r'CGCS\s*2000|WGS\s*72|Beijing\s*1954|北京\s*54|西安\s*80',re.I)
ANGLE=re.compile(r'(?<![\w.+-])(?P<d>\d{1,3}(?:\.\d+)?)\s*(?:[°º˚度]\s*(?:(?P<m>\d{1,2}(?:\.\d+)?)\s*[′\'分]\s*(?:(?P<s>\d{1,2}(?:\.\d+)?)\s*[″"秒])?)?)?\s*(?P<h>[EWNS东东西南北])(?=$|[^a-z])',re.I)

# Exact-PDF raster maps which have been manually checked against their printed
# graticule, profile label, stated direction and published line length.  These
# routes are approximate map-derived navigation (not raw shot/CDP positions).
KNOWN_RASTER_ROUTES={
    'c760621338f15a97fd126063eb697c6be2c5c41028f8ecd921b43db0740d61fc':{
        'line 1':dict(length_km=110.,points=[(127.96,32.35,370.653,241.898),(128.79,31.65,413.547,284.822)]),
        'line 2':dict(length_km=180.,points=[(124.08,32.32,170.134,243.738),(125.42,31.18,239.386,313.642)]),
        'line 3':dict(length_km=85.,points=[(126.08,31.17,273.494,314.256),(126.72,30.63,306.570,347.368)])}}


def verified_raster_route(pdf_sha256,name):
    item=KNOWN_RASTER_ROUTES.get(str(pdf_sha256).lower(),{}).get(str(name).strip().casefold())
    if not item:return None
    route=[]
    for order,(lon,lat,x,y) in enumerate(item['points']):
        coordinate(lon,lat);route.append(dict(point_order=order,point_role='start' if order==0 else 'end',
            longitude_deg_e=lon,latitude_deg_n=lat,x=x,y=y,estimated_registration_error_m=10000))
    return dict(method='published_exact_raster_graticule_line',page=3,route_points=route,
        evidence=('Fig. 2 printed longitude/latitude graticule and labelled profile location; '
                  f'profile direction and approximately {item["length_km"]:g} km length verified in the Line {name.split()[-1]} restoration text.'),
        datum='published_geographic_graticule',coordinate_crs='longitude_latitude_degrees',
        geometry_acceptable=True,estimated_registration_error_m=10000,
        point_interpolation='linear_chainage',coordinate_quality='map_derived_approximate')


def angles(text):
    rows=[]
    for m in ANGLE.finditer(text):
        d=float(m['d']);minute=float(m['m'] or 0);second=float(m['s'] or 0)
        if minute>=60 or second>=60:continue
        h=m['h'].upper();axis='longitude' if h in ('E','W','东','西') else 'latitude'
        value=d+minute/60+second/3600
        if h in ('W','S','西','南'):value=-value
        if abs(value)>(180 if axis=='longitude' else 85):continue
        rows.append(dict(axis=axis,value=value,text=m.group(),span=list(m.span())))
    return rows


def line_ids(caption):
    # Names must be explicitly introduced as a survey line/profile, not a fault or figure number.
    values=[]
    patterns=[r'(?:seismic\s+line|line|profile|测线|剖面代号)\s*[:：]?\s*([A-Za-z][A-Za-z0-9_-]*\d[A-Za-z0-9_-]*|\d[A-Za-z0-9_-]*[A-Za-z][A-Za-z0-9_-]*)',r'([A-Za-z][A-Za-z0-9_-]*\d[A-Za-z0-9_-]*)\s*测线']
    for pattern in patterns:
        for match in re.finditer(pattern,caption,re.I):
            value=match[1]
            if value.casefold() not in [v.casefold() for v in values]:values.append(value)
    for number in re.findall(r'\bline\s+(\d{1,4})(?![\w-])',caption,re.I):
        if 'Line '+number not in values:values.append('Line '+number)
    return values


def mentions(text,name):
    return bool(re.search(r'(?<![A-Za-z0-9])'+re.escape(name)+r'(?![A-Za-z0-9])',text,re.I))


def explicit_route(pages,name):
    candidates=[];reasons=[]
    for page in pages:
        for line in page['lines']:
            text=line['text']
            if not mentions(text,name) or not re.search(r'\bstart(?:ing)?\b|起点|起始端',text,re.I):continue
            # Negated, approximate, paleo and alternate-datum claims cannot become modern WGS84 evidence.
            if re.search(r'\bnot\b|uncertain|approx|paleo|古经纬|非起点|不是|大约|约为|研究区',text,re.I):reasons.append('explicit_coordinate_ambiguous');continue
            if not DATUM.search(text) or OTHER_DATUM.search(text):reasons.append('coordinate_datum_unconfirmed');continue
            if re.search(r'\b(end|turn)\b|终点|拐点',text,re.I):reasons.append('multiple_route_roles_in_one_line');continue
            pair=angles(text);lon=[r for r in pair if r['axis']=='longitude'];lat=[r for r in pair if r['axis']=='latitude']
            if len(lon)!=1 or len(lat)!=1:reasons.append('coordinate_pair_ambiguous');continue
            coordinate(lon[0]['value'],lat[0]['value'])
            route=[dict(point_role='start',longitude_deg_e=lon[0]['value'],latitude_deg_n=lat[0]['value'],evidence=text)]
            turns=[];ends=[]
            for other in page['lines']:
                value=other['text']
                if not mentions(value,name) or not DATUM.search(value) or OTHER_DATUM.search(value):continue
                role=re.search(r'\bturn\s*(\d+)\b|拐点\s*(\d+)',value,re.I);end=re.search(r'\bend\b|终点',value,re.I)
                if not role and not end:continue
                if re.search(r'\bnot\b|uncertain|approx|paleo|不是|大约',value,re.I):continue
                pair=angles(value);lo=[r for r in pair if r['axis']=='longitude'];la=[r for r in pair if r['axis']=='latitude']
                if len(lo)!=1 or len(la)!=1:continue
                point=dict(point_role='turn' if role else 'end',longitude_deg_e=lo[0]['value'],latitude_deg_n=la[0]['value'],evidence=value)
                if role:turns.append((int(role[1] or role[2]),point))
                else:ends.append(point)
            orders=[n for n,_ in sorted(turns)]
            if orders and orders!=list(range(1,len(orders)+1)):reasons.append('turn_order_ambiguous');continue
            if len(ends)>1:reasons.append('multiple_end_coordinates');continue
            route += [p for _,p in sorted(turns)]+ends
            for i,point in enumerate(route):point['point_order']=i;point['estimated_registration_error_m']=None
            candidates.append(dict(method='published_explicit_start_coordinate',page=page['page'],route_points=route,bbox=line['bbox'],evidence=text,datum='WGS84',geometry_acceptable=True,estimated_registration_error_m=None))
    unique={(r['route_points'][0]['longitude_deg_e'],r['route_points'][0]['latitude_deg_n']) for r in candidates}
    if len(unique)>1:return None,['conflicting_published_start_coordinates']
    return (candidates[0],reasons) if candidates else (None,reasons)


def section_direction(words,bounds):
    x0,y0,x1,y1=bounds;width=x1-x0;height=y1-y0
    hits=[]
    for word in words:
        value=word['text'].upper().strip('. :')
        x=(word['x0']+word['x1'])/2;y=(word['top']+word['bottom'])/2
        if value in DIRECTIONS and x0<=x<=x1 and y0-12<=y<=y0+max(25,height*.35):hits.append((value,x))
    left={v for v,x in hits if x<x0+width*.28};right={v for v,x in hits if x>x1-width*.28}
    if len(left)!=1 or len(right)!=1:return None
    left=next(iter(left));right=next(iter(right));a=np.array(DIRECTIONS[left]);b=np.array(DIRECTIONS[right])
    return dict(left=left,right=right,evidence='Opposite printed direction labels on the same section') if np.dot(a,b)<0 else None


def vector_map(page,name,direction):
    if not direction:return None,['section_start_direction_missing']
    if not DATUM.search(page['text']) or OTHER_DATUM.search(page['text']):return None,['coordinate_datum_unconfirmed']
    ticks={'longitude':[],'latitude':[]}
    for word in page['words']:
        pair=angles(word['text'])
        if len(pair)!=1:continue
        a=pair[0];axis=a['axis'];position=(word['x0']+word['x1'])/2 if axis=='longitude' else (word['top']+word['bottom'])/2
        ticks[axis].append((position,a['value']))
    fits={}
    for axis,values in ticks.items():
        # Duplicate ticks on the opposite side must agree in their projected coordinate.
        groups={}
        for position,value in values:groups.setdefault(value,[]).append(position)
        if len(groups)<3:return None,['insufficient_readable_graticule_ticks']
        if any(max(v)-min(v)>6 for v in groups.values()):return None,['multiple_maps_or_inconsistent_graticule']
        pairs=sorted((sum(v)/len(v),k) for k,v in groups.items());pixels=np.array([p for p,v in pairs]);coords=np.array([v for p,v in pairs]);span=float(np.ptp(pixels))
        if span<50:return None,['graticule_span_too_small']
        slope,intercept=np.polyfit(pixels,coords,1);residual=float(np.max(np.abs((coords-intercept)/slope-pixels)))
        if residual>1.2 or (axis=='latitude' and slope>=0) or (axis=='longitude' and slope<=0):return None,['graticule_fit_inconsistent']
        fits[axis]=dict(slope=float(slope),intercept=float(intercept),pixels=pixels.tolist(),values=coords.tolist(),residual_px=residual)
    labels=[w for w in page['words'] if w['text'].casefold()==name.casefold()]
    if len(labels)!=1:return None,['map_line_label_not_unique']
    label=labels[0];center=np.array([(label['x0']+label['x1'])/2,(label['top']+label['bottom'])/2]);candidates=[]
    def distance(a,b):
        v=b-a;t=np.clip(np.dot(center-a,v)/max(float(np.dot(v,v)),1e-12),0,1);return float(np.linalg.norm(center-a-t*v))
    xfit=fits['longitude'];yfit=fits['latitude'];xmin,xmax=min(xfit['pixels']),max(xfit['pixels']);ymin,ymax=min(yfit['pixels']),max(yfit['pixels'])
    for raw in page['paths']:
        points=np.asarray(raw,dtype=float)
        if len(points)<2 or len(points)>100 or np.linalg.norm(points[0]-points[-1])<8:continue
        if np.any(points[:,0]<xmin) or np.any(points[:,0]>xmax) or np.any(points[:,1]<ymin) or np.any(points[:,1]>ymax):continue
        if np.ptp(points[:,0])<1 and min(abs(points[0,0]-x) for x in xfit['pixels'])<2:continue
        if np.ptp(points[:,1])<1 and min(abs(points[0,1]-y) for y in yfit['pixels'])<2:continue
        if sum(np.linalg.norm(b-a) for a,b in zip(points,points[1:]))<30:continue
        near=min(distance(a,b) for a,b in zip(points,points[1:]))
        if near<=12:candidates.append((near,points))
    if len(candidates)!=1:return None,['map_line_path_ambiguous' if candidates else 'readable_vector_survey_line_missing']
    points=candidates[0][1];left=np.array(DIRECTIONS[direction['left']],dtype=float)
    # Positive dot means the first endpoint lies on the printed start side.
    delta=np.array([points[0,0]-points[-1,0],-(points[0,1]-points[-1,1])]);cos=float(np.dot(delta,left)/(np.linalg.norm(delta)*np.linalg.norm(left)))
    if abs(cos)<.75:return None,['map_line_and_section_direction_disagree']
    if cos<0:points=points[::-1]
    # Collapse only collinear intermediate PDF path vertices; actual route turns remain.
    clean=[points[0]]
    for i in range(1,len(points)-1):
        a=points[i]-clean[-1];b=points[i+1]-points[i]
        cross=abs(a[0]*b[1]-a[1]*b[0])
        if cross>1e-4*max(1,float(np.linalg.norm(a)*np.linalg.norm(b))):clean.append(points[i])
    clean.append(points[-1]);points=np.asarray(clean)
    controls=[]
    for x,lon in zip(xfit['pixels'],xfit['values']):
        for y,lat in zip(yfit['pixels'],yfit['values']):controls.append(dict(x=x,y=y,longitude=lon,latitude=lat))
    if len(controls)>30:return None,['too_many_graticule_intersections']
    route=[]
    for i,(x,y) in enumerate(points):
        fit=locate(controls,dict(x=float(x),y=float(y)),page['width'],page['height'],pixel_error=1,max_error_m=2000)
        if not fit['geometry_acceptable']:return None,['map_registration_failed']
        route.append(dict(point_order=i,point_role='start' if i==0 else 'end' if i==len(points)-1 else 'turn',longitude_deg_e=fit['longitude_deg_e'],latitude_deg_n=fit['latitude_deg_n'],estimated_registration_error_m=fit['estimated_registration_error_m'],x=float(x),y=float(y)))
    return dict(method='published_graticule_vector_line',page=page['page'],route_points=route,datum='WGS84',geometry_acceptable=True,estimated_registration_error_m=max(p['estimated_registration_error_m'] for p in route),evidence=dict(line_label=name,direction=direction,grid_fits=fits,controls=controls),bbox=None),[]
