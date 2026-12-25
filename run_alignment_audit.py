"""阵营一致度（align）的来源审计。

    python run_alignment_audit.py

回答一个问题：**每一条替代边的 align 到底从哪来？**

三档来源：

    条约表      data/alignment.yaml 里有这一对（会打印条约名与链接）
    卡片显式    卡片自己写了 align（用于「条约存在、但这条线不通」的情形）
    缺省 1.0    两边都没有 → 不限制替代边（**缺口，不是结论**）

为什么要单独一支 CLI：`align` 能决定「同盟补给线是否通电」，
2013 光伏卡实测英利收益 12.0% → 0.0%。一个能改变 12pp 的参数，
不能停留在「某人填了个 0.7」。
"""

from __future__ import annotations

import sys

from core import alignment, cards as card_store


def main() -> int:
    loaded, problems = card_store.load_cards(include_draft=True)
    rows = alignment.audit(loaded)
    counts = alignment.summary(rows)

    print("# 阵营一致度来源审计")
    print()
    print(f"卡片 {len(loaded)} 张 · 替代/竞争边 {len(rows)} 条")
    for name, count in sorted(counts.items(), key=lambda kv: -kv[1]):
        print(f"  · {name}: {count}")
    if problems:
        print()
        print("卡片解析问题：")
        for item in problems[:5]:
            print(f"  ! {item}")

    unsourced = [row for row in rows if row["来源"] == "缺省 1.0"]
    if unsourced:
        print()
        print("## 缺口（这些边的阵营可用性没有任何依据，回落到 1.0）")
        print()
        print("| 卡片 | 边 | 语义 |")
        print("| --- | --- | --- |")
        for row in unsourced:
            print(f"| {row['卡片']} | {row['边']} | {row['语义']} |")

    sourced = [row for row in rows if row["来源"] == "条约表"]
    if sourced:
        print()
        print("## 有条约依据的边")
        print()
        print("| 卡片 | 边 | 值 | 出处 |")
        print("| --- | --- | --- | --- |")
        for row in sourced:
            print(f"| {row['卡片']} | {row['边']} | {row['值']} | {row['出处']} |")

    print()
    print(
        "读法：**缺口不是错误，是缺口**。回落到 1.0 意味着「不限制替代边」，"
        "即与 2026-11-22 之前的行为一致；要让它变严，必须先在 "
        "`data/alignment.yaml` 里给出条约依据，而不是在卡片里填一个数。"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
