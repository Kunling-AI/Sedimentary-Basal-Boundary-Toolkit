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
from .captions import restoration_decision
from . import bukhari_depth, selected_restorations
from engine.cukur_source import D0206_SHA, D0206_FIGURES
from .scale_bars import native_bars
from .word_strokes import word_strokes
from .twt_figures import verified_figure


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


def discover(pdf,out,ocr_script=None,progress=lambda message:None,max_pages=250,max_figures=20,page_start=1,page_end=None):
    import pdfplumber
    for name,value in [('max_pages',max_pages),('max_figures',max_figures),('page_start',page_start)]:
        if isinstance(value,bool) or not isinstance(value,int) or value<1:raise ValueError(name+'必须为正整数。')
    if page_end is not None and (isinstance(page_end,bool) or not isinstance(page_end,int) or page_end<page_start):
        raise ValueError('page_end必须为不小于page_start的整数。')
    max_pages=min(max_pages,250);max_figures=min(max_figures,20)
    pdf=Path(pdf);out=Path(out);out.mkdir(parents=True,exist_ok=True)
    started=time.monotonic();candidates=[];pages=[];public_files=[];selected=[];ocr_count=0;information=[]
    pdf_sha = fingerprint(pdf)
    with pdfplumber.open(pdf) as document:
        page_count=len(document.pages)
        if page_count<1 or page_start>page_count:raise ValueError('检索起始页超出PDF页数范围。')
        requested_end=min(page_count,page_end if page_end is not None else page_count)
        search_end=min(requested_end,page_start+max_pages-1)
        if pdf_sha in selected_restorations.SELECTIONS or pdf_sha==bukhari_depth.PDF_SHA:
            if pdf_sha==bukhari_depth.PDF_SHA:
                targets=[bukhari_depth.PAGE]
                if page_start<=bukhari_depth.PAGE<=search_end:
                    progress(dict(stage='discovery',current=0,total=1,unit='页',
                                  detail='已匹配 D0197 原件，定位第 63 页图 5a、5b。'))
                    candidates,public_files=bukhari_depth.locate(document.pages[bukhari_depth.PAGE-1],out,max_figures)
                    pages=[dict(page=bukhari_depth.PAGE,text_source='verified_embedded_figure',caption_count=len(candidates))]
            else:
                targets=list(selected_restorations.SELECTIONS[pdf_sha])
                candidates,public_files,pages=selected_restorations.locate(document,pdf_sha,out,page_start,search_end,max_figures,progress)
            selected=[candidate for candidate in candidates if candidate['selected']]
            blocked=len(candidates)-len(selected)
            visited=[p['page'] for p in pages]
            missing=[[p,p] for p in targets if search_end<p<=requested_end]
            reasons=(['figure_budget_exhausted'] if blocked else [])+(['page_budget_exhausted'] if missing else [])
            report=dict(schema='pdf-profile-discovery-v1',pdf_name=pdf.name,pdf_sha256=pdf_sha,page_count=page_count,
                        metadata={k:str(v)[:1000] for k,v in (document.metadata or {}).items() if k in ('Title','Author','Subject')},
                        pages=pages,
                        candidates=candidates,selected_figures=selected,profile_information_candidates=[],
                        selected_count=len(selected),blocked_count=blocked,requested_page_range=[page_start,requested_end],
                        searched_page_range=[min(visited),max(visited)] if visited else [],searched_page_count=len(visited),
                        unsearched_page_ranges=missing,selected_source_pages=targets,
                        page_search_limit=max_pages,figure_search_limit=max_figures,ocr_attempt_count=0,
                        search_incomplete=bool(reasons),search_incomplete_reasons=reasons,
                        public_files=public_files,policy='仅处理本原件已选定的恢复剖面。')
            (out/'pdf_discovery.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
            return report
        unsearched=[]
        if page_start>1:unsearched.append([1,page_start-1])
        if search_end<page_count:unsearched.append([search_end+1,page_count])
        metadata={k:str(v)[:1000] for k,v in (document.metadata or {}).items() if k in ('Title','Author','Subject')}
        for page_no in range(page_start,search_end+1):
            page=document.pages[page_no-1]
            progress(dict(stage='discovery',current=page_no-page_start,total=search_end-page_start+1,unit='页',
                          detail=f'正在检索论文第 {page_no}/{page_count} 页的图注与剖面线索'))
            try:
                width,height=float(page.width),float(page.height)
                if width<=0 or height<=0 or width>4000 or height>4000:raise ValueError('PDF页面尺寸异常。')
                source_width,source_height=width,height
                words=page.extract_words(x_tolerance=2,y_tolerance=2,return_chars=True)
                for word in words:
                    chars=word.pop('chars',[])
                    if not word.get('upright',True) and chars:
                        # pdfplumber orders rotated words top to bottom by default.
                        # Preserve the actual reading direction of the PDF glyphs.
                        word['vertical_order']=-1 if chars[0]['matrix'][1]>0 else 1
                lines=native_text_lines(page);method='pdf_text';image=None;warning=None;rotation=0;ocr_attempts=[]
                ocr_reason=needs_local_ocr(len(page.chars),lines,bool(page.images))
                if ocr_reason:
                    if ocr_count<24 and ocr_script and time.monotonic()-started<600:
                        progress(dict(stage='discovery',current=page_no-page_start,total=search_end-page_start+1,unit='页',
                                      detail=f'正在识别论文第 {page_no}/{page_count} 页的扫描文字'))
                        source_image=page.to_image(resolution=min(170,72*2100/max(width,height)),antialias=True).original.convert('RGB')
                        alternatives=[]
                        for angle in [0,90,270]:
                            if angle and (len(page.chars)>=100 or any(restoration_decision(c)[0] for c in find_captions(alternatives[0][1],width))):break
                            if ocr_count>=24 or time.monotonic()-started>=600:break
                            oriented=source_image if angle==0 else source_image.rotate(-angle,expand=True)
                            ow,oh=(source_width,source_height) if angle==0 else (source_height,source_width)
                            temp=out/f'_ocr_{page_no:03d}_{angle:03d}';temp.mkdir(exist_ok=True)
                            detected,issue=ocr_lines(oriented,temp,ocr_script,ow,oh);ocr_count+=1
                            ocr_attempts.append(dict(clockwise_degrees=angle,warning=issue))
                            (temp/'lines.json').write_text(json.dumps(detected,ensure_ascii=False),encoding='utf-8')
                            caps_here=find_captions(detected,ow)
                            score=(sum(restoration_decision(c)[0] for c in caps_here),len(caps_here))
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
                    if pdf_sha == D0206_SHA:
                        target = D0206_FIGURES.get(page_no) == cap['figure_id']
                        cap.update(selected=target, selection_reason='原文顺序恢复剖面 A–F。' if target else '该图在本次指定的恢复剖面范围之外。')
                        if target:
                            cap['figure_kind'] = 'restored_section'
                    twt = verified_figure(pdf_sha, page_no, cap['figure_id'])
                    if twt:
                        cap.update(selected=False, figure_kind='interpreted_time_section',
                                   selection_reason='已核对为现今地震解释剖面，跳过取点。')
                    elif cap['selected']:
                        eligible, reason = restoration_decision(cap)
                        cap.update(selected=eligible, selection_reason=reason)
                    box,crop_method=infer_crop(cap,objects,words,caps,width,height)
                    if box is None and method.startswith('local_ocr') and image is not None and cap['selected']:
                        box=raster_region(image,cap,width,height,caps)
                        if box:crop_method='ocr_colour_region_requires_review'
                    cap.update(crop_bbox_pt=box,crop_method=crop_method,selection_requires_review=True)
                    if box:
                        cap['native_frames_pt']=native_frames(objects,box,width,height,words)
                        cap['figure_text_lines_pt']=[
                            {key:line[key] for key in ('text','x0','x1','top','bottom')}
                            for line in lines if line['x1']>box[0] and line['x0']<box[2]
                            and line['bottom']>box[1] and line['top']<box[3]]
                    if cap['selected'] and not box:
                        cap.update(selected=False,blocked=True,selection_reason='找到剖面图注，但无法可靠分离图件，保留待核对。')
                    if cap['selected'] and len(selected)>=max_figures:
                        cap.update(selected=False,blocked=True,selection_reason=f'超过本次{max_figures}幅自动图件上限，剩余候选需核对。',blocked_reason='figure_budget_exhausted')
                    candidates.append(cap)
                    if not cap['selected']:continue
                    if method=='pdf_text':
                        cap['axis_words_pt']=[
                            dict(text=w['text'][::-1] if w.get('vertical_order')==-1 else w['text'],
                                 x0=w['x0'],x1=w['x1'],top=w['top'],bottom=w['bottom'],
                                 vertical_order=w.get('vertical_order',0))
                            for w in words if w['x1']>box[0] and w['x0']<box[2]
                            and w['bottom']>box[1] and w['top']<box[3]]
                        cap['annotation_words_pt']=[
                            [word['x0'],word['top'],word['x1'],word['bottom']] for word in words
                            if any(c.isalnum() for c in word['text']) and word['x1']>box[0]
                            and word['x0']<box[2] and word['bottom']>box[1] and word['top']<box[3]]
                    if image is None:image=page.to_image(resolution=min(300,72*math.sqrt(14000000/(width*height))),antialias=True).original.convert('RGB')
                    page_name=f'pdf_page_{page_no:03d}.png'
                    if page_name not in public_files:image.save(out/page_name);public_files.append(page_name)
                    sx,sy=image.width/width,image.height/height
                    if method=='pdf_text':
                        cap['scale_bars_px']=native_bars(page,words,box,sx,sy)
                        if not rotation:
                            cap['word_strokes_px']=word_strokes(page,cap['annotation_words_pt'],sx,sy)
                    pixels=[max(0,int(math.floor(box[0]*sx))),max(0,int(math.floor(box[1]*sy))),min(image.width,int(math.ceil(box[2]*sx))),min(image.height,int(math.ceil(box[3]*sy)))]
                    number=len(selected)+1;name=f'pdf_figure_{number:03d}.png'
                    image.crop(pixels).save(out/name);public_files.append(name)
                    cap.update(image=name,page_image=page_name,crop_bbox_px=pixels,render_dpi=72*sx,render_scale=[sx,sy],
                               rendered_page_size=list(image.size))
                    selected.append(cap)
            except Exception as error:
                issue='page_search_failed: '+str(error)[:500]
                if pages and pages[-1]['page']==page_no:pages[-1]['warning']=issue
                else:pages.append({'page':page_no,'warning':issue})
            finally:
                page.close()
                progress(dict(stage='discovery',current=page_no-page_start+1,total=search_end-page_start+1,unit='页',
                              detail=f'已检索论文第 {page_no}/{page_count} 页；找到 {len(selected)} 幅剖面候选'))
    text_incomplete=any(p.get('warning') for p in pages)
    incomplete_reasons=[]
    if unsearched:incomplete_reasons.append('pages_outside_search_range')
    if search_end<requested_end:incomplete_reasons.append('page_budget_exhausted')
    if text_incomplete:incomplete_reasons.append('page_warnings')
    if any(c.get('blocked_reason')=='figure_budget_exhausted' for c in candidates):incomplete_reasons.append('figure_budget_exhausted')
    report={'schema':'pdf-profile-discovery-v1','pdf_name':pdf.name,'pdf_sha256':pdf_sha,'metadata':metadata,
            'page_count':page_count,'pages':pages,'candidates':candidates,'selected_figures':selected,
            'profile_information_candidates':information,'selected_count':len(selected),'blocked_count':sum(bool(c.get('blocked')) for c in candidates),
            'requested_page_range':[page_start,requested_end],'searched_page_range':[page_start,search_end],
            'searched_page_count':len(pages),'unsearched_page_ranges':unsearched,'page_search_limit':max_pages,
            'figure_search_limit':max_figures,'ocr_attempt_count':ocr_count,
            'search_incomplete':bool(incomplete_reasons),'search_incomplete_reasons':incomplete_reasons,'public_files':public_files,
            'policy':'仅自动提取有恢复证据的剖面。混合版面需先确认恢复面板，普通解释、层位拉平和位置图保留为核查线索。'}
    (out/'pdf_discovery.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    return report
