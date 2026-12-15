"""Application state and single/bulk task use cases.

HTTP adapters call this service. Extraction geometry remains in src/engine/.
The bulk queue calls run_paths synchronously and owns its own persistent states.
"""
from pathlib import Path
import json
import secrets
import threading
import time
from toolkit_config import EXAMPLE_OUTPUT, AUTO_EXAMPLE_OUTPUT, PDF, IMAGE, FILES
from batch_import.manager import BatchManager
from batch_import.job_progress import JobProgress,status_snapshot
from .results import read_json, point_table_file
from .uploads import save_upload
from .pdf_preview import preview_pdf
from .extraction import execute
from .model_service import ModelService
from .navigation_service import NavigationService
from .joint_export import JointExportService
from .automatic_navigation import AutomaticNavigationService
from .profile_results import ProfileResultsService
from .postprocessing import PostprocessingService
from .pdf_document import run as run_pdf_document


class State:

    def __init__(self,data_dir):
        self.data=Path(data_dir).resolve(); self.data.mkdir(parents=True,exist_ok=True)
        self.token=secrets.token_urlsafe(24); self.jobs={}; self.lock=threading.Lock();self.progress_trackers={};self.progress_stops={}
        self.models=ModelService(self.data/'private/model_api.json')
        self.model_api=self.models.settings
        self.model_lock=self.models.lock
        if (EXAMPLE_OUTPUT/'point_table_export.json').exists():
            self.jobs['example']={'id':'example','status':'done','phase':'新版示例 · 查看红色待确认位置',
                                  'message':'逐道全部交点、两侧区域判定、最近连接及越界检查。',
                                  'out':EXAMPLE_OUTPUT}
        if (AUTO_EXAMPLE_OUTPUT/'batch.json').exists():
            self.jobs['auto-example']={'id':'auto-example','status':'done','phase':'整图自动拆分示例',
                                      'message':'未输入各剖面范围及标定数据，自动结果需要核对。','out':AUTO_EXAMPLE_OUTPUT}

        demo=self.data/'demos/route_twt_v12/results'
        if (demo/'batch.json').is_file():self.jobs['postprocess-demo']={'id':'postprocess-demo','status':'done','name':'合成演示：路线对应点与TWT转换（非真实论文）','out':demo}
        self.navigation=NavigationService(self)
        self.automatic_navigation=AutomaticNavigationService(self)
        self.postprocessing=PostprocessingService(self)
        self.joint_exports=JointExportService(self)
        self.profile_results=ProfileResultsService(self)
        self.batches=BatchManager(self)

    def public(self,job):
        data={k:v for k,v in job.items() if k!='out'}
        data['progress']=self.progress_for_job(job)
        if data['progress']['active']:data.update(status='running',message=data['progress']['detail'])
        report=job['out']/'automatic_navigation.json'
        if report.is_file():
            auto=read_json(report);data['automatic_navigation_summary']={k:auto.get(k,0) for k in ('located_count','approximate_count','unresolved_count')}
        origins=self.navigation.starts_for_job(job['id'])
        if origins:data['modern_survey_starts']=origins
        if len(origins)==1:data['modern_survey_start']=origins[0]
        if job['status']=='done':
            if (job['out']/'batch.json').is_file():
                batch=read_json(job['out']/'batch.json')
                data['sections']=batch['sections'];data['section_count']=batch['section_count'];data['success_count']=batch['success_count']
                data['split_uncertain']='fallback' in batch.get('split_method','')
                data['document_incomplete']=batch.get('document_incomplete',False)
                data['figure_count']=batch.get('figure_count')
                data['failure_reason']=batch.get('failure_reason','')
                data['files']=[name for name in sorted(FILES) if (job['out']/name).is_file()]
                return data
            meta=read_json(job['out']/'run_metadata.json')
            data['summary']={k:meta.get(k) for k in ['continuous_point_count','regular_trace_count',
                 'regular_detected_count','regular_missing_count','constructed_connection_count',
                 'geographic_start','depth_range_km','distance_range_km','review_status',
                 'pending_connection_count','multi_intersection_trace_count','validated_connection_count','algorithm',
                 'frame_excluded_trace_count','unexplained_missing_trace_count','physical_calibrated','coordinate_units','automatic_preparation','point_table']}
            data['files']=[name for name in sorted(FILES) if (job['out']/name).is_file()]
            table=point_table_file(job['out'])
            if table and (job['out']/table).is_file():data['files'].append(table)
        return data

    def progress_for_job(self,job):
        tracker=self.progress_trackers.get(job['id'])
        if tracker:return tracker.snapshot()
        status=job.get('progress',{}).get('status') or job['status']
        path=job['out']/'batch.json'
        if status=='done' and not job.get('progress') and path.is_file():
            batch=read_json(path)
            if not batch.get('success_count'):status='failed'
            elif batch.get('success_count',0)<batch.get('section_count',0) or batch.get('document_incomplete'):status='partial'
        return status_snapshot(job.get('progress'),status,job.get('message',''))

    def progress_callback(self,job):
        tracker=self.progress_trackers.get(job['id'])
        def progress(event):
            if tracker is None:return
            snapshot=tracker.update(event)
            with self.lock:
                job['progress']=snapshot
                if not (isinstance(event,dict) and (event.get('kind')=='heartbeat' or event.get('heartbeat') is True)):
                    job.update(message=snapshot['detail'],phase=snapshot['stage_label'])
        return progress

    def start_progress(self,job,stage):
        tracker=JobProgress(job['out'].parent/'progress.json',stage,job.get('message',''))
        stop=threading.Event()
        with self.lock:self.progress_trackers[job['id']]=tracker;self.progress_stops[job['id']]=stop;job['progress']=tracker.snapshot()
        callback=self.progress_callback(job)
        def heartbeat():
            while not stop.wait(2):callback({'kind':'heartbeat'})
        threading.Thread(target=heartbeat,daemon=True,name='job-progress-'+job['id'][-24:]).start()
        return callback

    def finish_progress(self,job,result):
        stop=self.progress_stops.pop(job['id'],None)
        if stop:stop.set()
        tracker=self.progress_trackers.get(job['id'])
        if tracker is None:return
        outcome='done' if result.get('status')=='done' else 'failed';failed_count=0
        path=job['out']/'batch.json'
        if outcome=='done' and path.is_file():
            batch=read_json(path);failed_count=max(0,batch.get('section_count',0)-batch.get('success_count',0))
            if not batch.get('success_count'):outcome='failed'
            elif failed_count or batch.get('document_incomplete'):outcome='partial'
        if outcome=='done' and (job.get('organization_error') or job.get('automatic_navigation_error')):outcome='partial'
        detail=result.get('message','')
        if job.get('organization_error'):detail+=' 整理未完成：'+job['organization_error']
        if job.get('automatic_navigation_error'):detail+=' 定位步骤未完成：'+job['automatic_navigation_error']
        snapshot=tracker.finish(outcome,detail,failed_count)
        with self.lock:job.update(result);job['progress']=snapshot

    def submit(self,payload):
        mode=payload.get('mode')
        if mode not in ('yu-fig9e','vector-candidates','raster-mask','auto-raster','auto-paper'):
            raise ValueError('请选择有效的处理模式。')
        ident=time.strftime('%Y%m%d_%H%M%S')+'_'+secrets.token_hex(4)
        directory=self.data/ident; directory.mkdir(); inputs=directory/'inputs'; inputs.mkdir()
        out=directory/'results'
        config={'name':str(payload.get('name') or 'section')[:160],'mode':mode,'out':str(out),
                'step_px':float(payload.get('step_px',1))}
        files=payload.get('files',{})
        if payload.get('use_example'):
            if mode!='yu-fig9e' or not PDF.is_file() or not IMAGE.is_file():
                raise ValueError('原始示例文件不可用，请选择论文和截图文件。')
            config.update(pdf=str(PDF),image=str(IMAGE))
        else:
            config['image']=self.upload(inputs,'image',files.get('image'))
            if files.get('pdf'): config['pdf']=self.upload(inputs,'pdf',files['pdf'])
            if mode=='yu-fig9e' and not config.get('pdf'):
                raise ValueError('本例模式需要原始论文 PDF。')
            if mode=='vector-candidates': config['candidates']=self.upload(inputs,'candidates',files.get('candidates'))
            if mode=='raster-mask': config['boundary_mask']=self.upload(inputs,'mask',files.get('mask'))
            if mode not in ('yu-fig9e','auto-raster','auto-paper'):config['sediment_mask']=self.upload(inputs,'sediment',files.get('sediment'))
        if mode!='yu-fig9e':
            settings=payload.get('settings',{})
            required=() if mode=='auto-paper' else ('roi_px',) if mode=='auto-raster' and settings.get('coordinate_units')=='pixel' else ('roi_px','calibration')
            for key in required:
                if key not in settings: raise ValueError('请设置扫描范围和坐标标定。')
            for key in ('roi_px','calibration','restoration_stage','connection_step_km',
                        'mask_foreground','mask_threshold','exclusions','fault_ranges_px','validation','sediment_foreground',
                        'frame_px','frame_margin_px','automatic','coordinate_units','image_provenance','export_metadata'):
                if key in settings: config[key]=settings[key]
            config['geographic_start']={'longitude':None,'latitude':None}
        job_file=directory/'job.json'
        job_file.write_text(json.dumps(config,ensure_ascii=False,indent=2),encoding='utf-8')
        job={'id':ident,'status':'running','phase':'正在提取','message':'读取输入、逐道扫描并生成核对文件。','out':out}
        with self.lock: self.jobs[ident]=job
        threading.Thread(target=self.run,args=(job,job_file,config),daemon=True).start()
        return self.public(job)

    def run_paths(self,image,pdf,directory,name,mode,ident):
        directory=Path(directory).resolve();base=(self.data/'batches').resolve()
        image=Path(image).resolve();pdf=Path(pdf).resolve() if pdf else None
        if not directory.is_relative_to(base) or not image.is_relative_to(base) or (pdf and not pdf.is_relative_to(base)):
            raise ValueError('批次文件地址不在本次上传目录。')
        if mode not in ('auto-paper','auto-raster') or (mode=='auto-paper' and pdf is None):
            raise ValueError('整图处理需要对应论文 PDF。')
        directory.mkdir(parents=True,exist_ok=True)
        config={'name':name[:180],'mode':mode,'image':str(image),'out':str(directory/'results'),'step_px':1,
                'geographic_start':{'longitude':None,'latitude':None},
                'image_provenance':{'source_kind':'batch_uploaded_image','source_name':name}}
        if pdf:config['pdf']=str(pdf)
        if mode=='auto-raster':config['coordinate_units']='pixel'
        job_file=directory/'job.json';job_file.write_text(json.dumps(config,ensure_ascii=False,indent=2),encoding='utf-8')
        job={'id':ident,'status':'running','phase':'批量提取中','message':'读取输入并提取底界。','out':directory/'results'}
        with self.lock:self.jobs[ident]=job
        self.run(job,job_file,config)
        return job

    def run_pdf(self, pdf, directory, name, ident):
        pdf=Path(pdf).resolve();directory=Path(directory).resolve();base=(self.data/'batches').resolve()
        if not pdf.is_relative_to(base) or not directory.is_relative_to(base) or not pdf.is_file():
            raise ValueError('论文路径不在本次批次上传目录。')
        directory.mkdir(parents=True,exist_ok=True)
        job={'id':ident,'status':'running','phase':'论文自动找图','message':'正在读取论文和检索图注。','out':directory/'results'}
        with self.lock:self.jobs[ident]=job
        progress=self.start_progress(job,'discovery')
        try:
            batch=run_pdf_document(pdf,directory,name,progress)
            result=dict(status='done',phase='论文找图与候选提取完成 · 待核对',
                message=f"从论文选出 {batch['figure_count']} 幅图，生成 {batch['success_count']} / {batch['section_count']} 条剖面候选；请先核对原文选图。")
            if not batch['success_count']:result['message']=batch.get('failure_reason') or result['message']
        except Exception as error:
            result=dict(status='failed',phase='论文自动处理失败',message=str(error))
        if result.get("status")=="done":self.locate_automatically(job)
        with self.lock:job.update(result)
        self.organize_profiles(job)
        self.finish_progress(job,result)
        return job

    def upload(self, directory, key, item):
        return save_upload(directory, key, item)

    def preview_pdf(self, payload):
        return preview_pdf(payload, self.data / "previews")

    def run(self, job, job_file, config):
        progress=self.start_progress(job,'extraction')
        try:
            result = execute(job_file, config, job["out"],progress=progress)
        except Exception as error:
            result = dict(status="failed", phase="运行失败", message=str(error))
        if result.get("status")=="done":self.locate_automatically(job)
        with self.lock:
            job.update(result)
        self.organize_profiles(job)
        self.finish_progress(job,result)

    def locate_automatically(self,job):
        self.progress_callback(job)({'stage':'navigation','detail':'关联原文测线、方向和经纬网；定位依据不足时保留未确定。','indeterminate':True})
        with self.lock:job.update(phase='正在自动查证测线起点',message='关联原文测线、方向和经纬网；定位信息将随点表一同导出。')
        try:
            report=self.automatic_navigation.ensure(job)
            with self.lock:job['automatic_navigation_summary']={k:report[k] for k in ('located_count','approximate_count','unresolved_count')}
        except Exception as error:
            with self.lock:job['automatic_navigation_error']=str(error)

    def organize_profiles(self,job):
        if job["status"]!="done":return
        progress=self.progress_callback(job)
        progress({'stage':'organizing','current':0,'total':2,'unit':'步骤','detail':'正在整理取点间距与已保存的核对设置。'})
        try:
            self.postprocessing.initialize_sampling_for_new_job(job['id'])
            progress({'stage':'organizing','current':1,'total':2,'unit':'步骤','detail':'正在生成各剖面点表、原图对比和下载索引。'})
            self.profile_results.prepare(job["id"])
            progress({'stage':'organizing','current':2,'total':2,'unit':'步骤','detail':'剖面点表与核对图已整理，正在完成任务记录。'})
        except Exception as error:
            with self.lock:job["organization_error"]=str(error)

    def close(self):
        """Stop queue scheduling when the HTTP process shuts down."""
        self.batches.close()
        for stop in list(self.progress_stops.values()):stop.set()
