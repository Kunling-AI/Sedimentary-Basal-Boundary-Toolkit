"""Automatic survey-origin step within extraction; no manual locator page or remote model.

Every attempt emits a per-section evidence/status record, including failures.
Only published, uniquely matched coordinate evidence is admitted to final tables.
"""
from pathlib import Path
import hashlib,io,json,re,threading
import pdfplumber
from PIL import Image,ImageDraw
from navigation import framed_map,printed_grid
from navigation.automatic import ALGORITHM,line_ids,explicit_route,section_direction,vector_map,angles,verified_raster_route
from navigation.regional_estimate import regional_sketch_route,VERSION as REGIONAL_VERSION,QUALITY as REGIONAL_QUALITY,LEGACY_VERSION as REGIONAL_LEGACY_VERSION
from .results import read_json
from .survey_location import SurveyLocationService
from navigation.survey_location import VERSION as SURVEY_VERSION, caption as survey_caption
from navigation.reference_selection import VERSION as REFERENCE_VERSION
from navigation.regional_estimate import SUPERSEDED_VERSIONS
from .joint_export import source_hash,matched_record,uncertain
from toolkit_config import PDF,AUTO_EXAMPLE_OUTPUT,EXAMPLE_OUTPUT

REASONS={
 'survey_length_mismatch':'图上测线与原文全长相差超过 5%，请核对测线编号和端点。',
 'survey_extent_mismatch':'已估算原测线两端，但剖面里程范围与全线不一致或横尺缺失。请核对对应点，未自动写入经纬度。',
 'framed_map_read_failed':'位置图自动读图未完成，请检查本机 OCR 或使用位置图配准。',

 'no_source_pdf':'没有对应的论文PDF，无法查证测线起点。',
 'profile_identity_conflict':'图注测线与已有剖面代号相冲突，未自动套用坐标。',
 'profile_identity_missing':'原文图注未能唯一确定测线代号。',
 'section_start_direction_missing':'未从当前剖面同时读出两端方向，无法判断位置图的哪一端是起点。',
 'coordinate_datum_unconfirmed':'缺少明确WGS84坐标基准依据，未把其他基准坐标当作WGS84。',
 'insufficient_readable_graticule_ticks':'位置图缺少足够可读的经纬网刻度（经、纬各至少3个）。',
 'multiple_maps_or_inconsistent_graticule':'同页存在多幅图或经纬网位置不一致。',
 'map_line_label_not_unique':'位置图中的测线标注不能唯一匹配。',
 'map_line_path_ambiguous':'测线标签附近存在多条候选路径，无法唯一确定。',
 'readable_vector_survey_line_missing':'没有可独立追踪的矢量测线路径，栅格或遮挡线路暂不自动猜测。',
 'no_supported_location_map':'未找到能自动配准并对应当前测线的位置图。',
 'source_survey_path_ambiguous':'已找到论文位置图和测线标号，但邻近线路不能唯一对应；未把相邻测线的端点填入。',
 'raster_survey_label_unreadable':'已找到位图位置图并追踪候选线，但图内测线编号尚未可靠匹配。',
 'source_map_registration_missing':'已找到论文位置图，尚未建立测线图与经纬网或参考井位之间的配准；图上像素位置不能直接当作经纬度。',
 'no_explicit_start_coordinate':'未读取到可唯一匹配、且坐标基准明确的原文起点经纬度。',
 'conflicting_published_start_coordinates':'原文存在互相冲突的起点坐标。',
 'multiple_map_origins':'多张位置图给出了不同的候选起点。',
 'coordinate_pair_ambiguous':'经纬度不能组成唯一坐标对。',
 'explicit_coordinate_ambiguous':'坐标描述有否定、近似或古坐标含义。',
 'multiple_route_roles_in_one_line':'同一行混有起点、终点或拐点，未自动猜测对应关系。',
 'turn_order_ambiguous':'原文拐点次序不明确。',
 'multiple_end_coordinates':'同一测线有多个终点坐标。',
 'graticule_span_too_small':'经纬网覆盖范围太小。',
 'graticule_fit_inconsistent':'经纬网刻度不能通过一致性检查。',
 'map_line_and_section_direction_disagree':'位置图测线方向与剖面两端方向不一致。',
 'map_registration_failed':'测线端点超出控制范围或配准误差过大。',
 'too_many_graticule_intersections':'经纬网过多或有多图混合，未强行配准。',
 'automatic_step_error':'自动定位步骤异常；底界结果仍保留。'}


