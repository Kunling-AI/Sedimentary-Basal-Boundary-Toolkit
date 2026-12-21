"""Create a readable, self-contained snapshot without changing old outputs."""
from pathlib import Path
from datetime import datetime,timezone,timedelta
import ast,csv,hashlib,json,shutil

ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'outputs';DEST=ROOT/'沉积底界提取_整理交付'
assert not DEST.exists(),'Inspect existing organized delivery before building again.'
DEST.mkdir();provenance=[]
def write(name,text):
    path=DEST/name;path.parent.mkdir(parents=True,exist_ok=True);path.write_text(text,encoding='utf-8');return path
def dump(name,data):return write(name,json.dumps(data,ensure_ascii=False,indent=2))
def copy(source,name):
    target=DEST/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,target)
    provenance.append({'target':target.relative_to(DEST).as_posix(),'source':str(source.resolve()),'adaptation':'none'})
    return target
def adapt(path,text,reason):
    path.write_text(text,encoding='utf-8')
    next(p for p in provenance if p['target']==path.relative_to(DEST).as_posix())['adaptation']=reason
def snapshot(source,name,omit):
    for path in sorted(source.rglob('*')):
        if path.is_file() and path.name not in omit and '__pycache__' not in path.parts:
            copy(path,(Path(name)/path.relative_to(source)).as_posix())

app=OUT/'sediment_bottom_app';engine=app/'engine'
for path in sorted(engine.iterdir()):
    if path.is_file() and path.suffix in ['.py','.html','.ps1']:copy(path,'src/engine/'+path.name)
