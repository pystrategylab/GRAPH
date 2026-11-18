"""断供时长 vs 库存：物理通道到底能不能看见「库存耗尽」这件事。

背景（2026-11-14 实测）：把霍尔木兹的断供时长从 3 个月拉到 48 个月（**16 倍**），
模型的物理折损只从 0.01% 走到 0.16%。而按卡片上的库存天数算，日本在 24 个月断供下
已经有 333 天无油可供。⇒ 机制里**没有任何一项在比较「要断多久」与「能顶多久」**。

这个脚本把三件事并排印出来，因为只有并排才看得出问题：

1. **数据算术**（不依赖模型）：`短缺天数 = max(0, 切断比例 × 占比 × 断供天数 − 有效库存天数)`；
2. **模型的物理折损**：同一个断供时长下，`1 − damage_factor` 走了多少；
3. **判据**：两者在什么时窗内一致、从哪个时窗开始分叉。

为什么不能只跑模型：模型现在在 6 个月这个时窗上**是对的**（真实短缺 0 天、它也给 ≈0），
但**对的原因是错的**——它不是因为「覆盖 231 天 > 缺口 141 天」才对，而是因为 `hit`
（一个压力指数，≈0.01 年流量）相对 `buffer`（≈0.6 年）太小。两个错误互相抵消，
所以任何只看「6 个月这一档」的检查都验不出问题。

用法：
    python run_hit_caliber.py                 # 默认霍尔木兹卡
    python run_hit_caliber.py --card 2026_hormuz_closure
"""

from __future__ import annotations

import copy
import sys

sys.path.insert(0, ".")

from core import backtest as bt
from core import cards as cs
from core.engine import StrategicSandboxModel

DEFAULT_CARD = "2026_hormuz_closure"
#: 沙特东西管道 + 阿联酋富查伊拉合计可绕行约 13%（卡片 notes 自己的数）。
#: ⇒ 海峡真关掉时，仍有 87% 的通行量被切断。这是**数据**，不是待调参数。
DEFAULT_BYPASS = 0.13
MONTHS = (3, 6, 12, 24, 48)
DAY_PER_MONTH = 30


def load(key: str):
    cards, _ = cs.load_cards("cards", include_draft=True)
    card = next((c for c in cards if c.key == key), None)
    if card is None:
        raise SystemExit(f"找不到卡片：{key}")
    return card, bt.card_to_case(card)


def physical_loss(case, months: int, model_key: str = "expectation") -> dict[str, float]:
    """确定性模型下，各节点这一步窗的物理折损（1 − damage_factor，%）。"""
    steps = max(round(months * DAY_PER_MONTH / case.step_days), 1)
    model = StrategicSandboxModel(
        copy.deepcopy(case.graph), case.profile, shock_target=case.epicenter,
        seed=7, transmission_key=model_key, step_days=case.step_days,
    )
    model.run(steps)
    return {
        row["id"]: round((1.0 - model.agents[row["id"]].damage_factor) * 100, 2)
        for row in model.damage_report()
    }


def shortage_days(node: dict, months: int, bypass: float) -> tuple[float, float]:
    """返回 (缺口天数, 有效库存天数)。都是「这条通道口径」下的天数。"""
    share = float(node.get("transit_import_share", 1.0) or 1.0)
    stock = float(node.get("stock_days", 0) or 0) / share
    gap = (1.0 - bypass) * share * months * DAY_PER_MONTH
    return gap, stock


