"""启动前自检：仓库是否可写。

为什么值得单独一个函数（2026-11-29）：

  连续三轮「改参数 → 读数不变」，每一轮都被解释成机制问题
  （先说 market_access 把结构压平、再说转移效率），真正原因是
  **191 个文件带只读属性，改动根本没落盘**。
  这类失败最贵：模型不准只影响一个数，写入失败会让后续所有结论悬空。

  测试里有 `test_repo_files_are_writable` 兜底，但测试是「事后」的；
  这个函数是「事前」的——入口启动就打印一行，改之前就知道能不能写。
"""

from __future__ import annotations

import stat
from pathlib import Path

#: 会被频繁改写、因此最该检查的目录。
WATCHED = ("cards", "core", "tests", "data")


def read_only_files(folders: tuple[str, ...] = WATCHED) -> list[str]:
    """列出只读文件（相对路径）；空列表表示全部可写。"""
    found: list[str] = []
    for folder in folders:
        root = Path(folder)
        if not root.exists():
            continue
        for path in root.rglob("*"):
            if not path.is_file():
                continue
            try:
                mode = path.stat().st_mode
            except OSError:  # 权限不足等：当作不可写，宁可误报
                found.append(str(path))
                continue
            if not mode & stat.S_IWRITE:
                found.append(str(path).replace("\\", "/"))
    return found


def summary(folders: tuple[str, ...] = WATCHED) -> str:
    """一行式结论，供入口打印。

    只报「有没有」和「前几个文件名」，不报总数——
    总数会让人以为要一个个处理，实际一条 `attrib -R` 就全清了。
    """
    bad = read_only_files(folders)
    if not bad:
        return "[preflight] 仓库可写 ✓"
    sample = "、".join(bad[:3])
    return (
        f"[preflight] ⚠ 发现 {len(bad)} 个只读文件（如 {sample}）：\n"
        "            写入会静默失败，请先执行  attrib -R /S  ，再重跑。"
    )


def require_writable(folders: tuple[str, ...] = WATCHED) -> None:
    """给命令行入口用：只打印，不抛异常——只读不该阻止读操作。"""
    print(summary(folders))
