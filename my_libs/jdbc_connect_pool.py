# -*- coding: utf-8 -*-
import logging
from contextlib import contextmanager
from typing import Optional, Iterator, Dict, Any, List, Tuple

import psycopg2
from psycopg2 import pool, extras

# 引入我们统一的配置加载器
from .config_loader import get_config

# 配置日志
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class JdbcConnectPool:
    """PostgreSQL 数据库工具类 (线程安全连接池版)"""

    # 升级为 ThreadedConnectionPool 应对并发场景
    _connection_pool: Optional[psycopg2.pool.ThreadedConnectionPool] = None

    @classmethod
    def initialize_pool(cls):
        """统一从 config_loader 获取配置并初始化连接池"""
        if cls._connection_pool is not None:
            return
        
        try:
            # 💡 核心融合点：直接使用统一配置
            c = get_config()
            
            cls._connection_pool = psycopg2.pool.ThreadedConnectionPool(
                minconn=c["db_min_conn"],
                maxconn=c["db_max_conn"],
                host=c["db_host"],
                port=c["db_port"],
                dbname=c["db_name"],
                user=c["db_user"],
                password=c["db_password"]
            )
            logger.info("✅ PostgreSQL connection pool initialized via config_loader")
        except Exception as e:
            logger.error(f"❌ Failed to initialize connection pool: {e}")
            raise

    @classmethod
    @contextmanager
    def get_connection(cls) -> Iterator[psycopg2.extensions.connection]:
        """获取数据库连接 (支持自动初始化)"""
        # 💡 优化：如果没初始化，自动初始化，无需在 main.py 手动调用
        if cls._connection_pool is None:
            cls.initialize_pool()
            
        conn = cls._connection_pool.getconn()
        try:
            # 设置自动提交为 False，由上下文或业务逻辑决定 commit/rollback
            conn.autocommit = False 
            yield conn
            conn.commit() # 成功则提交
        except Exception as e:
            conn.rollback() # 失败则回滚
            logger.error(f"Database transaction error: {e}")
            raise
        finally:
            cls._connection_pool.putconn(conn)

    @classmethod
    @contextmanager
    def get_cursor(cls) -> Iterator[psycopg2.extensions.cursor]:
        """获取游标"""
        with cls.get_connection() as conn:
            # 使用 RealDictCursor 可以让返回结果像字典一样访问 (row['ts_code'])
            with conn.cursor(cursor_factory=extras.RealDictCursor) as cursor:
                yield cursor

    @classmethod
    def execute_query(cls, sql: str, params: Optional[tuple] = None) -> List[Dict[str, Any]]:
        """执行查询SQL并返回结果集 (由于用了 RealDictCursor，返回的是字典列表)"""
        with cls.get_cursor() as cursor:
            cursor.execute(sql, params or ())
            return cursor.fetchall()

    @classmethod
    def execute_update(cls, sql: str, params: Optional[tuple] = None) -> int:
        """执行增删改SQL并返回影响行数"""
        with cls.get_cursor() as cursor:
            cursor.execute(sql, params or ())
            return cursor.rowcount

    @classmethod
    def close_pool(cls):
        """关闭所有连接池连接"""
        if cls._connection_pool is not None:
            cls._connection_pool.closeall()
            logger.info("PostgreSQL connection pool closed")