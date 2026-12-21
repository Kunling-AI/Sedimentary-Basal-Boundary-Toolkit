"""Conservative recognition of printed arrows and text in panel pixel coordinates."""
import math

import numpy as np
from PIL import Image

from .results import preparation_tools


def panel_text_boxes(figure, origin, frame):
    """Map PDF words to panel pixels. All rectangles here are half-open."""
    scale = figure.get('render_scale')
    if not scale:
        return []
    left, top, right, bottom = map(round,frame)
    boxes = []
    for x, y, r, b in figure.get('annotation_words_pt', []):
        x, r = math.floor(x * scale[0] - origin[0]), math.ceil(r * scale[0] - origin[0])
        y, b = math.floor(y * scale[1] - origin[1]), math.ceil(b * scale[1] - origin[1])
        if x <= right and r > left and y <= bottom and b > top:
            boxes.append([max(x, left), max(y, top), min(r, right + 1), min(b, bottom + 1)])
    return boxes


def _components(ink):
    labels, sizes = preparation_tools().region.labels(ink)
    if not sizes:
        return
    eligible = np.zeros(max(sizes) + 1, bool)
    for key, size in sizes.items():
        eligible[key] = 5 <= size <= 7000
    flat = np.flatnonzero(eligible[labels])
    ids = labels.ravel()[flat]
    order = np.argsort(ids, kind='stable')
    for part in np.split(flat[order], np.flatnonzero(np.diff(ids[order])) + 1):
        if len(part):
            yield np.divmod(part, ink.shape[1])


def _arrow(x, y, rgb):
    points = np.column_stack((x, y))
    center = points.mean(axis=0)
    centered = points - center
    axis = np.linalg.eigh(centered.T @ centered)[1][:, -1]
    normal = np.array([-axis[1], axis[0]])
    across = centered @ normal
    along = centered @ axis
    length = np.ptp(along)
    if length < 13 or np.ptp(across) > length * .62:
        return False
    for sign in (1, -1):
        forward = sign * along
        t = (forward - forward.min()) / length
        shaft = across[(t >= .08) & (t <= .48)]
        wings = across[(t >= .5) & (t <= .89)]
        tip = across[t >= .94]
        if min(len(shaft), len(wings), len(tip)) == 0:
            continue
        mid = np.median(shaft)
        half = max(.65, np.max(np.abs(shaft - mid)))
        lhs, rhs = mid - wings.min(), wings.max() - mid
        major, minor = max(lhs, rhs), min(lhs, rhs)
        if major < max(2.5, half * 2, half + 1.6):
            continue
        paired = minor >= max(2.5, half * 2, half + 1.6) and minor >= .55 * major
        if not paired and minor > max(1.5, half * 1.5):
            continue
        if np.max(np.abs(tip - mid)) > (.68 * minor if paired else .58 * major) + .5:
            continue
        # One shoulder may be hidden where an annotation arrow meets a
        # colored horizon; when both remain visible, require a balanced head.
        if paired and abs(np.median(t[across < mid-.8*lhs]) - np.median(t[across > mid+.8*rhs])) > .13:
            continue
        # A material boundary has different fills on opposite sides of the
        # shaft. A printed symbol normally lies on top of the same material.
        locations = center + mid*normal + (sign*(forward.min()+length*np.array([.15,.3,.45])))[:,None]*axis
        offset = normal * (half+2.5)
        a, b = np.rint(locations+offset).astype(int), np.rint(locations-offset).astype(int)
        if np.any(np.minimum(a,b)<0) or np.any(np.maximum(a,b)>=[rgb.shape[1],rgb.shape[0]]):
            continue
        differences = np.abs(rgb[a[:,1],a[:,0]].astype(int) - rgb[b[:,1],b[:,0]])
        if np.count_nonzero(differences.max(axis=1) <= 32) >= 2:
            return True
    return False


