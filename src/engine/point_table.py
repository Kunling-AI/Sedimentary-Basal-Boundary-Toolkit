"""Project point-table schema and one CSV per physical profile/stage/panel.

Names and geological interpretation require evidence. Pixel geometry alone is
not a named basement horizon, physical depth or navigation.
"""
from pathlib import Path
import csv,hashlib,json,math,re,shutil,zipfile
from PIL import Image
from pypdf import PdfReader
from geologic_stage import translate_stage
from cukur_source import REFERENCE_SHA, RESTORATION_COPIES

FIELDS=['paper_id','figure_id','profile_id','point_id','source_type','source_stage','horizon_name','horizon_type',
        'chainage_km','x_type','depth_method','twt_ms','depth_km','longitude_deg_e','latitude_deg_n','navigation_method','notes']
POINT_ALIASES={'bottom_points.csv','bottom_continuous.csv'}
INTERNAL_CSV={'all_intersections.csv','trace_summary.csv','connections.csv','connection_attempts.csv',
              'unresolved_connections.csv','endpoint_audit.csv','batch_summary.csv','first_intersection_columns.csv'}


def schema_fields(x_type='chainage_km'):
    if x_type not in ('chainage_km','unscaled_pending_review'):raise ValueError('Unsupported point-table coordinate type.')
    return list(FIELDS)


def package_result(out):
    """One canonical coordinate CSV per panel; diagnostics have a clear folder.

    Compatibility coordinate aliases are excluded to avoid duplicate tables.
    Existing HTML/image relative paths are preserved.
    """
    out=Path(out);target=out/'result.zip'
    with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(out.rglob('*')):
            if not path.is_file() or path==target or path.name in POINT_ALIASES:continue
            relative=path.relative_to(out)
            if path.name in INTERNAL_CSV or path.name.startswith('diagnostic_'):
                relative=relative.parent/'核对记录'/relative.name
            archive.write(path,str(relative))
    return target
HORIZON_TYPES={'modern_basement','restored_basement','stratigraphic_boundary','reference_boundary','uncertain_boundary'}
NAV_TYPES={'raw_navigation','shotpoint_navigation','cdp_navigation','published_line_map_georeferenced','start_end_geodesic'}
KNOWN_PDF='b2f35300798581765a1c633477a1b7641e7744c7b9b2b2e4389c99be7d2314f9'
# A second supplied copy was verified by DOI, title, author and source panels.
# This identifies table metadata only; it does not relax the native adapter.
KNOWN_PDF_COPIES={KNOWN_PDF,'b1814def40c8f26ed3f48460736722608aa674b464e60e2052f226adb178d634'}
KNOWN_IMAGES={'7f0d66886d8cfe7ba4f7fcc94de1bc94bd5ea898f95391d346f550dd11caaf26':'page9',
              '86e3162630bb815f5b44986e7a648a1afac227a0fe11992c9c8c35c4f9f5fc1b':'figure9',
              'de35277f84b78b2b1e481d22627da8393070c1af224f242e88de504b3720bc35':'panel9e'}
STAGES={'a':'end_Pinghu_Fm','b':'end_Huagang_Fm','c':'end_Longjing_Fm',
        'd':'end_Longjing_Event','e':'end_Liulang_Fm','f':'present'}

VERIFIED_FIGURES={
    '82e7d789e3bce63ace82ef9bf76e71f3ce58fc47b0490632b0e1828775d86cee':{
        'paper_id':'Jiang2015','figures':{
            'Fig9':('86w206','TG'), 'Fig10':('96w181','TG'), 'Fig11':('85d202','TG')}},
    '129c7b95e70fa6d8b711630bea13f768df4a8d7cb3a422c428307df2f62e0ef4':{
        'paper_id':'Li_et_al_ECSSB','figures':{'Fig8':('X4','Tg'),'Fig9':('X7','Tg')}},
    'c760621338f15a97fd126063eb697c6be2c5c41028f8ecd921b43db0740d61fc':{
        'paper_id':'Cukur2011','figures':{'Fig19':('Line 1','MB1'),'Fig20':('Line 2','MB1'),'Fig21':('Line 3','MB1')}}}


