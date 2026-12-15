"""Fallback horizontal scale from a matched modern survey and section anchors."""
from math import asin, cos, hypot, isfinite, radians, sin, sqrt

from navigation.geometry import coordinate


METHOD = 'survey_route_geographic_scale_estimate'
EARTH_RADIUS_KM = 6371.0088


def segment_km(start, end):
    lon1, lat1 = map(radians, start)
    lon2, lat2 = map(radians, end)
    half_chord = hypot(sin((lat2-lat1)/2), sqrt(cos(lat1)*cos(lat2))*sin((lon2-lon1)/2))
    return 2 * EARTH_RADIUS_KM * asin(min(1., half_chord))


def geographic_scale(record, navigation, markers, origin, frame=None):
    route = (record or {}).get('route_points') or []
    missing = '未识别到原图水平比例尺。'
    if navigation.get('approximate'):
        return None, missing+'区域示意图不能确定本剖面的实际测线长度，里程留空。'
    if len(route)<2 or [p.get('point_role') for p in route] != ['start', *(['turn']*(len(route)-2)), 'end']:
        return None, missing+'请在「经纬度」页补齐同一测线的起点、终点和已知拐点，里程暂留空。'
    try:
        vertices = [coordinate(p.get('longitude_deg_e'), p.get('latitude_deg_n')) for p in route]
    except ValueError:
        return None, missing+'测线经纬度无效，无法估算。'
    segments = [segment_km(start,end) for start,end in zip(vertices,vertices[1:])]
    if not all(value>0 for value in segments):
        return None, missing+'测线存在重合坐标，请核对后再估算。'
    length = sum(segments)
    candidate = missing+f'按现代测线坐标估算长度约 {length:.3g} km；'
    if not origin:
        return None, candidate+'绘图区起算原点尚未确定，里程留空。'
    if not navigation.get('coordinates_validated') or not navigation.get('binding_coordinates_reviewed') or navigation.get('binding_method')!='user_reviewed_route_vertex_binding':
        if frame and frame[2]-frame[0]>=1 and navigation.get('coordinates_validated'):
            width=frame[2]-frame[0]
            candidate+=f'若当前绘图区全宽 {width:g} px 恰好覆盖整条测线，候选水平比例尺约 {length/width:.3g} km/px（未采用）。'
        return None, candidate+'请在「经纬度」页确认 S、E 对应本剖面的点；自动选出的最左、最右取点不能证明覆盖整条测线，暂不换算里程。'
    by_order = {p['route_order']:p['pixel_x'] for p in markers}
    if 0 not in by_order or len(route)-1 not in by_order:
        return None, candidate+'起点或终点尚未对应到本剖面，里程留空。'
    pixels = [by_order[i] for i in sorted(by_order)]
    span = abs(pixels[-1]-pixels[0]); direction = 1 if pixels[-1]>pixels[0] else -1
    if not all(isfinite(x) for x in pixels) or span<1 or any((b-a)*direction<=0 for a,b in zip(pixels,pixels[1:])):
        return None, candidate+'对应点的水平跨度不足或顺序矛盾，里程留空。'
    rate = length/span
    method = '仅有起终点，按两点间最短弧长估算；弯曲测线可能被低估。' if len(route)==2 else f'已沿 {len(route)-2} 个已知拐点逐段累加；未记录的弯曲可能使长度偏小。'
    notice = f'水平比例尺为经纬度估算值，非原图标尺：约 {length:.3g} km ÷ {span:.4g} px ≈ {rate:.3g} km/px。'+method+'仅在对应端点之间按现代测线长度均匀折算，不代表古测线实测长度；不改变深度或双程走时。'
    return dict(source=METHOD,is_estimate=True,unit='km',output_unit='km',coordinate_space='section_original_pixels',
                record_id=record['record_id'],reference_page=record.get('reference_page'),route_lon_lat=vertices,
                segment_km=segments,map_length_km=length,endpoint_x_px=[pixels[0],pixels[-1]],pixel_span=span,
                linear_fit_km=[rate,-origin[0]*rate],zero_px=origin[0],evidence=notice), notice
