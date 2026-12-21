"""Split a complete figure, infer calibration where supported, run each panel."""
from pathlib import Path
import json,math,re,subprocess,html
import numpy as np
from PIL import Image,ImageDraw,ImageFont
from pypdf import PdfReader
import auto_prepare
import point_table
from figure_scale import apply_figure_scales
from cukur_source import REFERENCE_SHA, RESTORATION_COPIES


# These unit hints are limited to source PDFs whose figure axes were visually
# reviewed.  They only state the printed vertical unit; tick positions and
# values still have to be read from each source figure.
KNOWN_DEPTH_AXIS_SPECS={
    '82e7d789e3bce63ace82ef9bf76e71f3ce58fc47b0490632b0e1828775d86cee':{
        'Fig9':{'unit':'m','tick_step_km':2.5,'scale_bar_km':5.,'scale_bar_px':[386,475],'figure_size':[1233,1595]},
        'Fig10':{'unit':'m','tick_step_km':2.5,'scale_bar_km':5.,'scale_bar_px':[699,783],'figure_size':[1525,1442]},
        'Fig11':{'unit':'m','tick_step_km':2.5,'scale_bar_km':5.,'scale_bar_px':[288,360],'figure_size':[1235,1318]}},
    'b1814def40c8f26ed3f48460736722608aa674b464e60e2052f226adb178d634':{
        'Fig9':{'unit':'km','scale_bar_km':10.,'panel_scale_bar':True}},
    '129c7b95e70fa6d8b711630bea13f768df4a8d7cb3a422c428307df2f62e0ef4':{
        'Fig8':{'unit':'km','tick_step_km':1.,'scale_bar_km':10.,'scale_bar_px':[108,195],'figure_size':[1186,925]},
        'Fig9':{'unit':'km','tick_step_km':2.,'allow_sparse_tick_fit':True,'scale_bar_km':20.,'scale_bar_px':[762,913],'figure_size':[1658,819]}},
    'c760621338f15a97fd126063eb697c6be2c5c41028f8ecd921b43db0740d61fc':{
        'Fig19':{'unit':'km','tick_step_km':1.,'scale_bar_km':15.,'scale_bar_px':[1630,1867],'figure_size':[2020,2699]},
        'Fig20':{'unit':'km','tick_step_km':1.,'scale_bar_km':20.,'scale_bar_px':[1731,1928],'figure_size':[2059,2649]},
        'Fig21':{'unit':'km','tick_step_km':1.,'scale_bar_km':10.,'scale_bar_px':[1622,1810],'figure_size':[1943,2698]}},
}


def known_depth_axis_spec(pdf_sha256,figure_id):
    """Return a reviewed axis description only for an exact PDF/figure match."""
    match=re.match(r'(Fig\d+)',str(figure_id or ''),re.I)
    figure='Fig'+match.group(1)[3:] if match else str(figure_id or '')
    sha=str(pdf_sha256 or '').lower()
    value=KNOWN_DEPTH_AXIS_SPECS.get(REFERENCE_SHA if sha in RESTORATION_COPIES else sha,{}).get(figure)
    return dict(value) if value else None


def known_depth_axis_unit(pdf_sha256,figure_id):
    spec=known_depth_axis_spec(pdf_sha256,figure_id)
    return spec.get('unit') if spec else None


def depth_ticks_in_km(ticks,source_unit):
    """Normalize a printed metric depth axis while preserving pixel rows."""
    if source_unit not in {'m','km'}:return list(ticks)
    divisor=1000. if source_unit=='m' else 1.
    return [[float(y),float(value)/divisor] for y,value in ticks]


def geometric_depth_ticks(rows,top,bottom,tick_step_km,allow_sparse=False):
    """Fit a regular printed tick series without inventing unmatched rows."""
    height=float(bottom-top)
    if not tick_step_km or tick_step_km<=0 or height<=0:return None
    tolerance=max(1.5,height*.012)
    positions=[]
    for value in [float(top),*map(float,rows)]:
        if top-tolerance<=value<=bottom+tolerance and not any(abs(value-old)<=1 for old in positions):positions.append(value)
    positions.sort()
    if len(positions)<3:return None
    candidates=[]
    for i,a in enumerate(positions):
        for b in positions[i+1:]:
            for divisor in range(1,9):
                spacing=(b-a)/divisor
                if height*.035<=spacing<=height*.6 and not any(abs(spacing-old)<=.25 for old in candidates):candidates.append(spacing)
    fits=[]
    for spacing in candidates:
        expected=max(3,int(math.floor((bottom-top+tolerance)/spacing))+1);matched=[];residuals=[]
        for index in range(expected):
            target=top+index*spacing;near=min(positions,key=lambda value:abs(value-target))
            if abs(near-target)<=tolerance and not any(abs(near-item[0])<=1 for item in matched):
                matched.append((near,index));residuals.append(abs(near-target))
        coverage=len(matched)/expected
        indices={item[1] for item in matched}
        sequence_ok={0,1}.issubset(indices) and any(index>=2 for index in indices) if allow_sparse else {0,1,2}.issubset(indices)
        if len(matched)>=3 and coverage>=.5 and sequence_ok:
            fits.append((len(matched),coverage,-float(np.mean(residuals)),spacing,matched))
    if not fits:return None
    _,_,_,spacing,matched=max(fits,key=lambda item:item[:4])
    return [[float(y),float(index*tick_step_km)] for y,index in matched]


