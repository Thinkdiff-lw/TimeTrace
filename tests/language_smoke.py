import sys,tempfile,threading,time,json,random,traceback,struct
from http.server import ThreadingHTTPServer
from pathlib import Path
from datetime import datetime,timedelta
root=Path(__file__).resolve().parents[1]
(root/'build').mkdir(exist_ok=True)
sys.path.insert(0,str(root))
import paths
out=Path(tempfile.mkdtemp(dir=root/'build',prefix='language-test-'))
print(out,flush=True)
paths.data_dir=lambda:str(out)
import dashboard,desktop_window,tracker,settings,goals,categories,card_options
desktop_window.EVENT_NAME='Local\\TT-public-demo-'+out.name
card_options.icons=lambda apps:{}
card_options.preferences(主题='浅色',透明度=100)
settings.set_value('widget_visible',True)
settings.set_value('widget_on_top',False)
settings.set_value('sedentary_minutes',60)
goals.set_goal('学习',180)
for app,cat in [('Studio.exe','工作'),('Notes.exe','学习'),('Chat.exe','社交'),('Music.exe','娱乐')]:
 categories.assign(app,cat)
day=datetime.now().replace(hour=0,minute=0,second=0,microsecond=0)
rng=random.Random(27)
db=tracker.init_db()
def add(d,h,m,n,app,domain,title):
 t=int((d+timedelta(hours=h,minutes=m)).timestamp()*1000)
 ms=n*60000
 db.execute('INSERT INTO activity(start_ts,end_ts,active_ms,app,title,url,domain,is_browser) VALUES(?,?,?,?,?,?,?,?)',(t,t+ms,ms,app,title,'https://'+domain if domain else '',domain,int(bool(domain))))
for i in range(1,360):
 d=day-timedelta(days=i)
 if i%19==0:continue
 for h in range(7,23):
  peak=1 if h in (9,10,14,15,16) else .6 if h in (8,11,17,20,21) else .18
  if d.weekday()>4:peak=.24 if h<13 else .75 if h>18 else .47
  n=int(rng.uniform(.45,1)*peak*58)
  add(d,h,0,n,'Notes.exe' if h>17 else 'Studio.exe','','阅读笔记' if h>17 else '界面设计')
for row in [(8,10,36,'Notes.exe','','整理课程笔记'),(8,50,10,'Chat.exe','','晨会沟通'),(9,0,46,'Studio.exe','','设计系统'),(9,50,10,'msedge.exe','github.com','代码评审'),(10,2,43,'msedge.exe','leetcode.com','学习 CSS 布局'),(10,46,12,'Notes.exe','','课堂笔记'),(11,5,38,'Studio.exe','','首页设计'),(11,45,10,'Chat.exe','','讨论配色'),(12,10,22,'Music.exe','','午间音乐'),(13,30,24,'msedge.exe','bilibili.com','旅行纪录片'),(14,5,37,'Studio.exe','','组件设计'),(14,42,16,'msedge.exe','github.com','评审设计稿'),(15,5,44,'Notes.exe','','整理课程笔记'),(16,10,28,'Studio.exe','','设置'),(16,38,10,'Chat.exe','','同步进度')]:
 add(day,*row)
db.commit();db.close()
dashboard.TRACKER_STATUS=dict(health='running',active=True,app='Studio.exe',title='设置',heartbeat=time.monotonic(),sample=int(time.time()*1000),state='计时')
dashboard.sedentary_stats=lambda date:dict(date=date,is_today=True,stale=False,sit_s=2280,longest_s=3300,breaks=6,alerts=1)
server=ThreadingHTTPServer(('127.0.0.1',0),dashboard._Handler)
threading.Thread(target=server.serve_forever,daemon=True).start()
stop=threading.Event()
def heartbeat():
 while not stop.wait(.5):dashboard.TRACKER_STATUS.update(heartbeat=time.monotonic(),sample=int(time.time()*1000))
