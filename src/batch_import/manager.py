"""Disk-backed uploads, conservative pairing and one extraction worker."""
from __future__ import annotations
from pathlib import Path,PurePosixPath
import copy,csv,hashlib,io,json,os,re,secrets,shutil,threading,time,zipfile
from PIL import Image
from .pairing import make_tasks
from .export_layout import ExportLayout,ExportRegistry,LAYOUT_VERSION
from .job_progress import read_progress,status_snapshot
CHUNK=4*1024*1024
MAX_FILE=1024**3
MAX_TOTAL=64*1024**3
MAX_INPUTS=2000
MAX_ASSETS=5000
KINDS={'.pdf':'pdf','.png':'image','.jpg':'image','.jpeg':'image','.tif':'image','.tiff':'image','.bmp':'image','.zip':'archive'}
TERMINAL={'done','partial','failed','skipped'}
RERUN_STATES={'done','partial','failed'}
RERUN_RESERVE=512*1024**2
def clean_relative(value):
    if not isinstance(value,str) or not value or len(value)>1000 or any(ord(c)<32 for c in value):
        raise ValueError('文件相对路径无效。')
    value=value.replace('\\','/')
    p=PurePosixPath(value)
    if p.is_absolute() or any(s in ('..','') or ':' in s for s in p.parts):
        raise ValueError('文件路径不能为绝对路径或包含上级路径。')
    return p.as_posix()
def safe_label(value):
    value=re.sub(r'[^\w.\-]+','_',str(value),flags=re.UNICODE).strip('._')
    return value[:70] or 'section'
def check_file(path,kind):
    if kind=='pdf':
        with path.open('rb') as stream:
            if b'%PDF-' not in stream.read(1024):raise ValueError('PDF 文件头无效，请检查文件。')
    elif kind=='image':
        try:
            with Image.open(path) as im:im.verify()
        except Exception:
            raise ValueError('图像损坏或尺寸无法安全读取，请检查原文件。') from None
