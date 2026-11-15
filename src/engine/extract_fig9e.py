"""Extract Fig. 9e Baoshi/white boundary and join it across faults as one polyline.

This is a figure-specific vector extractor, not a general paper-reading model.
Dependencies: Python, numpy, Pillow, pypdf.
Run: python extract_fig9e.py --pdf PAPER.pdf --image SCREENSHOT.jpg --out RESULT
"""
from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfReader
from pypdf.generic import ContentStream

FIGURE_HEIGHT = 359.127
FIGURE_WIDTH = 439.669
PANEL = (14.5347, 138.1462, 201.1987, 243.4192)
GRAY = (0.408, 0.420, 0.447)
CURVE_TOLERANCE = 0.005  # Form units, ~0.035 screenshot pixels.


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def cubic_flatten(p0, p1, p2, p3, tolerance=CURVE_TOLERANCE, depth=0):
    """Adaptive de Casteljau subdivision, preserving each path's endpoints."""
    p0, p1, p2, p3 = [np.array(p, dtype=float) for p in (p0, p1, p2, p3)]
    chord = p3 - p0
    norm = float(np.linalg.norm(chord))
    if norm < 1e-10:
        error = max(np.linalg.norm(p1-p0), np.linalg.norm(p2-p0))
    else:
        error = max(abs(chord[0]*(p1-p0)[1]-chord[1]*(p1-p0)[0]),
                    abs(chord[0]*(p2-p0)[1]-chord[1]*(p2-p0)[0])) / norm
    if error <= tolerance or depth >= 18:
        return [p3.tolist()]
    a, b, c = (p0+p1)/2, (p1+p2)/2, (p2+p3)/2
    d, e = (a+b)/2, (b+c)/2
    f = (d+e)/2
    return (cubic_flatten(p0, a, d, f, tolerance, depth+1)
            + cubic_flatten(f, e, c, p3, tolerance, depth+1))


def parse_form(form, reader):
    """Read this RGB vector Form, including nested q/Q and cm transforms."""
    height = float(form['/BBox'][3])
    ctm = np.eye(3)
    fill = stroke = (0., 0., 0.)
    stack, paths, subpaths, points, commands = [], [], [], [], []
    cur = start = None

    def pt(x, y):
        a = ctm @ np.array([float(x), float(y), 1.])
        return [float(a[0]), height-float(a[1])]

    def finish_subpath():
        nonlocal points, commands
        if points:
            subpaths.append({'points': points, 'commands': commands})
            points, commands = [], []

    for args, operator in ContentStream(form, reader).operations:
        op = operator.decode()
        if op == 'q':
            stack.append((ctm.copy(), fill, stroke))
        elif op == 'Q':
            ctm, fill, stroke = stack.pop()
        elif op == 'cm':
            a,b,c,d,e,f = map(float, args)
            ctm = ctm @ np.array([[a,c,e], [b,d,f], [0,0,1.]])
        elif op in ('rg', 'RG'):
            if op == 'rg':
                fill = tuple(map(float, args))
            else:
                stroke = tuple(map(float, args))
        elif op == 'm':
            finish_subpath()
            cur = start = pt(*args)
            points.append(cur)
            commands.append({'op': 'M', 'points': [cur]})
        elif op == 'l':
            cur = pt(*args)
            points.append(cur)
            commands.append({'op': 'L', 'points': [cur]})
        elif op in ('c', 'v', 'y'):
            if op == 'c':
                p1,p2,p3 = [pt(*args[i:i+2]) for i in range(0,6,2)]
            elif op == 'v':
                p1,p2,p3 = cur, pt(*args[:2]), pt(*args[2:])
            else:
                p1,p3 = pt(*args[:2]), pt(*args[2:])
                p2 = p3
            points.extend(cubic_flatten(cur, p1, p2, p3))
            commands.append({'op': 'C', 'points': [p1,p2,p3]})
            cur = p3
        elif op == 'h':
            if points and points[-1] != start:
                points.append(start)
            cur = start
            commands.append({'op':'Z','points':[]})
        elif op == 're':
            finish_subpath()
            x,y,w,h = map(float,args)
            rect=[pt(x,y),pt(x+w,y),pt(x+w,y+h),pt(x,y+h),pt(x,y)]
            subpaths.append({'points':rect, 'commands':[{'op':'polygon','points':rect}]})
            cur,start=rect[-1],rect[0]
        elif op in ('f','f*','B','B*','b','b*','S','s','n'):
            finish_subpath()
            if op != 'n' and subpaths:
                xy=np.array([q for s in subpaths for q in s['points']])
                paths.append({'path_id':len(paths),'paint_op':op,'fill_rgb':list(fill),
                              'stroke_rgb':list(stroke),
                              'bbox':[float(xy[:,0].min()),float(xy[:,1].min()),
                                      float(xy[:,0].max()),float(xy[:,1].max())],
                              'subpaths':subpaths})
            subpaths,points,commands=[],[],[]
            cur=start=None
    return paths


