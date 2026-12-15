"""Differential checks against the original per-sample thickness calculation."""
from pathlib import Path
import sys,time,unittest
import numpy as np
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from services.stroke_thickness import local_thickness


def original_thickness(point,tangent,fill,rgb,region):
    vector=np.asarray(tangent,float);length=np.linalg.norm(vector)
    if length<1e-8:return .5,False
    normal=np.array([-vector[1],vector[0]])/length;h,w=fill.shape
    for distance in [.5,1.,1.5,2.,2.5,3.]:
        for sign in [1,-1]:
            q=np.asarray(point)+normal*distance*sign;x,y=np.rint(q).astype(int)
            if not(0<=x<w and 0<=y<h and fill[y,x] and region[y,x]):continue
            color=rgb[y,x].astype(float);span=0.
            for direction in [-1,1]:
                count=0
                for distance_along in np.arange(.5,16.01,.5):
                    a,b=np.rint(q+normal*distance_along*direction).astype(int)
                    if not(0<=a<w and 0<=b<h and region[b,a]):break
                    other=rgb[b,a].astype(float);first=color-color.min();second=other-other.min();same=np.max(np.abs(other-color))<=20
                    if first.max()>=35 and second.max()>=35:same |= np.dot(first,second)/max(np.linalg.norm(first)*np.linalg.norm(second),1e-9)>.99
                    if not same:break
                    count+=1
                span+=count*.5
            return max(.5,span+.5),True
    return .5,False


def layered_cases(seed=20261128,count=12,points=60):
    random=np.random.default_rng(seed);cases=[]
    for index in range(count):
        height,width=48+index,64+index
        rows,columns=np.indices((height,width));slope=random.uniform(-.3,.3)
        center=height*.5+slope*(columns-width*.5)+2*np.sin(columns/9)
        thickness=random.choice([1,2,3,5,12,24])
        region=np.abs(rows-center)<=thickness*.5
        region &= random.random(region.shape)>.02
        fill=region&(random.random(region.shape)>.12)
        rgb=np.full((height,width,3),250,dtype=np.uint8)
        colors=np.array([[140,140,140],[190,90,35],[35,140,200],[100,180,75],[40,40,40]],dtype=np.uint8)
        rgb[region]=colors[index%len(colors)]
        if index%3==0:
            noise=random.integers(-24,25,rgb.shape,dtype=np.int16)
            rgb[region]=np.clip(rgb.astype(np.int16)+noise,0,255)[region]
        locations=np.column_stack([random.uniform(-2,width+1,points),random.uniform(-2,height+1,points)])
        tangents=random.normal(size=(points,2))
        boundary_count=points//2;positions=locations[:boundary_count,0]
        locations[:boundary_count,1]=height*.5+slope*(positions-width*.5)+2*np.sin(positions/9)+thickness*.5+random.uniform(-.75,.75,boundary_count)
        tangents[:boundary_count]=np.column_stack([np.ones(boundary_count),slope+2/9*np.cos(positions/9)])
        cases.append((fill,rgb,region,list(zip(locations,tangents))))
    return cases


