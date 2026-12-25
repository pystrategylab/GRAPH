"""有界研究循环：L1 基线 + L2 沙箱提案/验证/回滚。

用法：
    python scripts/research_cycle.py --dry-run
    python scripts/research_cycle.py                      # L1：只采基线、写日志
    python scripts/research_cycle.py --propose-cmd "..."  # L2：在沙箱里运行提案命令
    python scripts/research_cycle.py --propose-cmd "..." --apply  # 验证通过后回写真实仓库

L2 协议：
  1. 复制工作区到临时沙箱（排除 .git/.streamlit/__pycache__/reports/health.json）；
  2. 写 context.json（backlog 项 + 健康基线 + 护栏）并让提案命令在沙箱 cwd 修改文件；
  3. 收集 changed files，检查护栏（阈值/测试/ground_truth 默认不可改）；
  4. 在沙箱跑 scripts/run_health.py：加载问题 0、快速测试 0 失败才算通过；
  5. 把 context/result/changes.diff/health 写到 reports/proposals/<item>_<stamp>/；
  6. 失败：丢弃沙箱，不改真实仓库；通过：默认只留提案；加 --apply 才回写（失败恢复备份）。

提案命令可以是任何能在沙箱里改文件的 agent/CLI；环境变量：
  RESEARCH_WORKSPACE / RESEARCH_CONTEXT / RESEARCH_ITEM_ID。
"""

from __future__ import annotations

import difflib
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import yaml

BACKLOG = ROOT / "docs" / "research_backlog.yaml"
HEALTH = ROOT / "reports" / "health.json"
LOG = ROOT / "docs" / "research_log.md"
HEALTH_SCRIPT = ROOT / "scripts" / "run_health.py"
PROPOSAL_ROOT = ROOT / "reports" / "proposals"

IGNORE_NAMES = {
    ".git",
    "__pycache__",
    ".streamlit",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "venv",
    ".venv",
    "node_modules",
}
IGNORE_REL = {
    "reports/health.json",
    "docs/research_log.md",
}
#: 这些常量一旦被提案改动，默认拒绝（需 --approve 人工批准）。
HIGH_RISK_TOKENS = (
    "FLAT_GAP",
    "ANCHOR_MIN_HITS",
    "ANCHOR_STRONG_HITS",
    "MIN_POOL",
    "FLAT_RATE_GATE",
    "TIE_GAP",
)


def next_item() -> dict[str, Any] | None:
    items = yaml.safe_load(BACKLOG.read_text(encoding="utf-8")) or []
    rank = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
    open_items = [item for item in items if item.get("status") != "done"]
    if not open_items:
        return None
    open_items.sort(key=lambda item: rank.get(str(item.get("priority")), 9))
    return open_items[0]


