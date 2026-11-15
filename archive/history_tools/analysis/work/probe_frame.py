exec((__import__('pathlib').Path(__file__).with_name('inspect_frame.py')).read_text(encoding='utf-8').split('right=[n')[0])
print('ROI',roi)
for s in sources:
    v=np.array(s['points_px']);a,b=v[0],v[-1]
    if max(v[:,0])<1380:continue
    delta=b-a;normal=np.array([-delta[1],delta[0]])/np.linalg.norm(delta)
    pts=a+(b-a)*np.linspace(.1,.9,9)[:,None]
    scores={}
    for d in [.35,.5,.75,1,1.5,2.5]:
        one=core.sample_region(region,pts+normal*d);two=core.sample_region(region,pts-normal*d)
        scores[d]=round(float((one!=two).mean()),3)
    print(s['id'],a.tolist(),b.tolist(),scores)
