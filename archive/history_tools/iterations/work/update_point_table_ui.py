from pathlib import Path
p=Path('outputs/sediment_bottom_app/index.html')
s=p.read_text(encoding='utf-8')
s=s.replace("['validation','frame_px','frame_margin_px','automatic','coordinate_units']", "['validation','frame_px','frame_margin_px','automatic','coordinate_units','export_metadata']")
s=s.replace("return {image_provenance:imageProvenance}","return {...extraSettings,image_provenance:imageProvenance}")
s=s.replace("['bottom_points.csv','全部有效点 CSV']", "[summary.point_table?.filename||'bottom_points.csv',summary.point_table?'本剖面点坐标表 CSV':'全部有效点 CSV']")
s=s.replace("summary.physical_calibrated===false?' 未标定：仅像素坐标。':''", "summary.physical_calibrated===false?' 深度未标定；坐标表只导出有依据的尺度。':''")
s=s.replace("' · 像素坐标'", "' · 深度未标定'")
old="panel.appendChild(link);const first=job.sections.find"
new="panel.appendChild(link);const tables=document.createElement('a');tables.textContent='下载各剖面点坐标表';tables.href='/results/'+job.id+'/point_tables.zip?download=1';panel.appendChild(tables);const first=job.sections.find"
assert old in s;s=s.replace(old,new)
p.write_text(s,encoding='utf-8')
