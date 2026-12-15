"""通用工具：时间格式化（按时分秒，而非十进制分钟）+ 终端显示宽度处理。"""


def _is_wide(ch: str) -> bool:
    """该字符在终端是否占 2 列（中文/全角等）。"""
    o = ord(ch)
    return (
        0x1100 <= o <= 0x115F or 0x2E80 <= o <= 0xA4CF or 0xAC00 <= o <= 0xD7A3
        or 0xF900 <= o <= 0xFAFF or 0xFE30 <= o <= 0xFE4F or 0xFF00 <= o <= 0xFF60
        or 0xFFE0 <= o <= 0xFFE6 or 0x20000 <= o <= 0x3FFFD
    )


def display_width(s: str) -> int:
    """字符串在终端的显示列数（中文/全角算 2）。"""
    return sum(2 if _is_wide(ch) else 1 for ch in s)


def truncate_by_width(s: str, max_w: int) -> str:
    """按显示宽度截断，超出用 … 替代。"""
    w = 0
    out = []
    for ch in s:
        cw = 2 if _is_wide(ch) else 1
        if w + cw > max_w - 1:
            out.append("…")
            break
        out.append(ch)
        w += cw
    return "".join(out)


def fmt_clock(seconds: float) -> str:
    """紧凑钟表格式：MM:SS，超过一小时为 H:MM:SS。用于实时刷新行。"""
    s = int(round(seconds))
    h, rem = divmod(s, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def fmt_hms(seconds: float) -> str:
    """中文时分秒：如 1时05分03秒 / 23分08秒 / 45秒。用于报表。"""
    s = int(round(seconds))
    h, rem = divmod(s, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}时{m:02d}分{s:02d}秒"
    if m:
        return f"{m}分{s:02d}秒"
    return f"{s}秒"
