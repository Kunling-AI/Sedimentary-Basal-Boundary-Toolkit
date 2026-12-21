"""Recover visible, calibrated zero-depth runs at the two ends of a panel.

A top border alone is insufficient. The sediment mask must taper to it, and
the source ink must continue from that tip to the corresponding frame edge.
This is a derived geometry, never a change to the stored extraction or mask.
"""
from pathlib import Path
import math
import numpy as np
from PIL import Image

VERSION = 'observed-zero-ends-v2'
PREFIX = 'ZE_'
KIND = 'observed_zero_depth'
MIN_SPAN = 6


def zero_at_top(axis, spec, frame):
    """Require a calibrated vertical zero, not a crop or a time offset."""
    if not frame or len(frame) != 4:
        return False
    origin = axis.get('panel_origin_px') or frame[:2]
    if len(origin) != 2 or any(abs(a-b) > 1.e-6 for a, b in zip(origin, frame)):
        return False
    if axis.get('type') == 'time':
        if (not axis.get('calibrated') or axis.get('axis') != 'y'
                or axis.get('travel_time_kind') != 'twt'):
            return False
        fit = axis.get('linear_fit')
        ticks = axis.get('ticks_px') or []
    elif axis.get('type') == 'distance':
        depth = axis.get('depth_calibration') or {}
        fit = depth.get('linear_fit_km')
        ticks = depth.get('ticks_px') or []
        if not fit:
            return (spec.get('depth_method') == 'direct_depth'
                    and (spec.get('depth_km_per_px') or 0) > 0
                    and spec.get('depth_zero_px') == frame[1])
    else:
        return False
    if not fit or fit[0] <= 0 or abs(-fit[1] / fit[0] - frame[1]) > .75:
        return False
    return any(abs(y-frame[1]) <= .75 and abs(q) < 1.e-9 for y, q in ticks)


def _tip(fill, dark, level, excluded, first_x, first_y, fault):
    """Coordinates run inwards from one edge. Row 0 is the zero line."""
    height, width = fill.shape
    if first_x < MIN_SPAN or not 0 <= first_y <= 4 or height < 8:
        return None
    occupied = np.flatnonzero(fill.any(axis=0))
    if not len(occupied):
        return None
    a = int(occupied[0])
    if abs(a-first_x) > 2 or a < MIN_SPAN or a+8 >= width:
        return None
    # One or two thin columns followed by visibly increasing thickness.
    # A cropped bed, vertical scarp or text gap does not give a taper.
    wedge = fill[:, a:a+21]
    top = wedge.argmax(axis=0)
    bottom = height-1-wedge[::-1].argmax(axis=0)
    thickness = np.where(wedge.any(axis=0), bottom-top+1, 0)
    if (not 1 <= thickness[0] <= 4 or bottom[0] > 4
            or not wedge[:, :5].any(axis=0).all()
            or np.max(top[:5]) > 4 or np.max(bottom[:5]) > 10
            or np.count_nonzero((thickness[4:] >= thickness[0]+3)
                                & (top[4:] <= 4) & (bottom[4:] >= 5)) < 3):
        return None
    # Require ink on the actual reference row, never search for an unrelated
    # horizontal stroke elsewhere. Use the observed stroke width at this end.
    if not dark[0, :a].all() or excluded[0, :a+1].any():
        return None
    foot = 0
    while foot < 3 and np.mean(dark[foot+1, 2:a-2]) >= .90:
        foot += 1
    if foot == 3 or excluded[:foot+1, :a+1].any():
        return None
    # The frame guard often removes the first few pixels of a taper. The
    # lower stroke leaves row 'foot' BEFORE the first coloured mask column.
    lip = dark[foot+1:foot+4, :a].any(axis=0)
    excursion = np.flatnonzero(lip[3:])+3
    end = int(excursion[0]) if len(excursion) else a
    if len(excursion) and (excursion[-1] < a-3 or np.any(np.diff(excursion) > 1)):
        return None
    # A coloured fault can cover the descending black contact. The zero row
    # itself must still be continuous. Stop at the near edge of the stroke,
    # never extend the horizontal run down a fault or across a blank.
    if not len(excursion) and foot and first_y <= foot+1:
        touch = fault[foot:foot+3, a-3:a+1]
        columns = np.flatnonzero(touch.any(axis=0))
        if (len(columns) >= 2 and columns[-1] == 3 and np.all(np.diff(columns)==1)
                and touch[1:, -1].all() and np.all(np.diff(bottom[:4]) >= 1)
                and not excluded[:foot+3, a-3:a+1].any()):
            end = a-3+int(columns[0])
    # The outermost antialiased row can darken before the edge descends.
    # Trace that change at most three pixels back from the attached stroke.
    if foot and end > MIN_SPAN:
        normal = float(np.median(level[foot, 2:end-1]))
        for _ in range(3):
            if not dark[foot, end-1] or normal-float(level[foot, end-1]) < 55:
                break
            end -= 1
    if end < MIN_SPAN or a-end > 20 or end > first_x+1:
        return None
    if excluded[:max(foot+2, math.ceil(first_y)+1), end:a+1].any():
        return None
    if end == a and not dark[foot+1:foot+3, a:a+2].any() and not fill[0, a]:
        return None
    return min(float(end), first_x)