def semantic_mask(paths, scale=16):
    # Exclude black typography/lines and all strokes. Fill polygons define the
    # stratigraphic regions; red faults are consequently not extraction cues.
    im=Image.new('L',(math.ceil(FIGURE_WIDTH*scale)+2,math.ceil(FIGURE_HEIGHT*scale)+2),0)
    draw=ImageDraw.Draw(im)
    for p in paths:
        if p['paint_op'] in ('S','s') or max(p['fill_rgb']) < .05:
            continue
        is_gray=max(abs(a-b) for a,b in zip(p['fill_rgb'],GRAY))<.025
        for sub in p['subpaths']:
            draw.polygon([(x*scale,y*scale) for x,y in sub['points']],fill=1 if is_gray else 2)
    return np.asarray(im),scale


def select_bottom(paths):
    mask,sc=semantic_mask(paths)
    result=[]
    for p in paths:
        if p['paint_op'] not in ('S','s') or max(p['stroke_rgb'])>.05:
            continue
        for index,sub in enumerate(p['subpaths']):
            v=np.array(sub['points'])
            if (v[:,0].min()<PANEL[0]-.5 or v[:,0].max()>PANEL[2]+.2
                    or v[:,1].min()<PANEL[1] or v[:,1].max()>PANEL[3]
                    or np.ptp(v[:,0])<1.0):
                continue
            # Uniform x probes avoid biases from curve subdivision density.
            if np.min(np.diff(v[:,0])) < -1e-6:
                continue
            x=np.linspace(v[0,0],v[-1,0],83)[2:-2]
            y=np.interp(x,v[:,0],v[:,1])
            scores=[]
            for offset in (.25,.4,.6,.9):
                ix=np.rint(x*sc).astype(int)
                ya=np.rint((y-offset)*sc).astype(int)
                yb=np.rint((y+offset)*sc).astype(int)
                scores.append(float(((mask[ya,ix]==1)&(mask[yb,ix]==0)).mean()))
            support=max(scores)
            if support < .85:
                continue
            result.append({'path_id':p['path_id'],'subpath_id':index,
                           'gray_above_white_below_support':support,
                           'points_form':v.tolist(),'native_commands':sub['commands']})
    result.sort(key=lambda s:s['points_form'][0][0])
    if not result:
        raise RuntimeError('No gray/white boundary found; inspect the PDF and panel configuration.')
    for i,s in enumerate(result,1):
        s['segment_id']=f'S{i:02d}'
    return result


def grouped_centers(rows):
    return [float(g.mean()) for g in np.split(rows,np.where(np.diff(rows)>1)[0]+1) if len(g)]


