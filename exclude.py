"""
隐私排除名单：名单内的应用 / 网站完全不记录。

配置存在 data/exclude.json：
    { "apps": ["KeePass.exe", ...], "domains": ["bank.com", ...] }
tracker 每次采样会检查；命中则该段不写入数据库（等于"隐身")。
带 mtime 热加载：面板里改了名单，tracker 无需重启即生效。
"""

import os
import json

import paths
from domain_rules import matching_rule

DATA_DIR = paths.data_dir()
EXCLUDE_PATH = os.path.join(DATA_DIR, "exclude.json")

_cache = None
_mtime = -1


def load_exclude() -> dict:
    os.makedirs(DATA_DIR, exist_ok=True)
    if not os.path.exists(EXCLUDE_PATH):
        data = {"apps": [], "domains": []}
        with open(EXCLUDE_PATH, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        return data
    try:
        with open(EXCLUDE_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        return {"apps": list(data.get("apps", [])), "domains": list(data.get("domains", []))}
    except Exception:
        return {"apps": [], "domains": []}


def save_exclude(data: dict):
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(EXCLUDE_PATH, "w", encoding="utf-8") as f:
        json.dump({"apps": list(data.get("apps", [])),
                   "domains": list(data.get("domains", []))}, f, ensure_ascii=False, indent=2)


def add(kind: str, value: str):
    value = (value or "").strip()
    if not value or kind not in ("apps", "domains"):
        return
    data = load_exclude()
    if value.lower() not in [x.lower() for x in data[kind]]:
        data[kind].append(value)
        save_exclude(data)


def remove(kind: str, value: str):
    if kind not in ("apps", "domains"):
        return
    data = load_exclude()
    data[kind] = [x for x in data[kind] if x.lower() != (value or "").lower()]
    save_exclude(data)


def _get_sets() -> dict:
    """带 mtime 缓存的小写集合，避免每次采样都读文件。"""
    global _cache, _mtime
    try:
        m = os.path.getmtime(EXCLUDE_PATH)
    except OSError:
        m = -1
    if _cache is None or m != _mtime:
        data = load_exclude()
        _cache = {"apps": {a.lower() for a in data["apps"]},
                  "domains": {d.lower() for d in data["domains"]}}
        _mtime = m if m != -1 else os.path.getmtime(EXCLUDE_PATH)
    return _cache


def is_excluded(app: str, domain: str) -> bool:
    ex = _get_sets()
    if app and app.lower() in ex["apps"]:
        return True
    return bool(domain and matching_rule(domain, ex["domains"]) is not None)
