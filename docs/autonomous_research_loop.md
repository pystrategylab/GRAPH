# 自主研究循环（L1 + L2 已实现）

## 文件

| 文件 | 作用 |
|---|---|
| `docs/research_backlog.yaml` | 待办队列：问题、优先级、验收标准、状态 |
| `docs/research_log.md` | 每轮选中的任务与基线（只追加） |
| `scripts/run_health.py` | 确定性采集：卡片校验、事实闸、星型图卡、审计摘要、快速测试、backlog |
| `reports/health.json` | 机器可读健康基线 |
| `scripts/research_cycle.py` | L1 选任务/采基线；L2 用 `--propose-cmd` 在沙箱跑提案、验证、回滚 |

## 命令

```bash
python scripts/run_health.py
python scripts/research_cycle.py --dry-run   # 只看下一个任务
python scripts/research_cycle.py            # L1：跑健康检查并追加 docs/research_log.md
python scripts/research_cycle.py --propose-cmd "python my_agent.py"              # L2：沙箱提案，仅留提案
python scripts/research_cycle.py --propose-cmd "python my_agent.py" --apply      # 验证通过后回写
python scripts/research_cycle.py --propose-cmd "..." --approve                   # 人工批准高风险变更
```

## L2 沙箱协议

1. 复制工作区到临时目录（排除 `.git`、`.streamlit`、`__pycache__`、`reports/health.json`）；
2. 写 `reports/proposals/<item>_<stamp>/context.json`（任务 + 健康基线 + 护栏）；
3. 提案命令在沙箱 cwd 执行，环境变量 `RESEARCH_WORKSPACE / RESEARCH_CONTEXT / RESEARCH_ITEM_ID`；
4. 收集新增/修改/删除文件并生成 `changes.diff`；
5. 护栏自动拒绝（除非 `--approve`）：
   - 删除文件；
   - 修改/新增测试；
   - 改卡片 `ground_truth`；
   - 改 `FLAT_GAP / ANCHOR_MIN_HITS / ANCHOR_STRONG_HITS / MIN_POOL / FLAT_RATE_GATE / TIE_GAP`；
6. 在沙箱跑 `scripts/run_health.py`：加载问题 0、快速测试全过才 accepted；
7. 失败 → 丢弃沙箱，真实仓库不动；通过 → 写 `result.json/changes.diff/health.json`；
8. 默认只留提案；加 `--apply` 才把变更复制回根仓库（先备份，回写后再验，失败恢复）。

提案命令可以是任何能读写沙箱的 agent/CLI（本仓库不内置 LLM 提案器，避免密钥/不可控调用）。

`run_health.py` 退出码：加载问题或快速测试失败时为 1，可用于 CI/调度器报警。

## 一轮循环（L1 → L2 的边界）

L1 只做到：

1. 读 `research_backlog.yaml`，按 P0→P1→P2 选第一个 open；
2. 跑健康检查，记录基线到 `reports/health.json` 与 `docs/research_log.md`；
3. 输出 `next_item` 和健康摘要，交给外部 agent/人。

L2 的提案命令需要做到：

1. agent 按 `next_item` 只改一个最小补丁（在 `RESEARCH_WORKSPACE` 内）；
2. 由 `research_cycle.py` 自动跑 `run_health.py`；卡片/判据类变更还应另跑专项审计；
3. 若测试失败/护栏命中/回写失败，`research_cycle.py` 自动丢弃沙箱或恢复备份；
4. 通过后提交分支/PR，更新 backlog 状态，再进下一轮。

## 调度示例

Windows Task Scheduler（每天 09:00，只记录基线）：

```powershell
schtasks /Create /TN "GraphResearch" /SC DAILY /ST 09:00 /TR "python D:\Graph\scripts\research_cycle.py"
```

cron（Linux）：

```cron
0 9 * * * cd /path/to/Graph && python scripts/research_cycle.py
```

GitHub Actions：

```yaml
on:
  schedule:
    - cron: "0 1 * * *"
  workflow_dispatch:
jobs:
  health:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: python scripts/run_health.py
```

## 护栏（必须保留）

- 不降低 `FLAT_GAP` / `ANCHOR_MIN_HITS` / 参照组门槛；
- 不删除/跳过测试来变绿；
- 不伪造证据、不篡改历史 `ground_truth`；
- 新数字必须有来源，否则标 `judgment`；
- 每轮只改一个 backlog 项；
- 连续两轮无有效改进就停；
- 以下变更必须人工批准：改判据阈值、改史实、改分类学、接外部数据、许可证/dual-use。

## 当前首轮任务

`fact-gate-hard`（P0）：草稿/反事实/证据缺口卡应默认禁止具名排名，而不是只警告。
