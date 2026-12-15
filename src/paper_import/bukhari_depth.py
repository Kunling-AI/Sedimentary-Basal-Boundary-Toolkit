"""Verified routing and panel geometry for Bukhari 2022 Fig. 5a–b."""
import json
from math import ceil, floor

import numpy as np
from PIL import Image


PDF_SHA = 'd7e1f2886188035611ca23fb1b4a5cd19e69279518787468956a331c093ff2dd'
PAGE = 63
METHOD = 'verified_bukhari_fig5_embedded_panels'
STAGES = ('present', '15.8 Ma', '23.5 Ma')
HORIZON = 'Top of Paleocene and Basement rocks (combined)'
LAYOUTS = (
    ('Fig5a', (1428, 628), 1, (910, 1062, 1079, 1003), (
        ((54, 18, 495, 128), (538, 21, 960, 129), (1002, 22, 1423, 128)),
        ((53, 162, 497, 268), (540, 165, 959, 269), (1001, 160, 1425, 265)),
        ((54, 302, 497, 406), (540, 303, 960, 409), (1001, 298, 1425, 404)),
        ((51, 442, 496, 545), (539, 442, 959, 546), (999, 437, 1424, 543)),
    )),
    ('Fig5b', (1430, 946), 5, (450, 700, 680, 700, 700, 670), (
        ((57, 20, 486, 129), (522, 23, 951, 130), (998, 22, 1423, 131)),
        ((57, 172, 487, 273), (523, 174, 951, 280), (997, 173, 1425, 279)),
        ((56, 326, 488, 434), (523, 328, 951, 435), (997, 327, 1428, 435)),
        ((56, 470, 487, 579), (523, 473, 951, 579), (996, 471, 1427, 578)),
        ((56, 616, 488, 723), (523, 620, 950, 726), (996, 618, 1428, 725)),
        ((55, 768, 487, 874), (523, 768, 951, 875), (997, 768, 1428, 874)),
    )),
)


def locate(page, out, limit):
    objects = sorted(page.images, key=lambda obj: obj['top'])
    if len(objects) != len(LAYOUTS):
        raise ValueError('D0197 第 63 页的嵌入图件数量与核对记录不一致。')
    with page.to_image(resolution=220, antialias=True).original as source:
        image = source.convert('RGB')
    page_name = f'pdf_page_{PAGE:03d}.png'
    image.save(out / page_name)
    scale_x, scale_y = image.width / float(page.width), image.height / float(page.height)
    figures, files = [], [page_name]
    for index, (obj, layout) in enumerate(zip(objects, LAYOUTS), 1):
        figure_id, size, first_section, lengths, frames = layout
        if tuple(obj['srcsize']) != size:
            raise ValueError(f'D0197 {figure_id} 的内嵌图分辨率与核对记录不一致。')
        bbox = [float(obj[key]) for key in ('x0', 'top', 'x1', 'bottom')]
        x0, y0, x1, y1 = bbox[0] * scale_x, bbox[1] * scale_y, bbox[2] * scale_x, bbox[3] * scale_y
        crop = [floor(x0), floor(y0), ceil(x1), ceil(y1)]
        panels = []
        for row, (length, panel_row) in enumerate(zip(lengths, frames)):
            for stage, frame in zip(STAGES, panel_row):
                left, top, right, bottom = frame
                box = [round(x0 + left * (x1 - x0) / size[0] - crop[0]),
                       round(y0 + top * (y1 - y0) / size[1] - crop[1]),
                       round(x0 + right * (x1 - x0) / size[0] - crop[0]),
                       round(y0 + bottom * (y1 - y0) / size[1] - crop[1])]
                panels.append(dict(box=box, profile_id=f'Section {first_section + row}',
                                   source_stage=stage, length_km=length))
        selected = index <= limit
        figure = dict(figure_id=figure_id, page=PAGE, figure_kind='restored_section', selected=selected,
                      selection_reason='原文第 56 页完整图注与第 63 页嵌入图件已配对。',
                      caption=f'{figure_id}: modelled depth sections {first_section}–{first_section + len(lengths) - 1}; 0, 15.8 and 23.5 Ma.',
                      caption_pdf_page=56, text_source='verified_embedded_figure',
                      crop_bbox_pt=bbox, crop_bbox_px=crop, crop_method=METHOD,
                      page_rotation_clockwise=0, render_dpi=72 * scale_x, render_scale=[scale_x, scale_y],
                      rendered_page_size=list(image.size), selection_requires_review=True,
                      bukhari_panels=panels)
        if selected:
            target = f'pdf_figure_{index:03d}.png'
            image.crop(crop).save(out / target)
            figure.update(image=target, page_image=page_name)
            files.append(target)
        else:
            figure.update(blocked=True, blocked_reason='figure_budget_exhausted', selection_reason='超过指定图件数。')
        figures.append(figure)
    return figures, files


def calibration(panel):
    left, top, right, bottom = panel['box']
    depth = [[top, 0], [bottom, 12]]
    scale = dict(scale_bar_px=[left, right], scale_bar_km=panel['length_km'],
                 x_origin_px=left, source='source_pdf_panel_distance_ticks')
    return depth, scale, dict(accepted_depth_ticks=depth, accepted_scale=scale,
                              depth_unit_km_confirmed=True, depth_axis_source_unit='m',
                              depth_origin_source='source_pdf_panel_depth_ticks',
                              depth_calibration_method='source_pdf_panel_depth_ticks', measurement_domain='depth',
                              stage_label_ocr=panel['source_stage'], method=METHOD,
                              printed_depth_range_m=[0, -12000])


def prepare_contact(image, frame, folder):
    rgb = np.asarray(image, dtype=np.int16)
    chroma = np.ptp(rgb, axis=2)
    gray = (chroma <= 12) & (np.abs(rgb - [75, 75, 77]).max(axis=2) <= 16)
    colored = (chroma >= 32) & (rgb.min(axis=2) < 210)
    left, top, right, bottom = frame
    region = np.zeros(gray.shape, dtype=bool)
    runs = []
    current = []
    for column in range(left + 4, right - 3):
        gray_rows = gray[top:bottom, column]
        changes = np.flatnonzero(gray_rows & ~np.r_[False, gray_rows[:-1]])
        contact = next((top + int(row) for row in changes if 4 <= row < bottom - top - 8
                        and colored[top + row - 4:top + row, column].any()
                        and gray_rows[row:row + 5].sum() >= 4
                        and gray_rows[row:row + 12].sum() >= 8), None)
        if contact is None:
            current = []
            continue
        if not current or abs(contact - current[-1][1]) > 7:
            current = []
            runs.append(current)
        current.append([column, contact - .5])
    sources = []
    for run in runs:
        if len(run) < 3:
            continue
        for column, row in run:
            region[top:int(row + .5), column] = True
        sources.append(dict(id=f'combined_unit_{len(sources) + 1:02d}', points_px=run, coordinate_origin=METHOD))
    sample_count = sum(len(run['points_px']) for run in sources)
    if sample_count < (right - left) * .35:
        raise ValueError('古新统与基底岩合并单元顶界的可见范围不足，保留原图待核。')
    mask = folder / 'interpreted_sediment_mask.png'
    candidates = folder / 'auto_centerline_candidates.json'
    Image.fromarray(region.astype('uint8') * 255).save(mask)
    candidates.write_text(json.dumps({'boundaries': sources}), encoding='utf-8')
    return dict(mode='vector-candidates', sediment_mask=str(mask), candidates=str(candidates),
                auto_report=dict(method=METHOD, visible_columns=sample_count, path_count=len(sources),
                                 automatic_region_requires_review=True))