def caption_profile_id(caption):
    """Use a caption line label only when it is explicit and unambiguous."""
    text=str(caption or '')
    values=[]
    for pattern in (r'\b(?:seismic\s+)?line\s+([A-Za-z0-9][A-Za-z0-9_-]*)',r'\b([A-Za-z]\d+)\s*测线'):
        values.extend(re.findall(pattern,text,re.I))
    distinct=[]
    for value in values:
        if value.isdigit():value='Line '+value
        if value.lower() not in [item.lower() for item in distinct]:distinct.append(value)
    return distinct[0] if len(distinct)==1 else None


def verified_figure_metadata(pdf_sha256,figure_id,caption=''):
    """Return whole-paper conclusions only for an exact PDF fingerprint/figure.

    The exact adapters were checked against the regional location map, figure
    caption, stratigraphy/geological discussion and the restored section. A
    caption fallback may resolve a line ID, but never invents a horizon name.
    """
    sha=str(pdf_sha256 or '').lower();figure=str(figure_id or '')
    if sha in KNOWN_PDF_COPIES and figure=='Fig9':return verified_yu_metadata()
    known=VERIFIED_FIGURES.get(REFERENCE_SHA if sha in RESTORATION_COPIES else sha);pair=(known or {}).get('figures',{}).get(figure)
    if pair:
        profile,horizon=pair
        basis={
            'Jiang2015':'Fig.2 区域构造图列出三条恢复测线；Fig.9–11 图注逐一对应。TG 为白垩系底界/前侏罗系基底顶界。',
            'Li_et_al_ECSSB':'论文区域构造与图注明确 X4/X7；全文说明盆地基底为华夏地块延伸，Tg 为前裂陷基底顶界。',
            'Cukur2011':'Fig.2 为测线位置图，Fig.19–21 图注明确 Line 1–3；正文定义 MB1 为晚白垩世声学基底顶界。'}[known['paper_id']]
        evidence={'schema':'literature-metadata-evidence-v2','status':'verified_whole_paper_exact_pdf_figure',
            'verified_pdf_sha256':sha,'figure_id':figure,'profile_id':profile,'horizon_name':horizon,
            'horizon_type':'restored_basement','basis':basis}
        return {'paper_id':known['paper_id'],'profile_id':profile,'source_type':'restored_section',
            'horizon_name':horizon,'horizon_type':'restored_basement','metadata_evidence':evidence,
            'profile_note':f'测线编号 {profile} 已由论文前部位置图、目标图图注和整篇上下文交叉核实。',
            'horizon_note':f'目标底界按全文地层与时代背景核定为 {horizon}；类型为恢复剖面基底顶界 restored_basement。'}
    profile=caption_profile_id(caption)
    return ({'profile_id':profile,'profile_note':'测线编号仅由本图图注明确读取；层位名称仍需全文核实。',
             'metadata_evidence':{'status':'caption_profile_only','profile_id':profile,'figure_id':figure}}
            if profile else {})


