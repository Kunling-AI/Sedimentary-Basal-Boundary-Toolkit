"""Read the horizontal scale from a native PDF rule, end ticks and labels."""
import math
import re


def native_bars(page, words, crop, sx, sy):
    """Match kilometre labels to a ruled bar and its end ticks, in PDF points."""
    units = [w for w in words if w.get('upright') and
             re.fullmatch(r'(?:\d+(?:\.\d+)?)?km', w['text'], re.I)
             and crop[0] <= w['x0'] < crop[2] and crop[1] <= w['top'] < crop[3]]
    if not units:
        return []
    lines = [l for l in page.lines if l.get('stroke') and
             crop[0] <= l['x0'] <= l['x1'] <= crop[2] and
             crop[1] <= l['top'] <= l['bottom'] <= crop[3]]
    bars = []
    for unit in units:
        h = unit['bottom']-unit['top']
        if h <= 0:
            continue
        # Use individual glyphs: closely spaced "5 10" is often one PDF word.
        glyphs = [c for c in page.chars if c.get('upright') and
                  abs(c['bottom']-unit['bottom']) < .25*h and
                  crop[0] <= c['x0'] < unit['x1'] and c['text'].strip()]
        for line in lines:
            x0, x1 = line['x0'], line['x1']
            y = (line['top']+line['bottom'])/2
            if (x1-x0 < 1.35*h or line['height'] > .1*h or
                    not -.35*h <= unit['x0']-x1 <= 2*h or
                    min(abs(y-unit['bottom']),abs(y-unit['top'])) > .7*h):
                continue
            marks = sorted((l['x0']+l['x1'])/2 for l in lines if
                           l['width'] < .12*h and .08*h < l['height'] < 1.5*h
                           and l['top']-.1*h <= y <= l['bottom']+.1*h
                           and x0-.12*h <= l['x0'] <= x1+.12*h)
            if len(marks)<2 or abs(marks[0]-x0)>.12*h or abs(marks[-1]-x1)>.12*h:
                continue
            labels = [[] for _ in marks]
            for c in sorted(glyphs,key=lambda g:g['x0']):
                mid = (c['x0']+c['x1'])/2
                if marks[0]-.7*h <= mid <= marks[-1]+.7*h and c['text'].lower() not in ('k','m'):
                    labels[min(range(len(marks)),key=lambda i:abs(marks[i]-mid))].append(c)
            texts = [''.join(c['text'] for c in group) for group in labels]
            if not all(re.fullmatch(r'\d+(?:\.\d+)?',t) for t in texts):
                continue
            values = list(map(float,texts))
            span = marks[-1]-marks[0]
            if (span <= 0 or values[0] != 0 or not math.isfinite(values[-1]) or
                    any(a>=b for a,b in zip(values,values[1:])) or
                    any(abs((mark-marks[0])/span-v/values[-1])>.05
                        for mark,v in zip(marks,values)) or
                    any(abs((group[0]['x0']+group[-1]['x1'])/2-mark)>.45*h
                        for group,mark in zip(labels,marks))):
                continue
            pixels = [x*sx-math.floor(crop[0]*sx) for x in marks]
            bars.append(dict(scale_bar_px=[pixels[0],pixels[-1]], scale_bar_km=values[-1],
                             y_px=y*sy-math.floor(crop[1]*sy), tick_labels_km=values,
                             tick_positions_px=pixels, source='pdf_scale_bar_ticks'))
    return bars
