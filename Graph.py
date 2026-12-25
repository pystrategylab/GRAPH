"""GRAPH 纵横大战略网络推演引擎 · 地缘宏观版（国家/主权尺度）入口。

    streamlit run Graph.py

本系统共两套独立尺度入口：
  1. 地缘宏观版（Graph.py，本入口）：国家/经济体尺度，融合原宏观版全部能力，涵盖全部 49 张国家级事件卡、
     真实双边贸易矩阵、金融/汇率/SWIFT 通道、双向需求回流与多方联盟博弈；
  2. B2B 企业供应链版（Graph_Micro.py）：企业尺度，启用权益乘数、现金跑道、二供分流与商业排他博弈。
历史三脚本原始备份留存在 legacy/ 目录。
"""

from core.profiles import GEOPOLITICS
from core.ui import run_app

if __name__ == "__main__":
    run_app(GEOPOLITICS)
