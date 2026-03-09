# main.py
import sys
import os
import my_libs as ml

# 确保项目根目录在路径中
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

def interactive_menu():
    # 1. 定义任务映射表 (函数名不要带括号，这样我们可以稍后调用它)
    tasks = {
        "1": {"desc": "同步股票基础信息 (stock_basic)", "func": ml.sync_all_stocks},
        "2": {"desc": "同步股票财务数据 (stock_financial_income)", "func": ml.sync_financial_stocks},
        # "3": {"desc": "同步日线行情 (daily_price)", "func": ml.sync_daily_data}, # 预留扩展
        "Q": {"desc": "退出程序", "func": None}
    }

    while True:
        print("\n" + "="*40)
        print("🚀 金融数据同步系统 - 交互菜单")
        print("="*40)
        
        # 打印菜单选项
        for key, value in tasks.items():
            print(f" [{key}] {value['desc']}")
        
        choice = input("\n请选择要执行的功能序号 (或输入 Q 退出): ").strip().upper()

        if choice == 'Q':
            print("👋 正在退出系统...")
            break
        
        if choice in tasks:
            task = tasks[choice]
            print(f"\n🔔 正在执行: {task['desc']}...")
            try:
                # 动态执行选中的函数
                result = task['func']()
                print(f"✅ 执行结束: {result}")
            except Exception as e:
                print(f"❌ 运行中出错: {e}")
        else:
            print("⚠️ 输入无效，请重新选择。")

if __name__ == "__main__":
    interactive_menu()