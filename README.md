<p align="center">
  <img src="logo.png" alt="GRAPH Logo" width="420" />
</p>

<h1 align="center">GRAPH</h1>

<p align="center">
  <strong>Historical-Isomorphism Strategic Crisis Propagation, Supply-Chain Stress-Testing &amp; Multi-Party Game Engine</strong>
</p>

<p align="center">
  <a href="https://github.com/pystrategylab/GRAPH/actions/workflows/ci.yml"><img src="https://github.com/pystrategylab/GRAPH/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/Code_License-Apache_2.0-blue.svg" alt="Code License: Apache-2.0" /></a>
  <a href="DATA_LICENSE"><img src="https://img.shields.io/badge/Data_License-CC_BY--NC--SA_4.0-lightgrey.svg" alt="Data License: CC BY-NC-SA 4.0" /></a>
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB.svg" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/Crisis_Cards-95_(73_Verified)-16a34a.svg" alt="95 Crisis Cards (73 Verified)" />
  <img src="https://img.shields.io/badge/Backtest-70%2F73_(overlap%403%20%3D%200.91)-0ea5e9.svg" alt="Backtest 70/73" />
  <img src="https://img.shields.io/badge/LOO_Analogue_Recall-84%25_(61%2F73)-8b5cf6.svg" alt="LOO Recall 84%" />
  <a href="https://www.pystrategylab.com/graph"><img src="https://img.shields.io/badge/Website-pystrategylab.com-0f2342.svg" alt="Website" /></a>
</p>

---

**GRAPH** compiles real-world geopolitical crises and corporate supply-chain shocks into structured, citation-backed YAML cards, builds non-star multi-hop entity networks, simulates shock propagation across pluggable physical/price/financial/feedback channels, solves multi-party Nash &amp; Stackelberg equilibria, and audits every scenario against a verified library of **73 historical crises (1930–2024)**.

> **Zero LLM required for core computation.** All topology metrics, shock propagation, three-account ledgers, four ranking gates, edge ablation, parameter cliffs, policy shields, and 81-profile game equilibria run 100% deterministically offline. Optional LLM integration (Qwen / Gemini) is strictly bounded to intelligence extraction and advisor narration over pre-computed verdicts.

```mermaid
flowchart LR
    A["Historical Sources &amp; Trade/ERP Data"] --> B["Structured Event Cards (95 YAML)"]
    B --> C["Non-Star Multi-Hop Network"]
    C --> D["Deterministic Propagation\n(Physical / Price / Finance / Feedback)"]
    D --> E["3-Tier Physical Dimension Guard\n&amp; 4 Ranking Gates"]
    E --> F["Policy ROI (True Shields vs 0.0pp Traps)\n&amp; 81-Profile Game Equilibria"]
    B -. "73 Verified Historical Anchors\n(5D Mechanism Vector + Priors + Lessons)" .-> E
```

---

## What GRAPH Gives — And What It Refuses to Fake

| What GRAPH Computes | What GRAPH Refuses to Claim |
| :--- | :--- |
| Relative vulnerability tiers, structural chokepoints (via edge ablation), and beneficiary rerouting | Black-box GDP/revenue forecasts dressed up as point predictions |
| **3-Tier Physical Dimension Badges**: clearly separates *Dimensionless Structural Vulnerability Index*, *Physically Anchored Bills* (`tot_pct` / `cost_pct` / `regulatory_pct`), and *Composite Ranking Keys* | Treating an unanchored saturation index (e.g., `36.5%`) as "GDP will fall 36.5%" |
| **4 Automated Ranking Gates**: Fact Gate, Invoice Price Scope, Historical Reference-Group Reliability Gate, and 5pp `flat` Resolution Threshold | Printing noisy rankings when spread `< 5pp` or historical peers fail reproducibility |
| **Offensive vs Defensive Policy ROI**: distinguishes high-leverage true shields (`≥ 5pp`) from `0.0pp` inertia traps, alongside initiator reverse blowback and third-party collateral damage | Ignoring retaliation, third-party arbitrage leakage, or margin saturation ceilings |
| **Historical Isomorphism**: mechanism-vector matching across 73 verified anchors, automatic prior-adoption counterfactuals, and `holds_when`-verified transferable lessons | Superficial narrative analogies detached from channel physics |

