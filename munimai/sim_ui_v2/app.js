/* SaralcreditAI front end. Plain JavaScript, no build step. Sections: helpers, routing, chat and voice, side panel, close the month, insights. */
const $=id=>document.getElementById(id);
const esc=s=>String(s==null?'':s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const MAX_MB=5;   // the public site's upload limit (PUBLIC_MAX_UPLOAD_MB); photos are shrunk before this is checked
let lang=localStorage.getItem('munim_lang')||'en';
let state='idle',ctl=null,player=null,clipQ=[],clipsDone=true,levelRAF=0,curQ='',lastLang='en',hold=false;
let munimId=localStorage.getItem('munim_id');
if(!munimId){munimId=(crypto.randomUUID?crypto.randomUUID():String(Date.now())+Math.random().toString(16).slice(2));localStorage.setItem('munim_id',munimId);}
const H={'X-Munim-Id':munimId};
const JH={...H,'Content-Type':'application/json'};
const t=k=>(T[lang]&&T[lang][k]!=null)?T[lang][k]:T.en[k];
const icons=()=>window.lucide&&lucide.createIcons();
const feed=$('feed'),col=$('col'),msg=$('msg'),orb=$('orb');
const api=async(path,opt={})=>{const r=await fetch(path,opt);if(!r.ok)throw new Error('HTTP '+r.status);return r.json();};
const post=(path,body)=>api(path,{method:'POST',headers:JH,body:JSON.stringify(body||{})});
const money=n=>'₹'+Math.round(n).toLocaleString('en-IN');
const rupees=p=>money((p||0)/100);

/* ---------- toasts, dialogs ---------- */
function toast(text,kind){
  const el=document.createElement('div');el.className='toast';el.innerHTML='<i data-lucide="'+(kind==='err'?'circle-alert':'circle-check')+'"></i><span>'+esc(text)+'</span>';
  $('toasts').appendChild(el);icons();setTimeout(()=>el.remove(),3800);
}
let dlgOpener=null;
function focusables(root){return [...root.querySelectorAll('a[href],button:not([disabled]),input:not([disabled]),select,textarea,[tabindex]:not([tabindex="-1"])')].filter(e=>e.offsetParent!==null);}
function openDlg(el,focusEl){
  dlgOpener=document.activeElement;el.classList.add('on');
  setTimeout(()=>(focusEl||focusables(el)[0]||el).focus(),30);
}
function closeDlg(el){el.classList.remove('on');if(dlgOpener&&dlgOpener.focus)dlgOpener.focus();dlgOpener=null;}
document.addEventListener('keydown',e=>{
  const open=document.querySelector('.scrim.on');if(!open)return;
  if(e.key==='Escape'){closeDlg(open);return;}
  if(e.key==='Tab'){const f=focusables(open);if(!f.length)return;const a=f[0],b=f[f.length-1];
    if(e.shiftKey&&document.activeElement===a){e.preventDefault();b.focus();}else if(!e.shiftKey&&document.activeElement===b){e.preventDefault();a.focus();}}
});
function confirmBox(title,text,go){
  return new Promise(res=>{
    $('cfmH').textContent=title;$('cfmP').textContent=text;$('cfmNo').textContent=t('cancel');$('cfmYes').textContent=go;
    const done=v=>{closeDlg($('cfm'));$('cfmNo').onclick=$('cfmYes').onclick=null;res(v);};
    $('cfmNo').onclick=()=>done(false);$('cfmYes').onclick=()=>done(true);openDlg($('cfm'),$('cfmNo'));
  });
}

/* ---------- theme ---------- */
function applyTheme(th){
  if(th)document.documentElement.setAttribute('data-theme',th);else document.documentElement.removeAttribute('data-theme');
  const dark=th==='dark'||(!th&&matchMedia('(prefers-color-scheme:dark)').matches);
  $('themeBtn').innerHTML='<i data-lucide="'+(dark?'sun':'moon')+'"></i>';icons();
}
$('themeBtn').onclick=()=>{const dark=document.documentElement.getAttribute('data-theme')==='dark'||(!document.documentElement.getAttribute('data-theme')&&matchMedia('(prefers-color-scheme:dark)').matches);
  const n=dark?'light':'dark';localStorage.setItem('munim_theme',n);applyTheme(n);};

/* ---------- language ---------- */
function setLang(l){
  lang=l;localStorage.setItem('munim_lang',l);document.documentElement.lang=l;
  document.querySelectorAll('.seg button').forEach(b=>b.setAttribute('aria-pressed',b.dataset.l===l));
  document.querySelectorAll('[data-i]').forEach(e=>{e.textContent=t(e.dataset.i);});
  msg.placeholder=t('ph');$('convLbl').textContent=t('convS');$('convLbl').parentElement.title=t('conv');$('reviewLbl').textContent=t('review');
  $('dropT').innerHTML=esc(t('drop'))+'<small>'+esc(t('dropS'))+'</small>';
  $('setupH').textContent=t('sH');$('setupP').textContent=t('sP');$('bNameL').textContent=t('sN');$('bGstL').textContent=t('sG');$('bGstH').textContent=t('sGH');
  $('setupSave').textContent=t('save');$('setupSkip').textContent=t('skip');
  document.querySelectorAll('[data-iph]').forEach(e=>{e.placeholder=t(e.dataset.iph);});
  if(state==='idle')status(esc(t('say')));
  if(!col.querySelector('.msg'))renderWelcome();
  if(route==='portfolio'){renderClose();renderInsights();renderIntel();}if(route==='myfile')renderMyFile();
  paintRecv(true);paintComp();paintMyDocs();
}
document.querySelectorAll('.seg button').forEach(b=>b.onclick=()=>setLang(b.dataset.l));

/* ---------- routing ---------- */
let route='chat';
function setRoute(r,push){
  if(r==='panel'){setSide(!$('side').classList.contains('open'));return;}
  // Close / Insights / Intelligence are now one "Business Portfolio" view.
  const alias={close:'portfolio',insights:'portfolio',intel:'portfolio'};
  const goto=alias[r]||r;
  if(!['chat','portfolio','myfile'].includes(goto))r='chat';else r=goto;
  route=r;$('app').dataset.route=r;
  const ids={chat:'v-chat',portfolio:'v-portfolio',myfile:'v-myfile'};
  Object.entries(ids).forEach(([k,id])=>{const el=$(id);if(el)el.classList.toggle('on',k===r);});
  document.querySelectorAll('#tabs button').forEach(b=>b.setAttribute('aria-selected',b.dataset.route===r));
  document.querySelectorAll('#bnav button').forEach(b=>{if(b.dataset.route===r)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current');});
  setSide(false);
  if(push!==false&&location.hash!=='#'+r)history.replaceState(null,'','#'+r);
  if(r==='portfolio'){loadClose();loadInsights();loadIntel();}
  if(r==='myfile')renderMyFile();
  document.title='SaralcreditAI · '+({chat:t('nChat'),portfolio:t('nPortfolio'),myfile:t('nFile')}[r]);
}
document.querySelectorAll('#tabs button,#bnav button').forEach(b=>b.onclick=()=>setRoute(b.dataset.route));
addEventListener('hashchange',()=>setRoute(location.hash.slice(1),false));
// Business Portfolio sub-section anchors
document.querySelectorAll('#bpSub a').forEach(a=>a.onclick=e=>{
  e.preventDefault();const el=document.getElementById(a.dataset.go);
  if(el)el.scrollIntoView({behavior:'smooth',block:'start'});
  document.querySelectorAll('#bpSub a').forEach(x=>x.classList.toggle('on',x===a));
});
document.querySelectorAll('#ptabs button').forEach(b=>b.onclick=()=>{
  document.querySelectorAll('#ptabs button').forEach(x=>x.setAttribute('aria-selected',x===b));
  document.querySelectorAll('.pane').forEach(p=>p.classList.toggle('on',p.id==='p-'+b.dataset.p));
  if(b.dataset.p==='plan')loadPlan();
  if(b.dataset.p==='trace')loadSystem();
  if(b.dataset.p==='ready')loadComp();
  if(b.dataset.p==='files'&&!GEN.kinds)initGen();
});
const setSide=o=>{$('side').classList.toggle('open',o);$('sideBtn').setAttribute('aria-expanded',o);};
$('sideBtn').onclick=()=>setSide(!$('side').classList.contains('open'));
$('sideClose').onclick=()=>setSide(false);
$('optBtn').onclick=()=>{const o=!$('dockopts').classList.contains('open');$('dockopts').classList.toggle('open',o);$('optBtn').setAttribute('aria-expanded',o);};
addEventListener('keydown',e=>{if(e.key==='Escape'&&!document.querySelector('.scrim.on'))setSide(false);});

/* ---------- chat: state and steps ---------- */
function status(html){$('status').innerHTML=html||'';}
function setState(s,line){
  state=s;orb.dataset.s=s;orb.setAttribute('aria-label',s==='idle'?'Speak':'Stop');
  const ic={idle:'mic',listening:'mic',thinking:'loader-circle',speaking:'volume-2'}[s];
  orb.innerHTML='<i data-lucide="'+ic+'"></i>';icons();
  status(line||(s==='idle'?esc(t('say')):s==='listening'?esc(t('listen')):s==='thinking'?'':esc(t('speak'))));
}
const dropWelcome=()=>{col.querySelectorAll('.welcome,.welcome2').forEach(h=>h.remove());};
function add(side,html,cls=''){dropWelcome();const m=document.createElement('div');m.className='msg '+side;m.innerHTML='<div class="bubble '+cls+'">'+html+'</div>';col.appendChild(m);feed.scrollTop=feed.scrollHeight;icons();return m.firstChild;}
function renderWelcome(){
  col.innerHTML=`<div class="welcome2"><h1>${esc(t('hello'))}</h1><p class="lede">${esc(t('v2sub'))}</p>
   <button type="button" class="bigmic" id="tk1" aria-label="${esc(t('tapSpeak'))}"><i data-lucide="mic"></i></button>
   <div class="mic-hint">${esc(t('tapSpeak'))}</div>
   <div class="ideas">${t('ideas').map(q=>`<button class="idea"><i data-lucide="message-circle"></i><span>${esc(q)}</span></button>`).join('')}</div>
   <div class="alt"><button type="button" class="ghost sm" id="tk2"><i data-lucide="receipt-text"></i>${esc(t('up'))}</button>
    <button type="button" class="ghost sm" id="tk3"><i data-lucide="calendar-check"></i>${esc(t('c3t'))}</button></div>
   <div class="proof" id="proof"></div></div>`;
  col.querySelectorAll('.idea').forEach(b=>b.onclick=()=>sendText(b.querySelector('span').textContent));
  $('tk1').onclick=()=>listen();$('tk2').onclick=()=>$('file').click();$('tk3').onclick=()=>setRoute('close');icons();
  api('/sim/facts').then(f=>{const p=$('proof');if(!p)return;
    p.innerHTML=[[f.clauses,'proofClauses'],[f.schemes,'proofSchemes'],[f.languages,'proofLangs']].map(([n,k])=>'<div><b class="num">'+Number(n).toLocaleString('en-IN')+'</b><span>'+esc(t(k))+'</span></div>').join('');}).catch(()=>{});
}
let stepT0=0,curStep=null;
function stepsReset(){stepT0=performance.now();curStep=null;$('steps').innerHTML='';}
function markDone(c,now){c.li.className='done';c.li.querySelector('.tick').innerHTML='<i data-lucide="check"></i>';c.li.querySelector('time').textContent=((now-c.t)/1000).toFixed(1)+'s';}
function stepNow(id,label){
  const ol=$('steps'),now=performance.now();if(curStep)markDone(curStep,now);
  const li=document.createElement('li');li.className='now';li.innerHTML='<span class="tick"></span>'+esc(label)+'<time></time>';ol.appendChild(li);curStep={li,t:now};icons();
}
function stepsEnd(){if(curStep){markDone(curStep,performance.now());curStep=null;icons();}}

/* ---------- live agents: show which agent is working, instead of a spinner ---------- */
const AG={voice:'audio-lines',language:'languages',router:'route',scheme:'landmark',verifier:'shield-check',memory:'brain',ledger:'book-open',
  receivables:'hand-coins',compliance_check:'clipboard-check',readiness:'gauge',journey:'list-checks',credit:'trending-up',general:'message-circle',
  web:'globe',math:'sigma',dossier:'file-check',dpr:'file-text',doc_agent:'file-text',coordinator:'calendar-check',lyzr:'users',behaviour:'activity',ocr:'scan-text',scheme_match:'list-ordered',doc_coach:'files',bank_questions:'message-circle-question',repay_plan:'calculator',translation_check:'languages'};
const AG_ALIAS={books:'ledger',dossier_pro:'dossier'};
const STAGE_AGENT={hearing:'voice',understanding:'language',translating:'language',speaking:'voice',dossier:'dossier',fit:'readiness',readiness:'readiness',document:'doc_agent',ocr:'ledger'};
const agName=id=>t('ag_'+id)||id;
function agDesc(id,detail){const k=detail==='kb.retrieve'?'retrieve':detail==='llm'?'llm':'';return (k&&t('ad_'+id+'_'+k))||t('ad_'+id)||'';}
function agChip(i){return '<span class="ag-chip '+i.state+'"><span class="ico"><i data-lucide="'+(i.state==='done'?'check':i.state==='block'?'x':(AG[i.id]||'cpu'))+'"></i></span>'+esc(agName(i.id))+'</span>';}
const agPipe=items=>'<div class="pipe">'+items.map((i,k)=>(k?'<i class="sep" data-lucide="chevron-right"></i>':'')+agChip(i)).join('')+'</div>';
function agentStrip(host){
  const items=[];const t0=performance.now();let timer=null,over=false;
  const secs=()=>Math.max(0,Math.round((performance.now()-t0)/1000));
  function paint(){
    if(over)return;if(!host.isConnected){stop();return;}
    const act=items.find(i=>i.state==='now');
    host.innerHTML='<div class="agbox"><div class="agh"><span>'+esc(t('agTitle'))+'</span><time>'+secs()+esc(t('agSecs'))+'</time></div>'+agPipe(items)
      +(act?'<div class="agnow" aria-live="polite">'+esc(agDesc(act.id,act.detail))+'<span class="shimmer"></span></div>':'')+'</div>';
    icons();feed.scrollTop=hold?feed.scrollTop:feed.scrollHeight;
  }
  function touch(id,state,detail){
    id=AG_ALIAS[id]||id;let it=items.find(x=>x.id===id);
    if(state==='now')items.forEach(x=>{if(x!==it&&x.state==='now')x.state='done';});   // one agent speaks at a time
    if(!it){it={id,state,detail};items.push(it);}else{it.state=state;if(detail)it.detail=detail;}
    paint();
  }
  function stop(){over=true;if(timer){clearInterval(timer);timer=null;}}
  touch('router','now');timer=setInterval(paint,1000);
  return{
    agent(d){touch(d.id,d.state==='working'?'now':(d.id==='verifier'&&d.detail==='blocked'?'block':'done'),d.detail);},
    stage(id){const a=STAGE_AGENT[id];if(a)touch(a,'now');},
    finish(){stop();items.forEach(x=>{if(x.state==='now')x.state='done';});return{items:items.map(x=>({id:x.id,state:x.state})),secs:secs()};},
    stop
  };
}
const workedHtml=w=>'<details class="worked"><summary><i data-lucide="users"></i>'+esc(t('agDone'))+' '+w.items.length+' · '+w.secs+esc(t('agSecs'))+'</summary>'+agPipe(w.items)+'</details>';

/* ---------- chat: one live turn, streamed ---------- */
async function turn({text,blob,userBubble}){
  hold=false;stopSpeaking();if(ctl)ctl.abort();const mine=ctl=new AbortController();stepsReset();setState('thinking');curQ=text||'';
  const fd=new FormData();fd.append('language',blob?lang:'auto');fd.append('speak','1');if(blob)fd.append('file',blob,'voice.webm');else fd.append('text',text);
  let replyBubble=null,gotReply=false;
  const wait=add('them','','agents');const strip=agentStrip(wait);
  try{
    const r=await fetch('/sim/chat',{method:'POST',body:fd,headers:H,signal:ctl.signal});
    if(r.status===413){let m='';try{m=(await r.json()).detail;}catch{}strip.stop();wait.parentElement&&wait.parentElement.remove();add('them','<span class="err">'+esc(m||t('tooBig'))+'</span>');setState('idle');return;}
    if(!r.ok||!r.body)throw new Error('HTTP '+r.status);
    const rd=r.body.getReader(),dec=new TextDecoder();let buf='';
    for(;;){
      const {value,done}=await rd.read();if(done)break;buf+=dec.decode(value,{stream:true});
      let i;while((i=buf.indexOf('\n\n'))>=0){const blk=buf.slice(0,i);buf=buf.slice(i+2);
        const ev=/^event: (.*)$/m.exec(blk),da=/^data: (.*)$/m.exec(blk);if(!ev||!da)continue;
        const d=JSON.parse(da[1]);
        if(ev[1]==='stage'){stepNow(d.id,d.label);strip.stage(d.id);if(d.id==='speaking')setState('thinking');}
        else if(ev[1]==='agent'){strip.agent(d);}
        else if(ev[1]==='heard'){curQ=d.text;if(userBubble)userBubble.insertAdjacentHTML('beforeend','<div class="heard">“'+esc(d.text)+'”</div>');}
        else if(ev[1]==='reply'){gotReply=true;const worked=strip.finish();wait.parentElement.remove();replyBubble=showReply(d,worked);}
        else if(ev[1]==='clip'){enqueue(d.b64);}
        else if(ev[1]==='fail'){strip.stop();wait.parentElement&&wait.parentElement.remove();add('them','<span class="err">'+esc(d.message)+'</span>');}
        else if(ev[1]==='start'){loadTrace.id=d.trace_id;}
        else if(ev[1]==='file'){addFile(d);}
        else if(ev[1]==='action'){if(d.name==='open_application')openApp();else if(d.name==='open_fit')openFit();else if(d.name==='ask_consent')askConsent();else if(d.name==='open_dpr')openDpr();}
        else if(ev[1]==='card'){addCard(d);}
        else if(ev[1]==='ask'){gotReply=true;strip.finish();wait.parentElement&&wait.parentElement.remove();addAsk(d);}
      }
    }
    stepsEnd();clipsDone=true;
    strip.stop();if(!gotReply)wait.parentElement&&wait.parentElement.remove();
    if(loadTrace.id)loadTrace(loadTrace.id);loadBooks();
    if(replyBubble&&lastLang==='en')await speakEnglish(replyBubble);
    await drainClips();
  }catch(e){
    strip.stop();wait.parentElement&&wait.parentElement.remove();
    if(e.name!=='AbortError')add('them','<span class="err">'+esc(t('oops'))+'</span>');
  }
  if(ctl!==mine)return; // a newer turn now owns the screen
  if(state!=='listening')setState('idle');
  if($('conv').checked&&state==='idle')setTimeout(()=>{if(state==='idle')listen();},350);
}
const splitSources=txt=>{const i=txt.indexOf('(Sources:');return i<0?[txt,'']:[txt.slice(0,i).trim(),txt.slice(i)];};
const citeLabel=c=>c.scheme+(c.page?' · '+t('pageN').replace('{n}',c.page):'');
const factsHtml=c=>Array.isArray(c.facts)&&c.facts.length?'<dl class="kf">'+c.facts.map(f=>'<div><dt>'+esc(t('kf_'+f.label)||f.label)+'</dt><dd>'+esc(f.value)+'</dd></div>').join('')+'</dl>':'';
const clauseCard=c=>'<div class="clause"><b>'+esc(citeLabel(c))+'</b>'+factsHtml(c)+'<p>'+esc(c.excerpt)+'</p>'
  +(c.source_url?'<a href="'+esc(c.source_url)+'" target="_blank" rel="noopener">'+esc(t('openSrc'))+' ↗</a>':'')+'</div>';
function showReply(d,worked){
  lastLang=d.language;
  const cites=Array.isArray(d.citations)?d.citations:[];
  const fb=cites.length>0&&d.verified===false;           // the summary failed its check: show the official words instead
  const [body0,tail]=splitSources(d.text);
  const body=fb?t('fbLead'):body0;
  const el=add('them','',cites.length?'acard cited':'acard');
  el.innerHTML=(cites.length?'<div class="badge'+(fb?' fallback':'')+'"><i data-lucide="'+(fb?'book-open-check':'shield-check')+'"></i>'+esc(t(fb?'badgeFb':'badgeOk'))+'</div>':'')
    +(worked?workedHtml(worked):'')+'<div class="abody"></div>';
  const bodyEl=el.querySelector('.abody');
  const words=body.split(/(\s+)/),step=Math.max(8,Math.min(60,1400/Math.max(1,words.length)));let k=0;
  function rest(){
    if(cites.length){
      const srcs=document.createElement('div');srcs.className='srcs';
      srcs.innerHTML='<span class="lbl">'+esc(t('srcLabel'))+'</span>'+cites.map((c,i)=>'<button type="button" class="chip-src" aria-expanded="'+(fb?'true':'false')+'" data-i="'+i+'"><i data-lucide="landmark"></i>'+esc(citeLabel(c))+'</button>').join('');
      const cards=document.createElement('div');cards.className='clauses';
      cards.innerHTML=cites.map((c,i)=>'<div class="cl" data-i="'+i+'"'+(fb?'':' hidden')+'>'+clauseCard(c)+'</div>').join('');
      el.append(srcs,cards);
      srcs.querySelectorAll('.chip-src').forEach(b=>b.onclick=()=>{const cl=cards.querySelector('.cl[data-i="'+b.dataset.i+'"]'),open=cl.hidden;cl.hidden=!open;b.setAttribute('aria-expanded',open);});
    }else if(tail)el.insertAdjacentHTML('beforeend','<div class="src">'+esc(tail)+'</div>');
    if(!fb&&d.language!=='en'&&d.text_en)el.insertAdjacentHTML('beforeend','<div class="en">English: '+esc(d.text_en.split('(Sources:')[0].trim())+'</div>');
  if(d.language!=='en'&&d.translation_check){const tc=d.translation_check;el.insertAdjacentHTML('beforeend','<div class="tcheck'+(tc.ok?'':' warn')+'" role="status"><i data-lucide="'+(tc.ok?'badge-check':'triangle-alert')+'"></i>'+esc(t(tc.ok?'tcOk':'tcWarn'))+'</div>');}
    if(body0.length>60){const q=curQ,bar=document.createElement('div');bar.className='save';
      bar.innerHTML='<button type="button" data-f="pdf">Save as PDF</button><button type="button" data-f="png">Save as image</button>';
      bar.querySelectorAll('button').forEach(b=>b.onclick=()=>exportAnswer(b.dataset.f,q,d));el.appendChild(bar);}
    followups(el.parentElement);icons();
    if(!hold)feed.scrollTop=feed.scrollHeight;
  }
  const tick=()=>{k+=2;bodyEl.textContent=words.slice(0,k).join('');if(!hold)feed.scrollTop=feed.scrollHeight;
    if(k<words.length)setTimeout(tick,step*2);else rest();};
  icons();tick();el.dataset.body=body;return el;
}
function followups(afterMsg){
  col.querySelectorAll('.followups').forEach(x=>x.remove());
  const ideas=t('ideas').filter(q=>q!==curQ).slice(0,2);
  const wrap=document.createElement('div');wrap.className='followups';
  ideas.forEach(q=>{const b=document.createElement('button');b.className='idea';b.innerHTML='<i data-lucide="corner-down-right"></i><span>'+esc(q)+'</span>';b.onclick=()=>sendText(q);wrap.appendChild(b);});
  const c=document.createElement('button');c.className='idea';c.innerHTML='<i data-lucide="calendar-check"></i><span>'+esc(t('c3t'))+'</span>';c.onclick=()=>setRoute('close');wrap.appendChild(c);
  afterMsg.after(wrap);icons();
}

/* ---------- speaking ---------- */
function enqueue(b64){clipQ.push(b64);clipsDone=false;if(!player&&state!=='speaking')setState('speaking');pump();}
function pump(){
  if(player||!clipQ.length)return;
  player=new Audio('data:audio/wav;base64,'+clipQ.shift());
  player.onended=player.onerror=()=>{player=null;if(clipQ.length)pump();else if(clipsDone){if(state==='speaking')setState('idle');}};
  player.play().catch(()=>{player=null;});
}
function drainClips(){return new Promise(res=>{const w=()=>{if(!player&&!clipQ.length)res();else setTimeout(w,120);};w();});}
function stopSpeaking(){clipQ=[];clipsDone=true;if(player){player.onended=player.onerror=null;player.pause();player=null;}try{speechSynthesis.cancel();}catch{}}
// Pick an Indian-English voice if the browser has one; the list is loaded asynchronously on first call.
let _voices=[],_voicesReady=false;
function _loadVoices(){try{_voices=speechSynthesis.getVoices()||[];_voicesReady=_voices.length>0;}catch{_voices=[];}}
try{speechSynthesis.onvoiceschanged=_loadVoices;}catch{}
_loadVoices();
function _pickIndianVoice(){
  if(!_voicesReady)_loadVoices();
  // priority: exact en-IN tag, then names that advertise Indian English (Heera/Ravi/Priya/Veena are the common OS voices)
  const hit=_voices.find(v=>/^en[-_]IN\b/i.test(v.lang))
    || _voices.find(v=>/heera|ravi|priya|veena|ajay|nisha|rohit|indian/i.test(v.name))
    || _voices.find(v=>/english.*india/i.test(v.name));
  return hit || null;
}
// Some browsers never report the end of speech, so a timer ends the wait too.
function speakEnglish(el){return new Promise(res=>{try{const body=el.dataset.body||'',u=new SpeechSynthesisUtterance(body);
  u.lang='en-IN'; const v=_pickIndianVoice(); if(v){u.voice=v;u.lang=v.lang||'en-IN';}
  u.rate=0.98; u.pitch=1.0;
  setState('speaking');u.onend=u.onerror=()=>res();setTimeout(res,4000+body.length*90);speechSynthesis.speak(u);}catch{res();}});}

/* ---------- microphone: record until you pause. English is turned into text by local Whisper. ---------- */
let mic=null,capturing=false,cancelCapture=null,finishCapture=null;
async function getMic(){
  if(mic&&mic.stream.active)return mic;
  const stream=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true,autoGainControl:true}});
  const ctx=new AudioContext(),an=ctx.createAnalyser();an.fftSize=1024;ctx.createMediaStreamSource(stream).connect(an);
  mic={stream,ctx,an,buf:new Float32Array(an.fftSize)};return mic;
}
const rms=m=>{m.an.getFloatTimeDomainData(m.buf);return Math.sqrt(m.buf.reduce((a,v)=>a+v*v,0)/m.buf.length);};
const setLvl=v=>document.documentElement.style.setProperty('--lvl',v);
function releaseMic(){if(mic){mic.stream.getTracks().forEach(x=>x.stop());mic.ctx.close();mic=null;}setLvl(0);cancelAnimationFrame(levelRAF);}
async function capture(){
  const m=await getMic();const rec=new MediaRecorder(m.stream),chunks=[];rec.ondataavailable=e=>chunks.push(e.data);
  return new Promise(res=>{
    let spoke=false,quiet=0,cancelled=false;const t0=Date.now();
    const loop=()=>{
      if(!capturing)return;
      const v=rms(m);setLvl(Math.min(1,v*9));const now=Date.now();
      if(v>0.02){spoke=true;quiet=0;}else if(spoke&&!quiet)quiet=now;
      if((spoke&&quiet&&now-quiet>1200)||now-t0>25000||(!spoke&&now-t0>8000)){rec.stop();return;}
      levelRAF=requestAnimationFrame(loop);
    };
    rec.onstop=()=>{capturing=false;setLvl(0);cancelCapture=finishCapture=null;res({blob:new Blob(chunks,{type:rec.mimeType||'audio/webm'}),spoke,cancelled});};
    cancelCapture=()=>{cancelled=true;rec.state!=='inactive'&&rec.stop();};
    finishCapture=()=>{rec.state!=='inactive'&&rec.stop();};
    capturing=true;rec.start();loop();
  });
}
async function sttText(blob,language){
  const fd=new FormData();fd.append('file',blob,'voice.webm');fd.append('language',language);
  try{const d=await (await fetch('/sim/stt',{method:'POST',body:fd,headers:H})).json();return d.text||'';}catch{return '';}
}
async function listen(){
  stopSpeaking();
  try{await getMic();}catch{setState('idle',esc(t('noMic')));return;}
  setState('listening');
  const r=await capture();
  if(!$('conv').checked)releaseMic();
  if(r.cancelled||state!=='listening')return;
  if(!r.spoke){setState('idle',esc(t('noHear')));return;}
  if(lang==='en'){
    setState('thinking','<span class="dots"><i></i><i></i><i></i></span> '+esc(t('transcribing')));
    const text=await sttText(r.blob,'en');
    if(!text){setState('idle',esc(t('noHear')));return;}
    add('me',esc(text));return turn({text});
  }
  const b=add('me','<audio controls src="'+URL.createObjectURL(r.blob)+'"></audio>');
  turn({blob:r.blob,userBubble:b});
}
let dictating=false;
async function dictate(){
  if(dictating){finishCapture&&finishCapture();return;}
  if(state!=='idle'){return;}
  try{await getMic();}catch{toast(t('noMic'),'err');return;}
  dictating=true;$('dictate').classList.add('rec');$('dictate').setAttribute('aria-pressed','true');status('<span class="dots"><i></i><i></i><i></i></span> '+esc(t('dictating')));
  const r=await capture();releaseMic();
  dictating=false;$('dictate').classList.remove('rec');$('dictate').setAttribute('aria-pressed','false');
  if(!r.spoke){status(esc(t('noHear')));return;}
  status('<span class="dots"><i></i><i></i><i></i></span> '+esc(t('transcribing')));
  const text=await sttText(r.blob,lang);
  status(esc(t('say')));
  if(!text){toast(t('noHear'),'err');return;}
  if($('reviewVoice').checked){msg.value=(msg.value?msg.value+' ':'')+text;grow();msg.focus();}
  else sendText(text);
}
$('dictate').onclick=dictate;
orb.onclick=()=>{
  if(state==='idle')return listen();
  if(cancelCapture)cancelCapture();
  stopSpeaking();if(ctl)ctl.abort();releaseMic();setState('idle');
};
$('reviewVoice').checked=localStorage.getItem('munim_review')!=='0';
$('reviewVoice').onchange=e=>localStorage.setItem('munim_review',e.target.checked?'1':'0');
/* barge-in: in conversation mode, speaking over the reply interrupts it */
setInterval(async()=>{
  if(!$('conv').checked||state!=='speaking')return;
  try{const m=await getMic();if(rms(m)>0.07){stopSpeaking();if(ctl)ctl.abort();setState('idle');listen();}}catch{}
},150);
$('conv').onchange=async e=>{if(e.target.checked){try{await getMic();}catch{e.target.checked=false;setState('idle',esc(t('noMic')));}}else releaseMic();};