server=copy(app/'app.py','src/app.py');text=server.read_text(encoding='utf-8')
text=text.replace("ROOT=Path(__file__).resolve().parent", "ROOT=Path(__file__).resolve().parent\nPROJECT_ROOT=ROOT.parent\nEXAMPLE_OUTPUT=PROJECT_ROOT/'results/native_reference'\nAUTO_EXAMPLE_OUTPUT=PROJECT_ROOT/'results/current'\nDEMO_DATA=PROJECT_ROOT/'examples/native-demo.js'")
text=text.replace("APP_BUILD='20261018-literature-metadata-v5'","APP_BUILD='20261019-organized-v1'")
start=text.index('PDF=Path(');end=text.index('\nFILES=',start)
text=text[:start]+"PDF=PROJECT_ROOT/'examples/inputs/paper.pdf'\nIMAGE=PROJECT_ROOT/'examples/inputs/native_fig9e.jpg'"+text[end:]
text=text.replace("(ROOT/'example/bottom_continuous.csv').exists()","(EXAMPLE_OUTPUT/'point_table_export.json').exists()")
text=text.replace("ROOT/'example'","EXAMPLE_OUTPUT").replace("ROOT/'auto_example/batch.json'","AUTO_EXAMPLE_OUTPUT/'batch.json'")
text=text.replace("ROOT/'auto_example'","AUTO_EXAMPLE_OUTPUT").replace("ROOT/'example-data.js'","DEMO_DATA")
text=text.replace("default=ROOT/'data'","default=PROJECT_ROOT/'runtime'")
adapt(server,text,'Only project-relative input, example, runtime and demo paths, plus a distinct organized build label; extraction logic unchanged.')
frontend=copy(app/'index.html','src/index.html')
adapt(frontend,frontend.read_text(encoding='utf-8').replace('20261018-literature-metadata-v5','20261019-organized-v1'),'Match the organized server build label only.')
copy(app/'example-data.js','examples/native-demo.js');copy(app/'requirements.txt','requirements.txt')
launcher=copy(app/'start.ps1','start.ps1');text=launcher.read_text(encoding='utf-8')
text=text.replace('[int]$Port = 8877','[int]$Port = 8891')
text=text.replace('$appDirectory = $PSScriptRoot',"$projectDirectory = $PSScriptRoot\n$appDirectory = Join-Path $projectDirectory 'src'")
text=text.replace("$dataDirectory = Join-Path $appDirectory 'data'","$dataDirectory = Join-Path $projectDirectory 'runtime'")
text=text.replace('20261018-standard-table-v4','20261019-organized-v1').replace('20261018-literature-metadata-v5','20261019-organized-v1')
adapt(launcher,text,'Use src/app.py and runtime/ below the new project root; default port 8891 and distinct build identity.')
write('打开提取网页.cmd','@echo off\npowershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1"\n')
write('运行检查.cmd','@echo off\npowershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\\run_checks.ps1"\npause\n')
write('.gitignore','runtime/\n__pycache__/\n*.py[cod]\n.venv/\n')
(DEST/'runtime').mkdir()
snapshot(OUT/'论文核实后的结果','results/current',{'result.zip','bottom_points.csv','bottom_continuous.csv','diagnostic_bottom_points.csv','diagnostic_bottom_continuous.csv'})
snapshot(OUT/'agent_example_v2','results/native_reference',{'result.zip','bottom_points.csv','bottom_continuous.csv','diagnostic_bottom_points.csv','diagnostic_bottom_continuous.csv'})
# These input copies make the examples independent of this user's Desktop.
source_pdf=Path('C:/Users/example/Desktop/Lang2026_jiang/文献/files/63/Yu 等 - 2026 - Structural styles and growth of inversion structures in the Xihu Depression, East China Sea Shelf Ba.pdf')
copy(source_pdf,'examples/inputs/paper.pdf')
copy(Path('C:/Users/example/Desktop/Lang2026_jiang/Lang2026_5_picture.jpg'),'examples/inputs/native_fig9e.jpg')
copy(app/'data/20261018_091120_6e3db9be/inputs/image.jpg','examples/inputs/whole_figure.jpg')
dump('examples/jobs/auto_paper.json',{'name':'Yu2026 Fig9 complete figure','mode':'auto-paper','pdf':'../inputs/paper.pdf','image':'../inputs/whole_figure.jpg','out':'../../runtime/reproduced_auto_paper','step_px':1})
dump('examples/jobs/native_fig9e.json',{'name':'Yu2026 Fig9e verified native adapter','mode':'yu-fig9e','pdf':'../inputs/paper.pdf','image':'../inputs/native_fig9e.jpg','out':'../../runtime/reproduced_native_fig9e','step_px':1})
dump('examples/jobs/auto_raster.json',{'name':'Yu2026 Fig9e raster crop','mode':'auto-raster','pdf':'../inputs/paper.pdf','image':'../inputs/native_fig9e.jpg','out':'../../runtime/reproduced_auto_raster','step_px':1})

reports=['论文信息核实说明.md','论文元数据核实记录.json','点坐标导出规范.json','点坐标表导出验证.json',
         '手动样表格式核对.json','小回折清理验证.json','中心定位与断层约束验证.json','智能体安装状态.json']
for name in reports:copy(OUT/name,'docs/evidence/'+name)
copy(OUT/'检查总览/检查结果.json','docs/evidence/成果盘点检查.json')
copy(OUT/'检查总览/全部文件清单.csv','archive/历史文件清单.csv')
copy(OUT/'智能体使用说明.md','archive/原始迭代使用说明.md')
copy(OUT/'sediment-bottom-agent/SKILL.md','archive/原始技能说明.md')
for page in [2,4,5,9]:copy(ROOT/f'work/paper_metadata_review/page_{page:02}.png',f'examples/paper_pages/page_{page:02}.png')
for name in ['断层与边缘修正对比.png','中心定位与断层约束对比.png','小回折清理前后对比.png']:
    copy(OUT/name,'archive/comparisons/'+name)

# Adapt the existing meaningful regression tests to the clean project layout.
test_map={'test_validated_bottom.py':'test_boundaries.py','test_frame_exclusion.py':'test_frame.py',
          'test_centered_junctions.py':'test_fault_junctions.py','test_micro_bends.py':'test_micro_bends.py',
          'test_point_tables.py':'test_point_tables.py','test_v3_routes.py':'test_routes.py'}
