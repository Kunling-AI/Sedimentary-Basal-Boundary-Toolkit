from pathlib import Path
root=Path(__file__).resolve().parents[1];out=root/'outputs'
text='''

## 2026-10-18 当前版本：统一清理小回折

用户明确要求去除截图所示的小拐弯，自动模式默认增加此处理，revision=`20261018-micro-bends`，无需增加输入参数。原始 yu-fig9e 矢量适配器和手动掩膜模式不改变。

1. 先准备线条中心及断层两侧交点，再扫描全部候选线。在有细线或图框干扰依据的邻域，使用到有限线段的最大偏离量清理小抖动，容差1.5个原图像素；有限线段距离可发现退到端点外的小回头，不使用每道最大 y。没有干扰依据的局部细节保留。
2. 两条较长线段之间夹着不超过5像素的短台阶时，用两条长线的交点替代台阶的两个角；每个角调整不超过4像素。近乎平行的两条长线不按此规则合并，避免抹掉真正的断层错位。较大的弯曲及已有约束交点保留。
3. 对只有一侧可见、靠近图框的末端，用前方4–18像素的稳定线段确定方向，将末端短段投影收齐，最大移动4像素；不增加沿线可见范围，不穿越图框墨迹。投影后横向范围可能缩短几像素，相关无点扫描道明确记录 adjusted_visible_tip_trace_count 和 excluded_adjusted_visible_tip，不把它们伪装成已取到的点，也不靠描框补线。
4. 清理后的明显转折点写入 mandatory_points_px，单独采样为 estimated_centerline_corner，避免按整数道重采样时又把交点切成一条小斜边。所有有效交点仍通过区域两侧及边界邻域检查，未确认连接保留红色提示。

清理前几何保存 auto_centerline_before_cleanup.json，逐项改动保存 micro_bend_cleanup_audit.json，完整结果ZIP包含两者。最终CSV基于清理后的候选重新取点，notes写明清理记录所在文件；旧结果和旧点表保留。此项是受限的几何简化，不是精度提升承诺，也不是把所有自然弯曲拉直。

本次六个面板共扫描124条候选线，清理234处小幅弧段、5处短台阶，并对10个可见末端收齐；输出8,277个有效候选点、9条待确认连接。20个扫描道因末端收齐后不再有候选而单独记录；没有未解释的漏采道。所有此前通过约束的断层交点坐标仍保留。六图叠加、四处标准放大图和两类用户截图位置的前后对比已查看。正/逆断层错位保留、末端收齐、图框不跨越、不同填色及核对页导出均有检查。

Fig.9e对齐原PDF参考后，全体点距离中位数约从0.36变为0.47像素，参考端点距离中位数约从1.11变为1.16像素；说明简化与原生几何精度是不同指标，不能把视觉更顺直说成坐标更精确。当前仍为需核对的自动候选。

刷新 http://127.0.0.1:8878/results/auto-example/batch_review.html?revision=20261018-micro-bends 查看本次六面板。其他旧任务需重新运行，刷新不会改写已有点表。
'''
for p in [out/'sediment-bottom-agent/SKILL.md',out/'sediment-bottom-agent/references/processing.md',out/'智能体使用说明.md']:
    s=p.read_text(encoding='utf-8');assert '## 2026-10-18 当前版本：统一清理小回折' not in s;p.write_text(s+text,encoding='utf-8')
print('Documented micro-bend cleanup, precise limits, raw audit and current results.')
