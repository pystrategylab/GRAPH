"""记账契约：一次折损必须能回答「这笔损失是什么性质」。

## 为什么需要这个模块

模型原来只有一个 ``damage_factor``，所有原因都乘在同一个数上。后果在 2026
霍尔木兹案例里暴露得非常具体：

* 中国原油进口 1–9 月 **−15.3%**、6 月单月 **−41.3%**，模型记成「产出损失」；
* 但真实的性质是**主动少买**（沙特 −47.3%、俄罗斯 +41.3%，总量是砍下去的），
  不是「买不到」。炼厂开工 −11.23pp 才是真正的产出损失。

两件事的政策含义完全相反：**买不到**要建储备、找替代货源；**不买了**是价格
在起作用、需求在做功。记成一个数，就永远分不清该修哪一头。

## 契约（三条）

1. **分科目，不分大小。** 任何一次折损必须同时满足::

       unserved_demand + demand_destruction + direct_damage == 1 − damage_factor

   ``direct_damage`` 是震中被打坏的设施产能——既不是买不到也不是不买了。
   三项相加必须**精确**等于总折损，不允许「大概」。

2. **归因不改数。** ``demand_response`` 只决定这笔损失记在哪个科目，
   不改变 ``damage_factor``、不改变 ``power``、不改变任何排序。
   要让「主动少买」不折产出，是**下一个契约**的事，需要真值支撑——
   先把它记清楚，比先给它定价重要。否则又会变成
   「用缺失的通道换一个更低的读数」，这是本项目反复吃过的坑。

3. **两边都要记。** 价格通道既记买方多付的钱（``terms_of_trade``），
   也记卖方多收的钱（``terms_of_trade_gain``）。只记一边的账，天然是错的。

## 为什么「只做归因」不是敷衍

如果现在就规定「主动少买不折产出」，中国的读数会立刻变好——**而这正是诱惑所在**。
问题是：拿什么证明「少买」没有代价？炼厂开工 −11.23pp 说明产出确实掉了。
在没有真值之前给它定一个折减比例，本质上是**用拍出来的系数换一个更漂亮的排名**。

所以这一版只做三件事：把科目分开、把等式钉住、把「有多少是主动的」变成一个
可以填、可以争议、可以被真值推翻的字段。定价留到有证据的时候。
"""

from __future__ import annotations

from typing import Any

__all__ = ["LEDGER_TOLERANCE", "split_of", "check_model", "format_ledger"]

#: 三项相加与总折损的允许误差。全程是 float 累加，给 1e-9 已经远宽于实际误差；
#: 放到 1e-6 会掩盖真正的漏记（一次小的 infect 大约就是 1e-3 量级）。
LEDGER_TOLERANCE = 1e-9


def split_of(agent: Any) -> dict[str, float]:
    """把某个节点拆成三科 + 总折损，供报告与守卫共用同一套口径。"""
    unserved = float(getattr(agent, "unserved_demand", 0.0) or 0.0)
    destruction = float(getattr(agent, "demand_destruction", 0.0) or 0.0)
    direct = float(getattr(agent, "direct_damage", 0.0) or 0.0)
    total = max(0.0, 1.0 - float(getattr(agent, "damage_factor", 1.0)))
    return {
        "unserved_demand": unserved,
        "demand_destruction": destruction,
        "direct_damage": direct,
        "total": total,
        "residual": total - (unserved + destruction + direct),
    }


def check_model(model: Any) -> list[dict[str, float]]:
    """逐节点校验记账等式；任何一处不平就抛 AssertionError。

    故意抛异常而不是打警告：账不平意味着有一笔折损**没有归因**，
    而「没有归因」在报告里会长得和「没有受损」一模一样。
    """
    rows: list[dict[str, float]] = []
    for node_id, agent in model.agents.items():
        row = split_of(agent)
        row["id"] = node_id  # type: ignore[assignment]
        if abs(row["residual"]) > LEDGER_TOLERANCE:
            raise AssertionError(
                f"记账不平：{node_id} 总折损 {row['total']:.6f}，"
                f"三科合计 {row['unserved_demand'] + row['demand_destruction'] + row['direct_damage']:.6f}，"
                f"残差 {row['residual']:.2e}"
            )
        rows.append(row)
    return rows


def format_ledger(model: Any) -> str:
    """按「谁受损最多」列三科明细。三科都为零的节点不列（它没被这段冲击打到）。"""
    rows = [row for row in check_model(model) if row["total"] > 0]
    rows.sort(key=lambda row: -row["total"])
    if not rows:
        return "（无受损节点）"
    lines = [
        "节点             总折损   买不到   不买了   设施受损   主动少买占比",
        "-" * 68,
    ]
    for row in rows:
        attributable = row["unserved_demand"] + row["demand_destruction"]
        share = row["demand_destruction"] / attributable if attributable > 0 else 0.0
        label = model.graph.nodes[row["id"]].get("label", row["id"])
        lines.append(
            f"{label:<14}{row['total'] * 100:8.2f}{row['unserved_demand'] * 100:9.2f}"
            f"{row['demand_destruction'] * 100:9.2f}{row['direct_damage'] * 100:11.2f}"
            f"{share * 100:13.0f}%"
        )
    return "\n".join(lines)
