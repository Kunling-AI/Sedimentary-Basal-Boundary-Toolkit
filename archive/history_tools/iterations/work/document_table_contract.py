from pathlib import Path
import hashlib,json
root=Path(__file__).resolve().parents[1];out=root/'outputs'
text='''

## 2026-10-18 当前导出修正：按手动样表固定16列

已直接读取用户手动样表 Lang2026_Fig9_F2_T80_restored_basement_1.csv（138行）及《点坐标表填写要求.xlsx》。两份参考的16个字段及顺序相同：paper_id, figure_id, profile_id, point_id, source_type, source_stage, horizon_name, horizon_type, chainage_km, x_type, depth_km, longitude_deg_e, latitude_deg_n, depth_method, navigation_method, notes。

原标准CSV的表头已经符合该顺序，但完整结果同时暴露以node_id开头的内部点表，部分旧核对页还会兜底导出内部字段。现在普通下载和核对页均明确导出标准16列；底界点表旧链接也指向标准表。原内部数据保留为diagnostic_*.csv，在完整结果包的“核对记录”文件夹中；旧坐标文件名作为兼容副本亦为16列，在ZIP中不重复收录。

表格合集point_tables.zip仅含每个剖面一张标准CSV，没有内部表或其他文件。字段值、点ID、坐标、连线、阶段以及自动标定均保持本次取点结果；手动样表的138个点不替换自动取得的8,277个点，项目标识和地层解释不从格式样表无条件复制到其他图件。缺少尺度的面板按原填写要求将第9列改为x_normalized，其余15列及顺序不变；不以归一化数值冒充公里。

六面板已重新导出，按手动样表逐列比较并检查每行均为16格，图形数据哈希保持不变。手动样表原文件未修改。核对页导出与Python标准表逐行一致，下载兼容链接、连接记录分类和整包布局有不联网检查。此次因未取得本机网络和受保护目录写入权限，在线下载复测及已安装技能同步没有完成。页面版代码和交付技能包已更新，已安装目录仍为此前版本。

页面服务build更新为20261018-standard-table-v4，启动器会跳过旧服务占用的地址。使用交付的“打开底界提取页面.cmd”重新打开页面；当前自包含核对页及直接交付的标准CSV包无需重新取点。
'''
for p in [out/'sediment-bottom-agent/SKILL.md',out/'sediment-bottom-agent/references/processing.md',out/'智能体使用说明.md']:
    s=p.read_text(encoding='utf-8');assert '## 2026-10-18 当前导出修正：按手动样表固定16列' not in s
    s=s.replace('当前工作区已安装的 sediment-bottom-agent 已同步为 v3，并逐文件检查与交付版本一致。','本次页面版和交付技能已更新；已安装技能目录尚待同步权限。')
    p.write_text(s+text,encoding='utf-8')
print('Documented format correction and explicit installation/online verification limits.')
