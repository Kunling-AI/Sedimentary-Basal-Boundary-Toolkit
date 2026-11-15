"""Split a complete figure, infer calibration where supported, run each panel."""
from pathlib import Path
import json,math,re,subprocess,html
import numpy as np
from PIL import Image,ImageDraw,ImageFont
from pypdf import PdfReader
import auto_prepare
import point_table


def detect_panels(image):
    rgb=np.asarray(image.convert('RGB'));dark=rgb.max(axis=2)<85;h,w=dark.shape
    minimum=max(100,round(w*.08));segments=[]
    for y,row in enumerate(dark):
        for a,b in auto_prepare.runs(row):
            if b-a+1>=minimum:segments.append([int(a),y,int(b),y])
    grouped=[]
    for seg in segments:
        match=next((g for g in reversed(grouped[-30:]) if seg[1]-g[3]<=4 and
                    abs(seg[0]-g[0])<=4 and abs(seg[2]-g[2])<=4),None)
        if match:match[3]=seg[1]
        else:grouped.append(seg.copy())
    lines=[[a,(y1+y2)/2,b] for a,y1,b,y2 in grouped];boxes=[]
    for i,(left,top,right) in enumerate(lines):
        for ll,bottom,rr in lines[i+1:]:
            width=right-left;height=bottom-top
            if abs(ll-left)>4 or abs(rr-right)>4 or height<max(50,h*.035) or not .8<width/height<15:continue
            if any(abs(x-left)<=4 and abs(z-right)<=4 and top+5<yy<bottom-5 for x,yy,z in lines):continue
            ys=slice(math.ceil(top),math.floor(bottom)+1)
            side_columns=[np.arange(max(0,x-5),min(w,x+6)) for x in (round(left),round(right))]
            side_scores=[dark[ys,columns].mean(axis=0) for columns in side_columns]
            supports=[max(scores) for scores in side_scores]
            if min(supports)<.96:continue
            refined=[int(round(float(np.mean(columns[scores>=scores.max()-.01])))) for columns,scores in zip(side_columns,side_scores)]
            box=[refined[0],int(round(top)),refined[1],int(round(bottom))]
            if not any(max(abs(np.array(box)-b))<6 for b in boxes):boxes.append(box)
    if not boxes:
        # A single already-cropped unframed section can still be attempted.
        boxes=[[0,0,w-1,h-1]]
        method='single image fallback; panel split uncertain'
    else:method='horizontal frame pairs with continuous side walls; internal frame pairs excluded'
    # Reading order: columns left-to-right, then top-to-bottom within a column.
    boxes.sort(key=lambda b:(round(b[0]/max(20,w*.12)),b[1]))
    return boxes,method


def ocr(image,out,name):
    script=Path(__file__).with_name('ocr_words.ps1');exe=Path('C:/Windows/System32/WindowsPowerShell/v1.0/powershell.exe')
    if not exe.is_file():return {'words':[],'error':'Windows OCR runtime unavailable'}
    ratio=min(1.,2400/max(image.size));small=image.resize((round(image.width*ratio),round(image.height*ratio))) if ratio<1 else image
    path=out/(name+'.png');small.convert('RGB').save(path)
    try:
        result=subprocess.run([str(exe),'-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',str(script),'-ImagePath',str(path)],capture_output=True,encoding='utf-8',errors='replace',timeout=45)
        data=json.loads(result.stdout)
        for word in data['words']:
            for key in ('x','y','width','height'):word[key]/=ratio
        return data
    except Exception as error:return {'words':[],'error':'OCR unavailable or failed: '+str(error)[:160]}


def glyphs(image):
    rgb=np.asarray(image.convert('RGB')).astype('int16')
    ink=(rgb.max(axis=2)<150)&(np.ptp(rgb,axis=2)<60);lab,sizes=auto_prepare.labels(ink);parts=[]
    for ident,size in sizes.items():
        if size<4:continue
        yy,xx=np.where(lab==ident)
        if len(xx):parts.append((int(xx.min()),Image.fromarray(ink[yy.min():yy.max()+1,xx.min():xx.max()+1].astype('uint8')*255)))
    minimum_height=max((p.height for _,p in parts),default=0)*.5
    return [p for x,p in sorted(parts,key=lambda v:v[0]) if p.height>=minimum_height]