def _text_runs(glyphs):
    # Neighbouring compact dark glyphs with compatible heights and baselines.
    # Repeated hatch symbols have the same width and coverage.
    endings = {}
    groups = []
    for box, density in sorted(glyphs, key=lambda item:item[0][0]):
        x,y,r,b = box
        height = b-y
        previous = None
        for gap in range(int(.7*height)+1):
            for baseline in range(b-max(1,height//5), b+max(1,height//5)+1):
                group = endings.get((x-gap,baseline))
                if group and .65*height <= group[-1][0][3]-group[-1][0][1] <= 1.5*height:
                    previous = group
                    break
            if previous is not None:
                break
        if previous is None:
            previous = []
            groups.append(previous)
        else:
            last = previous[-1][0]
            del endings[last[2],last[3]]
        previous.append((box,density))
        endings[r,b] = previous
    for group in groups:
        if len(group) < 3:
            continue
        widths = [box[2]-box[0] for box,_ in group]
        if max(widths)-min(widths) >= 2 or np.ptp([density for _,density in group]) >= .13:
            yield [box for box,_ in group]


def detect(rgb, roi, pdf_boxes=()):
    l,t,r,b = map(round,roi)
    patch = rgb[t:b+1,l:r+1]
    light, dark = patch.max(axis=2), patch.min(axis=2)
    chroma = light-dark
    neutral = (light <= 118) & (chroma <= 42)
    mask = np.zeros(patch.shape[:2], bool)
    arrows, glyphs = [], []
    for channel in ('dark','light',0,1,2):
        if channel == 'dark':
            ink = neutral
        elif channel == 'light':
            ink = (dark >= 235) & (chroma <= 20)
        else:
            # Isolate coloured ink even where it crosses a black horizon.
            other = np.maximum(patch[:,:,(channel+1)%3], patch[:,:,(channel+2)%3])
            ink = (chroma >= 75) & (patch[:,:,channel].astype('int16')-other >= 48)
        if not ink.any():
            continue
        for y,x in _components(ink):
            left,top,right,bottom = int(x.min()),int(y.min()),int(x.max())+1,int(y.max())+1
            width,height = right-left,bottom-top
            if max(width,height)>200:
                continue
            if max(width,height)>=12 and width*height>=50 and _arrow(x,y,patch):
                mask[y,x] = True
                arrows.append([left+l,top+t,right+l,bottom+t])
            elif channel == 'dark' and 5<=height<=48 and 2<=width<=1.45*height:
                density = len(x)/(width*height)
                if .16<=density<=.85:
                    glyphs.append(([left,top,right,bottom],density))
    runs = list(_text_runs(glyphs))
    for run in runs:
        for x,y,right,bottom in run:
            mask[y:bottom,x:right] = True
    native_count = 0
    for x,y,right,bottom in pdf_boxes:
        x,y,right,bottom = max(l,x),max(t,y),min(r+1,right),min(b+1,bottom)
        if right>x and bottom>y:
            mask[y-t:bottom-t,x-l:right-l] = True
            native_count += 1
    result = np.zeros(rgb.shape[:2],bool)
    if mask.any():
        result[t:b+1,l:r+1] = preparation_tools().region.morph(mask,1,'dilate')
    return result, dict(arrow_count=len(arrows),arrow_boxes_px=arrows,
                        pdf_word_count=native_count,raster_text_run_count=len(runs))


def recover_contacts(strokes, sources, region, floor, fill, target, excluded, frame, arrows):
    """Restore only a unique native contact between two observed path ends.

    All arrays are in panel pixels. Only the thin corridor occupied by the
    native line may pass the text exclusion. It still goes through the normal
    interface and connection checks in the geometric engine.
    """
    ends = {}
    for path in sources:
        points = path['points_px']
        for x,y in (points[0], points[-1]):
            if x == round(x):
                ends.setdefault(int(x), []).append(y)
    height, width = region.shape
    candidates = {}
    for stroke in strokes:
        start, ys = stroke['x'], np.asarray(stroke['ys'], dtype=float)
        stop = start + len(ys) - 1
        if (not 4 <= stop-start <= 50 or start < 0 or stop >= width
                or not np.isfinite(ys).all() or ys.min() < 4 or ys.max() >= height-4):
            continue
        anchors = [[v for v in ends.get(i, ()) if abs(v-y) <= 1]
                   for i,y in ((start,ys[0]), (stop,ys[-1]))]
        if any(len(a) != 1 for a in anchors):
            continue
        if any(l <= stop and r >= start and t <= ys.max()+2 and b >= ys.min()-2
               for l,t,r,b in arrows):
            continue
        xs = np.arange(start,stop+1)
        ys[0],ys[-1] = anchors[0][0],anchors[1][0]
        iy = np.rint(ys).astype(int)
        # Every column must still be on the outside of the sediment.
        # Letter strokes, internal horizons and frames fail these probes.
        if (not excluded[iy[1:-1],xs[1:-1]].all() or excluded[iy[[0,-1]],xs[[0,-1]]].any()
                or not region[iy-1,xs].all() or not floor[iy+1,xs].all()
                or np.mean(fill[iy-2,xs] | fill[iy-3,xs] | fill[iy-4,xs]) < .65
                or any(frame[iy+d,xs].any() for d in range(-2,3))):
            continue
        candidates.setdefault((start,stop),[]).append((xs,ys,iy))

    recovered = []
    for (start,stop),matches in candidates.items():
        if len(matches) != 1 or any(max(start,a)<min(stop,b) for a,b in candidates
                                     if (a,b)!=(start,stop)):
            continue
        xs,ys,iy = matches[0]
        # Restore the pixel footprint of each segment, retaining the rest
        # of the exclusion (including the remainder of the same glyph).
        for i in range(1,len(xs)-1):
            y = ys[i]
            band = (y, (y+ys[i-1])/2, (y+ys[i+1])/2)
            excluded[round(min(band)):round(max(band))+1,xs[i]] = False
        target[iy,xs] = True
        name = 'pdf_contact_' + str(len(recovered)+1)
        sources.append(dict(id=name, points_px=np.column_stack((xs,ys)).tolist(),
                            coordinate_origin='native_pdf_stroke', preferred=True))
        recovered.append(dict(id=name, first_column=start+1, last_column=stop-1))
    return recovered


def save_mask(path, mask):
    Image.fromarray(mask.astype('uint8') * 255).save(path)
