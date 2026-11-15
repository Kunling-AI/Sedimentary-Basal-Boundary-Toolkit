"""Geometry helpers for Fig.9e; the default CLI now runs validated v2.

The scan functions are reusable. PDF page/Form selection, panel geometry and
calibration are configured for this example. Requires extract_fig9e.py beside
this file, plus numpy, Pillow and pypdf. No fill or stroke RGB values are used
to select the boundary. A JPEG-only input still needs a cleaned boundary mask;
raw pixels containing faults, labels or a frame must not be scanned directly.
"""
from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from pypdf import PdfReader

spec = importlib.util.spec_from_file_location(
    'figure_utils', Path(__file__).with_name('extract_fig9e.py'))
utils = importlib.util.module_from_spec(spec)
spec.loader.exec_module(utils)


def layer_geometry_mask(paths, panel, width, height, scale=16,
                        min_area_fraction=.001):
    """Union large filled polygons inside the panel, without reading RGB.

    Filled typography is small in this figure. Faults and frame are strokes.
    This geometry filter is a figure preparation step, not a universal
    lithostratigraphic classifier. Other figures may require explicit masks.
    """
    im = Image.new('1', (math.ceil(width*scale)+2, math.ceil(height*scale)+2))
    draw = ImageDraw.Draw(im)
    minimum_area = (panel[2]-panel[0])*(panel[3]-panel[1])*min_area_fraction
    included = []
    for path in paths:
        if path['paint_op'] not in ('f','f*','B','B*','b','b*'):
            continue
        for index, sub in enumerate(path['subpaths']):
            v = np.asarray(sub['points'], dtype=float)
            if len(v) < 3:
                continue
            x, y = v.T
            area = abs(np.dot(x,np.roll(y,1))-np.dot(y,np.roll(x,1)))/2
            if (x.min()<panel[0]-1 or x.max()>panel[2]+1 or
                    y.min()<panel[1]-1 or y.max()>panel[3]+1 or
                    area<minimum_area):
                continue
            draw.polygon([(a*scale,b*scale) for a,b in v], fill=1)
            included.append({'path_id':path['path_id'], 'subpath_id':index,
                             'area_form_units_squared':float(area)})
    if not included:
        raise ValueError('No layer geometry found; prepare the panel and exclusion masks.')
    return np.asarray(im), scale, included


def prepare_valid_boundaries(paths, panel, width, height):
    """Remove annotations, interior contacts and steep fault strokes by geometry.

    A candidate must touch the union of the layers from below. This is a binary
    occupancy check: all layer fills share one label, regardless of their RGB.
    Geometry thresholds need review for steep, folded or unfilled drawings.
    """
    mask, scale, included = layer_geometry_mask(paths,panel,width,height)
    selected = []
    for path in paths:
        if path['paint_op'] not in ('S','s','B','B*','b','b*'):
            continue
        for index, sub in enumerate(path['subpaths']):
            v = np.asarray(sub['points'], dtype=float)
            if len(v)<2:
                continue
            span = float(np.ptp(v[:,0]))
            if (v[:,0].min()<panel[0]-.5 or v[:,0].max()>panel[2]+.2 or
                    v[:,1].min()<panel[1] or v[:,1].max()>panel[3] or
                    span<1 or np.min(np.diff(v[:,0]))<-1e-6):
                continue
            # Here faults are long, steep strokes; do not assume this for all papers.
            if abs(v[-1,1]-v[0,1])/span>3:
                continue
            xx = np.linspace(v[0,0],v[-1,0],83)[2:-2]
            yy = np.interp(xx,v[:,0],v[:,1])
            scores = []
            for offset in (.25,.4,.6,.9):
                ix = np.rint(xx*scale).astype(int)
                above = np.rint((yy-offset)*scale).astype(int)
                below = np.rint((yy+offset)*scale).astype(int)
                scores.append(float((mask[above,ix]&~mask[below,ix]).mean()))
            support = max(scores)
            if support>=.85:
                selected.append({'path_id':path['path_id'], 'subpath_id':index,
                                 'geometry_support':support,
                                 'points_form':v.tolist()})
    selected.sort(key=lambda s:s['points_form'][0][0])
    for index, segment in enumerate(selected,1):
        segment['source_segment_id']=f'S{index:02d}'
    if not selected:
        raise ValueError('No valid basal edges found; revise masks and geometry filters.')
    return selected, mask, scale, included


