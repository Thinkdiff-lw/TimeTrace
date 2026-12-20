const liveCard=document.getElementById('live-card')
const panel=liveCard?.attachShadow({mode:'open'})
const cardStyle=`<style>
*{box-sizing:border-box}
:host{color:white;font:14px "Segoe UI","Microsoft Yahei",sans-serif}
.row,.app,.left{display:flex;align-items:center;justify-content:space-between}
article{background:#151618f7;border:1px solid #ffffff13;border-radius:25px;box-shadow:0 12px 26px #03081346;padding:20px;position:relative;cursor:grab;touch-action:none;user-select:none}
.s{width:186px;height:186px}.m{width:394px;height:186px;display:grid;grid-template-columns:1fr 117px;gap:17px}.l{width:394px;padding:22px}
small,.muted{font-size:12px;color:#a5aaae}.num{font-size:35px;font-weight:500;letter-spacing:-1.5px;font-variant-numeric:tabular-nums}.num em{font:normal 18px "Microsoft Yahei";margin:0 5px;color:#d2d4d7}.left{justify-content:start;gap:11px}
.logo{display:grid;place-items:center;flex:none;background:#17342e;color:#55edb2;border-radius:50%;width:36px;height:36px;cursor:pointer;border:none;padding:0}
.logo:hover,.logo:focus-visible{box-shadow:0 0 0 3px #47d8a755;filter:brightness(1.18)}
.logo svg{width:62%;height:62%;pointer-events:none}
.logo.running{background:#432700;color:#ffac38}
.s .logo{position:absolute;top:13px;right:16px;width:28px;height:28px}
.s>small:first-of-type{display:block;max-width:116px;white-space:nowrap;text-overflow:ellipsis;overflow:hidden}
.track{height:4px;background:#303237;border-radius:4px;overflow:hidden}.track i{display:block;height:100%;background:#4588ff}.s .track{margin:10px 0 5px}.s .track i{background:#59e9b2}.s .num{font-size:30px;margin-top:4px}.s .num em{font-size:15px}
.chart{display:flex;align-items:end;justify-content:space-around;height:98px;margin:22px 0 0;background:repeating-linear-gradient(to bottom,#ffffff0f 0 1px,transparent 1px 50%);border-bottom:1px solid #ffffff10}
.bar{height:100%;display:flex;flex-direction:column-reverse;width:9px;gap:0}.bar i:last-child{border-radius:2px 2px 0 0}.axis{margin-top:4px;font-size:10px;color:#8f9499}.m .chart{height:70px;margin-top:14px}.m .bar{width:6px}.s .chart{height:36px;margin-top:10px}.s .bar{width:4px}.s .axis{display:none}
.sitting{text-align:right;white-space:nowrap;line-height:1}
.sitting small{display:block;font-size:11px;letter-spacing:.5px;margin-bottom:2px}
.sitting b{font-size:35px;font-weight:700;letter-spacing:-1px;font-variant-numeric:tabular-nums}
.sitting span{font-size:13px;margin-left:4px;opacity:.9}
.clear .sitting b{text-shadow:0 2px 4px #000b,0 0 2px #0008}
.legend{display:flex;gap:15px;margin:12px 0 20px;color:#adb2b7;font-size:11px}.legend i{display:inline-block;width:7px;height:7px;border-radius:50%;margin-right:5px}
.app{margin:10px 0 5px;font-size:13px;gap:9px}.app span{margin-right:auto}.app b{font-weight:400;color:#c0c5ca}.icon{width:23px;height:23px;display:grid;place-items:center;border-radius:7px;font-style:normal;font-weight:600;color:white}.m aside{border-left:1px solid #303135;padding-left:17px;display:grid;align-content:space-between}.m .app{margin:0}.m .app b{font-size:12px;color:white}
footer{border-top:1px solid #ffffff12;padding-top:14px;margin-top:18px;color:#a5aaae;font-size:12px}footer b{color:white;font-weight:500;margin-left:9px;font-size:14px}

article{box-shadow:none;border-radius:0;border:1px solid transparent}
article.clear{background:transparent!important;text-shadow:0 1px 3px #000,0 0 2px #000}
.clear :is(small,.num em,.legend,.axis,.app b,footer){color:#fff}
.clear .chart{background:none;border-bottom:1px solid #566273}
.clear .track{background:#526074}
.clear footer,.clear aside{border-color:#526074}
.clear .icon{filter:drop-shadow(0 1px 1px #000)}
:host(#live-card) article:not(.custom){width:100vw;height:100vh}
.l{height:508px;display:flex;flex-direction:column}
.l footer{margin-top:auto}
.app span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0}
.icon,.app b{flex-shrink:0}
.m aside{grid-auto-rows:25px}
.m .app{justify-content:start}
.m .app b{margin-left:auto}
.m .icon{flex-shrink:0}
.m{grid-template-columns:1fr 108px}
.bar i{max-height:100%}
.l .app{min-height:23px}
.light{color:#142334;border-color:#17283a22}
.light :is(small,.num em,.axis,.legend,.app b,footer,footer b){color:#354860}
.light .track{background:#17283a21}
.light .chart{background:repeating-linear-gradient(to bottom,#17283a18 0 1px,transparent 1px 50%)}
.light :is(footer,aside){border-color:#17283a22}
.l .chart{height:86px;margin-top:16px}
.l .legend{margin-bottom:10px}
footer.row{padding-top:9px;display:grid;grid-template-columns:1.4fr 1fr 1fr;text-align:center;white-space:nowrap}
footer span:first-child b{font-size:12px;line-height:19px}
footer span+span{border-left:1px solid #8796ab50}
footer b{display:block;margin:3px 0 0;font-variant-numeric:tabular-nums}
footer .due,footer .due b{color:#ffab54}
.light footer .due,.light footer .due b{color:#b74900}
.caption{display:flex;justify-content:space-between;gap:4px;margin-top:4px}
.m .chart{height:57px;margin-top:6px}
.s .chart{margin-top:6px}
.icon{object-fit:contain}
:host-context(html:lang(en)) .sitting small{font-size:11px}
:host-context(html:lang(en)) footer span{font-size:10px}
:host-context(html:lang(en)) .legend{font-size:10px;gap:6px}
:host-context(html:lang(en)) .caption{font-size:10px}
article.custom{display:flex;flex-direction:column;width:394px!important;height:auto!important;min-height:98px;padding:20px 22px;gap:17px;border-radius:26px;overflow:hidden}
.custom.locked{cursor:default}
.custom .chart,.custom .legend,.custom footer,.custom .app{margin-top:0}
.custom .legend{margin:10px 0 0}
.custom .app:not(:first-child){margin-top:10px}
.custom .app span{flex:1}
.custom .sitting b{font-size:32px}
.custom .num{font-size:33px}
.custom .caption{margin:2px 0 0}
.custom footer.row{margin:0;white-space:normal;gap:8px 0}
.custom footer b{font-size:15px;line-height:20px}
.custom footer span{padding:0 3px}
.custom footer span.goal b{font-size:12px}
.custom:has(footer:only-child){justify-content:center}
.custom footer:only-child{border:0;padding:0}
.custom .title-only{display:flex;align-items:center;justify-content:space-between}
.custom.clear{border-color:transparent}
</style>`
const cardActions=['主题','透明度','主指标']
function cardMenuLabels(opts){
 for(const b of document.querySelectorAll('[data-card-action]')){
   const key=b.dataset.cardAction
   b.textContent=opts?.[key] ? opts[key]+(key==='透明度'?'%':'') : key
   b.hidden=!opts || (key==='透明度' && opts.主题==='全透明')
   b.title='切换'+key
 }
}
function drawLiveCard(mode,d){
  liveCard.hidden=!d
  document.getElementById('widget').style.display=d?'none':''
  cardMenuLabels(d?.options)
  if(!d)return
  const custom=mode==='自定义'
  liveCard.classList.toggle('pywebview-drag-region',!(custom&&d.options.layout.locked))
  if(custom){
    const {width,height}=renderCard(panel,mode,d)
    return window.pywebview.api.fit_custom(width,height)
  }
  renderCard(panel,mode,d)
}
function renderCard(panel,mode,d){
const opts=d.options||{}
const metric=opts.主指标||'屏幕时间'
const indexMetric=['屏幕时间','学习时间','工作时间'].indexOf(metric)
const current=[d.total,d.study,d.work][indexMetric]
const prev=d.previous?.[indexMetric]
const delta=Math.round((current-prev)/60)
const compare=!d.previous?.[0]?'昨日无记录':delta===0?'与昨日持平':'较昨日'+(delta>0?'+':'−')+Math.abs(delta)+'分'
const remaining=d.limit-d.rest.sit_s
const due=!!d.limit && !d.rest.stale && remaining<=0
const minutes=n=>n+'分钟'
const restLabel=!d.limit?'休息提醒':due?(remaining===0?'休息提醒':'已超时'):'距下次休息'
const rest=!d.limit?'已关闭':d.rest.stale?'—':remaining>0?minutes(Math.ceil(remaining/60)):
  remaining===0?'该休息了':remaining>-60?'不足1分钟':minutes(Math.floor(-remaining/60))
const light=opts.主题==='浅色'
const bg=light?'246 249 255':opts.主题==='深蓝'?'13 32 58':'21 22 24'
const colors=['#3982ff','#12b3af','#ef942d','#515563']
const fmt=t=>Math.floor(t/3600)+'<em>时</em>'+String(Math.floor(t/60)%60).padStart(2,'0')+'<em>分</em>'
const short=t=>(t>=3600?Math.floor(t/3600)+'时':'')+(t>=3600&&Math.floor(t/60)%60===0?'':Math.floor(t/60)%60+'分')
const pct=d.goal?Math.round(100*d.study/d.goal):0
const esc=t=>t.replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
const start=Math.max(0,Math.min(10,d.hours.findIndex(a=>a.some(Boolean))))
const chart='<div class="chart">'+d.hours.slice(start).map((h,i)=>'<div class="bar" title="'+(start+i)+'点 · '+short(h.reduce((a,b)=>a+b,0))+'">'+h.map((s,j)=>s?'<i style="height:'+s/36+'%;background:'+colors[j]+'"></i>':'').join('')+'</div>').join('')+'</div><div class="row axis">'+[start,Math.round((start+24)/2),24].map(h=>'<span>'+h+':00</span>').join('')+'</div>'
const status=d.timerStatus||'idle', en=window.ttLanguage==='en'
const hint=({idle:en?'Focus for 25 minutes':'专注 25 分钟',running:en?'Pause timer':'暂停计时',paused:en?'Resume timer':'继续计时'})[status]+(en?' · Right-click for presets':' · 右键选时长')
const symbol=status==='running'?'<path d="M9 6v12M15 6v12" stroke-width="3"/>':status==='paused'?'<path d="M7 5v14l11-7z" fill="currentColor"/>':'<circle cx="12" cy="14" r="8"/><path d="M10 2h4m-2 0v4m6 2 2-2m-8 8 3-4"/>'
const timerButton='<button type="button" class="logo '+status+'" aria-label="'+hint+'" title="'+hint+'"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'+symbol+'</svg></button>'
const num='<div class="num">'+fmt(current)+'</div>',title='<div class="left">'+timerButton+num+'</div>'
function apps(full){return d.apps.map(([app,s],j)=>{
 const label=esc(app.replace(/\.exe$/i,'').replace(/^msedge$/i,'Microsoft Edge').replace(/^explorer$/i,'文件资源管理器'))
 const icon=d.icons?.[app]?'<img class="icon" src="'+d.icons[app]+'" alt="" title="'+label+'">':'<i class="icon" style="background:'+['#109d81','#1678c9','#d59b32','#865ddd'][j]+'" title="'+label+'">'+esc(Array.from(app)[0])+'</i>'
 return '<div class="app">'+icon+(full?'<span>'+label+'</span>':'')+'<b>'+short(s)+'</b></div>'+(full?'<div class="track"><i style="width:'+100*s/d.total+'%"></i></div>':'')
}).join('')}
const elapsed=d.rest.stale?'—':String(Math.floor(d.rest.sit_s/60))
const sitting='<div class="sitting"><small>当前连坐</small><b>'+elapsed+'</b><span>分钟</span></div>'
const study=short(d.study)+(d.goal?' / '+short(d.goal):'')
const focus=d.focus?(window.ttLanguage==='en'?'Focus '+d.focus.count+' · '+Math.floor(d.focus.ms/60000)+'m':'专注 '+d.focus.count+' 轮 · '+Math.floor(d.focus.ms/60000)+' 分'):''
const cards=[timerButton+'<small>今日'+metric+'</small>'+num+'<div class="track"><i style="width:'+pct+'%"></i></div><small>'+(focus||'学习 '+short(d.study)+(d.goal?' · '+pct+'%':''))+'</small>'+chart,
'<div>'+title+'<small class="caption">'+(focus||metric+'<span>'+compare+'</span>')+'</small>'+chart+'</div><aside>'+apps(false)+'</aside>',
'<div class="row">'+title+sitting+'</div><small class="caption"><span>'+metric+' · '+compare+'</span><span>'+focus+'</span></small>'+chart+'<div class="legend">'+['学习','工作','娱乐','其他'].map((v,i)=>'<span><i style="background:'+colors[i]+'"></i>'+v+'</span>').join('')+'</div>'+apps(true)+'<footer class="row"><span>'+(d.goal?'学习目标':'今日学习')+'<b>'+study+'</b></span><span class="'+(due?'due':'')+'">'+restLabel+'<b>'+rest+'</b></span><span>今日休息<b>'+d.rest.breaks+'次</b></span></footer>']

  const index=['小号','中号','大号'].indexOf(mode)
  let content=cards[index],style='',extra='',alpha=opts.透明度??96
  if(mode==='自定义'){
    const opt=opts.layout,has=k=>opt.fields.includes(k),tr=(a,b)=>en?b:a
    const foot=[]
    function item(key,label,value){
      if(has(key))foot.push('<span class="'+key+'">'+label+'<b>'+value+'</b></span>')
    }
    item('focus',tr('今日专注','Focus'),d.focus?short(d.focus.ms/1000):'—')
    item('rounds',tr('完成番茄','Rounds'),d.focus?d.focus.count+tr(' 个',''):'—')
    item('goal',tr('学习目标','Study goal'),d.goal?study:tr('未设置','Not set'))
    item('breaks',tr('今日休息','Breaks'),d.rest.stale?'—':d.rest.breaks+tr(' 次',''))
    const header=has('screen')||has('sitting')
    content=(header?'<div class="row">'+(has('screen')?'<div>'+title+'<small class="caption">'+tr('屏幕时间','Screen time')+'</small></div>':timerButton)+(has('sitting')?sitting:'')+'</div>':'')+
      (has('chart')?'<div>'+chart+'<div class="legend">'+['学习','工作','娱乐','其他'].map((v,i)=>'<span><i style="background:'+colors[i]+'"></i>'+v+'</span>').join('')+'</div></div>':'')+
      (has('apps')?'<div>'+(apps(true)||'<small>'+tr('暂无应用记录','No app activity')+'</small>')+'</div>':'')+
      (foot.length?'<footer class="row" style="grid-template-columns:repeat('+foot.length+',minmax(0,1fr))">'+foot.join('')+'</footer>':'')
    style='zoom:'+opt.scale/100+';'
    extra=' custom'+(opt.locked?' locked':'')
    alpha=opt.opacity
  }
  const markup=cardStyle+'<article style="'+style+'background:rgb('+bg+' / '+alpha+'%)" class="'+(index<0?'l':'sml'[index])+extra+(light?' light':'')+(opts.主题==='全透明'||alpha===0?' clear':'')+'">'+content+'</article>'
  if(markup!==panel.lastMarkup){panel.innerHTML=markup;window.ttLocalize?.(panel);panel.lastMarkup=markup}
  if(index<0){
    const rect=panel.querySelector('article').getBoundingClientRect()
    return {width:Math.round(rect.width),height:Math.ceil(rect.height)}
  }
}
if(liveCard)liveCard.ondblclick=()=>window.pywebview.api.open_main()
