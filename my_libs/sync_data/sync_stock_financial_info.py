from ..config_loader import get_config
from ..tushare_proxy import TushareProxy
from ..postgres_jdbc_writer import PostgresJdbcWriter

def sync_financial_stocks():
    # 1. 从数据库读取所有股票信息（code）
    # 2. 依次调用get_stock_financial_income
    return

def get_stock_financial_income(ts_code: str):
    config = get_config()
    
    # 1. 拿到 Tushare 接口
    pro = TushareProxy.get_pro_api()
    
    # 2. 只获取合并报表
    df = pro.income(ts_code=ts_code, report_type='1',
                   fields='ts_code,end_date,report_type,comp_type,end_type,revenue,n_income_attr_p,basic_eps,diluted_eps,update_flag')

    if df.empty:
        return "No data found"

    writer = PostgresJdbcWriter(schema=config['db_schema'])

    df_filtered = df.query("update_flag != '0'")

    result = writer.write_dataframe(
        df_filtered, 
        table="stock_financial_income", 
        conflict_cols=["ts_code","end_date"], 
        use_copy=False
    )
    return result