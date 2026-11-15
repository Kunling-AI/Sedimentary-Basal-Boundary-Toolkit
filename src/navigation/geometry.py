"""Map-pixel to WGS84 estimate from independent geographic control points.

Uses an affine local fit in Web Mercator. Registration residuals describe map
alignment only, never survey/GNSS accuracy or a paleogeographic reconstruction.
"""
import math
import numpy as np

R = 6378137.0
MAX_LAT = 85.0


def finite(value, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(name + "必须是有限数值。")
    return float(value)


def coordinate(lon, lat):
    lon, lat = finite(lon, "经度"), finite(lat, "纬度")
    if not -180 <= lon <= 180 or not -MAX_LAT <= lat <= MAX_LAT:
        raise ValueError("经纬度范围无效；当前配准支持纬度±85度以内。")
    return lon, lat


def mercator(lon, lat):
    lon, lat = coordinate(lon, lat)
    return np.array([R * math.radians(lon), R * math.log(math.tan(math.pi/4 + math.radians(lat)/2))])


def inverse(x, y):
    return coordinate(math.degrees(x/R), math.degrees(2*math.atan(math.exp(y/R))-math.pi/2))


def hull(points):
    points = sorted(set(map(tuple, points)))
    def cross(o, a, b):
        return (a[0]-o[0])*(b[1]-o[1])-(a[1]-o[1])*(b[0]-o[0])
    lower, upper = [], []
    for p in points:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(points):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def inside(point, polygon):
    x, y = point
    return len(polygon) >= 3 and all((b[0]-a[0])*(y-a[1])-(b[1]-a[1])*(x-a[0]) >= -1e-6
                                    for a,b in zip(polygon, polygon[1:]+polygon[:1]))


def locate(controls, start, width, height, pixel_error=2, max_error_m=2000):
    if not isinstance(controls, list) or not 4 <= len(controls) <= 30:
        raise ValueError("至少需要4个独立对应点，最多30个；不要用3点零残差冒充验证。")
    width, height = finite(width, "图宽"), finite(height, "图高")
    pixel_error = finite(pixel_error, "点选误差")
    threshold = finite(max_error_m, "误差阈值")
    if width <= 0 or height <= 0 or not .25 <= pixel_error <= 30 or not 1 <= threshold <= 100000:
        raise ValueError("图幅、点选误差或误差阈值无效。")
    def pixel(p):
        x, y = finite(p.get('x'), '像素x'), finite(p.get('y'), '像素y')
        if not 0 <= x < width or not 0 <= y < height:
            raise ValueError("点位超出原图范围。")
        return [x, y]
    points = np.array([pixel(p) for p in controls])
    target = np.array(pixel(start))
    coords = [coordinate(p.get('longitude'), p.get('latitude')) for p in controls]
    if max(p[0] for p in coords)-min(p[0] for p in coords) > 15 or max(p[1] for p in coords)-min(p[1] for p in coords) > 15:
        raise ValueError("对应点跨度过大或跨越日期变更线；请采用专业GIS投影配准。")
    if len(set(map(tuple, points))) != len(points) or len(set(coords)) != len(coords):
        raise ValueError("对应点的像素或地理坐标重复，不能作为独立控制。")
    center = points.mean(axis=0)
    spread = np.ptp(points, axis=0)
    scale = max(float(spread.max()), 1)
    design = np.column_stack([(points-center)/scale, np.ones(len(points))])
    world = np.array([mercator(*c) for c in coords])
    origin = world.mean(axis=0)
    world -= origin
    def fit(a, b):
        coef, _, rank, singular = np.linalg.lstsq(a,b,rcond=None)
        if rank < 3 or singular[-1]/singular[0] < 1e-3:
            raise ValueError("对应点几乎共线或分布过窄；请在起点四周分散选择对应点。")
        return coef
    coef = fit(design,world)
    # Approximate local ground metres, removing Web Mercator latitude scale.
    ground = math.cos(math.radians(float(np.mean([c[1] for c in coords]))))
    residuals = np.linalg.norm(design@coef-world,axis=1)*ground
    loo = []
    for i in range(len(points)):
        mask = np.arange(len(points)) != i
        alt = fit(design[mask],world[mask])
        loo.append(float(np.linalg.norm(design[i]@alt-world[i])*ground))
    out = np.r_[(target-center)/scale,1]@coef+origin
    lon, lat = inverse(*out)
    jacobian = coef[:2].T/scale
    if abs(float(np.linalg.det(jacobian))) < 1e-10:
        raise ValueError("地理对应关系退化，不能定位。")
    # Include both click uncertainty and held-out consistency; not absolute accuracy.
    click_error = float(np.linalg.svd(jacobian,compute_uv=False)[0])*pixel_error*ground
    estimate = max(float(max(loo)),click_error,float(residuals.max()))
    polygon = hull(points)
    contained = inside(target,polygon)
    issues = []
    if not contained:
        issues.append('start_outside_control_hull')
    if estimate > threshold:
        issues.append('registration_error_exceeds_threshold')
    return {'longitude_deg_e':round(lon,8),'latitude_deg_n':round(lat,8),
            'coordinate_crs':'EPSG:4326','coordinate_role':'modern_original_survey_start',
            'fit_model':'local_affine_web_mercator','control_count':len(points),
            'rms_registration_m':round(float(np.sqrt(np.mean(residuals**2))),2),
            'leave_one_out_max_m':round(max(loo),2),'estimated_registration_error_m':round(estimate,2),
            'control_residuals_m':[round(float(v),2) for v in residuals],
            'inside_control_hull':contained,'max_error_m':threshold,'issues':issues,
            'geometry_acceptable':not issues,'review_status':'candidate_requires_direction_and_evidence_review',
            'absolute_position_accuracy_m':None,
            'accuracy_note':'误差是本图配准一致性与点选误差估计，不包含海图、原图或原测线的绝对位置误差。'}
