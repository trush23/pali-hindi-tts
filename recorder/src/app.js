{
const $ = id => document.getElementById(id);
const BOOKS = JSON.parse($('index').textContent);
const SOURCE = 'https://raw.githubusercontent.com/suttacentral/bilara-data/published/root/pli/ms/sutta/';
const store = { get: (k, d) => { try { return localStorage.getItem('rec.' + k) ?? d; } catch { return d; } }, set: (k, v) => { try { localStorage.setItem('rec.' + k, v); } catch {} } };
const fill = (sel, rows, value) => { sel.replaceChildren(...rows.map(([v, t]) => new Option(t, v))); if (rows.some(r => String(r[0]) === String(value))) sel.value = value; };

// ---------- database: take details, their sound, and the last text seen ----------
const idb = new Promise((ok, no) => {
  const r = indexedDB.open('sutta-recorder', 1);
  r.onupgradeneeded = () => {
    r.result.createObjectStore('takes', { keyPath: 'id', autoIncrement: true }).createIndex('uid', 'uid');
    r.result.createObjectStore('sound'); r.result.createObjectStore('texts');
  };
  r.onsuccess = () => ok(r.result); r.onerror = () => no(r.error);
});
const tx = async (names, mode, work) => {
  const db = await idb;
  return new Promise((ok, no) => {
    const t = db.transaction(names, mode); let out;
    const req = work(...names.map(n => t.objectStore(n)));
    if (req) req.onsuccess = () => { out = req.result; };
    t.oncomplete = () => ok(out); t.onerror = t.onabort = () => no(t.error || new Error('Storage failed'));
  });
};
const getSound = async id => new Int16Array(await tx(['sound'], 'readonly', s => s.get(id)));
const putTake = async (take, pcm) => {
  const db = await idb;
  return new Promise((ok, no) => {
    const t = db.transaction(['takes', 'sound'], 'readwrite'); let id;
    t.objectStore('takes').add(take).onsuccess = e => { id = e.target.result; t.objectStore('sound').put(pcm.buffer, id); };
    t.oncomplete = () => ok(id); t.onerror = t.onabort = () => no(t.error || new Error('Storage failed'));
  });
};
const dropTakes = ids => tx(['takes', 'sound'], 'readwrite', (t, s) => { ids.forEach(i => { t.delete(i); s.delete(i); }); });

// ---------- start page ----------
const scripts = PaliScripts.LIST;
let script = store.get('script', 'latn'), size = +store.get('size', innerWidth < 600 ? 26 : 34);
fill($('script'), scripts, script); fill($('script2'), scripts, script);
fill($('book'), BOOKS.map((b, i) => [i, `${b.code} · ${b.name}`]), store.get('book', 1));
const book = () => BOOKS[+$('book').value];
const chaptered = b => b.code === 'SN' || b.code === 'AN';
const showSuttas = want => {
  const b = book(), c = $('chap').value;
  fill($('sutta'), b.items.map((it, i) => [i, it]).filter(([, it]) => !chaptered(b) || it[1] === c)
    .map(([i, it]) => [i, `${b.code} ${it[0]}${it[2] ? ' · ' + it[2] : ''}`]), want);
};
const showBook = want => {
  const b = book(), on = chaptered(b); $('chapL').hidden = !on;
  if (on) {
    const dirs = [...new Set(b.items.map(i => i[1]))];
    fill($('chap'), dirs.map(d => [d, d.replace(/^([a-z]+)/, b.code + ' ')]), b.items[want]?.[1]);
  }
  showSuttas(want);
};
$('book').onchange = () => showBook(); $('chap').onchange = () => showSuttas();
const uidOf = (b, it) => b.dir.split('/').pop() + it[0];
const find = uid => { for (const b of BOOKS) { const i = b.items.findIndex(it => uidOf(b, it) === uid); if (i >= 0) return [b, i]; } return []; };

async function showSaved() {
  let all = [];
  try { all = await tx(['takes'], 'readonly', t => t.getAll()); } catch { $('msg').textContent = 'This browser is not allowing recordings to be stored, so they would be lost. A private window can cause this.'; }
  const by = {}; all.forEach(t => (by[t.uid] ||= []).push(t));
  $('savedS').hidden = !all.length;
  $('saved').replaceChildren(...Object.entries(by).sort((a, b) => b[1].at(-1).made - a[1].at(-1).made).map(([uid, ts]) => {
    const [b, i] = find(uid), li = document.createElement('li'), name = b ? `${b.code} ${b.items[i][0]} · ${b.items[i][2]}` : uid;
    const info = document.createElement('div'), sub = document.createElement('small'), row = document.createElement('div');
    info.textContent = name; sub.textContent = `${new Set(ts.map(t => t.seg)).size} of ${ts.at(-1).of} lines recorded`; info.append(sub);
    const go = document.createElement('button'), del = document.createElement('button');
    go.textContent = 'Continue'; go.ariaLabel = 'Continue ' + name; del.textContent = 'Delete'; del.ariaLabel = 'Delete ' + name; row.className = 'row';
    go.onclick = () => open(b, i);
    del.onclick = () => confirmThen(`Delete all ${ts.length} recordings of ${name}? This can't be undone.`, async () => { await dropTakes(ts.map(t => t.id)); showSaved(); });
    row.append(go, del); li.append(info, row); return li;
  }));
}
let onYes = null;
const confirmThen = (q, f) => { $('ask').textContent = q; onYes = f; $('dAsk').showModal(); };
$('yes').onclick = () => { $('dAsk').close(); onYes?.(); };
document.querySelectorAll('[data-close]').forEach(b => { b.onclick = () => b.closest('dialog').close(); });

// ---------- opening a sutta ----------
let cur = null;      // {uid, name, segs: [{id, text, takes: [], pick}]}
let at = 0;
async function open(b, i) {
  if (!b) { $('msg').textContent = 'This sutta is no longer in the list.'; return; }
  const it = b.items[i], uid = uidOf(b, it);
  $('msg').textContent = ''; $('open').disabled = true; $('open').textContent = 'Fetching the text…';
  try {
    let text, old = false;
    try {
      const r = await fetch(`${SOURCE}${b.dir}/${it[1] ? it[1] + '/' : ''}${uid}_root-pli-ms.json`, { cache: 'no-cache', signal: AbortSignal.timeout(20000) });
      if (!r.ok) throw new Error(r.status === 404 ? 'SuttaCentral has moved or renamed this text.' : `GitHub answered ${r.status}.`);
      text = await r.json(); tx(['texts'], 'readwrite', t => t.put(text, uid)).catch(() => {});
    } catch (e) {
      text = await tx(['texts'], 'readonly', t => t.get(uid)).catch(() => null); old = true;
      if (!text) throw new Error(/Sutta|GitHub/.test(e.message) ? e.message : 'The text could not be fetched. Check the internet connection and try again.');
    }
    const segs = Object.entries(text).map(([id, s]) => ({ id, text: s.replace(/<[^>]+>/g, '').trim(), takes: [] })).filter(s => /\p{L}/u.test(s.text));
    const byId = new Map(segs.map(s => [s.id, s]));
    const takes = await tx(['takes'], 'readonly', t => t.index('uid').getAll(uid)).catch(() => []);
    takes.forEach(t => byId.get(t.seg)?.takes.push(t));
    cur = { uid, name: `${b.code} ${it[0]} · ${it[2]}`, segs };
    store.set('book', BOOKS.indexOf(b)); store.set('sutta', i);
    const mark = segs.findIndex(s => s.id === store.get('at.' + uid));
    at = mark >= 0 ? mark : 0;
    $('home').hidden = true; $('read').hidden = false; $('name').textContent = cur.name; document.title = cur.name;
    note = old ? 'Offline: showing the copy from your last visit.' : ''; draw(); $('now').focus();
  } catch (e) { $('msg').textContent = e.message; }
  $('open').disabled = false; $('open').textContent = 'Open sutta';
}
$('open').onclick = () => { if ($('sutta').value !== '') open(book(), +$('sutta').value); };
$('back').onclick = async () => {
  if (recording) await stop(); halt(); micOff();
  $('read').hidden = true; $('home').hidden = false; document.title = 'Sutta recorder'; cur = null; showSaved();
};

// ---------- reading view ----------
let note = '';
const picked = s => s.takes.find(t => t.pick) || s.takes.at(-1);
const show = s => s ? PaliScripts.convert(s.text, script) : '';
const num = s => s.id.replace(':', ' : ');
function draw() {
  if (!cur) return;
  const s = cur.segs[at], t = picked(s);
  document.documentElement.style.setProperty('--fs', size + 'px');
  $('prev').textContent = show(cur.segs[at - 1]); $('now').textContent = show(s); $('next').textContent = show(cur.segs[at + 1]);
  $('num').textContent = `${num(s)}  (line ${at + 1} of ${cur.segs.length})`;
  const st = $('state'); st.className = recording ? 'on' : t ? 'ok' : '';
  st.textContent = recording ? '● Recording' : note || (t ? (t.text !== s.text ? 'Recorded, but the text has changed since' : t.peak > 0.99 ? 'Recorded, but too loud: the sound is clipped' : t.level < 0.004 ? 'Recorded, but almost silent' : 'Recorded') : '');
  $('read').className = recording ? 'on' : ''; $('idle').hidden = recording; $('live').hidden = !recording;
  $('go').firstChild.textContent = at + 1 < cur.segs.length ? 'Next line ' : 'Finish ';
  $('left').disabled = !at; $('right').disabled = at + 1 >= cur.segs.length;
  $('from').textContent = playing ? 'Stop playing' : 'Play from here';
  $('bar').firstChild.style.width = 100 * cur.segs.filter(x => x.takes.length).length / cur.segs.length + '%';
  $('takes').replaceChildren(...(recording ? [] : s.takes).map((x, i) => {
    const box = document.createElement('span'), play = document.createElement('button'), del = document.createElement('button');
    box.className = x === t ? 'cur' : ''; play.textContent = `▶ Take ${i + 1} · ${x.secs.toFixed(1)} s${x === t && s.takes.length > 1 ? ' (in use)' : ''}`;
    play.title = 'Play this take and use it'; del.textContent = '✕'; del.ariaLabel = `Delete take ${i + 1}`;
    play.onclick = () => { use(s, x); playList([at]); };
    del.onclick = () => confirmThen(`Delete take ${i + 1} of this line?`, async () => { halt(); await dropTakes([x.id]); s.takes.splice(s.takes.indexOf(x), 1); draw(); });
    box.append(play, del); return box;
  }));
}
function use(s, x) {
  s.takes.forEach(t => { const on = t === x; if (!!t.pick !== on) { t.pick = on; tx(['takes'], 'readwrite', o => { o.put(t); }).catch(() => {}); } });
}
function move(to) {
  if (to < 0 || to >= cur.segs.length) return;
  at = to; note = ''; store.set('at.' + cur.uid, cur.segs[at].id); $('stage').scrollTop = 0; draw();
}
const setScript = v => { script = v; store.set('script', v); $('script').value = $('script2').value = v; draw(); };
$('script').onchange = $('script2').onchange = e => { setScript(e.target.value); e.target.blur(); };
const zoom = d => { size = Math.min(80, Math.max(18, size + d)); store.set('size', size); draw(); };
$('small').onclick = () => zoom(-4); $('big').onclick = () => zoom(4);

// ---------- microphone ----------
const WORKLET = `registerProcessor('tap', class extends AudioWorkletProcessor {
  constructor() { super(); this.b = new Int16Array(2048); this.n = 0; this.port.onmessage = () => { this.port.postMessage(this.b.slice(0, this.n)); this.n = 0; this.port.postMessage('end'); }; }
  process(ins) { const x = ins[0][0]; if (x) for (let i = 0; i < x.length; i++) { const v = Math.max(-1, Math.min(1, x[i])); this.b[this.n++] = v < 0 ? v * 32768 : v * 32767; if (this.n === 2048) { this.port.postMessage(this.b.slice()); this.n = 0; } } return true; } });`;
let ctx = null, mic = null, recording = false, chunks = [], lead = [], flushed = null, busy = false, wake = null;
const context = async () => { ctx ||= new (window.AudioContext || webkitAudioContext)(); if (ctx.state !== 'running') await ctx.resume(); return ctx; };
async function micOn() {
  const c = await context();
  if (mic?.stream.getAudioTracks()[0].readyState === 'live') return;
  if (!navigator.mediaDevices?.getUserMedia || !c.audioWorklet) throw new Error('This browser can\'t record here. Open the page in a current Chrome or Safari, over https.');
  const stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: false, noiseSuppression: false, autoGainControl: false } });
  if (!c.tapped) { await c.audioWorklet.addModule('data:text/javascript,' + encodeURIComponent(WORKLET));   // a blob: address fails when the page is opened from disk
    c.tapped = true; }
  const src = c.createMediaStreamSource(stream), tap = new AudioWorkletNode(c, 'tap', { numberOfOutputs: 1, channelCount: 1, channelCountMode: 'explicit' });
  src.connect(tap); tap.connect(c.destination);                       // the tap puts out silence; some browsers stop it if unconnected
  tap.port.onmessage = ({ data }) => {
    if (data === 'end') { flushed?.(); return; }
    let top = 0; for (let i = 0; i < data.length; i += 4) top = Math.max(top, Math.abs(data[i]));
    $('meter').firstChild.style.width = Math.min(100, Math.sqrt(top / 32768) * 100) + '%'; $('meter').classList.toggle('hot', top > 32000);
    if (recording) chunks.push(data); else { lead.push(data); while (lead.length * 2048 > c.sampleRate * 0.3) lead.shift(); }
  };
  stream.getAudioTracks()[0].onended = () => { if (recording) stop('The microphone was disconnected. The line was saved up to there.'); };
  mic = { stream, src, tap };
  navigator.storage?.persist?.().catch(() => {});
}
function micOff() {
  if (mic) { mic.stream.getTracks().forEach(t => t.stop()); mic.src.disconnect(); mic.tap.disconnect(); mic = null; }
  lead = []; $('meter').firstChild.style.width = 0; wake?.release?.().catch(() => {}); wake = null;
}
const guard = f => async (...a) => { if (busy) return; busy = true; try { await f(...a); } finally { busy = false; draw(); } };
const start = guard(async () => {
  halt();
  try { await micOn(); } catch (e) {
    note = e.name === 'NotAllowedError' ? 'The microphone is blocked. Allow it for this page in the browser, then try again.' : e.name === 'NotFoundError' ? 'No microphone was found.' : e.message; return;
  }
  note = ''; chunks = lead; lead = []; recording = true;              // the last 0.3 s before the press is kept, so a quick start isn't cut
  navigator.wakeLock?.request('screen').then(w => { wake = w; }).catch(() => {});
});
// Ends the current line and saves it. Sound that arrives while saving belongs to the next line.
async function cut(goOn) {
  const s = cur.segs[at];
  await Promise.race([new Promise(r => { flushed = r; mic.tap.port.postMessage(0); }), new Promise(r => setTimeout(r, 300))]);
  const mine = chunks; chunks = []; if (!goOn) { recording = false; lead = []; }
  const pcm = new Int16Array(mine.reduce((n, c) => n + c.length, 0)); let o = 0; for (const c of mine) { pcm.set(c, o); o += c.length; }
  const a = SuttaAudio.analyse(pcm, ctx.sampleRate);
  const take = { uid: cur.uid, seg: s.id, text: s.text, rate: ctx.sampleRate, secs: pcm.length / ctx.sampleRate, made: Date.now(), of: cur.segs.length, ...a };
  try { take.id = await putTake(take, pcm); s.takes.push(take); use(s, take); }
  catch (e) { recording = false; note = `This line was NOT saved: ${e?.name === 'QuotaExceededError' ? 'the browser has no space left. Save your audio, then delete old recordings.' : e?.message}`; return false; }
  return true;
}
const stop = guard(async why => { if (recording) { await cut(false); if (typeof why === 'string') note = why; } });
const next = guard(async () => {
  const more = at + 1 < cur.segs.length;
  if (await cut(more) && more) move(at + 1);
});
const redo = guard(async () => { chunks = []; });
document.addEventListener('visibilitychange', () => { if (document.hidden) { if (recording) stop('Recording stopped because the page was hidden.'); } });
addEventListener('beforeunload', e => { if (recording || saving) e.preventDefault(); });

