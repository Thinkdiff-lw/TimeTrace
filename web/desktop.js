let recordsPage = 1;
let recordsRevision = 0;
let recordTimer;
let toastTimer;
let livePaused = false;

function applyTheme(theme, persist = true) {
  const dark = theme === 'dark';
  if (dark) document.documentElement.dataset.theme = 'dark';
  else delete document.documentElement.dataset.theme;
  const button = document.getElementById('theme-toggle');
  button.setAttribute('aria-pressed', String(dark));
  button.setAttribute('aria-label', dark ? '切换日间模式' : '切换夜间模式');
  button.title = dark ? '切换日间模式' : '切换夜间模式';
  button.querySelector('.theme-icon').textContent = dark ? '☀' : '◐';
  button.querySelector('.theme-label').textContent = dark ? '日间' : '夜间';
  if (persist) {
    try { localStorage.setItem('timetrace-theme', dark ? 'dark' : 'light'); } catch (_) {}
  }
  if (window.pywebview?.api?.set_window_theme) {
    Promise.resolve(window.pywebview.api.set_window_theme(dark ? 'dark' : 'light')).catch(() => {});
  }
}

applyTheme(document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light', false);
document.getElementById('theme-toggle').onclick = () => {
  const next = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
  applyTheme(next);
  toast(next === 'dark' ? '已切换到夜间模式' : '已切换到日间模式');
};

function toast(message, error = false) {
  const el = document.getElementById('toast');
  el.textContent = message;
  el.classList.toggle('error', error);
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, 6500);
}

function updateLive(state) {
  const label = document.getElementById('live-label');
  const dot = document.getElementById('live-dot');
  const button = document.getElementById('pause-recording');
  livePaused = Boolean(state?.paused);
  const healthy = state?.health === 'running';
  label.textContent = !state ? '历史数据模式' : state.health === 'error' ? '记录异常'
    : state.health === 'starting' ? '正在启动' : state.health === 'stopped' ? '记录已停止'
    : state.paused ? '已暂停记录' : state.locked ? '已锁屏' : state.excluded ? '当前内容已排除' : state.active ? '正在记录' : '空闲中';
  dot.className = 'live-dot' + (healthy && !state.paused ? ' running' : state ? ' paused' : '');
  button.textContent = livePaused ? '恢复记录' : '暂停记录';
}

function recordBadges(row) {
  const totals = new Map();
  for (const part of row.categories || row.children || [row]) {
    const label = part.known === false ? '待分类' : part.category || '其他';
    totals.set(label, (totals.get(label) || 0) + part.active_ms);
  }
  const badges = [...totals].sort((a,b) => b[1]-a[1]).map(([label, ms]) => {
    const pending = label === '待分类';
    const color = pending ? 'var(--muted)' : catColor(label, Math.max(0,CAT_NAMES.indexOf(label)));
    const hint = (pending ? '未命中规则，统计计入其他' : label) + ' · ' + fmt(ms/1000);
    return `<span class="rec-badge${pending?' pending':''}" style="--cat:${color}" title="${esc(hint)}">${esc(label)}</span>`;
  });
  return '<span class="rec-categories">'+badges.join('')+'</span>';
}

async function loadRecords() {
  if (currentView !== 'records' || !dateInput.value) return;
  const revision = ++recordsRevision;
  if (window.stageRecords && !['time','dur'].includes(pageMode)) return window.stageRecords(revision);
  const params = new URLSearchParams({date:dateInput.value, mode:pageMode,
    page:String(recordsPage), q:document.getElementById('record-search').value});
  const body = document.getElementById('bypage');
  body.setAttribute('aria-busy', 'true');
  try {
    const result=await readJSON('/api/records?'+params);
    if (revision !== recordsRevision) return;
    recordsPage = result.page;
    document.getElementById('col1head').textContent = pageMode === 'time' ? '时间' : '#';
    body.innerHTML = result.rows.length ? result.rows.map((r, i) =>
      `<tr><td>${recordBadges(r)}</td><td class="no">${pageMode === 'time' ? hhmm(r.start) : (recordsPage-1)*result.page_size+i+1}</td>` +
      `<td class="t">${fmt(r.seconds)}</td><td class="app">${esc(appLabel(r.app))}</td>` +
      `<td ${r.title || r.domain ? 'translate="no"' : ''} title="${esc(r.domain)}">${esc(r.title || r.domain || '(无标题)')}</td></tr>`).join('')
      : '<tr><td colspan="5" class="empty">没有找到记录。试试其他日期，或换个关键词。</td></tr>';
    document.getElementById('record-count').textContent = `共 ${result.total} 条`;
    document.getElementById('records-page').textContent = `${result.page} / ${result.pages}`;
    document.getElementById('records-prev').disabled = result.page <= 1;
    document.getElementById('records-next').disabled = result.page >= result.pages;
  } catch (error) {
    if (revision === recordsRevision) body.innerHTML = '<tr><td colspan="5" class="empty">记录读取失败，请点击右上角刷新重试。</td></tr>';
  } finally {
    if (revision === recordsRevision) body.removeAttribute('aria-busy');
  }
}
document.getElementById('record-search').addEventListener('input', () => {
  recordsRevision++; clearTimeout(recordTimer);
  recordTimer = setTimeout(() => { recordsPage = 1; loadRecords(); }, 200);
});
document.getElementById('records-prev').onclick = () => { recordsPage--; loadRecords(); };
document.getElementById('records-next').onclick = () => { recordsPage++; loadRecords(); };
document.getElementById('trend-range').onchange = loadTrends;

