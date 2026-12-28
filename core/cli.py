"""GRAPH 纵横统一命令行入口。

用法：
    python -m core.cli sim --card 2026_hormuz_closure --allow-draft
    python -m core.cli verdict --card 1973_oil_crisis
    python -m core.cli backtest
    python -m core.cli analogue
    python -m core.cli branch --case 2011_thai_flood --adopt-prior
    python -m core.cli params
    python -m core.cli hub --all --write
    python -m core.cli health
    python -m core.cli refresh-reports
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

COMMANDS: dict[str, tuple[str, str]] = {
    "sim": ("run_analogue_sim.py", "以历史同构为基础的四段式推演简报"),
    "policy": ("run_policy_advisor.py", "攻防双向政策参谋（两轮博弈矩阵 + 回旋镖账 + 历史可迁移教训）"),
    "game": ("run_game.py", "多方策略博弈与动态选边均衡（纳什 / 斯塔克尔伯格 / 次级威慑临界点）"),
    "campaign": ("run_campaign.py", "连环多回合状态继承兵棋（跨回合复利双杀 + 缓冲耗损延续）"),
    "sensitivity": ("run_sensitivity.py", "±20% 参数扰动稳健性体检（P10–P90 误差带 + 头号护盾抗扰动校验）"),
    "trade": ("run_trade_builder.py", "真实双边贸易数据 → 非星型多跳草稿卡编译器（UN Comtrade / CSV）"),
    "supply": ("run_supply_chain.py", "企业版多跳供应链矩阵 / ERP CSV → 财报基线草稿卡编译器（B2B 企业版）"),
    "finance": ("run_finance.py", "参数客观率血统审计 + 财务可核算影响账本（营收/EBIT/现金跑道/触发时间窗）"),
    "consult": ("run_consulting.py", "企业战略咨询一键交付引擎（5 大高客单价赛道 → 董事会 Markdown + 可打印 PDF HTML）"),
    "exposure": ("run_exposure.py", "对象脆弱性与防御性暴露分析（跨全库雷达 / 单卡边消融与悬崖扫描）"),
    "verdict": ("run_verdict.py", "四道名次判据与等价类输出"),
    "backtest": ("run_backtest.py", "历史回测与时间切分报告"),
    "analogue": ("run_analogue_audit.py", "静态坐标验收、留一法与参照组审计"),
    "branch": ("run_branch_compare.py", "情景分支对照 / 先验采纳对照"),
    "params": ("run_params_audit.py", "生产路径与档案字段承重审计"),
    "hub": ("run_hub_audit.py", "1973 / 1979 多指标战略枢纽审计"),
    "health": ("scripts/run_health.py", "系统健康基线、星型卡与报告新鲜度体检"),
}


def _print_help() -> None:
    print("GRAPH 纵横统一 CLI（python -m core.cli <subcommand> [args...]）\n")
    print("可用子命令：")
    for name, (_, desc) in COMMANDS.items():
        print(f"  {name:<16}{desc}")
    print(f"  {'refresh-reports':<16}一键重生成 analogue / parameters / backtest / hub / health 全部报告")


def _run_script(rel_path: str, extra: list[str]) -> int:
    script = ROOT / rel_path
    proc = subprocess.run([sys.executable, str(script), *extra], cwd=str(ROOT))
    return int(proc.returncode)


def _refresh_reports() -> int:
    steps = [
        ("run_analogue_audit.py", ["--anchors", "--write"]),
        ("run_params_audit.py", []),
        ("run_backtest.py", []),
        ("run_hub_audit.py", ["--all", "--write"]),
        ("scripts/run_health.py", ["--no-tests"]),
    ]
    for script, args in steps:
        print(f"\n>>> {script} {' '.join(args)}")
        code = _run_script(script, args)
        if code != 0:
            return code
    return 0


def main(argv: list[str] | None = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("-h", "--help", "help"):
        _print_help()
        return 0
    cmd, rest = args[0], args[1:]
    if cmd == "refresh-reports":
        return _refresh_reports()
    if cmd not in COMMANDS:
        print(f"未知子命令：{cmd}\n", file=sys.stderr)
        _print_help()
        return 2
    return _run_script(COMMANDS[cmd][0], rest)


if __name__ == "__main__":
    raise SystemExit(main())
