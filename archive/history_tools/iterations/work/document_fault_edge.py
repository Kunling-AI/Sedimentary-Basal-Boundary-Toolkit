from pathlib import Path
root=Path(__file__).resolve().parents[1];out=root/'outputs'
note='''
## 2026-10-18：断层交点与边缘优化

自动识别版本记录为 automatic_preparation.revision = 20261018-fault-edge。先识别较宽的沉积区，再在窄范围内根据原图可见填充与背景标签的位置细化墨线两侧，减少去细线造成的交点偏移。填充颜色从本图内部学习，未规定灰色沉积或红色断层。同色线条与填充混淆时保留保守结果并提示核对，不保证所有尖角都能精确识别。

自动模式只排除原图支持的真实边框墨迹，不再把左右整列保护带一律删掉。因此边框旁仍可见的底界可保留；被边框完全盖住的部分不外推，边框交会附近标记待确认。frame_guard_mask.png 在自动模式表示实际排除的墨迹，auto_frame_exclusion_mask.png 保存同一准备依据；手动掩膜和本例原始矢量适配器仍沿用各自的保护带规则。

你最近上传的 3053×2494 整图已重新处理，共六个面板、8,410 个有效候选点，7 条连接仍需确认。自动示例已切换为这次修正版；原始用户任务结果保留。点击“查看整图自动示例”可以核对。其他已处理结果需要重新运行才能使用新算法，刷新网页即可继续，无须新增参数。后端执行每个任务时会重新加载引擎文件，因此兼容的 v3 服务无需重启。

同图 Fig.9e 与按面板边框对齐的原 PDF 参考点比较：46 个参考端点到候选点的距离中位数由约 2.77 像素降至 1.34 像素；95% 分位由约 4.09 降至 2.63 像素。这是本图的像素对比，不是所有论文的精度保证，也不是地质深度误差。六个面板叠加图及放大对比已查看，自动候选和红色位置仍需用户确认。
'''
for p in [out/'智能体使用说明.md',out/'sediment_bottom_app/使用说明.md']:
    p.write_text(p.read_text(encoding='utf-8')+note,encoding='utf-8')
p=out/'sediment-bottom-agent/SKILL.md';s=p.read_text(encoding='utf-8')
s=s.replace('- 图框两侧各 3 像素范围不使用栅格补取，避免将边框遮挡处补成底界；不确定处不外推。',
'''- 本例原始矢量适配器及用户准备的 raster-mask 仍在图框两侧各 3 像素范围禁用栅格补取。自动 auto-raster/auto-paper 使用下述墨迹排除改进，不再整列禁取；遮挡处不外推。''')
s+='''
## 2026-10-18 自动断层/边缘细化

自动准备记录 revision=20261018-fault-edge。宽沉积区只用于定位种子，随后在限定窄带中，从原图学习可见填充及背景标签，根据到两类标签的局部距离细化墨线处的区域分界。此为栅格区域估计，所有点仍标 automatic_estimate；不把它称为原始矢量端点或地质解释。没有使用固定沉积色或断层色。

自动模式 frame_strokes 仅屏蔽邻近声明图框且具有长直墨迹证据的像素，auto_frame_exclusion_mask 经 prepare_generic 使用；不能再对自动目标强行套用整列 frame_guard_mask 删除。frame_guard_mask.png 在自动模式记录实际墨迹范围，手工掩膜及原始矢量适配器保持保护带规则。完全被遮挡的交点不能补造；贴框可见端点标记待核对。

保留每道全部有效交点、最近关系及原分界验证规则，不改为最大 y，不因连线失败丢点，不用直线插值掩盖缺口。学习到的填充颜色若也匹配远处细线颜色，属于歧义，不自动扩展对应区域。近黑色图框检测依赖原图长直墨迹支持，特殊图框及复杂纹理仍需核对。

最近的整图示例为经 PDF DOI/标题/作者及图像核对的 Yu2026 Fig.9 六面板另一份输入，元数据可沿用同一物理剖面 profile01。新的文件指纹只用于表格身份识别；yu-fig9e 原始矢量适配器仍严格限定原始 PDF/截图指纹，不能用新文件绕过适配器校验。六面板的修正版比较及限制见交付的断层与边缘修正验证.json；46/46 原生端点精确保留仍只属于原始适配器。
'''
p.write_text(s,encoding='utf-8')
p=out/'sediment-bottom-agent/references/processing.md'
p.write_text(p.read_text(encoding='utf-8')+'''
## 自动边缘与断层细化依据

auto_prepare 自动生成 auto_frame_exclusion_mask.png（真实边框墨迹）及 auto_uncertain_mask.png。引擎接收内部 auto_frame_exclusion_mask 配置时仅屏蔽该图的白色像素；没有此配置的手动 raster-mask 保持声明的 frame_px/frame_margin_px 保护带，不将手工图自动当作已经审查的区域。自动报告 corner_refinement 包含学习到的颜色、歧义、细化像素数和最大局部搜索带；revision 应为 20261018-fault-edge。边缘恢复只限可见图像证据，不重建被图框覆盖的坐标。此内部配置由程序生成，不要求用户额外上传。
''',encoding='utf-8')