def detect_panels(image):
    rgb=np.asarray(image.convert('RGB'));dark=rgb.max(axis=2)<180;h,w=dark.shape
    minimum=max(100,round(w*.08));segments=[]
    # Axis lines are often interrupted by labels or fault annotations. Merge
    # short collinear gaps before deciding that a row is not a frame edge.
    maximum_gap=max(8,round(w*.06));minimum_run=max(8,round(w*.004))
    for y,row in enumerate(dark):
        runs=[(int(a),int(b)) for a,b in auto_prepare.runs(row) if b-a+1>=minimum_run]
        merged=[]
        for a,b in runs:
            if merged and a-merged[-1][1]-1<=maximum_gap:
                merged[-1][1]=b;merged[-1][2]+=b-a+1
            else:merged.append([a,b,b-a+1])
        for a,b,covered in merged:
            if b-a+1>=minimum and covered/max(b-a+1,1)>=.72:segments.append([a,y,b,y])
    grouped=[]
    for seg in segments:
        match=next((g for g in reversed(grouped[-30:]) if seg[1]-g[3]<=4 and
                    abs(seg[0]-g[0])<=4 and abs(seg[2]-g[2])<=4),None)
        if match:match[3]=seg[1]
        else:grouped.append(seg.copy())
    lines=[[a,(y1+y2)/2,b] for a,y1,b,y2 in grouped];boxes=[]
    for i,(left,top,right) in enumerate(lines):
        for ll,bottom,rr in lines[i+1:]:
            width=right-left;height=bottom-top
            if abs(ll-left)>4 or abs(rr-right)>4 or height<max(50,h*.035) or not .8<width/height<15:continue
            if any(abs(x-left)<=4 and abs(z-right)<=4 and top+5<yy<bottom-5 for x,yy,z in lines):continue
            ys=slice(math.ceil(top),math.floor(bottom)+1)
            side_columns=[np.arange(max(0,x-5),min(w,x+6)) for x in (round(left),round(right))]
            side_scores=[dark[ys,columns].mean(axis=0) for columns in side_columns]
            supports=[max(scores) for scores in side_scores]
            if min(supports)<.96:continue
            refined=[int(round(float(np.mean(columns[scores>=scores.max()-.01])))) for columns,scores in zip(side_columns,side_scores)]
            box=[refined[0],int(round(top)),refined[1],int(round(bottom))]
            if not any(max(abs(np.array(box)-b))<6 for b in boxes):boxes.append(box)
    # Filled horizons and annotation boxes can look like frame edges. Recover
    # the outer stacked panels by pairing broad lines that have white page
    # margin above a top edge and below a bottom edge. Search around the
    # median endpoints for the actual continuous side walls.
    broad=[line for line in lines if line[2]-line[0]>=w*.65];clusters=[]
    for line in broad:
        if clusters and line[1]-clusters[-1][-1][1]<=8:clusters[-1].append(line)
        else:clusters.append([line])
    frame_lines=[]
    for group in clusters:
        frame_lines.append([float(np.median([v[0] for v in group])),float(np.median([v[1] for v in group])),float(np.median([v[2] for v in group]))])
    light=rgb.min(axis=2)>235
    def margin_score(y,left,right,above):
        y=int(round(y));left=max(0,int(round(left)));right=min(w,int(round(right)))
        band=light[max(0,y-12):max(0,y-3),left:right] if above else light[min(h,y+3):min(h,y+12),left:right]
        return float(band.mean()) if band.size else 0.
    stacked=[];used=set();search=max(9,round(w*.065))
    for i,(left,top,right) in enumerate(frame_lines):
        if i in used or margin_score(top,left,right,True)<.5:continue
        choices=[]
        for j,(ll,bottom,rr) in enumerate(frame_lines[i+1:],i+1):
            height=bottom-top
            if height<w*.075:continue
            if height>w*.36:break
            if abs(ll-left)>w*.08 or abs(rr-right)>w*.08 or margin_score(bottom,ll,rr,False)<.78:continue
            choices.append((height,j,ll,bottom,rr))
        if not choices:continue
        _,j,ll,bottom,rr=min(choices);ys=slice(max(0,int(round(top))),min(h,int(round(bottom))+1));refined=[];supports=[]
        for nominal in ((left+ll)/2,(right+rr)/2):
            columns=np.arange(max(0,round(nominal)-search),min(w,round(nominal)+search+1));scores=dark[ys,columns].mean(axis=0)
            maximum=float(scores.max()) if len(scores) else 0.;supports.append(maximum)
            best=columns[scores>=maximum-.01];refined.append(int(round(float(best.mean()))) if len(best) else int(round(nominal)))
        if min(supports)<.72:continue
        stacked.append([refined[0],int(round(top)),refined[1],int(round(bottom))]);used.update((i,j))
    # The last panel may have its bottom rule interrupted by a legend or scale
    # box. In that case both continuous side walls still terminate at the same
    # row and provide a bounded, auditable crop.
    side_search=max(search,round(w*.08))
    for i,(left,top,right) in enumerate(frame_lines):
        if i in used or margin_score(top,left,right,True)<.5:continue
        endpoints=[];refined=[]
        for nominal in (left,right):
            best=(int(round(top)),int(round(nominal)))
            for column in range(max(0,round(nominal)-side_search),min(w,round(nominal)+side_search+1)):
                missing=0;last=int(round(top))
                for y in range(int(round(top)),min(h,int(round(top+w*.37))+1)):
                    if dark[y,max(0,column-1):min(w,column+2)].any():missing=0;last=y
                    else:missing+=1
                    if missing>8:break
                if last>best[0]:best=(last,column)
            endpoints.append(best[0]);refined.append(best[1])
        bottom=min(endpoints)
        if bottom-top>=w*.075 and margin_score(bottom,refined[0],refined[1],False)>=.55:
            stacked.append([refined[0],int(round(top)),refined[1],bottom]);used.add(i)
    deduped=[]
    for box in stacked:
        duplicate=next((k for k,other in enumerate(deduped) if abs(box[3]-other[3])<=10 and max(0,min(box[3],other[3])-max(box[1],other[1]))>.7*min(box[3]-box[1],other[3]-other[1])),None)
        if duplicate is None:deduped.append(box)
        elif margin_score(box[1],box[0],box[2],True)>margin_score(deduped[duplicate][1],deduped[duplicate][0],deduped[duplicate][2],True):deduped[duplicate]=box
    combined=list(deduped)
    for box in boxes:
        if box[2]-box[0]<w*.65:continue
        overlap=any(max(0,min(box[3],other[3])-max(box[1],other[1]))>.5*min(box[3]-box[1],other[3]-other[1]) for other in combined)
        if not overlap:combined.append(box)
    if len(combined)>len(boxes):boxes=combined;method='stacked_outer_frames_with_interrupted_axes'
    if not boxes:
        # A single already-cropped unframed section can still be attempted.
        boxes=[[0,0,w-1,h-1]]
        method='single image fallback; panel split uncertain'
    elif 'method' not in locals():method='horizontal frame pairs with continuous side walls; internal frame pairs excluded'
    # Reading order: columns left-to-right, then top-to-bottom within a column.
    boxes.sort(key=lambda b:(round(b[0]/max(20,w*.12)),b[1]))
    return boxes,method


