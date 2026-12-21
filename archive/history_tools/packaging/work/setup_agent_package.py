from pathlib import Path
import json

root=Path(__file__).resolve().parents[1]
skill=root/'outputs/sediment-bottom-agent'
interface={'display_name':'沉积底界提取智能体',
           'short_description':'读取恢复剖面，逐道提取沉积底界坐标、连接断层并生成原图核对结果',
           'default_prompt':'使用 $sediment-bottom-agent 提取这篇论文对应恢复阶段的最下方沉积底界，并输出连续坐标和核对图。'}
yaml='interface:\n'+''.join(f'  {key}: {json.dumps(value,ensure_ascii=False)}\n' for key,value in interface.items())
(skill/'agents/openai.yaml').write_text(yaml,encoding='utf-8')
jobs=root/'outputs/agent_jobs'; jobs.mkdir(exist_ok=True)
config={'name':'Yu2026_Fig9e_EndLiulang','mode':'yu-fig9e',
        'pdf':'C:/Users/example/Desktop/Lang2026_jiang/文献/files/63/Yu 等 - 2026 - Structural styles and growth of inversion structures in the Xihu Depression, East China Sea Shelf Ba.pdf',
        'image':'C:/Users/example/Desktop/Lang2026_jiang/Lang2026_5_picture.jpg',
        'out':'../agent_example','step_px':1}
(jobs/'yu_fig9e.json').write_text(json.dumps(config,ensure_ascii=False,indent=2),encoding='utf-8')
