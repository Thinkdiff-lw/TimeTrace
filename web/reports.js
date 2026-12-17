// Report graphics use the same filtered snapshot as the Markdown report.
window.setupReports=($,run)=>{
 const en=window.ttLanguage==='en', t=(cn,us)=>en?us:cn
 const root=$('view-reports'), kind=$('rv-kind')
 const days=en?'Mon Tue Wed Thu Fri Sat Sun'.split(' '):[...'一二三四五六日']
 const fmt=ms=>{
   if(!ms)return '0'+t('分','m')
   if(ms<60000)return '<1'+t('分','m')
   const m=Math.floor(ms/60000),h=Math.floor(m/60)
   return (h?h+t('小时','h '):'')+(m%60?m%60+t('分','m'):'')
 }
 const panel=(title,html)=>'<section><h3>'+title+'</h3>'+html+'</section>'
 const empty='<p>'+t('暂无记录','No activity')+'</p>'
 const day=s=>new Date(s+'T12:00:00')
 let selected, period
 const controls=document.createElement('div')
 controls.className='rp-tools'
 controls.innerHTML='<div class="heat-toggle">'+['周','月'].map((k,i)=>'<button data-period="'+k+'">'+t(k+'报',['Weekly','Monthly'][i])+'</button>').join('')+'</div>'+
   '<button id="rp-back" aria-label="'+t('上一周期','Previous period')+'">‹</button><b id="rp-date"></b><button id="rp-next" aria-label="'+t('下一周期','Next period')+'">›</button><button id="rp-today">'+t('今天','Today')+'</button><button id="rp-export">'+t('导出图片','Export PNG')+'</button>'
 const report=document.createElement('div')
 report.id='rp-view'
 const menu=document.createElement('div')
 menu.id='rp-menu'
 menu.innerHTML='<button id="rp-toggle" aria-expanded="false" aria-controls="rp-options">'+t('导出','Export')+'⌄</button><div id="rp-options" hidden></div>'
 controls.append(menu)
 const list=menu.lastElementChild
 list.append(controls.querySelector('#rp-export'),$('rv-copy'),$('rv-save'),$('rv-auto').parentNode)
 $('rv-path').hidden=true
 root.append(controls,report)
 const toggle=$('rp-toggle')
 function expand(open){
   list.hidden=!open
   toggle.setAttribute('aria-expanded',String(open))
 }
 toggle.onclick=()=>expand(list.hidden)
 list.onclick=e=>{if(e.target.closest('button'))expand(false)}
 document.addEventListener('click',e=>{if(!menu.contains(e.target))expand(false)})
 document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!list.hidden){expand(false);toggle.focus()}})
 kind.hidden=true
 kind.value='周'
 controls.onclick=e=>{
   const k=e.target.dataset.period
   if(k){kind.value=k;window.reviewRefresh()}
 }
 function shift(n){
   const d=day(dateInput.value)
   if(kind.value==='月'){d.setDate(1);d.setMonth(d.getMonth()+n)}
   else d.setDate(d.getDate()+n*7)
   dateInput.value=todayStr(d)
   dateInput.onchange()
 }
 $('rp-back').onclick=()=>shift(-1)
 $('rp-today').onclick=()=>$('today').click()
 $('rp-next').onclick=()=>shift(1)
 function ranking(rows,icons){
   return rows.map(([name,v])=>{
     const label=appLabel(name)
     const icon=icons[name]?.startsWith?.('data:image/png;base64,')?'<img alt="" src="'+icons[name]+'">':'<i>'+esc(label.slice(0,1).toUpperCase())+'</i>'
     return '<div class="rp-app">'+icon+'<span dir="auto">'+esc(label)+'</span><b>'+fmt(v)+'</b><div><div style="width:'+100*v/rows[0][1]+'%"></div></div></div>'
   }).join('')||empty
 }
 function categories(d){
   if(!d.total)return empty
   let end=0
   const stops=d.cats.map(([,v,c])=>{
     const start=end
     end+=100*v/d.total
     return c+' '+start+'% '+end+'%'
   })
   return '<div class="rp-ring" style="background:conic-gradient('+stops+')"><b>'+fmt(d.total)+'</b></div>'+
     d.cats.map(([name,v,c])=>'<div class="rp-cat"><i style="background:'+c+'"></i>'+esc(name)+'<small>'+Math.round(100*v/d.total)+'%</small><b>'+fmt(v)+'</b></div>').join('')
 }
 function week(d){
   const peak=Math.max(...d.days.map(x=>x.total))
   const delta=d.total-d.prev
   const comparison=!d.prev||!d.total?'—':!delta?t('持平','No change'):(delta>0?'+':'−')+fmt(Math.abs(delta))
   const chart=d.days.map(({date,total},i)=>'<div title="'+date+'"><strong>'+(total?fmt(total):total===0?'—':'')+'</strong><i style="height:'+(total?Math.max(2,total/peak*142):0)+'px;background:'+(total===peak?'#059769':'#93dfc2')+'"></i><span>'+days[i]+'</span></div>').join('')
   report.innerHTML='<section class="rp-stats"><div>'+t('本周屏幕时间','Screen time')+'<b>'+fmt(d.total)+'</b></div><div>'+t('记录日均','Per active day')+'<b>'+(d.count?fmt(d.total/d.count):'—')+'</b></div><div>'+ (d.partial?t('比上周同期','vs same days last week'):t('比上周','vs last week'))+'<b>'+comparison+'</b></div></section>'+
    '<section class="rp-bars">'+chart+'</section><div class="rp-cols">'+panel(t('应用排行','Top apps'),ranking(d.apps,d.icons))+panel(t('用途分布','Categories'),categories(d))+'</div>'
 }
 function month(d){
   const first=d.days[0].date, offset=(day(first).getDay()+6)%7
   const peak=Math.max(...d.days.map(x=>x.total))
   const cells=d.days.map(({date,total},i)=>{
     const level=total?Math.ceil(5*total/peak):0
     return '<button data-day="'+date+'" data-level="'+level+'" '+(i?'':'style="grid-column:'+(1+offset)+'"')+(total===null?' disabled':'')+'>'+(i+1)+'<small>'+(total?fmt(total):total===0?'—':'')+'</small></button>'
   }).join('')
   report.innerHTML='<div class="rp-cols rp-month">'+panel(t('每日使用时长','Daily screen time'),'<div class="rp-key">'+t('少','Less')+'<i></i>'+t('多','More')+'</div><div class="rp-grid">'+days.map(s=>'<span>'+s+'</span>').join('')+cells+'</div>')+
     panel(t('本月使用','Monthly total'),'<strong>'+fmt(d.total)+'</strong><p>'+t('记录日均 ','Per active day ')+(d.count?fmt(d.total/d.count):'—')+'</p><div id="rp-detail"></div>')+'</div>'
   function choose(row){
     selected=row?.date
     for(const b of report.querySelectorAll('[data-day]'))b.setAttribute('aria-pressed',b.dataset.day===selected)
     $('rp-detail').innerHTML=row?'<h3>'+selected.slice(5)+' · '+days[(day(selected).getDay()+6)%7]+'</h3><strong>'+fmt(row.total)+'</strong>'+ranking(row.apps,d.icons):empty
   }
   choose(d.days.find(x=>x.date===selected&&x.total!==null)||d.days.findLast(x=>x.total)||d.days.findLast(x=>x.total!==null))
   report.querySelector('.rp-grid').onclick=e=>{
     const btn=e.target.closest('[data-day]')
     if(btn)choose(d.days.find(x=>x.date===btn.dataset.day))
   }
 }
 $('rp-export').onclick=run(async()=>{
   const date=period
   const png=await snapshot(report,$('rp-date').textContent)
   if(await window.pywebview.api.export_report_image(date,png))toast(t('图片已保存','Image saved'))
 })
 return {
   pending(){ toggle.disabled=true;expand(false) },
   show(k,d){
     for(const b of controls.querySelectorAll('[data-period]'))b.setAttribute('aria-pressed',b.dataset.period===k)
     period=d.days[0].date
     $('rp-date').textContent=k==='周'?period+' – '+d.days.at(-1).date.slice(period.slice(0,4)===d.days.at(-1).date.slice(0,4)?5:0):period.slice(0,7)
     toggle.disabled=false
     if(k==='周')week(d)
     else month(d)
   }
 }
}

