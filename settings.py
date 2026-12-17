"""
全局设置：挂机阈值、是否用声音判活跃等。存 data/settings.json。
带 mtime 热加载——面板改了设置，tracker 无需重启即生效。
"""

import os
import json

import paths

DATA_DIR = paths.data_dir()
SETTINGS_PATH = os.path.join(DATA_DIR, "settings.json")

DEFAULTS = {
    "language": "zh-CN",
    "day_start": 0,
    "auto_review": False,
    "home_layout": {}, "aliases": {}, "system_theme": False,
    "idle_threshold": 60,        # 秒：多久无操作/无声音判为挂机
    "audio_active": True,        # 是否把"有声音"也算作活跃（看视频不被误判）
    "auto_export_enabled": False,  # 是否每天定时自动导出 CSV
    "auto_export_time": "23:55",   # 每天导出时刻 HH:MM
    "auto_export_dir": "",         # 导出目录（留空 = 程序旁 exports 文件夹）
    "goal_skin": "ring",
    "sedentary_skin": "pill",
    "sedentary_enabled": True,     # 久坐提醒开关
    "sedentary_minutes": 60,       # 分钟：连续使用满这么久开始提醒
    "sedentary_break_minutes": 5,  # 分钟：离开连续超过这么久才算休息，久坐计时清零
    "sedentary_nag_minutes": 10,   # 分钟：提醒后仍不休息，每隔这么久再催一次
    "widget_visible": True,        # 是否显示桌面时间卡片
    "widget_positions": {},
    "pomodoro_position": "",
    "pomodoro_theme": "black",
    "pomodoro_locked": False,
    "pomodoro_card": False,
    "widget_position": "",        # 桌面卡片位置，格式 x,y；空值使用右下角默认位置
    "widget_on_top": False,        # 桌面卡片是否始终显示在其他窗口上方
    "widget_click_through": False,  # 鼠标穿透卡片；只能从托盘菜单关闭
    "widget_theme": "follow",     # 桌面卡片主题；follow 表示跟随软件日间/夜间模式
}

# 各项的校验规则
def _coerce(key, value):
    if key == "pomodoro_theme":
        return value if value in ("black","white","blue") else None
    if key in ("pomodoro_locked","pomodoro_card"):
        return value if isinstance(value,bool) else None
    if key == "language":
        return value if value in ("zh-CN","en") else None
    if key=="day_start":
        return value if type(value)==int and 0<=value<1440 else None
    if key in ("home_layout","aliases","widget_positions") and isinstance(value,dict):
        return value
    if key in ("auto_review","system_theme"):
        return bool(value)
    if key == "goal_skin":
        return value if value in ("ring","pill","toast") else None
    if key == "sedentary_skin":
        return value if value in ("pill","toast","center") else None
    if key == "idle_threshold":
        try:
            v = int(float(value))
        except (TypeError, ValueError):
            return None
        return max(10, min(3600, v))
    if key in ("audio_active", "auto_export_enabled", "sedentary_enabled", "widget_visible", "widget_on_top", "widget_click_through"):
        if isinstance(value, str):
            return value.lower() in ("1", "true", "yes", "on")
        return bool(value)
    if key in ("sedentary_minutes", "sedentary_break_minutes", "sedentary_nag_minutes"):
        try:
            v = int(float(value))
        except (TypeError, ValueError):
            return None
        return max(5, min(480, v)) if key == "sedentary_minutes" else max(1, min(120, v))
    if key == "auto_export_time":
        import re
        v = str(value).strip()
        m = re.match(r"^(\d{1,2}):(\d{2})$", v)
        if m and 0 <= int(m.group(1)) <= 23 and 0 <= int(m.group(2)) <= 59:
            return "%02d:%02d" % (int(m.group(1)), int(m.group(2)))
        return None
    if key == "auto_export_dir":
        return "" if value is None else str(value).strip()
    if key in ("widget_position","pomodoro_position"):
        import re
        value = "" if value is None else str(value).strip()
        if not value:
            return ""
        match = re.match(r"^(-?\d+),(-?\d+)$", value)
        if match and all(-20000 <= int(v) <= 20000 for v in match.groups()):
            return f"{int(match.group(1))},{int(match.group(2))}"
        return None
    if key == "widget_theme":
        value = str(value).strip().lower()
        allowed = {"follow", "classic-dark", "cloud-white", "clear-acrylic",
                   "smoked-glass", "ice-glass", "mica-soft", "fully-transparent"}
        return value if value in allowed else None
    return None


def load_settings() -> dict:
    os.makedirs(DATA_DIR, exist_ok=True)
    if not os.path.exists(SETTINGS_PATH):
        with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
            json.dump(DEFAULTS, f, ensure_ascii=False, indent=2)
        return dict(DEFAULTS)
    try:
        with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return dict(DEFAULTS)
    merged = dict(DEFAULTS)
    merged.update({k: data[k] for k in DEFAULTS if k in data})
    return merged


def save_settings(data: dict):
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def set_value(key: str, value) -> bool:
    global _cache
    if key not in DEFAULTS:
        return False
    coerced = _coerce(key, value)
    if coerced is None:
        return False
    data = load_settings()
    data[key] = coerced
    save_settings(data)
    _cache = None   # 保存后作废缓存，避免同进程内连续读写拿到旧值
    return True


# ---- 带 mtime 缓存的快速读取（供 tracker 每秒采样用）----
_cache = None
_mtime = -1


def get(key, default=None):
    global _cache, _mtime
    try:
        m = os.path.getmtime(SETTINGS_PATH)
    except OSError:
        m = -1
    if _cache is None or m != _mtime:
        _cache = load_settings()
        _mtime = m if m != -1 else os.path.getmtime(SETTINGS_PATH)
    return _cache.get(key, default if default is not None else DEFAULTS.get(key))
