"""Image-supported raster reference curves, kept separate from output samples."""
import hashlib,json,math
from pathlib import Path
import numpy as np
from PIL import Image
from .results import preparation_tools

VERSION='image-reference-curve-v1'
MAX_SHIFT=.75


def point(points,arc,values):
    return np.column_stack([np.interp(values,arc,points[:,axis]) for axis in (0,1)])


def corners(points):
    """Prefer a genuine cusp over a smooth curve using two competing fits."""
    p=np.asarray(points,float);s=np.r_[0,np.cumsum(np.linalg.norm(np.diff(p,axis=0),axis=1))];candidates=[]
    for i in range(1,len(p)-1):
        a,b=p[i]-p[i-1],p[i+1]-p[i];la,lb=np.linalg.norm(a),np.linalg.norm(b)
        if min(la,lb)<1e-7 or float(a@b)/(la*lb)>math.cos(math.radians(25)):continue
        best=None
        for radius in (4.,6.,8.):
            if min(s[i],s[-1]-s[i])<radius:continue
            t=np.linspace(-radius,radius,int(radius*4)+1);q=point(p,s,s[i]+t)
            smooth=np.column_stack([np.ones_like(t),t,t*t])
            hinge=np.column_stack([np.ones_like(t),np.minimum(t,0),np.maximum(t,0)])
            c=np.linalg.lstsq(smooth,q,rcond=None)[0];h=np.linalg.lstsq(hinge,q,rcond=None)[0]
            smooth_error=float(np.sqrt(np.mean(np.sum((smooth@c-q)**2,axis=1))))
            corner_error=float(np.sqrt(np.mean(np.sum((hinge@h-q)**2,axis=1))))
            lengths=np.linalg.norm(h[1:],axis=1)
            if min(lengths)<.1:continue
            angle=float(h[1]@h[2])/float(np.prod(lengths))
            ratio=corner_error/max(smooth_error,1e-9)
            if angle<math.cos(math.radians(35)) and corner_error<=.3 and ratio<.6 and np.linalg.norm(h[0]-p[i])<=MAX_SHIFT:
                sign=1 if np.linalg.det(h[1:])>=0 else -1
                score=(ratio,corner_error,i,sign)
                if best is None or score<best:best=score
        if best is not None:candidates.append(best)
    kept=[]
    for _,_,i,sign in sorted(candidates):
        if not any(other_sign==sign and abs(s[i]-s[j])<3 for j,other_sign in kept):kept.append((i,sign))
    return sorted(i for i,_ in kept)


class RasterEvidence:
    version=VERSION
    maximum_shift=MAX_SHIFT
    def __init__(self,source):
        self.source=Path(source);self.tools=preparation_tools()
        self.region=np.asarray(Image.open(self.source/'sediment_region_mask.png'))>=128
        target=np.asarray(Image.open(self.source/'auto_boundary.png'))<128
        self.boundary=self.tools.region.morph(target,2,'dilate');self.excluded=np.zeros_like(self.region)
        files=['sediment_region_mask.png','auto_boundary.png']
        for name in ('auto_frame_exclusion_mask.png','auto_annotation_exclusion_mask.png'):
            if (self.source/name).is_file():self.excluded|=np.asarray(Image.open(self.source/name))>=128;files.append(name)
        self.limits=dict(self.tools.validated.DEFAULTS,probe_px=.75,boundary_tolerance_px=1.25,maximum_connection_px=float(np.hypot(*self.region.shape)))
        audit=self.source/'fault_junction_audit.json';self.faults=[]
        if audit.is_file():
            files.append(audit.name)
            self.faults=[np.asarray(v['point_px'],float) for a in json.loads(audit.read_text('utf-8')) if a.get('applied') for v in a['endpoints']]
        digest=hashlib.sha256(VERSION.encode())
        for name in files:digest.update((self.source/name).read_bytes())
        self.signature=digest.hexdigest()

    @classmethod
    def load(cls,source,graph):
        source=Path(source)
        automatic=bool(graph.get('automatic_preparation')) or any(n.get('automatic_estimate') for n in graph.get('nodes',[]))
        if not automatic or not all((source/n).is_file() for n in ('sediment_region_mask.png','auto_boundary.png')):return None
        return cls(source)

    def supported(self,a,b):
        sample=a+np.linspace(0,1,max(2,int(np.linalg.norm(b-a)*2)+1))[:,None]*(b-a)
        ij=np.rint(sample).astype(int)
        if np.any(ij<0) or np.any(ij[:,0]>=self.region.shape[1]) or np.any(ij[:,1]>=self.region.shape[0]):return False
        if self.excluded[ij[:,1],ij[:,0]].any():return False
        result=self.tools.validated.validate_link(a,b,self.region,self.boundary,self.limits)
        return result['accepted'] and result['support']>=.999999

    def refine(self,points,nodes):
        p=np.asarray(points,float);q=p.copy();anchors={0,len(p)-1,*corners(p)}
        for fault in self.faults:
            distances=np.linalg.norm(p-fault,axis=1);index=int(np.argmin(distances))
            if distances[index]<=1.:anchors.add(index)
        observed=np.array([n.get('reference_input_pixel',[n['pixel_x'],n['pixel_y']]) if not n.get('manual_modified') else [n['pixel_x'],n['pixel_y']] for n in nodes],float)
        caps=np.array([min(MAX_SHIFT,float(n.get('local_visible_thickness_px') if n.get('local_visible_thickness_px') is not None else MAX_SHIFT*4)/4) for n in nodes])
        caps=np.maximum(0,caps)
        ordered=sorted(anchors)
        for first,last in zip(ordered[:-1],ordered[1:]):
            if last-first<5:continue
            part=p[first:last+1].copy()
            for _ in range(3):
                s=np.r_[0,np.cumsum(np.linalg.norm(np.diff(part,axis=0),axis=1))]
                if s[-1]<8:break
                grid=np.linspace(0,s[-1],int(np.ceil(s[-1]*2))+1);sampled=point(part,s,grid);proposal=part.copy()
                for i in range(1,len(part)-1):
                    lo,hi=np.searchsorted(grid,[s[i]-6,s[i]+6]);t=grid[lo:hi]-s[i]
                    if len(t)<7:continue
                    weights=np.maximum(0,1-(t/6)**2)**2;matrix=np.column_stack([np.ones_like(t),t,t*t])*np.sqrt(weights)[:,None]
                    fitted=np.linalg.lstsq(matrix,sampled[lo:hi]*np.sqrt(weights)[:,None],rcond=None)[0][0]
                    index=first+i;delta=fitted-observed[index];distance=np.linalg.norm(delta)
                    if distance>caps[index]:fitted=observed[index]+delta*caps[index]/distance
                    if self.supported(part[i-1],fitted) and self.supported(fitted,part[i+1]):proposal[i]=fitted
                while True:
                    bad={i for j in range(len(part)-1)
                         if not self.supported(proposal[j],proposal[j+1]) or (proposal[j+1]-proposal[j])@(p[first+j+1]-p[first+j])<0
                         for i in (j,j+1) if np.linalg.norm(proposal[i]-part[i])>1e-8}
                    if not bad:break
                    for i in bad:proposal[i]=part[i]
                part=proposal
            q[first:last+1]=part
        changes=[dict(node_id=n['node_id'],before_px=p[i].tolist(),after_px=q[i].tolist(),reference_input_px=observed[i].tolist(),maximum_shift_px=float(caps[i])) for i,n in enumerate(nodes) if np.linalg.norm(q[i]-p[i])>1e-5]
        return q,ordered,changes,observed
