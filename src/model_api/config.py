"""Validated settings, session-only keys and optional Windows DPAPI storage."""
from __future__ import annotations
import base64, ctypes, json, os, threading
from pathlib import Path
from urllib.parse import urlsplit
from .providers import PROVIDERS

PROTOCOLS = {'chat_completions', 'responses'}
DEFAULT = {'provider':'qwen', 'base_url':PROVIDERS[0]['base_url'], 'model':'',
           'protocol':'chat_completions', 'timeout_seconds':60, 'max_output_tokens':1024}

def normalize_url(value):
    if not isinstance(value,str) or len(value)>1000 or any(c.isspace() for c in value):
        raise ValueError('Base URL 格式不正确。')
    parts=urlsplit(value)
    if (parts.scheme!='https' or not parts.hostname or parts.username or parts.password
            or parts.query or parts.fragment):
        raise ValueError('Base URL 必须是无账号、查询参数和片段的 HTTPS 地址。')
    try:
        if parts.port not in (None,443):raise ValueError()
    except ValueError:
        raise ValueError('API 地址仅支持 HTTPS 默认端口 443。') from None
    if any(c in value for c in ('{','}','\\')):
        raise ValueError('请将地址中的占位符替换为实际值。')
    result=value.rstrip('/')
    if result.endswith(('/chat/completions','/responses')):
        raise ValueError('请填写 Base URL，不要包含 /chat/completions 或 /responses。')
    return result

def validate_settings(payload):
    result={key:payload.get(key,value) for key,value in DEFAULT.items()}
    if result['provider'] not in {p['id'] for p in PROVIDERS}:raise ValueError('请选择有效的服务商。')
    result['base_url']=normalize_url(result['base_url'])
    if not isinstance(result['model'],str) or not result['model'].strip() or len(result['model'])>180:
        raise ValueError('请填写账户可用的模型名称或接入点 ID。')
    result['model']=result['model'].strip()
    if any(ord(c)<32 for c in result['model']):raise ValueError('模型名称含无效字符。')
    if result['protocol'] not in PROTOCOLS:raise ValueError('请选择有效的 API 协议。')
    for name,low,high in [('timeout_seconds',10,120),('max_output_tokens',128,4096)]:
        value=result[name]
        if isinstance(value,bool) or not isinstance(value,int) or not low<=value<=high:
            raise ValueError(f'{name} 必须是 {low}–{high} 范围内的整数。')
    return result

class Blob(ctypes.Structure):
    _fields_=[('size',ctypes.c_ulong),('data',ctypes.POINTER(ctypes.c_ubyte))]

def dpapi(data, decrypt=False):
    if os.name!='nt':raise ValueError('本机加密保存仅支持 Windows；请使用会话密钥。')
    crypt=ctypes.WinDLL('crypt32',use_last_error=True)
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    buffer=ctypes.create_string_buffer(data)
    source=Blob(len(data),ctypes.cast(buffer,ctypes.POINTER(ctypes.c_ubyte)));target=Blob()
    if decrypt:
        fn=crypt.CryptUnprotectData
        fn.argtypes=[ctypes.POINTER(Blob),ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p,ctypes.c_ulong,ctypes.POINTER(Blob)]
        ok=fn(ctypes.byref(source),None,None,None,None,1,ctypes.byref(target))
    else:
        fn=crypt.CryptProtectData
        fn.argtypes=[ctypes.POINTER(Blob),ctypes.c_wchar_p,ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p,ctypes.c_ulong,ctypes.POINTER(Blob)]
        ok=fn(ctypes.byref(source),'Sediment bottom toolkit',None,None,None,1,ctypes.byref(target))
    if not ok:raise ValueError('无法使用当前 Windows 账户加密或解密密钥；请重新输入密钥。')
    kernel.LocalFree.argtypes=[ctypes.c_void_p];kernel.LocalFree.restype=ctypes.c_void_p
    try:return ctypes.string_at(target.data,target.size)
    finally:kernel.LocalFree(ctypes.cast(target.data,ctypes.c_void_p))

class ModelSettings:
    def __init__(self,path):
        self.path=Path(path);self.lock=threading.RLock()
        self.settings=dict(DEFAULT);self.key='';self.remember=False
        self.connection={'state':'unconfigured','message':'尚未配置模型 API。'};self.load_warning=''
        if self.path.is_file():
            try:
                data=json.loads(self.path.read_text(encoding='utf-8-sig'))
                self.settings=validate_settings(data['settings'])
                if data.get('protected_key'):
                    self.key=dpapi(base64.b64decode(data['protected_key'],validate=True),True).decode('utf-8')
                    self.remember=True
                self.connection={'state':'untested' if self.key else 'unconfigured',
                                 'message':'配置已读取，请测试连接。' if self.key else '请重新输入会话密钥。'}
            except (ValueError,KeyError,OSError,UnicodeError):
                self.key='';self.remember=False;self.load_warning='已保存的配置无法完整读取，请重新配置。'

    def public(self):
        with self.lock:
            return dict(self.settings,has_key=bool(self.key),remember_key=self.remember,
                        key_storage='windows_dpapi' if self.remember else 'session_memory' if self.key else 'none',
                        connection=dict(self.connection),load_warning=self.load_warning,
                        can_remember_key=os.name=='nt')

    def _persist(self,settings,key,remember):
        data={'schema':'sediment-model-api-v1','settings':settings,
              'protected_key':base64.b64encode(dpapi(key.encode('utf-8'))).decode('ascii') if key and remember else None}
        self.path.parent.mkdir(parents=True,exist_ok=True)
        temp=self.path.with_suffix('.tmp')
        temp.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
        temp.replace(self.path)

    def save(self,payload):
        settings=validate_settings(payload)
        key=payload.get('api_key','')
        if not isinstance(key,str) or len(key)>8192:raise ValueError('API Key 格式不正确。')
        key=key.strip()
        if key and (not key.isascii() or any(c.isspace() or ord(c)<33 for c in key)):
            raise ValueError('API Key 不能含空白或非 ASCII 字符。')
        remember=payload.get('remember_key',False)
        if not isinstance(remember,bool):raise ValueError('密钥保存方式不正确。')
        with self.lock:
            same=(settings['provider'],settings['base_url'])==(self.settings['provider'],self.settings['base_url'])
            if not key and same:key=self.key
            if not key:raise ValueError('请输入 API Key；更换服务商或地址时需要重新输入。')
            self._persist(settings,key,remember)
            self.settings=settings;self.key=key;self.remember=remember;self.load_warning=''
            self.connection={'state':'untested','message':'配置已保存，尚未测试；保存操作不会调用模型。'}
            return self.public()

    def credentials(self):
        with self.lock:
            if not self.key:raise ValueError('请先保存模型名称、Base URL 和 API Key。')
            return dict(self.settings),self.key

    def clear(self):
        with self.lock:
            self.key='';self.remember=False
            if self.path.exists():self.path.unlink()
            self.settings=dict(DEFAULT);self.connection={'state':'unconfigured','message':'已断开并清除保存的密钥。'}
            return self.public()

    def mark(self,state,message,stamp,settings=None):
        with self.lock:
            if settings is None or settings==self.settings:
                self.connection={'state':state,'message':message,'checked_at':stamp}

