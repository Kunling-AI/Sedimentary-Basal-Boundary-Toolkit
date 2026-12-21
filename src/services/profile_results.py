"""Per-section result records, exact geometry overlays and independent downloads."""
from pathlib import Path
import csv,hashlib,json,re,shutil,threading,zipfile
from urllib.parse import quote
from PIL import Image,ImageDraw,ImageFont
from .results import read_json,point_table_file
from .joint_export import matched_record,source_hash,analysis_allows
from .line_continuity import audit as continuity_audit
from .restoration_stage import resolve_all as resolve_stages
from batch_import.export_layout import ExportLayout,LAYOUT_VERSION


def write_json(path,value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')


def write_links(path,rows):
    fields=list(dict.fromkeys(['from_node','to_node','status',*(k for row in rows for k in row)]))
    with path.open('w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=fields);writer.writeheader();writer.writerows(rows)


def draw_geometry(source,graph,markers=None):
    im=source.convert('RGB');draw=ImageDraw.Draw(im);nodes={n['node_id']:n for n in graph.get('nodes',[])}
    def xy(edge):
        a=nodes.get(edge.get('from_node'));b=nodes.get(edge.get('to_node'))
        return [(a['pixel_x'],a['pixel_y']),(b['pixel_x'],b['pixel_y'])] if a and b else None
    for edge in graph.get('edges',[]):
        points=xy(edge)
        if points and edge.get('accepted',True) and edge.get('status') in ('validated','manual_confirmed'):draw.line(points,fill='#d56800' if edge.get('boundary_relation')=='top_bottom_coincident' else '#00b7d4',width=2)
    for edge in graph.get('pending',[])+graph.get('display_bridges',[]):
        points=xy(edge)
        if not points:continue
        draw.line(points,fill='#df2828',width=2)
    for n in nodes.values():
        x,y=n['pixel_x'],n['pixel_y'];r=.65;draw.ellipse((x-r,y-r,x+r,y+r),fill='#b523c5')
    for p in markers or []:
        x,y=p['pixel_x'],p['pixel_y'];draw.ellipse((x-5,y-5,x+5,y+5),fill='#087b3d',outline='white',width=2)
        text=f"{p['label']} {p['longitude_deg_e']:.6f}, {p['latitude_deg_n']:.6f}"
        tx=max(1,min(x+8,im.width-len(text)*6));ty=max(1,min(y-17,im.height-14))
        draw.text((tx,ty),text,fill='#086b35',stroke_width=1,stroke_fill='white')
    return im


class ProfileResultsService:
    def __init__(self,state):
        self.state=state;self.root=state.data/'profile_results';self.root.mkdir(exist_ok=True);self.lock=threading.RLock()

    def inputs(self,ident):
        if not isinstance(ident,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,150}',ident):raise ValueError('任务编号无效。')
        with self.state.lock:job=self.state.jobs.get(ident)
        if not job or job['status']!='done':raise ValueError('请先完成处理，再查看各条剖面结果。')
        out=job['out'];batch=read_json(out/'batch.json') if (out/'batch.json').is_file() else {}
        sections=list(batch.get('sections',[]))
        if not sections and (out/'point_table_export.json').is_file():sections=[dict(id='',name='剖面 1',status='done')]
        # Include valid legacy sections even when an old manifest omitted its list.
        known={s.get('id','') for s in sections}
        specs=sorted(out.glob('section_*/point_table_export.json'))
        for spec in specs:
            if spec.parent.name not in known:sections.append(dict(id=spec.parent.name,name=spec.parent.name,status='done'))
        if any(s.get('id','') and not re.fullmatch(r'section_\d{2,4}',s['id']) for s in sections):raise ValueError('剖面清单含无效目录。')
        return job,sections

    def signature(self,ident):
        job,sections=self.inputs(ident)
        if hasattr(self.state,'automatic_navigation'):self.state.automatic_navigation.ensure(job)
        digest=hashlib.sha256(('profile-results-v17:derived-geometry:'+LAYOUT_VERSION).encode())
        digest.update(json.dumps(sections,sort_keys=True,ensure_ascii=False).encode())
        for s in sections:
            folder=job['out']/s.get('id','')
            for file in sorted(folder.iterdir()) if folder.is_dir() else []:
                if file.is_file() and file.suffix.lower() not in ('.pdf','.zip'):
                    digest.update((file.name+str((file.stat().st_size,file.stat().st_mtime_ns))).encode())
        digest.update(self.state.postprocessing.signature(ident).encode())
        digest.update(source_hash(job).encode())
        digest.update(json.dumps(self.state.navigation.store.listing(limit=None),sort_keys=True,ensure_ascii=False).encode())
        return digest.hexdigest()[:16]

    def prepare(self,ident):
        with self.lock:
            job,sections=self.inputs(ident)
            if hasattr(self.state,'automatic_navigation'):self.state.automatic_navigation.ensure(job)
            signature=self.signature(ident);folder=self.root/ident/signature
            if (folder/'manifest.json').is_file():return folder,read_json(folder/'manifest.json')
            folder.mkdir(parents=True,exist_ok=True)
            try:joint_folder,joint=self.state.joint_exports.prepare(ident)
            except ValueError:joint_folder=None;joint={'tables':[]}
            records=self.state.navigation.store.listing(limit=None);sha=source_hash(job);items=[];stages=resolve_stages(job['out'],sha)
            for section in sections:
                sid=section.get('id','');key=sid or 'root';source=job['out']/sid;target=folder/key;target.mkdir(exist_ok=True)
                spec=read_json(source/'point_table_export.json').get('spec',{}) if (source/'point_table_export.json').is_file() else {}
                identity=spec.get('identity',{});analysis=read_json(source/'navigation_analysis.json') if (source/'navigation_analysis.json').is_file() else {};meta=read_json(source/'run_metadata.json') if (source/'run_metadata.json').is_file() else section.get('summary',{})
                table=point_table_file(source);raw_graph=read_json(source/'graph.json') if (source/'graph.json').is_file() else {};graph=self.state.postprocessing.effective_graph(job,source,raw_graph) if raw_graph else {}
                record=matched_record(records,ident,identity,sid,sha,source) if identity else None
                if not analysis_allows(record,analysis):record=None
                from .automatic_navigation import effective_identity
                display_identity=effective_identity(identity,analysis,sha)
                stage_decision=stages.get(sid)
                if stage_decision and stage_decision['resolved']:display_identity['source_stage']=stage_decision['value']
                item=dict(key=key,section_id=sid,name=section.get('name') or key,status=section.get('status','done'),reason=section.get('reason',''),identity=display_identity,automatic_navigation=analysis,
                    source_pdf_page=section.get('source_pdf_page'),printed_page=section.get('printed_page'),
                    screenshot_axes=spec.get('screenshot_axes'),source_figure_id=section.get('source_figure_id') or identity.get('figure_id',''),
                    valid_point_count=len(graph.get('nodes',[])) if graph else meta.get('valid_point_count',0),pending_connection_count=len(graph.get('pending',[])) if graph else meta.get('pending_connection_count',0),
                    review_point_count=sum(bool(n.get('position_needs_review',n.get('needs_review'))) for n in graph.get('nodes',[])),review_region_count=len(graph.get('position_review_regions',graph.get('review_regions',[]))),unexplained_missing_trace_count=meta.get('unexplained_missing_trace_count'),
                    thin_layer_audit=graph.get('thin_layer_audit'),edge_audit=graph.get('edge_audit'),review_status=graph.get('review_status','awaiting_visual_review'),coordinate_units=meta.get('coordinate_units'),navigation=record,files=[])
                item['shared_boundary_summary']=graph.get('shared_boundary_summary')
                item['review_confidence_summary']=graph.get('review_confidence_summary')
                item['point_review_enabled']=False
                item['sampling_summary']=graph.get('sampling_summary')
                item['zero_depth_ends']=graph.get('zero_depth_ends')
                item['deleted_point_count']=len(graph.get('deleted_node_ids',[]))
                item['connection_repair']=graph.get('connection_repair')
                item['source_stage_evidence']=stage_decision
                item['measurement_selection']=section.get('measurement_selection')
                item['line_continuity']=continuity_audit(graph)
                write_json(target/'line_continuity_audit.json',item['line_continuity'])
                # Everything belonging to this section stays together. Do not copy a whole-figure result or a source PDF into each record.
                if source.is_dir():
                    for file in source.iterdir():
                        if file.is_file() and file.suffix.lower() not in ('.pdf','.zip','.pending','.tmp') and (sid or file.name not in ('batch_review.html','pdf_discovery.json','pdf_discovery_review.html','paper_context.json')):
                            if not sid and re.fullmatch(r'pdf_(page|figure)_\d+\.png',file.name):continue
                            shutil.copyfile(file,target/file.name)
                if stage_decision:write_json(target/'source_stage_evidence.json',stage_decision)
                if graph:
                    write_json(target/'graph.json',graph)
                    revised=bool(graph.get('connection_repair',{}).get('repaired_count')
                                 or graph.get('point_editing_mode')=='manual_all_points'
                                 or graph.get('sampling_summary') or graph.get('zero_depth_ends'))
                    if revised:
                        # Keep the old diagnostic assets explicitly separate;
                        # the exported link tables must describe the shown graph.
                        history=target/'extraction_originals';history.mkdir(exist_ok=True)
                        for name in ('connections.csv','unresolved_connections.csv','bottom_overlay.png','bottom_review.html','bottom_depth.svg'):
                            if (target/name).is_file():(target/name).replace(history/name)
                        write_links(target/'connections.csv',graph['edges']);write_links(target/'unresolved_connections.csv',graph['pending'])
                        if graph.get('connection_repair'):write_json(target/'connection_repair_audit.json',graph['connection_repair'])
                jt=next((t for t in joint['tables'] if t['section_id']==sid),None)
                item['route_markers']=(jt or {}).get('route_markers',[])
                original=next((source/n for n in ['source_preview.png','input.png'] if (source/n).is_file()),None)
                if original:
                    with Image.open(original) as im:
                        im=im.convert('RGB');im.save(target/'original.png');item['width'],item['height']=im.size
                        if graph:
                            overlay=draw_geometry(im,graph,item['route_markers']);overlay.save(target/'points_and_lines.png')
                            if revised:overlay.save(target/'bottom_overlay.png')
                            pair=Image.new('RGB',(im.width,im.height*2+56),'white');pair.paste(im,(0,28));pair.paste(overlay,(0,im.height+56));draw=ImageDraw.Draw(pair)
                            draw.text((8,7),'Original',fill='#163e48');draw.text((8,im.height+35),'Points + validated lines (red: review)',fill='#163e48');pair.save(target/'comparison.png')
                if jt:
                    dest=target/'joint_points'/Path(jt['archive_path']).name;dest.parent.mkdir(exist_ok=True);shutil.copyfile(joint_folder/jt['archive_path'],dest)
                    item['joint_table']='joint_points/'+dest.name
                    item.update(axis_info=jt.get('axis_info'),geometry_review_saved=jt.get('geometry_review_saved',False),point_navigation_summary=jt.get('point_navigation_summary'),time_depth_summary=jt.get('time_depth_summary'),time_depth_status=jt.get('time_depth_status'),data_completeness=jt.get('data_completeness'))
                    for name in jt.get('postprocessing_files',[]):
                        dest=target/'postprocess'/Path(name).name;dest.parent.mkdir(exist_ok=True);shutil.copyfile(joint_folder/name,dest)
                if record:
                    navdir=target/'navigation';navdir.mkdir(exist_ok=True)
                    for name in ['record.json','profile_start.csv','profile_start.geojson','profile_route.csv','profile_route.geojson','location_overlay.png']:
                        file=self.state.navigation.store.folder(record['record_id'])/name
                        if file.is_file():shutil.copyfile(file,navdir/name)
                else:
                    navdir=target/'navigation';navdir.mkdir(exist_ok=True);write_json(navdir/'status.json',dict(analysis,section_id=sid,status='not_located',note='已随提取流程自动查证；依据不足时经纬度留空，原因见reasons。'))
                item['point_table']=table;item['storage_path']=str(target.resolve())
                item['files']=[p.relative_to(target).as_posix() for p in sorted(target.rglob('*')) if p.is_file()]
                write_json(target/'profile_record.json',item)
                item['files'].append('profile_record.json');items.append(item)
            manifest=dict(schema='sediment-per-section-results-v1',job_id=ident,signature=signature,storage_path=str(folder.resolve()),sections=items,comparison_layout='vertical',
                note='每条剖面/阶段独立记录。待确认点和连接不删除；叠加图用于人工检查，处理完成不代表无误。')
            write_json(folder/'manifest.json',manifest);return folder,manifest

    def public(self,ident):
        folder,manifest=self.prepare(ident);value=dict(manifest,sections=[])
        for source in manifest['sections']:
            item=dict(source);base='/profile-results/'+quote(ident,safe='')+'/'+item['key']+'/'
            item['urls']={name:base+quote(name,safe='/') for name in item['files']};item['download_url']=base+'result.zip';value['sections'].append(item)
        return value

    def download(self,ident,key,name):
        if not re.fullmatch(r'section_\d{2,4}|root',key):raise ValueError('剖面编号无效。')
        folder,manifest=self.prepare(ident);item=next((s for s in manifest['sections'] if s['key']==key),None)
        if not item:raise ValueError('剖面不存在。')
        if name=='result.zip':
            job,_=self.inputs(ident);layout=ExportLayout(job['out'],identities={s['section_id']:s.get('identity',{}) for s in manifest['sections']})
            target=folder/'downloads'/key/(layout.section(key)['paper']+'.zip');target.parent.mkdir(parents=True,exist_ok=True)
            with self.lock:
                if not target.is_file():
                    temp=target.with_suffix('.pending')
                    with zipfile.ZipFile(temp,'w',zipfile.ZIP_DEFLATED) as archive:
                        layout.write_section(archive,folder/key,item);layout.write_index(archive,keys={item['section_id']})
                    temp.replace(target)
            return target
        if name not in item['files']:raise ValueError('文件不在本剖面清单中。')
        path=(folder/key/name).resolve()
        if not path.is_relative_to(folder/key) or not path.is_file():raise ValueError('剖面文件不存在。')
        return path
