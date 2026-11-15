"""Coarse, auditable scale-and-anchor estimate for the supplied Yu Fig1b.

One regional landmark + printed scale + approximate north-up orientation.
This is deliberately NOT an affine fit, independent-control validation or GNSS.
The 50 km allowance is a conservative display warning, not a confidence interval.
"""
import math
from .reference_selection import select_references,yu_candidates

LEGACY_VERSION='regional-scale-anchor-v1'
VERSION='regional-scale-anchor-v3-map-endpoints'
SUPERSEDED_VERSIONS=(LEGACY_VERSION,'regional-scale-anchor-v2-precision3')
METHOD='regional_map_scale_anchor_estimate'
QUALITY='regional_sketch_estimate'
PDF_SHA='b1814def40c8f26ed3f48460736722608aa674b464e60e2052f226adb178d634'
REFERENCE_URL='https://www.researchsquare.com/article/rs-3507638/v1'
REFERENCE_IMAGE='https://assets-eu.researchsquare.com/files/rs-3507638/v1/39bfc6df7b415cec56052ef2.jpg'


def regional_sketch_route(pdf_sha256,profile,figure):
    if pdf_sha256!=PDF_SHA or str(profile).casefold()!='fig9' or str(figure).casefold()!='fig9':
        return None
    # Cui et al. (2023), Fig1c, 1966x1285 original image. 125/126 E at
    # x=1008/1376; 30/29 N at y=427/846. Haijiao NE salient at (1140,267).
    lon0=125+(1140-1008)/368
    lat0=30+(427-267)/419
    metres_per_pixel=40000/90  # Supplied Yu Fig1b bar from (548,49) to (638,49).
    route=[]
    picks=[('start',313,221,238.8,284.6),('end',591,382,405.3,381.2)]
    for order,(role,x,y,pdf_x,pdf_y) in enumerate(picks):
        east=(x-400)*metres_per_pixel
        north=(152-y)*metres_per_pixel
        lon=lon0+math.degrees(east/(6371000*math.cos(math.radians(lat0))))
        lat=lat0+math.degrees(north/6371000)
        route.append(dict(point_order=order,point_role=role,longitude_deg_e=round(lon,6),latitude_deg_n=round(lat,6),
                          x=pdf_x,y=pdf_y,estimated_registration_error_m=50000))
    evidence=dict(model=VERSION,source_figure='Fig1b',profile_figure='Fig9',source_pdf_sha256=PDF_SHA,
        supplied_image_sha256='f18331b05e46660b9c7619c00c60912d2533b4c985945a758f763c1dbb58f2e9',
        source_image_size=[798,774],source_anchor_px=[400,152],anchor_feature='Haijiao uplift northeastern salient',
        reference_url=REFERENCE_URL,reference_image_url=REFERENCE_IMAGE,
        reference_image_sha256='4c92e71f0d9dd3def3bda927fa98414efffb7119ae8d1721d40dd641e97f71d9',
        reference_status='author_preprint_not_peer_reviewed',reference_figure='Fig1c',reference_image_size=[1966,1285],
        reference_anchor_px=[1140,267],anchor_longitude_deg_e=lon0,anchor_latitude_deg_n=lat0,
        reference_ticks=dict(longitude=[[1008,125],[1376,126]],latitude=[[427,30],[846,29]]),
        scale_bar_px=[[548,49],[638,49]],scale_bar_km=40,metres_per_pixel=metres_per_pixel,
        orientation='approximately_north_up',independent_anchor_count=1,
        source_route_px=[[313,221],[591,382]],sketch_length_km=round(math.hypot(278,161)*metres_per_pixel/1000,1),
        calculation_decimal_places=6,minimum_output_decimal_places=3,
        uncertainty_allowance_m=50000,absolute_position_accuracy_m=None,geographic_interpolation=False,
        endpoint_scope='regional_map_endpoints',extent_match_required=False,
        reference_selection=select_references('Basement distribution after Jiang et al. (2020).','',yu_candidates()),
        limitations=['共同构造边界为概化示意，单个区域锚点不构成独立多点配准。',
                    '原图没有经纬网；近似采用北向上及40 km比例尺。',
                    '50 km为保守提示范围，不是统计置信度或原始航迹精度。'])
    return dict(method=METHOD,page=2,route_points=route,evidence=evidence,datum='regional_reference_sketch',
                coordinate_crs='approximate_longitude_latitude_degrees',geometry_acceptable=True,
                estimated_registration_error_m=50000,coordinate_quality=QUALITY,point_interpolation=None)
