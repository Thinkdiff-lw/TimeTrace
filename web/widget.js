const browserApps = new Set([
  'msedge.exe','chrome.exe','firefox.exe','brave.exe','opera.exe','vivaldi.exe',
  '360chrome.exe','360se.exe','qqbrowser.exe'
]);

let selectedWidgetTheme='follow';

function applyWidgetTheme(theme=selectedWidgetTheme) {
  selectedWidgetTheme=theme || 'follow';
  let resolved=selectedWidgetTheme;
  if (resolved === 'follow') {
    let dark=false;
    try { dark=localStorage.getItem('timetrace-theme') === 'dark'; } catch (_) {}
    resolved=dark ? 'classic-dark' : 'cloud-white';
  }
  document.documentElement.dataset.widgetTheme=resolved;
}

function durationParts(seconds, showSeconds=true) {
  seconds=Math.max(0,Math.round(seconds || 0));
  const hours=Math.floor(seconds/3600);
  const minutes=Math.floor((seconds%3600)/60);
  if (hours) return `${hours}<small>时</small>${String(minutes).padStart(2,'0')}<small>分</small>`;
  if (!showSeconds) return `${minutes}<small>分钟</small>`;
  return `${minutes}<small>分</small>${String(seconds%60).padStart(2,'0')}<small>秒</small>`;
}

function shortDuration(seconds) {
  seconds=Math.max(0,Math.round(seconds || 0));
  const hours=Math.floor(seconds/3600),minutes=Math.floor((seconds%3600)/60);
  return hours ? `${hours}时${minutes}分` : `${minutes}分钟`;
}

function appName(name) {
  if (!name) return '暂无';
  return name.replace(/\.exe$/i,'').replace(/^msedge$/i,'Edge');
}

function renderState(tracker) {
  const node=document.getElementById('state');
  node.className='state';
  let label='历史数据';
  if (tracker?.health === 'error') { label='记录异常'; node.classList.add('error'); }
  else if (tracker?.paused) { label='已暂停'; node.classList.add('paused'); }
  else if (tracker?.excluded) { label='当前不记录'; node.classList.add('paused'); }
  else if (tracker?.health === 'running' && tracker.active) { label='正在记录'; node.classList.add('running'); }
  else if (tracker?.health === 'running') label='当前空闲';
  else if (tracker?.health === 'starting') label='正在启动';
  node.querySelector('span').textContent=label;
}

function render(data) {
  document.getElementById('total').innerHTML=durationParts(data.total);
  const sit=data.sedentary && !data.sedentary.stale ? data.sedentary.sit_s : 0;
  document.getElementById('sit').innerHTML=sit ? durationParts(sit,false) : '—';
  renderState(data.tracker);

  const topCategory=data.by_category?.[0];
  const topApp=data.by_app?.find(item => !browserApps.has(String(item.name).toLowerCase())) || data.by_app?.[0];
  const topDomain=data.by_domain?.[0];
  const category=document.getElementById('category');
  category.textContent=topCategory?.name || '暂无';
  category.parentElement.style.setProperty('--category-color',data.category_colors?.[topCategory?.name] || '#6E96FF');
  document.getElementById('category-meta').textContent=topCategory ? `${Math.round(topCategory.pct)}%` : '';
  document.getElementById('application').textContent=appName(topApp?.name);
  document.getElementById('application').title=topApp?.name || '';
  document.getElementById('application-meta').textContent=topApp ? shortDuration(topApp.seconds) : '';
  document.getElementById('domain').textContent=topDomain?.name || '暂无';
  document.getElementById('domain').title=topDomain?.name || '';
  document.getElementById('domain-meta').textContent=topDomain ? shortDuration(topDomain.seconds) : '';

  const hours=data.hours || Array(24).fill(0);
  const max=Math.max(1,...hours);
  const currentHour=new Date().getHours();
  document.getElementById('hour-bars').innerHTML=hours.map((value,index) => {
    const height=value ? Math.max(12,value/max*100) : 9;
    const type=value ? (index===currentHour ? 'used now' : 'used') : '';
    return `<i class="${type}" style="height:${height.toFixed(1)}%" title="${String(index).padStart(2,'0')}时 · ${shortDuration(value)}"></i>`;
  }).join('');
  document.getElementById('date-label').textContent=data.page_count ? `今日 · ${data.page_count} 个页面 / 窗口` : '今日暂无记录';
}

