"""Fingerprints of Cukur (2011) editions with verified Figures 19–21."""

REFERENCE_SHA = 'c760621338f15a97fd126063eb697c6be2c5c41028f8ecd921b43db0740d61fc'
D0206_SHA = '78701c840d40600f8db2631be902b2641053dceed5693ceff7093f3ea074a6df'
RESTORATION_COPIES = frozenset((REFERENCE_SHA, D0206_SHA))
D0206_FIGURES = {14: 'Fig19', 15: 'Fig20', 16: 'Fig21'}

# Coordinates on the verified 300 dpi figure crops. Each row gives left,
# printed zero, right, bottom, and the y and value of a second numbered tick.
_FRAMES = {
    'Fig19': ((176,70,1857,345,304.5,3), (174,419,1890,774,732,4),
              (175,846,1901,1178,1160.5,4), (174,1241,1902,1610,1554.5,4),
              (173,1737,1900,2108,2050.5,4), (172,2220,1896,2613,2612.5,5)),
    'Fig20': ((218,63,1874,268,206.5,2), (218,332,1930,682,618.5,4),
              (219,738,1942,1084,1024.5,4), (220,1238,1941,1584,1523.5,4),
              (223,1646,1942,2025,2004.5,5), (219,2106,1937,2518,2465.5,5)),
    'Fig21': ((228,65,1714,228,168.5,1), (226,289,1811,552,490.5,2),
              (226,619,1824,941,921.5,3), (227,996,1824,1432,1399.5,4),
              (227,1591,1819,2030,1994.5,4), (226,2121,1818,2623,2622.5,5)),
}


def checked_panels(figure, size, axis, stages):
    if not axis or list(size) != axis['figure_size'] or figure not in _FRAMES:
        raise ValueError('D0206 图件裁切尺寸与已核对的原文坐标不符。')
    a, b = axis['scale_bar_px']
    panels = []
    for (left, zero, right, bottom, tick, km), stage in zip(_FRAMES[figure], stages):
        panels.append(dict(box=[left, zero, right, bottom], source_label=stage,
                           preview=[max(0,left-100), max(0,zero-28), min(size[0],right+16), min(size[1],bottom+12)],
                           x_ticks=[[a,0],[b,axis['scale_bar_km']]], y_ticks=[[zero,0],[tick,km]], y_unit='km'))
    return panels
