from pathlib import Path
import json

root=Path(__file__).resolve().parents[1]; out=root/'outputs/bottom_up'
m=json.loads((out/'metadata.json').read_text(encoding='utf-8'))
report=f'''# 逐道首交点与右端外缘：修正版

当前目标是整幅已绘地层区域的最下方包络。沿每一道竖直扫描线从下向上走，取第一个有效地层边界交点；图像 y 向下增大，因此选择有效交点中的最大 y。

## 右端为什么曾经漏画

前一版仍使用较陡描边过滤条件，右侧断层被整个排除，底界停在灰色宝石组的末端。该断层同时构成地层与白色区域的外轮廓，按照最新首交点规则，应保留其与地层重合的部分。

现在采用地层多边形的外轮廓兜底：断层穿过地层内部的描边、伸入白色空区的尾端不参与扫描；断层与地层外边界重合的部分保留。右端补入的是地层外缘，不能把这整段都称为宝石组的地层底界。

## 实际数据处理

1. 读取 Fig.9e 的 PDF 矢量图，并展开曲线，保留绘图对象来源。
2. 按剖面范围、面积和几何形状选择 49 个地层多边形，将其视为同一地层占用区域，不读取填充 RGB 来区分地层。
3. 保留已识别的 23 段下侧描边作为曲线中心的参考；同时保留地层多边形闭合轮廓，允许其下侧外缘为陡线。
4. 每道先求所有多边形轮廓的最深交点。若下侧描边与该交点相差不超过 0.25 个 PDF Form 单位，使用对应描边中心；否则采用轮廓交点。这是图形配准容差，不是地质准确度。
5. 每隔 1 px 扫描，另在来源端点增加扫描线。没有有效交点时记录为空，不按颜色填补；本例修正后全部 1,297 道都有交点。
6. 按点序连接成一条 C01，来源切换位置的连接边及内部插值点另作标记。
7. 从导出的距离—深度坐标反算像素，生成叠加图并核对右端、断层和最深位置。

## 当前结果

- 常规扫描道数：{m['regular_trace_count']:,}，均有首交点。
- 含额外端点扫描的识别点：{m['observed_point_count_including_endpoint_rays']:,}。
- 其中使用多边形外轮廓兜底的首交点：{m['outer_outline_first_hit_count']:,}。
- 来源切换拼接记录：{m['constructed_connection_count']}。这不是断层数量；描边和填充轮廓之间切换也产生拼接记录。
- 内部连接插值点：{m['constructed_point_count']}。
- 最终连续折线：{m['continuous_point_count']:,} 点。
- 横向距离范围：{m['distance_range_km'][0]:.5f}–{m['distance_range_km'][1]:.5f} km。
- 深度范围：{m['depth_range_km'][0]:.5f}–{m['depth_range_km'][1]:.5f} km，向下为正。

## 标定与解释

原截图为 1443×813 px，左上角为像素原点。当前换算为：

```text
distance_km ≈ (pixel_x - 100.5) × 0.0857759600
depth_km    ≈ (pixel_y - 65.0)  × 0.0171551108
```

横向零点为左框，深度零点为图中 Depth=0。换图或裁切缩放后必须重新标定。每 1 px 的采样线不代表原始地震道；采样间距、小数位数、描边中心容差不等于实际地质精度。

同一道的多个交点只取最深一个，因此该方法不能完整保留折返或重叠的较浅分支。起点经纬度仍无可靠依据，留空。恢复剖面距离也不能直接当作现代地理里程。

## 文件与字段

- `first_intersection_columns.csv`：逐道首交点和状态。
- `bottom_continuous.csv`：最终一条连续 C01，按 point_id 连线。
- `connections.csv`：来源切换拼接记录，不能直接当断层清单。
- `bottom_overlay.png`、`bottom_depth.svg`、`bottom_review.html`：叠加图、深度图与离线核对页面。
- `metadata.json`：来源、标定、参数及两类候选边界。
- `prepared_boundary_mask.png`：当前下侧首交点包络的绘图预览。

`point_kind=layer_outer_outline_first_intersection` 表示从地层多边形轮廓读取，来源编号以 L 开头；S 开头表示原下侧描边。`constructed_connection` 表示拼接插值点或入边，不混称为原图识别点。填充轮廓点的 geometry_support 留空，不伪造概率。

核对页拖动只改变当前页面；下载修正 CSV 才保存。坐标逻辑通过多交点选择、掩膜排除、空列、颜色替换、右端外缘和逐点导出验证；PNG 已目视核对。浏览器交互只做逻辑模拟和语法检查，未完成真实浏览器交互截图验证。

## 重跑

使用上一级 `extract_bottom_up.py`，其旁边需有 `extract_fig9e.py`：

```text
python extract_bottom_up.py --pdf 论文.pdf --image 原始截图.jpg --out results --step-px 1
```

当前 PDF 图号、Form 和配准是针对本例的配置。换论文请使用已经封装的 sediment-bottom-agent 技能重新准备候选边界和 job 参数。
'''
(out/'README_逐道扫描逻辑.md').write_text(report,encoding='utf-8')
