from pathlib import Path
import json
from collections import Counter
import numpy as np
from PIL import Image, ImageDraw
from pypdf import PdfReader
from pypdf.generic import ContentStream

ROOT = Path(__file__).resolve().parents[1]
PDF = next(Path('C:/Users/example/Desktop/Lang2026_jiang/文献/files/63').glob('*.pdf'))
reader = PdfReader(PDF)
form = reader.pages[8]['/Resources']['/XObject']['/I10'].get_object()
height = float(form['/BBox'][3])
ops = ContentStream(form, reader).operations
ctm = np.eye(3)
fill = (0., 0., 0.)
stroke = (0., 0., 0.)
stack = []
paths = []
subpaths = []
points = []
cur = None
start = None

def transform(x, y):
    a = ctm @ np.array([float(x), float(y), 1.])
    return [float(a[0]), height-float(a[1])]

def finish_subpath():
    global points
    if points:
        subpaths.append(points)
        points = []

for args, op in ops:
    op = op.decode()
    if op == 'q':
        stack.append((ctm.copy(), fill, stroke))
    elif op == 'Q':
        ctm, fill, stroke = stack.pop()
    elif op == 'cm':
        a,b,c,d,e,f = map(float,args)
        ctm = ctm @ np.array([[a,c,e],[b,d,f],[0,0,1.]])
    elif op == 'rg':
        fill = tuple(map(float,args))
    elif op == 'RG':
        stroke = tuple(map(float,args))
    elif op == 'm':
        finish_subpath()
        cur = transform(*args)
        start = cur
        points.append(cur)
    elif op == 'l':
        cur = transform(*args)
        points.append(cur)
    elif op in ('c','v','y'):
        if op == 'c':
            p1,p2,p3 = [transform(*args[i:i+2]) for i in range(0,6,2)]
        elif op == 'v':
            p1,p2,p3 = cur, transform(*args[:2]), transform(*args[2:])
        else:
            p1,p3 = transform(*args[:2]), transform(*args[2:])
            p2 = p3
        p0 = np.array(cur)
        p1,p2,p3 = map(np.array,(p1,p2,p3))
        # Dense enough for inspection; final extractor uses adaptive sampling.
        for t in np.linspace(0,1,25)[1:]:
            points.append(((1-t)**3*p0+3*(1-t)**2*t*p1+3*(1-t)*t*t*p2+t**3*p3).tolist())
        cur = p3.tolist()
    elif op == 'h':
        if points and points[-1] != start:
            points.append(start)
        cur = start
    elif op == 're':
        finish_subpath()
        x,y,w,h = map(float,args)
        q = [transform(x,y), transform(x+w,y), transform(x+w,y+h), transform(x,y+h), transform(x,y)]
        subpaths.append(q)
        cur,start = q[-1],q[0]
    elif op in ('f','f*','B','B*','b','b*','S','s','n'):
        finish_subpath()
        if op != 'n' and subpaths:
            xy = np.array([p for s in subpaths for p in s])
            paths.append({'id':len(paths),'op':op,'fill':list(fill),'stroke':list(stroke),
                          'bbox':[float(xy[:,0].min()),float(xy[:,1].min()),float(xy[:,0].max()),float(xy[:,1].max())],
                          'subpaths':subpaths})
        subpaths=[]
        points=[]
        cur=start=None

(ROOT/'work/vector_paths.json').write_text(json.dumps(paths),encoding='utf-8')
gray = [p for p in paths if max(p['fill'])-min(p['fill'])<.08 and .3<sum(p['fill'])/3<.6 and p['op'] not in ('S','s')]
print('fills',Counter(tuple(p['fill']) for p in paths if p['op'] not in ('S','s')))
print('GRAY PATHS',json.dumps([{'id':p['id'],'bbox':p['bbox'],'fill':p['fill']} for p in gray]))
scale=5
im=Image.new('RGB',(int(float(form['/BBox'][2])*scale)+1,int(height*scale)+1),'white')
d=ImageDraw.Draw(im)
for p in paths:
    for s in p['subpaths']:
        xy=[(x*scale,y*scale) for x,y in s]
        if p['op'] not in ('S','s'):
            d.polygon(xy,fill=tuple(round(c*255) for c in p['fill']))
        else:
            d.line(xy,fill=tuple(round(c*255) for c in p['stroke']),width=1)
for p in gray:
    x0,y0,x1,y1=p['bbox']
    d.text(((x0+x1)/2*scale,(y0+y1)/2*scale),str(p['id']),fill='magenta')
im.save(ROOT/'work/vector_reconstruction.png')
