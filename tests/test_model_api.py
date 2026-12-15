"""Offline API integration checks; no external model calls or real keys."""
from pathlib import Path
import importlib.util, io, json, os, socket, sys, tempfile, types, unittest
from unittest.mock import patch
from urllib.error import HTTPError,URLError
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'src'))
from model_api.config import ModelSettings,validate_settings,normalize_url,DEFAULT
from model_api.client import respond,validate_destination,NoRedirect,TEST_PROMPT
spec=importlib.util.spec_from_file_location('model_test_app',ROOT/'src/app.py')
app=importlib.util.module_from_spec(spec);spec.loader.exec_module(app)
TEST_ROOT=ROOT/'runtime/tests/model_api';TEST_ROOT.mkdir(parents=True,exist_ok=True)
def work_temp():
    temp=tempfile.TemporaryDirectory(dir=TEST_ROOT)
    assert Path(temp.name).resolve().is_relative_to(TEST_ROOT.resolve())
    return temp
KEY='test-only-not-a-provider-credential'
def settings(**extra):
    return dict(DEFAULT,model='test-model',**extra)
class Response:
    def __init__(self,value,raw=False):self.value=value if raw else json.dumps(value).encode()
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def read(self,count):return self.value[:count]
class Opener:
    def __init__(self,value=None,error=None):self.value=value;self.error=error;self.requests=[]
    def open(self,request,timeout):
        self.requests.append((request,timeout))
        if self.error:raise self.error
        return Response(self.value)
class TestSettings(unittest.TestCase):
    def test_session_and_secret_binding(self):
        with work_temp() as tmp:
            path=Path(tmp)/'model.json';store=ModelSettings(path)
            self.assertFalse(store.public()['has_key'])
            store.save(dict(settings(),api_key=KEY,remember_key=False))
            self.assertNotIn(KEY,path.read_text())
            self.assertNotIn(KEY,json.dumps(store.public()))
            self.assertEqual(store.credentials()[1],KEY)
            store.save(dict(settings(),api_key=''))
            self.assertEqual(store.credentials()[1],KEY)
            self.assertFalse(ModelSettings(path).public()['has_key'])
            with self.assertRaises(ValueError):
                store.save(dict(settings(),base_url='https://another.example/v1',api_key=''))
            store.clear();self.assertFalse(path.exists());self.assertFalse(store.public()['has_key'])
    @unittest.skipUnless(os.name=='nt','Windows DPAPI only')
    def test_actual_windows_encryption_roundtrip(self):
        with work_temp() as tmp:
            path=Path(tmp)/'model.json';store=ModelSettings(path)
            store.save(dict(settings(),api_key=KEY,remember_key=True))
            self.assertNotIn(KEY,path.read_text())
            other=ModelSettings(path);self.assertEqual(other.credentials()[1],KEY)
            self.assertEqual(other.public()['key_storage'],'windows_dpapi')
            other.save(dict(settings(),api_key='',remember_key=False))
            self.assertIsNone(json.loads(path.read_text())['protected_key'])
            self.assertFalse(ModelSettings(path).public()['has_key'])
    def test_invalid_configuration(self):
        for value in ['http://example.com/v1','https://user:pw@example.com','https://example.com/v1?x=1',
                      'https://example.com/v1#key','https://example.com:8443/v1','https://{workspace}.example.com/v1',
                      'https://example.com/v1/chat/completions']:
            with self.subTest(value=value),self.assertRaises(ValueError):normalize_url(value)
        for extra in [dict(model=''),dict(protocol='messages'),dict(timeout_seconds=True),dict(max_output_tokens=99999)]:
            value=settings();value.update(extra)
            with self.assertRaises(ValueError):validate_settings(value)
    def test_private_networks_rejected(self):
        for address in ['127.0.0.1','10.0.0.2','169.254.169.254','::1']:
            with patch('model_api.client.socket.getaddrinfo',return_value=[(socket.AF_INET,socket.SOCK_STREAM,6,'',(address,443))]):
                with self.assertRaises(ValueError):validate_destination('https://example.com/v1')
        with patch('model_api.client.socket.getaddrinfo',return_value=[(socket.AF_INET,socket.SOCK_STREAM,6,'',('1.1.1.1',443))]):
            validate_destination('https://example.com/v1')