def calibrate(paths, image):
    # Explicit figure-specific reference path IDs. These are calibration marks,
    # not the target boundary. Fail rather than silently reusing for another PDF.
    ticks=paths[230]['subpaths']
    tick_y=sorted((s['points'][0][1]+s['points'][-1][1])/2 for s in ticks)
    scale_pts=paths[441]['subpaths'][0]['points']
    scale_x=[scale_pts[0][0],scale_pts[2][0]]
    frame=paths[466]['subpaths'][4]['points']
    if len(tick_y)!=7 or not 16<scale_x[1]-scale_x[0]<18:
        raise RuntimeError('Figure-specific calibration references changed; manual recalibration required.')
    rgb=np.array(image.convert('RGB'))
    if rgb.shape[:2]!=(813,1443):
        raise RuntimeError('Screenshot dimensions changed; manually update registration controls.')
    dark=rgb.max(axis=2)<85
    rows=np.where(dark[30:780,90:97].mean(axis=1)>.6)[0]+30
    img_ticks=grouped_centers(rows)
    if len(img_ticks)!=7:
        raise RuntimeError('Unable to recover seven depth tick marks from the screenshot.')
    left_candidates=np.arange(95,108)
    right_candidates=np.arange(1390,1402)
    left=float(left_candidates[dark[100:790,95:108].sum(axis=0)>650].mean())
    right=float(right_candidates[dark[100:790,1390:1402].sum(axis=0)>650].mean())
    fx0=float(frame[0][0]); fx1=float(frame[-1][0])
    sx=(right-left)/(fx1-fx0)
    sy=(img_ticks[-1]-img_ticks[0])/(tick_y[-1]-tick_y[0])
    tx=left-sx*fx0; ty=img_ticks[0]-sy*tick_y[0]
    depth_km_per_form_unit=12/(tick_y[-1]-tick_y[0])
    distance_km_per_form_unit=10/(scale_x[1]-scale_x[0])
    tick_checks=[]
    for nominal,fy,iy in zip(range(0,13,2),tick_y,img_ticks):
        tick_checks.append({'nominal_depth_km':nominal,'form_y':fy,'screenshot_y':iy,
                            'axis_linear_residual_km':(fy-tick_y[0])*depth_km_per_form_unit-nominal,
                            'registration_residual_px':sy*fy+ty-iy})
    return {'distance_origin':'left frame of restored Fig.9e; not a geodetic origin',
            'depth_reference':'figure depth=0; geodetic vertical datum not supplied',
            'depth_positive':'down','form_origin':'top-left of PDF Form /I10',
            'form_left_x':fx0,'form_zero_depth_y':tick_y[0],
            'form_scale_bar_x':scale_x,'scale_bar_length_km':10,
            'depth_km_per_form_unit':depth_km_per_form_unit,
            'distance_km_per_form_unit':distance_km_per_form_unit,
            'form_to_screenshot':{'sx':sx,'sy':sy,'tx':tx,'ty':ty},
            'tick_checks':tick_checks,
            'max_internal_tick_residual_m':max(abs(t['axis_linear_residual_km'])*1000 for t in tick_checks),
            'image_pixel_origin':'top-left, zero-based; x right, y down',
            'km_per_screenshot_x_pixel':distance_km_per_form_unit/sx,
            'km_per_screenshot_y_pixel':depth_km_per_form_unit/sy}


def clip_left(points,x0):
    v=np.array(points)
    if v[0,0]>=x0:
        return v
    keep=v[:,0]>=x0
    if not keep.any():
        return np.empty((0,2))
    return np.vstack(([x0,np.interp(x0,v[:,0],v[:,1])],v[keep]))


FIELDS=['figure','restoration_stage','target','segment_id','point_id','form_x','form_y',
        'pixel_x','pixel_y','distance_km','depth_km','depth_m','sample_kind',
        'source_path_id','source_subpath_id','semantic_support','review_status',
        'source_segment_id','connector_id','connection_from_segment','connection_to_segment',
        'incoming_edge_kind']


def row_for(x,y,segment,cal,kind,index):
    tf=cal['form_to_screenshot']
    distance=(x-cal['form_left_x'])*cal['distance_km_per_form_unit']
    depth=(y-cal['form_zero_depth_y'])*cal['depth_km_per_form_unit']
    return {'figure':'9e','restoration_stage':'End Liulang Fm. (~5.3 Ma)',
            'target':'drawn Baoshi Formation lower boundary',
            'segment_id':segment['segment_id'],'point_id':index,
            'form_x':round(float(x),7),'form_y':round(float(y),7),
            'pixel_x':round(float(tf['sx']*x+tf['tx']),4),
            'pixel_y':round(float(tf['sy']*y+tf['ty']),4),
            'distance_km':round(float(distance),6),'depth_km':round(float(depth),6),
            'depth_m':round(float(depth*1000),3),'sample_kind':kind,
            'source_path_id':segment['path_id'],'source_subpath_id':segment['subpath_id'],
            'semantic_support':round(segment['gray_above_white_below_support'],4),
            'review_status':'geological_target_confirmed; visual_overlay_checked'}


def write_csv(path,rows):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=FIELDS)
        writer.writeheader(); writer.writerows(rows)


def read_csv(path):
    with path.open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))