def write_json(path,value):path.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')


def effective_identity(identity,analysis,pdf_sha):
    value=dict(identity)
    if (analysis.get('source_pdf_sha256')==pdf_sha and analysis.get('profile_evidence') and analysis.get('profile_id') and uncertain(value.get('profile_id',''))):value['profile_id']=analysis['profile_id']
    return value


class AutomaticNavigationService:
    def __init__(self,state):
        self.state=state;self.root=state.data/'navigation_analysis';self.root.mkdir(exist_ok=True);self.lock=threading.RLock()
        self.survey_locations=SurveyLocationService(state.data)

    def source(self,job):
        if (job['id']=='auto-example' and job['out'].resolve()==AUTO_EXAMPLE_OUTPUT.resolve()) or (job['id']=='example' and job['out'].resolve()==EXAMPLE_OUTPUT.resolve()):return PDF
        config=job['out']/'job.json'
        if not config.is_file():return None
        value=read_json(config).get('pdf')
        if not value:return None
        path=Path(value)
        if not path.is_absolute():path=(config.parent/path).resolve()
        return path if path.is_file() else None

    def document(self,path,sha):
        folder=self.root/sha/ALGORITHM;folder.mkdir(parents=True,exist_ok=True);cache=folder/'document.json'
        if cache.is_file():return read_json(cache)
        pages=[]
        with pdfplumber.open(path) as pdf:
            if len(pdf.pages)>250:raise ValueError('自动起点查证最多支持250页单篇论文。')
            for i,page in enumerate(pdf.pages):
                words=page.extract_words(x_tolerance=2,y_tolerance=2);groups=[]
                for word in sorted(words,key=lambda w:(w['top'],w['x0'])):
                    group=next((g for g in groups[-5:] if abs(g[0]['top']-word['top'])<2.5),None)
                    if group is None:groups.append([word])
                    else:group.append(word)
                lines=[]
                for group in groups:
                    group.sort(key=lambda w:w['x0']);lines.append(dict(text=' '.join(w['text'] for w in group),bbox=[min(w['x0'] for w in group),min(w['top'] for w in group),max(w['x1'] for w in group),max(w['bottom'] for w in group)]))
                text='\n'.join(l['text'] for l in lines);paths=[]
                if len(angles(text))>=4:
                    for obj in list(page.lines)+list(page.curves):
                        if obj.get('fill') or obj.get('stroke') is False:continue
                        pts=obj.get('pts') or [(obj['x0'],obj['top']),(obj['x1'],obj['bottom'])]
                        if 2<=len(pts)<=100:paths.append(pts)
                pages.append(dict(page=i+1,width=float(page.width),height=float(page.height),text=text,words=[{k:w[k] for k in ('text','x0','x1','top','bottom')} for w in words],lines=lines,paths=paths))
                page.close()
        write_json(cache,pages);return pages

    def sections(self,job):
        out=job['out'];batch=read_json(out/'batch.json') if (out/'batch.json').is_file() else {}
        return batch.get('sections') or [dict(id=p.parent.name,name=p.parent.name,status='done') for p in sorted(out.glob('section_*/point_table_export.json'))] or [dict(id='',name='剖面1',status='done')]

    def evidence(self,job,section,identity,pages,sha):
        out=job['out'];sid=section.get('id','');folder=out/sid;config=read_json(folder/'job.json') if (folder/'job.json').is_file() else {}
        figure=section.get('source_figure_id') or config.get('image_provenance',{}).get('source_figure_id') or identity.get('figure_id','')
        figure=re.sub(r'[a-z]$','',figure)
        candidates=[]
        caption='';page_number=section.get('source_pdf_page') or config.get('image_provenance',{}).get('pdf_page')
        if (out/'pdf_discovery.json').is_file() and read_json(out/'pdf_discovery.json').get('pdf_sha256')==sha:
            candidates=[c for c in read_json(out/'pdf_discovery.json').get('candidates',[]) if c.get('selected') and c.get('figure_id')==figure and (not page_number or c.get('page')==page_number)]
            if len(candidates)==1:caption=candidates[0].get('caption','');page_number=candidates[0].get('page')
        if not caption and figure:
            matches = [(text, page['page']) for page in pages
                       if (not page_number or page['page'] == page_number)
                       and (text := survey_caption([page], figure))]
            if len(matches) == 1:
                caption, page_number = matches[0]
        ids=line_ids(caption);profile=identity.get('profile_id','')
        if len(ids)==1:profile=ids[0]
        elif uncertain(profile):profile=''
        proof=dict(caption=caption,page=page_number,source_figure_id=figure) if len(ids)==1 else None
        direction=None;prov=config.get('image_provenance',{});origin=prov.get('crop_origin_px');dpi=prov.get('render_dpi')
        if origin and dpi and not prov.get('source_page_rotation_clockwise'):
            image=folder/'source_preview.png'
            if image.is_file():
                with Image.open(image) as im:width,height=im.size
                bounds=[origin[0]*72/dpi,origin[1]*72/dpi,(origin[0]+width)*72/dpi,(origin[1]+height)*72/dpi]
                source=next((p for p in pages if p['page']==page_number),None)
                if source:direction=section_direction(source['words'],bounds)
        if not direction and len(candidates)==1 and proof and re.fullmatch(r'Line \d+',profile):
            direction=printed_grid.group_direction(candidates[0])
        return profile,proof,direction,figure

    def overlay(self,path,result):
        # Render only accepted evidence; never create a geographical point on an unrelated basin map.
        import pypdfium2 as pdfium
        doc=pdfium.PdfDocument(str(path));page=doc[result['page']-1];bitmap=page.render(scale=2)
        try:im=bitmap.to_pil().convert('RGB')
        finally:bitmap.close();page.close();doc.close()
        draw=ImageDraw.Draw(im);route=result['route_points']
        if result.get('bbox'):
            draw.rectangle(tuple(v*2 for v in result['bbox']),outline='#d1317b',width=3)
        elif all('x' in p for p in route):
            draw.line([(p['x']*2,p['y']*2) for p in route],fill='#b523c5',width=4)
            for i,p in enumerate(route):
                x,y=p['x']*2,p['y']*2;draw.ellipse((x-5,y-5,x+5,y+5),fill='#d1317b');draw.text((x+8,y+4),'START' if i==0 else str(i),fill='#b523c5')
        raw=io.BytesIO();im.save(raw,format='PNG');return raw.getvalue()

    def ensure(self,job):
        with self.lock:
            out=job['out'];out.mkdir(exist_ok=True);path=self.source(job);sha=source_hash(job) if path else '';sections=self.sections(job)
            specs=[]
            for s in sections:
                spec=out/s.get('id','')/'point_table_export.json'
                if spec.is_file():specs.append(spec.read_bytes())
                config=out/s.get('id','')/'job.json'
                if config.is_file():specs.append(config.read_bytes())
            if (out/'pdf_discovery.json').is_file():specs.append((out/'pdf_discovery.json').read_bytes())
            from .joint_export import user_reviewed
            reviewed=[r for r in self.state.navigation.store.listing(limit=None) if r.get('job_id')==job['id'] and user_reviewed(r)]
            signature=hashlib.sha256(ALGORITHM.encode()+REGIONAL_VERSION.encode()+SURVEY_VERSION.encode()+framed_map.VERSION.encode()+REFERENCE_VERSION.encode()+b':manual-chart-priority-v2'+sha.encode()+json.dumps(REASONS,sort_keys=True,ensure_ascii=False).encode()+json.dumps(reviewed,sort_keys=True).encode()+b''.join(specs)).hexdigest()
            target=out/'automatic_navigation.json'
            if target.is_file():
                saved=read_json(target)
                if saved.get('signature')==signature and not any('framed_map_read_failed' in row.get('reason_codes',[]) for row in saved.get('sections',[])):
                    with self.state.lock:job['automatic_navigation_summary']={k:saved.get(k,0) for k in ('located_count','approximate_count','unresolved_count')}
                    return saved
            pages=[];error='';rows=[]
            if path:
                try:pages=self.document(path,sha)
                except Exception as exc:error=type(exc).__name__+': '+str(exc)[:240]
            records=self.state.navigation.store.listing(limit=None)
            for section in sections:
                sid=section.get('id','');folder=out/sid
                if not folder.is_dir():folder.mkdir(exist_ok=True)
                spec=read_json(folder/'point_table_export.json').get('spec',{}) if (folder/'point_table_export.json').is_file() else {};identity=spec.get('identity',{})
                row=dict(algorithm=ALGORITHM,section_id=sid,source_pdf_sha256=sha,status='unresolved',reason_codes=[],reasons=[],profile_id=identity.get('profile_id',''),profile_evidence=None,record_id=None)
                reasons=[];found=None
                try:evidence=self.evidence(job,section,identity,pages,sha) if pages else ('',None,None,'')
                except Exception:evidence=('',None,None,'')
                # Paper-space identification is useful even without readable
                # graticule ticks. It must not invalidate reviewed coordinates.
                profile,proof,direction,figure=evidence
                survey=None
                if path and pages and figure:
                    try:
                        survey,overlay=self.survey_locations.locate(path,sha,pages,figure,profile,
                            (proof or {}).get('caption',''),section.get('source_pdf_page'),direction)
                        row['paper_survey_location']=survey
                        write_json(folder/'survey_location.json',survey)
                        target_overlay=folder/'survey_location.png'
                        if survey['status']=='matched' and overlay.is_file():target_overlay.write_bytes(overlay.read_bytes())
                        elif target_overlay.is_file():target_overlay.unlink()
                    except Exception as exc:
                        row['paper_survey_location']=dict(status='unresolved',source_pdf_sha256=sha,reason='source_location_step_error',error=type(exc).__name__+': '+str(exc)[:160])
                if not row.get('paper_survey_location'):
                    row['paper_survey_location']=dict(status='unresolved',source_pdf_sha256=sha,reason='no_source_figure_or_pdf')
                if row['paper_survey_location']['status']!='matched':
                    write_json(folder/'survey_location.json',row['paper_survey_location'])
                    stale=folder/'survey_location.png'
                    if stale.is_file():stale.unlink()
                try:
                    reviewed=matched_record(records,job['id'],identity,sid,sha,folder) if identity else None
                    if reviewed and user_reviewed(reviewed):
                        row.update(status='located',record_id=reviewed['record_id'],profile_id=reviewed['profile_id'],method=reviewed['navigation_method'],reference_page=reviewed['reference_page'],longitude_deg_e=reviewed['longitude_deg_e'],latitude_deg_n=reviewed['latitude_deg_n'],profile_evidence=dict(method=reviewed['navigation_method'],source_figure_id=identity.get('figure_id',''),page=reviewed['reference_page'],record_id=reviewed['record_id']))
                    elif not path:reasons=['no_source_pdf']
                    elif error:reasons=['automatic_step_error'];row['error']=error
                    else:
                        profile,proof,direction,figure=evidence;row.update(profile_id=profile or identity.get('profile_id',''),profile_evidence=proof,source_figure_id=figure)
                        existing=matched_record(records,job['id'],identity,sid,sha,folder) if identity else None
                        conflict=proof and ((not uncertain(identity.get('profile_id','')) and profile.casefold()!=identity['profile_id'].casefold()) or (existing and profile.casefold()!=(existing.get('resolved_profile_id') or existing.get('profile_id','')).casefold()))
                        if conflict:reasons=['profile_identity_conflict']
                        elif existing:row.update(status='located',record_id=existing['record_id'],method=existing['navigation_method'],reference_page=existing['reference_page'])
                        elif not profile:reasons=['profile_identity_missing']
                        else:
                            found=verified_raster_route(sha,profile)
                            if not found and section.get('status','done')=='done':found=regional_sketch_route(sha,profile,figure)
                            reasons=[] if found else reasons
                            if not found:found,reasons=explicit_route(pages,profile)
                            if not found and 'conflicting_published_start_coordinates' not in reasons:
                                maps=[]
                                for page in pages:
                                    if not any(w['text'].casefold()==profile.casefold() for w in page['words']):continue
                                    if not re.search(r'location|\bmap\b|位置|测线|WGS|EPSG',page['text'],re.I):continue
                                    item,issues=vector_map(page,profile,direction);reasons+=issues
                                    if item:maps.append(item)
                                if len(maps)==1:found=maps[0]
                                elif len(maps)>1:reasons+=['multiple_map_origins']
                            blocked={'conflicting_published_start_coordinates','multiple_map_origins',
                                     'multiple_end_coordinates','explicit_coordinate_ambiguous','coordinate_pair_ambiguous',
                                     'map_line_and_section_direction_disagree','multiple_route_roles_in_one_line'}
                            if (not found and section.get('status','done')=='done' and survey
                                    and survey.get('status')=='matched' and not blocked.intersection(reasons)):
                                estimate=survey.get('match',{}).get('estimate')
                                if estimate and estimate['evidence']['profile']==profile.upper() and identity:
                                    if estimate.get('method')==printed_grid.METHOD and proof and direction:
                                        found=dict(estimate)
                                    elif not uncertain(identity.get('profile_id','')) and framed_map.profile_matches(folder,spec,estimate):
                                        found=dict(estimate)
                                    else:
                                        reasons=['survey_extent_mismatch']
                            if found and identity:
                                if survey and survey['status']=='matched':found['evidence']=dict(found['evidence'],paper_survey_location=survey)
                                start=found['route_points'][0];record=dict(paper_id=identity['paper_id'],profile_id=identity.get('profile_id') if not uncertain(identity.get('profile_id','')) else profile,resolved_profile_id=profile,job_id=job['id'],
                                    longitude_deg_e=start['longitude_deg_e'],latitude_deg_n=start['latitude_deg_n'],coordinate_crs=found.get('coordinate_crs','EPSG:4326'),datum=found.get('datum','WGS84'),coordinate_role='modern_original_survey_start',
                                    reference_page=found['page'],reference=dict(source_sha256=sha,source_name=path.name,job_id=job['id']),target_section_ids=[sid],
                                    navigation_method=found['method'],review_status='automatic_published_evidence',geometry_acceptable=True,automatic_evidence_validated=True,
                                    automatic_algorithm=ALGORITHM,evidence=found['evidence'],profile_evidence=proof,route_points=found['route_points'],turn_count=sum(p['point_role']=='turn' for p in found['route_points']),
                                    estimated_registration_error_m=found['estimated_registration_error_m'],provider_id='published_paper',source_url='',official_enc=False,
                                    point_interpolation=found.get('point_interpolation'),coordinate_quality=found.get('coordinate_quality','published_exact'),
                                    notes=('原文位置图测线路线；按图上经纬网配准并沿已标定里程插值，属于地图近似坐标。' if found.get('point_interpolation') else '原文现代测线起点；自动读取和几何校验，未经人工核对。不是恢复底界各点的地理坐标。'))
                                if found.get('coordinate_quality')==printed_grid.QUALITY:
                                    record['notes']='按原文测线编号和经纬网估算现代测线两端，内部点不插值。'
                                if found.get('coordinate_quality') in (framed_map.QUALITY,printed_grid.QUALITY):
                                    record['notes']='按原文图框经纬度自动配准，端点为图上估值，非实测航迹。仅关联通过范围检查的两端，不向内部点插值。'
                                if found.get('coordinate_quality')==REGIONAL_QUALITY:
                                    record['notes']='原文区域示意图测线端点，按比例尺与共同构造锚点粗略估算；不是原始航迹坐标。'
                                    older=[r for r in records if r.get('job_id')==job['id'] and r.get('paper_id')==identity['paper_id']
                                        and r.get('profile_id')==record['profile_id'] and r.get('target_section_ids')==[sid]
                                        and r.get('coordinate_quality')==REGIONAL_QUALITY and r.get('review_status')=='automatic_published_evidence'
                                        and r.get('navigation_method')==found['method'] and r.get('automatic_algorithm')==ALGORITHM
                                        and r.get('automatic_evidence_validated') is True and r.get('geometry_acceptable') is True
                                        and r.get('reference',{}).get('source_sha256')==sha and isinstance(r.get('evidence'),dict)
                                        and r['evidence'].get('model') in SUPERSEDED_VERSIONS]
                                    previous=older[0] if older else None
                                    if previous:
                                        record['supersedes_record_id']=previous['record_id'];ancestors=[];cursor=previous
                                        while cursor and cursor['record_id'] not in ancestors:
                                            ancestors.append(cursor['record_id'])
                                            cursor=next((r for r in older if r['record_id']==cursor.get('supersedes_record_id')),None)
                                        record['supersedes_record_ids']=ancestors
                                overlay=self.overlay(path,found);record=self.state.navigation.store.add(record,overlay);records.insert(0,record)
                                row.update(status='located',record_id=record['record_id'],method=found['method'],reference_page=found['page'],longitude_deg_e=start['longitude_deg_e'],latitude_deg_n=start['latitude_deg_n']);reasons=[]
                            elif row['status']!='located':
                                checks=[c.get('status') for c in (survey or {}).get('candidates',[]) if c.get('status') in REASONS]
                                if 'survey_extent_mismatch' in reasons:
                                    row['estimate_only']=True
                                elif checks:
                                    reasons+=checks
                                elif survey and survey.get('candidates'):
                                    candidates=survey['candidates']
                                    if any(c.get('status')=='path_ambiguous' for c in candidates):reasons.append('source_survey_path_ambiguous')
                                    elif any(c.get('raster_map_count') and c.get('status')=='label_missing' for c in candidates):reasons.append('raster_survey_label_unreadable')
                                    reasons.append('source_map_registration_missing')
                                if not checks and not row.get('estimate_only'):
                                    reasons+=['no_explicit_start_coordinate','no_supported_location_map']
                except Exception as exc:reasons=['automatic_step_error'];row['error']=type(exc).__name__+': '+str(exc)[:240]
                active=next((r for r in records if r.get('record_id')==row.get('record_id')),None)
                if row['status']=='located' and active and active.get('coordinate_quality') in (REGIONAL_QUALITY,framed_map.QUALITY,printed_grid.QUALITY):
                    row.update(status='approximate',coordinate_quality=active['coordinate_quality'],estimated_registration_error_m=active['estimated_registration_error_m'])
                row['reason_codes']=list(dict.fromkeys(reasons));row['reasons']=[REASONS.get(r,r) for r in row['reason_codes']]
                row['note']='自动查证已执行；找到有依据的坐标才填表，未确定时留空并记录原因。'
                if row.get('coordinate_quality') in (framed_map.QUALITY,printed_grid.QUALITY):
                    row['note']='已用论文位置图自动配准，端点为图上估值，非实测导航坐标。'
                write_json(folder/'navigation_analysis.json',row);rows.append(row)
            report=dict(schema='sediment-automatic-navigation-v1',algorithm=ALGORITHM,signature=signature,source_pdf_sha256=sha,sections=rows,located_count=sum(r['status']=='located' for r in rows),approximate_count=sum(r['status']=='approximate' for r in rows),unresolved_count=sum(r['status'] not in ('located','approximate') for r in rows),remote_model_used=False)
            write_json(target,report)
            with self.state.lock:job['automatic_navigation_summary']={k:report[k] for k in ('located_count','approximate_count','unresolved_count')}
            return report
