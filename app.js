'use strict';
const $ = (s) => document.querySelector(s);
const store = {
  get(k) { try { return localStorage.getItem(k); } catch { return null; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch {} },
};
let token = store.get('token') || '';
const tz = Intl.DateTimeFormat().resolvedOptions().timeZone;

// Build DOM with textContent only, so server or AI text can never run as code.
function el(tag, attrs = {}, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k.startsWith('on')) n.addEventListener(k.slice(2), v);
    else if (v !== null && v !== undefined) n.setAttribute(k, v);
  }
  n.append(...kids.filter((x) => x !== null && x !== undefined).map((x) => (x instanceof Node ? x : String(x))));
  return n;
}

async function api(path, body) {
  const res = await fetch(path, {
    method: body ? 'POST' : 'GET',
    headers: { Authorization: 'Bearer ' + token, ...(body ? { 'Content-Type': 'application/json' } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (res.status === 401 && path !== '/api/login') { showLogin(); throw new Error('Please log in.'); }
  if (res.headers.get('content-type')?.startsWith('audio')) return res.blob();
  const data = await res.json().catch(() => ({ error: 'Server is waking up. Try again.' }));
  if (!res.ok || data.error) throw new Error(data.error || 'Request failed');
  return data;
}

let toastTimer;
function toast(msg) {
  $('#toast').textContent = msg; $('#toast').hidden = false;
  clearTimeout(toastTimer); toastTimer = setTimeout(() => ($('#toast').hidden = true), 6000);
}
const guard = (fn) => async (...a) => { try { await fn(...a); } catch (e) { toast(e.message); } };

// ---------- login ----------
function showLogin() { token = ''; store.set('token', ''); $('#app').hidden = true; $('#login').hidden = false; }
let testFeed = false, marketReady = false;
async function start() {
  const s = await api('/api/status');
  testFeed = s.test_feed; marketReady = s.market;
  $('#login').hidden = true; $('#app').hidden = false;
  const items = [['AI', s.ai], ['Voice', s.voice], ['Data', s.market]];
  $('#chips').replaceChildren(...items.map(([n, ok]) => el('span', { class: 'chip ' + (ok ? 'ok' : 'off') }, n + (ok ? ' ●' : ' ○'))));
  const line = (name, ok, detail) => el('p', {}, el('span', { class: 'badge ' + (ok ? 'ok' : 'off') }, ok ? 'Key set' : 'Not set'), ` ${name}`, detail ? el('small', {}, ' ' + detail) : null);
  $('#system').replaceChildren(
    line(s.ai_provider === 'claude' ? 'Claude AI' : s.ai_provider === 'gemini' ? 'Gemini AI' : 'AI brain', s.ai, s.ai_model),
    line('ElevenLabs API key', s.voice_key, s.voice_model),
    line('ElevenLabs voice ID', Boolean(s.voice_id), s.voice_id),
    line('Market data', s.market, testFeed ? 'TEST FEED, not real prices' : 'Twelve Data'),
    el('p', {}, 'Database: ' + s.database), el('p', {}, 'Live trading: not built'));
  const feed = $('#feed');
  feed.className = 'feed ' + (testFeed ? 'warn' : marketReady ? 'ok' : 'off');
  feed.textContent = testFeed ? 'TEST FEED: prices on screen are simulated, not real market data.'
    : marketReady ? 'Real market data from Twelve Data. Each reading shows its time and freshness.'
    : 'Market data unavailable: add TWELVEDATA_API_KEY in Render. No prices are simulated.';
  serverVoiceId = s.voice_id; showVoiceId();
  renderDesk(); loadReminders(); drawFrame();
}
$('#loginForm').onsubmit = async (e) => {
  e.preventDefault(); $('#loginError').textContent = '';
  try {
    token = (await api('/api/login', { password: $('#password').value })).token;
    store.set('token', token); $('#password').value = ''; await start();
  } catch (err) { $('#loginError').textContent = err.message; }
};
$('#logout').onclick = showLogin;

// ---------- tabs ----------
function openTab(name) {
  document.querySelectorAll('nav button').forEach((x) => {
    x.classList.toggle('on', x.dataset.tab === name);
    x.setAttribute('aria-current', x.dataset.tab === name ? 'page' : 'false');
  });
  document.querySelectorAll('.page').forEach((p) => (p.hidden = p.id !== name));
  window.scrollTo(0, 0);
  if (name === 'trading') { drawChart(); loadPortfolio(); }
  if (name === 'intel') loadAlerts();
  if (name === 'income') loadAffiliate();
  if (name === 'assist') loadReminders();
  if (name === 'home') drawFrame();
}
document.querySelectorAll('nav button').forEach((b) => (b.onclick = () => openTab(b.dataset.tab)));
document.querySelectorAll('.seg button').forEach((b) => (b.onclick = () => {
  document.querySelectorAll('.seg button').forEach((x) => x.classList.toggle('on', x === b));
  document.querySelectorAll('.view').forEach((v) => (v.hidden = v.id !== b.dataset.view));
  if (b.dataset.view === 'desk') drawChart(); else loadPortfolio();
}));

// ---------- voice output ----------
const player = new Audio();
let unlocked = false;
const SILENT = 'data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAIA+AAACABAAZGF0YQAAAAA=';
function unlockAudio() { // Android only allows sound after a tap
  if (unlocked) return;
  player.src = SILENT;
  player.play().then(() => { unlocked = true; }).catch(() => {});
}
let mode = '';
function setState(s) {
  mode = s;
  $('#orb').className = s;
  $('#mic').classList.toggle('live', s === 'listening');
  $('#state').textContent = { listening: 'Listening…', thinking: 'Thinking…', speaking: 'Speaking…' }[s] || 'Ready';
  if (!animating()) drawFrame();
}

// ---------- holographic core and sound waves (decorative animation) ----------
const reduced = window.matchMedia('(prefers-reduced-motion: reduce)');
const animating = () => $('#motion').checked && !reduced.matches;
const DOTS = Array.from({ length: 260 }, (_, i) => {
  const y = 1 - (2 * (i + 0.5)) / 260, r = Math.sqrt(1 - y * y), a = i * 2.39996;
  return [Math.cos(a) * r, y, Math.sin(a) * r];
});
function surface(id) {
  const c = $(id), w = c.clientWidth, h = c.clientHeight, dpr = Math.min(window.devicePixelRatio || 1, 2);
  if (!w) return null;
  if (c.width !== Math.round(w * dpr) || c.height !== Math.round(h * dpr)) { c.width = Math.round(w * dpr); c.height = Math.round(h * dpr); }
  const g = c.getContext('2d'); g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, w, h);
  return { g, w, h };
}
let clock = 0;
function drawFrame() {
  const core = surface('#core'), wave = surface('#wave');
  if (!core || !wave) return;
  const t = clock, energy = { listening: 1, speaking: 0.9, thinking: 0.5 }[mode] || 0.12;
  let { g, w } = core;
  const c = w / 2, R = w * 0.27 * (1 + Math.sin(t * (mode ? 6 : 1.4)) * 0.03 * (1 + energy));
  const glow = g.createRadialGradient(c, c, 0, c, c, w / 2);
  glow.addColorStop(0, 'rgba(42,168,255,.38)'); glow.addColorStop(1, 'rgba(42,168,255,0)');
  g.fillStyle = glow; g.fillRect(0, 0, w, w);
  const spin = t * (mode === 'thinking' ? 1.6 : 0.3), cs = Math.cos(spin), sn = Math.sin(spin);
  DOTS.forEach(([x, y, z]) => {
    const px = x * cs - z * sn, pz = x * sn + z * cs, depth = (pz + 1.6) / 2.6;
    g.fillStyle = `rgba(150,220,255,${0.12 + depth * 0.7})`;
    g.beginPath(); g.arc(c + px * R, c + y * R, 0.6 + depth * 1.3, 0, 7); g.fill();
  });
  [[1.3, 3, 1, 0.5], [1.52, 2, -0.7, 1.5], [1.72, 5, 0.35, 0.35]].forEach(([k, parts, speed, width], i) => {
    g.strokeStyle = i === 1 ? 'rgba(205,238,255,.75)' : 'rgba(42,168,255,.8)'; g.lineWidth = width * 2;
    for (let n = 0; n < parts; n++) {
      const a = t * speed + (n * Math.PI * 2) / parts;
      g.beginPath(); g.arc(c, c, R * k, a, a + (Math.PI * 1.35) / parts); g.stroke();
    }
  });
  g.strokeStyle = 'rgba(42,168,255,.5)'; g.lineWidth = 1;
  for (let n = 0; n < 72; n++) {
    const a = (n * Math.PI) / 36, inner = R * (n % 6 ? 1.79 : 1.74);
    g.beginPath(); g.moveTo(c + Math.cos(a) * inner, c + Math.sin(a) * inner); g.lineTo(c + Math.cos(a) * R * 1.83, c + Math.sin(a) * R * 1.83); g.stroke();
  }
  ({ g, w } = wave);
  const mid = wave.h / 2;
  [[1, 1, 0.95], [1.7, 0.65, 0.5], [2.6, 0.4, 0.3]].forEach(([freq, amp, alpha], i) => {
    g.strokeStyle = `rgba(42,168,255,${alpha})`; g.lineWidth = i ? 1 : 2; g.beginPath();
    for (let x = 0; x <= w; x += 4) {
      const p = x / w, envelope = Math.sin(Math.PI * p) ** 2;
      const y = mid + Math.sin(p * 18 * freq - t * (4 + i * 2)) * Math.sin(p * 7 + t * 2) * envelope * amp * energy * (mid - 4);
      x ? g.lineTo(x, y) : g.moveTo(x, y);
    }
    g.stroke();
  });
}
let previous = 0;
function loop(now) {
  if (now - previous > 32) { // about 30 frames a second, to spare the battery
    previous = now;
    if (animating() && !document.hidden && !$('#app').hidden && !$('#home').hidden) { clock = now / 1000; drawFrame(); }
  }
  requestAnimationFrame(loop);
}
requestAnimationFrame(loop);
window.addEventListener('resize', () => { drawFrame(); drawChart(); });
const TEST_PHRASE = 'Hello sir. I am JARVIS, your personal AI assistant. My voice system is now connected. I am ready to assist you with trading, market intelligence and business management.';
let speakTurn = 0, audioUrl = null;
function stopSpeaking() {
  speakTurn++; // anything still on its way from the server is now ignored
  player.pause(); window.speechSynthesis?.cancel(); $('#playNow').hidden = true; setState('');
}
function voiceMessage(text, kind) {
  $('#voiceMsg').textContent = text; $('#voiceMsg').className = 'small ' + (kind || '');
}
async function playAudio() {
  $('#playNow').hidden = true;
  player.onended = () => setState('');
  player.onerror = () => { setState(''); toast('This phone could not play the audio.'); };
  try { setState('speaking'); await player.play(); return true; } catch (e) {
    setState('');
    if (e.name === 'NotAllowedError') $('#playNow').hidden = false; // browser wants a tap first
    else if (e.name !== 'AbortError') toast('This phone could not play the audio.');
    return false;
  }
}
$('#playNow').onclick = playAudio;
function phoneVoice(text, speed) {
  if (!window.speechSynthesis) return setState('');
  const u = new SpeechSynthesisUtterance(text.slice(0, 700));
  u.rate = speed; u.onend = u.onerror = () => setState('');
  setState('speaking'); speechSynthesis.cancel(); speechSynthesis.speak(u);
}
// isTest: always plays, and never falls back, so success proves ElevenLabs really worked.
async function speak(text, isTest = false) {
  if (!isTest && !$('#speakOn').checked) return;
  stopSpeaking();
  const turn = speakTurn, speed = Number($('#speed').value);
  let blob;
  try {
    blob = await api('/api/tts', { text, speed, voice_id: $('#voiceId').value.trim() });
    if (!(blob instanceof Blob)) throw new Error('No audio was returned.');
  } catch (e) {
    if (turn !== speakTurn) return;
    const reason = e instanceof TypeError ? 'Cannot reach the JARVIS server. Check your internet.' : e.message;
    voiceMessage(reason, 'bad');
    const backup = !isTest && $('#backupVoice').checked;
    toast(reason + (backup ? ' Using the phone voice.' : ''));
    if (backup) phoneVoice(text, speed);
    return;
  }
  if (turn !== speakTurn) return;
  if (audioUrl) URL.revokeObjectURL(audioUrl);
  audioUrl = URL.createObjectURL(blob);
  player.src = audioUrl;
  voiceMessage('ElevenLabs returned audio in your selected voice.', 'good');
  await playAudio();
}
$('#orb').onclick = stopSpeaking;
$('#speed').value = store.get('speed') || 1;
$('#speakOn').checked = store.get('speakOn') !== 'no';
$('#speedOut').textContent = $('#speed').value + '×';
$('#speed').oninput = () => { store.set('speed', $('#speed').value); $('#speedOut').textContent = $('#speed').value + '×'; };
$('#speakOn').onchange = () => store.set('speakOn', $('#speakOn').checked ? 'yes' : 'no');
$('#testVoice').onclick = (e) => {
  unlockAudio();
  voiceMessage('Contacting ElevenLabs…');
  working(e.target, () => speak(TEST_PHRASE, true));
};
let serverVoiceId = '';
function showVoiceId() {
  const own = $('#voiceId').value.trim();
  $('#voiceActive').textContent = own ? `Using the voice ID typed here: ${own}`
    : serverVoiceId ? `Using the voice ID from Render: ${serverVoiceId}` : 'No voice ID yet.';
}
$('#voiceId').value = store.get('voiceId') || '';
$('#voiceId').oninput = () => { store.set('voiceId', $('#voiceId').value.trim()); voiceMessage(''); showVoiceId(); };
$('#backupVoice').checked = store.get('backupVoice') === 'yes';
$('#backupVoice').onchange = () => store.set('backupVoice', $('#backupVoice').checked ? 'yes' : 'no');
$('#speakOn').addEventListener('change', () => { if (!$('#speakOn').checked) stopSpeaking(); });
$('#lang').value = store.get('lang') || 'en-US';
$('#lang').onchange = () => store.set('lang', $('#lang').value);
$('#currency').value = store.get('currency') || 'KSh';
$('#currency').onchange = () => store.set('currency', $('#currency').value);
$('#motion').checked = store.get('motion') !== 'no';
const applyMotion = () => document.body.classList.toggle('still', !$('#motion').checked);
$('#motion').onchange = () => { store.set('motion', $('#motion').checked ? 'yes' : 'no'); applyMotion(); };
applyMotion();

// ---------- chat ----------
let busy = false;
function bubble(who, text) {
  const n = el('div', { class: 'msg ' + who }, text);
  $('#chat').append(n); n.scrollIntoView({ block: 'nearest' }); return n;
}
async function send(text) {
  text = text.trim(); if (!text || busy) return;
  busy = true; unlockAudio(); stopSpeaking(); bubble('me', text); setState('thinking');
  try {
    const r = await api('/api/chat', { text: text.replace(/^(hey |ok )?jarvis[,.!]?\s*/i, '') || text, tz });
    bubble('ai', r.reply);
    r.signals.forEach((s) => $('#chat').append(signalCard(s)));
    setState(''); await speak(r.reply);
  } catch (e) { bubble('ai', '⚠ ' + e.message); setState(''); }
  busy = false;
}
$('#cmd').onsubmit = (e) => { e.preventDefault(); const t = $('#text').value; $('#text').value = ''; send(t); };
document.querySelectorAll('[data-say]').forEach((b) => (b.onclick = () => send(b.dataset.say)));

// ---------- voice input ----------
const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
let rec = null;
$('#mic').onclick = () => {
  unlockAudio(); stopSpeaking();
  if (!Recognition) return toast('Voice input is not supported here. Open in Chrome on Android.');
  if (rec) return rec.stop();
  rec = new Recognition();
  rec.lang = $('#lang').value; rec.interimResults = false;
  rec.onresult = (e) => send(e.results[0][0].transcript);
  rec.onerror = (e) => toast(e.error === 'not-allowed' ? 'Allow microphone access for this site.' : 'Did not catch that (' + e.error + ').');
  rec.onend = () => { rec = null; if (mode === 'listening') setState(''); };
  setState('listening'); rec.start();
};

// ---------- signals and chart ----------
const latest = new Map();
function note(text) {
  const box = $('#feedlog');
  box.querySelector('.muted')?.remove();
  box.prepend(el('div', {}, `${new Date().toLocaleTimeString()}  ${text}`));
  while (box.children.length > 30) box.lastChild.remove();
}
function badgeFor(s) {
  if (s.action === 'UNAVAILABLE') return el('span', { class: 'badge off' }, 'Unavailable');
  const fresh = s.data_status === 'CURRENT';
  if (testFeed) return el('span', { class: 'badge warn' }, 'Test feed');
  // A reading goes out of date even if it was current when fetched.
  if (s.at && Date.now() - s.at > 600000) return el('span', { class: 'badge warn' }, 'Real, old reading');
  return el('span', { class: 'badge ' + (fresh ? 'ok' : 'warn') }, fresh ? 'Real, current' : 'Real, stale or closed');
}
const TILES = [['Gold', 'XAU/USD'], ['Forex: EUR/USD', 'EUR/USD'], ['Index: S&P 500 ETF', 'SPY'], ['Crypto: Bitcoin', 'BTC/USD']];
function renderDesk() {
  $('#tiles').replaceChildren(...TILES.map(([name, symbol]) => {
    const s = latest.get(symbol);
    return el('button', { class: 'tile', onclick: () => { $('#symbol').value = symbol; $('#analyze').click(); } },
      el('small', {}, name),
      el('strong', {}, s && s.price !== undefined ? s.price : '—'),
      s ? el('span', { class: s.action }, s.action === 'UNAVAILABLE' ? 'No data' : `${s.action} (${s.timeframe})`) : el('span', { class: 'muted' }, 'Tap to load'),
      s ? badgeFor(s) : null,
      s?.checked ? el('small', {}, 'Checked ' + s.checked) : null);
  }));
  const all = [...latest.values()];
  ['BUY', 'SELL', 'WAIT'].forEach((action) => {
    const found = all.filter((s) => s.action === action);
    $('#lane' + action).replaceChildren(...(found.length
      ? found.map((s) => el('div', {}, `${s.instrument} ${s.timeframe}${testFeed ? ' (test)' : s.data_status === 'CURRENT' ? '' : ' (stale)'}`))
      : [el('div', { class: 'muted' }, 'None yet')]));
  });
  const readings = all.filter((s) => s.indicators).map((s) => ({ s, vol: (100 * s.indicators.atr14) / s.price }));
  const top = Math.max(...readings.map((r) => r.vol), 0);
  $('#radar').replaceChildren(...(readings.length ? readings.map(({ s, vol }) => el('div', { class: 'radar' },
    el('b', {}, `${s.instrument} (${s.timeframe})`), badgeFor(s),
    el('span', {}, `Trend: ${s.direction}`), el('span', {}, `ATR ${vol.toFixed(2)}%`),
    el('progress', { max: top, value: vol, 'aria-label': 'Volatility relative to others shown' })))
    : [el('p', { class: 'muted' }, 'No readings yet. Scan to measure trend and volatility.')]));
}
function remember(s) {
  const entry = { ...s, at: Date.now(), checked: new Date().toLocaleTimeString() };
  latest.set(s.instrument, entry);
  if (s.action === 'BUY' || s.action === 'SELL') note(`${testFeed ? '[TEST] ' : ''}${s.action} setup: ${s.instrument} ${s.timeframe}`);
  renderDesk();
}

function signalCard(s) {
  remember(s);
  if (s.action === 'UNAVAILABLE') return el('div', { class: 'panel sig' }, el('h4', {}, s.instrument + ': ', el('span', { class: 'WAIT' }, 'Unavailable')), s.error);
  const rows = [
    ['Price', s.price], ['Data', `${s.data_timestamp} · ${s.data_status}`], ['Direction', s.direction],
    ['Entry', s.entry], ['Stop-loss', s.stop_loss ?? '—'], ['Take-profit', s.take_profit ?? '—'],
    ['Risk : reward', s.risk_reward ? '1 : ' + s.risk_reward : '—'], ['Confidence', s.confidence],
  ];
  if (s.position_size) rows.push(['Size', `${s.position_size.standard_lots !== undefined ? s.position_size.standard_lots + ' lots / ' : ''}${s.position_size.units} units, risking $${s.position_size.risk_usd}`]);
  const card = el('div', { class: 'panel sig' },
    el('h4', {}, `${s.instrument} ${s.timeframe}: `, el('span', { class: s.action }, s.action)),
    badgeFor(s), ' ',
    s.note ? el('small', {}, s.note) : null,
    el('dl', {}, ...rows.flatMap(([k, v]) => [el('dt', {}, k), el('dd', {}, v)])),
    el('b', {}, 'Reasoning'), el('ul', {}, ...s.reasoning.map((r) => el('li', {}, r))),
    el('b', {}, 'Invalidated if'), el('ul', {}, ...s.invalidation.map((r) => el('li', {}, r))),
    s.position_size?.note ? el('small', {}, s.position_size.note) : null);
  if (s.signal_id) {
    card.append(el('button', { class: 'wide', onclick: guard(async (e) => {
      if (!confirm(`Open a PAPER ${s.action} on ${s.instrument}? No real money is used.`)) return;
      const btn = e.target; btn.disabled = true;
      try {
        const r = await api('/api/trade/open', { signal_id: s.signal_id, confirmed: true });
        toast(`Paper trade opened at ${r.entry}.`);
      } catch (err) { btn.disabled = false; throw err; }
    }) }, 'Paper trade this'));
  }
  return card;
}

let lastCandles = null, lastSignal = null;
function drawChart() {
  const c = $('#chart'), w = c.clientWidth, h = 260, dpr = window.devicePixelRatio || 1;
  if (!w) return;
  c.width = w * dpr; c.height = h * dpr; c.style.height = h + 'px';
  $('#chartNote').textContent = (testFeed ? 'TEST FEED, simulated prices. ' : lastSignal ? `${lastSignal.instrument} ${lastSignal.timeframe}, ${lastSignal.data_status}. ` : '') + 'Blue line: EMA20. Amber line: EMA50.';
  const g = c.getContext('2d'); g.scale(dpr, dpr); g.font = '11px system-ui';
  if (!lastCandles) { g.fillStyle = '#7f9bb5'; g.fillText('Tap Analyze to load market data.', 10, 20); return; }
  const d = lastCandles, s = lastSignal;
  const extra = s.action === 'WAIT' ? [] : [s.entry, s.stop_loss, s.take_profit];
  const hi = Math.max(...d.map((x) => x.h), ...extra), lo = Math.min(...d.map((x) => x.l), ...extra);
  const y = (p) => 10 + ((hi - p) / (hi - lo || 1)) * (h - 20), step = (w - 62) / d.length;
  d.forEach((x, i) => {
    const px = i * step + step / 2;
    g.strokeStyle = g.fillStyle = x.c >= x.o ? '#3ddc97' : '#ff6b81';
    g.beginPath(); g.moveTo(px, y(x.h)); g.lineTo(px, y(x.l)); g.stroke();
    g.fillRect(px - step * 0.35, y(Math.max(x.o, x.c)), step * 0.7, Math.max(1, Math.abs(y(x.o) - y(x.c))));
  });
  [[20, '#2aa8ff'], [50, '#ffc857']].forEach(([n, color]) => {
    let ema = d[0].c; g.strokeStyle = color; g.beginPath();
    d.forEach((x, i) => { ema += (x.c - ema) * (2 / (n + 1)); const px = i * step + step / 2; i ? g.lineTo(px, y(ema)) : g.moveTo(px, y(ema)); });
    g.stroke();
  });
  const line = (p, color, label) => {
    g.strokeStyle = g.fillStyle = color; g.setLineDash([4, 4]);
    g.beginPath(); g.moveTo(0, y(p)); g.lineTo(w - 60, y(p)); g.stroke(); g.setLineDash([]);
    g.fillText(label, w - 58, y(p) + 4);
  };
  if (s.action !== 'WAIT') { line(s.entry, '#e6f4ff', 'Entry'); line(s.stop_loss, '#ff6b81', 'SL'); line(s.take_profit, '#3ddc97', 'TP'); }
  else { (s.levels?.support || []).slice(0, 1).forEach((p) => line(p, '#3ddc97', 'Support')); (s.levels?.resistance || []).slice(0, 1).forEach((p) => line(p, '#ff6b81', 'Resist.')); }
}
async function working(button, fn) {
  button.disabled = true;
  try { await fn(); } catch (e) { toast(e.message); }
  button.disabled = false;
}
$('#analyze').onclick = (e) => working(e.target, async () => {
  const r = await api(`/api/market?symbol=${encodeURIComponent($('#symbol').value)}&interval=${$('#interval').value}`);
  lastCandles = r.candles; lastSignal = r.signal; drawChart();
  $('#signals').replaceChildren(signalCard(r.signal));
});
async function runScan() {
  const r = await api('/api/scan');
  $('#signals').replaceChildren(...r.results.map(signalCard));
  note(`Watchlist scan finished (${r.results.length} instruments).`);
}
$('#scan').onclick = (e) => working(e.target, runScan);
$('#scanIntel').onclick = (e) => working(e.target, runScan);

// ---------- trading ----------
const when = (ts) => new Date(ts * 1000).toLocaleString();
let killOn = false;
const stat = (k, v) => el('div', { class: 'stat' }, el('small', {}, k), el('b', {}, v));
async function loadPortfolio() {
  try {
    const p = await api('/api/portfolio'), s = p.settings;
    killOn = s.kill_switch;
    $('#kill').textContent = killOn ? 'Emergency stop is ON — tap to resume' : 'Emergency stop (block new trades)';
    
    $('#summary').replaceChildren(stat('Paper equity', '$' + p.equity), stat('Open risk', '$' + p.open_risk),
      stat('Open positions', `${p.open.length} / ${s.max_positions}`), stat('Net P&L', '$' + p.report.all_time.net_pnl_usd));
    const lost = p.journal.filter((t) => t.pnl < 0 && t.closed >= new Date().setUTCHours(0, 0, 0, 0) / 1000).reduce((a, t) => a - t.pnl, 0);
    const allowed = (s.balance * s.daily_loss_pct) / 100, used = lost + p.open_risk;
    $('#budget').value = Math.min(100, (100 * used) / allowed);
    $('#budgetText').textContent = `$${used.toFixed(2)} of $${allowed.toFixed(2)}`;
    $('#open').replaceChildren(...(p.open.length ? p.open.map((t) => el('div', { class: 'panel' },
      el('b', { class: t.side }, `${t.side} ${t.symbol}`),
      el('div', {}, `Entry ${t.entry} · SL ${t.stop} · TP ${t.target}`),
      el('div', { class: t.pnl >= 0 ? 'good' : 'bad' }, t.pnl === null ? 'Price unavailable' : `Now ${t.price} · P&L $${t.pnl}`),
      el('button', { class: 'ghost', onclick: guard(async () => {
        if (!confirm('Close this paper trade at the latest price?')) return;
        await api('/api/trade/close', { id: t.id }); loadPortfolio();
      }) }, 'Close'))) : [el('p', { class: 'muted' }, 'None.')]));
    const form = $('#riskForm');
    if (!form.contains(document.activeElement)) ['balance', 'risk_pct', 'daily_loss_pct', 'max_positions'].forEach((k) => (form[k].value = s[k]));
    $('#report').replaceChildren(...[['Today (UTC)', p.report.today], ['This week', p.report.this_week], ['All time', p.report.all_time]].map(([n, r]) =>
      el('div', { class: 'panel' }, el('b', {}, n), el('div', {}, `${r.closed_trades} closed · ${r.wins} won · ${r.losses} lost`),
        el('div', {}, `Win rate ${r.win_rate_pct ?? '—'}% · Net $${r.net_pnl_usd} · Profit factor ${r.profit_factor ?? '—'} · Avg R ${r.average_r ?? '—'}`))));
    $('#journal').replaceChildren(...(p.journal.length ? p.journal.map((t) => el('div', { class: 'panel' },
      el('b', { class: t.pnl >= 0 ? 'good' : 'bad' }, `${t.side} ${t.symbol}  $${t.pnl}`),
      el('div', { class: 'small' }, `${t.entry} → ${t.exit_price} · ${t.note} · ${when(t.closed)}`))) : [el('p', { class: 'muted' }, 'No closed trades yet.')]));
    $('#logs').replaceChildren(...p.logs.map((l) => el('div', {}, `${when(l.ts)} — ${l.event}: ${l.detail}`)));
    if (p.errors.length) toast(p.errors[0]);
  } catch (e) { toast(e.message); }
}
$('#kill').onclick = guard(async () => {
  if (killOn && !confirm('Allow new paper trades again?')) return;
  await api('/api/risk', { kill_switch: !killOn }); await loadPortfolio();
});
$('#riskForm').onsubmit = guard(async (e) => {
  e.preventDefault();
  await api('/api/risk', Object.fromEntries(new FormData(e.target))); toast('Limits saved.'); await loadPortfolio();
});

// ---------- reminders ----------
const notified = new Set();
function calendarLink(r) {
  const f = (ts) => new Date(ts * 1000).toISOString().replace(/[-:]|\.\d{3}/g, '');
  return 'https://calendar.google.com/calendar/render?action=TEMPLATE&text=' + encodeURIComponent(r.text) + `&dates=${f(r.due)}/${f(r.due + 900)}`;
}
async function loadReminders() {
  try {
    const { reminders } = await api('/api/reminders');
    $('#reminders').replaceChildren(...reminders.map((r) => el('div', { class: 'panel' },
      el('b', {}, r.text), el('div', { class: 'small' }, when(r.due)),
      el('a', { href: calendarLink(r), target: '_blank', rel: 'noopener' }, 'Add to phone calendar'), ' ',
      el('button', { class: 'ghost', onclick: guard(async () => { await api('/api/reminders/done', { id: r.id }); loadReminders(); }) }, 'Done'))));
    reminders.filter((r) => r.due <= Date.now() / 1000 && !notified.has(r.id)).forEach((r) => { notified.add(r.id); toast('Reminder: ' + r.text); note('Reminder due: ' + r.text); });
  } catch {}
}
$('#remForm').onsubmit = guard(async (e) => {
  e.preventDefault();
  await api('/api/reminders/add', { text: $('#remText').value, due: new Date($('#remDue').value).toISOString() });
  e.target.reset(); await loadReminders();
});

// ---------- price alerts ----------
function renderAlerts(a) {
  const row = (x, done) => el('div', { class: 'panel' },
    el('b', {}, `${x.symbol} ${x.direction === 'above' ? 'rises to' : 'falls to'} ${x.price}`),
    done ? el('div', { class: 'good' }, `Reached at ${x.hit_price}, ${when(x.triggered)}`) : el('div', { class: 'muted' }, 'Waiting'),
    el('button', { class: 'ghost', onclick: guard(async () => renderAlerts(await api('/api/alerts/delete', { id: x.id }))) }, 'Remove'));
  const items = [...a.active.map((x) => row(x)), ...a.triggered.map((x) => row(x, true))];
  $('#alertList').replaceChildren(...(items.length ? items : [el('p', { class: 'muted' }, 'No alerts set.')]));
}
async function loadAlerts() { try { renderAlerts(await api('/api/alerts')); } catch (e) { toast(e.message); } }
let lastCheck = 0;
async function checkAlerts(manual) {
  lastCheck = Date.now();
  const a = await api('/api/alerts/check');
  renderAlerts(a);
  a.fired.forEach((x) => {
    const text = `${testFeed ? '[TEST] ' : ''}Price alert: ${x.symbol} is ${x.hit_price}`;
    toast(text); note(text); navigator.vibrate?.(200);
  });
  if (manual) toast(a.errors[0] || (a.fired.length ? `${a.fired.length} alert(s) reached.` : 'Checked. No alert reached.'));
}
$('#checkAlerts').onclick = (e) => working(e.target, () => checkAlerts(true));
$('#alertForm').onsubmit = guard(async (e) => {
  e.preventDefault();
  renderAlerts(await api('/api/alerts/add', Object.fromEntries(new FormData(e.target))));
  e.target.price.value = ''; toast('Alert added.');
});

// ---------- affiliate ----------
function renderAffiliate(a) {
  const money = (v) => `${$('#currency').value} ${v}`, t = a.totals;
  $('#affTotals').replaceChildren(stat('Commission', money(t.commission)), stat('Orders', t.orders), stat('Clicks', t.clicks),
    stat('Conversion', t.conversion_pct === null ? '—' : t.conversion_pct + '%'));
  $('#affList').replaceChildren(...(a.items.length ? a.items.map((i) => {
    const field = (name, label) => el('label', {}, label, el('input', { name, type: 'number', min: '0', step: 'any', value: i[name] }));
    return el('form', { class: 'panel', onsubmit: guard(async (e) => {
      e.preventDefault();
      renderAffiliate(await api('/api/affiliate/update', { id: i.id, ...Object.fromEntries(new FormData(e.target)) }));
      toast('Figures saved.');
    }) },
      el('b', {}, i.name),
      el('a', { href: i.url, target: '_blank', rel: 'noopener noreferrer' }, 'Open link'),
      el('div', { class: 'nums' }, field('clicks', 'Clicks'), field('orders', 'Orders'), field('commission', 'Commission')),
      el('div', { class: 'row' },
        el('button', {}, 'Save figures'),
        el('button', { type: 'button', class: 'ghost', onclick: guard(() => copy(i.url)) }, 'Copy link'),
        el('button', { type: 'button', class: 'ghost', onclick: guard(async () => {
          if (confirm(`Remove ${i.name} and its figures?`)) renderAffiliate(await api('/api/affiliate/delete', { id: i.id }));
        }) }, 'Remove')));
  }) : [el('p', { class: 'muted' }, 'Add your first affiliate link below.')]));
}
async function loadAffiliate() { try { renderAffiliate(await api('/api/affiliate')); } catch (e) { toast(e.message); } }
$('#affForm').onsubmit = guard(async (e) => {
  e.preventDefault();
  renderAffiliate(await api('/api/affiliate/add', Object.fromEntries(new FormData(e.target))));
  e.target.reset();
});

// ---------- writing tools ----------
async function copy(text) {
  try { await navigator.clipboard.writeText(text); toast('Copied.'); } catch { toast('Copy failed. Long-press the text to copy it.'); }
}
document.querySelectorAll('[data-copy]').forEach((b) => (b.onclick = () => copy($('#' + b.dataset.copy).value)));
$('#studio').onsubmit = (e) => {
  e.preventDefault();
  working(e.submitter, async () => {
    const r = await api('/api/chat', { tz, text: `Write ${$('#kind').value} for my affiliate product. Use only these facts and do not invent prices, features or results: ${$('#brief').value}` });
    $('#studioText').value = r.reply; $('#studioOut').hidden = false;
  });
};
$('#draft').onclick = (e) => working(e.target, async () => {
  if (!$('#msgGoal').value.trim()) throw new Error('Say what the message should be about.');
  const r = await api('/api/chat', { tz, text: `Draft a short message. Reply with the message text only. Purpose: ${$('#msgGoal').value}` });
  $('#msgText').value = r.reply;
});
// These only open the phone's own app; nothing is sent or dialled automatically.
document.querySelectorAll('[data-send]').forEach((b) => (b.onclick = () => {
  const kind = b.dataset.send, body = encodeURIComponent($('#msgText').value.trim());
  const number = $('#phone').value.replace(/[^\d+]/g, '');
  if (kind === 'tel') return number ? (location.href = 'tel:' + number) : toast('Enter a phone number.');
  if (!body) return toast('Write or draft a message first.');
  if (kind === 'sms') location.href = `sms:${number}?body=${body}`;
  if (kind === 'mail') location.href = `mailto:?body=${body}`;
  if (kind === 'wa') window.open(`https://wa.me/${number.replace('+', '')}?text=${body}`, '_blank', 'noopener');
}));

// ---------- connection tests ----------
$('#testAI').onclick = (e) => working(e.target, async () => {
  const r = await api('/api/chat', { tz, text: 'Connection test. Reply with one short sentence.' });
  toast(`AI replied (${r.model}): ${r.reply}`);
});
$('#testData').onclick = (e) => working(e.target, async () => {
  const r = await api('/api/market?symbol=EUR%2FUSD&interval=1h');
  remember(r.signal);
  toast(`${testFeed ? 'TEST FEED' : 'Market data'} answered: EUR/USD ${r.signal.price}, ${r.signal.data_status}.`);
});

// Checks run only while the app is open.
setInterval(() => {
  if (!token || document.hidden) return;
  loadReminders();
  renderDesk();
  if (marketReady && Date.now() - lastCheck > 290000) checkAlerts(false).catch(() => {});
  if (!$('#trading').hidden) loadPortfolio();
}, 60000);

if (token) start().catch(showLogin);
