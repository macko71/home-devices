'use strict';

// ── Device type metadata ──────────────────────────────────────────────────────

const DEVICE_META = {
  SONOS:            { icon: '🔊', label: 'Sonos Speaker',     cls: 'icon--sonos' },
  TRADFRI_GATEWAY:  { icon: '💡', label: 'IKEA TRADFRI',      cls: 'icon--tradfri' },
  CHROMECAST:       { icon: '📺', label: 'Chromecast / Cast', cls: 'icon--chromecast' },
  APPLE_TV:         { icon: '🍎', label: 'Apple TV',          cls: 'icon--apple_tv' },
  TASMOTA:          { icon: '⚡', label: 'Smart Switch',       cls: 'icon--tasmota' },
  CAMERA:           { icon: '📷', label: 'IP Camera',         cls: 'icon--camera' },
  ROUTER:           { icon: '🌐', label: 'Router / Switch',   cls: 'icon--router' },
  NAS:              { icon: '🗄️', label: 'NAS',               cls: 'icon--nas' },
  COMPUTER:         { icon: '💻', label: 'Computer',          cls: 'icon--computer' },
  PHONE:            { icon: '📱', label: 'Phone',             cls: 'icon--phone' },
  UNKNOWN:          { icon: '❓', label: 'Unknown',           cls: 'icon--unknown' },
};

const DEVICE_SORT_ORDER = ['ROUTER','NAS','SONOS','TRADFRI_GATEWAY','CHROMECAST',
                           'APPLE_TV','TASMOTA','CAMERA','COMPUTER','PHONE','UNKNOWN'];

// ── State ─────────────────────────────────────────────────────────────────────

const devices = {};
let drawerDeviceId = null;
let drawerMeta = { name: '', room: '', notes: '' };
let lastScanAgo = '—';

// ── SSE ───────────────────────────────────────────────────────────────────────

function connect() {
  const es = new EventSource('/api/stream');

  es.addEventListener('snapshot', e => {
    const list = JSON.parse(e.data);
    list.forEach(upsertDevice);
    renderAll();
    setConnectionStatus('connected');
  });

  es.addEventListener('device_update', e => {
    const d = JSON.parse(e.data);
    const wasGrouped = groupByRoomEnabled();
    const oldRoom = devices[d.id]?.room;
    upsertDevice(d);
    // If room changed while grouped → full re-render; otherwise just update card
    if (wasGrouped && oldRoom !== d.room) {
      renderAll();
    } else {
      renderCard(d);
    }
    updateHealthBar();
    // Update drawer status section if this device is currently open
    if (drawerDeviceId === d.id) updateDrawerStatus(d);
  });

  es.addEventListener('ping', () => {});

  es.onerror = () => {
    setConnectionStatus('disconnected');
    es.close();
    setTimeout(connect, 3000);
  };
}

// ── Health bar ────────────────────────────────────────────────────────────────

function updateHealthBar() {
  const all = Object.values(devices);
  const online = all.filter(d => d.online_status === 'online').length;
  const offline = all.filter(d => d.online_status === 'offline').length;
  const el = document.getElementById('health-bar');
  el.innerHTML =
    `<span class="online">${online} online</span>` +
    (offline ? ` · <span class="offline">${offline} offline</span>` : '') +
    ` · ${all.length} total` +
    (lastScanAgo !== '—' ? ` · scan ${lastScanAgo}` : '');
}

async function pollNetworkSummary() {
  try {
    const r = await fetch('/api/network/summary');
    const data = await r.json();
    if (data.last_scan_seconds_ago !== null) {
      lastScanAgo = data.last_scan_seconds_ago < 60
        ? `${data.last_scan_seconds_ago}s ago`
        : `${Math.floor(data.last_scan_seconds_ago / 60)}m ago`;
    }
    updateHealthBar();
  } catch (_) {}
}

setInterval(pollNetworkSummary, 15000);
setTimeout(pollNetworkSummary, 2000);

// ── Grouping toggle ───────────────────────────────────────────────────────────

function groupByRoomEnabled() {
  return document.getElementById('group-by-room').checked;
}

document.addEventListener('DOMContentLoaded', () => {
  const toggle = document.getElementById('group-by-room');
  toggle.checked = localStorage.getItem('groupByRoom') === 'true';
  toggle.addEventListener('change', () => {
    localStorage.setItem('groupByRoom', toggle.checked);
    renderAll();
  });
  updateRoomSuggestions();
});

// ── Data management ───────────────────────────────────────────────────────────

function upsertDevice(d) {
  devices[d.id] = d;
}

function sortedDevices() {
  return Object.values(devices).sort((a, b) => {
    const ai = DEVICE_SORT_ORDER.indexOf(a.device_type);
    const bi = DEVICE_SORT_ORDER.indexOf(b.device_type);
    if (ai !== bi) return ai - bi;
    return a.name.localeCompare(b.name);
  });
}

function groupByRoom() {
  const groups = new Map();
  for (const d of sortedDevices()) {
    const room = d.room || '—';
    if (!groups.has(room)) groups.set(room, []);
    groups.get(room).push(d);
  }
  // Sort rooms: named rooms alphabetically, ungrouped last
  return new Map([...groups.entries()].sort(([a], [b]) => {
    if (a === '—') return 1;
    if (b === '—') return -1;
    return a.localeCompare(b);
  }));
}

// ── Rendering ─────────────────────────────────────────────────────────────────

function renderAll() {
  const grid = document.getElementById('device-grid');
  grid.innerHTML = '';

  if (groupByRoomEnabled()) {
    const groups = groupByRoom();
    for (const [room, roomDevices] of groups) {
      const section = document.createElement('details');
      section.className = 'room-group';
      section.open = true;
      section.dataset.room = room;
      const summary = document.createElement('summary');
      summary.className = 'room-heading';
      summary.textContent = room === '—' ? 'Ungrouped' : room;
      const inner = document.createElement('div');
      inner.className = 'device-grid';
      roomDevices.forEach(d => inner.appendChild(buildCard(d)));
      section.appendChild(summary);
      section.appendChild(inner);
      grid.appendChild(section);
    }
  } else {
    sortedDevices().forEach(d => grid.appendChild(buildCard(d)));
  }

  document.getElementById('empty-state').style.display =
    Object.keys(devices).length === 0 ? 'block' : 'none';
  updateHealthBar();
  updateRoomSuggestions();
}