def verified_yu_metadata(panel=None):
    """Cross-figure interpretation, visually checked against PDF pp.2,4,5,9.

    Fig.1b labels this seismic line 'Fig.9'. F2 is a fault, not a line ID.
    Fig.9's grey E2b unit is Baoshi in Fig.2, whose basal horizon is T80.
    restored_basement is the project's restored-section bottom category;
    it does not mean that T80 is the metamorphic basement horizon Tg.
    """
    evidence={'schema':'literature-metadata-evidence-v1','status':'verified_cross_figure',
        'paper_doi':'10.1016/j.marger.2026.207821','verified_pdf_sha256':sorted(KNOWN_PDF_COPIES),
        'profile_id':{'value':'Fig9','kind':'published_map_line_label','independent_line_code':None,
            'sources':[{'pdf_page':2,'figure':'Fig1b','observation':'目标黑色地震测线标注为 Fig.9。'},
                       {'pdf_page':9,'figure':'Fig9','observation':'图注明确说明剖面位置见 Fig.1b；a-f 为同一条平衡剖面的阶段。'}],
            'excluded_label':{'value':'F2','reason':'正文第5页和 Fig.4b 将 F2 明确定义为断层。'}},
        'horizon_name':{'value':'T80','formation':'Baoshi Formation','sources':[
            {'pdf_page':9,'figure':'Fig9 legend','observation':'目标最下部灰色地层图例标为 E2b。'},
            {'pdf_page':4,'figure':'Fig2','observation':'E2b 对应宝石组 Baoshi；其底界的 Horizon number 为 T80，T50 在组内，T40 为其顶界。'}],
            'not_crystalline_basement':'Tg 位于白垩系下方，不能与 T80 混用。'},
        'horizon_type':{'value':'restored_basement','basis':'用户点表分类：恢复剖面中的基底或沉积底界。',
            'figure_context':'Fig.9 为平衡恢复剖面组；f 为该组的现今参考状态，source_stage=present。'},
        'source_type':{'value':'restored_section','sources':[{'pdf_page':9,'figure':'Fig9','observation':'Balanced cross-section；a-f 阶段按面板标签读取。'}]},
        'navigation':'Fig.1b 无可用于可靠经纬度配准的经纬网；不由线位示意图捏造坐标。'}
    result={'profile_id':'Fig9','source_type':'restored_section','horizon_name':'T80','horizon_type':'restored_basement',
        'profile_note':'profile_id=Fig9 采用原文第2页 Fig.1b 对此测线的标注，Fig.9 图注与之对应；未给出独立测线代号。F2 为断层编号，不当作测线名。',
        'horizon_note':'原文第9页 Fig.9 图例灰色 E2b 对应第4页 Fig.2 宝石组，其底界为 T80。restored_basement 是项目对恢复剖面底界的分类，不等同于变质基底 Tg。',
        'metadata_evidence':evidence}
    if panel:
        # a-f identify restoration stages inside the single published Fig.9;
        # they are not separate figure names in the exported identity.
        result.update(figure_id='Fig9',source_stage=STAGES[panel])
    return result


def literature_search(reader):
    """Index the whole supplied paper; matches are candidates, not proof.

    Image-only labels need cross-figure visual review by the agent. Never
    promote a nearby fault label or panel sequence into a profile name.
    """
    candidates=[]
    pattern=re.compile(r'Fig\.?\s*\d+|\bT(?:g|\d{1,3})\b|\b(?:profile|seismic line|cross.section|Baoshi|horizon)\b',re.I)
    for page_no,page in enumerate(reader.pages,1):
        content=re.sub(r'\s+',' ',page.extract_text() or '')
        snippets=[]
        for match in pattern.finditer(content):
            snippet=content[max(0,match.start()-70):match.end()+130]
            if snippet not in snippets:snippets.append(snippet)
            if len(snippets)>=12:break
        if snippets:candidates.append({'pdf_page':page_no,'candidate_snippets':snippets})
    return {'status':'text_candidates_require_cross_figure_review','pages_searched':len(reader.pages),
            'candidate_pages':candidates,'policy':'文字匹配仅为线索；定位图、原剖面、恢复图和地层柱状图需互相核实，F编号不能默认当作剖面号。'}


def number(value):
    return isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value)


def token(value,fallback):
    value=re.sub(r'[<>:"/\\|?*\x00-\x1f]','-',str(value or '').strip())
    value=re.sub(r'\s+','_',value).strip(' ._')
    return value[:72] or fallback


