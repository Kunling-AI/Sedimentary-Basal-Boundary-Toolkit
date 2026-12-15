"""Run one configured section or a batch; the Codex skill prepares its inputs."""
import argparse
import csv
import html
import json
import math
from pathlib import Path
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw
import extract_bottom_up as scan
import validated_bottom as validated
import auto_prepare
import point_table

# Fingerprints protect this figure-specific calibration from accidental reuse.
PDF_SHA='b2f35300798581765a1c633477a1b7641e7744c7b9b2b2e4389c99be7d2314f9'
IMAGE_SHA='501367c403f836a3c776dadffc64a7259abd6d4f83af47adc84e32ba7ba1d2b3'


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def write_json(path,value):
    Path(path).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')


def locate(base,value):
    p=Path(value)
    return p.resolve() if p.is_absolute() else (base/p).resolve()


def calibration(config):
    evidence=config.get('automatic_calibration') or {}
    frame=point_table.panel_frame(config,{})
    unresolved_panel=point_table.automatic_panel(config) and (point_table.distance_scale(evidence.get('accepted_scale')) is None or point_table.unsupported_depth_origin(evidence))
    if config.get('coordinate_units')=='pixel' or unresolved_panel or not frame:
        roi=config['roi_px']
        return {'form_to_screenshot':{'sx':1,'sy':1,'tx':0,'ty':0},
                'form_left_x':float(roi[0]),'form_zero_depth_y':float(roi[1]),
                'distance_km_per_form_unit':1.,'depth_km_per_form_unit':1.,
                'physical_calibrated':False,'coordinate_units':'pixel',
                'image_provenance':config.get('image_provenance',{}),
                'depth_reference':'uncalibrated image pixels; no depth in km',
                'image_pixel_origin':'cropped image top-left, zero-based'}
    c=config['calibration']; bar=np.asarray(c['scale_bar_px'],dtype=float)
    ticks=np.asarray(c['depth_ticks'],dtype=float)
    if bar.shape!=(2,) or not np.isfinite(bar).all() or abs(bar[1]-bar[0])<1e-8 or not point_table.number(c['scale_bar_km']) or c['scale_bar_km']<=0:
        raise ValueError('Invalid horizontal scale bar.')
    if ticks.ndim!=2 or ticks.shape[1]!=2 or len(ticks)<2 or not np.isfinite(ticks).all() or np.ptp(ticks[:,0])<=0:
        raise ValueError('At least two different depth tick positions are required.')
    slope,intercept=np.polyfit(ticks[:,0],ticks[:,1],1)
    if slope<=0:
        raise ValueError('Depth must increase downward; supply depth in km.')
    return {'form_to_screenshot':{'sx':1,'sy':1,'tx':0,'ty':0},
            'physical_calibrated':True,'image_provenance':config.get('image_provenance',{}),
            'form_left_x':float(frame[0]),'form_zero_depth_y':float(frame[1]),
            'distance_km_per_form_unit':float(c['scale_bar_km']/abs(bar[1]-bar[0])),
            'depth_km_per_form_unit':float(slope),
            'depth_reference':'panel top boundary; positive downward',
            'depth_positive':'down','image_pixel_origin':'top-left, zero-based',
            'tick_residuals_km':(ticks[:,1]-(ticks[:,0]*slope+intercept)).tolist()}


def prepare_raster(config,base,image,roi):
    im=Image.open(locate(base,config['boundary_mask'])).convert('L')
    if im.size!=image.size: raise ValueError('Mask size differs from source image.')
    array=np.asarray(im); threshold=config.get('mask_threshold',128)
    foreground=config.get('mask_foreground','dark')
    if foreground not in ('dark','light'): raise ValueError('mask_foreground must be dark or light.')
    valid=array<threshold if foreground=='dark' else array>=threshold
    excluded=Image.new('L',image.size,0); draw=ImageDraw.Draw(excluded)
    e=config.get('exclusions',{})
    for p in e.get('polygons_px',[]): draw.polygon([tuple(q) for q in p],fill=255)
    for line in e.get('lines_px',[]):
        draw.line([tuple(q) for q in line['points']],fill=255,width=max(1,round(line['width_px'])))
    valid &= ~np.asarray(excluded,dtype=bool)
    if config.get('exclude_mask'):
        extra=Image.open(locate(base,config['exclude_mask'])).convert('L')
        if extra.size!=image.size: raise ValueError('Exclusion mask size differs from image.')
        valid &= np.asarray(extra)<128
    rows,cols=np.indices(valid.shape)
    valid &= (cols>=roi[0])&(cols<=roi[2])&(rows>=roi[1])&(rows<=roi[3])
    return valid


