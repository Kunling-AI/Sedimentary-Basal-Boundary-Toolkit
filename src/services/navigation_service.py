"""Modern original survey-start use case, separate from restored geometry.

A chart supports explicitly reviewed manual measurements; independent tie points
support the separate image-registration workflow. Neither method infers a route
from a basin name or restored chainage. Records are auditable sidecars.
"""
import hashlib
import json
import math
from pathlib import Path
import re
import secrets
from PIL import Image, ImageDraw, ImageFont
from toolkit_config import PROJECT_ROOT, PDF,AUTO_EXAMPLE_OUTPUT,EXAMPLE_OUTPUT
from navigation.geometry import locate,coordinate
from navigation.pdf_context import inspect_pdf
from navigation.store import RecordStore, FIELDS
from .pdf_preview import render_pdf
from .uploads import save_upload
from .joint_export import source_hash,uncertain,user_reviewed,section_fingerprint


def fingerprint(path):
    digest=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda:stream.read(1024*1024),b''):digest.update(block)
    return digest.hexdigest()


def text(value, name, limit=600, required=False):
    if not isinstance(value,str) or len(value)>limit or any(ord(c)<32 and c not in '\n\t' for c in value):
        raise ValueError(name+'格式无效或过长。')
    value=value.strip()
    if required and not value:raise ValueError('请填写'+name+'。')
    return value


