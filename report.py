"""
查看 tracker 记录的数据（命令行版报表，用于验证数据是否正确入库）。

用法：
  python report.py            # 今天：按应用汇总有效时长
  python report.py --web      # 今天：按网站域名汇总（需装浏览器扩展）
  python report.py --detail   # 今天：按"应用 + 标题"明细汇总（看每个网页/窗口）
  python report.py --raw      # 最近 30 条原始记录段
"""

import sqlite3
import os
import sys
from datetime import datetime
from collections import defaultdict
from activity_data import read_activity, day_bounds_ms

from util import fmt_hms

import paths
DB_PATH = os.path.join(paths.data_dir(), "activity.db")


def today_start_ms() -> int:
    return int(datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp() * 1000)


def fmt(seconds: float) -> str:
    return fmt_hms(seconds)


def _today(conn):
    return read_activity(DB_PATH, *day_bounds_ms(__import__("activity_data").day_label()), connection=conn)


def by_app(conn):
    grouped = defaultdict(float)
    for r in _today(conn):
        grouped[r["app"]] += r["active_ms"] / 1000
    total = sum(grouped.values())
    print(f"\n===== 今日有效时间 · 按应用 =====   总计 {fmt(total)}\n")
    for app, seconds in sorted(grouped.items(), key=lambda x: -x[1]):
        if not app:
            continue
        pct = seconds / total * 100 if total else 0
        print(f"  {app:<20} {fmt(seconds):>12}  {pct:5.1f}%  " + "█" * int(pct / 2))


def by_detail(conn):
    grouped = defaultdict(float)
    for r in _today(conn):
        grouped[(r["app"], r["title"])] += r["active_ms"] / 1000
    print("\n===== 今日有效时间 · 按应用+标题（前 40）=====\n")
    for (app, title), seconds in sorted(grouped.items(), key=lambda x: -x[1])[:40]:
        print(f"  {fmt(seconds):>12}  {app:<14} {title[:48]}")


def by_domain(conn):
    grouped = defaultdict(float)
    for r in _today(conn):
        if r["domain"]:
            grouped[r["domain"]] += r["active_ms"] / 1000
    total = sum(grouped.values())
    print(f"\n===== 今日有效时间 · 按网站域名 =====   总计 {fmt(total)}\n")
    for domain, seconds in sorted(grouped.items(), key=lambda x: -x[1]):
        pct = seconds / total * 100 if total else 0
        print(f"  {domain:<28} {fmt(seconds):>12}  {pct:5.1f}%  " + "█" * int(pct / 2))
    if not grouped:
        print("还没有网页数据，请检查浏览器扩展是否连接。")


def raw(conn):
    import ledger
    from collections import deque
    rows = reversed(deque(((r['id'],r['start'],r['end'],r['active_ms'],r['app'],r['title'])
                           for r in ledger.sources(conn,raw=True)),maxlen=30))
    print("\n===== 最近 30 条原始记录段 =====\n")
    for rid, s, e, a, app, title in rows:
        span = (e - s) / 1000.0
        act = a / 1000.0
        st = datetime.fromtimestamp(s / 1000).strftime("%H:%M:%S")
        t = (title[:36] + "…") if title and len(title) > 36 else (title or "")
        print(f"  #{rid:<4} {st} 跨度{span:6.0f}s 有效{act:6.0f}s  {app:<14} {t}")
    print()


def main():
    if not os.path.exists(DB_PATH):
        print("还没有数据库，先运行 python tracker.py 跑一会儿。")
        return
    conn = sqlite3.connect(DB_PATH)
    arg = sys.argv[1] if len(sys.argv) > 1 else ""
    if arg == "--detail":
        by_detail(conn)
    elif arg == "--web":
        by_domain(conn)
    elif arg == "--raw":
        raw(conn)
    else:
        by_app(conn)
    conn.close()


if __name__ == "__main__":
    main()