def _run_health(workspace: Path) -> dict[str, Any]:
    proc = subprocess.run(
        [sys.executable, str(workspace / "scripts" / "run_health.py")],
        cwd=str(workspace),
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    path = workspace / "reports" / "health.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"error": proc.stderr.strip() or proc.stdout.strip() or "health 未生成"}


def _copy_workspace(target: Path) -> None:
    def ignore(directory: str, names: list[str]) -> set[str]:
        ignored = {name for name in names if name in IGNORE_NAMES}
        return ignored

    shutil.copytree(
        ROOT,
        target,
        ignore=ignore,
        dirs_exist_ok=True,
        ignore_dangling_symlinks=True,
    )
    # 不把真实仓库的临时健康/日志/提案带进沙箱
    for rel in IGNORE_REL:
        path = target / rel
        if path.exists():
            path.unlink()
    proposals = target / "reports" / "proposals"
    if proposals.exists():
        shutil.rmtree(proposals)


def _iter_files(base: Path) -> dict[str, Path]:
    files: dict[str, Path] = {}
    for path in base.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(base).as_posix()
        parts = set(rel.split("/"))
        if parts & IGNORE_NAMES:
            continue
        if rel in IGNORE_REL or rel.startswith("reports/proposals/"):
            continue
        if path.name.endswith((".pyc", ".pyo")):
            continue
        files[rel] = path
    return files


def _diff_files(original: Path, sandbox: Path) -> dict[str, Any]:
    before = _iter_files(original)
    after = _iter_files(sandbox)
    changed: list[str] = []
    added: list[str] = []
    removed: list[str] = []
    for rel in sorted(set(before) | set(after)):
        if rel not in before:
            added.append(rel)
        elif rel not in after:
            removed.append(rel)
        elif hashlib.sha256(before[rel].read_bytes()).digest() != hashlib.sha256(
            after[rel].read_bytes()
        ).digest():
            changed.append(rel)
    diff_parts: list[str] = []
    for rel in sorted(changed + added + removed):
        old = (original / rel).read_text(encoding="utf-8", errors="replace").splitlines(
            keepends=True
        ) if rel not in added else []
        new = (sandbox / rel).read_text(encoding="utf-8", errors="replace").splitlines(
            keepends=True
        ) if rel not in removed else []
        diff_parts.extend(
            difflib.unified_diff(
                old,
                new,
                fromfile=f"a/{rel}" if rel not in added else "/dev/null",
                tofile=f"b/{rel}" if rel not in removed else "/dev/null",
                n=3,
            )
        )
    return {
        "changed": changed,
        "added": added,
        "removed": removed,
        "diff": "".join(diff_parts),
    }


def _guardrails(diff: dict[str, Any], approve: bool) -> list[str]:
    problems: list[str] = []
    if diff["removed"]:
        problems.append(f"提案删除文件（默认禁止）：{', '.join(diff['removed'])}")
    if any(rel.startswith("tests/") for rel in diff["changed"] + diff["added"]):
        if not approve:
            problems.append("修改/新增测试文件需要 --approve（防止删断言变绿）")
    cards_touched = [
        rel for rel in diff["changed"] + diff["added"] if rel.startswith("cards/")
    ]
    if cards_touched and any(
        token in diff["diff"]
        for token in ("ground_truth:", "ranked:", "beneficiaries:", "magnitude:")
    ):
        if not approve:
            problems.append("修改卡片 ground_truth 需要 --approve")
    if any(token in diff["diff"] for token in HIGH_RISK_TOKENS):
        if not approve:
            problems.append("修改判据阈值常量需要 --approve")
    return problems


def _write_log(
    item: dict[str, Any],
    health: dict[str, Any],
    *,
    status: str,
    changed: list[str] | None = None,
    problems: list[str] | None = None,
) -> None:
    stamp = datetime.now().isoformat(timespec="seconds")
    cards = health.get("cards") or {}
    fact = (health.get("fact_gate") or {}).get("counts") or {}
    tests = health.get("tests") or {}
    audit = health.get("audit") or {}
    lines = [
        f"\n## Cycle {stamp} — {status}",
        f"- 选中：`{item.get('id')}`（{item.get('priority')} / {item.get('type')}）",
        f"- 问题：{item.get('question')}",
        f"- 验收：{item.get('acceptance')}",
        f"- 基线：cards={cards.get('total')}，fact_gate={fact}，"
        f"tests: {len(tests.get('passed', []))} 过 / {len(tests.get('failed', []))} 败，"
        f"留一={audit.get('loo_hit')}/{audit.get('loo_total')}",
    ]
    if changed is not None:
        lines.append(f"- 变更文件：{', '.join(changed) if changed else '无'}")
    for problem in problems or []:
        lines.append(f"- 拦截：{problem}")
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")


def _run_proposal(
    item: dict[str, Any],
    command: str,
    *,
    approve: bool,
    apply_changes: bool,
    timeout: float,
) -> int:
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    proposal_dir = PROPOSAL_ROOT / f"{item['id']}_{stamp}"
    proposal_dir.mkdir(parents=True, exist_ok=True)

    health = _run_health(ROOT)
    sandbox = Path(tempfile.mkdtemp(prefix="graph_research_"))
    try:
        _copy_workspace(sandbox)
        context = {
            "item": item,
            "health": {
                "cards": health.get("cards"),
                "fact_gate": (health.get("fact_gate") or {}).get("counts"),
                "audit": health.get("audit"),
                "star_cards": health.get("star_cards"),
            },
            "guardrails": {
                "no_threshold_changes_without_approve": True,
                "no_test_edits_without_approve": True,
                "no_ground_truth_edits_without_approve": True,
                "workspace": str(sandbox),
            },
        }
        context_path = proposal_dir / "context.json"
        context_path.write_text(
            json.dumps(context, ensure_ascii=False, indent=2), encoding="utf-8"
        )

        env = dict(os.environ)
        env.update(
            {
                "RESEARCH_WORKSPACE": str(sandbox),
                "RESEARCH_CONTEXT": str(context_path),
                "RESEARCH_ITEM_ID": str(item.get("id")),
            }
        )
        try:
            proc = subprocess.run(
                command,
                shell=True,
                cwd=str(sandbox),
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            _write_log(item, health, status="REJECTED（提案超时）", problems=["超时"])
            (proposal_dir / "result.json").write_text(
                json.dumps({"status": "rejected", "reason": "timeout"}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            return 1

        diff = _diff_files(ROOT, sandbox)
        guard_problems = _guardrails(diff, approve)
        if not diff["changed"] and not diff["added"] and not diff["removed"]:
            guard_problems.append("提案没有改动任何文件")
        if proc.returncode != 0:
            guard_problems.append(f"提案命令退出码 {proc.returncode}")
            if proc.stderr.strip():
                guard_problems.append(f"stderr: {proc.stderr.strip()[:500]}")

        (proposal_dir / "changes.diff").write_text(diff["diff"], encoding="utf-8")
        sandbox_health = _run_health(sandbox) if not guard_problems else {}
        if sandbox_health:
            cards = sandbox_health.get("cards") or {}
            tests = sandbox_health.get("tests") or {}
            if cards.get("load_problems"):
                guard_problems.append(f"沙箱加载问题：{cards['load_problems']}")
            if tests.get("failed"):
                guard_problems.append(f"沙箱快速测试失败：{tests['failed']}")
            if not tests.get("passed"):
                guard_problems.append("沙箱快速测试没有通过记录")
            (proposal_dir / "health.json").write_text(
                json.dumps(sandbox_health, ensure_ascii=False, indent=2), encoding="utf-8"
            )

        accepted = not guard_problems
        result = {
            "status": "accepted" if accepted else "rejected",
            "item": item,
            "changed": diff["changed"],
            "added": diff["added"],
            "removed": diff["removed"],
            "problems": guard_problems,
            "stdout": proc.stdout[-2000:],
            "stderr": proc.stderr[-2000:],
            "applied": False,
        }
        if accepted and apply_changes:
            backup_dir = proposal_dir / "backup"
            backup_dir.mkdir(parents=True, exist_ok=True)
            for rel in diff["changed"] + diff["added"] + diff["removed"]:
                src = ROOT / rel
                dst = backup_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                if src.exists():
                    shutil.copy2(src, dst)
            try:
                for rel in diff["changed"] + diff["added"]:
                    src = sandbox / rel
                    dst = ROOT / rel
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src, dst)
                root_health = _run_health(ROOT)
                cards = root_health.get("cards") or {}
                tests = root_health.get("tests") or {}
                if cards.get("load_problems") or tests.get("failed"):
                    raise RuntimeError(
                        f"回写后验证失败：problems={cards.get('load_problems')} "
                        f"tests={tests.get('failed')}"
                    )
                result["applied"] = True
                result["root_health"] = {
                    "cards": cards,
                    "fact_gate": (root_health.get("fact_gate") or {}).get("counts"),
                    "tests": {
                        "passed": len(tests.get("passed", [])),
                        "failed": tests.get("failed", []),
                    },
                }
            except Exception as exc:
                # 恢复备份
                for rel in diff["changed"] + diff["added"] + diff["removed"]:
                    backup = backup_dir / rel
                    target = ROOT / rel
                    if backup.exists():
                        target.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(backup, target)
                    elif target.exists():
                        target.unlink()
                result["status"] = "rejected"
                result["problems"] = guard_problems + [f"回写失败已恢复：{exc}"]
                accepted = False

        (proposal_dir / "result.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        _write_log(
            item,
            sandbox_health or health,
            status=("ACCEPTED" if accepted else "REJECTED")
            + ("（已 --apply）" if result.get("applied") else "（仅提案）"),
            changed=diff["changed"] + diff["added"] + diff["removed"],
            problems=result["problems"],
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if accepted else 1
    finally:
        shutil.rmtree(sandbox, ignore_errors=True)


def main() -> int:
    args = sys.argv[1:]
    item = next_item()
    if item is None:
        print("backlog 已清空。")
        return 0
    if "--dry-run" in args:
        print(json.dumps(item, ensure_ascii=False, indent=2))
        return 0

    propose_cmd = ""
    if "--propose-cmd" in args:
        propose_cmd = args[args.index("--propose-cmd") + 1]
    if not propose_cmd:
        propose_cmd = os.getenv("RESEARCH_PROPOSE_CMD", "").strip()
    if propose_cmd:
        timeout = 600.0
        if "--timeout" in args:
            timeout = float(args[args.index("--timeout") + 1])
        return _run_proposal(
            item,
            propose_cmd,
            approve="--approve" in args,
            apply_changes="--apply" in args,
            timeout=timeout,
        )

    # L1：仅基线 + 日志
    health = _run_health(ROOT)
    _write_log(item, health, status="BASELINE_ONLY")
    print(
        json.dumps(
            {
                "next_item": item,
                "health": {
                    "generated_at": health.get("generated_at"),
                    "cards": health.get("cards"),
                    "fact_gate": (health.get("fact_gate") or {}).get("counts"),
                    "tests": {
                        "passed": len((health.get("tests") or {}).get("passed", [])),
                        "failed": (health.get("tests") or {}).get("failed", []),
                    },
                    "audit": health.get("audit"),
                },
                "note": "L1 只记录基线；L2 用 --propose-cmd 运行沙箱提案。",
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
