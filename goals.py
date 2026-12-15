"""
每日目标（上限）配置：给某个分类设定每天的有效时长上限（分钟）。
超过上限时，托盘程序会弹一次通知提醒。

配置存在 data/goals.json，格式为 { 分类名: 上限分钟 }，例如：
    { "娱乐": 120 }   表示"娱乐"类每天最多 2 小时，超了就提醒。
直接编辑这个文件增删/改数值，面板刷新、托盘下一轮检查即生效。
上限设为 0 或删除该项 = 不限制。
"""

import os
import json

import paths

DATA_DIR = paths.data_dir()
GOALS_PATH = os.path.join(DATA_DIR, "goals.json")

DEFAULTS = {"娱乐": 120}  # 默认：娱乐每天 ≤ 120 分钟（2 小时）


def load_goals() -> dict:
    os.makedirs(DATA_DIR, exist_ok=True)
    if not os.path.exists(GOALS_PATH):
        with open(GOALS_PATH, "w", encoding="utf-8") as f:
            json.dump(DEFAULTS, f, ensure_ascii=False, indent=2)
        return dict(DEFAULTS)
    try:
        with open(GOALS_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        return {k: float(v) for k, v in data.items() if float(v) > 0}
    except Exception:
        return {}


def save_goals(goals: dict):
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(GOALS_PATH, "w", encoding="utf-8") as f:
        json.dump(goals, f, ensure_ascii=False, indent=2)


def set_goal(category: str, minutes):
    """设置某分类的每日上限（分钟）。minutes<=0 或空 = 删除该目标。"""
    if not category:
        return
    g = load_goals()
    try:
        m = float(minutes)
    except (TypeError, ValueError):
        m = 0
    if m > 0:
        g[category] = m
    else:
        g.pop(category, None)
    save_goals(g)