---

## Two Purpose-Built Scale Applications

GRAPH separates **sovereign/geopolitical dynamics** from **corporate balance-sheet dynamics** so unit semantics never collide:

1. **Geo-Macro Edition (`Graph.py` · port `8501`)** — Sovereign &amp; international trade scale:
   - Equity leverage (`asset_multiplier`) is intentionally neutralized to `1.0` (nations do not have corporate shareholder equity); vulnerability is governed by physical inventory (`stock_days`), FX reserve import cover (`import_cover`), market-access diversification (`market_access`), invoice-backed Terms-of-Trade bills (`tot_pct`), and IMF-style FX-debt / spread / SWIFT financial channels (`settle_finance`, with reserve-currency issuer immunity).
   - Built-in **Real Bilateral Trade Matrix Compiler** (`UN Comtrade / IEA / CSV` → non-star multi-hop graphs with parallel directed `demand_loss` edges).
2. **Enterprise Supply-Chain Edition (`Graph_Micro.py` · port `8503`)** — Corporate &amp; financial stress-test scale:
   - Activates corporate equity leverage (`asset_multiplier`), fixed-cost operating leverage (`fixed_cost_share`), cash runway (`cash_usd_bn / daily_opex_usd_bn`), single-source concentration (`transit_import_share`), and regulatory compliance cost (`regulatory_burden`).
   - Includes a **4-Dimension Corporate Financial Health Diagnostic**, **ERP/BOM CSV Graph Builder**, **Commercial Exclusivity Game Solver**, and **8 Consulting Stress-Test Tracks** exporting self-contained, zero-CDN printable HTML/PDF &amp; Markdown dossiers.

---

## Reproducible 2026–2027 Stress-Test Highlights

All scenarios below are included in `cards/` (`status: draft`, hypothetical stress tests) and reproducible in one CLI command:

- **US–China AI Compute Controls (`2026_bis_remote_compute_rule`)**: Dimensionless `market_access` index shows transit hubs (`SGP`/`MYS` `36.5%`, `2.7×` buffer saturation on a 13.5-day cushion) sitting in the same tier as `CHN` (`37.9%`); expanding short-term stockpile is a **`0.0pp` inertia trap**, while market diversification cuts vulnerability by **`-6.6pp`**, and US chipmakers face **`-11.4%`** export-revenue satellite blowback.
- **Global Tariff 2.0 &amp; Origin Penetration (`2026_global_tariff_origin_audit`)**: Although aimed at China (`17.8%`), US-concentrated Mexico (`45.5%`, `5.4×` buffer saturation) and Vietnam (`37.0%`) absorb the heaviest structural shock, India captures `+3.5%` reroute share, and the US faces `-17.1%` reverse demand/channel blowback.
- **BOJ Hike &amp; Yen Carry Trade Unwind (`2026_boj_yen_carry_unwind`)**: Pure funding-liquidity shock (`swift_freeze = 0.0`) demonstrating reserve-currency FX-debt immunity (`USA`/`GBR` financial mismatch = `0.0%`) versus EM balance-sheet stress (`TUR 6.31%`, `MEX 4.01%`).
- **AI CAPEX `-20%` Slowdown (`2026_ai_capex_slowdown_optical_chain`)**: Even a mild 20% hyperscaler CAPEX deceleration exposes high-leverage GPU cloud renters (`CoreWeave 81.3%`) and customer-concentrated optical transceiver vendors (`82.5%`) far more severely than low-leverage `NVIDIA` (`30.4%`); cutting fixed-cost rigidity (`-25.2pp`), extending cash runway (`-17.8pp`), and deleveraging (`-10.1pp`) emerge as true shields while stockpiling is `0.0pp`.
- **US De Minimis (T86) Repeal &amp; Warehouse Cash Crunch (`2026_crossborder_t86_overseas_warehouse`)**: Automatically retrieves its real-world historical twin **`2021_eu_vat_crossborder_reform` (`d = 0.033`)**; air-freight charters (`81.0%`) and leveraged drop-shippers (`80.3%`) take the brunt while ocean freight (`+22.5%`) and overseas 3PL warehouses (`+11.9%`) emerge as structural beneficiaries.

