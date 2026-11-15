from pathlib import Path
root=Path(__file__).resolve().parents[1];out=root/'outputs'
text='''

## 2026-10-18 当前更新：线条中心与断层延伸约束

自动准备版本为 `20261018-centered-junctions`。`centerline_geometry.py` 从原图学习的沉积/背景标签距离的零交叉提取亚像素线条中心；用格网边共享关系追踪轮廓，避免二值填充像素中心带来的偏移。它是栅格估计，不是原始 PDF 矢量坐标。只保留沉积区与底部连通背景的交界，不按每道最大 y 取点。没有增加必填输入。

对有外伸细线干扰证据的局部陡段，分别拟合两侧正常底界的短片段，并延伸到断层局部中心线。上下错开的两个交点分别定位，不取它们的平均值；正、逆断层使用相同的局部几何规则。两个交点均有依据、每个偏移不超过4个原图像素、局部曲线残差合格、候选段分界检查逐样本全部通过，才对这段断层施加端点范围约束。同时替换有限的圆角邻域，避免留下回头的小钩。此处延伸仅在可见轮廓附近用于拟合，不向被图框遮住的区域补造交点。

正常线段太短或弯曲、拟合近乎平行、超过偏移限制或与区域分界不一致时，不强行采用延伸位置，保留观测候选并标注原因。`fault_junction_audit.json` 及 graph.automatic_preparation.fault_junctions 保存拟合与采纳记录。自动端点标记 estimated_centerline_endpoint，不能称为原生端点。每道全部有效交点和未配对点仍保留；原始 yu-fig9e 适配器的46个端点未移动。

红圈表示需要核对，不等于该点一定错误。原因包括外伸细线干扰、图框遮挡、延伸依据不足、延伸结果与区域不符、连接未通过检查。每个点的 review_reasons 保存具体代码，核对页鼠标移近点显示中文原因，标准CSV的 notes 同步导出。连接人工确认后只消除对应连接提示，不替代区域识别的核对；拖动后相关连接重新待确认。

当前六面板示例为8,291个有效候选点，59处断层通过局部约束，2条连接仍待确认；所有面板没有无法解释的漏采扫描道。点数与此前二值掩膜不同是因为重新提取了亚像素候选轮廓，并非从旧点表按最大值删除。Fig.9e的46个参考端点到候选点的距离中位数从1.34降至1.11像素，95%分位从2.63降至2.02像素。这只是本面板对齐后的像素比较，不代表地质或绝对坐标精度。六面板叠加及四处放大图已查看，模拟正/逆断层、线条中心、约束范围、依据不足保留、边缘保留和导出一致性均有检查。

打开 http://127.0.0.1:8878/results/auto-example/batch_review.html 后刷新可查看本次六张结果；点进各面板的交互核对页查看点位及原因。已有其他任务不会因刷新而重新计算，需要重新提交才应用新规则。兼容的 v3 本地服务逐任务加载引擎，无须新增参数或重启。
'''
for p in [out/'sediment-bottom-agent/SKILL.md',out/'sediment-bottom-agent/references/processing.md',out/'智能体使用说明.md']:
    s=p.read_text(encoding='utf-8');assert '## 2026-10-18 当前更新：线条中心与断层延伸约束' not in s
    p.write_text(s+text,encoding='utf-8')
print('Documented current extraction, uncertainty reasons, results and limits.')