def stage(value):
    raw=re.sub(r'\s+',' ',str(value or '').strip()).replace('–','-').replace('—','-')
    geological=r'(?:(?:early|middle|late|lower|upper)\s+)?(?:precambrian|cambrian|ordovician|silurian|devonian|carboniferous|permian|triassic|jurassic|cretaceous|paleocene|eocene|oligocene|miocene|pliocene|pleistocene|holocene|paleozoic|mesozoic|cenozoic|paleogene|neogene|quaternary)'
    chinese=r'[早中晚上下]?(?:前寒武纪|寒武纪|奥陶纪|志留纪|泥盆纪|石炭纪|二叠纪|三叠纪|侏罗纪|白垩纪|白垩世|古新世|始新世|渐新世|中新世|上新世|更新世|全新世|古生代|中生代|新生代|古近纪|新近纪|第四纪)'
    raw=re.sub(r'^[a-z][\s.)]+(?=End\b|Before\b|After\b|Present\b|Now\b|Modern\b|'+geological+r'\b|'+chinese+r')','',raw,flags=re.I)
    if re.fullmatch(r'present(?:[-_ ]day)?|now|modern|现今|现代',raw,re.I):return 'present'
    if re.fullmatch(geological+r'(?:\s*(?:and|-)\s*'+geological+r')*',raw,re.I):return token(raw.lower(),'stage_uncertain')
    translated=translate_stage(raw)
    if translated:return translated
    if re.fullmatch(r'\d+(?:\.\d+)?(?:\s*-\s*\d+(?:\.\d+)?)?\s*(?:Ma|ka|Ga)',raw):return token(raw,'stage_uncertain')
    match=re.match(r'^(Before|After|End)\s+(.+)$',raw,re.I)
    if not match:return 'stage_uncertain'
    rest=match[2].strip().rstrip('.')
    rest=re.sub(r'^(Middle|Early|Late)\s+',lambda m:m[1].lower()+'_',rest)
    return match[1].lower()+'_'+token(rest,'stage_uncertain')


def document_context(config,base,image=None):
    context=dict(config.get('export_metadata',{}));pdf=config.get('pdf')
    if pdf:
        path=Path(pdf);path=path if path.is_absolute() else base/path
        reader=PdfReader(path);metadata=reader.metadata or {}
        context['literature_search']=literature_search(reader)
        known=hashlib.sha256(path.read_bytes()).hexdigest() in KNOWN_PDF_COPIES
        if known:context.setdefault('paper_id','Yu2026')
        elif not context.get('paper_id'):
            author=str(metadata.get('/Author','')).split(',')[0].strip().split(';')[0]
            surname=author.split()[-1] if author else ''
            year=re.search(r'\b(19\d{2}|20\d{2})\b',str(metadata.get('/Subject','')))
            if surname and re.fullmatch('[A-Za-z-]+',surname) and year:
                context['paper_id']=surname+year[1];context['paper_id_note']='文献编号由 PDF 作者和年份元数据暂拟，待核对。'
        if known and image is not None:
            signature=hashlib.sha256(image.convert('RGB').tobytes()).hexdigest()
            if signature in KNOWN_IMAGES:
                context['_verified_yu_fig9']=KNOWN_IMAGES[signature]
                context.setdefault('figure_id','Fig9')
                context.update(verified_yu_metadata())
    return context


def section_context(context,index,evidence):
    result={k:v for k,v in context.items() if not k.startswith('_')}
    verified=context.get('_verified_yu_fig9')
    if verified:
        panel='e' if verified=='panel9e' else 'fedcba'[index-1] if 1<=index<=6 else None
        if panel:
            result.update(verified_yu_metadata(panel))
    result.setdefault('profile_id','profile_uncertain')
    if not result.get('profile_note'):
        result['profile_note']='尚未从原文定位图及剖面交叉核实测线标识，明确标为 profile_uncertain；面板内部序号不作为原文剖面代号。'
    if not result.get('source_stage') or re.search(r'uncertain|unknown',str(result['source_stage']),re.I):result['source_stage']=stage(evidence.get('stage_label_ocr',''))
    return result


AUTO_PANEL_SOURCES={'automatic_figure_split','automatic_pdf_figure_and_panel'}
PRINTED_DISTANCE_SOURCES={'source_pdf_panel_distance_ticks','source_pdf_panel_axis_text','local_ocr_panel_axis_text_requires_review'}