def vector_first_intersection(boundaries, x, bottom_y, top_y):
    """Scan up: return the largest y among valid vector intersections.

    Supports multiple intersections and nonmonotone polylines. At an exactly
    vertical edge, the deepest endpoint is the first encounter. The input
    boundaries must already have faults, frame and annotations removed.
    """
    hits={}
    for source in boundaries:
        v=np.asarray(source['points_form'],dtype=float)
        for a,b in zip(v[:-1],v[1:]):
            if x<min(a[0],b[0])-1e-9 or x>max(a[0],b[0])+1e-9:
                continue
            if abs(b[0]-a[0])<1e-10:
                if abs(x-a[0])>1e-9:
                    continue
                y=max(a[1],b[1])
            else:
                t=(x-a[0])/(b[0]-a[0])
                y=a[1]+t*(b[1]-a[1])
            if top_y-1e-9<=y<=bottom_y+1e-9:
                # Two adjacent flattened edges may meet at one vertex: count
                # that geometric intersection once for each source boundary.
                key=(source['path_id'],source['subpath_id'],round(float(y),8))
                hits[key]=(float(y),source)
    if not hits:
        return None
    y,source=max(hits.values(),key=lambda hit:hit[0])
    return {'x':float(x),'y':y,'source':source,'intersection_count':len(hits)}


def layer_outline_sources(paths,included):
    """Closed layer outlines retain steep outer edges that coincide with faults.

    A fault tail outside the layers is absent from this collection. The union's
    deepest outline intersection is the lower envelope, regardless of slope.
    """
    result=[]
    for item in included:
        path=paths[item['path_id']]
        points=[list(p) for p in path['subpaths'][item['subpath_id']]['points']]
        if points[-1]!=points[0]:
            points.append(points[0])
        result.append({'path_id':item['path_id'],'subpath_id':item['subpath_id'],
                       'source_segment_id':f"L{item['path_id']:03d}_{item['subpath_id']}",
                       'geometry_support':None,'source_kind':'layer_outer_outline',
                       'points_form':points})
    return result


def first_valid_hit(boundaries,outlines,x,bottom_y,top_y):
    # The layer footprint supplies the geometric first encounter. Where its
    # outline and the original stroke coincide, keep the cleaner stroke center.
    layer_hit=vector_first_intersection(outlines,x,bottom_y,top_y)
    stroke_hit=vector_first_intersection(boundaries,x,bottom_y,top_y)
    if layer_hit is None:
        return stroke_hit
    if stroke_hit is not None and abs(stroke_hit['y']-layer_hit['y'])<=.25:
        return stroke_hit
    return layer_hit


def raster_first_intersections(valid_boundary_mask, excluded_mask=None):
    """Return one bottom-up first pixel per column of a PREPARED binary mask.

    NaN means no usable intersection. This intentionally does not infer a
    boundary from arbitrary colors or automatically classify black faults.
    Rows increase downward; nearest encountered ink is the lower stroke edge.
    A raster workflow should subsequently refine its position to stroke center.
    """
    valid=np.asarray(valid_boundary_mask,dtype=bool).copy()
    if valid.ndim!=2:
        raise ValueError('Boundary mask must be two dimensional.')
    if excluded_mask is not None:
        excluded=np.asarray(excluded_mask,dtype=bool)
        if excluded.shape!=valid.shape:
            raise ValueError('Exclusion mask must have the same dimensions.')
        valid &= ~excluded
    has_hit=valid.any(axis=0)
    result=np.full(valid.shape[1],np.nan)
    result[has_hit]=valid.shape[0]-1-np.argmax(valid[::-1,has_hit],axis=0)
    return result


