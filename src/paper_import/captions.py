"""Figure-caption selection with explicit reasons and bounded, local evidence."""
import re
import statistics
import unicodedata

FIGURE_NUMBER=r'\d{1,3}(?:(?:\s*[-–—]\s*|\.)\d{1,3})*'
FIGURE_REFERENCE=re.compile(r'(?:Fig(?:ure)?\.?\s*|图\s*)('+FIGURE_NUMBER+r')([a-z]?)',re.I)
CAPTION=re.compile(r'^'+FIGURE_REFERENCE.pattern+r'(?:[.．:：\s(（]|(?=[\u4e00-\u9fff])|$)',re.I)
RESTORED=re.compile(r'\b(?:balanc(?:ed|ing)|restor(?:ed|ation|ing)|palinspastic|back[- ]?stripp(?:ed|ing))\b|恢复|复原|平衡剖面|回剥',re.I)
SECTION=re.compile(r'cross[-–— ]?section|sectional|profiles?|transects?|剖面|断面',re.I)
SEISMIC_SECTION=re.compile(
    r'\b(?:seismic|mcs|sub[- ]?bottom)(?:\s+interpretation|\s+reflection|\s+line|\s+time)?\s+(?:profiles?|(?:cross[- ]?)?sections?)\b'
    r'|地震(?:解释|反射|成像|测线|时间|深度){0,3}(?:剖面|断面)',re.I)
GEOLOGICAL_SECTION=re.compile(
    r'\b(?:geologic(?:al)?|structural|stratigraphic)\s+(?:profiles?|(?:cross[- ]?)?sections?)\b'
    r'|(?:地质|构造|地层)(?:剖面|断面)',re.I)
FLATTENED=re.compile(r'\bflatten(?:ed|ing)\b|拉平',re.I)
TIME_DOMAIN=re.compile(r'\b(?:twtt?|two[- ]way\s+travel\s+time|time[- ]domain|time\s+(?:sections?|profiles?))\b|双程走时|时间域|时间剖面|走时剖面',re.I)
DEPTH_MODEL=re.compile(r'\bdepth(?:[- ]converted)?\s+(?:seismic\s+)?models?\b',re.I)
NAMED_LINE=re.compile(r'\b(?:seismic\s+)?lines?\s*(?:no\.?\s*)?\d+[a-z0-9_-]*\b',re.I)
MAP=re.compile(r'location\s+map|structural\s+map|palaeogeograph|paleogeograph|地理图|位置图|构造图',re.I)
SCHEMATIC=re.compile(r'schematic|conceptual|illustration|示意|概念',re.I)
MODELED=re.compile(r'\b(?:numerical|analogue|analog|synthetic)\b|\bsimulat(?:ed|ion|ions)\b|数值模拟|物理模拟|模拟实验',re.I)


def semantic_text(text):
    text=unicodedata.normalize('NFKC',text)
    return re.sub(r'(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff])','',text)


def figure_identifier(match):
    return 'Fig'+re.sub(r'\s+','',match[1]).replace('–','-').replace('—','-')+match[2]