class BatchManager:
    def __init__(self,state,worker=True):
        self.state=state;self.root=state.data/'batches';self.root.mkdir(parents=True,exist_ok=True)
        self.cv=threading.Condition(threading.RLock());self.batches={};self.stopping=False;self.pack_lock=threading.Lock()
        self._restore()
        if worker:threading.Thread(target=self._worker,daemon=True,name='sediment-batch-worker').start()
    def close(self):
        with self.cv:self.stopping=True;self.cv.notify_all()
    def _folder(self,ident):
        if not re.fullmatch(r'b_\d{8}_\d{6}_[a-f0-9]{12}',ident):raise ValueError('批次不存在。')
        folder=(self.root/ident).resolve()
        if not folder.is_relative_to(self.root.resolve()):raise ValueError('批次地址无效。')
        return folder
    def _save(self,b,bump=True):
        if bump:b['revision']=b.get('revision',0)+1
        p=self._folder(b['id'])/'manifest.json';tmp=p.with_suffix('.tmp')
        tmp.write_text(json.dumps(b,ensure_ascii=False,indent=2),encoding='utf-8');tmp.replace(p)
    def _restore(self):
        for p in sorted(self.root.glob('b_*/manifest.json')):
            try:
                b=json.loads(p.read_text(encoding='utf-8'));folder=self._folder(b['id'])
                if p.parent.resolve()!=folder or b.get('schema')!='sediment-batch-v1':continue
                changed=False;had_interruption=False
                for a in b['assets']:
                    path=(folder/a['path']).resolve()
                    if not path.is_relative_to(folder):raise ValueError()
                    if a['state']=='validating':a.update(state='failed',error='上次校验中断，请重新导入该文件。');changed=True
                for t in b.get('tasks',[]):
                    interrupted=t['status']=='running'
                    if interrupted:t.update(status='failed',message='上次服务运行中断，可重试此项。');changed=True;had_interruption=True
                    if t.get('job_id'):
                        out=(folder/t['job_relative']/'results').resolve()
                        if not out.is_relative_to(folder):raise ValueError()
                        recovered=read_progress(out.parent/'progress.json',t['status'],t.get('message',''))
                        job={'id':t['job_id'],'out':out,'status':'done' if not interrupted and ((out/'batch.json').is_file() or (out/'run_metadata.json').is_file()) else 'failed',
                             'phase':'恢复的批次任务','message':t.get('message',''),'progress':recovered}
                        t['progress']=recovered
                        self.state.jobs[job['id']]=job
                if any(t['status']=='queued' for t in b.get('tasks',[])):
                    b['status']='paused';changed=True
                elif had_interruption:self._finish_status(b)
                self.batches[b['id']]=b
                if changed:self._save(b)
            except (ValueError,KeyError,TypeError,OSError):
                continue
    def _get(self,ident):
        b=self.batches.get(ident)
        if b is None:raise ValueError('批次不存在。')
        return b
    def _asset(self,b,aid):
        a=next((a for a in b['assets'] if a['id']==aid),None)
        if a is None:raise ValueError('上传文件不存在。')
        return a
    def _path(self,b,a,folder=None):
        folder=self._folder(b['id']) if folder is None else folder
        p=(folder/a['path']).resolve()
        if not p.is_relative_to(folder):raise ValueError('文件地址无效。')
        return p
    def create(self,payload):
        files=payload.get('files')
        if not isinstance(files,list) or not 1<=len(files)<=MAX_INPUTS:raise ValueError('每批请选择 1–2000 个文件；文件夹和 ZIP 中可包含多份论文。')
        assets=[];total=0
        for item in files:
            if not isinstance(item,dict):raise ValueError('文件清单无效。')
            name=clean_relative(item.get('relative_path') or item.get('name'))
            suffix=PurePosixPath(name).suffix.lower();size=item.get('size')
            if suffix not in KINDS:raise ValueError('不支持的文件类型：'+name)
            if isinstance(size,bool) or not isinstance(size,int) or not 0<size<=MAX_FILE:raise ValueError('单文件应为非空且不超过 1GB：'+name)
            total+=size
            aid='f_'+secrets.token_hex(8)
            assets.append({'id':aid,'relative_path':name,'size':size,'kind':KINDS[suffix],'suffix':suffix,
                           'state':'uploading','path':'assets/'+aid+'.part','error':'',
                           'last_modified':item.get('last_modified',0)})
        if total>MAX_TOTAL:raise ValueError('单批文件总量不能超过 64GB。')
        ident='b_'+time.strftime('%Y%m%d_%H%M%S')+'_'+secrets.token_hex(6)
        folder=self._folder(ident);(folder/'assets').mkdir(parents=True)
        b={'schema':'sediment-batch-v1','id':ident,'name':str(payload.get('name') or '批量导入')[:100],
           'created_at':time.strftime('%Y-%m-%d %H:%M:%S'),'status':'uploading','assets':assets,'tasks':[],
           'launched':False,'mode':payload.get('mode','auto-paper') if payload.get('mode','auto-paper') in ('auto-pdf','auto-paper','auto-raster') else 'auto-paper','revision':0,'downloads':{}}
        with self.cv:self.batches[ident]=b;self._save(b)
        return self.public(ident)
    def public(self,ident,include_navigation=True):
        with self.cv:
            source=self._get(ident)
            b=copy.deepcopy({key:source.get(key) for key in ('id','name','created_at','status','mode','launched','assets','tasks','rerun_of','pause_reason')})
        files=[];folder=self._folder(b['id'])
        for a in b['assets']:
            path=self._path(b,a,folder=folder)
            files.append({k:a.get(k) for k in ('id','relative_path','size','kind','state','error','last_modified')})
            if a['state']=='ready':offset=a['size']
            elif a['state']=='uploading':
                try:offset=min(a['size'],path.stat().st_size)
                except FileNotFoundError:offset=0
            else:offset=0
            files[-1]['offset']=offset
        rows=b['tasks'];nav=getattr(self.state,'navigation',None) if include_navigation else None
        starts=nav.starts_for_jobs([row['job_id'] for row in rows if row.get('job_id')]) if nav and hasattr(nav,'starts_for_jobs') else None
        for row in rows:
            row.pop('job_relative',None)
            state_lock=getattr(self.state,'lock',None)
            if state_lock:
                with state_lock:job=copy.deepcopy(self.state.jobs.get(row.get('job_id'),{}))
            else:job=copy.deepcopy(self.state.jobs.get(row.get('job_id'),{}))
            tracker=getattr(self.state,'progress_trackers',{}).get(row.get('job_id'))
            if tracker and not include_navigation:progress=tracker.snapshot()
            elif job and include_navigation and hasattr(self.state,'progress_for_job'):progress=self.state.progress_for_job(job)
            else:progress=job.get('progress',row.get('progress'))
            visible_status='paused' if row['status']=='queued' and b['status']=='paused' else row['status']
            detail=(progress or {}).get('detail') if visible_status=='running' else row.get('message','')
            row['progress']=status_snapshot(progress,visible_status,detail or row.get('message',''))
            row['has_result']=job.get('status')=='done' and not row['progress']['active']
            summary=job.get('automatic_navigation_summary')
            if summary:row['automatic_navigation_summary']=dict(summary)
            if nav and row.get('job_id'):row['survey_starts']=copy.deepcopy(starts.get(row['job_id'],[]) if starts is not None else nav.starts_for_job(row['job_id']))
            if row['status']=='running':
                row['message']=row['progress'].get('detail') or job.get('message',row['message'])
        counts={s:sum(t['status']==s for t in rows) for s in ('ready','queued','running','done','partial','failed','skipped')}
        return {k:b.get(k) for k in ('id','name','created_at','status','mode','launched','rerun_of','pause_reason')}|{
            'files':files,'tasks':rows,'counts':counts,'task_count':len(rows),
            'ready_files':sum(f['state']=='ready' for f in files),'file_count':len(files),
            'failed_files':sum(f['state']=='failed' for f in files),
            'selected_count':sum(t['selected'] for t in rows),
            'unpaired_count':sum(not t.get('pdf_id') and t['mode']=='auto-paper' for t in rows),
            'has_active':any(t['status'] in ('queued','running') for t in rows),
            'lightweight':not include_navigation,'navigation_included':include_navigation}
    def listing(self):
        with self.cv:
            return [{k:b[k] for k in ('id','name','created_at','status')} for b in sorted(self.batches.values(),key=lambda x:x['id'],reverse=True)][:100]
    def chunk(self,ident,aid,offset,data):
        if not data or len(data)>CHUNK:raise ValueError('上传分块为空或超过 4MB。')
        with self.cv:
            b=self._get(ident);a=self._asset(b,aid)
            if b['launched'] or a['state']!='uploading':raise ValueError('该文件已完成上传或批次已开始处理。')
            path=self._path(b,a);actual=path.stat().st_size if path.exists() else 0
            if offset!=actual:raise ValueError(f'上传位置不一致，服务器已接收 {actual} 字节，请继续上传。')
            if actual+len(data)>a['size']:raise ValueError('上传数据超过声明文件大小。')
            with path.open('ab') as stream:stream.write(data)
            return {'id':aid,'offset':actual+len(data),'size':a['size']}
    def commit(self,ident,aid):
        with self.cv:
            b=self._get(ident);a=self._asset(b,aid)
            if a['state']=='ready':return {'id':aid,'state':'ready'}
            if a['state']!='uploading':raise ValueError('此文件当前不能提交校验。')
            p=self._path(b,a)
            if not p.is_file() or p.stat().st_size!=a['size']:raise ValueError('文件尚未上传完整。')
            final=p.with_suffix(a['suffix']);p.replace(final);a['path']=final.relative_to(self._folder(ident)).as_posix()
            a['state']='validating';self._save(b)
        try:
            added=self._unpack(b,a) if a['kind']=='archive' else []
            if a['kind']!='archive':check_file(final,a['kind'])
            with self.cv:
                b['assets'].extend(added);a['state']='ready';self._save(b)
            return {'id':aid,'state':'ready','imported_files':len(added)}
        except Exception as error:
            with self.cv:a.update(state='failed',error=str(error)[:600]);self._save(b)
            raise ValueError(a['error']) from None
    def _unpack(self,b,archive):
        path=self._path(b,archive);entries=[]
        with zipfile.ZipFile(path) as z:
            for info in z.infolist():
                if info.is_dir():continue
                name=clean_relative(info.filename)
                if any(part.startswith('.') or part=='__MACOSX' for part in PurePosixPath(name).parts):continue
                suffix=PurePosixPath(name).suffix.lower()
                if suffix not in KINDS or suffix=='.zip':continue
                if (info.external_attr>>16)&0o170000==0o120000:raise ValueError('ZIP 中不能包含符号链接。')
                if info.flag_bits&1:raise ValueError('请先解密 ZIP 后再导入。')
                if not 0<info.file_size<=MAX_FILE:raise ValueError('ZIP 内单文件为空或超过 1GB。')
                entries.append((info,name,suffix))
            if not entries:raise ValueError('ZIP 中没有可用的 PDF 或剖面图片。')
            with self.cv:
                if len(b['assets'])+len(entries)>MAX_ASSETS:raise ValueError('展开后文件总数超过 5000。')
                if sum(a['size'] for a in b['assets'])+sum(i.file_size for i,_,_ in entries)>MAX_TOTAL:raise ValueError('ZIP 展开后超过本批次 64GB 上限。')
            result=[]
            prefix=PurePosixPath(archive['relative_path']).with_suffix('').as_posix()
            for info,name,suffix in entries:
                aid='f_'+secrets.token_hex(8);target=self._folder(b['id'])/'assets'/(aid+suffix)
                written=0
                with z.open(info) as source,target.open('wb') as dest:
                    while True:
                        block=source.read(CHUNK)
                        if not block:break
                        written+=len(block)
                        if written>MAX_FILE or written>info.file_size:raise ValueError('ZIP 实际展开大小异常。')
                        dest.write(block)
                if written!=info.file_size:raise ValueError('ZIP 文件不完整。')
                a={'id':aid,'relative_path':clean_relative(prefix+'/'+name),'size':written,'kind':KINDS[suffix],
                   'suffix':suffix,'state':'ready','path':target.relative_to(self._folder(b['id'])).as_posix(),
                   'error':'','from_archive':archive['id'],'last_modified':0}
                try:check_file(target,a['kind'])
                except ValueError as error:a.update(state='failed',error=str(error))
                result.append(a)
            return result
    def plan(self,ident,payload):
        mode=payload.get('mode','auto-paper')
        if mode not in ('auto-pdf','auto-paper','auto-raster'):raise ValueError('请选择仅论文PDF、整图拆分或裁剪图取点。')
        with self.cv:
            b=self._get(ident)
            if b['launched']:raise ValueError('此批次已启动；失败项请重试，新文件请新建批次。')
            if any(a['state'] in ('uploading','validating') for a in b['assets']):raise ValueError('请先上传完整批次。')
            b['mode']=mode;b['tasks']=make_tasks(b['assets'],mode);b['status']='ready'
            if not b['tasks']:raise ValueError('本模式没有可处理的有效PDF。' if mode=='auto-pdf' else '没有可处理的有效图片；可改选仅论文PDF模式自动找图。')
            self._save(b)
        return self.public(ident)
    def assign(self,ident,payload):
        with self.cv:
            b=self._get(ident)
            if b['launched']:raise ValueError('已启动的任务不能修改配对；可新建批次重新指定。')
            rows=payload.get('tasks')
            if not isinstance(rows,list) or len(rows)>MAX_ASSETS:raise ValueError('配对清单无效。')
            changes=[]
            for row in rows:
                t=next((t for t in b['tasks'] if t['id']==row.get('id')),None)
                if t is None:raise ValueError('任务不存在。')
                pdf=row.get('pdf_id') or None
                if t['mode']=='auto-pdf' and pdf!=t['pdf_id']:raise ValueError('仅论文任务不能改配另一篇PDF，请新建相应任务。')
                if pdf:
                    a=self._asset(b,pdf)
                    if a['kind']!='pdf' or a['state']!='ready':raise ValueError('请选择已上传的有效 PDF。')
                selected=row.get('selected',t['selected'])
                if not isinstance(selected,bool):raise ValueError('处理选择无效。')
                changes.append((t,pdf,selected))
            for t,pdf,selected in changes:
                if pdf!=t['pdf_id']:t['pair_reason']='手动指定对应论文'
                t.update(pdf_id=pdf,selected=selected)
            self._save(b)
        return self.public(ident)
    def start(self,ident):
        with self.cv:
            b=self._get(ident)
            if b['launched']:raise ValueError('批次已启动，请使用继续或重试操作。')
            chosen=[t for t in b['tasks'] if t['selected']]
            if not chosen:raise ValueError('请至少选择一个已就绪任务。')
            if any(t['mode']=='auto-paper' and not t['pdf_id'] for t in chosen):raise ValueError('选中的整图任务仍缺少对应 PDF，请先配对或取消勾选。')
            for t in b['tasks']:t['status']='queued' if t['selected'] else 'skipped'
            b.update(status='queued',launched=True);self._save(b);self.cv.notify_all()
        return self.public(ident)
    def rerun_batch(self,ident,payload):
        ids=payload.get('task_ids');key=payload.get('request_id')
        if payload.get('confirmed') is not True or not isinstance(key,str) or not re.fullmatch(r'[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}',key):
            raise ValueError('请在页面确认本次批量重新处理。')
        if not isinstance(ids,list) or not 1<=len(ids)<=MAX_ASSETS or not all(isinstance(item,str) for item in ids) or len(ids)!=len(set(ids)):
            raise ValueError('请选择不重复的已处理任务。')
        wanted=set(ids)
        with self.cv:
            parent=self._get(ident)
            existing=next((b for b in self.batches.values() if b.get('rerun_of')==ident and b.get('rerun_key')==key),None)
            if existing:
                if {t['id'] for t in existing['tasks']}!=wanted:raise ValueError('此请求已用于其他任务范围，请重新确认。')
                return {'id':existing['id'],'count':len(wanted)}
            if not parent['launched'] or parent['status'] not in ('done','partial','failed','paused') or any(t['status']=='running' for t in parent['tasks']):
                raise ValueError('请先暂停原批次并等当前论文处理完，再批量重跑。')
            tasks=[t for t in parent['tasks'] if t['id'] in wanted and t['status'] in RERUN_STATES]
            if len(tasks)!=len(wanted):raise ValueError('任务状态已变化：只能重跑已完成、部分成功或失败的任务，请刷新。')
            if shutil.disk_usage(self.root).free<RERUN_RESERVE:raise ValueError('剩余磁盘空间不足 512 MiB，未创建重跑批次。请先释放空间。')
            needed={t[field] for t in tasks for field in ('pdf_id','image_id') if t.get(field)}
            assets=[a.copy() for a in parent['assets'] if a['id'] in needed];sources=[]
            if len(assets)!=len(needed):raise ValueError('缺少原批次输入文件记录，未创建批次。')
            for asset in assets:
                path=self._path(parent,asset)
                if asset['state']!='ready' or not path.is_file() or path.stat().st_size!=asset['size']:
                    raise ValueError('原始输入缺失或大小已变化：'+asset['relative_path'])
                sources.append(path);asset['path']='assets/'+path.name
            batch_id='b_'+time.strftime('%Y%m%d_%H%M%S')+'_'+secrets.token_hex(6)
            folder=self._folder(batch_id);folder.mkdir()
            batch=dict(schema=parent['schema'],id=batch_id,name='重跑 · '+parent['name'][:90],created_at=time.strftime('%Y-%m-%d %H:%M:%S'),
                       status='queued',mode=parent['mode'],assets=assets,launched=True,revision=0,downloads={},rerun_of=ident,rerun_key=key,
                       tasks=[{field:t.get(field) for field in ('id','image_id','pdf_id','mode','pair_reason')}|
                              dict(status='queued',selected=True,attempt=0,job_id=None,message='等待按当前规则重新处理') for t in tasks])
            try:
                (folder/'assets').mkdir()
                for path,asset in zip(sources,assets):os.link(path,folder/asset['path'])
                self._save(batch)
            except OSError as error:
                shutil.rmtree(folder)
                raise ValueError('未创建重跑批次。请确认磁盘支持硬链接、空间足够且原文件可读。') from error
            self.batches[batch_id]=batch;self.cv.notify_all()
        return {'id':batch_id,'count':len(tasks)}

    def control(self,ident,action,payload):
        with self.cv:
            b=self._get(ident)
            if not b['launched']:raise ValueError('请先开始批次处理。')
            if action=='pause':b['status']='paused'
            elif action=='resume':
                if b.get('rerun_of') and shutil.disk_usage(self.root).free<RERUN_RESERVE:raise ValueError('剩余磁盘空间不足 512 MiB，暂不能继续重跑。')
                b.pop('pause_reason',None)
                b['status']='queued'
            elif action in ('retry','reprocess'):
                ids=payload.get('task_ids')
                if ids is not None and (not isinstance(ids,list) or any(not isinstance(x,str) for x in ids)):raise ValueError('重试任务列表无效。')
                eligible=[t for t in b['tasks'] if t['status'] in (('done','failed','partial') if action=='reprocess' else ('failed','partial')) and (ids is None or t['id'] in ids)]
                if not eligible:raise ValueError('没有可重新计算的任务。' if action=='reprocess' else '没有可重试的失败或部分失败任务。')
                for t in eligible:t.update(status='queued',message='等待重试',selected=True,progress=status_snapshot(None,'queued','等待新尝试，保留上次结果。'))
                b['status']='queued'
            else:raise ValueError('批次操作不存在。')
            self._save(b);self.cv.notify_all()
        return self.public(ident,include_navigation=False)
    def _finish_status(self,b):
        if any(t['status'] in ('queued','running') for t in b['tasks']):
            if b['status']!='paused':b['status']='running'
            return
        good=any(t['status'] in ('done','partial') for t in b['tasks'])
        bad=any(t['status'] in ('failed','partial') for t in b['tasks'])
        b['status']='partial' if good and bad else 'done' if good else 'failed'
    def _worker(self):
        while True:
            with self.cv:
                chosen=None
                while not self.stopping and chosen is None:
                    for b in self.batches.values():
                        if b['status'] not in ('queued','running'):continue
                        t=next((t for t in b['tasks'] if t['status']=='queued'),None)
                        if t:chosen=(b,t);break
                    if chosen is None:self.cv.wait()
                if self.stopping:return
                b,t=chosen
                if b.get('rerun_of') and shutil.disk_usage(self.root).free<RERUN_RESERVE:
                    b.update(status='paused',pause_reason='剩余空间不足 512 MiB，已在下一项开始前暂停。释放空间后可继续队列。');self._save(b);continue
                t['attempt']+=1;t.update(status='running',message='正在提取')
                t['job_id']=b['id']+'_'+t['id']+'_a'+str(t['attempt'])
                t['job_relative']='tasks/'+t['id']+'/attempt_'+str(t['attempt'])
                folder=self._folder(b['id']);directory=folder/t['job_relative']
                image=self._asset(b,t['image_id']) if t.get('image_id') else None;pdf=self._asset(b,t['pdf_id']) if t['pdf_id'] else None
                image_path=self._path(b,image) if image else None;pdf_path=self._path(b,pdf) if pdf else None
                name=PurePosixPath(pdf['relative_path']).stem if t['mode']=='auto-pdf' else (PurePosixPath(pdf['relative_path']).stem+' / ' if pdf else '')+PurePosixPath(image['relative_path']).stem
                if b['status']!='paused':b['status']='running'
                self._save(b)
            try:
                if t['mode']=='auto-pdf':job=self.state.run_pdf(pdf_path,directory,name,t['job_id'])
                else:job=self.state.run_paths(image_path,pdf_path,directory,name,t['mode'],t['job_id'])
                if job['status']!='done':raise ValueError(job.get('message') or '提取失败。')
                public=self.state.public(job)
                with self.cv:
                    t.update(status='done',message=job['message'])
                    if 'section_count' in public:
                        t['section_count']=public['section_count'];t['success_count']=public['success_count']
                        if not public['success_count'] or public['success_count']<public['section_count'] or public.get('document_incomplete'):
                            t['status']='partial' if public['success_count'] else 'failed'
                            t['message']=public.get('failure_reason') or f"剖面成功 {public['success_count']} / {public['section_count']}；可查看结果并重试。"
                    progress=public.get('progress',{})
                    if t['status']=='done' and progress.get('status') in ('partial','failed'):
                        t['status']=progress['status'];t['message']=progress.get('detail') or t['message']
                    t['progress']=status_snapshot(progress,t['status'],t['message'])
            except Exception as error:
                with self.cv:
                    t.update(status='failed',message=str(error)[:1000])
                    job=self.state.jobs.get(t.get('job_id'),{})
                    progress=self.state.progress_for_job(job) if job and hasattr(self.state,'progress_for_job') else job.get('progress')
                    t['progress']=status_snapshot(progress,'failed',t['message'])
            finally:
                with self.cv:self._finish_status(b);self._save(b);self.cv.notify_all()
    def package(self,ident,kind):
        if kind not in ('points','results','joint'):raise ValueError('下载类型无效。')
        with self.pack_lock:
            with self.cv:
                b=self._get(ident)
                if any(t['status'] in ('queued','running') for t in b['tasks']):raise ValueError('队列尚未完成，请暂停并等待当前任务完成后下载，或等待全部完成。')
                tasks=[dict(t) for t in b['tasks'] if t.get('job_relative')]
                if not tasks:raise ValueError('还没有可下载的处理记录。')
                revision=b['revision'];folder=self._folder(ident);signature=f'{kind}_{revision}';versions=[LAYOUT_VERSION]
                if kind=='joint':
                    for task in tasks:
                        try:versions.append(self.state.joint_exports.signature(task.get('job_id','')))
                        except ValueError:versions.append('no_point_table')
                if kind=='results' and hasattr(self.state,'profile_results'):
                    for task in tasks:
                        try:versions.append('source-audit-v2:'+self.state.profile_results.signature(task.get('job_id','')))
                        except ValueError:versions.append('no_section_results')
                signature+='_'+hashlib.sha256(json.dumps(versions).encode()).hexdigest()[:12]
                if signature in b.get('downloads',{}):
                    return {'url':f'/batch-results/{ident}/{signature}.zip','filename':b.get('download_names',{}).get(signature,'剖面结果.zip')}
            snapshot=self.public(ident)
            target=folder/'downloads'/(signature+'.zip');target.parent.mkdir(exist_ok=True)
            tmp=target.with_suffix('.tmp');count=0;registry=ExportRegistry();papers=set()
            with zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED,compresslevel=3) as archive:
                for index,t in enumerate(tasks,1):
                    out=(folder/t['job_relative']/'results').resolve()
                    if not out.is_relative_to(folder) or not out.is_dir():continue
                    asset=self._asset(b,t.get('pdf_id') or t['image_id']);fallback=PurePosixPath(asset['relative_path']).stem
                    if kind=='joint':
                        try:joint_folder,joint=self.state.joint_exports.prepare(t['job_id'])
                        except ValueError:continue
                        identities={item['section_id']:item.get('effective_identity',{}) for item in joint['tables']}
                        layout=ExportLayout(out,fallback,registry,identities);count+=layout.write_joint(archive,joint_folder,joint)
                    elif kind=='points':
                        layout=ExportLayout(out,fallback,registry)
                        for record in sorted(out.rglob('point_table_export.json')):
                            spec=json.loads(record.read_text(encoding='utf-8-sig')).get('spec',{});name=spec.get('filename','')
                            if name and Path(name).name==name and name.endswith('.csv') and (record.parent/name).is_file():
                                sid='' if record.parent==out else record.parent.name
                                layout.write(archive,record.parent/name,layout.path(sid,'点表.csv'));count+=1
                        layout.write_index(archive)
                    elif kind=='results' and hasattr(self.state,'profile_results') and self.state.jobs.get(t.get('job_id',''),{}).get('status')=='done':
                        result_folder,result=self.state.profile_results.prepare(t['job_id'])
                        identities={s['section_id']:s.get('identity',{}) for s in result['sections']}
                        layout=ExportLayout(out,fallback,registry,identities);paper=next(iter(layout.sections.values()))['paper']
                        exported=dict(result,export_layout=LAYOUT_VERSION,export_directories={key:item['prefix'] for key,item in layout.sections.items()})
                        layout.text(archive,paper+'/剖面结果索引.json',json.dumps(exported,ensure_ascii=False,indent=2))
                        for file in sorted(out.iterdir()):
                            if file.is_file() and (file.name in ('pdf_discovery.json','pdf_discovery_review.html','paper_context.json','job.json','batch.json') or re.fullmatch(r'pdf_(page|figure)_\d{3}\.png',file.name)):
                                layout.write(archive,file,paper+'/论文来源与选图依据/'+file.name)
                        for section in result['sections']:
                            count+=layout.write_section(archive,result_folder/section['key'],section)
                        layout.write_index(archive)
                    else:
                        layout=ExportLayout(out,fallback,registry);paper=next(iter(layout.sections.values()))['paper']
                        for p in sorted(out.rglob('*')):
                            if p.is_file() and p.resolve().is_relative_to(out) and p.name not in ('result.zip','point_tables.zip'):
                                rel=p.relative_to(out);sid=rel.parts[0] if rel.parts[0] in layout.sections else ''
                                name=layout.path(sid,PurePosixPath(*rel.parts[1:]).as_posix()) if sid else paper+'/论文来源与选图依据/'+rel.as_posix()
                                layout.write(archive,p,name);count+=1
                        layout.write_index(archive)
                    papers.update(item['paper'] for item in layout.sections.values())
                summary=io.StringIO(newline='');writer=csv.writer(summary)
                writer.writerow(['task_id','pdf','image','mode','status','attempt','message'])
                for t in snapshot['tasks']:
                    pdf=self._asset(b,t['pdf_id'])['relative_path'] if t.get('pdf_id') else ''
                    image=self._asset(b,t['image_id'])['relative_path'] if t.get('image_id') else ''
                    values=[t['id'],pdf,image,t['mode'],t['status'],t['attempt'],t['message']]
                    writer.writerow(["'"+v if isinstance(v,str) and v.startswith(('=','+','-','@')) else v for v in values])
                archive.writestr('批次处理汇总.csv','\ufeff'+summary.getvalue())
                archive.writestr('批次记录.json',json.dumps(snapshot,ensure_ascii=False,indent=2))
            tmp.replace(target)
            filename=(next(iter(papers)) if len(papers)==1 else '论文剖面结果')+'.zip'
            with self.cv:
                b.setdefault('downloads',{})[signature]=target.relative_to(folder).as_posix();b.setdefault('download_names',{})[signature]=filename;self._save(b,bump=False)
            return {'url':f'/batch-results/{ident}/{signature}.zip','filename':filename,'files':count}
    def download(self,ident,name):
        with self.cv:
            b=self._get(ident)
            if not re.fullmatch(r'(?:points|results)_\d+\.zip|(?:points|joint|results)_\d+_[a-f0-9]{12}\.zip',name):raise ValueError('下载文件不存在。')
            relative=b.get('downloads',{}).get(name[:-4])
            if not relative:raise ValueError('请先生成批次下载文件。')
            p=(self._folder(ident)/relative).resolve()
            if not p.is_relative_to(self._folder(ident)/'downloads') or not p.is_file():raise ValueError('下载文件不存在。')
            return p
    def download_name(self,ident,name):
        with self.cv:return self._get(ident).get('download_names',{}).get(name[:-4],'剖面结果.zip')
