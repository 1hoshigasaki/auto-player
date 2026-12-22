'use strict';
const el = id => document.getElementById(id);
const label = (id, value) => { el(id).textContent = value; };
const node = (tag, text) => {
  const n = document.createElement(tag);
  n.textContent = text;
  return n;
};
const axes = ['x', 'y', 'z'];
const canvas = el('trail');
const scale = 5;
let state = {}, token = '', action = 'walk', sending = false, trail = [];
let eventKey, itemKey;

function select(mode) {
  action = mode;
  for (const id of ['walk', 'mine']) {
    el(id).setAttribute('aria-pressed', id === mode);
    el(id + 'Fields').hidden = id !== mode;
    for (const input of el(id + 'Fields').querySelectorAll('input')) input.disabled = id !== mode;
  }
  label('submit', mode === 'walk' ? 'Walk to position' : 'Start mining');
  label('feedback', '');
  draw();
}
function draw() {
  const w = canvas.clientWidth, h = canvas.clientHeight, dpr = window.devicePixelRatio;
  canvas.width = w * dpr;
  canvas.height = h * dpr;
  const ctx = canvas.getContext('2d');
  ctx.scale(dpr, dpr);
  const [x, , z] = state.pos || [0, 0, 0];
  const X = n => w / 2 + (n - x) * scale;
  const Z = n => h / 2 + (n - z) * scale;
  ctx.strokeStyle = '#25373c';
  ctx.beginPath();
  const unit = 8 * scale;
  for (let i = X(0) % unit; i < w; i += unit) { ctx.moveTo(i, 0); ctx.lineTo(i, h); }
  for (let j = Z(0) % unit; j < h; j += unit) { ctx.moveTo(0, j); ctx.lineTo(w, j); }
  ctx.stroke();
  if (!state.pos) return;
  ctx.beginPath();
  for (const [a, b] of trail) ctx.lineTo(X(a), Z(b));
  ctx.strokeStyle = '#8ed6ff';
  ctx.lineWidth = 3;
  ctx.stroke();
  if (action === 'walk' && el('x').value && el('z').value) {
    ctx.strokeStyle = '#ffbf75';
    ctx.strokeRect(X(+el('x').value) - 6, Z(+el('z').value) - 6, 12, 12);
  }
  ctx.translate(w / 2, h / 2);
  ctx.rotate(state.yaw * Math.PI / 180);
  ctx.fillStyle = '#bcf692';
  ctx.strokeStyle = '#10191d';
  ctx.beginPath();
  ctx.moveTo(0, 13); ctx.lineTo(9, -9); ctx.lineTo(0, -5); ctx.lineTo(-9, -9);
  ctx.closePath();
  ctx.stroke();
  ctx.fill();
}
new ResizeObserver(draw).observe(canvas);
canvas.onclick = e => {
  if (!state.pos) return;
  select('walk');
  el('x').value = Math.round(state.pos[0] + (e.offsetX - canvas.clientWidth / 2) / scale);
  el('z').value = Math.round(state.pos[2] + (e.offsetY - canvas.clientHeight / 2) / scale);
  if (!el('y').value) el('y').value = state.pos[1];
  draw();
};
el('command').oninput = draw;
el('walk').onclick = () => select('walk');
el('mine').onclick = () => select('mine');
el('useBlock').onclick = () => {
  if (!state.focus) return;
  select('mine');
  el('block').value = state.focus.block;
};

function lists(s) {
  const items = JSON.stringify([s.items, s.selected]);
  if (items !== itemKey) {
    itemKey = items;
    label('slots', s.items ? s.items.length + ' occupied' : '');
    const rows = (s.items || []).map(i => {
      const row = document.createElement('div');
      row.className = 'item' + (i.slot === s.selected ? ' active' : '');
      row.title = i.item;
      row.append(node('small', String(i.slot).padStart(2, '0')), node('span', i.name), node('b', i.count));
      return row;
    });
    const empty = node('p', s.pos ? 'No items yet' : 'Waiting for player');
    el('items').replaceChildren(...(rows.length ? rows : [empty]));
  }
  const key = JSON.stringify(s.events);
  if (key === eventKey) return;
  eventKey = key;
  el('events').replaceChildren(...(s.events || []).map(e => {
    const row = document.createElement('li');
    row.append(node('time', new Date(e.time).toTimeString().slice(0, 8)), node('span', e.text));
    return row;
  }));
}