async function connectDesktop() {
  if (!window.pywebview?.api) return;
  document.querySelectorAll('.desktop-only').forEach(el => { el.hidden = false; });
  document.getElementById('window-hint').textContent = '关闭窗口后继续记录。双击托盘图标，再回到这里。';
  try {
    applyTheme(document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light', false);
    const state = await window.pywebview.api.desktop_settings();
    document.getElementById('set-autostart').checked = state.autostart;
    document.getElementById("release-version").textContent="TimeTrace "+state.version;
  } catch (_) { toast('无法读取开机启动设置', true); }
}
window.addEventListener('pywebviewready', connectDesktop);
connectDesktop();
document.getElementById('pause-recording').onclick = async function () {
  this.disabled = true;
  try {
    const result = await window.pywebview.api.set_paused(!livePaused);
    updateLive({...lastData?.tracker, health:'running', paused:result.paused});
    toast(result.paused ? '记录已暂停' : '记录已恢复');
    await load(dateInput.value);
  } catch (_) { toast('操作失败，请重试', true); }
  finally { this.disabled = false; }
};
document.getElementById('choose-directory').onclick = async () => {
  try {
    const result = await window.pywebview.api.choose_export_directory();
    if (!result.cancelled) {
      document.getElementById('set-expdir').value = result.path;
      toast('导出文件夹已更新');
    }
  } catch (_) { toast('无法设置导出文件夹', true); }
};
document.getElementById('set-autostart').onchange = async function () {
  this.disabled = true;
  try {
    const result = await window.pywebview.api.set_autostart(this.checked);
    this.checked = result.autostart;
  } catch (_) { this.checked = !this.checked; toast('开机启动设置失败', true); }
  finally { this.disabled = false; }
};
dateInput.value = todayStr();
showView(location.hash.slice(1));
load(dateInput.value);
let pageTimer;
async function pageRefresh(immediate=false) {
  clearTimeout(pageTimer);
  if (document.hidden||window.hostHidden)return;
  if (currentView==='today' && (immediate||followToday)){
    if(followToday)dateInput.value=todayStr();
    await load(dateInput.value,!immediate);
  }else if(currentView==='review')await loadTrends(!immediate);
  else if(immediate && currentView==='settings')await load(dateInput.value);
  else if(immediate && currentView==='records'){
    const box=document.querySelector('.page-scroll'),top=box.scrollTop;
    await loadRecords();box.scrollTop=top;
  }
  clearTimeout(pageTimer);
  if(!document.hidden&&!window.hostHidden)pageTimer=setTimeout(pageRefresh,15000*2**Math.min(3,failures));
}
pageTimer=setTimeout(pageRefresh,15000);
document.addEventListener('visibilitychange',()=>pageRefresh(true));
window.hostVisibility=shown=>{
  window.hostHidden=!shown;
  window.dispatchEvent(new Event('hostvisibility'));
  pageRefresh(true);
};
// Stop background polling entirely while the native shell is hidden.
function visibleInterval(callback,ms){
  let timer;
  function sync(){
    clearInterval(timer);
    if(!document.hidden&&!window.hostHidden)timer=setInterval(callback,ms);
  }
  window.addEventListener('hostvisibility',sync);
  document.addEventListener('visibilitychange',sync);
  sync();
}