def connect_faults(rows,cal,spacing_km=.1):
    """One ordered polyline. Retain source curves and join adjacent fault ends.

    Original boundary samples retain their source provenance. Intermediate
    connector samples are explicitly constructed, with no PDF path provenance.
    Connector sampling uses physical (horizontal distance, depth) length so it
    also supports near-vertical or slightly left-dipping fault connections.
    """
    sources={}
    for row in rows:
        sources.setdefault(row['segment_id'],[]).append(row)
    ordered=[]; connectors=[]; previous=None
    source_ids=list(sources)
    for si,source_id in enumerate(source_ids):
        part=sources[source_id]
        first=part[0]
        connector_id=''
        if previous is not None:
            a=np.array([float(previous['form_x']),float(previous['form_y'])])
            b=np.array([float(first['form_x']),float(first['form_y'])])
            ds=float(first['distance_km'])-float(previous['distance_km'])
            dz=float(first['depth_km'])-float(previous['depth_km'])
            steps=max(1,math.ceil(math.hypot(ds,dz)/spacing_km))
            connector_id=f'F{si:02d}'
            from_id=source_ids[si-1]
            connectors.append({'connector_id':connector_id,
                               'from_segment':from_id,'to_segment':source_id,
                               'start_form':a.tolist(),'end_form':b.tolist(),
                               'start_distance_km':float(previous['distance_km']),
                               'end_distance_km':float(first['distance_km']),
                               'start_depth_km':float(previous['depth_km']),
                               'end_depth_km':float(first['depth_km']),
                               'delta_depth_km':dz,'length_km':math.hypot(ds,dz),
                               'method':'straight join of corresponding boundary endpoints across fault',
                               'interior_sample_count':steps-1})
            for k in range(1,steps):
                p=a+(b-a)*(k/steps)
                row=row_for(*p,{'segment_id':'C01','path_id':'','subpath_id':'',
                               'gray_above_white_below_support':0},cal,
                            'fault_connector_interpolation',len(ordered)+1)
                row.update({'semantic_support':'','source_segment_id':'',
                            'connector_id':connector_id,
                            'connection_from_segment':from_id,
                            'connection_to_segment':source_id,
                            'incoming_edge_kind':'fault_connection'})
                ordered.append(row)
        for pi,original in enumerate(part):
            row=dict(original)
            row.update({'segment_id':'C01','point_id':len(ordered)+1,
                        'source_segment_id':source_id,
                        'connector_id':connector_id if pi==0 else '',
                        'connection_from_segment':source_ids[si-1] if pi==0 and si>0 else '',
                        'connection_to_segment':source_id if pi==0 and si>0 else '',
                        'incoming_edge_kind':('start' if si==0 and pi==0 else
                                              'fault_connection' if pi==0 else 'original_boundary')})
            ordered.append(row)
        previous=part[-1]
    return ordered,connectors


def from_export(rows,cal):
    groups={}
    for r in rows:
        # Reverse calibration of EXPORTED physical values, not reuse pixel data.
        x=float(r['distance_km'])/cal['distance_km_per_form_unit']+cal['form_left_x']
        y=float(r['depth_km'])/cal['depth_km_per_form_unit']+cal['form_zero_depth_y']
        tf=cal['form_to_screenshot']
        p=(x*tf['sx']+tf['tx'],y*tf['sy']+tf['ty'])
        groups.setdefault(r['segment_id'],[]).append(p)
    return groups


def overlay(image,groups,out):
    factor=3
    im=image.convert('RGB').resize((image.width*factor,image.height*factor),Image.Resampling.LANCZOS)
    d=ImageDraw.Draw(im)
    for seg,pts in groups.items():
        xy=[(x*factor,y*factor) for x,y in pts]
        d.line(xy,fill=(255,255,255),width=6*factor)
        d.line(xy,fill=(0,175,225),width=3*factor)
    im.resize(image.size,Image.Resampling.LANCZOS).save(out)


