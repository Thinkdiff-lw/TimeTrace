// Only report the active tab of the actually focused browser window.
const ENDPOINT = "http://127.0.0.1:7600/report";
async function browserId() {
  const ua = navigator.userAgent;
  if (ua.includes("Edg/")) return "edge";
  if (ua.includes("OPR/")) return "opera";
  if (ua.includes("Firefox")) return "firefox";
  if (navigator.brave && await navigator.brave.isBrave()) return "brave";
  return "chrome";
}
const browser = browserId();
let revision = 0;
let pending = false;
let sending = false;

// Serialize requests so an older slow request cannot overwrite a newer report.
async function reportActive() {
  revision++;
  pending = true;
  if (sending) return;
  sending = true;
  try {
    while (pending) {
      pending = false;
      const current = revision;
      try {
        const win = await chrome.windows.getLastFocused({ populate: true });
        if (current !== revision) continue;
        const focused = Boolean(win && win.focused);
        const tab = focused ? (win.tabs || []).find(t => t.active) : null;
        const body = { browser: await browser, focused: focused && Boolean(tab),
                       url: tab?.url || "", title: tab?.title || "" };
        if (current !== revision) continue;
        await fetch(ENDPOINT, {
          method: "POST", headers: { "Content-Type": "text/plain" },
          body: JSON.stringify(body), signal: AbortSignal.timeout(3000),
        });
      } catch (_) { /* The next event/heartbeat retries after a recorder restart. */ }
    }
  } finally { sending = false; }
}
chrome.tabs.onActivated.addListener(reportActive);
chrome.tabs.onUpdated.addListener((_id, changeInfo, tab) => {
  if (tab.active && (changeInfo.url || changeInfo.title || changeInfo.status === "complete")) {
    reportActive();
  }
});
chrome.tabs.onRemoved.addListener(reportActive);
chrome.windows.onFocusChanged.addListener(reportActive);
chrome.windows.onRemoved.addListener(reportActive);
async function initialize() {
  await chrome.alarms.create("timetrace-heartbeat", { periodInMinutes: 0.5 });
  reportActive();
}
chrome.alarms.onAlarm.addListener(alarm => {
  if (alarm.name === "timetrace-heartbeat") reportActive();
});
chrome.runtime.onStartup.addListener(initialize);
chrome.runtime.onInstalled.addListener(initialize);
initialize();
