import tushare as ts
from .config_loader import get_config

class TushareProxy:
    @classmethod
    def get_pro_api(cls):
        config = get_config()
        token = config.get("tushare_api_token")
        if not token:
            raise ValueError("未在 .env 中找到 Tushare API Token！")
        
        ts.set_token(token)
        return ts.pro_api()