def generic_run(config,base,out):
    image=Image.open(locate(base,config['image'])).convert('RGB')
    roi=np.asarray(config['roi_px'],dtype=float)
    if (roi.shape!=(4,) or not np.isfinite(roi).all() or roi[0]<0 or roi[1]<0 or
        roi[2]>=image.width or roi[3]>=image.height or roi[0]>=roi[2] or roi[1]>=roi[3]):
        raise ValueError('roi_px must be inside the original image.')
    step=float(config.get('step_px',1))
    if not math.isfinite(step) or step<=0: raise ValueError('step_px must be positive.')
    cal=calibration(config); mode=config['mode']; raw=[]; observed=[]
    xs=np.arange(roi[0],roi[2]+1e-9,step)
    if mode=='raster-mask':
        if not step.is_integer(): raise ValueError('Raster step_px must be an integer.')
        xs=np.arange(math.ceil(roi[0]),math.floor(roi[2])+1,int(step))
        valid=prepare_raster(config,base,image,roi)
        lowest=scan.raster_first_intersections(valid)
        Image.fromarray(np.where(valid,0,255).astype('uint8')).save(out/'prepared_boundary_mask.png')
    else:
        entries=read_json(locate(base,config['candidates']))['boundaries']; sources=[]
        ids=set()
        for i,s in enumerate(entries):
            points=np.asarray(s['points_px'],dtype=float); sid=s.get('id',f'S{i+1:02d}')
            if points.ndim!=2 or points.shape[1]!=2 or len(points)<2 or not np.isfinite(points).all():
                raise ValueError('Each boundary requires at least two finite pixel points.')
            if sid in ids: raise ValueError('Boundary ids must be unique.')
            ids.add(sid)
            sources.append({'points_form':points.tolist(),'path_id':i,'subpath_id':0,
                            'source_segment_id':sid,'geometry_support':None})
        if not sources: raise ValueError('No prepared vector boundaries supplied.')
        event_xs=[p[0] for s in sources for p in (s['points_form'][0],s['points_form'][-1])
                  if roi[0]<=p[0]<=roi[2]]
        xs=np.unique(np.r_[xs,event_xs])
        preview=Image.new('RGB',image.size,'white'); d=ImageDraw.Draw(preview)
        for s in sources: d.line([tuple(p) for p in s['points_form']],fill='black',width=2)
        preview.save(out/'prepared_boundary_mask.png')
    run=1; previous=None
    for trace,x in enumerate(xs,1):
        if mode=='raster-mask':
            bottom=lowest[int(x)]
            if np.isnan(bottom): hit=None
            else:
                bottom=int(bottom); top=bottom
                while top>0 and valid[top-1,int(x)]: top-=1
                if previous is not None and x-previous>step+1e-8: run+=1
                source={'source_segment_id':f'S{run:02d}','path_id':'','subpath_id':'','geometry_support':None}
                hit={'x':x,'y':(top+bottom)/2,'source':source,'intersection_count':1}
        else:
            hit=scan.vector_first_intersection(sources,x,roi[3],roi[1])
        if hit is None:
            raw.append({'trace_id':trace,'status':'no_valid_intersection','pixel_x':float(x),
                        'distance_km':(x-cal['form_left_x'])*cal['distance_km_per_form_unit']})
        else:
            row=scan.hit_row(hit,cal,'vertical_first_intersection')
            raw.append(dict(row,trace_id=trace,status='first_intersection'))
            observed.append(row); previous=x
    if len(observed)<2: raise ValueError('Fewer than two valid first intersections; revise prepared boundaries.')
    # Explicit fault ranges split source runs so the shared connector routine
    # labels these edges without inferring a fault from slope alone.
    faults=config.get('fault_ranges_px',[])
    original_ids=[r['source_segment_id'] for r in observed]
    zone=0
    for i in range(1,len(observed)):
        a,b=observed[i-1]['pixel_x'],observed[i]['pixel_x']
        if any(a<max(r) and b>min(r) for r in faults):
            zone+=1
        if zone:
            observed[i]['source_segment_id']=original_ids[i]+f'_zone_{zone}'
    spacing=float(config.get('connection_step_km',.1))
    if spacing<=0 or not math.isfinite(spacing): raise ValueError('connection_step_km must be positive.')
    continuous,connections=scan.connect_hits(observed,cal,spacing)
    scan.write_table(out/'first_intersection_columns.csv',raw,['trace_id','status']+scan.FIELDS[2:])
    scan.write_table(out/'bottom_continuous.csv',continuous,scan.FIELDS)
    scan.write_table(out/'connections.csv',connections,list(connections[0]) if connections else ['connector_id'])
    with (out/'bottom_continuous.csv').open(encoding='utf-8-sig') as stream:
        exported=[dict(r,segment_id=r['polyline_id']) for r in csv.DictReader(stream)]
    groups=scan.utils.from_export(exported,cal)
    scan.utils.overlay(image,groups,out/'bottom_overlay.png')
    scan.utils.review_html(image,groups,cal,out/'bottom_review.html',exported)
    page=(out/'bottom_review.html').read_text(encoding='utf-8')
    page=page.replace('柳浪组末期：宝石组连续底界核对','沉积底界逐道核对')
    page=page.replace('Yu 等（2026），Fig. 9e · 约 5.3 Ma · 灰色 / 白色边界 · 断层两侧已连接为一条连续折线',
                      html.escape(config.get('name','section'))+' · '+html.escape(config.get('restoration_stage','阶段未提供')))
    page=page.replace('包含 22 处断层两侧端点的直线连接','包含显式标记的来源切换或空缺连接')
    (out/'bottom_review.html').write_text(page,encoding='utf-8')
    values=np.array([[float(r['distance_km']),float(r['depth_km'])] for r in exported])
    low=values.min(axis=0); high=values.max(axis=0); span=np.maximum(high-low,1e-6)
    points=' '.join(f'{70+(s-low[0])/span[0]*1080:.3f},{45+(z-low[1])/span[1]*315:.3f}' for s,z in values)
    title=html.escape(config.get('name','section'))
    svg=f'<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="420"><rect width="100%" height="100%" fill="white"/><text x="70" y="25">{title}</text><polyline points="{points}" fill="none" stroke="#0089b5" stroke-width="2.5"/><text x="70" y="395">Distance: {low[0]:.3f}–{high[0]:.3f} km; depth: {low[1]:.3f}–{high[1]:.3f} km, positive down</text></svg>'
    (out/'bottom_depth.svg').write_text(svg,encoding='utf-8')
    return {'regular_trace_count':len(raw),'regular_detected_count':len(observed),
            'regular_missing_count':len(raw)-len(observed),'continuous_point_count':len(continuous),
            'constructed_connection_count':len(connections),'calibration':cal,
            'geographic_start':config.get('geographic_start',{'longitude':None,'latitude':None})}


