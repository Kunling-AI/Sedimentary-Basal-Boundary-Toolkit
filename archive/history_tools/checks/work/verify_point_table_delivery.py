from pathlib import Path
import csv,json,zipfile,sys
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'outputs/sediment_bottom_app/engine'))
import point_table
out=root/'outputs';folder=out/'按要求导出点坐标'
source=out/'automatic_paper_example';batch=json.loads((source/'batch.json').read_text(encoding='utf-8'))
files=list(folder.glob('*.csv'));assert len(files)==6
expected=[]
for section in batch['sections']:
    g=json.loads((source/section['id']/'graph.json').read_text(encoding='utf-8'));s=g['point_table_spec'];name=s['filename']
    with (folder/name).open(encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f);rows=list(reader);assert reader.fieldnames==s['fields'] and len(reader.fieldnames)==16
    assert len(rows)==len(g['nodes'])
    assert [r['point_id'] for r in rows]==[f'p{i:04d}' for i in range(1,len(rows)+1)]
    assert {r['paper_id'] for r in rows}=={'Yu2026'} and {r['profile_id'] for r in rows}=={'profile01'}
    assert all(r['horizon_name']=='' and r['horizon_type']=='uncertain_boundary' for r in rows)
    assert all(r['longitude_deg_e']==r['latitude_deg_n']=='' for r in rows)
    original=point_table.rows_for(g,s)
    for actual,want in zip(rows,original):
        for k in s['fields']:
            v=want[k]
            assert actual[k]=='' if v is None else abs(float(actual[k])-v)<1e-10 if isinstance(v,(int,float)) else actual[k]==v,(name,k,actual[k],v)
    assert all(r['depth_km']=='' for r in rows) if not section['summary']['physical_calibrated'] else all(r['depth_km']!='' for r in rows)
    # Reuse the same rows for JS review/Python exporter parity checks.
    expected.append({'folder':str(source/section['id']),'rows':original,'filename':name})
(root/'work/review_expected_rows.json').write_text(json.dumps(expected,ensure_ascii=False),encoding='utf-8')
guide='''本文件夹含六个面板各一张 CSV，按用户要求的 16 列及六段文件名导出。
Fig.9a-f 为同一条剖面的不同阶段，剖面自编号统一为 profile01。未按内部连接分支拆表。
数据为自动候选，仍需结合原图核对。Fig.9a、9d 深度未标定，深度及方法留空；其横向比例尺仍有依据。
原文界面名称/基底属性未核实，因此 horizon_name 留空，horizon_type 暂为 uncertain_boundary。
无可靠导航，各点经纬度留空。原因和原始像素、内部节点标识均在 notes。
同名 Fig.9e CSV 在“整图自动示例”和“已完成示例”分别代表栅格自动结果和原始矢量适配结果，精度不同；请保存在各自文件夹，勿合并覆盖。
'''
(folder/'填写说明.txt').write_text(guide,encoding='utf-8-sig')
target=out/'各剖面点坐标表.zip'
with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as z:
    for p in folder.iterdir():
        if p.is_file():z.write(p,p.name)
with zipfile.ZipFile(target) as z:assert z.testzip() is None
report={'csv_count':len(files),'total_rows':sum(len(t['rows']) for t in expected),'fields_per_file':16,
        'same_physical_profile_id':'profile01','depth_available_panels':['Fig9f','Fig9e','Fig9c','Fig9b'],
        'depth_missing_panels':['Fig9d','Fig9a'],'geographic_coordinates':'blank; no reliable navigation',
        'content_verified_against_graph':True,'output':str(target)}
(out/'点坐标表导出验证.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(report,ensure_ascii=False))
