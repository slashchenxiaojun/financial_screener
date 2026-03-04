# PostgresJdbcWriter.py
"""
PostgresJdbcWriter - 通用的 DataFrame -> PostgreSQL 批量写入工具类

依赖:
    - pandas
    - psycopg2
    - JdbcConnectPool (你已有的连接池工具，需包含 initialize_pool() 和 get_connection() 上下文管理器)

示例:
    from PostgresJdbcWriter import PostgresJdbcWriter
    writer = PostgresJdbcWriter(schema='tushare')
    res = writer.write_dataframe(df,
                                table='stock_basic',
                                conflict_cols=['ts_code'],
                                batch_size=1000,
                                use_copy=False)
"""

import io
import math
import time
import logging
from typing import List, Optional, Dict, Any

import pandas as pd
from psycopg2 import sql, extras

# 假定 JdbcConnectPool 在项目路径可导入
from .jdbc_connect_pool import JdbcConnectPool

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


class PostgresJdbcWriter:
    def __init__(self,
                 schema: Optional[str] = None,
                 default_batch_size: int = 1000,
                 max_retries: int = 3,
                 retry_backoff: float = 1.0):
        """
        初始化 writer

        Args:
            schema: 默认 schema（例如 'tushare'），写 SQL 时会优先使用该 schema
            default_batch_size: execute_batch 的默认批次大小
            max_retries: 写入失败时每批最多重试次数
            retry_backoff: 初始退避秒数，后续指数增加
        """
        self.schema = schema
        self.default_batch_size = default_batch_size
        self.max_retries = max_retries
        self.retry_backoff = retry_backoff

        # ensure pool init lazy
        try:
            JdbcConnectPool.initialize_pool()
        except Exception:
            # 不强制在构造时报错，延迟到实际执行时抛出
            logger.debug("JdbcConnectPool initialization deferred or failed here; will attempt on use.")

    @staticmethod
    def _normalize_row_values(row: pd.Series, cols: List[str]) -> tuple:
        """把 row 中的 NaN 转为 None，并按 cols 顺序返回 tuple"""
        vals = []
        for c in cols:
            v = row.get(c, None)
            if pd.isna(v):
                vals.append(None)
            else:
                vals.append(v)
        return tuple(vals)

    def write_dataframe(self,
                        df: pd.DataFrame,
                        table: str,
                        schema: Optional[str] = None,
                        columns: Optional[List[str]] = None,
                        conflict_cols: Optional[List[str]] = None,
                        update_cols: Optional[List[str]] = None,
                        batch_size: Optional[int] = None,
                        use_copy: bool = False,
                        enable_temp_merge: bool = True) -> Dict[str, Any]:
        """
        将 DataFrame 写入目标表（通用方法）。

        Args:
            df: pandas.DataFrame，列名应与目标表列一致（或通过 columns 指定列顺序）
            table: 目标表名（不含 schema）
            schema: 覆盖实例级 schema（如果 None 则使用构造函数的 schema）
            columns: 指定列顺序（list）；如果 None，将使用 df.columns 的顺序
            conflict_cols: 用于 upsert 的冲突列（例如 ['ts_code']），若 None 则使用 DO NOTHING（如果 use_copy=True 会失效）
            update_cols: 在 upsert 时要更新的列（若 None，则默认更新 conflict 列以外的所有列）
            batch_size: 分批大小（覆盖默认）
            use_copy: 是否使用 COPY 路径（快速插入，不直接支持 upsert）
            enable_temp_merge: 当 use_copy=True 且 conflict_cols 指定时，是否使用临时表+COPY+MERGE 流程（推荐开启）
        Returns:
            dict: {'attempted': int, 'succeeded': int, 'failed_batches': list}
        """
        if not isinstance(df, pd.DataFrame):
            raise ValueError("df must be a pandas.DataFrame")

        if df.empty:
            logger.info("Empty dataframe, nothing to write.")
            return {"attempted": 0, "succeeded": 0, "failed_batches": []}

        schema = schema if schema is not None else self.schema
        batch_size = batch_size or self.default_batch_size

        # 选择列
        if columns is None:
            cols = list(df.columns)
        else:
            missing = [c for c in columns if c not in df.columns]
            if missing:
                raise ValueError(f"Columns specified but missing in dataframe: {missing}")
            cols = columns

        total = len(df)
        logger.info("Preparing to write %d rows into %s.%s", total, schema or 'public', table)

        # 如果使用 COPY 且需要冲突处理，尝试临时表合并
        if use_copy and conflict_cols and enable_temp_merge:
            logger.info("use_copy + conflict_cols detected: will use temp COPY -> merge flow")
            return self._copy_then_merge(df, table, schema, cols, conflict_cols, update_cols, batch_size=batch_size)

        if use_copy and not conflict_cols:
            # 直接 COPY（最快）
            try:
                return self._copy_path(df, table, schema, cols, copy_buffer_size=batch_size * 10)
            except Exception as e:
                logger.exception("COPY path failed, falling back to execute_batch: %s", e)
                # fallthrough to execute_batch

        # 默认走 execute_batch（支持 upsert）
        return self._execute_batch_path(df, table, schema, cols, conflict_cols, update_cols, batch_size=batch_size)

    def _copy_path(self, df: pd.DataFrame, table: str, schema: Optional[str], cols: List[str], copy_buffer_size: int = 100000) -> Dict[str, Any]:
        """
        使用 COPY FROM STDIN 路径进行快速批量写入（不支持 upsert）
        """
        JdbcConnectPool.initialize_pool()
        total_rows = len(df)
        attempted = 0
        succeeded = 0
        failed_batches = []

        # prepare copy SQL using psycopg2.sql
        col_idents = [sql.Identifier(c) for c in cols]

        try:
            with JdbcConnectPool.get_connection() as conn:
                cur = conn.cursor()
                # build qualified table name
                if schema:
                    table_sql = sql.SQL("{}.{}").format(sql.Identifier(schema), sql.Identifier(table))
                else:
                    table_sql = sql.Identifier(table)
                copy_sql = sql.SQL("COPY {table} ({cols}) FROM STDIN WITH (FORMAT csv)").format(
                    table=table_sql,
                    cols=sql.SQL(", ").join(col_idents)
                ).as_string(conn)

                buf = io.StringIO()
                batch_count = 0
                for idx, row in enumerate(df.itertuples(index=False, name=None), start=1):
                    # row is a tuple in df column order
                    # convert values: None -> empty field; escape quotes by doubling
                    csv_fields = []
                    for v in row:
                        if v is None or (isinstance(v, float) and pd.isna(v)):
                            csv_fields.append('')
                        else:
                            s = str(v).replace('"', '""')
                            csv_fields.append(f'"{s}"')
                    buf.write(",".join(csv_fields) + "\n")
                    if idx % copy_buffer_size == 0:
                        buf.seek(0)
                        cur.copy_expert(copy_sql, buf)
                        conn.commit()
                        buf.close()
                        buf = io.StringIO()
                        batch_count += 1
                        logger.info("COPY committed chunk %d (rows up to %d)", batch_count, idx)

                # flush remaining
                buf.seek(0)
                cur.copy_expert(copy_sql, buf)
                conn.commit()
                buf.close()
                succeeded = total_rows
                attempted = total_rows
                cur.close()
                logger.info("COPY finished for %d rows into %s.%s", total_rows, schema or 'public', table)
                return {"attempted": attempted, "succeeded": succeeded, "failed_batches": failed_batches}
        except Exception as e:
            logger.exception("COPY path error: %s", e)
            raise

    def _execute_batch_path(self,
                            df: pd.DataFrame,
                            table: str,
                            schema: Optional[str],
                            cols: List[str],
                            conflict_cols: Optional[List[str]],
                            update_cols: Optional[List[str]],
                            batch_size: int) -> Dict[str, Any]:
        """
        使用 psycopg2.extras.execute_batch 的通用 upsert/insert 路径
        """
        JdbcConnectPool.initialize_pool()
        total_rows = len(df)
        num_batches = math.ceil(total_rows / batch_size)
        attempted = 0
        succeeded = 0
        failed_batches = []

        # Prepare SQL
        cols_ident = [sql.Identifier(c) for c in cols]
        cols_sql = sql.SQL(", ").join(cols_ident)
        values_placeholders = sql.SQL(", ").join(sql.Placeholder() * len(cols))

        # determine ON CONFLICT clause
        if conflict_cols:
            if update_cols is None:
                update_cols = [c for c in cols if c not in conflict_cols]
            if not update_cols:
                on_conflict_sql = sql.SQL("ON CONFLICT ({conflict}) DO NOTHING").format(
                    conflict=sql.SQL(", ").join([sql.Identifier(c) for c in conflict_cols])
                )
            else:
                set_sql = sql.SQL(", ").join(
                    sql.SQL("{} = EXCLUDED.{}").format(sql.Identifier(c), sql.Identifier(c)) for c in update_cols
                )
                on_conflict_sql = sql.SQL("ON CONFLICT ({conflict}) DO UPDATE SET {setcols}").format(
                    conflict=sql.SQL(", ").join([sql.Identifier(c) for c in conflict_cols]),
                    setcols=set_sql
                )
        else:
            on_conflict_sql = sql.SQL("ON CONFLICT DO NOTHING")

        # build full insert sql (as a psycopg2.sql object)
        full_table = (sql.SQL("{}.{}").format(sql.Identifier(schema), sql.Identifier(table)) if schema else sql.Identifier(table))
        insert_sql_obj = sql.SQL("INSERT INTO {table} ({cols}) VALUES ({vals}) {on_conflict}").format(
            table=full_table,
            cols=cols_sql,
            vals=values_placeholders,
            on_conflict=on_conflict_sql
        )

        # convert rows
        params = []
        for _, row in df.iterrows():
            params.append(self._normalize_row_values(row, cols))

        for batch_idx in range(num_batches):
            start = batch_idx * batch_size
            end = min(start + batch_size, total_rows)
            batch = params[start:end]
            attempt = 0
            while attempt <= self.max_retries:
                try:
                    with JdbcConnectPool.get_connection() as conn:
                        cur = conn.cursor()
                        # execute_batch expects a SQL string, so convert with as_string(conn)
                        sql_text = insert_sql_obj.as_string(conn)
                        logger.info(sql_text)
                        extras.execute_batch(cur, sql_text, batch, page_size=batch_size)
                        conn.commit()
                        cur.close()
                    succeeded += len(batch)
                    attempted += len(batch)
                    logger.info("Committed batch %d/%d (rows %d)", batch_idx + 1, num_batches, len(batch))
                    break
                except Exception as e:
                    attempt += 1
                    logger.exception("Batch %d failed on attempt %d/%d: %s", batch_idx + 1, attempt, self.max_retries, e)
                    if attempt > self.max_retries:
                        failed_batches.append({"batch_index": batch_idx, "start": start, "end": end, "error": str(e)})
                        # 继续处理后续批次以尽可能多写入
                        break
                    sleep_for = self.retry_backoff * (2 ** (attempt - 1))
                    time.sleep(sleep_for)

        attempted = succeeded + sum(b['end'] - b['start'] for b in failed_batches)
        return {"attempted": attempted, "succeeded": succeeded, "failed_batches": failed_batches}

    def _copy_then_merge(self,
                         df: pd.DataFrame,
                         table: str,
                         schema: Optional[str],
                         cols: List[str],
                         conflict_cols: List[str],
                         update_cols: Optional[List[str]],
                         batch_size: int = 1000) -> Dict[str, Any]:
        """
        临时表流程：创建临时表 -> COPY 导入 -> MERGE(INSERT ... ON CONFLICT UPDATE) 到目标表 -> drop 临时表
        适用于大批量 upsert（性能优于 execute_batch）
        """
        JdbcConnectPool.initialize_pool()
        total_rows = len(df)
        attempted = 0
        succeeded = 0
        failed_batches = []

        temp_table = f"temp_upsert_{int(time.time() * 1000)}"
        full_temp = f"{schema}.{temp_table}" if schema else temp_table
        logger.info("Creating temp table %s for MERGE", full_temp)

        # SQL strings (we'll build using psycopg2.sql where needed)
        try:
            with JdbcConnectPool.get_connection() as conn:
                cur = conn.cursor()
                # 1) 创建临时表结构（按目标表结构复制）
                create_tmp_sql = sql.SQL("CREATE TEMP TABLE {temp} (LIKE {target} INCLUDING ALL)").format(
                    temp=sql.Identifier(temp_table),
                    target=(sql.SQL("{}.{}").format(sql.Identifier(schema), sql.Identifier(table)) if schema else sql.Identifier(table))
                ).as_string(conn)
                cur.execute(create_tmp_sql)
                conn.commit()

                # 2) COPY 到临时表
                # Build copy into temp
                col_names = ",".join([f'"{c}"' for c in cols])
                copy_sql = sql.SQL("COPY {temp} ({cols}) FROM STDIN WITH (FORMAT csv)").format(
                    temp=sql.Identifier(temp_table),
                    cols=sql.SQL(", ").join([sql.Identifier(c) for c in cols])
                ).as_string(conn)

                buf = io.StringIO()
                for idx, row in enumerate(df.itertuples(index=False, name=None), start=1):
                    csv_fields = []
                    for v in row:
                        if v is None or (isinstance(v, float) and pd.isna(v)):
                            csv_fields.append('')
                        else:
                            s = str(v).replace('"', '""')
                            csv_fields.append(f'"{s}"')
                    buf.write(",".join(csv_fields) + "\n")
                buf.seek(0)
                cur.copy_expert(copy_sql, buf)
                conn.commit()

                # 3) MERGE: 把临时表并入目标表
                if update_cols is None:
                    update_cols = [c for c in cols if c not in conflict_cols]
                # build insert ... select ... on conflict ...
                cols_ident = [sql.Identifier(c) for c in cols]
                cols_sql = sql.SQL(", ").join(cols_ident)
                select_cols = sql.SQL(", ").join(cols_ident)

                if update_cols:
                    set_sql = sql.SQL(", ").join(
                        sql.SQL("{col} = EXCLUDED.{col}").format(col=sql.Identifier(c)) for c in update_cols
                    )
                    merge_sql = sql.SQL(
                        "INSERT INTO {target} ({cols}) SELECT {selcols} FROM {temp} ON CONFLICT ({conflict}) DO UPDATE SET {setcols}"
                    ).format(
                        target=(sql.SQL("{}.{}").format(sql.Identifier(schema), sql.Identifier(table)) if schema else sql.Identifier(table)),
                        cols=cols_sql,
                        selcols=select_cols,
                        temp=sql.Identifier(temp_table),
                        conflict=sql.SQL(", ").join([sql.Identifier(c) for c in conflict_cols]),
                        setcols=set_sql
                    ).as_string(conn)
                else:
                    merge_sql = sql.SQL(
                        "INSERT INTO {target} ({cols}) SELECT {selcols} FROM {temp} ON CONFLICT ({conflict}) DO NOTHING"
                    ).format(
                        target=(sql.SQL("{}.{}").format(sql.Identifier(schema), sql.Identifier(table)) if schema else sql.Identifier(table)),
                        cols=cols_sql,
                        selcols=select_cols,
                        temp=sql.Identifier(temp_table),
                        conflict=sql.SQL(", ").join([sql.Identifier(c) for c in conflict_cols])
                    ).as_string(conn)

                cur.execute(merge_sql)
                affected = cur.rowcount
                conn.commit()
                succeeded = total_rows
                attempted = total_rows
                logger.info("MERGE completed into %s.%s, rows merged/affected=%s", schema or 'public', table, affected)

                # 4) drop temp table (temp table will go away at session end, but we drop explicitly)
                try:
                    cur.execute(sql.SQL("DROP TABLE IF EXISTS {}").format(sql.Identifier(temp_table)))
                    conn.commit()
                except Exception:
                    # 忽略drop错误
                    logger.debug("Ignoring temp table drop error", exc_info=True)

                cur.close()
                return {"attempted": attempted, "succeeded": succeeded, "failed_batches": failed_batches}
        except Exception as e:
            logger.exception("Temp merge flow failed: %s", e)
            raise


# 简单 CLI / 测试用例（仅在直接运行时执行）
if __name__ == "__main__":
    import os
    import pandas as pd
    from dotenv import load_dotenv

    load_dotenv()
    logging.basicConfig(level=logging.INFO)

    # Demo: 读取 CSV 并写入
    # 确保环境变量 DB_* 已经设置，且 JdbcConnectPool 可初始化
    sample = {
        "ts_code": ["000001.SZ", "000002.SZ"],
        "symbol": ["000001","000002"],
        "name": ["PingAn","Vanke"],
        "area": ["Shenzhen","Shenzhen"],
        "industry": ["Insurance","RealEstate"],
        "fullname": ["Ping An Insurance","China Vanke"],
        "cnspell": ["pingan","vanke"],
        "market": ["SZ","S2Z"]
    }
    df = pd.DataFrame(sample)
    writer = PostgresJdbcWriter(schema=os.getenv("DB_SCHEMA", "public"))
    result = writer.write_dataframe(df, table="stock_basic", conflict_cols=["ts_code"], use_copy=False)
    print("Result:", result)
