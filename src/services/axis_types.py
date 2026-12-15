"""Classify axes from actual axis labels; stage ages are never travel time."""
import re
from .results import read_json,table_tools
from .time_depth import parse_ticks
from .panel_policy import direct_depth_calibration


ONE_WAY = re.compile(r'\bOWT\b|one[ -]?way|单程', re.I)
TWO_WAY = re.compile(r'\bTWTT?\b|two[ -]?way|双程', re.I)
TIME_LABEL = re.compile(r'travel\s*time|传播时间|走时|\btime\b', re.I)
REDUCED_TIME = re.compile(r'\breduced\b|\breduction\b|折合|约化', re.I)
MILLISECONDS = re.compile(r'\bms\b|millisecond|毫秒', re.I)
SECONDS = re.compile(r'\bs\b|\bsec(?:onds?)?\b|秒', re.I)
TIME_UNIT_LABEL = re.compile(r'[（(]\s*(?:s|sec|ms|秒|毫秒)\s*[）)]|^\s*(?:s|sec|ms|秒|毫秒)\s*$', re.I)


def time_axis_label(text):
    if REDUCED_TIME.search(text):
        return None
    one_way, two_way = bool(ONE_WAY.search(text)), bool(TWO_WAY.search(text))
    unit = 'ms' if MILLISECONDS.search(text) else 's' if SECONDS.search(text) else None
    if not unit or one_way and two_way:
        return None
    if one_way:
        return unit, 'owt', False
    if two_way:
        return unit, 'twt', False
    if TIME_LABEL.search(text) or TIME_UNIT_LABEL.search(text):
        return unit, 'twt', True
    return None


def time_unit(text):
    result = time_axis_label(text)
    return result[0] if result and result[1] == 'twt' else None


def is_twt_axis(axis):
    return axis.get('type') == 'time' and axis.get('travel_time_kind', 'twt') == 'twt'


def candidate(axis,unit,ticks,source,*,kind='twt',assumed=False,minimum=3):
    result=dict(type='time',axis=axis,unit=unit,travel_time_kind=kind,source=source,ticks_px=ticks,calibrated=False)
    if assumed:
        result.update(travel_time_assumed=True,reason='原图未说明单双程，按双程走时处理。')
    elif kind == 'owt':
        result['reason']='原图明确标注单程走时。'
    try:
        ticks,fit,error=parse_ticks(ticks,minimum=minimum);result.update(ticks_px=ticks,linear_fit=fit,fit_max_error=error,calibrated=True)
    except ValueError as exc:result['reason']=str(exc)
    return result


def detect(source,graph,page_words=None):
    config=read_json(source/'job.json') if (source/'job.json').is_file() else {}
    report=config.get('automatic_calibration') or (read_json(source/'run_metadata.json').get('automatic_calibration',{}) if (source/'run_metadata.json').is_file() else {})
    prov=config.get('image_provenance',{});found=[]
    depth=direct_depth_calibration(dict(config,automatic_calibration=report))
    if depth:
        return dict(type='distance',source='published_depth_priority',depth_calibration=depth,
                    reason='本面板有原文深度刻度，优先直接读取深度；时间换算须在提取后单独确认。')
    if graph.get('calibration',{}).get('physical_calibrated') and config.get('coordinate_units')=='km' and not table_tools().unsupported_depth_origin(report):
        return dict(type='distance',source='published_physical_depth_calibration',
                    reason='已按原图深度刻度完成物理标定，优先使用直接深度。')
    printed=report.get('printed_time_axis')
    if printed and printed.get('unit') in ('s','ms'):
        offset=(prov.get('panel_crop_in_figure_px') or [0,0])[1]
        ticks=[[y-offset,value] for y,value in printed['ticks_figure_px']]
        return candidate('y',printed['unit'],ticks,printed['source'],kind=printed.get('travel_time_kind','twt'),
                         assumed=printed.get('travel_time_assumed',False))
    for patch in report.get('patches',[]):
        if patch.get('kind')!='unit':continue
        label=time_axis_label(patch.get('text',''))
        if not label:continue
        unit,kind,assumed=label
        offset=(prov.get('panel_crop_in_figure_px') or [0,0])[1]
        ticks=[[float(p[0])-offset,float(p[1])] for p in report.get('depth_ticks_read',[])]
        found.append(candidate('y',unit,ticks,'axis_label_ocr',kind=kind,assumed=assumed))
    # Source-PDF words are restricted to actual axis margins, not figure captions.
    origin=prov.get('crop_origin_px');dpi=prov.get('render_dpi');roi=config.get('roi_px')
    if page_words and origin and dpi and roi and not prov.get('source_page_rotation_clockwise'):
        scale=dpi/72;words=[]
        for w in page_words:
            words.append(dict(text=w['text'],x=(w['x0']+w['x1'])*.5*scale-origin[0],y=(w['top']+w['bottom'])*.5*scale-origin[1]))
        left,top,right,bottom=roi;width=right-left;height=bottom-top
        for axis in ['x','y']:
            band=[w for w in words if (left-width*.08<=w['x']<=right+width*.08 and bottom-4<=w['y']<=bottom+max(35,height*.15))] if axis=='x' else [w for w in words if left-max(65,width*.14)<=w['x']<=left+3 and top-15<=w['y']<=bottom+4]
            text=' '.join(w['text'] for w in sorted(band,key=lambda w:(w['y'],w['x'])))
            label=time_axis_label(text)
            if label:
                unit,kind,assumed=label
                ticks=[[w[axis],float(w['text'])] for w in band if re.fullmatch(r'-?\d+(?:\.\d+)?',w['text'])]
                found.append(candidate(axis,unit,ticks,'source_pdf_axis_words',kind=kind,assumed=assumed))
    if report.get('measurement_domain')=='time' and report.get('printed_y_unit') in ('s','ms') and report.get('printed_y_ticks'):
        offset=(prov.get('panel_crop_in_figure_px') or [0,0])[1]
        explicit=[axis for axis in found if axis['axis']=='y' and not axis.get('travel_time_assumed')]
        kind=explicit[0]['travel_time_kind'] if explicit else 'twt'
        if len({axis['travel_time_kind'] for axis in explicit})>1:
            return dict(type='unknown',reason='原图单双程走时标注冲突，请核对。')
        ticks=[[position-offset,value] for position,value in report['printed_y_ticks']]
        return candidate('y',report['printed_y_unit'],ticks,'source_pdf_panel_time_ticks',
                         kind=kind,assumed=not explicit,minimum=2)
    if found:
        signatures={(r['axis'],r['unit']) for r in found}
        if len(signatures)>1:return dict(type='unknown',reason='时间轴方向或单位的读取结果冲突，请核对。')
        explicit=[axis for axis in found if not axis.get('travel_time_assumed')]
        if len({axis['travel_time_kind'] for axis in explicit})>1:
            return dict(type='unknown',reason='原图单双程走时标注冲突，请核对。')
        return max(explicit or found,key=lambda r:(r['calibrated'],r['source']=='source_pdf_axis_words',len(r['ticks_px'])))
    if report.get('accepted_scale') or report.get('depth_unit_km_confirmed') or graph.get('calibration',{}).get('physical_calibrated'):
        return dict(type='distance',source='length_axis_or_depth_calibration',reason='已识别长度/深度依据；横向距离是否标定仍以点表x_type为准。')
    return dict(type='unknown',source='insufficient_axis_evidence',reason='未读到足够的轴单位，不能按图形外观猜时间或距离。')