FIELDS=['polyline_id','point_id','pixel_x','pixel_y','distance_km','depth_km',
        'depth_m','form_x','form_y','source_segment_id','source_path_id',
        'source_subpath_id','point_kind','incoming_edge_kind','connector_id',
        'intersection_count','geometry_support']


def hit_row(hit,cal,kind='vertical_first_intersection'):
    x,y=hit['x'],hit['y']; tf=cal['form_to_screenshot']; source=hit['source']
    s=(x-cal['form_left_x'])*cal['distance_km_per_form_unit']
    z=(y-cal['form_zero_depth_y'])*cal['depth_km_per_form_unit']
    return {'polyline_id':'C01','point_id':'','pixel_x':round(x*tf['sx']+tf['tx'],5),
            'pixel_y':round(y*tf['sy']+tf['ty'],5),'distance_km':round(s,7),
            'depth_km':round(z,7),'depth_m':round(z*1000,3),'form_x':round(x,9),
            'form_y':round(y,9),'source_segment_id':source['source_segment_id'],
            'source_path_id':source['path_id'],'source_subpath_id':source['subpath_id'],
            'point_kind':kind,'incoming_edge_kind':'','connector_id':'',
            'intersection_count':hit['intersection_count'],
            'geometry_support':(round(source['geometry_support'],5)
                                if source['geometry_support'] is not None else '')}


