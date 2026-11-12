"""GRAPH 纵横大战略网络推演引擎 · 地缘政治版入口。

    streamlit run Graph.py

业务差异全部收敛在 core/profiles.py 的 GEOPOLITICS 档案中；
原始三份脚本的完整副本已备份在 legacy/ 目录，便于对照。
"""

from core.profiles import GEOPOLITICS
from core.ui import run_app

if __name__ == "__main__":
    run_app(GEOPOLITICS)