def automatic_panel(config):
    return config.get('image_provenance',{}).get('source_kind') in AUTO_PANEL_SOURCES


def panel_frame(config,meta):
    for box in (config.get('frame_px'),(meta.get('preparation') or {}).get('frame_px')):
        if isinstance(box,(list,tuple)) and len(box)==4 and all(number(v) for v in box) and box[0]<box[2] and box[1]<box[3]:
            return list(box)
    return None


def distance_scale(scale):
    if not isinstance(scale,dict):return None
    bar=scale.get('scale_bar_px');length=scale.get('scale_bar_km')
    if not isinstance(bar,(list,tuple)) or len(bar)!=2 or not all(number(v) for v in bar) or bar[1]<=bar[0] or not number(length) or length<=0:return None
    slope=scale.get('km_per_px',length/(bar[1]-bar[0]))
    return slope if number(slope) and slope>0 else None


def printed_distance_origin(scale):
    if not scale or scale.get('source') not in PRINTED_DISTANCE_SOURCES:return None
    origin=scale.get('x_origin_px');bar=scale.get('scale_bar_px');length=scale.get('scale_bar_km');slope=scale.get('km_per_px')
    if not number(origin) or not isinstance(bar,(list,tuple)) or len(bar)!=2 or not all(number(value) for value in bar):return None
    if not number(length) or length<=0 or bar[1]<=bar[0] or slope is not None and (not number(slope) or slope<=0):return None
    return float(origin)


def unsupported_depth_origin(evidence):
    if evidence.get('depth_origin_source') in {'source_pdf_panel_depth_ticks','read_numeric_depth_ticks'}:return False
    if evidence.get('depth_calibration_method')=='source_pdf_panel_depth_ticks':return False
    accepted=evidence.get('accepted_depth_ticks')
    return (evidence.get('depth_calibration_method')=='shared_figure_depth_axis_from_verified_ticks' or
            bool(accepted and accepted==evidence.get('geometric_depth_ticks')))


