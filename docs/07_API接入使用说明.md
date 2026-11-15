# 模型 API 接入与试用

1. 双击根目录《打开工具合集.cmd》。默认从 http://127.0.0.1:8892/ 寻找可用端口，实际地址显示在启动输出及 runtime/current-service.json。
2. 点击“模型 API”，选择服务商。预设包含千问、Kimi、智谱、豆包、OpenAI 和自定义 OpenAI 兼容服务。
3. 填写控制台提供的 Base URL、实际可用的模型名称或接入点 ID，以及对应地域/套餐的 API Key。地址不包含 /chat/completions 或 /responses。
4. 点击“保存配置”。此步骤不会调用模型，也不会产生模型请求。
5. 点击“测试连接”。后台发送一次短文本生成请求；可能产生少量费用，不会自动重试，不发送论文或图片。成功仅证明文本调用链路可用，不代表已验证视觉或底界提取精度。
6. 可选：在“图文试用”输入问题并选一张图片，再点击“发送试用”。仅发送此处选择的文字和图片。图像需 PNG/JPEG/WebP，最多 10MB、16777216 像素。

## 密钥在哪里

默认保存在本地服务内存中，停止服务后需要重新输入。可以勾选 Windows 本机加密保存：配置和 DPAPI 加密后的密钥位于 runtime/private/model_api.json，只能由当前 Windows 账户解密。设置页不回显密钥，不使用 localStorage，也不把密钥写进坐标表和结果 ZIP。

换服务商或 Base URL 需要重新输入密钥，避免把原密钥发送到另一地址。“断开并清除密钥”清除后台当前密钥和已保存配置。分享请使用 tools/package_toolkit.py，不能直接打包包含运行数据的整个目录。

## 接口支持

- Chat Completions：Base URL 后追加 /chat/completions；支持主流 OpenAI 兼容服务。
- Responses：Base URL 后追加 /responses；可用于 OpenAI 或明确支持此协议的其他服务。
- 仅 HTTPS 公网默认端口 443，不跟随携带密钥的重定向。不支持 Anthropic Messages 专用接口。
- 每次请求有超时和输出上限；错误显示中文说明，不将服务端原始错误体或密钥回传页面。

## 与现有提取流程的关系

现有拆图、逐道交点、断层处理、连接检查和表格导出仍在 src/engine 中运行，算法未改变。API 页面已支持真实的后端调用，但没有把“模型读全文→选择工具→检查→重试”的完整 Agent 调度接入取点流程。图文试用不会修改提取结果。配置模型本身不能保证新论文的层位或坐标正确。

## 官方参考（2026-10-25 核对）

- OpenAI Docs：https://developers.openai.com/api/reference/overview
- 阿里云 Base URL：https://help.aliyun.com/en/model-studio/base-url
- Kimi 快速开始：https://platform.kimi.com/docs/get-api-key
- 智谱对话 API：https://docs.bigmodel.cn/api-reference/模型-api/对话补全

阿里云预填的 DashScope 北京共享域名仍可使用；也可改为同地域业务空间专属域名。预设模型不是所有账户都已开通，具体以各自控制台为准。