// ---------- playing ----------
let playing = null;
function halt() { if (playing) { const p = playing; playing = null; try { p.node?.stop(); } catch {} } }
async function playList(list) {
  halt(); const me = playing = {}; draw();
  const c = await context();
  for (const i of list) {
    const t = picked(cur.segs[i]); if (!t) continue;
    const pcm = (await getSound(t.id)).subarray(t.start, t.end); if (playing !== me) return;
    if (i !== at) move(i);
    const buf = c.createBuffer(1, pcm.length, t.rate), ch = buf.getChannelData(0); for (let k = 0; k < pcm.length; k++) ch[k] = pcm[k] / 32768;
    const node = me.node = c.createBufferSource(); node.buffer = buf; node.connect(c.destination);
    await new Promise(r => { node.onended = r; node.start(); }); if (playing !== me) return;
  }
  playing = null; draw();
}
const playHere = () => { if (playing) { halt(); draw(); } else if (picked(cur.segs[at])) playList([at]); };
$('from').onclick = () => { if (playing) { halt(); draw(); } else playList(cur.segs.map((_, i) => i).slice(at)); };

$('rec').onclick = start; $('stop').onclick = stop; $('go').onclick = next; $('redo').onclick = redo;
$('left').onclick = () => { halt(); move(at - 1); }; $('right').onclick = () => { halt(); move(at + 1); };
addEventListener('keydown', e => {
  if (!cur || e.metaKey || e.ctrlKey || e.altKey || document.querySelector('dialog[open]') || /SELECT|INPUT/.test(e.target.tagName)) return;
  const k = e.key.toLowerCase();
  const act = k === ' ' ? (recording ? next : start) : recording ? { s: stop, escape: stop, r: redo, arrowright: next }[k]
    : { arrowleft: $('left').onclick, arrowright: $('right').onclick, p: playHere }[k];
  if (!act) return;
  e.preventDefault(); if (!e.repeat) act();
});
// Space on a focused button would also click it on release.
addEventListener('keyup', e => { if (cur && e.key === ' ' && e.target.tagName === 'BUTTON' && !document.querySelector('dialog[open]')) e.preventDefault(); });

