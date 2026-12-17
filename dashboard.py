"""
M2 可视化面板：读取 activity.db，提供本地网页仪表盘。

启动：  python dashboard.py
然后浏览器打开： http://127.0.0.1:7601

只监听本地回环地址，数据不出本机；前端不依赖任何联网资源。
"""

import performance
import sqlite3
import os
import json
import webbrowser
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs, quote
from collections import defaultdict
from activity_data import day_label, offset, day_bounds_ms, read_activity
from runtime import health_snapshot

import categories
import goals as goals_mod
import exclude as exclude_mod
import settings as settings_mod

import paths

HOST = "127.0.0.1"
PORT = 7601
DB_PATH = os.path.join(paths.data_dir(), "activity.db")
WEB_DIR = os.path.join(paths.resource_dir(), "web")
TRACKER_STATUS = None


def sedentary_stats(date_str: str):
    """某天的久坐统计。历史（最长/休息/提醒）来自 sedentary_history.json；
    仅"今天"额外附带实时"当前已连坐"sit_s，并按快照更新时间标记 stale（托盘未运行）。"""
    import time as _time
    hist = {}
    try:
        with open(os.path.join(paths.data_dir(), "sedentary_history.json"), "r", encoding="utf-8") as f:
            hist = json.load(f)
    except Exception:
        pass
    entry = hist.get(date_str)
    today = day_label()
    is_today = (date_str == today)

    if entry is None and not is_today:
        return None

    res = {"date": date_str, "is_today": is_today,
           "longest_s": (entry or {}).get("longest_s", 0),
           "breaks": (entry or {}).get("breaks", 0),
           "alerts": (entry or {}).get("alerts", 0)}
    if is_today:
        try:
            with open(os.path.join(paths.data_dir(), "sedentary_stats.json"), "r", encoding="utf-8") as f:
                live = json.load(f)
        except Exception:
            live = None
        if live and live.get("date") == today:
            res["sit_s"] = live.get("sit_s", 0)
            res["stale"] = not 0 <= _time.time() - live.get("updated", 0) <= 60
            if not res["stale"]:
                for key in ("longest_s", "breaks", "alerts"):
                    res[key] = live.get(key, res[key])
        else:
            res["sit_s"] = 0
            res["stale"] = True
    return res


def _category(row, index):
    if "category" in row:
        return row["category"],row["known"],row["domain"] or row["app"]
    key = row["domain"] or (row["app"] if row["app"] not in categories.BROWSER_EXES else "")
    cat, matched = categories.categorize(key, index)
    return cat, matched, key


def _rows_for_date(date_str, all_data=False):
    bounds = (None, None) if all_data else day_bounds_ms(date_str)
    return read_activity(DB_PATH, *bounds)


def query_summary(date_str: str, compact=False) -> dict:
    daily = performance.daily(DB_PATH,[date_str])[date_str]
    cfg = categories.load_config()
    idx = categories.build_index(cfg)
    apps,domains,pages,cats,unknown = (dict((k,v/1000) for k,v in counter.items())
                                      for counter in (daily.apps,daily.domains,daily.pages,daily.cats,daily.unknown))
    hours = [ms/1000 for ms in daily.hours]
    total = daily.total/1000
    def ranking(values, denominator):
        return [{"name": name, "seconds": sec, "pct": sec / denominator * 100 if denominator else 0}
                for name, sec in sorted(values.items(), key=lambda x: -x[1])]
    by_app = ranking(apps, total)
    for item in by_app:
        item["category"] = None if item["name"] in categories.BROWSER_EXES else categories.categorize(item["name"], idx)[0]
    by_domain = ranking(domains, sum(domains.values()))
    for item in by_domain:
        item["category"] = categories.categorize(item["name"], idx)[0]
    if compact:
        return dict(date=date_str,total=total,by_app=by_app,by_domain=by_domain,
                    by_category=ranking(cats,total),uncategorized=ranking(unknown,total)[:8],
                    sedentary=sedentary_stats(date_str),page_count=len(pages),hours=hours,
                    has_db=os.path.exists(DB_PATH),
                    tracker=health_snapshot(TRACKER_STATUS) if TRACKER_STATUS is not None else None)
    by_page = [{"app": app, "domain": dom, "title": title, "seconds": sec}
               for (app, dom, title), sec in sorted(pages.items(), key=lambda x: -x[1])[:25]]
    return {"date": date_str, "total": total, "by_app": by_app, "by_domain": by_domain,
            "by_category": ranking(cats, total), "uncategorized": ranking(unknown, total)[:8],
            "category_names": categories.category_names(cfg), "category_colors": categories.load_colors(),
            "goals": goals_mod.load_goals(), "exclude": exclude_mod.load_exclude(),
            "settings": settings_mod.load_settings(), "sedentary": sedentary_stats(date_str),
            "by_page": by_page, "page_count": len(pages),
            "hours": hours, "has_db": os.path.exists(DB_PATH),
            "tracker": health_snapshot(TRACKER_STATUS) if TRACKER_STATUS is not None else None}