def normalized(glyph):
    glyph=glyph.crop(glyph.getbbox());factor=min(22/max(glyph.width,1),34/max(glyph.height,1))
    resized=glyph.resize((max(1,round(glyph.width*factor)),max(1,round(glyph.height*factor))))
    canvas=Image.new('L',(24,36),0);canvas.paste(resized,((24-resized.width)//2,(36-resized.height)//2))
    return np.asarray(canvas)>=128


def infer_calibration(image,box,out,index,shared_templates=None):
    left,top,right,bottom=box;width=right-left;height=bottom-top
    # Numerals sit close to the left frame. Projection finds their actual rows;
    # their values are read, not supplied by a figure-specific tick list.
    x1=max(0,round(left-width*.053));x2=max(x1+1,left-5)
    y1=max(0,top-round(height*.04));y2=min(image.height,bottom+round(height*.02)+1)
    strip=image.crop((x1,y1,x2,y2));ink=np.asarray(strip.convert('L'))<110
    mark_x1=max(0,left-max(10,round(width*.015)));mark_x2=max(mark_x1+1,left-3)
    mark=np.asarray(image.convert('L'))[y1:y2,mark_x1:mark_x2]<100
    rows=auto_prepare.runs(mark.sum(axis=1)>=max(4,(mark_x2-mark_x1)*.5));patches=[]
    for a,b in rows:
        if b-a+1>max(8,height*.018):continue
        center=y1+(a+b)/2;half=max(12,round(width*.025))
        patch=strip.crop((0,max(0,round(center)-y1-half),strip.width,min(strip.height,round(center)-y1+half+1)))
        patches.append({'kind':'tick','image':patch,'y':center})
    ux1=max(0,round(left-width*.08));ux2=max(ux1+1,round(left-width*.045))
    unit=image.crop((ux1,max(0,top-10),ux2,min(image.height,round(top+height*.37)))).rotate(270,expand=True)
    patches.append({'kind':'unit','image':unit})
    unit.save(out/'depth_unit_evidence.png')
    stage=image.crop((left+3,max(top,round(bottom-height*.17)),min(right,round(left+width*.43)),bottom-3))
    patches.append({'kind':'stage','image':stage})
    # Find a bracketed horizontal scale inside the lower part of the panel.
    dark=np.asarray(image.convert('RGB')).max(axis=2)<100;bars=[]
    for y in range(max(top,round(bottom-height*.17)),bottom-3):
        for a,b in auto_prepare.runs(dark[y,left+3:right-2]):
            a,b=int(a+left+3),int(b+left+3);length=b-a
            if not width*.035<length<width*.28:continue
            cap=max(4,round(height*.025))
            if min(dark[max(top,y-cap):y+1,max(0,a-1):a+2].any(axis=1).mean(),dark[max(top,y-cap):y+1,b-1:b+2].any(axis=1).mean())<.55:continue
            if any(abs(y-q[2])<4 and abs(a-q[0])<4 for q in bars):continue
            bars.append((a,b,y))
    for a,b,y in bars:
        patch=image.crop((max(left,b-round(width*.04)),max(top,y-round(height*.085)),min(right,b+round(width*.055)),y-2))
        patches.append({'kind':'scale','image':patch,'bar':[a,b,y]})
        patch.save(out/f'scale_label_evidence_{len(bars)}.png')
    font=ImageFont.truetype('C:/Windows/Fonts/arial.ttf',32) if Path('C:/Windows/Fonts/arial.ttf').is_file() else ImageFont.load_default()
    words=[]
    for start in range(0,len(patches),22):
        group=patches[start:start+22];canvas=Image.new('RGB',(1000,100*len(group)),'white');draw=ImageDraw.Draw(canvas)
        for row,item in enumerate(group):
            patch=item['image'];array=np.asarray(patch.convert('RGB')).copy()
            # OCR of black labels may be crossed by a chromatic fault stroke.
            # Suppress chromatic ink in label tiles only, never in geology.
            array[np.ptp(array.astype('int16'),axis=2)>60]=255
            clean_patch=Image.fromarray(array)
            factor=min(2.5,74/max(patch.height,1),620/max(patch.width,1));scaled=clean_patch.resize((max(1,round(patch.width*factor)),max(1,round(patch.height*factor))))
            canvas.paste(scaled,(170,row*100+8));draw.text((5,row*100+25),'value',fill='black',font=font)
            item['ocr']={'text':'','words':[]}
        result=ocr(canvas,out,f'ocr_{index}_{start}')
        for word in result.get('words',[]):
            row=int((word['y']+word['height']/2)//100)
            if 0<=row<len(group) and 150<=word['x']<850:
                group[row]['ocr']['text']+=' '+word['text'];group[row]['ocr']['words'].append(word)
        words.extend(result.get('words',[]))
    ticks=[];templates={k:list(v) for k,v in (shared_templates or {}).items()};unit_known=False
    for item in patches:
        text=item['ocr']['text'].strip()
        if item['kind']=='unit' and re.search(r'.{3,6}th\s*/\s*km',text,re.I):unit_known=True
        if item['kind']=='tick' and re.fullmatch(r'\d+(?:\.\d+)?',text):
            value=float(text);ticks.append([item['y'],value]);parts=glyphs(item['image'])
            if len(parts)==len(text) and text.isdigit():
                for char,glyph in zip(text,parts):templates.setdefault(char,[]).append(normalized(glyph))
    depth=None
    if len(ticks)>=3 and unit_known:
        values=np.array(ticks);fits=[];tolerance=max(.08,np.ptp(values[:,1])*.012)
        for i,a in enumerate(values):
            for b in values[i+1:]:
                if abs(b[0]-a[0])<1:continue
                slope=(b[1]-a[1])/(b[0]-a[0]);intercept=a[1]-slope*a[0]
                selected=np.abs(values[:,1]-(slope*values[:,0]+intercept))<=tolerance
                chosen=values[selected]
                if slope>0 and len(chosen)>=3 and np.ptp(chosen[:,0])>height*.3:
                    fits.append((len(chosen),float(np.ptp(chosen[:,0])),chosen))
        if fits:depth=max(fits,key=lambda f:f[:2])[2].tolist()
    scale=None;scale_evidence=[]
    for item in patches:
        if item['kind']!='scale':continue
        text=item['ocr']['text'].replace(' ','');match=re.fullmatch(r'(\d+(?:\.\d+)?)km',text,re.I)
        number=float(match.group(1)) if match else None
        # Independently compare numeral glyphs with read tick glyphs from the
        # same image. This catches OCR confusions such as the zero in '10km'.
        decoded='';scores=[];ranks=[]
        for glyph in glyphs(item['image']):
            if glyph.height<item['image'].height*.3:continue
            shape=normalized(glyph);rank=sorted((min(float((shape!=t).mean()) for t in items),digit) for digit,items in templates.items())
            ranks.append(rank[:3])
            if not rank or rank[0][0]>.26 or len(rank)>1 and rank[1][0]-rank[0][0]<.035:break
            decoded+=rank[0][1];scores.append(rank[0][0])
        decoded_number=float(decoded) if decoded else None
        if decoded_number is not None and re.search('km',text,re.I):
            if number is not None and number!=decoded_number:number=None
            elif number is None and re.fullmatch(r'[0-9OP]+km',text,re.I):number=decoded_number
        scale_evidence.append({'ocr':text,'glyph_digits':decoded,'glyph_errors':scores,'bar':item['bar'],'glyph_ranks':ranks,'template_digits':list(templates)})
        if number is not None and number>0 and decoded_number is not None and number==decoded_number:
            scale={'scale_bar_px':item['bar'][:2],'scale_bar_km':number};break
    # Keep incomplete calibration as evidence; do not fabricate units or ticks.
    stage_label=next((p['ocr']['text'].strip() for p in patches if p['kind']=='stage'),'')
    report={'depth_ticks_read':ticks,'depth_unit_km_confirmed':unit_known,'accepted_depth_ticks':depth,'stage_label_ocr':stage_label,
            'accepted_scale':scale,'scale_evidence':scale_evidence,'patches':[{'kind':p['kind'],'text':p['ocr']['text'].strip(),'y':p.get('y')} for p in patches],
            'requires_review':True}
    (out/f'calibration_{index}.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    if shared_templates is not None:shared_templates.update(templates)
    return depth,scale,report


def write_batch_review(out,batch):
    sections=batch['sections'];method=batch['split_method']
    links=''.join(f'<li><a target="review" href="{s["id"]}/bottom_review.html">{html.escape(s["name"])}</a> - {s["summary"]["valid_point_count"]} 点，'+('自动标定 km' if s['summary']['physical_calibrated'] else '深度未标定')+f' <a download href="{s["id"]}/{s["summary"]["point_table"]["filename"]}">本剖面点坐标表 CSV</a></li>' if s['status']=='done' else f'<li>{s["id"]}: {html.escape(s["reason"])}</li>' for s in sections)
    first=next((s['id']+'/bottom_review.html' for s in sections if s['status']=='done'),'about:blank')
    warning='未识别到明确图框，按单张尝试，不能确认已拆全。' if 'fallback' in method else ''
    identity=next((s['summary'].get('point_table',{}).get('identity',{}) for s in sections if s['status']=='done'),{})
    evidence=''
    if identity:
        evidence='<p>论文信息：剖面 '+html.escape(identity.get('profile_id',''))+'；目标界面 '+html.escape(identity.get('horizon_name','') or '待核实')+'；界面类型 '+html.escape(identity.get('horizon_type',''))+'。详见各面板的 <a target="review" href="'+first.rsplit('/',1)[0]+'/metadata_evidence.json">论文依据记录</a>。</p>'
    page=f'<!doctype html><meta charset="utf-8"><title>自动拆分及底界核对</title><style>body{{font:15px system-ui;background:#f4f7f8;color:#18363f;margin:24px}}img{{max-width:100%;max-height:60vh}}iframe{{width:100%;height:850px;border:1px solid #ccd}}li{{margin:8px}}</style><h1>自动拆出 {len(sections)} 条剖面</h1><p>{warning}自动候选及自动标定均需核对；缺乏可靠深度刻度时 depth_km 留空，无横向尺度时导出 x_normalized。</p><p>点坐标表固定16列，列名及顺序按手动样表；每个剖面一张CSV。程序内部字段单独放在核对记录中。</p><p><a download href="point_tables.zip">下载各剖面标准点坐标表（16列）</a></p><details><summary>查看整图分割</summary><img src="split_overview.png"></details><ul>{links}</ul><iframe name="review" src="{first}"></iframe>'
    page=page.replace('<details>',evidence+'<details>',1)
    (out/'batch_review.html').write_text(page,encoding='utf-8')


def run(config,base,out):
    import run_agent
    def locate(value):
        p=Path(value);return p if p.is_absolute() else (base/p).resolve()
    image=Image.open(locate(config['image'])).convert('RGB');boxes,method=detect_panels(image)
    context={'pdf_provided':bool(config.get('pdf'))}
    if config.get('pdf'):
        reader=PdfReader(locate(config['pdf']));context.update(page_count=len(reader.pages),document_title=str((reader.metadata or {}).get('/Title','')))
    (out/'paper_context.json').write_text(json.dumps(context,ensure_ascii=False,indent=2),encoding='utf-8')
    export_context=point_table.document_context(config,base,image)
    sections=[];overview=image.copy();draw=ImageDraw.Draw(overview);shared_templates={}
    for index,box in enumerate(boxes,1):
        ident=f'section_{index:02d}';folder=out/ident;folder.mkdir(exist_ok=True)
        crop=[max(0,box[0]-3),max(0,box[1]-3),min(image.width,box[2]+4),min(image.height,box[3]+4)]
        path=folder/'input.png';image.crop(crop).save(path)
        depth,scale,evidence=infer_calibration(image,box,folder,index,shared_templates)
        provenance=dict(config.get('image_provenance',{}),crop_origin_px=crop[:2],source_kind='automatic_figure_split',source_name=Path(config['image']).name)
        job={'name':f'自动剖面 {index:02d}','mode':'auto-raster','image':str(path.resolve()),'out':str(folder.resolve()),
             'roi_px':[box[0]-crop[0],box[1]-crop[1],box[2]-crop[0],box[3]-crop[1]],
             'frame_px':[box[0]-crop[0],box[1]-crop[1],box[2]-crop[0],box[3]-crop[1]],
             'image_provenance':provenance,'automatic':config.get('automatic',{}),'step_px':config.get('step_px',1)}
        job['export_metadata']=point_table.section_context(export_context,index,evidence)
        job['automatic_calibration']=evidence
        if evidence['stage_label_ocr'] and re.search(r'End|Present|Fm|Longjing',evidence['stage_label_ocr'],re.I):
            job['name']=f"{index:02d} · {evidence['stage_label_ocr'][:100]}";job['restoration_stage']=evidence['stage_label_ocr'][:100]
        if depth and scale:
            job['calibration']={'x_origin_px':box[0]-crop[0],
                'depth_ticks':[[y-crop[1],v] for y,v in depth],
                'scale_bar_px':[x-crop[0] for x in scale['scale_bar_px']],
                'scale_bar_km':scale['scale_bar_km'],'depth_reference':'OCR axis label Depth/km; automatic calibration requires review'}
            job['coordinate_units']='km'
        else:job['coordinate_units']='pixel'
        job_path=folder/'job.json';job_path.write_text(json.dumps(job,ensure_ascii=False,indent=2),encoding='utf-8')
        try:
            run_agent.run_job(job_path);meta=json.loads((folder/'run_metadata.json').read_text(encoding='utf-8'))
            meta['automatic_calibration']=evidence
            for name in ['metadata.json','run_metadata.json']:(folder/name).write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding='utf-8')
            section={'id':ident,'name':job['name'],'status':'done','box_px':box,'crop_px':crop,'summary':meta,
                     'files':sorted(p.name for p in folder.iterdir() if p.is_file())}
            draw.rectangle(box,outline='#00afe1',width=3)
        except Exception as error:
            section={'id':ident,'name':job['name'],'status':'failed','box_px':box,'reason':str(error)};draw.rectangle(box,outline='#e43b48',width=3)
        sections.append(section)
    overview.save(out/'split_overview.png')
    batch={'mode':'auto-paper','algorithm':run_agent.validated.VERSION,'split_method':method,'section_count':len(sections),
           'success_count':sum(s['status']=='done' for s in sections),'sections':sections,
           'review_status':'automatic_candidates_require_review','geographic_start':{'longitude':None,'latitude':None}}
    (out/'batch.json').write_text(json.dumps(batch,ensure_ascii=False,indent=2),encoding='utf-8')
    point_table.package_tables(out,sections)
    rows=[]
    for s in sections:
        if s['status']=='done':
            m=s['summary'];rows.append({'section_id':s['id'],'status':'done','point_count':m['valid_point_count'],
                                       'physical_calibrated':m['physical_calibrated'],'pending_connections':m['pending_connection_count']})
        else:rows.append({'section_id':s['id'],'status':'failed','reason':s['reason']})
    run_agent.validated.table(out/'batch_summary.csv',rows,['section_id','status','point_count','physical_calibrated','pending_connections','reason'])
    write_batch_review(out,batch)
    (out/'run_metadata.json').write_text(json.dumps({'algorithm':batch['algorithm'],'mode':'auto-paper','section_count':batch['section_count'],'success_count':batch['success_count']},indent=2),encoding='utf-8')
    if not batch['success_count']:raise ValueError('已尝试拆分，但没有剖面提取成功；请查看 batch.json 中的原因。')
    return {'status':'success','out':str(out),'section_count':len(sections),'success_count':batch['success_count']}