function renderCard(d) {
  const existing = document.getElementById(cardId(d));
  const card = buildCard(d);
  if (existing) {
    existing.replaceWith(card);
  } else {
    // New device — append to correct group or main grid
    if (groupByRoomEnabled()) {
      const room = d.room || '—';
      const section = document.querySelector(`[data-room="${CSS.escape(room)}"] .device-grid`);
      if (section) {
        section.appendChild(card);
      } else {
        renderAll(); // new room appeared, full re-render
      }
    } else {
      document.getElementById('device-grid').appendChild(card);
    }
    document.getElementById('empty-state').style.display = 'none';
  }
  updateRoomSuggestions();
}

function cardId(d) {
  return 'device-' + d.id.replace(/[^a-zA-Z0-9]/g, '-');
}

function buildCard(d) {
  const meta = DEVICE_META[d.device_type] || DEVICE_META.UNKNOWN;
  const statusCls = `status-dot--${d.online_status}`;
  const cardCls = d.online_status === 'offline' ? 'device-card--offline'
                : d.online_status === 'unknown'  ? 'device-card--unknown' : '';
  const activeClass = drawerDeviceId === d.id ? ' device-card--active' : '';

  const card = document.createElement('div');
  card.className = `device-card ${cardCls}${activeClass}`;
  card.id = cardId(d);

  card.innerHTML = `
    <div class="card-header">
      <div class="device-icon ${meta.cls}">${meta.icon}</div>
      <div class="card-title">
        <h3 title="${esc(d.name)}">${esc(d.name)}</h3>
        <div class="device-type">${meta.label}</div>
        ${d.room ? `<div class="device-room">${esc(d.room)}</div>` : ''}
      </div>
      <div class="status-dot ${statusCls}" title="${d.online_status}"></div>
    </div>
    <div class="card-details">
      <div class="detail-row">
        <span class="detail-label">IP</span>
        <span class="detail-value">${esc(d.ip)}</span>
      </div>
      ${d.hostname && d.hostname !== d.ip ? `<div class="detail-row">
        <span class="detail-label">Host</span>
        <span class="detail-value" style="max-width:160px;overflow:hidden;text-overflow:ellipsis">${esc(d.hostname.replace(/\.local\.$/, '').replace(/\.localdomain$/, ''))}</span>
      </div>` : ''}
    </div>
    <div class="card-status">${buildCardStatus(d)}</div>
    ${buildCardActions(d)}
    <div class="last-seen">${d.last_seen ? timeAgo(d.last_seen) : 'Never seen'}</div>
  `;

  // Open drawer on card click (not on button clicks)
  card.addEventListener('click', e => {
    if (!e.target.closest('.btn')) openDrawer(d.id);
  });

  return card;
}

function buildCardStatus(d) {
  const m = d.metadata || {};
  switch (d.device_type) {
    case 'SONOS': {
      const state = m.transport_state || '';
      if (state === 'PLAYING') {
        const title = m.title ? esc(truncate(m.title, 28)) : '';
        const artist = m.artist ? ` · ${esc(truncate(m.artist, 20))}` : '';
        return `<span class="playing">▶ ${title}${artist}</span>`;
      }
      if (state === 'PAUSED_PLAYBACK') return `<span class="paused">⏸ Paused</span>`;
      if (state === 'STOPPED') return `<span class="stopped">⏹ Stopped</span>`;
      return '<span class="stopped">—</span>';
    }
    case 'TASMOTA': {
      if (m.power === undefined) return '—';
      return m.power
        ? `<span class="on">● ON</span>${m.rssi ? ` <span style="float:right;font-size:.65rem">${m.rssi}%</span>` : ''}`
        : `<span class="off">○ OFF</span>`;
    }
    case 'CHROMECAST': {
      const state = m.state || '';
      if (state === 'PLAYING') {
        const title = m.title ? esc(truncate(m.title, 26)) : (m.app ? esc(m.app) : 'Playing');
        return `<span class="playing">▶ ${title}</span>`;
      }
      if (state === 'PAUSED') return `<span class="paused">⏸ ${esc(m.app || 'Paused')}</span>`;
      if (state === 'BUFFERING') return `<span class="paused">⏳ Buffering</span>`;
      if (m.app) return `<span class="stopped">${esc(m.app)}</span>`;
      return '<span class="stopped">—</span>';
    }
    case 'TRADFRI_GATEWAY':
      return m.setup_required !== false
        ? `<span class="setup">⚠ Setup required</span>`
        : `<span class="playing">💡 ${m.group_count || 0} group${m.group_count !== 1 ? 's' : ''}</span>`;
    case 'APPLE_TV':
      if (m.setup_required !== false) return `<span class="setup">⚠ Setup required</span>`;
      if (m.state === 'PLAYING') {
        const title = m.title ? esc(truncate(m.title, 26)) : 'Playing';
        return `<span class="playing">▶ ${title}</span>`;
      }
      if (m.state === 'PAUSED') return `<span class="paused">⏸ Paused</span>`;
      return `<span class="stopped">Idle</span>`;
    case 'ROUTER': {
      const conn = m.unifi_connection;
      return conn ? `<span class="playing">✓ UniFi connected</span>` : '—';
    }
    default: {
      const conn = m.unifi_connection;
      const vendor = m.vendor ? `<span style="float:right;font-size:.65rem;color:var(--text-muted)">${esc(m.vendor.split(' ')[0])}</span>` : '';
      if (conn) return (conn === 'wired'
        ? '<span class="playing">🔌 Wired</span>'
        : `<span class="playing">📶 ${esc(conn.replace('wifi:', ''))}</span>`) + vendor;
      if (m.vendor) return vendor;
      return '—';
    }
  }
}

