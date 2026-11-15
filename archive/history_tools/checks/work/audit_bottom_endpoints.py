from pathlib import Path
import csv
import json
import numpy as np

root=Path(__file__).resolve().parents[1]
out=root/'outputs/agent_example'
meta=json.loads((out/'run_metadata.json').read_text(encoding='utf-8'))
tf=meta['calibration']['form_to_screenshot']
with (out/'bottom_continuous.csv').open(encoding='utf-8-sig',newline='') as stream:
    rows=[r for r in csv.DictReader(stream) if r['point_kind']!='constructed_connection']
xy=np.array([[float(r['pixel_x']),float(r['pixel_y'])] for r in rows])
paths=json.loads((root/'work/vector_paths.json').read_text(encoding='utf-8'))
# This figure's red fault object was independently matched to the user's
# circled point. Its geometry is used here to check candidate endpoints.
fault_paths=[p for p in paths if p['op'] in ('S','s','B','B*','b','b*')
             and p['stroke'][0]>.7 and p['stroke'][1]<.3 and p['stroke'][2]<.3]
edges=np.array([(a,b) for path in fault_paths for sub in path['subpaths']
               for a,b in zip(sub[:-1],sub[1:])],dtype=float)
a,b=edges[:,0],edges[:,1]; d=b-a; denom=np.sum(d*d,axis=1)
audit=[]
for source in meta['source_boundaries']:
    for endpoint,index in [('start',0),('end',-1)]:
        p=np.array(source['points_form'][index]); pixel=p*np.array([tf['sx'],tf['sy']])+[tf['tx'],tf['ty']]
        t=np.divide(np.sum((p-a)*d,axis=1),denom,out=np.zeros(len(denom)),where=denom>1e-20)
        q=a+np.clip(t,0,1)[:,None]*d
        fault_distance=np.linalg.norm((q-p)*[tf['sx'],tf['sy']],axis=1).min()
        residual=np.linalg.norm(xy-pixel,axis=1); nearest=int(np.argmin(residual)); r=rows[nearest]
        audit.append({'source_segment_id':source['source_segment_id'],'endpoint':endpoint,
                      'native_pixel_x':float(pixel[0]),'native_pixel_y':float(pixel[1]),
                      'distance_to_fault_px':float(fault_distance),
                      'fault_contact_within_1px':bool(fault_distance<=1),
                      'nearest_point_id':r['point_id'],'nearest_point_kind':r['point_kind'],
                      'export_residual_px':float(residual[nearest]),
                      'exact_endpoint_retained':bool(residual[nearest]<=1e-4),
                      'retained_within_1px':bool(residual[nearest]<=1)})
contacts=[r for r in audit if r['fault_contact_within_1px']]
summary={'identified_bottom_segments':len(meta['source_boundaries']),
         'endpoints_checked':len(audit),'contacts_with_fault_within_1px':len(contacts),
         'contacts_exactly_retained':sum(r['exact_endpoint_retained'] for r in contacts),
         'contacts_retained_within_1px':sum(r['retained_within_1px'] for r in contacts),
         'contact_nonexact_records':[r for r in contacts if not r['exact_endpoint_retained']],
         'limits':['本清单来自已识别的底界描边段，不包含尚未识别的图形对象或全部外轮廓交点。',
                   '1 像素是本次核对阈值，不代表地质深度精度；断层颜色仅用于本图独立核验。']}
(root/'outputs/底界端点完整性核对.json').write_text(json.dumps({'summary':summary,'endpoints':audit},ensure_ascii=False,indent=2),encoding='utf-8')
with (root/'outputs/底界端点完整性核对.csv').open('w',encoding='utf-8-sig',newline='') as stream:
    writer=csv.DictWriter(stream,fieldnames=list(audit[0]));writer.writeheader();writer.writerows(audit)
print(json.dumps(summary,ensure_ascii=False,indent=2))
