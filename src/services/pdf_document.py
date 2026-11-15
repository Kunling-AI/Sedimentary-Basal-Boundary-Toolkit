"""PDF-only orchestration: discover figures, reuse panel tools, emit auditable results.

No external model call is needed. Source selection is deliberately heuristic;
unknown profile/horizon names remain uncertain. Core extraction stays unchanged.
"""
from pathlib import Path
import csv
import html
import json
import zipfile
from PIL import Image,ImageDraw
from toolkit_config import ENGINE
from paper_import.discovery import discover
from paper_import.captions import align_frame,open_frame_panels
from .results import figure_tools,table_tools,read_json,package_result
from .extraction import execute
from batch_import.export_layout import verified_stages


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
        items.append(f'<section><h2>第 {c["page"]} 页 · {e(c["figure_id"])} · {label}</h2><p>{e(c["selection_reason"])}</p><p>{e(c["caption"])}</p>{image}</section>')
    warnings=[p for p in report['pages'] if p.get('warning')]
    page=('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>论文自动选图核对</title>'
          '<style>body{max-width:1100px;margin:28px auto;padding:0 20px;font:15px/1.8 system-ui;color:#173d42;background:#f3f7f7}section{background:white;padding:20px;margin:18px 0;border:1px solid #d7e3e5;border-radius:10px}img{max-width:100%;max-height:650px}a{color:#007d90}</style>'
          f'<h1>论文选图与裁图依据</h1><p>{e(report["pdf_name"])}；检查 {report["page_count"]} 页，找到 {len(report["candidates"])} 条图注，自动选择 {report["selected_count"]} 幅恢复剖面候选。</p>'
          '<p>图注分类、裁图和底界均需核对；未找到不代表论文一定没有恢复剖面。<a href="batch_review.html">返回底界结果</a> · <a href="pdf_discovery.json">下载完整搜索记录</a></p>'
          +(f'<p>有 {len(warnings)} 页未完整检索或OCR未完成，请查看记录。</p>' if warnings else '')
          +(''.join(items) if items else '<section>未识别到可自动处理的图注。保留搜索记录；扫描文字、特殊布局或没有明确图号时需进一步核对。</section>')+'</html>')
    (out/'pdf_discovery_review.html').write_text(page,encoding='utf-8')


def batch_review(out,batch,report):
    e=html.escape;links=[]
    for s in batch['sections']:
        if s['status']=='done':
            links.append(f'<li><a href="{s["id"]}/bottom_review.html" target="review">{e(s["name"])}</a> · {s["summary"]["valid_point_count"]} 点 · <a href="{s["id"]}/{s["summary"]["point_table"]["filename"]}" download>标准CSV</a></li>')
        else:links.append(f'<li>{e(s["name"])}：{e(s["reason"])}</li>')
    first=next((s['id']+'/bottom_review.html' for s in batch['sections'] if s['status']=='done'),'pdf_discovery_review.html')
    page=('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>仅PDF导入：底界核对</title>'
          '<style>body{margin:24px;font:15px/1.8 system-ui;color:#173d42;background:#f3f7f7}a{color:#007c92}iframe{width:100%;height:850px;border:1px solid #cbdde0;background:white}li{margin:8px 0}.notice{background:#fff6df;padding:14px;border-radius:8px}</style>'
          f'<h1>从论文自动找到 {report["selected_count"]} 幅图，生成 {batch["success_count"]} 条剖面候选</h1>'
          '<p class="notice">本次输入只有论文PDF，图片由程序从原文裁出。自动选图、拆分、刻度及底界仍需核对；不是已完整理解任意论文。无依据的层位、剖面代号或坐标保留不确定。</p>'
          '<p><a href="pdf_discovery_review.html" target="review">先核对原文选图与裁图</a> · <a href="point_tables.zip" download>下载每剖面标准CSV</a> · <a href="pdf_discovery.json" download>搜索与处理记录</a></p>'
          +('<p>存在未完成的检索、裁图或提取，请查看以下原因。</p>' if batch['document_incomplete'] else '')
          +'<ul>'+''.join(links)+'</ul>'+f'<iframe name="review" src="{first}" title="原图及底界核对"></iframe></html>')
    (out/'batch_review.html').write_text(page,encoding='utf-8')


def package_tables(out,sections):
    manifest=[]
    with zipfile.ZipFile(out/'point_tables.zip','w',zipfile.ZIP_DEFLATED) as archive:
        for s in sections:
            if s['status']!='done':continue
            spec=s['summary']['point_table'];relative=s['id']+'/'+spec['filename']
            archive.write(out/relative,relative)
            manifest.append(dict(spec,section_id=s['id'],archive_path=relative))
    write_json(out/'point_tables_manifest.json',manifest)