/* ---------- text ---------- */
function sendText(x){x=(x||msg.value).trim();if(!x)return;msg.value='';grow();add('me',esc(x));turn({text:x});}
function grow(){msg.style.height='auto';msg.style.height=Math.min(120,msg.scrollHeight)+'px';$('send').disabled=!msg.value.trim();}
msg.addEventListener('input',grow);
msg.addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();sendText();}});
$('send').onclick=()=>sendText();

/* ---------- files in chat ---------- */
$('attach').onclick=()=>$('file').click();
$('file').onchange=e=>{addFiles([...e.target.files]);e.target.value='';};
const size=n=>n>1048576?(n/1048576).toFixed(1)+' MB':Math.max(1,Math.round(n/1024))+' KB';

/* A photo over the upload limit is shrunk here before it is sent (the reader only uses 2200 px). Smaller files go
   untouched: resizing them in the browser made the reader take the rupee sign on a payment screenshot for an 8. */
async function shrinkPhoto(f){
  if(!/^image\/(jpeg|png|webp)$/i.test(f.type)||f.size<=MAX_MB*1048576)return f;
  try{
    const bm=await createImageBitmap(f,{imageOrientation:'from-image'});
    const k=Math.min(1,2200/Math.max(bm.width,bm.height)),c=document.createElement('canvas');
    c.width=Math.round(bm.width*k);c.height=Math.round(bm.height*k);
    const x=c.getContext('2d');x.fillStyle='#fff';x.fillRect(0,0,c.width,c.height);x.imageSmoothingQuality='high';
    x.drawImage(bm,0,0,c.width,c.height);bm.close();
    const b=await new Promise(done=>c.toBlob(done,'image/jpeg',0.92));
    return b&&b.size<f.size?new File([b],(f.name||'photo').replace(/\.\w+$/,'')+'.jpg',{type:'image/jpeg'}):f;
  }catch{return f;}
}
/* The public site takes only so many uploads a minute: wait as long as it asks, then send the same file again. */
async function sendImage(f,onWait){
  for(let tries=0;;tries++){
    const fd=new FormData();fd.append('file',f,f.name||'document.jpg');
    const r=await fetch('/sim/image',{method:'POST',body:fd,headers:H});
    const secs=+r.headers.get('Retry-After')||30;
    if(r.status!==429||tries>=4||secs>60)return r;
    if(onWait)onWait(secs);
    await new Promise(done=>setTimeout(done,secs*1000));
  }
}

/* Several files are read one after another, in the order they were chosen. */
let queued=0,finished=0,chain=Promise.resolve();
function addFiles(files){
  for(const f of files){
    queued++;
    chain=chain.then(()=>handleFile(f)).catch(()=>{}).then(()=>{if(++finished===queued)queued=finished=0;});
  }
}
const tooLarge=f=>add('them','<span class="err">'+esc(f.name)+' is over '+MAX_MB+' MB. Send a smaller file.</span>');
async function handleFile(f){
  const pdf=f.type==='application/pdf'||/\.pdf$/i.test(f.name),aud=f.type.startsWith('audio/'),img=f.type.startsWith('image/');
  if(!pdf&&!aud&&!img){add('them','<span class="err">I can read PNG or JPEG photos, PDFs and audio files.</span>');return;}
  if(!img&&f.size>MAX_MB*1048576){tooLarge(f);return;}
  setRoute('chat');
  if(aud){const b=add('me','<audio controls src="'+URL.createObjectURL(f)+'"></audio>');return turn({blob:f,userBubble:b});}
  add('me',img?'<img src="'+URL.createObjectURL(f)+'" alt="Bill photo">':'<div class="filecard"><div class="ico"><i data-lucide="file-text"></i></div><div><b>'+esc(f.name)+'</b><small>PDF · '+size(f.size)+'</small></div></div>');
  const count=queued>1?' ('+(finished+1)+' of '+queued+')':'';
  const w=add('them','<span class="live"><span class="dots"><i></i><i></i><i></i></span> <span class="what">Reading your file'+count+'</span></span>');
  stepsReset();stepNow('ocr','Reading the bill');
  try{
    const sent=await shrinkPhoto(f);
    if(sent.size>MAX_MB*1048576){stepsEnd();w.parentElement.remove();tooLarge(f);return;}
    const rr=await sendImage(sent,secs=>{const el=w.querySelector('.what');if(el)el.textContent='Uploading a lot at once. Carrying on in '+secs+' s'+count;});
    const d=await rr.json().catch(()=>({}));
    stepsEnd();w.parentElement.remove();if(!rr.ok){add('them','<span class="err">'+esc(d.detail||t('tooBig'))+'</span>');return;}add('them',esc(d.reply));if(d.trace_id)loadTrace(d.trace_id);loadBooks();loadDocs();loadReady();
  }catch(e){w.parentElement.remove();add('them','<span class="err">I could not upload '+esc(f.name)+'. Check your connection and try again.</span>');}
}
const drop=$('drop');let depth=0;
addEventListener('dragenter',e=>{if(route!=='chat')return;e.preventDefault();depth++;drop.classList.add('on');});
addEventListener('dragleave',e=>{if(route!=='chat')return;e.preventDefault();if(--depth<=0){depth=0;drop.classList.remove('on');}});
addEventListener('dragover',e=>e.preventDefault());
addEventListener('drop',e=>{if(route!=='chat'){e.preventDefault();return;}e.preventDefault();depth=0;drop.classList.remove('on');addFiles([...e.dataTransfer.files]);});
addEventListener('paste',e=>{if(route!=='chat')return;addFiles([...(e.clipboardData?.files||[])]);});

