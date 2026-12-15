"""Optional model calls with one request at a time and sanitized status."""
import threading
from model_api.config import ModelSettings
from model_api.client import respond, stamp


class ModelService:
    def __init__(self, config_path):
        self.settings = ModelSettings(config_path)
        self.lock = threading.Lock()

    def test_connection(self):
        if not self.lock.acquire(blocking=False):
            raise ValueError('已有一个模型请求正在进行，请等待完成后再试。')
        settings=None
        try:
            settings,key=self.settings.credentials()
            result=respond(settings,key)
            self.settings.mark('ok','短文本连接测试成功。',stamp(),settings)
            return dict(result,settings=self.settings.public())
        except ValueError as error:
            if settings is not None:self.settings.mark('error',str(error),stamp(),settings)
            raise
        finally:
            self.lock.release()