def complete(source, graph, frame, spec, axis_for_graph, spacing):
    if not frame or len(frame) != 4 or len(graph.get('nodes', [])) < 2:
        return graph
    if (graph.get('zero_depth_ends') or graph.get('exposed_basement_audit')
            or graph.get('deleted_node_ids') or any(n.get('manual_modified')
            or n['node_id'].startswith(PREFIX) for n in graph['nodes'])):
        return graph
    if not all(math.isfinite(x) and x == round(x) for x in frame):
        return graph
    left, top, right, bottom = map(int, frame)
    if left < 0 or top < 0 or bottom-top < 8 or right-left < 2*MIN_SPAN:
        return graph
    nodes = graph['nodes']
    limits = (min(n['pixel_x'] for n in nodes), max(n['pixel_x'] for n in nodes))
    sides = [(side, edge, direction, x) for side, edge, direction, x in
             [('L', left, 1, limits[0]), ('R', right, -1, limits[1])]
             if (x-edge)*direction >= MIN_SPAN]
    if not sides:
        return graph
    src = Path(source)
    original = next((src/n for n in ('input.png', 'source_preview.png') if (src/n).is_file()), None)
    mask = src/'sediment_region_mask.png'
    if not original or not mask.is_file() or not zero_at_top(axis_for_graph(), spec, frame):
        return graph
    with Image.open(original) as image, Image.open(mask) as region:
        if image.size != region.size or right >= image.width or bottom >= image.height:
            return graph
        crop = (left, top, right+1, bottom+1)
        fill = np.asarray(region.crop(crop).convert('L')) > 0
        # Only the strip immediately below the reference is needed for ink.
        strip = (left, top, right+1, min(bottom+1, top+12))
        rgb = np.asarray(image.crop(strip).convert('RGB'))
        level = rgb.max(axis=2)
        dark = (level < 210) & (np.ptp(rgb, axis=2) < 55)
        red = rgb[:,:,0].astype(np.int16)
        fault = (red >= 125) & (red-rgb[:,:,1] >= 55) & (red-rgb[:,:,2] >= 55)
        excluded = np.zeros_like(dark)
        exclusion = src/'auto_annotation_exclusion_mask.png'
        if exclusion.is_file():
            with Image.open(exclusion) as labels:
                if labels.size != image.size:
                    return graph
                excluded = np.asarray(labels.crop(strip).convert('L')) > 0

    added, edges, chains, spans = [], [], [], []
    for side, edge, direction, x in sides:
        anchors = [n for n in nodes if abs(n['pixel_x']-x) < 1.e-6]
        if len(anchors) != 1:
            continue
        anchor = anchors[0]
        distance = (x-edge)*direction
        y = anchor['pixel_y']-top
        end = _tip(fill[:, ::direction], dark[:, ::direction], level[:, ::direction],
                   excluded[:, ::direction], distance, y, fault[:, ::direction])
        if end is None:
            continue
        # Keep the exact end and tip. Reuse a real zero-line point at the tip.
        count = math.ceil(end/spacing)
        if len(nodes)+len(added)+count+1 > 150000:
            continue
        reuse = abs(distance-end) < .01 and abs(y) < .01
        ids = []
        for i in range(count+1-int(reuse)):
            key = f'{PREFIX}{side}_{i+1:05d}'
            ids.append(key)
            added.append(dict(node_id=key, pixel_x=edge+direction*end*i/count,
                              pixel_y=float(top), point_kind=KIND, export_point_id=f'z{side}{i+1:04d}',
                              manual_modified=False, needs_review=False, review_reasons=[],
                              polyline_id=PREFIX+side, source_segment_id=PREFIX+side))
        if reuse:
            ids.append(anchor['node_id'])
        # A nonzero flank is left intact. Its sloping connector must itself
        # be supported by source ink; no invented link across a blank gap.
        elif 0 <= distance-end <= 8 and y <= 4:
            count_checks = math.ceil(2*math.hypot(distance-end, y))+1
            cols = np.rint(np.linspace(end, distance, count_checks)).astype(int)
            rows = np.rint(np.linspace(0, y, count_checks)).astype(int)
            if (dark[:, ::direction][rows, cols].all()
                    and not excluded[:, ::direction][rows, cols].any()):
                ids.append(anchor['node_id'])
        if direction < 0:
            ids.reverse()
        for a, b in zip(ids, ids[1:]):
            edges.append(dict(from_node=a, to_node=b, accepted=True, status='validated',
                              connection_kind='observed_zero_depth' if a.startswith(PREFIX)
                              and b.startswith(PREFIX) else 'observed_tip_contact'))
        chains.append(ids)
        spans.append(dict(side=side, edge_x=edge, tip_x=edge+direction*end, y=top,
                          added_count=count+1-int(reuse), anchor_id=anchor['node_id']))
    if not added:
        return graph
    result = dict(graph, nodes=sorted(nodes+added, key=lambda n: (n['pixel_x'], n['pixel_y'], n['node_id'])),
                  edges=graph.get('edges', [])+edges, chains=graph.get('chains', [])+chains,
                  zero_depth_ends=dict(version=VERSION, spans=spans, added_count=len(added)))
    if graph.get('sampling_summary'):
        summary = graph['sampling_summary']
        result['sampling_summary'] = dict(summary, output_point_count=len(result['nodes']),
                                          added_point_count=summary.get('added_point_count', 0)+len(added),
                                          zero_depth_point_count=len(added))
    return result
