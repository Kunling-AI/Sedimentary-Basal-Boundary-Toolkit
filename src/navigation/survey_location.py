"""Match a profile to its survey path in the source paper, independently of GPS.

Caption cross-references restrict the search. Exact labels identify the line;
nearby geological boundaries, frame edges and fault identifiers are not routes.
All image/PDF positions use top-left coordinates in PDF points.
"""
import math
import re
import unicodedata

VERSION = 'caption-linked-survey-v7-vector'
CHAPTER_SEPARATOR = r'\s*[-–—−]\s*'
FIGURE = re.compile(r'(?:Fig(?:ure)?\.?|图)\s*(\d+(?:'+CHAPTER_SEPARATOR+r'\d+)?)\s*([a-z]?)(?![a-z0-9]|'+CHAPTER_SEPARATOR+r'\d)', re.I)


def figure_id(value):
    match = FIGURE.search(unicodedata.normalize('NFKC', str(value)))
    return 'Fig' + re.sub(CHAPTER_SEPARATOR, '-', match[1]) + match[2].lower() if match else ''


def caption_figure(text):
    text = unicodedata.normalize('NFKC', text).lstrip()
    match = FIGURE.match(text)
    if match and (text.startswith('图') or re.match(r'\s*(?:[.:]|\([a-zA-Z]\)\s+)', text[match.end():])):
        return figure_id(match[0])
    return ''


def caption(pages, figure, page_number=None):
    target = figure_id(figure)
    if not target:
        return ''
    found = []
    for page in pages:
        if page_number and page['page'] != page_number:
            continue
        rows = page.get('lines', [])
        for i, row in enumerate(rows):
            if caption_figure(row['text']) != target:
                continue
            parts = [row['text']]
            bottom = row['bbox'][3]
            for following in rows[i+1:i+7]:
                if following['bbox'][1]-bottom > 7 or caption_figure(following['text']) or re.match(r'^\s*\d+\.', following['text']):
                    break
                parts.append(following['text']); bottom = following['bbox'][3]
            found.append(' '.join(parts))
    return found[0] if len(found) == 1 else ''


def search_plan(pages, figure, profile, profile_caption='', profile_page=None):
    source_caption = profile_caption or caption(pages, figure, profile_page)
    # A figure mentioned in a caption is not necessarily its location map.
    normalized = unicodedata.normalize('NFKC', source_caption).lstrip()
    heading = FIGURE.match(normalized)
    if heading and figure_id(heading[0]) == figure_id(figure):
        normalized = normalized[heading.end():]
    references = []
    for pattern in (r'(?:locat\w*|位置|测线)[^.;\n]{0,90}?(?P<figure>'+FIGURE.pattern+r')',
                    r'(?P<figure>'+FIGURE.pattern+r')[^.;\n]{0,35}?(?:for\s+(?:the\s+)?location|示出.*位置|位置见)'):
        for match in re.finditer(pattern, normalized, re.I):
            value = figure_id(match['figure'])
            if value != figure_id(figure) and value not in references:
                references.append(value)
    candidates = []
    seen = set()
    for page in pages:
        for row in page.get('lines', []):
            value = caption_figure(row['text'])
            numbered = bool(value)
            anonymous=bool(not value and re.match(r'^\s*图\s+\D',row['text']) and re.search(r'位置|测线|构造单元',row['text']))
            if not numbered and not anonymous:
                continue
            exact = [ref for ref in references if value and value in (ref, re.sub(r'[a-z]$', '', ref))]
            map_caption=re.search(r'location\s*(?:map|and)|structural\s*(?:map|units)|tectonic\s+map|位置|测线(?:布置|分布)|构造(?:单元|区划)|well\s*locations',unicodedata.normalize('NFKC',row['text']),re.I)
            if exact or (not references and map_caption) or (anonymous and map_caption):
                map_figure = exact[0] if exact else value
                key = (page['page'], map_figure or row['text'])
                if key in seen:
                    continue
                seen.add(key)
                candidates.append(dict(page=page['page'], figure=map_figure,
                                       priority=0 if exact else 2 if anonymous else 1,
                                       caption=caption([page], value) or row['text']))
    candidates.sort(key=lambda c:(c['priority'], c['page']))
    return dict(profile_figure=figure, profile_id=profile, profile_caption=source_caption,
                location_references=references, candidate_maps=candidates[:6],
                endpoint_scope='regional_map_endpoints', extent_match_required=False)


def label_matches(text, target, ocr=False):
    text = unicodedata.normalize('NFKC', str(text)).strip()
    if figure_id(target):
        # Outline letters often OCR as "F i 2 · 9". Only normalize the Fig
        # prefix and separators; the figure number must remain exact.
        if ocr:
            text = re.sub(r'\bF\s*i\s*[gq2]\s*[.·．:：]?', 'Fig.', text, flags=re.I)
        ids = [figure_id(m[0]) for m in FIGURE.finditer(text)]
        return ids == [figure_id(target)]
    normalized = re.sub(r'\s+', '', text).casefold()
    expected = re.sub(r'\s+', '', str(target)).casefold()
    return normalized == expected and not re.fullmatch(r'f\d+', expected)


