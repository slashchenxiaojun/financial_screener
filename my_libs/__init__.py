# my_libs/__init__.py

from .config_loader import get_config
from .tushare_proxy import TushareProxy

# 如果你想让 main 也能直接调同步功能，也可以加上：
from .sync_data.sync_stock_basic_info import sync_all_stocks