function buildCardActions(d) {
  const m = d.metadata || {};
  switch (d.device_type) {
    case 'SONOS': {
      const state = m.transport_state || '';
      return `<div class="card-actions">
        ${state === 'PLAYING'
          ? `<button class="btn" onclick="act('${esc(d.id)}','pause');event.stopPropagation()">⏸</button>`
          : `<button class="btn btn--success" onclick="act('${esc(d.id)}','play');event.stopPropagation()">▶</button>`}
        <button class="btn" onclick="act('${esc(d.id)}','next');event.stopPropagation()">⏭</button>
      </div>`;
    }
    case 'TASMOTA':
      return `<div class="card-actions">
        <button class="btn btn--success" onclick="act('${esc(d.id)}','power_on');event.stopPropagation()">On</button>
        <button class="btn btn--danger"  onclick="act('${esc(d.id)}','power_off');event.stopPropagation()">Off</button>
        <button class="btn"             onclick="act('${esc(d.id)}','power_toggle');event.stopPropagation()">Toggle</button>
      </div>`;
    case 'CHROMECAST': {
      const state = m.state || '';
      return `<div class="card-actions">
        ${state === 'PLAYING'
          ? `<button class="btn" onclick="act('${esc(d.id)}','pause');event.stopPropagation()">⏸</button>`
          : `<button class="btn btn--success" onclick="act('${esc(d.id)}','play');event.stopPropagation()">▶</button>`}
        <button class="btn btn--danger" onclick="act('${esc(d.id)}','stop');event.stopPropagation()">⏹</button>
      </div>`;
    }
    case 'APPLE_TV': {
      if (m.setup_required !== false) return '';
      return `<div class="card-actions">
        <button class="btn" onclick="act('${esc(d.id)}','play_pause');event.stopPropagation()">⏯</button>
        <button class="btn" onclick="act('${esc(d.id)}','menu');event.stopPropagation()">Menu</button>
      </div>`;
    }
    default:
      return '';
  }
}

// ── Drawer ────────────────────────────────────────────────────────────────────

async function openDrawer(deviceId) {
  drawerDeviceId = deviceId;
  const d = devices[deviceId];
  if (!d) return;

  const meta = DEVICE_META[d.device_type] || DEVICE_META.UNKNOWN;

  // Set header
  document.getElementById('drawer-icon').className = `device-icon ${meta.cls}`;
  document.getElementById('drawer-icon').textContent = meta.icon;
  document.getElementById('drawer-name-input').value = d.name || '';
  document.getElementById('drawer-room-input').value = d.room || '';

  // Fetch persisted meta (notes)
  drawerMeta = { name: d.name, room: d.room, notes: '' };
  try {
    const r = await fetch(`/api/devices/${encodeURIComponent(deviceId)}/meta`);
    if (r.ok) {
      const m = await r.json();
      drawerMeta = m;
      document.getElementById('drawer-notes').value = m.notes || '';
    }
  } catch (_) {}

  // Render body
  document.getElementById('drawer-body').innerHTML = buildDrawerBody(d);

  // Open
  document.getElementById('device-drawer').classList.add('open');
  document.getElementById('device-drawer').setAttribute('aria-hidden', 'false');
  document.getElementById('drawer-overlay').classList.add('open');

  // Highlight the active card
  document.querySelectorAll('.device-card').forEach(c => c.classList.remove('device-card--active'));
  const activeCard = document.getElementById(cardId(d));
  if (activeCard) activeCard.classList.add('device-card--active');
}

function closeDrawer() {
  document.getElementById('device-drawer').classList.remove('open');
  document.getElementById('device-drawer').setAttribute('aria-hidden', 'true');
  document.getElementById('drawer-overlay').classList.remove('open');
  document.querySelectorAll('.device-card').forEach(c => c.classList.remove('device-card--active'));
  drawerDeviceId = null;
}

function updateDrawerStatus(d) {
  const el = document.getElementById('drawer-device-status');
  if (el) el.innerHTML = buildDeviceSpecificSection(d);
}

function buildDrawerBody(d) {
  return `
    <div class="drawer-section">
      <div class="drawer-section-title">Connection</div>
      <div class="drawer-info-grid">
        <span class="drawer-info-label">IP</span>
        <span class="drawer-info-value">${esc(d.ip)}</span>
        ${d.mac ? `<span class="drawer-info-label">MAC</span>
        <span class="drawer-info-value">${esc(d.mac)}</span>` : ''}
        ${d.hostname ? `<span class="drawer-info-label">Hostname</span>
        <span class="drawer-info-value">${esc(d.hostname)}</span>` : ''}
        <span class="drawer-info-label">Type</span>
        <span class="drawer-info-value">${esc(d.device_type)}</span>
        <span class="drawer-info-label">Status</span>
        <span class="drawer-info-value">${d.online_status}</span>
        <span class="drawer-info-label">Last seen</span>
        <span class="drawer-info-value">${d.last_seen ? timeAgo(d.last_seen) : '—'}</span>
        ${d.metadata?.unifi_connection ? `
        <span class="drawer-info-label">Connection</span>
        <span class="drawer-info-value">${buildSignalDisplay(d)}</span>` : ''}
      </div>
    </div>
    <div id="drawer-device-status" class="drawer-section">
      ${buildDeviceSpecificSection(d)}
    </div>
  `;
}

function buildDeviceSpecificSection(d) {
  const m = d.metadata || {};
  switch (d.device_type) {
    case 'SONOS': return buildSonosSection(d, m);
    case 'TASMOTA': return buildTasmotaSection(d, m);
    case 'TRADFRI_GATEWAY': return buildTradfriSection(d, m);
    case 'CHROMECAST': return buildChromecastSection(d, m);
    case 'APPLE_TV': return buildAppleTVSection(d, m);
    default: return buildGenericMetaSection(m);
  }
}

