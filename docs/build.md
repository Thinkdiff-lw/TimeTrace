# 从源码运行与打包

[返回首页](../README.md) · [使用手册](guide.md)

## 开发环境

使用 Windows x64、Python 3.13、WebView2 运行时。建议在没有个人记录的独立目录开发。源码运行时会在项目目录创建 data，打开主程序会启动本机采集。请先从托盘退出其他实例。

在项目根目录用 PowerShell 执行：

```powershell
py -3.13 -m venv .venv-desktop
.\.venv-desktop\Scripts\python.exe -m pip install -r requirements.txt
.\.venv-desktop\Scripts\python.exe app.py
```

如需测试浏览器上报，加载解压缩扩展时直接选择仓库的 extension 目录。

## 验证

退出程序后运行以下命令。扩展测试使用 Node.js，Python 测试依赖 Windows 环境。

```powershell
.\.venv-desktop\Scripts\python.exe -m unittest discover -s tests
node tests/test_extension.cjs
```

## 生成发布文件

在项目根目录运行 `打包.bat`。脚本安装依赖和 PyInstaller，构建 Windows 单文件程序，再用 .NET Framework 4.x 的 64 位 C# 编译器构建安装器并运行隔离安装自检。版本来自 release_version.py。产物位于 dist 下本次生成的目录。

- TimeTrace-Desktop.exe 是主程序。记录与设置在同目录的 data 下。
- TimeTrace-Setup-版本号.exe 是离线安装器，系统需另外具备 WebView2。
- SHA256SUMS.txt 用于检查生成文件是否一致。未包含代码签名。
- 扩展单独分发，压缩时将 manifest.json 和 background.js 放在 ZIP 根目录。

## 目录导览

| 入口 | 作用 |
|---|---|
| app.py、desktop_window.py | 托盘、窗口、桌面卡片和后台任务 |
| tracker.py、write_buffer.py | 采集、识别空闲和写入 |
| ledger.py、categories.py | 分类、修订、活动合并 |
| activity_data.py、performance.py | 统计日边界、时长分配和汇总 |
| dashboard.py、web/ | 本机面板与用户界面 |
| browser_server.py、extension/ | 浏览器当前标签页上报 |
| review.py、work.py、ai_assist.py | 周报、月报、番茄钟和可选 AI |
| snapshots.py、transfer.py | 备份、恢复与设备合并 |
| packaging/ | 安装器与安装自检 |

不要将个人配置、运行日志、测试输出、备份或密钥提交到仓库。
