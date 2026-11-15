from pathlib import Path

p = Path('outputs/extract_fig9e.py')
t = p.read_text(encoding='utf-8')
t = t.replace(
    "let rows=['segment_id,point_id,pixel_x,pixel_y,distance_km,depth_km,depth_m,manual_modified']",
    "let rows=['polyline_id,point_id,pixel_x,pixel_y,distance_km,depth_km,depth_m,source_segment_id,connector_id,incoming_edge_kind,manual_modified']"
)
t = t.replace(
    '(c.z*1000).toFixed(3),Math.hypot',
    "(c.z*1000).toFixed(3),(s.sources||[])[i]||'',(s.connectors||[])[i]||'',(s.edgeKinds||[])[i]||'',Math.hypot"
)
p.write_text(t,encoding='utf-8')
