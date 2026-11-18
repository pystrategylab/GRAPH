"""情报入库 CLI（**可选功能**）：GDELT 事件 → draft 卡片 + 登记表。

    python run_ingest.py --fixture tests/fixtures/gdelt_sample.tsv --top 3 --dry-run
    python run_ingest.py --fixture tests/fixtures/gdelt_sample.tsv --out-dir cards
    python run_ingest.py --windows 8 --watchlist SAU,JPN,IND,DEU,USA --top 5

为什么默认什么都不做：
    这条链路依赖外网（联网分支）与可选的 LLM，结果随抓取窗口漂移，不能当回归基线。
    所以既不给 ``--windows`` 也不给 ``--fixture`` 时，本脚本**直接退出**并打印用法——
    它不会"顺手"去抓一次网。

三条纪律（写在 ``core/ingest.py`` 的模块注释里，这里再抄一遍，因为它是这个功能的全部价值）：
  1. 筛选只用三条硬指标：报道量 / 事件条数 / |Goldstein| 极值，不做语义打分；
  2. 幂等：key = 事件指纹（日期 + 双方 + 关系类型），重跑不新建；相似卡跳过并记录原因；
  3. 绝不自动签核：产出恒为 ``status: draft``、无 ``ground_truth``、进不了回测。
"""

from __future__ import annotations

import argparse
import sys
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

from core import cards as card_store
from core import gdelt
from core import ingest as ingest_mod
from core import profiles

USAGE = """GRAPH 情报入库（可选功能）

  # 离线：用 fixture 跑通全链路（CI 与本地演示都用这条）
  python run_ingest.py --fixture tests/fixtures/gdelt_sample.tsv --top 3 --dry-run

  # 联网：抓最近 N 个 15 分钟窗口
  python run_ingest.py --windows 8 --watchlist SAU,JPN,IND,DEU,USA --top 5

纪律：产出恒为 draft、无 ground_truth、进不了回测；签核必须人工完成。
"""


def _fetch_network(windows: int, watchlist: list[str], timeout: int) -> tuple[list[dict], dict]:
    """联网分支：逐窗口下载 → 解析。失败窗口记录在 provenance 里，不静默丢弃。"""
    urls = gdelt.export_urls(windows=windows)
    stats: list[dict] = []
    events: list[dict] = []
    for url in urls:
        entry = {"url": url, "rows": 0, "events": 0, "error": None}
        try:
            with urllib.request.urlopen(url, timeout=timeout) as response:
                raw = response.read()
            rows = gdelt.read_export_rows(raw)
            found = gdelt.parse_events(rows, watchlist or None)
            entry["rows"], entry["events"] = len(rows), len(found)
            events.extend(found)
        except (urllib.error.URLError, TimeoutError, OSError, Exception) as exc:  # noqa: B014
            entry["error"] = str(exc)
        stats.append(entry)
    stamp = urls[-1].rsplit("/", 1)[-1][:8] if urls else date.today().strftime("%Y%m%d")
    provenance = {
        "source": "GDELT 2.0 Event Export（联网抓取）",
        "fetched_at": date.today().isoformat(),
        "stamp": stamp,
        "watchlist": watchlist,
        "windows": [item["url"] for item in stats],
        "window_stats": stats,
        "events_scanned": len(events),
    }
    return events, provenance


def _read_fixture(path: str, watchlist: list[str]) -> tuple[list[dict], dict]:
    rows, windows = ingest_mod.read_fixture(path)
    events = gdelt.parse_events(rows, watchlist or None)
    provenance = {
        "source": f"离线 fixture：{path}",
        "fetched_at": date.today().isoformat(),
        "stamp": Path(path).stem,
        "watchlist": watchlist,
        "windows": windows,
        "events_scanned": len(events),
    }
    return events, provenance


def main() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    parser = argparse.ArgumentParser(
        description="情报入库（可选功能）：GDELT 事件 → draft 卡片",
        epilog="不给 --windows 或 --fixture 时本脚本不做任何事，这是有意的。",
    )
    parser.add_argument("--fixture", default="", help="离线 fixture（.tsv/.csv/.zip 或 zip 目录）")
    parser.add_argument("--windows", type=int, default=0, help="联网：抓最近 N 个 15 分钟窗口（默认 0 = 不联网）")
    parser.add_argument("--watchlist", default="", help="逗号分隔的三字母国家码；留空表示不过滤")
    parser.add_argument("--top", type=int, default=5, help="最多起草几张（按三条硬指标取前 N）")
    parser.add_argument("--profile", default="macro", help="卡片档案：macro / geo / micro")
    parser.add_argument("--out-dir", default=str(card_store.CARDS_DIR), help="draft 落盘目录")
    parser.add_argument("--report-dir", default="reports", help="登记表目录")
    parser.add_argument("--timeout", type=int, default=60, help="单窗口下载超时（秒）")
    parser.add_argument("--dry-run", action="store_true", help="只出登记表，不落盘")
    args = parser.parse_args()

    if not args.fixture and args.windows <= 0:
        print(USAGE)
        raise SystemExit(2)

    profile = profiles.get(args.profile)
    watchlist = [item.strip().upper() for item in args.watchlist.split(",") if item.strip()]

    if args.fixture:
        events, provenance = _read_fixture(args.fixture, watchlist)
    else:
        events, provenance = _fetch_network(args.windows, watchlist, args.timeout)

    if not events:
        raise SystemExit(
            "没有解析出可用事件：检查 watchlist 是否过窄，或 fixture 的列数是否符合 GDELT export 格式（61 列）。"
        )

    out_dir = Path(args.out_dir)
    known, _problems = card_store.load_cards(out_dir, include_draft=True)
    report = ingest_mod.ingest(
        events,
        profile,
        provenance,
        top=args.top,
        out_dir=out_dir,
        dry_run=args.dry_run,
        known_cards=known,
    )

    markdown = ingest_mod.format_markdown(report)
    print(markdown)

    report_dir = Path(args.report_dir)
    report_dir.mkdir(parents=True, exist_ok=True)
    out_path = report_dir / f"ingest_{date.today().isoformat()}.md"
    out_path.write_text(markdown, encoding="utf-8")
    print(f"登记表已写入 {out_path}")
    if args.dry_run:
        print("（dry-run：未落盘任何卡片）")


if __name__ == "__main__":
    main()