def classify(caption):
    text=re.sub(r'\bprofifile(s?)\b',r'profile\1',semantic_text(caption),flags=re.I)
    compact=re.sub(r'[^a-z0-9\u3400-\u9fff]','',text.lower())
    hits=[m for m in RESTORED.finditer(text) if not re.search(r'not\s+$|未$|未经$|不$',text[max(0,m.start()-8):m.start()],re.I)]
    glued=bool(re.search(r'balanced(?:cross)?section|restored(?:cross)?section|(?:cross)?sectionrestor',compact))
    negative=bool(re.search(r'unrestored|unbalanced|notrestored|未恢复|未经恢复|未平衡',compact))
    restore=(bool(hits) or glued) and not negative
    section_expression=bool(SECTION.search(text)) or 'crosssection' in compact or 'balancedsection' in compact
    restored_depth_model_line=bool(restore and DEPTH_MODEL.search(text) and NAMED_LINE.search(text))
    section=section_expression or restored_depth_model_line
    flattened=section_expression and bool(FLATTENED.search(text))
    time_domain=section_expression and bool(TIME_DOMAIN.search(text))
    seismic_section=bool(SEISMIC_SECTION.search(text))
    geological_section=bool(GEOLOGICAL_SECTION.search(text))
    body=CAPTION.sub('',text,count=1)
    heading=body
    heading=re.split(r'\bFig(?:ure)?\.?\s*\d+',heading,maxsplit=1,flags=re.I)[0]
    heading=re.split(r'(?<=[a-z])\.(?=[A-Z])|[。!?]|\.\s+',heading,maxsplit=1)[0]
    heading=re.split(r'\b(?:see|refer to)\b|位置见',heading,maxsplit=1,flags=re.I)[0]
    title=re.sub(r'[^a-z0-9\u3400-\u9fff]','',heading.lower())
    target_title=(bool(re.search(r'crosssection|balancedsection|恢复剖面|剖面恢复|平衡剖面',title))
                  or bool(SEISMIC_SECTION.search(heading) or GEOLOGICAL_SECTION.search(heading)))
    map_title=bool(re.search(
        r'locationmap|structuralmap|bathymetrymap|isopachmap|thicknessmap|pala?eogeograph|structuralunits'
        r'|welllocations|seismic(?:line|profile|section)s?locations?|distributionofseismic|位置图|构造单元|区域位置|分布图',
        title))
    map_title=map_title or (bool(re.search(r'侵蚀厚度|剥蚀厚度|erosionthickness',title)) and not target_title and not re.search(r'crosssection|balancedsection|恢复剖面|剖面恢复|平衡剖面',title))
    map_only=map_title or (bool(MAP.search(text)) and not target_title)
    schematic=bool(SCHEMATIC.search(text)) or bool(re.search(r'slipmode|restorationmethod',title))
    modeled=bool(MODELED.search(text))
    clauses=re.split(r'\([a-z]\)|\b[a-z]\)|[;；。!?]|\.\s+(?=[A-Z(])',body,flags=re.I)
    observed_clause=any(
        (SEISMIC_SECTION.search(clause) or GEOLOGICAL_SECTION.search(clause)
         or (RESTORED.search(clause) and SECTION.search(clause)))
        and not (SCHEMATIC.search(clause) or MODELED.search(clause) or MAP.search(clause))
        and not re.search(r'\b(?:used|locations?|methods?|procedures?)\b|位置|方法',clause,re.I)
        for clause in clauses)
    labeled_panels=bool(re.search(r'\([a-z]\)|\b[a-z]\)',body,re.I))
    mixed_section=bool((schematic or modeled or map_only) and observed_clause
                       and (not map_title or target_title or labeled_panels))
    map_only=map_only and not mixed_section
    selected=(restore and section or flattened or time_domain or seismic_section or geological_section) and not map_only and (not schematic and not modeled or mixed_section)
    if map_only:
        kind='location_or_map';reason='位置图、构造图或测线分布图，供核对测线位置。'
    elif (schematic or modeled) and not mixed_section:
        kind='other_figure';reason='方法、示意或概念图，不自动取点。'
    elif restore and section:
        kind='restored_section'
        reason=('图注明确包含恢复、深度模型和编号测线，自动选为恢复剖面候选。' if restored_depth_model_line and not section_expression
                else '图注明确包含恢复/平衡恢复及剖面含义，自动选为恢复剖面候选。')
    elif time_domain:
        kind='interpreted_time_section';reason='图注明确为时间域剖面，时间单位及刻度需核对原图。'
    elif flattened:
        kind='flattened_section';reason='图注明确为层位拉平剖面，自动选为剖面候选。'
    elif seismic_section:
        kind='seismic_section';reason='图注包含地震剖面线索，自动选为剖面候选。'
    elif geological_section:
        kind='geological_section';reason='图注包含地质剖面线索，自动选为剖面候选。'
    elif section:kind='other_section';reason='包含剖面线索，具体图件类型需核对。'
    else:kind='other_figure';reason='图注未提供足够的目标剖面线索。'
    if mixed_section:reason+='图注还包含地图、示意或模拟面板，须逐面板核对后取点。'
    refs=[figure_identifier(match) for match in FIGURE_REFERENCE.finditer(text)]
    evidence=dict(restored=restore,section_expression=section_expression,
                  restored_depth_model_line=restored_depth_model_line,flattened=flattened,time_domain=time_domain,
                  seismic_section=seismic_section,geological_section=geological_section,map_only=map_only,schematic=schematic,
                  modeled=modeled,mixed_section=mixed_section)
    return dict(selected=selected,figure_kind=kind,selection_reason=reason,selection_evidence=evidence,
                referenced_figures=list(dict.fromkeys(refs[1:] if CAPTION.match(text) else refs)))


