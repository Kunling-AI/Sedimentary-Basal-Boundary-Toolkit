"""Classify axes from actual axis labels; stage ages are never travel time."""
import re
from .results import read_json
from .time_depth import parse_ticks


def time_unit(text):
    if re.search(r"\bOWT\b|one[ -]?way|单程",text,re.I):return None
    if not re.search(r'\bTWT\b|\bTWTT\b|two[ -]?way|travel\s*time|双程|传播时间|\btime\b',text,re.I):return None
    if re.search(r'\bms\b|millisecond|毫秒',text,re.I):return 'ms'
    if re.search(r'\bs\b|\bsec(?:onds?)?\b|秒',text,re.I):return 's'
    return None


def candidate(axis,unit,ticks,source):
    result=dict(type='time',axis=axis,unit=unit,travel_time_kind='twt',source=source,ticks_px=ticks,calibrated=False)
    try:
        ticks,fit,error=parse_ticks(ticks,minimum=3);result.update(ticks_px=ticks,linear_fit=fit,fit_max_error=error,calibrated=True)
    except ValueError as exc:result['reason']=str(exc)
    return result


def detect(source,graph,page_words=None):
    config=read_json(source/'job.json') if (source/'job.json').is_file() else {}
    report=config.get('automatic_calibration') or (read_json(source/'run_metadata.json').get('automatic_calibration',{}) if (source/'run_metadata.json').is_file() else {})
    prov=config.get('image_provenance',{});found=[]
    for patch in report.get('patches',[]):
        if patch.get('kind')!='unit':continue
        unit=time_unit(patch.get('text',''))
        if not unit:continue
        offset=(prov.get('panel_crop_in_figure_px') or [0,0])[1]
        ticks=[[float(p[0])-offset,float(p[1])] for p in report.get('depth_ticks_read',[])]
        found.append(candidate('y',unit,ticks,'axis_label_ocr'))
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
            unit=time_unit(text)
            if unit:
                ticks=[[w[axis],float(w['text'])] for w in band if re.fullmatch(r'-?\d+(?:\.\d+)?',w['text'])]
                found.append(candidate(axis,unit,ticks,'source_pdf_axis_words'))
    if found:
        signatures={(r['axis'],r['unit']) for r in found}
        if len(signatures)>1:return dict(type='unknown',reason='时间轴方向或单位的读取结果冲突，请核对。')
        return max(found,key=lambda r:(r['calibrated'],r['source']=='source_pdf_axis_words',len(r['ticks_px'])))
    if report.get('accepted_scale') or report.get('depth_unit_km_confirmed') or graph.get('calibration',{}).get('physical_calibrated'):
        return dict(type='distance',source='length_axis_or_depth_calibration',reason='已识别长度/深度依据；横向距离是否标定仍以点表x_type为准。')
    return dict(type='unknown',source='insufficient_axis_evidence',reason='未读到足够的轴单位，不能按图形外观猜时间或距离。')
