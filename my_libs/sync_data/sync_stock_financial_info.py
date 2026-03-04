from ..config_loader import get_config
from ..tushare_proxy import TushareProxy
from ..postgres_jdbc_writer import PostgresJdbcWriter

def sync_financial_stocks():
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

def get_stock_financial_income(proxy: DataApi, ts_code: str) -> pd.DataFrame:
    try:
        # 只获取合并报表
        df = proxy.income(ts_code=ts_code, report_type='1',
                   fields='ts_code,end_date,report_type,comp_type,end_type,revenue,n_income_attr_p,basic_eps,diluted_eps,update_flag')

        # 调试信息改为日志输出 (控制台只显示简略信息)
        if not df.empty:
            print(f"Got {len(df)} rows")
        else:
            print("Empty data")

        return df

    except Exception as e:
        # 错误处理优化 (区分异常类型)
        error_msg = f"Failed on : {str(e)}"
        print(error_msg)
        return pd.DataFrame()  # 返回空DataFrame保持类型一致


if __name__ == "__main__":
    from PostgresJdbcRead import PostgresJdbcRead
    from PostgresJdbcWriter import PostgresJdbcWriter
    import os

    load_dotenv()
    schema = os.getenv("DB_SCHEMA", "public")
    read = PostgresJdbcRead(schema)
    writer = PostgresJdbcWriter(schema)
    tp = TushareProxy.create_new_proxy()
    companies = read.query_to_df("SELECT ts_code, symbol, name, area, industry, market FROM tushare.stock_basic")
    # 将列转换为列表，然后遍历
    for ts_code in companies['ts_code'].to_list():
        df = get_stock_financial_income(tp, ts_code)
        df_filtered = df.query("update_flag != '0'")
        result = writer.write_dataframe(df_filtered, table="stock_financial_income", conflict_cols=["ts_code","end_date"], use_copy=False)
        print("Result:", result)