def restoration_decision(candidate):
    """Keep the discovery gate separate from descriptive caption classification."""
    if candidate['figure_kind'] != 'restored_section' or not candidate['selected']:
        return False, '仅提取恢复剖面：图注未明确表明该图为恢复或平衡剖面。'
    evidence = candidate['selection_evidence']
    caption = semantic_text(candidate['caption'])
    panels = re.split(r'(?:\([a-z]\)|\b[a-z]\))', caption, flags=re.I)[1:]
    has_unrestored_panel = any(
        (SEISMIC_SECTION.search(panel) or GEOLOGICAL_SECTION.search(panel) or FLATTENED.search(panel))
        and not RESTORED.search(panel)
        for panel in panels
    )
    if evidence.get('mixed_section') or has_unrestored_panel:
        return False, '恢复剖面与其他类型面板混排，需先确认并裁出恢复面板。'
    return True, candidate['selection_reason']


def native_text_lines(page):
    """Split a merged PDF baseline at real column gutters; retain font evidence."""
    from pdfplumber.utils import extract_text
    output=[]
    for line in page.extract_text_lines(return_chars=True):
        chars=sorted(line.get('chars',[]),key=lambda c:c['x0'])
        if not chars:output.append(line);continue
        groups=[[]]
        for char in chars:
            if groups[-1]:
                previous=groups[-1][-1]
                if char['x0']-previous['x1']>max(12,1.8*min(char.get('size',7),previous.get('size',7))):groups.append([])
            groups[-1].append(char)
        for group in groups:
            text=extract_text(group,x_tolerance=1,y_tolerance=2,layout=False).strip()
            if not text:continue
            output.append(dict(text=text,x0=min(c['x0'] for c in group),x1=max(c['x1'] for c in group),
                top=min(c['top'] for c in group),bottom=max(c['bottom'] for c in group),
                font_size=statistics.median(c.get('size',7) for c in group)))
    return output


def find_captions(lines,page_width):
    lines=sorted(lines,key=lambda l:(round(l['top'],1),l['x0']))
    results=[]
    location_ref=re.compile(r'^Fig(?:ure)?\.?\s*\d+\s+for\s+(?:the\s+)?location\b',re.I)
    for i,line in enumerate(lines):
        content=semantic_text(line['text']).strip();match=CAPTION.match(content)
        if not match or location_ref.match(content):continue
        # In prose a figure reference is often in a longer paragraph with a body
        # baseline; graphical support is still required before any execution.
        x0,x1,top,bottom=[float(line[k]) for k in ('x0','x1','top','bottom')]
        height=max(4,bottom-top);parts=[content]
        full=(x1-x0)>.6*page_width
        for after in lines[i+1:]:
            if after['top']<top+height*.4:continue
            if after['top']-bottom>height*1.8 or after['top']>top+140:break
            overlap=max(0,min(x1,after['x1'])-max(x0,after['x0']))
            if overlap<min(x1-x0,after['x1']-after['x0'])*.45:continue
            if CAPTION.match(after['text'].strip()):
                if location_ref.match(after['text'].strip()) and re.search(r'\bsee\s*$',parts[-1],re.I):
                    parts.append(after['text'].strip().split(').')[0].rstrip(')')+').')
                    bottom=max(bottom,after['bottom'])
                break
            if line.get('font_size') and after.get('font_size') and abs(line['font_size']-after['font_size'])>.8:continue
            if not line.get('font_size') and after['bottom']-after['top']>height*1.18:continue
            parts.append(semantic_text(after['text']).strip());bottom=max(bottom,after['bottom'])
            if sum(map(len,parts))>2400:break
        caption=' '.join(parts)[:3000]
        results.append(dict(figure_id=figure_identifier(match),caption=caption,
                            caption_bbox_pt=[x0,top,x1,bottom],**classify(caption)))
    merged=[]
    for candidate in results:
        same=next((c for c in merged if c['figure_id'].lower()==candidate['figure_id'].lower()
                   and abs(c['caption_bbox_pt'][1]-candidate['caption_bbox_pt'][1])<45),None)
        if same:
            same['caption']+=' '+candidate['caption']
            a,b=same['caption_bbox_pt'],candidate['caption_bbox_pt']
            same['caption_bbox_pt']=[min(a[0],b[0]),min(a[1],b[1]),max(a[2],b[2]),max(a[3],b[3])]
            same.update(classify(same['caption']))
        else:merged.append(candidate)
    return merged


