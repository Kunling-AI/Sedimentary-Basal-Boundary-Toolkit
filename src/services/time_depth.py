"""Auditable 1-D vertical TWT conversion with positive interval velocities."""
import csv,hashlib,io,math
import numpy as np


def number(value,name):
    if isinstance(value,bool):raise ValueError(name+'必须是有限数值。')
    try:value=float(value)
    except (ValueError,TypeError):raise ValueError(name+'必须是有限数值。')
    if not math.isfinite(value):raise ValueError(name+'必须是有限数值。')
    return value


class VelocityCurve:
    def __init__(self,text,kind='interval',reference_depth_m=0):
        if kind!='interval':raise ValueError('请提供层速度/区间声速；RMS、叠加速度和平均速度不能当作层速度积分。')
        if not isinstance(text,str) or not 0<len(text.encode('utf-8'))<=1024*1024:raise ValueError('声速CSV为空或超过1MB。')
        reader=csv.DictReader(io.StringIO(text.lstrip('\ufeff')));fields=reader.fieldnames or []
        axes=[k for k in ('twt_s','twt_ms','depth_m') if k in fields]
        if len(axes)!=1 or 'velocity_m_s' not in fields:raise ValueError('CSV需要twt_s或twt_ms或depth_m之一，以及velocity_m_s两列。')
        self.axis=axes[0];self.reference_depth_m=number(reference_depth_m,'参考深度')
        pairs=[]
        for row in reader:
            if not any(str(v or '').strip() for v in row.values()):continue
            if len(pairs)>=10000:raise ValueError('声速曲线最多10000个样本。')
            pairs.append([number(row.get(self.axis),'曲线坐标'),number(row.get('velocity_m_s'),'声速')])
        if len(pairs)<2:raise ValueError('声速曲线至少需要两个样本。')
        a=np.asarray(pairs,float);self.x=a[:,0]/(1000 if self.axis=='twt_ms' else 1);self.v=a[:,1]
        if np.any(np.diff(self.x)<=0) or np.any(self.v<=0):raise ValueError('曲线坐标须严格递增，声速须大于零；重复或倒序样本不能直接积分。')
        self.sha256=hashlib.sha256(text.encode('utf-8')).hexdigest();self.original_text=text
        if self.axis=='depth_m':
            if abs(self.x[0]-self.reference_depth_m)>1e-6:raise ValueError('深度声速曲线首深度必须等于参考深度。')
            self.time=np.r_[0,np.cumsum([self._dt(i,self.x[i+1]-self.x[i]) for i in range(len(self.x)-1)])]
        else:
            if abs(self.x[0])>1e-9:raise ValueError('时间声速曲线须从相对TWT=0开始。')
            self.z=np.r_[self.reference_depth_m,self.reference_depth_m+np.cumsum(np.diff(self.x)*(self.v[:-1]+self.v[1:])/4)]

    def _dt(self,i,dz):
        slope=(self.v[i+1]-self.v[i])/(self.x[i+1]-self.x[i])
        return 2*dz/self.v[i] if abs(slope)<1e-12 else 2*math.log1p(slope*dz/self.v[i])/slope

    def depth(self,twt_s):
        t=number(twt_s,'相对双程时间')
        maximum=float(self.time[-1] if self.axis=='depth_m' else self.x[-1])
        if t< -1e-10 or t>maximum+1e-10:return None
        t=max(0,min(t,maximum))
        axis=self.time if self.axis=='depth_m' else self.x;i=min(int(np.searchsorted(axis,t,side='right'))-1,len(axis)-2);i=max(0,i)
        dt=t-axis[i]
        slope=(self.v[i+1]-self.v[i])/(self.x[i+1]-self.x[i])
        if self.axis=='depth_m':
            dz=self.v[i]*dt/2 if abs(slope)<1e-12 else self.v[i]*math.expm1(slope*dt/2)/slope
            return float(self.x[i]+dz)
        return float(self.z[i]+(self.v[i]*dt+.5*slope*dt*dt)/2)

    def metadata(self):
        return dict(method='twt_interval_velocity_curve_1d',velocity_kind='interval',curve_axis=self.axis,curve_sha256=self.sha256,sample_count=len(self.x),reference_depth_m=self.reference_depth_m,
            assumptions='1-D vertical propagation; positive piecewise-linear interval velocity; no extrapolation; not migration or lateral velocity modelling',
            equation='z=z_ref+0.5*integral(v(T)dT); for v(z), T=2*integral(dz/v(z))',source='https://pubs.usgs.gov/of/1991/0303a/report.pdf')


def parse_ticks(ticks,minimum=2):
    if not isinstance(ticks,list) or not minimum<=len(ticks)<=100:raise ValueError('时间轴需要至少'+str(minimum)+'个刻度。')
    values=np.asarray([[number(p[0],'刻度像素'),number(p[1],'时间刻度')] for p in ticks],float)
    values=values[np.argsort(values[:,0])]
    if np.any(np.diff(values[:,0])<=0) or not (np.all(np.diff(values[:,1])>0) or np.all(np.diff(values[:,1])<0)):raise ValueError('刻度像素不能重复，时间须单调。')
    coef=np.polyfit(values[:,0],values[:,1],1);error=float(np.max(np.abs(np.polyval(coef,values[:,0])-values[:,1])))
    if error>max(1e-6,float(np.ptp(values[:,1]))*.015):raise ValueError('时间刻度不符合线性轴，请核对单位与数字。')
    return values.tolist(),coef.tolist(),error
