from ..config_loader import get_config
from ..tushare_proxy import TushareProxy
from ..postgres_jdbc_writer import PostgresJdbcWriter

def sync_all_stocks():
    config = get_config()
    
    # 1. 拿到 Tushare 接口
    pro = TushareProxy.get_pro_api()
    
    # 2. 抓取数据
    print("📡 正在抓取股票列表...")
    df = pro.stock_basic(list_status='L', fields='ts_code,symbol,name,area,industry,fullname,cnspell,market')
    
    if df.empty:
        return "No data found"

    # 3. 写入数据库
    # 直接从配置里拿 schema，如果没有会自动使用我们 loader 里的默认值 'public'
    writer = PostgresJdbcWriter(schema=config['db_schema'])
    
    result = writer.write_dataframe(
        df, 
        table="stock_basic", 
        conflict_cols=["ts_code"], 
        use_copy=False
    )
    return result