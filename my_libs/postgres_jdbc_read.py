# PostgresJdbcRead.py
"""
PostgresJdbcRead - PostgreSQL 读取工具类（基于 JdbcConnectPool）

功能：
- query_to_df: 将 SQL 查询结果读为 pandas.DataFrame（一次性）
- query_iter_df: 以 chunk 方式迭代返回 DataFrame（适合中等量数据）
- stream_query: 使用 server-side cursor（named cursor）逐批 fetchmany 返回原生行
- fetch_one / fetch_all: 返回单行或全部元组
- count: 查询计数
- get_latest_by_ts_code: 示例工具方法（按 ts_code 获取最近 N 行）

依赖：
- pandas
- psycopg2
- 你的 JdbcConnectPool（需提供 initialize_pool() 和 get_connection() 上下文管理器）
"""

import logging
from typing import Optional, Iterable, List, Tuple, Any, Generator, Dict

import pandas as pd
from psycopg2 import sql

from .jdbc_connect_pool import JdbcConnectPool

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


class PostgresJdbcRead:
    def __init__(self, schema: Optional[str] = None):
        """
        初始化读取器

        Args:
            schema: 可选的默认 schema（不影响 SQL 内容，但用作日志/示例）
        """
        self.schema = schema
        try:
            JdbcConnectPool.initialize_pool()
        except Exception:
            logger.debug("JdbcConnectPool initialization deferred to first use.")

    def query_to_df(self, query: str, params: Optional[Tuple[Any, ...]] = None, index_col: Optional[str] = None,
                    parse_dates: Optional[List[str]] = None) -> pd.DataFrame:
        """
        把 SQL 查询结果读入 pandas.DataFrame（一次性加载到内存）

        Args:
            query: SQL 语句（可以包含 %s 占位符）
            params: SQL 参数元组
            index_col: 传给 pandas.read_sql_query 的 index_col（可选）
            parse_dates: 需要解析为日期的列名列表（可选）

        Returns:
            pandas.DataFrame
        """
        JdbcConnectPool.initialize_pool()
        try:
            with JdbcConnectPool.get_connection() as conn:
                # pandas 可以直接使用 psycopg2 connection
                df = pd.read_sql_query(sql=query, con=conn, params=params, index_col=index_col, parse_dates=parse_dates)
                logger.info("query_to_df: fetched %d rows", len(df))
                return df
        except Exception as e:
            logger.exception("query_to_df failed: %s", e)
            raise

    def query_iter_df(self, query: str, params: Optional[Tuple[Any, ...]] = None,
                      chunksize: int = 10000, parse_dates: Optional[List[str]] = None) -> Iterable[pd.DataFrame]:
        """
        以 chunksize 分块迭代返回 pandas.DataFrame（适合中等到大数据集）
        使用 pandas.read_sql_query 的 iterator 模式。

        Yields:
            pandas.DataFrame 每个 chunk
        """
        JdbcConnectPool.initialize_pool()
        try:
            with JdbcConnectPool.get_connection() as conn:
                # 使用 pandas 的 iterator
                iter_df = pd.read_sql_query(sql=query, con=conn, params=params, chunksize=chunksize,
                                            parse_dates=parse_dates)
                for chunk in iter_df:
                    logger.info("query_iter_df: yielded chunk with %d rows", len(chunk))
                    yield chunk
        except Exception as e:
            logger.exception("query_iter_df failed: %s", e)
            raise

    def stream_query(self, query: str, params: Optional[Tuple[Any, ...]] = None,
                     fetch_size: int = 1000) -> Generator[Tuple[Any, ...], None, None]:
        """
        使用 server-side 命名游标逐批读取（适合非常大的结果集，避免一次性占用大量内存）。

        Args:
            query: SQL 字符串，使用 %s 参数占位
            params: 参数元组
            fetch_size: 每次 fetchmany 的行数

        Yields:
            单行 tuple（原生 DB 行）
        """
        JdbcConnectPool.initialize_pool()
        # 注意：psycopg2 的命名游标在同一个连接会话中有效
        try:
            with JdbcConnectPool.get_connection() as conn:
                # 创建 server-side cursor（命名）
                cur_name = f"stream_cursor_{id(conn)}"
                cur = conn.cursor(name=cur_name)
                # 执行查询（参数化以避免注入）
                if params:
                    cur.execute(query, params)
                else:
                    cur.execute(query)
                while True:
                    rows = cur.fetchmany(fetch_size)
                    if not rows:
                        break
                    for r in rows:
                        yield r
                # 关闭 cursor（with conn 会在退出时回收，但这里主动关闭）
                try:
                    cur.close()
                except Exception:
                    logger.debug("stream_query: cursor close failed", exc_info=True)
        except Exception as e:
            logger.exception("stream_query failed: %s", e)
            raise

    def fetch_one(self, query: str, params: Optional[Tuple[Any, ...]] = None) -> Optional[Tuple[Any, ...]]:
        """
        执行查询并返回第一行（tuple）或 None
        """
        JdbcConnectPool.initialize_pool()
        try:
            with JdbcConnectPool.get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(query, params or ())
                    row = cur.fetchone()
                    return row
        except Exception as e:
            logger.exception("fetch_one failed: %s", e)
            raise

    def fetch_all(self, query: str, params: Optional[Tuple[Any, ...]] = None) -> List[Tuple[Any, ...]]:
        """
        执行查询并返回全部行（慎用，结果会一次性加载）
        """
        JdbcConnectPool.initialize_pool()
        try:
            with JdbcConnectPool.get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(query, params or ())
                    rows = cur.fetchall()
                    return rows
        except Exception as e:
            logger.exception("fetch_all failed: %s", e)
            raise

    def execute_sql(self, sql_text: str, params: Optional[Tuple[Any, ...]] = None) -> int:
        """
        执行非查询 SQL（如 UPDATE/DELETE/DDL），并返回受影响行数（如适用）
        """
        JdbcConnectPool.initialize_pool()
        try:
            with JdbcConnectPool.get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(sql_text, params or ())
                    # commit is handled by get_connection context (but ensure commit)
                    conn.commit()
                    rowcount = cur.rowcount if cur.rowcount is not None else 0
                    return rowcount
        except Exception as e:
            logger.exception("execute_sql failed: %s", e)
            raise

    def count(self, table: str, where_clause: Optional[str] = None, params: Optional[Tuple[Any, ...]] = None) -> int:
        """
        快速计数 helper: SELECT COUNT(1) FROM table [WHERE ...]
        注意: where_clause 需自己提供安全的占位符 %s 而非直接拼接不受信任内容
        """
        JdbcConnectPool.initialize_pool()
        try:
            stmt = f"SELECT COUNT(1) FROM {table}"
            if where_clause:
                stmt = f"{stmt} WHERE {where_clause}"
            with JdbcConnectPool.get_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(stmt, params or ())
                    cnt = cur.fetchone()[0]
                    return int(cnt)
        except Exception as e:
            logger.exception("count failed: %s", e)
            raise




# 如果直接运行此文件，做一个简单示例（用于手动测试）
if __name__ == "__main__":
    import os
    from dotenv import load_dotenv

    load_dotenv()
    logging.basicConfig(level=logging.INFO)

    # 简单演示（确保 JdbcConnectPool 能初始化）
    reader = PostgresJdbcRead(schema=os.getenv("DB_SCHEMA", "tushare"))

    # 示例 1: 小范围查询到 DataFrame
    try:
        df = reader.query_to_df(
            "SELECT ts_code, end_date, revenue FROM tushare.stock_financial_income WHERE report_type = %s LIMIT 5",
            params=(1,))
        print(df)
    except Exception as e:
        print("query_to_df demo failed:", e)