---

## Quick Start

```bash
git clone https://github.com/pystrategylab/GRAPH.git
cd GRAPH
pip install -r requirements.txt
```

### Launch Interactive Web UIs (Offline Ready)

```bash
# Geo-Macro Edition (sovereign scale, http://localhost:8501)
python -m streamlit run Graph.py --server.port 8501

# Enterprise Supply-Chain Edition (corporate scale, http://localhost:8503)
python -m streamlit run Graph_Micro.py --server.port 8503
```

Windows shortcut:
```powershell
.\run.bat geo    # Geo-Macro Edition (8501)
.\run.bat micro  # Enterprise Edition (8503)
```

### Unified CLI (`python -m core.cli`)

```bash
# 1. Historical-isomorphism simulation + prior-adoption counterfactual + 4 gates
python -m core.cli sim --card 2026_hormuz_closure --allow-draft

# 2. Offensive & defensive policy advisor (2-turn matrix + blowback + verified lessons)
python -m core.cli policy --card 2026_bis_remote_compute_rule --allow-draft

# 3. Multi-party Nash / Stackelberg equilibria & secondary-deterrence tipping scan
python -m core.cli game --card 2026_secondary_financial_sanctions --target RUS --swings TUR,UAE,IND

# 4. Target edge ablation & +/-50% parameter cliff audit
python -m core.cli exposure --card 2026_ai_capex_slowdown_optical_chain --target CRWV --allow-draft

# 5. Compile non-star multi-hop graphs from real trade / supply-chain matrices
python -m core.cli trade --matrix semiconductors_2024 --epicenter USA
python -m core.cli supply --matrix ev_battery_chain_2025 --mode credit_crunch

# 6. Generate board-ready enterprise consulting stress-test report (Markdown + printable HTML)
python -m core.cli consult --track crossborder_t86 --client "Sample Board" --write

# 7. Full historical backtest, analogue audit, parameter audit & health check
python -m core.cli refresh-reports
```

### Optional LLM Configuration

Core simulation, backtesting, game theory, maps, and offline concept lookup work **without any API key**. To enable intelligence extraction and the **Xuanji** strategic advisor chat, set environment variables or `.streamlit/secrets.toml`:

```toml
LLM_PROVIDER = "qwen"          # "qwen" (DashScope OpenAI-compatible) or "gemini"
DASHSCOPE_API_KEY = "sk-..."   # or GEMINI_API_KEY = "..."
```

---

## Validation, Historical Library &amp; Known Limits

Every engine change is verified against a zero-network CI suite (`.github/workflows/ci.yml`):

```bash
python tests/smoke_test.py         # Core engine, ledger, analogue, policy & game regression
python tests/app_test.py           # Headless Streamlit AppTest for Graph.py & Graph_Micro.py
python scripts/run_health.py --fast # 95-card schema integrity, star-graph & report freshness check
```

### Current Historical Benchmark Snapshot (`73` Verified Cases · `1930–2024`)