function controls() {
  el('stop').disabled = !token || !state.session;
  el('submit').disabled = !token || sending || state.busy || state.status !== 'ready' ||
    !state.session || state.baritone?.active || state.baritone?.state !== 'Idle';
  el('apply').disabled = el('submit').disabled || state.mode !== 'survival' ||
    (!el('location').hidden && !el('near').value);
}
function render(s) {
  if (state.session !== s.session) {
    trail = [];
    el('command').reset();
    if (s.pos) el('y').value = s.pos[1];
    label('feedback', '');
  }
  state = s;
  const online = !!token, ready = s.status === 'ready';
  const labels = {starting:'Starting', ready:'Live', hold:'On hold', waiting:'Connected', error:'Error'};
  label('link', online ? labels[s.status] || 'Connected' : 'Offline');
  el('link').className = 'tag' + (ready ? ' on' : !online || s.status === 'error' ? ' bad' : '');
  label('dimension', ({'minecraft:overworld':'Overworld','minecraft:the_nether':'Nether',
    'minecraft:the_end':'The End','javd:void':'Void dimension'})[s.dimension] || s.dimension || 'Waiting for world');
  label('message', s.reason === 'Game paused' ?
    'Game paused. Resume in Minecraft. If switching windows pauses the game, F3 + P toggles that behavior.' :
    s.reason || 'Starting the Forge bridge…');
  el('message').hidden = ready;
  label('mode', s.mode || 'Single-player');
  const minutes = Math.floor((s.dayTime + 6000) % 24000 * 60 / 1000);
  const pad = n => String(n).padStart(2, '0');
  label('clock', s.pos ? 'Day ' + (Math.floor(s.dayTime / 24000) + 1) + ' · ' +
    pad(Math.floor(minutes / 60)) + ':' + pad(minutes % 60) : '—');
  label('xyz', axes.map((axis, i) => axis.toUpperCase() + ' ' + (s.pos?.[i] ?? '—')).join('  '));
  el('empty').hidden = !!s.pos;
  if (s.pos) {
    const [x, , z] = s.pos, last = trail.at(-1);
    if (!last || x !== last[0] || z !== last[1]) trail.push([x, z]);
    if (trail.length > 600) trail.shift();
  }
  draw();
  for (const [id, value, max] of [['hp','health',s.maxHealth],['hunger','food',20],['defense','armor',20]]) {
    label(id, s.pos ? Math.ceil(s[value]) + ' / ' + max : '—');
    el(value).max = max || 20;
    el(value).value = s[value] || 0;
  }
  label('bot', s.baritone?.state || 'Standby');
  el('bot').className = s.baritone?.active ? 'tag on' : 'tag';
  label('task', s.baritone?.task || (s.baritone && s.baritone.state !== 'Idle' ? 'External Baritone task' : 'No active task'));
  label('focus', s.focus ? s.focus.block + ' · ' + s.focus.pos.join(' / ') + ' · ' + s.focus.face : 'No block targeted');
  el('useBlock').hidden = !s.focus;
  label('versions', Object.entries(s.versions || {}).map(([id, v]) =>
    (id === 'baritoe' ? 'Baritone' : id) + ' ' + v).join('  ·  '));
  lists(s);
  workshop(s);
  controls();
}

async function poll() {
  try {
    const res = await fetch('/api/state', {signal: AbortSignal.timeout(3000)});
    if (!res.ok) throw new Error();
    const s = await res.json();
    token = res.headers.get('X-Auto-Player');
    if (s.time && Date.now() - s.time > 5000) {
      s.status = 'hold';
      s.reason = 'Waiting for a fresh game tick. The last snapshot is shown.';
    }
    render(s);
  } catch {
    token = '';
    render({reason:'Bridge unavailable. Start the modpack to reconnect.'});
  } finally {
    setTimeout(poll, 500);
  }
}

