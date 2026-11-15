from pathlib import Path
import json
import numpy as np

root=Path(__file__).resolve().parents[1]
match=json.loads((root/'work/circled_point_match.json').read_text(encoding='utf-8'))[0]
nearby=json.loads((root/'work/corner_nearby_vectors.json').read_text(encoding='utf-8'))
fault=next(item for item in nearby if item['path']==387 and item['sub']==46)
meta=json.loads((root/'outputs/agent_example/run_metadata.json').read_text(encoding='utf-8'))
tf=meta['calibration']['form_to_screenshot']
p=np.asarray(match['source_endpoint'][-2:]); q=np.asarray(fault['closest'])
distance=float(np.linalg.norm((p-q)*[tf['sx'],tf['sy']]))
row=match['nearest_rows'][0]
assert row['point_id']=='684' and row['point_kind']=='endpoint_ray_first_intersection'
assert abs(float(row['form_x'])-p[0])<1e-8 and abs(float(row['form_y'])-p[1])<1e-8
assert distance<.01
report={'checked_feature':'用户红圈中的断层—底界转折交点',
        'source':'Yu 2026 Fig.9e 原论文矢量路径与原截图',
        'record':row,'native_basal_endpoint':{'path_id':231,'subpath_id':13,'form_xy':p.tolist()},
        'nearby_fault':fault,'distance_to_parsed_fault_centerline_pixels':distance,
        'check':'已保存原底界端点；在当前解析几何中与断层线的位置一致。',
        'limits':['残差属于当前 PDF 曲线展开和截图坐标变换的内部几何核对，不是地质深度精度。',
                  '本次只针对该点做独立断层匹配；当前程序未对全部交点执行同样的核验。']}
(root/'outputs/交点684核对记录.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'point_id':row['point_id'],'pixel_x':row['pixel_x'],'pixel_y':row['pixel_y'],
                  'distance_km':row['distance_km'],'depth_km':row['depth_km'],
                  'kind':row['point_kind'],'fault_residual_px':distance},ensure_ascii=False))