let widgetPending=false, widgetQueued=false, widgetFailures=0, widgetTimer;
async function refresh() {
  clearTimeout(widgetTimer);
  if(document.hidden || window.hostHidden)return;
  if(widgetPending){widgetQueued=true;return}
  widgetQueued=false;
  widgetPending=true;
  try {
    const info=await window.pywebview?.api?.work_summary?.()
    if(info?.card){
      await workCard(info,{})
      widgetFailures=0
      return
    }
    const today=new Date();
    const date=`${today.getFullYear()}-${String(today.getMonth()+1).padStart(2,'0')}-${String(today.getDate()).padStart(2,'0')}`;
    const response=await fetch('/api/widget?live=1&date='+date);
    if (!response.ok) throw new Error('读取失败');
    const data=await response.json()
    render(data)
    if(info)await workCard(info,data)
    widgetFailures=0;
  } catch (_) {
    const state=document.getElementById('state');
    state.className='state error';
    state.querySelector('span').textContent='暂时无法读取';
    widgetFailures++;
  } finally {
    widgetPending=false;
    if(!document.hidden && !window.hostHidden)widgetTimer=setTimeout(refresh,widgetQueued?0:15000*2**Math.min(3,widgetFailures));
  }
}

applyWidgetTheme();
window.setWidgetTheme=applyWidgetTheme;
window.addEventListener('storage',event => {
  if (event.key === 'timetrace-theme' && selectedWidgetTheme === 'follow') applyWidgetTheme();
});
document.getElementById('widget').addEventListener('dblclick',event => {
  if (event.target.closest('button')) return;
  window.pywebview?.api?.open_main();
});
document.getElementById('hide-widget').onclick=event => {
  event.stopPropagation();
  window.pywebview?.api?.hide_widget();
};

function updatePin(enabled) {
  const button=document.getElementById('pin-widget');
  const pin=document.querySelector('#work-menu [data-action="置顶"]')
  if(pin){
    pin.textContent=enabled?'取消置顶':'置顶'
    pin.setAttribute('aria-pressed',String(Boolean(enabled)))
  }
  button.setAttribute('aria-pressed',String(Boolean(enabled)));
  button.title=enabled ? '取消始终置顶' : '始终置顶';
  button.setAttribute('aria-label',button.title);
}

window.setWidgetClickThrough=function (enabled) {
  document.getElementById('interaction-hint').textContent=
    enabled ? '鼠标穿透 · 托盘右键关闭' : '双击打开完整记录';
};

async function connectWidget() {
  if (!window.pywebview?.api) return;
  try {
    const state=await window.pywebview.api.widget_settings();
    updatePin(state.on_top);
    window.setWidgetClickThrough(state.click_through);
    applyWidgetTheme(state.theme);
    await refresh();
  } catch (_) {}
}

document.getElementById('pin-widget').onclick=async function (event) {
  event.stopPropagation();
  const next=this.getAttribute('aria-pressed') !== 'true';
  this.disabled=true;
  try {
    const result=await window.pywebview.api.set_on_top(next);
    updatePin(result.on_top);
  } finally {
    this.disabled=false;
  }
};
window.addEventListener('pywebviewready',connectWidget);
if(window.pywebview?.api)connectWidget();
else widgetTimer=setTimeout(()=>{if(!window.pywebview?.api)refresh()},1200);
document.addEventListener('visibilitychange',refresh);
window.hostVisibility=shown=>{window.hostHidden=!shown;if(!shown)menu.hidden=true;refresh()};

