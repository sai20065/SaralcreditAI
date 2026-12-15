/* Camera with live sheet detection, a corner editor and de-skew. Uses DocScan (docscan.js).
   ScaiCamera.open({scan:true|false, onFile:file=>{}}) ; scan:false takes a plain photo. */
(function () {
  'use strict';
  const T = {
    en: { cam: 'Take a photo', find: 'Hold the page flat on a darker surface', found: 'Page found', shoot: 'Capture', pick: 'Choose a photo', close: 'Close',
          adjust: 'Drag the corners to the edges of the page', use: 'Use this scan', whole: 'Use whole photo', again: 'Take again', nocam: 'The camera is not available here. Choose a photo instead.', corner: 'Corner' },
    hi: { cam: 'फ़ोटो लें', find: 'पन्ना गहरे रंग की सतह पर सीधा रखें', found: 'पन्ना मिल गया', shoot: 'खींचें', pick: 'फ़ोटो चुनें', close: 'बंद करें',
          adjust: 'कोनों को पन्ने के किनारों तक खींचें', use: 'यही स्कैन लें', whole: 'पूरी फ़ोटो लें', again: 'दोबारा लें', nocam: 'यहाँ कैमरा उपलब्ध नहीं है। फ़ोटो चुनें।', corner: 'कोना' },
    kn: { cam: 'ಫೋಟೋ ತೆಗೆಯಿರಿ', find: 'ಪುಟವನ್ನು ಗಾಢ ಬಣ್ಣದ ಮೇಲ್ಮೈ ಮೇಲೆ ಸಮತಟ್ಟಾಗಿ ಇಡಿ', found: 'ಪುಟ ಸಿಕ್ಕಿತು', shoot: 'ಸೆರೆಹಿಡಿಯಿರಿ', pick: 'ಫೋಟೋ ಆರಿಸಿ', close: 'ಮುಚ್ಚಿ',
          adjust: 'ಮೂಲೆಗಳನ್ನು ಪುಟದ ಅಂಚಿಗೆ ಎಳೆಯಿರಿ', use: 'ಈ ಸ್ಕ್ಯಾನ್ ಬಳಸಿ', whole: 'ಪೂರ್ತಿ ಫೋಟೋ ಬಳಸಿ', again: 'ಮತ್ತೆ ತೆಗೆಯಿರಿ', nocam: 'ಇಲ್ಲಿ ಕ್ಯಾಮೆರಾ ಲಭ್ಯವಿಲ್ಲ. ಫೋಟೋ ಆರಿಸಿ.', corner: 'ಮೂಲೆ' },
  };
  const s = k => (T[document.documentElement.lang] || T.en)[k];
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text) e.textContent = text; return e; };
  let box, stream, timer, opts, opener;

  function canvasFrom(source, w, h, maxSide) {
    const k = Math.min(1, maxSide / Math.max(w, h)), c = el('canvas');
    c.width = Math.round(w * k); c.height = Math.round(h * k);
    c.getContext('2d', { willReadFrequently: true }).drawImage(source, 0, 0, c.width, c.height);
    return c;
  }
  // corners found on a small copy, scaled back to the canvas
  function detectOn(c) {
    const small = canvasFrom(c, c.width, c.height, 360);
    const r = DocScan.detect(small.getContext('2d').getImageData(0, 0, small.width, small.height));
    return r && r.corners.map(p => [p[0] * c.width / small.width, p[1] * c.height / small.height]);
  }
  function stopCamera() {
    clearInterval(timer);
    if (stream) stream.getTracks().forEach(t => t.stop());
    stream = null;
  }
  function close() {
    stopCamera();
    if (box) box.remove();
    box = null;
    if (opener) opener.focus();
  }
  function send(canvas) {
    canvas.toBlob(b => {
      if (!b) return;
      const file = new File([b], (opts.scan ? 'scan-' : 'photo-') + Date.now() + '.jpg', { type: 'image/jpeg' });
      const done = opts.onFile;
      close();
      done(file);
    }, 'image/jpeg', 0.9);
  }
  function button(label, cls, fn) { const b = el('button', 'btn ' + cls, label); b.type = 'button'; b.onclick = fn; return b; }

  function shell() {
    if (box) box.remove();
    box = el('div', 'cam');
    box.setAttribute('role', 'dialog'); box.setAttribute('aria-modal', 'true'); box.setAttribute('aria-label', s('cam'));
    box.onkeydown = e => { if (e.key === 'Escape') { e.stopPropagation(); close(); } };
    const hint = el('div', 'cam-hint'), stage = el('div', 'cam-stage'), bar = el('div', 'cam-bar');
    hint.setAttribute('role', 'status');
    box.append(hint, stage, bar);
    document.body.appendChild(box);
    return { hint, stage, bar };
  }

  function fromPicker() {
    const input = el('input');
    input.type = 'file'; input.accept = 'image/*'; input.setAttribute('capture', 'environment');
    input.onchange = () => {
      const f = input.files[0];
      if (!f) return;
      const url = URL.createObjectURL(f), img = new Image();
      img.onload = () => { URL.revokeObjectURL(url); taken(canvasFrom(img, img.naturalWidth, img.naturalHeight, 2000)); };
      img.onerror = () => URL.revokeObjectURL(url);
      img.src = url;
    };
    input.click();
  }

  async function live() {
    const { hint, stage, bar } = shell();
    const video = el('video'), over = el('canvas', 'cam-over');
    video.playsInline = true; video.muted = true; video.autoplay = true;
    stage.append(video, over);
    const shoot = button(s('shoot'), 'primary', () => { if (video.videoWidth) taken(canvasFrom(video, video.videoWidth, video.videoHeight, 2000)); });
    bar.append(button(s('close'), 'ghost', close), shoot, button(s('pick'), 'ghost', fromPicker));
    shoot.disabled = true; shoot.focus();
    try {
      stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: 'environment' }, width: { ideal: 1920 }, height: { ideal: 1440 } } });
    } catch (e) { hint.textContent = s('nocam'); return; }
    if (!box) { stopCamera(); return; }
    video.srcObject = stream;
    await video.play().catch(() => {});
    shoot.disabled = false; shoot.focus();
    hint.textContent = opts.scan ? s('find') : s('cam');
    if (!opts.scan) return;
    timer = setInterval(() => {
      if (!video.videoWidth) return;
      const frame = canvasFrom(video, video.videoWidth, video.videoHeight, 360), q = detectOn(frame);
      over.width = frame.width; over.height = frame.height;
      const g = over.getContext('2d');
      g.clearRect(0, 0, over.width, over.height);
      hint.textContent = q ? s('found') : s('find');
      if (!q) return;
      g.beginPath(); q.forEach((p, i) => i ? g.lineTo(p[0], p[1]) : g.moveTo(p[0], p[1])); g.closePath();
      g.strokeStyle = '#3FCFC4'; g.lineWidth = 3; g.stroke();
      g.fillStyle = 'rgba(63,207,196,.18)'; g.fill();
    }, 220);
  }

  function taken(shot) {
    stopCamera();
    if (!opts.scan) { send(shot); return; }
    const { hint, stage, bar } = shell();
    hint.textContent = s('adjust');
    const wrap = el('div', 'cam-edit'), view = el('canvas'), svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg'),
      poly = document.createElementNS('http://www.w3.org/2000/svg', 'polygon');
    view.width = shot.width; view.height = shot.height; view.getContext('2d').drawImage(shot, 0, 0);
    svg.setAttribute('viewBox', '0 0 ' + shot.width + ' ' + shot.height); svg.appendChild(poly);
    wrap.append(view, svg); stage.appendChild(wrap);
    const q = detectOn(shot) || [[0.08, 0.08], [0.92, 0.08], [0.92, 0.92], [0.08, 0.92]].map(p => [p[0] * shot.width, p[1] * shot.height]);
    const handles = q.map((_, i) => { const h = el('button', 'cam-h'); h.type = 'button'; h.setAttribute('aria-label', s('corner') + ' ' + (i + 1)); wrap.appendChild(h); return h; });
    const clamp = (v, max) => Math.min(max, Math.max(0, v));
    function paint() {
      poly.setAttribute('points', q.map(p => p.join(',')).join(' '));
      handles.forEach((h, i) => { h.style.left = (q[i][0] / shot.width * 100) + '%'; h.style.top = (q[i][1] / shot.height * 100) + '%'; });
    }
    handles.forEach((h, i) => {
      h.onpointerdown = e => { h.setPointerCapture(e.pointerId); e.preventDefault(); };
      h.onpointermove = e => {
        if (!h.hasPointerCapture(e.pointerId)) return;
        const r = view.getBoundingClientRect();
        q[i] = [clamp((e.clientX - r.left) / r.width * shot.width, shot.width - 1), clamp((e.clientY - r.top) / r.height * shot.height, shot.height - 1)];
        paint();
      };
      h.onkeydown = e => {
        const d = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
        if (!d) return;
        e.preventDefault();
        const step = shot.width / 100;
        q[i] = [clamp(q[i][0] + d[0] * step, shot.width - 1), clamp(q[i][1] + d[1] * step, shot.height - 1)];
        paint();
      };
    });
    paint();
    const use = button(s('use'), 'primary', () => {
      const out = DocScan.warp(shot.getContext('2d').getImageData(0, 0, shot.width, shot.height), q, 1600);
      if (!out) { send(shot); return; }
      const c = el('canvas'); c.width = out.width; c.height = out.height;
      c.getContext('2d').putImageData(new ImageData(out.data, out.width, out.height), 0, 0);
      send(c);
    });
    bar.append(button(s('again'), 'ghost', live), button(s('whole'), 'ghost', () => send(shot)), use);
    use.focus();
  }

  window.ScaiCamera = {
    open(o) {
      opts = o; opener = document.activeElement;
      if (navigator.mediaDevices && navigator.mediaDevices.getUserMedia && window.isSecureContext) live();
      else fromPicker();
    },
  };

  const btn = document.getElementById('camera');
  if (btn) {
    btn.setAttribute('aria-label', s('cam')); btn.title = s('cam');
    btn.onclick = () => window.ScaiCamera.open({
      scan: true,
      onFile: file => {
        // hand the scan to the same path as an attached file
        const dt = new DataTransfer(), input = document.getElementById('file');
        dt.items.add(file); input.files = dt.files;
        input.dispatchEvent(new Event('change'));
      },
    });
  }
})();
