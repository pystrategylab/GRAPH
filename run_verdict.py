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

from core import analogue
from core import backtest as bt
from core import cards as cs
from core import export_loss, ledger, prior, verdict as vd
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
    from core import transmission as tx

    acc: dict[str, dict[str, list[float]]] = {}
    run_seeds = SEEDS[:1] if getattr(tx.build(model_key), "deterministic", False) else SEEDS
    for seed in run_seeds:
        model = StrategicSandboxModel(
            case.graph, case.profile, shock_target=case.epicenter,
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


def _role_text(role: str) -> str:
    return {
        "epicenter": "震中/规则制定方",
        "victim": "受害方",
        "beneficiary": "受益方",
        "third_party": "第三方",
    }.get(role, role)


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
    robust = "--robust" in args
    actor = args[args.index("--actor") + 1] if "--actor" in args else ""
    allow_draft = "--allow-draft" in args or "--allow-fact" in args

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

    gate = cs.fact_gate(card)
    fact_block = "" if allow_draft else "；".join(gate)
    if gate:
        print("--- 事实闸（结论能不能当当前事实读）---")
        for warning in gate:
            print(f"  ⚠ {warning}")
        if allow_draft:
            print("  ⚠ 已显式允许（--allow-draft）：以下名次只能读作情景输出，不能当事实结论")
        print()

    #: 参照组可靠性：同类案例历史上自己分不分得开。
    #: 它不替代下面任何一根轴的判据，只在**极差够大但历史不支持**时拦住名次。
    evidence = prior.best_group(card.impact_kind, card.phenomenon, model_key=model_key)
    print("--- 零、历史参照组（同类案例自己也分得开吗）---")
    print(prior.format_group(evidence, prior.structure_profile(card.phenomenon)))
    for warning in prior.structure_warnings(card):
        print(f"  ⚠ {warning}")
    #: 参数先验（2026-12-05）：历史同构第一次**驱动输入**——把"我拍的这个数"
    #: 变成"同类 6 例的区间是多少、你落在哪"。它不改任何数值，只是把偏离说出来；
    #: 与上一条（结构先验）合起来，才是"同构在管输入"而不是只拦结论。
    for warning in prior.prior_warnings(card):
        print(f"  ▸ 同类先验：{warning}")

    band = analogue.analogue_band(card.key)
    if band:
        pool_n = analogue.pool_size(card.key)
        print()
        print(f"--- 零之二、历史同构并列带（池 {pool_n} 例，成员不得互相排序）---")
        if pool_n < analogue.MIN_POOL:
            print(f"  ⚠ 同工具历史池不足 {analogue.MIN_POOL} 例：只能当弱证据，不能单独支撑结论")
        for distance, neighbour in band[:8]:
            mismatch = " · 通道不同" if neighbour.shock_type != card.impact_kind else ""
            anchor = analogue.outcome_overlap(neighbour.key, model_key)
            anchor_text = (
                f" · 自身 overlap@3 {anchor:.2f}（{analogue.anchor_label(anchor)}）"
                if anchor is not None
                else ""
            )
            if robust and anchor is not None:
                profile = analogue.outcome_profile(neighbour.key)
                hits, total = analogue.anchor_hits(profile)
                anchor_text += (
                    f" · 模型命中 {hits}/{total}"
                    f"（{analogue.anchor_verdict(hits, total)}）"
                )
            if actor:
                anchor_text += (
                    f" · {actor}角色 {_role_text(analogue.actor_role(neighbour.key, actor))}"
                )
            print(
                f"  {distance:.4f}  {neighbour.label}"
                f"（{neighbour.instrument or '未标工具'}/{neighbour.shock_type}）"
                f"{mismatch}{anchor_text}"
            )
        if len(band) > 1:
            print("  ↑ 距离差 < TIE_DISTANCE：整组并列，不能声称谁更近")
        if len(band) > 8:
            print(f"  … 共 {len(band)} 例，只列前 8")
    if actor:
        print()
        print(f"--- 分析对象：{names.get(actor, actor)}（{actor}）---")
        damage = float((data.get(actor) or {}).get("damage_pct") or 0.0)
        if card.epicenter == actor:
            current_role = "epicenter"
        elif actor in victims and damage > 0:
            current_role = "victim"
        else:
            current_role = "third_party"
        print(f"  当前卡角色：{_role_text(current_role)}（GDP 口径 {damage:.2f}%）")
        if current_role == "epicenter":
            print(
                "  提示：规则制定方/震中不是受害方；自身出口收入损失看第五节卫星账，"
                "不能拿目标国损失当本国损失"
            )
        elif current_role == "victim":
            print(
                "  提示：受害方优先引用角色=受害方的锚点；角色=震中的 5/5 只解释"
                "‘该国当规则制定方时打别人’，不能当本国受害证据"
            )
        if band:
            print("  同构锚点角色：")
            for distance, neighbour in band:
                role = analogue.actor_role(neighbour.key, actor)
                match = (
                    "相符"
                    if (current_role == "victim" and role == "victim")
                    or (current_role == "epicenter" and role == "epicenter")
                    else "不符/较弱"
                )
                print(
                    f"    {distance:.4f}  {neighbour.label} · "
                    f"{_role_text(role)} · {match}"
                )
    print()

    print("--- 一、复合量（分母 = GDP）---")
    #: 价格通道的**限域**（2026-12-05）：只有交出账单的节点，其占比才是算出来的。
    #: 没有账单的节点之间，"谁第二"只是两个估计值相减。
    #: 注意它和上面那道闸性质不同——那道是否决，这道只是缩小范围。
    scope = cs.price_scope(card)
    if scope["mode"] in ("partial", "none"):
        print(f"--- 价格通道的适用范围 ---\n{scope['note']}\n")

    def judged(rows: list[dict]):
        return vd.verdict(
            rows,
            group=evidence,
            eligible=scope["eligible"] if scope["mode"] in ("partial", "none") else None,
            scope_note=scope["note"],
            fact_gate=fact_block,
        )

    print(vd.format_verdict(judged(rows_of("damage_pct"))))
    print()

    hh = rows_of("household_pct")
    print("--- 二、复合量（分母 = 居民最终消费，换刻度不换模型）---")
    if hh:
        print(vd.format_verdict(judged(hh)))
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

    losses = export_loss.settle(card, data)
    if losses:
        print()
        print("--- 五、出口收入卫星账（不入级联，不与名次相加）---")
        for line in export_loss.format_rows(losses):
            print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
