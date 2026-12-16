"""Local display preferences and Windows application icons for both card hosts."""
import json
import os
import time
import threading
from pathlib import Path
import paths

OPTIONS = {'主题': ('墨黑', '浅色', '深蓝', '全透明'), '透明度': (96, 80, 65, 100),
           '主指标': ('屏幕时间', '学习时间', '工作时间')}
SIZES = {'大号': (394, 508), '中号': (394, 186), '小号': (186, 186)}
_lock = threading.RLock()
_icons = {}


FIELDS=('screen','sitting','chart','apps','focus','rounds','goal','breaks')


def layout_defaults():
    return dict(fields=list(FIELDS[:6]), scale=100, opacity=95, locked=False, theme='浅色')


def validate_layout(value):
    if not isinstance(value,dict):
        raise ValueError('Invalid card layout')
    fields=value.get('fields')
    if not isinstance(fields,list) or not fields or any(k not in FIELDS for k in fields):
        raise ValueError('请选择要显示的内容')
    for k,low,high in [('scale',65,140),('opacity',0,100)]:
        if type(value.get(k))!=int or not low<=value[k]<=high:
            raise ValueError('Invalid card size or opacity')
    if type(value.get('locked'))!=bool or value.get('theme') not in OPTIONS['主题']:
        raise ValueError('Invalid theme or position lock')
    return dict(fields=[k for k in FIELDS if k in fields],scale=value['scale'],
                opacity=value['opacity'],locked=value['locked'],theme=value['theme'])


def preferences(**changes):
    with _lock:
        path = Path(paths.data_dir()) / 'card-display.json'
        try:
            prefs = json.loads(path.read_text('utf-8'))
            if not isinstance(prefs, dict):
                prefs = {}
        except (ValueError, OSError):
            prefs = {}
        for key, values in OPTIONS.items():
            if prefs.get(key) not in values:
                prefs[key] = values[0]
        if prefs.get('size') not in tuple(SIZES):
            prefs['size'] = '大号'
        for key, value in [('x',64), ('y',90), ('top',True)]:
            if type(prefs.get(key)) != type(value):
                prefs[key] = value
        try:
            prefs['layout']=validate_layout(prefs.get('layout'))
        except ValueError:
            prefs['layout']=layout_defaults()
        if changes:
            if 'layout' in changes:
                changes['layout']=validate_layout(changes['layout'])
            action = changes.pop('cycle', None)
            if action in OPTIONS:
                values = OPTIONS[action]
                prefs[action] = values[(values.index(prefs[action])+1) % len(values)]
            prefs.update(changes)
            tmp = path.with_suffix(f'.{os.getpid()}.tmp')
            tmp.write_text(json.dumps(prefs, ensure_ascii=False), 'utf-8')
            tmp.replace(path)
        return prefs


def _extract(name):
    # Only resolve local running executables, never open a path from activity data.
    from System.Diagnostics import Process
    from System.Drawing import Icon
    from System.Drawing.Imaging import ImageFormat
    from System.IO import MemoryStream
    from System import Convert
    processes = Process.GetProcessesByName(name[:-4])
    try:
        for proc in processes:
            try:
                filename = proc.MainModule.FileName
                if filename.startswith('\\\\'):
                    continue
                with Icon.ExtractAssociatedIcon(filename) as icon:
                    with icon.ToBitmap() as bitmap, MemoryStream() as stream:
                        bitmap.Save(stream, ImageFormat.Png)
                        return 'data:image/png;base64,' + Convert.ToBase64String(stream.ToArray())
            except Exception:
                continue
    finally:
        for proc in processes:
            proc.Dispose()


def icons(apps):
    result = {}
    for name, _ in apps:
        if not name.lower().endswith('.exe'):
            continue
        now = time.monotonic()
        deadline, value = _icons.get(name, (0, None))
        if deadline <= now:
            try:
                value = _extract(name)
            except ImportError:
                continue  # No .NET runtime in headless tests.
            if len(_icons) >= 128:
                _icons.clear()
            _icons[name] = (now + (3600 if value else 90), value)
        if value:
            result[name] = value
    return result
