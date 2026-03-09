import logging
from typing import Optional

import pandas as pd

from ..config_loader import get_config
from ..tushare_proxy import TushareProxy
from ..postgres_jdbc_writer import PostgresJdbcWriter
from ..postgres_jdbc_read import PostgresJdbcRead

logger = logging.getLogger(__name__)


def sync_stock_daily_price(
    ts_code: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None
) -> dict:
    """同步 A 股股票日线行情数据
    
    Args:
        ts_code: 股票代码，如 '000001.SZ'。为 None 时同步所有股票
        start_date: 开始日期 YYYYMMDD，默认同步最近 30 天
        end_date: 结束日期 YYYYMMDD，默认为今天
        
    Returns:
        包含写入统计信息的字典
    """
    config = get_config()
    pro = TushareProxy.get_pro_api()
    writer = PostgresJdbcWriter(schema=config['db_schema'])
    read = PostgresJdbcRead(schema=config['db_schema'])
    
    # 默认日期范围：最近 30 天
    from datetime import datetime, timedelta
    if end_date is None:
        end_date = datetime.now().strftime('%Y%m%d')
    if start_date is None:
        start_date = (datetime.now() - timedelta(days=30)).strftime('%Y%m%d')
    
    # 如果未指定股票代码，则获取所有股票
    if ts_code is None:
        logger.info("📡 获取股票列表...")
        companies = read.query_to_df("SELECT ts_code FROM stock_basic")
        ts_codes = companies['ts_code'].to_list()
        logger.info("共找到 %d 只股票", len(ts_codes))
    else:
        ts_codes = [ts_code]
    
    total_stocks = len(ts_codes)
    succeeded = 0
    failed = 0
    
    logger.info("开始同步 %d 只股票的日线数据 (%s ~ %s)", total_stocks, start_date, end_date)
    
    for idx, code in enumerate(ts_codes, start=1):
        logger.info("[%d/%d] 获取 %s 的日线数据", idx, total_stocks, code)
        
        df = get_stock_daily_data(pro, code, start_date, end_date)
        
        if df.empty:
            logger.warning("股票 %s 无数据", code)
            failed += 1
            continue
        
        result = writer.write_dataframe(
            df,
            table="stock_daily_price",
            conflict_cols=["ts_code", "trade_date"],
            use_copy=False
        )
        
        succeeded += result.get('succeeded', 0)
        logger.debug("写入结果：%s", result)
    
    summary = {
        "total_stocks": total_stocks,
        "succeeded": succeeded,
        "failed": failed
    }
    logger.info("同步完成：%s", summary)
    return summary


def get_stock_daily_data(
    pro,
    ts_code: str,
    start_date: str,
    end_date: str
) -> pd.DataFrame:
    """获取单只股票的日线行情数据
    
    Args:
        pro: Tushare pro_api 实例
        ts_code: 股票代码
        start_date: 开始日期 YYYYMMDD
        end_date: 结束日期 YYYYMMDD
        
    Returns:
        包含日线数据的 DataFrame
    """
    try:
        df = pro.daily(
            ts_code=ts_code,
            start_date=start_date,
            end_date=end_date
        )
        
        if not df.empty:
            logger.debug("获取 %s 共 %d 行数据", ts_code, len(df))
        else:
            logger.debug("股票 %s 无数据", ts_code)
        
        return df
    
    except Exception as e:
        logger.error("获取 %s 日线数据失败：%s", ts_code, str(e))
        return pd.DataFrame()


if __name__ == "__main__":
    import sys
    logging.basicConfig(level=logging.INFO)
    
    # 支持命令行参数：python sync_stock_daily_price.py [ts_code] [start_date] [end_date]
    ts_code = sys.argv[1] if len(sys.argv) > 1 else None
    start_date = sys.argv[2] if len(sys.argv) > 2 else None
    end_date = sys.argv[3] if len(sys.argv) > 3 else None
    
    sync_stock_daily_price(ts_code=ts_code, start_date=start_date, end_date=end_date)
