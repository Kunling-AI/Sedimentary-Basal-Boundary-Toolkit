"""Horizontal bar evidence is local to one rendered figure, never a whole PDF."""


def apply_figure_scales(calibrations, boxes, bars=()):
    """Retain local evidence and share only the horizontal slope of matching panels."""
    def slope(scale):
        if not scale:
            return None
        x0,x1 = scale['scale_bar_px']
        return scale.get('km_per_px') or scale['scale_bar_km']/(x1-x0)

    def compatible(values):
        return max(values) <= 1.03*min(values)

    local = []
    for (depth,scale,report),(left,top,right,bottom) in zip(calibrations,boxes):
        matches = [b for b in bars if left<=b['scale_bar_px'][0]<b['scale_bar_px'][1]<=right
                   and top<=b['y_px']<=bottom]
        if matches and not scale:
            if compatible([slope(m) for m in matches]):
                scale = dict(matches[0],km_per_px=slope(matches[0]))
                report = dict(report,accepted_scale=scale)
            else:
                report = dict(report,scale_conflict=matches)
        local.append((depth,scale,report))
    result = list(local)
    for i,((depth,scale,report),(left,top,right,bottom)) in enumerate(zip(local,boxes)):
        if scale or report.get('scale_conflict'):
            continue
        tolerance = max(3,.015*(right-left))
        peers = [j for j,(x0,y0,x1,y1) in enumerate(boxes)
                 if abs(x0-left)<=tolerance and abs(x1-right)<=tolerance
                 and (y1<=top or y0>=bottom)]
        donors = [j for j in peers if local[j][1]]
        if not donors or any(local[j][2].get('scale_conflict') for j in peers):
            continue
        if not compatible([slope(local[j][1]) for j in donors]):
            continue
        # Axis origins belong to their own panels. Only a scale bar can be shared.
        donors = [j for j in donors if 'x_origin_px' not in local[j][1]
                  and not local[j][2].get('horizontal_axis_reading')]
        if not donors:
            continue
        j = min(donors,key=lambda k:abs(k-i))
        bar = local[j][1]
        shared = dict(scale_bar_px=list(bar['scale_bar_px']),scale_bar_km=bar['scale_bar_km'],
                      km_per_px=slope(bar),source='shared_figure_scale_bar',source_panel=j+1)
        result[i] = (depth,shared,dict(report,accepted_scale=shared))
    return result