function buildSonosSection(d, m) {
  const state = m.transport_state || 'STOPPED';
  const stateCls = state === 'PLAYING' ? 'state-playing'
                 : state === 'PAUSED_PLAYBACK' ? 'state-paused' : 'state-stopped';
  const stateLabel = state === 'PLAYING' ? '▶ Playing'
                   : state === 'PAUSED_PLAYBACK' ? '⏸ Paused' : '⏹ Stopped';

  return `
    <div class="drawer-section-title">Now Playing</div>
    <div class="now-playing">
      <div class="now-playing-state ${stateCls}">${stateLabel}</div>
      ${m.title ? `<div class="now-playing-title">${esc(m.title)}</div>` : ''}
      ${m.artist ? `<div class="now-playing-artist">${esc(m.artist)}${m.album ? ` · ${esc(m.album)}` : ''}</div>` : ''}
      ${m.volume !== undefined ? `
      <div class="volume-row">
        <span>🔈</span>
        <input type="range" min="0" max="100" value="${m.volume}"
               oninput="actParams('${esc(d.id)}','volume',{level:this.value});event.stopPropagation()"
               onmousedown="event.stopPropagation()" ontouchstart="event.stopPropagation()">
        <span>${m.volume}%</span>
      </div>` : ''}
    </div>
    <div class="card-actions" style="margin-top:4px">
      <button class="btn btn--success" onclick="act('${esc(d.id)}','play')">▶ Play</button>
      <button class="btn" onclick="act('${esc(d.id)}','pause')">⏸ Pause</button>
      <button class="btn" onclick="act('${esc(d.id)}','next')">⏭ Next</button>
      <button class="btn" onclick="act('${esc(d.id)}','previous')">⏮ Prev</button>
    </div>`;
}

function buildTasmotaSection(d, m) {
  if (m.power === undefined) return '<div class="drawer-section-title">Power</div><p style="font-size:.75rem;color:var(--text-muted)">Polling…</p>';
  return `
    <div class="drawer-section-title">Power</div>
    <div class="power-indicator">
      <div class="power-dot ${m.power ? 'on' : 'off'}"></div>
      <div class="power-label">${m.power ? 'ON' : 'OFF'}</div>
      <div class="power-meta">${m.rssi ? `Signal: ${m.rssi}%` : ''}${m.uptime ? ` · Up: ${m.uptime}` : ''}</div>
    </div>
    <div class="card-actions" style="margin-top:4px">
      <button class="btn btn--success" onclick="act('${esc(d.id)}','power_on')">Turn On</button>
      <button class="btn btn--danger"  onclick="act('${esc(d.id)}','power_off')">Turn Off</button>
      <button class="btn"             onclick="act('${esc(d.id)}','power_toggle')">Toggle</button>
    </div>
    ${m.firmware ? `<p style="font-size:.68rem;color:var(--text-muted);margin-top:6px">Firmware: ${esc(m.firmware)}</p>` : ''}`;
}

function buildChromecastSection(d, m) {
  const safeId = esc(d.id);
  const state = m.state || 'IDLE';
  const stateCls = state === 'PLAYING' ? 'state-playing'
                 : state === 'PAUSED'  ? 'state-paused' : 'state-stopped';
  const stateLabel = state === 'PLAYING' ? '▶ Playing'
                   : state === 'PAUSED' ? '⏸ Paused'
                   : state === 'BUFFERING' ? '⏳ Buffering' : '⏹ Idle';
  return `
    <div class="drawer-section-title">Now Playing${m.app ? ` · ${esc(m.app)}` : ''}</div>
    <div class="now-playing">
      <div class="now-playing-state ${stateCls}">${stateLabel}</div>
      ${m.title ? `<div class="now-playing-title">${esc(m.title)}</div>` : ''}
      ${m.artist ? `<div class="now-playing-artist">${esc(m.artist)}${m.album ? ` · ${esc(m.album)}` : ''}</div>` : ''}
      ${m.volume !== undefined ? `
      <div class="volume-row">
        <span>${m.muted ? '🔇' : '🔈'}</span>
        <input type="range" min="0" max="100" value="${m.volume}"
               oninput="actParams('${safeId}','volume',{level:this.value});event.stopPropagation()"
               onmousedown="event.stopPropagation()" ontouchstart="event.stopPropagation()">
        <span>${m.volume}%</span>
      </div>` : ''}
    </div>
    <div class="card-actions" style="margin-top:4px">
      <button class="btn btn--success" onclick="act('${safeId}','play')">▶</button>
      <button class="btn"             onclick="act('${safeId}','pause')">⏸</button>
      <button class="btn btn--danger" onclick="act('${safeId}','stop')">⏹</button>
      <button class="btn"             onclick="act('${safeId}','quit_app')">✕ Quit</button>
      ${m.muted
        ? `<button class="btn" onclick="act('${safeId}','unmute')">🔇 Unmute</button>`
        : `<button class="btn" onclick="act('${safeId}','mute')">🔈 Mute</button>`}
    </div>`;
}