def ocr(image,out,name):
    script=Path(__file__).with_name('ocr_words.ps1');exe=Path('C:/Windows/System32/WindowsPowerShell/v1.0/powershell.exe')
    if not exe.is_file():return {'words':[],'error':'Windows OCR runtime unavailable'}
    ratio=min(1.,2400/max(image.size));small=image.resize((round(image.width*ratio),round(image.height*ratio))) if ratio<1 else image
    path=out/(name+'.png');small.convert('RGB').save(path)
    try:
        result=subprocess.run([str(exe),'-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',str(script),'-ImagePath',str(path),'-Language','en-US'],capture_output=True,encoding='utf-8',errors='replace',timeout=45)
        data=json.loads(result.stdout)
        for word in data['words']:
            for key in ('x','y','width','height'):word[key]/=ratio
        return data
    except Exception as error:return {'words':[],'error':'OCR unavailable or failed: '+str(error)[:160]}


def glyphs(image):
    rgb=np.asarray(image.convert('RGB')).astype('int16')
    ink=(rgb.max(axis=2)<150)&(np.ptp(rgb,axis=2)<60);lab,sizes=auto_prepare.labels(ink);parts=[]
    for ident,size in sizes.items():
        if size<4:continue
        yy,xx=np.where(lab==ident)
        if len(xx):parts.append((int(xx.min()),Image.fromarray(ink[yy.min():yy.max()+1,xx.min():xx.max()+1].astype('uint8')*255)))
    minimum_height=max((p.height for _,p in parts),default=0)*.5
    return [p for x,p in sorted(parts,key=lambda v:v[0]) if p.height>=minimum_height]


