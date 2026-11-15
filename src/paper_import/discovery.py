"""Find, render and crop restored-profile figures from one PDF without uploads.

The search is heuristic and auditable. Unsupported captions/layouts are reported,
not silently treated as a successful exhaustive literature search.
"""
from pathlib import Path
import hashlib
import json
import math
import re
import subprocess
import time
import numpy as np
from PIL import Image,ImageDraw
from .captions import find_captions,infer_crop,native_frames,native_text_lines,semantic_text


def fingerprint(path):
    digest=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b''):digest.update(chunk)
    return digest.hexdigest()


def ocr_lines(image,folder,script,width,height):
    exe=Path('C:/Windows/System32/WindowsPowerShell/v1.0/powershell.exe')
    if not exe.is_file() or not Path(script).is_file():return [],'local_ocr_unavailable'
    ratio=min(1.,2100/max(image.size));small=image.resize((max(1,round(image.width*ratio)),max(1,round(image.height*ratio))))
    path=folder/'ocr_page.png';small.save(path)
    try:
        completed=subprocess.run([str(exe),'-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',str(script),'-ImagePath',str(path)],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=45)
        if completed.returncode:raise ValueError('OCR runtime failed')
        value=json.loads(completed.stdout);groups={}
        for word in value.get('words',[]):groups.setdefault(word.get('line',word['text']),[]).append(word)
        sx,sy=width/small.width,height/small.height;lines=[]
        for text,words in groups.items():
            lines.append(dict(text=text,x0=min(w['x'] for w in words)*sx,x1=max(w['x']+w['width'] for w in words)*sx,
                              top=min(w['y'] for w in words)*sy,bottom=max(w['y']+w['height'] for w in words)*sy))
        return lines,None
    except Exception as error:return [],'local_ocr_failed: '+str(error)[:150]


def needs_local_ocr(char_count,lines,has_images):
    if char_count<30:return 'sparse_text_layer'
    if has_images and any(re.match(r'^图\s+(?![0-9０-９])',l['text'].strip()) for l in lines):
        return 'caption_numbers_missing_from_text_layer'
    return None


def orient_objects(objects,width,height,degrees):
    if not degrees:return objects
    def point(x,y):return (height-y,x) if degrees==90 else (y,width-x)
    output=[]
    for obj in objects:
        a=dict(obj);corners=[point(obj[x],obj[y]) for x,y in [('x0','top'),('x0','bottom'),('x1','top'),('x1','bottom')]]
        a.update(x0=min(x for x,y in corners),x1=max(x for x,y in corners),top=min(y for x,y in corners),bottom=max(y for x,y in corners))
        if obj.get('pts'):a['pts']=[point(x,y) for x,y in obj['pts']]
        a['width']=a['x1']-a['x0'];a['height']=a['bottom']-a['top'];output.append(a)
    return output


def raster_region(image,cap,width,height,other_captions=()):
    # Only a coarse candidate for scans: broad coloured bands or long horizontal
    # strokes. Never claim these infer missing geological labels.
    a=np.asarray(image.convert('RGB'));scale=min(1.,1500/image.width)
    if scale<1:a=np.asarray(image.resize((round(image.width*scale),round(image.height*scale))).convert('RGB'))
    w,h=a.shape[1],a.shape[0]
    previous=[c['caption_bbox_pt'][3]+5 for c in other_captions if c is not cap and c['caption_bbox_pt'][3]<cap['caption_bbox_pt'][1]-5]
    lower=max([height*.05]+previous)
    top=int(lower/height*h);bottom=int(cap['caption_bbox_pt'][1]/height*h)-4
    if bottom-top<50:return None
    stripe=a[top:bottom];colour=(stripe.max(axis=2)-stripe.min(axis=2)>35)&(stripe.min(axis=2)<230)
    rows=np.where(colour.mean(axis=1)>.025)[0]
    if len(rows)<20:return None
    groups=[]
    for y in rows:
        if groups and y-groups[-1][-1]<45:groups[-1].append(int(y))
        else:groups.append([int(y)])
    g=list(groups[-1])
    for earlier in reversed(groups[:-1]):
        if g[0]-earlier[-1]>max(65,h*.08):break
        g=earlier+g
    if g[-1]-g[0]<h*.06:return None
    ys=slice(max(0,g[0]-15),min(stripe.shape[0],g[-1]+16));yy,xx=np.where(colour[ys])
    if not len(xx):return None
    return [max(0,(xx.min()/w)*width-20),max(height*.05,(top+g[0]-20)/h*height),
            min(width,(xx.max()/w)*width+20),min(cap['caption_bbox_pt'][1]-3,(top+g[-1]+20)/h*height)]


