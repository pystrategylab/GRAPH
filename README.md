# GRAPH 纵横

**危机传导沙盘**：把历史危机编译成带出处的事件卡片，卡片编译成实体关系图，
用可插拔的传导模型仿真冲击的级联扩散，再用历史回测检验机制是否成立。

```
史料.md ──► 事件卡片（YAML，字段级引用） ──► 实体网络图 ──► 传导仿真 ──► 排序 / 记账 / 判据
                                    ▲                                        │
                                    └──────────── 历史回测打分 ◄──────────────┘
```

## 它做什么 / 不做什么

**能给的**：谁受损更重、谁受益、冲击走哪条通道、哪些缓冲在挡、损害记在哪个科目上、
历史上有哪些机制上相似的案例。

**不给的**：精确损失金额、发生时间、概率。幅度只有价格型冲击可与史料对账，
而那个对账**不是精度**（见下文「已知边界」）。

系统的定位是**结构化假设检验工具**，不是预测机：`flat`（分不出高下）时它直接拒绝排名次。

## 三层分工

| 层 | 位置 | 职责 |
| --- | --- | --- |
| 史料层 | `data/docs/*.md` → `data/kb.sqlite3` | 只举证：SQLite FTS5 全文检索，引用编号形如 `E12` |
| 卡片层 | `cards/*.yaml` | 组装：谁参与、什么关系、哪些数字，每个字段挂 evidence 引用 |
| 图谱层 | `core/` | 只计算：拓扑、传导、损害、记账、判据 |

数字全部来自确定性计算；LLM 只做**情报抽取、史料转录、参谋叙事**，不给数字、不排序。

## 快速开始

```bash
pip install -r requirements.txt

# 三个业务档案（同一套界面，差异收敛在 core/profiles.py）
python -m streamlit run Graph.py        # 地缘版   8501
python -m streamlit run Graph_Macro.py  # 宏观版   8502
python -m streamlit run Graph_Micro.py  # 企业版   8503

# Windows 一条命令启停
run.bat geo        # 或 macro / micro / backtest
```

LLM 功能可选：没有密钥时，依赖模型的功能（情报抽取、参谋问答、AI 同构论证）不可用，
推演、回测、地图、审计等纯计算部分照常运行。
配置走环境变量或 `.streamlit/secrets.toml`：`DASHSCOPE_API_KEY`（通义）或 `GEMINI_API_KEY`，
`LLM_PROVIDER=qwen|gemini` 显式选择。

## 命令行工具

```bash
python run_backtest.py                       # 历史回测 → reports/backtest.md
python run_backtest.py --holdout-from 2021   # 换时间切分线重跑
python run_maps.py                           # 自包含 HTML 沙盘地图 → reports/maps/
python run_verdict.py                        # 名次判据（flat 时不产名次）
python run_branch_compare.py --case 2023_red_sea_shipping \
    --set HUT.control=0 --label 全面复航      # 分支对照：同一张卡、一处扰动、两遍

python run_channel_audit.py                  # 七种缓冲口径是否"真的通水"
python run_ingest.py --fixture tests/fixtures/gdelt_sample.tsv --dry-run   # 情报入库（可选，默认关闭）
python run_params_audit.py                   # 参数承重 / 惰性 / 未通电 → reports/parameters.md
python run_manual_audit.py                   # 手册库检索覆盖度
python run_analogue_llm.py                   # LLM 同构标注与代码结论的比对
```

## 目录地图

```
Graph.py / Graph_Macro.py / Graph_Micro.py   三个 Streamlit 入口
core/                                        全部业务逻辑（34 个模块）
  profiles.py    三个业务档案（地缘 / 宏观 / 企业）
  cards.py       卡片解析、字段级校验、draft/verified/stale 状态机
  engine.py      自包含仿真引擎（拓扑 / 激活顺序 / 随机源 / 冲击结算）
  transmission.py 五种可插拔传导模型（economic 默认）
  backtest.py    历史回测 + 时间切分 + 覆盖度门槛
  analogue.py    机制向量同构检索（五维、Gower 距离、留一法）
  ai_analogue.py 同构的 AI 论证层（只论证，不排序）
  ledger.py      记账三科（买不到 / 不买了 / 设施受损）
  verdict.py     名次判据与等价类
  ui.py          唯一的 Streamlit 依赖
cards/                                       26 张事件卡片（20 张史料案例 + 6 张情景卡）
data/docs/                                   史料原文（入库后进 kb.sqlite3）
data/manual/                                 用户手册（10 篇）
reports/                                     回测、审计、判据、地图产物
tests/                                       smoke_test.py（核心链路）+ app_test.py（界面回归）
```

