/* Documents helper: asks one question at a time about the papers a bank may want, in My file and in chat.
   "I have it" opens the upload step (camera or gallery); "I do not have it" is always a fine answer.
   Loads after app.js, camera.js and account.js. Uses app.js globals: lang, H, esc, add, icons, toast, MAX_MB, loadDocs. */
(function () {
  'use strict';
  const T = {
    en: {
      docH: 'Documents your bank may ask for', docP: 'I ask one question at a time. Say "I do not have it" any time and I will skip it for good.',
      docHave: 'Yes, I have it', docNo: 'I do not have it', docLater: 'Later', docStop: 'Stop asking for a week', docList: 'Your full list', docBanks: 'banks list it',
      docMake: 'We can prepare this for you', docNote: 'Banks differ, so confirm the exact list with your bank.',
      ds_on_file: 'On file', ds_have: 'You have it', ds_not_have: 'Skipped', ds_later: 'Later', ds_open: 'Not asked yet', ds_guided: 'Bank will guide you',
      upAdd: 'Add a photo of it now? It makes your file stronger.', upCam: 'Take a photo', upGal: 'Choose from gallery or files', upSkip: 'Not now',
      upBusy: 'Reading it', upBig: 'That file is too large. Send one under', upFail: 'I could not upload that. Check your connection and try again.',
      upRetry: 'I could not read that clearly. Try again with better light, closer and flat.', upLogin: 'Set up your business to keep a list of your papers.', chatBtn: 'Documents my bank may ask for',
      chatIntro: 'Here are the papers banks usually ask for, and where you stand.'
    },
    hi: {
      docH: 'आपका बैंक कौन से काग़ज़ माँग सकता है', docP: 'मैं एक बार में एक ही सवाल पूछता हूँ। कभी भी "मेरे पास नहीं है" कहें, मैं उसे हमेशा के लिए छोड़ दूँगा।',
      docHave: 'हाँ, मेरे पास है', docNo: 'मेरे पास नहीं है', docLater: 'बाद में', docStop: 'एक हफ़्ते तक न पूछें', docList: 'आपकी पूरी सूची', docBanks: 'बैंक माँगते हैं',
      docMake: 'यह हम आपके लिए बना सकते हैं', docNote: 'बैंक अलग-अलग होते हैं, इसलिए सटीक सूची अपने बैंक से पूछ लें।',
      ds_on_file: 'फ़ाइल में है', ds_have: 'आपके पास है', ds_not_have: 'छोड़ा गया', ds_later: 'बाद में', ds_open: 'अभी पूछा नहीं', ds_guided: 'बैंक बताएगा',
      upAdd: 'क्या अभी इसकी फ़ोटो जोड़ेंगे? इससे आपकी फ़ाइल मज़बूत होती है।', upCam: 'फ़ोटो खींचें', upGal: 'गैलरी या फ़ाइल से चुनें', upSkip: 'अभी नहीं',
      upBusy: 'पढ़ रहा हूँ', upBig: 'यह फ़ाइल बहुत बड़ी है। इससे छोटी भेजें:', upFail: 'मैं इसे अपलोड नहीं कर पाया। कनेक्शन देखकर फिर कोशिश करें।',
      upRetry: 'यह साफ़ पढ़ा नहीं गया। अच्छी रोशनी में, पास से और सीधी फ़ोटो फिर लें।', upLogin: 'अपने काग़ज़ों की सूची रखने के लिए अपना कारोबार जोड़ें।', chatBtn: 'बैंक कौन से काग़ज़ माँग सकता है',
      chatIntro: 'ये वे काग़ज़ हैं जो बैंक आमतौर पर माँगते हैं, और आप कहाँ तक पहुँचे हैं।'
    },
    kn: {
      docH: 'ನಿಮ್ಮ ಬ್ಯಾಂಕ್ ಕೇಳಬಹುದಾದ ದಾಖಲೆಗಳು', docP: 'ನಾನು ಒಮ್ಮೆಗೆ ಒಂದೇ ಪ್ರಶ್ನೆ ಕೇಳುತ್ತೇನೆ. ಯಾವಾಗ ಬೇಕಾದರೂ "ನನ್ನ ಬಳಿ ಇಲ್ಲ" ಎಂದರೆ ಅದನ್ನು ಶಾಶ್ವತವಾಗಿ ಬಿಟ್ಟುಬಿಡುತ್ತೇನೆ.',
      docHave: 'ಹೌದು, ಇದೆ', docNo: 'ನನ್ನ ಬಳಿ ಇಲ್ಲ', docLater: 'ನಂತರ', docStop: 'ಒಂದು ವಾರ ಕೇಳಬೇಡಿ', docList: 'ನಿಮ್ಮ ಪೂರ್ಣ ಪಟ್ಟಿ', docBanks: 'ಬ್ಯಾಂಕ್‌ಗಳು ಕೇಳುತ್ತವೆ',
      docMake: 'ಇದನ್ನು ನಾವು ನಿಮಗಾಗಿ ತಯಾರಿಸಬಹುದು', docNote: 'ಬ್ಯಾಂಕ್‌ಗಳು ಬೇರೆ ಬೇರೆ; ನಿಖರ ಪಟ್ಟಿಯನ್ನು ನಿಮ್ಮ ಬ್ಯಾಂಕ್‌ನಲ್ಲಿ ಕೇಳಿ.',
      ds_on_file: 'ಫೈಲ್‌ನಲ್ಲಿದೆ', ds_have: 'ನಿಮ್ಮ ಬಳಿ ಇದೆ', ds_not_have: 'ಬಿಡಲಾಗಿದೆ', ds_later: 'ನಂತರ', ds_open: 'ಇನ್ನೂ ಕೇಳಿಲ್ಲ', ds_guided: 'ಬ್ಯಾಂಕ್ ತಿಳಿಸುತ್ತದೆ',
      upAdd: 'ಇದರ ಫೋಟೋವನ್ನು ಈಗ ಸೇರಿಸುತ್ತೀರಾ? ನಿಮ್ಮ ಫೈಲ್ ಬಲವಾಗುತ್ತದೆ.', upCam: 'ಫೋಟೋ ತೆಗೆಯಿರಿ', upGal: 'ಗ್ಯಾಲರಿ ಅಥವಾ ಫೈಲ್‌ಗಳಿಂದ ಆರಿಸಿ', upSkip: 'ಈಗ ಬೇಡ',
      upBusy: 'ಓದುತ್ತಿದ್ದೇನೆ', upBig: 'ಈ ಫೈಲ್ ತುಂಬಾ ದೊಡ್ಡದು. ಇದಕ್ಕಿಂತ ಚಿಕ್ಕದನ್ನು ಕಳುಹಿಸಿ:', upFail: 'ಅಪ್‌ಲೋಡ್ ಆಗಲಿಲ್ಲ. ಸಂಪರ್ಕ ನೋಡಿ ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ.',
      upRetry: 'ಸ್ಪಷ್ಟವಾಗಿ ಓದಲಾಗಲಿಲ್ಲ. ಒಳ್ಳೆಯ ಬೆಳಕಿನಲ್ಲಿ, ಹತ್ತಿರದಿಂದ, ಸಮತಟ್ಟಾಗಿ ಮತ್ತೆ ಫೋಟೋ ತೆಗೆಯಿರಿ.', upLogin: 'ನಿಮ್ಮ ದಾಖಲೆ ಪಟ್ಟಿ ಇಡಲು ನಿಮ್ಮ ವ್ಯಾಪಾರ ಹೊಂದಿಸಿ.', chatBtn: 'ಬ್ಯಾಂಕ್ ಕೇಳಬಹುದಾದ ದಾಖಲೆಗಳು',
      chatIntro: 'ಬ್ಯಾಂಕ್‌ಗಳು ಸಾಮಾನ್ಯವಾಗಿ ಕೇಳುವ ದಾಖಲೆಗಳು ಇವು, ಮತ್ತು ನೀವು ಎಲ್ಲಿದ್ದೀರಿ.'
    }
  };
  const L = () => (typeof lang === 'string' && T[lang]) ? lang : 'en';
  const s = k => (T[L()] || T.en)[k] || T.en[k] || k;
  const ICON = { on_file: '✓', have: '✓', not_have: '–', later: '…', open: '○', guided: 'i' };
  let carry = '';                       // a line to show once after the page refreshes itself

  async function getJson(path, body) {
    const opt = body === undefined ? { headers: (typeof H === 'object' ? H : {}) } :
      { method: 'POST', headers: Object.assign({ 'Content-Type': 'application/json' }, typeof H === 'object' ? H : {}), body: JSON.stringify(body) };
    const r = await fetch(path, opt);
    const d = await r.json().catch(() => ({}));
    if (!r.ok) { const e = new Error(typeof d.detail === 'string' ? d.detail : 'HTTP ' + r.status); e.status = r.status; throw e; }
    return d;
  }

  function listHtml(ov) {
    const rows = ov.items.map(i => '<li class="ds-' + i.state + '"><span aria-hidden="true">' + (ICON[i.state] || '○') + '</span> <span><b>' + esc(i.label) + '</b> ' +
      '<span class="mf-mu">' + esc(s('ds_' + i.state)) + (i.banks_listing ? ' · ' + i.banks_listing + ' ' + esc(s('docBanks')) : '') + '</span>' +
      (i.tip ? '<div class="mf-mu">' + esc(i.tip) + '</div>' : '') + (i.we_can_make ? '<div class="mf-mu">' + esc(s('docMake')) + '</div>' : '') + '</span></li>').join('');
    return '<details class="ac-mem"><summary>' + esc(s('docList')) + ' (' + ov.items.length + ')</summary><ul class="ac-list ac-docs">' + rows + '</ul><p class="mf-fine">' + esc(s('docNote')) + '</p></details>';
  }

  function paint(st) {
    const ov = st.ov, q = ov.question;
    let h = st.chat ? '' : '<p class="mf-fine">' + esc(s('docP')) + '</p>';
    if (st.reply) h += '<p class="ac-say" role="status">' + esc(st.reply) + '</p>';
    if (st.up) {                                              // "I have it": offer to add the paper now
      const u = st.up;
      h += '<div class="ac-ask ac-up"><p class="ac-ask-t">' + esc(u.label) + '</p>' +
        (u.busy ? '<p class="live"><span class="dots"><i></i><i></i><i></i></span> ' + esc(s('upBusy')) + '</p>' :
          '<p class="mf-fine">' + esc(s('upAdd')) + '</p>' + (u.err ? '<p class="err" role="alert">' + esc(u.err) + '</p>' : '') +
          '<div class="ac-ask-b"><button class="btn primary sm" type="button" data-up="cam"><i data-lucide="camera"></i> ' + esc(s('upCam')) + '</button>' +
          '<button class="btn ghost sm" type="button" data-up="gal"><i data-lucide="image"></i> ' + esc(s('upGal')) + '</button>' +
          '<button class="btn ghost sm" type="button" data-up="skip">' + esc(s('upSkip')) + '</button></div>') +
        '<input type="file" accept="image/*,application/pdf" hidden></div>';
    } else if (q) {
      h += '<div class="ac-ask"><p class="ac-ask-t">' + esc(q.text) + '</p><div class="ac-ask-b">';
      if (q.kind === 'entity') h += q.options.map(o => '<button class="btn ghost sm" type="button" data-doc="__entity__" data-act="' + esc(o.id) + '">' + esc(o.label) + '</button>').join('');
      else h += '<button class="btn primary sm" type="button" data-doc="' + esc(q.id) + '" data-act="have">' + esc(s('docHave')) + '</button>' +
        '<button class="btn ghost sm" type="button" data-doc="' + esc(q.id) + '" data-act="not_have">' + esc(s('docNo')) + '</button>' +
        '<button class="btn ghost sm" type="button" data-doc="' + esc(q.id) + '" data-act="later">' + esc(s('docLater')) + '</button>';
      h += '</div><button class="ac-stop" type="button" data-doc="__pause__" data-act="stop">' + esc(s('docStop')) + '</button></div>';
    } else if (ov.quiet) h += '<p class="mf-fine">' + esc(ov.quiet.text) + '</p>';
    st.host.innerHTML = h + listHtml(ov);
    if (typeof icons === 'function') icons();
    if (st.chat) { const f = document.getElementById('feed'); if (f) f.scrollTop = f.scrollHeight; }
  }

  function changed() { dispatchEvent(new CustomEvent('scai-docs-changed')); if (typeof loadDocs === 'function') loadDocs(); }

  async function upload(st, file) {
    const u = st.up; if (!u) return;
    const max = (typeof MAX_MB === 'number' ? MAX_MB : 10);
    if (file.size > max * 1048576) { u.err = s('upBig') + ' ' + max + ' MB.'; return paint(st); }
    u.busy = true; u.err = ''; paint(st);
    const fd = new FormData(); fd.append('file', file, file.name || 'document.jpg');
    try {
      const r = await fetch('/sim/image', { method: 'POST', body: fd, headers: (typeof H === 'object' ? H : {}) });
      const d = await r.json().catch(() => ({}));
      if (!r.ok) { u.busy = false; u.err = (typeof d.detail === 'string' && d.detail) || s('upFail'); return paint(st); }
      if (/couldn.t read/i.test(d.reply || '')) { u.busy = false; u.err = s('upRetry'); return paint(st); }
      st.reply = d.reply || ''; st.up = null;
      st.ov = await getJson('/owner/documents?lang=' + L());     // it now counts as on file, so the next question is fresh
      paint(st); changed();
    } catch (e) { u.busy = false; u.err = s('upFail'); paint(st); }
  }

  function wire(st) {
    st.host.addEventListener('click', async ev => {
      const b = ev.target.closest('button'); if (!b || !st.host.contains(b)) return;
      if (b.dataset.up) {
        if (b.dataset.up === 'skip') { st.up = null; return paint(st); }
        if (b.dataset.up === 'gal') { const inp = st.host.querySelector('input[type=file]'); if (inp) inp.click(); return; }
        if (window.ScaiCamera) return window.ScaiCamera.open({ scan: true, onFile: f => upload(st, f) });
        const inp = st.host.querySelector('input[type=file]'); if (inp) { inp.setAttribute('capture', 'environment'); inp.click(); }
        return;
      }
      if (!b.dataset.doc) return;
      st.host.querySelectorAll('button').forEach(x => { x.disabled = true; });
      try {
        const r = await getJson('/owner/documents/answer', { doc_id: b.dataset.doc, action: b.dataset.act, lang: L() });
        st.ov = r.overview; st.reply = r.reply || '';
        const asked = st.ov && b.dataset.act === 'have' && b.dataset.doc !== '__entity__' && b.dataset.doc !== '__pause__';
        if (asked) { const it = st.ov.items.find(i => i.id === b.dataset.doc); if (it && it.state === 'have') st.up = { id: b.dataset.doc, label: it.label }; }
        paint(st); changed();
      } catch (e) { if (typeof toast === 'function') toast(e.message || 'Something went wrong', 'err'); st.host.querySelectorAll('button').forEach(x => { x.disabled = false; }); }
    });
    st.host.addEventListener('change', ev => {
      const inp = ev.target; if (inp.type !== 'file' || !inp.files || !inp.files[0]) return;
      const f = inp.files[0]; inp.value = ''; upload(st, f);
    });
  }

  async function mount(host, opts) {
    opts = opts || {};
    const st = { host, chat: !!opts.chat, reply: carry, up: null, ov: null };
    carry = '';
    try { st.ov = await getJson('/owner/documents?lang=' + L()); }
    catch (e) { host.innerHTML = e.status === 401 ? '<p class="mf-fine">' + esc(s('upLogin')) + '</p>' : ''; return null; }
    wire(st); paint(st);
    return st;
  }

  /* ---------- in chat ---------- */
  async function chatPrompt() {
    const live = document.querySelector('#feed .ac-docs-host');
    if (live) { live.scrollIntoView({ block: 'center' }); return true; }
    try { await getJson('/owner/documents?lang=' + L()); } catch (e) { return false; }       // guests: leave chat to answer as normal
    if (typeof setRoute === 'function') setRoute('chat');
    const bubble = add('them', '<p>' + esc(s('chatIntro')) + '</p><div class="ac-docs-host"></div>');
    await mount(bubble.querySelector('.ac-docs-host'), { chat: true });
    return true;
  }
  // questions like "which documents do I need" get this personal answer instead of a generic one
  const INTENT = /(which|what)\b[^?]*\b(document|paper)s?\b[^?]*\b(need|require|ask|want)|documents? (needed|required)|document checklist|papers? (needed|required)|दस्तावेज़?\s*(चाहिए|ज़रूरी|कौन)|कौन से (दस्तावेज़|काग़ज़)|ದಾಖಲೆಗಳು\s*ಬೇಕು|ಯಾವ ದಾಖಲೆ/i;
  if (typeof window.sendText === 'function') {
    const orig = window.sendText;
    window.sendText = function (x) {
      const box = document.getElementById('msg');
      const text = String(x || (box ? box.value : '')).trim();
      if (!INTENT.test(text) || !document.body.classList.contains('scai-owner')) return orig.apply(this, arguments);   // guests get the normal chat answer
      if (box && !x) { box.value = ''; box.dispatchEvent(new Event('input')); }
      add('me', esc(text));
      return chatPrompt();
    };
  }
  // a plain button on the chat start screen, for owners who are logged in
  function addWelcomeButton() {
    const alt = document.querySelector('.welcome2 .alt');
    if (!alt || alt.querySelector('#tkDocs') || !document.body.classList.contains('scai-owner')) return;
    const b = document.createElement('button'); b.type = 'button'; b.className = 'ghost sm'; b.id = 'tkDocs';
    b.innerHTML = '<i data-lucide="files"></i>' + esc(s('chatBtn')); b.onclick = chatPrompt; alt.appendChild(b); if (typeof icons === 'function') icons();
  }
  if (typeof window.renderWelcome === 'function') {
    const rw = window.renderWelcome;
    window.renderWelcome = function () { const r = rw.apply(this, arguments); addWelcomeButton(); return r; };
  }
  addEventListener('scai-owner-ready', addWelcomeButton);

  window.ScaiDocs = { mount, chatPrompt, t: s };
})();