/* ---------- side panel ---------- */
async function loadTrace(id){
  try{const d=await api('/sim/trace/'+id);
    $('trace').innerHTML=d.events.map(e=>'<div class="ev"><b>'+esc(e.event_type)+'</b> '+esc(e.tool_name||e.agent)+(e.payload&&e.payload.model_role?' · '+esc(e.payload.model_role):'')+(e.latency_ms?' · '+e.latency_ms+'ms':'')+'</div>').join('');}catch{}
}
async function loadBooks(){
  try{const d=await api('/sim/books',{headers:H});
    $('books').innerHTML=d.entries.length?d.entries.map(e=>'<div class="entry"><div>'+esc(e.category)+(e.review?'<span class="flag">check</span>':'')+'<small>'+esc(e.counterparty||'No name on bill')+' · '+esc(e.date)+(e.gst_pct?' · GST '+e.gst_pct+'%':'')+'</small></div><div class="amt '+e.direction+'">'+(e.direction==='in'?'+':'−')+money(e.amount)+'</div></div>').join('')
      :'<p class="empty">Nothing here yet. Send a bill to add it.</p>';}catch{}
  loadRecv(false);
}
async function loadStatus(){
  try{const s=await api('/sim/status');
    for(const [k,id] of [['boss','Boss'],['worker','Work'],['stt','Stt']]){$('d'+id).className='dot '+(s[k]?'ok':'bad');$('t'+id).textContent=s[k]?'ready':'offline';}}catch{}
}
/* ---------- plan, resources, memory ---------- */
const ACT={open_profile:['actProfile',()=>openFit()],
  upload_docs:['actDocs',()=>{$('side').classList.add('open');document.querySelector('#ptabs [data-p=files]').click();}],
  import_books:['actBooks',()=>setRoute('close')],review_findings:['actFix',()=>setRoute('close')],
  grant_consent:['actConsent',()=>askConsent()],build_file:['actBuild',()=>{document.querySelector('#ptabs [data-p=files]').click();$('bankBtn').click();}]};
const PLAN_ICON={done:'check-circle-2',needs_you:'circle-dot',pending:'circle'};
async function loadPlan(){
  try{const p=await api('/sim/goal',{headers:H});
    $('plan').innerHTML='<div class="score"><b>'+p.done+'</b><span>'+esc(t('planOf').replace('{n}',p.total))+'</span></div>'
      +'<div class="meter" role="img" aria-label="'+p.done+' / '+p.total+'"><i style="width:'+Math.round(100*p.done/p.total)+'%"></i></div>'
      +(p.note?'<p class="empty">'+esc(p.note)+'</p>':'')
      +p.steps.map(s=>'<div class="stp '+s.status+'"><span class="mk"><i data-lucide="'+PLAN_ICON[s.status]+'"></i></span><div><b>'+esc(s.title)+'</b><small>'+esc(s.detail)+'</small>'
        +((s.status==='needs_you'||s.action==='build_file')&&ACT[s.action]?'<button class="ghost sm" data-act="'+s.action+'">'+esc(t(ACT[s.action][0]))+'</button>':'')+'</div></div>').join('');
    $('plan').insertAdjacentHTML('beforeend',afterHTML(p.after||[]));
    $('plan').querySelectorAll('[data-act]').forEach(b=>b.onclick=()=>ACT[b.dataset.act][1]());
    bindAfter($('plan'));
    icons();}catch{$('plan').innerHTML='<p class="empty">'+esc(t('oops'))+'</p>';}
}
/* ---------- after you apply: things only the owner knows ---------- */
const REPORT_STAGE={report_submitted:'submitted',report_acknowledged:'acknowledged',report_sanctioned:'sanctioned',report_disbursed:'disbursed'};
function afterHTML(a){
  const started=a.some(s=>s.reported_on)||(a[0]&&a[0].status!=='pending');
  if(!started)return '';
  const byKey=Object.fromEntries(a.map(s=>[s.key,s]));
  const queryable=byKey.acknowledged&&byKey.acknowledged.reported_on&&!byKey.queried.reported_on&&!byKey.sanctioned.reported_on;
  return '<section class="after" aria-labelledby="afterH"><h3 id="afterH" tabindex="-1">'+esc(t('afterH'))+'</h3><p class="note" style="margin:0 0 4px">'+esc(t('afterNote'))+'</p>'
    +a.map(s=>{const st=REPORT_STAGE[s.action];
      let ctl='';
      if(s.status==='needs_you'&&st)ctl='<div class="rep"><div><label for="rp-'+st+'">'+esc(t('repDate'))+'</label><input type="date" class="field" id="rp-'+st+'" value="'+isoDay()+'" max="'+isoDay()+'"></div>'
        +'<button type="button" class="primary sm" data-rep="'+st+'">'+esc(t('repSave'))+'</button></div>';
      else if(s.status==='needs_you'&&ACT[s.action])ctl='<button type="button" class="ghost sm" data-act="'+s.action+'">'+esc(t(ACT[s.action][0]))+'</button>';
      if(s.key==='queried'&&queryable&&!ctl)ctl='<button type="button" class="ghost sm" data-rep="queried">'+esc(t('repQueried'))+'</button>';
      if(s.reported_on)ctl+=' <button type="button" class="ghost sm" data-undo="'+s.key+'">'+esc(t('repUndo'))+'</button>';
      return '<div class="stp '+s.status+'"><span class="mk"><i data-lucide="'+PLAN_ICON[s.status]+'"></i></span><div><b>'+esc(s.title)+'</b><small>'+esc(s.detail)+'</small>'+ctl+'</div></div>';}).join('')
    +'</section>';
}
function bindAfter(root){
  const go=async(stage,date,undo,btn)=>{
    if(btn)btn.disabled=true;
    try{const r=await post('/sim/goal/progress',{stage,date,undo:!!undo});
      if(r.error||!r.ok){toast(r.error||t('oops'),'err');if(btn)btn.disabled=false;return;}
      toast(t(undo?'repUndone':'repSaved'));await loadPlan();const h=$('afterH');h&&h.focus();
    }catch{toast(t('oops'),'err');if(btn)btn.disabled=false;}
  };
  root.querySelectorAll('[data-rep]').forEach(b=>b.onclick=()=>{const i=$('rp-'+b.dataset.rep);go(b.dataset.rep,i?i.value:'',false,b);});
  root.querySelectorAll('[data-undo]').forEach(b=>b.onclick=()=>go(b.dataset.undo,'',true,b));
}
function resBar(label,used,cap){const pct=cap?Math.min(100,Math.round(100*used/cap)):0;
  return '<div class="res"><div><span>'+esc(label)+'</span><b>'+(used/1024).toFixed(1)+' / '+(cap/1024).toFixed(0)+' GB</b></div><div class="meter" role="img" aria-label="'+esc(label)+' '+pct+'%"><i style="width:'+pct+'%"></i></div></div>';}
async function loadSystem(){
  try{const s=await api('/sim/status');const r=s.resources||{};
    $('res').innerHTML=r.vram_cap_mib?resBar(t('vram'),r.vram_used_mib,r.vram_cap_mib)+resBar(t('ram'),r.ram_models_mib,r.ram_models_cap_mib)+'<p class="empty">'+esc(t('resNote'))+'</p>'
      :'<p class="empty">'+esc(t('resNone'))+'</p>';}catch{}
  try{const m=await api('/sim/memory',{headers:H});const p=m.profile||{};const ints=Object.keys(p.interests||{});
    const facts=[p.sector&&'Business: '+p.sector,p.state&&'State: '+p.state,p.employees&&'Staff: '+p.employees,
      p.loan_amount_asked_rupees&&'Loan asked: '+money(p.loan_amount_asked_rupees),ints.length&&'Interested in: '+ints.join(', ')].filter(Boolean);
    $('mem').innerHTML=(facts.length||m.recent.length)
      ?'<ul class="memlist">'+facts.map(f=>'<li>'+esc(f)+'</li>').join('')+'</ul>'
        +(m.recent.length?'<p class="empty">'+esc(t('memRecent'))+': '+m.recent.slice(-3).map(r=>esc(r.q)).join(' · ')+'</p>':'')
        +'<button class="ghost sm" id="memForget">'+esc(t('memForget'))+'</button>'
      :'<p class="empty">'+esc(t('memNone'))+'</p>';
    const f=$('memForget');
    if(f)f.onclick=async()=>{if(await confirmBox(t('memForgetT'),t('memForgetD'),t('memForget'))){await api('/sim/memory',{method:'DELETE',headers:H});toast(t('memCleared'));loadSystem();}};}catch{}
}
let curQ2='';
const ppChip=pp=>pp&&pp.path?'<a class="chip ok" href="'+esc(pp.path)+'" target="_blank" rel="noopener" title="'+esc(pp.summary||'')+'"><i data-lucide="shield-check"></i>'+esc(t('dpOk'))+' · '+esc(pp.code||'')+'</a>':'';
function addFile(f){add('them','<a class="chip" href="'+esc(f.url)+'" download="'+esc(f.name)+'"><i data-lucide="download"></i>'+esc(f.name)+'</a>'
  +ppChip(f.passport)
  +(f.verify?' <a class="chip" href="'+esc(f.verify)+'" target="_blank" rel="noopener"><i data-lucide="shield-check"></i>Verify page</a>':''));}
async function exportAnswer(fmt,q,d){
  try{const r=await post('/sim/export',{fmt,question:q,reply:d.text,reply_en:d.text_en||'',language:d.language});addFile(r);}
  catch{add('them','<span class="err">I could not create that file. Please try again.</span>');}
}
const KIND={invoice:'Bill',udyam_certificate:'Udyam certificate',gst_certificate:'GST certificate',id_proof:'ID proof',bank_statement:'Bank statement',other:'Other'};
async function loadDocs(){
  try{const d=await api('/sim/documents',{headers:H});
    const sel=(id,arr)=>{const s=$(id);if(!s.options.length)s.innerHTML=arr.map(x=>'<option>'+esc(x)+'</option>').join('');};sel('aBank',d.banks);sel('aScheme',d.schemes);sel('dScheme',d.schemes);
    $('docs').innerHTML=d.documents.length?d.documents.map(x=>'<label class="doc"><input type="checkbox" data-id="'+x.id+'"'+(x.include?' checked':'')+'><span>'+esc(x.filename)
      +'<small>'+esc(KIND[x.kind]||x.kind)+(x.summary?' · '+esc(x.summary):'')+'</small></span></label>').join('')
      :'<p class="empty">Upload a certificate, ID or bank statement and it appears here.</p>';
    $('docs').querySelectorAll('input').forEach(c=>c.onchange=()=>fetch('/sim/documents/'+c.dataset.id+'/include',{method:'POST',headers:JH,body:JSON.stringify({include:c.checked})}));
  }catch{}
}
$('bankBtn').onclick=async()=>{
  const b=$('bankBtn');b.disabled=true;b.textContent='Preparing…';setRoute('chat');
  try{const r=await post('/sim/dossier');addFile(r);}catch{add('them','<span class="err">I could not build the bank file. Please try again.</span>');}
  b.disabled=false;b.textContent='Download bank file (PDF)';
};
async function loadLinks(){
  try{const d=await api('/sim/bank-links',{headers:H});
    $('links').innerHTML=d.links.map(l=>'<div class="doc"><span>'+(l.status==='active'?'<a href="'+esc(l.url)+'" target="_blank" rel="noopener">'+esc(l.url)+'</a>':'Bank link')
      +'<small>'+esc(l.status)+' · until '+esc(new Date(l.expires).toLocaleDateString('en-IN'))+' · '+l.visits+' visits'
      +(l.last_visit?', last '+esc(new Date(l.last_visit).toLocaleString('en-IN')):'')+'</small>'
      +(l.status==='active'?'<button class="ghost sm" data-revoke="'+l.id+'">Withdraw</button>':'')+'</span></div>').join('');
    $('links').querySelectorAll('[data-revoke]').forEach(b=>b.onclick=async()=>{
      try{await post('/sim/bank-link/'+b.dataset.revoke+'/revoke');toast('Link withdrawn');}catch{toast(t('oops'),'err');}
      loadLinks();});
  }catch{}
}
$('shareBtn').onclick=async()=>{
  const ok=await confirmBox('Share with a bank?','Anyone with the link can see your business name, GSTIN, Udyam number, monthly money in and out, matched schemes, the bank file and any documents you ticked, plus your affordability result if you allowed loan checks. It works for 7 days and you can withdraw it.','Create link');
  if(!ok)return;
  const b=$('shareBtn');b.disabled=true;b.textContent='Sealing…';
  try{const r=await post('/sim/bank-link');if(r.error)toast(r.error,'err');else toast(r.note?'Bank link ready, with AI summary':'Bank link ready (no AI summary)');}catch{toast(t('oops'),'err');}
  b.disabled=false;b.textContent='Share with bank';loadLinks();
};
function openApp(){$('aErr').textContent='';openDlg($('appDlg'),$('aAmt'));}
$('appBtn').onclick=openApp;$('aCancel').onclick=()=>closeDlg($('appDlg'));
$('appForm').onsubmit=async e=>{
  e.preventDefault();const go=$('aGo');go.disabled=true;go.textContent='Drafting…';$('aErr').textContent='';
  try{const r=await post('/sim/application',{bank:$('aBank').value,scheme:$('aScheme').value,amount:$('aAmt').value,purpose:$('aPur').value,tenure:$('aTen').value,phone:$('aPhone').value,address:$('aAddr').value,language:lang});
    if(r.error){$('aErr').textContent=r.error;}else{closeDlg($('appDlg'));setRoute('chat');add('them','Your loan application draft is ready. Review it, fill the blanks and sign it. Nothing has been submitted.');addFile(r);}
  }catch{$('aErr').textContent=t('oops');}
  go.disabled=false;go.textContent='Draft it';
};

/* ---------- readiness, consent, scheme fit ---------- */
const STATE={eligible:'Meets the conditions checked',almost:'Need a few more facts',not_eligible:'Not eligible',unverified:'Not confirmed'};
const MARK={pass:'Met',fail:'Not met',unknown:'Not known yet',todo:'To do'};
function readyHTML(d){
  const a=d.affordability;
  return '<div class="score"><b>'+d.score+'</b><span>out of 100 · '+esc({ready:'ready for a lender',getting_there:'getting there',early:'still early'}[d.band])+'</span></div>'
   +'<div class="meter" role="img" aria-label="Score '+d.score+' of 100"><i style="width:'+d.score+'%"></i></div>'
   +(a?'<p class="empty">Affordability: '+esc(a.band)+' ('+a.score+'/100). Cautious instalment up to '+money(a.emi)+' a month.</p>':'')
   +d.factors.map(f=>'<div class="fac"><div>'+esc(f.label)+'<small>'+esc(f.reason)+'</small>'+(f.gain?'<small>'+esc(f.action)+'</small>':'')+'</div><div>'
     +(f.gain?'<span class="gain">+'+f.gain+'</span>':'<b>'+f.points+'/'+f.max+'</b>')+'</div></div>').join('')
   +(d.gst_issues?'<p class="empty" style="margin-top:8px">'+d.gst_issues+(d.gst_issues===1?' entry also holds':' entries also hold')+' up your GST draft. Fixing '+(d.gst_issues===1?'it':'them')+' helps both.</p>':'')
   +'<p class="empty" style="margin-top:8px">'+esc(d.limitation)+'</p>';
}
async function loadReady(){
  try{const c=await api('/sim/consent',{headers:H});$('consent').checked=c.on;
    if(!c.on){$('ready').innerHTML='<p class="empty">Turn on the switch below to see how ready your books look to a lender.</p>';return;}
    const r=await api('/sim/readiness',{headers:H});
    $('ready').innerHTML=r.data?readyHTML(r.data):'<p class="empty">'+esc(r.text)+'</p>';}catch{}
}
$('consent').onchange=async e=>{await post('/sim/consent',{on:e.target.checked});loadReady();loadComp();};
$('readyBtn').onclick=()=>{loadReady();loadComp();};
function askConsent(){$('side').classList.add('open');document.querySelector('#ptabs [data-p=ready]').click();const r=$('consentRow');r.classList.remove('flash');void r.offsetWidth;r.classList.add('flash');r.scrollIntoView({block:'center'});}
function fitHTML(list){
  return list.map(f=>'<details class="sc"'+(f.status==='eligible'||f.status==='not_eligible'?' open':'')+'><summary>'+esc(f.name)+'<span class="pill '+f.status+'">'+esc(STATE[f.status])+'</span></summary>'
    +(f.status==='unverified'?'<div class="cr">'+esc(f.summary)+'</div>':'')
    +f.criteria.map(c=>'<div class="cr"><b class="'+c.status+'">'+MARK[c.status]+'</b> · '+esc(c.label)+'<small>'+esc(c.why)+'</small>'
      +(c.status==='fail'||c.status==='todo'?'<small><b>What would change this:</b> '+esc(c.need)+'</small>':'')
      +(c.clause_id?'<small>Official clause: '+(c.source_url?'<a href="'+esc(c.source_url)+'" target="_blank" rel="noopener">'+esc(c.clause_ref)+'</a>':esc(c.clause_ref))+'</small>':'')+'</div>').join('')+'</details>').join('')
    +'<p class="empty">This checks the published conditions only. The bank or portal decides the application.</p>';
}
function addCard(d){
  let b;
  if(d.kind==='fit')b=add('them',fitHTML(d.data),'cardwrap');
  else if(d.kind==='readiness'){b=add('them',readyHTML(d.data),'cardwrap');loadReady();}
  else if(d.kind==='document'){b=add('them','','cardwrap');paintDocCard(b,d.data,true);if(!GEN.kinds)loadKinds().then(()=>paintDocCard(b,d.data,true));loadMyDocs();}
  const prev=b&&b.parentElement.previousElementSibling;
  if(prev){hold=true;requestAnimationFrame(()=>{feed.style.scrollBehavior='auto';prev.scrollIntoView({block:'start'});feed.style.scrollBehavior='';});}
}
/* a clarifying question: 2 to 4 tappable answers; the tapped label goes back as the owner's next message */
function addAsk(d){
  const L=['en','hi','kn'].includes(d.language)?d.language:lang;
  const tt=k=>(T[L]&&T[L][k]!=null)?T[L][k]:T.en[k];
  const q=(d.question_by_lang&&(d.question_by_lang[L]||d.question_by_lang.en))||d.question||'';
  const opts=(d.options||[]).slice(0,4).map(o=>({id:o.id,label:(o.label_by_lang&&(o.label_by_lang[L]||o.label_by_lang.en))||o.label||o.id}));
  const b=add('them','','cardwrap askwrap');
  b.innerHTML='<div class="askcard" role="group" aria-label="'+esc(tt('askPick'))+'"><div class="ask-q">'+esc(q)+'</div>'
    +'<div class="ask-opts">'+opts.map((o,i)=>'<button type="button" class="ask-opt" data-i="'+i+'">'+esc(o.label)+'</button>').join('')+'</div>'
    +'<p class="ask-hint">'+esc(tt('askHint').replaceAll('{n}',d.asked||1).replaceAll('{max}',d.max||2))+' '+esc(tt('askDefault'))+'</p></div>';
  const btns=[...b.querySelectorAll('.ask-opt')];
  btns.forEach((btn,i)=>btn.onclick=()=>{
    btns.forEach(x=>{x.disabled=true;});btn.classList.add('picked');btn.setAttribute('aria-pressed','true');
    sendText(opts[i].label);
  });
  if(btns[0])btns[0].focus({preventScroll:true});
}
let fitLoaded=false;
async function openFit(){
  openDlg($('fitDlg'));
  if(fitLoaded)return;
  try{const d=await api('/sim/fit',{headers:H});
    $('fitFields').innerHTML=d.fields.map(f=>{const v=d.attrs[f.key];const id='f_'+f.key;let c;
      if(f.type==='choice')c='<select id="'+id+'" data-k="'+f.key+'"><option value="">Not sure</option>'+f.options.map(o=>'<option value="'+esc(o.value)+'"'+(v===o.value?' selected':'')+'>'+esc(o.label)+'</option>').join('')+'</select>';
      else if(f.type==='bool')c='<select id="'+id+'" data-k="'+f.key+'"><option value="">Not sure</option><option value="true"'+(v===true?' selected':'')+'>Yes</option><option value="false"'+(v===false?' selected':'')+'>No</option></select>';
      else c='<input id="'+id+'" data-k="'+f.key+'" inputmode="decimal" value="'+(v!=null?esc(String(v)):'')+'">';
      return '<div><label for="'+id+'">'+esc(f.label)+'</label>'+c+'</div>';}).join('');
    fitLoaded=true;if(d.results.length)$('fitOut').innerHTML=fitHTML(d.results);
  }catch{$('fitOut').innerHTML='<p class="err">I could not load the questions. Please try again.</p>';}
}
$('fitBtn').onclick=openFit;$('fitClose').onclick=()=>closeDlg($('fitDlg'));
$('fitForm').onsubmit=async e=>{e.preventDefault();const go=$('fitGo');go.disabled=true;go.textContent='Checking…';
  const attrs={};$('fitFields').querySelectorAll('[data-k]').forEach(el=>{if(el.value!=='')attrs[el.dataset.k]=el.value;});
  try{const r=await post('/sim/fit',{attrs});$('fitOut').innerHTML=fitHTML(r.results);$('fitOut').scrollIntoView({behavior:'smooth',block:'start'});}
  catch{$('fitOut').innerHTML='<p class="err">'+esc(t('oops'))+'</p>';}
  go.disabled=false;go.textContent='Check my fit';};

