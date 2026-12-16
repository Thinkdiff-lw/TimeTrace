window.setupWork=({$,button,options,clock,seconds,local,api,run,on,dialog,revise,locate})=>{
  const call=(op,p={})=>api('work',{...p,op})
  const host=$('view-work')
  const val=id=>$(id).value
  const stamp=t=>local(t).slice(0,16).replace('T',' ')
  const show=ms=>ms<60000?seconds(ms):Math.floor(ms/60000)+' 分 '+seconds(ms%60000)
  const input=(id,type='text',value='')=>'<input id="'+id+'" type="'+type+'" value="'+esc(value)+'">'
  const select=(id,list)=>'<select id="'+id+'">'+options(list)+'</select>'
  const btn=(action,label,id='')=>'<button data-do="'+action+'" data-ref="'+esc(id)+'">'+esc(label)+'</button>'
  const submit=(id,label)=>'<button id="'+id+'" class="wk-primary">'+label+'</button>'
  const lines=html=>'<div class="wk-row">'+html+'</div>'
  const empty='<p class="set-tip">暂无记录</p>'
  let tab='番茄钟',state,generation=0,started=0
  const tr=(cn,en)=>window.ttLanguage==='en'?en:cn
  host.innerHTML=button('wk-back','← 返回设置')+'<section class="tt-panel" id="wk-body"></section>'
  on('wk-back',()=>showView(tab==='补录'?'calendar':'settings'))
  $('wk-back').hidden=true
  const body=$('wk-body')
  const read=()=>call('read',{date:dateInput.value,tab})
  function open(t){
    tab=t==='补录'?'补录':'番茄钟'
    showView('work')
    $('wk-back').hidden=tab!=='补录'
    if(tab==='补录'){
      document.querySelector('.date-controls').hidden=false
      document.querySelector('[data-view=work]').classList.remove('active')
      document.querySelector('[data-view=work]').removeAttribute('aria-current')
      document.querySelector('[data-view=calendar]').classList.add('active')
      document.querySelector('[data-view=calendar]').setAttribute('aria-current','page')
    }
    $('view-title').textContent=tab==='补录'?tr('补录','Offline activity'):tr('番茄钟','Pomodoro')
    $('wk-back').textContent=tab==='补录'?tr('← 返回时间轴','← Timeline'):tr('← 返回设置','← Settings')
  }
  window.openWork=open
  window.workRefresh=run(async()=>{
    const n=++generation
    if(currentView!=='work')return
    if(!state)body.textContent='读取中…'
    const data=tab==='番茄钟'?await call('pulse',{stats:true}):await read()
    if(tab==='番茄钟')data.prefs=await window.pywebview.api.timer_preferences()
    if(n!==generation||currentView!=='work')return
    state=data;started=performance.now()
    render()
  })
  const refresh=async()=>{await load(dateInput.value)}
  const save=async(op,p)=>{await call(op,p);await refresh()}
  const times=(a,b)=>'开始 '+input('from','datetime-local',local(a).slice(0,16))+' 结束 '+input('to','datetime-local',local(b).slice(0,16))
  const period=v=>({start:Date.parse(v.from),end:Date.parse(v.to)})
  const summary=(label,ms)=>'<span>'+label+' <b>'+show(ms)+'</b></span>'
  function showFocus(focus){
    if(!focus||!$('pomo-today'))return
    const m=Math.floor(focus.ms/60000), seconds=Math.floor(focus.ms/1000)%60
    $('pomo-today').textContent=tr('今日完成 '+focus.count+' 轮   ·   专注 '+m+' 分 '+seconds+' 秒',
      'Today · '+focus.count+' completed · '+m+'m '+seconds+'s focused')
  }
  function render(){
    const s=state
    if(tab==='补录'){
      body.innerHTML=submit('wk-add','添加离线活动')+'<label><input type="checkbox" id="wk-prompt" '+(s.prompt?'checked':'')+'>离开 30 分钟后提示</label>'+
        lines(summary('电脑有效',s.computer)+summary('全天活动区间并集',s.union))+
        '<p>用途合计（含补录） '+Object.entries(s.personal).map(([k,v])=>esc(k)+' '+show(v)).join('　')+'</p>'+
        (s.offline.map(r=>lines(stamp(r.start)+' 至 '+stamp(r.end)+' · '+esc(r.category+' '+r.note)+' '+show(r.active_ms)+btn('offline','撤销整次补录',r.id))).join('')||empty)
      on('wk-add',()=>addOffline())
      $('wk-prompt').onchange=run(()=>call('prompt',{value:$('wk-prompt').checked}))
    }
    if(tab==='番茄钟'){
      const t=s.timer
      if(!t&&$('work-min')){showFocus(s.focus);return}
      body.innerHTML='<div class="pomo"><small id="pomo-today"></small><h2 id="wk-clock"></h2>'+
        (t?btn('timer',t.running?'暂停':'继续',t.running?'暂停':'继续')+
          button('pomo-show',tr('显示小窗','Show timer'))+btn('timer','提前结束','结束'):
          '<div class="pomo-presets">'+[15,25,45,60].map(n=>btn('preset',n+tr(' 分钟',' min'),n)).join('')+'</div>'+
          '<div><label>'+tr('专注','Focus')+input('work-min','number',25)+tr('分钟','min')+'</label>'+btn('timer','开始','开始')+'</div>'+
          '<div><label>'+tr('休息','Break')+input('rest-min','number',5)+tr('分钟','min')+'</label>'+btn('timer',tr('开始休息','Start break'),'休息')+'</div>')+
        '<div class="pomo-style"><label>'+tr('小窗主题','Timer theme')+' <select id="pomo-theme">'+
        ['black','white','blue'].map((v,i)=>'<option value="'+v+'">'+tr(['黑色','白色','深海蓝'][i],['Black','White','Ocean blue'][i])+'</option>').join('')+
        '</select></label><label><input type="checkbox" id="pomo-lock"> '+tr('锁定位置','Lock position')+'</label></div>'+
        '<label class="pomo-card"><input id="pomo-card" type="checkbox"> '+tr('在桌面卡片显示今日专注','Show focus on desktop card')+'</label>'+
        '<p>'+tr('左侧小窗可暂停、继续或修改时间。点 × 隐藏，倒计时继续。','Pause, resume or edit the timer on the left. × hides it without stopping.')+'</p></div>'
      function sync(prefs){
        s.prefs=prefs
        $('pomo-theme').value=prefs.theme
        $('pomo-lock').checked=prefs.locked
        $('pomo-card').checked=prefs.card
      }
      $('pomo-today').title=tr('只统计专注倒计时，暂停和休息不计时。提前结束保留时长，完整到时才计一轮。','Pauses and breaks are excluded. Ending early keeps elapsed time but does not count as a completed round.')
      showFocus(s.focus)
      sync(s.prefs)
      if(!t){
        $('work-min').oninput=()=>body.querySelectorAll('[data-do=preset]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.ref===$('work-min').value))
        $('work-min').oninput()
      }
      const update=run(async(key,value)=>{
        try{sync(await window.pywebview.api.timer_preferences(key,value))}
        catch(e){sync(s.prefs);throw e}
      })
      $('pomo-theme').onchange=e=>update('theme',e.target.value)
      $('pomo-card').onchange=e=>update('card',e.target.checked)
      $('pomo-lock').onchange=e=>update('locked',e.target.checked)
      if(t)on('pomo-show',()=>window.pywebview.api.show_pomodoro())
      tick()
    }
  }
  function tick(){
    if(document.hidden||window.hostHidden||currentView!=='work'||!$('wk-clock'))return
    const t=state.timer
    const left=t?Math.max(0,Math.ceil((t.left-(t.running?state.now+performance.now()-started-t.since:0))/1000)):0
    $('wk-clock').textContent=t?(t.kind==='休息'?'休息 ':'专注 ')+Math.floor(left/60)+':'+String(left%60).padStart(2,'0')+(t.running?'':' · 已暂停'):'准备开始'
  }
  visibleInterval(tick,500)
  let checking=false
  const pulse=run(async()=>{
    if(document.hidden||window.hostHidden||checking||document.querySelector('dialog'))return
    checking=true
    try{
      const p=await call('pulse',{stats:currentView==='work'&&tab==='番茄钟'})
      if(currentView==='work'&&tab==='番茄钟'&&state&&$('wk-clock')){
        const changed=state.timer?.running!==p.timer?.running||state.timer?.id!==p.timer?.id
        state.timer=p.timer;state.now=p.now;started=performance.now()
        if(p.focus){state.focus=p.focus;showFocus(p.focus)}
        if(changed)render()
      }
      if(p.candidate&&!document.querySelector('dialog')){
        const [a,b]=p.candidate
        const reply=await dialog('是否补录离开期间的活动？',stamp(a)+' 至 '+stamp(b)+'<p>取消将忽略本次。可在时间轴的补录页关闭提示。</p>','预填')
        await call('dismiss',{range:p.candidate})
        if(reply){state=await read();await addOffline(a,b)}
      }
    }finally{checking=false}
  })
  visibleInterval(()=>{if(currentView==='work'&&tab==='番茄钟')pulse()},1500)
  window.refreshPomodoro=pulse
  visibleInterval(pulse,30000)
  document.addEventListener('visibilitychange',pulse)
  async function addOffline(a,b){
    b=b||Math.min(Date.now(),new Date(dateInput.value+'T18:00').getTime())
    const v=await dialog('补录 · 不改变电脑时间',times(a||b-45*60000,b)+'<p>用途 '+input('category','text','阅读')+'</p>备注 '+input('note'),'预览')
    if(!v)return
    const p={...v,task:'',...period(v)},r=await call('offline',p)
    if(await dialog(r.added<r.span?'存在重叠 · 仅保存空白部分':'确认补录','新增 '+show(r.added)+'<p>'+r.ranges.map(([l,h])=>stamp(l)+' 至 '+stamp(h)).join('<br>')+'</p>','确认保存'))await save('offline',{...p,token:r.token})
  }
  host.onclick=run(async e=>{
    const {do:op,ref}=e.target.dataset
    if(!op)return
    if(op==='preset'){
      $('work-min').value=ref
      $('work-min').oninput()
      return
    }
    if(op==='timer'){
      const begin=ref==='开始'||ref==='休息'
      const minutes=begin?Number($(ref==='开始'?'work-min':'rest-min').value):0
      if(begin&&(!Number.isInteger(minutes)||minutes<1||minutes>1440))throw Error(tr('请输入 1–1440 分钟','Enter 1–1440 minutes'))
      await call('timer',{action:ref,minutes,timer_id:state.timer?.id||''})
      if(begin)await window.pywebview.api.show_pomodoro()
      return window.workRefresh()
    }
    if(await dialog(e.target.textContent,'确认后将重新计算相关统计。'))await save('void',{kind:op,id:ref})
  })
  $('rv-layout').insertAdjacentHTML('afterend',button('wk-offline','添加活动'))
  on('wk-offline',()=>open('补录'))
  $('tt-restore').insertAdjacentHTML('afterend',button('wk-migrate','整机迁移')+button('wk-import','合并设备备份')+button('wk-undo','撤销最近合并'))
  on('wk-migrate',async()=>{
    const r=await api('restore');if(!r)return
    if(await dialog('整机迁移 · 下次启动替换','当前 '+r.current[0]+' 条 → 备份 '+r.target[0]+' 条，备份时间 '+esc(r.date)+'。请确认来源可信。启动时自动备份现状，保留本机组件位置、快捷键和导出目录。','安排迁移')){
      await api('pending',{...r,migrate:true});toast('已安排，下次从托盘退出并启动源码版后生效')
    }
  })
  on('wk-import',async()=>{
    const v=await api('import');if(!v)return
    const ok=await dialog('设备 '+esc(v.device),'按本机时区合并电脑明细。仅导入无冲突记录，重叠保留本机。原设备完整记录留在备份。'+(v.legacy?'旧库无设备标识，请核对是否为重复副本。':'')+
      '<p>新增 '+v.added+' 条 · '+show(v.ms)+' · 重复 '+v.duplicates+' · 跳过 '+v.blocked+' · 重叠 '+v.conflicts+'</p>'+v.examples.map(([a,b])=>stamp(a)+' 至 '+stamp(b)).join('<br>'),'备份后合并')
    if(ok&&v.added){const r=await api('merge',v);toast('已合并 '+r.added+' 条');await refresh()}
  })
  on('wk-undo',async()=>{
    const v=await api('unmerge')
    if(await dialog('撤销最近合并',esc(v.device)+' · '+v.count+' 条')){await api('unmerge',{token:v.id});await refresh()}
  })
  if(currentView==='work')window.workRefresh()
}
