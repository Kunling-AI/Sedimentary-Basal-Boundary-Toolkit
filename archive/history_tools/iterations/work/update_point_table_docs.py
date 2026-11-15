from pathlib import Path
root=Path(__file__).resolve().parents[1];out=root/'outputs'
guide='''
## 每条剖面的标准点坐标表（2026-10-17 更新）

按用户提供的《点坐标表填写要求.xlsx》导出 16 列，每个面板/阶段的全部有效点集中在一个 CSV，不按连接分支拆表。文件采用 UTF-8 BOM，可直接用 Excel 打开。

命名为 `<文献编号>_<图号或面板号>_<剖面编号>_<阶段>_<界面类型>_<坐标类型>.csv`。本例为 `Yu2026_Fig9e_profile01_end_Liulang_Fm_uncertain_boundary_chainage_km.csv`。原文第一作者为 Lang Yu，文献编号按姓使用 Yu2026；Fig.9a–f 为同一物理剖面的六个阶段，统一自编号 profile01，面板号和阶段分别记录。

固定列为 paper_id、figure_id、profile_id、point_id、source_type、source_stage、horizon_name、horizon_type、chainage_km、x_type、depth_km、longitude_deg_e、latitude_deg_n、depth_method、navigation_method、notes。每张表的 point_id 从 p0001 连续编号；内部 node_id、连接分支和原始像素坐标保存在 notes 中，整行一起排序，不独立排序横纵坐标。

有可靠横向比例尺时用 chainage_km，以该面板左框为零点。没有横向尺度时使用左框 0、右框 1 的 x_normalized，并把数值列名、x_type 和文件名末段一起改为 x_normalized。横向尺度和深度标定分别判断；本例六个面板都有可用横向尺度，但 Fig.9a、9d 的自动深度刻度尚不足，depth_km 和 depth_method 留空。内部像素数据仍保留在完整结果中。

未知界面名称不填写 Tg/T80；最下方图示外分界尚不能确定地质基底属性，horizon_name 留空、horizon_type 暂用 uncertain_boundary，原因写入 notes。经纬度没有可靠导航依据时两列同时留空、navigation_method 为 not_georeferenced。其他论文尚未确定的文献/图号用 paper_uncertain/figure_uncertain，阶段不清用 stage_uncertain，不套用本例名称或标定。

完成后点击“下载各剖面点坐标表”，获得每个面板一张 CSV 的合集；也可以切换剖面后点击“本剖面点坐标表 CSV”。在核对页拖动修正后，必须点击“导出本剖面点坐标表 CSV”保存当前点位，使用同样的字段和命名。网页中的修正不会自动覆盖服务器上的初始 CSV；下载时选择替换旧文件即可。全部结果 ZIP 仍包含几何核对记录。
'''
for p in [out/'智能体使用说明.md',out/'sediment_bottom_app/使用说明.md']:
    s=p.read_text(encoding='utf-8')
    s=s.replace('不充分时留空物理坐标，只输出像素，不要求你先补参数。','不充分时缺少依据的物理坐标留空；标准表无横向比例尺时使用 x_normalized，内部保留像素，不要求你先补参数。')
    s=s.replace('4 条通过自动标定，2 条保留像素坐标。','4 条通过完整自动标定；另 2 条深度留空，6 条的横向距离均可单独按比例尺导出。')
    p.write_text(s+guide,encoding='utf-8')
p=out/'sediment-bottom-agent/SKILL.md';s=p.read_text(encoding='utf-8')
s=s.replace('不充分时物理坐标留空，不强迫用户先填数据。','不充分时缺少依据的物理坐标留空，不强迫用户先填数据。标准表独立判定横向尺度：无公里比例尺时导出 x_normalized；深度无依据仍留空。')
s+='''
## 标准点坐标表（用户已授权默认导出）

每个面板、阶段及目标界面生成一个标准 CSV，多个连接分支的全部有效点均放入此表，不能因分支或断层拆表或丢点。`point_table.py` 统一生成 16 列与文件名；核对页导出同步使用 graph.point_table_spec，拖动后重新计算坐标，整行排序并连续编号 p0001。内部 node_id 在 notes 保留。

文件名严格为 `<paper_id>_<figure_id>_<profile_id>_<source_stage>_<horizon_type>_<x_type>.csv`。批量提供 point_tables.zip；运行记录提供 point_table_export.json 和 point_tables_manifest.json。按论文证据补充 job.export_metadata，不要求用户手工填写已经能读出的信息；证据不足时使用明确的不确定编号/阶段，说明缺失，不能复用上篇论文的编号。本例只有核对过的 PDF 和图像指纹才自动填写 Yu2026、Fig9a–f、同一物理剖面 profile01 及对应阶段。其他图不能靠固定面板序号套用本例阶段。

字段依次为 paper_id, figure_id, profile_id, point_id, source_type, source_stage, horizon_name, horizon_type, chainage_km, x_type, depth_km, longitude_deg_e, latitude_deg_n, depth_method, navigation_method, notes。坐标类型缺少尺度时同步将 chainage_km 列改名 x_normalized。横向从本面板左框起算，不从最左有效点重新归零；不同阶段同一物理剖面沿用 profile_id。Before/After/End 阶段分别保存，present/Now/Modern 归为 present。

只有原文证据支持才填 horizon_name 及已确认的基底分类；最低外轮廓不自动等于地质基底。horizon_type 限定 modern_basement/restored_basement/stratigraphic_boundary/reference_boundary/uncertain_boundary。本例暂为 uncertain_boundary，horizon_name 留空。无深度尺度/无时深转换依据时 depth_km 及 depth_method 留空，不以像素或 TWT 冒充 km。横向尺度与深度依据分别判断。

经纬度需要可靠导航与配准依据，只保留同时存在的经纬度对；无依据均留空并标 not_georeferenced。其他允许方法为 raw_navigation/shotpoint_navigation/cdp_navigation/published_line_map_georeferenced/start_end_geodesic。拖动过的点原有经纬度失效，重新配准后才可输出。标定、原始像素、分支及未确认位置写入 notes。
'''
p.write_text(s,encoding='utf-8')
p=out/'sediment-bottom-agent/references/processing.md'
s=p.read_text(encoding='utf-8')+'''
## 标准 CSV 标识与依据

自动识别后的标准 CSV 由 point_table.py 输出。智能体阅读论文后可在 job 中写入 `export_metadata`，例如：

```json
{"export_metadata":{"paper_id":"Yu2026","figure_id":"Fig9e","profile_id":"profile01","source_type":"restored_section","source_stage":"end_Liulang_Fm","horizon_name":"","horizon_type":"uncertain_boundary","profile_note":"本次自编号，同一平衡剖面的各阶段沿用此编号","horizon_note":"图示外分界名称及基底属性尚未核实"}}
```

此示例仅适用于已核实的本论文图像。未知论文编号/图号/阶段保持不确定值并补写原因。source_type 记录原始来源；坐标换算后不能把时间剖面改称深度剖面。TWT 转换必须同时给 depth_method=TWT_converted 和 velocity_evidence，且图中坐标已经正确映射到 km；本模块不自行推测速度。可靠导航可提供 navigation_method/navigation_evidence 以及每个节点的成对 longitude_deg_e/latitude_deg_n；只给剖面起点不足以为所有点编造经纬度。核对页修正后的标准 CSV 使用同名下载，服务器初始文件不自动覆盖。
'''
p.write_text(s,encoding='utf-8')
