import os
from dotenv import load_dotenv

# 全局只加载一次
load_dotenv()

def get_config():
    """从环境变量安全读取配置，带类型转换与基础校验"""
    def get_int(key, default):
        value = os.getenv(key, default)
        try:
            return int(value)
        except (TypeError, ValueError):
            raise ValueError(f"环境变量 {key} 必须为有效整数（当前值: {value})")

    return {
        "db_host": os.getenv("DB_HOST", "localhost").strip(),
        "db_port": get_int("DB_PORT", "5432"),
        "db_name": os.getenv("DB_NAME", "postgres"),
        "db_user": os.getenv("DB_USER", "postgres"),
        "db_password": os.getenv("DB_PASSWORD", ""),
        "db_schema": os.getenv("DB_SCHEMA", "public"),
        "db_min_conn": get_int("DB_MIN_CONN", "1"),
        "db_max_conn": get_int("DB_MAX_CONN", "10"),
        "tushare_api_token": os.getenv("TUSHARE_API_TOKEN", "").strip(),
    }