// Rasterize just the report, using embedded app icons and no external resources.
async function snapshot(source,caption){
 const copy=source.cloneNode(true)
 const originals=[source,...source.querySelectorAll('*')]
 const nodes=[copy,...copy.querySelectorAll('*')]
 const bg=getComputedStyle(source).getPropertyValue('--fill')
 const ink=getComputedStyle(source).color
 const w=source.offsetWidth+48,h=source.offsetHeight+90
 nodes.forEach((node,i)=>{
   const css=getComputedStyle(originals[i])
   for(const key of css)node.style.setProperty(key,css.getPropertyValue(key))
   node.style.transition='none'
   node.style.animation='none'
 })
 const xml=new XMLSerializer().serializeToString(copy)
 const svg='<svg xmlns="http://www.w3.org/2000/svg" width="'+w*2+'" height="'+h*2+'" viewBox="0 0 '+w+' '+h+'"><rect width="100%" height="100%" fill="'+bg+'"/><text x="24" y="41" fill="'+ink+'" font-family="Segoe UI" font-size="22" font-weight="600">TimeTrace  ·  '+caption+'</text><foreignObject x="24" y="64" width="'+(w-48)+'" height="'+(h-64)+'">'+xml+'</foreignObject></svg>'
 const img=new Image()
 img.src='data:image/svg+xml;charset=utf-8,'+encodeURIComponent(svg)
 await img.decode()
 const canvas=document.createElement('canvas')
 canvas.width=w*2
 canvas.height=h*2
 canvas.getContext('2d').drawImage(img,0,0)
 return canvas.toDataURL('image/png').split(',')[1]
}

