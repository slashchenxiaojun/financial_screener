from setuptools import setup, find_packages

setup(
    name="financial_screener", # 筛选股票
    version="0.1.0",
    packages=find_packages(), # 自动寻找包含 __init__.py 的文件夹
    install_requires=[
        "telethon",
    ],
)