class StrokeThicknessTests(unittest.TestCase):
    def compare(self,point,tangent,fill,rgb,region):
        self.assertEqual(local_thickness(point,tangent,fill,rgb,region),original_thickness(point,tangent,fill,rgb,region),(point,tangent))

    def test_random_layered_fields_and_boundaries(self):
        for fill,rgb,region,samples in layered_cases():
            for point,tangent in samples:self.compare(point,tangent,fill,rgb,region)

    def test_half_pixel_rounding_zero_and_near_zero_tangents(self):
        region=np.ones((13,15),dtype=bool);fill=region.copy();rgb=np.full((13,15,3),127,dtype=np.uint8)
        for point in ([0,0],[-.5,.5],[.5,.5],[1.5,2.5],[14,12],[14.5,12.5],[15,13]):
            for tangent in ([0,0],[1e-9,0],[1e-8,0],[1,0],[0,1],[1,1],[-1,1],[2,-3]):
                self.compare(point,tangent,fill,rgb,region)

    def test_first_valid_seed_uses_source_subpixel_position(self):
        region=np.ones((11,11),dtype=bool);fill=np.zeros_like(region);fill[4,5]=True;fill[6,5]=True
        rgb=np.full((11,11,3),140,dtype=np.uint8);rgb[5:]=[80,120,220]
        for point in ([5,5],[5,4.5],[5,5.5]):
            for tangent in ([1,0],[-1,0]):self.compare(point,tangent,fill,rgb,region)

    def test_color_distance_and_chroma_threshold_boundaries(self):
        region=np.ones((9,9),dtype=bool);fill=np.zeros_like(region);fill[4,4]=True
        for color in ([100,100,100],[100,135,100],[100,134,100],[255,0,0],[200,80,30]):
            for other in ([120,120,120],[121,121,121],[80,100,140],[210,90,40],[190,110,30],[200,108,30]):
                rgb=np.empty((9,9,3),dtype=np.uint8);rgb[:]=other;rgb[4,4]=color
                self.compare([4,4],[1,0],fill,rgb,region)

    def test_chromatic_cosine_immediately_below_at_and_above_point_99(self):
        region=np.ones((9,9),dtype=bool);fill=np.zeros_like(region);fill[4,4]=True
        first=np.array([100.,0.,0.])
        for target in (np.nextafter(.99,0),.99,np.nextafter(.99,1)):
            other=np.array([target*100,100*np.sqrt(1-target**2),0.])
            for scale in (.5,1.,1.5):
                rgb=np.empty((9,9,3),dtype=float);rgb[:]=other*scale;rgb[4,4]=first
                self.compare([4,4],[1,0],fill,rgb,region)

    def test_thin_empty_holey_and_image_isolation(self):
        first=np.zeros((17,19),dtype=bool);first[8,:]=True;second=np.zeros_like(first);second[2:15,:]=True
        rgb=np.full((17,19,3),[180,80,30],dtype=np.uint8)
        for region in (first,second,np.zeros_like(first),np.ones_like(first)):
            fill=region.copy();fill[8,9]=False
            before=[array.copy() for array in (fill,rgb,region)]
            for point in ([9,8],[9,7.5],[0,8],[18,8]):self.compare(point,[1,0],fill,rgb,region)
            for actual,saved in zip((fill,rgb,region),before):np.testing.assert_array_equal(actual,saved)

    def test_noncontiguous_and_nonboolean_mask_truth_values(self):
        region=np.ones((17,19),dtype=np.uint8)*2;fill=np.ones_like(region)*3;rgb=np.full((17,19,3),[180,80,30],dtype=np.uint8)
        region[5:7]=0;fill[8:10]=0
        for prepared_fill,prepared_rgb,prepared_region in ((fill,rgb,region),(fill[:,::-1],rgb[:,::-1],region[:,::-1]),(fill.astype(float),rgb,region.astype(float))):
            for point in ([9,8],[9,7.5],[0,8],[18,8]):self.compare(point,[1,0],prepared_fill,prepared_rgb,prepared_region)


def benchmark():
    random=np.random.default_rng(78);region=np.ones((96,128),dtype=bool);fill=region.copy();rgb=np.full((96,128,3),[180,80,30],dtype=np.uint8)
    thick_samples=list(zip(random.uniform([20,20],[108,76],(500,2)),random.normal(size=(500,2))))
    thin_region=np.zeros_like(region);thin_region[47:49]=True
    thin_samples=[([position,48.5],[1,0]) for position in random.uniform(20,108,500)]
    gradient=np.empty_like(rgb);gradient[:]=np.clip(np.arange(96)[:,None,None]*np.array([2.,.8,.3])[None,None,:],0,255)
    cases=[('thick_uniform',fill,rgb,region,thick_samples),('thin_two_pixels',thin_region,rgb,thin_region,thin_samples),('no_seed',np.zeros_like(fill),rgb,region,thick_samples),('same_hue_gradient',fill,gradient,region,thick_samples)]
    cases.extend(('layered_'+str(index),prepared_fill,prepared_rgb,prepared_region,samples) for index,(prepared_fill,prepared_rgb,prepared_region,samples) in enumerate(layered_cases(count=3,points=120)))
    for label,prepared_fill,prepared_rgb,prepared_region,samples in cases:
        records={'case':label};outputs={}
        for name,function in (('original',original_thickness),('batched',local_thickness)):
            measured=[]
            for repeat in range(3):
                started=time.perf_counter();values=[function(point,tangent,prepared_fill,prepared_rgb,prepared_region) for point,tangent in samples];measured.append(time.perf_counter()-started)
            outputs[name]=values;records[name]={'seconds_median':float(np.median(measured)),'calls':len(values)}
        if outputs['original']!=outputs['batched']:raise AssertionError(label+' benchmark differed from oracle')
        records['speedup']=records['original']['seconds_median']/records['batched']['seconds_median']
        print(records,flush=True)


if __name__=='__main__':
    if '--benchmark' in sys.argv:benchmark()
    else:unittest.main()
