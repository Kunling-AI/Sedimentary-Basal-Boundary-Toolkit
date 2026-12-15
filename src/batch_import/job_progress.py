"""Per-attempt progress snapshots with measured counts and bounded estimates."""
from pathlib import Path
from datetime import datetime,timezone
import copy,json,secrets,threading,time

SCHEMA='job-progress-v1'
STAGES={
    'discovery':('查找论文图件',0,20),
    'preparing':('拆分剖面与标定',20,35),
    'extraction':('提取剖面候选',35,82),
    'packaging':('打包提取文件',82,86),
    'navigation':('查证测线位置',86,94),
    'organizing':('整理点表与核对图',94,99),
    'completed':('全部处理完成',100,100),
}
TERMINAL={'done','partial','failed','skipped'}


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def count(value):
    return value if isinstance(value,int) and not isinstance(value,bool) and value>=0 else None


def status_snapshot(saved,status,detail=''):
    result=copy.deepcopy(saved) if isinstance(saved,dict) and saved.get('schema')==SCHEMA else {}
    waiting=status in ('ready','queued','paused','skipped')
    if waiting or not result:
        result=dict(schema=SCHEMA,stage=status if waiting else 'completed' if status=='done' else 'pending',
                    stage_label={'ready':'等待开始','queued':'等待处理','paused':'队列已暂停','skipped':'未选择处理'}.get(status,'全部处理完成' if status=='done' else '尚无详细进度'),
                    current=None,total=None,unit='',percent=100 if status=='done' else None,
                    stage_percent=100 if status=='done' else None,estimated=False,indeterminate=status not in TERMINAL,
                    elapsed_seconds=0 if waiting else None,stage_elapsed_seconds=0 if waiting else None,
                    last_update=None,heartbeat=None,detail=detail,failed_count=0)
    if not waiting and not result.get('started_at'):
        result.update(elapsed_seconds=None,stage_elapsed_seconds=None)
    result.update(status=status,active=status=='running',terminal=status in TERMINAL)
    if status=='done':
        result.update(stage='completed',stage_label=STAGES['completed'][0],percent=100,stage_percent=100,estimated=False,indeterminate=False)
    elif status in TERMINAL or status=='running':
        if result.get('percent') is not None:result['percent']=min(99,result['percent'])
        if result.get('stage')=='completed':result.update(stage='organizing',stage_label=STAGES['organizing'][0])
        if status in TERMINAL:result['indeterminate']=False
    if detail:result['detail']=detail
    return result


def read_progress(path,status,detail=''):
    try:saved=json.loads(Path(path).read_text(encoding='utf-8-sig'))
    except (OSError,ValueError):saved=None
    return status_snapshot(saved,status,detail)


class JobProgress:
    def __init__(self,path,stage='discovery',detail='',save_interval=2.,heartbeat_save_interval=15.):
        self.path=Path(path);self.lock=threading.RLock();self.started=time.monotonic();self.stage_started=self.started
        self.save_interval=save_interval;self.heartbeat_save_interval=heartbeat_save_interval;self.saved_at=float('-inf');self.maximum=0.
        now=timestamp();self.data=dict(schema=SCHEMA,status='running',active=True,terminal=False,stage=stage,
            stage_label=STAGES.get(stage,('正在处理',0,0))[0],current=None,total=None,unit='',percent=None,stage_percent=None,
            estimated=True,indeterminate=True,elapsed_seconds=0.,stage_elapsed_seconds=0.,started_at=now,
            last_update=now,heartbeat=now,detail=detail,failed_count=0)
        self._persist(True)

    def snapshot(self):
        with self.lock:
            result=copy.deepcopy(self.data)
            if result['active']:
                now=time.monotonic();result['elapsed_seconds']=round(max(0,now-self.started),2)
                result['stage_elapsed_seconds']=round(max(0,now-self.stage_started),2)
            return result

    def _persist(self,force=False,heartbeat=False):
        now=time.monotonic();interval=self.heartbeat_save_interval if heartbeat else self.save_interval
        if not force and now-self.saved_at<interval:return
        self.path.parent.mkdir(parents=True,exist_ok=True);temporary=self.path.with_name(self.path.name+'.'+secrets.token_hex(4)+'.tmp')
        try:
            temporary.write_text(json.dumps(self.snapshot(),ensure_ascii=False),encoding='utf-8');temporary.replace(self.path);self.saved_at=now
        finally:
            if temporary.exists():temporary.unlink()

    def update(self,event):
        with self.lock:
            if not self.data['active']:return self.snapshot()
            if isinstance(event,str):event={'detail':event}
            if not isinstance(event,dict):return self.snapshot()
            now=timestamp();self.data['heartbeat']=now
            heartbeat=event.get('kind')=='heartbeat' or event.get('heartbeat') is True
            if heartbeat:
                if 'detail' in event:self.data['detail']=str(event['detail'])[:2000]
                self._persist(heartbeat=True);return self.snapshot()
            stage=event.get('stage',self.data['stage']);changed=stage!=self.data['stage'] and stage in STAGES and stage!='completed'
            if changed:
                self.stage_started=time.monotonic();self.data.update(stage=stage,stage_label=STAGES[stage][0],current=None,total=None,unit='',stage_percent=None,percent=None)
            for key in ('current','total','failed_count'):
                if key in event:self.data[key]=count(event[key])
            if 'unit' in event:self.data['unit']=str(event['unit'])[:40]
            if 'detail' in event:self.data['detail']=str(event['detail'])[:2000]
            current,total=self.data['current'],self.data['total']
            determinate=current is not None and total is not None and total>0 and event.get('indeterminate') is not True
            self.data.update(last_update=now,estimated=True,indeterminate=not determinate)
            if determinate:
                ratio=min(1,max(0,current/total));low,high=STAGES.get(self.data['stage'],('',0,0))[1:]
                self.maximum=max(self.maximum,min(99,low+(high-low)*ratio))
                self.data.update(stage_percent=round(ratio*100,2),percent=round(self.maximum,2))
            else:self.data.update(stage_percent=None,percent=None)
            self._persist(changed);return self.snapshot()

    def finish(self,status,detail='',failed_count=None):
        if status not in ('done','partial','failed'):raise ValueError('无效的任务进度终态。')
        with self.lock:
            result=self.snapshot();result.update(active=False,terminal=True,status=status,last_update=timestamp(),heartbeat=timestamp())
            if detail:result['detail']=detail[:2000]
            if failed_count is not None:result['failed_count']=count(failed_count)
            self.data=status_snapshot(result,status,detail)
            self._persist(True);return self.snapshot()