// ---------- all lines ----------
$('all').onclick = async () => {
  if (recording) await stop();
  $('lines').replaceChildren(...cur.segs.map((s, i) => {
    const li = document.createElement('li'), b = document.createElement('button');
    b.append(...[s.id.split(':')[1], s.takes.length ? '✓' : '', show(s)].map(t => { const x = document.createElement('span'); x.textContent = t; return x; }));
    b.className = i === at ? 'cur' : ''; b.ariaLabel = `${num(s)}, ${s.takes.length ? 'recorded' : 'not recorded'}, ${s.text}`;
    b.onclick = () => { halt(); $('dLines').close(); move(i); };
    li.append(b); return li;
  }));
  $('dLines').showModal(); $('lines').children[at].scrollIntoView({ block: 'center' });
};

// ---------- saving audio ----------
let saving = false;
const gapText = () => { $('gapO').value = (+$('gap').value).toFixed(1); }; $('gap').oninput = gapText;
$('save').onclick = async () => {
  if (recording) await stop(); halt(); draw(); gapText(); $('prog').textContent = '';
  const got = cur.segs.filter(s => s.takes.length).length, left = cur.segs.length - got;
  $('have').textContent = left ? `${got} of ${cur.segs.length} lines are recorded. The other ${left} will be left out.` : `All ${got} lines are recorded.`;
  $('one').disabled = $('zip').disabled = !got; $('dSave').showModal();
};
// The MP3 encoder runs in a worker so that the page doesn't freeze.
function encoder(rate) {
  const code = $('lame').textContent + `
;let enc; onmessage = ({ data: [cmd, x] }) => {
  if (cmd === 'new') { enc = new lamejs.Mp3Encoder(1, x, 96); postMessage(null); return; }
  const out = []; if (cmd === 'pcm') for (let i = 0; i < x.length; i += 11520) { const b = enc.encodeBuffer(x.subarray(i, i + 11520)); if (b.length) out.push(new Uint8Array(b)); }
  else { const b = enc.flush(); if (b.length) out.push(new Uint8Array(b)); } postMessage(out); };`;
  const url = URL.createObjectURL(new Blob([code], { type: 'text/javascript' })), w = new Worker(url);
  const call = (...m) => new Promise((ok, no) => { w.onmessage = e => ok(e.data); w.onerror = e => no(new Error(e.message || 'MP3 encoder failed')); w.postMessage(m); });
  return { begin: () => call('new', rate), pcm: x => call('pcm', x), end: () => call('end'), close: () => { w.terminate(); URL.revokeObjectURL(url); } };
}
async function resample(pcm, from, to) {
  if (from === to) return pcm;
  const oc = new OfflineAudioContext(1, Math.ceil(pcm.length * to / from), to), b = oc.createBuffer(1, pcm.length, from), ch = b.getChannelData(0);
  for (let i = 0; i < pcm.length; i++) ch[i] = pcm[i] / 32768;
  const n = oc.createBufferSource(); n.buffer = b; n.connect(oc.destination); n.start();
  return Int16Array.from((await oc.startRendering()).getChannelData(0), x => Math.max(-32768, Math.min(32767, Math.round(x * 32767))));
}
const group = id => id.includes('.') ? id.replace(/\.[^.]*$/, '') : id.split(':')[0];       // mn4:2.3 -> mn4:2, dhp1:3 -> dhp1
async function build(zipped) {
  const segs = cur.segs.filter(s => s.takes.length), takes = segs.map(picked), mp3 = $('fmt').value === 'mp3', ext = mp3 ? 'mp3' : 'wav';
  const counts = {}; takes.forEach(t => { counts[t.rate] = (counts[t.rate] || 0) + 1; });
  let rate = +Object.keys(counts).sort((a, b) => counts[b] - counts[a])[0]; if (![32000, 44100, 48000].includes(rate)) rate = 48000;
  const gain = SuttaAudio.gains(takes, $('even').checked), trim = $('trim').checked, gap = +$('gap').value;
  const enc = mp3 ? encoder(rate) : null, files = []; let parts = [], samples = 0;
  const add = async pcm => { samples += pcm.length; if (mp3) parts.push(...await enc.pcm(pcm)); else parts.push(pcm); };
  const finish = async () => { if (mp3) parts.push(...await enc.end()); else parts.unshift(SuttaAudio.wavHeader(samples, rate)); const b = new Blob(parts, { type: mp3 ? 'audio/mpeg' : 'audio/wav' }); parts = []; samples = 0; return b; };
  try {
    if (mp3) await enc.begin();
    for (let i = 0; i < segs.length; i++) {
      $('prog').textContent = `Line ${i + 1} of ${segs.length}…`;
      const t = takes[i]; let pcm = await getSound(t.id); if (trim) pcm = pcm.subarray(t.start, t.end);
      pcm = Int16Array.from(pcm, x => Math.max(-32768, Math.min(32767, x * gain[i])));
      const fade = Math.min(Math.round(t.rate * 0.008), pcm.length >> 1); for (let k = 0; k < fade; k++) { pcm[k] *= k / fade; pcm[pcm.length - 1 - k] *= k / fade; }
      await add(await resample(pcm, t.rate, rate));
      if (zipped) {
        files.push({ name: `${segs[i].id.replace(':', '_')}.${ext}`, data: new Uint8Array(await (await finish()).arrayBuffer()) }); if (mp3) await enc.begin();
      } else if (i + 1 < segs.length) await add(new Int16Array(Math.round(rate * gap * (group(segs[i].id) === group(segs[i + 1].id) ? 1 : 2))));
    }
    return zipped ? [SuttaAudio.zip(files), `${cur.uid}_lines_${ext}.zip`] : [await finish(), `${cur.uid}.${ext}`];
  } finally { enc?.close(); }
}
const exportAs = zipped => async () => {
  if (saving) return; saving = true; $('one').disabled = $('zip').disabled = true;
  try {
    const [blob, name] = await build(zipped), a = document.createElement('a');
    a.href = URL.createObjectURL(blob); a.download = name; document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 60000);
    $('prog').textContent = `${name} is ready (${(blob.size / 1e6).toFixed(1)} MB). Look in your downloads.`;
  } catch (e) { $('prog').textContent = 'The file could not be made: ' + e.message; }
  saving = false; $('one').disabled = $('zip').disabled = false;
};
$('one').onclick = exportAs(false); $('zip').onclick = exportAs(true);

showBook(store.get('sutta', 0)); showSaved();
}
