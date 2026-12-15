"""Loopback HTTP adapter: authenticate, route, serialize and serve files.

Algorithms belong to the engine; state transitions belong to application services
and BatchManager. Never read runtime/private through a file-serving route.
"""
import csv
import html
import json
import mimetypes
import re
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlsplit, unquote, quote,parse_qs
from toolkit_config import (
    ROOT, PROJECT_ROOT, DEMO_DATA, PDF, IMAGE, FILES, APP_ID, APP_BUILD, ENGINE_VERSION,
)
from services.results import read_json, point_table_file, POINT_ALIASES
from model_api.providers import PROVIDERS
from batch_import.manager import CHUNK

class Handler(BaseHTTPRequestHandler):
    server_version='SedimentBottomLocal/1.0'
    def log_message(self,*args): pass

    @property
    def state(self): return self.server.state

    def reply(self,data,status=200):
        raw=json.dumps(data,ensure_ascii=False).encode('utf-8')
        self.send_response(status); self.send_header('Content-Type','application/json; charset=utf-8')
        self.send_header('Cache-Control','no-store'); self.send_header('Content-Length',str(len(raw)))
        self.end_headers(); self.wfile.write(raw)

    def file(self,path,download=False):
        data=path.read_bytes(); kind=mimetypes.guess_type(path.name)[0] or 'application/octet-stream'
        if path.suffix in ('.html','.svg','.md','.csv','.json'): kind+='; charset=utf-8'
        self.send_response(200); self.send_header('Content-Type',kind)
        self.send_header('X-Content-Type-Options','nosniff'); self.send_header('Cache-Control','no-cache')
        if download:self.send_header('Content-Disposition',"attachment; filename=download"+path.suffix+"; filename*=UTF-8''"+quote(path.name))
        self.send_header('Content-Length',str(len(data))); self.end_headers(); self.wfile.write(data)

    def stream_file(self,path,download_name=None):
        self.send_response(200);self.send_header('Content-Type','application/zip')
        self.send_header('Content-Length',str(path.stat().st_size))
        self.send_header('Content-Disposition',"attachment; filename=download.zip; filename*=UTF-8''"+quote(download_name or path.name))
        self.send_header('X-Content-Type-Options','nosniff');self.send_header('Cache-Control','no-store')
        self.end_headers()
        try:
            with path.open('rb') as source:
                while True:
                    block=source.read(1024*1024)
                    if not block:break
                    self.wfile.write(block)
        except (BrokenPipeError,ConnectionResetError):pass

    def batch_post(self):
        path=self.path;parts=path.split('/')
        length=int(self.headers.get('Content-Length','0'))
        if len(parts)==7 and parts[1:3]==['api','batches'] and parts[4]=='files' and parts[6]=='chunk':
            if not 0<length<=CHUNK:raise ValueError('单次上传分块不能超过 4MB。')
            offset=int(self.headers.get('X-Upload-Offset','-1'))
            data=self.rfile.read(length)
            if len(data)!=length:raise ValueError('上传分块不完整，请继续上传。')
            return self.reply(self.state.batches.chunk(parts[3],parts[5],offset,data))
        if not 0<length<=16*1024*1024:raise ValueError('批次请求大小无效。')
        payload=json.loads(self.rfile.read(length))
        if not isinstance(payload,dict):raise ValueError('批次请求必须是 JSON 对象。')
        if path=='/api/batches':return self.reply(self.state.batches.create(payload),201)
        if len(parts)==7 and parts[1:3]==['api','batches'] and parts[4]=='files' and parts[6]=='commit':
            return self.reply(self.state.batches.commit(parts[3],parts[5]))
        if len(parts)!=5 or parts[1:3]!=['api','batches']:return self.reply({'error':'批次操作不存在。'},404)
        ident,action=parts[3],parts[4];manager=self.state.batches
        if action=='plan':return self.reply(manager.plan(ident,payload))
        if action=='assign':return self.reply(manager.assign(ident,payload))
        if action=='start':return self.reply(manager.start(ident),202)
        if action=='rerun-batch':return self.reply(manager.rerun_batch(ident,payload),202)
        if action in ('pause','resume','retry','reprocess'):return self.reply(manager.control(ident,action,payload))
        if action=='package':return self.reply(manager.package(ident,payload.get('kind','points')))
        return self.reply({'error':'批次操作不存在。'},404)

    def allowed_host(self):
        host=self.headers.get('Host','').split(':')[0]
        return host in ('127.0.0.1','localhost')

    def do_GET(self):
        if not self.allowed_host(): return self.reply({'error':'无效的本地地址'},403)
        parts=urlsplit(self.path); path=unquote(parts.path)
        if path=='/': return self.file(ROOT/'web/hub.html')
        if path in ('/extract','/extract/','/batch'):return self.file(ROOT/'web/batch.html')
        if path in ('/single','/single/'):
            return self.file(ROOT/'web/profiles.html') if parse_qs(parts.query).get('job') else self.file(ROOT/'web/batch.html')
        if path in ('/profiles','/profiles/'):return self.file(ROOT/'web/profiles.html')
        if path=='/model-api':return self.file(ROOT/'web/model_api.html')
        if path in ('/geolocation','/geolocation/'):return self.file(ROOT/'web/geolocation.html')
        assets={'/assets/postprocess.js':'postprocess.js','/assets/profiles.js':'profiles.js','/assets/profiles.css':'profiles.css','/assets/toolkit.css':'toolkit.css','/assets/hub.js':'hub.js','/assets/model-api.js':'model_api.js','/assets/batch.js':'batch.js','/assets/geolocation.js':'geolocation.js','/assets/chart-map.js':'chart_map.js','/assets/geolocation.css':'geolocation.css'}
        assets['/assets/route-binding.js']='route_binding.js'
        assets['/assets/route-measurement.js']='route_measurement.js'
        assets['/assets/point-editor.js']='point_editor.js'
        if path in assets:return self.file(ROOT/'web'/assets[path])
        if path=='/api/batches' or path.startswith('/api/batches/'):
            if self.headers.get('X-App-Token')!=self.state.token:
                return self.reply({'error':'请从本地批量导入页面操作。'},403)
            try:
                if path=='/api/batches':return self.reply({'batches':self.state.batches.listing()})
                ident=path[len('/api/batches/'):]
                if '/' in ident:return self.reply({'error':'批次不存在。'},404)
                navigation=parse_qs(parts.query).get('navigation',['1'])[0]!='0'
                return self.reply(self.state.batches.public(ident,include_navigation=navigation))
            except ValueError as error:return self.reply({'error':str(error)},404)
        if path.startswith('/batch-results/'):
            segments=path.split('/')
            if len(segments)!=4:return self.reply({'error':'下载地址无效。'},404)
            try:return self.stream_file(self.state.batches.download(segments[2],segments[3]),self.state.batches.download_name(segments[2],segments[3]))
            except ValueError as error:return self.reply({'error':str(error)},404)
        if path.startswith('/api/postprocess/'):
            if self.headers.get('X-App-Token')!=self.state.token:return self.reply({'error':'请从剖面页面操作。'},403)
            segments=path.split('/')
            try:
                if len(segments)!=5:raise ValueError('后处理地址无效。')
                if parse_qs(parts.query).get('editor')==['1']:
                    return self.reply(self.state.postprocessing.public(segments[3],segments[4],include_editor=True))
                return self.reply(self.state.postprocessing.public(segments[3],segments[4]))
            except ValueError as error:return self.reply({'error':str(error)},400)
        if path.startswith('/api/profiles/'):
            if self.headers.get('X-App-Token')!=self.state.token:return self.reply({'error':'请从剖面结果页面操作。'},403)
            ident=path[len('/api/profiles/'):]
            try:return self.reply(self.state.profile_results.public(ident))
            except ValueError as error:return self.reply({'error':str(error)},404)
        if path.startswith('/profile-results/'):
            segments=path.split('/')
            if len(segments)<5:return self.reply({'error':'剖面文件地址无效。'},404)
            try:
                target=self.state.profile_results.download(segments[2],segments[3],'/'.join(segments[4:]))
                return self.stream_file(target) if target.suffix=='.zip' else self.file(target,'download=1' in parts.query)
            except ValueError as error:return self.reply({'error':str(error)},404)
        if path.startswith('/api/joint/'):

            if self.headers.get('X-App-Token')!=self.state.token:return self.reply({'error':'请从提取页面下载联合点表。'},403)
            segments=path.split('/')
            if len(segments)!=5 or segments[4]!='tables.zip':return self.reply({'error':'联合导出地址不存在。'},404)
            try:return self.stream_file(self.state.joint_exports.archive(segments[3]))
            except ValueError as error:return self.reply({'error':str(error)},400)
        if path.startswith('/api/navigation/'):
            if self.headers.get('X-App-Token')!=self.state.token:
                return self.reply({'error':'请从本地起点定位页面操作。'},403)
            try:
                nav=self.state.navigation
                if path=='/api/navigation/providers':return self.reply(nav.providers)
                if path=='/api/navigation/jobs':return self.reply(nav.jobs(parse_qs(parts.query).get('job',[None])[0]))
                if path=='/api/navigation/records':return self.reply(nav.listing())
                if path=='/api/navigation/records.csv':return self.file(nav.export_records(),True)
                segments=path.split('/')
                if len(segments)==6 and segments[3]=='records':
                    return self.file(nav.download(segments[4],segments[5]),'download=1' in parts.query)
                return self.reply({'error':'定位地址不存在。'},404)
            except ValueError as error:return self.reply({'error':str(error)},404)
        if path=='/api/toolkit':return self.reply(read_json(PROJECT_ROOT/'config/tool_catalog.json'))
        if path=='/api/model/providers':return self.reply({'providers':PROVIDERS})
        if path=='/api/model/settings':
            if self.headers.get('X-App-Token')!=self.state.token:
                return self.reply({'error':'请从工具合集页面读取配置。'},403)
            return self.reply(self.state.model_api.public())
        if path.startswith('/view/'):
            relative=path[len('/view/'):]
            catalog=read_json(PROJECT_ROOT/'config/tool_catalog.json')
            allowed=set(catalog['readable_files'])
            target=(PROJECT_ROOT/relative).resolve()
            if relative not in allowed or not target.is_relative_to(PROJECT_ROOT) or not target.is_file():
                return self.reply({'error':'此文件不在公开阅读清单中。'},404)
            source=html.escape(target.read_text(encoding='utf-8-sig'))
            title=html.escape(relative)
            page=('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
                  '<link rel="stylesheet" href="/assets/toolkit.css"><title>'+title+'</title><body>'
                  '<main class="shell"><nav><a href="/">工具总览</a><a href="/extract">底界提取</a>'
                  '<a href="/model-api">模型 API</a></nav><h1>'+title+'</h1><pre class="source">'+source+'</pre></main></body></html>')
            raw=page.encode('utf-8');self.send_response(200)
            self.send_header('Content-Type','text/html; charset=utf-8');self.send_header('Content-Length',str(len(raw)))
            self.send_header('X-Content-Type-Options','nosniff');self.send_header('Cache-Control','no-store')
            self.end_headers();self.wfile.write(raw);return
        if path=='/example-data.js': return self.file(DEMO_DATA)
        if path.startswith('/previews/'):
            segments=path.split('/')
            if len(segments)!=4 or segments[3]!='page.png' or len(segments[2])!=24 or any(c not in '0123456789abcdef' for c in segments[2]):
                return self.reply({'error':'预览不存在'},404)
            target=self.state.data/'previews'/segments[2]/'page.png'
            return self.file(target) if target.is_file() else self.reply({'error':'预览不存在'},404)
        if path=='/api/bootstrap':
            return self.reply({'app':APP_ID,'token':self.state.token,
                              'engine_version':ENGINE_VERSION,
                              'app_build':APP_BUILD,
                              'toolkit':True,'project_root':str(PROJECT_ROOT),'data_root':str(self.state.data),
                              'postprocessing':True,'automatic_axis_groups':True,'adaptive_thin_edges':True,'automatic_navigation':True,'standalone_navigation':True,'per_section_results':True,'standalone_single_review':False,'geolocation':True,'joint_point_export':True,'survey_route_points':True,'route_vertex_bindings':True,
                              'pdf_only_import':True,'bulk_modes':['auto-pdf','auto-paper','auto-raster'],
                              'bulk_import':True,'batch_lightweight_snapshots':True,'original_axis_origins':True,'panel_boundary_zero':True,'editable_panel_origin':True,'upload_chunk_bytes':CHUNK,
                              'batch_rerun':True,'survey_route_scale_estimate':True,'model_api':self.state.model_api.public(),
                              'supported_modes':['yu-fig9e','auto-paper','auto-raster'],
                              'example_available':PDF.is_file() and IMAGE.is_file(),
                              'existing_auto_example':'auto-example' if 'auto-example' in self.state.jobs else None,
                              'existing_example':'example' if 'example' in self.state.jobs else None})
        if path.startswith('/api/jobs/'):
            ident=path.rsplit('/',1)[-1]
            with self.state.lock: job=self.state.jobs.get(ident)
            return self.reply(self.state.public(job)) if job else self.reply({'error':'任务不存在'},404)
        if path.startswith('/results/'):
            segments=path.split('/')
            if len(segments) not in (4,5): return self.reply({'error':'文件不存在'},404)
            ident=segments[2];name=segments[-1]
            with self.state.lock: job=self.state.jobs.get(ident)
            if not job or job['status']!='done': return self.reply({'error':'结果尚未生成'},404)
            if len(segments)==4 and name=='batch_review.html':return self.file(ROOT/'web/profiles.html')
            if len(segments)==5:
                section=segments[3]
                if not re.fullmatch(r'section_\d{2,4}',section):return self.reply({'error':'剖面不存在'},404)
                job=dict(job,out=job['out']/section)
            if name=='points.json':
                if (job['out']/'graph.json').is_file():rows=read_json(job['out']/'graph.json')['nodes']
                else:
                    path=job['out']/'diagnostic_bottom_continuous.csv'
                    if not path.is_file():path=job['out']/'bottom_continuous.csv'
                    with path.open(encoding='utf-8-sig',newline='') as stream:rows=list(csv.DictReader(stream))
                points=[{k:r.get(k,'') for k in ['point_id','node_id','polyline_id','pixel_x','pixel_y','distance_km','depth_km',
                         'point_kind','source_segment_id','connector_id','needs_review']} for r in rows]
                return self.reply({'points':points})
            if name in POINT_ALIASES:
                standard=point_table_file(job['out'])
                if standard:name=standard
            discovery_file=False
            if re.fullmatch(r'pdf_(page|figure)_\d{3}\.png',name) and (job['out']/'pdf_discovery.json').is_file():
                discovery_file=name in read_json(job['out']/'pdf_discovery.json').get('public_files',[])
            if name not in FILES and name!=point_table_file(job['out']) and not discovery_file:return self.reply({'error':'文件不存在'},404)
            if not (job['out']/name).is_file(): return self.reply({'error':'文件不存在'},404)
            return self.file(job['out']/name,'download=1' in parts.query)
        return self.reply({'error':'地址不存在'},404)

    def do_POST(self):
        if not self.allowed_host() or self.headers.get('X-App-Token')!=self.state.token:
            return self.reply({'error':'请从本地页面发起操作。'},403)
        origin=self.headers.get('Origin')
        if origin and origin not in (f'http://127.0.0.1:{self.server.server_port}',f'http://localhost:{self.server.server_port}'):
            return self.reply({'error':'无效页面来源。'},403)
        if self.path=='/api/batches' or self.path.startswith('/api/batches/'):
            try:return self.batch_post()
            except Exception as error:return self.reply({'error':str(error)},400)
        if self.path.startswith('/api/postprocess/'):
            try:
                length=int(self.headers.get('Content-Length','0'))
                kind=self.path.rsplit('/',1)[-1]
                limit_mb=8 if kind=='review' else 2
                if not 0<length<=limit_mb*1024*1024:raise ValueError(f'后处理请求为空或超过 {limit_mb} MiB。')
                payload=json.loads(self.rfile.read(length))
                if not isinstance(payload,dict):raise ValueError('后处理请求须为对象。')
                if kind=='review' and payload.get('return_view') is False:
                    self.state.postprocessing.save(kind,payload,return_view=False)
                    return self.reply({'saved':True})
                return self.reply(self.state.postprocessing.save(kind,payload))
            except Exception as error:return self.reply({'error':str(error)},400)
        navigation_routes=('/api/navigation/load','/api/navigation/page','/api/navigation/estimate','/api/navigation/save','/api/navigation/reuse','/api/navigation/measure')
        model_routes=('/api/model/settings','/api/model/test','/api/model/clear')
        if self.path not in ('/api/jobs','/api/pdf-preview')+model_routes+navigation_routes:return self.reply({'error':'地址不存在'},404)
        try:
            length=int(self.headers.get('Content-Length','0'))
            limit=90*1024*1024 if self.path=='/api/navigation/load' else 1024*1024 if self.path in navigation_routes+model_routes else 110*1024*1024
            if not 0<length<limit:raise ValueError('输入总量过大或为空。')
            payload=json.loads(self.rfile.read(length))
            if not isinstance(payload,dict):raise ValueError('请求内容必须是 JSON 对象。')
            if self.path in navigation_routes:
                action=self.path.rsplit('/',1)[-1]
                return self.reply(getattr(self.state.navigation,action)(payload))
            if self.path=='/api/model/settings':return self.reply(self.state.model_api.save(payload))
            if self.path=='/api/model/clear':return self.reply(self.state.model_api.clear())
            if self.path=='/api/model/test':return self.reply(self.state.models.test_connection())
            if self.path=='/api/pdf-preview':self.reply(self.state.preview_pdf(payload))
            else:self.reply(self.state.submit(payload),202)
        except Exception as error: self.reply({'error':str(error)},400)