async function send(body) {
  const stop = body.action === 'stop';
  if (!stop) sending = true;
  controls();
  const previous = state.events?.[0]?.time;
  try {
    const response = await fetch('/api/command', {method:'POST', signal:AbortSignal.timeout(3000),
      headers:{'Content-Type':'application/json','X-Auto-Player':token}, body:JSON.stringify(body)});
    const result = await response.json();
    label('feedback', response.ok ? (state.events?.[0]?.time === previous ? 'Queued. Check Activity for the result.' : '') : result.error);
    if (response.ok) setTimeout(() => {
      if (el('feedback').textContent.startsWith('Queued')) label('feedback','');
    }, 3000);
  } catch {
    label('feedback', 'No acknowledgement. Check the game before retrying.');
  } finally {
    if (!stop) sending = false;
    controls();
  }
}
el('command').onsubmit = e => {
  e.preventDefault();
  if (el('submit').disabled) return;
  const target = action === 'walk' ? Object.fromEntries(axes.map(id => [id, el(id).valueAsNumber]))
    : {block:el('block').value.trim(), count:el('count').valueAsNumber};
  send({action,session:state.session,...target});
};
el('stop').onclick = () => send({action:'stop'});
let nearbyKey;
function workshop(s) {
  const rows = s.nearby || [];
  const key = JSON.stringify(rows);
  if (key !== nearbyKey) {
    nearbyKey = key;
    const prior = el('near').value;
    el('near').replaceChildren(new Option('Select block', ''), ...rows.map(b =>
      new Option(b.block + ' @ ' + b.pos.join(' / '), b.pos.join(','))));
    if (rows.some(b => b.pos.join(',') === prior)) el('near').value = prior;
  }
  const index = s.catalog;
  label('catalog', index?.failed ? 'Index failed' : index?.ready ?
    index.indexed.toLocaleString() + ' recipes' : s.pos ? 'Reading recipes…' : 'Waiting');
  const result = s.result;
  el('receipt').hidden = !result?.action;
  if (result?.action) label('receipt',result.action + '  ' + (result.ok ? JSON.stringify(result.data,null,2) : result.error));
}
el('operation').onchange = () => {
  const op = el('operation').value;
  el('location').hidden = el('face').hidden = ['craft','build','equip','survey'].includes(op);
  el('amount').hidden = el('qty').disabled = !['insert','extract','ae_request','ae_store','ae_take'].includes(op);
  el('identifier').hidden = el('target').disabled = ['inspect','survey'].includes(op);
  label('kind', op === 'craft' ? 'Recipe ID' : 'Item ID');
  el('target').placeholder = op === 'craft' ? 'minecraft:crafting_table' : 'minecraft:oak_log';
  label('help', ({craft:'Uses the live recipe and your inventory. A 3 × 3 recipe needs a crafting table within reach.',
    survey:'Checks loaded chunk palettes for possible ores. Lower scores are nearer. These hints can be stale.',
    build:'Places a block on nearby solid ground.',equip:'Swaps the item into the selected hotbar slot.',
    ae_request:'Submits a real job to the connected ME network. Stop does not cancel an accepted ME order.'})[op] ||
    'Choose a reachable block and the face to access. Operations use real inventory and machine ports.');
  controls();
};
el('near').onchange = controls;
el('operation').onchange();
el('operate').onsubmit = event => {
  event.preventDefault();
  if (el('apply').disabled) return;
  const body = {action:el('operation').value,session:state.session};
  if (!el('location').hidden) {
    [body.x,body.y,body.z] = el('near').value.split(',').map(Number);
    body.side = el('side').value;
  }
  if (!el('identifier').hidden) body[body.action === 'craft' ? 'recipe' : 'item'] = el('target').value.trim();
  if (!el('amount').hidden) body.count = el('qty').valueAsNumber;
  send(body);
};
poll();