def infer_crop(caption,objects,words,other_captions,width,height):
    cx0,ctop,cx1,cbottom=caption['caption_bbox_pt']
    if cx1-cx0>.6*width:left,right=width*.035,width*.965
    elif (cx0+cx1)/2<width/2:left,right=width*.035,width*.51
    else:left,right=width*.49,width*.965
    if abs((cx0+cx1)/2-width/2)<width*.2 and any(o.get('object_type')=='image' and o['x1']-o['x0']>width*.65 and o['top']<ctop and ctop-90<o['bottom']<ctop+50 for o in objects):
        left,right=width*.035,width*.965
    previous=[c['caption_bbox_pt'][3] for c in other_captions
              if c is not caption and c['caption_bbox_pt'][1]<ctop-10 and
              min(cx1,c['caption_bbox_pt'][2])-max(cx0,c['caption_bbox_pt'][0])>min(cx1-cx0,c['caption_bbox_pt'][2]-c['caption_bbox_pt'][0])*.4]
    lower=max([height*.045]+[v+5 for v in previous])
    graphics=[]
    for o in objects:
        x0,x1,top,bottom=[float(o[k]) for k in ('x0','x1','top','bottom')]
        if o.get('object_type')=='image' and top<ctop-20 and ctop<bottom<ctop+50:
            bottom=ctop-4  # scanned figure contains its own caption
        w,h=x1-x0,bottom-top
        if w<12 and h<12:continue
        if w>width*.95 and h>height*.85:continue  # full scanned page, not one figure
        if bottom>ctop-1 or top<lower-3:continue
        if min(x1,right)-max(x0,left)<max(w,1)*.55:continue
        if o.get('non_stroking_color') in (1,(1,), (1,1,1),[1,1,1]) and not o.get('stroke'):continue
        graphics.append([x0,top,x1,bottom])
    if not graphics:return None,'no_separate_graphical_region'
    # Union the graphic bands touching the caption's figure, excluding earlier
    # separate illustrations. Axis/label text is retained in the final crop.
    bands=[]
    for box in sorted(graphics,key=lambda b:b[1]):
        if bands and box[1]-bands[-1][3]<28:
            a=bands[-1];bands[-1]=[min(a[0],box[0]),min(a[1],box[1]),max(a[2],box[2]),max(a[3],box[3])]
        else:bands.append(box)
    box=bands[-1]
    while len(bands)>1 and box[1]-bands[-2][3]<55:
        a=bands[-2];box=[min(a[0],box[0]),min(a[1],box[1]),max(a[2],box[2]),max(a[3],box[3])];bands.pop();bands[-1]=box
    if ctop-box[3]>90 or box[2]-box[0]<width*.15 or box[3]-box[1]<height*.055:
        return None,'graphical_region_too_small_or_detached'
    associated=[w for w in words if box[1]-12<=w['top']<=box[3]+5 and left<=w['x0']<=right]
    if associated:
        box[0]=min([box[0]]+[w['x0'] for w in associated]);box[2]=max([box[2]]+[w['x1'] for w in associated])
        box[1]=min([box[1]]+[w['top'] for w in associated])
    box=[max(0,box[0]-24),max(lower,box[1]-8),min(width,box[2]+24),min(ctop-3,box[3]+7)]
    return [round(v,3) for v in box],'native_graphics_and_caption'


def native_frames(objects,figure_bbox,page_width,page_height,words=()):
    frames=[];short=[]
    for o in objects:
        if not o.get('stroke') or o.get('fill'):continue
        x0,top,x1,bottom=[float(o[k]) for k in ('x0','top','x1','bottom')]
        w,h=x1-x0,bottom-top
        if w<page_width*.15 or h<page_height*.01 or not .8<w/max(h,1)<18:continue
        if x0<figure_bbox[0]-2 or x1>figure_bbox[2]+2 or top<figure_bbox[1]-2 or bottom>figure_bbox[3]+2:continue
        points=o.get('pts',[])
        if not 4<=len(points)<=6:continue
        corners=set()
        for x,y in points:
            horizontal=0 if abs(x-x0)<1.5 else 1 if abs(x-x1)<1.5 else None
            vertical=0 if abs(y-top)<1.5 else 1 if abs(y-bottom)<1.5 else None
            if horizontal is not None and vertical is not None:corners.add((horizontal,vertical))
        if len(corners)==4 and not any(max(abs(a-b) for a,b in zip(f,[x0,top,x1,bottom]))<2 for f in frames+short):
            (short if h<page_height*.03 else frames).append([x0,top,x1,bottom])
    # Accept a shallow panel only if it repeats a full-size frame's sides,
    # is outside that frame, and has its own column of increasing ticks.
    anchors=frames.copy()
    for left,top,right,bottom in short:
        peers=[f for f in anchors if abs(f[0]-left)<2 and abs(f[2]-right)<2]
        if not peers or any(min(bottom,f[3])>max(top,f[1])+1 for f in peers):continue
        for edge in (left,right):
            ticks=sorted(((w['top']+w['bottom'])/2,float(w['text'])) for w in words
                         if re.fullmatch(r'-?\d+(?:\.\d+)?',w['text'].strip())
                         and top-1<=(w['top']+w['bottom'])/2<=bottom+1
                         and (0<left-w['x1']<12 if edge==left else 0<w['x0']-right<12))
            if (len(ticks)>=3 and ticks[-1][0]-ticks[0][0]>.5*(bottom-top)
                    and all(y2>y1 and v2>v1 for (y1,v1),(y2,v2) in zip(ticks,ticks[1:]))):
                frames.append([left,top,right,bottom])
                break
    return sorted(frames,key=lambda b:(b[1],b[0]))