def _fmt_hms(sec: float) -> str:
    s = int(round(sec)); h, r = divmod(s, 3600); m, s = divmod(r, 60)
    if h: return f"{h}时{m:02d}分{s:02d}秒"
    if m: return f"{m}分{s:02d}秒"
    return f"{s}秒"


def _raw_rows(date_str: str, all_data: bool, rows=None):
    rows = _rows_for_date(date_str, all_data) if rows is None else rows
    idx = categories.build_index(categories.load_config())
    return [{"开始": datetime.fromtimestamp(r["start"] / 1000).strftime("%Y-%m-%d %H:%M:%S"),
             "结束": datetime.fromtimestamp(r["end"] / 1000).strftime("%Y-%m-%d %H:%M:%S"),
             "有效秒": r["active_ms"] / 1000, "有效时长": _fmt_hms(r["active_ms"] / 1000),
             "应用": r["app"], "分类": _category(r, idx)[0], "域名": r["domain"],
             "标题": r["title"], "网址": r["url"]} for r in rows]


def _agg_rows(date_str: str, all_data: bool, rows=None):
    rows = _rows_for_date(date_str, all_data) if rows is None else rows
    grouped = defaultdict(int)
    for r in rows:
        grouped[(r["app"], r["domain"], r["title"],r["category"])] += r["active_ms"]
    idx = categories.build_index(categories.load_config())
    return [{"有效时长": _fmt_hms(ms / 1000), "有效秒": ms / 1000,
             "应用": app, "分类": cat,
             "域名": dom, "标题": title}
            for (app, dom, title, cat), ms in sorted(grouped.items(), key=lambda x: -x[1])]


def boundary_note():
    n=offset()
    return f"{n//60:02}:{n%60:02} 本地时间 {__import__('time').tzname[0]}"

def export_csv(date_str: str, all_data: bool) -> bytes:
    import csv
    import io
    buf = io.StringIO()
    rows = _rows_for_date(date_str, all_data)

    buf.write("# 表1 · 按时长统计（按有效时长汇总，降序）\r\n")
    w1 = csv.DictWriter(buf, fieldnames=["有效时长", "有效秒", "应用", "分类", "域名", "标题"])
    w1.writeheader()
    w1.writerows(_agg_rows(date_str, all_data, rows))

    buf.write("\r\n# 表2 · 按时间明细（逐段，按开始时间）\r\n")
    w2 = csv.DictWriter(buf, fieldnames=["开始", "结束", "有效秒", "有效时长", "应用", "分类", "域名", "标题", "网址"])
    w2.writeheader()
    w2.writerows(_raw_rows(date_str, all_data, rows))
    buf.write("\r\n# 统计日起点 "+boundary_note()+"\r\n")

    return ("﻿" + buf.getvalue()).encode("utf-8")  # BOM 让 Excel 正确识别中文