def main() -> int:
    args = sys.argv[1:]
    key = args[args.index("--card") + 1] if "--card" in args else DEFAULT_CARD
    card, case = load(key)
    nodes = {n["id"]: n for n in case.graph["nodes"]}
    victims = [
        nid for nid in nodes
        if int(nodes[nid].get("net_exporter") or 0) == 0 and float(nodes[nid].get("stock_days", 0) or 0) > 0
    ]

    print(f"=== {card.label} · 绕行缓解 {DEFAULT_BYPASS:.0%} ⇒ 切断比例 {1 - DEFAULT_BYPASS:.0%} ===\n")

    print("--- 一、数据算术：物理上该缺多少天 ---")
    print(f"{'节点':<8}{'有效库存':>9}{'6月缺口':>8}{'6月短缺':>8}{'24月缺口':>9}{'24月短缺':>9}")
    truth: dict[str, dict[int, float]] = {}
    for nid in victims:
        stock = float(nodes[nid]["stock_days"]) / float(nodes[nid].get("transit_import_share", 1.0) or 1.0)
        cells: list[float] = []
        truth[nid] = {}
        for months in (6, 24):
            gap, _ = shortage_days(nodes[nid], months, DEFAULT_BYPASS)
            short = max(0.0, gap - stock)
            truth[nid][months] = short
            cells.extend([gap, short])
        print(f"{nodes[nid]['label']:<8}{stock:>9.0f}"
              f"{cells[0]:>8.0f}{cells[1]:>8.0f}{cells[2]:>9.0f}{cells[3]:>9.0f}")

    print("\n--- 二、模型的物理折损：时长翻 16 倍，它走多少 ---")
    table: dict[str, dict[int, float]] = {nid: {} for nid in victims}
    for months in MONTHS:
        losses = physical_loss(case, months)
        for nid in victims:
            table[nid][months] = losses.get(nid, 0.0)
    header = f"{'节点':<8}" + "".join(f"{m:>8}月" for m in MONTHS)
    print(header)
    for nid in victims:
        print(f"{nodes[nid]['label']:<8}" + "".join(f"{table[nid][m]:>9.2f}" for m in MONTHS))

    print("\n--- 三、判据 ---")
    flat_short = all(truth[nid][6] == 0 for nid in victims)
    flat_model = all(table[nid][6] <= 0.10 for nid in victims)
    if flat_short and flat_model:
        print("· 6 个月时窗：真实短缺 0 天，模型也报 ≤0.10pp ⇒ **结论一致，但一致的原因不是同一个**")
        print("  （模型不是「算出了覆盖 > 缺口」，而是 `hit` 相对 `buffer` 太小：两个错误抵消）")
    long_short = {nid: truth[nid][24] for nid in victims if truth[nid][24] > 0}
    long_model = max((table[nid][24] for nid in victims), default=0.0)
    if long_short:
        worst = max(long_short, key=lambda n: long_short[n])
        print(f"· 24 个月时窗：{len(long_short)} 国真实短缺 >0（最重 {nodes[worst]['label']} "
              f"{long_short[worst]:.0f} 天），模型最高只给 {long_model:.2f}pp")
        print("  ⇒ **机制看不见「库存耗尽」**：它把断供当成持续的流量折减，没有「用完了」这一步")
    ratio = (table[victims[0]][MONTHS[-1]] / max(table[victims[0]][MONTHS[0]], 1e-9)) if victims else 0
    print(f"· 模型自身的时长弹性：{MONTHS[0]}→{MONTHS[-1]} 月（{MONTHS[-1] // MONTHS[0]} 倍），"
          f"首国折损放大 {ratio:.1f} 倍 ⇒ **弹性是线性的，问题不在弹性，在水平**")
    print("  真实的响应是「先平后跳」：库存没见底之前短缺为 0，见底之后整段归零。")
    print("  模型是「全程一个小斜率」，于是在悬崖之前偶然重合，悬崖之后差两个数量级。")
    print("\n修法不是调 `severity_scale` 或 `transit_import_share`：需要「累计库存」状态"
          "\n（每步扣减 cut_share × 步长，扣完才折损），并给「短缺天数 → 产出损失」一个映射。")
    print("已登记为待办 #1；在那之前，本卡 6 个月时窗的物理结论可用，更长时窗**不许引用**。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