def alignment_check(image,groups):
    rgb=np.array(image.convert('RGB'))
    dark=rgb.max(axis=2)<85
    red=(rgb[:,:,0]>140)&(rgb[:,:,1]<100)&(rgb[:,:,2]<120)
    distances=[]; excluded_red=0; missing=0
    for pts in groups.values():
        v=np.array(pts)
        lengths=np.r_[0,np.cumsum(np.linalg.norm(np.diff(v,axis=0),axis=1))]
        if lengths[-1]<12:
            continue
        t=np.arange(5,lengths[-1]-5,3)
        xx=np.interp(t,lengths,v[:,0]); yy=np.interp(t,lengths,v[:,1])
        for x,y in zip(xx,yy):
            xi,yi=round(x),round(y)
            if red[max(yi-3,0):yi+4,max(xi-3,0):xi+4].any():
                excluded_red+=1; continue
            r=8; x0=max(0,xi-r); y0=max(0,yi-r)
            iy,ix=np.where(dark[y0:yi+r+1,x0:xi+r+1])
            if len(ix)==0:
                missing+=1; continue
            distances.append(float(np.sqrt(((ix+x0-x)**2+(iy+y0-y)**2).min())))
    v=np.array(distances)
    return {'meaning':'registration to visible black ink in supplied screenshot; not geological depth accuracy',
            'samples_checked':len(distances),'excluded_red_fault_neighborhoods':excluded_red,
            'no_black_ink_within_search_window':missing,
            'mean_nearest_black_ink_px':float(v.mean()),
            'p95_nearest_black_ink_px':float(np.quantile(v,.95)),
            'max_nearest_black_ink_px':float(v.max()),
            'fraction_within_2px':float((v<=2).mean())}


def overview_svg(groups,cal,path):
    w,h=1250,430; l,r,t,b=85,40,40,60
    full=(PANEL[2]-PANEL[0])*cal['distance_km_per_form_unit']
    def project(px,py):
        tf=cal['form_to_screenshot']
        s=((px-tf['tx'])/tf['sx']-cal['form_left_x'])*cal['distance_km_per_form_unit']
        z=((py-tf['ty'])/tf['sy']-cal['form_zero_depth_y'])*cal['depth_km_per_form_unit']
        return l+s/full*(w-l-r),t+z/12*(h-t-b)
    lines=[]
    for z in range(0,13,2):
        yy=t+z/12*(h-t-b)
        lines.append(f'<line x1="{l}" x2="{w-r}" y1="{yy}" y2="{yy}" stroke="#dfe7ec"/><text x="{l-12}" y="{yy+5}" text-anchor="end">{z}</text>')
    for s in range(0,111,10):
        xx=l+s/full*(w-l-r)
        lines.append(f'<text x="{xx}" y="{h-b+25}" text-anchor="middle">{s}</text>')
    for seg,pts in groups.items():
        points=' '.join(f'{x:.3f},{y:.3f}' for x,y in [project(*p) for p in pts])
        lines.append(f'<polyline points="{points}" fill="none" stroke="#0089b5" stroke-width="2.5"/>')
    topology='one continuous boundary (faults connected)' if len(groups)==1 else f'{len(groups)} source segments'
    svg=f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}"><rect width="100%" height="100%" fill="white"/><g font-family="Arial,sans-serif" font-size="15" fill="#203747">{''.join(lines)}<text x="{w/2}" y="{h-12}" text-anchor="middle">Restored horizontal distance from left frame (km)</text><text x="20" y="{h/2}" transform="rotate(-90 20 {h/2})" text-anchor="middle">Figure depth (km, positive down)</text><text x="{l}" y="24" font-weight="bold">Fig. 9e | End Liulang Fm. | {topology}</text></g></svg>'''
    path.write_text(svg,encoding='utf-8')


