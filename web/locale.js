// The host supplies the locale and catalog. Model values remain language independent.
(()=>{
  const en=window.ttLanguage==='en'
  document.documentElement.lang=en?'en':'zh-CN'
  const dictionary=window.ttEnglish||{}
  function translate(text){
    if(!en||!text||!/[一-龥]/.test(text))return text
    const key=text.trim()
    if(Object.hasOwn(dictionary,key))return text.replace(key,dictionary[key])
    let missing=false
    const output=text.replace(/[一-龥]+/g,(word,at)=>{
      if(!Object.hasOwn(dictionary,word)){missing=true;return word}
      const unit=['时','分','秒','毫秒'].includes(word)
      return (!unit&&/[a-z0-9]/i.test(text[at-1]||'')?' ':'')+dictionary[word]+
        (/[a-z0-9]/i.test(text[at+word.length]||'')?' ':'')
    })
    if(missing)return text
    return output.replaceAll('，',', ').replaceAll('。','. ').replaceAll('、',', ')
      .replaceAll('：',': ').replaceAll('（',' (').replaceAll('）',')').replaceAll('？','?')
  }
  window.ttLabel=translate
  const skip='script,style,textarea,code,pre,[translate=no],.rec-title,.app-name'
  function localize(el){
    if(el.matches(skip))return
    if(el.tagName==='OPTION'&&!el.hasAttribute('value'))el.value=el.value
    for(const key of ['placeholder','title','aria-label','label']){
      const input=el.getAttribute(key)
      const output=translate(input)
      if(input!==output)el.setAttribute(key,output)
    }
    for(const child of el.childNodes){
      if(child.nodeType===1)localize(child)
      else if(child.nodeType===3){
        const result=translate(child.data)
        if(result!==child.data)child.data=result
      }
    }
  }
  window.ttLocalize=root=>{
    if(!en)return
    if(root.nodeType===1)localize(root)
    else for(const node of root.children)localize(node)
  }
  document.addEventListener('DOMContentLoaded',()=>{
    const field=document.getElementById('tt-language')
    if(field){
      field.value=window.ttLanguage
      field.onchange=async()=>{
        field.disabled=true
        try{
          const language=field.value
          if(window.pywebview?.api?.set_language){
            await window.pywebview.api.set_language(language)
          }else{
            const r=await fetch('/api/setsettings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:'language',value:language})})
            if(!(await r.json()).ok)throw Error()
          }
          history.replaceState(null,'','#settings')
          location.reload()
        }catch(_){
          field.value=window.ttLanguage
          field.disabled=false
          toast(en?'Could not save language':'语言保存失败',true)
        }
      }
    }
    if(!en)return
    document.title=translate(document.title)
    const observer=new MutationObserver(records=>{
      for(const change of records){
        const el=change.target
        if(el.closest(skip))continue
        if(change.type==='attributes'){
          const key=change.attributeName,old=el.getAttribute(key),next=translate(old)
          if(old!==next)el.setAttribute(key,next)
          continue
        }
        for(const node of change.addedNodes){
          if(node.nodeType===1)localize(node)
          if(node.nodeType===3){
            const result=translate(node.data)
            if(result!==node.data)node.data=result
          }
        }
      }
    })
    localize(document.body)
    observer.observe(document.body,{childList:true,subtree:true,attributes:true,attributeFilter:['placeholder','title','aria-label','label']})
  })
})()
