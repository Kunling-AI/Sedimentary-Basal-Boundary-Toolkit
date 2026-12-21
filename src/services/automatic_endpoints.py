"""Bind profile extrema to existing, scoped survey endpoint coordinates.

Pixel extrema select rows only. They never generate or interpolate geography.
The caller admits only records matched to this job, paper, line and section.
"""
import math
from navigation.geometry import coordinate
from navigation import printed_grid

VERSION='automatic-profile-endpoints-v2'
METHOD='automatic_profile_extrema'


def extrema(choices):
    values=[p for p in choices if all(isinstance(p.get(k),(int,float)) and not isinstance(p[k],bool) and math.isfinite(p[k]) for k in ('pixel_x','pixel_y'))]
    if len(values)<2:return []
    low=min(p['pixel_x'] for p in values);high=max(p['pixel_x'] for p in values)
    if high-low<1e-7:return []
    # Tied x samples retain trace/table order, not a preference for deeper y.
    return [next(p for p in values if p['pixel_x']==low),next(p for p in reversed(values) if p['pixel_x']==high)]


def binding(choices,record,frame=None):
    pair=extrema(choices);route=record.get('route_points',[]) if record else []
    result=dict(algorithm=VERSION,method=METHOD,record_id=record.get('record_id') if record else None,
                assignments=[],endpoints=[],coordinates_reviewed=False,source_validated=False,
                status='georeference_missing',coordinate_source='matched_survey_record',geographic_interpolation=False,
                coordinate_quality=record.get('coordinate_quality') if record else None,
                estimated_registration_error_m=record.get('estimated_registration_error_m') if record else None)
    if not pair:result['status']='profile_extrema_missing';return result
    valid_source=bool(record and record.get('geometry_acceptable') and (
        record.get('review_status') in ('user_reviewed_chart_measurement','user_reviewed_registration_estimate')
        or record.get('review_status')=='automatic_published_evidence' and record.get('automatic_evidence_validated') is True))
    result['source_validated']=valid_source
    for pick,role in zip(pair,('start','end')):
        endpoint=dict(pick,point_role=role,longitude_deg_e=None,latitude_deg_n=None,status='georeference_missing')
        if record and record.get('coordinate_quality')==printed_grid.QUALITY:
            # The first visible sediment may start far inside the section.
            # A clipped trace must never stand in for a full survey endpoint.
            if not frame or abs(pick['pixel_x']-frame[0 if role=='start' else 2])>max(3,.01*(frame[2]-frame[0])):
                endpoint['status']='survey_endpoint_outside_trace'
                result['endpoints'].append(endpoint)
                result['status']='survey_endpoint_outside_trace'
                continue
        indices=[i for i,p in enumerate(route) if p.get('point_role')==role]
        if valid_source and len(indices)==1:
            order=indices[0];p=route[order]
            try:lon,lat=coordinate(p.get('longitude_deg_e'),p.get('latitude_deg_n'))
            except ValueError:pass
            else:
                endpoint.update(longitude_deg_e=lon,latitude_deg_n=lat,status='located')
                result['assignments'].append(dict(route_order=order,point_id=pick['point_id'],node_id=pick['node_id']))
        result['endpoints'].append(endpoint)
    if result['assignments']:result['status']='complete' if len(result['assignments'])==2 else 'endpoint_coordinate_missing'
    return result
