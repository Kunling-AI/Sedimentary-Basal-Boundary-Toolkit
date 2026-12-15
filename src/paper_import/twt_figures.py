"""Verified calibration for interpreted figures with raster-only axis labels."""

ZHU_2019_SHA = '671c443b7c832ee185fd71a01576924c8c20de90e0dba373efd2f4c3d208dacf'
ZHU_FIG10 = 'zhu2019_fig10'
HSU_2021_SHA = '5ceb9141ca72f7c98788342ece1e0b99584ad1f29cf901e5da88aec703e7c9a3'
HSU_FIG4 = 'hsu2021_fig4_mcs808_1'

# Measured tick centres and full scale bars in the 300 dpi figure crop.
# B starts below zero. Its time origin comes from the printed 1, 2, 3 s ticks.
FIGURE_SIZE = (2097, 1467)
PANELS = (
    {'frame': [200, 78, 1991, 642], 'ticks': [[78, 0], [191, 1], [304, 2], [420, 3], [533, 4], [643, 5]],
     'bar': [232, 447], 'km': 10, 'horizon': 'ROU',
     'exclude': [[544, 340, 641, 415], [1678, 581, 1698, 646]]},  # overprinted label and terminal fault
    {'frame': [204, 773, 1990, 1436], 'ticks': [[921, 1], [1120, 2], [1317.5, 3]],
     'bar': [237, 451], 'km': 20, 'horizon': 'Tg',
     'exclude': [[538, 1224, 602, 1280], [1682, 1230, 1747, 1294]]},  # overprinted Tg labels
)

# Fig. 4 contains the interpreted panel, seismic reflections and a fault inset.
# Only the upper MCS808-1 diagram supplies the requested Z curve.
HSU_FIGURE_SIZE = (2345, 1039)
HSU_PANEL = {
    'frame': [188, 147, 1569, 558],
    'preview': [90, 30, 1597, 564],
    'ticks': [[188, 4], [270, 5], [352, 6], [434, 7], [516, 8]],
    'bar': [294, 416],
    'km': 10,
    'horizon': 'Z',
    'exclude': [[1437, 530, 1547, 554]],  # orange legend swatch and its label
}
FIGURES = {ZHU_FIG10: (FIGURE_SIZE, PANELS), HSU_FIG4: (HSU_FIGURE_SIZE, (HSU_PANEL,))}


def verified_figure(pdf_sha, page, figure_id):
    if (pdf_sha, page, figure_id) == (ZHU_2019_SHA, 15, 'Fig10'):
        return ZHU_FIG10
    if (pdf_sha, page, figure_id) == (HSU_2021_SHA, 7, 'Fig4'):
        return HSU_FIG4
    return None


def hsu_panel_boxes(image_size):
    sx, sy = [size / reference for size, reference in zip(image_size, HSU_FIGURE_SIZE)]
    return [scale_box(HSU_PANEL['frame'], sx, sy)]


def scale_box(box, sx, sy):
    return [round(value * scale) for value, scale in zip(box, (sx, sy, sx, sy))]


def panel_calibrations(adapter, image_size, boxes):
    figure_size, panels = FIGURES.get(adapter, ((), ()))
    if not panels or len(boxes) != len(panels):
        raise ValueError('未匹配到已核对的 TWT 剖面布局。')
    sx, sy = [size / reference for size, reference in zip(image_size, figure_size)]
    if abs(sx / sy - 1) > .01:
        raise ValueError('TWT 图件裁剪比例与原图不一致。')
    records = []
    for box, panel in zip(boxes, panels):
        if any(abs(value - reference * scale) > 5 * scale for value, reference, scale in
               zip(box, panel['frame'], (sx, sy, sx, sy))):
            raise ValueError('TWT 图框与原图刻度位置不一致。')
        record = {
            'printed_time_axis': {'unit': 's', 'ticks_figure_px': [[y * sy, v] for y, v in panel['ticks']],
                                  'source': 'verified_raster_figure_ticks'},
            'accepted_scale': {'scale_bar_px': [x * sx for x in panel['bar']], 'scale_bar_km': panel['km']},
            'horizon_name': panel['horizon'],
            'excluded_contact_boxes_figure_px': [scale_box(bounds, sx, sy) for bounds in panel['exclude']],
            'requires_review': True,
        }
        if 'preview' in panel:
            record['preview_box_figure_px'] = scale_box(panel['preview'], sx, sy)
        records.append(record)
    return records