class NavigationService:
    def __init__(self,state):
        self.state=state
        self.root=state.data/'geolocation';self.root.mkdir(parents=True,exist_ok=True)
        self.references=self.root/'references';self.references.mkdir(exist_ok=True)
        self.store=RecordStore(self.root/'records')
        self.providers=json.loads((PROJECT_ROOT/'config/chart_sources.json').read_text(encoding='utf-8'))

    def jobs(self,ident=None):
        with self.state.lock:jobs=([self.state.jobs[ident]] if ident in self.state.jobs else []) if ident else list(self.state.jobs.values())[-200:]
        rows=[]
        for job in reversed(jobs):
            if job['status']!='done':continue
            out=job['out'];paths=sorted(out.glob('section_*/point_table_export.json')) if (out/'batch.json').exists() else [out/'point_table_export.json']
            profiles={}
            for path in paths:
                try:
                    identity=json.loads(path.read_text(encoding='utf-8'))['spec']['identity']
                    section='' if path.parent==out else path.parent.name
                    config=json.loads((path.parent/'job.json').read_text(encoding='utf-8')) if (path.parent/'job.json').is_file() else {}
                    figure=config.get('image_provenance',{}).get('source_figure_id') or identity.get('figure_id','')
                    uncertain=not identity['profile_id'] or 'uncertain' in identity['profile_id'].lower()
                    key=(identity['paper_id'],identity['profile_id'],section)
                    if key not in profiles:
                        profiles[key]=dict(paper_id=key[0],profile_id=key[1],source_figure_id=figure,
                            source_stage=identity.get('source_stage',''),section_id=section,profile_uncertain=uncertain,target_key=hashlib.sha256(json.dumps(key).encode()).hexdigest()[:16],section_ids=[])
                    profiles[key]['section_ids'].append(section)
                except (OSError,KeyError,ValueError):continue
            rows.append({'id':job['id'],'phase':job.get('phase',''),'profiles':list(profiles.values())})
        return {'jobs':rows}

    def _reference_path(self,ident):
        if not isinstance(ident,str) or not re.fullmatch(r'[a-f0-9]{24}',ident):
            raise ValueError('位置图记录不存在。')
        return self.references/ident/'reference.json'

    def reference(self,ident):
        path=self._reference_path(ident)
        if not path.is_file():raise ValueError('位置图记录不存在。')
        return json.loads(path.read_text(encoding='utf-8'))

    def public_reference(self,value):
        return {k:v for k,v in value.items() if k not in ('source_path','image_path')}

    def load(self,payload):
        job_id=payload.get('job_id','');job=None
        if job_id:
            with self.state.lock:job=self.state.jobs.get(job_id)
            if not job or job['status']!='done':raise ValueError('请选择已完成的提取任务。')
        ident=secrets.token_hex(12);folder=self.references/ident;folder.mkdir()
        if payload.get('pdf'):
            if job_id:raise ValueError('新上传论文不能直接绑定已有任务，请取消任务选择或复用任务原论文。')
            path=Path(save_upload(folder,'pdf',payload['pdf']))
            if path.stat().st_size>60*1024*1024:raise ValueError('定位入口上传单份PDF限60MB；已有任务可复用其论文。')
            name=str(payload['pdf'].get('name','paper.pdf'))[:160]
        elif payload.get('use_example'):
            path=PDF;name='paper.pdf'
        elif job is not None and ((job_id=='auto-example' and job['out'].resolve()==AUTO_EXAMPLE_OUTPUT.resolve()) or (job_id=='example' and job['out'].resolve()==EXAMPLE_OUTPUT.resolve())):
            path=PDF;name='paper.pdf'
        elif job is not None:
            config_path=job['out']/'job.json'
            if not config_path.is_file():raise ValueError('任务缺少原始论文记录，请在此上传对应PDF。')
            config=json.loads(config_path.read_text(encoding='utf-8'))
            path=Path(config.get('pdf','')).resolve();name=path.name
            valid=path.is_relative_to(self.state.data) or path.is_relative_to(PROJECT_ROOT/'examples')
            if not valid or not path.is_file() or path.suffix.lower()!='.pdf':
                raise ValueError('此任务没有可用的原始论文PDF；可上传对应论文。')
        else:raise ValueError('请选择已有任务的论文，或上传PDF。')
        clues=inspect_pdf(path)
        page=payload.get('page',clues['recommended_page'])
        value={'reference_id':ident,'source_path':str(path.resolve()),'source_name':name,'job_id':job_id,
               'source_sha256':fingerprint(path),'document_clues':clues}
        return self._render(value,page)

    def _render(self,value,page):
        # A new reference ID binds clicks to exactly one rendered page and image.
        ident=secrets.token_hex(12);directory=self.state.data/'previews'/ident
        preview=render_pdf(value['source_path'],directory,page,value['source_name'])
        value=dict(value,reference_id=ident,reference_page=page,image_path=str(directory/'page.png'),
                   image_url=preview['url'],width=preview['width'],height=preview['height'])
        value['image_sha256']=hashlib.sha256((directory/'page.png').read_bytes()).hexdigest()
        file=self._reference_path(ident);file.parent.mkdir(parents=True,exist_ok=True)
        file.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
        return self.public_reference(value)

    def page(self,payload):
        return self._render(self.reference(payload.get('reference_id')),payload.get('page'))

    def estimate(self,payload):
        ref=self.reference(payload.get('reference_id'))
        if hashlib.sha256(Path(ref['image_path']).read_bytes()).hexdigest()!=ref['image_sha256']:
            raise ValueError('位置图已改变，请重新载入并选择对应点。')
        controls=payload.get('controls');start=payload.get('start')
        if not isinstance(start,dict) or not isinstance(controls,list) or any(not isinstance(c,dict) for c in controls):
            raise ValueError('请先选择对应点及测线起点。')
        turns=payload.get('turns',[]);end=payload.get('end')
        if payload.get('require_end') is True and end is None:raise ValueError('请在论文测线位置图选择终点；起点和终点必须同时提供。')
        if not isinstance(turns,list) or len(turns)>50 or any(not isinstance(p,dict) for p in turns) or (end is not None and not isinstance(end,dict)):
            raise ValueError('测线路线最多保留50个拐点；请使用原图像素点。')
        route=[('start',start)]+[('turn',p) for p in turns]+([('end',end)] if end is not None else [])
        seen=set();points=[]
        for order,(role,p) in enumerate(route):
            result=locate(controls,p,ref['width'],ref['height'],payload.get('pixel_error',2),payload.get('max_error_m',2000))
            pixel=(p.get('x'),p.get('y'))
            if pixel in seen:raise ValueError('起点、拐点或终点重复，请检查路线顺序。')
            seen.add(pixel)
            points.append(dict(result,coordinate_role='modern_original_survey_'+role,point_order=order,point_role=role,x=p['x'],y=p['y'],label=text(p.get('label',''),'路线点名称',120)))
        result=dict(points[0]);result['route_points']=points
        result['geometry_acceptable']=all(p['geometry_acceptable'] for p in points)
        result['issues']=list(dict.fromkeys(issue for p in points for issue in p['issues']))
        result['route_point_count']=len(points);result['turn_count']=len(turns)
        result['estimated_registration_error_m']=max(p['estimated_registration_error_m'] for p in points)
        return result


    def save(self,payload):
        result=self.estimate(payload)
        if not result['geometry_acceptable']:
            raise ValueError('起点在控制点外或配准误差过大，请补充对应点后再保存。')
        if payload.get('direction_confirmed') is not True or payload.get('chart_reviewed') is not True:
            raise ValueError('请核对剖面左端对应的原测线方向，并完成在线海图核对。')
        evidence=text(payload.get('direction_evidence',''),'方向对应依据',1000,True)
        if len(evidence)<12:raise ValueError('请写明剖面方向标记如何对应位置图的这一端，不能只填写“已确认”。')
        controls=[{k:c.get(k) for k in ('x','y','longitude','latitude','label','coordinate_source')} for c in payload['controls']]
        for control in controls:
            control['label']=text(control.get('label',''),'对应点的可复查名称',120,True)
            control['coordinate_source']=text(control.get('coordinate_source') or 'user_supplied','对应点来源',120,True)
        provider_id=payload.get('provider_id')
        provider=next((p for p in self.providers['providers'] if p['id']==provider_id),None)
        if not provider or provider['kind']!='public_nautical_reference':
            raise ValueError('请选择已接通的公开航海参考图层。官方ENC入口当前仅供外部查阅。')
        ref=self.reference(payload['reference_id'])
        paper=text(payload.get('paper_id',''),'文献编号',120,True)
        profile=text(payload.get('profile_id',''),'原文剖面代号',120,True)
        targets=payload.get('target_section_ids')
        if ref.get('job_id'):
            groups=next((j['profiles'] for j in self.jobs(ref['job_id'])['jobs'] if j['id']==ref['job_id']),[])
            if targets is not None and (not isinstance(targets,list) or not targets or len(targets)>10000 or any(not isinstance(x,str) for x in targets) or len(set(targets))!=len(targets)):
                raise ValueError('请选择这份定位所对应的一条剖面/阶段。')
            candidates=[g for g in groups if g['paper_id']==paper and (g['profile_id']==profile or (g.get('profile_uncertain') and targets is not None))]
            if targets is not None:candidates=[g for g in candidates if set(targets)<=set(g['section_ids'])]
            if len(candidates)!=1 or (candidates[0].get('profile_uncertain') and targets is None):
                raise ValueError('文献、测线或剖面范围无法唯一对应；请选择同一图号下的剖面，不能把一条测线起点套给其他测线。')
            targets=targets if targets is not None else candidates[0]['section_ids']
        elif targets is not None:raise ValueError('未绑定提取任务的定位不能指定剖面范围。')
        record=dict(result,paper_id=paper,profile_id=profile,job_id=ref.get('job_id',''),
                    navigation_method='published_line_map_georeferenced',reference_page=ref['reference_page'],target_section_ids=targets or [],
                    reference={k:v for k,v in ref.items() if k not in ('source_path','image_path')},
                    provider_id=provider_id,source_url=provider['source_url'],official_enc=False,
                    controls=controls,start_px={k:payload['start'][k] for k in ('x','y')},direction_evidence=evidence,
                    chart_review_attestation='user_confirmed_visual_review',
                    review_status='user_reviewed_registration_estimate',datum='WGS84',
                    notes='仅原始测线起点的现代坐标；不是古经纬度，也不是恢复剖面各点的地理坐标。'+result['accuracy_note'])
        overlay=self._overlay(ref,controls,payload['start'],result)
        saved=self.store.add(record,overlay)
        return self.public_record(saved)

    def measure(self,payload):
        """Save measured route vertices and their exact table-row bindings once."""
        with self.state.postprocessing.lock:return self._measure(payload)

    def _measure(self,payload):
        if payload.get('confirmed') is not True:raise ValueError('请先核对海图位置、剖面方向及对应点。')
        job,source,raw,spec=self.state.postprocessing.inputs(payload.get('job_id'),payload.get('section_key'))
        fingerprint=section_fingerprint(source)
        if payload.get('geometry_fingerprint')!=fingerprint:raise ValueError('剖面数据已更新，请刷新后重新对应。')
        points=payload.get('points');evidence=text(payload.get('evidence',''),'坐标及方向依据',2000,True)
        if len(evidence)<8:raise ValueError('请简要写明海图取点位置、原文图号或已知坐标来源。')
        if not isinstance(points,list) or not 2<=len(points)<=52 or any(not isinstance(p,dict) for p in points):raise ValueError('请同时提供起点和终点；最多50个拐点。')
        graph=self.state.postprocessing.effective_graph(job,source,raw)
        choices={p['point_id']:p for p in self.state.postprocessing.choices(source,graph)};seen=set();route=[];assignments=[]
        for i,p in enumerate(points):
            role='start' if i==0 else 'end' if i==len(points)-1 else 'turn'
            if p.get('point_role')!=role:raise ValueError('路线顺序应为起点、沿线拐点、终点。')
            pick=choices.get(p.get('point_id'))
            if not pick or pick['point_id'] in seen:raise ValueError('请为每个节点选择本剖面的不同点编号。')
            for axis in ('pixel_x','pixel_y'):
                value=p.get(axis)
                if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or abs(value-pick[axis])>.01:raise ValueError('对应点已移动，请刷新后重新选择。')
            lon,lat=coordinate(p.get('longitude_deg_e'),p.get('latitude_deg_n'));seen.add(pick['point_id'])
            if route and (lon,lat)==(route[-1]['longitude_deg_e'],route[-1]['latitude_deg_n']):raise ValueError('相邻路线节点坐标重复，请核对测量位置。')
            route.append(dict(point_order=i,point_role=role,longitude_deg_e=lon,latitude_deg_n=lat,
                              coordinate_role='modern_original_survey_'+role,estimated_registration_error_m=None))
            assignments.append(dict(route_order=i,point_id=pick['point_id']))
        method=payload.get('coordinate_source')
        if method not in ('chart_pick','known_coordinates'):raise ValueError('请选择海图取点或已知坐标来源。')
        identity=spec.get('identity',{});section='' if source==job['out'] else source.name;sha=source_hash(job)
        record=dict(paper_id=identity.get('paper_id',''),profile_id=identity.get('profile_id') or 'profile_uncertain',job_id=job['id'],
            longitude_deg_e=route[0]['longitude_deg_e'],latitude_deg_n=route[0]['latitude_deg_n'],route_points=route,
            turn_count=len(route)-2,route_point_count=len(route),coordinate_crs='WGS84',datum='WGS84',coordinate_role='modern_original_survey_start',
            coordinate_quality='user_measured_approximate',navigation_method='chart_direct_measurement' if method=='chart_pick' else 'user_supplied_verified_coordinates',
            review_status='user_reviewed_chart_measurement',geometry_acceptable=True,source_section_fingerprint=fingerprint,
            reference=dict(source_sha256=sha,section_id=section),reference_page=(raw.get('image_provenance') or {}).get('pdf_page'),
            target_section_ids=[section],provider_id='openseamap' if method=='chart_pick' else 'user_supplied',
            source_url='https://www.openseamap.org/' if method=='chart_pick' else '',official_enc=False,estimated_registration_error_m=None,
            direction_evidence=evidence,coordinate_source=method,
            accuracy_note='人工海图测量或已知坐标输入；未计算配准误差，不表示精密导航测量。',
            notes='现代原测线起终点及拐点的人工核对坐标；只写入对应点行，不向恢复剖面全线插值。')
        from .profile_results import draw_geometry
        import io
        image=next((source/n for n in ('source_preview.png','input.png') if (source/n).is_file()),None);overlay=None
        if image:
            markers=[dict(choices[a['point_id']],**p,label='S' if i==0 else 'E' if i==len(route)-1 else 'T'+str(i)) for i,(a,p) in enumerate(zip(assignments,route))]
            with Image.open(image) as im:result=draw_geometry(im,graph,markers)
            stream=io.BytesIO();result.save(stream,format='PNG');overlay=stream.getvalue()
        saved=self.store.add(record,overlay)
        result=self.state.postprocessing.save('navigation',dict(job_id=job['id'],section_key=payload['section_key'],record_id=saved['record_id'],
            confirmed=True,coordinates_reviewed=True,require_complete=True,evidence=evidence,assignments=assignments))
        return dict(result,measurement_record_id=saved['record_id'])

    def _overlay(self,ref,controls,start,result):
        import io
        with Image.open(ref['image_path']) as source:im=source.convert('RGB')
        scale=min(1,1800/im.width);im=im.resize((round(im.width*scale),round(im.height*scale)))
        draw=ImageDraw.Draw(im)
        try:font=ImageFont.truetype('C:/Windows/Fonts/arial.ttf',16)
        except OSError:font=ImageFont.load_default()
        for i,p in enumerate(controls,1):
            x,y=p['x']*scale,p['y']*scale
            draw.ellipse((x-6,y-6,x+6,y+6),fill='#00846d',outline='white',width=2)
            draw.text((x+9,y-10),'GCP '+str(i),font=font,fill='#004c3f',stroke_width=1,stroke_fill='white')
        route=result.get('route_points',[])
        if len(route)>1:draw.line([(p['x']*scale,p['y']*scale) for p in route],fill='#a923d2',width=3)
        for i,p in enumerate(route[1:],1):
            px,py=p['x']*scale,p['y']*scale;draw.ellipse((px-6,py-6,px+6,py+6),fill='#d17900',outline='white',width=2)
            label=(('T'+str(i)) if p['point_role']=='turn' else 'E')+f": {p['longitude_deg_e']:.6f}, {p['latitude_deg_n']:.6f}"
            draw.text((max(5,min(px+9,im.width-430)),max(5,py-10)),label,font=font,fill='#955800',stroke_width=1,stroke_fill='white')
        x,y=start['x']*scale,start['y']*scale
        draw.ellipse((x-8,y-8,x+8,y+8),fill='#c71585',outline='white',width=3)
        label=f"START: {result['longitude_deg_e']:.6f}, {result['latitude_deg_n']:.6f} (WGS84)"
        draw.text((max(5,min(x+12,im.width-510)),max(5,y-24)),label,font=font,fill='#9b005e',stroke_width=1,stroke_fill='white')
        stream=io.BytesIO();im.save(stream,format='PNG');return stream.getvalue()

    def public_record(self,record):
        return dict(record,downloads={name:f"/api/navigation/records/{record['record_id']}/{name}" for name in
                                     ['record.json','profile_start.csv','profile_start.geojson','profile_route.csv','profile_route.geojson','location_overlay.png']})

    def reusable_routes(self,job,source,spec):
        identity=spec.get('identity',{});profile=identity.get('profile_id','');section='' if source==job['out'] else source.name
        if uncertain(profile):return []
        sha=source_hash(job);rows=[];seen=set()
        for record in self.store.listing(limit=None):
            if (record.get('job_id')!=job['id'] or record.get('paper_id')!=identity.get('paper_id') or record.get('profile_id')!=profile
                or not user_reviewed(record) or not record.get('geometry_acceptable')
                or record.get('reference',{}).get('source_sha256')!=sha or not sha or section in record.get('target_section_ids',[])):continue
            route=record.get('route_points',[])
            if not route or route[0].get('point_role')!='start' or route[-1].get('point_role')!='end':continue
            key=json.dumps([(p.get('point_role'),p.get('longitude_deg_e'),p.get('latitude_deg_n')) for p in route])
            if key in seen:continue
            seen.add(key);rows.append(dict(record_id=record['record_id'],profile_id=profile,turn_count=record.get('turn_count',0),reference_page=record['reference_page']))
            if len(rows)==3:break
        return rows

    def reuse(self,payload):
        if payload.get('confirmed') is not True:raise ValueError('请确认复用同一物理测线的已核对海图路线。')
        job,source,graph,spec=self.state.postprocessing.inputs(payload.get('job_id'),payload.get('section_key'))
        record_id=payload.get('record_id')
        if record_id not in {r['record_id'] for r in self.reusable_routes(job,source,spec)}:raise ValueError('该路线不属于本论文同一条明确测线，或缺少已核对的起终点，不能复用。')
        original=self.store.get(record_id);record=dict(original,target_section_ids=['' if source==job['out'] else source.name],coordinate_reuse_source_record_id=record_id)
        record.pop('record_id',None);record.pop('saved_at',None)
        record['notes']=record.get('notes','')+' 同一论文同一物理测线的已核对路线复用；本阶段点编号仍须独立核对。'
        if record.get('review_status')=='user_reviewed_chart_measurement':record['source_section_fingerprint']=section_fingerprint(source)
        overlay=self.store.folder(record_id)/'location_overlay.png'
        return self.public_record(self.store.add(record,overlay.read_bytes() if overlay.is_file() else None))

    def listing(self):
        return {'records':[self.public_record(r) for r in self.store.listing()]}

    def download(self,ident,name):
        self.store.get(ident)
        if name not in ('record.json','profile_start.csv','profile_start.geojson','profile_route.csv','profile_route.geojson','location_overlay.png'):
            raise ValueError('定位文件不存在。')
        file=self.store.folder(ident)/name
        if not file.is_file():raise ValueError('定位文件不存在。')
        return file

    def starts_for_job(self,ident):
        return self.starts_for_jobs([ident]).get(ident,[])

    def starts_for_jobs(self,idents):
        requested={ident for ident in idents if ident}
        if not requested:return {}
        grouped={ident:{} for ident in requested}
        for record in self.store.listing(limit=None):
            ident=record.get('job_id')
            if ident not in grouped:continue
            by_profile=grouped[ident]
            key=(record['paper_id'],record['profile_id'],tuple(record.get('target_section_ids') or []))
            if key not in by_profile:
                by_profile[key]={k:record[k] for k in ('paper_id','profile_id','longitude_deg_e','latitude_deg_n',
                    'coordinate_role','record_id','review_status','estimated_registration_error_m')}
                by_profile[key]['target_section_ids']=list(record.get('target_section_ids') or [])
                by_profile[key]['turn_count']=record.get('turn_count',0)
        return {ident:list(by_profile.values()) for ident,by_profile in grouped.items()}

    def for_job(self,ident):
        starts=self.starts_for_job(ident)
        return starts[0] if len(starts)==1 else None

    def export_records(self):
        import csv
        import io
        rows=self.store.listing(limit=None)
        stream=io.StringIO(newline='');writer=csv.DictWriter(stream,fieldnames=FIELDS);writer.writeheader()
        for record in rows:
            row={k:record.get(k,'') for k in FIELDS}
            for k,v in row.items():
                if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')):row[k]="'"+v
            writer.writerow(row)
        path=self.root/'profile_starts.csv'
        with self.store.lock:
            temp=path.with_suffix('.tmp');temp.write_text(stream.getvalue(),encoding='utf-8-sig',newline='');temp.replace(path)
        return path
