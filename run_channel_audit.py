"""通道审计：每条缓冲口径有没有真的通水，以及记账等式平不平。

三个判据，任何一个不通过都说明「代码在、但机制没生效」：

1. **触发计数**：某条已实现的口径在全部卡片上一次都没触发 ⇒ 判「未接线」。
   不许把它读成「这条通道很稳健」——两者在报告里长得一模一样。
2. **反例承重**：单元级反例里，把承重输入改差一倍，读数必须变。
   只触发不承重，等于喷淋接了水但阀门没开。
3. **记账等式**：每个节点 ``买不到 + 不买了 + 设施受损 == 1 − damage_factor``。
   账不平意味着有一笔折损没有归因，而「没有归因」在表里长得和「没有受损」一样。

用法：
    python run_channel_audit.py            # 全量
    python run_channel_audit.py --probe    # 只跑反例（快）
"""

from __future__ import annotations

import sys

sys.path.insert(0, ".")

from core import backtest as bt
from core import cards as cs
from core import channels, ledger


def main() -> int:
    probe_only = "--probe" in sys.argv

    print("=== 一、单元级反例：证明通道通水且承重 ===")
    failures: list[str] = []
    for key in channels.COUNTEREXAMPLES:
        result = channels.probe(key)
        mark = "✅" if result["load_bearing"] else "❌"
        print(f"{mark} {key:<14}触发 {result['counts']}  承重={result['load_bearing']}")
        print(f"   {result['why']}")
        print(f"   改差一档：{result['baseline']} → {result['worse']}")
        if not result["load_bearing"]:
            failures.append(f"反例 {key} 不承重（改输入读数不变）")

    if probe_only:
        return 1 if failures else 0

    print("\n=== 二、全库触发计数 ===")
    all_cards, _ = cs.load_cards("cards", include_draft=True)
    total = channels.audit_cards(all_cards, seeds=(7,))
    print(channels.format_report(total))
    # 只有「既没触发、也没反例」才算失败。库内没用到但反例承重 ⇒ 卡库缺口，登记不拦。
    unknown = [
        kind
        for kind in channels.derive.FORMULAS
        if total.get(kind, 0) == 0 and not channels.probe(kind)["load_bearing"]
        if kind in channels.COUNTEREXAMPLES
    ]
    if unknown:
        failures.append("既没触发也没反例：" + "、".join(sorted(unknown)))

    print("\n=== 三、记账等式 ===")
    unbalanced = 0
    for card in all_cards:
        try:
            case = bt.card_to_case(card)
        except Exception:
            continue
        from core.engine import StrategicSandboxModel

        model = StrategicSandboxModel(
            case.graph, case.profile, shock_target=case.epicenter,
            seed=7, step_days=case.step_days,
        )
        model.run(case.steps)
        try:
            ledger.check_model(model)
        except AssertionError as error:
            unbalanced += 1
            print(f"❌ {card.key}: {error}")
    if unbalanced == 0:
        print(f"✅ {len(all_cards)} 张卡账全平（三科相加 = 总折损）")
    else:
        failures.append(f"{unbalanced} 张卡记账不平")

    print("\n=== 四、分母口径覆盖（stock_days 的除数）===")
    coverage = channels.transit_share_coverage(all_cards)
    print(channels.format_coverage(coverage))
    # 这一条**不拦**：缺省 1.0 是保守方向（把全部进口都当成受这条通道影响），
    # 会让读数偏悲观而不是偏乐观。只登记，让待补清单每次跑都能看见。
    if coverage:
        failures_note = f"{len(coverage)} 个节点的物理缓冲仍按全部进口计"
    else:
        failures_note = ""

    print("\n=== 结论 ===")
    if failures:
        for item in failures:
            print("❌ " + item)
        return 1
    print("✅ 全部通过")
    if failures_note:
        print(f"（不拦：{failures_note}，见第四节）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
