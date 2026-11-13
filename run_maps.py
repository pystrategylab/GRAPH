"""把历史案例渲染成可单独分发的地图页面。

    python run_maps.py                     # 全部案例 → reports/maps/
    python run_maps.py --case 2023_red_sea_shipping
    python run_maps.py --out reports/maps --seed 7

产物是**单个自包含 HTML**：无外链、无 key、无网络依赖。可以直接发给别人，
双击就能播放。这也是「不接 Esri」的直接好处——搬到任何一台机器上都不会白屏。

同时写一份 ``index.html`` 作为目录页，避免打开文件夹只看到一堆 hash 文件名。
"""

from __future__ import annotations

import argparse
import html
import sys
from pathlib import Path

from core import cards as card_store
from core import geomap


def _write_index(out_dir: Path, items: list[tuple[str, str, str, int, int]]) -> Path:
    rows = "\n".join(
        f'<tr><td><a href="{html.escape(name)}.html">{html.escape(label)}</a></td>'
        f"<td>{html.escape(window)}</td><td>{frames} 帧</td>"
        f"<td>{points} 个节点</td></tr>"
        for name, label, window, frames, points in items
    )
    page = f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>GRAPH 沙盘地图</title>
<style>
body{{background:#0D1117;color:#E6EDF3;font-family:-apple-system,'Segoe UI',sans-serif;padding:28px}}
h1{{font-size:20px;margin:0 0 6px}}
p{{color:#8B949E;font-size:13px;margin:0 0 20px}}
table{{border-collapse:collapse;width:100%;max-width:820px}}
th,td{{text-align:left;padding:8px 10px;border-bottom:1px solid #21262D;font-size:13px}}
th{{color:#8B949E;font-weight:500}}
a{{color:#58A6FF;text-decoration:none}}
a:hover{{text-decoration:underline}}
</style></head><body>
<h1>GRAPH 沙盘地图</h1>
<p>示意投影 · 不画国界 · 非制图精度。每个页面自包含，可单独分发。</p>
<table><thead><tr><th>案例</th><th>时间窗</th><th>帧</th><th>节点</th></tr></thead>
<tbody>
{rows}
</tbody></table>
</body></html>"""
    path = out_dir / "index.html"
    path.write_text(page, encoding="utf-8")
    return path


def main() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    parser = argparse.ArgumentParser(description="GRAPH 案例地图导出")
    parser.add_argument("--case", default="", help="只导出指定案例 key（默认全部）")
    parser.add_argument("--out", default="reports/maps", help="输出目录")
    parser.add_argument("--seed", type=int, default=7, help="随机种子")
    args = parser.parse_args()

    cards, problems = card_store.load_cards()
    for problem in problems:
        print(f"跳过：{problem}")

    if args.case:
        cards = [card for card in cards if card.key == args.case]
        if not cards:
            print(f"没有找到案例 {args.case}")
            raise SystemExit(1)

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    rows: list[tuple[str, str, str, int, int]] = []
    for card in cards:
        profile = None
        try:
            from core import profiles as profile_store

            profile = profile_store.get(card.profile_key)
        except KeyError:
            print(f"跳过 {card.key}：未知档案 {card.profile_key}")
            continue

        scene = geomap.build_scene(
            card_store.as_sandbox_data(card, profile),
            profile,
            shock=card.epicenter,
            steps=card.steps,
            seed=args.seed,
            step_days=card.step_days,
            title=card.label,
        )
        page = out_dir / f"{card.key}.html"
        page.write_text(geomap.render_html(scene), encoding="utf-8")
        rows.append(
            (
                card.key,
                card.label,
                card.time_window,
                len(scene.frames),
                len(scene.frames[0].nodes),
            )
        )
        note = ""
        if scene.unmapped:
            note = f"  未定位 {len(scene.unmapped)}：{'、'.join(scene.unmapped)}"
        if scene.broken_routes:
            note += f"  航线异常：{len(scene.broken_routes)}"
        print(f"{card.key:32s} → {page.name:36s}{len(scene.frames)} 帧{note}")

    index = _write_index(out_dir, rows)
    print(f"\n共 {len(rows)} 个案例 → {out_dir}（目录页 {index.name}）")


if __name__ == "__main__":
    main()
