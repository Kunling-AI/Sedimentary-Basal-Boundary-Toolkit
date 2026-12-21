"""Export 17-column copies with reviewed route coordinates on matched point rows.

Source tables stay immutable. Route evidence must match the job, PDF and section.
"""
from pathlib import Path
import csv,hashlib,json,re,shutil,threading,zipfile
from navigation.geometry import coordinate
from navigation.automatic import ALGORITHM
from navigation import framed_map,printed_grid
from navigation.regional_estimate import METHOD as REGIONAL_METHOD,QUALITY as REGIONAL_QUALITY,VERSION as REGIONAL_VERSION
from toolkit_config import PDF,AUTO_EXAMPLE_OUTPUT,EXAMPLE_OUTPUT
from .results import read_json,point_table_file,table_tools
from batch_import.export_layout import ExportLayout,LAYOUT_VERSION
from .restoration_stage import resolve_all as resolve_stages,apply_rows as apply_stages,VERSION as STAGE_VERSION
from .panel_policy import preferred_specs

ROUTE_FIELDS=['paper_id','profile_id','point_order','point_role','longitude_deg_e','latitude_deg_n','reference_page','record_id','section_ids','estimated_registration_error_m']


def source_hash(job):
    config=job['out']/'job.json'
    if (job.get('id')=='auto-example' and job['out'].resolve()==AUTO_EXAMPLE_OUTPUT.resolve()) or (job.get('id')=='example' and job['out'].resolve()==EXAMPLE_OUTPUT.resolve()):
        path=PDF
    else:
        if not config.is_file():return ''
        value=read_json(config).get('pdf')
        if not value:return ''
        path=Path(value)
        if not path.is_absolute():path=(config.parent/path).resolve()
    if not path.is_file():return ''
    digest=hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda:stream.read(1024*1024),b''):digest.update(block)
    return digest.hexdigest()


def uncertain(profile):
    return not profile or 'uncertain' in profile.lower()


def user_reviewed(record):
    return record.get('review_status') in ('user_reviewed_registration_estimate','user_reviewed_chart_measurement')


def section_fingerprint(source):
    """Identity of the extraction/image, without changing old settings bases."""
    source=Path(source);digest=hashlib.sha256(b'measured-route-source-v1')
    image=next((n for n in ('source_preview.png','input.png') if (source/n).is_file()),None)
    for name in ('graph.json','job.json','point_table_export.json',point_table_file(source),image):
        if name and (source/name).is_file():digest.update((source/name).read_bytes())
    return digest.hexdigest()


def matched_record(records,job_id,identity,section_id,pdf_sha,source=None):
    for record in sorted(records,key=lambda r:not user_reviewed(r)):
        if record.get('job_id')!=job_id or record.get('paper_id')!=identity.get('paper_id'):continue
        automatic=(record.get('review_status')=='automatic_published_evidence' and record.get('automatic_evidence_validated') is True
                   and record.get('automatic_algorithm')==ALGORITHM and (
                       record.get('navigation_method')!=REGIONAL_METHOD and record.get('datum') in ('WGS84','published_geographic_graticule')
                       or record.get('navigation_method')==REGIONAL_METHOD and record.get('datum')=='regional_reference_sketch'
                       and record.get('coordinate_quality')==REGIONAL_QUALITY and isinstance(record.get('evidence'),dict)
                       and record['evidence'].get('model')==REGIONAL_VERSION and record['evidence'].get('independent_anchor_count')==1
                       and record.get('estimated_registration_error_m',0)>=50000)
                   and (record.get('navigation_method') in ('published_explicit_start_coordinate','published_graticule_vector_line','published_exact_raster_graticule_line',REGIONAL_METHOD)
                        or record.get('navigation_method')==printed_grid.METHOD and printed_grid.valid_record(record)
                        or record.get('navigation_method')==framed_map.METHOD and framed_map.valid_record(record)) and bool(record.get('evidence')))
        if not automatic and not user_reviewed(record):continue
        if not record.get('geometry_acceptable'):continue
        if record.get('coordinate_role')!='modern_original_survey_start':continue
        if record.get('review_status')=='user_reviewed_chart_measurement':
            if source is None or record.get('source_section_fingerprint')!=section_fingerprint(source):continue
            if pdf_sha and record.get('reference',{}).get('source_sha256')!=pdf_sha:continue
        elif not pdf_sha or record.get('reference',{}).get('source_sha256')!=pdf_sha:continue
        sections=record.get('target_section_ids') or []
        if automatic and sections!=[section_id]:continue
        if sections:
            if section_id not in sections:continue
            if not uncertain(identity.get('profile_id','')) and record.get('profile_id')!=identity.get('profile_id'):continue
        elif uncertain(identity.get('profile_id','')) or record.get('profile_id')!=identity.get('profile_id'):continue
        try:coordinate(record.get('longitude_deg_e'),record.get('latitude_deg_n'))
        except ValueError:continue
        return record
    return None