threading.Thread(target=heartbeat,daemon=True).start()
owner=desktop_window.DesktopWindow(f'http://127.0.0.1:{server.server_port}',stop,lambda _:None,lambda:False,lambda _:None)
done=[]
def run():
 try:
  assert owner.ready.wait(30)
  js=owner.window.evaluate_js
  def wait(cond):
   for _ in range(120):
    if js("Boolean("+cond+")"):return
    time.sleep(.1)
   raise AssertionError((cond,js("[window.ttLanguage,!!window.reviewData,!!window.lastData,document.querySelectorAll('.pref-group').length]")))
  def change(lang):
   js("showView('settings')")
   js(f"document.querySelector('#tt-language').value='{lang}';document.querySelector('#tt-language').dispatchEvent(new Event('change'))")
   wait(f"window.ttLanguage==='{lang}' && window.reviewData && lastData && document.querySelectorAll('.pref-group').length===6")
  wait("window.reviewData && lastData && document.querySelectorAll('.pref-group').length===6")
  assert settings.get('language')=='zh-CN'
  change('en')
  assert settings.get('language')=='en'
  owner.window.resize(960,730)
  for view in ['today','calendar','review','records','reports','settings','work']:
   js(f"showView('{view}')")
   time.sleep(.85)
   assert js("document.documentElement.scrollWidth<=innerWidth"),view
   if view=='reports':
    wait("document.querySelector('.rp-bars') && document.querySelector('#rp-view').innerText.includes('Screen time')")
    js("document.querySelector('[data-period=月]').click()")
    wait("document.querySelector('.rp-month') && document.querySelector('#rp-view').innerText.includes('Monthly total')")
   if view=='records':
    js("document.querySelector('#mode-find').click()")
    time.sleep(.8)
    wait("document.querySelector('.rec-body strong')")
    assert js("document.querySelector('#record-count').textContent.includes('1 day ·')")
    assert js("[...document.querySelectorAll('.rec-body strong')].some(e=>e.textContent==='设置')")
    assert js("[...document.querySelectorAll('#tt-category option')].some(e=>e.value==='学习' && e.textContent==='Study')")
    js("let filter=document.querySelector('#tt-category');filter.value='学习';filter.dispatchEvent(new Event('change',{bubbles:true}))")
    wait("document.querySelector('#tt-category').value==='学习' && !document.querySelector('.rec-body strong[title=设置]') && document.querySelector('.rec-body strong')")
  assert 'Screen time' in owner.widget.evaluate_js("panel.querySelector('article').innerText")
  def check_layout():
   for theme in ['dark','light']:
    js(f"applyTheme('{theme}',false)")
    for view in ['today','calendar','review','records','reports','settings','work']:
     js(f"showView('{view}')")
     time.sleep(.45)
     assert js(f"(document.documentElement.dataset.theme||'light')==='{theme}'"),theme
     assert js("document.documentElement.scrollWidth<=innerWidth"),(theme,view)
     assert js("document.querySelectorAll('.side-nav [aria-current=page]').length===1"),view
    js("showView('settings')")
    for section in range(6):
     js(f"document.querySelectorAll('.pref-nav button')[{section}].click()")
     assert js("document.querySelectorAll('.pref-group:not([hidden])').length===1")
     assert js("document.documentElement.scrollWidth<=innerWidth"),(theme,section)
    js("selectPreference('goals');document.getElementById('goals').closest('details').open=true")
    js("document.scrollingElement.scrollTop=240")
    assert js("document.scrollingElement.scrollTop>0")
    js("showView('review')")
    assert js("document.scrollingElement.scrollTop===0")
    print('PASS',settings.get('language'),theme,flush=True)
  check_layout()
  change('zh-CN')
  check_layout()
  assert settings.get('language')=='zh-CN'
  assert js("document.documentElement.lang==='zh-CN'")
  done.append(True)
 except Exception:traceback.print_exc()
 finally:stop.set();owner.quit()
threading.Thread(target=run,daemon=True).start()
owner.run()
owner.close()
server.shutdown()
assert done
