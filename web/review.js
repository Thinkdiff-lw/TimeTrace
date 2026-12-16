window.setupReview=({$,button,options,clock,seconds,local,api,run,on,dialog,revise,reset,locate})=>{
  const query=p=>api('review',{date:dateInput.value,...p})
  const select=(id,items)=>'<select id="'+id+'">'+options(items)+'</select>'
  const pick=id=>$(id).value
  const jump=k=>{followToday=false;dateInput.value=k;showView('today')}
  const weekdays='一二三四五六日'
  let generation=0,config,scroll=0
  const home=$('view-today'),cards=[...home.querySelectorAll(':scope > .sec')]
  // Keep the original layout IDs so older saved orders still work.
  const defaults=[0,1,3,4,5]
  const labels={0:'核心指标',1:'小时分布',3:'应用与网站',4:'目标与分类',5:'久坐'}
  function homeOrder(order=defaults){
    return [...new Set([...order,...defaults])].filter(i=>defaults.includes(i))
  }
  function layout({order,hidden=[]}={}){
    for(const i of homeOrder(order)){
      const card=cards[defaults.indexOf(i)]
      card.hidden=hidden.includes(i)
      home.append(card)
    }
  }
  $('card-controls').insertAdjacentHTML('afterend','<details class="tt-panel" id="today-tools"><summary>首页与采集详情</summary><span id="rv-day"></span>'+button('rv-layout','自定义首页')+button('rv-alias','应用别名')+'</details>')
  on('rv-layout',async()=>{
    const {hidden=[]}=config.home_layout
    const order=homeOrder(config.home_layout.order)
    const answer=dialog('拖动调整顺序，取消勾选可隐藏','<div id="rv-order">'+order.map(i=>'<div draggable="true" data-i="'+i+'">☰ <label><input type="checkbox" '+(hidden.includes(i)?'':'checked')+'>'+labels[i]+'</label></div>').join('')+'</div>'+button('rv-reset','恢复默认'),'保存')
    const box=$('rv-order')
    let drag,next
    box.ondragstart=e=>drag=e.target
    box.ondragover=e=>{e.preventDefault();const t=e.target.closest('[draggable]');if(t&&drag&&drag!==t)t[drag.offsetTop<t.offsetTop?'after':'before'](drag)}

    $('rv-reset').onclick=()=>{next={};box.closest('dialog').close('yes')}
    if(await answer){
      const list=[...box.children]
      next??={order:list.map(x=>+x.dataset.i),hidden:list.filter(x=>!x.querySelector('input').checked).map(x=>+x.dataset.i)}
      await setSetting('home_layout',next)
    }
  })
  on('rv-alias',async()=>{
    const apps=lastData.by_app.map(x=>x.name)
    const v=await dialog('应用别名 · 留空恢复原名',apps.map((a,i)=>'<label>'+esc(a)+' <input maxlength="60" id="alias'+i+'" value="'+esc(window.appAliases[a]||'')+'"></label><br>').join('')||'当天没有应用')
    if(v){const aliases={...window.appAliases};apps.forEach((a,i)=>aliases[a]=v['alias'+i].trim());await setSetting('aliases',aliases)}
  })
  document.addEventListener('keydown',e=>{
    if(e.target.dataset.action==='toggle-domain'&&['Enter',' '].includes(e.key)){e.preventDefault();e.target.click()}
  })
  on('rv-all',()=>{const open=!$('byapp').classList.contains('rv-full');for(const id of ['byapp','bydomain'])$(id).classList.toggle('rv-full',open);$('rv-all').textContent=open?'收起':'查看全部'})
  $('catlegend').onclick=e=>{
    const item=e.target.closest('[data-purpose]')
    if(!item)return
    reset()
    $('tt-category').innerHTML='<option value="">全部用途</option>'+options([...new Set([...CAT_NAMES,item.dataset.purpose])])
    $('tt-category').value=item.dataset.purpose
    showView('records');setMode('find')
  }
  for(const [id,key,field] of [['total'],['g-cat','category','by_category'],['g-app','app','by_app'],['g-web','domain','by_domain']]){
    const el=$(id)
    el.tabIndex=0;el.role='button';el.style.cursor='pointer'
    el.onkeydown=e=>{if(e.key==='Enter')el.click()}
    el.onclick=()=>{reset();$('tt-category').innerHTML='<option value="">全部用途</option>'+options([...new Set([...CAT_NAMES,...lastData.by_category.map(c=>c.name)])]);if(key)$('tt-'+key).value=lastData[field][0]?.name||'';showView('records');setMode('find')}
  }
  const theme=document.createElement('div')
  theme.className='set-row'
  theme.innerHTML='<label class="set-name" for="rv-theme">界面主题</label><select id="rv-theme"><option value="light">浅色</option><option value="dark">深色</option><option value="system">跟随系统</option></select>'
  $('set-autostart').closest('.set-row').before(theme)
  $('view-settings').insertAdjacentHTML('beforeend','<details id="day-settings"><summary>统计日起点</summary><label for="rv-time">每天从几点开始统计</label> <input type="time" required id="rv-time"><p class="set-tip">例如选 04:00，凌晨 4 点前的使用时间计入前一天。修改后可先对比两天的时长。</p></details>')
  const media=matchMedia('(prefers-color-scheme: dark)')
  const appearance=$('rv-theme')
  const activeTheme=()=>document.documentElement.dataset.theme||'light'
  media.onchange=()=>{if(appearance.value==='system')applyTheme(media.matches?'dark':'light',false)}
  appearance.onchange=run(async()=>{
    const automatic=appearance.value==='system'
    if(automatic)media.onchange()
    else applyTheme(appearance.value)
    await setSetting('system_theme',automatic)
  })
  $('theme-toggle').addEventListener('click',run(async()=>{
    const automatic=appearance.value==='system'
    appearance.value=activeTheme()
    if(automatic)await setSetting('system_theme',false)
  }))
  const startTime=$('rv-time')
  startTime.onchange=run(async()=>{
    const minutes=startTime.valueAsNumber/60000
    if(!startTime.validity.valid||minutes===window.dayStart){startTime.value=startTime.defaultValue;return}
    startTime.disabled=true
    try{
      const p={mode:'起点',minutes}
      const rows=await query(p)
      if(await dialog('有效时间 · 原统计 → 新统计',rows.map(([k,a,b])=>k+'　'+seconds(a)+' → '+seconds(b)).join('<br>'),'应用')){
        await query({...p,apply:true})
        window.dayStart=minutes
        startTime.defaultValue=startTime.value
        jump(todayStr());followToday=true
      }
    }finally{startTime.value=startTime.defaultValue;startTime.disabled=false}
  })
  $('view-reports').innerHTML=select('rv-kind',['周','月'])+button('rv-copy','复制文字')+button('rv-save','导出 Markdown')+'<label><input type="checkbox" id="rv-auto">自动保存周报和月报</label><output id="rv-path"></output>'
  let reportBody=''
  const reports=window.setupReports($,run)
  $('rv-auto').onchange=run(()=>setSetting('auto_review',$('rv-auto').checked))
  on('rv-copy',async()=>{await navigator.clipboard.writeText(reportBody);toast(window.ttLanguage==='en'?'Copied':'已复制')})
  on('rv-save',async()=>{$('rv-path').textContent=await query({mode:'报告',kind:pick('rv-kind'),body:reportBody});toast($('rv-path').textContent)})
  $('review-heat').innerHTML='<div class="heat-top"><select id="rv-metric" aria-label="统计用途"></select><div class="heat-toggle" id="rv-mode"><button data-mode="年度" aria-pressed="true">年度日历</button><button data-mode="时段" aria-pressed="false">时段分布</button></div></div><div id="rv-out"></div>'
  let heatMode='年度', heatSpan=30
  $('review-heat').addEventListener('click',e=>{
    const {mode,span}=e.target.dataset
    if(!mode&&!span)return
    if(mode)heatMode=mode
    if(span)heatSpan=Number(span)
    window.reviewRefresh()
  })
  $('view-calendar').insertAdjacentHTML('afterbegin','<div class="story-head"><div id="date-week"></div><div class="story-tools"><div class="heat-toggle" id="story-modes"><button data-scale="活动概览">活动</button><button data-scale="日">日视图</button><button data-scale="周">周视图</button></div><button id="story-add">＋ 补录活动</button></div></div>'+select('rv-scale',['活动概览','日','周'])+'<div id="rv-tools"><div id="session-key"></div>'+select('rv-color',['用途','应用'])+select('rv-tool',['查看','框选改类','拖动边缘'])+button('rv-undo','撤销最近修订')+'<small>滚轮缩放 · Shift 滚动 · 拖动按分钟吸附 · Esc 取消</small></div><div id="rv-story"></div><div id="session-layout"><div id="rv-grid"></div><aside id="session-info"></aside></div><details><summary>短片段与全部明细</summary><div id="rv-list"></div></details>')
  $('rv-scale').hidden=true
  $('story-modes').onclick=e=>{
    if(!e.target.dataset.scale)return
    $('rv-scale').value=e.target.dataset.scale
    window.reviewRefresh()
  }
  $('story-add').onclick=()=>window.openWork('补录')
  $('day-strip').ontoggle=()=>{if($('day-strip').open)timeline.render({date:dateInput.value})}
  on('rv-undo',()=>revise({action:'undo'}))
  function stats(data,mode){
    const out=$('rv-out')
    const year=mode==='年度', dates=new Map(data.rows)
    const en=window.ttLanguage==='en', other=120-heatSpan
    const spanName=n=>en?'Last '+n+' days':'近 '+n+' 天'
    const cutoff=new Date(Date.parse(data.end)-29*86400000).toISOString().slice(0,10)
    const all=data.rows, recent=year?[]:all.filter(([d])=>d>=cutoff)
    if(!year&&heatSpan===30)data={...data,start:cutoff,rows:recent}
    const total=a=>a.reduce((v,n)=>v+n,0)
    const ms=60000, day=86400000, start=Date.parse(data.start), end=Date.parse(data.end)
    const dow=t=>(new Date(t).getUTCDay()+6)%7
    const hour=h=>String(h).padStart(2,'0')+':00'
    const duration=v=>{
      if(v==null)return '—'
      if(v>0&&v<ms)return '不足 1 分钟'
      const n=Math.round(v/ms)
      return Math.floor(n/60)+'<small>小时</small>'+n%60+'<small>分</small>'
    }
    const value=v=>year?duration(v):v==null?'—':(v>0&&v<6000?'不足 0.1':(v/ms).toFixed(1))+'<small>分钟</small>'
    function summarize(rows){
      const days=Array.from(weekdays,(_,i)=>rows.filter(([d])=>dow(d)===i))
      const slots=days.map(g=>Array.from({length:24},(_,h)=>g.length?total(g.map(([,a])=>a[h]))/g.length:null))
      let best=null
      for(let h=0;h<24;h++)slots.forEach((a,i)=>{
        if(a[h]>0&&(!best||a[h]>best.v))best={v:a[h],name:'周'+weekdays[i]+' '+hour(h)}
      })
      return {days,slots,best,avg:rows.length?total(rows.map(([,a])=>total(a)))/rows.length:null}
    }
    const periods=year?null:{30:summarize(recent),90:summarize(all)}
    function comparison(i,h){
      return '<div class="heat-compare">'+[30,90].map(n=>{
        const v=periods[n].slots[i][h], count=periods[n].days[i].length
        const sample=en?count+' '+(count===1?'day':'days'):'样本 '+count+' 天'
        return '<div><span>'+spanName(n)+'</span><small>'+sample+'</small><div><i style="width:'+Math.min(100,v/ms/60*100)+'%"></i></div><span>'+(v==null?'—':value(v))+'</span></div>'
      }).join('')+'</div>'
    }
    const bounds=year?[120,240,360,480]:[5,15,30,45]
    const counts=data.rows.length, sum=total(data.rows.map(([,a])=>total(a)))
    const cols=year?Math.ceil((dow(start)+(end-start)/day+1)/7):24
    const spanButtons=[30,90].map(n=>'<button data-span="'+n+'" aria-pressed="'+(n===heatSpan)+'">'+spanName(n)+'</button>').join('')
    out.innerHTML='<div class="heat-card"><div class="heat-top"><div><h3>'+(year?'每日使用时长':'一周使用规律')+'</h3><small>'+data.start+' — '+data.end+'　·　有记录 '+counts+' 天</small></div>'+
      (year?'':'<div class="heat-toggle">'+spanButtons+'</div>')+'</div><div class="heat-metrics"></div>'+
      '<div class="heat-scroll"><div class="rv-map '+(year?'heat-year':'')+'"></div></div>'+
      '<div class="heat-key"><span>'+(year?'每格一天':'每格为该小时的平均使用分钟数')+' · 虚线表示无记录</span>0 '+
      Array.from({length:6},(_,i)=>'<i style="background:var(--h'+i+')"></i>').join('')+(year?'8 小时以上':'45 分钟以上')+'</div>'+
      '<div id="rv-tip" aria-live="polite"></div></div><p class="set-tip">'+(year?'点击下方日期查看当天记录。':'仅统计已结束且有记录的日期。')+' 悬停预览，点击格子锁定，再点取消。</p>'
    const map=out.querySelector('.rv-map')
    map.style.gridTemplateColumns='36px repeat('+cols+',minmax(0,1fr))'
    let pinned=null,peak=null
    function place(el,row,col){
      el.style.gridArea=row+'/'+col
      map.append(el)
    }
    function label(text,row,col){
      const el=document.createElement('small')
      el.textContent=text
      place(el,row,col)
    }
    function cell(row,col,name,v,series,desc,days,future=false){
      const el=document.createElement('button')
      const level=v===0?0:1+bounds.filter(x=>v>=x*ms).length
      const tip=name+' · '+(future?'未来':v==null?'无记录':fmt(v/1000))+' · '+desc
      el.title=tip
      el.setAttribute('aria-label',tip)
      if(future)el.disabled=true
      else if(v==null)el.className='heat-empty'
      else el.style.background='var(--h'+level+')'
      place(el,row,col)
      const show=()=>{
        map.querySelector('.heat-active')?.classList.remove('heat-active')
        el.classList.add('heat-active')
        const bars=series.map((n,i)=>'<i title="'+(year?hour(i):days[i])+' · '+seconds(n)+'" style="height:'+Math.min(100,Math.max(2,100*n/(60*ms)))+'%"></i>').join('')
        $('rv-tip').innerHTML='<div class="heat-detail"><div><b>'+name+'</b><small>'+desc+'</small></div>'+
          (year?'<div class="heat-bars">'+bars+'</div><strong>'+(v==null?'无记录':value(v))+'</strong>':comparison(row-2,col-2))+'</div>'+
          '<div class="heat-days">'+days.map(k=>'<button data-day="'+k+'">'+k+'</button>').join('')+'</div>'
      }
      el.onmouseenter=()=>{if(!pinned)show()}
      el.addEventListener('focusin',el.onmouseenter)
      el.onclick=()=>{
        pinned=pinned===el?null:el
        show()
      }
      if(v!=null&&(!peak||v>peak.v))peak={name,v,show}
    }
    Array.from(weekdays,(w,i)=>label('周'+w,i+2,1))
    if(year){
      for(let t=start;t<=end;t+=day){
        const k=new Date(t).toISOString().slice(0,10),a=dates.get(k),col=2+Math.floor((dow(start)+(t-start)/day)/7)
        if(k.endsWith('-01'))label(Number(k.slice(5,7))+'月',1,col)
        cell(2+dow(t),col,k,a?total(a):null,a||[],'周'+weekdays[dow(t)]+' · 每小时使用时长',k>data.today?[]:[k],k>data.today)
      }
    }else{
      const groups=periods[heatSpan].days
      for(let h=0;h<24;h++){
        if(h%2===0)label(hour(h),1,h+2)
        groups.forEach((g,i)=>{
          const series=g.map(([,a])=>a[h])
          cell(i+2,h+2,'周'+weekdays[i]+' '+hour(h)+' – '+hour(h+1),periods[heatSpan].slots[i][h],
            series,'样本 '+g.length+' 天 · 累计 '+fmt(total(series)/1000)+(g.length<3?' · 样本偏少':''),g.map(([d])=>d))
        })
      }
    }
    const metric=(k,v)=>'<div><small>'+k+'</small><b>'+v+'</b></div>'
    out.querySelector('.heat-metrics').innerHTML=metric('记录日均',duration(counts?sum/counts:null))+
      metric(year?'使用最多的一天':'最常使用的时段',peak?.v?(year?peak.name.slice(5):peak.name.split(' – ')[0]):'—')+
      metric(year?'单日最高':'高峰时段均值',value(peak?.v))
    if(!year){
      const current=periods[heatSpan], ref=periods[other]
      function delta(a,b){
        if(a==null||b==null)return '—'
        const diff=Math.round((a-b)/ms*10)/10
        return diff===0?(en?'Same':'持平'):(diff>0?'↑ ':'↓ ')+Math.abs(diff)+(en?' min':' 分钟')
      }
      const hints=[delta(current.avg,ref.avg),ref.best?.name||'—',delta(current.best?.v,ref.best?.v)]
      out.querySelectorAll('.heat-metrics>div').forEach((el,i)=>{
        const note=document.createElement('small')
        note.textContent=(i===1?'':en?'vs ':'对比 ')+spanName(other)+' · '+hints[i]
        el.append(note)
      })
      if(recent.length===all.length&&all.length){
        out.querySelector('.heat-top small').append(en?' · Both periods cover the same records':' · 两个周期的记录相同')
      }
    }
    if(peak)peak.show()
    else $('rv-tip').textContent='所选范围暂无记录 · 样本 0 天'
  }
  $('rv-out').onclick=e=>{if(e.target.dataset.day)jump(e.target.dataset.day)}
  let zoom=1
  function overview(day){
    const story=$('rv-story')
    const groups=[]
    const rows=[...day.rows,...day.offline].sort((a,b)=>a.start-b.start)
    const duration=ms=>ms<1000?seconds(ms):fmt(ms/1000)
    const part=t=>{
      const h=new Date(t).getHours()
      return h<6?'凌晨':h<12?'上午':h<18?'下午':'晚上'
    }
    const stamp=t=>clock(t).slice(0,5)
    const sum=items=>items.reduce((n,r)=>n+r.active_ms,0)
    const brief=ms=>ms<60000?duration(ms):Math.floor(ms/3600000)?Math.floor(ms/3600000)+'小时'+(Math.floor(ms/60000)%60?Math.floor(ms/60000)%60+'分':''):Math.floor(ms/60000)+'分钟'
    for(const r of rows){
      let g=groups.at(-1)
      if(!g||r.offline||g.offline||part(r.start)!==part(g.start)||r.start-g.end>=600000||r.start-g.start>=3600000||
          day.events.some(([a,b,state])=>a>=g.end&&b<=r.start&&['暂停','锁屏'].includes(state))){
        g={start:r.start,end:r.end,offline:r.offline,ms:0,rows:[],apps:new Map(),cats:new Map()}
        groups.push(g)
      }
      g.rows.push(r);g.ms+=r.active_ms;g.end=Math.max(g.end,r.end)
      for(const [map,key] of [[g.apps,r.offline?r.note||'手动补录':appLabel(r.app)||'仅统计时长'],[g.cats,r.category]]){
        map.set(key,(map.get(key)||0)+r.active_ms)
      }
    }
    const rank=m=>[...m].sort((a,b)=>b[1]-a[1])
    const total=sum(day.rows),manual=sum(day.offline)
    const seenApps=new Set(day.rows.map(r=>r.app).filter(Boolean))
    const periods=[...new Set(groups.map(g=>part(g.start)))]
    const chips=periods.map(t=>'<button data-period="'+t+'">'+t+'</button>').join('')
    const selected=story.dataset.date===day.date?story.querySelector('[data-period][aria-pressed=true]')?.dataset.period:''
    story.dataset.date=day.date
    const open=new Set([...story.querySelectorAll('details[open]')].map(d=>d.dataset.start))
    const metric=(label,val)=>'<div><small>'+label+'</small><strong>'+val+'</strong></div>'
    story.innerHTML='<div class="story-metrics">'+metric('电脑有效时间',duration(total))+metric('活动段数',groups.length+' 段')+
      metric('使用应用',seenApps.size+' 个')+metric('手动补录',duration(manual))+'</div>'+
      (groups.length?'<div class="story-filter"><button data-period="全部">全部</button>'+chips+'</div>':'<div class="story-none">当天暂无活动记录，试试选择其他日期。</div>')+
      groups.map((g,i)=>{
        const apps=rank(g.apps),primary=rank(g.cats)[0][0],name=apps[0][0]
        const label=part(g.start),color=g.offline?'var(--accent)':catColor(primary,0)
        const title= g.offline?'手动补录':primary==='其他'?name:primary
        const text=apps.slice(0,3).map(([key,v])=>'<span>'+esc(key)+' <em>'+brief(v)+'</em></span>').join('')
        const newPart=!i||label!==part(groups[i-1].start)
        return '<section class="story-block" data-section="'+label+'">'+
          (newPart?'<h3>'+label+'</h3>':'')+
          '<details class="story-item" data-start="'+g.start+'" style="--marker:'+color+'"><summary>'+
          '<time>'+stamp(g.start)+'<small>'+stamp(g.end)+'</small></time><i class="story-dot"></i>'+
          '<div class="story-main"><strong>'+esc(title)+'</strong><div class="story-apps">'+text+(apps.length>3?'<span>另有 '+(apps.length-3)+' 个应用</span>':'')+'</div></div>'+
          '<div class="story-duration"><b>'+brief(g.ms)+'</b><small>'+g.rows.length+' 个片段</small></div><i class="story-caret"></i>'+
          '</summary><div class="story-rows"></div></details></section>'
      }).join('')
    function filter(label){
      for(const b of story.querySelectorAll('[data-period]'))b.setAttribute('aria-pressed',b.dataset.period===label)
      for(const block of story.querySelectorAll('[data-section]'))block.hidden=label!=='全部'&&block.dataset.section!==label
    }
    filter(periods.includes(selected)?selected:'全部')
    const filters=story.querySelector('.story-filter')
    if(filters)filters.onclick=e=>{if(e.target.dataset.period)filter(e.target.dataset.period)}
    story.querySelectorAll('details').forEach((d,i)=>d.ontoggle=()=>{
      const list=d.lastElementChild
      if(!d.open||list.childElementCount)return
      const items=groups[i].rows
      let offset=0
      function more(){
        for(const r of items.slice(offset,offset+40)){
          const b=document.createElement(r.offline?'p':'button')
          b.textContent=clock(r.start)+' – '+clock(r.end)+'　'+(appLabel(r.app)||'仅统计')+' · '+r.category+' · '+duration(r.active_ms)+'　'+(r.title||'')
          if(!r.offline)b.onclick=()=>{showView('records');locate(r)}
          list.append(b)
        }
        offset+=40
        if(offset<items.length){
          const next=document.createElement('button')
          next.textContent='继续展开';next.onclick=()=>{next.remove();more()};list.append(next)
        }
      }
      more()
    })
    for(const d of story.querySelectorAll('details'))if(open.has(d.dataset.start))d.open=true
  }
  const palette=new Map([['工作','#37b679'],['学习','#549df2'],['娱乐','#ffa04a'],['其他','#a18ae0'],['社交','#eb80a5']])
  const tint=k=>palette.get(k)||catColor(k,0)
  const hm=t=>clock(t).slice(0,5)
  const lengthText=ms=>{
    const m=Math.floor(ms/60000)
    return m<1?seconds(ms):(m>=60?Math.floor(m/60)+'小时':'')+(m%60?m%60+'分':'')
  }
  const ranked=m=>[...m].sort((a,b)=>b[1]-a[1])
  function sessions(d,week){
    const groups=[],limit=(week?30:15)*60000
    const stops=d.events.filter(e=>['锁屏','暂停'].includes(e[2]))
    const rows=[...d.rows,...d.offline].sort((a,b)=>a.start-b.start)
    // Look ahead through consecutive apps of the same category to keep the
    // beginning of a longer activity with the correct group.
    const until=[]
    for(let i=rows.length-1;i>=0;i--){
      const r=rows[i],next=rows[i+1]
      until[i]=next&&!next.offline&&r.category===next.category&&next.start-r.end<600000
        ?Math.max(r.end,until[i+1]):r.end
    }
    for(const [i,r] of rows.entries()){
      let g=groups.at(-1)
      // Short switches stay together. A sustained change starts a new block.
      if(!g||r.offline||g.manual||r.start-g.end>=600000||
         stops.some(([a,b])=>a<r.start&&b>g.end)||
         (r.category!==g.primary&&r.start-g.start>=limit&&
           (until[i]-r.start>=limit||r.start-g.lastPrimary>=limit))){
        g={start:r.start,end:r.end,primary:r.category,lastPrimary:r.end,manual:r.offline,
           rows:[],apps:new Map(),cats:new Map(),ms:0}
        groups.push(g)
      }
      g.rows.push(r)
      g.end=Math.max(g.end,r.end)
      g.ms+=r.active_ms
      for(const [map,k] of [[g.apps,r.app],[g.cats,r.category]])map.set(k,(map.get(k)||0)+r.active_ms)
      if(g.cats.get(r.category)>g.cats.get(g.primary))g.primary=r.category
      if(g.primary===r.category)g.lastPrimary=r.end
    }
    return groups
  }
  function drawSessions(days,grid,detail){
    const week=days.length>1,groups=days.map(d=>sessions(d,week))
    const icons=days[0].icons||{},colors=new Set()
    const pane=$('session-info'),legend=$('session-key')
    const name=k=>appLabel(k)||'仅时长'
    const icon=k=>icons[k]?'<img alt="" src="'+esc(icons[k])+'">':'<i>'+esc(Array.from(name(k))[0])+'</i>'
    const range=g=>hm(g.start)+' – '+hm(g.end)
    let selected
    function show(g,el){
      selected?.setAttribute('aria-pressed','false')
      selected=el
      pane.scrollTop=0
      el.setAttribute('aria-pressed','true')
      pane.style.setProperty('--tone',tint(g.primary))
      pane.innerHTML='<h3>时段详情</h3><p>'+esc(el.dataset.date)+'　'+range(g)+'</p><strong>有效 '+lengthText(g.ms)+'</strong>'+
        '<p>'+ranked(g.cats).map(([k,v])=>esc(k)+' '+lengthText(v)).join(' · ')+'</p>'
      if(g.manual){
        const note=document.createElement('p')
        note.textContent=g.rows[0].note||'手动补录'
        pane.append(note)
        return
      }
      for(const [k,ms] of ranked(g.apps)){
        const row=document.createElement('div'),pct=Math.round(ms*100/Math.max(1,g.ms))
        row.className='session-app'
        row.innerHTML=icon(k)+'<b>'+esc(name(k))+'</b><span>'+lengthText(ms)+' · '+pct+'%</span><progress max="100" value="'+pct+'"></progress>'
        pane.append(row)
      }
      const raw=document.createElement('details')
      raw.innerHTML='<summary>查看 '+g.rows.length+' 条原始记录</summary>'
      let count=0
      function more(){
        for(const r of g.rows.slice(count,count+40)){
          const b=document.createElement('button')
          b.textContent=clock(r.start)+' · '+name(r.app)+' · '+lengthText(r.active_ms)
          b.onclick=()=>{pane.closest('dialog')?.close();detail(r)}
          raw.append(b)
          count++
        }
        if(count<g.rows.length){
          const next=document.createElement('button')
          next.textContent='更多记录'
          next.onclick=()=>{next.remove();more()}
          raw.append(next)
        }
      }
      raw.ontoggle=()=>{if(raw.open&&!count)more()}
      pane.append(raw)
    }
    pane.textContent='当天暂无活动'
    pane.scrollTop=0
    legend.replaceChildren()
    grid.classList.add('sessions')
    grid.style.gridTemplateColumns=week?'minmax(145px,1fr) repeat(6,minmax(95px,1fr))':'minmax(0,1fr)'
    const scale=week?1.05:1.95
    let first=Infinity,best=0
    days.forEach((d,i)=>{
      const col=document.createElement('div'),items=groups[i]
      const total=items.reduce((s,g)=>s+g.ms,0)
      const label=week?'周'+weekdays[i]+' '+d.date.slice(-2):d.date
      col.innerHTML='<strong>'+label+'<span>'+(items.length?lengthText(total):'—')+'</span></strong><div class="rv-track"></div>'
      grid.append(col)
      const track=col.lastChild
      const y=t=>(t-d.lo)/60000*scale
      track.style.height=y(d.hi)+'px'
      for(let t=d.lo;t<d.hi;t+=(week?2:1)*3600000){
        const tick=document.createElement('small')
        tick.style.top=y(t)+'px'
        tick.textContent=i?'':hm(t)
        track.append(tick)
      }
      const lanes=[]
      for(const g of items){
        const apps=ranked(g.apps),key=apps[0][0],top=y(g.start),height=Math.max(25,y(g.end)-top-3)
        const el=document.createElement('button')
        let lane=lanes.findIndex(v=>v<=top)
        if(lane<0)lane=lanes.length
        lanes[lane]=top+height
        el.style.cssText='--tone:'+tint(g.primary)+';--lane:'+lane+';top:'+top+'px;height:'+height+'px'
        el.dataset.date=d.date
        el.setAttribute('aria-pressed','false')
        const title=g.manual?'补录 · '+g.primary:week?g.primary:g.primary+' · '+name(key)
        el.title=clock(g.start)+' – '+clock(g.end)+' · '+title+' · 有效 '+lengthText(g.ms)
        el.innerHTML=(!week&&height>46?icon(key):'')+'<span><b>'+esc(title)+'</b>'+
          (height>=64?'<em>'+range(g)+'</em>':'')+
          (height>=43?'<em>'+lengthText(g.ms)+'</em>':'')+
          (!week&&height>=90&&apps.length>1?'<em>'+apps.slice(0,4).map(([k])=>esc(name(k))).join(' · ')+'</em>':'')+'</span>'
        el.onclick=()=>{show(g,el);if(week){
          const modal=document.createElement('dialog')
          modal.className='tt-panel session-modal'
          modal.innerHTML='<form method="dialog"><button>关闭</button></form>'
          modal.append(pane)
          document.body.append(modal)
          modal.onclose=()=>{$('session-layout').append(pane);modal.remove()}
          modal.showModal()
        }}
        track.append(el)
        colors.add(g.primary)
        first=Math.min(first,top)
        if(!week&&(!selected||g.ms>best)){best=g.ms;show(g,el)}
      }
      track.style.setProperty('--lanes',Math.max(1,lanes.length))
    })
    if(week){
      const dates=document.createElement('b')
      dates.textContent=days[0].date+' 至 '+days.at(-1).date.slice(5)
      legend.append(dates)
    }
    for(const k of colors){
      const chip=document.createElement('span')
      chip.style.setProperty('--tone',tint(k))
      chip.textContent=k
      legend.append(chip)
    }
    return Number.isFinite(first)?Math.max(0,first-32):480*scale
  }

  function calendar(days){
    const box=$('rv-grid'),height=1440*zoom
    const grid=document.createElement('div')
    grid.className='rv-columns'
    grid.style.gridTemplateColumns='repeat('+days.length+',minmax(105px,1fr))'
    box.replaceChildren(grid)
    const detail=run(async r=>{
      if(await dialog('片段 #'+r.id,esc(clock(r.start)+' – '+clock(r.end)+' · '+appLabel(r.app)+' · '+r.category)+'<p>跨度 '+seconds(r.end-r.start)+' · 有效 '+seconds(r.active_ms)+'</p>'+esc(r.title),'定位记录')){
        showView('records');locate(r)
      }
    })
    const grouped=pick('rv-tool')==='查看'&&pick('rv-color')==='用途'
    $('session-layout').className=grouped?(days.length===1?'daily':'weekly'):''
    $('session-key').hidden=!grouped
    $('rv-tools').classList.toggle('grouped',grouped)
    const cols=[],blocks=[]
    if(grouped){
      box.onwheel=box.onscroll=null
      scroll=0
      for(const d of days)for(const r of d.rows)blocks.push(r)
      box.scrollTop=drawSessions(days,grid,detail)
    }else for(const d of days){
      const col=document.createElement('div')
      cols.push(col);grid.append(col)
      col.innerHTML='<strong>'+d.date+'</strong><div class="rv-track"></div>'
      const track=col.lastChild
      track.style.height=height+'px'
      const pos=t=>(t-d.lo)*height/(d.hi-d.lo)
      for(let t=d.lo;t<d.hi;t+=3600000){
        const tick=document.createElement('small')
        tick.style.top=pos(t)+'px';tick.textContent=clock(t).slice(0,5);track.append(tick)
      }
      const lanes=[]
      function block(a,b,label,color,r){
        const el=document.createElement(r?'button':'div')
        const top=pos(Math.max(d.lo,a)),size=pos(Math.min(d.hi,b))-top
        el.style.cssText='top:'+top+'px;height:'+size+'px;background:'+color
        if(r){
          let lane=lanes.findIndex(t=>t<=a)
          if(lane<0)lane=lanes.length
          lanes[lane]=b
          el.style.left='calc(39px + (100% - 39px) * '+lane+' / var(--lanes))'
          el.style.width='calc((100% - 39px) / var(--lanes))'
          el.dataset.row=blocks.length;blocks.push(r)
        }
        el.title=clock(a)+' – '+clock(b)+' · '+label;el.textContent=label
        track.append(el)
      }
      for(const [a,b,state] of d.events)block(a,b,state,'var(--line)')
      for(const r of d.offline||[])block(r.start,r.end,'补录 · '+r.category,'#328467')
      for(const r of d.rows){
        const app=appLabel(r.app)||'仅时长'
        const hue=Array.from(r.app||'').reduce((s,c)=>(31*s+c.charCodeAt(0))%360,0)
        block(r.start,r.end,app+' · '+r.category+' · '+seconds(r.active_ms),pick('rv-color')==='应用'?'hsl('+hue+' 44% 41%)':catColor(r.category,0),r)
      }
      for(const plan of d.plans||[]){
        block(plan.start,plan.end,'计划','transparent')
        track.lastChild.className='work-plan'
      }
      track.style.setProperty('--lanes',Math.max(1,lanes.length))
    }
    const list=$('rv-list')
    function page(n){
      list.replaceChildren()
      for(const [label,to] of [['上一页',n-1],['下一页',n+1]]){
        const b=document.createElement('button')
        b.textContent=label;b.disabled=to<0||to*50>=blocks.length
        b.onclick=()=>page(to);list.append(b)
      }
      for(const r of blocks.slice(n*50,n*50+50)){
        const b=document.createElement('button')
        b.textContent=r.day+' '+clock(r.start)+' · '+appLabel(r.app)+' · '+seconds(r.active_ms)
        b.onclick=()=>detail(r)
        list.append(b)
      }
    }
    page(0)
    if(grouped)return
    box.scrollTop=scroll
    box.onscroll=()=>scroll=box.scrollTop
    box.onwheel=e=>{
      if(e.shiftKey){e.preventDefault();box.scrollTop+=e.deltaY;return}
      e.preventDefault()
      const anchor=e.clientY-cols[0].lastChild.getBoundingClientRect().top
      const old=zoom;zoom=Math.min(64,Math.max(.25,zoom*(e.deltaY<0?1.4:1/1.4)))
      scroll=box.scrollTop+anchor*(zoom/old-1);calendar(days)
    }
    const payload=rows=>({keys:rows.map(r=>[r.id,r.part]),versions:Object.fromEntries(rows.map(r=>[r.id,r.version]))})
    grid.onclick=e=>{
      const r=blocks[e.target.dataset.row]
      if(r&&pick('rv-tool')==='查看')detail(r)
    }
    let start
    const rect=document.createElement('div')
    rect.className='rv-selection'
    function cancel(){start=null;rect.remove()}
    grid.onkeydown=e=>{if(e.key==='Escape')cancel()}
    grid.tabIndex=0
    grid.onpointerdown=e=>{
      if(pick('rv-tool')==='查看')return
      grid.focus({preventScroll:true})
      const r=blocks[e.target.dataset.row],b=e.target.getBoundingClientRect()
      start={x:e.clientX,y:e.clientY,r,first:e.clientY<b.top+b.height/2}
      if(e.isTrusted)grid.setPointerCapture(e.pointerId);grid.append(rect)
    }
    grid.onpointercancel=cancel
    grid.onpointermove=e=>{
      if(!start)return
      const b=grid.getBoundingClientRect()
      rect.style.cssText='left:'+(Math.min(start.x,e.clientX)-b.left)+'px;top:'+(Math.min(start.y,e.clientY)-b.top)+'px;width:'+Math.abs(start.x-e.clientX)+'px;height:'+Math.abs(start.y-e.clientY)+'px'
    }
    grid.onpointerup=run(async e=>{
      if(!start)return
      const {x,y,r,first}=start;cancel()
      const ranges=[],rows=[]
      days.forEach((d,i)=>{
        const b=cols[i].lastChild.getBoundingClientRect()
        if(Math.min(x,e.clientX)>=b.right||Math.max(x,e.clientX)<b.left)return
        const stamp=v=>d.lo+60000*Math.round(Math.min(1,Math.max(0,(v-b.top)/height))*(d.hi-d.lo)/60000)
        const a=stamp(Math.min(y,e.clientY)),z=stamp(Math.max(y,e.clientY))
        ranges.push([a,z]);rows.push(...d.rows.filter(t=>t.start<z&&t.end>a))
      })
      if(pick('rv-tool')==='框选改类'){
        if(!rows.length||ranges[0][0]===ranges[0][1])throw Error('选区内没有活动')
        const v=await dialog('只修改选区交集',ranges.map(([a,b])=>local(a)+' 至 '+local(b)).join('<br>')+select('rv-cat',CAT_NAMES),'预览')
        if(v)await revise({...payload(rows),ranges,action:'region',value:v['rv-cat']})
      }else if(r){
        const times=[r.fullStart,r.fullEnd]
        times[first?0:1]+=Math.round((e.clientY-y)*1440/height)*60000
        const v=await dialog('修改来源时间 · 请核对跨日范围',times.map((t,i)=>'<input id="dt'+i+'" type="datetime-local" step=".001" value="'+local(t)+'">').join(''),'预览')
        if(v)await revise({...payload([r]),action:'time',value:[Date.parse(v.dt0),Date.parse(v.dt1)]})
      }
    })
  }
  window.reviewRefresh=run(async()=>{
    const id=++generation
    // Release the previous calendar's DOM and the rows held by its handlers.
    if(currentView!=='calendar'||pick('rv-scale')==='活动概览'){
      const box=$('rv-grid')
      box.onwheel=box.onscroll=null
      for(const el of [box,$('rv-list'),$('session-info')])el.replaceChildren()
    }
    if(currentView!=='calendar'||pick('rv-scale')!=='活动概览')$('rv-story').replaceChildren()
    if(currentView!=='review'){heatMode='年度';$('rv-out').replaceChildren();$('rv-out').removeAttribute('aria-busy')}
    const weekly=currentView==='calendar'&&pick('rv-scale')==='周'
    $('prev').setAttribute('aria-label',weekly?'上一周':'前一天')
    $('next').setAttribute('aria-label',weekly?'下一周':'后一天')
    if(currentView==='calendar'){
      renderDateWeek(dateInput.value)
      if($('day-strip').open)timeline.render({date:dateInput.value})
      for(const b of $('story-modes').children)b.setAttribute('aria-pressed',b.dataset.scale===pick('rv-scale'))
      const simple=pick('rv-scale')==='活动概览'
      $('rv-story').hidden=!simple
      $('session-layout').hidden=simple
      $('date-week').hidden=!simple
      for(const el of [$('rv-grid'),$('rv-tools'),$('rv-list').parentElement])el.hidden=simple
      const days=await query({mode:'日历',icons:!simple&&pick('rv-tool')==='查看',kind:simple?'日':pick('rv-scale')})
      if(id===generation)simple?overview(days[0]):calendar(days)
    }else if(currentView==='reports'){
      $('rv-save').disabled=$('rv-copy').disabled=true
      $('rv-path').textContent=''
      const kind=pick('rv-kind')
      reports.pending()
      const data=await query({mode:'报告',kind,visual:true})
      if(id===generation){
        reports.show(kind,data)
        reportBody=data.body
        $('rv-save').disabled=$('rv-copy').disabled=false
      }
    }else if(currentView==='review'){
      const mode=heatMode
      for(const b of $('rv-mode').children)b.setAttribute('aria-pressed',b.dataset.mode===mode)
      const out=$('rv-out')
      out.setAttribute('aria-busy','true')
      if(!out.firstElementChild)out.innerHTML='<p class="set-tip">正在汇总使用时长…</p>'
      try{
        const data=await query({mode,metric:pick('rv-metric'),span:90,heatmap:true})
        if(id===generation){stats(data,mode);out.dataset.mode=mode}
      }catch(e){
        if(id!==generation)return
        if(out.querySelector('.rv-map')){
          heatMode=out.dataset.mode
          for(const b of $('rv-mode').children)b.setAttribute('aria-pressed',b.dataset.mode===heatMode)
        }else out.textContent=e.message
        throw e
      }finally{
        if(id===generation)out.removeAttribute('aria-busy')
      }
    }
  })
  for(const k of ['kind','scale','color','tool'])$('rv-'+k).onchange=window.reviewRefresh
  $('review-heat').onchange=window.reviewRefresh
  window.reviewData=(d,compact)=>{
    if(d.settings&&!compact){
      config=d.settings
      window.appAliases=config.aliases||{}
      window.dayStart=config.day_start||0
      layout(config.home_layout)
      const time=String(Math.floor(dayStart/60)).padStart(2,'0')+':'+String(dayStart%60).padStart(2,'0')
      if(!startTime.disabled && document.activeElement!==startTime)startTime.value=startTime.defaultValue=time
      $('rv-auto').checked=config.auto_review
      appearance.value=config.system_theme?'system':activeTheme();media.onchange()
      const metric=pick('rv-metric')
      $('rv-metric').innerHTML='<option value="">全部有效</option>'+options(d.category_names||CAT_NAMES)
      $('rv-metric').value=metric
      $('rv-day').textContent='所选统计日 '+d.date+' · '+time+' 起　'
      if(followToday&&dateInput.value!==todayStr()){dateInput.value=todayStr();load(dateInput.value);return}
    }
    if(compact)$('rv-day').textContent='所选统计日 '+d.date+' · '+pick('rv-time')+' 起　'
    if(!compact)window.reviewRefresh()
  }
  if(lastData){window.reviewData(lastData);renderRanks();renderGlance(lastData)}
}
