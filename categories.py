"""
网站分类：把域名归入"工作 / 学习 / 娱乐 / 社交 / 其他"。

规则存在 data/categories.json（首次运行自动生成默认表），格式为
    { "工作": ["github.com", ...], "娱乐": ["bilibili.com", ...], ... }
你可以直接编辑这个文件增删网站，面板刷新即生效。
未命中任何规则的域名归为"其他"，并在面板上提示你去归类。
"""

import os
import re
import json

import paths
from domain_rules import matching_rule

DATA_DIR = paths.data_dir()
CONFIG_PATH = os.path.join(DATA_DIR, "categories.json")
COLORS_PATH = os.path.join(DATA_DIR, "category_colors.json")

DEFAULT_COLORS = {
    "工作": "#002FA7", "学习": "#1D7A3E", "娱乐": "#E8431F",
    "社交": "#6A4DB0", "其他": "#A8A599",
}


def load_colors() -> dict:
    """各分类颜色（默认色 + 用户自定义覆盖）。"""
    merged = dict(DEFAULT_COLORS)
    if os.path.exists(COLORS_PATH):
        try:
            with open(COLORS_PATH, "r", encoding="utf-8") as f:
                merged.update(json.load(f))
        except Exception:
            pass
    return merged


def set_color(category: str, color: str) -> bool:
    if not category or not re.match(r"^#[0-9a-fA-F]{6}$", color or ""):
        return False
    data = {}
    if os.path.exists(COLORS_PATH):
        try:
            with open(COLORS_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            data = {}
    data[category] = color
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(COLORS_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return True

# 固定展示顺序与颜色（前端按名取色）
CATEGORY_ORDER = ["工作", "学习", "娱乐", "社交", "其他"]

# 浏览器进程：其时间归到具体网站统计，不作为"应用"单独归类
BROWSER_EXES = {"msedge.exe", "chrome.exe", "firefox.exe", "brave.exe", "opera.exe"}

DEFAULTS = {
    "工作": [
        "github.com", "gitlab.com", "stackoverflow.com", "stackexchange.com",
        "notion.so", "figma.com", "atlassian.net", "trello.com", "slack.com",
        "vercel.com", "netlify.com", "npmjs.com", "anthropic.com", "claude.ai",
        "openai.com", "chatgpt.com", "aws.amazon.com", "cloud.google.com",
    ],
    "学习": [
        "leetcode.com", "leetcode.cn", "coursera.org", "edx.org", "udemy.com",
        "khanacademy.org", "developer.mozilla.org", "docs.python.org",
        "w3schools.com", "runoob.com", "csdn.net", "juejin.cn",
        "geeksforgeeks.org", "wikipedia.org", "zhihu.com",
    ],
    "娱乐": [
        "bilibili.com", "youtube.com", "youku.com", "iqiyi.com", "v.qq.com",
        "douyu.com", "huya.com", "twitch.tv", "netflix.com", "douyin.com",
        "tiktok.com", "music.163.com", "spotify.com", "pixiv.net",
        "store.steampowered.com",
    ],
    "社交": [
        "weibo.com", "x.com", "twitter.com", "facebook.com", "instagram.com",
        "reddit.com", "t.me", "telegram.org", "discord.com", "qq.com",
        "weixin.qq.com", "linkedin.com",
    ],
    "其他": [
        "127.0.0.1", "localhost", "newtab", "about", "extensions",
    ],
}


def load_config() -> dict:
    """读取分类配置；不存在则用默认表生成一份。"""
    os.makedirs(DATA_DIR, exist_ok=True)
    if not os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(DEFAULTS, f, ensure_ascii=False, indent=2)
        return dict(DEFAULTS)
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return dict(DEFAULTS)


def save_config(cfg: dict):
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def category_names(cfg: dict = None) -> list:
    """可用分类名（固定顺序在前，配置里的自定义类别追加在后）。"""
    cfg = cfg if cfg is not None else load_config()
    names = list(CATEGORY_ORDER)
    for k in cfg.keys():
        if k not in names:
            names.append(k)
    return names


def add_category(name: str) -> bool:
    name = (name or "").strip()
    if not name:
        return False
    cfg = load_config()
    if name not in cfg:
        cfg[name] = []
        save_config(cfg)
    return True


def remove_category(name: str) -> bool:
    """删除自定义分类（内置 5 类不可删）；其下网站/应用归回未分类。"""
    name = (name or "").strip()
    if not name or name in CATEGORY_ORDER:
        return False
    cfg = load_config()
    if name in cfg:
        del cfg[name]
        save_config(cfg)
    return True


def assign(domain: str, category: str):
    """把某域名归到指定分类（先从所有分类移除，再加入目标分类）。"""
    if not domain or not category:
        return
    cfg = load_config()
    dl = domain.lower()
    for cat in list(cfg.keys()):
        cfg[cat] = [d for d in cfg[cat] if d.lower() != dl]
    cfg.setdefault(category, [])
    if dl not in [d.lower() for d in cfg[category]]:
        cfg[category].append(dl)
    save_config(cfg)


def build_index(cfg: dict) -> dict:
    """域名 -> 分类 的反查表。"""
    idx = {}
    for cat, domains in cfg.items():
        for d in domains:
            idx[d.lower()] = cat
    return idx


def categorize(domain: str, index: dict):
    """返回 (分类, 是否命中规则)。未命中归"其他"。"""
    if not domain:
        return ("其他", False)
    dl = domain.lower()
    if dl in index:
        return (index[dl], True)
    # Executables are exact matches; only domains inherit parent rules.
    parent = None if dl.endswith(".exe") else matching_rule(dl, index)
    if parent is not None:
        return (index[parent], True)
    return ("其他", False)