def write_table(path,rows,fields):
    with path.open('w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=fields,extrasaction='ignore')
        writer.writeheader(); writer.writerows(rows)


def connect_hits(rows,cal,max_step_km=.1):
    """Keep one ordered first-hit envelope and explicitly construct gap links."""
    output=[]; connections=[]
    for row in rows:
        previous=output[-1] if output else None
        changed=previous and previous['source_segment_id']!=row['source_segment_id']
        if changed:
            connector=f'F{len(connections)+1:02d}'
            ds=row['distance_km']-previous['distance_km']
            dz=row['depth_km']-previous['depth_km']
            steps=max(1,math.ceil(math.hypot(ds,dz)/max_step_km))
            a=np.array([previous['form_x'],previous['form_y']]); b=np.array([row['form_x'],row['form_y']])
            connections.append({'connector_id':connector,
                                'from_source':previous['source_segment_id'],
                                'to_source':row['source_segment_id'],
                                'start_distance_km':previous['distance_km'],
                                'end_distance_km':row['distance_km'],
                                'start_depth_km':previous['depth_km'],
                                'end_depth_km':row['depth_km'],
                                'method':'straight join between adjacent first-hit runs',
                                'interior_point_count':steps-1})
            empty={'source_segment_id':'','path_id':'','subpath_id':'','geometry_support':0}
            for k in range(1,steps):
                p=a+(b-a)*k/steps
                extra=hit_row({'x':p[0],'y':p[1],'source':empty,'intersection_count':''},cal,
                              'constructed_connection')
                extra.update({'geometry_support':'','incoming_edge_kind':'constructed_connection',
                              'connector_id':connector,'point_id':len(output)+1})
                output.append(extra)
            row=dict(row,incoming_edge_kind='constructed_connection',connector_id=connector)
        else:
            row=dict(row,incoming_edge_kind='start' if not output else 'first_hit_boundary')
        row['point_id']=len(output)+1
        output.append(row)
    return output,connections


def _legacy_main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pdf',required=True,type=Path)
    parser.add_argument('--image',required=True,type=Path)
    parser.add_argument('--out',type=Path,default=Path(__file__).with_name('bottom_up'))
    parser.add_argument('--step-px',type=float,default=1)
    args=parser.parse_args()
    if args.step_px<=0:
        parser.error('--step-px must be positive')
    out=args.out.resolve(); out.mkdir(parents=True,exist_ok=True)
    reader=PdfReader(args.pdf)
    form=reader.pages[8]['/Resources']['/XObject']['/I10'].get_object()
    paths=utils.parse_form(form,reader)
    image=Image.open(args.image).convert('RGB')
    cal=utils.calibrate(paths,image)
    boundaries,mask,scale,fills=prepare_valid_boundaries(
        paths,utils.PANEL,utils.FIGURE_WIDTH,utils.FIGURE_HEIGHT)
    outlines=layer_outline_sources(paths,fills)
    for source in boundaries:
        source['points_form']=utils.clip_left(source['points_form'],cal['form_left_x']).tolist()
    tf=cal['form_to_screenshot']
    left=cal['form_left_x']*tf['sx']+tf['tx']
    right=utils.PANEL[2]*tf['sx']+tf['tx']
    # Regular image columns. Include the left frame at its fractional location.
    pxs=np.unique(np.r_[left,np.arange(math.ceil(left),math.floor(right)+1,args.step_px)])
    raw=[]; hits=[]
    for index,px in enumerate(pxs,1):
        x=(px-tf['tx'])/tf['sx']
        hit=first_valid_hit(boundaries,outlines,x,utils.PANEL[3],utils.PANEL[1])
        if hit is None:
            raw.append({'trace_id':index,'pixel_x':round(float(px),5),
                        'distance_km':round((x-cal['form_left_x'])*cal['distance_km_per_form_unit'],7),
                        'status':'no_valid_intersection'})
        else:
            row=hit_row(hit,cal)
            raw.append(dict(row,trace_id=index,status='first_intersection'))
            hits.append(hit)
    # Extra vertical rays at source endpoints retain fault breaks more exactly.
    event_xs=[s['points_form'][i][0] for s in boundaries for i in (0,-1)]
    # Retain the actual geometric right end, even when it is a steep outer edge
    # rather than a grey/white stratigraphic stroke.
    event_xs.append(max(p[0] for source in outlines for p in source['points_form']))
    all_xs=np.unique(np.r_[[h['x'] for h in hits],event_xs])
    observed=[]
    for x in all_xs:
        hit=first_valid_hit(boundaries,outlines,x,utils.PANEL[3],utils.PANEL[1])
        if hit is not None:
            kind='endpoint_ray_first_intersection' if any(abs(x-e)<1e-9 for e in event_xs) else 'vertical_first_intersection'
            if hit['source'].get('source_kind')=='layer_outer_outline':
                kind='layer_outer_outline_first_intersection'
            observed.append(hit_row(hit,cal,kind))
    continuous,connections=connect_hits(observed,cal)
    write_table(out/'first_intersection_columns.csv',raw,['trace_id','status']+FIELDS[2:])
    write_table(out/'bottom_continuous.csv',continuous,FIELDS)
    write_table(out/'connections.csv',connections,list(connections[0]) if connections else ['connector_id'])
    # Read physical coordinates back from the export before overlaying.
    with (out/'bottom_continuous.csv').open(encoding='utf-8-sig') as stream:
        exported=[dict(r,segment_id=r['polyline_id']) for r in csv.DictReader(stream)]
    groups=utils.from_export(exported,cal)
    utils.overlay(image,groups,out/'bottom_overlay.png')
    utils.overview_svg(groups,cal,out/'bottom_depth.svg')
    mapped=[dict(r,source_segment_id=r['source_segment_id'],
                 incoming_edge_kind=r['incoming_edge_kind']) for r in exported]
    utils.review_html(image,groups,cal,out/'bottom_review.html',mapped)
    page=(out/'bottom_review.html').read_text(encoding='utf-8')
    page=page.replace('灰色 / 白色边界','从下向上逐道首交点')
    page=page.replace('青色线来自已导出的坐标表反算，包含 22 处断层两侧端点的直线连接。',
                      '青色线来自逐道首交点坐标表反算；来源切换处的连接边为显式插值。')
    page=page.replace('fig9e_bottom_reviewed.csv','bottom_up_reviewed.csv')
    (out/'bottom_review.html').write_text(page,encoding='utf-8')
    # Show only the prepared candidates, including excluded annotation locations.
    candidate_image=Image.new('RGB',image.size,'white'); draw=ImageDraw.Draw(candidate_image)
    draw.line([(r['pixel_x'],r['pixel_y']) for r in observed],fill='black',width=2)
    candidate_image.save(out/'prepared_boundary_mask.png')
    metadata={'algorithm':'vertical bottom-up first intersection of prepared valid boundaries',
              'uses_fill_or_stroke_rgb_for_selection':False,
              'scan_axis':'vertical, image y decreases while scanning upward',
              'step_pixels':args.step_px,'regular_trace_count':len(raw),
              'regular_detected_count':len(hits),'regular_missing_count':len(raw)-len(hits),
              'source_boundary_count':len(boundaries),'layer_polygon_count':len(fills),
              'outer_outline_source_count':len(outlines),
              'outer_outline_first_hit_count':sum(r['point_kind']=='layer_outer_outline_first_intersection' for r in observed),
              'observed_point_count_including_endpoint_rays':len(observed),
              'continuous_point_count':len(continuous),'constructed_connection_count':len(connections),
              'constructed_point_count':sum(r['point_kind']=='constructed_connection' for r in continuous),
              'distance_range_km':[min(r['distance_km'] for r in continuous),max(r['distance_km'] for r in continuous)],
              'depth_range_km':[min(r['depth_km'] for r in continuous),max(r['depth_km'] for r in continuous)],
              'preparation':{'method':'union of large panel-local filled polygons and outer basal strokes',
                             'minimum_polygon_area_fraction':.001,
                             'minimum_candidate_x_span_form_units':1,
                             'maximum_absolute_endpoint_slope':3,
                             'minimum_binary_occupancy_contact_support':.85},
              'calibration':cal,'source_boundaries':boundaries,'included_layer_polygons':fills,
              'fallback_layer_outlines':outlines,
              'source_pdf':str(args.pdf.resolve()),'source_pdf_sha256':utils.sha256(args.pdf),
              'source_image':str(args.image.resolve()),'source_image_sha256':utils.sha256(args.image),
              'geographic_start':{'longitude':None,'latitude':None},
              'limits':['The scan recovers the deepest visible valid edge, not an arbitrary named horizon.',
                        'One vertical first hit cannot retain shallower overlapping branches.',
                        'Steep outer edges remain eligible through layer outlines; standalone fault tails are excluded.',
                        'No intersection remains blank in the raw table; end gaps are not extrapolated.',
                        'Constructed links are separate from detected points; faults are not raw hits.',
                        'Raster-only inputs require grayscale edge preparation and explicit exclusion masks.']}
    (out/'metadata.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in metadata.items() if k.endswith('_count') or k.endswith('_km')},indent=2))


def main():
    parser=argparse.ArgumentParser(description='All crossings with sediment-interface validation and nearest linking.')
    parser.add_argument('--pdf',required=True,type=Path);parser.add_argument('--image',required=True,type=Path)
    parser.add_argument('--out',type=Path,default=Path(__file__).resolve().parent/'results')
    parser.add_argument('--step-px',type=float,default=1);args=parser.parse_args()
    out=args.out.resolve();out.mkdir(parents=True,exist_ok=True)
    job=out/'job.json'
    job.write_text(json.dumps({'name':'Yu2026_Fig9e_v2','mode':'yu-fig9e','pdf':str(args.pdf.resolve()),
                   'image':str(args.image.resolve()),'out':str(out),'step_px':args.step_px},ensure_ascii=False,indent=2),encoding='utf-8')
    from run_agent import run_job
    print(json.dumps(run_job(job),ensure_ascii=False,indent=2))


if __name__=='__main__':main()
