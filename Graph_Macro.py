"""GRAPH 纵横大战略推演引擎 · 宏观版入口。

    streamlit run Graph_Macro.py

带 asset_multiplier（权益乘数，倍）/ buffer_days（可支撑天数，天）/ volatility（年化，1/年）
三个有量纲的动力学属性，使用「冲击/缓冲」无量纲比的传导公式。
"""

from core.profiles import MACRO
from core.ui import run_app

if __name__ == "__main__":
    run_app(MACRO)
