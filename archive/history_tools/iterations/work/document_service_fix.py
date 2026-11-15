from pathlib import Path
root=Path(__file__).resolve().parents[1]
note='''
## 打开页面后提示“请选择有效的处理模式”

本次已确认 127.0.0.1:8877 上仍有旧 v2 服务运行，旧进程会读到新版 HTML，却不支持 auto-paper/auto-raster，因而在提取开始前拒绝提交。已增加网页启动时及上传前的版本检查，不匹配时明确提示启动新版并停止上传。

双击“打开底界提取页面.cmd”，启动器会跳过旧服务占用的端口并复用或启动匹配版本。本次新服务地址为 http://127.0.0.1:8878。进入新地址后重新选择论文和剖面图即可运行；原有标签页的文件选择不会自动迁移。后续使用启动器自动打开的地址，当前地址也会写入 sediment_bottom_app/data/current-service.json。

本次修复已验证真实 HTTP 提交、六个示例面板处理、16 列单张 CSV 与六张表合集下载。旧服务未停止。浏览器显示核对受内嵌浏览器连接限制而未完成，界面事件及版本冲突保护通过脚本检查。
'''
for p in [root/'outputs/智能体使用说明.md',root/'outputs/sediment_bottom_app/使用说明.md']:
    s=p.read_text(encoding='utf-8');p.write_text(s+note,encoding='utf-8')
