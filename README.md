# TimeTrace · Windows 屏幕时间记录器

**简体中文** · [English](README.en.md)

**今天用了多久电脑？时间花在哪儿？连续坐了多久？** TimeTrace 自动记录前台应用的使用时长，把最常看的数字放在桌面卡片上。无需注册，记录默认保存在本机。

[下载安装包 · Windows x64](https://github.com/Thinkdiff-lw/TimeTrace/releases/latest/download/TimeTrace-Setup-1.0.0.exe) · [浏览器扩展](https://github.com/Thinkdiff-lw/TimeTrace/releases/latest/download/TimeTrace-Reporter.zip) · [使用手册](docs/guide.md) · [版本与校验](https://github.com/Thinkdiff-lw/TimeTrace/releases)

<p align="center">
  <a href="docs/images/today.png"><img src="docs/images/today.png" width="61%" alt="今日概览，屏幕使用 6 小时 26 分钟，学习目标完成 75%"></a>
  <a href="docs/images/card.png"><img src="docs/images/card.png" width="36%" alt="浅色桌面卡片，当前连坐 38 分钟，距离休息还有 22 分钟"></a>
</p>

**主窗口看全貌，桌面卡片看当下。** 示例中，今天累计用了 6 小时 26 分钟电脑，本轮连续使用了 38 分钟。所有截图均来自模拟记录，点击图片可查看原图。

## 第一次使用

1. 下载并运行 **TimeTrace-Setup-1.0.0.exe**，选择自己有写入权限的目录。需要 Windows x64、.NET Framework 4.x 和 Microsoft Edge WebView2 运行时。此版本未签名，安装前请核对发布页校验值。
2. 在安装目录双击 **TimeTrace-Desktop.exe**。先在设置里检查隐私选项，再使用几个应用，回到「今日」查看记录。
3. 关掉主窗口，桌面卡片和托盘仍会工作。**双击卡片**打开主窗口，**右键卡片**换样式，**右键托盘 → 退出**才会停止程序。

> 已有记录？先备份，退出旧版，再选择原 EXE 所在目录。看到“未找到历史记录”时请取消，核对目录。不要选 data 文件夹。

## 想做什么？

| 我想知道… | 去哪里 | 能看到什么 |
|---|---|---|
| 现在该休息了吗？ | [桌面卡片](docs/guide.md#card) | 当前连坐、休息倒计时、今日休息次数 |
| 时间主要花在哪儿？ | [今日](docs/guide.md#today) | 有效时长、常用应用和网站、用途分布 |
| 下午两点在做什么？ | [时间轴](docs/guide.md#timeline) | 活动、日视图、周视图和具体片段 |
| 每周什么时候最忙？ | [统计](docs/guide.md#stats) | 时段热力图和年度热力图 |
| 如何写周报？ | [报告](docs/guide.md#reports) | 日、周、月、年汇总，可复制或导出 Markdown |
| 视频教程为什么算娱乐？ | [记录与分类](docs/guide.md#records) | 查找记录、改分类、配置关键词 |
| 换电脑怎么保留数据？ | [备份与迁移](docs/guide.md#backup) | 校验备份、恢复、合并设备记录 |

**只看应用时长，安装主程序就够了。** 想按网站统计，请[安装浏览器扩展](docs/guide.md#browser)。只想用本地分类，无需开启 AI。

## 从一天的活动看到一周的规律

| [时间轴 · 这段时间做了什么？](docs/guide.md#timeline) | [时段热力图 · 什么时候最忙？](docs/guide.md#stats) |
| --- | --- |
| [![浅色时间轴，按工作、学习和娱乐整理当天的活动](docs/images/timeline.png)](docs/images/timeline.png) | [![浅色热力图，按星期和小时查看近 90 天使用规律](docs/images/stats.png)](docs/images/stats.png) |
| 上午 9:50 到 10:58，三段活动合计 1 小时 5 分钟，以学习为主。 | 近 90 天里，周四上午 10 点是使用高峰，平均用了 47.9 分钟。 |

## 隐私提醒

窗口标题和网址可能包含文档名、搜索词等私人内容。可设置只记应用与域名、仅分类时长或排除指定来源。可选云端 AI 会在确认后向所选服务发送预览内容。[查看隐私设置](docs/guide.md#privacy)

请勿公开上传自己的 `data/`、备份、日志、导出文件或未打码截图。反馈问题时使用虚构示例即可。

[从源码构建](docs/build.md) · [常见问题](docs/guide.md#faq)
