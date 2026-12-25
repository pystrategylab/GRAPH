"""实验性批量签核：把 draft 史料卡签成 verified，但**留下可追溯的等级标记**。

## 这个入口存在的前提

``cards.validate(strict=True)`` 只检查「引用格式合法」，不检查「被引用的文献是否支持
这个数」——后者无法自动化。所以一张所有数值都是判断值的卡，技术上能通过签核校验。

在**明确授权**下批量签发是合法的工程选择（实验性系统需要先让机制跑起来），
但必须满足三条，否则"签核"这个词在库里就失去含义：

1. **标记等级**：``calibration.signoff = "experimental"``，与人工签核（``human``）区分；
2. **写清欠账**：把 ``run_signoff_kit`` 测出的承重字段逐张写进 ``signoff_note``——
   哪些查过、哪些查不到（``control``）、哪些根本不影响本卡结论；
3. **可回捞**：将来重核时能一条命令把这一批全部找出来（见 ``--list``）。

## 不签什么

- 没有 ``ground_truth`` 的情景卡（2026_* 那七张）：它们不是史料，签核没有意义；
- 已经有 error 的卡：结构坏了，签核只会把坏结构推进计算。

用法：
    python run_experimental_signoff.py            # 只打印计划（dry-run）
    python run_experimental_signoff.py --apply    # 真写盘
    python run_experimental_signoff.py --list     # 列出已实验性签核的卡
"""

from __future__ import annotations

import sys
from pathlib import Path

import yaml

sys.path.insert(0, ".")

from core import cards as cs
from run_signoff_kit import classify

REVIEWER = "实验性批量签核（用户授权 2026-12-05）"

#: 承重字段里**查不到公开统计**的那些。写进 note 时必须点名——
#: 否则读者会以为"这张卡签过了，所以数字都有着落"。
UNVERIFIABLE = {"control": "关键环节供给份额，无公开统计，只能是判断值"}


def signoff_note(card, buckets: dict[str, list[str]]) -> str:
    heavy = sorted(buckets.get("承重") or [])
    if not heavy:
        head = (
            "本卡**承重字段为 0**：以 ±30% 扰动任一判断字段，受损前三的集合都不变。"
            "也就是说本卡的排序不依赖任何判断值的具体取值。"
        )
    else:
        parts = []
        for name in heavy:
            if name in UNVERIFIABLE:
                parts.append(f"{name}（{UNVERIFIABLE[name]}）")
            elif name == "price_shock.multiple":
                parts.append(f"{name}（可查价格序列，见 price_shock.basis）")
            else:
                parts.append(name)
        head = f"本卡承重字段（错则排序变）：{'、'.join(parts)}。"
    return (
        head
        + " 其余字段扰动后不改变受损前三，留 judgment 不影响本卡结论。"
        + " **全部节点的数值均未逐项查证**；签核依据是用户明确授权实验性使用。"
        + " 引用本卡结论时必须同时声明 calibration.signoff=experimental。"
    )


def plan() -> list[tuple[Path, dict, dict[str, list[str]]]]:
    items = []
    for path in sorted(Path("cards").glob("*.yaml")):
        payload = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        if str(payload.get("status") or "draft") != "draft":
            continue
        if not payload.get("phenomenon"):
            continue
        if not payload.get("ground_truth"):
            continue
        card = cs.load_card(path)
        if card.errors:
            print(f"  跳过 {card.key}：结构有 error（{len(card.errors)} 条）")
            continue
        items.append((path, payload, classify(card)))
    return items


def main() -> int:
    args = sys.argv[1:]

    if "--list" in args:
        cards, _ = cs.load_cards(include_draft=True)
        marked = [card for card in cards if card.experimentally_signed]
        settled = [card for card in marked if card.settlement == "settled"]
        print(f"已实验性签核：{len(marked)} 张，其中已结项 {len(settled)} 张")
        for card in marked:
            if card.settlement == "settled":
                why = "承重 0" if not card.pivotal else "、".join(card.pivotal)
                tail = f"结项（{why}）"
            elif card.settlement == "open":
                tail = f"未结项（缺 {'、'.join(card.pivotal_unattributed)}）"
            else:
                tail = "未登记承重字段"
            print(f"  {card.key:<34}{card.phenomenon:<10}{tail}")
        print(
            "\n结项 ≠ human 签核：它只表示每个会改变结论的字段都有交代"
            "（查到了，或说清了为什么查不到）。"
        )
        return 0

    todo = plan()
    if not todo:
        print("没有待签核的 draft 史料卡。")
        return 0

    print(f"计划签核 {len(todo)} 张（signoff=experimental）：\n")
    for path, payload, buckets in todo:
        heavy = buckets.get("承重") or []
        print(f"  {payload['key']:<34}承重 {len(heavy):>2} 个  {'、'.join(sorted(heavy)) or '—'}")

    if "--apply" not in args:
        print("\n这是 dry-run。加 --apply 才会写盘。")
        return 0

    written = 0
    for path, payload, buckets in todo:
        updated = cs.verify_payload(
            payload,
            reviewer=REVIEWER,
            signoff="experimental",
            note=signoff_note(cs.load_card(path), buckets),
        )
        path.write_text(
            yaml.safe_dump(updated, allow_unicode=True, sort_keys=False, default_flow_style=False),
            encoding="utf-8",
        )
        written += 1
    print(f"\n已写入 {written} 张。")

    cards, _ = cs.load_cards(include_draft=True)
    usable = [card for card in cards if card.usable]
    exp = [card for card in cards if card.experimentally_signed]
    print(f"当前：卡片 {len(cards)} 张，可进入计算 {len(usable)} 张，其中实验性签核 {len(exp)} 张。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
