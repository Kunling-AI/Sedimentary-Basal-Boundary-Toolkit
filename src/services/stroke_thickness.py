"""Exact visible-stroke thickness with batched seed and ray sampling."""
import numpy as np


_SEED_DISTANCES=np.repeat(np.array([1.,1.5,2.,2.5,3.]),2)
_SEED_SIGNS=np.tile(np.array([1,-1]),5)
_RAY_DISTANCES=np.arange(.5,16.01,.5)
_RAY_DIRECTIONS=np.array([-1,1])
for _constant in (_SEED_DISTANCES,_SEED_SIGNS,_RAY_DISTANCES,_RAY_DIRECTIONS):
    _constant.setflags(write=False)


def local_thickness(point,tangent,fill,rgb,region):
    vector=np.asarray(tangent,float);length=np.linalg.norm(vector)
    if length<1e-8:return .5,False
    normal=np.array([-vector[1],vector[0]])/length;height,width=fill.shape
    point=np.asarray(point);seed_point=None
    for sign in (1,-1):
        candidate=point+normal*.5*sign;seed_x,seed_y=np.rint(candidate).astype(int)
        if 0<=seed_x<width and 0<=seed_y<height and fill[seed_y,seed_x] and region[seed_y,seed_x]:
            seed_point=candidate;break
    if seed_point is None:
        seeds=point+normal*_SEED_DISTANCES[:,None]*_SEED_SIGNS[:,None]
        indices=np.rint(seeds).astype(int)
        inside=(indices[:,0]>=0)&(indices[:,0]<width)&(indices[:,1]>=0)&(indices[:,1]<height)
        candidates=np.flatnonzero(inside)
        if not len(candidates):return .5,False
        pixels=indices[candidates]
        candidates=candidates[fill[pixels[:,1],pixels[:,0]].astype(bool)&region[pixels[:,1],pixels[:,0]].astype(bool)]
        if not len(candidates):return .5,False
        first=candidates[0];seed_point=seeds[first];seed_x,seed_y=indices[first]
    color=rgb[seed_y,seed_x].astype(float);chroma=color-color.min()
    chromatic=chroma.max()>=35;chroma_norm=np.linalg.norm(chroma)
    rays=np.rint(seed_point+normal*_RAY_DISTANCES[None,:,None]*_RAY_DIRECTIONS[:,None,None]).astype(int)
    span=0.
    for indices in rays:
        inside=(indices[:,0]>=0)&(indices[:,0]<width)&(indices[:,1]>=0)&(indices[:,1]<height)
        valid=np.zeros(len(indices),dtype=bool)
        valid[inside]=region[indices[inside,1],indices[inside,0]]
        invalid=np.flatnonzero(~valid);count=int(invalid[0]) if len(invalid) else len(indices)
        if count:
            pixels=indices[:count];others=rgb[pixels[:,1],pixels[:,0]].astype(float)
            matches=np.max(np.abs(others-color),axis=1)<=20
            for index in np.flatnonzero(~matches):
                other=others[index];other_chroma=other-other.min();same=False
                if chromatic and other_chroma.max()>=35:
                    same=np.dot(chroma,other_chroma)/max(chroma_norm*np.linalg.norm(other_chroma),1e-9)>.99
                if not same:count=int(index);break
        span+=count*.5
    return max(.5,span+.5),True
