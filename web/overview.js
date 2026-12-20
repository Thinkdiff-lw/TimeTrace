// Shared navigation and home cards. Keep all record calculations in the existing summary.
const navPaths={
 today:'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
 calendar:'M4 6h7v4H4z M9 14h11v4H9z M3 3v18',
 review:'M4 20V9 M10 20V3 M16 20V12 M22 20V6',
 reports:'M5 3h10l4 4v14H5z M14 3v6h5 M9 13h6 M9 17h4',
 records:'M19 11a8 8 0 1 1-16 0 8 8 0 1 1 16 0 M17 17l5 5',
 work:'M9 2h6 M12 2v3 M18 7l2-2 M12 13V8 M20 13a8 8 0 1 1-16 0 8 8 0 1 1 16 0',
 settings:'M3 6h4m4 0h10M3 12h10m4 0h4M3 18h4m4 0h10 M11 6a2 2 0 1 1-4 0 2 2 0 1 1 4 0 M17 12a2 2 0 1 1-4 0 2 2 0 1 1 4 0 M11 18a2 2 0 1 1-4 0 2 2 0 1 1 4 0'
}
document.querySelectorAll('.side-nav button').forEach(b=>{
 b.insertAdjacentHTML('afterbegin','<svg aria-hidden="true" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-linejoin="round" stroke-linecap="round" stroke-width="1.55"><path d="'+navPaths[b.dataset.view]+'"/></svg>')
})
document.getElementById('time-detail').onclick=()=>showView('calendar')
document.getElementById('hour-detail').onclick=()=>showView('review')
document.getElementById('goal-edit').onclick=()=>window.editDailyGoal(null)
window.editDailyGoal=category=>{
 showView('settings')
 window.selectPreference?.('goals')
 document.getElementById('goals').closest('details')?.setAttribute('open','');document.getElementById('goals').scrollIntoView({block:'center'})
 const field=[...document.querySelectorAll('#goals .gmin')].find(el=>el.dataset.name===category)
 if(field){field.focus();field.select()}
}
function renderHomeCards(d){
 const get=id=>document.getElementById(id)
 const today=d.date===todayStr(),h=new Date().getHours()
 get('welcome').textContent=today?(h<6?'夜深了':h<12?'早上好':h<14?'中午好':h<18?'下午好':'晚上好'):'当日概览'
 get('welcome').dataset.date=new Date(d.date+'T12:00:00').toLocaleDateString(document.documentElement.lang,{weekday:'long',month:'long',day:'numeric'})
 const live=today&&d.tracker?.health==='running'&&!d.tracker.paused&&!d.tracker.locked&&!d.tracker.excluded
 get('usage-state').textContent=live?'● 实时':''
 get('mini-hours').innerHTML=(d.hours||[]).map((v,i)=>'<i title="'+i+' 时 · '+fmt(v)+'" style="height:'+Math.max(4,Math.min(100,v/36))+'%" class="'+(v?'used':'')+'"></i>').join('')
 const goals=d.goals||{}
 const cat=goals['学习']?'学习':Object.keys(goals).find(k=>goals[k]>0)
 const target=cat?goals[cat]*60:0,used=cat?(d.by_category||[]).find(c=>c.name===cat)?.seconds||0:0
 const pct=target?Math.round(used*100/target):0
 get('goal-caption').textContent=cat?cat+' · 每日目标':'每日目标'
 get('progress-arc').style.strokeDasharray=Math.min(100,pct)+' 100'
 get('progress-num').textContent=target?pct+'%':'—'
 get('goal-stats').innerHTML=target?'<small>目标</small><b>'+fmt(target)+'</b><small>'+(used>target?'已超出':'剩余')+'</small><b>'+fmt(Math.abs(target-used))+'</b>':'<small>尚未设置</small><button type="button">添加目标</button>'
 if(!target)get('goal-stats').querySelector('button').onclick=get('goal-edit').onclick
}
function renderDateWeek(key){
 const week=document.getElementById('date-week')
 const d=new Date(key+'T12:00:00')
 if(!week||isNaN(d))return
 d.setDate(d.getDate()-(d.getDay()+6)%7)
 week.innerHTML=Array.from(window.ttLanguage==='en'?['Mon','Tue','Wed','Thu','Fri','Sat','Sun']:'一二三四五六日',(label,i)=>{
   const day=new Date(d);day.setDate(day.getDate()+i)
   const k=todayStr(day)
   return '<button data-date="'+k+'" aria-pressed="'+(key===k)+'"><small>'+label+'</small>'+day.getDate()+'</button>'
 }).join('')
 week.onclick=e=>{
   const k=e.target.closest('button')?.dataset.date
   if(k){dateInput.value=k;dateInput.dispatchEvent(new Event('change'))}
 }
}
