"""可迁移经验审计：检索出来的类比，它的经验到底能不能搬？

    python run_lesson_audit.py --case 2026_bis_remote_compute_rule

为什么需要（2026-12-03）：留一法 1.000 是弱证据——冲击类型是硬门槛，
「同类找回同类」几乎是同义反复。真正该检验的是：
**类比案例里那条经验的前提（holds_when），在新案例上是否成立。**

判读三种：
  可搬      前提成立 → 这条经验可以引用
  不可搬    前提不成立 → 只是形式相似，引用会错
  自身不成立 该卡自己的 holds_when 就不成立 → 经验写错了，先修卡片
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml

from core import analogue, lessons as lesson_mod

ROOT = Path(__file__).resolve().parent
LESSONS = lesson_mod.LESSONS_PATH

load_lessons = lesson_mod.load_lessons
env_of = lesson_mod.env_of
holds = lesson_mod.holds


def main() -> int:
    parser = argparse.ArgumentParser(description="可迁移经验审计")
    parser.add_argument("--case", default="", help="目标卡 key（默认检查全部）")
    args = parser.parse_args()

    #: 除五维坐标外，`control` / `fixed_cost` 来自卡片本身（不进指纹）。
    #: 不加会被 `eval` 当成未定义名 → 静默判 False → 所有含这些变量的经验都显示「不可搬」。
    #: 2026-12-03 实测踩到：日韩那张卡的 `control > 40` 明明成立，却被判成不可搬。
    from core import cards as card_store

    card_map = {card.key: card for card in card_store.load_cards(include_draft=True)[0]}

    lessons = load_lessons()
    pool = [fp for fp in analogue.fingerprints(include_scenario=True) if fp.key in lessons]
    if not pool:
        print("没有可用的经验条目")
        return 1

    targets = [fp for fp in pool if not args.case or fp.key == args.case]
    by_key = {fp.key: fp for fp in pool}

    for target in targets:
        tenv = env_of(target, card_map.get(target.key))
        print(f"\n## 目标：{target.label[:28]}")
        print(
            f"   五维：价格 {tenv['price']:.2f} · 劳资 {tenv['conflict']:.2f} · "
            f"监管 {tenv['regulatory']:.2f} · 缓冲 {tenv['buffer']:.2f} 年 · 承接 {tenv['substitute']:.2f}"
        )

        # 自身校验：经验前提在自己身上必须成立，否则是经验写错了
        for item in lessons[target.key]:
            ok = holds(item["holds_when"], tenv)
            if not ok:
                print(f"   [自身不成立] {item['claim'][:34]}（{item['holds_when']}）")

        # 类比校验：同类型里最近的 3 个，其经验在新案例上是否成立
        same = [
            fp for fp in pool
            if fp.shock_type == target.shock_type and fp.key != target.key
        ]
        spans = analogue.feature_ranges(pool)
        same.sort(key=lambda fp: fp.distance(target, spans))
        #: 取前 5 而不是 3（2026-12-04）：22 张卡时，真正有用的机制类比
        #: （如「许可导致替代失效」的日韩材料）可能排在第 4 位——
        #: 只看前 3 会把它整条漏掉，而漏掉的恰好是最该看的那条。
        for other in same[:5]:
            dist = other.distance(target, spans)
            print(f"\n   类比 {other.label[:24]}　距离 {dist:.3f}")
            for item in lessons.get(other.key, []):
                ok = holds(item["holds_when"], tenv)
                mark = "可搬" if ok else "不可搬"
                print(f"     [{mark}] {item['claim'][:32]}　（前提 {item['holds_when']}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
