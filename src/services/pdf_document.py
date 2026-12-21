"""PDF-only orchestration: discover figures, reuse panel tools, emit auditable results.

No external model call is needed. Source selection is deliberately heuristic;
unknown profile/horizon names remain uncertain. Core extraction stays unchanged.
"""
from pathlib import Path
import csv
import html
import json
import re
import zipfile
from PIL import Image,ImageDraw
from toolkit_config import ENGINE
from paper_import.discovery import discover
from paper_import.word_strokes import in_panel
from paper_import import bukhari_depth, selected_restorations
from paper_import.captions import align_frame,open_frame_panels
from paper_import.twt_figures import HSU_FIG4, hsu_panel_boxes, panel_calibrations
from .results import figure_tools,table_tools,read_json,package_result
from .extraction import execute
from .annotation_ink import panel_text_boxes
from .interpreted_basement import prepare as prepare_interpreted_basement, prepare_orange_z
from batch_import.export_layout import verified_stages, CUKUR_PERIODS
from engine.cukur_source import D0206_SHA, checked_panels
from engine.figure_scale import apply_figure_scales
from .panel_policy import enrich_calibration,describe,select_depth_sources,write_time_observations


def write_json(path,value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')


def known_labels(report,figure,boxes):
    tables=table_tools()
    if report['pdf_sha256'] not in tables.KNOWN_PDF_COPIES or figure['figure_id']!='Fig9' or figure['page']!=9 or len(boxes)!=6:
        return {}
    middle=(min(b[0] for b in boxes)+max(b[2] for b in boxes))/2
    left=sorted((i for i,b in enumerate(boxes) if (b[0]+b[2])/2<middle),key=lambda i:boxes[i][1])
    right=sorted((i for i,b in enumerate(boxes) if (b[0]+b[2])/2>=middle),key=lambda i:boxes[i][1])
    if len(left)!=3 or len(right)!=3:return {}
    # Verified source PDF Fig.9 has two columns: f/e/d and c/b/a. This adapter
    # never uses a new file fingerprint to bypass the native vector extractor.
    return dict(zip(left+right,'fedcba'))


def discovery_review(out,report):
    e=html.escape;items=[]
    for c in report['candidates']:
        image=(f'<a href="{c["page_image"]}" target="_blank"><img src="{c["image"]}" alt="自动裁出的图件"></a>' if c.get('image') else '')
        label='已选取' if c['selected'] else '待核对' if c.get('blocked') else '未自动处理'
        if c.get('page_rotation_clockwise'):label+=f' · 已顺时针转正{c["page_rotation_clockwise"]}°'
        folio=f' · 论文印刷第 {c["printed_page"]} 页' if c.get('printed_page') else ''
        items.append(f'<section><h2>PDF 第 {c["page"]} 页{folio} · {e(c["figure_id"])} · {label}</h2><p>{e(c["selection_reason"])}</p><p>{e(c["caption"])}</p>{image}</section>')
    warnings=[p for p in report['pages'] if p.get('warning')]
    page=('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>论文自动选图核对</title>'
          '<style>body{max-width:1100px;margin:28px auto;padding:0 20px;font:15px/1.8 system-ui;color:#173d42;background:#f3f7f7}section{background:white;padding:20px;margin:18px 0;border:1px solid #d7e3e5;border-radius:10px}img{max-width:100%;max-height:650px}a{color:#007d90}</style>'
          f'<h1>论文选图与裁图依据</h1><p>{e(report["pdf_name"])}，全文 {report["page_count"]} 页，本次检查 {report.get("searched_page_count",report["page_count"])} 页，找到 {len(report["candidates"])} 条图注，自动选择 {report["selected_count"]} 幅剖面候选。</p>'
          '<p>请核对图件分类、裁图和底界。<a href="batch_review.html">返回底界结果</a> · <a href="pdf_discovery.json">下载完整搜索记录</a></p>'
          +(f'<p>有 {len(warnings)} 页未完整检索或OCR未完成，请查看记录。</p>' if warnings else '')
          +(f'<p>尚未检索的页段：{e(str(report["unsearched_page_ranges"]))}；可使用页范围继续检索。</p>' if report.get('unsearched_page_ranges') else '')
          +(''.join(items) if items else '<section>未识别到可自动处理的图注。保留搜索记录；扫描文字、特殊布局或没有明确图号时需进一步核对。</section>')+'</html>')
    (out/'pdf_discovery_review.html').write_text(page,encoding='utf-8')


def batch_review(out,batch,report):
    e=html.escape;links=[]
    for s in batch['sections']:
        if s['status']=='done':
            preference=s.get('measurement_selection',{})
            note=(' · 同位置优先使用深度剖面 '+e(preference.get('preferred_section_id','')) if preference.get('preferred') is False else '')
            links.append(f'<li><a href="{s["id"]}/bottom_review.html" target="review">{e(s["name"])}</a> · {s["summary"]["valid_point_count"]} 点{note} · <a href="{s["id"]}/{s["summary"]["point_table"]["filename"]}" download>原始CSV</a></li>')
        else:links.append(f'<li>{e(s["name"])}：{e(s["reason"])}</li>')
    first=next((s['id']+'/bottom_review.html' for s in batch['sections'] if s['status']=='done'),'pdf_discovery_review.html')
    page=('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>仅PDF导入：底界核对</title>'
          '<style>body{margin:24px;font:15px/1.8 system-ui;color:#173d42;background:#f3f7f7}a{color:#007c92}iframe{width:100%;height:850px;border:1px solid #cbdde0;background:white}li{margin:8px 0}.notice{background:#fff6df;padding:14px;border-radius:8px}</style>'
          f'<h1>从论文自动找到 {report["selected_count"]} 幅图，生成 {batch["success_count"]} 条剖面候选</h1>'
          '<p class="notice">本次输入只有论文PDF，图片由程序从原文裁出。自动选图、拆分、刻度及底界仍需核对；不是已完整理解任意论文。无依据的层位、剖面代号或坐标保留不确定。</p>'
          '<p>有原文深度优先读取深度；只有时间时先保留TWT。提取完成并明确确认后才按层速度计算深度；同位置的时间对照原图保留供核查。</p>'
          '<p><a href="pdf_discovery_review.html" target="review">先核对原文选图与裁图</a> · <a href="point_tables.zip" download>下载每剖面标准CSV</a> · <a href="pdf_discovery.json" download>搜索与处理记录</a></p>'
          +('<p>存在未完成的检索、裁图或提取，请查看以下原因。</p>' if batch['document_incomplete'] else '')
          +'<ul>'+''.join(links)+'</ul>'+f'<iframe name="review" src="{first}" title="原图及底界核对"></iframe></html>')
    (out/'batch_review.html').write_text(page,encoding='utf-8')


def package_tables(out,sections):
    manifest=[]
    with zipfile.ZipFile(out/'point_tables.zip','w',zipfile.ZIP_DEFLATED) as archive:
        for s in sections:
            if s['status']!='done' or s.get('measurement_selection',{}).get('preferred') is False:continue
            spec=s['summary']['point_table'];relative=s['id']+'/'+spec['filename']
            archive.write(out/relative,relative)
            manifest.append(dict(spec,section_id=s['id'],archive_path=relative))
    write_json(out/'point_tables_manifest.json',manifest)


def plan_figure(figure,image,tools):
    checked=figure.get('selected_panels') or figure.get('cukur_panels')
    if checked:
        boxes=[panel['box'] for panel in checked]
        figure.update(panel_count=len(boxes),split_method=selected_restorations.METHOD)
        return boxes
    if figure.get('bukhari_panels'):
        boxes=[panel['box'] for panel in figure['bukhari_panels']]
        figure.update(panel_count=len(boxes),split_method=bukhari_depth.METHOD)
        return boxes
    hsu_interpretation=figure.get('time_figure')==HSU_FIG4
    if hsu_interpretation:
        boxes,split_method=hsu_panel_boxes(image.size),'verified_mcs808_1_interpretation_box'
    else:
        boxes,split_method=tools.detect_panels(image)
    if not hsu_interpretation and figure.get('native_frames_pt'):
        sx,sy=figure['render_scale'];ox,oy=figure['crop_bbox_px'][:2]
        boxes=[[round(b[0]*sx-ox),round(b[1]*sy-oy),round(b[2]*sx-ox),round(b[3]*sy-oy)] for b in figure['native_frames_pt']]
        split_method='source_pdf_stroked_rectangular_frames'
        raw_boxes=[list(b) for b in boxes];boxes=[align_frame(image,b) for b in boxes]
        figure['frame_raster_alignment']=[{'pdf_frame_px':original,'raster_stroke_frame_px':aligned} for original,aligned in zip(raw_boxes,boxes)]
    if not figure.get('native_frames_pt') and 'fallback' in split_method:
        open_boxes,open_method=open_frame_panels(image)
        if open_boxes:boxes,split_method=open_boxes,open_method
    figure['panel_count']=len(boxes);figure['split_method']=split_method
    if 'fallback' in split_method or 'requires_review' in split_method:figure['split_requires_review']=True
    return boxes


def printed_stages(figure,boxes):
    frames=figure.get('native_frames_pt',[])
    if figure.get('figure_kind')!='restored_section' or len(frames)!=len(boxes):return []
    stages=[]
    for x0,top,x1,bottom in frames:
        found=[]
        for line in figure.get('figure_text_lines_pt',[]):
            x=(line['x0']+line['x1'])/2;y=(line['top']+line['bottom'])/2
            if not x0<=x<=x1 or not top-16<=y<=bottom:continue
            for label in line['text'].splitlines():
                label=label.strip()
                if re.fullmatch(r'current pro(?:fi){1,2}le structure|present(?:[- ]day)?|现今',label,re.I):
                    found.append('Present')
                elif re.fullmatch(r'After [a-zA-Z0-9_-]+ deposition',label,re.I):
                    found.append(label)
        if len(found)!=1:return []
        stages.append(found[0])
    return stages if len(set(stages))==len(stages) else []


def two_stage_restoration(figure,boxes):
    if figure.get('figure_kind')!='restored_section' or len(boxes)!=2 or figure.get('split_requires_review'):
        return False
    if figure.get('selected_panels') or figure.get('cukur_panels') or figure.get('bukhari_panels'):
        return False
    return len(printed_stages(figure,boxes))==2


def run(pdf,directory,name,progress=lambda message:None,discovery_options=None):
    pdf=Path(pdf).resolve();directory=Path(directory);out=directory/'results';out.mkdir(parents=True,exist_ok=True)
    config={'name':name,'mode':'auto-pdf','pdf':str(pdf),'out':str(out.resolve())}
    write_json(directory/'job.json',config);write_json(out/'job.json',config)
    report=discover(pdf,out,ENGINE.with_name('ocr_words.ps1'),progress=progress,**(discovery_options or {}))
    tables=table_tools();tools=figure_tools();sections=[]
    paper_id='Yu2026' if report['pdf_sha256'] in tables.KNOWN_PDF_COPIES else 'paper_'+report['pdf_sha256'][:10]
    layouts=[];figure_total=len(report['selected_figures'])
    progress(dict(stage='preparing',current=0,total=figure_total,unit='幅图',detail='正在识别剖面面板与处理范围'))
    for fig_index,figure in enumerate(report['selected_figures'],1):
        progress(dict(stage='preparing',current=fig_index-1,total=figure_total,unit='幅图',detail=f'正在拆分第 {fig_index}/{figure_total} 幅图：{figure["figure_id"]}'))
        with Image.open(out/figure['image']) as original:
            with original.convert('RGB') as image:
                if report['pdf_sha256']==D0206_SHA:
                    figure_id=figure['figure_id']
                    axis=tools.known_depth_axis_spec(D0206_SHA,figure_id)
                    figure['cukur_panels']=checked_panels(figure_id,image.size,axis,CUKUR_PERIODS[figure_id])
                boxes=plan_figure(figure,image,tools)
                if two_stage_restoration(figure,boxes):
                    figure.update(selected=False,selection_reason='同组仅有两个阶段，跳过底界提取',skipped_two_stages=True)
                else:
                    layouts.append((figure,boxes))
        progress(dict(stage='preparing',current=fig_index,total=figure_total,unit='幅图',detail=f'已拆分 {fig_index}/{figure_total} 幅图'))
    report.update(selected_figures=[figure for figure,_ in layouts],selected_count=len(layouts))
    panel_total=sum(len(boxes) for _,boxes in layouts);completed_panels=0;failed_panels=0
    for fig_index,(figure,boxes) in enumerate(layouts,1):
        source_type='time_section' if figure['figure_kind']=='interpreted_time_section' else figure['figure_kind']
        image=Image.open(out/figure['image']).convert('RGB')
        bukhari_panels=figure.get('bukhari_panels')
        selected_panels=figure.get('selected_panels')
        calibrated_panels=selected_panels or figure.get('cukur_panels')
        hsu_interpretation=figure.get('time_figure')==HSU_FIG4
        if figure.get('time_figure'):
            try:
                time_panels=panel_calibrations(figure['time_figure'],image.size,boxes)
            except ValueError as error:
                start=len(sections)
                for panel_index,box in enumerate(boxes or [None],1):
                    sections.append({'id':f'section_{start+panel_index:02d}',
                                     'name':f'{figure["figure_id"]} · 面板{panel_index}' if box is not None else figure['figure_id'],
                                     'status':'failed','reason':str(error),'box_px':box,'source_pdf_page':figure['page'],
                                     'source_figure_id':figure['figure_id'],'source_figure_file':figure['image']})
                completed_panels+=len(boxes);failed_panels+=max(1,len(boxes))
                progress(dict(stage='extraction',current=completed_panels if boxes else None,total=panel_total if boxes else None,
                              unit='面板' if boxes else '待核图件',failed_count=failed_panels,indeterminate=not bool(boxes),
                              detail=f'{figure["figure_id"]} 的标定未通过，保留原图待核对' if boxes else
                                     f'{figure["figure_id"]} 未能确定面板及标定，保留图级失败记录待核对'))
                continue
        else:
            time_panels=None
        mapping=known_labels(report,figure,boxes);shared={}
        stage_labels=printed_stages(figure,boxes)
        depth_axis_hint=tools.known_depth_axis_spec(report['pdf_sha256'],figure['figure_id'])
        figure['depth_axis_hint']=depth_axis_hint
        figure['depth_axis_hint_source']='verified_pdf_fingerprint_and_figure' if depth_axis_hint else None
        stage_mapping=verified_stages(report['pdf_sha256'],figure['figure_id'],boxes)
        start=len(sections);panel_records=[];calibrations=[]
        for panel_index,box in enumerate(boxes,1):
            progress(dict(stage='extraction',current=completed_panels,total=panel_total,unit='面板',failed_count=failed_panels,
                          detail=f'正在读取 {figure["figure_id"]} 第 {panel_index}/{len(boxes)} 个面板的刻度'))
            ident=f'section_{start+panel_index:02d}';folder=out/ident;folder.mkdir()
            if calibrated_panels:
                calibration=selected_restorations.calibration(calibrated_panels[panel_index-1])
            elif bukhari_panels:
                calibration=bukhari_depth.calibration(bukhari_panels[panel_index-1])
            elif time_panels:
                evidence=time_panels[panel_index-1]
                calibration=(None,evidence['accepted_scale'],evidence)
                write_json(folder/f'calibration_{panel_index}.json',evidence)
            else:
                calibration=tools.infer_calibration(image,box,folder,panel_index,shared,depth_axis_hint)
            if not calibrated_panels:calibration=enrich_calibration(figure,box,calibration)
            panel_records.append((ident,folder,box));calibrations.append(calibration)
        if not (calibrated_panels or bukhari_panels or time_panels):
            calibrations=apply_figure_scales(calibrations,boxes,figure.get('scale_bars_px',[]))
        if not calibrated_panels and not bukhari_panels and not any(evidence.get('measurement_domain')=='time' for _,_,evidence in calibrations):
            calibrations,shared_depth=tools.apply_shared_figure_depth_axis(calibrations,boxes)
        for panel_index,((ident,folder,box),(depth,scale,evidence)) in enumerate(zip(panel_records,calibrations),1):
            write_json(folder/f'calibration_{panel_index}.json',evidence)
            label=mapping.get(panel_index-1);figure_id=figure['figure_id']
            title=f'{figure_id} · 第{figure["page"]}页 · 剖面{panel_index}'
            if hsu_interpretation:title=f'{figure_id} · MCS808-1 · 基底 Z'
            if bukhari_panels:
                panel=bukhari_panels[panel_index-1]
                title=f'{figure_id} · {panel["profile_id"]} · {panel["source_stage"]}'
            if selected_panels:
                panel=selected_panels[panel_index-1]
                title=' · '.join(filter(None,(figure_id,panel['profile_id'],panel['source_label'])))
            detail=f'正在提取 {figure["figure_id"]} 第 {panel_index}/{len(boxes)} 个面板；全文已处理 {completed_panels}/{panel_total}'
            progress(dict(stage='extraction',current=completed_panels,total=panel_total,unit='面板',detail=detail,failed_count=failed_panels))
            def heartbeat(event):
                progress(dict(stage='extraction',current=completed_panels,total=panel_total,unit='面板',failed_count=failed_panels,
                              detail=detail+f'；当前面板已运行 {int(event.get("operation_elapsed_seconds",0))} 秒',heartbeat=True))
            try:
                if depth and evidence.get('depth_unit_km_confirmed'):evidence['measurement_domain']='depth'
                crop=evidence.get('preview_box_figure_px') or [max(0,box[0]-3),max(0,box[1]-3),min(image.width,box[2]+4),min(image.height,box[3]+4)]
                input_path=folder/'input.png';panel_image=image.crop(crop);panel_image.save(input_path)
                if stage_labels and not label and not calibrated_panels and not bukhari_panels:
                    evidence=dict(evidence,stage_label_ocr=stage_labels[panel_index-1],stage_label_source='pdf_panel_text')
                policy=describe(figure,box,evidence)
                write_json(folder/'panel_policy.json',policy)
                figure.setdefault('panel_policies',[]).append(dict(section_id=ident,**policy))
                if policy.get('blocked_reason'):raise ValueError(policy['blocked_reason'])
                export={'paper_id':paper_id,'figure_id':figure_id,'source_type':source_type,
                        'horizon_type':'uncertain_boundary','metadata_evidence':{'status':'caption_and_page_located_geology_requires_review',
                        'pdf_page':figure['page'],'figure_caption':figure['caption'],'source_pdf_sha256':report['pdf_sha256']},
                        'notes':f"从原文第{figure['page']}页{figure['figure_id']}自动裁图；原图范围见pdf_discovery.json。figure_id保留整幅原文图号，内部面板仅由source_stage区分。面板内部序号不等于原文测线编号。"}
                verified=tables.verified_figure_metadata(report['pdf_sha256'],figure_id,figure.get('caption',''))
                if verified:export.update(verified)
                if label:
                    export.update(tables.verified_yu_metadata(label))
                    export['source_stage_evidence']={'value':export['source_stage'],'method':'verified_exact_pdf_panel_label'}
                    export['notes']+=' 阶段沿用已核对原PDF第9页两列布局：左列f/e/d，右列c/b/a；字母仅用于确定source_stage，不拼入figure_id，也不套用于陌生论文。'
                else:
                    export['source_stage']=tables.stage(evidence.get('stage_label_ocr',''))
                    if not export.get('profile_id'):
                        export['profile_note']='原文测线编号未交叉核实，暂记profile_uncertain；不把图号或断层编号冒充测线。'
                if panel_index-1 in stage_mapping:
                    decision=dict(stage_mapping[panel_index-1],original_label=evidence.get('stage_label_ocr',''))
                    export.update(source_stage=decision['value'],source_stage_evidence=decision)
                    export['notes']+=' 恢复时期依据精确PDF指纹、图号及完整六幅单列布局核实；不由基底年龄推定。'
                if hsu_interpretation:
                    export.update(paper_id='Hsu2021',profile_id='MCS808-1',source_type='time_section',source_stage='Present',
                                  horizon_type='modern_basement',horizon_name='Z',
                                  profile_note='测线代号 MCS808-1 来自原图 4 上方解释图。',
                                  horizon_note='原图 4 图例及地层序列标示 Z 为声学基底顶面。',
                                  notes='沿原图橙色 Z 界线取点，保留界线不可辨处。')
                elif time_panels:
                    export.update(paper_id='Zhu2019',source_type='time_section',source_stage='Present',
                                  horizon_type='modern_basement',horizon_name=evidence['horizon_name'],
                                  notes=f'原文第{figure["page"]}页{figure_id}的现今地震解释剖面。底界按图中灰色前裂陷基底上缘提取。')
                if bukhari_panels:
                    export.update(paper_id='Bukhari2022',profile_id=panel['profile_id'],source_stage=panel['source_stage'],
                                  horizon_type='stratigraphic_boundary',horizon_name=bukhari_depth.HORIZON,
                                  source_stage_evidence={'value':panel['source_stage'],'method':'verified_exact_pdf_panel_label'},
                                  horizon_note='原图深灰色图例合并古新统与基底岩，观测界线为合并单元顶界。',
                                  notes='第 63 页原图，横距按本面板 0–末端刻度校准，深度按 0 至 −12000 m 转为正向下的 km。界线不可辨处留缺口。')
                if selected_panels:
                    sha=report['pdf_sha256'];source_label=panel['source_label']
                    export.update(paper_id=selected_restorations.PAPER_IDS[sha],profile_id=panel['profile_id'],
                                  source_stage=tables.stage(source_label),profile_note='剖面代号取自原图或原文图注。',
                                  horizon_type='stratigraphic_boundary',horizon_name='Base of depicted sedimentary succession',
                                  horizon_note='沿剖面中可见的沉积地层填色下缘取点。',
                                  source_stage_evidence=dict(original_label=source_label,method='verified_exact_pdf_panel_label'),
                                  notes='坐标以本幅绘图区左上角为零，两个方向分别标定。')
                    if figure.get('printed_page'):export['metadata_evidence']['printed_page']=figure['printed_page']
                    if sha==selected_restorations.LIU:
                        export['notes']+=' 相邻模拟图的演化时间未用作恢复地质年代。'
                    if panel['y_unit']=='s':
                        export['notes']+=' 纵轴标秒，原图未明示单双程；纵向比例见标定记录。'
                if depth and evidence.get('depth_unit_km_confirmed'):
                    evidence['measurement_domain']='depth'
                    if export.get('source_type')=='time_section':export['source_type']='depth_section'
                elif evidence.get('measurement_domain')=='time':
                    export['source_type']='time_section'
                origin=[figure['crop_bbox_px'][0]+crop[0],figure['crop_bbox_px'][1]+crop[1]]
                job={'name':title,'mode':'auto-raster','pdf':str(pdf),'image':str(input_path.resolve()),'out':str(folder.resolve()),'step_px':1,
                     'roi_px':[box[0]-crop[0],box[1]-crop[1],box[2]-crop[0],box[3]-crop[1]],
                     'frame_px':[box[0]-crop[0],box[1]-crop[1],box[2]-crop[0],box[3]-crop[1]],
                     'export_metadata':export,'automatic_calibration':evidence,'panel_policy':policy,'restoration_stage':evidence.get('stage_label_ocr',''),
                     'image_provenance':{'source_kind':'automatic_pdf_figure_and_panel','source_name':figure['image'],
                        'pdf_page':figure['page'],'source_figure_id':figure['figure_id'],'render_dpi':figure['render_dpi'],
                        'crop_origin_px':origin,'figure_crop_origin_px':figure['crop_bbox_px'][:2],'panel_crop_in_figure_px':crop,
                        'source_pdf_sha256':report['pdf_sha256'],
                        'source_page_rotation_clockwise':figure.get('page_rotation_clockwise',0),
                        'source_rendered_page_size_px':figure['rendered_page_size'],
                        'coordinate_space':'oriented_rendered_pdf_page'},'coordinate_units':'pixel'}
                job['annotation_boxes_px']=panel_text_boxes(figure,origin,job['frame_px'])
                strokes=in_panel(figure,origin,job['frame_px'])
                if strokes:
                    job['word_strokes_px']=strokes
                if selected_panels:
                    job.update(selected_restorations.prepare_contact(panel_image,job['frame_px'],folder,report['pdf_sha256']))
                elif bukhari_panels:
                    job.update(bukhari_depth.prepare_contact(panel_image,job['frame_px'],folder))
                elif time_panels:
                    exclusions = [[x-crop[0], y-crop[1], r-crop[0], b-crop[1]]
                                  for x, y, r, b in evidence['excluded_contact_boxes_figure_px']]
                    prepare_contact=prepare_orange_z if hsu_interpretation else prepare_interpreted_basement
                    job.update(prepare_contact(panel_image,job['frame_px'],folder,exclusions))
                slope=tables.distance_scale(scale)
                if depth and slope is not None:
                    job['coordinate_units']='km'
                    job['calibration']={'x_origin_px':job['frame_px'][0],'depth_ticks':[[y-crop[1],v] for y,v in depth],
                        'scale_bar_px':[x-crop[0] for x in scale['scale_bar_px']],
                        'scale_bar_km':slope*(scale['scale_bar_px'][1]-scale['scale_bar_px'][0]),
                        'depth_reference':f"Figure depth axis ({evidence.get('depth_axis_source_unit') or 'km'} converted to km); automatic calibration requires review"}
                path=folder/'job.json';write_json(path,job)
                execute(path,job,folder,package_outputs=False,progress=heartbeat)
                write_time_observations(folder,job)
                meta=read_json(folder/'run_metadata.json')
                sections.append({'id':ident,'name':title,'status':'done','summary':meta,'box_px':box,'crop_px':crop,
                    'source_pdf_page':figure['page'],'printed_page':figure.get('printed_page'),'source_figure_id':figure['figure_id'],'source_figure_file':figure['image'],'panel_policy':policy})
            except Exception as error:
                failed_panels+=1
                sections.append({'id':ident,'name':title,'status':'failed','reason':str(error),
                    'source_pdf_page':figure['page'],'source_figure_id':figure['figure_id']})
            finally:
                completed_panels+=1
                progress(dict(stage='extraction',current=completed_panels,total=panel_total,unit='面板',failed_count=failed_panels,
                              detail=f'已处理 {completed_panels}/{panel_total} 个面板；{failed_panels} 个未成功，保留核查记录'))
    progress(dict(stage='packaging',current=0,total=3,unit='步骤',detail='正在保存选图、面板和点表索引'))
    for c in report['candidates']:
        if c.get('blocked'):sections.append({'id':f'section_{len(sections)+1:02d}','name':c['figure_id']+' · 裁图待核对','status':'failed','reason':c['selection_reason']})
    measurement_selection=select_depth_sources(out,sections)
    write_json(out/'measurement_selection.json',measurement_selection)
    batch={'mode':'auto-pdf','algorithm':'all-intersections-validated-nearest-v3','split_method':'pdf_caption_graphics_discovery',
           'section_count':len(sections),'success_count':sum(s['status']=='done' for s in sections),'sections':sections,
           'figure_count':report['selected_count'],'document_incomplete':report['search_incomplete'] or bool(report['blocked_count']) or any(s['status']!='done' for s in sections),
           'measurement_selection':measurement_selection,'preferred_section_count':sum(item['preferred'] for item in measurement_selection),
           'review_status':'automatic_candidates_require_review','geographic_start':{'longitude':None,'latitude':None}}
    if not batch['success_count']:
        if not report['selected_count'] and not report['blocked_count']:
            batch['failure_reason']='未找到可自动处理的恢复剖面。请核对论文选图记录。'
        elif sections:
            batch['failure_reason']='已找到候选图，但未生成有效底界：'+next((s.get('reason','') for s in sections if s['status']!='done'),'请查看选图与拆分记录。')
        else:batch['failure_reason']='找到图件但没有拆出可处理的剖面；请核对原图范围。'
    else:batch['failure_reason']=''
    write_json(out/'pdf_discovery.json',report);write_json(out/'batch.json',batch)
    write_json(out/'paper_context.json',{'source_pdf_sha256':report['pdf_sha256'],'metadata':report['metadata'],'profile_information_candidates':report.get('profile_information_candidates',[]),
              'figure_captions':[dict(figure_id=c['figure_id'],page=c['page'],caption=c['caption'],selected=c['selected']) for c in report['candidates']]})
    package_tables(out,sections)
    progress(dict(stage='packaging',current=1,total=3,unit='步骤',detail='标准点表已打包，正在整理原图核对页'))
    discovery_review(out,report);batch_review(out,batch,report)
    write_json(out/'run_metadata.json',{'mode':'auto-pdf','section_count':batch['section_count'],'success_count':batch['success_count'],'figure_count':batch['figure_count']})
    with (out/'batch_summary.csv').open('w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.writer(stream);writer.writerow(['section_id','pdf_page','figure_id','status','points','reason'])
        for s in sections:writer.writerow([s['id'],s.get('source_pdf_page'),s.get('source_figure_id'),s['status'],s.get('summary',{}).get('valid_point_count',''),s.get('reason','')])
    progress(dict(stage='packaging',current=2,total=3,unit='步骤',detail='正在压缩原文选图、标准点表和核对记录'))
    package_result(out)
    progress(dict(stage='packaging',current=3,total=3,unit='步骤',detail='结果包已生成'))
    return batch