- **Instrument Coverage (All 7 Families Above Minimum Gate `n >= 5`)**: `compliance_cost` (14), `price_shock` (14), `trade_restriction` (14), `export_control` (9), `financial_sanction` (9), `outage` (9), `blockade` (8).
- **Deterministic Expectation Cascade (`expectation`)**: `70 / 73` directional pass, average `overlap@3 = 0.91`, beneficiary identification `62 / 66`.
- **Static 5D Mechanism-Vector Leave-One-Out Recall**: `61 / 73 (84%)` with `0` seed drift.
- **Time-Split Consistency**: Calibration split (`36` cases) `0.84` vs holdout split (`37` cases) `0.79` (`Δ = -0.05`).

### Known Limits (Disclosed Upfront)

1. **Amplitude Anchoring**: Only invoice-backed `price_shock` (`tot_pct`), financial/cost/regulatory ledgers, and `export_loss` satellite accounts carry direct macroeconomic/financial units. Pure `market_access` / `physical` unserved ratios multiply saturation `E = hit / (buffer + hit)` by an unanchored engineering slope `severity_scale = 0.5` and must only be read as relative rankings, buffer-saturation multiples, or comparative `pp` policy deltas.
2. **Judgment Inputs**: Several scenario parameters (`control`, `volatility`, `export_markets`) are domain estimates tracked explicitly under `calibration.judgment` and audited via prior-adoption counterfactuals.
3. **Scenario Status**: Draft cards (`status: draft`) are scenario stress tests, never factual forecasts or investment advice.

---

## Repository Structure

```text
Graph.py / Graph_Micro.py      Two Streamlit apps (Geo-Macro state scale / Enterprise corporate scale)
core/                          Acyclic layered engine (AST-enforced dependency boundaries)
  engine.py                    Self-contained network simulation engine & state machine
  transmission.py              5 pluggable cascade models + price/cost/regulatory/finance/feedback channels
  derive.py                    Dimensional buffer formulas (stock_days, import_cover, cash_runway, market_access...)
  ledger.py                    Three-account accounting invariant (residual <= 1e-9) & 3-tier anchor classifier
  analogue.py / prior.py       5D mechanism-vector isomorphism, reference-group reliability & parameter priors
  analogue_sim.py / verdict.py 4-gate ranking verdict engine & automatic prior-adoption counterfactuals
  lessons.py                   Evaluated `holds_when` transferable historical lessons
  exposure.py                  Edge ablation, +/-50% parameter cliff scan & cross-library vulnerability radar
  policy_advisor.py            Offensive/defensive lever ROI, inertia-trap filter & 2-turn interaction matrix
  game_theory.py               Multi-party Nash/Stackelberg solver & secondary-deterrence tipping scan
  trade_data.py / supply_chain.py  Bilateral trade & corporate ERP/BOM CSV multi-hop graph compilers
  consulting_kit.py            8 enterprise stress-test tracks → Markdown & zero-CDN printable HTML reports
  advisor.py / glossary_qa.py  Xuanji strategic advisor & 100+ offline concept Q&A
  cli.py / ui.py               Unified CLI and single Streamlit UI assembly layer
cards/                         95 structured YAML cards (73 verified historical + 22 scenarios)
data/                          Curated lessons, bilateral trade matrices, corporate baselines & 14 manuals
reports/                       Backtest, analogue audit, parameter audit, hub audits & flagship dossiers
tests/                         Offline smoke test suites & Streamlit AppTest regression
```

---

## Dual License &amp; Attribution

This repository uses a clear **Code + Data Dual License**:

- **Source Code (`core/`, `Graph.py`, `Graph_Micro.py`, `run_*.py`, `tests/`, `scripts/`)**: Licensed under the **[Apache License, Version 2.0](LICENSE)**.
- **Curated Datasets &amp; Research Assets (`cards/`, `data/`, `reports/`)**: Licensed under **[Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International (CC BY-NC-SA 4.0)](DATA_LICENSE)** — free for personal study, academic research, journalism, and non-commercial analysis with attribution; commercial resale or white-label redistribution requires written authorization.

See [NOTICE](NOTICE) for attribution details.

- **Project Website**: https://www.pystrategylab.com/graph
- **Organization**: https://github.com/pystrategylab
