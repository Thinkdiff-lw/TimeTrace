(() => {
const $ = id => document.getElementById(id);
const button=(id,label)=>'<button type="button" id="'+id+'">'+label+'</button>';
const field=(id,hint,type='text')=>'<input id="'+id+'" type="'+type+'" placeholder="'+hint+'" aria-label="'+hint+'">';
const options=items=>items.map(x=>'<option>'+esc(x)+'</option>').join('');
const seconds=ms=>(ms/1000).toLocaleString('zh-CN',{maximumFractionDigits:3})+' 秒';
const clock=t=>new Date(t).toTimeString().slice(0,8);
const duration=ms=>fmt(ms/1000)+' ('+seconds(ms)+')';
const local=t=>new Date(t-new Date(t).getTimezoneOffset()*60000).toISOString().slice(0,-1);
const json=o=>JSON.stringify(o,null,2);
const run=fn=>async(...args)=>{try{return await fn(...args)}catch(e){toast(e.message,true)}};
const on=(id,fn)=>$(id).onclick=run(fn);
async function api(cmd,p={}){
  const r=await window.pywebview.api.stage(cmd,p);
  if(r.error)throw Error(r.error);
  return r.data;
}
function dialog(title,html,ok='确认'){
  return new Promise(resolve=>{
    const d=document.createElement('dialog');
    d.className='tt-panel';
    d.innerHTML='<h3>'+esc(title)+'</h3>'+html+'<form method="dialog"><button value="cancel">取消</button><button value="yes">'+ok+'</button></form>';
    document.body.append(d);
    d.onclose=()=>{const v={};d.querySelectorAll('input,select,textarea').forEach(el=>v[el.id]=el.value);
      d.remove();resolve(d.returnValue==='yes'?v:null)};
    d.showModal();
  });
}
let cfg,selection=new Set(),back=null,focus=null,ready=false;
const expanded=new Set();
const filters=['to','app','domain','category','min'];
const switches=['favorite','pending','raw'];
const isAdvanced=()=>['fold','find'].includes(pageMode);
function params(){
  const p={page:recordsPage,date:dateInput.value,q:$('record-search').value};
  if(pageMode==='fold')p.fold=Number($('tt-fold').value);
  else {
    p.combine=$('tt-combine').checked;
    filters.forEach(k=>p[k]=$('tt-'+k).value);
    switches.forEach(k=>p[k]=$('tt-'+k).checked);
  }
  return p;
}
function reset(){
  filters.forEach(k=>$('tt-'+k).value='');
  switches.forEach(k=>$('tt-'+k).checked=false);
  $('record-search').value='';
  selection.clear();
  $('tt-all').checked=false;
}
function change(){
  recordsPage=1;selection.clear();$('tt-all').checked=false;focus=null;loadRecords();
}
function locate(r,raw=false){
  followToday=false;back={p:params(),mode:pageMode,scroll:document.querySelector('.page-scroll').scrollTop};
  reset();dateInput.value=r.day;$('tt-raw').checked=raw;
  focus={locate:r.id,at:raw?undefined:r.start};
  setMode('find');
  $('tt-back').hidden=false;
}
function rowHtml(r,i){
  const key=r.id+','+r.part, id=r.id+'-'+r.start;
  const raw=$('tt-raw').checked;
  function content(row,extra=''){
    const title=row.title||row.domain||appLabel(row.app)||'仅统计时长';
    const source=[appLabel(row.app),row.domain].filter(Boolean).join(' · ');
    const time=[row.day,clock(row.start)+' – '+clock(row.end)].filter(Boolean).join(' ');
    return recordBadges(row)+
      '<span class="rec-body"><strong '+(row.title||row.domain||row.app?'translate="no" ':'')+'title="'+esc(title)+'">'+esc(title)+'</strong>'+
      '<span class="rec-meta"><span>'+esc(source)+'</span><time>'+time+'</time>'+extra+'</span></span>'+
      '<span class="rec-duration">'+seconds(row.active_ms)+'</span>';
  }
  if(r.children){
    const info=r.children.length+' 条 · '+(r.merged?'已合并，取消显示合并组可编辑子项':'辅助 '+seconds(r.aux));
    return '<details data-key="'+id+'" '+(expanded.has(id)?'open':'')+'><summary class="rec-row"><span class="rec-toggle">›</span>'+
      content(r,'<span>'+info+'</span>')+'<span class="rec-expand"></span></summary>'+
      r.children.map((c,j)=>'<div class="tt-line rec-row rec-child"><span></span>'+
        content(c,c.hit&&$('record-search').value?'<mark>命中</mark>':'')+
        '<button data-child="'+i+','+j+'">查看原始</button></div>').join('')+'</details>';
  }
  const notes=[r.favorite?'★ 收藏':'',r.version?'有修订':'',r.group?'合并组 '+r.group:'',r.note].filter(Boolean);
  return '<div class="tt-line rec-row" id="tt-row-'+id+'">'+
    (raw?'<span></span>':'<input type="checkbox" data-key="'+key+'" '+(selection.has(key)?'checked':'')+' aria-label="选择记录">')+
    content(r,notes.map(note=>'<span>'+esc(note)+'</span>').join(''))+
    '<button data-index="'+i+'">'+(raw?'来源':'详情与编辑')+'</button></div>';
}
window.stageRecords=run(async revision=>{
  const p={...params(),...focus};
  $('bypage').replaceChildren();
  $('record-count').textContent='查询中…';
  let result;
  try {result=await api('search',p)}catch(e){if(revision!==recordsRevision)return; $('record-count').textContent=e.message;return}
  if(revision!==recordsRevision)return;
  recordsPage=result.page;
  const summary=window.ttLanguage==='en'
    ? result.total+(result.total===1?' entry':' entries')+' · '+result.days+(result.days===1?' day':' days')
    : result.total+' 条 · '+result.days+' 天';
  $('record-count').textContent=summary+' · '+duration(result.ms);
  $('records-page').textContent=result.page+' / '+result.pages;
  $('records-prev').disabled=result.page<=1;$('records-next').disabled=result.page>=result.pages;
  const body=$('bypage');
  body.innerHTML=result.rows.map((r,i)=>'<tr><td colspan="5" class="tt-cell">'+rowHtml(r,i)+'</td></tr>').join('')||'<tr><td colspan="5">无结果，请清除筛选</td></tr>';
  body.querySelectorAll('details').forEach(d=>d.ontoggle=()=>d.open?expanded.add(d.dataset.key):expanded.delete(d.dataset.key));
  body.querySelectorAll('input').forEach(el=>el.onchange=()=>el.checked?selection.add(el.dataset.key):selection.delete(el.dataset.key));
  body.querySelectorAll('[data-index]').forEach(el=>el.onclick=run(()=>edit(result.rows[el.dataset.index])));
  body.querySelectorAll('[data-child]').forEach(el=>el.onclick=()=>{const [a,b]=el.dataset.child.split(',');locate(result.rows[a].children[b],true)});
  if(focus){
    const el=body.querySelector('[id^="tt-row-'+focus.locate+'-'+(focus.at||'')+'"]');
    if(el){el.classList.add('tt-current');el.scrollIntoView({block:'center'})}
    focus=null;
  }
  if(p.raw)$('tt-actions').hidden=true;
});
function categoryBox(){return '<select id="tt-value">'+options(CAT_NAMES)+'</select>'}
async function revise(p){
  const a=await api('revise',p);
  const totals=o=>Object.entries(o).map(([k,v])=>esc(k)+' '+seconds(v)).join('、')||'无';
  const info=(p.action==='batch'?'<p>共匹配 '+a.hits+' 个片段 · '+totals(a.matched)+'</p>':'')+
    '<p>涉及 '+a.count+' 条原始记录，保护 '+a.protected+' 条 · '+a.days.join('、')+'</p><p>原用途 '+totals(a.before)+'</p><p>新用途 '+totals(a.after)+'</p><p>有效时间变化 '+seconds(a.delta)+'</p>'+
    a.detail.map(([i,s,e,m,c])=>'<div>#'+i+' '+local(s)+' 至 '+local(e)+' · '+esc(c)+' '+seconds(m)+'</div>').join('');
  if(!await dialog('确认修订范围',info,'确认保存'))return false;
  await api('revise',{...p,token:a.token});
  selection.clear();$('tt-all').checked=false;
  await load(dateInput.value);toast('已更新，可撤销最近一次修订');
  return true;
}
async function edit(r){
  const head='<p>#'+r.id+' · '+esc(r.why)+' · '+esc(r.basis)+'</p><p translate="no">'+esc(r.title)+' '+esc(r.url)+'</p>';
  if($('tt-raw').checked){await dialog('原始来源',head);return}
  const choice=dialog('片段详情',head+button('tt-locate','定位到当天')+' <select id="tt-op"><option value="category">仅此条修改用途</option><option value="note">备注</option><option value="favorite">切换收藏</option><option value="split">拆分</option><option value="time">修改起止时间</option><option value="invalid">标记无效</option></select>','下一步');
  on('tt-locate',()=>{$('tt-locate').closest('dialog').close();locate(r)});
  const d=await choice;
  if(!d)return;
  const action=d['tt-op'];
  let value,remember=false;
  const scope=r.domain?'domain:'+r.domain:r.app?'app:'+r.app:'';
  const memory=scope&&r.title.trim()?'<p><label>以后遇到相同标题 <select id="tt-remember"><option value="">仅改这次</option><option value="yes">记住 · '+esc(r.domain||r.app)+'</option></select></label></p><p>选择记住会另行确认，将完整标题和来源保存在本机规则中。</p>':'';

  if(['category','note','split','time'].includes(action)){
    const dt=(id,t)=>'<input type="datetime-local" step="0.001" id="'+id+'" value="'+local(t)+'">';
    const v=await dialog('修改整条来源片段','<p>跨日或整点切片会影响同一来源，保存前请核对日期。</p>'+
      (action==='category'?categoryBox()+memory:action==='note'?'<textarea id="tt-value">'+esc(r.note)+'</textarea>':
       action==='split'?'切点 '+dt('tt-value',Math.floor((r.start+r.end)/2)):'开始 '+dt('tt-value',r.fullStart??r.start)+' 结束 '+dt('tt-end',r.fullEnd??r.end)),'预览');
    if(!v)return;
    value=v['tt-value'];remember=v['tt-remember']==='yes';
    if(action==='time')value=[Date.parse(value),Date.parse(v['tt-end'])];
    if(action==='split')value=Date.parse(value);
  }
  if(!await revise({action,value,keys:[[r.id,r.part]]})||!remember)return;
  const fresh=await api('config');
  const same=x=>x.kind==='remember'&&x.host===scope.toLowerCase()&&x.pattern===r.title;
  const rule={kind:'remember',host:scope,pattern:r.title,category:value};
  const request={rules:[rule,...fresh.rules.filter(x=>!same(x))],app:r.app,domain:r.domain,title:r.title};
  const preview=await api('rules',request);
  if(!await dialog('记住这次修正','<p>'+esc(r.domain||r.app)+' · '+esc(r.title)+'</p><p>今后相同来源和标题归为「'+esc(value)+'」。取消只保留本次修正。撤销记录不会停用此规则。</p>','记住并仅用于未来'))return;
  await api('rules',{...request,save:true,version:preview.version});
  cfg.rules=[rule,...cfg.rules.filter(x=>!same(x))];
  drawRules();toast('已记住，规则可在设置中停用');
}
function recordsUI(){
  $('mode-time').insertAdjacentHTML('afterend',button('mode-fold','按活动')+button('mode-find','检索与纠错'));
  document.querySelector('.record-tools').insertAdjacentHTML('afterend',
    '<div class="tt-panel" id="tt-filters" hidden><div class="tt-line"><span id="tt-fold-box">短操作阈值 <select id="tt-fold"><option value="0">关闭</option><option value="5">5 秒</option><option value="10" selected>10 秒</option><option value="30">30 秒</option></select></span>'+
    '<span id="tt-range">从顶部日期至 '+field('tt-to','结束日期','date')+button('tt-7','近 7 天')+button('tt-30','近 30 天')+
    field('tt-app','应用')+field('tt-domain','域名')+'<select id="tt-category"><option value="">全部用途</option></select>'+field('tt-min','最短秒数','number')+
    '<label><input type="checkbox" id="tt-combine" checked>显示合并组</label><label><input type="checkbox" id="tt-pending">待分类</label><label><input type="checkbox" id="tt-favorite">收藏</label><label><input type="checkbox" id="tt-raw">原始视图</label></span>'+
    button('tt-clear','清除筛选')+'<button id="tt-back" hidden>返回结果</button></div>'+
    '<div id="tt-actions"><label><input type="checkbox" id="tt-all">全部匹配（跨页）</label>'+button('tt-batch','批量归类')+button('tt-merge','合并勾选片段')+button('tt-undo','撤销最近修订')+'</div></div>');
  $('tt-fold').value=localStorage.getItem('tt-fold')||'10';
  window.stageMode=m=>{
    $('tt-filters').hidden=!isAdvanced();
    $('tt-range').hidden=m!=='find';$('tt-actions').hidden=m!=='find'||$('tt-raw').checked;
    $('tt-fold-box').hidden=m!=='fold';
    document.querySelector('.page-scroll thead').hidden=isAdvanced();
    ['fold','find'].forEach(k=>$('mode-'+k).classList.toggle('on',m===k));
  };
  for(const m of ['fold','find'])on('mode-'+m,()=>{
    $('tt-category').innerHTML='<option value="">全部用途</option>'+options(CAT_NAMES);setMode(m);
  });
  $('tt-filters').onchange=e=>{
    if(e.target.id==='tt-all')return;
    localStorage.setItem('tt-fold',$('tt-fold').value);window.stageMode(pageMode);change();
  };
  $('record-search').addEventListener('input',()=>{selection.clear();$('tt-all').checked=false});
  for(const n of [7,30])on('tt-'+n,()=>{
    const end=$('tt-to').value||dateInput.value;
    const d=new Date(end+'T12:00');d.setDate(d.getDate()-n+1);
    followToday=false;dateInput.value=todayStr(d);$('tt-to').value=end;change();
  });
  on('tt-clear',()=>{reset();window.stageMode(pageMode);change()});
  on('tt-back',async()=>{
    const {p,mode,scroll}=back;reset();dateInput.value=p.date;$('record-search').value=p.q;
    filters.forEach(k=>$('tt-'+k).value=p[k]||'');switches.forEach(k=>$('tt-'+k).checked=!!p[k]);
    setMode(mode);recordsPage=p.page;await loadRecords();document.querySelector('.page-scroll').scrollTop=scroll;$('tt-back').hidden=true;
  });
  on('tt-undo',()=>revise({action:'undo'}));
  const keys=()=>Array.from(selection,x=>x.split(',').map(Number));
  on('tt-merge',()=>revise({action:'merge',keys:keys()}));
  on('tt-batch',async()=>{
    const v=await dialog('批量归类',categoryBox()+'<p>填写完全相同的标题可限定为当前筛选中该标题的全部记录。</p>'+field('tt-exact','完全相同标题')+'<select id="tt-save"><option value="">只修改历史</option><option value="yes">另存为未来同标题规则</option></select>','预览');
    if(!v)return;
    const exact=v['tt-exact'],value=v['tt-value'];
    if(v['tt-save']&&!exact)throw Error('请填写标题');
    if(await revise({action:'batch',keys:keys(),all:!!exact||$('tt-all').checked,filter:params(),exact,value})&&v['tt-save']){
      cfg.rules.push({kind:'exact',pattern:exact,category:value});await saveRules();
    }
  });
  dateInput.addEventListener('change',()=>{selection.clear();$('tt-all').checked=false});

}

const levels=['完整','标准 · 去参数','简洁 · 应用和域名','仅分类时长','排除'];
const kinds={title:'标题包含',exact:'标题相同',path:'网址路径',domain:'域名',app:'应用'};
const section=(label,body)=>'<details><summary>'+label+'</summary><div>'+body+'</div></details>';
function renderPrivacy(){
  $('tt-policies').innerHTML=Object.entries(cfg.privacy).map(([k,v],i)=>'<div>'+esc(k)+' · '+levels[v]+(k==='*'?'':' <button data-remove="'+i+'">移除</button>')+'</div>').join('');
  $('tt-policies').querySelectorAll('button').forEach(b=>b.onclick=run(async()=>{
    const next={...cfg.privacy};delete next[Object.keys(next)[b.dataset.remove]];await privacy(next);
  }));
}
async function privacy(next){
  if(!await dialog('确认隐私变更','<p>新采集与历史展示立即从严过滤。不会改写旧数据、旧导出或备份。放宽后旧内容可能再次可见。标准模式仍保留标题。</p><pre>'+esc(json(next))+'</pre>'))return;
  await api('privacy',next);location.reload();
}
function drawRules(){
  const list=$('tt-rule-list')
  list.innerHTML=cfg.rules.map((r,i)=>{
    const off='<button data-off="'+i+'">停用</button>'
    if(r.kind==='content'){
      return '<div class="local-words"><label for="words-'+i+'">'+esc(r.category)+'</label>'+
        '<textarea id="words-'+i+'" rows="2" data-words="'+i+'">'+esc(r.pattern.split('|').join('、'))+'</textarea>'+off+'</div>'
    }
    return '<div>'+esc((r.kind==='remember'?'同来源标题':kinds[r.kind])+' '+(r.host||'')+' '+r.pattern+' → '+r.category)+' <button data-up="'+i+'">上移</button>'+off+'</div>'
  }).join('')
  list.querySelectorAll('textarea').forEach(input=>input.oninput=()=>{
    cfg.rules[input.dataset.words].pattern=input.value.split(/[、，,|\n]+/).map(w=>w.trim()).filter(Boolean).join('|')
  })
  $('tt-rule-list').querySelectorAll('button').forEach(b=>b.onclick=()=>{
    if('up' in b.dataset){let i=+b.dataset.up;if(i)cfg.rules.splice(i-1,0,...cfg.rules.splice(i,1))}
    else cfg.rules.splice(+b.dataset.off,1);
    drawRules();
  });
}
async function saveRules(){
  const p={rules:cfg.rules,app:$('tt-ra').value,domain:$('tt-rd').value,url:$('tt-ru').value,title:$('tt-rt').value};
  const r=await api('rules',p);
  const changes=Object.entries(r.impact).map(([name,ms])=>'<li>'+esc(name)+' · '+(ms<1000?ms+' 毫秒':fmt(ms/1000))+'</li>').join('')
  const msg='<p>样例 '+esc(r.result[1]?r.result[0]:'待分类')+' · '+esc(r.result[2])+'</p><p>命中条件 '+esc(r.conflicts.join('、')||'无')+'</p>'+
    '<p>若重算历史，预计影响 '+r.count+' 个片段</p><ul>'+changes+'</ul><p>默认仅影响未来。重算历史需单独确认和备份。</p>'
  const decision=await dialog('测试规则',msg+'<select id="tt-rule-scope"><option value="">仅未来生效</option><option value="history">单独预览历史重算</option></select>','继续');
  if(decision){
    const history=!!decision['tt-rule-scope'];
    if(history&&!await dialog('重算全部历史','<p>将先自动备份，再按此规则集重新计算历史，保留人工修正。预计变化 '+r.count+' 个片段。旧规则将不再参与匹配。</p><pre>'+esc(json(r.impact))+'</pre>','备份并重算'))return;
    await api('rules',{...p,save:true,history,version:r.version});toast('已保存规则版本');
    if(history)await load(dateInput.value);
  }
  cfg=await api('config');drawRules();
}
function settingsUI(){
  $('view-settings').insertAdjacentHTML('afterbegin',
    '<section class="tt-panel" id="card-controls"><h3>桌面卡片</h3>'+
    '<div class="card-control"><label for="widget-mode">显示方式</label><select id="widget-mode">'+
    options(['大号','中号','小号','自定义'])+'<optgroup label="其他样式">'+options(['原版','极简','学习','综合','透明文字'])+'</optgroup></select>'+button('wk-mode','应用并显示')+'</div>'+
    '<div class="card-control"><label for="widget-key">显隐快捷键</label>'+field('widget-key','例如 Ctrl+Alt+W')+button('wk-key','保存快捷键')+'</div>'+
    '<p class="set-tip">主题、透明度与主指标适用于大、中、小号卡片，修改后自动保存。清空快捷键后保存可解除绑定。</p></section>');
  $('widget-mode').value=cfg.widget_mode||'大号';
  $('widget-key').value=cfg.widget_key||'';
  on('wk-mode',async()=>{
    const mode=$('widget-mode').value;
    await api('work',{op:'widget',mode,show:true});
    $('widget-mode').onchange();
    toast('桌面卡片已设为'+mode);
  });
  on('wk-key',async()=>{await api('widgetkey',{key:$('widget-key').value.trim()});toast('快捷键已保存')});
  const html=section('空闲判断与暂停快捷键',
    '<select id="tt-audio"><option value="safe">保守</option><option value="compat">兼容全局音频</option><option value="input">仅输入</option></select><span id="tt-basis"></span><p>无法确认前台音频归属时，保守模式仅依据输入。兼容模式可能计入后台音乐。</p>'+
    field('tt-key','例如 Ctrl+Alt+P')+button('tt-bind','保存快捷键')+' 清空后保存可解绑。')+
    section('分级隐私与网址脱敏','<p>标准模式把 https://user@example.org/page?q=1#top 记录为 https://example.org/page，标题可能含搜索词。多条规则取最严格级别。</p><div id="tt-policies"></div><select id="tt-scope"><option value="*">全局</option><option value="app:">应用</option><option value="domain:">域名</option></select>'+field('tt-target','应用名或域名')+'<select id="tt-level">'+options(levels)+'</select>'+button('tt-private','预览并保存'))+
    section('分类规则','<p>人工指定优先。记住的标题仅匹配相同来源，已有域名映射优先于应用。</p><p>本地识别只读取可见标题。再次添加会补齐预设词。用顿号分隔关键词，多个类别同时命中时沿用基础分类。可编辑或停用草稿，点「测试并预览」确认生效。</p>'+button('tt-content','添加本地识别规则')+'<div id="tt-rule-list"></div><select id="tt-kind">'+Object.entries(kinds).map(([k,v])=>'<option value="'+k+'">'+v+'</option>').join('')+'</select>'+field('tt-pattern','匹配内容')+field('tt-host','限定域名，路径必填')+'<select id="tt-cat"></select>'+button('tt-add','添加到草稿')+'<p>样例测试</p>'+field('tt-ra','应用')+field('tt-rd','域名')+field('tt-rt','标题')+field('tt-ru','网址')+button('tt-test','测试并预览'))+
    section('备份与恢复',`
      <div class="backup-box">
        <div class="backup-line"><strong id="tt-last" role="status"></strong><button id="tt-backup">立即备份</button></div>
        <div class="backup-line"><label><input type="checkbox" id="tt-daily"> 每日自动备份</label>
          <input id="tt-time" type="time" aria-label="每日时间"><button id="tt-schedule">保存计划</button>
        </div>
        <small>保留最近 7 个备份日，手动备份单独保存。错过时间会在下次运行时补备。</small>
        <div class="backup-line"><span id="tt-path" translate="no"></span><button id="tt-dir">选择目录</button></div>
        <small>备份包含未加密的私密记录和设置，请只使用可信目录。</small>
        <div class="backup-line"><strong>备份历史</strong><button id="tt-refresh">刷新</button></div>
        <div id="tt-history"></div>
        <button id="tt-restore">选择备份并校验</button>
      </div>`)+
    section('记录健康检查与浏览器诊断',field('tt-day','诊断日期','date')+'<select id="tt-browser"><option value="">所有浏览器</option>'+options(['chrome.exe','msedge.exe','brave.exe','firefox.exe','opera.exe'])+'</select>'+button('tt-check','开始检查')+button('tt-stop','取消扫描')+button('tt-export','导出匿名摘要')+'<div id="tt-report"></div>');
  $('view-settings').querySelector('.sec').insertAdjacentHTML('afterend','<div class="tt-panel" id="tt-settings">'+html+'</div>');
  $('tt-day').value=dateInput.value;
  $('set-audio').closest('.set-row').hidden=true;
  $('tt-audio').value=cfg.audio;$('tt-key').value=cfg.key||'';
  $('tt-audio').onchange=run(async()=>{await api('audio',{value:$('tt-audio').value});await load(dateInput.value);toast('计时策略已更新')});
  on('tt-bind',async()=>{await api('bind',{key:$('tt-key').value.trim()});toast('快捷键已更新')});
  renderPrivacy();
  on('tt-private',async()=>{
    let k=$('tt-scope').value;
    if(k!=='*'){
      const target=$('tt-target').value.trim().toLowerCase();
      if(!target||/[/:?#]/.test(target))throw Error('请填写应用文件名或纯域名');
      k+=target;
    }
    await privacy({...cfg.privacy,[k]:$('tt-level').selectedIndex});
  });
  drawRules();
  $('tt-cat').innerHTML=options(CAT_NAMES);
  $('tt-cat').onfocus=()=>{const val=$('tt-cat').value;$('tt-cat').innerHTML=options(CAT_NAMES);if(CAT_NAMES.includes(val))$('tt-cat').value=val};
  on('tt-content',()=>{
    for(const [category,pattern] of Object.entries(cfg.content_presets)){
      if(!CAT_NAMES.includes(category))continue
      const existing=cfg.rules.filter(r=>r.kind==='content'&&r.category===category)
      const present=new Set(existing.flatMap(r=>r.pattern.split('|').map(w=>w.toLowerCase())))
      const missing=pattern.split('|').filter(w=>!present.has(w.toLowerCase()))
      if(!existing.length)cfg.rules.push({kind:'content',category,pattern})
      else if(missing.length)existing[0].pattern=[existing[0].pattern,...missing].filter(Boolean).join('|')
    }
    drawRules();
    if(!['tt-ra','tt-rd','tt-rt','tt-ru'].some(id=>$(id).value)){
      $('tt-rd').value='www.bilibili.com';$('tt-rt').value='Python 入门教程';
    }
    toast('请核对草稿并点击测试与预览');
  });
  on('tt-add',()=>{cfg.rules.push({kind:$('tt-kind').value,pattern:$('tt-pattern').value,host:$('tt-host').value,category:$('tt-cat').value});drawRules()});
  on('tt-test',saveRules);
  const tr=(zh,en)=>window.ttLanguage==='en'?en:zh
  const label={merge:tr('合并前','Pre-merge'),export:tr('迁移导出','Export'),daily:tr('自动','Daily'),manual:tr('手动','Manual'),upgrade:tr('升级前','Pre-upgrade'),safety:tr('恢复前','Pre-restore')}
  async function restoreBackup(r){
    if(!r)return
    const message=tr('当前记录','Current records')+' '+r.current[0].toLocaleString()+' → '+r.target[0].toLocaleString()
    const html='<p>'+esc(r.date.replace('T',' '))+' · '+message+'</p><p>'+tr('累计时长','Total time')+' '+fmt(r.current[1]/1000)+' → '+fmt(r.target[1]/1000)+'</p><p>'+tr('将先备份现有数据，再用所选副本替换记录和设置。备份日期之后的记录将从当前列表移除。','Current data will be backed up before records and settings are replaced. Newer records will leave the current list.')+'</p>'
    if(await dialog('备份已通过校验',html,tr('备份并重启恢复','Back up, restart and restore'))){
      const restarting=await api('pending',{folder:r.folder,token:r.token,restart:true})
      toast(restarting?tr('正在重启恢复…','Restarting to restore…'):'已安排下次启动恢复')
    }
  }
  let revision=0
  async function refreshBackups(reset=false){
    const id=++revision
    const state=await api('backups')
    if(id!==revision)return
    $('tt-path').textContent=state.directory
    if(reset){
      $('tt-daily').checked=!!state.schedule
      $('tt-time').value=state.schedule||'20:00'
      $('tt-time').disabled=!state.schedule
    }
    const last=$('tt-last')
    last.style.color=state.error?'#c34b25':''
    last.textContent=state.error?tr(state.error,'Backup failed. Check the folder, permissions and free space.'):
      state.last.date?tr('校验通过 · ','Verified · ')+state.last.date.replace('T',' '):tr('尚未完成备份','No completed backup yet')
    const list=$('tt-history')
    list.replaceChildren()
    if(!state.rows.length)list.textContent=tr('点击「立即备份」创建第一份副本。','Click Back up now to create a copy.')
    for(const r of state.rows){
      const row=document.createElement('div')
      row.className='backup-line'
      const detail=r.invalid?tr('副本不完整','Incomplete copy'):r.date.replace('T',' ')+' · '+r.count.toLocaleString()+tr(' 条',' records')+' · '+(r.size<1048576?Math.ceil(r.size/1024)+' KB':(r.size/1048576).toFixed(1)+' MB')
      row.innerHTML='<span>'+esc(label[r.kind])+'</span><span>'+esc(detail)+'</span><button>'+tr('恢复','Restore')+'</button>'
      row.title=r.folder
      const btn=row.querySelector('button')
      btn.disabled=!!r.invalid
      btn.onclick=run(async()=>{btn.disabled=true;try{await restoreBackup(await api('preview_backup',{folder:r.folder}))}finally{btn.disabled=false}})
      list.append(row)
    }
  }
  const panel=$('tt-backup').closest('details')
  window.refreshSettingsBackups=run(()=>refreshBackups())
  panel.addEventListener('toggle',run(async()=>{if(panel.open)await refreshBackups(true)}))
  on('tt-refresh',()=>refreshBackups())
  on('tt-dir',async()=>{if(await api('directory'))await refreshBackups(true)})
  on('tt-backup',async()=>{
    $('tt-backup').disabled=true
    $('tt-last').textContent=tr('正在备份并校验…','Backing up and verifying…')
    try{await api('backup')}finally{$('tt-backup').disabled=false;await refreshBackups()}
  })
  $('tt-daily').onchange=()=>{$('tt-time').disabled=!$('tt-daily').checked}
  on('tt-schedule',async()=>{
    const time=$('tt-daily').checked?$('tt-time').value:''
    if($('tt-daily').checked&&!time)throw Error(tr('请选择时间','Choose a time'))
    await api('schedule',{time})
    toast('已保存备份计划')
    await refreshBackups(true)
  })
  on('tt-restore',async()=>restoreBackup(await api('restore')))
  let report;
  on('tt-stop',()=>api('cancel'));
  on('tt-check',async()=>{
    const date=$('tt-day').value;
    const r=await api('diagnose',{date,browser:$('tt-browser').value});
    report=r.issues.map(({code,time,ref})=>({code,time,ref}));
    $('tt-report').innerHTML='<p>当前 '+esc(r.health)+' · 最近备份 '+esc(r.backup)+'</p><p>'+esc(Object.entries(r.browsers).map(x=>x.join(' ')).join(' · '))+'</p><p>未连接或过期时请检查扩展是否启用，重新聚焦浏览器后复查。特殊页面可能没有域名。</p><p>'+date+' · 浏览器 '+seconds(r.total)+' · 缺失率 '+(r.missing===null?'无数据':(100*r.missing).toFixed(1)+'%')+' · 另计隐私阻止 '+seconds(r.blocked)+'</p>'+
      esc(Object.entries(r.reasons).map(([k,v])=>k+' '+seconds(v)).join(' · '))+'<p>发现 '+r.issues.length+' 项</p>'+
      r.issues.map((x,i)=>'<button data-issue="'+i+'">'+clock(x.time)+' '+esc(x.code)+' #'+x.ref+'</button>').join('');
    $('tt-report').querySelectorAll('button').forEach(b=>b.onclick=run(async()=>{
      const x=report[b.dataset.issue],row=await api('issue',x);
      if(!await dialog(x.code+' · #'+x.ref,'<p>标记时间 '+local(x.time)+'</p><p>关联原始记录 '+local(row.start)+' 至 '+local(row.end)+' · '+seconds(row.ms)+'</p><p>无有效时间或已排除的记录仅在此显示匿名时间信息。</p>','查看有效片段'))return;
      reset();followToday=false;dateInput.value=date;focus={locate:x.ref};$('tt-raw').checked=true;setMode('find');showView('records');
    }));
  });
  on('tt-export',async()=>{
    if(!report)throw Error('请先完成检查');
    await navigator.clipboard.writeText(json(report));toast('已复制匿名诊断摘要');
  });
}
let livePending=false
async function refreshLive(){
  if(livePending)return
  livePending=true
  let s
  const compact=!$('today-tools').open
  try{s=await api('live',{compact})}finally{livePending=false}
  updateLive(s.health?s:null);
  if($('tt-basis').dataset.liveBasis!==(s.basis||'')){
    $('tt-basis').dataset.liveBasis=s.basis||''
    $('tt-basis').textContent=s.basis||''
  }
  if(compact||!$('today-tools').open)return
  const text=s.error||((s.paused?'手动暂停':s.state||'暂无采样')+' · '+(s.sample?clock(s.sample):'—')+' '+(s.app||'')+' '+(s.title||'')+' '+seconds(s.active_ms||0));
  $('tt-live').textContent=text;
}
function groupSettings(){
  const root=$('view-settings')
  const groups=[]
  const tr=(zh,en)=>window.ttLanguage==='en'?en:zh
  const group=(node,title)=>{
    node.classList.add('pref-group','tt-panel')
    node.querySelector(':scope > .sec-label')?.remove()
    if(!node.querySelector(':scope > h3'))node.insertAdjacentHTML('afterbegin','<h3>'+title+'</h3>')
    groups.push(node)
    return node
  }
  const sectionOf=id=>$(id).closest('.sec')
  const fold=(id,label)=>{
    const el=sectionOf(id)
    el.classList.remove('sec')
    el.querySelector('.sec-label').remove()
    const panel=document.createElement('details')
    panel.innerHTML='<summary>'+label+'</summary>'
    panel.append(el)
    return panel
  }
  const summaryValue=(section,id)=>{
    const value=document.createElement('span')
    value.className='pref-current'
    value.id=id
    section.querySelector('summary').append(value)
  }
  const general=group(sectionOf('set-autostart'),'常规设置')
  general.append(fold('goals','每日目标'))
  const card=group($('card-controls'),'桌面卡片')
  const breaks=group(sectionOf('set-sed'),'休息提醒')
  const repeat=$('set-sednag').closest('.set-row')
  const repeatPanel=document.createElement('details')
  repeatPanel.innerHTML='<summary>'+tr('催促间隔','Repeat every')+'</summary>'
  summaryValue(repeatPanel,'pref-repeat')
  repeatPanel.append(repeat)
  breaks.append(repeatPanel)

  const categories=group(document.createElement('section'),'分类管理')
  const colors=fold('cat-colors','分类名称与颜色')
  colors.open=true
  summaryValue(colors,'pref-category-count')
  categories.append(colors,fold('uncat','应用与网站归类'),$('tt-content').closest('details'))

  const data=group(document.createElement('section'),'数据管理')
  const backup=$('tt-backup').closest('details')
  const backupAction=$('tt-backup').closest('.backup-line')
  backupAction.className='pref-action'
  backupAction.insertAdjacentHTML('afterbegin','<div class="pref-action-label"><strong>'+tr('数据备份','Data backup')+'</strong></div>')
  backupAction.firstElementChild.append($('tt-last'))
  const restore=document.createElement('div')
  restore.className='pref-action'
  restore.innerHTML='<strong>'+tr('从备份恢复','Restore from backup')+'</strong>'
  restore.append($('tt-restore'))
  const exportOptions=fold('set-autoexp',tr('CSV 导出与定时保存','CSV export and schedule'))
  const transfer=$('wk-open').closest('.transfer-tools')
  const migration=document.createElement('details')
  migration.innerHTML='<summary>'+tr('设备迁移','Device transfer')+'</summary>'
  migration.append(transfer)
  backup.querySelector('summary').textContent=tr('自动备份与历史','Scheduled backups and history')
  data.append(backupAction,restore,backup,migration,exportOptions,$('tt-check').closest('details'))

  const advanced=group($('tt-settings'),'高级设置')
  const closedWindow=$('pref-close-window')
  if(closedWindow){
    const behavior=document.createElement('details')
    behavior.innerHTML='<summary>'+tr('关闭窗口','Closing the window')+'</summary>'
    const description=closedWindow.querySelector('.set-tip')
    behavior.append(description)
    closedWindow.replaceWith(behavior)
  }
  const audio=$('tt-audio').closest('details')
  audio.querySelector('summary').after($('set-idle').closest('.set-row'))
  const excluded=fold('ex-apps','不记录的应用与网站')
  summaryValue(excluded,'pref-excluded-count')
  summaryValue($('day-settings'),'pref-day-start')
  advanced.append(excluded,$('day-settings'),audio,$('today-tools'),$('ai-panel'))
  const nav=document.createElement('nav')
  nav.className='pref-nav'
  nav.setAttribute('aria-label','设置分组')
  const paths=[
    'M4 6h16M4 12h16M4 18h16M8 4v4m8 2v4m-6 2v4',
    'M3 4h18v13H3zM8 21h8m-4-4v4',
    'M4 17h16l-2-4V9a6 6 0 0 0-12 0v4zM10 20q2 2 4 0',
    'M3 3h9l10 10-9 9L3 12ZM8 8h.1',
    'M4 6a8 3 0 1 0 16 0 8 3 0 1 0-16 0v12a8 3 0 0 0 16 0V6M4 12a8 3 0 0 0 16 0',
    'M12 2v3m0 14v3M2 12h3m14 0h3M5 5l2 2m10 10 2 2M5 19l2-2M17 7l2-2M5 12a7 7 0 1 0 14 0 7 7 0 1 0-14 0M9 12a3 3 0 1 0 6 0 3 3 0 1 0-6 0'
  ]
  window.selectPreference=id=>{
    const active=$(id).closest('.pref-group')
    groups.forEach((node,index)=>{
      node.hidden=node!==active
      nav.children[index].setAttribute('aria-pressed',String(node===active))
    })
    if(active===data)window.refreshSettingsBackups()
    if(active===card)loadPreview()
  }
  for(const [index,node] of groups.entries()){
    if(!node.id)node.id='pref-'+index
    const link=document.createElement('button')
    link.textContent=node.querySelector('h3').textContent
    link.insertAdjacentHTML('afterbegin',`<svg aria-hidden="true" viewBox="0 0 24 24"><path d="${paths[index]}"/></svg>`)
    link.setAttribute('aria-controls',node.id)
    link.onclick=()=>window.selectPreference(node.id)
    nav.append(link)
  }
  root.prepend(nav)
  root.append(...groups)
  window.selectPreference(general.id)
  const display=document.createElement('div')
  display.id='card-display'
  card.querySelector('.card-control').after(display)
  const layout=document.createElement('div')
  layout.className='pref-card-layout'
  const fields=document.createElement('div')
  fields.className='pref-card-fields'
  fields.append(...card.querySelectorAll(':scope > :not(h3)'))
  const preview=document.createElement('section')
  preview.className='pref-card-preview'
  preview.innerHTML=`<h4>${tr('卡片预览','Card preview')}</h4>
    <div class="pref-card-scene"><div class="pref-card-sample" inert></div></div>
    <p class="pref-card-caption" role="status"></p>`
  layout.append(fields,preview)
  card.append(layout)
  const scene=preview.querySelector('.pref-card-scene')
  const sample=scene.firstElementChild
  const sampleRoot=sample.attachShadow({mode:'open'})
  const mode=$('widget-mode')
  const caption=preview.querySelector('.pref-card-caption')
  let previewCard,displayValues,previewRevision=0
  function drawPreview(){
    const custom=mode.value==='自定义'
    const supported=custom||['大号','中号','小号'].includes(mode.value)
    sample.hidden=!previewCard||!supported
    caption.hidden=!sample.hidden
    if(sample.hidden){
      caption.textContent=supported?tr('正在读取卡片…','Loading card…'):
        tr('点击「应用并显示」查看此样式。','Select Apply and show to see this style.')
      return
    }
    const options=custom?previewCard.options:{...previewCard.options,...displayValues}
    renderCard(sampleRoot,mode.value,{...previewCard,options})
    const article=sampleRoot.querySelector('article')
    const zoom=custom?options.layout.scale/100:1
    const scale=Math.min(1,(scene.clientWidth-24)/(article.offsetWidth*zoom),
      (scene.clientHeight-24)/(article.offsetHeight*zoom))
    sample.style.transform=`scale(${Math.max(0,scale)})`
  }
  const loadPreview=run(async()=>{
    const revision=++previewRevision
    const snapshot=await api('card_layout')
    if(revision!==previewRevision)return
    previewCard=snapshot.card
    drawPreview()
  })
  new ResizeObserver(drawPreview).observe(scene)
  const customize=document.createElement('button')
  customize.id='customize-card'
  customize.textContent=window.ttLanguage==='en'?'Customize card':'卡片自定义'
  card.querySelector('h3').append(customize)
  customize.onclick=run(()=>window.editCard(api))
  const sync=()=>{
    display.querySelectorAll('[data-option]').forEach(row=>{
      row.hidden=!['大号','中号','小号'].includes(mode.value) ||
        (row.dataset.option==='透明度' && $('card-主题').value==='全透明')
    })
    drawPreview()
  }
  mode.onchange=sync
  function draw({choices,values,pinned}){
    displayValues=values
    display.replaceChildren()
    for(const [key,list] of Object.entries({...choices,'置顶':null})){
      const row=document.createElement('div')
      row.className='card-control'
      if(list)row.dataset.option=key
      const control=document.createElement(list?'select':'input')
      control.id='card-'+key
      if(list){
        for(const value of list)control.add(new Option(value+(key==='透明度'?'%':''),value))
        control.value=values[key]
      }else{
        control.type='checkbox'
        control.checked=pinned
      }
      const label=document.createElement('label')
      label.htmlFor=control.id
      label.textContent=key==='置顶'?'始终置顶':key
      row.append(label,control)
      display.append(row)
      control.onchange=run(async()=>{
        const value=list?list[control.selectedIndex]:control.checked
        control.disabled=true
        try{
          const snapshot=await api('card_display',{key,value})
          displayValues=snapshot.values
          sync()
        }
        catch(e){await window.refreshCardSettings();throw e}
        finally{control.disabled=false}
      })
    }
    sync()
  }
  window.refreshCardSettings=run(async()=>{
    const [snapshot,current]=await Promise.all([api('card_display'),api('config')])
    mode.value=current.widget_mode||'大号'
    draw(snapshot)
    if(!card.hidden)await loadPreview()
  })
  window.refreshCardSettings()
}
async function start(){
  if(ready||!window.pywebview?.api?.stage)return;
  ready=true;
  try{cfg=await api('config')}catch(e){ready=false;setTimeout(start,2000);return}
  recordsUI();settingsUI();
  window.setupReview({$,button,options,clock,seconds,local,api,run,on,dialog,revise,reset,locate});
  window.setupWork({$,button,options,clock,seconds,local,api,run,on,dialog,revise,locate});
  window.setupAssistant({$,api,button,on,run,dialog,locate,addRule:async rule=>{
    cfg.rules.push(rule);
    drawRules();
    await saveRules();
  }});
  groupSettings();
  $('today-tools').insertAdjacentHTML('beforeend','<div id="tt-live" aria-label="当前采集详情"></div>');
  $('today-tools').addEventListener('toggle',()=>{if($('today-tools').open)run(refreshLive)();else $('tt-live').textContent=''})
  $('live-label').onclick=()=>{showView('settings');window.selectPreference('today-tools');$('today-tools').open=true;$('today-tools').scrollIntoView({block:'center'})};
  if(cfg.notice)toast(cfg.notice);
  visibleInterval(()=>{if(!document.hidden&&!window.hostHidden&&['today','settings'].includes(currentView))refreshLive().catch(()=>{$('tt-live').textContent='数据过期'})},1000);
  await refreshLive();
}
window.addEventListener('pywebviewready',run(start));run(start)();
})();
