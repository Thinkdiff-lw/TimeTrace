# TimeTrace 2.0 for Windows

[English home](../README.en.md) · [中文手册](guide.md) · [Download the installer](https://github.com/Thinkdiff-lw/TimeTrace/releases/download/v2.0.0/TimeTrace-Setup-2.0.0.exe)

**Feedback**  [Report a bug](https://github.com/Thinkdiff-lw/TimeTrace/issues/new?template=bug.yml) · [Suggest a feature](https://github.com/Thinkdiff-lw/TimeTrace/issues/new?template=feature.yml) · [Ask a question](https://github.com/Thinkdiff-lw/TimeTrace/issues/new?template=question.yml) · [Search issues](https://github.com/Thinkdiff-lw/TimeTrace/issues?q=is%3Aissue)

The light-theme screenshots show simulated activity in the Chinese interface. Choose **Settings → Language → English** to change the interface. Your original window titles stay intact.

## Install and update

1. Use 64-bit Windows with .NET Framework 4.x and Microsoft Edge WebView2 Runtime. Download the installer and SHA256SUMS.txt from the [release](https://github.com/Thinkdiff-lw/TimeTrace/releases/tag/v2.0.0). The installer is unsigned.
2. Run `Get-FileHash .\TimeTrace-Setup-2.0.0.exe` in PowerShell in your download folder. Compare the entire SHA-256 value with the installer line. Stop if they differ.
3. Choose a writable folder. Open **TimeTrace-Desktop.exe**, check privacy settings and use a few apps. Closing the main window leaves tracking active. Right-click the tray icon and choose **Exit** to stop.
4. If upgrading manually, back up first, exit the old app and choose the folder containing the existing EXE. Cancel if the installer cannot find your history. Keep the data folder beside the EXE.
5. In General settings, choose **Check for updates**. Daily GitHub checks are optional and off by default. End any running or paused timer before installing. The updater checks size and SHA-256 before restarting.

<a id="today"></a>
## Today

![Today](images/today.png)

Read the total first, then check the hourly chart and app rankings. Foreground usage can differ from elapsed time because of idle periods, exclusions and pauses. Select another date to revisit an earlier day.

<a id="card"></a>
## Desktop widget

<img src="images/card.png" width="340" alt="Light desktop widget">

Show the widget from Settings or the tray. Right-click it to choose the size, appearance and main metric. Double-click it to open the dashboard. If click-through is enabled, use the tray to regain control.

The example shows 6 h 26 min today and 38 min of continuous use. The latter is an estimate from activity, not a posture measurement. A long enough break resets the current session. Adjust reminder and break lengths in Settings.

## Breaks and Pomodoro

![Reminder](images/pill.png)

Choose a pill, a corner notification or a centered reminder. Preview it first. Snooze for 5, 10 or 15 minutes. If you change your mind, go back or press Esc while choosing the delay. Closing the picker leaves the existing reminder interval in effect. Use the tray to start a break immediately or bring back the countdown.

![Pomodoro](images/focus.png)

Open Pomodoro, choose a preset or enter minutes, then start. Hover over the capsule to pause, resume or edit the remaining minutes. Drag the digits to move it, or lock its position in settings. Closing the capsule hides it. Use **Show timer** to bring it back, or end the session to stop it.

<a id="timeline"></a>
## Timeline

![Timeline](images/timeline.png)

Select a date and inspect the grouped activities. Switch to day or week view to compare periods. Open an activity to inspect the underlying entries. Add offline time only for work you want to record separately.

<a id="stats"></a>
## Statistics

![Year calendar](images/stats.png)

Each square represents a day. Select a date to inspect it. For recurring patterns switch to the hourly view. Rows represent weekdays and columns represent hours.

![Hourly distribution](images/hours.png)

Use 30 days for recent habits or 90 days for a longer baseline. The grid stays the same size. Look at the date range, recorded days and the sample count for the selected cell. If all your history fits in 30 days, both views can look identical.

<a id="reports"></a>
## Reports

Choose a week or month. Use the arrows to change periods. Check totals, categories and top apps before exporting an image. Review app names and other identifying details before sharing.

![Weekly report](images/week.png)
![Monthly report](images/month.png)

<a id="records"></a>
## Records and classification

Search by app, domain or window title. The category badge shows the current classification. Open details to fix an entry. For bulk edits, check the date range and selection, then review the proposed changes. Selecting all matches includes other pages. Use undo promptly if you made a mistake.

For repeated matches, open category management in Settings. Test a rule on a sample title and inspect the preview before saving. A site can contain both work and entertainment, so prefer a specific rule over a site-wide assignment.

<a id="backup"></a>
## Backups and moving to another PC

Under **Settings → Data management → Backup, restore and import**, create a backup and verify it in backup history. Schedule regular copies to a trusted folder. Before restoring, check dates, count and duration. End the timer and confirm only if you intend to replace local history.

On the old PC export a transfer ZIP. Copy it securely, import it without unpacking and check the preview.

| Choice | Result |
|---|---|
| Merge records | Keeps local settings. Skips duplicates and entire incoming entries that overlap local records. Inspect skipped time before confirming. Edited imports can prevent undo. |
| Full migration | Replaces local records and settings after a safety backup. Local window positions, shortcuts and backup and export paths stay on this PC. |

Backups and transfer ZIPs contain unencrypted data. Keep them private. CSV exports are for analysis and cannot replace a full backup.

<a id="privacy"></a>
## Privacy

Check advanced settings before collecting sensitive activity. Exclude selected apps or sites, keep only apps and domains, or record category totals only. Existing records and backups need separate attention. Local classification works without AI. Optional cloud AI sends the confirmed preview to the provider you configure.

<a id="browser"></a>
## Browser extension

For site-level tracking, extract [TimeTrace Reporter](https://github.com/Thinkdiff-lw/TimeTrace/releases/download/v2.0.0/TimeTrace-Reporter.zip). Open `edge://extensions` or `chrome://extensions`, enable developer mode and load the unpacked folder containing manifest.json. The extension sends the active tab title and URL to the local app on 127.0.0.1:7600. Leave it uninstalled if you only need application totals.

<a id="faq"></a>
## FAQ

- **No records?** Check the tray, pause state, selected date, idle threshold and exclusions. Use an app actively and refresh Today.
- **No site names?** Confirm the extension is enabled, return to a normal website and focus the browser. Internal browser pages may lack site details.
- **A late session appears on another date?** Check the statistical day start in advanced settings. A day starting at 04:00 counts activity at 01:00 toward the preceding date.
- **Need help?** Share a fictional example, version and reproduction steps. Keep logs, backups, raw screenshots and the data directory private.