模块的依赖方向由 `core/__init__.py` 明文规定，自下而上，禁止反向依赖。

## 核心概念

- **卡片状态机**：`draft` 不能进沙盘、`verified` 需字段级引用校验、`stale` 不进基准集。
- **机制向量**：每张卡压成五个无量纲坐标（价格占比 / 对峙占比 / 监管占比 / 缓冲年数 / 替代率），
  同构检索只比这些，**不按图形状比**（1973 石油危机与 2023 红海拓扑相同但机制不同）。
- **传导模型**：经济公式（默认）/ 期望值（去随机）/ SIR / 阈值级联 / 固定概率。
  新增模型实现 `on_step_start` / `step_node` / `assess` 三个钩子即可注册。
- **记账三科**：损害不是一团模糊的"损失"，每一分都要归到科目上，且账目要对得平。
- **时间切分**：按事件年份把案例分成标定集与留出集（默认 2018 分界），
  看机制在晚近案例上是否同样成立。这是**事后诊断**，不是无泄漏验证——
  参数此前已用全部案例调过，真正的无泄漏验证只能靠前向登记。
- **覆盖门槛**：一个冲击类型少于 5 个案例，其分数只说明"机制跑得通"，
  不构成类内结论（报告里会直接标出缺口）。

## 情报入库（可选功能，默认关闭）

GDELT 事件流 → draft 卡片 + 登记表。**不给 `--fixture` 也不给 `--windows` 时它什么都不做**——
联网抓取的结果随窗口漂移，不能当回归基线，所以 CI 只跑离线分支。

```bash
# 离线（可审阅的文本 fixture，CI 跑的就是这条）
python run_ingest.py --fixture tests/fixtures/gdelt_sample.tsv --top 3 --dry-run

# 联网
python run_ingest.py --windows 8 --watchlist SAU,JPN,IND,DEU,USA --top 5 --out-dir cards
```

三条纪律（写在 `core/ingest.py` 顶部，测试里各钉一个断言）：

1. **筛选只用三条硬指标**：报道量 / 事件条数 / |Goldstein| 极值，不做语义打分；
2. **幂等**：key 是事件指纹（日期 + 双方 + 关系类型），重跑不新建，相似卡跳过并记录原因；
3. **绝不自动签核**：产出恒为 `status: draft`、无 `ground_truth`、进不了回测，
   provenance 写进 notes，另生成 `reports/ingest_<日期>.md` 登记表。

它提高的是**入库速度**，不是卡片质量：draft 没有证据、时间尺度是占位值，签核前不可引用。

## 验证与信任

- `reports/backtest.md`：20 个历史案例（价格 5 / 物理 5 / 准入 5 / 监管成本 5，四类均达门槛）、五种模型、多种子均值，
  overlap@3 主指标 + Spearman ρ 辅指标，模型档位由**配对胜负 + 符号检验**决定，
  不按均值排名次。
- 每次回测自带：触顶（通道饱和）检查、覆盖不足提示、时间切分、已知框架缺陷清单。
- `python tests/smoke_test.py`：核心链路冒烟（无 pytest、不联网）。
- `python tests/app_test.py`：界面端到端回归（假 LLM / 假 GDELT，不联网）。

## 已知边界

1. **只有价格型冲击提供可与史料对账的幅度**，其余类型只判方向。
2. 那个幅度是 `进口占比 × (m^(1+ε) − 1)` 的乘积，**右端三项全部外部给定，级联不参与**，
   所以它是输入自洽性检验，不是传导精度。
3. 多数案例的 `power` / `asset_multiplier` / `volatility` 仍是判断值，无外部出处。
4. **无替代机制**：断供后不会重路由，模型系统性高估冲击。
5. **双峰是结构性的**：默认模型逐边掷骰，单节点损害只有"被撞 / 没被撞"两档；
   去随机的代价是失去"可能完全不发生"这一档。

## 更多文档

`data/manual/` 下有 10 篇用户手册：快速上手、指标怎么读、面板与按钮、数据与证据链、
引擎机制、判据与分档、口径与尺度、同构检索、常见误读、常见问题。
