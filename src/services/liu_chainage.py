"""Approximate along-line distances digitized from Liu et al. (2017), Fig. 1."""
from math import asin, cos, hypot, radians, sin

from paper_import.selected_restorations import LIU


# Pixel coordinates in the original 990 x 928 map embedded on PDF page 2.
# Longitude 120..126 E spans x=346..967. Latitude 30..24 N spans y=19..711.
ROUTES = {
    'D01': ((406, 298), (461, 363), (524, 378), (712, 477)),
    'D02': ((549, 186), (865, 352)),
}
FIGURES = {**dict.fromkeys(('Fig6b', 'Fig6d', 'Fig6f'), 'D01'),
           **dict.fromkeys(('Fig7b', 'Fig7d', 'Fig7f'), 'D02')}
METHOD = 'published_fig1_map_chainage_estimate'


def selected_line(config):
    provenance = config.get('image_provenance', {})
    if provenance.get('source_pdf_sha256') == LIU:
        return FIGURES.get(provenance.get('source_figure_id'))


def map_calibration(line, frame):
    if not line or not frame or len(frame) != 4 or frame[2] <= frame[0]:
        return None
    vertices = [(120 + (x-346)*6/621, 30 - (y-19)*6/692) for x,y in ROUTES[line]]
    length = 0.
    for (lon1, lat1), (lon2, lat2) in zip(vertices, vertices[1:]):
        lat1, lat2 = radians(lat1), radians(lat2)
        half_chord = hypot(sin((lat2-lat1)/2),
                           (cos(lat1)*cos(lat2))**0.5 * sin(radians(lon2-lon1)/2))
        length += 2 * 6371.0088 * asin(half_chord)
    left, right = frame[0], frame[2]
    slope = length / (right-left)
    return dict(source=METHOD, unit='km', output_unit='km', line=line, map_length_km=length,
                reference_page=2, reference_figure='Fig1', route_lon_lat=vertices,
                ticks_px=[[left, 0], [right, length]], linear_fit_km=[slope, -left*slope],
                zero_px=left, coordinate_space='section_original_pixels',
                evidence='刘泽等（2017）第168页图1，按经纬网读出黑色测线端点与拐点，逐段累加大圆距离；各期剖面全幅按现代测线图示长度线性标定。')