function buildTradfriSection(d, m) {
  const safeId = esc(d.id);
  if (m.setup_required !== false) {
    return `
      <div class="drawer-section-title">TRADFRI Setup</div>
      <div class="setup-prompt">
        <strong>⚠ Pairing required</strong>
        ${esc(m.setup_message || 'Enter the security code from the label on the back of your TRADFRI gateway.')}
      </div>
      <div style="display:flex;gap:6px;margin-top:10px;align-items:center">
        <input id="tradfri-code" type="password" maxlength="32" placeholder="Security code"
               value="${esc(_appSettings['tradfri_security_code'] || '')}"
               style="flex:1;background:rgba(255,255,255,0.06);border:1px solid var(--border);
                      border-radius:6px;padding:6px 10px;color:var(--text);font-size:.82rem;
                      outline:none;font-family:var(--font);letter-spacing:.05em">
        <button class="btn btn--primary" id="tradfri-pair-btn" onclick="pairTradfri('${safeId}')">Pair</button>
      </div>
      <p id="tradfri-pair-status" style="font-size:.72rem;color:var(--text-muted);margin-top:6px"></p>`;
  }

  const groups = m.groups || [];
  const groupRows = groups.map(g => {
    const ctSlider = g.has_color_temp ? (() => {
      // mireds 250 (cool 4000K) ↔ 454 (warm 2200K); slider in kelvin for readability
      const currentK = g.color_temp ? Math.round(1000000 / g.color_temp) : 2700;
      return `
      <div class="volume-row tradfri-ct-row" style="margin-top:4px" title="Color temperature">
        <span style="font-size:.75rem;color:#ffa020">☀</span>
        <input type="range" min="2200" max="4000" step="50" value="${currentK}"
               oninput="actParams('${safeId}','group_color_temp',{group_id:${g.id},mireds:Math.round(1000000/this.value)});event.stopPropagation()"
               onmousedown="event.stopPropagation()" ontouchstart="event.stopPropagation()"
               style="background:linear-gradient(to right,#ffa020,#fff8e0,#cce4ff)">
        <span style="font-size:.7rem;min-width:36px" id="ct-label-${g.id}">${currentK}K</span>
      </div>`;
    })() : '';

    return `
    <div class="tradfri-group">
      <div class="tradfri-group-header">
        <span class="tradfri-group-name">${esc(g.name)}${g.member_count ? ` <span style="font-size:.65rem;color:var(--text-muted)">(${g.member_count})</span>` : ''}</span>
        <div style="display:flex;gap:4px">
          <button class="btn btn--success" style="padding:3px 8px;font-size:.68rem"
                  onclick="actParams('${safeId}','group_on',{group_id:${g.id}});event.stopPropagation()">On</button>
          <button class="btn btn--danger" style="padding:3px 8px;font-size:.68rem"
                  onclick="actParams('${safeId}','group_off',{group_id:${g.id}});event.stopPropagation()">Off</button>
        </div>
      </div>
      <div class="volume-row" style="margin-top:4px">
        <span style="font-size:.7rem">${g.state ? '💡' : '⬜'}</span>
        <input type="range" min="0" max="254" value="${g.dimmer}"
               oninput="actParams('${safeId}','group_dim',{group_id:${g.id},dimmer:this.value});event.stopPropagation()"
               onmousedown="event.stopPropagation()" ontouchstart="event.stopPropagation()"
               style="accent-color:var(--yellow)">
        <span style="font-size:.7rem;min-width:28px">${Math.round(g.dimmer / 254 * 100)}%</span>
      </div>
      ${ctSlider}
    </div>`;
  }).join('');

  return `
    <div class="drawer-section-title">Light Groups ${groups.length ? `(${groups.length})` : ''}</div>
    ${groups.length ? groupRows : '<p style="font-size:.75rem;color:var(--text-muted)">No groups found — create groups in the IKEA Home Smart app.</p>'}`;
}

async function pairTradfri(deviceId) {
  const codeInput = document.getElementById('tradfri-code');
  const btn = document.getElementById('tradfri-pair-btn');
  const status = document.getElementById('tradfri-pair-status');
  const code = (codeInput?.value || '').trim();
  if (!code || code.length < 6) {
    if (status) status.textContent = 'Enter the security code from the gateway label.';
    return;
  }
  btn.disabled = true;
  btn.textContent = 'Pairing…';
  if (status) status.textContent = 'Connecting to gateway…';
  try {
    const r = await fetch('/api/pairing/tradfri', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ device_id: deviceId, security_code: code }),
    });
    const data = await r.json();
    if (r.ok && data.success) {
      if (status) { status.style.color = 'var(--green)'; status.textContent = '✓ ' + data.message; }
      // Auto-save the security code to settings so it's pre-filled next time
      if (code) {
        _appSettings['tradfri_security_code'] = code;
        fetch('/api/settings/tradfri_security_code', {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ value: code }),
        }).catch(() => {});
      }
    } else {
      if (status) { status.style.color = 'var(--red)'; status.textContent = '✗ ' + (data.detail || data.message || 'Pairing failed'); }
      btn.disabled = false;
      btn.textContent = 'Retry';
    }
  } catch (e) {
    if (status) { status.style.color = 'var(--red)'; status.textContent = '✗ Network error'; }
    btn.disabled = false;
    btn.textContent = 'Retry';
  }
}

