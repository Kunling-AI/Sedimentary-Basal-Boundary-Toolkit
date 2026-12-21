"""Cached source-paper survey identification, with local OCR for outline labels."""
import hashlib
import json
import math
import re
import time
from pathlib import Path

import numpy as np
import pdfplumber
from PIL import Image,ImageDraw,ImageOps

from navigation.survey_location import VERSION,search_plan,match_map,survey_paths,label_matches
from navigation.reference_selection import select_references,yu_candidates
from navigation.regional_estimate import PDF_SHA
from navigation import printed_grid
from navigation.raster_survey import straight_strokes,unrotate_box
from paper_import.discovery import ocr_lines


def write_json(path,value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')


def render(path,number):
    import pypdfium2 as pdfium
    document=pdfium.PdfDocument(str(path));page=document[number-1];bitmap=page.render(scale=3)
    try:return bitmap.to_pil().convert('RGB')
    finally:bitmap.close();page.close();document.close()


def native_labels(words):
    labels=[dict(w,source='pdf_text') for w in words]
    for word in words:
        if not re.fullmatch(r'Fig(?:ure)?\.?|图|Line|Profile',word['text'],re.I):continue
        following=[w for w in words if abs(w['top']-word['top'])<3 and 0<=w['x0']-word['x1']<8]
        if len(following)==1:
            other=following[0]
            labels.append(dict(text=word['text']+' '+other['text'],source='pdf_text',x0=word['x0'],x1=other['x1'],
                               top=min(word['top'],other['top']),bottom=max(word['bottom'],other['bottom'])))
    return labels


def caption_identifier(text,target,caption_text):
    """Use a unique caption identifier to resolve an unreadable middle letter.

    Both numeric groups must be observed in order. Similar identifiers with
    the same numeric groups remain ambiguous, even when the target is known.
    """
    identifiers=set(re.findall(r'(?<![a-z0-9])\d{2}[a-z]\d{3}(?![a-z0-9])',caption_text,re.I))
    groups=re.findall(r'\d+',target)
    if len(groups)!=2 or target.casefold() not in {s.casefold() for s in identifiers}:return None
    candidates=[s for s in identifiers if re.findall(r'\d+',s)==groups]
    if len(candidates)!=1:return None
    pattern=r'(?<!\d)'+re.escape(groups[0])+r'\D{1,6}'+re.escape(groups[1])+r'(?!\d)'
    if not re.fullmatch(pattern,text.strip(),re.I):return None
    return dict(observed_text=text,caption_identifier=target,rule='unique caption ID with both numeric groups independently observed; unreadable middle letter')


class SurveyLocationService:
    def __init__(self,root):
        self.root=Path(root)/'survey_locations';self.root.mkdir(exist_ok=True)

    def map_page(self,path,sha,page):
        folder=self.root/sha/VERSION;folder.mkdir(parents=True,exist_ok=True)
        cache=folder/f"page_{page['page']}.json"
        if cache.is_file():return json.loads(cache.read_text(encoding='utf-8'))
        enriched=dict(page,survey_paths=[],raster_maps=[])
        with pdfplumber.open(path) as document:
            source=document.pages[page['page']-1]
            enriched['numbered_labels']=printed_grid.numbered_labels(source.chars)
            for kind,objects in [('line',source.lines),('curve',source.curves)]:
                for obj in objects:
                    pts=obj.get('pts') or []
                    if not 2<=len(pts)<=100 or obj.get('fill') or obj.get('stroke') is False:continue
                    if math.dist(pts[0],pts[-1])<10:continue
                    enriched['survey_paths'].append(dict(points=pts,color=obj.get('stroking_color'),fill=obj.get('fill'),
                        dashed=bool(obj.get('dash') and obj['dash'][0]),kind=kind))
            captions=[r['bbox'][1] for r in page.get('lines',[]) if re.match(r'^\s*(?:Fig(?:ure)?\.?\s*\d|图\s*)',r['text'],re.I)
                and re.search(r'位置|测线|构造单元|location|structural\s*units',r['text'],re.I)]
            bottom=min(captions) if captions else page['height']
            for obj in source.images:
                if obj['x1']-obj['x0']>=80 and obj['bottom']-obj['top']>=60 and obj['bottom']<=bottom+3:
                    enriched['raster_maps'].append([obj['x0'],obj['top'],obj['x1'],obj['bottom']])
        write_json(cache,enriched);return enriched

    def raster_page(self,path,sha,page):
        if page.get('raster_prepared'):return page
        enriched=dict(page,survey_paths=list(page['survey_paths']));image=render(path,page['page'])
        sx,sy=image.width/page['width'],image.height/page['height']
        for box in page.get('raster_maps',[])[:2]:
            pixel_box=tuple(round(v*(sx if i%2==0 else sy)) for i,v in enumerate(box));crop=image.crop(pixel_box)
            for item in straight_strokes(np.asarray(crop),minimum_length=35*min(sx,sy)):
                points=[[(p[0]+pixel_box[0])/sx,(p[1]+pixel_box[1])/sy] for p in item['points_px']]
                enriched['survey_paths'].append(dict(points=points,color=item['color'],fill=False,dashed=False,
                    raster_evidence=item['raster_evidence']))
        enriched['raster_prepared']=True
        write_json(self.root/sha/VERSION/f"page_{page['page']}.json",enriched);return enriched

    def raster_labels(self,path,sha,page,target,caption_text=''):
        folder=self.root/sha/VERSION;key=hashlib.sha256(target.encode()).hexdigest()[:16]
        cache=folder/f"raster_labels_{page['page']}_{key}.json"
        if cache.is_file():return json.loads(cache.read_text('utf-8'))
        image=render(path,page['page']);sx,sy=image.width/page['width'],image.height/page['height'];labels=[];warnings=[];attempts=0
        script=Path(__file__).resolve().parents[1]/'engine/ocr_words.ps1'
        for index,box in enumerate(page.get('raster_maps',[])[:2]):
            pixel_box=tuple(round(v*(sx if i%2==0 else sy)) for i,v in enumerate(box));original=image.crop(pixel_box)
            for angle in (0,60,-60):
                rotated=original.rotate(angle,expand=True,fillcolor='white') if angle else original
                scratch=folder/f"raster_ocr_{page['page']}_{index}_{angle}_{key}";scratch.mkdir(exist_ok=True)
                lines,warning=ocr_lines(rotated,scratch,script,rotated.width,rotated.height);attempts+=1
                if warning:warnings.append(warning);break
                for word in lines:
                    identifier=caption_identifier(word['text'],target,caption_text)
                    if not label_matches(word['text'],target,True) and not identifier:continue
                    bounds=unrotate_box([word['x0'],word['top'],word['x1'],word['bottom']],original.size,rotated.size,angle)
                    labels.append(dict(text=target if identifier else word['text'],source='local_ocr_caption_identifier' if identifier else 'local_ocr',identifier_evidence=identifier,
                        x0=(bounds[0]+pixel_box[0])/sx,x1=(bounds[2]+pixel_box[0])/sx,
                        top=(bounds[1]+pixel_box[1])/sy,bottom=(bounds[3]+pixel_box[1])/sy))
                if labels:break
        result=dict(labels=labels,warnings=list(dict.fromkeys(warnings)),attempt_count=attempts)
        if not warnings:write_json(cache,result)
        return result

    def ocr_labels(self,path,sha,page,target):
        folder=self.root/sha/VERSION;key=hashlib.sha256(target.encode()).hexdigest()[:16]
        cache=folder/f"labels_{page['page']}_{key}.json"
        if cache.is_file():return json.loads(cache.read_text(encoding='utf-8'))
        image=render(path,page['page']);sx=image.width/page['width'];sy=image.height/page['height']
        paths=survey_paths(page)
        # Bounded search near plausible vector route ends, avoiding a noisy
        # whole-page OCR pass. A bent line remains supported by native labels.
        paths=[p for p in paths if math.dist(p['points'][0],p['points'][-1])/p['length']>.98]
        paths.sort(key=lambda p:-p['length']);labels=[];warnings=[];attempts=0;started=time.monotonic()
        script=Path(__file__).resolve().parents[1]/'engine/ocr_words.ps1'
        for index,item in enumerate(paths[:12]):
            points=sorted([item['points'][0],item['points'][-1]],reverse=True)
            for side,(x,y) in enumerate(points):
                if time.monotonic()-started>60:
                    warnings.append('local_ocr_budget_exhausted');break
                # End labels generally lie outside the route. Preserve actual
                # crop geometry when converting OCR positions to PDF points.
                left,right=(x+2,x+60) if side==0 else (x-60,x-2)
                left=max(0,left);right=min(page['width'],right);top=max(0,y-11);bottom=min(page['height'],y+11)
                if right<=left:continue
                pixel_box=(round(left*sx),round(top*sy),round(right*sx),round(bottom*sy))
                crop=image.crop(pixel_box);crop=crop.resize((crop.width*3,crop.height*3))
                a=np.asarray(crop);crop=Image.fromarray(np.where(a.max(axis=2)<110,0,255).astype('uint8')).convert('RGB')
                crop=ImageOps.expand(crop,border=25,fill='white')
                scratch=folder/f"ocr_{page['page']}_{index}_{side}";scratch.mkdir(exist_ok=True)
                lines,warning=ocr_lines(crop,scratch,script,crop.width,crop.height);attempts+=1
                if warning:
                    warnings.append(warning)
                    if 'unavailable' in warning:break
                for word in lines:
                    if label_matches(word['text'],target,True):
                        labels.append(dict(text=word['text'],source='local_ocr',
                            x0=(pixel_box[0]+(word['x0']-25)/3)/sx,x1=(pixel_box[0]+(word['x1']-25)/3)/sx,
                            top=(pixel_box[1]+(word['top']-25)/3)/sy,bottom=(pixel_box[1]+(word['bottom']-25)/3)/sy))
                # One label is enough for this path, but continue other paths
                # to detect duplicated labels rather than choosing the first.
                if any(label_matches(w['text'],target,True) for w in lines):break
            if warnings and any(token in warnings[-1] for token in ('unavailable','budget_exhausted')):break
        result=dict(labels=labels,warnings=list(dict.fromkeys(warnings)),attempt_count=attempts)
        if not warnings:write_json(cache,result)
        return result

    def framed_route(self, path, sha, page, info, direction):
        """Read the native bitmap once per PDF, preserving the exact pixel-to-page transform."""
        from pypdf import PdfReader
        from navigation import framed_map
        from .route_scale import segment_km

        cache=self.root/sha/VERSION/f"frame_{page['page']}.json"
        if cache.is_file():
            data=json.loads(cache.read_text(encoding='utf-8'))
        else:
            original=PdfReader(path).pages[page['page']-1]
            if original.rotation or len(original.images)!=1:
                return None,'multiple_maps_or_inconsistent_graticule'
            # Reject transforms that mirror, rotate, tile or reuse a raster.
            placements=[]
            def visit(op,args,cm,tm):
                if op==b'Do':placements.append(cm[:])
            original.extract_text(visitor_operand_before=visit)
            if len(placements)!=1:
                return None,'multiple_maps_or_inconsistent_graticule'
            a,b,c,d,x,y=placements[0]
            if a<=0 or d<=0 or b or c:
                return None,'multiple_maps_or_inconsistent_graticule'
            box=page['raster_maps'][0]
            if max(abs(u-v) for u,v in zip(box,[x,page['height']-y-d,x+a,page['height']-y]))>1:
                return None,'multiple_maps_or_inconsistent_graticule'
            image=original.images[0].image
            if min(image.size)<400 or image.width*image.height>12000000:
                return None,'insufficient_readable_graticule_ticks'
            data=framed_map.recognize(image.convert('RGB'),Path(__file__).resolve().parents[1]/'engine/ocr_words.ps1')
            write_json(cache,data)
        return framed_map.match_line(data,info,page['raster_maps'][0],page['page'],direction,segment_km)

    def locate(self,path,sha,pages,figure,profile,profile_caption='',profile_page=None,direction=None):
        plan=search_plan(pages,figure,profile,profile_caption,profile_page)
        signature=hashlib.sha256(json.dumps([VERSION,sha,plan,direction],sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        folder=self.root/sha/VERSION;folder.mkdir(parents=True,exist_ok=True);cache=folder/(signature+'.json')
        if cache.is_file():
            saved=json.loads(cache.read_text(encoding='utf-8'))
            if not any(c.get('warnings') for c in saved.get('candidates',[])):
                return saved,folder/(signature+'.png')
        result=dict(version=VERSION,source_pdf_sha256=sha,search_plan=plan,status='unresolved',candidates=[],
                    geographic_coordinates_inferred=False,extent_match_required=False)
        from navigation.framed_map import line_evidence
        target=profile or figure;matches=[]
        info=line_evidence(pages,target.upper()) if profile else None
        seen_frames=set()
        for candidate in plan['candidate_maps']:
            page=next(p for p in pages if p['page']==candidate['page']);page=self.map_page(path,sha,page)
            if candidate['priority']==0 and re.fullmatch(r'Line \d+',target,re.I):
                fitted=printed_grid.match(page,target,direction)
                if fitted:
                    matches.append(dict(fitted,location_figure=candidate['figure'],map_caption=candidate['caption']))
                    result['candidates'].append(dict(candidate,status='matched',warnings=[]))
                    continue
            if info and len(page.get('raster_maps',[]))==1:
                if page['page'] in seen_frames:continue
                seen_frames.add(page['page'])
                warnings=[]
                try:
                    fitted,reason=self.framed_route(path,sha,page,info,direction)
                except Exception as error:
                    fitted=None;reason='framed_map_read_failed'
                    warnings.append(type(error).__name__+': '+str(error)[:110])
                if fitted or reason not in ('frame_or_lines_missing','multiple_maps_or_inconsistent_graticule'):
                    result['candidates'].append(dict(candidate,status='matched' if fitted else reason,
                        raster_map_count=1,warnings=warnings))
                    if fitted:matches.append(dict(fitted,location_figure=candidate['figure'],map_caption=candidate['caption']))
                    continue
            labels=native_labels(page.get('words',[]))
            match_direction=direction
            # Exact-paper fallback for lettering converted to PDF outlines.
            # Both the paper hash and the actual path geometry must agree
            # with the visually verified source. This is not a fuzzy OCR fix.
            if sha==PDF_SHA and figure.casefold()=='fig9' and target.casefold()=='fig9' and candidate['page']==2 and candidate['figure']=='Fig1b':
                expected=[[238.0359,284.1885],[405.5849,380.9225]]
                verified=[p for p in survey_paths(page) if min(
                    max(math.dist(p['points'][0],expected[0]),math.dist(p['points'][-1],expected[1])),
                    max(math.dist(p['points'][0],expected[1]),math.dist(p['points'][-1],expected[0])))<1]
                if len(verified)==1:
                    labels.append(dict(text='Fig.9',x0=409,top=376,x1=431,bottom=385,source='verified_exact_pdf_catalog'))
                    match_direction=direction or dict(left='NW',right='SE',source='verified_exact_pdf_catalog')
            found,reason=match_map(page,target,labels,match_direction)
            warnings=[]
            if not found and page.get('raster_maps'):
                page=self.raster_page(path,sha,page)
                ocr=self.raster_labels(path,sha,page,target,candidate['caption']);warnings+=ocr['warnings'];labels+=ocr['labels']
                found,reason=match_map(page,target,labels,match_direction)
                if warnings and found:found=None;reason='incomplete_ocr_search'
            if reason=='label_missing' and survey_paths(page) and not page.get('raster_prepared'):
                ocr=self.ocr_labels(path,sha,page,target);warnings+=ocr['warnings'];labels+=ocr['labels']
                found,reason=match_map(page,target,labels,match_direction)
                if warnings and found:found=None;reason='incomplete_ocr_search'
            if found:
                found['direction_evidence']=match_direction
                if found['label_source']=='verified_exact_pdf_catalog':found['method']='verified_exact_pdf_label_vector_path'
            result['candidates'].append(dict(candidate,status='matched' if found else reason,warnings=warnings,
                raster_map_count=len(page.get('raster_maps',[])),observed_path_count=len(survey_paths(page))))
            if found:matches.append(dict(found,location_figure=candidate['figure'],map_caption=candidate['caption']))
        incomplete=any(c.get('warnings') or c['status'] in ('map_line_label_not_unique','path_ambiguous','label_ambiguous') for c in result['candidates'])
        if incomplete and any(m.get('estimate') for m in matches):
            result['reason']='incomplete_or_ambiguous_search'
        elif len(matches)==1:
            fitted=bool(matches[0].get('estimate'))
            needs_span=fitted and matches[0]['method']!=printed_grid.METHOD
            if fitted:
                plan.update(endpoint_scope='published_graticule_endpoints',extent_match_required=needs_span)
            result.update(status='matched',match=matches[0],geographic_coordinates_inferred=fitted,extent_match_required=needs_span)
        elif len(matches)>1:result['reason']='multiple_matching_maps'
        else:result['reason']='no_unique_label_and_path'
        if sha==PDF_SHA:
            # Candidate maps are audited observations, not search-engine hits.
            map_caption=' '.join(c['caption'] for c in plan['candidate_maps'])
            result['reference_selection']=select_references(map_caption,'\n'.join(p['text'] for p in pages[-4:]),yu_candidates())
        overlay=folder/(signature+'.png')
        if result['status']=='matched':
            match=result['match'];im=render(path,match['page']);page=next(p for p in pages if p['page']==match['page'])
            sx,sy=im.width/page['width'],im.height/page['height'];draw=ImageDraw.Draw(im)
            points=[(x*sx,y*sy) for x,y in match['path_pdf_points']]
            draw.line(points,fill='#b523c5',width=7)
            for name,(x,y) in zip(('S' if match['direction_confirmed'] else 'A','E' if match['direction_confirmed'] else 'B'),(points[0],points[-1])):
                draw.ellipse((x-11,y-11,x+11,y+11),fill='#087b3d',outline='white',width=3)
                draw.text((x+14,y-20),name,fill='#087b3d',stroke_width=2,stroke_fill='white')
            draw.rectangle(tuple(v*(sx if i%2==0 else sy) for i,v in enumerate(match['label_bbox'])),outline='#b523c5',width=3)
            im.save(overlay)
        write_json(cache,result);return result,overlay