def run(pdf,directory,name,progress=lambda message:None):
    pdf=Path(pdf).resolve();directory=Path(directory);out=directory/'results';out.mkdir(parents=True,exist_ok=True)
    config={'name':name,'mode':'auto-pdf','pdf':str(pdf),'out':str(out.resolve())}
    write_json(directory/'job.json',config);write_json(out/'job.json',config)
    report=discover(pdf,out,ENGINE.with_name('ocr_words.ps1'),progress=progress)
    tables=table_tools();tools=figure_tools();sections=[]
    paper_id='Yu2026' if report['pdf_sha256'] in tables.KNOWN_PDF_COPIES else 'paper_'+report['pdf_sha256'][:10]
    for fig_index,figure in enumerate(report['selected_figures'],1):
        image=Image.open(out/figure['image']).convert('RGB');boxes,split_method=tools.detect_panels(image)
        if figure.get('native_frames_pt'):
            sx,sy=figure['render_scale'];ox,oy=figure['crop_bbox_px'][:2]
            boxes=[[round(b[0]*sx-ox),round(b[1]*sy-oy),round(b[2]*sx-ox),round(b[3]*sy-oy)] for b in figure['native_frames_pt']]
            split_method='source_pdf_stroked_rectangular_frames'
            raw_boxes=[list(b) for b in boxes];boxes=[align_frame(image,b) for b in boxes]
            figure['frame_raster_alignment']=[{'pdf_frame_px':a,'raster_stroke_frame_px':b} for a,b in zip(raw_boxes,boxes)]

        if not figure.get('native_frames_pt') and 'fallback' in split_method:
            open_boxes,open_method=open_frame_panels(image)
            if open_boxes:boxes,split_method=open_boxes,open_method
        mapping=known_labels(report,figure,boxes);shared={}
        depth_axis_hint=tools.known_depth_axis_spec(report['pdf_sha256'],figure['figure_id'])
        figure['depth_axis_hint']=depth_axis_hint
        figure['depth_axis_hint_source']='verified_pdf_fingerprint_and_figure' if depth_axis_hint else None
        figure['panel_count']=len(boxes);figure['split_method']=split_method
        if 'fallback' in split_method or 'requires_review' in split_method:figure['split_requires_review']=True
        stage_mapping=verified_stages(report['pdf_sha256'],figure['figure_id'],boxes)
        start=len(sections);panel_records=[];calibrations=[]
        for panel_index,box in enumerate(boxes,1):
            ident=f'section_{start+panel_index:02d}';folder=out/ident;folder.mkdir()
            calibration=tools.infer_calibration(image,box,folder,panel_index,shared,depth_axis_hint)
            panel_records.append((ident,folder,box,calibration));calibrations.append(calibration)
        calibrations,shared_depth=tools.apply_shared_figure_depth_axis(calibrations,boxes)
        if shared_depth:
            for panel_index,((ident,folder,box,_),calibration) in enumerate(zip(panel_records,calibrations),1):
                panel_records[panel_index-1]=(ident,folder,box,calibration)
                depth,scale,evidence=calibration
                write_json(folder/f'calibration_{panel_index}.json',evidence)
        for panel_index,(ident,folder,box,(depth,scale,evidence)) in enumerate(panel_records,1):
            label=mapping.get(panel_index-1);figure_id=figure['figure_id']
            title=f'{figure_id} · 第{figure["page"]}页 · 剖面{panel_index}'
            progress(f'已找到 {len(report["selected_figures"])} 幅图；正在提取 {figure["figure_id"]} 第 {panel_index}/{len(boxes)} 条剖面')
            try:
                crop=[max(0,box[0]-3),max(0,box[1]-3),min(image.width,box[2]+4),min(image.height,box[3]+4)]
                input_path=folder/'input.png';image.crop(crop).save(input_path)
                export={'paper_id':paper_id,'figure_id':figure_id,'source_type':'restored_section',
                        'horizon_type':'uncertain_boundary','metadata_evidence':{'status':'caption_and_page_located_geology_requires_review',
                        'pdf_page':figure['page'],'figure_caption':figure['caption'],'source_pdf_sha256':report['pdf_sha256']},
                        'notes':f"从原文第{figure['page']}页{figure['figure_id']}自动裁图；原图范围见pdf_discovery.json。figure_id保留整幅原文图号，内部面板仅由source_stage区分。面板内部序号不等于原文测线编号。"}
                verified=tables.verified_figure_metadata(report['pdf_sha256'],figure_id,figure.get('caption',''))
                if verified:export.update(verified)
                if label:
                    export.update(tables.verified_yu_metadata(label))
                    export['notes']+=' 阶段沿用已核对原PDF第9页两列布局：左列f/e/d，右列c/b/a；字母仅用于确定source_stage，不拼入figure_id，也不套用于陌生论文。'
                else:
                    export['source_stage']=tables.stage(evidence.get('stage_label_ocr',''))
                    if not export.get('profile_id'):
                        export['profile_note']='原文测线编号未交叉核实，暂记profile_uncertain；不把图号或断层编号冒充测线。'
                if panel_index-1 in stage_mapping:
                    decision=dict(stage_mapping[panel_index-1],original_label=evidence.get('stage_label_ocr',''))
                    export.update(source_stage=decision['value'],source_stage_evidence=decision)
                    export['notes']+=' 恢复时期依据精确PDF指纹、图号及完整六幅单列布局核实；不由基底年龄推定。'
                origin=[figure['crop_bbox_px'][0]+crop[0],figure['crop_bbox_px'][1]+crop[1]]
                job={'name':title,'mode':'auto-raster','pdf':str(pdf),'image':str(input_path.resolve()),'out':str(folder.resolve()),'step_px':1,
                     'roi_px':[box[0]-crop[0],box[1]-crop[1],box[2]-crop[0],box[3]-crop[1]],
                     'frame_px':[box[0]-crop[0],box[1]-crop[1],box[2]-crop[0],box[3]-crop[1]],
                     'export_metadata':export,'automatic_calibration':evidence,'restoration_stage':evidence.get('stage_label_ocr',''),
                     'image_provenance':{'source_kind':'automatic_pdf_figure_and_panel','source_name':figure['image'],
                        'pdf_page':figure['page'],'source_figure_id':figure['figure_id'],'render_dpi':figure['render_dpi'],
                        'crop_origin_px':origin,'figure_crop_origin_px':figure['crop_bbox_px'][:2],'panel_crop_in_figure_px':crop,
                        'source_pdf_sha256':report['pdf_sha256'],
                        'source_page_rotation_clockwise':figure.get('page_rotation_clockwise',0),
                        'source_rendered_page_size_px':figure['rendered_page_size'],
                        'coordinate_space':'oriented_rendered_pdf_page'},'coordinate_units':'pixel'}
                if depth and scale:
                    job['coordinate_units']='km'
                    job['calibration']={'x_origin_px':box[0]-crop[0],'depth_ticks':[[y-crop[1],v] for y,v in depth],
                        'scale_bar_px':[x-crop[0] for x in scale['scale_bar_px']],'scale_bar_km':scale['scale_bar_km'],
                        'depth_reference':f"Figure depth axis ({evidence.get('depth_axis_source_unit') or 'km'} converted to km); automatic calibration requires review"}
                path=folder/'job.json';write_json(path,job)
                execute(path,job,folder,package_outputs=False)
                meta=read_json(folder/'run_metadata.json')
                sections.append({'id':ident,'name':title,'status':'done','summary':meta,'box_px':box,'crop_px':crop,
                    'source_pdf_page':figure['page'],'source_figure_id':figure['figure_id'],'source_figure_file':figure['image']})
            except Exception as error:
                sections.append({'id':ident,'name':title,'status':'failed','reason':str(error),
                    'source_pdf_page':figure['page'],'source_figure_id':figure['figure_id']})
    for c in report['candidates']:
        if c.get('blocked'):sections.append({'id':f'section_{len(sections)+1:02d}','name':c['figure_id']+' · 裁图待核对','status':'failed','reason':c['selection_reason']})
    batch={'mode':'auto-pdf','algorithm':'all-intersections-validated-nearest-v3','split_method':'pdf_caption_graphics_discovery',
           'section_count':len(sections),'success_count':sum(s['status']=='done' for s in sections),'sections':sections,
           'figure_count':report['selected_count'],'document_incomplete':report['search_incomplete'] or bool(report['blocked_count']) or any(s['status']!='done' for s in sections),
           'review_status':'automatic_candidates_require_review','geographic_start':{'longitude':None,'latitude':None}}
    if not batch['success_count']:
        if not report['selected_count'] and not report['blocked_count']:
            batch['failure_reason']='未找到可确认的恢复剖面图注；请核对论文选图记录。不能据此断定原文没有恢复剖面。'
        elif sections:
            batch['failure_reason']='已找到候选图，但未生成有效底界：'+next((s.get('reason','') for s in sections if s['status']!='done'),'请查看选图与拆分记录。')
        else:batch['failure_reason']='找到图件但没有拆出可处理的剖面；请核对原图范围。'
    else:batch['failure_reason']=''
    write_json(out/'pdf_discovery.json',report);write_json(out/'batch.json',batch)
    write_json(out/'paper_context.json',{'source_pdf_sha256':report['pdf_sha256'],'metadata':report['metadata'],'profile_information_candidates':report.get('profile_information_candidates',[]),
              'figure_captions':[dict(figure_id=c['figure_id'],page=c['page'],caption=c['caption'],selected=c['selected']) for c in report['candidates']]})
    package_tables(out,sections);discovery_review(out,report);batch_review(out,batch,report)
    write_json(out/'run_metadata.json',{'mode':'auto-pdf','section_count':batch['section_count'],'success_count':batch['success_count'],'figure_count':batch['figure_count']})
    with (out/'batch_summary.csv').open('w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.writer(stream);writer.writerow(['section_id','pdf_page','figure_id','status','points','reason'])
        for s in sections:writer.writerow([s['id'],s.get('source_pdf_page'),s.get('source_figure_id'),s['status'],s.get('summary',{}).get('valid_point_count',''),s.get('reason','')])
    progress('正在打包原文选图、标准点表和核对记录');package_result(out)
    return batch
