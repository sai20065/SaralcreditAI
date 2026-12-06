import re
# ---- UI
p="munimai/sim_ui/index.html"; s=open(p,encoding="utf-8").read()
def rep(old,new,label):
    global s
    assert old in s,label
    s=s.replace(old,new,1)
rep("function addCard(d){\n  if(d.kind==='fit')add('them',fitHTML(d.data),'cardwrap');\n  else if(d.kind==='readiness'){add('them',readyHTML(d.data),'cardwrap');loadReady();}\n}",
"""function addCard(d){
  let b;
  if(d.kind==='fit')b=add('them',fitHTML(d.data),'cardwrap');
  else if(d.kind==='readiness'){b=add('them',readyHTML(d.data),'cardwrap');loadReady();}
  const prev=b&&b.parentElement.previousElementSibling;
  if(prev){hold=true;feed.scrollTop=Math.max(0,prev.offsetTop-12);}   // keep the spoken-language reply visible above the card
}""","addCard")
rep("let lastLang='en';","let lastLang='en',hold=false;","hold var")
rep("const tick=()=>{k+=2;span.textContent=words.slice(0,k).join('');feed.scrollTop=feed.scrollHeight;","const tick=()=>{k+=2;span.textContent=words.slice(0,k).join('');if(!hold)feed.scrollTop=feed.scrollHeight;","tick")
rep("stopSpeaking();if(ctl)ctl.abort();ctl=new AbortController();stepsReset();","hold=false;stopSpeaking();if(ctl)ctl.abort();ctl=new AbortController();stepsReset();","turn")
rep("""(d.gst_issues?'<p class="empty" style="margin-top:8px">'+d.gst_issues+' entries also hold up your GST draft. Fixing them helps both.</p>':'')""",
"""(d.gst_issues?'<p class="empty" style="margin-top:8px">'+d.gst_issues+(d.gst_issues===1?' entry also holds':' entries also hold')+' up your GST draft. Fixing '+(d.gst_issues===1?'it':'them')+' helps both.</p>':'')""","plural")
open(p,"w",encoding="utf-8").write(s)
# ---- video script
p="video/make_demo2.py"; s=open(p,encoding="utf-8").read()
rep("from make_demo import INIT, FF, run, duration  # noqa: E402  (same overlays and ffmpeg helpers)",
"from make_demo import INIT as _INIT, FF, run, duration  # noqa: E402  (same overlays and ffmpeg helpers)\nINIT = _INIT.replace('#__card h1{font-size:76px', '#__card h1{color:#fff!important;font-size:76px')","init")
rep("        def say(key):\n            mix.append((now(), nar[key][0]))","        def say(key):\n            print('scene', key, round(now(), 1), flush=True)\n            mix.append((now(), nar[key][0]))","say")
rep("            if b - a > 4:\n                fast.append((a + 1.0, b))","            print('wait', label, round(b - a, 1), flush=True)\n            if b - a > 4:\n                fast.append((a + 1.0, b))","fastlog")
open(p,"w",encoding="utf-8").write(s); print("ok")