class TestRequests(unittest.TestCase):
    def test_chat_sends_a_fixed_text_only_request(self):
        opener=Opener({'model':'test-returned-model','choices':[{'message':{'content':'连接成功'}}],'usage':{'total_tokens':8,'other':'ignore'}})
        result=respond(settings(),KEY,opener=opener,check_destination=False)
        request,timeout=opener.requests[0];payload=json.loads(request.data)
        self.assertTrue(request.full_url.endswith('/chat/completions'))
        self.assertEqual(request.get_header('Authorization'),'Bearer '+KEY)
        self.assertEqual(payload['messages'],[{'role':'user','content':TEST_PROMPT}])
        self.assertEqual(result['answer'],'连接成功');self.assertEqual(result['usage'],{'total_tokens':8})
    def test_responses_roundtrip(self):
        s=settings();s.update(protocol='responses',provider='openai')
        opener=Opener({'model':'test','output':[{'type':'message','content':[{'type':'output_text','text':'正常'}]}]})
        result=respond(s,KEY,opener=opener,check_destination=False)
        payload=json.loads(opener.requests[0][0].data)
        self.assertTrue(opener.requests[0][0].full_url.endswith('/responses'))
        self.assertEqual(payload['input'],[{'role':'user','content':[{'type':'input_text','text':TEST_PROMPT}]}])
        self.assertFalse(payload['store']);self.assertEqual(result['answer'],'正常')
    def test_secret_and_upstream_errors_are_not_echoed(self):
        good=Opener({'choices':[{'message':{'content':'unexpected '+KEY}}]})
        self.assertNotIn(KEY,respond(settings(),KEY,opener=good,check_destination=False)['answer'])
        for code in [400,401,403,404,429,500,307]:
            error=HTTPError('https://example.com',code,'hidden '+KEY,{},io.BytesIO(KEY.encode()))
            with self.assertRaises(ValueError) as seen:
                respond(settings(),KEY,opener=Opener(error=error),check_destination=False)
            self.assertNotIn(KEY,str(seen.exception));self.assertIn(str(code),str(seen.exception))
        self.assertIsNone(NoRedirect().redirect_request(None,None,302,'',{},'https://other.example'))
    def test_empty_response_and_timeout(self):
        with self.assertRaises(ValueError):respond(settings(),KEY,opener=Opener({'choices':[]}),check_destination=False)
        with self.assertRaises(ValueError):respond(settings(),KEY,opener=Opener(error=URLError('hidden '+KEY)),check_destination=False)
class TestRoutes(unittest.TestCase):
    def setUp(self):
        self.tmp=work_temp();self.state=app.State(Path(self.tmp.name))
    def tearDown(self):self.tmp.cleanup()
    def route(self,path,payload=None,token=True,origin=None,host='127.0.0.1'):
        h=object.__new__(app.Handler);h.path=path;h.server=types.SimpleNamespace(state=self.state,server_port=8892)
        h.headers={'Host':host}
        if token:h.headers['X-App-Token']=self.state.token
        if origin:h.headers['Origin']=origin
        seen={};h.reply=lambda value,status=200:seen.update(status=status,value=value)
        h.file=lambda path,download=False:seen.update(file=str(path),exists=Path(path).is_file())
        if payload is None:h.do_GET()
        else:
            raw=json.dumps(payload).encode();h.rfile=io.BytesIO(raw);h.headers['Content-Length']=str(len(raw));h.do_POST()
        return seen
    def test_config_routes_and_no_key_export(self):
        for path in ['/','/extract','/model-api','/assets/model-api.js']:
            self.assertTrue(self.route(path)['exists'])
        self.assertEqual(self.route('/api/model/settings',token=False)['status'],403)
        self.assertEqual(self.route('/api/model/settings',dict(settings(),api_key=KEY),token=False)['status'],403)
        self.assertEqual(self.route('/api/model/settings',dict(settings(),api_key=KEY),origin='https://foreign.example')['status'],403)
        seen=self.route('/api/model/settings',dict(settings(),api_key=KEY))
        self.assertEqual(seen['status'],200);self.assertNotIn(KEY,json.dumps(seen))
        for path in ['/runtime/private/model_api.json','/view/runtime/private/model_api.json','/view/../runtime/private/model_api.json']:
            self.assertEqual(self.route(path)['status'],404)
        self.assertEqual(self.route('/api/model/clear',{})['value']['has_key'],False)
    def test_removed_trial_route_does_not_call_provider(self):
        self.state.model_api.save(dict(settings(),api_key=KEY))
        with patch('services.model_service.respond') as send:
            removed=self.route('/api/model/message',{'prompt':'Trial question','image':{'data':'dGVzdA=='}})
            self.assertEqual(removed['status'],404)
            send.assert_not_called()
    def test_test_route_and_pending_guard(self):
        self.state.model_api.save(dict(settings(),api_key=KEY))
        result={'answer':'连接成功','model':'test','usage':{},'elapsed_ms':1}
        with patch('services.model_service.respond',return_value=result) as send:
            seen=self.route('/api/model/test',{'prompt':'Extra text','image':{'data':'dGVzdA=='}})
            self.assertEqual(seen['status'],200)
            send.assert_called_once_with(self.state.model_api.credentials()[0],KEY)
            self.assertEqual(seen['value']['settings']['connection']['state'],'ok')
        self.state.model_lock.acquire()
        try:self.assertEqual(self.route('/api/model/test',{})['status'],400)
        finally:self.state.model_lock.release()
        with patch('services.model_service.respond',side_effect=ValueError('API 返回 HTTP 401')):
            self.assertEqual(self.route('/api/model/test',{})['status'],400)
            self.assertEqual(self.state.model_api.public()['connection']['state'],'error')
if __name__=='__main__':unittest.main(verbosity=2)