def analysis_allows(record,analysis):
    if not record:return False
    if user_reviewed(record):return True
    return not analysis or (analysis.get('status')=='located' or analysis.get('status')=='approximate' and record.get('coordinate_quality') in (REGIONAL_QUALITY,framed_map.QUALITY,printed_grid.QUALITY)) and analysis.get('record_id')==record['record_id']


class JointExportService:
    def __init__(self,state):
        self.state=state;self.root=state.data/'joint_exports';self.root.mkdir(exist_ok=True)
        self.lock=threading.RLock()

    def inputs(self,ident):
        with self.state.lock:job=self.state.jobs.get(ident)
        if not job or job['status']!='done':raise ValueError('请先完成提取，再导出含起点信息的点表。')
        if hasattr(self.state,'automatic_navigation'):self.state.automatic_navigation.ensure(job)
        out=job['out'];specs=sorted(out.glob('section_*/point_table_export.json')) if (out/'batch.json').is_file() else [out/'point_table_export.json']
        specs=[p for p in specs if p.is_file() and point_table_file(p.parent)]
        changed=set()
        if hasattr(self.state,'postprocessing'):
            for spec in specs:
                settings=self.state.postprocessing.settings(job,spec.parent)
                sampling=settings.get('sampling',{})
                if any(settings.get(key) for key in ('review','axis','panel_origin_px','shared_boundaries','sampling_undo')) or sampling and not sampling.get('automatic_initialization'):
                    changed.add(spec.parent.name)
        specs=preferred_specs(out,specs,changed)
        if not specs:raise ValueError('这个任务尚无可导出的有效点表。')
        records=[r for r in self.state.navigation.store.listing(limit=None) if r.get('job_id')==ident]
        return job,specs,records

    def signature(self,ident):
        job,specs,records=self.inputs(ident);return self._signature(job,specs,records)

    def _signature(self,job,specs,records):
        digest=hashlib.sha256(('joint-export-v12:preferred-measurements:'+STAGE_VERSION+LAYOUT_VERSION).encode())
        if (job['out']/'batch.json').is_file():digest.update((job['out']/'batch.json').read_bytes())
        digest.update(json.dumps(resolve_stages(job['out'],source_hash(job)),sort_keys=True,ensure_ascii=False).encode())
        for spec in specs:
            table=spec.parent/point_table_file(spec.parent)
            if not table.is_file():continue
            digest.update(spec.read_bytes());digest.update(str((table.stat().st_mtime_ns,table.stat().st_size)).encode())
        digest.update(json.dumps(records,sort_keys=True,ensure_ascii=False).encode())
        if (job['out']/'automatic_navigation.json').is_file():digest.update((job['out']/'automatic_navigation.json').read_bytes())
        if hasattr(self.state,'postprocessing'):digest.update(self.state.postprocessing.signature(job['id']).encode())
        for spec in specs:
            for name in ('graph.json','job.json'):
                p=spec.parent/name
                if p.is_file():digest.update(p.read_bytes())
        digest.update(source_hash(job).encode());return digest.hexdigest()[:16]

    def prepare(self,ident):
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,150}',ident):raise ValueError('任务编号无效。')
        from .automatic_navigation import effective_identity
        with self.lock:
            job,specs,records=self.inputs(ident);signature=self._signature(job,specs,records)
            folder=self.root/ident/signature
            if (folder/'manifest.json').is_file():return folder,read_json(folder/'manifest.json')
            folder.mkdir(parents=True,exist_ok=True);pdf_sha=source_hash(job);items=[];used={};analysis_files=[];stages=resolve_stages(job['out'],pdf_sha)
            for specfile in specs:
                spec=read_json(specfile)['spec'];table=specfile.parent/spec['filename'];relative=table.relative_to(job['out'])
                section='' if specfile.parent==job['out'] else specfile.parent.name
                analysis=read_json(specfile.parent/'navigation_analysis.json') if (specfile.parent/'navigation_analysis.json').is_file() else {}
                effective=effective_identity(spec.get('identity',{}),analysis,pdf_sha)
                stage_decision=stages[section]
                if stage_decision['resolved']:effective['source_stage']=stage_decision['value']
                old_stage=spec.get('identity',{}).get('source_stage')
                if stage_decision['resolved'] and old_stage and old_stage!=stage_decision['value']:
                    relative=relative.with_name(relative.name.replace('_'+table_tools().token(old_stage,'stage_uncertain')+'_','_'+stage_decision['filename_token']+'_',1))
                if analysis:
                    analysis_relative=(relative.parent/'navigation_analysis.json').as_posix();analysis_target=folder/analysis_relative;analysis_target.parent.mkdir(parents=True,exist_ok=True)
                    analysis_target.write_text(json.dumps(analysis,ensure_ascii=False,indent=2),encoding='utf-8');analysis_files.append(analysis_relative)
                survey_files=[]
                for name in ('survey_location.json','survey_location.png'):
                    source=specfile.parent/name
                    if source.is_file():
                        survey_relative=(relative.parent/name).as_posix();destination=folder/survey_relative;destination.parent.mkdir(parents=True,exist_ok=True)
                        shutil.copyfile(source,destination);analysis_files.append(survey_relative);survey_files.append(survey_relative)
                old_profile=spec.get('identity',{}).get('profile_id','');resolved=effective.get('profile_id','')
                if old_profile and resolved!=old_profile:relative=relative.with_name(relative.name.replace('_'+old_profile+'_','_'+resolved+'_',1))
                record=matched_record(records,ident,spec.get('identity',{}),section,pdf_sha,specfile.parent)
                if not analysis_allows(record,analysis):record=None
                with table.open(encoding='utf-8-sig',newline='') as stream:
                    reader=csv.DictReader(stream);columns=list(reader.fieldnames or []);rows=list(reader)
                if spec.get('schema')=='point-coordinate-table-v1' and (specfile.parent/'graph.json').is_file() and hasattr(self.state,'postprocessing'):
                    x_field=spec.get('x_type')
                    legacy=table_tools().FIELDS[:8]+[x_field,'x_type','depth_km','longitude_deg_e','latitude_deg_n','depth_method','navigation_method','notes']
                    if x_field in ('x_normalized','chainage_km') and columns==legacy:
                        columns=list(table_tools().FIELDS)
                        rows=[{k:row.get(k,'') for k in columns} for row in rows]
                        if relative.stem.endswith('_x_normalized'):relative=relative.with_name(relative.stem.removesuffix('_x_normalized')+'_points.csv')
                if len(columns)!=17 or columns[8:13]!=['chainage_km','x_type','depth_method','twt_ms','depth_km']:
                    raise ValueError('原标准表不是当前17列格式，不能静默改变其格式。请在批量提取页点击该任务的「重新计算」。')
                for row in rows:
                    row['profile_id']=resolved or row.get('profile_id','')
                    note='profile_start_status=not_located; automatic_navigation_status='+analysis.get('status','not_run')
                    if analysis.get('reason_codes'):note+='; automatic_navigation_reasons='+ '|'.join(analysis['reason_codes'])
                    if analysis.get('profile_evidence'):note+='; profile_identity_source='+str(analysis['profile_evidence'].get('source_figure_id',''))+',page='+str(analysis['profile_evidence'].get('page',''))
                    if analysis.get('reasons'):note+='; automatic_navigation_reason_zh='+'|'.join(analysis['reasons'])
                    note+='; origin_evidence_filename=navigation_analysis.json'
                    if record:
                        note='profile_start_status='+record['review_status']+'; navigation_record_id='+record['record_id']+'; origin_method='+record['navigation_method']+'; origin_reference_page='+str(record['reference_page'])+'; origin_evidence_filename=record.json'
                        if record['profile_id']!=spec.get('identity',{}).get('profile_id'):note+='; navigation_profile_id='+record['profile_id']
                        used[record['record_id']]=record
                    row['notes']=(row.get('notes','')+'; '+note).strip('; ')

                destination=folder/relative;destination.parent.mkdir(parents=True,exist_ok=True)
                extra={}
                if hasattr(self.state,'postprocessing'):
                    rows,fields,extra=self.state.postprocessing.transform(job,specfile.parent,record,rows,columns,destination.parent)
                else:fields=columns
                if relative.name.endswith('_unscaled_pending_review.csv') and rows and all(r.get('x_type')=='chainage_km' for r in rows):
                    relative=relative.with_name(relative.name.removesuffix('_unscaled_pending_review.csv')+'_chainage_km.csv')
                    destination=folder/relative
                apply_stages(rows,stage_decision)
                temp=destination.with_suffix('.pending')
                with temp.open('w',encoding='utf-8-sig',newline='') as target:
                    writer=csv.DictWriter(target,fieldnames=fields);writer.writeheader();writer.writerows(rows)
                temp.replace(destination)
                (destination.parent/'source_stage_evidence.json').write_text(json.dumps(stage_decision,ensure_ascii=False,indent=2),encoding='utf-8')
                extra_paths=[(relative.parent/name).as_posix() for name in [*extra.get('files',[]),'source_stage_evidence.json']]+survey_files
                items.append(dict(archive_path=relative.as_posix(),section_id=section,rows=len(rows),columns=17,
                    profile_start_status='approximate' if record and record.get('coordinate_quality') in (REGIONAL_QUALITY,framed_map.QUALITY,printed_grid.QUALITY) else record['review_status'] if record else 'not_located',navigation_record_id=record['record_id'] if record else None,automatic_navigation=analysis,effective_identity=effective,source_stage_evidence=stage_decision,
                    axis_info=extra.get('axis_info'),sampling_summary=extra.get('sampling_summary'),review_confidence_summary=extra.get('review_confidence_summary'),geometry_review_saved=extra.get('geometry_review_saved',False),point_navigation_summary=extra.get('point_navigation_summary'),route_markers=extra.get('route_markers',[]),time_depth_summary=extra.get('time_depth_summary'),time_depth_status=extra.get('time_depth_status'),data_completeness=extra.get('data_completeness'),postprocessing_files=extra_paths))
            with (folder/'profile_navigation.csv').open('w',encoding='utf-8-sig',newline='') as stream:
                writer=csv.DictWriter(stream,fieldnames=ROUTE_FIELDS);writer.writeheader()
                for record in used.values():
                    route=record.get('route_points') or [dict(point_role='start',longitude_deg_e=record['longitude_deg_e'],latitude_deg_n=record['latitude_deg_n'])]
                    for order,point in enumerate(route):
                        row=dict(paper_id=record['paper_id'],profile_id=record['profile_id'],point_order=order,point_role=point['point_role'],
                            longitude_deg_e=point['longitude_deg_e'],latitude_deg_n=point['latitude_deg_n'],reference_page=record['reference_page'],
                            record_id=record['record_id'],section_ids='|'.join(record.get('target_section_ids') or []),
                            estimated_registration_error_m=point.get('estimated_registration_error_m',record['estimated_registration_error_m']))
                        writer.writerow({k:("'"+v if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')) else v) for k,v in row.items()})
            navigation_files=[]
            for record in used.values():
                for name in ['record.json','profile_start.csv','profile_start.geojson','profile_route.csv','profile_route.geojson','location_overlay.png']:
                    source=self.state.navigation.store.folder(record['record_id'])/name
                    if source.is_file():
                        relative='navigation/'+record['record_id']+'/'+name;target=folder/relative;target.parent.mkdir(parents=True,exist_ok=True)
                        shutil.copyfile(source,target);navigation_files.append(relative)
            manifest=dict(schema='sediment-joint-point-table-v3',job_id=ident,signature=signature,columns=17,added_fields=[],point_coordinate_fields=['longitude_deg_e','latitude_deg_n'],navigation_method_values=['published_line_map','not_georeferenced']+(sorted({r['navigation_method'] for r in used.values() if r.get('coordinate_quality') in (REGIONAL_QUALITY,framed_map.QUALITY,printed_grid.QUALITY)})),
                coordinate_role='modern_original_survey_route_vertices',source_tables_unchanged=True,original_point_coordinates_unchanged=not any(i.get('point_navigation_summary',{}).get('bound_vertex_count') for i in items),tables=items,navigation_files=navigation_files,analysis_files=analysis_files,
                located_tables=sum(i['profile_start_status'] not in ('not_located','approximate') for i in items),approximate_tables=sum(i['profile_start_status']=='approximate' for i in items),unlocated_tables=sum(i['profile_start_status']=='not_located' for i in items),route_complete_tables=sum(bool((i.get('point_navigation_summary') or {}).get('complete')) for i in items),route_pending_tables=sum(not (i.get('point_navigation_summary') or {}).get('complete',False) for i in items),
                note='最终主表固定17列；depth_method 位于 twt_ms 和 depth_km 之前。TWT原始时间统一写入twt_ms，未经声速换算时depth_km留空；换算后depth_method=TWT_converted。无可靠横向尺度时chainage_km留空，禁止用x_normalized代替。')
            (folder/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
            return folder,manifest


    def archive(self,ident):
        with self.lock:
            folder,manifest=self.prepare(ident);job,_,_=self.inputs(ident)
            identities={item['section_id']:item.get('effective_identity',{}) for item in manifest['tables']}
            layout=ExportLayout(job['out'],registry=None,identities=identities)
            paper=next(iter(layout.sections.values()))['paper'];target=folder/(paper+'.zip')
            if target.is_file():return target
            temp=target.with_suffix('.pending')
            with zipfile.ZipFile(temp,'w',zipfile.ZIP_DEFLATED) as archive:
                layout.write_joint(archive,folder,manifest)
            temp.replace(target);return target
