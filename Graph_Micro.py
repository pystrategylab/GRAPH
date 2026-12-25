"""GRAPH 纵横大战略推演引擎 · B2B 企业供应链与商业排雷版入口。

    streamlit run Graph_Micro.py

企业尺度专属能力（country_scale=False）：
  - 真实多跳行业供应链矩阵一键建图（AI 算力 / 新能源锂电 / 消费电子果链）+ 自有 ERP/BOM CSV 导入；
  - 公开年报财务基线库（28 家龙头）+ 企业财务与供应链健康四维亮灯体检页签；
  - 权益乘数杠杆放大 + 现金跑道（cash_runway）+ 单源采购占比二供分流 + 大客户砍单回流（demand_loss）；
  - 商业攻防推演室（去杠杆 / 增资授信 / 二供分流 / 账期抽贷）+ 供应链排他博弈均衡求解。
"""

from core.profiles import MICRO
from core.ui import run_app

if __name__ == "__main__":
    run_app(MICRO)