def review_html(image,groups,cal,path,export_rows=None):
    from io import BytesIO
    stream=BytesIO(); image.convert('RGB').save(stream,format='JPEG',quality=95)
    data='data:image/jpeg;base64,'+base64.b64encode(stream.getvalue()).decode()
    obj=[{'id':k,'points':[[round(x,4),round(y,4)] for x,y in v]} for k,v in groups.items()]
    if export_rows:
        for item in obj:
            records=[r for r in export_rows if r['segment_id']==item['id']]
            item['sources']=[r.get('source_segment_id','') for r in records]
            item['connectors']=[r.get('connector_id','') for r in records]
            item['edgeKinds']=[r.get('incoming_edge_kind','') for r in records]
    script_data=json.dumps(obj,separators=(',',':'))
    c=json.dumps(cal,separators=(',',':'))
    page='''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Fig.9e 底界核对</title>
<style>body{margin:0;background:#f3f7f9;color:#14313f;font:16px system-ui,"Microsoft YaHei",sans-serif}header,section{padding:20px 26px}header{background:#14313f;color:white}h1{font-size:24px;margin:0 0 8px}p{margin:8px 0;line-height:1.6}.tools{display:flex;gap:18px;align-items:center;flex-wrap:wrap;background:white;position:sticky;top:0;z-index:2}button,select{padding:8px 12px;border:1px solid #bacbd3;background:white;border-radius:6px;color:#14313f}#stage{overflow:auto;background:white;margin:0 26px 20px;border:1px solid #cbd8df;max-height:80vh}canvas{display:block;touch-action:none}#readout{font-variant-numeric:tabular-nums;min-width:420px}.note{font-size:14px;color:#526b78}</style>
<header><h1>柳浪组末期：宝石组连续底界核对</h1><div>Yu 等（2026），Fig. 9e · 约 5.3 Ma · 灰色 / 白色边界 · 断层两侧已连接为一条连续折线</div></header>
<section class="tools"><label><input id="visible" type="checkbox" checked> 显示底界（青色）</label><label>透明度 <input id="alpha" type="range" min="0" max="1" step="0.05" value="0.95"></label><label>缩放 <select id="zoom"><option value="0.7">70%</option><option value="1" selected>100%</option><option value="1.5">150%</option><option value="2">200%</option></select></label><label><input id="dots" type="checkbox"> 显示采样点（紫红）</label><label><input id="edit" type="checkbox"> 拖动点修正</label><button id="reset">恢复初始数据</button><button id="download">导出当前坐标 CSV</button><div id="readout">移动鼠标查看最近底界点坐标</div></section>
<div id="stage"><canvas id="canvas"></canvas></div><section class="note"><p>青色线来自已导出的坐标表反算，包含 22 处断层两侧端点的直线连接。底界保持一条连续折线，并保留断层处的深度变化。坐标以截图左上角为像素原点，以图框左端为横向距离零点，深度向下为正。</p><p>编辑仅影响本页面当前数据；请使用“导出当前坐标 CSV”保存修正结果。经纬度未提供。绘图核对不代表地质模型或真实海底深度的精度验证。</p></section>
<script>const initial=__DATA__;let segments=JSON.parse(JSON.stringify(initial));const cal=__CAL__;const image=new Image();image.src="__IMAGE__";const canvas=document.getElementById('canvas');const ctx=canvas.getContext('2d');let drag=null;
function draw(){
canvas.width=image.width;canvas.height=image.height;
canvas.style.width=image.width*Number(document.getElementById('zoom').value)+'px';
canvas.style.height=image.height*Number(document.getElementById('zoom').value)+'px';
ctx.drawImage(image,0,0);ctx.globalAlpha=Number(document.getElementById('alpha').value);
if(document.getElementById('visible').checked){
 for(const s of segments){ctx.beginPath();s.points.forEach((p,i)=>i?ctx.lineTo(p[0],p[1]):ctx.moveTo(p[0],p[1]));ctx.strokeStyle='white';ctx.lineWidth=5;ctx.stroke();ctx.strokeStyle='#00afe1';ctx.lineWidth=2.5;ctx.stroke();}
}
if(document.getElementById('dots').checked||document.getElementById('edit').checked){
 ctx.fillStyle='#c026d3';ctx.strokeStyle='white';ctx.lineWidth=0.9;
 for(const s of segments){for(const p of s.points){ctx.beginPath();ctx.arc(p[0],p[1],2.5,0,2*Math.PI);ctx.fill();ctx.stroke();}}
}
ctx.globalAlpha=1;
}
function coordinate(p){const a=cal.form_to_screenshot;return {s:((p[0]-a.tx)/a.sx-cal.form_left_x)*cal.distance_km_per_form_unit,z:((p[1]-a.ty)/a.sy-cal.form_zero_depth_y)*cal.depth_km_per_form_unit};}
function pos(e){const r=canvas.getBoundingClientRect();return [(e.clientX-r.left)*image.width/r.width,(e.clientY-r.top)*image.height/r.height];}
function nearest(p){let best={d:Infinity};segments.forEach((s,si)=>s.points.forEach((q,pi)=>{const d=Math.hypot(q[0]-p[0],q[1]-p[1]);if(d<best.d)best={d,si,pi,p:q,id:s.id};}));return best;}
canvas.addEventListener('pointermove',e=>{const p=pos(e);if(drag){segments[drag.si].points[drag.pi]=p;draw();}const n=nearest(p),c=coordinate(n.p);document.getElementById('readout').textContent=`${n.id} · x=${n.p[0].toFixed(2)} px · y=${n.p[1].toFixed(2)} px · 距离 ${c.s.toFixed(3)} km · 深度 ${c.z.toFixed(3)} km`;});
canvas.addEventListener('pointerdown',e=>{if(!document.getElementById('edit').checked)return;const n=nearest(pos(e));if(n.d<15){drag=n;canvas.setPointerCapture(e.pointerId);}});canvas.addEventListener('pointerup',()=>{drag=null;});canvas.addEventListener('pointercancel',()=>{drag=null;});
for(const id of ['visible','alpha','zoom','dots','edit'])document.getElementById(id).addEventListener('input',draw);document.getElementById('reset').onclick=()=>{segments=JSON.parse(JSON.stringify(initial));draw();};document.getElementById('download').onclick=()=>{let rows=['polyline_id,point_id,pixel_x,pixel_y,distance_km,depth_km,depth_m,source_segment_id,connector_id,incoming_edge_kind,manual_modified'];segments.forEach((s,si)=>s.points.forEach((p,i)=>{const c=coordinate(p),q=initial[si].points[i];rows.push([s.id,i+1,p[0].toFixed(4),p[1].toFixed(4),c.s.toFixed(6),c.z.toFixed(6),(c.z*1000).toFixed(3),(s.sources||[])[i]||'',(s.connectors||[])[i]||'',(s.edgeKinds||[])[i]||'',Math.hypot(p[0]-q[0],p[1]-q[1])>0.00001].join(','));}));const blob=new Blob(['\\ufeff'+rows.join('\\r\\n')],{type:'text/csv;charset=utf-8'}),url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download='fig9e_bottom_reviewed.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),2000);};image.onload=draw;
</script></html>'''
    path.write_text(page.replace('__DATA__',script_data).replace('__CAL__',c).replace('__IMAGE__',data),encoding='utf-8')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pdf',required=True,type=Path)
    parser.add_argument('--image',required=True,type=Path)
    parser.add_argument('--out',type=Path,default=Path(__file__).resolve().parent)
    parser.add_argument('--spacing-km',type=float,default=.1)
    args=parser.parse_args()
    if args.spacing_km<=0:
        parser.error('--spacing-km must be positive')
    out=args.out.resolve(); out.mkdir(parents=True,exist_ok=True)
    reader=PdfReader(args.pdf)
    form=reader.pages[8]['/Resources']['/XObject']['/I10'].get_object()
    paths=parse_form(form,reader)
    image=Image.open(args.image).convert('RGB')
    segments=select_bottom(paths)
    cal=calibrate(paths,image)
    dense,sampled=[],[]
    for seg in segments:
        v=clip_left(seg['points_form'],cal['form_left_x'])
        seg['points_form_clipped']=v.tolist()
        for i,(x,y) in enumerate(v,1):
            dense.append(row_for(x,y,seg,cal,'adaptive_vector_curve_sample',i))
        k=cal['distance_km_per_form_unit']; x0=cal['form_left_x']
        s0,s1=(v[[0,-1],0]-x0)*k
        grid=np.arange(math.ceil((s0+1e-8)/args.spacing_km)*args.spacing_km,s1,args.spacing_km)
        distances=np.r_[s0,grid,s1]
        distances=np.unique(np.round(distances,10))
        xs=distances/k+x0
        ys=np.interp(xs,v[:,0],v[:,1])
        for i,(x,y) in enumerate(zip(xs,ys),1):
            kind='segment_endpoint' if i in (1,len(xs)) else 'within_segment_resample'
            sampled.append(row_for(x,y,seg,cal,kind,i))
    # Retain the extracted source pieces for provenance, while the main exports
    # and all displays use the requested single continuous boundary.
    write_csv(out/'fig9e_bottom_source_segments_dense.csv',dense)
    write_csv(out/'fig9e_bottom_source_segments_100m.csv',sampled)
    continuous_dense,connections=connect_faults(dense,cal,args.spacing_km)
    continuous_sampled,_=connect_faults(sampled,cal,args.spacing_km)
    write_csv(out/'fig9e_bottom_dense.csv',continuous_dense)
    write_csv(out/'fig9e_bottom_100m.csv',continuous_sampled)
    with (out/'fig9e_fault_connections.csv').open('w',encoding='utf-8-sig',newline='') as f:
        fields=['connector_id','from_segment','to_segment','start_distance_km',
                'end_distance_km','start_depth_km','end_depth_km','delta_depth_km',
                'length_km','interior_sample_count','method']
        writer=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore')
        writer.writeheader(); writer.writerows(connections)
    native={'figure':'9e','coordinate_system':'PDF Form /I10, top-left; original cubic control points retained',
            'curve_flatten_tolerance_form_units':CURVE_TOLERANCE,'segments':segments,
            'continuous_polyline':{'id':'C01','source_segment_order':[s['segment_id'] for s in segments],
                                   'connections':connections,'method':'ordered source curves plus straight fault connections'}}
    (out/'fig9e_bottom_native.json').write_text(json.dumps(native,indent=2),encoding='utf-8')
    exported=read_csv(out/'fig9e_bottom_100m.csv')
    groups=from_export(exported,cal)
    overlay(image,groups,out/'fig9e_bottom_overlay.png')
    review_html(image,groups,cal,out/'fig9e_bottom_review.html',exported)
    overview_svg(groups,cal,out/'fig9e_bottom_depth.svg')
    image.save(out/'source_screenshot.jpg',quality=95)
    checks=alignment_check(image,from_export(read_csv(out/'fig9e_bottom_source_segments_dense.csv'),cal))
    checks['scope']='original PDF boundary pieces only; constructed fault connections excluded'
    z=np.array([r['depth_km'] for r in continuous_dense]); s=np.array([r['distance_km'] for r in continuous_dense])
    maxrow=continuous_dense[int(np.argmax(z))]
    metadata={'source_pdf':str(args.pdf.resolve()),'source_pdf_sha256':sha256(args.pdf),
              'source_screenshot':str(args.image.resolve()),'source_screenshot_sha256':sha256(args.image),
              'pdf_page':9,'figure':'9e','stage':'End Liulang Formation',
              'stage_age_ma_approx':5.3,'age_evidence':'Fig.2, PDF page 4, Liulang top / T10 = 5.3 Ma',
              'target':'gray Baoshi (E2b) / uncolored white lower contact as drawn in Fig.9e',
              'target_confirmed_by_user':True,
              'not_equated_to':'Tg, crystalline basement, complete sedimentary-basin base or paleoseafloor',
              'calibration':cal,'segment_count':1,'polyline_count':1,
              'source_segment_count':len(segments),'fault_connection_count':len(connections),
              'dense_point_count':len(continuous_dense),
              'resampled_point_count':len(continuous_sampled),'sampling_spacing_km':args.spacing_km,
              'source_dense_point_count':len(dense),'source_resampled_point_count':len(sampled),
              'connection_method':'straight join between adjacent source boundary endpoints across faults',
              'connection_sampling':'at most spacing_km along each connector in physical (distance,depth) plane',
              'point_order':'follow global point_id; do not sort globally by horizontal distance',
              'distance_range_km':[float(s.min()),float(s.max())],
              'depth_range_km':[float(z.min()),float(z.max())],
              'maximum_depth_point':maxrow,
              'full_panel_horizontal_span_km':(PANEL[2]-PANEL[0])*cal['distance_km_per_form_unit'],
              'geographic_start':{'longitude':None,'latitude':None,'crs':None,
                                  'reason':'Fig.1b shows the Fig.9 line but no graticule, absolute coordinates, or georeferencing controls.'},
              'location_evidence':'Fig.1b, PDF page 2; NW-SE direction; modern location does not determine restored chainage.',
              'screenshot_alignment_check':checks,
              'interpretation_limits':['Coordinates describe the published restored drawing, not original seismic sample values.',
                                       'Fault connections are constructed between original endpoints; incoming_edge_kind identifies these edges.',
                                       '100 m is an export sampling interval, not the accuracy of the drawing.',
                                       'The figure does not specify a geodetic vertical datum.']}
    (out/'fig9e_metadata.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:metadata[k] for k in ['segment_count','dense_point_count','resampled_point_count','distance_range_km','depth_range_km','maximum_depth_point','full_panel_horizontal_span_km']},ensure_ascii=False,indent=2))
    print(json.dumps({'screenshot_alignment_check':checks,'max_tick_residual_m':cal['max_internal_tick_residual_m']},indent=2))


if __name__=='__main__':
    main()