/* ---------- business profile ---------- */
async function loadProfile(){
  try{const p=await api('/sim/profile',{headers:H});$('bizName').textContent=p.name;
    $('bName').value=p.is_new?'':p.name;$('bGst').value=p.gstin||'';if(p.is_new&&!window.SCAI_ACCOUNT&&!document.querySelector('.scrim.on')&&!localStorage.getItem('munim_skip'))openDlg($('setup'));}catch{}
}
$('bizBtn').onclick=()=>{openDlg($('setup'),$('bName'));};
$('setupSkip').onclick=()=>{localStorage.setItem('munim_skip','1');closeDlg($('setup'));};
$('setupForm').onsubmit=async e=>{e.preventDefault();
  const r=await post('/sim/profile',{name:$('bName').value,gstin:$('bGst').value});
  if(r.name){$('bizName').textContent=r.name;closeDlg($('setup'));}};

/* ======================================================================
   CLOSE THE MONTH
   ====================================================================== */
const prevMonth=()=>{const d=new Date();d.setDate(1);d.setMonth(d.getMonth()-1);return d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0');};
const CL={month:prevMonth(),data:null,imports:[],busy:false,code:null,loaded:false,err:''};
async function loadClose(){
  if(CL.loaded){renderClose();return;}
  renderClose();
  try{const d=await api('/sim/close/last',{headers:H});CL.loaded=true;if(d.task){CL.data=d;CL.month=d.task.period_start.slice(0,7);}else CL.autonomy=d.autonomy;}
  catch{CL.err=t('oops');}
  renderClose();
}
function clStep(){
  const d=CL.data;if(CL.busy)return 2;if(!d||!d.task)return 1;
  if(d.receipt)return 6;if(d.approval_id)return 5;
  const crit=d.findings.filter(f=>f.severity==='critical'&&f.status==='open').length;
  return crit?3:4;
}
function renderClose(){
  const root=$('closeRoot');if(!root)return;
  const d=CL.data,cur=clStep(),crit=d?d.findings.filter(f=>f.severity==='critical'&&f.status==='open').length:0;
  const on=(d&&d.autonomy!==undefined)?d.autonomy:(CL.autonomy!==false);
  const labels=[t('st1'),t('st2'),t('st3'),t('st4'),t('st5')];
  root.innerHTML=`
  <div class="hero"><h1>${esc(t('closeH'))}</h1><p>${esc(t('closeSub'))}</p></div>
  <div class="card"><ol class="stepper" aria-label="Progress">${labels.map((l,i)=>`<li class="${i+1<cur?'done':i+1===cur?'now':''}"${i+1===cur?' aria-current="step"':''}>${esc(l)}</li>`).join('')}</ol></div>
  ${CL.err?`<div class="banner warn"><i data-lucide="circle-alert"></i><span>${esc(CL.err)}</span></div>`:''}
  ${(d&&d.task&&!CL.showImport)?`<div class="card"><div class="compact"><span style="width:38px;height:38px;border-radius:12px;background:var(--teal-soft);color:var(--teal-d);display:grid;place-items:center"><i data-lucide="database"></i></span>
     <div class="grow"><b>${esc(t('impH'))}</b><div class="muted">${esc(t('month'))}: ${esc(CL.month)}${CL.imports.length?' · '+CL.imports.length+' file(s) this session':''}</div></div>
     <button class="btn ghost sm" id="clMore"><i data-lucide="plus"></i>${esc(t('choose'))}</button>
     <button class="btn primary sm" id="clRun" ${CL.busy?'disabled':''}><i data-lucide="${CL.busy?'loader-circle':'refresh-cw'}"></i>${esc(t('recheck'))}</button></div></div>`
  :`<div class="card" id="impCard">
    <div class="card-h"><span class="ico"><i data-lucide="upload"></i></span><div class="grow"><h2>${esc(t('impH'))}</h2><small>${esc(t('month'))}: <input type="month" id="clMonth" class="field" style="width:auto;padding:6px 10px" value="${esc(CL.month)}" aria-label="${esc(t('month'))}"></small></div></div>
    <div class="dz" id="dz"><div class="ic"><i data-lucide="file-up"></i></div><p>${esc(t('impD'))}</p>
      <div class="acts" style="justify-content:center"><button class="btn primary" id="clPick"><i data-lucide="folder-open"></i>${esc(t('choose'))}</button>
      <a class="btn ghost" href="/sim/template.csv" download><i data-lucide="download"></i>${esc(t('tpl'))}</a></div></div>
    <input type="file" id="clFile" accept=".csv,.xml,.txt,text/csv,text/xml" multiple hidden>
    <div id="impList">${CL.imports.map(i=>`<div class="fileline"><i data-lucide="${i.ok?'circle-check':'circle-alert'}"></i><span>${esc(i.name)} · ${esc(i.text)}</span></div>`).join('')}</div>
    <div class="acts" style="margin-top:16px"><button class="btn primary" id="clRun" ${CL.busy?'disabled':''}><i data-lucide="${CL.busy?'loader-circle':'shield-check'}"></i>${esc(d&&d.task?t('recheck'):t('runBtn'))}</button></div>
  </div>`}
  ${CL.busy?`<div class="card progress" aria-live="polite"><div class="card-h"><span class="ico"><i data-lucide="loader-circle" style="animation:spin 1.2s linear infinite"></i></span><div class="grow"><h2>${esc(t('running'))}</h2></div></div>
     <ol class="steps"><li id="rp1" class="now"><span class="tick"></span>${esc(t('rs1'))}</li><li id="rp2"><span class="tick"></span>${esc(t('rs2'))}</li><li id="rp3"><span class="tick"></span>${esc(t('rs3'))}</li></ol></div>`:''}
  ${d&&d.task&&!CL.busy?closeResult(d,crit):''}
  <div class="card"><div class="card-h"><span class="ico"><i data-lucide="power"></i></span><div class="grow"><h2>${esc(t('killT'))}</h2><small id="killTxt">${esc(on?t('killOn'):t('killOff'))}</small></div>
    <label class="switch"><input type="checkbox" id="killSw" ${on?'checked':''} aria-label="${esc(t('killT'))}"></label></div>
    <div class="banner"><i data-lucide="info"></i><span>${esc(t('caNote'))}</span></div></div>`;
  icons();bindClose();
}
function sevName(s){return {critical:t('sevC'),warn:t('sevW'),info:t('sevI')}[s];}
function closeResult(d,crit){
  const r=d.snapshot?d.snapshot.return.figures:null;
  const tiles=r?`<div class="card"><div class="card-h"><span class="ico"><i data-lucide="file-spreadsheet"></i></span><div class="grow"><h2>${esc(t('draftH'))}</h2><small>${esc(t('draftNote'))}</small></div></div>
    <div class="grid4"><div class="tile"><span class="lbl">${esc(t('outTax'))}</span><span class="val">${rupees(r.output_tax_paise)}</span></div>
    <div class="tile"><span class="lbl">${esc(t('inCredit'))}</span><span class="val">${rupees(r.input_credit_paise)}</span></div>
    <div class="tile net"><span class="lbl">${esc(t('netPay'))}</span><span class="val">${rupees(r.net_payable_paise)}</span></div>
    <div class="tile"><span class="lbl">${esc(t('carry'))}</span><span class="val">${rupees(r.credit_carry_forward_paise)}</span></div></div></div>`:'';
  const fs=d.findings.filter(f=>f.status==='open');
  const findings=`<div class="card"><div class="card-h"><span class="ico"><i data-lucide="list-checks"></i></span><div class="grow"><h2>${esc(t('fH'))}</h2></div>
     ${['critical','warn','info'].map(s=>{const n=fs.filter(f=>f.severity===s).length;return n?`<span class="chip ${s==='critical'?'crit':s==='warn'?'warn':'info'}">${n} ${esc(sevName(s))}</span>`:'';}).join('')}</div>
     ${fs.length?fs.map(findingHTML(d)).join(''):`<div class="banner" style="background:var(--ok-soft);color:var(--ok)"><i data-lucide="circle-check"></i><span>${esc(t('fNone'))}</span></div>`}</div>`;
  return tiles+findings+approvalCard(d,crit)+(d.receipt?receiptCard(d.receipt):'');
}
const findingHTML=d=>f=>{
  const cls=f.severity==='critical'?'crit':f.severity;
  const ents=(f.entry_ids||[]).map(id=>d.entries[id]).filter(Boolean);
  return `<div class="finding ${cls}"><div class="body"><span class="chip ${cls==='crit'?'crit':cls}">${esc(sevName(f.severity))}</span>
    <p>${esc(f.message)}</p>
    ${f.rule_ref?`<details><summary>${esc(t('why'))}</summary><p class="muted">${esc(f.rule_ref)}</p></details>`:''}
    ${ents.length?`<div class="ents">${ents.map(e=>`<div class="ent"><span class="d"><b>${money(e.amount)}</b> · ${esc(e.party||'—')} · ${esc(e.date)}${e.invoice_no?' · '+esc(e.invoice_no):''}${e.review?' <span class="flag">check</span>':''}</span>
       ${e.review?`<button class="btn ghost sm" data-ok="${e.id}"><i data-lucide="check"></i>${esc(t('confirmBtn'))}</button>`:''}
       <button class="btn danger sm" data-rm="${e.id}"><i data-lucide="trash-2"></i>${esc(t('removeBtn'))}</button></div>`).join('')}</div>`:''}</div></div>`;
};
function approvalCard(d,crit){
  if(d.receipt)return '';
  const blocked=crit>0;
  const body=d.approval_id?
    `<div class="banner" style="background:var(--ok-soft);color:var(--ok)"><i data-lucide="circle-check"></i><span>${esc(t('apDone'))}</span></div>
     <div class="acts"><button class="btn primary" id="clFile"><i data-lucide="send"></i>${esc(t('filedBtn'))}</button></div>`
   :blocked?`<div class="banner warn"><i data-lucide="lock"></i><span>${esc(t('apBlocked'))} (${crit}).</span></div>`
   :(CL.code?`<p>${esc(t('codeIs'))}</p><div class="codebox num" id="theCode">${esc(CL.code)}</div>
      <label for="clCode" style="display:block;margin:14px 0 6px;font-weight:500">${esc(t('codeLbl'))}</label>
      <div class="kv"><input id="clCode" class="field" style="max-width:200px" inputmode="numeric" maxlength="6" autocomplete="one-time-code"><button class="btn primary" id="clApprove"><i data-lucide="badge-check"></i>${esc(t('apGo'))}</button></div>
      <div class="hint err" id="clCodeErr" role="alert"></div>`
      :`<div class="acts"><button class="btn primary" id="clGetCode"><i data-lucide="key-round"></i>${esc(t('getCode'))}</button></div>`);
  return `<div class="card"><div class="card-h"><span class="ico"><i data-lucide="badge-check"></i></span><div class="grow"><h2>${esc(t('apH'))}</h2><small>${esc(t('apD'))}</small></div></div>${body}</div>`;
}
function receiptCard(r){
  return `<div class="receipt"><span class="stamp">${esc(t('sim'))}</span><div class="card-h"><span class="ico"><i data-lucide="receipt"></i></span><div class="grow"><h2>${esc(t('rcH'))}</h2><small>${esc(t('rcN'))}</small></div></div>
    <div class="kv"><span class="muted">${esc(t('ref'))}</span><code id="rcRef">${esc(r.reference)}</code><button class="btn ghost sm" id="rcCopy"><i data-lucide="copy"></i>${esc(t('copy'))}</button></div>
    <p class="muted" style="margin:12px 0 0">${esc(r.period||'')} · ${esc(t('netPay'))}: ${rupees(r.net_payable_paise)}</p></div>`;
}
function bindClose(){
  const more=$('clMore');if(more)more.onclick=()=>{CL.showImport=true;renderClose();};
  const run0=$('clRun');if(run0)run0.onclick=()=>runClose(false);
  if($('clPick')){
    $('clPick').onclick=()=>$('clFile').click();
    $('clFile').onchange=e=>{importFiles([...e.target.files]);e.target.value='';};
    const dz=$('dz');
    ['dragenter','dragover'].forEach(ev=>dz.addEventListener(ev,e=>{e.preventDefault();dz.classList.add('over');}));
    ['dragleave','drop'].forEach(ev=>dz.addEventListener(ev,e=>{e.preventDefault();dz.classList.remove('over');}));
    dz.addEventListener('drop',e=>importFiles([...e.dataTransfer.files]));
    $('clMonth').onchange=e=>{CL.month=e.target.value||CL.month;};
  }
  $('killSw').onchange=async e=>{try{const r=await post('/sim/autonomy',{enabled:e.target.checked});if(CL.data)CL.data.autonomy=r.enabled;CL.autonomy=r.enabled;$('killTxt').textContent=r.enabled?t('killOn'):t('killOff');}catch{toast(t('oops'),'err');}};
  document.querySelectorAll('[data-rm]').forEach(b=>b.onclick=async()=>{
    if(!await confirmBox(t('rmT'),t('rmD'),t('rmGo')))return;
    try{await api('/sim/entries/'+b.dataset.rm,{method:'DELETE',headers:H});toast(t('entryGone'));await runClose(true);}catch{toast(t('oops'),'err');}});
  document.querySelectorAll('[data-ok]').forEach(b=>b.onclick=async()=>{
    try{await api('/sim/entries/'+b.dataset.ok+'/confirm',{method:'POST',headers:H});toast(t('entryOk'));await runClose(true);}catch{toast(t('oops'),'err');}});
  const gc=$('clGetCode');if(gc)gc.onclick=async()=>{
    try{const r=await post('/sim/code',{snapshot_id:CL.data.snapshot.id});if(r.error){toast(r.error,'err');return;}CL.code=r.code;renderClose();$('clCode')&&$('clCode').focus();}catch{toast(t('oops'),'err');}};
  const ap=$('clApprove');if(ap)ap.onclick=async()=>{
    try{const r=await post('/sim/approve',{snapshot_id:CL.data.snapshot.id,code:$('clCode').value});
      if(r.error){$('clCodeErr').textContent=r.error;return;}CL.data.approval_id=r.approval_id;CL.code=null;renderClose();toast(t('apDone'));
      const nx=$('clFile');if(nx){nx.scrollIntoView({block:'center',behavior:'smooth'});nx.focus({preventScroll:true});}}catch{toast(t('oops'),'err');}};
  const fl=$('clFile');if(fl)fl.onclick=async()=>{
    fl.disabled=true;try{const r=await post('/sim/file',{approval_id:CL.data.approval_id});
      if(r.error){toast(r.error,'err');if(r.stale){CL.data.approval_id=null;await runClose(true);}else fl.disabled=false;return;}CL.data.receipt=r.receipt;renderClose();$('rcRef')&&$('rcRef').scrollIntoView({block:'center'});}catch{toast(t('oops'),'err');fl.disabled=false;}};
  const cp=$('rcCopy');if(cp)cp.onclick=()=>{navigator.clipboard&&navigator.clipboard.writeText($('rcRef').textContent).then(()=>toast(t('copied')));};
}
async function importFiles(files){
  for(const f of files){
    if(f.size>5*1048576){CL.imports.push({name:f.name,ok:false,text:'over 5 MB'});continue;}
    const text=await f.text();const head=text.trimStart();
    const kind=head.startsWith('<')?'tally':/supplier_gstin/i.test(head.split('\n')[0])?'gstr2b':'csv';
    try{
      const r=await post('/sim/import',{kind,text});
      if(r.error){CL.imports.push({name:f.name,ok:false,text:r.error});continue;}
      const parts=kind==='gstr2b'?[(r.gstr2b_lines||0)+' supplier lines']:[(r.added||0)+' '+t('imported'),r.skipped_duplicates?r.skipped_duplicates+' '+t('skippedDup'):'',r.flagged_for_review?r.flagged_for_review+' '+t('flagged'):'',(r.rows_rejected&&r.rows_rejected.length)?r.rows_rejected.length+' '+t('rejected'):''].filter(Boolean);
      CL.imports.push({name:f.name+' ('+({tally:'Tally',csv:'CSV',gstr2b:'GSTR-2B'}[kind])+')',ok:true,text:parts.join(' · ')});
    }catch{CL.imports.push({name:f.name,ok:false,text:t('oops')});}
  }
  CL.showImport=true;renderClose();
}
async function runClose(quiet){
  CL.busy=true;CL.err='';CL.code=null;renderClose();
  const timers=[setTimeout(()=>{$('rp1')&&($('rp1').className='done');$('rp2')&&($('rp2').className='now');},1200),setTimeout(()=>{$('rp2')&&($('rp2').className='done');$('rp3')&&($('rp3').className='now');},2600)];
  try{const d=await post('/sim/close',{month:CL.month,analyse:false});CL.data=d;CL.loaded=true;}
  catch{CL.err=t('oops');}
  timers.forEach(clearTimeout);CL.busy=false;CL.showImport=false;renderClose();
  if(!quiet&&CL.data){const el=document.querySelector('.finding,.tile');el&&el.scrollIntoView({behavior:'smooth',block:'start'});}
}

/* ======================================================================
   INSIGHTS
   ====================================================================== */
const INS={data:null,series:null,busy:false,loaded:false,err:''};
async function loadInsights(){
  renderInsights();loadRecv(true);
  try{[INS.data,INS.series]=await Promise.all([api('/sim/insights',{headers:H}),api('/sim/series?months=12',{headers:H})]);INS.loaded=true;INS.err='';}
  catch{INS.err=t('oops');}
  renderInsights();
}
function spark(vals){
  const v=(vals||[]).map(x=>x==null||!isFinite(x)?null:x);const pts=v.map((y,i)=>[i,y]).filter(p=>p[1]!=null);
  if(pts.length<2)return '';
  const W=120,Hh=40,xs=i=>4+(W-8)*i/Math.max(1,v.length-1),ys=[...pts.map(p=>p[1])],mn=Math.min(...ys),mx=Math.max(...ys),span=(mx-mn)||1;
  const y=val=>Hh-5-(Hh-12)*(val-mn)/span;
  const d=pts.map((p,k)=>(k?'L':'M')+xs(p[0]).toFixed(1)+' '+y(p[1]).toFixed(1)).join(' ');
  const last=pts[pts.length-1];
  return `<svg class="spark" viewBox="0 0 ${W} ${Hh}" preserveAspectRatio="none" role="img" aria-label="Trend over ${pts.length} months"><path class="a" d="${d} L${xs(last[0]).toFixed(1)} ${Hh} L${xs(pts[0][0]).toFixed(1)} ${Hh} Z"/><path class="l" d="${d}"/><circle cx="${xs(last[0]).toFixed(1)}" cy="${y(last[1]).toFixed(1)}" r="3.5"/></svg>`;
}
const fmtVal=(v,u)=>u==='ratio'?(v*100).toFixed(1)+'%':(u&&u.startsWith('rupees'))?money(v)+(u.includes('item')?' per item':''):(Math.round(v*100)/100).toLocaleString('en-IN');
const chipFor=f=>f.status==='validated'?`<span class="chip ok"><i data-lucide="badge-check"></i>${esc(t('chV'))}</span>`:f.status==='indicative'?`<span class="chip warn">${esc(t('chI'))}</span>`:`<span class="chip info">${esc(t('chB'))}</span>`;
function renderInsights(){
  renderInsightsBase();
  const root=$('insRoot');if(!root)return;
  const sec=document.createElement('section');sec.className='card';sec.id='insRecv';sec.setAttribute('aria-labelledby','insRecvH');
  const hero=root.querySelector('.hero');if(hero)hero.after(sec);else root.prepend(sec);
  paintRecv(true);
}
function renderInsightsBase(){
  const root=$('insRoot');if(!root)return;
  const ins=INS.data&&INS.data.insights&&INS.data.insights[0];
  const facts=ins?ins.facts:[];const own=facts.filter(f=>!f.market),mk=facts.filter(f=>f.market);
  const S=INS.series;
  const hero=`<div class="hero"><h1>${esc(t('insH'))}</h1><p>${esc(t('insSub'))}</p><div class="row">
    <button class="btn primary" id="insRefresh" ${INS.busy?'disabled':''}><i data-lucide="${INS.busy?'loader-circle':'refresh-cw'}"></i>${esc(t('refresh'))}</button>
    ${ins?`<span style="opacity:.9">${esc(t('updated'))} ${esc(new Date(ins.at.replace(' ','T')).toLocaleString('en-IN',{dateStyle:'medium',timeStyle:'short'}))}</span>`:''}
    ${INS.busy?`<span style="opacity:.9">~1 min</span>`:''}</div></div>`;
  if(!INS.loaded&&!INS.err){root.innerHTML=hero+`<div class="grid4">${'<div class="skeleton" style="height:130px"></div>'.repeat(4)}</div><div class="skeleton" style="height:220px"></div>`;icons();bindIns();return;}
  if(INS.err){root.innerHTML=hero+`<div class="banner warn"><i data-lucide="circle-alert"></i><span>${esc(INS.err)}</span></div>`;icons();bindIns();return;}
  if(!ins){root.innerHTML=hero+`<div class="card"><div class="empty-state">${emptySvg()}<h2 style="font:700 20px var(--font-d);margin:0">${esc(t('noIns'))}</h2>
     <div class="acts"><button class="btn primary" id="goClose"><i data-lucide="calendar-check"></i>${esc(t('nClose'))}</button><button class="btn ghost" id="goChat"><i data-lucide="receipt-text"></i>${esc(t('c2t'))}</button></div></div></div>`;
    icons();bindIns();return;}
  const byName=n=>own.find(f=>f.name===n);
  const share=S?S.purchases.map((p,i)=>S.sales[i]>0?100*p/S.sales[i]:null):null;
  const growth=S?S.sales.map((s,i)=>i&&S.sales[i-1]>0?100*(s-S.sales[i-1])/S.sales[i-1]:null):null;
  const tiles=[
    {n:'Gross margin',l:t('mMargin'),sp:S&&S.margin_pct},
    {n:'Purchases as a share of sales',l:t('mBuy'),sp:share},
    {n:'Monthly sales growth',l:t('mGrow'),sp:growth},
    {n:'Input tax credit as a share of tax charged',l:t('mItc'),sp:null}].map(m=>{const f=byName(m.n);if(!f)return '';
      return `<div class="tile metric"><span class="lbl">${esc(m.l)}</span><span class="val">${fmtVal(f.value,f.unit)}</span>${m.sp?spark(m.sp):''}<div class="foot">${chipFor(f)}</div></div>`;}).join('');
  const found=own.map(f=>{
    const ev=(INS.data.formulas||[]).find(x=>x.expression===f.expression);const e=ev?ev.evidence:{};
    const how=f.kind==='predictive'&&f.improvement!=null
      ?`${(100*f.improvement).toFixed(0)}% ${esc(t('beat'))} · ${e.n_months||''} ${esc(t('months'))}`
      :`${esc(f.expression)} · ${e.n_months||''} ${esc(t('months'))}`;
    return `<div class="fact"><div class="t"><b>${esc(f.name)}</b>${chipFor(f)}<details><summary>${esc(t('how'))}</summary><p class="muted" style="margin:6px 0 0">${how}</p>${f.why?`<p class="muted" style="margin:6px 0 0">${esc(f.why)}</p>`:''}${e.reason?`<p class="muted" style="margin:6px 0 0">${esc(e.reason)}</p>`:''}</details></div><span class="v">${fmtVal(f.value,f.unit)}</span></div>`;}).join('');
  const you=(byName('Gross margin')||{}).value;const youPct=you!=null?you*100:null;
  const market=mk.length?`<div class="card"><div class="card-h"><span class="ico"><i data-lucide="globe"></i></span><div class="grow"><h2>${esc(t('mkH'))}</h2></div></div>
    ${mk.map(m=>{const lo=m.low,hi=m.high==null?m.low:m.high;const isM=/margin/i.test(m.market)&&youPct!=null;
      const maxv=Math.max(hi,isM?youPct:0)*1.25||1;const pct=x=>(100*x/maxv).toFixed(1)+'%';
      let host='';try{host=new URL(m.source).hostname.replace(/^www\./,'');}catch{}
      return `<div class="fact"><div class="t"><b>${esc(m.market)}</b> <span class="chip ${m.official?'ok':'warn'}">${esc(m.official?t('off'):t('notOff'))}</span>
        <small>${esc(t('webR'))}: ${lo}${m.high!=null?'–'+hi:''}${esc(m.unit||'')} · <a href="${esc(m.source)}" target="_blank" rel="noopener">${esc(host)}</a></small>
        ${isM?`<div class="range" role="img" aria-label="${esc(t('yourM'))} ${youPct.toFixed(1)}%, ${esc(t('webR'))} ${lo} to ${hi}"><div class="track"></div><div class="band" style="left:${pct(lo)};width:calc(${pct(hi)} - ${pct(lo)} + 4px)"></div><div class="you" style="left:${pct(youPct)}"></div><span class="tag" style="left:${pct(youPct)}">${esc(t('yourM'))} ${youPct.toFixed(1)}%</span><div class="ticks"><span>0</span><span>${maxv.toFixed(0)}%</span></div></div>`:''}</div></div>`;}).join('')}</div>`:'';
  const notes=(ins.notes||[]).length?`<div class="card"><div class="card-h"><span class="ico"><i data-lucide="book-open"></i></span><div class="grow"><h2>${esc(t('notesH'))}</h2><small>${esc(t('notesS'))}</small></div></div>
    ${ins.notes.map(n=>`<div class="quote"><b>${esc(n.name)}</b><br>“${esc(n.text)}”<cite>${esc(n.attribution)}</cite></div>`).join('')}</div>`:'';
  const failed=(INS.data.formulas||[]).filter(f=>f.status==='rejected');
  const fails=failed.length?`<div class="card"><details><summary style="cursor:pointer;min-height:44px;display:flex;align-items:center;gap:10px;font:700 19px var(--font-d)"><i data-lucide="flask-conical"></i>${esc(t('failH'))} (${failed.length})</summary>
    <div style="margin-top:12px">${failed.map(f=>`<div class="fact"><div class="t"><b>${esc(f.name)}</b><small><code>${esc(f.expression)}</code></small><small>${esc((f.evidence||{}).reason||'')}</small></div><span class="chip crit">${f.source==='seed'?'ours':'model idea'}</span></div>`).join('')}</div></details></div>`:'';
  root.innerHTML=hero+(tiles?`<div class="grid4">${tiles}</div>`:'')
    +`<div class="card"><div class="card-h"><span class="ico"><i data-lucide="lightbulb"></i></span><div class="grow"><h2>${esc(t('insH'))}</h2></div></div>${found}</div>`+market+notes+fails
    +`<p class="muted" style="text-align:center">${esc(t('caNote'))}</p>`;
  icons();bindIns();
}
function emptySvg(){return `<svg viewBox="0 0 140 100" role="img" aria-label="" aria-hidden="true"><rect x="10" y="60" width="18" height="30" rx="4" fill="var(--teal-soft)"/><rect x="36" y="44" width="18" height="46" rx="4" fill="var(--teal)" opacity=".5"/><rect x="62" y="28" width="18" height="62" rx="4" fill="var(--teal)"/><rect x="88" y="50" width="18" height="40" rx="4" fill="var(--gold)" opacity=".7"/><circle cx="118" cy="22" r="14" fill="var(--gold-soft)"/><path d="M112 22l4 4 8-9" stroke="var(--gold-d)" stroke-width="3" fill="none" stroke-linecap="round"/></svg>`;}
function bindIns(){
  const r=$('insRefresh');if(r)r.onclick=async()=>{
    INS.busy=true;renderInsights();
    try{await post('/sim/close',{month:CL.month,analyse:true});toast(t('updated'));}catch{toast(t('oops'),'err');}
    INS.busy=false;await loadInsights();};
  const a=$('goClose');if(a)a.onclick=()=>setRoute('close');const b=$('goChat');if(b)b.onclick=()=>setRoute('chat');
}

/* ======================================================================
   BUSINESS PERSONAL INTELLIGENCE
   Unifies Credit, Readiness, memory and new ledger-behaviour signals into
   one page, plus deterministic recommendations. Nothing here is written by
   a model -- every number traces back to /sim/intelligence's profile JSON.
   ====================================================================== */
const INTEL={data:null,busy:false,loaded:false,err:''};
async function loadIntel(){
  renderIntel();
  try{INTEL.data=await api('/sim/intelligence',{headers:H});INTEL.loaded=true;INTEL.err='';}
  catch{INTEL.err=t('oops');}
  renderIntel();
}
const sevChip=sev=>sev==='critical'?`<span class="chip crit">${esc(t('sevC'))}</span>`
  :sev==='warn'?`<span class="chip warn">${esc(t('sevW'))}</span>`
  :`<span class="chip info">${esc(t('sevI'))}</span>`;
const statusChip=st=>st==='verified'?`<span class="chip ok">${esc(t('chV'))}</span>`
  :st==='indicative'?`<span class="chip warn">${esc(t('chI'))}</span>`
  :`<span class="chip info">${esc(t('intelThin'))}</span>`;
function renderIntel(){
  const root=$('intelRoot');if(!root)return;
  const hero=`<div class="hero"><h1>${esc(t('intelH'))}</h1><p>${esc(t('intelSub'))}</p><div class="row">
    <button class="btn primary" id="intelRefresh" ${INTEL.busy?'disabled':''}><i data-lucide="${INTEL.busy?'loader-circle':'refresh-cw'}"></i>${esc(t('refresh'))}</button>
    <button class="btn gold" id="dlIntelReport"><i data-lucide="file-text"></i>${esc(t('dlIntelReport'))}</button>
    <button class="btn" id="dlBankDossier"><i data-lucide="file-badge"></i>${esc(t('dlBankDossier'))}</button></div></div>`;
  if(!INTEL.loaded&&!INTEL.err){root.innerHTML=hero+`<div class="grid4">${'<div class="skeleton" style="height:130px"></div>'.repeat(4)}</div><div class="skeleton" style="height:220px"></div>`;icons();bindIntel();return;}
  if(INTEL.err){root.innerHTML=hero+`<div class="banner warn"><i data-lucide="circle-alert"></i><span>${esc(INTEL.err)}</span></div>`;icons();bindIntel();return;}
  const p=(INTEL.data||{}).profile||{};const recs=(INTEL.data||{}).recommendations||[];
  const idn=p.identity||{};
  const idLine=[idn.sector,idn.state,idn.employees?idn.employees+' staff':null].filter(Boolean).join(' · ')||t('intelNoProfile');

  const fh=p.financial_health||{};
  const finTile=fh.band&&fh.band!=='insufficient'?`<div class="tile metric"><span class="lbl">${esc(t('secFinancial'))}</span>
    <span class="val" style="text-transform:capitalize">${esc(fh.band)}</span>
    <div class="foot"><span class="chip ${fh.band==='strong'?'ok':fh.band==='fair'?'info':'warn'}">${esc(fh.score)}/100</span>
    ${fh.calibrated?'':`<span class="chip warn" title="${esc(fh.fairness_note||'')}">${esc(t('notCalibrated'))}</span>`}</div></div>`
    :`<div class="tile metric"><span class="lbl">${esc(t('secFinancial'))}</span><span class="val">—</span><div class="foot">${esc(t('intelThin'))}</div></div>`;

  const bq=p.books_quality||{};
  const booksTile=bq.band?`<div class="tile metric"><span class="lbl">${esc(t('secBooks'))}</span>
    <span class="val" style="text-transform:capitalize">${esc(bq.band.replace('_',' '))}</span>
    <div class="foot"><span class="chip ${bq.band==='ready'?'ok':bq.band==='getting_there'?'info':'warn'}">${esc(bq.score)}/100</span></div></div>`
    :`<div class="tile metric"><span class="lbl">${esc(t('secBooks'))}</span><span class="val">—</span><div class="foot">${esc(t('intelThin'))}</div></div>`;

  const beh=p.behaviour||{};
  const cc=beh.customer_concentration||{};
  const concTile=cc.status==='verified'?`<div class="tile metric"><span class="lbl">${esc(t('concTitle'))}</span>
    <span class="val">${(cc.value.top1_share*100).toFixed(0)}%</span>
    <div class="foot">${cc.flag_concentrated?`<span class="chip warn">${esc(t('concFlag'))}</span>`:`<span class="chip ok">${esc(t('concOk'))}</span>`}</div></div>`
    :`<div class="tile metric"><span class="lbl">${esc(t('concTitle'))}</span><span class="val">—</span><div class="foot">${esc(t('intelThin'))}</div></div>`;

  const ec=beh.entry_cadence||{};
  const cadTile=ec.status==='verified'?`<div class="tile metric"><span class="lbl">${esc(t('cadenceTitle'))}</span>
    <span class="val">${ec.value.median_gap_days.toFixed(0)}d</span>
    <div class="foot">${ec.flag_books_gap?`<span class="chip warn">${esc(t('gapFlag'))}</span>`:`<span class="chip ok">${esc(t('gapOk'))}</span>`}</div></div>`
    :`<div class="tile metric"><span class="lbl">${esc(t('cadenceTitle'))}</span><span class="val">—</span><div class="foot">${esc(t('intelThin'))}</div></div>`;

  const tiles=finTile+booksTile+concTile+cadTile;

  const ccDetail=cc.status==='verified'?`<div class="fact"><div class="t"><b>${esc(t('concTitle'))}</b>${cc.flag_concentrated?`<span class="chip warn">${esc(t('concFlag'))}</span>`:''}
    <small>${esc(cc.reason)}</small>
    <details><summary>${esc(t('how'))}</summary><p class="muted" style="margin:6px 0 0">
      HHI ${cc.value.hhi} (${esc(cc.value.hhi_level.replace(/_/g,' '))}) · Shannon ${cc.value.shannon_bits}/${cc.value.shannon_max_bits} bits · Gini ${cc.value.gini}<br>
      ${cc.value.top_5.map(b=>esc(b.buyer)+': '+(b.share*100).toFixed(0)+'%').join(', ')}
    </p></details></div></div>`:'';

  const rc=beh.repeat_customer_share||{};
  const rcDetail=rc.status==='verified'?`<div class="fact"><div class="t"><b>${esc(t('repeatTitle'))}</b>
    <small>${esc(rc.reason)}</small></div><span class="v">${(rc.uncertainty.point*100).toFixed(0)}%</span></div>`:'';

  const sb=beh.structural_breaks||{};
  const breaks=(sb.status==='verified'?[...(sb.value.inflow_breaks||[]).map(b=>({...b,kind:t('breakInflow')})),...(sb.value.margin_breaks||[]).map(b=>({...b,kind:t('breakMargin')}))]:[]);
  const breaksDetail=breaks.length?`<div class="fact"><div class="t"><b>${esc(t('breaksTitle'))}</b>
    <small>${breaks.map(b=>esc(b.kind)+': p='+b.p_value.toFixed(4)).join(' · ')}</small></div></div>`:'';

  const bi=beh.books_integrity||{};
  const biDetail=bi.status==='verified'?`<div class="fact"><div class="t"><b>${esc(t('benfordTitle'))}</b>
    <span class="chip ${bi.value.verdict==='ok'?'ok':'info'}">${esc(bi.value.verdict)}</span>
    <small>${esc(bi.reason)}</small></div></div>`:'';

  const behaviourCard=(ccDetail||rcDetail||breaksDetail||biDetail)?`<div class="card"><div class="card-h"><span class="ico"><i data-lucide="activity"></i></span>
    <div class="grow"><h2>${esc(t('secBehaviour'))}</h2></div></div>${ccDetail}${rcDetail}${breaksDetail}${biDetail}</div>`:'';

  const dm=p.demand||{};
  const dmKey={growing:'demandGrowing',steady:'demandSteady',seasonal:'demandSeasonal',volatile:'demandVolatile',declining:'demandDeclining',insufficient:'demandInsuff'};
  const dmChip=dm.label?`<span class="chip ${dm.label==='growing'?'ok':(dm.label==='declining'||dm.label==='volatile')?'warn':'info'}">${esc(t(dmKey[dm.label]||'demandInsuff'))}</span>`:'';
  const dmMarket=(dm.market||[]).map(m=>`<small class="muted">${esc(m.metric||'')}: ${esc(String(m.value))}${m.value_high!=null?'–'+esc(String(m.value_high)):''}${esc(m.unit||'')} · ${m.label==='official'?'official':'web'}</small>`).join(' ');
  const demandCard=(dm.label&&dm.label!=='insufficient')?`<div class="card"><div class="card-h"><span class="ico"><i data-lucide="trending-up"></i></span>
    <div class="grow"><h2>${esc(t('demandTitle'))}</h2></div>${dmChip}</div>
    <div class="fact"><div class="t"><small>${esc(dm.owner_text||'')}</small>${dmMarket}</div></div>
    <p class="muted" style="margin:6px 0 0">${esc(dm.note||'')}</p></div>`:'';

  const recItems=recs.map(r=>`<div class="fact"><div class="t"><b>${esc(r.title)}</b>${sevChip(r.severity)}
    <small>${esc(r.reason)}</small><small class="muted">${esc(t('action'))}: ${esc(r.action)}</small></div>
    ${r.gain?`<span class="v">+${esc(r.gain)}</span>`:''}</div>`).join('');
  const recCard=recs.length?`<div class="card"><div class="card-h"><span class="ico"><i data-lucide="list-checks"></i></span>
    <div class="grow"><h2>${esc(t('secRecs'))}</h2></div></div>${recItems}</div>`
    :`<div class="card"><div class="empty-state">${emptySvg()}<h2 style="font:700 20px var(--font-d);margin:0">${esc(t('noRecs'))}</h2></div></div>`;

  const idCard=`<div class="card"><div class="card-h"><span class="ico"><i data-lucide="store"></i></span>
    <div class="grow"><h2>${esc(t('secIdentity'))}</h2><small>${esc(idLine)}</small></div></div>
    <p class="muted" style="margin:0">${esc(p.fairness_note||'')}</p></div>`;

  root.innerHTML=hero+`<div class="grid4">${tiles}</div>`+idCard+demandCard+behaviourCard+recCard
    +`<p class="muted" style="text-align:center">${esc(p.limitation||'')}</p>`;
  icons();bindIntel();
}
// window.open after a wait is blocked as a pop-up; a link click is not.
function download(d){const a=document.createElement('a');a.href=d.url;a.download=d.name||'';document.body.appendChild(a);a.click();a.remove();toast('Downloaded '+(d.name||'your file'));}
function bindIntel(){
  const r=$('intelRefresh');if(r)r.onclick=()=>loadIntel();
  const dlI=$('dlIntelReport');if(dlI)dlI.onclick=async()=>{
    dlI.disabled=true;dlI.textContent=t('generating');
    try{const d=await api('/sim/report/intelligence',{headers:H});if(d.url)download(d);}
    catch{toast(t('oops'),'warn');}
    dlI.disabled=false;dlI.innerHTML=`<i data-lucide="file-text"></i>${esc(t('dlIntelReport'))}`;icons();
  };
  const dlD=$('dlBankDossier');if(dlD)dlD.onclick=async()=>{
    dlD.disabled=true;dlD.textContent=t('generating');
    try{const d=await api('/sim/report/dossier',{headers:H});if(d.url)download(d);}
    catch{toast(t('oops'),'warn');}
    dlD.disabled=false;dlD.innerHTML=`<i data-lucide="file-badge"></i>${esc(t('dlBankDossier'))}`;icons();
  };
}

/* ======================================================================
   MONEY OWED TO YOU, REGISTRATIONS TO CHECK, PROJECT REPORT, DOCUMENT MAKER
   ====================================================================== */
const tf=(k,o)=>Object.entries(o||{}).reduce((s,[a,b])=>s.split('{'+a+'}').join(b),t(k));
const isoDay=(d=new Date())=>d.getFullYear()+'-'+String(d.getMonth()+1).padStart(2,'0')+'-'+String(d.getDate()).padStart(2,'0');
const dayShort=iso=>{try{return new Date(iso.length>10?iso:iso+'T00:00:00').toLocaleDateString('en-IN',{day:'numeric',month:'short',year:'numeric'});}catch{return iso;}};
const salesN=n=>n===1?t('owSale1'):tf('owSaleN',{n});
const numOnly=v=>String(v==null?'':v).replace(/[,\s₹]|rs\.?/gi,'');
const humanize=k=>String(k||'').replace(/[_-]+/g,' ').replace(/^./,c=>c.toUpperCase());
const camel=k=>String(k||'').replace(/(?:^|_)(\w)/g,(m,c)=>c.toUpperCase());

/* ---------- money owed to you ---------- */
const RECV={data:null,err:'',loaded:false,all:false};
async function loadRecv(force){
  try{RECV.data=await api('/sim/receivables',{headers:H});RECV.err='';}catch{RECV.err=t('oops');}
  RECV.loaded=true;paintRecv(force);
}
const recvChip=s=>s==='verified'?`<span class="chip ok"><i data-lucide="badge-check"></i>${esc(t('owVerified'))}</span>`
  :s==='indicative'?`<span class="chip warn">${esc(t('owIndic'))}</span>`:`<span class="chip info">${esc(t('owInsuff'))}</span>`;
function saleHTML(s,sc){
  const st=s.status,id=sc+'-'+s.id;
  const chip=st==='paid'?`<span class="chip ok">${esc(t('owPaid'))}</span>`:st==='pending'?`<span class="chip warn">${esc(t('owUnpaid'))}</span>`:`<span class="chip">${esc(t('owUnmarked'))}</span>`;
  const due=st==='pending'&&s.due_date?' · '+esc(dayShort(s.due_date)):st==='paid'&&s.settled_on?' · '+esc(dayShort(s.settled_on)):'';
  const dateLbl=st==='paid'?t('owRecv'):t('owDue');
  const dateVal=st==='paid'?(s.settled_on||isoDay()):(s.due_date||'');
  return `<details class="sale" data-sale="${s.id}"><summary><span class="who">${esc(s.customer)}<small>${esc(dayShort(s.date))} · <b class="num">${rupees(s.paise)}</b>${due}</small></span>`
    +`<span class="st">${chip}<span class="go">${esc(t('owEdit'))}</span></span></summary>`
    +`<div class="sf"><fieldset><legend>${esc(t('owStatus'))}</legend><div class="opts">`
    +`<label class="opt"><input type="radio" name="st-${id}" value="pending"${st==='pending'?' checked':''}>${esc(t('owUnpaid'))}</label>`
    +`<label class="opt"><input type="radio" name="st-${id}" value="paid"${st==='paid'?' checked':''}>${esc(t('owPaid'))}</label></div></fieldset>`
    +`<label class="lb" for="dt-${id}" data-dl>${esc(dateLbl)}</label><input type="date" class="field" id="dt-${id}" value="${esc(dateVal)}"${st==='paid'?' max="'+isoDay()+'"':''}>`
    +`<div><button type="button" class="primary sm" data-save${st?'':' disabled'}>${esc(t('owSave'))}</button></div></div></details>`;
}
function recvHTML(sc){
  const d=RECV.data,hid=sc==='pane'?'recvPaneH':'insRecvH';
  const head=chip=>`<div class="rh"><h3 id="${hid}">${esc(t('owH'))}</h3>${chip||''}</div>`;
  if(!RECV.loaded)return head()+'<div class="skeleton" style="height:90px"></div>';
  if(!d)return head()+`<p class="err" role="alert">${esc(RECV.err||t('oops'))}</p>`;
  const pend=d.total_pending_paise||0,thin=d.status==='insufficient'&&!pend;
  let h=head(recvChip(d.status));
  if(thin){
    h+=`<div class="teach"><b>${esc(t('owEmptyH'))}</b><p>${esc(t('owEmptyP'))}</p></div>`;
  }else{
    h+=`<div class="stats"><div class="stat"><span>${esc(t('owPending'))}</span><b class="num">${rupees(pend)}</b></div>`
      +`<div class="stat${d.overdue_paise>0?' bad':''}"><span>${esc(t('owOverdue'))}</span><b class="num">${rupees(d.overdue_paise||0)}</b></div></div>`;
    if(d.as_of)h+=`<p class="note" style="margin:0 0 4px">${esc(tf('owAsOf',{d:dayShort(d.as_of)}))}</p>`;
    h+=`<h4 class="sub3">${esc(t('owAging'))}</h4>`;
    h+=['0-30','31-60','61-90','90+'].map((k,i)=>{const b=(d.aging_buckets||{})[k]||{paise:0,count:0};const w=pend?Math.max(b.paise?3:0,Math.round(100*b.paise/pend)):0;
      return `<div class="ag b${i}"><div class="t"><span>${esc(tf('owBucket',{b:k}))}</span><span><b class="num">${rupees(b.paise)}</b><small>${esc(salesN(b.count))}</small></span></div><div class="meter" aria-hidden="true"><i style="width:${w}%"></i></div></div>`;}).join('');
    if((d.top_overdue||[]).length)h+=`<h4 class="sub3">${esc(t('owTop'))}</h4><ul class="lines">`+d.top_overdue.map(o=>`<li><span>${esc(o.counterparty)}<small> · ${esc(tf('owOldest',{n:o.oldest_days}))}</small></span><b class="num">${rupees(o.paise)}</b></li>`).join('')+'</ul>';
  }
  const ds=d.dso||{};
  if(ds.value!=null){const u=ds.uncertainty;
    h+=`<p class="note"><b>${esc(tf('owDso',{v:(Math.round(ds.value*10)/10).toLocaleString('en-IN')}))}</b>`+(u&&u.lo!=null?' ('+esc(tf('owDsoRange',{lo:Math.round(u.lo),hi:Math.round(u.hi)}))+')':'')
      +`, ${esc(tf('owDsoBasis',{n:ds.n}))} ${recvChip(ds.status)}</p>`;
  }else if(!thin)h+=`<p class="note">${esc(tf('owDsoNone',{n:ds.n||0}))}</p>`;
  if((d.assumptions||[]).length)h+=`<p class="note"><b>${esc(t('owAssume'))}:</b> ${esc(d.assumptions.join('; '))}</p>`;
  const sales=d.recent_sales||[],lim=RECV.all?sales.length:6;
  h+=`<h4 class="sub3">${esc(t('owSalesH'))}</h4>`;
  h+=sales.length?sales.slice(0,lim).map(s=>saleHTML(s,sc)).join('')
      +(sales.length>6?`<button type="button" class="ghost sm more" data-more>${esc(RECV.all?t('owLess'):tf('owMoreN',{n:sales.length}))}</button>`:'')
    :`<p class="empty">${esc(t('owNone'))}</p>`;
  return h;
}
function bindRecv(root){
  const more=root.querySelector('[data-more]');if(more)more.onclick=()=>{RECV.all=!RECV.all;paintRecv(true);const m=document.querySelector('#'+root.id+' [data-more]');m&&m.focus();};
  root.querySelectorAll('.sale').forEach(el=>{
    const id=el.dataset.sale,sv=el.querySelector('[data-save]'),dt=el.querySelector('input[type=date]'),lb=el.querySelector('[data-dl]');
    const cur=RECV.data.recent_sales.find(x=>String(x.id)===id)||{};
    el.querySelectorAll('input[type=radio]').forEach(r=>r.onchange=()=>{
      sv.disabled=false;
      if(r.value==='paid'){lb.textContent=t('owRecv');dt.max=isoDay();dt.value=cur.settled_on||isoDay();}
      else{lb.textContent=t('owDue');dt.removeAttribute('max');dt.value=cur.due_date||'';}
    });
    sv.onclick=async()=>{
      const v=(el.querySelector('input[type=radio]:checked')||{}).value;if(!v)return;
      const body={status:v};if(v==='pending'&&dt.value)body.due_date=dt.value;if(v==='paid')body.settled_on=dt.value||isoDay();
      sv.disabled=true;
      try{const r=await post('/sim/receivables/'+id+'/payment',body);
        if(r.error||!r.ok){toast(r.error||t('oops'),'err');sv.disabled=false;return;}
        toast(t('owSaved'));await loadRecv(true);
        const s2=document.querySelector('#'+root.id+' [data-sale="'+id+'"] summary');s2&&s2.focus();
      }catch{toast(t('oops'),'err');sv.disabled=false;}
    };
  });
}
function paintRecv(force){
  for(const [id,sc] of [['recvPane','pane'],['insRecv','ins']]){
    const el=$(id);if(!el)continue;
    if(!force&&el.contains(document.activeElement)&&document.activeElement.closest('.sale[open]'))continue;
    el.innerHTML=recvHTML(sc);if(RECV.data)bindRecv(el);
  }
  icons();
}

/* ---------- registrations to check ---------- */
const COMP={data:null,err:'',loaded:false};
async function loadComp(){
  try{COMP.data=await api('/sim/compliance-check',{headers:H});COMP.err='';}catch{COMP.err=t('oops');}
  COMP.loaded=true;paintComp();
}
function regHTML(i){
  const gen=/^general requirement/i.test(i.source||'');
  const held=i.held==='yes'?`<span class="chip ok"><i data-lucide="badge-check"></i>${esc(t('rgHeld'))}</span>`:'';
  const src=gen?esc(t('rgGeneral')):(i.source?esc(t('rgScheme'))+': <code>'+esc(i.source)+'</code>':'');
  const ask=i.question&&(i.status==='needs_info'||i.status==='maybe');
  return `<div class="reg"><details><summary><span class="tt">${esc(i.title)}</span>${held}</summary><div class="bd"><p><b>${esc(t('rgWhy'))}:</b> ${esc(i.why)}</p>`
    +(i.where?`<p><b>${esc(t('rgWhere'))}:</b> ${esc(i.where)}</p>`:'')+(src?`<small><b>${esc(t('rgSource'))}:</b> ${src}</small>`:'')+`</div></details>`
    +(ask?`<p class="ask"><span>${esc(i.question)}</span><button type="button" class="ghost sm" data-ask="${esc(i.question)}">${esc(t('rgAnswer'))}</button></p>`:'')+`</div>`;
}
function paintComp(){
  const el=$('comp');if(!el)return;
  if(!COMP.loaded){el.innerHTML='';return;}
  const d=COMP.data;
  if(!d){el.innerHTML=`<div class="rh"><h3 id="compH">${esc(t('rgH'))}</h3></div><p class="err" role="alert">${esc(COMP.err||t('oops'))}</p>`;return;}
  const items=d.items||[],by=s=>items.filter(i=>s.includes(i.status));
  const grp=[['rgApplies',by(['applies'])],['rgNeeds',by(['needs_info','maybe'])],['rgNot',by(['not_applicable'])]];
  let h=`<div class="rh"><h3 id="compH">${esc(t('rgH'))}</h3>${d.status==='insufficient'?`<span class="chip info">${esc(t('intelThin'))}</span>`:`<span class="chip warn">${esc(t('rgIndic'))}</span>`}</div>`
    +`<p class="note" style="margin:0">${esc(t('rgIntro'))}</p>`
    +`<p class="note"><b>${esc(tf('rgCount',{a:grp[0][1].length,n:by(['needs_info']).length}))}</b></p>`;
  if(d.status==='insufficient')h+=`<div class="banner" style="margin-top:8px"><i data-lucide="info"></i><span>${esc(t('rgThin'))}</span></div>`;
  h+=grp.filter(g=>g[1].length).map(g=>`<div class="grp"><h4 class="sub3" style="margin-top:0">${esc(t(g[0]))} (${g[1].length})</h4>${g[1].map(regHTML).join('')}</div>`).join('');
  h+=`<p class="note" id="compDisc"><b>${esc(lang==='en'&&d.disclaimer?d.disclaimer:t('rgDisc'))}</b></p>`;
  el.innerHTML=h;icons();
  el.querySelectorAll('[data-ask]').forEach(b=>b.onclick=()=>askInChat(b.dataset.ask));
}
function askInChat(q){
  setRoute('chat');msg.placeholder=q;msg.focus();toast(t('rgAnswerToast'));
  const rst=()=>{msg.placeholder=t('ph');msg.removeEventListener('blur',rst);};msg.addEventListener('blur',rst);
}

/* ---------- project report (DPR) ---------- */
const ACTS=[['manufacturing','dprActM'],['service','dprActS'],['trading','dprActT'],['unsure','dprActU']];
function openDpr(){
  $('dErr').textContent='';$('dprOut').innerHTML='';
  const sc=$('dScheme');if(!sc.options.length)sc.innerHTML='<option>PMEGP</option>';else if([...sc.options].some(o=>o.value==='PMEGP')&&!sc.dataset.set){sc.value='PMEGP';sc.dataset.set='1';}
  const a=$('dAct'),prev=a.value;
  a.innerHTML='<option value="">'+esc(t('dprActPick'))+'</option>'+ACTS.map(x=>'<option value="'+x[0]+'">'+esc(t(x[1]))+'</option>').join('');a.value=prev||'';
  dprLoan();openDlg($('dprDlg'),$('dScheme'));
}
function dprLoan(){const c=+numOnly($('dCost').value),o=+numOnly($('dOwn').value)||0;$('dLoan').textContent=c>0&&c>o?tf('dprLoan',{a:money(c-o)}):'';}
$('dprBtn').onclick=openDpr;$('dCancel').onclick=()=>closeDlg($('dprDlg'));
['dCost','dOwn'].forEach(id=>$(id).addEventListener('input',dprLoan));
$('dprForm').onsubmit=async e=>{
  e.preventDefault();const go=$('dGo');go.disabled=true;go.textContent=t('dprBusy');$('dErr').textContent='';$('dprOut').innerHTML='';
  const act=$('dAct').value;
  try{const r=await post('/sim/dpr',{scheme:$('dScheme').value,activity:act==='unsure'?'':act,product:$('dProd').value,project_cost:numOnly($('dCost').value),own_contribution:numOnly($('dOwn').value),
      employees:numOnly($('dEmp').value),tenure:numOnly($('dTen').value),interest_rate:numOnly($('dRate').value),growth_pct:numOnly($('dGrow').value),language:lang});
    if(r.error){$('dErr').textContent=r.error;}
    else{
      const need=r.still_needed||[];
      $('dprOut').innerHTML=`<div class="res-box"><div class="rh"><h3 id="dprRes" tabindex="-1">${esc(t('dprReady'))}</h3><span class="chip warn">${esc(t('dprDraft'))}</span></div>`
        +`<p class="note" style="margin:0 0 8px">${esc(t('dprDraftNote'))}</p><a class="chip" href="${esc(r.url)}" download="${esc(r.name)}"><i data-lucide="download"></i>${esc(r.name)}</a>`
        +`<h4 class="sub3">${esc(t('dprNeed'))}</h4>`+(need.length?`<ul class="chk">${need.map(x=>`<li><i data-lucide="square"></i><span>${esc(x)}</span></li>`).join('')}</ul>`:`<p class="note">${esc(t('dprNeedNone'))}</p>`)+'</div>';
      icons();$('dprRes').focus();
      add('them',esc(t('dprChat')));addFile(r);
    }
  }catch{$('dErr').textContent=t('oops');}
  go.disabled=false;go.textContent=t('dprGo');
};

/* ---------- document maker (DocAgent) ---------- */
const GEN={kinds:null};let MYDOCS=[];
async function loadKinds(){
  if(GEN.kinds)return GEN.kinds;
  try{const d=await api('/sim/docgen/kinds',{headers:H});GEN.kinds=d.kinds||[];}catch{GEN.kinds=null;}
  return GEN.kinds;
}
const kindOf=k=>(GEN.kinds||[]).find(x=>x.kind===k);
const kindTitle=k=>(kindOf(k)||{}).title||humanize(k);
const FMTK={docx:'fmtDocx',xlsx:'fmtXlsx',pdf:'fmtPdf',json:'fmtJson'};
const fmtLabel=f=>FMTK[f]?t(FMTK[f]):String(f||'').toUpperCase();
async function initGen(){const k=await loadKinds();$('genSec').hidden=!k;if(k)loadMyDocs();}
async function loadMyDocs(){
  try{MYDOCS=(await api('/sim/docgen/list',{headers:H})).documents||[];}catch{MYDOCS=[];}
  paintMyDocs();
}
function paintMyDocs(){
  const el=$('myDocs');if(!el)return;
  el.innerHTML=MYDOCS.length?MYDOCS.map(x=>`<div class="dl"><div class="m"><b>${esc(kindTitle(x.kind))}</b><small>${esc(fmtLabel(x.fmt))} · ${esc(dayShort(x.created_at||''))}${x.rating?' · '+esc(tf('gnRated',{n:x.rating})):''}</small>`
      +`<div class="chips" style="margin-top:4px"><span class="chip ${x.status==='reviewed'?'ok':'warn'}">${esc(x.status==='reviewed'?t('gnReviewed'):t('gnDraft'))}</span>${x.flags_count?`<span class="chip warn">${esc(tf('gnItems',{n:x.flags_count}))}</span>`:''}</div></div>`
      +`<button type="button" class="ghost sm" data-dl="${esc(x.id)}" data-f="${esc(x.fmt)}"><i data-lucide="download"></i>${esc(t('gnDlAs'))} ${esc(fmtLabel(x.fmt))}</button></div>`).join('')
    :`<p class="empty">${esc(t('myDocsNone'))}</p>`;
  el.querySelectorAll('[data-dl]').forEach(b=>b.onclick=()=>renderDoc(b.dataset.dl,b.dataset.f,b));
  icons();
}
async function renderDoc(id,fmt,btn){
  if(btn)btn.disabled=true;
  try{const r=await post('/sim/docgen/'+id+'/render',{fmt});if(r.error||!r.url)toast(r.error||t('oops'),'err');else download(r);}
  catch{toast(t('oops'),'err');}
  if(btn)btn.disabled=false;
}
const flagText=f=>{const k='fl'+camel(f.code);return T.en[k]?t(k):t('flUnknown');};
function docCardHTML(r,compact){
  const flags=r.flags||[],kd=kindOf(r.kind),fmts=(kd&&kd.formats&&kd.formats.length)?kd.formats:['docx','xlsx','pdf','json'];
  const uid=Math.random().toString(36).slice(2,8);
  const rev=r.status==='reviewed';
  let h=`<div class="rh"><h3 tabindex="-1">${esc(kindTitle(r.kind))}</h3><span class="chip ${rev?'ok':'warn'}">${esc(rev?t('gnReviewed'):t('gnDraft'))}</span></div>`;
  if(r.url)h+=`<div><a class="chip" href="${esc(r.url)}" download="${esc(r.name||'')}"><i data-lucide="download"></i>${esc(r.name||t('gnDone'))}</a></div>`;
  if(r.passport&&r.passport.path)h+=`<div class="chips">${ppChip(r.passport)}</div><p class="note" style="margin:0">${esc(t('dpNote'))}</p>`;
  if(flags.length||(r.review_required&&!rev)){
    h+=`<h4 class="sub3" style="margin:4px 0">${esc(t('gnNeedsReview'))}</h4>`;
    h+=flags.length?`<ul class="flags">${flags.map(f=>`<li><i data-lucide="triangle-alert"></i><span>${esc(flagText(f))}${f.section?`<small>${esc(t('gnSection'))}: ${esc(/^[a-z0-9_]+$/.test(f.section)?humanize(f.section):f.section)}</small>`:''}${f.message?`<small>${esc(f.message)}</small>`:''}</span></li>`).join('')}</ul>`:`<p class="note">${esc(t('gnReviewReq'))}</p>`;
  }
  const others=fmts.filter(f=>!(r.url&&f===r.fmt));
  h+=`<div class="acts">${others.map(f=>`<button type="button" class="ghost sm" data-fmt="${esc(f)}"><i data-lucide="download"></i>${esc(t('gnDlAs'))} ${esc(fmtLabel(f))}</button>`).join('')}`
    +(!rev?`<button type="button" class="primary sm" data-review><i data-lucide="check"></i>${esc(t('gnMark'))}</button>`:'')+`</div>`;
  if(!compact&&!r.rated){
    h+=`<fieldset class="stars"><legend>${esc(t('gnRate'))}</legend><div class="ro">`+[1,2,3,4,5].map(n=>`<label data-n="${n}"><input type="radio" name="rt-${uid}" value="${n}" aria-label="${esc(tf('gnStar',{n}))}"><span aria-hidden="true">☆</span></label>`).join('')+`</div></fieldset>`
      +`<label for="nt-${uid}" style="font-size:13.5px;font-weight:500">${esc(t('gnNote'))}</label><textarea id="nt-${uid}" rows="2" maxlength="500"></textarea>`
      +`<div><button type="button" class="ghost sm" data-send disabled>${esc(t('gnSend'))}</button></div>`;
  }else if(r.rated)h+=`<p class="note" role="status">${esc(t('gnThanks'))}</p>`;
  return h;
}
function paintDocCard(host,r,compact,focusHead){
  host.innerHTML=docCardHTML(r,compact);icons();
  host.querySelectorAll('[data-fmt]').forEach(b=>b.onclick=()=>renderDoc(r.doc_id,b.dataset.fmt,b));
  const rv=host.querySelector('[data-review]');
  if(rv)rv.onclick=async()=>{
    if(!await confirmBox(t('gnMarkT'),t('gnMarkD'),t('gnMark')))return;
    rv.disabled=true;
    try{const x=await post('/sim/docgen/'+r.doc_id+'/review',{});
      if(x.error||x.ok===false){toast(x.error||t('oops'),'err');rv.disabled=false;return;}
      r.status=x.status||'reviewed';toast(t('gnMarked'));paintDocCard(host,r,compact,true);loadMyDocs();
    }catch{toast(t('oops'),'err');rv.disabled=false;}
  };
  const sd=host.querySelector('[data-send]');
  if(sd){
    host.querySelectorAll('.stars label').forEach(l=>l.querySelector('input').onchange=e=>{const n=+e.target.value;
      host.querySelectorAll('.stars label').forEach(x=>{const on=+x.dataset.n<=n;x.classList.toggle('on',on);x.querySelector('span').textContent=on?'★':'☆';});sd.disabled=false;});
    sd.onclick=async()=>{
      const n=+((host.querySelector('.stars input:checked')||{}).value||0);if(!n)return;sd.disabled=true;
      try{const x=await post('/sim/docgen/'+r.doc_id+'/feedback',{rating:n,note:(host.querySelector('textarea')||{}).value||''});
        if(x.error||x.ok===false){toast(x.error||t('oops'),'err');sd.disabled=false;return;}
        r.rated=n;toast(t('gnThanks'));paintDocCard(host,r,compact,true);loadMyDocs();
      }catch{toast(t('oops'),'err');sd.disabled=false;}
    };
  }
  if(focusHead){const hd=host.querySelector('h3');hd&&hd.focus();}
}
/* One request to the maker. Returns an error string, or '' when a card or a question was shown. */
async function genRun(body){
  const out=$('genOut');out.innerHTML=`<p class="note" role="status">${esc(t('gnWorking'))}</p>`;
  try{const r=await post('/sim/docgen',body);
    if(r.error){out.innerHTML='';return r.error;}
    if(r.clarify){
      const c=r.clarify;
      out.innerHTML=`<div class="dcard"><p style="margin:0">${esc(c.message||t('gnClarify'))}</p><p class="note" style="margin:0">${esc(t('gnClarify'))}</p><div class="chips">`
        +(c.options||[]).map(o=>`<button type="button" class="chip" data-kind="${esc(o.kind)}">${esc(o.title||humanize(o.kind))}</button>`).join('')+'</div></div>';
      out.querySelectorAll('[data-kind]').forEach(b=>b.onclick=async()=>{const err=await genRun({kind:b.dataset.kind});if(err)out.innerHTML=`<p class="err" role="alert">${esc(err)}</p>`;});
      const f=out.querySelector('[data-kind]');f&&f.focus();return '';
    }
    await loadKinds();
    const host=document.createElement('div');host.className='dcard';out.replaceChildren(host);paintDocCard(host,r,false,true);loadMyDocs();return '';
  }catch{out.innerHTML='';return t('oops');}
}
$('genGo').onclick=async()=>{
  const txt=$('genText').value.trim();if(!txt){$('genText').focus();return;}
  const b=$('genGo');b.disabled=true;const err=await genRun({text:txt});b.disabled=false;
  if(err)$('genOut').innerHTML=`<p class="err" role="alert">${esc(err)}</p>`;
};
/* picker */
function gdFill(){
  const k=kindOf($('gdKind').value);if(!k){$('gdCtx').innerHTML='';$('gdDesc').textContent='';$('gdFmt').innerHTML='';return;}
  $('gdDesc').textContent=(k.description||'')+(k.audience?' ('+t('gnFor')+': '+k.audience+')':'');
  const inp=key=>{const id='gx_'+key,L=T.en['ck'+camel(key)]?t('ck'+camel(key)):humanize(key);let c;
    const opts=sel=>[...$(sel).options].map(o=>'<option>'+esc(o.value)+'</option>').join('');
    if(key==='bank')c=`<select id="${id}" data-k="${key}">${opts('aBank')}</select>`;
    else if(key==='scheme')c=`<select id="${id}" data-k="${key}">${opts('aScheme')}</select>`;
    else if(key==='language')c=`<select id="${id}" data-k="${key}">${[['en','English'],['hi','हिन्दी'],['kn','ಕನ್ನಡ']].map(x=>`<option value="${x[0]}"${x[0]===lang?' selected':''}>${x[1]}</option>`).join('')}</select>`;
    else if(key==='month')c=`<input type="month" id="${id}" data-k="${key}" value="${esc(prevMonth())}">`;
    else c=`<input id="${id}" data-k="${key}" maxlength="300">`;
    return `<div><label for="${id}">${esc(L)}</label>${c}</div>`;};
  $('gdCtx').innerHTML=(k.context_keys||[]).map(inp).join('');
  $('gdFmt').innerHTML=((k.formats&&k.formats.length)?k.formats:['pdf']).map(f=>`<option value="${esc(f)}">${esc(fmtLabel(f))}</option>`).join('');
}
async function openGenPick(){
  const ks=await loadKinds();$('gdErr').textContent='';
  $('gdKind').innerHTML=(ks||[]).map(k=>`<option value="${esc(k.kind)}">${esc(k.title)}</option>`).join('');
  if(!ks||!ks.length)$('gdErr').textContent=t('gnNoKinds');
  gdFill();openDlg($('genDlg'),$('gdKind'));
}
$('genPick').onclick=openGenPick;$('gdKind').onchange=gdFill;$('gdCancel').onclick=()=>closeDlg($('genDlg'));
$('genForm').onsubmit=async e=>{
  e.preventDefault();const kind=$('gdKind').value;if(!kind)return;
  const ctx={};$('gdCtx').querySelectorAll('[data-k]').forEach(el=>{if(el.value!=='')ctx[el.dataset.k]=el.value;});
  const go=$('gdGo');go.disabled=true;$('gdErr').textContent='';
  const err=await genRun({kind,context:ctx,fmt:$('gdFmt').value});go.disabled=false;
  if(err){$('gdErr').textContent=err;return;}
  closeDlg($('genDlg'));const hd=document.querySelector('#genOut h3,#genOut [data-kind]');hd&&hd.focus();
};

/* ---------- My loan file (owner-side mirror of the bank marketplace) ---------- */
// The owner sees their own sealed file exactly as a bank does in /market/, controls
// consent to list it, and sees which banks unlocked it. Unlock/status is shared with
// the marketplace through same-origin localStorage, so the two windows close the loop.
const MYFILE_ID='KA-BLR-0412';
function lsGet(k,d){try{const v=localStorage.getItem(k);return v?JSON.parse(v):d;}catch(e){return d;}}
function lsSet(k,v){try{localStorage.setItem(k,JSON.stringify(v));}catch(e){}}
function ownerFile(){
  const name=($('bizName')&&$('bizName').textContent||'').trim();
  return {
    id:MYFILE_ID, trade:(name&&name!=='My business')?name:'Kavitha Paper Plates',
    area:'Peenya Industrial Area', district:'Bengaluru', need:'₹4,50,000', needFor:'raw paper + die set',
    trust:'verified', expiryDays:71,
    sources:[
      {name:'Udyam registration',mu:'UDYAM-KR-03-00XXXXX',ver:true,icon:'badge-check'},
      {name:'PAN + GSTIN',mu:'GSTIN 29ABXXX1234F1Z5',ver:true,icon:'file-check'},
      {name:'Bank statement (Account Aggregator)',mu:'12 months · you consented',ver:true,icon:'landmark'},
      {name:'Credit bureau (licensed partner)',mu:'Commercial score 731',ver:true,icon:'gauge'}
    ],
    figures:[
      {k:'Avg monthly inflow',v:'₹2,80,000',st:'comp'},
      {k:'Avg monthly margin',v:'24%',st:'comp'},
      {k:'Demand pattern (24 months)',v:'Seasonal · festival peaks',st:'comp'},
      {k:'GST filed, last 4 qtrs',v:'On time',st:'doc'},
      {k:'Existing EMIs',v:'₹8,500/mo',st:'doc'},
      {k:'What you want it for',v:'Raw paper rolls + new die',st:'own'}
    ],
    schemes:['MUDRA Kishore','PM Vishwakarma','CGTMSE collateral-free'],
    evidence:{
      identity:{udyam:'UDYAM-KR-03-0048721',pan:'ABCDE1234F',gstin:'29ABCDE1234F1ZW'},
      bills:[mfBill('INV-9041','29CDEFG5678G1ZS'),mfBill('INV-9042','29CDEFG5678G1ZS')],
      aa:{avg_monthly_inflow:280000,emi_debits_monthly:8500},
      ledger:{avg_monthly_inflow:280000,avg_monthly_margin_pct:24},
      gst:{last4_on_time:true,late_filings:0},
      bureau:{score:731}
    }
  };
}
function mfBill(inv,gstin){return {id:inv,party:'Suguna Pulp & Paper',invoice_no:inv,date:'2026-11-18',
  items:[{desc:'Uncoated paper roll 250gsm',qty:40,rate:1250}],base:50000,gst_rate:12,gst:6000,total:56000,gstin:gstin};}
function renderMyFile(){
  const root=$('myfileRoot');if(!root)return;
  if(window.SCAI_ACCOUNT){window.ScaiAccount.renderFile();return;}
  const f=ownerFile();
  const cert=lsGet('scai_cert',null);
  const sealed=!!(cert&&cert.id);
  const listed=sealed&&lsGet('scai_owner_listed',false);
  const unlocked=!!lsGet('scai_unlocked',{})[MYFILE_ID];
  const status=lsGet('scai_status',{})[MYFILE_ID]||'';
  const stLabel={progress:'In progress',sanctioned:'Sanctioned',rejected:'Not this time'}[status]||'No update yet';
  const stCls=status==='sanctioned'?'ok':status==='rejected'?'crit':'warn';
  const srcTag=s=>'<span class="mf-tag '+(s.ver?'ver':'ind')+'">'+(s.ver?'VERIFIED':'INDICATIVE')+'</span>';
  const stName={comp:'COMPUTED',doc:'FROM DOCUMENT',own:'STATED BY YOU'};
  root.innerHTML=
  '<div class="mf-head">'+
    '<div><h2 class="mf-h">Your loan file</h2>'+
    '<p class="mf-sub">This is exactly what a bank sees in the marketplace. Every figure shows where it came from, and it is sealed so nothing can be changed after you share it.</p></div>'+
    '<button class="btn ghost mf-openmkt" id="mfMarket"><i data-lucide="landmark"></i> See the bank marketplace</button>'+
  '</div>'+
  '<div class="mf-top">'+
    '<div class="mf-card">'+
      (sealed
        ?'<div class="mf-seal"><i data-lucide="shield-check"></i> Sealed &amp; hash-verified · '+esc(cert.id)+' · consent valid '+f.expiryDays+' more days</div>'
        :'<div class="mf-seal unsealed"><i data-lucide="lock"></i> Draft — not sealed yet. Verify &amp; seal on the right to get your certificate.</div>')+
      '<div class="mf-row"><div><div class="mf-trade">'+esc(f.trade)+'</div>'+
        '<div class="mf-loc"><i data-lucide="map-pin"></i> '+esc(f.area)+', '+esc(f.district)+' · '+esc(f.id)+'</div></div>'+
        '<div class="mf-need"><div class="n">'+esc(f.need)+'</div><div class="l">'+esc(f.needFor)+'</div></div></div>'+
      '<h3 class="mf-sec">Authoritative sources</h3>'+
      f.sources.map(s=>'<div class="mf-src"><div class="mf-sl"><i data-lucide="'+s.icon+'"></i><div><div class="mf-nm">'+esc(s.name)+'</div><div class="mf-mu">'+esc(s.mu)+'</div></div></div>'+srcTag(s)+'</div>').join('')+
      '<h3 class="mf-sec">Key figures · with source of truth</h3>'+
      f.figures.map(x=>'<div class="mf-fig"><span>'+esc(x.k)+'</span><span class="mf-fv">'+esc(x.v)+'<span class="mf-st '+x.st+'">'+stName[x.st]+'</span></span></div>').join('')+
      '<h3 class="mf-sec">Matched government schemes</h3>'+
      '<div>'+f.schemes.map(s=>'<span class="mf-schm"><i data-lucide="landmark"></i>'+esc(s)+'</span>').join('')+'</div>'+
    '</div>'+
    '<div class="mf-card mf-assure" id="mfAssure"><h3 class="mf-sec" style="margin-top:0">SaralcreditAI certificate of assurance</h3><p class="mf-empty">Checking your file…</p></div>'+
  '</div>'+
  '<div class="mf-cards">'+
      '<div class="mf-card mf-consent">'+
        '<h3 class="mf-sec" style="margin-top:0">Consent &amp; listing</h3>'+
        '<label class="mf-sw"><input type="checkbox" id="mfListed"'+(listed?' checked':'')+(sealed?'':' disabled')+'><span>List my sealed file so banks in my district can find and unlock it. I can switch this off any time.</span></label>'+
        '<p class="mf-fine">'+(sealed?'Consent handoff only — your data is never sold. Switching off stops new unlocks and the file expires on its own in '+f.expiryDays+' days.':'Seal your file first — listing unlocks once you have your certificate of assurance.')+'</p>'+
      '</div>'+
      '<div class="mf-card mf-docs">'+
        '<h3 class="mf-sec" style="margin-top:0">'+esc(t('mfDocsTitle'))+'</h3>'+
        '<p class="mf-fine">'+esc(t('mfDocsSub'))+'</p>'+
        '<div class="mf-doclist">'+
          '<button class="mf-docbtn primary" data-doc="dossier"><i data-lucide="file-text"></i><span>'+esc(t('mfDocDossier'))+'</span><i data-lucide="download"></i></button>'+
          '<button class="mf-docbtn" data-doc="intel"><i data-lucide="brain-circuit"></i><span>'+esc(t('mfDocIntel'))+'</span><i data-lucide="download"></i></button>'+
          '<button class="mf-docbtn" data-doc="dpr"><i data-lucide="clipboard-list"></i><span>'+esc(t('mfDocDpr'))+'</span><i data-lucide="arrow-right"></i></button>'+
          '<button class="mf-docbtn" data-doc="app"><i data-lucide="file-signature"></i><span>'+esc(t('mfDocApp'))+'</span><i data-lucide="arrow-right"></i></button>'+
        '</div>'+
      '</div>'+
      '<div class="mf-card">'+
        '<h3 class="mf-sec" style="margin-top:0">Banks that unlocked your file</h3>'+
        (listed?(unlocked?
          '<div class="mf-bank"><div class="mf-bk"><i data-lucide="landmark"></i> A lender unlocked your file</div><span class="chip '+stCls+'">'+stLabel+'</span></div>'+
          '<p class="mf-fine">When a bank reports the outcome, you see it here. You pay a success fee only if a loan is actually sanctioned.</p>':
          '<p class="mf-empty">No bank has unlocked your file yet. When one does, it appears here with the status they report.</p>')
         :'<p class="mf-empty">Turn on listing to let banks find your file.</p>')+
      '</div>'+
      '<div class="mf-card" id="mfQ"><h3 class="mf-sec" style="margin-top:0">'+esc(t('mfQTitle'))+'</h3><p class="mf-empty">…</p></div>'+
      '<div class="mf-card" id="mfAccess"><h3 class="mf-sec" style="margin-top:0">'+esc(t('mfPrivTitle'))+'</h3><p class="mf-empty">…</p></div>'+
  '</div>';
  const mk=$('mfMarket');if(mk)mk.onclick=()=>window.open('/market/','_blank');
  const lw=$('mfListed');if(lw)lw.onchange=()=>{lsSet('scai_owner_listed',lw.checked);renderMyFile();};
  document.querySelectorAll('.mf-docbtn[data-doc]').forEach(btn=>btn.onclick=()=>mfDoc(btn));
  icons();
  assureOwner(f,cert);
  loadOwnerThread();
  loadOwnerAccess();
}

// My loan file — one-click document & report centre. Consulting PDFs are generated
// server-side; DPR and loan application open their existing draft dialogs.
async function mfDoc(btn){
  const kind=btn.dataset.doc;
  if(kind==='dpr'){const b=$('dprBtn');if(b)b.click();return;}
  if(kind==='app'){const b=$('appBtn');if(b)b.click();return;}
  const url=kind==='dossier'?'/sim/report/dossier':'/sim/report/intelligence';
  const span=btn.querySelector('span');const old=span?span.textContent:'';
  if(span)span.textContent=t('mfDocPrep');btn.disabled=true;
  try{
    const d=await (await fetch(url,{headers:H})).json();
    if(d&&d.url)window.open(d.url,'_blank');
  }catch(e){toast(t('oops'),'err');}
  if(span)span.textContent=old;btn.disabled=false;icons();
}

// #6 — lender questions the owner can answer, closing the loop that used to
// dead-end when a file was sealed. Polls the same thread the bank window posts to.
function loadOwnerThread(){
  const el=$('mfQ');if(!el)return;
  fetch('/marketapi/thread/'+encodeURIComponent(MYFILE_ID))
    .then(r=>r.ok?r.json():Promise.reject())
    .then(res=>{
      const msgs=res.messages||[];
      let s='<h3 class="mf-sec" style="margin-top:0">'+esc(t('mfQTitle'))+(res.pending_for_owner?' <span class="mf-qbadge">'+res.pending_for_owner+'</span>':'')+'</h3>';
      if(!msgs.length){s+='<p class="mf-empty">'+esc(t('mfQEmpty'))+'</p>';}
      else{s+=msgs.map(m=>'<div class="mf-q">'+
        '<div class="mf-q-q"><i data-lucide="help-circle"></i><span>'+esc(m.question)+'</span></div>'+
        (m.answer
          ?'<div class="mf-q-a"><i data-lucide="corner-down-right"></i><span>'+esc(m.answer)+'</span></div>'
          :'<div class="mf-q-box"><textarea rows="2" data-q="'+m.id+'" placeholder="'+esc(t('mfQAnswer'))+'"></textarea>'+
           '<button class="btn mf-q-send" data-send="'+m.id+'"><i data-lucide="send"></i> '+esc(t('mfQSend'))+'</button></div>')+
        '</div>').join('');}
      el.innerHTML=s;icons();
      el.querySelectorAll('[data-send]').forEach(b=>b.onclick=()=>{
        const qid=b.getAttribute('data-send');
        const ta=el.querySelector('textarea[data-q="'+qid+'"]');
        const txt=ta?ta.value.trim():'';if(!txt)return;b.disabled=true;
        fetch('/ownerapi/answer',{method:'POST',headers:{'Content-Type':'application/json'},
          body:JSON.stringify({file_id:MYFILE_ID,q_id:qid,text:txt})})
          .then(r=>r.json()).then(()=>loadOwnerThread()).catch(()=>{b.disabled=false;});
      });
    }).catch(()=>{el.innerHTML='';});
}

// #9 — DPDP: who accessed the file (access right), revoke consent (erasure),
// and the grievance officer / notice.
function loadOwnerAccess(){
  const el=$('mfAccess');if(!el)return;
  fetch('/ownerapi/access/'+encodeURIComponent(MYFILE_ID))
    .then(r=>r.ok?r.json():Promise.reject())
    .then(res=>{
      const log=res.access_log||[];const revoked=!!res.revoked;
      const kindLbl={unlock:t('mfAcUnlock'),question:t('mfAcQuestion'),answer:t('mfAcAnswer'),transfer:t('mfAcTransfer')};
      let s='<h3 class="mf-sec" style="margin-top:0">'+esc(t('mfPrivTitle'))+'</h3>';
      s+='<p class="mf-fine">'+esc(t('mfPrivSub'))+'</p>';
      if(!log.length){s+='<p class="mf-empty">'+esc(t('mfAcEmpty'))+'</p>';}
      else{s+='<div class="mf-aclog">'+log.slice(0,8).map(e=>'<div class="mf-ac"><i data-lucide="eye"></i><span>'+esc(kindLbl[e.kind]||e.kind)+'</span><span class="mf-ac-t">'+esc((e.at||'').replace('T',' ').replace('Z',''))+'</span></div>').join('')+'</div>';}
      s+='<div class="mf-privrow">'+
        (revoked
          ?'<span class="chip crit">'+esc(t('mfRevoked'))+'</span><button class="btn ghost" id="mfReinstate">'+esc(t('mfReinstate'))+'</button>'
          :'<button class="btn ghost" id="mfRevoke"><i data-lucide="ban"></i> '+esc(t('mfRevoke'))+'</button>')+
        '<button class="btn ghost" id="mfNotice"><i data-lucide="shield"></i> '+esc(t('mfNotice'))+'</button>'+
      '</div>';
      el.innerHTML=s;icons();
      const rv=$('mfRevoke');if(rv)rv.onclick=()=>post2('/ownerapi/revoke');
      const ri=$('mfReinstate');if(ri)ri.onclick=()=>post2('/ownerapi/reinstate');
      const nb=$('mfNotice');if(nb)nb.onclick=showDpdpNotice;
    }).catch(()=>{el.innerHTML='';});
  function post2(url){fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({file_id:MYFILE_ID})}).then(r=>r.json()).then(()=>loadOwnerAccess());}
}
function showDpdpNotice(){
  fetch('/dpdp/notice').then(r=>r.json()).then(n=>{
    const o=n.grievance_officer||{};
    const body=(n.rights||[]).map(x=>'• '+x).join('\n')+'\n\n'+t('mfOfficer')+': '+o.name+' · '+o.email+' · '+o.location+'\n'+(n.note||'');
    alert((n.purpose||'')+'\n\n'+body);
  }).catch(()=>{});
}
// Owner-side trust layer: run the SAME /bankapi/assurance the bank sees, so the owner
// knows exactly what will be certified BEFORE sealing. The certificate id is content-
// derived, so the SCAI-id the owner seals matches the one the bank later reads.
function renderOwnerAssure(a,cert){
  // readiness ring — passed inspectors out of four
  const ins0=(a&&a.inspectors)||{};
  const keys=['identity','bill','financial','consistency'];
  const total=keys.filter(k=>ins0[k]).length||4;
  const passed=keys.filter(k=>ins0[k]&&ins0[k].ok).length;
  const pct=Math.round(passed/total*100);
  const ringRow=(p,tone,title,sub)=>'<div class="mf-ringrow"><div class="mf-ring'+(tone==='ind'?' ind':'')+'" style="--p:'+p+'"><b>'+p+'%</b></div>'+
    '<div class="mf-ringtxt"><b>'+esc(title)+'</b><br>'+esc(sub)+'</div></div>';
  if(cert&&cert.id){
    const cav=cert.caveats&&cert.caveats.length;
    return '<h3 class="mf-sec" style="margin-top:0">SaralcreditAI certificate of assurance</h3>'+
      ringRow(100,cav?'ind':'ok','Sealed & certified','All '+total+' trust inspectors passed — your file is hash-sealed and ready to share.')+
      '<div class="mf-cert '+(cert.grade_label&&/caveat/i.test(cert.grade_label)?'ind':'ver')+'">'+
        '<div class="mf-cert-h"><i data-lucide="shield-check"></i> '+esc(cert.grade_label||'Fully assured')+'</div>'+
        '<div class="mf-cert-meta"><b>'+esc(cert.id)+'</b><span>Issued '+esc((cert.issued_at||'').slice(0,10))+' · expires in '+(cert.expires_in_days||'—')+'d</span></div>'+
        '<div class="mf-cert-hash">'+esc(cert.content_hash||'')+'</div>'+
        '<div class="mf-cert-checks">'+(cert.checks_passed||[]).map(x=>'<span class="mf-okpill"><i data-lucide="check"></i>'+esc(x)+'</span>').join('')+'</div>'+
        ((cert.caveats&&cert.caveats.length)?'<div class="mf-cert-cav">Caveats shared with the bank: '+cert.caveats.map(esc).join('; ')+'</div>':'')+
        (cert.signature?'<div class="mf-cert-sig"><i data-lucide="badge-check"></i> '+esc(t('certSigned'))+' · '+esc(cert.signature.key_id)+'</div>':'')+
        '<div class="mf-cert-disc">'+esc((cert.disclaimer&&(cert.disclaimer[lang]||cert.disclaimer.en))||'')+'</div>'+
        '<div class="mf-cert-foot">'+esc(cert.issuer||'SaralcreditAI')+'</div>'+
      '</div>'+
      '<h3 class="mf-sec">Proof the bank receives for every claim</h3>'+
      '<div class="mf-proofs">'+(a&&a.proof_table?a.proof_table:[]).map(r=>'<div class="mf-proof"><div class="mf-pc">'+esc(r.claim)+'</div><div class="mf-ps">'+esc(r.source)+'</div><div class="mf-pv '+(r.status==='match'?'ok':'bad')+'">'+(r.status==='match'?'✓':'✕')+' '+esc(r.verified_as)+'</div></div>').join('')+'</div>';
  }
  const ready=a&&a.ready_to_seal;
  const ins=(a&&a.inspectors)||{};
  const order=['identity','bill','financial','consistency'];
  let s='<h3 class="mf-sec" style="margin-top:0">Get your certificate of assurance</h3>'+
    ringRow(pct,ready?'ok':'ind',ready?'Ready to seal':(passed+' of '+total+' checks ready'),ready?'Every trust inspector passed. Seal to get your certificate.':'Clear the items below, then you can seal.')+
    '<p class="mf-fine">We verify every claim the way a bank would — so the bank never has to re-check from scratch. Seal only when everything below is clear.</p>'+
    '<div class="mf-checks">';
  order.forEach(k=>{const v=ins[k];if(!v)return;
    const cls=v.ok?'ok':'bad',ic=v.ok?'check-circle-2':'x-circle';
    s+='<div class="mf-ck '+cls+'"><i data-lucide="'+ic+'"></i> '+esc(v.name)+' — '+v.passed+'/'+v.checked+' checks'+(v.ok?' passed':' — needs attention')+'</div>';});
  (a&&a.blockers?a.blockers:[]).forEach(c=>{s+='<div class="mf-ck bad"><i data-lucide="x-circle"></i> '+esc(c)+'</div>';});
  (a&&a.caveats?a.caveats:[]).forEach(c=>{s+='<div class="mf-ck warn"><i data-lucide="alert-triangle"></i> '+esc(c)+'</div>';});
  s+='</div>';
  if(ready){
    s+='<button class="btn mf-seal-btn" id="mfSeal"><i data-lucide="shield-check"></i> Seal &amp; get my certificate</button>'+
       '<p class="mf-fine">Sealing locks these figures with a cryptographic hash. Nothing can change after you share it.</p>';
  }else{
    s+='<div class="mf-blocked"><i data-lucide="lock"></i> Fix the items marked above before you can seal. Your advisor can help with each one.</div>';
  }
  return s;
}
function assureOwner(f,cert){
  const el=$('mfAssure');if(!el)return;
  fetch('/bankapi/assurance',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(f)})
    .then(r=>r.ok?r.json():Promise.reject())
    .then(a=>{
      el.innerHTML=renderOwnerAssure(a,cert);
      const sb=$('mfSeal');
      if(sb)sb.onclick=()=>{if(a&&a.certificate){lsSet('scai_cert',a.certificate);renderMyFile();}};
      icons();
    })
    .catch(()=>{el.innerHTML='<h3 class="mf-sec" style="margin-top:0">Certificate of assurance</h3><p class="mf-empty">Could not reach the verifier. Try again in a moment.</p>';});
}

/* ---------- start ---------- */
applyTheme(localStorage.getItem('munim_theme')||null);
setLang(lang);setState('idle');icons();loadStatus();loadBooks();loadDocs();loadReady();loadProfile();loadLinks();loadComp();initGen();setInterval(loadStatus,20000);
setRoute(location.hash.slice(1)||'chat',false);