def run_job(job_path):
    job_path=Path(job_path).resolve(); base=job_path.parent; config=read_json(job_path)
    mode=config.get('mode'); out=locate(base,config['out']); out.mkdir(parents=True,exist_ok=True)
    if mode=='auto-paper':
        import auto_paper
        return auto_paper.run(config,base,out)
    if mode=='yu-fig9e':
        pdf=locate(base,config['pdf']); image=locate(base,config['image'])
        if scan.utils.sha256(pdf)!=PDF_SHA or scan.utils.sha256(image)!=IMAGE_SHA:
            raise ValueError('Yu Fig.9e profile requires the verified original PDF and screenshot; prepare a new generic job.')
        meta=validated.run(config,base,out,calibration)
    elif mode=='auto-raster':
        original=config.copy()
        if not config.get('export_metadata') or config.get('pdf'):
            context=point_table.document_context(config,base,Image.open(locate(base,config['image'])))
            config['export_metadata']=point_table.section_context(context,1,{}) if context.get('_verified_yu_fig9') else context
        if config.get('crop_px') is not None:
            image=Image.open(locate(base,config['image'])).convert('RGB');box=np.asarray(config['crop_px'],dtype=float)
            if (box.shape!=(4,) or not np.isfinite(box).all() or box[0]<0 or box[1]<0 or
                box[2]>image.width or box[3]>image.height or box[0]>=box[2] or box[1]>=box[3]):
                raise ValueError('crop_px must be inside the input image; right/bottom are exclusive.')
            box=[int(v) for v in box];crop=out/'cropped_input.png';image.crop(box).save(crop)
            config=dict(config,image=str(crop),roi_px=[0,0,box[2]-box[0]-1,box[3]-box[1]-1],
                        image_provenance=dict(config.get('image_provenance',{}),crop_origin_px=box[:2]))
        config.setdefault('coordinate_units','pixel' if not config.get('calibration') else 'km')
        config.setdefault('roi_px',[0,0,Image.open(locate(base,config['image'])).width-1,Image.open(locate(base,config['image'])).height-1])
        prepared=auto_prepare.prepare(config,base,out)
        meta=validated.run(prepared,base,out,calibration)
        meta['automatic_preparation']=prepared['auto_report'];meta['original_job_config']=original
    elif mode in ('vector-candidates','raster-mask'):
        meta=validated.run(config,base,out,calibration)
    else: raise ValueError('Unknown mode: '+str(mode))
    meta.update({'agent_skill':'sediment-bottom-agent','job':str(job_path),
                 'job_config':config,'review_status':'awaiting_visual_review',
                 'image_sha256':scan.utils.sha256(locate(base,config['image']))})
    if config.get('pdf'): meta['pdf_sha256']=scan.utils.sha256(locate(base,config['pdf']))
    if config.get('automatic_calibration'):meta['automatic_calibration']=config['automatic_calibration']
    graph=read_json(out/'graph.json')
    point_table.write_export(config,graph,meta,out)
    validated.render(Image.open(out/'source_preview.png').convert('RGB'),graph,out)
    write_json(out/'metadata.json',meta)
    write_json(out/'run_metadata.json',meta)
    notes=out/'review_notes.md'
    if not notes.exists():
        notes.write_text('# 底界核对记录\n\n状态：待本次会话目视核对。\n\n- 图号、恢复阶段及证据：\n- 标定来源与刻度残差：\n- 右端、断层、最深处核对：\n- 来源切换连接与实际断层的区别：\n- 未解决位置：\n- 经纬度依据（无依据留空）：\n',encoding='utf-8')
    return {'job':str(job_path),'status':'success','out':str(out),
            'continuous_point_count':meta['continuous_point_count']}


def main():
    p=argparse.ArgumentParser(description=__doc__); group=p.add_mutually_exclusive_group(required=True)
    group.add_argument('--job',type=Path); group.add_argument('--batch',type=Path); args=p.parse_args()
    if args.job: print(json.dumps(run_job(args.job),ensure_ascii=False,indent=2)); return
    manifest=args.batch.resolve(); data=read_json(manifest); results=[]
    output_dirs=set()
    for name in data['jobs']:
        job=locate(manifest.parent,name)
        try:
            config=read_json(job); target=locate(job.parent,config['out'])
            if target in output_dirs: raise ValueError('Duplicate batch output directory.')
            output_dirs.add(target); results.append(run_job(job))
        except Exception as error: results.append({'job':str(job),'status':'failed','reason':str(error)})
    summary=locate(manifest.parent,data.get('summary','batch_summary.json'))
    summary.parent.mkdir(parents=True,exist_ok=True); write_json(summary,{'results':results})
    print(json.dumps({'summary':str(summary),'jobs':len(results),'failed':sum(r['status']=='failed' for r in results)},ensure_ascii=False))
    if any(r['status']=='failed' for r in results): sys.exit(1)


if __name__=='__main__': main()
