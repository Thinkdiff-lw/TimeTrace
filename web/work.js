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
  host.innerHTML=button('wk-back',tr('← 返回时间轴','← Timeline'))+'<section class="tt-panel" id="wk-body"></section>'
  on('wk-back',()=>showView('calendar'))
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
  }
  window.openWork=open
  window.workRefresh=run(async()=>{
    const n=++generation
    if(currentView!=='work')return
    if(!state)body.textContent='读取中…'
    const data=tab==='番茄钟'?await call('pulse',{stats:true,hourly:true}):await read()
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
  const modes=[
    {label:tr('专注','Focus'),minutes:25,presets:[15,25,45,60]},
    {label:tr('短休息','Short break'),minutes:5,presets:[3,5,10]},
    {label:tr('长休息','Long break'),minutes:15,presets:[15,20,30]}
  ]
  let mode=0
  const minuteUnit=tr(' 分钟',' min')
  function showFocus(focus){
    if(!focus||!$('pomo-today'))return
    const minutes=Math.floor(focus.ms/60000)
    const hours=Math.floor(minutes/60)
    $('focus-total').textContent=(hours?hours+tr(' 小时 ',' h '):'')+minutes%60+minuteUnit
    $('focus-count').textContent=focus.count+tr(' 轮',' rounds')
    const chart=$('focus-bars')
    if(!focus.hourly)return
    const values=focus.hourly.map(ms=>Math.round(ms/1000))
    const key=focus.start+':'+values.join(',')
    if(chart.dataset.key===key)return
    chart.dataset.key=key
    const ceiling=Math.max(30,Math.ceil(Math.max(...values)/900)*15)
    $('focus-max').textContent=ceiling+minuteUnit
    $('focus-mid').textContent=ceiling/2+minuteUnit
    chart.innerHTML=values.map((seconds,index)=>{
      const time=clock(focus.start+index*3600000).slice(0,5)
      const label=time+' · '+Math.floor(seconds/60)+minuteUnit+' '+seconds%60+tr(' 秒',' s')
      return `<div title="${label}" aria-label="${label}" role="img">
        <i style="height:${seconds/(ceiling*60)*100}%"></i>
        ${index%4===0?'<small>'+time+'</small>':''}
      </div>`
    }).join('')
  }
  function idleControls(){
    const current=modes[mode]
    return `<div class="pomo-presets">
      ${current.presets.map(n=>btn('preset',n+minuteUnit,n)).join('')}
      <label>${input(mode?'rest-min':'work-min','number',current.minutes)}${minuteUnit}</label>
    </div>
    <div class="pomo-actions">
      ${mode?btn('timer',tr('开始休息','Start break'),'休息'):btn('timer',tr('开始专注','Start focus'),'开始')}
      <button type="button" popovertarget="pomo-options">${tr('桌面计时器','Desktop timer')}</button>
    </div>`
  }
  function dial(){
    return `<div class="pomo-dial">
      <svg viewBox="0 0 240 240" aria-hidden="true">
        <circle cx="120" cy="120" r="113"/>
        <circle id="focus-progress" cx="120" cy="120" r="113" pathLength="100" transform="rotate(-90 120 120)"/>
        ${Array.from({length:60},(_,n)=>`<path transform="rotate(${n*6} 120 120)" d="M120 20v${n%5?5:11}"/>`).join('')}
      </svg>
      <h2 id="wk-clock"></h2>
    </div>`
  }
  function render(force=false){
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
      if(!force&&!t&&body.querySelector('.pomo-presets')){showFocus(s.focus);return}
      const header=t
        ? '<strong class="pomo-status">'+(t.kind==='休息'?tr('休息','Break'):tr('专注','Focus'))+(t.running?'':tr(' · 已暂停',' · Paused'))+'</strong>'
        : '<div class="pomo-modes">'+modes.map((item,i)=>btn('mode',item.label,i)).join('')+'</div>'
      const controls=t
        ? '<div class="pomo-actions">'+btn('timer',t.running?tr('暂停','Pause'):tr('继续','Resume'),t.running?'暂停':'继续')+
          button('pomo-show',tr('显示小窗','Show timer'))+btn('timer',tr('提前结束','End early'),'结束')+
          '<button type="button" popovertarget="pomo-options">'+tr('桌面计时器','Desktop timer')+'</button></div>'
        : idleControls()
      body.innerHTML=`<div class="pomo">
        ${header}${dial()}${controls}
        <section id="pomo-today">
          <div class="focus-totals">
            <div>${tr('今日专注','Today')}<b id="focus-total"></b></div>
            <div>${tr('完成','Completed')}<b id="focus-count"></b></div>
          </div>
          <div class="focus-chart">
            <div class="focus-scale"><span id="focus-max"></span><span id="focus-mid"></span><span>0</span></div>
            <div id="focus-bars"></div>
          </div>
        </section>
        <section id="pomo-options" popover>
          <button type="button" popovertarget="pomo-options" popovertargetaction="hide" aria-label="${tr('关闭','Close')}">×</button>
          <strong>${tr('桌面计时器','Desktop timer')}</strong>`+
        '<div class="pomo-style"><label>'+tr('小窗主题','Timer theme')+' <select id="pomo-theme">'+
        ['black','white','blue'].map((v,i)=>'<option value="'+v+'">'+tr(['黑色','白色','深海蓝'][i],['Black','White','Ocean blue'][i])+'</option>').join('')+
        '</select></label><label><input type="checkbox" id="pomo-lock"> '+tr('锁定位置','Lock position')+'</label></div>'+
        '<label class="pomo-card"><input id="pomo-card" type="checkbox"> '+tr('在桌面卡片显示今日专注','Show focus on desktop card')+'</label>'+
        '<p>'+tr('左侧小窗可暂停、继续或修改时间。点 × 隐藏，倒计时继续。','Pause, resume or edit the timer on the left. × hides it without stopping.')+'</p></section></div>'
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
        body.querySelectorAll('[data-do=mode]').forEach(b=>b.setAttribute('aria-pressed',Number(b.dataset.ref)===mode))
        const field=$(mode?'rest-min':'work-min')
        field.min=1
        field.max=1440
        field.setAttribute('aria-label',modes[mode].label+minuteUnit)
        field.oninput=()=>{
          modes[mode].minutes=field.value
          body.querySelectorAll('[data-do=preset]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.ref===field.value))
          tick()
        }
        field.oninput()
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
    const elapsed=t?.running?Math.max(0,state.now+performance.now()-started-t.since):0
    const remaining=t?Math.max(0,t.left-elapsed):Math.min(1440,Math.max(0,Number(modes[mode].minutes)))*60000
    const left=Math.ceil(remaining/1000)
    const display=[Math.floor(left/60),left%60].map(n=>String(n).padStart(2,'0')).join(':')
    if($('wk-clock').textContent!==display)$('wk-clock').textContent=display
    const progress=t?remaining/(t.duration||t.left||1):remaining/3600000
    $('focus-progress').style.strokeDasharray=Math.min(100,progress*100)+' 100'
  }
  visibleInterval(tick,500)
  let checking=false
  const pulse=run(async()=>{
    if(document.hidden||window.hostHidden||checking||document.querySelector('dialog'))return
    checking=true
    try{
      const p=await call('pulse',{hourly:true,stats:currentView==='work'&&tab==='番茄钟'})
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
    if(op==='mode'){
      mode=Number(ref)
      render(true)
      body.querySelector('[data-do=mode][aria-pressed=true]').focus()
      return
    }
    if(op==='preset'){
      const field=$(mode?'rest-min':'work-min')
      field.value=ref
      field.oninput()
      return
    }
    if(op==='timer'){
      const begin=ref==='开始'||ref==='休息'
      const minutes=begin?Number(modes[mode].minutes):0
      if(begin&&(!Number.isInteger(minutes)||minutes<1||minutes>1440))throw Error(tr('请输入 1–1440 分钟','Enter 1–1440 minutes'))
      await call('timer',{action:ref,minutes,timer_id:state.timer?.id||''})
      if(begin)await window.pywebview.api.show_pomodoro()
      return window.workRefresh()
    }
    if(await dialog(e.target.textContent,'确认后将重新计算相关统计。'))await save('void',{kind:op,id:ref})
  })
  $('rv-layout').insertAdjacentHTML('afterend',button('wk-offline','添加活动'))
  on('wk-offline',()=>open('补录'))
  const transferTitle=tr('换电脑与合并记录','Move or combine records')
  $('tt-restore').insertAdjacentHTML('afterend',`
    <section class="transfer-tools">
      <strong>${transferTitle}</strong>
      <p>${tr('旧电脑导出 ZIP 文件，新电脑直接导入。可合并两台电脑的记录，也可用旧电脑的数据替换本机。','Export a ZIP on the old PC and import it on the new PC. Combine records or replace local data.')}</p>
      <div>${button('wk-pack',tr('导出迁移包','Export ZIP'))}${button('wk-open',tr('导入迁移包','Import ZIP'))}${button('wk-undo',tr('撤销最近合并','Undo last merge'))}</div>
      <small>${tr('迁移包未加密，含私密记录和设置。只导入自己信任的文件，校验副本会保留在本机。','ZIP files contain unencrypted private records and settings. Import trusted files only. Verified copies stay on this PC.')}</small>
      <details><summary>${tr('使用旧版备份文件夹','Use a backup folder')}</summary>
        ${button('wk-import',tr('合并设备备份','Merge records'))}${button('wk-migrate',tr('整机迁移','Replace local data'))}
      </details>
      <div id="wk-result" role="status" translate="no"></div>
    </section>`)
  const when=iso=>esc(iso.replace('T',' '))
  const busy=(id,fn)=>on(id,async()=>{
    const controls=document.querySelectorAll('.transfer-tools button')
    controls.forEach(b=>b.disabled=true)
    $('wk-result').textContent=''
    try{await fn()}finally{controls.forEach(b=>b.disabled=false)}
  })
  const history=()=>{$('tt-refresh').click()}
  async function replaceData(r){
    if(!r)return
    const message='<p>'+tr('备份时间','Backup date')+' · '+when(r.date)+'</p><p>'+tr('本机记录','Local records')+' '+r.current[0]+' → '+r.target[0]+'</p><p>'+show(r.current[1])+' → '+show(r.target[1])+'</p>'+
      tr('本机记录和设置将被替换。先自动备份现状，保留本机窗口位置、快捷键和备份路径。','Records and settings will be replaced after a safety backup. Local window positions, hotkeys and backup location are kept.')
    if(await dialog(tr('整机迁移 · 替换本机数据','Replace local data'),message,tr('备份并重启迁移','Back up and restart'))){
      const restarting=await api('pending',{folder:r.folder,token:r.token,migrate:true,restart:true})
      toast(restarting?tr('正在重启迁移…','Restarting…'):tr('下次启动时迁移','Migration scheduled for next launch'))
    }
  }
  async function mergeData(v){
    if(!v)return
    const metrics=[[tr('新增','New'),v.added],[tr('重复','Duplicates'),v.duplicates],[tr('重叠','Overlaps'),v.conflicts],[tr('其他跳过','Other skipped'),v.blocked]]
    const html='<p>'+tr('预计增加','Time added')+' <b>'+show(v.ms)+'</b></p><div class="transfer-counts">'+metrics.map(([k,n])=>'<span>'+k+' <b>'+n+'</b></span>').join('')+'</div><p>'+
      tr('仅合并电脑使用记录。本机设置不变，时间重叠时保留本机，跳过整条外部记录。','Only activity records are added. Local settings stay unchanged. Any overlapping incoming record is skipped in full.')+'</p>'+
      (v.legacy?tr('旧库没有设备标识，请核对重复记录。','Legacy backup without a device ID. Check for duplicates.'):'')+
      (v.examples.length?'<details><summary>'+tr('查看重叠时段（最多 10 条）','Overlaps (up to 10)')+'</summary>'+v.examples.map(([a,b])=>stamp(a)+' – '+stamp(b)).join('<br>')+'</details>':'')
    const ok=await dialog(tr('合并预览','Merge preview'),html,v.added?tr('备份后合并','Back up and merge'):tr('没有可新增的记录','Nothing to add'))
    if(ok&&v.added){
      const r=await api('merge',{folder:v.folder,token:v.token})
      toast(tr('已合并 '+r.added+' 条','Merged '+r.added+' records'))
      history()
      await refresh()
    }
  }
  busy('wk-pack',async()=>{
    const r=await api('export_package')
    if(!r)return
    $('wk-result').textContent=tr('已导出 ','Exported ')+r.count+tr(' 条',' records')+' · '+(r.size/1048576).toFixed(2)+' MB · '+r.path
    history()
  })
  busy('wk-open',async()=>{
    const r=await api('open_package')
    if(!r)return
    const choice=await dialog(tr('选择导入方式','Choose import mode'),
      '<p>'+when(r.date)+' · '+r.target[0]+tr(' 条',' records')+'</p><select id="transfer-choice"><option value="merge">'+
      tr('合并记录 · 保留本机数据','Merge records · keep local data')+'</option><option value="replace">'+
      tr('整机迁移 · 替换本机数据','Full migration · replace local data')+'</option></select>',tr('查看预览','Preview'))
    if(!choice)return
    if(choice['transfer-choice']==='replace')await replaceData(r)
    else await mergeData(await api('preview_merge',{folder:r.folder}))
  })
  busy('wk-migrate',async()=>replaceData(await api('restore')))
  busy('wk-import',async()=>mergeData(await api('import')))
  busy('wk-undo',async()=>{
    const v=await api('unmerge')
    if(await dialog(tr('撤销最近合并','Undo last merge'),stamp(v.stamp)+' · '+v.count+tr(' 条。仅撤销这次导入的记录。',' records. Only this batch is removed.'))){
      await api('unmerge',{token:v.id})
      toast(tr('已撤销合并','Merge undone'))
      await refresh()
    }
  })
  if(currentView==='work')window.workRefresh()
}
