// Preview and desktop use the same rendering function and a snapshot of today's data.
window.editCard=async function(api){
  if(document.querySelector('#card-editor'))return
  const {card,defaults}=await api('card_layout')
  const en=window.ttLanguage==='en', t=(cn,eng)=>en?eng:cn
  const labels={
    screen:t('屏幕时间','Screen time'),sitting:t('连续使用时间','Current session'),
    chart:t('每小时柱状图','Hourly chart'),apps:t('应用排行榜','Top apps'),
    focus:t('今日专注时长','Focus time'),rounds:t('完成番茄数量','Completed rounds'),
    goal:t('学习目标','Study goal'),breaks:t('今日休息次数','Breaks')
  }
  const dialog=document.createElement('dialog')
  dialog.id='card-editor'
  const row=(id,label,min,max)=>'<label class="ce-range">'+label+'<input type="range" id="ce-'+id+'" min="'+min+'" max="'+max+'"><output></output></label>'
  dialog.innerHTML='<header><h2>'+t('卡片自定义','Customize card')+'</h2>'+
    '<button id="ce-reset">'+t('恢复默认','Reset')+'</button><button id="ce-cancel">'+t('取消','Cancel')+'</button>'+
    '<button id="ce-apply">'+t('完成','Done')+'</button></header>'+
    '<div class="ce-grid"><div class="ce-list"><section><div class="ce-pair"><h3>'+t('显示内容','Content')+'</h3>'+
    '<button id="ce-full">'+t('完整','Full')+'</button><button id="ce-mini">'+t('精简','Compact')+'</button></div>'+
    Object.entries(labels).map(([k,v])=>'<label><input type="checkbox" data-part="'+k+'">'+v+'</label>').join('')+
    '</section><section><h3>'+t('外观设置','Appearance')+'</h3>'+
    '<label>'+t('主题','Theme')+'<select id="ce-theme">'+['浅色','墨黑','深蓝','全透明'].map((c,i)=>'<option value="'+c+'">'+t(c,['Light','Black','Navy','Transparent'][i])+'</option>').join('')+'</select></label>'+
    row('scale',t('卡片大小','Size'),65,140)+row('opacity',t('不透明度','Opacity'),0,100)+
    '<label>'+t('锁定位置','Lock position')+'<input type="checkbox" id="ce-lock"></label></section></div>'+
    '<section class="ce-right"><div class="ce-pair"><h3>'+t('实时预览','Live preview')+'</h3><small id="ce-size"></small></div>'+
    '<div id="ce-scene"><div id="ce-preview" inert></div></div><small role="status" id="ce-note"></small></section></div>'
  document.body.append(dialog)
  const get=id=>dialog.querySelector('#ce-'+id)
  const boxes=Array.from(dialog.querySelectorAll('[data-part]'))
  const host=get('preview'),root=host.attachShadow({mode:'open'}),scene=get('scene')
  const values=()=>({
    fields:boxes.filter(b=>b.checked).map(b=>b.dataset.part),
    scale:Number(get('scale').value),opacity:Number(get('opacity').value),
    locked:get('lock').checked,theme:get('theme').value
  })
  function preview(){
    const layout=values()
    for(const k of ['scale','opacity'])get(k).nextElementSibling.textContent=layout[k]+'%'
    get('opacity').disabled=layout.theme==='全透明'
    get('apply').disabled=!layout.fields.length
    get('note').textContent=layout.fields.length?t('点击完成后，桌面将显示自定义卡片。','Done applies this card to your desktop.'):t('请至少选择一项内容。','Choose at least one item.')
    host.hidden=!layout.fields.length
    if(host.hidden){get('size').textContent='';return}
    host.style.transform='none'
    const options={...card.options,layout,主题:layout.theme,透明度:layout.opacity}
    const size=renderCard(root,'自定义',{...card,options})
    get('size').textContent=size.width+' × '+size.height
    const ratio=Math.min(1,(scene.clientWidth-28)/500,(scene.clientHeight-28)/590)
    host.style.transform='scale('+Math.min(ratio,(scene.clientWidth-28)/size.width,(scene.clientHeight-28)/size.height)+')'
  }
  function setFields(fields){
    boxes.forEach(b=>b.checked=fields.includes(b.dataset.part))
    preview()
  }
  function restore(layout){
    for(const k of ['theme','scale','opacity'])get(k).value=layout[k]
    get('lock').checked=layout.locked
    setFields(layout.fields)
  }
  get('full').onclick=()=>setFields([...defaults.fields,'breaks'])
  get('mini').onclick=()=>setFields(['screen','sitting','focus','rounds'])
  get('reset').onclick=()=>restore(defaults)
  get('cancel').onclick=()=>dialog.close()
  get('apply').onclick=async()=>{
    get('apply').disabled=true
    try{
      await api('card_layout',{layout:values()})
      dialog.close()
      await window.refreshCardSettings()
    }catch(e){get('note').textContent=e.message;get('apply').disabled=false}
  }
  const observer=new ResizeObserver(preview)
  dialog.onclose=()=>{observer.disconnect();dialog.remove()}
  dialog.oninput=preview
  dialog.showModal()
  restore(card.options.layout)
  observer.observe(scene)
}
