#!/usr/bin/env python
"""
单元测试：测试股票日线数据同步功能

用法:
    python scripts/test_sync_stock_daily_price.py 000001.SZ 20250101 20250131
"""
import sys
import os
import logging
import unittest
from datetime import datetime, timedelta
from unittest.mock import Mock, patch
import pandas as pd

# 将项目根目录加入路径
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)

from my_libs.sync_data.sync_stock_price_info import (
    get_stock_daily_data,
    sync_stock_daily_price
)


class TestGetStockDailyData(unittest.TestCase):
    """测试 get_stock_daily_data 函数"""

    def setUp(self):
        """测试前准备"""
        self.mock_pro = Mock()
        self.ts_code = "000001.SZ"
        self.start_date = "20250101"
        self.end_date = "20250131"

    def test_get_stock_daily_data_success(self):
        """测试成功获取数据"""
        # 准备模拟数据
        mock_df = pd.DataFrame({
            'ts_code': ['000001.SZ', '000001.SZ'],
            'trade_date': ['20250102', '20250103'],
            'open': [10.5, 10.8],
            'high': [11.0, 11.2],
            'low': [10.3, 10.6],
            'close': [10.8, 11.0],
            'pre_close': [10.4, 10.7],
            'change': [0.4, 0.3],
            'pct_chg': [3.85, 2.78],
            'vol': [100000, 120000],
            'amount': [10500, 13200]
        })
        self.mock_pro.daily.return_value = mock_df

        # 调用函数
        result = get_stock_daily_data(
            self.mock_pro,
            self.ts_code,
            self.start_date,
            self.end_date
        )

        # 验证结果
        self.assertFalse(result.empty)
        self.assertEqual(len(result), 2)
        self.assertIn('ts_code', result.columns)
        self.assertIn('trade_date', result.columns)
        self.mock_pro.daily.assert_called_once_with(
            ts_code=self.ts_code,
            start_date=self.start_date,
            end_date=self.end_date
        )

    def test_get_stock_daily_data_empty(self):
        """测试返回空数据"""
        self.mock_pro.daily.return_value = pd.DataFrame()

        result = get_stock_daily_data(
            self.mock_pro,
            self.ts_code,
            self.start_date,
            self.end_date
        )

        self.assertTrue(result.empty)
        self.assertEqual(len(result), 0)

    def test_get_stock_daily_data_exception(self):
        """测试异常情况"""
        self.mock_pro.daily.side_effect = Exception("API Error")

        result = get_stock_daily_data(
            self.mock_pro,
            self.ts_code,
            self.start_date,
            self.end_date
        )

        self.assertTrue(result.empty)


class TestSyncStockDailyPrice(unittest.TestCase):
    """测试 sync_stock_daily_price 函数"""

    @patch('my_libs.sync_data.sync_stock_daily_price.TushareProxy')
    @patch('my_libs.sync_data.sync_stock_daily_price.PostgresJdbcWriter')
    @patch('my_libs.sync_data.sync_stock_daily_price.PostgresJdbcRead')
    @patch('my_libs.sync_data.sync_stock_daily_price.get_config')
    def test_sync_single_stock(
        self,
        mock_get_config,
        mock_read_class,
        mock_writer_class,
        mock_proxy_class
    ):
        """测试同步单只股票"""
        # 准备 Mock 对象
        mock_config = {
            'db_schema': 'tushare',
            'tushare_api_token': 'test_token'
        }
        mock_get_config.return_value = mock_config

        mock_pro = Mock()
        mock_proxy_class.get_pro_api.return_value = mock_pro

        mock_writer = Mock()
        mock_writer_class.return_value = mock_writer
        mock_writer.write_dataframe.return_value = {
            'attempted': 10,
            'succeeded': 10,
            'failed_batches': []
        }

        mock_read = Mock()
        mock_read_class.return_value = mock_read

        # 准备模拟日线数据
        mock_df = pd.DataFrame({
            'ts_code': ['000001.SZ'] * 5,
            'trade_date': ['20250101', '20250102', '20250103', '20250106', '20250107'],
            'open': [10.5, 10.8, 11.0, 11.2, 11.5],
            'high': [11.0, 11.2, 11.5, 11.8, 12.0],
            'low': [10.3, 10.6, 10.8, 11.0, 11.3],
            'close': [10.8, 11.0, 11.2, 11.5, 11.8],
            'pre_close': [10.4, 10.7, 10.9, 11.1, 11.4],
            'change': [0.4, 0.3, 0.2, 0.3, 0.3],
            'pct_chg': [3.85, 2.78, 1.82, 2.61, 2.56],
            'vol': [100000, 120000, 110000, 130000, 140000],
            'amount': [10500, 13200, 12100, 14300, 15400]
        })
        mock_pro.daily.return_value = mock_df

        # 调用函数
        result = sync_stock_daily_price(
            ts_code="000001.SZ",
            start_date="20250101",
            end_date="20250107"
        )

        # 验证结果
        self.assertIn('total_stocks', result)
        self.assertEqual(result['total_stocks'], 1)
        self.assertIn('succeeded', result)
        self.assertIn('failed', result)


def run_manual_test(ts_code: str, start_date: str, end_date: str):
    """手动测试：实际调用 Tushare API 同步数据"""
    print(f"\n{'='*50}")
    print(f"📡 手动测试：同步股票日线数据")
    print(f"{'='*50}")
    print(f"股票代码：{ts_code}")
    print(f"日期范围：{start_date} ~ {end_date}")
    print(f"{'='*50}\n")

    result = sync_stock_daily_price(
        ts_code=ts_code,
        start_date=start_date,
        end_date=end_date
    )

    print(f"\n{'='*50}")
    print(f"✅ 同步完成")
    print(f"{'='*50}")
    print(f"总计股票数：{result.get('total_stocks', 'N/A')}")
    print(f"成功：{result.get('succeeded', 'N/A')} 条记录")
    print(f"失败：{result.get('failed', 'N/A')} 只股票")
    print(f"{'='*50}\n")


if __name__ == "__main__":
    # 如果有命令行参数，执行手动测试
    if len(sys.argv) >= 4:
        run_manual_test(
            ts_code=sys.argv[1],
            start_date=sys.argv[2],
            end_date=sys.argv[3]
        )
    else:
        # 否则运行单元测试
        print("运行单元测试...")
        print("手动测试用法：python scripts/test_sync_stock_daily_price.py 000001.SZ 20250101 20250131\n")
        
        # 创建测试套件
        loader = unittest.TestLoader()
        suite = unittest.TestSuite()
        
        # 添加测试
        suite.addTests(loader.loadTestsFromTestCase(TestGetStockDailyData))
        suite.addTests(loader.loadTestsFromTestCase(TestSyncStockDailyPrice))
        
        # 运行测试
        runner = unittest.TextTestRunner(verbosity=2)
        runner.run(suite)