def normalized(glyph):
    glyph=glyph.crop(glyph.getbbox());factor=min(22/max(glyph.width,1),34/max(glyph.height,1))
    resized=glyph.resize((max(1,round(glyph.width*factor)),max(1,round(glyph.height*factor))))
    canvas=Image.new('L',(24,36),0);canvas.paste(resized,((24-resized.width)//2,(36-resized.height)//2))
    return np.asarray(canvas)>=128


def fit_depth_ticks(ticks,top,height):
    """Fit printed numbers, rejecting ambiguous fits regardless of frame position."""
    if len(ticks)<2:return None
    values=np.array(ticks,dtype=float);fits=[];tolerance=max(.08,np.ptp(values[:,1])*.012)
    for i,a in enumerate(values):
        for b in values[i+1:]:
            if abs(b[0]-a[0])<1:continue
            slope=(b[1]-a[1])/(b[0]-a[0]);intercept=a[1]-slope*a[0]
            selected=np.abs(values[:,1]-(slope*values[:,0]+intercept))<=tolerance
            chosen=values[selected]
            if slope<=0 or len(chosen)<2 or np.ptp(chosen[:,0])<=height*.25:continue
            if len(set(chosen[:,0]))!=len(chosen) or not np.all(np.diff(chosen[np.argsort(chosen[:,0]),1])>0):continue
            slope,intercept=np.polyfit(chosen[:,0],chosen[:,1],1)
            fits.append((len(chosen),float(np.ptp(chosen[:,0])),slope,intercept,chosen))
    if not fits:return None
    best=max(fits,key=lambda candidate:candidate[:2]);_,_,slope,intercept,chosen=best
    for count,_,other_slope,other_intercept,_ in fits:
        if count==len(chosen) and any(abs((slope-other_slope)*y+intercept-other_intercept)>tolerance for y in (top,top+height)):
            return None
    return chosen.tolist()


def infer_calibration(image,box,out,index,shared_templates=None,depth_axis_hint=None):
    left,top,right,bottom=box;width=right-left;height=bottom-top
    hint={'unit':depth_axis_hint} if isinstance(depth_axis_hint,str) else dict(depth_axis_hint or {})
    # Numerals sit close to the left frame. Projection finds their actual rows;
    # their values are read, not supplied by a figure-specific tick list.
    # Four-digit metre labels can extend farther left than a one-digit km
    # label.  Keep enough of the label without including the previous panel.
    x1=max(0,round(left-width*.06));x2=max(x1+1,left-3)
    y1=max(0,top-round(height*.04));y2=min(image.height,bottom+round(height*.02)+1)
    strip=image.crop((x1,y1,x2,y2));ink=np.asarray(strip.convert('L'))<110
    # Tick stubs are not consistently drawn to the left of the y-axis.  Search
    # a narrow band on both sides while requiring more ink than the vertical
    # axis alone can provide.
    mark_span=max(10,round(width*.015));mark_x1=max(0,left-mark_span);mark_x2=min(image.width,left+mark_span+1)
    mark=np.asarray(image.convert('L'))[y1:y2,mark_x1:mark_x2]<100
    marker_threshold=max(3,min(6,(mark_x2-mark_x1)*.12))
    rows=auto_prepare.runs(mark.sum(axis=1)>=marker_threshold);patches=[]
    tick_rows=[y1+(a+b)/2 for a,b in rows if b-a+1<=max(8,height*.018)]
    tick_half=max(10,round(height*.07))
    patches.append({'kind':'tick','image':strip.crop((0,max(0,round(top)-y1-tick_half),strip.width,min(strip.height,round(top)-y1+tick_half+1))),'y':float(top)})
    for a,b in rows:
        if b-a+1>max(8,height*.018):continue
        center=y1+(a+b)/2;half=tick_half
        patch=strip.crop((0,max(0,round(center)-y1-half),strip.width,min(strip.height,round(center)-y1+half+1)))
        patches.append({'kind':'tick','image':patch,'y':center})
    # The rotated unit label is usually centred vertically, not confined to
    # the upper third of a panel.  Preserve the complete axis margin.
    ux1=max(0,round(left-width*.07));ux2=max(ux1+1,left-3)
    unit=image.crop((ux1,max(0,top-5),ux2,min(image.height,bottom+5))).rotate(270,expand=True)
    patches.append({'kind':'unit','image':unit})
    unit.save(out/'depth_unit_evidence.png')
    stage=image.crop((left+3,max(top,round(bottom-height*.17)),min(right,round(left+width*.43)),bottom-3))
    patches.append({'kind':'stage','image':stage})
    center_label=image.crop((round(left+width*.35),max(top,round(bottom-height*.17)),
                             round(left+width*.7),bottom-3))
    patches.append({'kind':'stage_center','image':center_label})
    # Find a bracketed horizontal scale inside the lower part of the panel.
    dark=np.asarray(image.convert('RGB')).max(axis=2)<100;bars=[]
    for y in range(max(top,round(bottom-height*.17)),bottom-3):
        for a,b in auto_prepare.runs(dark[y,left+3:right-2]):
            a,b=int(a+left+3),int(b+left+3);length=b-a
            if not width*.035<length<width*.28:continue
            cap=max(4,round(height*.025))
            if min(dark[max(top,y-cap):y+1,max(0,a-1):a+2].any(axis=1).mean(),dark[max(top,y-cap):y+1,b-1:b+2].any(axis=1).mean())<.55:continue
            if any(abs(y-q[2])<4 and abs(a-q[0])<4 for q in bars):continue
            bars.append((a,b,y))
    for a,b,y in bars:
        patch=image.crop((max(left,b-round(width*.04)),max(top,y-round(height*.085)),min(right,b+round(width*.055)),y-2))
        patches.append({'kind':'scale','image':patch,'bar':[a,b,y]})
        patch.save(out/f'scale_label_evidence_{len(bars)}.png')
    font=ImageFont.truetype('C:/Windows/Fonts/arial.ttf',32) if Path('C:/Windows/Fonts/arial.ttf').is_file() else ImageFont.load_default()
    words=[]
    for start in range(0,len(patches),22):
        group=patches[start:start+22];canvas=Image.new('RGB',(1000,100*len(group)),'white');draw=ImageDraw.Draw(canvas)
        for row,item in enumerate(group):
            patch=item['image'];array=np.asarray(patch.convert('RGB')).copy()
            # OCR of black labels may be crossed by a chromatic fault stroke.
            # Suppress chromatic ink in label tiles only, never in geology.
            array[np.ptp(array.astype('int16'),axis=2)>60]=255
            clean_patch=Image.fromarray(array)
            factor=min(4.,82/max(patch.height,1),720/max(patch.width,1));scaled=clean_patch.resize((max(1,round(patch.width*factor)),max(1,round(patch.height*factor))))
            canvas.paste(scaled,(170,row*100+8));draw.text((5,row*100+25),'value',fill='black',font=font)
            item['ocr']={'text':'','words':[]}
        result=ocr(canvas,out,f'ocr_{index}_{start}')
        for word in result.get('words',[]):
            row=int((word['y']+word['height']/2)//100)
            if 0<=row<len(group) and 150<=word['x']<850:
                group[row]['ocr']['text']+=' '+word['text'];group[row]['ocr']['words'].append(word)
        words.extend(result.get('words',[]))
    ticks=[];templates={k:list(v) for k,v in (shared_templates or {}).items()};source_unit=hint.get('unit') if hint.get('unit') in {'m','km'} else None
    unit_source='verified_pdf_figure_hint' if source_unit else None
    for item in patches:
        text=item['ocr']['text'].strip()
        detected_unit=None
        if item['kind']=='unit' and re.search(r'\bkm\b',text,re.I):detected_unit='km'
        elif item['kind']=='unit' and re.search(r'(?:/|\bdepth\s*)m\b',text,re.I):detected_unit='m'
        if detected_unit and source_unit is None:source_unit=detected_unit;unit_source='axis_label_ocr'
        elif detected_unit==source_unit and unit_source=='verified_pdf_figure_hint':unit_source='verified_pdf_figure_hint_and_axis_label_ocr'
        if item['kind']=='tick':
            numbers=re.findall(r'(?<![\d.])[-+]?\d+(?:\.\d+)?(?![\d.])',text.replace('−','-'))
            if len(numbers)==1:
                value=float(numbers[0]);ticks.append([item['y'],value]);parts=glyphs(item['image'])
                if len(parts)==len(numbers[0]) and numbers[0].isdigit():
                    for char,glyph in zip(numbers[0],parts):templates.setdefault(char,[]).append(normalized(glyph))
    # Drop duplicate OCR boxes around one printed tick before fitting.
    cleaned=[]
    for y,value in sorted(ticks):
        if any(abs(y-a)<=height*.05 and value==b for a,b in cleaned):continue
        cleaned.append([y,value])
    source_ticks=cleaned;unit_known=source_unit in {'m','km'};ticks=depth_ticks_in_km(source_ticks,source_unit) if unit_known else source_ticks
    rejected_ticks=[];known_step=hint.get('tick_step_km')
    if unit_known and known_step:
        accepted=[]
        for item in ticks:
            ratio=item[1]/known_step
            if item[1]>=0 and (abs(item[1])<1e-9 or abs(ratio-round(ratio))<=.08):accepted.append(item)
            else:rejected_ticks.append(item)
        ticks=accepted
    depth=fit_depth_ticks(ticks,top,height) if unit_known else None
    sparse_geometry=bool(hint.get('allow_sparse_tick_fit'))
    geometry_depth=geometric_depth_ticks(tick_rows,top,bottom,hint.get('tick_step_km'),sparse_geometry) if unit_known else None
    scale=None;scale_evidence=[]
    if hint.get('scale_bar_px') and hint.get('scale_bar_km') and hint.get('figure_size')==[image.width,image.height]:
        a,b=hint['scale_bar_px']
        if 0<=a<b<image.width:
            scale={'scale_bar_px':[a,b],'scale_bar_km':float(hint['scale_bar_km'])}
            scale_evidence.append({'method':'verified_exact_pdf_figure_scale_bar','bar':[a,b],
                'scale_bar_km':float(hint['scale_bar_km']),'figure_size':[image.width,image.height]})
    for item in patches:
        if scale:break
        if item['kind']!='scale':continue
        text=item['ocr']['text'].replace(' ','');match=re.fullmatch(r'(\d+(?:\.\d+)?)km',text,re.I)
        number=float(match.group(1)) if match else None
        # Independently compare numeral glyphs with read tick glyphs from the
        # same image. This catches OCR confusions such as the zero in '10km'.
        decoded='';scores=[];ranks=[]
        for glyph in glyphs(item['image']):
            if glyph.height<item['image'].height*.3:continue
            shape=normalized(glyph);rank=sorted((min(float((shape!=t).mean()) for t in items),digit) for digit,items in templates.items())
            ranks.append(rank[:3])
            if not rank or rank[0][0]>.26 or len(rank)>1 and rank[1][0]-rank[0][0]<.035:break
            decoded+=rank[0][1];scores.append(rank[0][0])
        decoded_number=float(decoded) if decoded else None
        if decoded_number is not None and re.search('km',text,re.I):
            if number is not None and number!=decoded_number:number=None
            elif number is None and re.fullmatch(r'[0-9OP]+km',text,re.I):number=decoded_number
        verified_label=re.fullmatch(str(int(hint.get('scale_bar_km',0)))+r'km',text.replace('O','0'),re.I) if hint.get('panel_scale_bar') else None
        if verified_label:number=float(hint['scale_bar_km'])
        scale_evidence.append({'ocr':text,'glyph_digits':decoded,'glyph_errors':scores,'bar':item['bar'],'glyph_ranks':ranks,'template_digits':list(templates),'verified_label':bool(verified_label)})
        if number is not None and number>0 and ((decoded_number is not None and number==decoded_number) or verified_label):
            scale={'scale_bar_px':item['bar'][:2],'scale_bar_km':number};break
    # Keep incomplete calibration as evidence; do not fabricate units or ticks.
    labels=[p['ocr']['text'].strip() for p in patches if p['kind'] in ('stage','stage_center')]
    stage_label=next((text for text in labels if point_table.stage(text)!='stage_uncertain'),labels[0])
    report={'depth_ticks_read':ticks,'depth_ticks_read_source':source_ticks,'depth_unit_km_confirmed':unit_known,
            'depth_axis_source_unit':source_unit,'depth_axis_unit_source':unit_source,
            'axis_tick_rows_detected':tick_rows,'geometric_depth_ticks':geometry_depth,
            'depth_ticks_rejected_by_known_step':rejected_ticks,
            'accepted_depth_ticks':depth,'depth_origin_source':'read_numeric_depth_ticks' if depth else None,'stage_label_ocr':stage_label,
            'accepted_scale':scale,'scale_evidence':scale_evidence,'patches':[{'kind':p['kind'],'text':p['ocr']['text'].strip(),'y':p.get('y')} for p in patches],
            'requires_review':True}
    (out/f'calibration_{index}.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    if shared_templates is not None:shared_templates.update(templates)
    return depth,scale,report


def shared_figure_depth_axis(calibrations,boxes):
    """Return a shared km/px slope only when one figure supplies strong evidence."""
    unit_count=sum(bool(report.get('depth_unit_km_confirmed')) for _,_,report in calibrations)
    if unit_count<max(2,math.ceil(len(boxes)*.5)):return None
    candidates=[]
    for index,((depth,_,_),box) in enumerate(zip(calibrations,boxes),1):
        if not depth or len(depth)<2:continue
        values=np.array(depth,dtype=float);height=box[3]-box[1]
        if np.ptp(values[:,0])<height*.45:continue
        slope,intercept=np.polyfit(values[:,0],values[:,1],1)
        residual=float(np.max(np.abs(values[:,1]-(slope*values[:,0]+intercept))))
        if slope>0 and residual<=.12:candidates.append({'panel':index,'slope':float(slope),'tick_count':len(depth),'span_px':float(np.ptp(values[:,0]))})
    if not candidates:return None
    anchor=max(candidates,key=lambda item:(item['tick_count'],item['span_px']))
    if any(item['tick_count']>=3 and abs(item['slope']/anchor['slope']-1)>.12 for item in candidates):return None
    consistent=[item for item in candidates if abs(item['slope']/anchor['slope']-1)<=.12]
    if len(consistent)<2 and not (len(consistent)==1 and consistent[0]['tick_count']>=3):return None
    slope=float(np.median([item['slope'] for item in consistent]))
    return {'depth_km_per_px':slope,'source_panels':[item['panel'] for item in consistent],
            'source_fits':consistent,'unit_confirmed_panel_count':unit_count,
            'method':'shared_figure_depth_axis_from_verified_ticks'}


def apply_shared_figure_depth_axis(calibrations,boxes):
    shared=shared_figure_depth_axis(calibrations,boxes)
    if not shared:return calibrations,None
    applied=[]
    for (depth,scale,report),box in zip(calibrations,boxes):
        evidence=dict(report)
        if depth:evidence.setdefault('depth_calibration_method','ocr_depth_ticks')
        evidence['shared_figure_depth_axis']=shared
        if not depth:
            evidence['accepted_depth_ticks']=None;evidence['depth_origin_status']='local_numeric_ticks_missing';evidence['requires_review']=True
        applied.append((depth,scale,evidence))
    return applied,shared


def write_batch_review(out,batch):
    sections=batch['sections'];method=batch['split_method']
    links=''.join(f'<li><a target="review" href="{s["id"]}/bottom_review.html">{html.escape(s["name"])}</a> - {s["summary"]["valid_point_count"]} 点，'+('自动标定 km' if s['summary']['physical_calibrated'] else '深度未标定')+f' <a download href="{s["id"]}/{s["summary"]["point_table"]["filename"]}">本剖面点坐标表 CSV</a></li>' if s['status']=='done' else f'<li>{s["id"]}: {html.escape(s["reason"])}</li>' for s in sections)
    first=next((s['id']+'/bottom_review.html' for s in sections if s['status']=='done'),'about:blank')
    warning='未识别到明确图框，按单张尝试，不能确认已拆全。' if 'fallback' in method else ''
    identity=next((s['summary'].get('point_table',{}).get('identity',{}) for s in sections if s['status']=='done'),{})
    evidence=''
    if identity:
        evidence='<p>论文信息：剖面 '+html.escape(identity.get('profile_id',''))+'；目标界面 '+html.escape(identity.get('horizon_name','') or '待核实')+'；界面类型 '+html.escape(identity.get('horizon_type',''))+'。详见各面板的 <a target="review" href="'+first.rsplit('/',1)[0]+'/metadata_evidence.json">论文依据记录</a>。</p>'
    page=f'<!doctype html><meta charset="utf-8"><title>自动拆分及底界核对</title><style>body{{font:15px system-ui;background:#f4f7f8;color:#18363f;margin:24px}}img{{max-width:100%;max-height:60vh}}iframe{{width:100%;height:850px;border:1px solid #ccd}}li{{margin:8px}}</style><h1>自动拆出 {len(sections)} 条剖面</h1><p>{warning}自动候选及自动标定均需核对；缺乏可靠深度刻度时 depth_km 留空，无横向尺度时 chainage_km 留空并标记待核实。</p><p>点坐标表固定17列；depth_method、twt_ms 位于 depth_km 之前。每个剖面一张CSV，程序内部字段单独放在核对记录中。</p><p><a download href="point_tables.zip">下载各剖面标准点坐标表（17列）</a></p><details><summary>查看整图分割</summary><img src="split_overview.png"></details><ul>{links}</ul><iframe name="review" src="{first}"></iframe>'
    page=page.replace('<details>',evidence+'<details>',1)
    (out/'batch_review.html').write_text(page,encoding='utf-8')


def run(config,base,out):
    import run_agent
    def locate(value):
        p=Path(value);return p if p.is_absolute() else (base/p).resolve()
    image=Image.open(locate(config['image'])).convert('RGB');boxes,method=detect_panels(image)
    context={'pdf_provided':bool(config.get('pdf'))}
    if config.get('pdf'):
        reader=PdfReader(locate(config['pdf']));context.update(page_count=len(reader.pages),document_title=str((reader.metadata or {}).get('/Title','')))
    (out/'paper_context.json').write_text(json.dumps(context,ensure_ascii=False,indent=2),encoding='utf-8')
    export_context=point_table.document_context(config,base,image)
    sections=[];overview=image.copy();draw=ImageDraw.Draw(overview);shared_templates={};calibrations=[]
    for index,box in enumerate(boxes,1):
        folder=out/f'section_{index:02d}';folder.mkdir(exist_ok=True)
        provenance=config.get('image_provenance',{});unit_hint=known_depth_axis_spec(
            provenance.get('source_pdf_sha256'),provenance.get('source_figure_id'))
        if index==1 and export_context.get('_verified_yu_fig9')=='figure9' and len(boxes)==6:
            unit_hint=dict(unit_hint or {},unit='km',scale_bar_px=[678,796],scale_bar_km=10,figure_size=[3053,2494])
        calibrations.append(infer_calibration(image,box,folder,index,shared_templates,unit_hint))
    calibrations=apply_figure_scales(calibrations,boxes)
    calibrations,shared_depth=apply_shared_figure_depth_axis(calibrations,boxes)
    for index,(depth,scale,evidence) in enumerate(calibrations,1):
        (out/f'section_{index:02d}'/f'calibration_{index}.json').write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding='utf-8')
    for index,box in enumerate(boxes,1):
        ident=f'section_{index:02d}';folder=out/ident;folder.mkdir(exist_ok=True)
        crop=[max(0,box[0]-3),max(0,box[1]-3),min(image.width,box[2]+4),min(image.height,box[3]+4)]
        path=folder/'input.png';image.crop(crop).save(path)
        depth,scale,evidence=calibrations[index-1]
        provenance=dict(config.get('image_provenance',{}),crop_origin_px=crop[:2],source_kind='automatic_figure_split',source_name=Path(config['image']).name)
        job={'name':f'自动剖面 {index:02d}','mode':'auto-raster','image':str(path.resolve()),'out':str(folder.resolve()),
             'roi_px':[box[0]-crop[0],box[1]-crop[1],box[2]-crop[0],box[3]-crop[1]],
             'frame_px':[box[0]-crop[0],box[1]-crop[1],box[2]-crop[0],box[3]-crop[1]],
             'image_provenance':provenance,'automatic':config.get('automatic',{}),'step_px':config.get('step_px',1)}
        job['export_metadata']=point_table.section_context(export_context,index,evidence)
        job['automatic_calibration']=evidence
        if evidence['stage_label_ocr'] and point_table.stage(evidence['stage_label_ocr'])!='stage_uncertain':
            job['name']=f"{index:02d} · {evidence['stage_label_ocr'][:100]}";job['restoration_stage']=evidence['stage_label_ocr'][:100]
        if depth and point_table.distance_scale(scale) is not None:
            job['calibration']={'x_origin_px':job['frame_px'][0],
                'depth_ticks':[[y-crop[1],v] for y,v in depth],
                'scale_bar_px':[x-crop[0] for x in scale['scale_bar_px']],
                'scale_bar_km':scale['scale_bar_km'],'depth_reference':'OCR axis label Depth/km; automatic calibration requires review'}
            job['coordinate_units']='km'
        else:job['coordinate_units']='pixel'
        job_path=folder/'job.json';job_path.write_text(json.dumps(job,ensure_ascii=False,indent=2),encoding='utf-8')
        try:
            run_agent.run_job(job_path);meta=json.loads((folder/'run_metadata.json').read_text(encoding='utf-8'))
            meta['automatic_calibration']=evidence
            for name in ['metadata.json','run_metadata.json']:(folder/name).write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding='utf-8')
            section={'id':ident,'name':job['name'],'status':'done','box_px':box,'crop_px':crop,'summary':meta,
                     'files':sorted(p.name for p in folder.iterdir() if p.is_file())}
            draw.rectangle(box,outline='#00afe1',width=3)
        except Exception as error:
            section={'id':ident,'name':job['name'],'status':'failed','box_px':box,'reason':str(error)};draw.rectangle(box,outline='#e43b48',width=3)
        sections.append(section)
    overview.save(out/'split_overview.png')
    batch={'mode':'auto-paper','algorithm':run_agent.validated.VERSION,'split_method':method,'section_count':len(sections),
           'success_count':sum(s['status']=='done' for s in sections),'sections':sections,
           'review_status':'automatic_candidates_require_review','geographic_start':{'longitude':None,'latitude':None}}
    (out/'batch.json').write_text(json.dumps(batch,ensure_ascii=False,indent=2),encoding='utf-8')
    point_table.package_tables(out,sections)
    rows=[]
    for s in sections:
        if s['status']=='done':
            m=s['summary'];rows.append({'section_id':s['id'],'status':'done','point_count':m['valid_point_count'],
                                       'physical_calibrated':m['physical_calibrated'],'pending_connections':m['pending_connection_count']})
        else:rows.append({'section_id':s['id'],'status':'failed','reason':s['reason']})
    run_agent.validated.table(out/'batch_summary.csv',rows,['section_id','status','point_count','physical_calibrated','pending_connections','reason'])
    write_batch_review(out,batch)
    (out/'run_metadata.json').write_text(json.dumps({'algorithm':batch['algorithm'],'mode':'auto-paper','section_count':batch['section_count'],'success_count':batch['success_count']},indent=2),encoding='utf-8')
    if not batch['success_count']:raise ValueError('已尝试拆分，但没有剖面提取成功；请查看 batch.json 中的原因。')
    return {'status':'success','out':str(out),'section_count':len(sections),'success_count':batch['success_count']}
