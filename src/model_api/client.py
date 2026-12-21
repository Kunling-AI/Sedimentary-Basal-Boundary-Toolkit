"""Send a fixed text request to test an OpenAI-compatible connection."""
from __future__ import annotations
import ipaddress, json, os, socket, time
from datetime import datetime, timezone, timedelta
from urllib import request as urllib_request
from urllib.request import Request, build_opener, HTTPRedirectHandler, ProxyHandler, getproxies
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from .config import normalize_url

TEST_PROMPT = '请只回复：连接成功。'

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        return None

def validate_destination(base_url):
    parts=urlsplit(normalize_url(base_url));host=parts.hostname
    try:
        addresses=socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)
    except OSError:
        raise ValueError('无法解析 API 域名，请检查 Base URL 和网络。') from None
    if not addresses or any(not ipaddress.ip_address(info[4][0]).is_global for info in addresses):
        raise ValueError('API 地址须解析到公网 HTTPS 服务，不能指向本机、内网或保留地址。')

def build_request(settings,key):
    base=normalize_url(settings['base_url'])
    if settings['protocol']=='responses':
        payload={'model':settings['model'],
                 'input':[{'role':'user','content':[{'type':'input_text','text':TEST_PROMPT}]}],
                 'max_output_tokens':settings['max_output_tokens'],'store':False}
        endpoint=base+'/responses'
    else:
        payload={'model':settings['model'],'messages':[{'role':'user','content':TEST_PROMPT}],'stream':False}
        name='max_completion_tokens' if settings['provider']=='openai' else 'max_tokens'
        payload[name]=settings['max_output_tokens'];endpoint=base+'/chat/completions'
    return Request(endpoint,data=json.dumps(payload,ensure_ascii=False).encode('utf-8'),
                   headers={'Authorization':'Bearer '+key,'Content-Type':'application/json',
                            'Accept':'application/json','User-Agent':'SedimentToolkit/20261025'},method='POST')

def system_proxy_handler():
    """Use the proxy already configured for the current Windows user."""
    proxies={k:v for k,v in getproxies().items() if k in ('http','https')}
    if os.name=='nt':
        try:
            read_registry=getattr(urllib_request,'getproxies_registry',None)
            registry=read_registry() if read_registry else {}
            for scheme,address in registry.items():
                if scheme in ('http','https') and scheme not in proxies:
                    proxies[scheme]=address
        except OSError:
            pass
    return ProxyHandler(proxies)

def extract_answer(data,protocol):
    if not isinstance(data,dict):raise ValueError('模型返回的内容不是兼容的 JSON 对象。')
    if protocol=='responses':
        answer=data.get('output_text')
        if not answer:
            answer='\n'.join(part.get('text','') for item in data.get('output',[]) if isinstance(item,dict)
                             for part in item.get('content',[]) if isinstance(part,dict) and part.get('type')=='output_text')
    else:
        choices=data.get('choices') or []
        message=choices[0].get('message',{}) if choices and isinstance(choices[0],dict) else {}
        answer=message.get('content')
        if isinstance(answer,list):
            answer='\n'.join(p.get('text','') for p in answer if isinstance(p,dict) and p.get('type')=='text')
    if not isinstance(answer,str) or not answer.strip():
        raise ValueError('已收到响应，但没有可显示的文本；请检查模型、协议或提高输出上限后重试。')
    return answer.strip()[:30000]

def respond(settings,key,*,opener=None,check_destination=True):
    request=build_request(settings,key)
    if check_destination:validate_destination(settings['base_url'])
    if opener is None:opener=build_opener(system_proxy_handler(),NoRedirect())
    started=time.monotonic()
    try:
        with opener.open(request,timeout=settings['timeout_seconds']) as response:
            raw=response.read(2_000_001)
            if len(raw)>2_000_000:raise ValueError('模型响应超过大小上限。')
            data=json.loads(raw)
    except HTTPError as error:
        hints={400:'请求参数或输入模态不受支持，请检查模型和协议。',
               401:'密钥无效，或密钥与服务商、地域、套餐不匹配。',
               402:'账户余额或配额不足。',403:'账户没有该模型的调用权限。',
               404:'Base URL、模型名称或接口协议不正确。',
               408:'服务端请求超时。',429:'调用频率或配额受限，请稍后重试。'}
        hint=hints.get(error.code,'服务端暂时不可用，请稍后重试。')
        if 300<=error.code<400:hint='服务要求重定向；为避免密钥发往其他地址，请填写最终 API Base URL。'
        raise ValueError(f'API 返回 HTTP {error.code}：{hint}') from None
    except (URLError,TimeoutError,socket.timeout,OSError):
        raise ValueError('模型连接失败或超时，请检查网络和 API 地址；本次不会自动重试。') from None
    except (json.JSONDecodeError,UnicodeError):
        raise ValueError('服务返回的内容不是有效 JSON，请检查 Base URL 和协议。') from None
    answer=extract_answer(data,settings['protocol'])
    # Never echo an accidentally returned secret to the browser.
    answer=answer.replace(key,'[密钥已隐藏]')
    usage=data.get('usage',{})
    if not isinstance(usage,dict):usage={}
    safe_usage={k:v for k,v in usage.items() if k in ('prompt_tokens','completion_tokens','total_tokens','input_tokens','output_tokens')
                and isinstance(v,int) and not isinstance(v,bool)}
    model=data.get('model')
    return {'answer':answer,'model':model[:180].replace(key,'[密钥已隐藏]') if isinstance(model,str) else settings['model'],
            'usage':safe_usage,'elapsed_ms':round((time.monotonic()-started)*1000)}

def stamp():
    return datetime.now(timezone(timedelta(hours=8))).isoformat(timespec='seconds')

