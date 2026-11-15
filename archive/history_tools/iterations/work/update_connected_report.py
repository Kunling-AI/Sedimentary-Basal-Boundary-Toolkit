from pathlib import Path

p=Path('outputs/README_提取逻辑.md')
t=p.read_text(encoding='utf-8')
t=t.replace('# Fig. 9e 沉积底界提取说明','# Fig. 9e 连续沉积底界提取说明')
t=t.replace('已按用户确认的目标，提取 **灰色宝石组（E₂b）与下方白色区域的交界**。',
            '已按用户确认的目标，提取 **灰色宝石组（E₂b）与下方白色区域的交界**，并按最新要求，通过断层两侧端点的连接形成 **一条连续底界折线 C01**。')
t=t.replace('| 连续曲线段数 | 23 段，编号 S01–S23 |',
            '| 最终底界 | 一条连续折线 C01；23 段来源曲线通过 22 处断层连接 |')
t=t.replace('| 按曲率自适应展开的矢量曲线采样点 | 291 个 |',
            '| 自适应曲线点与断层连接点 | 375 个（291 个来源曲线点 + 84 个连接插值点） |')
t=t.replace('| 每 100 m 重采样并保留各段端点 | 1,086 个 |',
            '| 连续底界采样点 | 1,170 个（原 1,086 个来源曲线采样点 + 84 个连接插值点） |')
t=t.replace('| 最深的已绘点 | S15 起点，横向距离约 72.13277 km，深度约 11.04634 km |',
            '| 最深的已绘点 | 来源 S15 起点，横向距离约 72.13277 km，深度约 11.04634 km |')
t=t.replace('图中的断层错断已保留。部分曲线段的横向范围存在重叠，不能将全部点按距离合并为一个单值函数。',
            '图中的断层错断已保留，并将相邻来源曲线的端点直接相连。连接处可接近竖直，也可能略向左倾；因此必须按全局 point_id 连线，不能重新按横向距离排序，也不能将全部点强制合并为一个单值深度函数。')
start=t.index('### 5. 分段与重采样')
end=t.index('### 6. 从导出表重新生成叠加图')
t=t[:start]+'''### 5. 通过断层连接为连续底界

先保留 23 条来源底界曲线的原始几何，并按从左到右的构造顺序记录为 S01–S23。对于相邻的来源曲线，取前一条曲线的末端 A 和后一条曲线的起端 B，直接连接 A–B，形成 22 条连接边 F01–F22。

```text
最终连续折线 C01：
S01 的底界点 → F01 连接点 → S02 的底界点 → … → F22 连接点 → S23 的底界点
```

连接保留端点的真实位置和深度落差，不将错断平滑成缓坡，也不移除原来的来源曲线点。连接边采用直线；它是用户要求的底界连接规则，不是从原 PDF 新识别出的黑色层界。连接边内部插值点标记为 `fault_connector_interpolation`。

来源曲线保持每 0.1 km 横向采样，并保留原端点。连接边则在物理距离—深度平面中按不超过 0.1 km 的线段长度采样，以支持近竖直或略向左倾的连接。这样新增 84 个内部连接点，总计 1,170 个点。

最终主表中的 `segment_id` 全部为 C01，`point_id` 是全局连续点序。`source_segment_id` 保存来源 S01–S23，仅作溯源。`incoming_edge_kind` 标明从前一个点到本点的边：`original_boundary` 为原图层界，`fault_connection` 为新增连接，第一点为 `start`。连接的两端点也保留在主表中。

逐点按 point_id 连线即可生成一条完整底界，无需按来源编号再次分组。`fig9e_fault_connections.csv` 另列出 22 处连接的起终点、深度落差及连接方法。

''' + t[end:]
t=t.replace('再按 `segment_id` 连线。', '再按连续折线 C01 的全局 `point_id` 连线，包含所有断层连接边。')
t=t.replace('程序在原截图上另外检查了 334 个位置与可见黑色层界墨迹的邻近距离；',
            '程序仅对 23 段原图来源曲线检查了 334 个位置与可见黑色层界墨迹的邻近距离；新增连接边没有纳入这一原图黑线配准统计。')
t=t.replace('：日常分析使用的 1,086 个点。', '：日常分析使用的一条连续底界，共 1,170 个有序点。')
t=t.replace('：自适应展开矢量曲线所得的 291 个点。该表不是逐像素扫描结果，近直线区段需要的展开点更少。',
            '：291 个自适应矢量曲线点与 84 个连接插值点，合计 375 个点。该表不是逐像素扫描结果。')
t=t.replace('：23 段的原始 Bézier 控制点、展开点与来源对象编号。',
            '：23 段来源曲线的原始 Bézier 控制点、展开点与来源对象编号，以及连续折线的 22 条连接定义。')
t=t.replace('- `fig9e_metadata.json`：',
            '- `fig9e_fault_connections.csv`：22 条断层连接的端点及方法。\n- `fig9e_bottom_source_segments_100m.csv`、`fig9e_bottom_source_segments_dense.csv`：连接前的来源数据，供溯源；最终连线使用主表。\n- `fig9e_metadata.json`：')
t=t.replace('| segment_id / point_id | 曲线段号 / 段内点序 |',
            '| segment_id / point_id | 最终连续底界 C01 / 全局点序 |\n| source_segment_id | 原图来源曲线 S01–S23，仅供溯源 |\n| connector_id / incoming_edge_kind | 连接编号 / 从前一点到本点的边类型 |')
t=t.replace('| sample_kind | 自适应曲线采样、段端点或段内规则重采样 |',
            '| sample_kind | 来源曲线采样、来源端点、来源曲线规则重采样或断层连接插值 |')
t=t.replace('拖动时应保留段内点的横向顺序，避免自交。',
            '拖动时应保留底界的构造路径和全局点序，避免自交。不要用按横向距离重新排序的方法修改断层连接。')
t=t.replace('保留本例“优先读取矢量路径、检查边界两侧语义、分段标定、从导出表反算核对”的逻辑。',
            '保留本例“优先读取矢量路径、检查边界两侧语义、坐标标定、连接断层两侧端点、从导出表反算核对”的逻辑。')
t=t.replace('输出逐点坐标、原始曲线控制点、分段连线叠加图、标定参数和来源证据。',
            '输出一条连续底界的逐点坐标、原始曲线控制点、连续连线叠加图、标定参数和来源证据。\n连接点必须标记，主表按全局点序输出。')
p.write_text(t,encoding='utf-8')

page=Path('outputs/fig9e_bottom_review.html').read_text(encoding='utf-8')
Path('work/review_check.js').write_text(page.split('<script>')[1].split('</script>')[0],encoding='utf-8')
test=Path('work/test_review_logic.cjs')
t=test.read_text(encoding='utf-8')
t=t.replace('segments.length,23','segments.length,1').replace('0),1086','0),1170')
t=t.replace('23 segments; 1086 points','one connected polyline; 1170 points')
t=t.replace("startsWith('\\ufeffsegment_id')", "startsWith('\\ufeffpolyline_id')")
t=t.replace('.length,1087','.length,1171').replace('1086 exported','1170 exported')
test.write_text(t,encoding='utf-8')
