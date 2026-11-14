"""名次判据入口：这个案例允许说什么，由机器判，不由写报告的人判。

连续四轮把「谁第 1 / 跨几位」写进报告，最后发现整表极差 0.90pp、四个价格假设
全部 flat —— 那些名次都是在 1pp 里读数。人工自律只在有人记得时生效，
所以把判据做成入口：**flat 时直接不产出名次**（`core.verdict`）。

输出四块：

1. 复合量（GDP 分母）的判据与等价类；
2. household 口径（换分母）的判据与等价类；
3. 三根轴各自的名次——**不可相加，不可互相印证**；
4. 记账三科（买不到 / 不买了 / 设施受损）。

用法：
    python run_verdict.py                      # 默认霍尔木兹情景卡
    python run_verdict.py --card 1973_oil_crisis
    python run_verdict.py --list
"""

from __future__ import annotations

import copy
import sys

sys.path.insert(0, ".")

from core import backtest as bt
from core import cards as cs
from core import ledger, verdict as vd
from core.engine import StrategicSandboxModel

DEFAULT_CARD = "2026_hormuz_closure"
SEEDS = tuple(range(30))


def load(key: str):
    cards, _ = cs.load_cards("cards", include_draft=True)
    card = next((c for c in cards if c.key == key), None)
    if card is None:
        raise SystemExit(f"找不到卡片：{key}（用 --list 看可用 key）")
    return card, bt.card_to_case(card)


def run(case, model_key: str = "expectation") -> dict[str, dict[str, float]]:
    acc: dict[str, dict[str, list[float]]] = {}
    for seed in SEEDS:
        model = StrategicSandboxModel(
            copy.deepcopy(case.graph), case.profile, shock_target=case.epicenter,
            seed=seed, transmission_key=model_key, step_days=case.step_days,
        )
        model.run(case.steps)
        for row in model.damage_report():
            bucket = acc.setdefault(row["id"], {})
            for field in ("damage_pct", "household_pct", "price_pct", "tot_pct"):
                value = row.get(field)
                if value is not None:
                    bucket.setdefault(field, []).append(value)
    return {
        nid: {key: sum(values) / len(values) for key, values in fields.items()}
        for nid, fields in acc.items()
    }


def main() -> int:
    args = sys.argv[1:]
    if "--list" in args:
        cards, _ = cs.load_cards("cards", include_draft=True)
        for card in cards:
            print(f"{card.key:<32}{card.label}")
        return 0

    key = DEFAULT_CARD
    if "--card" in args:
        key = args[args.index("--card") + 1]
    model_key = "expectation"
    if "--model" in args:
        model_key = args[args.index("--model") + 1]

    card, case = load(key)
    names = {a.id: a.label for a in card.actors}
    data = run(case, model_key)
    victims = {nid: row for nid, row in data.items() if nid != case.epicenter}

    def rows_of(field: str) -> list[dict]:
        return [
            {"id": nid, "entity": names.get(nid, nid), "damage_pct": row.get(field, 0.0)}
            for nid, row in victims.items()
            if row.get(field) is not None
        ]

    print(f"=== {card.label} · 模型 {model_key} · {len(SEEDS)} 种子均值 ===\n")

    print("--- 一、复合量（分母 = GDP）---")
    print(vd.format_verdict(vd.verdict(rows_of("damage_pct"))))
    print()

    hh = rows_of("household_pct")
    print("--- 二、复合量（分母 = 居民最终消费，换刻度不换模型）---")
    if hh:
        print(vd.format_verdict(vd.verdict(hh)))
    else:
        print("本卡未填 `household_consumption_share`，该口径不可用。")
    print()

    print("--- 三、三根轴（不可相加、不可互相印证）---")
    for label, field in (("多付的钱（GDI）", "tot_pct"), ("物价（CPI 上游）", "price_pct")):
        group = rows_of(field)
        if not group:
            continue
        group.sort(key=lambda row: -row["damage_pct"])
        top = " > ".join(f"{row['entity']} {row['damage_pct']:.2f}" for row in group[:4])
        print(f"  {label:<14}{top}")
    print()

    print("--- 四、记账三科（归因不改数）---")
    model = StrategicSandboxModel(
        copy.deepcopy(case.graph), case.profile, shock_target=case.epicenter,
        seed=7, transmission_key=model_key, step_days=case.step_days,
    )
    model.run(case.steps)
    print(ledger.format_ledger(model))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