const infoLine=document.createElement('div')
infoLine.id='work-line'
document.querySelector('.facts').before(infoLine)
let latestCard
window.updateCardOptions=opts=>{
  // Crossing the transparent window boundary requires the native surface update.
  if(latestCard?.mode==='自定义')return refresh()
  if(!latestCard || widgetPending || window.hostHidden || document.hidden ||
     (opts.主题==='全透明')!==(latestCard.card.options.主题==='全透明'))return refresh()
  latestCard.card.options=opts
  drawLiveCard(latestCard.mode,latestCard.card)
}
function workCard(info,data){
  latestCard=info.card?info:null
  for(const b of menu.querySelectorAll('[data-action]')){
    const action=b.dataset.action
    if(['大号','中号','小号','自定义','原版'].includes(action))b.setAttribute('aria-pressed',String(info.mode===action))
    if(cardActions.includes(action))b.hidden=!info.card||info.mode==='自定义'
  }
  const root=document.documentElement
  root.dataset.mode=info.mode
  const fitted=drawLiveCard(info.mode,info.card)
  if(info.mode==='透明文字')root.dataset.widgetTheme='fully-transparent'
  else applyWidgetTheme()
  const sit=data.sedentary&&!data.sedentary.stale?data.sedentary.sit_s:0
  infoLine.textContent=info.hidden?(window.ttLanguage==='en'?'Hidden':'已隐藏'):(info.name||'')+' · '+shortDuration((info.ms||0)/1000)+' '+(info.goal||'')+(info.mode==='综合'?' · 距休息 '+shortDuration(Math.max(0,info.limit-sit)):'')
  if(info.hidden){
    for(const id of ['application','domain','category']){
      const el=document.getElementById(id)
      el.textContent='—';el.title=''
      document.getElementById(id+'-meta').textContent=''
    }
  }
  if(info.mode==='自定义')menu.querySelectorAll('[data-card-action]').forEach(b=>b.hidden=true)
  return fitted
}
const menu=document.createElement('div')
menu.id='work-menu';menu.hidden=true
for(const action of ['小号','中号','大号','自定义','原版','置顶','暂停或恢复','补录','隐藏',...cardActions]){
  const b=document.createElement('button')
  if(cardActions.includes(action))b.dataset.cardAction=action
  b.dataset.action=action
  b.textContent=action
  b.onclick=async()=>{
    menu.hidden=true
    if(action==='隐藏')return window.pywebview.api.hide_widget()
    if(action==='置顶'){
      const state=await window.pywebview.api.widget_settings()
      const result=await window.pywebview.api.set_on_top(!state.on_top)
      updatePin(result.on_top)
      return
    }
    const result=await window.pywebview.api.quick(action)
    if(cardActions.includes(action)&&result)return window.updateCardOptions(result)
    await refresh()
  }
  menu.append(b)
}
document.body.append(menu)
document.addEventListener('contextmenu',e=>{e.preventDefault();menu.hidden=!menu.hidden})
document.addEventListener('keydown',e=>{if(e.key==='Escape')menu.hidden=true})
window.addEventListener('blur',()=>{menu.hidden=true})
document.addEventListener('pointerdown',e=>{if(e.button!==2&&!menu.contains(e.target))menu.hidden=true})


// Keep timer controls out of the host's native drag handler and general card menu.
const presetMenu=document.createElement('div')
presetMenu.id='timer-presets'
presetMenu.hidden=true
const englishTimer=window.ttLanguage==='en'
presetMenu.innerHTML='<b>'+(englishTimer?'Focus · minutes':'专注时长 · 分钟')+'</b>'+[15,25,45,60].map(n=>'<button data-minutes="'+n+'">'+n+'</button>').join('')
document.body.append(presetMenu)
let timerPending=false,noticeTimeout
function timerNotice(text){
  clearTimeout(noticeTimeout)
  presetMenu.querySelector('b').textContent=text
  presetMenu.hidden=false
  noticeTimeout=setTimeout(()=>presetMenu.hidden=true,2200)
}
async function cardTimer(minutes){
  if(timerPending)return
  timerPending=true
  presetMenu.hidden=menu.hidden=true
  try{
    const result=await window.pywebview.api.card_timer(minutes)
    if(result.busy)timerNotice(englishTimer?'Timer already active':'已保留当前计时')
    await refresh()
  }catch(e){timerNotice(englishTimer?'Please try again':'操作失败，请重试')}
  finally{timerPending=false}
}
for(const type of ['mousedown','click','dblclick','contextmenu']){
  panel.addEventListener(type,e=>{
    if(!e.target.closest('.logo'))return
    e.stopPropagation()
    if(type==='contextmenu'){
      e.preventDefault()
      clearTimeout(noticeTimeout)
      menu.hidden=true
      presetMenu.querySelector('b').textContent=englishTimer?'Focus · minutes':'专注时长 · 分钟'
      presetMenu.hidden=!presetMenu.hidden
    }
    if(type==='click'&&e.detail<2)cardTimer(0)
  })
}
presetMenu.onclick=e=>{if(e.target.dataset.minutes)cardTimer(Number(e.target.dataset.minutes))}
document.addEventListener('pointerdown',e=>{
  if(!presetMenu.contains(e.target)&&!e.composedPath().some(el=>el.classList?.contains('logo')))presetMenu.hidden=true
})
window.addEventListener('blur',()=>presetMenu.hidden=true)
document.addEventListener('keydown',e=>{if(e.key==='Escape')presetMenu.hidden=true})
