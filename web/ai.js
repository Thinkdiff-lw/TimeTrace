window.setupAssistant=({$,api,button,on,run,dialog,locate,addRule})=>{
  const call=(op,p={})=>api('ai',{...p,op})
  const check=(name,value,label)=>'<label><input type="checkbox" name="'+name+'" value="'+value+'"> '+label+'</label>'
  const picked=name=>[...document.querySelectorAll('#ai-panel input[name="'+name+'"]:checked')].map(x=>x.value)
  const val=id=>$(id).value.trim()
  $('card-controls').insertAdjacentHTML('afterend',
    '<details class="tt-panel" id="ai-panel"><summary>AI 辅助 <span id="ai-state">已关闭</span></summary>'+
    '<p>仅本次运行有效。分类和复盘每次都要预览确认，问答始终在本机查询。</p>'+
    '<div class="ai-row">'+check('feature','问答','本地问答')+check('feature','分类','分类建议')+check('feature','复盘','报告复盘')+'</div>'+
    '<div class="ai-row">'+check('field','app','应用名')+check('field','domain','域名')+check('field','title','脱敏标题')+'</div>'+
    '<p class="set-tip">复盘默认只发用途和时长。应用名、域名仅用于分类。标题可能含私人信息，请逐次检查。问答可查本地应用、域名和任务，标题需勾选。</p>'+
    '<div id="ai-network" hidden><div class="ai-row"><label>提供方 <select id="ai-provider"><option>本地</option><option>云端</option></select></label>'+
    '<label>模型 <input id="ai-model" placeholder="模型名称"></label></div>'+
    '<label>兼容接口 <input id="ai-url" value="http://127.0.0.1:11434/v1/chat/completions" spellcheck="false"></label>'+
    '<div id="ai-billing" hidden><label>密钥 <input type="password" id="ai-key" autocomplete="off" placeholder="留空使用系统凭据"></label>'+
    '<p class="set-tip">仅存入 Windows 凭据管理器，停用后可在其中移除 TimeTrace/AI 凭据。按同一币种填写最高单价，仅支持按 token 计费的接口。</p>'+
    '<div class="ai-row"><label>每百万 token 最高单价 <input id="ai-rate" type="number" min="0" step="any"></label>'+
    '<label>单次预算 <input id="ai-cap" type="number" min="0" step="any"></label></div></div></div>'+
    button('ai-enable','启用所选功能')+button('ai-stop','停用并撤回')+button('ai-history','最近调用')+
    '<pre id="ai-log"></pre></details>')
  $('rv-copy').insertAdjacentHTML('beforebegin',button('ai-summary','AI 复盘'))
  $('tt-pending').parentElement.insertAdjacentHTML('afterend',button('ai-classify','分类建议'))
  $('view-today').insertAdjacentHTML('afterbegin','<section id="ai-ask-box" class="tt-panel" hidden>'+
    '<div class="ai-row"><input id="ai-question" placeholder="本月学习多久？或 找上周课程" aria-label="个人时间问答">'+
    '<input id="ai-word" placeholder="限定关键词（可选）" aria-label="限定关键词">'+button('ai-ask','本地问答')+'</div>'+
    '<small>未指定周期时按顶部所选日期查询。最多展示 20 条来源，合计包含全部命中。</small></section>')
  const panel=$('ai-panel')
  let active=[]
  function state(text,features=[]){
    active=features
    $('ai-state').textContent=text
    $('ai-summary').hidden=!active.includes('复盘')
    $('ai-classify').hidden=!active.includes('分类')
    $('ai-ask-box').hidden=!active.includes('问答')
    $('ai-stop').hidden=!active.length
    $('ai-log').textContent=''
  }
  state('已关闭')
  // A page reload ends the previous document's authorization.
  const initialized=call('configure',{enabled:false})
  async function stop(){
    state('已关闭')
    await call('configure',{enabled:false})
  }
  panel.addEventListener('input',run(async e=>{
    const cloud=val('ai-provider')==='云端'
    $('ai-billing').hidden=!cloud
    $('ai-network').hidden=!picked('feature').some(k=>k!=='问答')
    if(e.target.id==='ai-provider'){
      $('ai-url').value=cloud?'':'http://127.0.0.1:11434/v1/chat/completions'
      $('ai-url').placeholder='https://…/v1/chat/completions'
    }
    if(['ai-provider','ai-url'].includes(e.target.id))$('ai-key').value=''
    if(active.length)await stop()
  }))
  on('ai-stop',stop)
  on('ai-enable',async()=>{
    const features=picked('feature')
    const params={enabled:true,features,fields:picked('field'),provider:val('ai-provider'),
      url:val('ai-url'),model:val('ai-model'),rate:val('ai-rate'),cap:val('ai-cap'),key:val('ai-key')}
    $('ai-key').value=''
    state('已关闭')
    await initialized
    const text=await call('configure',params)
    state(text,features)
  })
  on('ai-history',async()=>{
    const logs=await call('history')
    $('ai-log').textContent=logs.map(([t,m,f,n,s])=>[new Date(t).toLocaleString(),m,f,n?n+' token':'用量未知',s].join(' · ')).join('\n')||'暂无调用'
  })
  function result(r){
    const d=document.createElement('dialog')
    d.className='tt-panel ai-result'
    const editable=!!r.summary
    d.innerHTML='<h3>'+esc(r.period)+'</h3>'+(editable?'<textarea aria-label="编辑复盘"></textarea>':'<p>'+esc(r.text)+'</p>')+
      '<div class="ai-sources"></div>'+(editable?button('ai-copy','复制复盘'):'')+'<form method="dialog"><button>关闭</button></form>'
    document.body.append(d)
    d.onclose=()=>d.remove()
    if(editable){
      d.querySelector('textarea').value=r.text
      on('ai-copy',async()=>{await navigator.clipboard.writeText(d.querySelector('textarea').value);$('ai-copy').textContent='已复制'})
    }
    r.sources.forEach((s,i)=>{
      const b=document.createElement('button')
      b.textContent='['+(i+1)+'] '+s.day+' · '+s.label
      b.onclick=()=>{d.close();showView('records');locate(s)}
      d.querySelector('.ai-sources').append(b)
    })
    d.showModal()
  }
  on('ai-ask',async()=>{
    const p={feature:'问答',date:dateInput.value,question:val('ai-question'),keyword:val('ai-word')}
    const range=await call('range',p)
    if(await dialog('确认本地查询','<p>'+esc(p.question)+'</p>'+esc(range)+' · 只读，不联网','查询')){
      result(await call('preview',{...p,range}))
    }
  })
  async function classify(r){
    for(const low of [false,true]){
      for(const t of r.offers.filter(o=>(o.confidence==='低')===low)){
        const choice=await dialog(low?'低把握 · 待人工判断':'待确认 · '+t.confidence,
          '<p>'+esc(new Date(t.start).toLocaleString())+' · '+(t.ms/1000)+' 秒</p><p>'+esc(t.label)+'</p><p>'+esc(t.reason)+' '+esc(t.tags.join(' · '))+'</p>'+
          '<p>只修改这个片段的用途，原始数据保留。项目和标签仅供参考。'+esc(t.project)+'</p>'+
          (t.rule?'<label>后续处理 <select id="ai-rule"><option value="">仅保存本次分类</option><option value="draft">另行预览分类规则</option></select></label><br>':'')+
          '<select id="ai-choice">'+[t.category,...CAT_NAMES.filter(n=>n!==t.category)].map(n=>'<option>'+esc(n)+'</option>').join('')+
          '<option value="">拒绝并不再提示相同内容</option></select>','确认选择')
        if(!choice)return
        await call('decide',{token:t.token,category:choice['ai-choice']})
        await load(dateInput.value)
        if(choice['ai-choice'] && choice['ai-rule']==='draft'){
          await addRule({...t.rule,category:choice['ai-choice']})
          return
        }
      }
    }
    if(r.skipped)toast(r.skipped+' 条无有效建议，请手动归类')
  }
  async function generate(feature){
    const id=feature==='复盘'?'ai-summary':'ai-classify'
    const orig=$(id).textContent
    $(id).disabled=true
    try{
      const p=await call('preview',{feature,date:dateInput.value,kind:feature==='复盘'?val('rv-kind'):'日'})
      const cloud=p.provider==='云端'
      const msg='<p>'+esc(p.period)+' · '+esc(p.provider)+' · '+esc(p.model)+'</p>'+
        (p.body?'<p>'+esc(p.url)+'</p>'+(cloud?'<p>预计上限 '+esc(p.estimate)+' / 单次预算 '+esc(p.cap)+'。依据填写的费率估算，实际以提供方账单为准。</p>':'')+
        '<p>以下为实际请求体。可在设置中撤回后续调用，已经发送的内容无法收回。</p><pre>'+esc(p.body)+'</pre>':'仅复用已确认结果，不请求模型。')
      if(!await dialog(feature+' · 本次授权',msg,p.body?'仅发送本次':'查看建议')){
        await call('cancel',{token:p.token})
        return
      }
      $(id).textContent='处理中…'
      const r=await call('send',{token:p.token})
      if(feature==='分类')await classify(r)
      else result({...r,summary:true})
    }finally{$(id).disabled=false;$(id).textContent=orig}
  }
  on('ai-summary',()=>generate('复盘'))
  on('ai-classify',()=>generate('分类'))
}