def discover(pdf,out,ocr_script=None,progress=lambda message:None,max_pages=250,max_figures=20):
    import pdfplumber
    pdf=Path(pdf);out=Path(out);out.mkdir(parents=True,exist_ok=True)
    started=time.monotonic();candidates=[];pages=[];public_files=[];selected=[];ocr_count=0;information=[]
    with pdfplumber.open(pdf) as document:
        if not 0<len(document.pages)<=max_pages:raise ValueError('自动找图支持1至250页论文；请先按论文拆分超大文档。')
        page_count=len(document.pages)
        metadata={k:str(v)[:1000] for k,v in (document.metadata or {}).items() if k in ('Title','Author','Subject')}
        for page_no,page in enumerate(document.pages,1):
            progress(f'正在检索论文第 {page_no}/{len(document.pages)} 页的图注与剖面线索')
            try:
                width,height=float(page.width),float(page.height)
                if width<=0 or height<=0 or width>4000 or height>4000:raise ValueError('PDF页面尺寸异常。')
                source_width,source_height=width,height
                words=page.extract_words(x_tolerance=2,y_tolerance=2)
                lines=native_text_lines(page);method='pdf_text';image=None;warning=None;rotation=0;ocr_attempts=[]
                ocr_reason=needs_local_ocr(len(page.chars),lines,bool(page.images))
                if ocr_reason:
                    if ocr_count<24 and ocr_script and time.monotonic()-started<600:
                        source_image=page.to_image(resolution=min(170,72*2100/max(width,height)),antialias=True).original.convert('RGB')
                        alternatives=[]
                        for angle in [0,90,270]:
                            if angle and (len(page.chars)>=100 or any(c['selected'] for c in find_captions(alternatives[0][1],width))):break
                            if ocr_count>=24 or time.monotonic()-started>=600:break
                            oriented=source_image if angle==0 else source_image.rotate(-angle,expand=True)
                            ow,oh=(source_width,source_height) if angle==0 else (source_height,source_width)
                            temp=out/f'_ocr_{page_no:03d}_{angle:03d}';temp.mkdir(exist_ok=True)
                            detected,issue=ocr_lines(oriented,temp,ocr_script,ow,oh);ocr_count+=1
                            ocr_attempts.append(dict(clockwise_degrees=angle,warning=issue))
                            (temp/'lines.json').write_text(json.dumps(detected,ensure_ascii=False),encoding='utf-8')
                            caps_here=find_captions(detected,ow)
                            score=(sum(c['selected'] for c in caps_here),len(caps_here))
                            alternatives.append((score,detected,oriented,angle,ow,oh,issue))
                        best=max(alternatives,key=lambda a:a[0])
                        _,lines,image,rotation,width,height,warning=best
                        method='local_ocr_rotated' if rotation else 'local_ocr'
                        words=lines
                    else:warning='scanned_or_incomplete_text_not_searched_ocr_limit_or_unavailable'
                clues=[l['text'][:500] for l in lines if re.search(r'\bT(?:g|\d{1,3})\b|horizons?|seismic line|balanced|restored|恢复|层位|测线',l['text'],re.I)]
                if clues:information.append({'page':page_no,'status':'literal_candidates_not_verified_geological_identity','snippets':clues[:10]})
                caps=find_captions(lines,width)
                page_info={'page':page_no,'text_source':method,'caption_count':len(caps),'warning':warning,'ocr_reason':ocr_reason,'ocr_attempts':ocr_attempts,'rotation_clockwise':rotation}
                pages.append(page_info)
                if not caps:continue
                objects=orient_objects(page.images+page.rects+page.curves+page.lines,source_width,source_height,rotation)
                for cap in caps:
                    cap.update(page=page_no,text_source=method,page_rotation_clockwise=rotation,source_page_size_pt=[source_width,source_height],oriented_page_size_pt=[width,height])
                    box,crop_method=infer_crop(cap,objects,words,caps,width,height)
                    if box is None and method.startswith('local_ocr') and image is not None and cap['selected']:
                        box=raster_region(image,cap,width,height,caps)
                        if box:crop_method='ocr_colour_region_requires_review'
                    cap.update(crop_bbox_pt=box,crop_method=crop_method,selection_requires_review=True)
                    if box:cap['native_frames_pt']=native_frames(objects,box,width,height)
                    if cap['selected'] and not box:
                        cap.update(selected=False,blocked=True,selection_reason='找到恢复剖面图注，但无法可靠分离图件，保留待核对。')
                    if cap['selected'] and len(selected)>=max_figures:
                        cap.update(selected=False,blocked=True,selection_reason='超过每篇20幅自动图件上限，剩余候选需核对。')
                    candidates.append(cap)
                    if not cap['selected']:continue
                    if image is None:image=page.to_image(resolution=min(300,72*math.sqrt(14000000/(width*height))),antialias=True).original.convert('RGB')
                    page_name=f'pdf_page_{page_no:03d}.png'
                    if page_name not in public_files:image.save(out/page_name);public_files.append(page_name)
                    sx,sy=image.width/width,image.height/height
                    pixels=[max(0,int(math.floor(box[0]*sx))),max(0,int(math.floor(box[1]*sy))),min(image.width,int(math.ceil(box[2]*sx))),min(image.height,int(math.ceil(box[3]*sy)))]
                    number=len(selected)+1;name=f'pdf_figure_{number:03d}.png'
                    image.crop(pixels).save(out/name);public_files.append(name)
                    cap.update(image=name,page_image=page_name,crop_bbox_px=pixels,render_dpi=72*sx,render_scale=[sx,sy],
                               rendered_page_size=list(image.size))
                    selected.append(cap)
            except Exception as error:
                pages.append({'page':page_no,'warning':'page_search_failed: '+str(error)[:500]})
            finally:page.close()
    text_incomplete=any(p.get('warning') for p in pages)
    report={'schema':'pdf-profile-discovery-v1','pdf_name':pdf.name,'pdf_sha256':fingerprint(pdf),'metadata':metadata,
            'page_count':page_count,'pages':pages,'candidates':candidates,'selected_figures':selected,
            'profile_information_candidates':information,'selected_count':len(selected),'blocked_count':sum(bool(c.get('blocked')) for c in candidates),
            'search_incomplete':text_incomplete,'public_files':public_files,
            'policy':'图注语义和版面是选图线索，自动裁图与底界仍需核对；不宣称已完整理解任意论文。'}
    (out/'pdf_discovery.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    return report