function buildAppleTVSection(d, m) {
  const safeId = esc(d.id);

  if (m.setup_required !== false) {
    return `
      <div class="drawer-section-title">Apple TV Setup</div>
      <div class="setup-prompt">
        <strong>⚠ Pairing required</strong>
        ${esc(m.setup_message || 'Pair this Apple TV to enable remote control and now-playing status.')}
      </div>
      <button class="btn btn--primary" id="atv-start-btn" style="margin-top:10px;width:100%"
              onclick="startAppleTVPairing('${safeId}')">Start Pairing</button>
      <div id="atv-pin-section" style="display:none;margin-top:10px">
        <p style="font-size:.75rem;color:var(--text-muted);margin-bottom:6px">
          A PIN is shown on your Apple TV. Enter it here:
        </p>
        <div style="display:flex;gap:6px">
          <input id="atv-pin" type="text" maxlength="4" placeholder="1234"
                 style="flex:1;background:rgba(255,255,255,0.06);border:1px solid var(--border);
                        border-radius:6px;padding:6px 10px;color:var(--text);font-size:1.1rem;
                        letter-spacing:.2em;text-align:center;outline:none;font-family:var(--font)">
          <button class="btn btn--primary" onclick="finishAppleTVPairing('${safeId}')">Confirm</button>
        </div>
      </div>
      <p id="atv-pair-status" style="font-size:.72rem;color:var(--text-muted);margin-top:6px"></p>`;
  }

  const state = m.state || 'IDLE';
  const stateCls = state === 'PLAYING' ? 'state-playing'
                 : state === 'PAUSED'  ? 'state-paused' : 'state-stopped';
  return `
    ${m.title || m.state ? `
    <div class="drawer-section-title">Now Playing</div>
    <div class="now-playing">
      <div class="now-playing-state ${stateCls}">${state}</div>
      ${m.title  ? `<div class="now-playing-title">${esc(m.title)}</div>` : ''}
      ${m.artist ? `<div class="now-playing-artist">${esc(m.artist)}${m.album ? ` · ${esc(m.album)}` : ''}</div>` : ''}
    </div>` : ''}
    <div class="drawer-section-title" style="margin-top:12px">Remote</div>
    <div class="atv-remote">
      <div class="atv-row">
        <button class="btn atv-nav" onclick="act('${safeId}','menu')">Menu</button>
        <button class="btn atv-nav" onclick="act('${safeId}','home')">⌂</button>
      </div>
      <div class="atv-dpad">
        <button class="btn atv-nav" onclick="act('${safeId}','up')">▲</button>
        <div class="atv-mid-row">
          <button class="btn atv-nav" onclick="act('${safeId}','left')">◀</button>
          <button class="btn atv-select" onclick="act('${safeId}','select')">OK</button>
          <button class="btn atv-nav" onclick="act('${safeId}','right')">▶</button>
        </div>
        <button class="btn atv-nav" onclick="act('${safeId}','down')">▼</button>
      </div>
      <div class="atv-row" style="margin-top:4px">
        <button class="btn atv-nav" onclick="act('${safeId}','previous')">⏮</button>
        <button class="btn atv-nav atv-playpause" onclick="act('${safeId}','play_pause')">⏯</button>
        <button class="btn atv-nav" onclick="act('${safeId}','next')">⏭</button>
      </div>
      <div class="atv-row" style="margin-top:4px">
        <button class="btn atv-nav" onclick="act('${safeId}','volume_down')">🔉</button>
        <button class="btn atv-nav" onclick="act('${safeId}','volume_up')">🔊</button>
      </div>
    </div>`;
}

let _atvPairingSession = null;

async function startAppleTVPairing(deviceId) {
  const btn = document.getElementById('atv-start-btn');
  const status = document.getElementById('atv-pair-status');
  btn.disabled = true;
  btn.textContent = 'Connecting…';
  if (status) status.textContent = '';
  try {
    const r = await fetch('/api/pairing/appletv/start', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ device_id: deviceId, protocol: 'MRP' }),
    });
    const data = await r.json();
    if (!r.ok) {
      if (status) { status.style.color = 'var(--red)'; status.textContent = '✗ ' + (data.detail || 'Failed to start pairing'); }
      btn.disabled = false; btn.textContent = 'Retry';
      return;
    }
    _atvPairingSession = { session_id: data.session_id, device_id: deviceId };
    if (status) { status.style.color = 'var(--text-muted)'; status.textContent = data.message; }
    const pinSection = document.getElementById('atv-pin-section');
    if (pinSection) { pinSection.style.display = 'block'; }
    btn.style.display = 'none';
  } catch (e) {
    if (status) { status.style.color = 'var(--red)'; status.textContent = '✗ Network error'; }
    btn.disabled = false; btn.textContent = 'Retry';
  }
}

async function finishAppleTVPairing(deviceId) {
  const pin = document.getElementById('atv-pin')?.value?.trim();
  const status = document.getElementById('atv-pair-status');
  if (!pin || pin.length < 4) {
    if (status) { status.style.color = 'var(--red)'; status.textContent = 'Enter the 4-digit PIN from your Apple TV'; }
    return;
  }
  if (!_atvPairingSession) {
    if (status) { status.style.color = 'var(--red)'; status.textContent = 'Session expired — restart pairing'; }
    return;
  }
  if (status) { status.style.color = 'var(--text-muted)'; status.textContent = 'Verifying PIN…'; }
  try {
    const r = await fetch('/api/pairing/appletv/finish', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ device_id: deviceId, session_id: _atvPairingSession.session_id, pin }),
    });
    const data = await r.json();
    if (r.ok && data.success) {
      if (status) { status.style.color = 'var(--green)'; status.textContent = '✓ ' + data.message; }
      _atvPairingSession = null;
    } else {
      if (status) { status.style.color = 'var(--red)'; status.textContent = '✗ ' + (data.detail || 'Wrong PIN?'); }
    }
  } catch (e) {
    if (status) { status.style.color = 'var(--red)'; status.textContent = '✗ Network error'; }
  }
}

function buildGenericMetaSection(m) {
  const skip = new Set(['unifi_signal','unifi_connection','unifi_hostname','vendor','http_title','http_server']);
  const keys = Object.keys(m).filter(k => !skip.has(k));

  const enriched = [
    m.vendor       ? `<span class="drawer-info-label">Vendor</span><span class="drawer-info-value">${esc(m.vendor)}</span>` : '',
    m.http_title   ? `<span class="drawer-info-label">Web title</span><span class="drawer-info-value">${esc(m.http_title)}</span>` : '',
    m.http_server  ? `<span class="drawer-info-label">Web server</span><span class="drawer-info-value">${esc(m.http_server)}</span>` : '',
  ].filter(Boolean).join('');

  const detailRows = keys.slice(0, 6).map(k => `
    <span class="drawer-info-label">${esc(k)}</span>
    <span class="drawer-info-value">${esc(String(m[k]))}</span>
  `).join('');

  if (!enriched && !detailRows) return '';
  return `
    <div class="drawer-section-title">Details</div>
    <div class="drawer-info-grid">
      ${enriched}${detailRows}
    </div>`;
}

// ── Network topology ───────────────────────────────────────────────────────────

function openTopology() {
  const panel = document.getElementById('topology-panel');
  panel.classList.add('open');
  loadTopology();
}