def auto_export_dir() -> str:
    """自动导出的目标文件夹（设置里指定，否则程序旁 exports/）。"""
    d = settings_mod.get("auto_export_dir", "") or os.path.join(os.path.dirname(paths.data_dir()), "exports")
    os.makedirs(d, exist_ok=True)
    return d


def auto_export_to_file(date_str: str) -> str:
    """把某天数据导成 CSV 写入文件，返回文件路径。"""
    data = export_csv(date_str, False)
    path = os.path.join(auto_export_dir(), f"timetrace_{date_str}.csv")
    with open(path, "wb") as f:
        f.write(data)
    return path


def export_json(date_str: str, all_data: bool) -> bytes:
    rows = _rows_for_date(date_str, all_data)
    return json.dumps({"统计日":boundary_note(),"按时长统计": _agg_rows(date_str, all_data, rows),
                       "按时间明细": _raw_rows(date_str, all_data, rows)},
                      ensure_ascii=False, indent=2).encode("utf-8")


def domain_pages(date_str: str, domain: str):
    totals = defaultdict(float)
    for r in _rows_for_date(date_str):
        if r["domain"].lower().rstrip(".") == domain:
            totals[r["title"]] += r["active_ms"] / 1000
    return [{"title": title, "seconds": sec}
            for title, sec in sorted(totals.items(), key=lambda x: -x[1])]


def query_trends(days: int = 14) -> dict:
    today = datetime.fromisoformat(day_label())
    start = today - timedelta(days=days - 1)
    end = today + timedelta(days=1)
    labels=[(start+timedelta(days=i)).strftime("%Y-%m-%d") for i in range(days)]
    cfg = categories.load_config()
    if not labels:
        return {"days": [], "categories": categories.category_names(cfg)}
    byday=performance.trend_totals(DB_PATH,labels)
    out = []
    for i in range(days):
        ds = (start + timedelta(days=i)).strftime("%Y-%m-%d")
        cats = {k:v/1000 for k,v in byday[ds].items()}
        out.append({"date": ds, "total": sum(byday[ds].values())/1000, "cats": cats})
    return {"days": out, "categories": categories.category_names(cfg)}


def list_days():
    return performance.dates(DB_PATH)


def widget_summary(date_str):
    day=performance.daily(DB_PATH,[date_str])[date_str]
    browsers=categories.BROWSER_EXES | {'vivaldi.exe','360chrome.exe','360se.exe','qqbrowser.exe'}
    apps={k:v for k,v in day.apps.items() if k.lower() not in browsers} or day.apps
    def top(counter):
        if not counter:
            return []
        name=max(counter,key=counter.get)
        return [dict(name=name,seconds=counter[name]/1000,
                     pct=100*counter[name]/day.total if day.total else 0)]
    cats=top(day.cats)
    colors=categories.load_colors() if cats else {}
    state=health_snapshot(TRACKER_STATUS) if TRACKER_STATUS is not None else None
    sit=sedentary_stats(date_str)
    return dict(total=day.total/1000,hours=[n/1000 for n in day.hours],page_count=len(day.pages),
                by_app=top(apps),by_domain=top(day.domains),by_category=cats,
                category_colors={c['name']:colors.get(c['name']) for c in cats},
                sedentary={k:sit.get(k) for k in ('stale','sit_s')} if sit else None,
                tracker={k:state.get(k) for k in ('health','paused','excluded','active')} if state else None)


def trend_version():
    if not os.path.exists(DB_PATH):
        return 'empty'
    import ledger
    import write_buffer
    with performance.snapshot(DB_PATH) as db:
        key,tail=performance.token(db,DB_PATH)
        if key is None:
            key=os.stat(DB_PATH).st_mtime_ns
        latest=db.execute("SELECT id,end_ts,active_ms FROM activity ORDER BY id DESC LIMIT 1").fetchone()
        return ledger.digest([key,latest,write_buffer.position(db),day_label(),offset()])


