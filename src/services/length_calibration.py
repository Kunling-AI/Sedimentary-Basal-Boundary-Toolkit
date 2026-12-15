"""Reviewed in-panel numeric anchors for the distance and depth axes."""
from PIL import Image,ImageDraw
from .time_depth import parse_ticks
from .results import read_json


def reviewed_depth(payload,source):
    unit=payload.get('depth_unit')
    if unit not in ('m','km'):raise ValueError('请选择原图深度刻度的单位：米或千米。')
    ticks,fit,error=parse_ticks(payload.get('depth_ticks_px'))
    if fit[0]<=0:raise ValueError('深度须随图像y向下增加；请检查刻度顺序与正负方向。')
    image=next((source/n for n in ['input.png','source_preview.png'] if (source/n).is_file()),None)
    if image:
        with Image.open(image) as im:
            if any(not 0<=t[0]<im.height for t in ticks):raise ValueError('刻度像素y超出本剖面原图高度；不能使用整张图的像素坐标。')
    divisor=1000 if unit=='m' else 1
    return dict(source='user_reviewed_depth_ticks',unit=unit,ticks_px=ticks,linear_fit_km=[v/divisor for v in fit],fit_max_error=error,
                evidence=str(payload.get('depth_evidence','')).strip()[:2000],coordinate_space='section_original_pixels',output_unit='km')


def reviewed_distance(payload,source):
    unit=payload.get('distance_unit')
    if unit not in ('m','km'):raise ValueError('请选择原图横轴的米或千米单位。')
    ticks,fit,error=parse_ticks(payload.get('distance_ticks_px'))
    image=next((source/name for name in ('input.png','source_preview.png') if (source/name).is_file()),None)
    if image:
        with Image.open(image) as panel:
            if any(not 0<=x<panel.width for x,_ in ticks):raise ValueError('距离刻度像素 x 超出本剖面图宽度，请使用本面板的局部像素坐标。')
    divisor=1000 if unit=='m' else 1
    return dict(source='user_reviewed_distance_ticks',unit=unit,ticks_px=ticks,linear_fit_km=[value/divisor for value in fit],
                zero_px=-fit[1]/fit[0],fit_max_error=error,coordinate_space='section_original_pixels',output_unit='km')


def review_image(source,target,calibration=None):
    """Retain the full figure margins/shared scale, plus local y for each anchor."""
    cfg=read_json(source/'job.json') if (source/'job.json').is_file() else {};prov=cfg.get('image_provenance',{})
    name=prov.get('source_name','');crop=prov.get('panel_crop_in_figure_px');roi=cfg.get('roi_px')
    path=source.parent/name
    if not name or not crop or not roi or not path.is_file() or path.parent.resolve()!=source.parent.resolve():return False
    with Image.open(path) as image:
        image=image.convert('RGB');draw=ImageDraw.Draw(image)
        box=[crop[0]+roi[0],crop[1]+roi[1],crop[0]+roi[2],crop[1]+roi[3]]
        draw.rectangle(box,outline='#008ca0',width=2)
        for y,value in (calibration or {}).get('ticks_px',[]):
            fy=crop[1]+y;draw.line([(max(0,box[0]-90),fy),(box[0]+min(180,box[2]-box[0]),fy)],fill='#cc188e',width=2)
            text=f"local y={y:g}; depth={value:g} {(calibration or {}).get('unit','')}"
            draw.text((box[0]+10,fy+4),text,fill='#a70072',stroke_width=1,stroke_fill='white')
        image.save(target)
    return True


def completeness(rows,axis,record,navigation=None):
    depth=sum(r.get('depth_km','') not in ('',None) for r in rows)
    geo=sum(r.get('longitude_deg_e','') not in ('',None) and r.get('latitude_deg_n','') not in ('',None) for r in rows)
    above=sum(float(r['depth_km'])<0 for r in rows if r.get('depth_km','') not in ('',None))
    if depth==len(rows):reason=''
    elif axis.get('type')=='time':reason='尚未完成时深转换，或声速曲线未覆盖这些点。'
    else:reason='深度刻度或单位尚未核对通过；横向比例尺缺失不影响单独标定深度。'
    nav_reason=('全部起点、终点和拐点已核对并写入对应行；普通点经纬度留空。' if (navigation or {}).get('complete') else
                '测线路线缺少起点或终点，请先在海图定位中补齐。' if (navigation or {}).get('status')=='endpoint_missing' else
                '路线已有坐标；本剖面已对应 '+str((navigation or {}).get('bound_vertex_count',0))+' / '+str((navigation or {}).get('route_vertex_count',0))+' 个节点，需在海图定位面板完成对应核对。' if record else
                '尚未取得可验证的原始测线端点与转折点坐标，请打开海图定位。')
    return dict(point_count=len(rows),depth_populated_count=depth,depth_missing_count=len(rows)-depth,depth_above_zero_count=above,
                route_coordinate_populated_count=geo,depth_missing_reason=reason,
                navigation_complete=bool((navigation or {}).get('complete')),navigation_status=(navigation or {}).get('status') or ('route_vertices_bound' if geo else 'route_not_bound' if record else 'not_located'),
                navigation_reason=nav_reason)