def build_spec(config,graph,meta):
    supplied=dict(config.get('export_metadata',{}));cal=graph['calibration'];tf=cal['form_to_screenshot']
    original_stage=graph.get('restoration_stage','')
    if config.get('mode')=='yu-fig9e':
        supplied.setdefault('paper_id','Yu2026')
        supplied.update(verified_yu_metadata('e'))
    label=graph.get('name','')
    source_stage=supplied.get('source_stage') or stage(original_stage or label)
    source_stage=translate_stage(source_stage) or source_stage
    if re.search(r'uncertain|unknown',str(source_stage),re.I):source_stage=stage(original_stage or label)
    horizon_type=supplied.get('horizon_type','uncertain_boundary')
    if horizon_type not in HORIZON_TYPES:raise ValueError('horizon_type must use a project standard category.')
    frame=panel_frame(config,meta)
    evidence=config.get('automatic_calibration') or meta.get('automatic_calibration') or {}
    scale=evidence.get('accepted_scale')
    left=frame[0] if frame else None;right=frame[2] if frame else None
    km_per_px=distance_scale(scale)
    if km_per_px is None and not automatic_panel(config) and cal.get('physical_calibrated',True):
        km_per_px=abs(float(cal['distance_km_per_form_unit']/tf['sx']))
    km_per_px=abs(km_per_px) if frame and km_per_px is not None else None
    origin_source='panel_left_boundary' if frame else None
    x_type='chainage_km' if km_per_px is not None else 'unscaled_pending_review'
    depth_valid=cal.get('physical_calibrated',True) and not unsupported_depth_origin(evidence)
    source_type=supplied.get('source_type','')
    if supplied.get('depth_method') and supplied['depth_method'] not in {'direct_depth','TWT_converted'}:
        raise ValueError('depth_method must use a project standard category.')
    if source_type=='time_section' and supplied.get('depth_method')!='TWT_converted':depth_valid=False
    if supplied.get('depth_method')=='TWT_converted' and not supplied.get('velocity_evidence'):depth_valid=False
    depth_slope=float(cal['depth_km_per_form_unit']/tf['sy']) if depth_valid else None
    # Vertical depth is independent of horizontal chainage. A reviewed/accepted
    # km axis remains usable when the paper has no readable horizontal scale.
    automatic_ticks=evidence.get('accepted_depth_ticks') if evidence.get('depth_unit_km_confirmed') and not unsupported_depth_origin(evidence) else None
    if not depth_valid and source_type!='time_section' and isinstance(automatic_ticks,list) and len(automatic_ticks)>=2:
        provenance=config.get('image_provenance',{});panel_crop=provenance.get('panel_crop_in_figure_px')
        offset=float(panel_crop[1]) if isinstance(panel_crop,list) and len(panel_crop)>=2 else float((provenance.get('crop_origin_px') or [0,0])[1]) if provenance.get('source_kind')=='automatic_figure_split' else 0.
        pairs=[(float(item[0])-offset,float(item[1])) for item in automatic_ticks if isinstance(item,list) and len(item)==2 and number(item[0]) and number(item[1])]
        if len(pairs)>=2:
            mean_y=sum(p[0] for p in pairs)/len(pairs);mean_z=sum(p[1] for p in pairs)/len(pairs);den=sum((p[0]-mean_y)**2 for p in pairs)
            slope=sum((p[0]-mean_y)*(p[1]-mean_z) for p in pairs)/den if den>0 else 0.;intercept=mean_z-slope*mean_y
            residual=max(abs(z-(slope*y+intercept)) for y,z in pairs)
            depth_range=max(z for _,z in pairs)-min(z for _,z in pairs)
            # Printed tick rows can differ by a few pixels after PDF rendering.
            # Keep an absolute 0.08 km floor; the previous parentheses applied
            # 1.2% to that floor too, accidentally reducing it to 0.00096 km.
            if slope>0 and residual<=max(.08,depth_range*.012):
                depth_valid=True;depth_slope=slope
    depth_valid=bool(frame and depth_valid)
    depth_zero=frame[1] if depth_valid else None
    if not depth_valid:depth_slope=None
    comments=[supplied.get('paper_id_note',''),supplied.get('profile_note',''),supplied.get('horizon_note','')]
    if not supplied.get('paper_id'):comments.append('文献编号未核实，暂记 paper_uncertain。')
    if not supplied.get('figure_id'):comments.append('取点图号/面板号未核实，暂记 figure_uncertain。')
    if not supplied.get('profile_id'):comments.append('尚未从论文交叉核实测线标识，使用 profile_uncertain，不以自编号冒充原文代号。')
    if not supplied.get('horizon_name') and not supplied.get('horizon_note'):
        comments.append('原文目标界面名称及其基底属性未核实；不能将最下方外轮廓直接认定为地质基底。')
    if not source_type:comments.append('来源图件类型未核实，source_type 留空。')
    if source_stage=='stage_uncertain':comments.append('阶段尚未核实；原始标签：'+str(original_stage or label))
    if x_type=='chainage_km':comments.append(f'里程从绘图区左上角向右增大，原点 x={left:.6f} px，每像素 {abs(km_per_px):.10f} km。')
    else:comments.append('绘图区边界或横向比例待核对，里程留空。')
    if depth_valid:comments.append(f'深度从绘图区上边界向下量，原点 y={depth_zero:.6f} px，每像素 {depth_slope:.10f} km。')
    else:comments.append('深度标定未通过或无可靠时深转换依据；depth_km 和 depth_method 留空，不以相对像素冒充公里深度。')
    navigation_ready=bool(supplied.get('navigation_evidence') and supplied.get('navigation_method') in NAV_TYPES)
    comments.append('经纬度只保留同时具备两项坐标及可靠导航依据的点；人工移动后的点需重新配准。' if navigation_ready else '无可靠导航或测线配准依据，经纬度留空。')
    if graph.get('automatic_preparation'):comments.append('自动栅格候选；细小尖角、断层交点及自动刻度仍需核对。')
    elif meta.get('pending_connection_count'):comments.append('待确认连接仍保留，未强制拼接或插值。')
    if (graph.get('automatic_preparation') or {}).get('micro_bend_cleanup'):
        comments.append('已清理小回折；清理前坐标见 auto_centerline_before_cleanup.json，改动见 micro_bend_cleanup_audit.json；像素容差不是深度精度。')
    comments.extend([supplied.get('notes','')])
    identities={'paper_id':str(supplied.get('paper_id') or 'paper_uncertain').strip(),
                'figure_id':str(supplied.get('figure_id') or 'figure_uncertain').strip(),
                'profile_id':str(supplied.get('profile_id') or 'profile_uncertain').strip(),
                'source_type':source_type,'source_stage':source_stage,
                'horizon_name':supplied.get('horizon_name',''),'horizon_type':horizon_type}
    filename='_'.join(token(identities[k],k+'_uncertain') for k in ['paper_id','figure_id','profile_id','source_stage','horizon_type'])+'_'+x_type+'.csv'
    fields=schema_fields(x_type)
    source_ticks=evidence.get('printed_y_ticks') or []
    seconds_per_px=None
    if evidence.get('printed_y_unit')=='s' and len(source_ticks)>=2:
        a,b=source_ticks[0],source_ticks[-1]
        if b[0]!=a[0]:seconds_per_px=(b[1]-a[1])/(b[0]-a[0])
    return {'schema':'point-coordinate-table-v2','fields':fields,'filename':filename,'identity':identities,'x_type':x_type,
            'screenshot_axes':{'origin_px':frame[:2] if frame else None,'right_km_per_px':km_per_px,
                               'down_depth_km_per_px':depth_slope,'down_source_s_per_px':seconds_per_px},
            'coordinate_reference':'panel_boundaries','frame_px':frame,
            'x_left_px':left,'x_right_px':right,'x_km_per_px':km_per_px,'x_origin_source':origin_source,'depth_km_per_px':depth_slope,'depth_zero_px':depth_zero,
            'depth_method':supplied.get('depth_method','direct_depth') if depth_valid else '',
            'base_notes':' '.join(str(c) for c in comments if c),'navigation_method':'not_georeferenced',
            'navigation_evidence':supplied.get('navigation_evidence'), 'requested_navigation_method':supplied.get('navigation_method'),
            'metadata_evidence':supplied.get('metadata_evidence'), 'literature_search':supplied.get('literature_search'),
            'source_stage_evidence':supplied.get('source_stage_evidence')}


