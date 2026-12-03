// The side panel. Page text is only ever written with textContent.
const $ = id => document.getElementById(id);
let server = 'http://127.0.0.1:8088';
let ownerId = '';
let outline = null;
let turn = 0;
let timer = 0;

chrome.storage.local.get(['server', 'ownerId']).then(s => {
  server = s.server || server;
  ownerId = s.ownerId || '';
  showWho();
});

function showWho() {
  $('who').textContent = ownerId ? 'Connected to your SaralCredit app.' : 'Not connected.';
}

async function call(path, body) {
  const r = await fetch(server + path, {
    method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Munim-Id': ownerId }, body: JSON.stringify(body),
  });
  if (!r.ok) throw new Error('HTTP ' + r.status);
  return r.json();
}

$('connect').onclick = async () => {
  const tabs = await chrome.tabs.query({ url: ['http://127.0.0.1/*', 'http://localhost/*'] });
  const app = tabs.find(t => t.url.startsWith(server + '/sim'));
  if (!app) { $('status').textContent = 'Open your SaralCredit app (' + server + '/sim/) in a tab, then press Connect.'; return; }
  const [{ result }] = await chrome.scripting.executeScript({ target: { tabId: app.id }, func: () => localStorage.getItem('munim_id') });
  ownerId = result || '';
  await chrome.storage.local.set({ ownerId });
  $('status').textContent = '';
  showWho();
  if ($('on').checked) read();
};

function hide(message) {
  outline = null;
  $('result').hidden = $('askBox').hidden = true;
  $('status').textContent = message;
}

function list(id, items) {
  $(id).replaceChildren(...items.map(text => Object.assign(document.createElement('li'), { textContent: text })));
  $(id + 'Box').hidden = !items.length;
}

function row(f) {
  const el = Object.assign(document.createElement('div'), { className: 'item' });
  const text = document.createElement('div');
  text.append(Object.assign(document.createElement('span'), { textContent: f.label, className: 'mut' }),
    Object.assign(document.createElement('b'), { textContent: f.value }),
    Object.assign(document.createElement('span'), { textContent: f.source, className: 'mut' }));
  const copy = Object.assign(document.createElement('button'), { textContent: 'Copy', type: 'button', className: 'ghost' });
  copy.onclick = () => navigator.clipboard.writeText(f.value).then(() => { copy.textContent = 'Copied'; }, () => {});
  el.append(text, copy);
  return el;
}

async function read() {
  const mine = ++turn;
  if (!$('on').checked) return;
  if (!ownerId) { hide('Press Connect first.'); return; }
  const [tab] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
  // Chrome gives an address only for the sites listed in the manifest
  if (!tab || !tab.url || !/^https?:/.test(tab.url)) { hide('I only help on government, scheme and bank sites.'); return; }
  try {
    const [{ result }] = await chrome.scripting.executeScript({ target: { tabId: tab.id }, func: saralOutline });
    const got = await call('/sim/guide/read', result);
    if (mine !== turn || !$('on').checked) return;
    if (!got.allowed) { hide('I only help on government, scheme and bank sites.'); return; }
    if (outline && outline.url !== result.url) { $('answer').textContent = $('by').textContent = ''; }
    outline = result;
    $('status').textContent = 'Reading: ' + (result.title || result.url);
    $('fill').replaceChildren(...(got.fill.length ? got.fill.map(row)
      : [Object.assign(document.createElement('p'), { className: 'mut', textContent: 'No field here matches a detail you have saved.' })]));
    list('secret', got.type_yourself);
    list('other', got.other);
    $('buttons').textContent = got.buttons.join(' · ');
    $('buttonBox').hidden = !got.buttons.length;
    $('result').hidden = $('askBox').hidden = false;
  } catch (e) {
    if (mine === turn) hide('I could not read this page. Check that your SaralCredit app is running, then try again.');
  }
}

const later = () => { clearTimeout(timer); timer = setTimeout(read, 600); };

$('on').onchange = () => {
  $('again').hidden = !$('on').checked;
  if ($('on').checked) read(); else { turn++; hide('Guide is off. Nothing is being read.'); }
};
$('again').onclick = read;
chrome.tabs.onActivated.addListener(() => { if ($('on').checked) later(); });
chrome.tabs.onUpdated.addListener((id, change, tab) => { if ($('on').checked && tab.active && change.status === 'complete') later(); });

$('ask').onsubmit = async e => {
  e.preventDefault();
  const question = $('question').value.trim();
  if (!outline || !question) return;
  const button = e.target.querySelector('button');
  button.disabled = true;
  $('answer').textContent = 'Looking this up. This can take 20 seconds.';
  $('by').textContent = '';
  try {
    const got = await call('/sim/guide/explain', { ...outline, question });
    $('answer').textContent = got.error || got.answer;
    $('by').textContent = got.by ? 'Answered by ' + got.by + '. Check it against the portal\'s own instructions.' : '';
  } catch (err) {
    $('answer').textContent = 'I could not get an answer. Try again.';
  }
  button.disabled = false;
};
