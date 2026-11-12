"""GRAPH 纵横大战略推演引擎 · B2B 企业版入口。

    streamlit run Graph_Micro.py
"""

from core.profiles import MICRO
from core.ui import run_app

if __name__ == "__main__":
    run_app(MICRO)