def rows_for(graph,spec):
    result=[]
    for index,node in enumerate(sorted(graph['nodes'],key=lambda n:(n['pixel_x'],n['pixel_y'],n['node_id'])),1):
        x=(node['pixel_x']-spec['x_left_px'])*spec['x_km_per_px'] if spec['x_km_per_px'] is not None else None
        depth=(node['pixel_y']-spec['depth_zero_px'])*spec['depth_km_per_px'] if spec['depth_km_per_px'] is not None else None
        lon=node.get('longitude_deg_e');lat=node.get('latitude_deg_n');nav='not_georeferenced'
        if not node.get('manual_modified') and spec['navigation_evidence'] and spec['requested_navigation_method'] in NAV_TYPES and number(lon) and number(lat) and -180<=lon<=180 and -90<=lat<=90:
            nav=spec['requested_navigation_method']
        else:lon=lat=None
        note=spec['base_notes']+f" node_id={node['node_id']}; polyline_id={node.get('polyline_id','')}; pixel=({node['pixel_x']:.6f},{node['pixel_y']:.6f})."
        if node.get('needs_review'):note+=' 本点位于待核对区域或未确认连接附近。'
        if node.get('review_reasons'):
            note+=' 待核对原因：'+'；'.join(graph.get('review_reason_labels',{}).get(r,r) for r in node['review_reasons'])+'。'
        if node.get('manual_modified'):note+=' 本点已由人工移动。'
        if node.get('boundary_relation')=='top_bottom_coincident':
            note+='; boundary_relation=top_bottom_coincident; sediment_thickness=zero_or_below_image_resolution; 上下边界重合；重合不代表深度为0；boundary_relation_source='+node.get('boundary_relation_source','')+'; 依据：'+node.get('boundary_evidence','')
        result.append(dict(spec['identity'],point_id=f'p{index:04d}',chainage_km=round(x,8) if x is not None else None,x_type=spec['x_type'],
                           depth_method=spec['depth_method'],twt_ms=None,depth_km=round(depth,8) if depth is not None else None,
                           longitude_deg_e=lon,latitude_deg_n=lat,navigation_method=nav,notes=note))
    return result


