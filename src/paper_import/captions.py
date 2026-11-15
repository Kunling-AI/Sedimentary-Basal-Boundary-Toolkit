"""Figure-caption selection with explicit reasons and bounded, local evidence."""
import re
import statistics
import unicodedata

CAPTION=re.compile(r'^(?:Fig(?:ure)?\.?\s*|图\s*)(\d{1,3})([a-z]?)(?:[.．:：\s(（]|(?=[\u4e00-\u9fff])|$)',re.I)
RESTORED=re.compile(r'\b(?:balanc(?:ed|ing)|restor(?:ed|ation|ing)|palinspastic|back[- ]stripp)\b|恢复|复原|平衡剖面',re.I)
SECTION=re.compile(r'cross[-–— ]?section|sectional|profiles?|transects?|剖面|断面',re.I)
DEPTH_MODEL=re.compile(r'\bdepth(?:[- ]converted)?\s+(?:seismic\s+)?models?\b',re.I)
NAMED_LINE=re.compile(r'\b(?:seismic\s+)?lines?\s*(?:no\.?\s*)?\d+[a-z0-9_-]*\b',re.I)
MAP=re.compile(r'location\s+map|structural\s+map|palaeogeograph|paleogeograph|地理图|位置图|构造图',re.I)
SCHEMATIC=re.compile(r'schematic|conceptual|illustration|示意|概念',re.I)


def semantic_text(text):
    text=unicodedata.normalize('NFKC',text)
    return re.sub(r'(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff])','',text)


def classify(caption):
    text=semantic_text(caption)
    compact=re.sub(r'[^a-z0-9\u3400-\u9fff]','',text.lower())
    hits=[m for m in RESTORED.finditer(text) if not re.search(r'not\s+$|未$|未经$|不$',text[max(0,m.start()-8):m.start()],re.I)]
    glued=bool(re.search(r'balanced(?:cross)?section|restored(?:cross)?section|(?:cross)?sectionrestor',compact))
    negative=bool(re.search(r'unrestored|unbalanced|notrestored|未恢复|未经恢复|未平衡',compact))
    restore=(bool(hits) or glued) and not negative
    section_expression=bool(SECTION.search(text)) or 'crosssection' in compact or 'balancedsection' in compact
    restored_depth_model_line=bool(restore and DEPTH_MODEL.search(text) and NAMED_LINE.search(text))
    section=section_expression or restored_depth_model_line
    heading=CAPTION.sub('',text,count=1)
    heading=re.split(r'\bFig(?:ure)?\.?\s*\d+',heading,maxsplit=1,flags=re.I)[0]
    heading=re.split(r'(?<=[a-z])\.(?=[A-Z])|[。!?]|\.\s+',heading,maxsplit=1)[0]
    title=re.sub(r'[^a-z0-9\u3400-\u9fff]','',heading.lower())
    target_title=bool(re.search(r'crosssection|balancedsection|恢复剖面|剖面恢复|平衡剖面',title))
    map_title=bool(re.search(r'locationmap|structuralmap|structuralunits|welllocations|seismiclinelocations|distributionofseismic|位置图|构造单元|区域位置|分布图',title))
    map_title=map_title or (bool(re.search(r'侵蚀厚度|剥蚀厚度|erosionthickness',title)) and not target_title and not re.search(r'crosssection|balancedsection|恢复剖面|剖面恢复|平衡剖面',title))
    map_only=(bool(MAP.search(text)) or map_title) and not target_title
    schematic=bool(SCHEMATIC.search(text)) or bool(re.search(r'slipmode|restorationmethod',title))
    selected=restore and section and not map_only and not schematic
    if selected:
        kind='restored_section'
        reason=('图注明确包含恢复、深度模型和编号测线，自动选为恢复剖面候选。' if restored_depth_model_line and not section_expression
                else '图注明确包含恢复/平衡恢复及剖面含义，自动选为恢复剖面候选。')
    elif map_only:kind='location_or_map';reason='位置或测线分布图；图注提到恢复研究不等于本图是恢复剖面。'
    elif schematic:kind='other_figure';reason='方法、示意或概念图，不自动当作实际恢复剖面。'
    elif section:kind='other_section';reason='包含剖面线索，但不是明确恢复剖面；保留候选供核对。'
    else:kind='other_figure';reason='未发现明确恢复剖面语义，不自动取点。'
    refs=re.findall(r'(?:Fig(?:ure)?\.?\s*|图\s*)(\d+[a-z]?)',text,re.I)
    evidence=dict(restored=restore,section_expression=section_expression,
                  restored_depth_model_line=restored_depth_model_line,map_only=map_only,schematic=schematic)
    return dict(selected=selected,figure_kind=kind,selection_reason=reason,selection_evidence=evidence,
                referenced_figures=list(dict.fromkeys('Fig'+r for r in refs[1:])))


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
    for i,line in enumerate(lines):
        content=semantic_text(line['text']).strip();match=CAPTION.match(content)
        if not match:continue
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
            if CAPTION.match(after['text'].strip()):break
            if line.get('font_size') and after.get('font_size') and abs(line['font_size']-after['font_size'])>.8:continue
            if not line.get('font_size') and after['bottom']-after['top']>height*1.18:continue
            parts.append(semantic_text(after['text']).strip());bottom=max(bottom,after['bottom'])
            if sum(map(len,parts))>2400:break
        caption=' '.join(parts)[:3000]
        results.append(dict(figure_id='Fig'+match[1]+match[2],caption=caption,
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


def native_frames(objects,figure_bbox,page_width,page_height):
    frames=[]
    for o in objects:
        if not o.get('stroke') or o.get('fill'):continue
        x0,top,x1,bottom=[float(o[k]) for k in ('x0','top','x1','bottom')]
        w,h=x1-x0,bottom-top
        if w<page_width*.15 or h<page_height*.03 or not .8<w/max(h,1)<18:continue
        if x0<figure_bbox[0]-2 or x1>figure_bbox[2]+2 or top<figure_bbox[1]-2 or bottom>figure_bbox[3]+2:continue
        points=o.get('pts',[])
        if not 4<=len(points)<=6:continue
        corners=set()
        for x,y in points:
            horizontal=0 if abs(x-x0)<1.5 else 1 if abs(x-x1)<1.5 else None
            vertical=0 if abs(y-top)<1.5 else 1 if abs(y-bottom)<1.5 else None
            if horizontal is not None and vertical is not None:corners.add((horizontal,vertical))
        if len(corners)==4 and not any(max(abs(a-b) for a,b in zip(f,[x0,top,x1,bottom]))<2 for f in frames):frames.append([x0,top,x1,bottom])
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