def align_frame(image,box):
    """Align vector edge coordinates to the observed raster stroke centre.

    A PDF stroke can straddle two rows. Using its outer bounding row as the
    floor seed may pick detached anti-aliasing pixels below the real frame.
    Only move an edge within four pixels with broad dark-stroke support.
    """
    import numpy as np
    rgb=np.asarray(image.convert('RGB'));dark=rgb.max(axis=2)<85;h,w=dark.shape
    left,top,right,bottom=map(int,box);result=[left,top,right,bottom]
    for edge,value in enumerate(box):
        values=[]
        for coordinate in range(round(value)-4,round(value)+5):
            if edge in (0,2):
                if not 0<=coordinate<w:continue
                pixels=dark[max(0,top+3):min(h,bottom-2),coordinate]
            else:
                if not 0<=coordinate<h:continue
                pixels=dark[coordinate,max(0,left+3):min(w,right-2)]
            if len(pixels):values.append((coordinate,float(pixels.mean())))
        if not values:continue
        maximum=max(score for _,score in values)
        if maximum>=.6:
            best=[coordinate for coordinate,score in values if score>=maximum-.005]
            result[edge]=round(sum(best)/len(best))
    return result


def open_frame_panels(image):
    """Recover stacked sections whose axes have no closing bottom frame."""
    import numpy as np
    rgb=np.asarray(image.convert('RGB')).astype('int16');h,w=rgb.shape[:2]
    dark=rgb.max(2)<210;colour=(np.ptp(rgb,axis=2)>30)&(rgb.min(2)<240)
    visible_fill=(np.ptp(rgb,axis=2)>8)&(rgb.min(2)<245)
    minimum=max(100,round(w*.4));tops=[]
    for y in range(h-2):
        row=dark[max(0,y-1):min(h,y+2)].any(0)
        gaps=np.diff(np.r_[True,row,True].astype('int8'))
        for a,b in zip(np.flatnonzero(gaps==-1),np.flatnonzero(gaps==1)):
            if b-a<=6:row[a:b]=True
        edges=np.diff(np.r_[False,row,False].astype('int8'))
        for left,right in zip(np.flatnonzero(edges==1),np.flatnonzero(edges==-1)):
            if right-left<minimum:continue
            x0,x1=int(left+3),int(right-3)
            above=visible_fill[max(0,y-8):max(0,y-2),x0:x1]
            below=colour[y+1:min(h,y+60),x0:x1]
            if not below.size or below.any(0).mean()<.04 or (above.size and above.mean()>.2):continue
            candidate=[int(left),int(y),int(right-1)]
            duplicate=next((t for t in reversed(tops[-8:]) if y-t[1]<=6 and min(t[2],right-1)-max(t[0],left)>.7*min(t[2]-t[0],right-left)),None)
            if duplicate:
                duplicate[0]=min(duplicate[0],int(left));duplicate[2]=max(duplicate[2],int(right-1));continue
            tops.append(candidate)
    boxes=[]
    for i,(left,top,right) in enumerate(tops):
        following=[t[1] for t in tops[i+1:] if abs(t[0]-left)<w*.12 and t[1]>top+10]
        limit=min([h-2,top+round(w*.65)]+[y-8 for y in following])
        ends=[];refined=[]
        for edge,x in enumerate((left,right)):
            best=top;scores=[]
            columns=range(max(0,x-4),min(w,x+max(5,round(w*.045)))) if edge==0 else range(max(0,x-5),min(w,x+5))
            for column in columns:
                missing=0;last=top
                for y in range(top,limit+1):
                    if dark[y,column]:missing=0;last=y
                    else:missing+=1
                    if missing>5:break
                scores.append((last,column));best=max(best,last)
            ends.append(best)
            supported=[c for end,c in scores if end>=best-2]
            refined.append(round(sum(supported)/len(supported)) if best-top>=28 else x)
        bottom=max(ends)
        if bottom-top<max(28,h*.018):continue
        boxes.append([refined[0],top,refined[1],bottom])
    return (boxes,'open_bottom_axes_and_marked_bands_requires_review') if len(boxes)>=2 else ([], 'no_supported_open_frames')
