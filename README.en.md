# TimeTrace · Screen Time Tracker for Windows

[简体中文](README.md) · **English**

TimeTrace tracks how long you spend in each foreground app. A desktop widget shows your screen time, most-used apps, and how long you’ve been at your desk since your last break. No account is required. Your activity stays on your PC by default.

[Download for Windows x64](https://github.com/Thinkdiff-lw/TimeTrace/releases/download/v2.0.2/TimeTrace-Setup-2.0.2.exe) · [Browser extension](https://github.com/Thinkdiff-lw/TimeTrace/releases/download/v2.0.2/TimeTrace-Reporter.zip) · [Releases and checksums](https://github.com/Thinkdiff-lw/TimeTrace/releases)

**Feedback**  [Report a bug](https://github.com/Thinkdiff-lw/TimeTrace/issues/new?template=bug.yml) · [Suggest a feature](https://github.com/Thinkdiff-lw/TimeTrace/issues/new?template=feature.yml) · [Ask a question](https://github.com/Thinkdiff-lw/TimeTrace/issues/new?template=question.yml) · [Search issues](https://github.com/Thinkdiff-lw/TimeTrace/issues?q=is%3Aissue)

**Version 2.0.2** supports English and Simplified Chinese. Open **Settings → Language** to switch. The interface reloads and your records stay intact. [Read the English guide](docs/guide.en.md).

<p align="center">
  <a href="docs/images/today.png"><img src="docs/images/today.png" width="61%" alt="Today dashboard showing 6 hours 26 minutes of screen time and 75% of the daily study goal"></a>
  <a href="docs/images/card.png"><img src="docs/images/card.png" width="36%" alt="Desktop widget showing 38 minutes since the last break and 22 minutes until the next reminder"></a>
</p>

In this example, **6 hours 26 minutes** is the day’s total screen time. **38 minutes** is the current session. All screenshots use simulated activity. Select an image to see it at full size.

## Quick start

1. **Install.** You’ll need 64-bit Windows, .NET Framework 4.x, and the Microsoft Edge WebView2 Runtime. The installer is unsigned. Compare the SHA-256 hash of `TimeTrace-Setup-2.0.2.exe` with `SHA256SUMS.txt` on the release page, then run the installer and choose a folder you can write to.
2. **Start tracking.** Open `TimeTrace-Desktop.exe` in the installation folder. Review your privacy settings under **Settings → Advanced settings**. Use a few apps, then open **今日** (Today) to see your activity.
3. **Use the widget.** Double-click it to open the dashboard. Right-click it to change its size, theme, or main metric. If it’s hidden, right-click the system tray icon and select **显示桌面卡片** (Show desktop widget).
4. **Quit when you’re done.** Closing the main window leaves tracking active. To stop the app, right-click its system tray icon and select **退出** (Exit).

> **Upgrading?** Back up your data and quit the previous version first. Select the folder containing your existing executable, one level above `data/`. If the installer says **未找到历史记录** (No history found), cancel and check the folder.

## Find your way around

| What do you want to know? | Open | What you’ll find |
|---|---|---|
| Is it time for a break? | [Desktop widget · 桌面卡片](docs/guide.en.md#card) | Current session length, next reminder, and breaks taken today |
| Where did my time go? | [Today · 今日](docs/guide.en.md#today) | Active time, top apps and sites, and time by category |
| What was I doing at 2 PM? | [Timeline · 时间轴](docs/guide.en.md#timeline) | Activity groups, individual sessions, and day and week views |
| When am I busiest? | [Statistics · 统计](docs/guide.en.md#stats) | Hourly patterns by weekday and a year of daily totals |
| How can I write a weekly summary? | [Reports · 报告](docs/guide.en.md#reports) | Weekly and monthly reports with PNG export, text copying and Markdown export |
| Why was a tutorial counted as entertainment? | [Records · 记录](docs/guide.en.md#records) | Search and correct entries, then adjust keyword rules under **设置 → 分类管理** |
| How do I move to a new PC? | [Data management · 数据管理](docs/guide.en.md#backup) | Verify a backup, restore your data, or merge records from another device |

## From individual sessions to weekly patterns

| [Timeline](docs/guide.en.md#timeline) | [Hourly heatmap](docs/guide.en.md#stats) |
| --- | --- |
| [![Activity grouped by work, study, and entertainment](docs/images/timeline.png)](docs/images/timeline.png) | [![Heatmap of screen time by weekday and hour over 30 days](docs/images/hours.png)](docs/images/hours.png) |
| Between 9:50 and 10:58 AM, three activities added up to 65 active minutes, mostly spent studying. | Switch between 30 and 90 days to compare average use by hour. |

## What changed in 2.0.0?

- **Move to another PC.** Export a ZIP, preview it, then choose between merging activity and replacing local data. [Compare both options](docs/guide.en.md#backup).
- **Protect your history.** Schedule backups, verify a copy and preview it before restoring. Keep unencrypted backups and transfer files private.
- **Check for updates** from General settings. Automatic daily checks are off by default.
- **Open statistics faster.** Start with the year calendar, then switch to hourly patterns to find busy times.

## Break reminders and focus

Choose a top pill, bottom-right notification or centered card under **Settings → Break reminders**. Preview the countdown for 10 seconds. You can start a break or snooze for 5, 10 or 15 minutes.

![Top pill reminder](docs/images/pill.png)

| [Customize the widget](docs/guide.en.md#card) | [Yearly calendar](docs/guide.en.md#stats) |
|---|---|
| ![Choose metrics and preview the widget](docs/images/editor.png) | ![Daily totals for the year](docs/images/stats.png) |
| [Weekly report](docs/guide.en.md#reports) | [Monthly report](docs/guide.en.md#reports) |
| ![Daily totals, top apps and categories](docs/images/week.png) | ![Select a date to see its top apps](docs/images/month.png) |

![Pomodoro controls](docs/images/focus.png)

Start a **Pomodoro** from the sidebar, widget or tray. Hover over the floating timer to pause, resume or edit the remaining time.

## Optional website tracking

The desktop app works on its own for app-level tracking. For website details, download and extract `TimeTrace-Reporter.zip`. Open `edge://extensions` in Edge or `chrome://extensions` in Chrome, enable **Developer mode**, and choose **Load unpacked**. Select the folder containing `manifest.json`.

The extension sends the focused tab’s URL and title to TimeTrace on your PC at `127.0.0.1:7600`. [Browser setup and troubleshooting](docs/guide.en.md#browser)

## Privacy

Window titles and URLs can reveal document names and search terms. Under **Settings → Advanced settings**, you can keep only app names and domains, record only time by category, or exclude specific apps and sites. Changing these settings won’t erase older records or backups.

Local classification works without AI. Cloud AI is optional and off by default. If you enable it, review the preview before confirming what will be sent to your chosen provider. [Privacy settings](docs/guide.en.md#privacy)

Keep your `data/` folder, backups, logs, exports, and unredacted screenshots private. Please use fictional examples when reporting issues.

[Build from source (Chinese)](docs/build.md) · [FAQ](docs/guide.en.md#faq)