for original,name in test_map.items():
    path=copy(ROOT/'work'/original,'tests/'+name);text=path.read_text(encoding='utf-8')
    text=text.replace('outputs/sediment_bottom_app/engine','src/engine').replace('outputs/sediment_bottom_app/app.py','src/app.py')
    text=text.replace('outputs/agent_example_v2','results/native_reference').replace('work/automatic_tests/route_data','runtime/tests/route_data')
    text=text.replace('work/validated_tests','runtime/tests/validated').replace('work/frame_tests','runtime/tests/frame')
    text=text.replace('work/centered_junction_tests.json','runtime/tests/centered_junction_tests.json')
    text=text.replace('work/micro_bend_tests.json','runtime/tests/micro_bend_tests.json').replace('work/point_table_tests.json','runtime/tests/point_table_tests.json')
    text=text.replace('work/frame_check/tests.json','runtime/tests/frame_check.json')
    text=text.replace("import centerline_geometry as c", "(root/'runtime/tests').mkdir(parents=True,exist_ok=True)\nimport centerline_geometry as c")
    text=text.replace('folder.mkdir(exist_ok=True)','folder.mkdir(parents=True,exist_ok=True)')
    adapt(path,text,'Only import, fixture and test-report paths adapted to src/, results/ and runtime/tests/. Assertions unchanged.')
review=copy(ROOT/'work/test_validated_review.cjs','tests/test_review.cjs')
text=review.read_text(encoding='utf-8').replace("process.argv[2]||'outputs/agent_example_v2'","process.argv[2]||require('path').resolve(__dirname,'../results/native_reference')")
adapt(review,text,'Default fixture resolved relative to this test file; review assertions unchanged.')
ui=copy(ROOT/'work/test_auto_ui.cjs','tests/test_frontend.cjs');text=ui.read_text(encoding='utf-8')
text=text.replace('/outputs/sediment_bottom_app/index.html','/src/index.html').replace('/outputs/automatic_paper_example','/results/current')
adapt(ui,text,'Use src/index.html and current six-panel fixtures; UI behavior assertions unchanged.')