def write_export(config,graph,meta,out):
    graph['nodes'].sort(key=lambda n:(n['pixel_x'],n['pixel_y'],n['node_id']))
    for index,node in enumerate(graph['nodes'],1):node['point_id']=index
    graph['point_order']='left_to_right; equal-x vertical samples retain all depths'
    spec=build_spec(config,graph,meta);rows=rows_for(graph,spec);filename=spec['filename']
    if spec['fields']!=schema_fields(spec['x_type']):raise ValueError('Point table must match the supplied 17-column schema.')
    previous=meta.get('point_table',{}).get('filename')
    if previous and previous!=filename and Path(previous).name==previous and (out/previous).is_file():(out/previous).unlink()
    with (out/filename).open('w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.DictWriter(stream,spec['fields'],extrasaction='ignore');writer.writeheader();writer.writerows(rows)
    # Old links must never download a 27-column internal node table under a
    # coordinate-table label. Keep the original diagnostic data separately.
    for alias in sorted(POINT_ALIASES):
        path=out/alias
        if path.is_file():
            with path.open(encoding='utf-8-sig',newline='') as stream:old_fields=next(csv.reader(stream),[])
            if old_fields!=spec['fields']:shutil.copyfile(path,out/('diagnostic_'+alias))
        shutil.copyfile(out/filename,path)
    graph['point_table_spec']=spec
    meta['point_table']={'filename':filename,'fields':spec['fields'],'column_count':17,'row_count':len(rows),
                         'x_type':spec['x_type'],'horizon_type':spec['identity']['horizon_type'],
                         'depth_available':spec['depth_km_per_px'] is not None,'identity':spec['identity'],
                         'metadata_evidence_status':(spec['metadata_evidence'] or {}).get('status','unverified')}
    (out/'metadata_evidence.json').write_text(json.dumps({'identity':spec['identity'],
        'evidence':spec['metadata_evidence'],'literature_search':spec['literature_search']},ensure_ascii=False,indent=2),encoding='utf-8')
    (out/'point_table_export.json').write_text(json.dumps({'spec':spec,'row_count':len(rows)},ensure_ascii=False,indent=2),encoding='utf-8')
    stage_evidence=spec['source_stage_evidence'] or dict(value=spec['identity']['source_stage'],method='panel_label_or_supplied_metadata',
        original_label=config.get('restoration_stage') or (config.get('automatic_calibration') or {}).get('stage_label_ocr',''),
        resolved=spec['identity']['source_stage']!='stage_uncertain',figure_id=spec['identity']['figure_id'])
    (out/'source_stage_evidence.json').write_text(json.dumps(stage_evidence,ensure_ascii=False,indent=2),encoding='utf-8')
    (out/'graph.json').write_text(json.dumps(graph,ensure_ascii=False,indent=2),encoding='utf-8')
    return meta['point_table']


def package_tables(out,sections):
    manifest=[]
    with zipfile.ZipFile(out/'point_tables.zip','w',zipfile.ZIP_DEFLATED) as archive:
        for section in sections:
            table=section.get('summary',{}).get('point_table')
            if section['status']!='done' or not table:continue
            filename=table['filename'];path=out/section['id']/filename
            if any(row['filename']==filename for row in manifest):raise ValueError('Duplicate point table filename; check profile and panel identities.')
            archive.write(path,filename);manifest.append(dict(table,section_id=section['id']))
    (out/'point_tables_manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    return manifest
