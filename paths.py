"""
统一路径解析，兼容"脚本运行"和"PyInstaller 打包成 exe"两种情况。

- data_dir()      : 持久化数据/配置目录（activity.db、各 json）。
                    打包后放在 exe 所在目录旁的 data/，保证退出后数据还在。
- resource_dir()  : 只读资源目录（web/ 前端文件）。
                    打包后是 PyInstaller 的临时解压目录 sys._MEIPASS。
"""

import os
import sys


def _persistent_base() -> str:
    if getattr(sys, "frozen", False):          # 已打包成 exe
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def data_dir() -> str:
    d = os.path.join(_persistent_base(), "data")
    os.makedirs(d, exist_ok=True)
    return d


def resource_dir() -> str:
    if getattr(sys, "frozen", False):
        return sys._MEIPASS                     # 打包资源解压目录
    return os.path.dirname(os.path.abspath(__file__))