write('README.md','''# 沉积底界提取 · 整理交付

这是本对话现有自动提取工具的可阅读、可运行快照。主源码只有一套，放在 `src/`。原始输出和工作目录均保留在原位置。

**先看 [代码阅读路线](docs/01_代码阅读路线.md)，再看 [运行和测试](docs/04_运行和测试.md)。** 双击 `index.html` 可打开离线导航，双击 `打开提取网页.cmd` 可启动输入网页。

```text
沉积底界提取_整理交付/
├─ README.md                 总说明（从这里开始）
├─ index.html                离线文件导航，无需启动服务
├─ src/                      唯一主源码：网页、服务、提取引擎
├─ docs/                     阅读路线、算法、字段、运行、能力边界及依据
├─ tests/                    已适配本目录的几何、导出和页面检查
├─ tools/                    检查入口、文件清单生成与核验脚本
├─ examples/                 三种运行配置、原始示例输入、论文参考页
├─ results/current/          当前六剖面结果（8277点，9条连接待确认）
├─ results/native_reference/ 原始Fig9e矢量参考（1389点，34条连接待确认）
├─ archive/                  历史产出索引、旧说明、优化对比图
├─ runtime/                  新运行与测试输出；不混入固定示例
├─ SOURCE_MAP.json           原文件与整理后文件的对应关系
└─ MANIFEST.json             每个交付文件的SHA-256、大小
```

## 最快检查方法

1. 阅读 `docs/01_代码阅读路线.md`，按模块了解调用关系。
2. 打开 `results/current/batch_review.html`，检查六条剖面与各自标准CSV。
3. 双击 `运行检查.cmd`，或执行 `python -B tools/run_checks.py`。
4. 若需重新处理输入，双击 `打开提取网页.cmd`。启动地址以实际输出为准；默认从8891端口开始寻找。

## 当前能力

支持整图自动拆分、单图区域准备、逐道全部有效交点、断层附近的局部约束、小回折清理、核对页和16列CSV。采用规则及几何算法，没有接入模型自主理解任意论文的智能体，也没有公网多人服务。

示例论文的Fig9/T80身份来自专门核实后的适配，其他论文不能直接沿用。当前Fig9f与Fig9a深度为空，Fig9f横向为x_normalized；全部经纬度为空。详见 `docs/05_当前限制与后续智能体.md`。

## 整理时的改动

引擎十个文件保持原内容。仅将网页服务、启动器、测试的路径改为相对本项目，单独标记 organized build；算法、已有点位和连接未改变。原始记录中的绝对路径用于追溯，不作为本项目重跑入口。重跑请使用 `examples/jobs/`。

`archive/历史文件清单.csv` 是此前全部生成文件的索引，旧文件仍在原工作区；未把约两GB历史缓存和重复结果混入主源码。`SOURCE_MAP.json` 保存全部复制和适配记录。
''')
write('docs/01_代码阅读路线.md','''# 代码阅读路线

建议先读入口与主流程，再看图像准备和几何，最后看导出与兼容适配。

| 顺序 | 文件 | 重点看什么 |
|---|---|---|
| 1 | [src/index.html](../src/index.html) | 上传入口、两种处理方式、任务状态、显示与导出按钮；脚本与样式在同一HTML中。 |
| 2 | [src/app.py](../src/app.py) | State.submit组装任务，State.run启动引擎；Handler处理API和结果下载。 |
| 3 | [src/engine/run_agent.py](../src/engine/run_agent.py) | run_job按mode分流，统一标定、导出与渲染。 |
| 4 | [src/engine/auto_paper.py](../src/engine/auto_paper.py) | detect_panels拆图，infer_calibration读刻度，run按剖面逐个处理。 |
| 5 | [src/engine/auto_prepare.py](../src/engine/auto_prepare.py) | 准备沉积区域、图框排除、底部连通背景和目标轮廓候选。 |
| 6 | [src/engine/centerline_geometry.py](../src/engine/centerline_geometry.py) | contours找线条中心；constrain_faults约束断层交会；clean_micro_bends清理小回折。 |
| 7 | [src/engine/validated_bottom.py](../src/engine/validated_bottom.py) | all_vector_hits/raster_hits找全部交点；point_is_interface判定；nearest_connections连接并检查；render生成核对页。 |
| 8 | [src/engine/point_table.py](../src/engine/point_table.py) | 16列契约、坐标换算、命名、身份依据、缺少标定与经纬度的处理。 |
| 9 | [src/engine/validated_review.html](../src/engine/validated_review.html) | 嵌入graph，画线/点、拖点、人工确认连接，以及网页CSV导出。 |
| 10 | [src/engine/ocr_words.ps1](../src/engine/ocr_words.ps1) | Windows OCR桥接；auto_paper.py调用。 |

## 论文专用与兼容代码

- `extract_fig9e.py` 是原始Fig9e矢量适配及工具函数，包含固定面板、Form几何和本图参数；不应视为任意论文的通用选择器。
- `extract_bottom_up.py` 保留矢量/掩膜准备工具与旧处理实现，当前CLI转到run_agent。主引擎仍会导入其中的工具，不能因名称旧而直接删除。
- `point_table.py` 中 verified_yu_metadata、KNOWN_PDF_COPIES、KNOWN_IMAGES 是已核实示例的固定对应。literature_search只搜索全文文字候选，不等于视觉理解全部图件。
- `examples/native-demo.js` 是预生成演示数据，不是主逻辑；`results/`下的HTML/JSON也是输出，不应在那里修改算法。

## 主调用关系

```mermaid
flowchart TD
  UI[index.html] --> API[app.py：接收与后台任务]
  API --> RUN[run_agent.run_job]
  RUN --> PAPER[auto_paper：拆图与刻度]
  PAPER --> SINGLE[run_agent：逐个剖面]
  RUN --> SINGLE
  SINGLE --> PREP[auto_prepare：区域与候选]
  PREP --> GEO[centerline_geometry：线中心/断层/小回折]
  SINGLE --> CHECK[validated_bottom：交点与连接检查]
  CHECK --> TABLE[point_table：标准16列]
  TABLE --> REVIEW[validated_review：原图核对与修正]
```

## 修改任务对应模块

| 想改什么 | 优先看哪里 | 检查 |
|---|---|---|
| 上传流程、按钮、显示 | src/index.html、src/app.py | tests/test_frontend.cjs、test_routes.py |
| 拆分多条剖面、刻度 | auto_paper.py | 核对不同布局与标定来源；本目录固定结果只作回归参考 |
| 底界区域、图框尾线 | auto_prepare.py、validated_bottom.py | test_boundaries.py、test_frame.py |
| 断层交点、小拐弯 | centerline_geometry.py | test_fault_junctions.py、test_micro_bends.py |
| 字段、命名、坐标 | point_table.py、validated_review.html | test_point_tables.py、test_review_csv.cjs |
| 新论文元数据 | point_table.py现有示例边界；后续需要文献理解层 | 不把已有Fig9/T80缓存套给新论文 |

自动生成的函数行号索引见 [模块符号索引](模块符号索引.json)。
''')
write('docs/02_数据处理逻辑.md','''# 当前数据处理逻辑

1. 接收论文PDF与剖面图。整图模式寻找图框并逐幅裁剪；裁剪图模式直接处理一条剖面。
2. 读取各面板的刻度和比例尺，检查单位与一致性；依据不充分时不填物理坐标。横向与深度的导出依据分别判断。
3. 准备沉积区与非沉积区的标签，排除图框、文字和外伸细线的干扰；不把线条墨迹本身当成沉积区。
4. 从候选区域提取线条中心。在有干扰证据的断层邻域，分别延伸两侧正常底界约束两个交点，不把错开的高程取平均；有偏移限制和区域检查。
5. 清理有干扰依据的局部小回折，保留真实断层错位及无干扰依据的细节。
6. 每道保留全部满足分界条件的交点，允许两种上下方向，也保留合格的竖段端点；不按最大y只保留一个点。
7. 相邻道按最近关系尝试连接，逐条检查是否沿目标分界；失败就尝试其他候选，仍失败则保留点并标为待确认。
8. 换算有依据的距离/深度，生成标准16列CSV、graph.json、叠加图与交互核对页。网页移动点后重算坐标，并把受影响的连接标回待确认。

红圈或红虚线表示需要核对，不等于已经判错。宽度、颜色、细线、遮挡和区域识别均会影响栅格候选；不能承诺任意图件的交点全部无误。

原始Fig9e矢量适配器与自动栅格模式是不同路径。46个原生端点保留的结论只适用于该原始适配器，不适用于任意图件。
''')
write('docs/03_表格与字段说明.md','''# 表格与字段说明

每个剖面面板、阶段、目标界面输出一张CSV，多个分支不拆成不同坐标表。

字段顺序固定为：

```text
paper_id,figure_id,profile_id,point_id,source_type,source_stage,horizon_name,horizon_type,chainage_km,x_type,depth_km,longitude_deg_e,latitude_deg_n,depth_method,navigation_method,notes
```

横向缺少可靠公里尺度时，**第9列改为x_normalized**，其余字段及顺序不变。没有依据的深度或经纬度留空，不用像素冒充公里，不由恢复距离推出现代位置。

文件名：`<paper_id>_<figure_id>_<profile_id>_<source_stage>_<horizon_type>_<x_type>.csv`。

`source_type`记录图件来源类型，`horizon_type`记录项目界面类别，不能混为一项。允许的界面类别：modern_basement/restored_basement/stratigraphic_boundary/reference_boundary/uncertain_boundary。

当前示例：profile_id=Fig9，horizon_name=T80，horizon_type=restored_basement，source_type=restored_section；a-f分别记录阶段。Fig9为原文地图线标识，F2是断层编号。T80为宝石组底界，不能与更深的Tg变质基底混用。相关解释及出处见evidence/。

当前六图共8277点，9条连接待确认；Fig9f与Fig9a深度为空，Fig9f横向为x_normalized；全部经纬度为空。

完整字段填写要求保存在 [点坐标导出规范](evidence/点坐标导出规范.json)。根目录CSV和内部诊断表曾有不同格式；整理后的当前坐标表以各面板point_table_export.json指定文件为准。
''')
write('docs/04_运行和测试.md','''# 运行和测试

## 环境

- Python 3.10或以上；依赖为requirements.txt中的numpy、Pillow、pypdf。
- Windows OCR用于自动读取图内文字。其他系统即便能运行几何程序，也不代表有可用OCR；缺失标定会明确留空。
- PDF预览需要pdftoppm；程序先寻找PATH，再寻找本机Codex自带Poppler。没有该工具时可直接上传剖面图。
- Node.js用于网页脚本检查，可选；没有Node时检查报告会明确列为跳过。

如使用自备Python环境：`python -m pip install -r requirements.txt`。项目不自动安装依赖，也没有模型API密钥要求。

## 网页

双击根目录“打开提取网页.cmd”。它优先使用本机已有的Codex Python，其次查找python命令；默认从8891端口开始。新任务保存在runtime/，固定示例从results/加载。

也可以从项目根目录执行：

```powershell
python -B src/app.py --port 8891
```

## 命令行示例

以下命令相对项目根目录，示例job中的相对路径则以job文件位置为准：

```powershell
python -B src/engine/run_agent.py --job examples/jobs/auto_paper.json
python -B src/engine/run_agent.py --job examples/jobs/auto_raster.json
python -B src/engine/run_agent.py --job examples/jobs/native_fig9e.json
```

原生适配器仍检查原始PDF/截图指纹。examples/inputs/中包含本次用户提供的原始样例副本；其他文件使用自动模式或重新准备，不放宽指纹校验。

## 检查

```powershell
python -B tools/verify_delivery.py
python -B tools/run_checks.py
```

或双击根目录“运行检查.cmd”。检查覆盖：两种区域方向、多交点、竖段、拒绝外伸尾线、最近连接失败换候选、保留未配对点、图框排除、正逆断层错位、小回折、16列和元数据、结果路由；Node可用时再查网页操作和导出与CSV一致性。

检查写入runtime/tests/，不会覆盖results/。本次整理的实际检查记录见evidence/整理验证.json（完成检查后生成）。

## 文件维护

修改主逻辑只改src/。需要核对交付快照时运行verify_delivery.py；需要为自己修改后的版本重新生成清单时运行generate_manifest.py，它会更新MANIFEST.json。原样快照不应先重建清单来掩盖差异。
''')
write('docs/05_当前限制与后续智能体.md','''# 当前限制与后续智能体

## 已有

本地网页、批次拆图、区域与候选准备、全部有效交点、最近连接与分界检查、断层局部约束、局部小回折清理、核对页及标准表格。

## 尚未实现

- 模型自主理解新论文的文字与各张图，并主动查证剖面编号/层位的完整循环。
- 任意图件颜色、纹理、清晰度、布局下的可靠通用提取。
- 没有导航资料时的经纬度恢复，及没有尺度时的物理深度推断。
- 公网部署、账号与文件隔离、任务队列、配额、长期运行监控。

当前KNOWN_PDF/KNOWN_IMAGES及verified_yu_metadata是示例论文的核实缓存，不能说明已经实现对新论文的通用理解。literature_search只保留全文文字线索。

## 后续开发建议

保留src/engine作为确定性的计算工具，在run_agent之上增加“阅读论文→寻找跨图依据→选择工具→检查输出→有限重试或请求确认”的调度层。先用未参与调参的多篇论文评估，再进行公网多人部署。模型不直接编造精确坐标；坐标由图像/矢量工具计算。

## 本次整理的边界

没有安装、调用或计费新的模型服务；没有改动受保护的已安装技能目录，也没有发布公网网站。原工作区的已安装技能仍有6个文件与交付源码不同；本目录的src是独立、明确的阅读入口。
''')
write('docs/06_来源与整理规则.md','''# 来源与整理规则

| 内容 | 原位置 | 整理后 |
|---|---|---|
| 当前网页服务/前端/引擎 | outputs/sediment_bottom_app | src/ |
| 当前六剖面结果 | outputs/论文核实后的结果 | results/current/ |
| 原始Fig9e矢量结果 | outputs/agent_example_v2 | results/native_reference/ |
| 演示数据 | outputs/sediment_bottom_app/example-data.js | examples/native-demo.js |
| 原验证脚本 | work/test_*.py、*.cjs | tests/（已适配路径） |
| 依据与报告 | outputs/各核实/规范/验证记录 | docs/evidence/ |
| 历史输出总索引 | outputs/检查总览/全部文件清单.csv | archive/历史文件清单.csv |

不搬动原文件，避免破坏此前网页链接。新目录使用一套引擎，不再复制技能包里的第二套脚本；技能原始说明只作历史材料。兼容CSV别名、重复诊断副本以及旧的嵌套结果ZIP不复制进主结果，新结果ZIP根据保留的当前文件重建。

源码十个引擎文件逐字节相同；app.py、index.html、启动器及测试只适配相对路径和本交付的build标记。SOURCE_MAP.json列明每个文件来自哪里、是否做过上述适配。MANIFEST.json提供本目录的文件校验信息。

结果中的job.json、metadata.json可能保留原始绝对路径，这是原运行记录。可重跑的入口在examples/jobs，不把历史job当成可移植配置。

旧脚本中的最深/首交点实现与固定Fig9e适配仍因工具依赖保留，已在代码阅读路线中标明其用途；不能误当成当前默认连接逻辑。
''')
write('archive/README.md','''# 历史材料

这里提供原迭代说明、优化对比图及旧文件索引，供追溯使用。旧文件本体仍在原工作区的outputs/和work/，不把重复数据和测试缓存混入主源码。

历史文件清单中的路径相对原工作区，不相对本目录；移动本交付到其他电脑后，这些外部历史链接不会自动迁移。当前运行所需源码、输入样例和结果已放在本目录，可独立查阅。

旧说明按对话迭代追加，可能包含已经被新规则替代的值。当前说明看根目录README及docs/，当前输出看results/current/。
''')
for name in ['current','native_reference']:
    write(f'results/{name}/README.md','''# 固定结果快照

此目录用于查看当前交付结果和作为回归样例，不作为新任务的输出目录。修改代码后要重跑，请使用examples/jobs/；新结果进入runtime/。

JSON中的原始绝对路径保留作来源记录。实际CSV文件名以各面板的point_table_export.json为准；graph.json保存点、连接、待确认连接与标定。网页导出人工修改后的结果才会保存改动。
''')
write('examples/README.md','''# 可运行示例

jobs/提供整图自动、单图自动和原生Fig9e三个配置。所有输入都以项目内相对路径引用，输出写到runtime/，不会覆盖固定结果。

inputs/paper.pdf、whole_figure.jpg和native_fig9e.jpg是用户在本对话提供的资料副本；paper_pages/是此前渲染的证据页。native-demo.js是预生成前端演示数据，不是算法源码。
''')

symbols=[]
for path in sorted((DEST/'src').rglob('*.py')):
    tree=ast.parse(path.read_text(encoding='utf-8'))
    symbols.append({'file':path.relative_to(DEST).as_posix(),'symbols':[{'name':n.name,'line':n.lineno,'kind':'class' if isinstance(n,ast.ClassDef) else 'function'} for n in tree.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef))]})
dump('docs/模块符号索引.json',symbols)
dump('SOURCE_MAP.json',{'created_at':datetime.now(timezone(timedelta(hours=8))).isoformat(timespec='seconds'),
    'original_workspace':str(ROOT),'organized_root':str(DEST),'files':provenance,
    'unchanged_engine_files':[p.name for p in (DEST/'src/engine').iterdir() if p.is_file()],
    'policy':'Original files preserved. Only service/launcher/test paths and organized build label adapted.'})
print(json.dumps({'delivery_root':str(DEST),'copied_files':len(provenance),'engine_files':len(list((DEST/'src/engine').iterdir()))},ensure_ascii=False))