def survey_paths(page):
    result = []
    for item in page.get('survey_paths', []):
        points = item.get('points', [])
        if not 2 <= len(points) <= 100 or not all(len(p)==2 and all(math.isfinite(v) for v in p) for p in points):
            continue
        length = sum(math.dist(a,b) for a,b in zip(points,points[1:]))
        if length < 35 or item.get('fill') or item.get('dashed'):
            continue
        color = item.get('color')
        raster=item.get('raster_evidence',{})
        if color is None or (isinstance(color, (list,tuple)) and max(color)-min(color) > .08 and not raster):
            continue
        if isinstance(color,(list,tuple)) and max(color) > .4 and not raster:
            continue
        if isinstance(color,(int,float)) and color > .4:
            continue
        # Reject long, approximately straight page/map frame edges.
        dx,dy = abs(points[-1][0]-points[0][0]),abs(points[-1][1]-points[0][1])
        if (dx < 1 and dy > page['height']*.65) or (dy < 1 and dx > page['width']*.65):
            continue
        result.append(dict(points=points,length=length,raster_evidence=raster))
    return result


def distance_to_path(label, path):
    x0,x1,y0,y1=label['x0'],label['x1'],label['top'],label['bottom']
    corners=[(x0,y0),(x1,y0),(x0,y1),(x1,y1)]
    best = float('inf')
    for a,b in zip(path,path[1:]):
        dx,dy = b[0]-a[0],b[1]-a[1];den=dx*dx+dy*dy
        low,high=0.,1.
        for origin,delta,start,end in [(a[0],dx,x0,x1),(a[1],dy,y0,y1)]:
            if abs(delta)<1e-12:
                if not start<=origin<=end:low,high=1.,0.
            else:
                near,far=sorted(((start-origin)/delta,(end-origin)/delta));low=max(low,near);high=min(high,far)
        if low<=high:return 0.
        for x,y in corners:
            t=max(0,min(1,((x-a[0])*dx+(y-a[1])*dy)/den)) if den else 0
            best=min(best,math.dist((x,y),(a[0]+t*dx,a[1]+t*dy)))
        for x,y in (a,b):best=min(best,math.hypot(max(x0-x,0,x-x1),max(y0-y,0,y-y1)))
    return best


def match_map(page, target, labels, direction=None):
    paths=survey_paths(page)
    raw_matches = [w for w in labels if label_matches(w['text'],target,w.get('source')=='local_ocr')]
    matches=[w for w in raw_matches if any(distance_to_path(w,p['points'])<=14 for p in paths)]
    if raw_matches and not matches:return None,'path_missing'
    # Overlapping OCR/native detections of the same label are one observation.
    unique=[]
    for word in matches:
        if not any(abs(word['x0']-w['x0'])<5 and abs(word['top']-w['top'])<5 for w in unique):
            unique.append(word)
    if len(unique)!=1:
        return None, 'label_missing' if not unique else 'label_ambiguous'
    word=unique[0];candidates=[]
    for path in paths:
        distance=distance_to_path(word,path['points'])
        if distance<=14:
            candidates.append((distance,path['points'],path.get('raster_evidence')))
    # Do not silently choose the nearest of two plausible paths.
    if len(candidates)>1:
        candidates.sort(key=lambda p:p[0])
        if candidates[0][2] and candidates[0][0]<=3 and candidates[1][0]-candidates[0][0]>=2:candidates=candidates[:1]
    if len(candidates)!=1:
        return None,'path_missing' if not candidates else 'path_ambiguous'
    points=[list(p) for p in candidates[0][1]]
    oriented=False
    if direction:
        vectors={'E':(1,0),'W':(-1,0),'N':(0,-1),'S':(0,1),'NE':(1,-1),'NW':(-1,-1),'SE':(1,1),'SW':(-1,1)}
        left,right=vectors.get(direction.get('left')),vectors.get(direction.get('right'))
        if left and right:
            expected=(right[0]-left[0],right[1]-left[1]);actual=(points[-1][0]-points[0][0],points[-1][1]-points[0][1])
            denominator=math.hypot(*expected)*math.hypot(*actual)
            dot=sum(a*b for a,b in zip(expected,actual))/denominator if denominator else 0
            if abs(dot)>=.75:
                if dot<0:points=list(reversed(points))
                oriented=True
    return dict(page=page['page'],label=target,label_text=word['text'],label_source=word.get('source','pdf_text'),
                label_bbox=[word['x0'],word['top'],word['x1'],word['bottom']],
                label_observation=word.get('identifier_evidence'),
                path_pdf_points=points,direction_confirmed=oriented,method='caption_label_raster_path' if candidates[0][2] else 'caption_label_vector_path',
                geographic_coordinates_inferred=False),None