function closeTopology() {
  document.getElementById('topology-panel').classList.remove('open');
}

async function loadTopology() {
  const body = document.getElementById('topology-body');
  body.innerHTML = '<p style="color:var(--text-muted);font-size:.8rem">Loading…</p>';
  try {
    const r = await fetch('/api/network/topology');
    const data = await r.json();
    if (data.error) {
      body.innerHTML = `<p style="color:var(--text-muted);font-size:.8rem">${esc(data.error)}</p>`;
      return;
    }
    body.innerHTML = renderTopologyTree(data);
  } catch (e) {
    body.innerHTML = '<p style="color:var(--red);font-size:.8rem">Failed to load topology</p>';
  }
}

const INFRA_ICONS = { ugw: '🌐', udm: '🌐', usw: '🔀', uap: '📡', relay: '🍎', default: '📦' };

function renderTopologyTree(data) {
  if (!data.roots || !data.roots.length) {
    return '<p style="color:var(--text-muted);font-size:.8rem">No UniFi infrastructure data available.</p>';
  }
  const relayNote = data.relay_count ? ` · ${data.relay_count} third-party AP${data.relay_count !== 1 ? 's' : ''}` : '';
  const stats = `<p style="font-size:.72rem;color:var(--text-muted);margin-bottom:12px">${data.total_infrastructure} infrastructure${relayNote} · ${data.total_clients} clients</p>`;

  let html = stats + data.roots.map(n => renderTopoNode(n, 0)).join('');

  if (data.unmanaged && data.unmanaged.length) {
    html += `<div style="margin-top:16px;padding-top:12px;border-top:1px solid var(--border)">
      <p style="font-size:.7rem;color:var(--text-muted);margin-bottom:6px">📍 Locally discovered · not visible via UniFi (${data.unmanaged.length})</p>`;
    html += data.unmanaged.map(c => {
      const typeIcon = (DEVICE_META[c.device_type] || DEVICE_META.UNKNOWN).icon;
      const label = esc(c.hostname || c.ip);
      const room = c.room ? `<span style="font-size:.65rem;color:var(--text-muted)">${esc(c.room)}</span>` : '';
      const vendor = (!c.room && c.vendor) ? `<span style="font-size:.65rem;color:var(--text-muted)">${esc(c.vendor.split(' ')[0])}</span>` : '';
      const status = c.online_status === 'offline' ? ' style="opacity:.45"' : '';
      return `<div class="topo-client"${status}>
        <span>${typeIcon}</span>
        <span class="topo-client-name">${label}</span>
        <span class="topo-ip">${esc(c.ip)}</span>
        ${room}${vendor}
      </div>`;
    }).join('');
    html += '</div>';
  }

  return html;
}

function renderTopoNode(node, depth) {
  const icon = INFRA_ICONS[node.type] || INFRA_ICONS.default;
  const indent = depth * 20;
  const stateDot = node.state ? '🟢' : '🔴';
  const isRelay = node.type === 'relay';
  const relayConn = isRelay
    ? (node.is_wired ? ' <span style="font-size:.65rem;color:var(--text-muted)">wired relay</span>'
                     : ` <span style="font-size:.65rem;color:var(--text-muted)">wireless relay${node.signal ? ` ${node.signal}dBm` : ''}</span>`)
    : '';
  const portBadge = !isRelay && node.uplink_port ? ` <span style="font-size:.65rem;color:var(--text-muted)">port ${node.uplink_port}</span>` : '';

  let html = `
    <div class="topo-node" style="padding-left:${indent}px">
      <span class="topo-icon">${icon}</span>
      <span class="topo-name">${esc(node.name)}</span>
      ${node.model ? `<span class="topo-model">${esc(node.model)}</span>` : ''}
      ${portBadge}${relayConn}
      <span class="topo-state">${stateDot}</span>
      ${node.ip ? `<span class="topo-ip">${esc(node.ip)}</span>` : ''}
      ${node.client_count ? `<span class="topo-clients">${node.client_count} clients</span>` : ''}
    </div>`;

  // Render connected clients
  if (node.clients && node.clients.length) {
    html += node.clients.map(c => {
      const connIcon = c.local_only ? '📍' : (c.is_wired ? '🔌' : '📶');
      const signal = c.signal ? ` <span style="font-size:.65rem;color:var(--text-muted)">${c.signal}dBm</span>` : '';
      const typeIcon = (DEVICE_META[c.device_type] || DEVICE_META.UNKNOWN).icon;
      const label = esc(c.hostname || c.ip);
      const room = c.room ? `<span style="font-size:.65rem;color:var(--text-muted)">${esc(c.room)}</span>` : '';
      const vendor = (!c.room && c.vendor) ? `<span style="font-size:.65rem;color:var(--text-muted)">${esc(c.vendor.split(' ')[0])}</span>` : '';
      const localBadge = c.local_only ? `<span style="font-size:.6rem;color:var(--text-muted);background:rgba(128,128,128,.12);border-radius:3px;padding:0 4px">local</span>` : '';
      return `<div class="topo-client" style="padding-left:${indent + 20}px">
        <span>${connIcon} ${typeIcon}</span>
        <span class="topo-client-name">${label}</span>
        <span class="topo-ip">${esc(c.ip)}</span>
        ${room}${vendor}${localBadge}${signal}
      </div>`;
    }).join('');
  }

  // Recurse into children (other switches/APs)
  if (node.children && node.children.length) {
    html += node.children.map(child => renderTopoNode(child, depth + 1)).join('');
  }

  return html;
}

function buildSignalDisplay(d) {
  const m = d.metadata || {};
  const conn = m.unifi_connection || '';
  const signal = m.unifi_signal;
  if (conn === 'wired') return '🔌 Wired';
  const ssid = conn.replace('wifi:', '');
  const bars = signal ? signalBars(signal) : '';
  return `${bars} WiFi${ssid ? ': ' + esc(ssid) : ''}${signal ? ` (${signal} dBm)` : ''}`;
}

