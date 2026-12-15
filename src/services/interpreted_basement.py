"""Trace the upper contact of the verified gray pre-rift fill in Zhu Fig. 10."""
import json

import numpy as np
from PIL import Image

from .results import preparation_tools


def prepare(image, frame, folder, excluded_boxes):
    tools = preparation_tools()
    rgb = np.asarray(image.convert('RGB'), dtype=np.int16)
    left, top, right, bottom = frame
    interior = np.zeros(rgb.shape[:2], dtype=bool)
    interior[top + 2:bottom - 1, left + 2:right - 1] = True

    # Both panels print the pre-rift body with RGB 187 gray. Require broad
    # fill so anti-aliased fault lines and text do not seed the region.
    gray = (np.abs(rgb - 187).max(axis=2) <= 12) & interior
    core = tools.region.morph(gray, 2, 'erode')
    coherent = gray & tools.region.morph(core, 3, 'dilate')
    closed = tools.region.morph(tools.region.morph(coherent, 3, 'dilate'), 3, 'erode') & interior
    component, sizes = tools.region.labels(closed)
    base_ids = set(np.unique(component[bottom - 12:bottom - 1])) - {0}
    basement = np.isin(component, [i for i in base_ids if sizes[i] >= 100])

    # A hole fully enclosed by gray is usually an in-body label or scale bar.
    # Preserve gaps connected to the outside so they cannot become contacts.
    empty, _ = tools.region.labels(~basement)
    basement |= (empty != empty[0, 0]) & interior
    sediment = interior & ~basement
    excluded = ~interior
    for x0, y0, x1, y1 in excluded_boxes:
        excluded[max(y0, 0):min(y1, image.height), max(x0, 0):min(x1, image.width)] = True
    field = np.where(sediment, 1., -1.)
    paths = tools.geometry.contours(field, sediment, basement, excluded)
    paths = [path for path in paths if np.linalg.norm(np.diff(path, axis=0), axis=1).sum() >= 12]
    if not paths or sum(np.ptp(path[:, 0]) for path in paths) < (right - left) * .4:
        raise ValueError('未找到足够连续的灰色前裂陷基底接触边界。')

    sources = []
    for i, path in enumerate(paths, 1):
        points = path[tools.geometry.simplify_indices(path, .6)].tolist()
        sources.append({'id': f'pre_rift_contact_{i:02d}', 'points_px': points,
                        'coordinate_origin': 'printed_gray_pre_rift_contact'})
    region_file = folder / 'interpreted_sediment_mask.png'
    candidates_file = folder / 'auto_centerline_candidates.json'
    Image.fromarray(sediment.astype('uint8') * 255).save(region_file)
    candidates_file.write_text(json.dumps({'boundaries': sources}), encoding='utf-8')
    boundary = tools.validated.draw_sources(sources, image.size)
    Image.fromarray(np.where(boundary, 0, 255).astype('uint8')).save(folder / 'auto_boundary.png')
    return {'mode': 'vector-candidates', 'sediment_mask': str(region_file.resolve()),
            'candidates': str(candidates_file.resolve()),
            'auto_report': {'method': 'printed_gray_pre_rift_contact', 'gray_level': 187,
                            'path_count': len(sources), 'excluded_contact_boxes_px': excluded_boxes,
                            'automatic_region_requires_review': True}}


def prepare_orange_z(image, frame, folder, excluded_boxes):
    """Trace separately visible runs of the printed Hsu Fig. 4 horizon Z."""
    red, green, blue = np.asarray(image.convert('RGB'), dtype=np.int16).transpose(2, 0, 1)
    orange = (red > 180) & (red - green > 48) & (green - blue > 36)
    for x0, y0, x1, y1 in excluded_boxes:
        orange[y0:y1, x0:x1] = False

    left, top, right, bottom = frame
    region = np.zeros(orange.shape, dtype=bool)
    runs = []
    current = []
    previous_band = None
    for x in range(left + 1, right):
        rows = np.flatnonzero(orange[top + 2:bottom - 1, x]) + top + 2
        if not rows.size or np.diff(rows).max(initial=0) > 2:
            current = []
            previous_band = None
            continue
        band = int(rows[0]), int(rows[-1])
        if previous_band is None or max(band[0], previous_band[0]) > min(band[1], previous_band[1]) + 2:
            current = []
            runs.append(current)
        current.append([x, float(rows.mean())])
        previous_band = band

    method = 'printed_orange_acoustic_basement_z'
    sources = []
    for points in runs:
        if len(points) < 12:
            continue
        for x, y in points:
            region[top:round(y), x] = True
        # The interface probe straddles either side of an endpoint. Pad only
        # its region mask so the probe can see the interface at the last stroke
        # pixel. The candidate path still stops at the observed pixel.
        first_x, first_y = points[0]
        last_x, last_y = points[-1]
        region[top:round(first_y), max(left, first_x - 2):first_x] = True
        region[top:round(last_y), last_x + 1:min(right + 1, last_x + 3)] = True
        sources.append({'id': f'Z_{len(sources) + 1:02d}', 'points_px': points, 'coordinate_origin': method})
    if sum(len(source['points_px']) for source in sources) < (right - left) * .4:
        raise ValueError('未找到足够连续且清晰可辨的橙色 Z 基底线。')

    region_file = folder / 'interpreted_sediment_mask.png'
    candidates_file = folder / 'auto_centerline_candidates.json'
    Image.fromarray(region.astype('uint8') * 255).save(region_file)
    candidates_file.write_text(json.dumps({'boundaries': sources}), encoding='utf-8')
    return {'mode': 'vector-candidates', 'sediment_mask': str(region_file.resolve()),
            'candidates': str(candidates_file.resolve()),
            'validation': {'maximum_trace_gap_px': 1.1},
            'auto_report': {'method': method, 'path_count': len(sources), 'visible_stroke_only': True,
                            'excluded_contact_boxes_px': excluded_boxes,
                            'automatic_region_requires_review': True}}
