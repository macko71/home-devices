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

// ── State ─────────────────────────────────────────────────────────────────────

const devices = {};   // keyed by device id

// ── SSE connection ────────────────────────────────────────────────────────────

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
    upsertDevice(d);
    renderCard(d);
    updateCounts();
  });

  es.addEventListener('ping', () => {});

  es.onerror = () => {
    setConnectionStatus('disconnected');
    es.close();
    setTimeout(connect, 3000);   // reconnect after 3s
  };
}

// ── Data management ───────────────────────────────────────────────────────────

function upsertDevice(d) {
  devices[d.id] = d;
}

// ── Rendering ─────────────────────────────────────────────────────────────────

function renderAll() {
  const grid = document.getElementById('device-grid');
  grid.innerHTML = '';
  const sorted = Object.values(devices).sort((a, b) => {
    const order = ['ROUTER', 'NAS', 'SONOS', 'TRADFRI_GATEWAY', 'CHROMECAST',
                   'APPLE_TV', 'TASMOTA', 'CAMERA', 'COMPUTER', 'PHONE', 'UNKNOWN'];
    const ai = order.indexOf(a.device_type), bi = order.indexOf(b.device_type);
    if (ai !== bi) return ai - bi;
    return a.name.localeCompare(b.name);
  });
  sorted.forEach(d => {
    const card = buildCard(d);
    grid.appendChild(card);
  });
  updateCounts();
  document.getElementById('empty-state').style.display =
    Object.keys(devices).length === 0 ? 'block' : 'none';
}

function renderCard(d) {
  const existing = document.getElementById(cardId(d));
  const card = buildCard(d);
  if (existing) {
    existing.replaceWith(card);
  } else {
    document.getElementById('device-grid').appendChild(card);
    document.getElementById('empty-state').style.display = 'none';
  }
}

function cardId(d) {
  return 'device-' + d.id.replace(/[^a-zA-Z0-9]/g, '-');
}

function buildCard(d) {
  const meta = DEVICE_META[d.device_type] || DEVICE_META.UNKNOWN;
  const statusCls = `status-dot--${d.online_status}`;
  const cardCls = d.online_status === 'offline' ? 'device-card--offline'
                : d.online_status === 'unknown'  ? 'device-card--unknown' : '';

  const card = document.createElement('div');
  card.className = `device-card ${cardCls}`;
  card.id = cardId(d);

  const lastSeen = d.last_seen
    ? `Last seen ${timeAgo(d.last_seen)}`
    : 'Never seen';

  card.innerHTML = `
    <div class="card-header">
      <div class="device-icon ${meta.cls}">${meta.icon}</div>
      <div class="card-title">
        <h3 title="${esc(d.name)}">${esc(d.name)}</h3>
        <div class="device-type">${meta.label}</div>
      </div>
      <div class="status-dot ${statusCls}" title="${d.online_status}"></div>
    </div>
    <div class="card-details">
      <div class="detail-row">
        <span class="detail-label">IP</span>
        <span class="detail-value">${esc(d.ip)}</span>
      </div>
      ${d.mac ? `<div class="detail-row">
        <span class="detail-label">MAC</span>
        <span class="detail-value">${esc(d.mac)}</span>
      </div>` : ''}
      ${d.hostname ? `<div class="detail-row">
        <span class="detail-label">Host</span>
        <span class="detail-value" style="max-width:160px;overflow:hidden;text-overflow:ellipsis">${esc(d.hostname)}</span>
      </div>` : ''}
    </div>
    ${metadataBlock(d)}
    ${actionsBlock(d)}
    <div class="last-seen">${lastSeen}</div>
  `;

  return card;
}

function metadataBlock(d) {
  const meta = d.metadata || {};
  const keys = Object.keys(meta).filter(k => k !== 'service_type');
  if (keys.length === 0) return '';
  const rows = keys.slice(0, 4).map(k =>
    `<div><span style="color:#94a3b8">${esc(k)}:</span> ${esc(String(meta[k]))}</div>`
  ).join('');
  return `<div class="card-metadata">${rows}</div>`;
}

function actionsBlock(d) {
  if (d.device_type === 'TASMOTA') {
    return `<div class="card-actions">
      <button class="btn btn--primary" onclick="sendAction('${esc(d.id)}','power_on')">On</button>
      <button class="btn btn--danger"  onclick="sendAction('${esc(d.id)}','power_off')">Off</button>
      <button class="btn"             onclick="sendAction('${esc(d.id)}','power_toggle')">Toggle</button>
    </div>`;
  }
  return '';
}

// ── Actions ───────────────────────────────────────────────────────────────────

async function sendAction(deviceId, action, params = {}) {
  try {
    const res = await fetch(`/api/devices/${encodeURIComponent(deviceId)}/action`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action, params }),
    });
    const data = await res.json();
    if (!data.success) console.warn('Action failed:', data.message);
  } catch (e) {
    console.error('Action error:', e);
  }
}

// ── Helpers ───────────────────────────────────────────────────────────────────

function setConnectionStatus(state) {
  const el = document.getElementById('connection-status');
  el.className = `badge badge--${state}`;
  el.textContent = state === 'connected' ? 'Live' : 'Reconnecting…';
}

function updateCounts() {
  const all = Object.values(devices);
  const online = all.filter(d => d.online_status === 'online').length;
  document.getElementById('device-counts').textContent =
    `${online} online / ${all.length} total`;
}

function timeAgo(isoString) {
  const diff = Math.floor((Date.now() - new Date(isoString)) / 1000);
  if (diff < 60) return `${diff}s ago`;
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
  return `${Math.floor(diff / 86400)}d ago`;
}

function esc(s) {
  return String(s)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

// ── Boot ──────────────────────────────────────────────────────────────────────

connect();