function signalBars(rssi) {
  const strength = rssi > -50 ? 4 : rssi > -60 ? 3 : rssi > -70 ? 2 : 1;
  return `<span class="signal-bar">${[1,2,3,4].map(i =>
    `<span class="${i <= strength ? 'active' : ''}"></span>`).join('')}</span>`;
}

// ── Save drawer ───────────────────────────────────────────────────────────────

async function saveDrawer() {
  if (!drawerDeviceId) return;
  const name = document.getElementById('drawer-name-input').value.trim();
  const room = document.getElementById('drawer-room-input').value.trim();
  const notes = document.getElementById('drawer-notes').value.trim();

  try {
    await fetch(`/api/devices/${encodeURIComponent(drawerDeviceId)}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name: name || null, room: room || null, notes: notes || null }),
    });
    // SSE will push back the updated device state
    updateRoomSuggestions();
  } catch (e) {
    console.error('Save failed:', e);
  }
}

// ── Room suggestions ──────────────────────────────────────────────────────────

function updateRoomSuggestions() {
  const rooms = [...new Set(Object.values(devices).map(d => d.room).filter(Boolean))].sort();
  const dl = document.getElementById('room-suggestions');
  if (dl) dl.innerHTML = rooms.map(r => `<option value="${esc(r)}">`).join('');
}

// ── Actions ───────────────────────────────────────────────────────────────────

async function act(deviceId, action) {
  try {
    const res = await fetch(`/api/devices/${encodeURIComponent(deviceId)}/action`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action, params: {} }),
    });
    const data = await res.json();
    if (!data.success) console.warn('Action failed:', data.message);
  } catch (e) { console.error('Action error:', e); }
}

async function actParams(deviceId, action, params) {
  try {
    await fetch(`/api/devices/${encodeURIComponent(deviceId)}/action`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action, params }),
    });
  } catch (e) { console.error('Action error:', e); }
}

// ── Connection status ─────────────────────────────────────────────────────────

function setConnectionStatus(state) {
  const el = document.getElementById('connection-status');
  el.className = `badge badge--${state}`;
  el.textContent = state === 'connected' ? 'Live' : 'Reconnecting…';
}

// ── Helpers ───────────────────────────────────────────────────────────────────

function timeAgo(isoString) {
  const diff = Math.floor((Date.now() - new Date(isoString)) / 1000);
  if (diff < 5)   return 'just now';
  if (diff < 60)  return `${diff}s ago`;
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
  return `${Math.floor(diff / 86400)}d ago`;
}

function truncate(str, n) {
  return str && str.length > n ? str.slice(0, n) + '…' : str;
}

function esc(s) {
  return String(s ?? '')
    .replace(/&/g, '&amp;').replace(/</g, '&lt;')
    .replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

// ── Settings ──────────────────────────────────────────────────────────────────

let _appSettings = {};

async function loadAppSettings() {
  try {
    const r = await fetch('/api/settings');
    if (r.ok) _appSettings = await r.json();
  } catch (_) {}
  // Apply persisted theme immediately
  const theme = _appSettings['theme'] || localStorage.getItem('theme') || 'dark';
  applyTheme(theme);
}

function openSettings() {
  // Populate fields from cache
  const codeInput = document.getElementById('setting-tradfri-code');
  if (codeInput && _appSettings['tradfri_security_code']) {
    codeInput.value = _appSettings['tradfri_security_code'];
  }
  document.getElementById('settings-panel').classList.add('open');
  document.getElementById('settings-panel').setAttribute('aria-hidden', 'false');
  document.getElementById('settings-overlay').classList.add('open');
}

function closeSettings() {
  document.getElementById('settings-panel').classList.remove('open');
  document.getElementById('settings-panel').setAttribute('aria-hidden', 'true');
  document.getElementById('settings-overlay').classList.remove('open');
}

async function saveSetting(key, inputId) {
  const input = document.getElementById(inputId);
  const statusEl = document.getElementById(inputId + '-status');
  if (!input) return;
  const value = input.value.trim();
  try {
    const r = await fetch(`/api/settings/${encodeURIComponent(key)}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ value }),
    });
    if (r.ok) {
      _appSettings[key] = value;
      if (statusEl) { statusEl.style.color = 'var(--green)'; statusEl.textContent = '✓ Saved'; }
      setTimeout(() => { if (statusEl) statusEl.textContent = ''; }, 2000);
    } else {
      if (statusEl) { statusEl.style.color = 'var(--red)'; statusEl.textContent = '✗ Failed'; }
    }
  } catch (e) {
    if (statusEl) { statusEl.style.color = 'var(--red)'; statusEl.textContent = '✗ Error'; }
  }
}

function toggleVisible(inputId) {
  const el = document.getElementById(inputId);
  if (el) el.type = el.type === 'password' ? 'text' : 'password';
}

// ── Theme ─────────────────────────────────────────────────────────────────────

function setTheme(theme) {
  applyTheme(theme);
  localStorage.setItem('theme', theme);
  // Persist to server so it survives across devices
  fetch('/api/settings/theme', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ value: theme }),
  }).catch(() => {});
  _appSettings['theme'] = theme;
}

function applyTheme(theme) {
  document.body.classList.toggle('theme-light', theme === 'light');
  document.getElementById('theme-dark-btn')?.classList.toggle('active', theme !== 'light');
  document.getElementById('theme-light-btn')?.classList.toggle('active', theme === 'light');
}

// ── Keyboard shortcuts ────────────────────────────────────────────────────────

document.addEventListener('keydown', e => {
  if (e.key === 'Escape') { closeDrawer(); closeSettings(); closeTopology(); }
});

// ── Boot ──────────────────────────────────────────────────────────────────────

loadAppSettings();
connect();

fetch('/api/version').then(r => r.json()).then(d => {
  const el = document.getElementById('app-version');
  if (el && d.version) el.textContent = `v${d.version}`;
}).catch(() => {});
