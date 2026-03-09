#!/usr/bin/env python
"""
测试脚本：测试单只股票的财务数据同步

用法:
    python scripts/test_sync_financial.py 000333.SZ
"""
import sys
import os
import logging

# 将项目根目录加入路径
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

from my_libs.sync_data.sync_stock_financial_info import get_stock_financial_income


def main():
    if len(sys.argv) < 2:
        ts_code = "000333.SZ"  # 默认测试股票代码
        print(f"未指定股票代码，使用默认值：{ts_code}")
    else:
        ts_code = sys.argv[1]
    
    print(f"📡 正在获取 {ts_code} 的财务数据...")
    result = get_stock_financial_income(ts_code)
    print(f"✅ 结果：{result}")
    
    if hasattr(result, 'empty') and not result.empty:
        print(f"📊 数据行数：{len(result)}")
        print(result.head())


if __name__ == "__main__":
    main()
