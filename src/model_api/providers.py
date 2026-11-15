"""Editable presets. Model access depends on the user's provider account."""
PROVIDERS = [
    {'id':'qwen','name':'千问 · 阿里云百炼（北京）','base_url':'https://dashscope.aliyuncs.com/compatible-mode/v1',
     'protocol':'chat_completions','model':'qwen3.7-plus',
     'docs':'https://help.aliyun.com/en/model-studio/base-url',
     'note':'请使用北京地域的通用 API Key；业务空间专属域名也可填写。模型以控制台可用列表为准。'},
    {'id':'kimi','name':'Kimi · 月之暗面','base_url':'https://api.moonshot.cn/v1',
     'protocol':'chat_completions','model':'kimi-k3',
     'docs':'https://platform.kimi.com/docs/get-api-key',
     'note':'模型名称可以改为账户已开通的型号；图文试用需要支持视觉输入。'},
    {'id':'glm','name':'智谱 · GLM','base_url':'https://open.bigmodel.cn/api/paas/v4',
     'protocol':'chat_completions','model':'glm-4.6v',
     'docs':'https://docs.bigmodel.cn/cn/guide/models/vlm/glm-4.6v',
     'note':'图文试用请选择支持图像输入的型号。'},
    {'id':'doubao','name':'豆包 · 火山方舟','base_url':'https://ark.cn-beijing.volces.com/api/v3',
     'protocol':'chat_completions','model':'',
     'docs':'https://www.volcengine.com/docs/82379',
     'note':'请从方舟控制台复制当前可用的模型 ID 或推理接入点 ID。'},
    {'id':'openai','name':'OpenAI','base_url':'https://api.openai.com/v1',
     'protocol':'responses','model':'',
     'docs':'https://developers.openai.com/api/reference/overview',
     'note':'填写账户实际可用的模型 ID；默认使用 Responses 协议。'},
    {'id':'custom','name':'其他 OpenAI 兼容服务','base_url':'','protocol':'chat_completions','model':'',
     'docs':'','note':'填写完整 HTTPS Base URL 和模型名称；不支持 Anthropic Messages 专用接口。'}
]