def query_records(date_str, mode="dur", query="", page=1, page_size=50):
    rows = _rows_for_date(date_str)
    needle = query.strip().casefold()
    if needle:
        rows = [r for r in rows if any(needle in r[k].casefold() for k in ("app", "domain", "title"))]
    if mode == "time":
        result = [{**r, "seconds": r["active_ms"] / 1000} for r in sorted(rows, key=lambda r: r["start"], reverse=True)]
    else:
        grouped = defaultdict(int)
        breakdown = defaultdict(lambda: defaultdict(int))
        for r in rows:
            key = (r["app"], r["domain"], r["title"])
            grouped[key] += r["active_ms"]
            breakdown[key][(r["category"], r["known"])] += r["active_ms"]
        result = []
        for key, ms in sorted(grouped.items(), key=lambda x: (-x[1], x[0])):
            app, dom, title = key
            parts = sorted(breakdown[key].items(), key=lambda item: -item[1])
            result.append(dict(app=app, domain=dom, title=title, seconds=ms / 1000,
                               categories=[dict(category=cat, known=known, active_ms=n)
                                           for (cat, known), n in parts]))
    total = len(result)
    pages = max(1, (total + page_size - 1) // page_size)
    page = max(1, min(page, pages))
    return {"rows": result[(page-1)*page_size:page*page_size], "page": page,
            "pages": pages, "page_size": page_size, "total": total}


class _Handler(BaseHTTPRequestHandler):
    def _send(self, code, content, ctype="text/html; charset=utf-8"):
        body = content if isinstance(content, bytes) else content.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        if self.path == "/locale.js":
            self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/categorize":
            length = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(length) if length else b""
            ok = False
            try:
                data = json.loads(raw.decode("utf-8"))
                domain = (data.get("domain") or "").strip()
                category = (data.get("category") or "").strip()
                if domain and category:
                    categories.assign(domain, category)
                    ok = True
            except Exception:
                pass
            self._send(200, json.dumps({"ok": ok}), "application/json; charset=utf-8")
            return
        if parsed.path == "/api/setgoal":
            length = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(length) if length else b""
            ok = False
            try:
                data = json.loads(raw.decode("utf-8"))
                cat = (data.get("category") or "").strip()
                if cat:
                    goals_mod.set_goal(cat, data.get("minutes", 0))
                    ok = True
            except Exception:
                pass
            self._send(200, json.dumps({"ok": ok}), "application/json; charset=utf-8")
            return
        if parsed.path == "/api/exclude":
            length = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(length) if length else b""
            ok = False
            try:
                data = json.loads(raw.decode("utf-8"))
                action = data.get("action")       # add / remove
                kind = data.get("kind")            # apps / domains
                value = data.get("value", "")
                if action == "add":
                    exclude_mod.add(kind, value); ok = True
                elif action == "remove":
                    exclude_mod.remove(kind, value); ok = True
                if ok:
                    import browser_server
                    with browser_server._lock:
                        browser_server._states.clear()
                    if TRACKER_STATUS is not None:
                        TRACKER_STATUS.update(app="",title="")
            except Exception:
                pass
            self._send(200, json.dumps({"ok": ok}), "application/json; charset=utf-8")
            return
        if parsed.path == "/api/exportnow":
            try:
                path = auto_export_to_file(day_label())
                self._send(200, json.dumps({"ok": True, "path": path}, ensure_ascii=False),
                           "application/json; charset=utf-8")
            except Exception as e:
                self._send(200, json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False),
                           "application/json; charset=utf-8")
            return
        if parsed.path == "/api/category":
            length = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(length) if length else b""
            ok = False
            try:
                data = json.loads(raw.decode("utf-8"))
                action, name = data.get("action"), data.get("name")
                if action == "add":
                    ok = categories.add_category(name)
                elif action == "remove":
                    ok = categories.remove_category(name)
            except Exception:
                pass
            self._send(200, json.dumps({"ok": ok}), "application/json; charset=utf-8")
            return
        if parsed.path == "/api/setcolor":
            length = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(length) if length else b""
            ok = False
            try:
                data = json.loads(raw.decode("utf-8"))
                ok = categories.set_color(data.get("category"), data.get("color"))
            except Exception:
                pass
            self._send(200, json.dumps({"ok": ok}), "application/json; charset=utf-8")
            return
        if parsed.path == "/api/setsettings":
            length = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(length) if length else b""
            ok = False
            try:
                data = json.loads(raw.decode("utf-8"))
                ok = settings_mod.set_value(data.get("key"), data.get("value"))
            except Exception:
                pass
            self._send(200, json.dumps({"ok": ok}), "application/json; charset=utf-8")
            return
        self._send(404, "not found")

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/locale.js":
            import localization
            en = localization.english()
            header = "window.ttLanguage=" + json.dumps("en" if en else "zh-CN") + ";"
            if en:
                header += "window.ttEnglish=" + json.dumps(localization.catalog(), ensure_ascii=False) + ";"
            with open(os.path.join(WEB_DIR,"locale.js"),"rb") as f:
                self._send(200,header.encode("utf8")+f.read(),"text/javascript; charset=utf-8")
            return
        static_files = {"/goal.html": ("goal.html","text/html; charset=utf-8"),"/break.html": ("break.html","text/html; charset=utf-8"),"/stretch.png": ("stretch.png","image/png"),"/reports.js": ("reports.js","text/javascript; charset=utf-8"),"/card-editor.js": ("card-editor.js","text/javascript; charset=utf-8"),"/pomodoro.html": ("pomodoro.html","text/html; charset=utf-8"),"/overview.js": ("overview.js","text/javascript; charset=utf-8"),"/ai.js": ("ai.js","text/javascript; charset=utf-8"),"/cards.js": ("cards.js","text/javascript; charset=utf-8"),"/work.js": ("work.js","text/javascript; charset=utf-8"),"/review.js": ("review.js","text/javascript; charset=utf-8"),"/timeline.js": ("timeline.js","text/javascript; charset=utf-8"),"/stage.js": ("stage.js","text/javascript; charset=utf-8"),"/app.css": ("app.css", "text/css; charset=utf-8"),
                        "/desktop.js": ("desktop.js", "text/javascript; charset=utf-8"),
                        "/widget.css": ("widget.css", "text/css; charset=utf-8"),
                        "/widget.js": ("widget.js", "text/javascript; charset=utf-8")}
        if path in static_files:
            name, content_type = static_files[path]
            with open(os.path.join(WEB_DIR, name), "rb") as f:
                self._send(200, f.read(), content_type)
            return
        if path == "/icon.ico":
            with open(os.path.join(paths.resource_dir(), "icon.ico"), "rb") as f:
                self._send(200, f.read(), "image/x-icon")
            return
        if path == "/api/version":
            try:
                self._send(200,json.dumps({"version":trend_version()}),"application/json")
            except (OSError,sqlite3.Error,ValueError):
                self._send(503,'{"error":"Unavailable"}',"application/json")
            return
        if path == "/api/window":
            params = {k:v[0] for k,v in parse_qs(parsed.query).items()
                      if k in ('date','start','end','pixels','offset','limit')}
            try:
                result=performance.window(DB_PATH,**params)
                self._send(200,json.dumps(result,ensure_ascii=False),"application/json; charset=utf-8")
            except (ValueError,TypeError,OverflowError):
                self._send(400,'{"error":"Invalid window"}',"application/json")
            return
        if path == "/api/records":
            q = parse_qs(parsed.query)
            try:
                data = query_records(q.get("date", [day_label()])[0],
                                     q.get("mode", ["dur"])[0], q.get("q", [""])[0],
                                     int(q.get("page", ["1"])[0]))
                self._send(200, json.dumps(data, ensure_ascii=False), "application/json; charset=utf-8")
            except (ValueError, TypeError):
                self._send(400, '{"error":"Invalid date or page"}', "application/json")
            return

        if path in ("/", "/index.html"):
            try:
                with open(os.path.join(WEB_DIR, "index.html"), "rb") as f:
                    self._send(200, f.read())
            except FileNotFoundError:
                self._send(404, "index.html 缺失")
            return

        if path == "/widget.html":
            try:
                with open(os.path.join(WEB_DIR, "widget.html"), "rb") as f:
                    self._send(200, f.read())
            except FileNotFoundError:
                self._send(404, "widget.html 缺失")
            return

        if path in ("/api/summary","/api/widget","/api/today"):
            q = parse_qs(parsed.query)
            date_str = q.get("date", [day_label()])[0]
            try:
                data = widget_summary(day_label() if "live" in q else date_str) if path=="/api/widget" else query_summary(date_str,compact=path=="/api/today")
            except Exception as e:
                data = {"error":"读取失败"}
                self._send(500, json.dumps(data, ensure_ascii=False), "application/json; charset=utf-8")
                return
            self._send(200, json.dumps(data, ensure_ascii=False), "application/json; charset=utf-8")
            return

        if path == "/api/export":
            q = parse_qs(parsed.query)
            date_str = q.get("date", [day_label()])[0]
            fmt = q.get("format", ["csv"])[0]
            all_data = q.get("range", ["day"])[0] == "all"
            scope = "全部" if all_data else date_str
            try:
                if fmt == "json":
                    body = export_json(date_str, all_data)
                    ctype = "application/json; charset=utf-8"
                    fname = f"timetrace_{scope}.json"
                else:
                    body = export_csv(date_str, all_data)
                    ctype = "text/csv; charset=utf-8"
                    fname = f"timetrace_{scope}.csv"
            except Exception as e:
                self._send(500, str(e))
                return
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Disposition",
                             f"attachment; filename=timetrace_{'all' if all_data else date_str}.{('json' if fmt == 'json' else 'csv')}; "
                             f"filename*=UTF-8''{quote(fname)}")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if path == "/api/pages":
            q = parse_qs(parsed.query)
            date_str = q.get("date", [day_label()])[0]
            domain = q.get("domain", [""])[0]
            self._send(200, json.dumps(domain_pages(date_str, domain), ensure_ascii=False),
                       "application/json; charset=utf-8")
            return

        if path == "/api/trends":
            q = parse_qs(parsed.query)
            try:
                days = max(2, min(60, int(q.get("days", ["14"])[0])))
            except ValueError:
                days = 14
            self._send(200, json.dumps(query_trends(days), ensure_ascii=False),
                       "application/json; charset=utf-8")
            return

        if path == "/api/days":
            self._send(200, json.dumps(list_days()), "application/json; charset=utf-8")
            return

        self._send(404, "not found")

    def log_message(self, *args):
        pass


_server = None


def start():
    """后台启动面板服务（幂等，不阻塞、不自动开浏览器）。供托盘程序调用。"""
    global _server
    if _server is not None:
        return _server
    import threading
    try:
        _server = ThreadingHTTPServer((HOST, PORT), _Handler)
    except OSError as exc:
        if exc.errno not in (13, 98, 10013, 10048) and getattr(exc, "winerror", None) not in (10013, 10048):
            raise
        _server = ThreadingHTTPServer((HOST, 0), _Handler)
    threading.Thread(target=_server.serve_forever, daemon=True).start()
    return _server


def url() -> str:
    port = _server.server_port if _server is not None else PORT
    return f"http://{HOST}:{port}"


def main():
    server = ThreadingHTTPServer((HOST, PORT), _Handler)
    url = f"http://{HOST}:{PORT}"
    print(f"TimeTrace 面板已启动：{url}")
    print("数据库：%s" % DB_PATH)
    print("按 Ctrl+C 退出。")
    try:
        webbrowser.open(url)
    except Exception:
        pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已退出。")


if __name__ == "__main__":
    main()
