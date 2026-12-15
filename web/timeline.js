// Timeline requests share a date but have independent viewport and detail revisions.
const timeline = (() => {
  const el=id=>document.getElementById(id);
  const chart=el('gantt'), list=el('slice-list'), inner=el('slice-content');
  const label=el('slice-label'), status=el('slice-status');
  const stamp=t=>new Date(t).toTimeString().slice(0,8);
  const duration=ms=>(ms/1000).toLocaleString('zh-CN',{maximumFractionDigits:3})+' 秒';
  const rowHeight=42;
  let epoch=0, request=0, windowData, date='', selected='', cursor=0, offsetTimer, zoomStack=[];
  const query=p=>readJSON('/api/window?'+new URLSearchParams(p));
  const current=rev=>rev===epoch && date===dateInput.value && currentView==='calendar'&&el('day-strip').open;
  function closeList(){
    request++;
    clearTimeout(offsetTimer);
    list.hidden=true;
    inner.replaceChildren();
    el('slice-toggle').textContent='查看片段';
    el('slice-toggle').setAttribute('aria-expanded','false');
    el('slice-info').hidden=true;
  }
  async function drawRows(){
    if(list.hidden||!windowData)return;
    const rev=epoch, serial=++request, w=windowData;
    const offset=Math.max(0,Math.floor(list.scrollTop/rowHeight)-4);
    try{
      const d=await query({date,start:w.start,end:w.end,offset,limit:Math.ceil(list.clientHeight/rowHeight)+9});
      if(!current(rev)||serial!==request||list.hidden)return;
      inner.style.height=d.count*rowHeight+'px';
      inner.innerHTML=d.rows.map((r,i)=>{
        const id=r.id+'-'+r.part;
        return '<div role="option" aria-setsize="'+d.count+'" aria-posinset="'+(offset+i+1)+'" aria-selected="'+(selected===id)+'" id="slice-'+id+'" data-index="'+i+'" style="top:'+((offset+i)*rowHeight)+'px">'+
          '<time>'+stamp(r.start)+' – '+stamp(r.end)+'</time><span>'+esc([r.app,r.domain,r.title].filter(Boolean).join(' · ')||'仅统计')+'</span><span>'+esc(r.category)+'</span><b>'+duration(r.ms)+'</b></div>';
      }).join('');
      const activate=i=>{
        const r=d.rows[i];
        if(!r)return;
        cursor=offset+i;
        selected=r.id+'-'+r.part;
        for(const item of inner.children)item.setAttribute('aria-selected',item.id==='slice-'+selected);
        list.setAttribute('aria-activedescendant','slice-'+selected);
        const info=el('slice-info');
        info.hidden=false;
        info.textContent='#'+r.id+' · '+stamp(r.start)+' – '+stamp(r.end)+' · '+duration(r.ms)+' · '+[r.app,r.domain,r.title,r.category].filter(Boolean).join(' / ');
      };
      inner.onclick=e=>{
        const item=e.target.closest('[data-index]');
        if(item){activate(+item.dataset.index);list.focus({preventScroll:true})}
      };
      list.onkeydown=e=>{
        const keys={Home:0,End:d.count-1,ArrowUp:cursor-1,ArrowDown:cursor+1,PageUp:cursor-5,PageDown:cursor+5};
        if(!Object.hasOwn(keys,e.key))return;
        e.preventDefault();
        cursor=Math.max(0,Math.min(d.count-1,keys[e.key]));
        list.scrollTop=Math.max(0,(cursor-2)*rowHeight);
        if(d.rows[cursor-offset])activate(cursor-offset);
        else {list.dataset.target=String(cursor);drawRows()}
      };
      if(list.dataset.target!==undefined && d.rows[Number(list.dataset.target)-offset]){
        activate(Number(list.dataset.target)-offset);delete list.dataset.target;
      }
    }catch(e){if(current(rev)&&serial===request)status.textContent='片段读取失败，请刷新'}
  }
  function openList(){
    if(!windowData?.count)return;
    el('slice-toggle').textContent='收起片段';
    el('slice-toggle').setAttribute('aria-expanded','true');
    inner.style.height=windowData.count*rowHeight+'px';
    list.hidden=false;
    list.focus({preventScroll:true});drawRows();
  }
  list.onscroll=()=>{
    request++;clearTimeout(offsetTimer);
    offsetTimer=setTimeout(drawRows,45);
  };
  async function draw(value,range,expand=false){
    if(value!==date){
      date=value;zoomStack=[];windowData=null;closeList();chart.replaceChildren();
      selected='';cursor=0;range=null;label.textContent='';
    }
    const rev=++epoch;
    const pixels=Math.min(1200,Math.max(60,Math.floor(chart.clientWidth)));
    const bounds=range?{start:range.start,end:range.end}:{};
    status.textContent='加载中…';
    try{
      const w=await query({date,pixels,...bounds});
      if(!current(rev))return;
      windowData=w;
      const span=w.end-w.start;
      label.textContent=stamp(w.start)+' – '+(w.end===w.hi?'24:00:00':stamp(w.end));
      status.textContent=w.count+' 条 · 有效 '+duration(w.ms);
      chart.innerHTML=w.bins.map((b,i)=>{
        const title=stamp(b.start)+' – '+stamp(b.end)+' · '+b.count+' 条 · '+duration(b.ms);
        return '<button tabindex="-1" data-bin="'+i+'" class="blk" title="'+esc(title)+'" style="left:'+100*(b.start-w.start)/span+'%;width:'+100*(b.end-b.start)/span+'%;background:'+ganttColor(b)+'"></button>';
      }).join('');
      chart.onclick=e=>{
        const b=w.bins[e.target.dataset.bin];
        if(b)zoom(b,true);
      };
      el('ganttaxis').innerHTML=Array.from({length:6},(_,i)=>'<span>'+stamp(w.start+span*i/6)+'</span>').join('');
      el('slice-back').disabled=!zoomStack.length;
      el('slice-toggle').disabled=!w.count;
      el('slice-more').disabled=span<=1000;
      if(!w.count)closeList();
      else if(expand)openList();
      else if(!list.hidden)drawRows();
    }catch(e){if(current(rev))status.textContent='时间线读取失败，请刷新'}
  }
  function zoom(range,expand=false){
    if(!windowData)return;
    zoomStack.push({start:windowData.start,end:windowData.end,scroll:list.scrollTop,open:!list.hidden});
    closeList();cursor=0;delete list.dataset.target;
    draw(date,range,expand);
  }
  el('slice-more').onclick=()=>{
    const w=windowData;
    if(!w)return;
    const delta=Math.floor((w.end-w.start)/4);
    zoom({start:w.start+delta,end:w.end-delta});
  };
  el('slice-back').onclick=async()=>{
    const prior=zoomStack.pop();
    if(!prior)return;
    closeList();await draw(date,prior,prior.open);
    list.scrollTop=prior.scroll;
  };
  el('slice-reset').onclick=()=>{zoomStack=[];closeList();draw(date,null)};
  el('slice-toggle').onclick=()=>list.hidden?openList():closeList();
  let resize;
  window.addEventListener('resize',()=>{
    clearTimeout(resize);
    resize=setTimeout(()=>{if(currentView==='calendar'&&el('day-strip').open&&date)draw(date,windowData)},180);
  });
  let boundary;
  return {render:d=>{
    if(boundary!==window.dayStart){boundary=window.dayStart;windowData=null;zoomStack=[];closeList()}
    return draw(d.date,windowData)
  }};
})();
