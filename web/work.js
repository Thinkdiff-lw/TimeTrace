window.setupWork=({$,button,options,clock,seconds,local,api,run,on,dialog,revise,locate})=>{
  const call=(op,p={})=>api('work',{...p,op})
  const host=$('view-work'), tabs=['项目','按任务','专注','补录','目标','计划','番茄钟']
  const val=id=>$(id).value
  const stamp=t=>local(t).slice(0,16).replace('T',' ')
  const show=ms=>ms<60000?seconds(ms):Math.floor(ms/60000)+' 分 '+seconds(ms%60000)
  const input=(id,type='text',value='')=>'<input id="'+id+'" type="'+type+'" value="'+esc(value)+'">'
  const select=(id,list)=>'<select id="'+id+'">'+options(list)+'</select>'
  const btn=(action,label,id='')=>'<button data-do="'+action+'" data-ref="'+esc(id)+'">'+esc(label)+'</button>'
  const submit=(id,label)=>'<button id="'+id+'" class="wk-primary">'+label+'</button>'
  const projects=(id='wk-project',blank='全部项目')=>'<select id="'+id+'"><option value="">'+blank+'</option>'+Object.entries(state.projects).map(([k,v])=>'<option value="'+esc(k)+'">'+esc(v)+'</option>').join('')+'</select>'
  const name=id=>{
    const t=state.tasks[id]
    return t?state.projects[t.project]+' / '+t.name+(t.archived?'（已归档）':''):'无任务'
  }
  const taskSelect=(id,chosen='',history=false)=>'<select id="'+id+'"><option value="">无任务</option>'+Object.keys(state.tasks).filter(k=>history||!state.tasks[k].archived).map(k=>'<option value="'+esc(k)+'" '+(k===chosen?'selected':'')+'>'+esc(name(k))+'</option>').join('')+'</select>'
  const schedules=()=>select('schedule',['每天','工作日','周末'])
  const categories=()=>'<select id="category"><option value="">全部用途</option>'+options([...new Set([...CAT_NAMES,...Object.keys(state.personal)])])+'</select>'
  const lines=html=>'<div class="wk-row">'+html+'</div>'
  const empty='<p class="set-tip">暂无记录</p>'
  let inspect='',tab='项目',state,generation=0,started=0
  host.innerHTML=button('wk-back','← 返回设置')+'<nav class="tt-panel" id="wk-tabs">'+tabs.map(t=>btn('tab',t,t)).join('')+'</nav><section class="tt-panel" id="wk-body"></section>'
  on('wk-back',()=>showView('settings'))
  on('wk-advanced',()=>open('项目'))
  const body=$('wk-body')
  const read=()=>call('read',{date:dateInput.value,tab})
  function open(t){
    tab=t
    if(currentView!=='work')showView('work')
    else window.workRefresh()
  }
  window.openWork=open
  window.workRefresh=run(async()=>{
    const n=++generation
    if(currentView!=='work')return
    body.textContent='读取中…'
    const data=await read()
    if(n!==generation||currentView!=='work')return
    state=data;started=performance.now()
    $('wk-tabs').querySelectorAll('button').forEach(b=>b.classList.toggle('tt-current',b.dataset.ref===tab))
    render()
  })
  const refresh=async()=>{await load(dateInput.value)}
  const save=async(op,p)=>{await call(op,p);await refresh()}
  const times=(a,b)=>'开始 '+input('from','datetime-local',local(a).slice(0,16))+' 结束 '+input('to','datetime-local',local(b).slice(0,16))
  const period=v=>({start:Date.parse(v.from),end:Date.parse(v.to)})
  const summary=(label,ms)=>'<span>'+label+' <b>'+show(ms)+'</b></span>'
  function render(){
    const s=state
    if(tab==='项目'){
      const totals=new Map()
      for(const g of s.blocks)totals.set(g.task,(totals.get(g.task)||0)+g.active_ms)
      body.innerHTML='<h3>当前 · '+esc(name(s.current))+'</h3>'+ (s.current?btn('switch','结束任务'):'')+
        (s.resume?lines('上次未结束 · '+esc(name(s.resume))+btn('switch','继续任务',s.resume)+btn('switch','不继续')):'')+
        '<p>例如学 RAG，看视频 20 分钟、写代码 30 分钟、记笔记 10 分钟，合起来就是 1 小时学习投入。</p><p>先建项目「AI 学习」，再建任务「学 RAG」。点击开始后，切换软件仍归到这个任务。做别的事前记得切换或结束。只看软件使用时间可以跳过这里。</p>'+
        lines(button('new-project','新建项目')+(Object.keys(s.projects).length?submit('new-task','新建任务'):'')+btn('tab','查看长期进度','目标'))+
        (Object.entries(s.projects).map(([pid,title])=>{
          const list=Object.entries(s.tasks).filter(([,t])=>t.project===pid)
          const total=s.blocks.filter(g=>s.tasks[g.task]?.project===pid).reduce((a,g)=>a+g.active_ms,0)
          return '<h3>'+esc(title)+' · 当日电脑 '+show(total)+'</h3>'+ (list.map(([k,t])=>lines('<strong>'+esc(t.name)+'</strong> '+btn('inspect',fmt((totals.get(k)||0)/1000)+' · 查看明细',k)+' '+esc(t.category||'沿用分类')+' '+esc(t.tags.map(x=>'#'+x).join(' '))+(t.archived?' 已归档':(s.current!==k?btn('switch','开始',k):' · 当前')+btn('archive','归档',k)))).join('')||'还没有任务')
        }).join('')||'<p>先创建项目，再添加任务。开始后，跨应用的计时会归入同一任务。</p>')
      on('new-project',async()=>{const v=await dialog('新建项目','项目名称 '+input('name'));if(v)await save('project',v)})
      if($('new-task'))on('new-task',async()=>{
        const d=dialog('新建任务','项目 '+projects('project','请选择')+'<p>任务 '+input('name')+'</p>默认用途 <select id="category"><option value="">沿用分类</option>'+options(CAT_NAMES)+'</select><p>标签（逗号分隔）'+input('tags')+'</p>')
        if($('project').options.length===2)$('project').selectedIndex=1
        const v=await d
        if(v)await save('task',{...v,tags:v.tags.split(/[,，]/)})
      })
    }
    if(tab==='按任务'){
      body.innerHTML=projects()+taskSelect('wk-task','',true)+categories()+' 标签 '+input('wk-tag')+' 搜索 '+input('wk-find')+'<div id="wk-groups"></div>'
      if(inspect){$('wk-task').value=inspect;inspect=''}
      const draw=()=>{
        const q=val('wk-find').toLowerCase()
        let total=0
        const html=s.blocks.map(g=>{
          const t=s.tasks[g.task]
          if(val('wk-project')&&val('wk-project')!==t?.project||val('wk-task')&&g.task!==val('wk-task')||val('wk-tag')&&!t?.tags.includes(val('wk-tag')))return ''
          const match=r=>(!val('category')||val('category')===r.category)&&[r.app,r.title,r.domain,name(g.task)].join(' ').toLowerCase().includes(q)
          if(!g.rows.some(match))return ''
          total+=g.active_ms
          return '<details><summary>'+clock(g.start)+' – '+clock(g.end)+'　'+esc(name(g.task))+' · 有效 '+show(g.active_ms)+' · 跨度 '+show(g.end-g.start)+' · 切换 '+g.switches+' 次</summary>'+
            Object.entries(g.apps).map(([app,ms])=>esc(app)+' '+show(ms)).join('　')+
            g.rows.map(r=>lines(((q||val('category'))&&match(r)?'<mark>命中</mark> ':'')+clock(r.start)+' '+esc([r.app,r.title,r.domain,r.category].join(' '))+' '+show(r.active_ms)+btn('assign','修正任务',r.id+','+r.part))).join('')+'</details>'
        }).join('')
        $('wk-groups').innerHTML='<h3>匹配活动块合计 '+show(total)+'</h3>'+(html||empty)
      }
      for(const k of ['wk-project','wk-task','category','wk-tag','wk-find'])$(k).oninput=draw
      draw()
    }
    if(tab==='专注'){
      const list=s.sessions,total=list.reduce((a,r)=>a+r.active_ms,0)
      body.innerHTML='<h3>推算专注 · 按任务净有效时间</h3>至少 '+input('minimum','number',s.limits.minimum)+' 分钟，离开容许 '+input('away','number',s.limits.away)+' 秒 '+button('threshold','更新阈值')+
        '<p>参数 v'+s.limits.version+' · 跨日先判定再分摊，锁屏或暂停直接断开。</p>'+
        lines(summary('累计',total)+summary('最长',Math.max(0,...list.map(r=>r.active_ms)))+summary('平均',list.length?total/list.length:0)+' 共 '+list.length+' 次 · 离开中断 '+list.filter(r=>r.interrupted).length+' 次')+
        (list.map(r=>'<details><summary>'+esc(name(r.task))+' · '+show(r.active_ms)+' · '+esc(r.reason)+(r.interrupted?(r.returned==null?' · 未返回':' · 返回用时 '+show(r.returned)):'')+'</summary>'+stamp(r.start)+' 至 '+stamp(r.end)+' · 记录 #'+r.evidence.join('、#')+'</details>').join('')||empty)
      on('threshold',()=>save('focus',{minimum:+val('minimum'),away:+val('away')}))
    }
    if(tab==='补录'){
      body.innerHTML=submit('wk-add','添加离线活动')+'<label><input type="checkbox" id="wk-prompt" '+(s.prompt?'checked':'')+'>离开 30 分钟后提示</label>'+
        lines(summary('电脑有效',s.computer)+summary('全天活动区间并集',s.union))+
        '<p>用途合计（含补录） '+Object.entries(s.personal).map(([k,v])=>esc(k)+' '+show(v)).join('　')+'</p>'+
        (s.offline.map(r=>lines(stamp(r.start)+' 至 '+stamp(r.end)+' · '+esc(r.category+' '+name(r.task)+' '+r.note)+' '+show(r.active_ms)+btn('offline','撤销整次补录',r.id))).join('')||empty)
      on('wk-add',()=>addOffline())
      $('wk-prompt').onchange=run(()=>call('prompt',{value:$('wk-prompt').checked}))
    }
    if(tab==='目标'){
      body.innerHTML=submit('wk-goal','新建日目标')+button('wk-long','长期目标')+'<p>旧分类目标继续在设置中管理，保留原提醒方式。</p>'+
        (s.goals.map(g=>lines(esc((s.projects[g.project]||'全部项目')+' · '+(g.category||'全部用途')+' · '+g.schedule+(g.include?' 含补录':' 电脑'))+' '+g.direction+show(g.target)+' · 实际 '+show(g.used)+' · '+g.state+' '+(g.used>g.target?'超出 ':'差额 ')+show(Math.abs(g.used-g.target))+btn('goal','停用',g.id))).join('')||empty)+
        '<h3>长期进度 · 截至今天，含补录</h3>'+s.targets.map(g=>'<details><summary>'+esc(s.projects[g.project])+' '+(100*g.total/g.target).toFixed(1)+'% · '+show(g.total)+' / '+show(g.target)+'</summary><progress max="100" value="'+Math.min(100,100*g.total/g.target)+'"></progress>'+
          '<p>连续达标 '+g.streak+' 个计划日'+(g.unknown?'（更早覆盖未知）':'')+' · 近 30 天投入日均 '+show(g.average)+' · '+(g.remaining===null?'暂无预测':'约剩 '+g.remaining+' 个学习日')+'</p>'+
          g.marks.map(h=>(g.total>=h*3600000?'✓ ':'○ ')+h+' 小时').join('　')+btn('target','停用',g.id)+g.details.map(([k,t,v])=>lines(btn('drill',k,k)+' '+esc(name(t))+' '+show(v))).join('')+'</details>').join('')
      on('wk-goal',async()=>{
        const v=await dialog('日目标',projects('project')+categories()+schedules()+select('source',['电脑','含补录'])+select('direction',['至少','不超过'])+input('minutes','number',60)+' 分钟<p>下限未达提醒 '+input('remind','time','20:00')+'</p>静默 '+input('quiet','time','22:00')+' 至 '+input('until','time','08:00'))
        if(v)await save('goal',{...v,minutes:+v.minutes,include:v.source==='含补录'})
      })
      on('wk-long',async()=>{
        const v=await dialog('长期目标',projects('project','请选择项目')+schedules()+'<p>从 '+input('since','date',dateInput.value)+' 累计 '+input('hours','number',100)+' 小时</p>达标 '+input('minimum','number',60)+' 分钟/日<p>里程碑（小时）'+input('marks','text','10,50,100')+'</p>')
        if(v)await save('target',{...v,minimum:+v.minimum,hours:+v.hours,marks:v.marks.split(/[,，]/).filter(Boolean).map(Number)})
      })
    }
    if(tab==='计划'){
      body.innerHTML=submit('wk-plan','安排任务')+'<p>最新方案 · 只对照电脑活动，计划外投入按所选日及计划覆盖范围统计。</p>'+
        (s.plans.map(x=>lines('<strong>'+esc(name(x.task))+' '+(100*x.ratio).toFixed(1)+'%</strong> '+stamp(x.start)+' 至 '+stamp(x.end)+summary('同任务',x.same)+summary('其他',x.other)+summary('空闲',x.idle)+summary('未知',x.unknown)+summary('未开始',x.future)+summary('计划外',x.outside)+btn('move','调整',x.id)+btn('plan','取消计划',x.id))).join('')||empty)
      on('wk-plan',()=>plan())
    }
    if(tab==='番茄钟'){
      const t=s.timer
      body.innerHTML='<h3>'+esc(name(s.current))+'</h3><h2 id="wk-clock"></h2>'+(t?btn('timer',t.running?'暂停':'继续',t.running?'暂停':'继续')+btn('timer','提前结束','结束'):'工作 '+input('work-min','number',25)+' 分钟 '+btn('timer','开始','开始')+' 休息 '+input('rest-min','number',5)+' 分钟 '+btn('timer','休息','休息'))+
        lines(summary('所选日任务有效',s.current?s.blocks.filter(x=>x.task===s.current).reduce((a,x)=>a+x.active_ms,0):0)+summary('推算专注',s.sessions.filter(x=>x.task===s.current).reduce((a,x)=>a+x.active_ms,0)))+
        '<p>倒计时不增加有效时间。锁屏后需手动继续。投入数据以本次刷新为准。</p>'
      tick()
    }
  }
  function tick(){
    if(document.hidden||window.hostHidden||currentView!=='work'||!$('wk-clock'))return
    const t=state.timer
    const left=t?Math.max(0,Math.ceil((t.left-(t.running?state.now+performance.now()-started-t.since:0))/1000)):0
    $('wk-clock').textContent=t?(t.kind==='休息'?'休息 ':'工作 ')+Math.floor(left/60)+':'+String(left%60).padStart(2,'0')+(t.running?'':' · 已暂停'):'准备开始'
  }
  visibleInterval(tick,500)
  let checking=false
  const pulse=run(async()=>{
    if(document.hidden||window.hostHidden||checking||document.querySelector('dialog'))return
    checking=true
    try{
      const p=await call('pulse')
      if(currentView==='work'&&tab==='番茄钟'&&state&&$('wk-clock')){
        const changed=state.timer?.running!==p.timer?.running||state.timer?.id!==p.timer?.id
        state.timer=p.timer;state.now=p.now;started=performance.now()
        if(changed)render()
      }
      if(p.candidate&&!document.querySelector('dialog')){
        const [a,b]=p.candidate
        const reply=await dialog('是否补录离开期间的活动？',stamp(a)+' 至 '+stamp(b)+'<p>取消将忽略本次。可在高级工具的补录页关闭提示。</p>','预填')
        await call('dismiss',{range:p.candidate})
        if(reply){state=await read();await addOffline(a,b)}
      }
    }finally{checking=false}
  })
  visibleInterval(()=>{if(currentView==='work'&&tab==='番茄钟')pulse()},1500)
  visibleInterval(pulse,30000)
  document.addEventListener('visibilitychange',pulse)
  window.workPlan=async(start,end)=>{
    state=await read()
    await plan({start,end})
  }
  async function plan(x={}){
    const a=x.start||new Date(dateInput.value+'T09:00').getTime()
    const v=await dialog('计划时段',taskSelect('task',x.task||state.current)+times(a,x.end||a+3600000))
    if(v)await save('plan',{id:x.id,task:v.task,...period(v)})
  }
  async function addOffline(a,b){
    b=b||Math.min(Date.now(),new Date(dateInput.value+'T18:00').getTime())
    const v=await dialog('补录 · 不改变电脑时间',times(a||b-45*60000,b)+'<p>用途 '+input('category','text','阅读')+taskSelect('task')+'</p>备注 '+input('note'),'预览')
    if(!v)return
    const p={...v,...period(v)},r=await call('offline',p)
    if(await dialog(r.added<r.span?'存在重叠 · 仅保存空白部分':'确认补录','新增 '+show(r.added)+'<p>'+r.ranges.map(([l,h])=>stamp(l)+' 至 '+stamp(h)).join('<br>')+'</p>','确认保存'))await save('offline',{...p,token:r.token})
  }
  window.workAssign=async r=>{
    state=await read()
    const v=await dialog('修正来源任务',taskSelect('task',r.task,true),'预览')
    if(v)await revise({action:'task',keys:[[r.id,r.part]],versions:{[r.id]:r.version},value:v.task})
  }
  host.onclick=run(async e=>{
    const {do:op,ref}=e.target.dataset
    if(!op)return
    if(op==='inspect'){inspect=ref;return open('按任务')}
    if(op==='tab')return open(ref)
    if(op==='drill'){followToday=false;dateInput.value=ref;open('按任务');return}
    if(op==='move')return plan(state.plans.find(x=>x.id===ref))
    if(op==='assign'){
      const r=state.blocks.flatMap(g=>g.rows).find(x=>x.id+','+x.part===ref)
      return window.workAssign(r)
    }
    if(op==='switch'||op==='archive'){
      const recover=op==='switch'&&ref===state.resume&&ref===state.timer?.task
      if((state.timer&&!recover||op==='archive')&&!await dialog('确认'+e.target.textContent,esc(name(ref))+(state.timer?' · 将结束当前番茄轮次':'')))return
      return save(op,{task:ref,finish:!!state.timer})
    }
    if(op==='timer')return save(op,{action:ref,minutes:+($(ref==='开始'?'work-min':'rest-min')?.value||0)})
    if(await dialog(e.target.textContent,'确认后将重新计算相关统计。'))await save('void',{kind:op,id:ref})
  })
  for(const [where,id,label,t] of [['rv-mode','wk-focus','专注','专注'],['rv-layout','wk-offline','添加活动','补录']]){
    $(where).insertAdjacentHTML('afterend',button(id,label));on(id,()=>open(t))
  }
  on('work-week',()=>open('计划'))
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
