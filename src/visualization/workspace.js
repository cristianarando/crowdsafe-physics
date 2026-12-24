/* CrowdSafe-Physics v0.3 — CAE Engine Client, Biomechanical 2D/2.5D Iso Renderer & Fundamental Diagram */
'use strict';

const byId = id => document.getElementById(id);
function escHtml(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}
let socket = null;
let reconnectDelay = 750;
let history = [];
let lastTime = -1;
let lastState = null;
let currentRunId = null;
let customRoom = null;
let presetsCache = { scenarios: [], physics: [], buildings: [] };
let recorded = [];
let replayMode = false;
let displayFrame = null;
let selectedAgentId = null;
let selectedEntity = null;
let hoveredAgentId = null;
let agentHistory = [];
let receiveHandlers = [];

// Gait animation phase map keyed by agent ID
const gaitMap = new Map();
const prevPosMap = new Map();

// Dual-projection Camera (2D Plan pan/zoom + 2.5D Iso orbit yaw/pitch)
const camera = {
  mode: '2d', // '2d' | 'iso'
  zoom: 1.0,
  panX: 0.0,
  panY: 0.0,
  yaw: 0.62,   // radians (~35 deg isometric angle)
  pitch: 0.58, // radians (~33 deg elevation)
  dragging: false,
  orbiting: false,
  startX: 0,
  startY: 0,
  moved: false,
};

const EXIT_PALETTE = ['#10b981', '#3b82f6', '#f59e0b', '#a855f7', '#ec4899', '#06b6d4'];

function isLightTheme() {
  return document.documentElement.getAttribute('data-theme') === 'light';
}

function themeToken(name) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

function notify(message, duration = 4500) {
  const toast = byId('studio-toast');
  const msg = byId('toast-message');
  if (!toast || !msg) return;
  msg.textContent = String(message).length > 320 ? String(message).slice(0, 320) + '…' : String(message);
  toast.hidden = false;
  clearTimeout(notify._timer);
  notify._timer = setTimeout(() => { toast.hidden = true; }, duration);
}

function downloadJSON(name, value) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(value, null, 2)], { type: 'application/json' }));
  const a = document.createElement('a'); a.href = url; a.download = name; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function downloadText(name, text, mime = 'text/csv') {
  const url = URL.createObjectURL(new Blob([text], { type: mime }));
  const a = document.createElement('a'); a.href = url; a.download = name; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function controls() {
  const room = customRoom ? { ...customRoom, spawn_distribution: byId('spawn-dist')?.value || customRoom.spawn_distribution || 'lattice' } : null;
  if (!room && byId('spawn-dist')?.value === 'poisson') {
    const ew = +byId('exit').value;
    const pil = byId('pillar').checked ? [{ x: 6.0, y: 4.45, radius: 0.45 }] : [];
    return { ...baseControls(), room: { width: 8.0, height: 8.0, exit_width: ew, pillars: pil, interior_segments: [], exits: [], spawn: null, spawn_distribution: 'poisson' } };
  }
  return { ...baseControls(), room };
}

function baseControls() {
  return {
    speed: +byId('speed').value,
    crowd: Math.round(+byId('crowd').value || 40),
    exit_width: +byId('exit').value,
    pillar: byId('pillar').checked,
    seed: Math.round(+byId('seed').value || 0),
    duration: +byId('duration').value,
    dt: +byId('dt').value,
    method: byId('method').value,
    speed_spread: +byId('speed-spread').value,
    pre_movement_max: +byId('start-delay').value,
    radius: +byId('body-radius').value,
    radius_spread: +byId('radius-spread').value,
    group_size: Math.round(+byId('group-size').value || 1),
    cohesion: +byId('cohesion').value,
    congestion_weight: +byId('queue-weight').value,
    movement_model: byId('movement-model').value,
    mass: +byId('phys-mass').value,
    tau: +byId('phys-tau').value,
    A: +byId('phys-A').value,
    B: +byId('phys-B').value,
    k: +byId('phys-k').value,
    kappa: +byId('phys-kappa').value,
    anisotropy_lambda: +byId('phys-lambda').value,
    risk_threshold: +byId('phys-risk').value,
  };
}

function applyControlsToDOM(c) {
  if (!c) return;
  const map = {
    speed: 'speed', crowd: 'crowd', exit_width: 'exit', seed: 'seed',
    duration: 'duration', dt: 'dt', method: 'method',
    speed_spread: 'speed-spread', pre_movement_max: 'start-delay',
    radius: 'body-radius', radius_spread: 'radius-spread',
    group_size: 'group-size', cohesion: 'cohesion', congestion_weight: 'queue-weight',
    movement_model: 'movement-model', mass: 'phys-mass', tau: 'phys-tau',
    A: 'phys-A', B: 'phys-B', k: 'phys-k', kappa: 'phys-kappa',
    anisotropy_lambda: 'phys-lambda', risk_threshold: 'phys-risk',
  };
  for (const [k, id] of Object.entries(map)) {
    const el = byId(id);
    if (el && c[k] !== undefined && c[k] !== null) el.value = c[k];
  }
  if (c.pillar !== undefined && byId('pillar')) byId('pillar').checked = Boolean(c.pillar);
  if ('room' in c) {
    customRoom = c.room ? structuredClone(c.room) : null;
    if (byId('spawn-dist')) byId('spawn-dist').value = c.room?.spawn_distribution || 'lattice';
  }
}

function send(action, extra = {}) {
  if (socket && socket.readyState === WebSocket.OPEN) {
    if (action === 'speed') {
      socket.send(JSON.stringify({ action: 'speed', steps_per_tick: +extra.steps_per_tick || +byId('sim-speed').value }));
    } else if (action === 'view_options') {
      socket.send(JSON.stringify({ action: 'view_options', ...extra }));
    } else {
      socket.send(JSON.stringify({ action, controls: extra.controls ?? controls() }));
    }
  }
}

function setConnection(mode, text) {
  const badge = byId('connection');
  if (badge) {
    badge.className = 'cae-conn ' + mode;
    const lbl = badge.querySelector('.status-text');
    if (lbl) lbl.textContent = text;
  }
  const connected = mode === 'online';
  for (const id of ['play', 'pause', 'reset', 'step-btn', 'random-seed-btn', 'speed', 'crowd', 'exit', 'pillar', 'sim-speed']) {
    const el = byId(id);
    if (el) el.disabled = !connected;
  }
  if (connected && lastState) updateButtons(lastState);
}

function updateButtons(state) {
  const connected = socket && socket.readyState === WebSocket.OPEN;
  byId('play').disabled = !connected || state.playing || state.done;
  byId('pause').disabled = !connected || !state.playing;
  byId('step-btn').disabled = !connected || state.playing || state.done;
  byId('reset').disabled = !connected;
  byId('random-seed-btn').disabled = !connected;
  const hasCustom = customRoom !== null;
  byId('exit').disabled = !connected || hasCustom;
  byId('pillar').disabled = !connected || hasCustom;
}

function connect() {
  clearTimeout(reconnectTimer);
  setConnection('', 'Connecting…');
  const scheme = location.protocol === 'https:' ? 'wss' : 'ws';
  socket = new WebSocket(`${scheme}://${location.host}/ws`);
  socket.onopen = () => { reconnectDelay = 750; setConnection('online', 'Ready'); };
  socket.onerror = () => {};
  socket.onclose = () => {
    setConnection('offline', 'Offline');
    byId('run-state').textContent = 'OFFLINE';
    reconnectTimer = setTimeout(connect, reconnectDelay);
    reconnectDelay = Math.min(8000, reconnectDelay * 1.7);
  };
  socket.onmessage = receive;
}

async function loadPresets() {
  try {
    const res = await fetch('/api/presets');
    if (!res.ok) return;
    presetsCache = await res.json();
    const hp = byId('header-preset'), ep = byId('editor-preset'), pp = byId('physics-preset');
    if (hp) {
      hp.replaceChildren(new Option('Scenario preset…', ''));
      for (const s of presetsCache.scenarios) hp.append(new Option(`${s.title} [${s.category}]`, s.id));
    }
    if (ep) {
      ep.replaceChildren(new Option('Load template…', ''));
      for (const s of presetsCache.scenarios) ep.append(new Option(s.title, s.id));
    }
    if (pp) {
      pp.replaceChildren(new Option('Custom', ''));
      for (const p of presetsCache.physics) pp.append(new Option(p.title, p.id));
    }
    if (typeof window.onPresetsLoaded === 'function') window.onPresetsLoaded(presetsCache);
  } catch {}
}

function loadScenarioPreset(presetId) {
  const preset = presetsCache.scenarios.find(p => p.id === presetId);
  if (!preset) return;
  applyControlsToDOM(preset.controls);
  camera.zoom = 1.0; camera.panX = 0; camera.panY = 0;
  updateZoomReadout();
  send('reset', { controls: controls() });
  notify(`Loaded preset: ${preset.title}`);
}

function fitCanvasDPI(canvas) {
  const rect = canvas.getBoundingClientRect();
  if (!rect.width || !rect.height) return { w: canvas.width, h: canvas.height, dpr: 1 };
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  const w = Math.max(1, Math.round(rect.width * dpr));
  const h = Math.max(1, Math.round(rect.height * dpr));
  if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
  return { w: rect.width, h: rect.height, dpr };
}

function exitEndpoints(e, r) {
  const lo = e.center - e.width / 2, hi = e.center + e.width / 2;
  return e.side === 'left' ? [[0, lo], [0, hi]]
    : e.side === 'right' ? [[r.width, lo], [r.width, hi]]
    : e.side === 'top' ? [[lo, r.height], [hi, r.height]]
    : [[lo, 0], [hi, 0]];
}

function interpolateStops(t, stops) {
  const tc = Math.max(0, Math.min(1, t));
  for (let i = 0; i < stops.length - 1; i++) {
    if (tc <= stops[i + 1][0]) {
      const u = (tc - stops[i][0]) / (stops[i + 1][0] - stops[i][0]);
      const a = stops[i][1], b = stops[i + 1][1];
      return [
        Math.round(a[0] + u * (b[0] - a[0])),
        Math.round(a[1] + u * (b[1] - a[1])),
        Math.round(a[2] + u * (b[2] - a[2])),
      ];
    }
  }
  return stops.at(-1)[1];
}

const VIRIDIS_STOPS = [
  [0.0, [68, 1, 84]],
  [0.25, [59, 82, 139]],
  [0.5, [33, 145, 140]],
  [0.75, [94, 201, 98]],
  [1.0, [253, 231, 37]],
];

const CIVIDIS_STOPS = [
  [0.0, [0, 34, 78]],
  [0.25, [44, 76, 112]],
  [0.5, [104, 113, 118]],
  [0.75, [175, 158, 92]],
  [1.0, [254, 232, 56]],
];

// Perceptual engineering scalar color mapping (returns [r, g, b])
function scalarRGB(value, metric, state) {
  const ref = state?.config?.physics?.risk_threshold ?? 1600;
  const palette = byId('color-palette')?.value || 'standard';
  let t = 0;
  if (metric === 'load') {
    t = Math.max(0, Math.min(1, value / (ref * 3.0)));
    if (palette === 'viridis') return interpolateStops(t, VIRIDIS_STOPS);
    if (palette === 'cividis') return interpolateStops(t, CIVIDIS_STOPS);
    return interpolateStops(t, [
      [0.0, [46, 125, 168]],
      [0.25, [48, 165, 148]],
      [0.52, [217, 164, 52]],
      [0.78, [222, 96, 48]],
      [1.0, [196, 42, 54]],
    ]);
  }
  if (metric === 'speed') {
    const v0 = Math.max(0.1, state?.config?.desired_speed ?? 5.0);
    t = Math.max(0, Math.min(1, value / v0));
    if (palette === 'viridis') return interpolateStops(t, VIRIDIS_STOPS);
    if (palette === 'cividis') return interpolateStops(t, CIVIDIS_STOPS);
    return interpolateStops(t, [
      [0.0, [196, 52, 62]],
      [0.45, [224, 158, 48]],
      [0.8, [68, 168, 178]],
      [1.0, [52, 130, 212]],
    ]);
  }
  if (metric === 'voronoi') {
    t = Math.max(0, Math.min(1, value / 4.0));
    if (palette === 'viridis') return interpolateStops(t, VIRIDIS_STOPS);
    if (palette === 'cividis') return interpolateStops(t, CIVIDIS_STOPS);
    return interpolateStops(t, [
      [0.0, [68, 92, 148]],
      [0.33, [46, 148, 138]],
      [0.66, [186, 180, 56]],
      [1.0, [214, 72, 54]],
    ]);
  }
  const hex = EXIT_PALETTE[Math.abs(Math.round(value)) % EXIT_PALETTE.length];
  return [parseInt(hex.slice(1, 3), 16), parseInt(hex.slice(3, 5), 16), parseInt(hex.slice(5, 7), 16)];
}

function rgbStr(rgb, a = 1) {
  return a >= 1 ? `rgb(${rgb[0]},${rgb[1]},${rgb[2]})` : `rgba(${rgb[0]},${rgb[1]},${rgb[2]},${a})`;
}

function shadeRGB(rgb, f) {
  return [Math.max(0, Math.min(255, Math.round(rgb[0] * f))), Math.max(0, Math.min(255, Math.round(rgb[1] * f))), Math.max(0, Math.min(255, Math.round(rgb[2] * f)))];
}

function drawColorbar() {
  const c = byId('colorbar-canvas');
  if (!c) return;
  const { w, h, dpr } = fitCanvasDPI(c);
  const ctx = c.getContext('2d');
  ctx.save(); ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, w, h);

  const metric = byId('color-metric')?.value || 'load';
  const light = isLightTheme();
  const barW = 11, barX = w - barW - 4, topY = 18, botY = h - 10, barH = Math.max(40, botY - topY);

  // Label header
  ctx.fillStyle = light ? '#1b222c' : '#cbd5e1';
  ctx.font = 'bold 9.5px ui-monospace, Consolas, monospace';
  ctx.textAlign = 'right';
  const unit = metric === 'load' ? 'P (N/m)' : metric === 'speed' ? '|v|/v₀' : metric === 'voronoi' ? 'ρ (p/m²)' : 'ID';
  ctx.fillText(unit, w - 3, 11);

  const ref = lastState?.config?.physics?.risk_threshold ?? 1600;
  const maxVal = metric === 'load' ? ref * 3.0 : metric === 'speed' ? (lastState?.config?.desired_speed ?? 5.0) : metric === 'voronoi' ? 4.0 : 5;
  for (let py = 0; py < barH; py++) {
    const frac = 1 - py / Math.max(1, barH - 1);
    const rgb = scalarRGB(frac * maxVal, metric, lastState);
    ctx.fillStyle = rgbStr(rgb);
    ctx.fillRect(barX, topY + py, barW, 1.5);
  }
  ctx.strokeStyle = light ? '#6c7684' : '#64748b';
  ctx.lineWidth = 1;
  ctx.strokeRect(barX, topY, barW, barH);

  // Ticks
  ctx.font = '9px ui-monospace, Consolas, monospace';
  ctx.fillStyle = light ? '#334155' : '#b8c4d4';
  const ticks = 4;
  for (let i = 0; i <= ticks; i++) {
    const f = i / ticks;
    const ty = botY - f * barH;
    const val = f * maxVal;
    ctx.beginPath(); ctx.moveTo(barX - 3, ty); ctx.lineTo(barX, ty); ctx.stroke();
    ctx.fillText(val >= 100 ? val.toFixed(0) : val.toFixed(1), barX - 5, ty + 3);
  }
  ctx.restore();
}

function updateGaitPhases(state) {
  const ids = state.ids || [];
  const positions = state.positions || [];
  for (let i = 0; i < ids.length; i++) {
    const id = ids[i], p = positions[i];
    const prev = prevPosMap.get(id);
    if (prev) {
      const ds = Math.hypot(p[0] - prev[0], p[1] - prev[1]);
      if (ds > 0.001 && ds < 1.5) gaitMap.set(id, (gaitMap.get(id) || 0) + ds * 5.2);
    } else if (!gaitMap.has(id)) {
      gaitMap.set(id, (id * 1.37) % (Math.PI * 2));
    }
    prevPosMap.set(id, [p[0], p[1]]);
  }
}

// ---------- PROJECTIONS ----------
function roomTransform2D(w, h, room, cam = camera) {
  const padL = 72, padR = 128, padT = 32, padB = 34;
  const availW = Math.max(40, w - padL - padR);
  const availH = Math.max(40, h - padT - padB);
  const scale = Math.min(availW / room.width, availH / room.height) * cam.zoom;
  const ox = padL + (availW - room.width * scale) / 2 + cam.panX;
  const oy = padT + (availH + room.height * scale) / 2 + cam.panY;
  return { scale, point: (x, y) => [ox + x * scale, oy - y * scale], inv: (px, py) => [(px - ox) / scale, (oy - py) / scale] };
}

function isoProjector(w, h, room, cam = camera) {
  const cx = room.width / 2, cy = room.height / 2;
  const cosY = Math.cos(cam.yaw), sinY = Math.sin(cam.yaw);
  const cosP = Math.cos(cam.pitch), sinP = Math.sin(cam.pitch);
  const diag = Math.hypot(room.width, room.height);
  const scale = (Math.min(w - 110, h - 80) / Math.max(diag * 0.85, 4)) * cam.zoom;
  const sx0 = (w - 40) / 2 + cam.panX;
  const sy0 = h * 0.56 + cam.panY;
  return {
    scale,
    project: (x, y, z = 0) => {
      const dx = x - cx, dy = y - cy;
      const rx = dx * cosY - dy * sinY;
      const ry = dx * sinY + dy * cosY;
      return [sx0 + rx * scale, sy0 + ry * sinP * scale - z * cosP * scale, ry];
    },
  };
}

// ---------- 2D ANATOMICAL TOP-DOWN AVATAR (Two-Tone Head, Bi-Deltoid Torso, Animated Gait) ----------
function drawAnatomicalAgent2D(ctx, px, py, rPx, angle, jacketRGB, gait, speed, style, opts) {
  const { isSelected, isHovered, isArch, isWaiting, isHighLoad, light } = opts;
  ctx.save();
  ctx.translate(px, py);

  // Status rings (flat technical style — no cheesy glowing blobs!)
  if (isSelected) {
    ctx.strokeStyle = '#38bdf8'; ctx.lineWidth = 2;
    ctx.beginPath(); ctx.arc(0, 0, rPx * 1.42, 0, Math.PI * 2); ctx.stroke();
  } else if (isArch) {
    ctx.strokeStyle = '#d97706'; ctx.lineWidth = 1.8; ctx.setLineDash([4, 2]);
    ctx.beginPath(); ctx.arc(0, 0, rPx * 1.28, 0, Math.PI * 2); ctx.stroke(); ctx.setLineDash([]);
  } else if (isHighLoad) {
    ctx.strokeStyle = 'rgba(239, 68, 68, 0.78)'; ctx.lineWidth = 1.4;
    ctx.beginPath(); ctx.arc(0, 0, rPx * 1.18, 0, Math.PI * 2); ctx.stroke();
  }
  if (isWaiting) {
    ctx.strokeStyle = '#94a3b8'; ctx.lineWidth = 1.2; ctx.setLineDash([2, 2]);
    ctx.beginPath(); ctx.arc(0, 0, rPx * 1.12, 0, Math.PI * 2); ctx.stroke(); ctx.setLineDash([]);
  }
  if (style === 'voronoi_dem' || isSelected || isHovered) {
    ctx.strokeStyle = light ? 'rgba(30,41,59,0.38)' : 'rgba(203,213,225,0.35)';
    ctx.lineWidth = 0.9; ctx.setLineDash([2, 2]);
    ctx.beginPath(); ctx.arc(0, 0, rPx, 0, Math.PI * 2); ctx.stroke(); ctx.setLineDash([]);
  }

  ctx.rotate(angle);

  if (style === 'anatomical' && rPx >= 5.0) {
    // 1. Subtle floor drop shadow (offset toward bottom-right)
    ctx.fillStyle = light ? 'rgba(15, 23, 42, 0.16)' : 'rgba(0, 0, 0, 0.42)';
    ctx.beginPath();
    ctx.ellipse(rPx * 0.10, rPx * 0.14, rPx * 0.62, rPx * 0.98, 0, 0, Math.PI * 2);
    ctx.fill();

    // 2. Animated footwear / stride tips (visible when moving)
    const stride = speed > 0.12 ? Math.sin(gait) * rPx * 0.34 : 0;
    if (Math.abs(stride) > 0.4) {
      ctx.fillStyle = light ? '#334155' : '#181e27';
      ctx.beginPath(); ctx.ellipse(stride + rPx * 0.16, -rPx * 0.34, rPx * 0.24, rPx * 0.12, 0, 0, Math.PI * 2); ctx.fill();
      ctx.beginPath(); ctx.ellipse(-stride + rPx * 0.16, rPx * 0.34, rPx * 0.24, rPx * 0.12, 0, 0, Math.PI * 2); ctx.fill();
    }

    // 3. Sculpted bi-deltoid jacket/shoulders (curved anterior chest + tapered back)
    const sh = rPx * 0.98;
    const ch = rPx * 0.56;
    const bk = rPx * 0.42;
    const torsoGrad = ctx.createLinearGradient(-bk, -sh, ch, sh);
    torsoGrad.addColorStop(0, rgbStr(shadeRGB(jacketRGB, 1.18)));
    torsoGrad.addColorStop(0.55, rgbStr(jacketRGB));
    torsoGrad.addColorStop(1, rgbStr(shadeRGB(jacketRGB, 0.72)));

    ctx.fillStyle = torsoGrad;
    ctx.strokeStyle = light ? '#1e293b' : '#0a0d12';
    ctx.lineWidth = Math.max(0.8, rPx * 0.06);
    ctx.beginPath();
    ctx.moveTo(ch * 0.48, -sh * 0.76);
    ctx.bezierCurveTo(ch * 1.12, -sh * 0.38, ch * 1.12, sh * 0.38, ch * 0.48, sh * 0.76); // chest & shoulders
    ctx.quadraticCurveTo(0, sh * 1.08, -bk * 0.72, sh * 0.74); // right deltoid/arm
    ctx.quadraticCurveTo(-bk * 1.08, 0, -bk * 0.72, -sh * 0.74); // tapered back
    ctx.quadraticCurveTo(0, -sh * 1.08, ch * 0.48, -sh * 0.76); // left deltoid/arm
    ctx.closePath();
    ctx.fill();
    ctx.stroke();

    // Subtle collar/shoulder seam detail
    ctx.strokeStyle = 'rgba(255,255,255,0.22)';
    ctx.lineWidth = Math.max(0.6, rPx * 0.045);
    ctx.beginPath();
    ctx.arc(rPx * 0.02, 0, sh * 0.52, -1.25, 1.25);
    ctx.stroke();

    // Slight arm-swing cuffs at shoulder tips
    const armShift = speed > 0.12 ? -Math.sin(gait) * rPx * 0.18 : 0;
    ctx.fillStyle = rgbStr(shadeRGB(jacketRGB, 0.85));
    ctx.beginPath(); ctx.ellipse(armShift + rPx * 0.15, -sh * 0.78, rPx * 0.22, rPx * 0.17, 0.15, 0, Math.PI * 2); ctx.fill();
    ctx.beginPath(); ctx.ellipse(-armShift + rPx * 0.15, sh * 0.78, rPx * 0.22, rPx * 0.17, -0.15, 0, Math.PI * 2); ctx.fill();

    // 4. Contrasting two-tone human head/hair crown (reads immediately as a person from above!)
    const headR = rPx * 0.36;
    const hx = rPx * 0.12;
    // Anterior face/nose peek in neutral skin tone
    ctx.fillStyle = '#d8b499';
    ctx.beginPath();
    ctx.arc(hx + headR * 0.26, 0, headR * 0.78, -0.85, 0.85);
    ctx.fill();
    // Hair/crown sphere with specular highlight
    const hairGrad = ctx.createRadialGradient(hx - headR * 0.2, -headR * 0.22, headR * 0.1, hx, 0, headR);
    hairGrad.addColorStop(0, '#4a5568');
    hairGrad.addColorStop(0.6, '#232a36');
    hairGrad.addColorStop(1, '#11151d');
    ctx.fillStyle = hairGrad;
    ctx.beginPath(); ctx.arc(hx, 0, headR, 0, Math.PI * 2); ctx.fill();
    ctx.strokeStyle = light ? '#0f172a' : '#090c10';
    ctx.lineWidth = Math.max(0.6, rPx * 0.045);
    ctx.stroke();
  } else if (style === 'minimal') {
    const mr = Math.max(2.6, rPx * 0.56);
    ctx.fillStyle = rgbStr(jacketRGB);
    ctx.beginPath(); ctx.arc(0, 0, mr, 0, Math.PI * 2); ctx.fill();
    ctx.strokeStyle = light ? '#0f172a' : '#e2e8f0'; ctx.lineWidth = 1.1;
    ctx.beginPath(); ctx.moveTo(0, 0); ctx.lineTo(mr * 1.55, 0); ctx.stroke();
  } else {
    // DEM Disc / Voronoi+DEM
    ctx.fillStyle = rgbStr(jacketRGB, 0.88);
    ctx.strokeStyle = light ? '#1e293b' : '#090c10';
    ctx.lineWidth = Math.max(0.8, rPx * 0.055);
    ctx.beginPath(); ctx.arc(0, 0, rPx * (style === 'voronoi_dem' ? 0.82 : 1.0), 0, Math.PI * 2); ctx.fill(); ctx.stroke();
    ctx.strokeStyle = 'rgba(255,255,255,0.72)'; ctx.lineWidth = 1.1;
    ctx.beginPath(); ctx.moveTo(0, 0); ctx.lineTo(rPx * 0.72, 0); ctx.stroke();
  }

  ctx.restore();
}

// ---------- 2.5D ISOMETRIC EXTRUDED RENDERER (Pathfinder / MassMotion style) ----------
function renderIsoScene(ctx, w, h, state, opts) {
  const light = isLightTheme();
  const room = state.room;
  const { scale, project } = isoProjector(w, h, room, opts.camera || camera);
  const metric = opts.metric || 'load';
  const style = opts.style || 'anatomical';
  const showVor = opts.voronoi;
  const showForces = opts.forces;
  const showGates = opts.gates;
  const showVel = opts.velocity;
  const archSet = new Set(state.arch_members || []);

  // Background
  ctx.fillStyle = light ? '#eef1f6' : '#0c0f13';
  ctx.fillRect(0, 0, w, h);

  // Floorplate quad
  const c00 = project(0, 0, 0), c10 = project(room.width, 0, 0), c11 = project(room.width, room.height, 0), c01 = project(0, room.height, 0);
  ctx.fillStyle = light ? '#dde2ea' : '#151920';
  ctx.beginPath(); ctx.moveTo(c00[0], c00[1]); ctx.lineTo(c10[0], c10[1]); ctx.lineTo(c11[0], c11[1]); ctx.lineTo(c01[0], c01[1]); ctx.closePath(); ctx.fill();
  ctx.strokeStyle = light ? '#94a3b8' : '#2a323e'; ctx.lineWidth = 1.2; ctx.stroke();

  // Floor metric grid
  ctx.strokeStyle = light ? 'rgba(71,85,105,0.18)' : 'rgba(148,163,184,0.12)';
  ctx.lineWidth = 0.8;
  for (let x = 0; x <= room.width + 1e-6; x += 1) {
    const a = project(x, 0, 0), b = project(x, room.height, 0);
    ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); ctx.stroke();
  }
  for (let y = 0; y <= room.height + 1e-6; y += 1) {
    const a = project(0, y, 0), b = project(room.width, y, 0);
    ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); ctx.stroke();
  }

  // Optional Voronoi polygons on floor
  if ((showVor || style === 'voronoi_dem') && state.voronoi_cells?.length) {
    state.voronoi_cells.forEach((poly, i) => {
      if (!poly || poly.length < 3) return;
      const rgb = scalarRGB(state.voronoi_density?.[i] ?? 0, 'voronoi', state);
      ctx.fillStyle = rgbStr(rgb, 0.24);
      ctx.strokeStyle = rgbStr(rgb, 0.65);
      ctx.lineWidth = 0.8;
      ctx.beginPath();
      poly.forEach((pt, k) => {
        const p = project(pt[0], pt[1], 0.01);
        if (k === 0) ctx.moveTo(p[0], p[1]); else ctx.lineTo(p[0], p[1]);
      });
      ctx.closePath(); ctx.fill(); ctx.stroke();
    });
  }

  // Measurement Areas & Gates on floor
  if (showGates) {
    for (const a of (state.areas || [])) {
      const p0 = project(a.x, a.y, 0.01), p1 = project(a.x + a.width, a.y, 0.01), p2 = project(a.x + a.width, a.y + a.height, 0.01), p3 = project(a.x, a.y + a.height, 0.01);
      ctx.fillStyle = 'rgba(217,119,6,0.08)'; ctx.strokeStyle = '#d97706'; ctx.lineWidth = 1.2; ctx.setLineDash([4, 3]);
      ctx.beginPath(); ctx.moveTo(p0[0], p0[1]); ctx.lineTo(p1[0], p1[1]); ctx.lineTo(p2[0], p2[1]); ctx.lineTo(p3[0], p3[1]); ctx.closePath(); ctx.fill(); ctx.stroke(); ctx.setLineDash([]);
    }
    for (const g of (state.gates || [])) {
      const p0 = project(g.x1, g.y1, 0.02), p1 = project(g.x2, g.y2, 0.02);
      ctx.strokeStyle = '#06b6d4'; ctx.lineWidth = 2; ctx.setLineDash([5, 3]);
      ctx.beginPath(); ctx.moveTo(p0[0], p0[1]); ctx.lineTo(p1[0], p1[1]); ctx.stroke(); ctx.setLineDash([]);
    }
  }

  // Collect depth-sorted drawables: walls, pillars, exits, agents
  const drawables = [];
  const segs = state.wall_segments || [];
  const camCenterDepth = 0.0;
  for (const s of segs) {
    const mx = (s[0][0] + s[1][0]) / 2, my = (s[0][1] + s[1][1]) / 2;
    const depth = project(mx, my, 0)[2];
    const isFront = depth > camCenterDepth + 1.0;
    const wallH = isFront ? 0.36 : 2.1; // Cutaway front walls for unobstructed crowd view!
    drawables.push({ depth, draw: () => {
      const b0 = project(s[0][0], s[0][1], 0), b1 = project(s[1][0], s[1][1], 0);
      const t0 = project(s[0][0], s[0][1], wallH), t1 = project(s[1][0], s[1][1], wallH);
      ctx.fillStyle = light ? (isFront ? 'rgba(148,163,184,0.68)' : 'rgba(100,116,139,0.72)') : (isFront ? 'rgba(54,64,78,0.62)' : 'rgba(52,62,76,0.82)');
      ctx.strokeStyle = light ? '#334155' : '#64748b';
      ctx.lineWidth = 1.0;
      ctx.beginPath(); ctx.moveTo(b0[0], b0[1]); ctx.lineTo(b1[0], b1[1]); ctx.lineTo(t1[0], t1[1]); ctx.lineTo(t0[0], t0[1]); ctx.closePath(); ctx.fill(); ctx.stroke();
      if (isFront) {
        // Subtle architectural glass top outline
        const g0 = project(s[0][0], s[0][1], 2.1), g1 = project(s[1][0], s[1][1], 2.1);
        ctx.strokeStyle = light ? 'rgba(100,116,139,0.22)' : 'rgba(148,163,184,0.16)';
        ctx.setLineDash([3, 3]); ctx.beginPath(); ctx.moveTo(g0[0], g0[1]); ctx.lineTo(g1[0], g1[1]); ctx.stroke(); ctx.setLineDash([]);
      }
    }});
  }

  // Exit threshold bars
  const openings = room.exits?.length ? room.exits : [{ side: 'right', center: room.height / 2, width: room.exit_width }];
  openings.forEach((e, idx) => {
    const [a, b] = exitEndpoints(e, room);
    const p0 = project(a[0], a[1], 0.02), p1 = project(b[0], b[1], 0.02);
    const t0 = project(a[0], a[1], 2.1), t1 = project(b[0], b[1], 2.1);
    drawables.push({ depth: project((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, 0)[2], draw: () => {
      ctx.fillStyle = 'rgba(16, 185, 129, 0.20)'; ctx.strokeStyle = '#10b981'; ctx.lineWidth = 2.5;
      ctx.beginPath(); ctx.moveTo(p0[0], p0[1]); ctx.lineTo(p1[0], p1[1]); ctx.stroke();
      ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(p0[0], p0[1]); ctx.lineTo(t0[0], t0[1]); ctx.lineTo(t1[0], t1[1]); ctx.lineTo(p1[0], p1[1]); ctx.closePath(); ctx.fill(); ctx.stroke();
      const mx = (t0[0] + t1[0]) / 2, my = (t0[1] + t1[1]) / 2 - 4;
      ctx.fillStyle = '#34d399'; ctx.font = 'bold 9.5px ui-monospace, Consolas, monospace'; ctx.textAlign = 'center';
      ctx.fillText(`E${idx + 1} (${state.exit_counts?.[idx] ?? 0})`, mx, my);
    }});
  });

  // 3D Pillars (cylinders)
  for (const pl of (room.pillars || [])) {
    const bot = project(pl.x, pl.y, 0), top = project(pl.x, pl.y, 2.15);
    drawables.push({ depth: bot[2], draw: () => {
      const rx = pl.radius * scale, ry = pl.radius * scale * Math.sin(camera.pitch);
      const grad = ctx.createLinearGradient(bot[0] - rx, 0, bot[0] + rx, 0);
      grad.addColorStop(0, light ? '#cbd5e1' : '#475569');
      grad.addColorStop(0.5, light ? '#94a3b8' : '#334155');
      grad.addColorStop(1, light ? '#64748b' : '#1e293b');
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.ellipse(top[0], top[1], rx, ry, 0, Math.PI, Math.PI * 2);
      ctx.lineTo(bot[0] + rx, bot[1]);
      ctx.ellipse(bot[0], bot[1], rx, ry, 0, 0, Math.PI);
      ctx.closePath(); ctx.fill();
      ctx.fillStyle = light ? '#cbd5e1' : '#4b5563';
      ctx.strokeStyle = light ? '#475569' : '#94a3b8'; ctx.lineWidth = 1;
      ctx.beginPath(); ctx.ellipse(top[0], top[1], rx, ry, 0, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
    }});
  }

  // Contact force chains on floor plane
  if (showForces && state.contacts?.length) {
    for (const [i, j, load] of state.contacts) {
      if (i >= state.positions.length || j >= state.positions.length) continue;
      const p1 = project(state.positions[i][0], state.positions[i][1], 0.15);
      const p2 = project(state.positions[j][0], state.positions[j][1], 0.15);
      ctx.strokeStyle = load > 2000 ? '#ef4444' : '#38bdf8';
      ctx.lineWidth = Math.min(4, 0.8 + load / 2800);
      ctx.beginPath(); ctx.moveTo(p1[0], p1[1]); ctx.lineTo(p2[0], p2[1]); ctx.stroke();
    }
  }

  // Depth-sorted 3D articulated volumetric humans (~1.72 m tall)
  const pos = state.positions || [], vel = state.velocities || [], ids = state.ids || [], rads = state.radii || [];
  const press = state.pressure || [], vdens = state.voronoi_density || [], ea = state.exit_assignments || [];
  const gs = state.config?.group_size ?? 1;
  for (let i = 0; i < pos.length; i++) {
    const p = pos[i], v = vel[i] || [0, 0], spd = Math.hypot(v[0], v[1]);
    const val = metric === 'speed' ? spd : metric === 'voronoi' ? (vdens[i] ?? 0) : metric === 'exit' ? (gs > 1 ? Math.floor(ids[i] / gs) : (ea[i] ?? 0)) : (press[i] ?? 0);
    const rgb = scalarRGB(val, metric, state);
    const foot = project(p[0], p[1], 0);
    const isSel = ids[i] === selectedAgentId, isArch = archSet.has(ids[i]);
    drawables.push({ depth: foot[2], draw: () => {
      const hUnit = scale;
      const r = rads[i] ?? 0.28;
      const bodyW = Math.max(3, r * hUnit * 1.15);
      const gait = gaitMap.get(ids[i]) || 0;
      const swing = spd > 0.12 ? Math.sin(gait) * 0.22 : 0;

      // Ground contact shadow
      ctx.fillStyle = light ? 'rgba(15,23,42,0.22)' : 'rgba(0,0,0,0.48)';
      ctx.beginPath(); ctx.ellipse(foot[0], foot[1], bodyW * 0.95, bodyW * 0.42, 0, 0, Math.PI * 2); ctx.fill();
      if (isSel || isArch) {
        ctx.strokeStyle = isSel ? '#38bdf8' : '#f59e0b'; ctx.lineWidth = 2;
        ctx.beginPath(); ctx.ellipse(foot[0], foot[1], bodyW * 1.35, bodyW * 0.65, 0, 0, Math.PI * 2); ctx.stroke();
      }

      // Legs (animated stride swing)
      const hip = project(p[0], p[1], 0.80);
      ctx.strokeStyle = light ? '#334155' : '#1f2937'; ctx.lineWidth = Math.max(2, bodyW * 0.34); ctx.lineCap = 'round';
      ctx.beginPath(); ctx.moveTo(hip[0] - bodyW * 0.26, hip[1]); ctx.lineTo(foot[0] - bodyW * 0.28 + swing * hUnit * 0.35, foot[1]); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(hip[0] + bodyW * 0.26, hip[1]); ctx.lineTo(foot[0] + bodyW * 0.28 - swing * hUnit * 0.35, foot[1]); ctx.stroke();

      // 3D Torso cylinder (shaded left->right)
      const shoulder = project(p[0], p[1], 1.40);
      const tg = ctx.createLinearGradient(hip[0] - bodyW * 0.65, 0, hip[0] + bodyW * 0.65, 0);
      tg.addColorStop(0, rgbStr(shadeRGB(rgb, 1.22)));
      tg.addColorStop(0.5, rgbStr(rgb));
      tg.addColorStop(1, rgbStr(shadeRGB(rgb, 0.68)));
      ctx.fillStyle = tg;
      ctx.strokeStyle = light ? '#0f172a' : '#090d12'; ctx.lineWidth = 0.8;
      ctx.beginPath();
      ctx.roundRect(shoulder[0] - bodyW * 0.56, shoulder[1], bodyW * 1.12, Math.max(4, hip[1] - shoulder[1]), bodyW * 0.35);
      ctx.fill(); ctx.stroke();

      // Head sphere (contrasting skin + dark hair cap)
      const head = project(p[0], p[1], 1.63);
      const headR = Math.max(2.5, r * hUnit * 0.52);
      ctx.fillStyle = '#d8b499';
      ctx.beginPath(); ctx.arc(head[0], head[1], headR, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = '#1f2633';
      ctx.beginPath(); ctx.arc(head[0], head[1] - headR * 0.14, headR * 0.96, Math.PI * 0.92, Math.PI * 2.08); ctx.fill();
      ctx.strokeStyle = '#090c10'; ctx.lineWidth = 0.6;
      ctx.beginPath(); ctx.arc(head[0], head[1], headR, 0, Math.PI * 2); ctx.stroke();

      if (showVel && spd > 0.08) {
        const tip = project(p[0] + v[0] * 0.3, p[1] + v[1] * 0.3, 1.1);
        ctx.strokeStyle = '#e2e8f0'; ctx.lineWidth = 1;
        ctx.beginPath(); ctx.moveTo(shoulder[0], shoulder[1]); ctx.lineTo(tip[0], tip[1]); ctx.stroke();
      }
    }});
  }

  drawables.sort((a, b) => a.depth - b.depth);
  for (const d of drawables) d.draw();

  // Isometric Axis Triad (bottom-left)
  const ox = 44, oy = h - 34;
  const drawAxis = (dx, dy, dz, color, lbl) => {
    const p = project(room.width / 2 + dx, room.height / 2 + dy, dz);
    const o = project(room.width / 2, room.height / 2, 0);
    const vx = p[0] - o[0], vy = p[1] - o[1], len = Math.hypot(vx, vy) || 1;
    ctx.strokeStyle = color; ctx.lineWidth = 1.8;
    ctx.beginPath(); ctx.moveTo(ox, oy); ctx.lineTo(ox + (vx / len) * 24, oy + (vy / len) * 24); ctx.stroke();
    ctx.fillStyle = color; ctx.font = 'bold 9.5px ui-monospace, Consolas, monospace'; ctx.fillText(lbl, ox + (vx / len) * 30 - 3, oy + (vy / len) * 30 + 3);
  };
  drawAxis(1, 0, 0, '#ef4444', 'X');
  drawAxis(0, 1, 0, '#10b981', 'Y');
  drawAxis(0, 0, 1, '#3b82f6', 'Z');
}

// ---------- MASTER SCENE RENDERER ----------
function renderCADScene(canvas, state, options = {}) {
  if (!canvas || !state || !state.room) return;
  const { w, h, dpr } = fitCanvasDPI(canvas);
  const ctx = canvas.getContext('2d');
  ctx.save(); ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

  const cam = options.camera || { mode: '2d', zoom: 1.0, panX: 0, panY: 0 };
  const style = options.style || byId('render-style')?.value || 'anatomical';
  const metric = options.metric || byId('color-metric')?.value || 'load';
  const opts = {
    camera: cam, style, metric,
    forces: options.forces ?? byId('layer-forces')?.checked ?? true,
    voronoi: options.voronoi ?? byId('layer-voronoi')?.checked ?? false,
    density: options.density ?? byId('layer-density')?.checked ?? false,
    velocity: options.velocity ?? byId('layer-velocity')?.checked ?? false,
    paths: options.paths ?? byId('layer-paths')?.checked ?? false,
    gates: options.gates ?? byId('layer-gates')?.checked ?? true,
  };

  if (cam.mode === 'iso' && !options.isCompare) {
    renderIsoScene(ctx, w, h, state, opts);
    ctx.restore();
    return;
  }

  const light = isLightTheme();
  const room = state.room;
  const { scale, point } = roomTransform2D(w, h, room, cam);
  const riskRef = state.config?.physics?.risk_threshold ?? 1600;
  const archSet = new Set(state.arch_members || []);

  // Viewport background & slab
  ctx.fillStyle = light ? '#eef1f6' : '#0c0f13';
  ctx.fillRect(0, 0, w, h);
  const [tlX, tlY] = point(0, room.height);
  ctx.fillStyle = light ? '#ffffff' : '#14181f';
  ctx.fillRect(tlX, tlY, room.width * scale, room.height * scale);

  // CAD Grid
  ctx.strokeStyle = light ? 'rgba(100,116,139,0.16)' : 'rgba(148,163,184,0.10)';
  ctx.lineWidth = 0.8;
  for (let x = 0; x <= room.width + 1e-6; x += 1) {
    const [px] = point(x, 0); ctx.beginPath(); ctx.moveTo(px, tlY); ctx.lineTo(px, tlY + room.height * scale); ctx.stroke();
  }
  for (let y = 0; y <= room.height + 1e-6; y += 1) {
    const [, py] = point(0, y); ctx.beginPath(); ctx.moveTo(tlX, py); ctx.lineTo(tlX + room.width * scale, py); ctx.stroke();
  }
  const stepLbl = Math.max(1, Math.ceil(room.width / 12));
  ctx.fillStyle = light ? '#5a6573' : '#6f7c8c';
  ctx.font = '9.5px ui-monospace, Consolas, monospace';
  ctx.textAlign = 'center';
  for (let x = 0; x <= room.width + 1e-6; x += stepLbl) {
    const [px, py] = point(x, 0); ctx.fillText(String(Math.round(x)), px, py + 13);
  }
  ctx.textAlign = 'right';
  for (let y = 0; y <= room.height + 1e-6; y += stepLbl) {
    const [px, py] = point(0, y); ctx.fillText(String(Math.round(y)), px - 6, py + 3);
  }

  // Optional 1 m density heatmap
  if (opts.density && state.positions?.length) {
    const bins = new Map();
    for (const p of state.positions) {
      const k = `${Math.floor(p[0])},${Math.floor(p[1])}`;
      bins.set(k, (bins.get(k) || 0) + 1);
    }
    for (const [k, cnt] of bins) {
      const [bx, by] = k.split(',').map(Number);
      const [px, py] = point(bx, by + 1);
      const rgb = scalarRGB(cnt, 'voronoi', state);
      ctx.fillStyle = rgbStr(rgb, Math.min(0.45, 0.1 + cnt * 0.08));
      ctx.fillRect(px, py, scale, scale);
    }
  }

  // Bounded Voronoi Personal-Space Polygons (JuPedSim / PedPy style)
  if ((opts.voronoi || style === 'voronoi_dem') && state.voronoi_cells?.length) {
    state.voronoi_cells.forEach((poly, i) => {
      if (!poly || poly.length < 3) return;
      const rgb = scalarRGB(state.voronoi_density?.[i] ?? 0, 'voronoi', state);
      ctx.fillStyle = rgbStr(rgb, style === 'voronoi_dem' ? 0.30 : 0.18);
      ctx.strokeStyle = rgbStr(rgb, 0.65);
      ctx.lineWidth = 0.9;
      ctx.beginPath();
      poly.forEach((pt, k) => {
        const [px, py] = point(pt[0], pt[1]);
        if (k === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
      });
      ctx.closePath(); ctx.fill(); ctx.stroke();
    });
  }

  // Measurement Areas (ROI) & Gates
  if (opts.gates) {
    const lblBg = light ? 'rgba(255,255,255,0.86)' : 'rgba(12,15,19,0.84)';
    ctx.font = 'bold 9px ui-monospace, Consolas, monospace';
    for (const a of (state.areas || [])) {
      const [px, py] = point(a.x, a.y + a.height);
      ctx.fillStyle = 'rgba(217,119,6,0.06)';
      ctx.strokeStyle = '#d97706'; ctx.lineWidth = 1.2; ctx.setLineDash([4, 3]);
      ctx.fillRect(px, py, a.width * scale, a.height * scale);
      ctx.strokeRect(px, py, a.width * scale, a.height * scale);
      ctx.setLineDash([]);
      const txt = `${a.label}: ρ=${a.density.toFixed(2)} v=${a.mean_speed.toFixed(2)}`;
      const tw = ctx.measureText(txt).width + 6;
      ctx.fillStyle = lblBg;
      ctx.fillRect(px + 2, py + 2, tw, 12);
      ctx.fillStyle = '#d97706'; ctx.textAlign = 'left';
      ctx.fillText(txt, px + 5, py + 11);
    }
    for (const g of (state.gates || [])) {
      const [x1, y1] = point(g.x1, g.y1), [x2, y2] = point(g.x2, g.y2);
      ctx.strokeStyle = '#06b6d4'; ctx.lineWidth = 2; ctx.setLineDash([5, 3]);
      ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke(); ctx.setLineDash([]);
      const vertical = Math.abs(x2 - x1) < Math.abs(y2 - y1);
      const txt = `${g.label}:${g.count} (${g.flow.toFixed(1)}/s)`;
      const tw = ctx.measureText(txt).width + 6;
      const mx = (x1 + x2) / 2, my = (y1 + y2) / 2;
      if (vertical) {
        ctx.fillStyle = lblBg;
        ctx.fillRect(mx + 4, my - 7, tw, 12);
        ctx.fillStyle = '#06b6d4'; ctx.textAlign = 'left';
        ctx.fillText(txt, mx + 7, my + 2);
      } else {
        ctx.fillStyle = lblBg;
        ctx.fillRect(mx - tw / 2, my - 14, tw, 12);
        ctx.fillStyle = '#06b6d4'; ctx.textAlign = 'center';
        ctx.fillText(txt, mx, my - 5);
      }
    }
  }

  // Trajectories
  if (opts.paths && recorded.length > 1 && state.ids?.length) {
    const sub = recorded.length > 75 ? recorded.filter((_, i) => i % Math.ceil(recorded.length / 75) === 0 || i === recorded.length - 1) : recorded;
    ctx.strokeStyle = light ? 'rgba(29,95,199,0.28)' : 'rgba(96,165,250,0.28)';
    ctx.lineWidth = 1.0;
    for (const id of state.ids) {
      let started = false; ctx.beginPath();
      for (const f of sub) {
        if (f.time > state.time + 1e-6) break;
        const idx = f.ids.indexOf(id);
        if (idx >= 0) { const [px, py] = point(...f.positions[idx]); if (started) ctx.lineTo(px, py); else { ctx.moveTo(px, py); started = true; } }
      }
      ctx.stroke();
    }
  }

  // Walls (CAD thick structural line)
  const segs = state.wall_segments ?? [];
  ctx.lineCap = 'square';
  ctx.strokeStyle = light ? '#334155' : '#2a3340';
  ctx.lineWidth = Math.max(5, scale * 0.12);
  for (const s of segs) { ctx.beginPath(); ctx.moveTo(...point(...s[0])); ctx.lineTo(...point(...s[1])); ctx.stroke(); }
  ctx.strokeStyle = light ? '#0f172a' : '#c6cfdb';
  ctx.lineWidth = Math.max(1.8, scale * 0.045);
  for (const s of segs) { ctx.beginPath(); ctx.moveTo(...point(...s[0])); ctx.lineTo(...point(...s[1])); ctx.stroke(); }

  // Exits
  const openings = room.exits?.length ? room.exits : [{ side: 'right', center: room.height / 2, width: room.exit_width }];
  openings.forEach((e, idx) => {
    const [a, b] = exitEndpoints(e, room);
    const [ax, ay] = point(...a), [bx, by] = point(...b);
    ctx.strokeStyle = '#10b981'; ctx.lineWidth = 4; ctx.lineCap = 'butt';
    ctx.beginPath(); ctx.moveTo(ax, ay); ctx.lineTo(bx, by); ctx.stroke();
    const outX = e.side === 'right' ? 1 : e.side === 'left' ? -1 : 0;
    const outY = e.side === 'top' ? -1 : e.side === 'bottom' ? 1 : 0;
    ctx.fillStyle = light ? '#047857' : '#34d399';
    ctx.font = 'bold 9.5px ui-monospace, Consolas, monospace';
    ctx.textAlign = outX > 0 ? 'left' : outX < 0 ? 'right' : 'center';
    const labelY = (ay + by) / 2 + (outY > 0 ? 25 : outY < 0 ? -11 : 3);
    ctx.fillText(`E${idx + 1}·${e.width.toFixed(1)}m (${state.exit_counts?.[idx] ?? 0})`, (ax + bx) / 2 + outX * 7, labelY);
  });

  // Structural Pillars
  for (const pl of (room.pillars || [])) {
    const [px, py] = point(pl.x, pl.y), pr = pl.radius * scale;
    ctx.fillStyle = light ? '#cbd5e1' : '#262d38';
    ctx.strokeStyle = light ? '#1e293b' : '#b8c4d4'; ctx.lineWidth = 1.6;
    ctx.beginPath(); ctx.arc(px, py, pr, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
    ctx.strokeStyle = light ? 'rgba(30,41,59,0.35)' : 'rgba(184,196,212,0.35)'; ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(px - pr * 0.35, py); ctx.lineTo(px + pr * 0.35, py); ctx.moveTo(px, py - pr * 0.35); ctx.lineTo(px, py + pr * 0.35); ctx.stroke();
  }

  // Contact force chains
  if (opts.forces && state.contacts?.length) {
    for (const [i, j, load] of state.contacts) {
      if (i >= state.positions.length || j >= state.positions.length) continue;
      const [x1, y1] = point(...state.positions[i]), [x2, y2] = point(...state.positions[j]);
      const isArch = archSet.has(state.ids[i]) && archSet.has(state.ids[j]);
      ctx.strokeStyle = isArch ? '#f59e0b' : load > 2000 ? '#ef4444' : 'rgba(59,130,246,0.68)';
      ctx.lineWidth = Math.min(4.8, 0.9 + load / 2800);
      ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();
    }
  }

  // Highlight selected model-tree entity
  if (selectedEntity && !options.isCompare) {
    ctx.strokeStyle = '#3b82f6'; ctx.lineWidth = 2.6;
    if (selectedEntity.kind === 'pillar') {
      const p = room.pillars?.[selectedEntity.index];
      if (p) { const [px, py] = point(p.x, p.y); ctx.beginPath(); ctx.arc(px, py, p.radius * scale + 5, 0, Math.PI * 2); ctx.stroke(); }
    } else if (selectedEntity.kind === 'exit') {
      const e = openings[selectedEntity.index];
      if (e) { const [a, b] = exitEndpoints(e, room); ctx.beginPath(); ctx.moveTo(...point(...a)); ctx.lineTo(...point(...b)); ctx.stroke(); }
    } else if (selectedEntity.kind === 'wall') {
      const s = room.interior_segments?.[selectedEntity.index];
      if (s) { ctx.strokeStyle = '#f59e0b'; ctx.lineWidth = 5; ctx.beginPath(); ctx.moveTo(...point(...s[0])); ctx.lineTo(...point(...s[1])); ctx.stroke(); }
    } else if (selectedEntity.kind === 'spawn') {
      const zones = room.spawn_zones?.length ? room.spawn_zones : (room.spawn ? [{ x: room.spawn[0], y: room.spawn[1], width: room.spawn[2], height: room.spawn[3] }] : []);
      const z = zones[selectedEntity.index];
      if (z) { ctx.setLineDash([5, 3]); ctx.strokeRect(...point(z.x, z.y + z.height), z.width * scale, z.height * scale); ctx.setLineDash([]); }
    } else if (selectedEntity.kind === 'gate') {
      const g = state.gates?.[selectedEntity.index];
      if (g) { ctx.strokeStyle = '#22d3ee'; ctx.lineWidth = 3.5; ctx.beginPath(); ctx.moveTo(...point(g.x1, g.y1)); ctx.lineTo(...point(g.x2, g.y2)); ctx.stroke(); }
    } else if (selectedEntity.kind === 'area') {
      const a = state.areas?.[selectedEntity.index];
      if (a) { ctx.strokeStyle = '#f59e0b'; ctx.lineWidth = 2.6; ctx.setLineDash([5, 3]); ctx.strokeRect(...point(a.x, a.y + a.height), a.width * scale, a.height * scale); ctx.setLineDash([]); }
    }
  }

  // Biomechanical Agents
  const pos = state.positions || [], vel = state.velocities || [], hdg = state.headings || [];
  const press = state.pressure || [], vdens = state.voronoi_density || [], st = state.start_times || [];
  const ids = state.ids || [], rads = state.radii || [], ea = state.exit_assignments || [];
  const gs = state.config?.group_size ?? 1;
  for (let i = 0; i < pos.length; i++) {
    const [px, py] = point(...pos[i]), rPx = Math.max(2.5, (rads[i] ?? 0.3) * scale);
    const v = vel[i] || [0, 0], spd = Math.hypot(v[0], v[1]);
    let hx = 1, hy = 0;
    if (spd > 0.08) { hx = v[0] / spd; hy = v[1] / spd; }
    else if (hdg[i]) { hx = hdg[i][0]; hy = hdg[i][1]; }
    const val = metric === 'speed' ? spd : metric === 'voronoi' ? (vdens[i] ?? 0) : metric === 'exit' ? (gs > 1 ? Math.floor(ids[i] / gs) : (ea[i] ?? 0)) : (press[i] ?? 0);
    drawAnatomicalAgent2D(ctx, px, py, rPx, Math.atan2(-hy, hx), scalarRGB(val, metric, state), gaitMap.get(ids[i]) || 0, spd, style, {
      isSelected: ids[i] === selectedAgentId && !options.isCompare,
      isHovered: ids[i] === hoveredAgentId && !options.isCompare,
      isArch: archSet.has(ids[i]),
      isWaiting: state.time < (st[i] ?? 0),
      isHighLoad: (press[i] ?? 0) >= riskRef,
      light,
    });
  }

  // Velocity arrows
  if (opts.velocity && vel.length) {
    ctx.strokeStyle = light ? '#0f172a' : '#e2e8f0'; ctx.lineWidth = 1;
    for (let i = 0; i < pos.length; i++) {
      const p = pos[i], v = vel[i]; if (!v) continue;
      if (Math.hypot(v[0], v[1]) < 0.05) continue;
      ctx.beginPath(); ctx.moveTo(...point(...p)); ctx.lineTo(...point(p[0] + v[0] * 0.25, p[1] + v[1] * 0.25)); ctx.stroke();
    }
  }

  // Scale bar (bottom-left)
  const barLen = scale >= 22 ? 1.0 : 2.0, barPx = barLen * scale, bx = 14, by = h - 11;
  ctx.strokeStyle = light ? '#475569' : '#94a3b8'; ctx.lineWidth = 1.6;
  ctx.beginPath(); ctx.moveTo(bx, by - 4); ctx.lineTo(bx, by); ctx.lineTo(bx + barPx, by); ctx.lineTo(bx + barPx, by - 4); ctx.stroke();
  ctx.fillStyle = light ? '#334155' : '#cbd5e1'; ctx.font = '9.5px ui-monospace, Consolas, monospace'; ctx.textAlign = 'left';
  ctx.fillText(`${barLen.toFixed(1)} m`, bx + 3, by - 5);

  ctx.restore();
}

// ---------- MODEL TREE BUILDER ----------
const treeOpenState = {
  Domain: true,
  Exits: true,
  Pillars: true,
  Walls: false,
  'Spawn Zones': false,
  'Meas. Gates': true,
  'ROI Areas': true,
};
let lastTreeSig = '';

function rebuildModelTree(state, force = false) {
  const root = byId('tree-root');
  if (!root || !state?.room) return;
  const r = state.room;
  const openings = r.exits?.length ? r.exits : [{ side: 'right', center: r.height / 2, width: r.exit_width }];
  const zones = r.spawn_zones?.length ? r.spawn_zones : (r.spawn ? [{ x: r.spawn[0], y: r.spawn[1], width: r.spawn[2], height: r.spawn[3], label: 'Spawn' }] : [{ x: 0, y: 0, width: r.width - 3, height: r.height, label: 'Default' }]);

  const sig = JSON.stringify({
    w: r.width, h: r.height, d: r.spawn_distribution,
    ec: state.exit_counts || [],
    p: (r.pillars || []).length,
    wl: (r.interior_segments || []).length,
    z: zones.length,
    g: (state.gates || []).map(g => [g.label, g.count, Math.round(g.flow * 10)]),
    a: (state.areas || []).map(a => [a.label, Math.round(a.density * 10)]),
    sel: selectedEntity,
  });
  if (!force && sig === lastTreeSig) return;
  lastTreeSig = sig;

  const mkGroup = (title, items, defaultOpen = true) => {
    const det = document.createElement('details'); det.className = 'tree-group';
    det.open = treeOpenState[title] ?? defaultOpen;
    det.ontoggle = () => { treeOpenState[title] = det.open; };
    const sum = document.createElement('summary'); sum.innerHTML = `${escHtml(title)}<span class="tree-count">${items.length}</span>`;
    det.append(sum);
    items.forEach(it => {
      const row = document.createElement('div'); row.className = 'tree-item';
      row.setAttribute('role', 'button');
      row.tabIndex = 0;
      if (selectedEntity && selectedEntity.kind === it.kind && selectedEntity.index === it.index) row.classList.add('selected');
      row.innerHTML = `<span class="tree-item-lbl"><i class="tree-dot" style="background:${escHtml(it.color)}"></i>${escHtml(it.label)}</span><span class="tree-meta">${escHtml(it.meta)}</span>`;
      const activate = () => {
        selectedEntity = { kind: it.kind, index: it.index };
        rebuildModelTree(state, true);
        if (displayFrame) renderCADScene(byId('room'), displayFrame, { camera });
      };
      row.onclick = activate;
      row.onkeydown = e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); activate(); } };
      det.append(row);
    });
    return det;
  };

  root.replaceChildren(
    mkGroup('Domain', [{ kind: 'domain', index: 0, color: '#64748b', label: `${r.width}×${r.height} m`, meta: r.spawn_distribution || 'lattice' }]),
    mkGroup('Exits', openings.map((e, i) => ({ kind: 'exit', index: i, color: '#10b981', label: `E${i + 1} (${e.side})`, meta: `${e.width.toFixed(1)}m · ${state.exit_counts?.[i] ?? 0}` }))),
    mkGroup('Pillars', (r.pillars || []).map((p, i) => ({ kind: 'pillar', index: i, color: '#94a3b8', label: `P${i + 1} (${p.x.toFixed(1)},${p.y.toFixed(1)})`, meta: `R=${p.radius.toFixed(2)}` })), (r.pillars || []).length > 0),
    mkGroup('Walls', (r.interior_segments || []).map((s, i) => ({ kind: 'wall', index: i, color: '#cbd5e1', label: `W${i + 1}`, meta: `${Math.hypot(s[1][0] - s[0][0], s[1][1] - s[0][1]).toFixed(1)}m` })), false),
    mkGroup('Spawn Zones', zones.map((z, i) => ({ kind: 'spawn', index: i, color: '#3b82f6', label: z.label || `Z${i + 1}`, meta: `${z.width.toFixed(1)}×${z.height.toFixed(1)}` })), false),
    mkGroup('Meas. Gates', (state.gates || []).map((g, i) => ({ kind: 'gate', index: i, color: '#06b6d4', label: g.label, meta: `${g.count} · ${g.flow.toFixed(1)}/s` }))),
    mkGroup('ROI Areas', (state.areas || []).map((a, i) => ({ kind: 'area', index: i, color: '#d97706', label: a.label, meta: `ρ=${a.density.toFixed(2)}` }))),
  );
}

// ---------- TRANSIENT & FUNDAMENTAL DIAGRAM PLOTS ----------
function drawLineChart(canvasId, seriesList, options = {}) {
  const c = byId(canvasId); if (!c) return;
  const { w, h, dpr } = fitCanvasDPI(c);
  const ctx = c.getContext('2d');
  ctx.save(); ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.fillStyle = themeToken('--chart-bg'); ctx.fillRect(0, 0, w, h);
  if (!seriesList.length || seriesList[0].data.length < 2) {
    ctx.fillStyle = themeToken('--muted'); ctx.font = '9.5px ui-monospace, Consolas, monospace'; ctx.fillText('Awaiting data…', 10, h / 2);
    ctx.restore(); return;
  }
  const padL = 34, padR = 6, padT = 6, padB = 15, pw = w - padL - padR, ph = h - padT - padB;
  const t0 = seriesList[0].data[0].t, tSpan = Math.max(0.5, seriesList[0].data.at(-1).t - t0);
  let yMax = options.yMax ?? 1;
  for (const s of seriesList) for (const p of s.data) if (p.y > yMax) yMax = p.y;
  if (!options.yMax) yMax *= 1.1;

  ctx.strokeStyle = themeToken('--chart-grid'); ctx.lineWidth = 1;
  ctx.fillStyle = themeToken('--chart-label'); ctx.font = '8.5px ui-monospace, Consolas, monospace'; ctx.textAlign = 'right';
  for (let i = 0; i <= 2; i++) {
    const gy = padT + (ph * i) / 2;
    ctx.beginPath(); ctx.moveTo(padL, gy); ctx.lineTo(w - padR, gy); ctx.stroke();
    const v = yMax * (1 - i / 2);
    ctx.fillText(v >= 100 ? v.toFixed(0) : v.toFixed(1), padL - 3, gy + 3);
  }
  ctx.textAlign = 'left'; ctx.fillText(t0.toFixed(0) + 's', padL, h - 3);
  ctx.textAlign = 'right'; ctx.fillText(seriesList[0].data.at(-1).t.toFixed(1) + 's', w - padR, h - 3);

  if (options.refLine) {
    const ry = padT + ph * (1 - options.refLine.value / yMax);
    ctx.strokeStyle = options.refLine.color; ctx.setLineDash([3, 3]);
    ctx.beginPath(); ctx.moveTo(padL, ry); ctx.lineTo(w - padR, ry); ctx.stroke(); ctx.setLineDash([]);
  }
  for (const s of seriesList) {
    ctx.strokeStyle = s.color; ctx.lineWidth = s.width || 1.5; ctx.beginPath();
    s.data.forEach((p, idx) => {
      const px = padL + ((p.t - t0) / tSpan) * pw;
      const py = padT + ph * (1 - Math.max(0, Math.min(1, p.y / yMax)));
      if (idx === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
    });
    ctx.stroke();
  }
  ctx.restore();
}

function drawFundamentalDiagrams(state) {
  const samples = state.fd_samples || [];
  const v0Weidmann = 1.34;
  const weidmannV = rho => rho <= 0.05 ? v0Weidmann : v0Weidmann * Math.max(0, 1 - Math.exp(-1.913 * (1 / rho - 1 / 5.4)));

  const plotFD = (cid, mode, color) => {
    const c = byId(cid); if (!c) return;
    const { w, h, dpr } = fitCanvasDPI(c);
    const ctx = c.getContext('2d'); ctx.save(); ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.fillStyle = themeToken('--chart-bg'); ctx.fillRect(0, 0, w, h);
    const padL = 34, padR = 8, padT = 8, padB = 16, pw = w - padL - padR, ph = h - padT - padB;
    const rMax = 5.5;
    const dataMax = samples.reduce((mx, s) => Math.max(mx, mode === 'speed' ? (s.speed ?? 0) : (s.flow ?? 0)), 0);
    const yMax = mode === 'speed' ? Math.max(2.2, dataMax * 1.15) : Math.max(2.6, dataMax * 1.15);
    const xAt = r => padL + (Math.min(rMax, r) / rMax) * pw;
    const yAt = v => padT + ph * (1 - Math.min(yMax, Math.max(0, v)) / yMax);

    ctx.strokeStyle = themeToken('--chart-grid'); ctx.fillStyle = themeToken('--chart-label');
    ctx.font = '8.5px ui-monospace, Consolas, monospace'; ctx.textAlign = 'right';
    for (let i = 0; i <= 2; i++) {
      const gy = padT + (ph * i) / 2;
      ctx.beginPath(); ctx.moveTo(padL, gy); ctx.lineTo(w - padR, gy); ctx.stroke();
      ctx.fillText((yMax * (1 - i / 2)).toFixed(1), padL - 3, gy + 3);
    }
    ctx.textAlign = 'center';
    for (let r = 0; r <= 5; r++) ctx.fillText(String(r), xAt(r), h - 3);

    // Weidmann (1993) empirical curve
    ctx.strokeStyle = '#f59e0b'; ctx.lineWidth = 1.6; ctx.setLineDash([4, 3]); ctx.beginPath();
    for (let k = 1; k <= 80; k++) {
      const rho = (k / 80) * 5.2;
      const y = mode === 'speed' ? weidmannV(rho) : rho * weidmannV(rho);
      if (k === 1) ctx.moveTo(xAt(rho), yAt(y)); else ctx.lineTo(xAt(rho), yAt(y));
    }
    ctx.stroke(); ctx.setLineDash([]);

    // Simulated ROI phase points
    ctx.fillStyle = color;
    for (const s of samples) {
      const y = mode === 'speed' ? s.speed : s.flow;
      ctx.beginPath(); ctx.arc(xAt(s.density), yAt(y), 2.4, 0, Math.PI * 2); ctx.fill();
    }
    ctx.restore();
  };
  plotFD('fd-speed-chart', 'speed', '#3b82f6');
  plotFD('fd-flow-chart', 'flow', '#10b981');
}

function updateGatesTable(state) {
  const wrap = byId('gates-table-wrap'); if (!wrap) return;
  const rows = [];
  const openings = state.room.exits?.length ? state.room.exits : [{ side: 'right', center: state.room.height / 2, width: state.room.exit_width }];
  openings.forEach((e, i) => {
    rows.push(`<tr><td>E${i + 1} (exit:${e.side})</td><td>${e.width.toFixed(2)}</td><td>${state.exit_counts?.[i] ?? 0}</td><td>—</td><td>—</td></tr>`);
  });
  (state.gates || []).forEach(g => {
    rows.push(`<tr><td>${escHtml(g.label)} (gate)</td><td>${g.length.toFixed(2)}</td><td>${g.count}</td><td>${g.flow.toFixed(2)}</td><td>${g.specific_flow.toFixed(2)}</td></tr>`);
  });
  (state.areas || []).forEach(a => {
    rows.push(`<tr><td>${escHtml(a.label)} (ROI)</td><td>${(a.width * a.height).toFixed(1)}m²</td><td>${a.count} occ</td><td>ρ=${a.density.toFixed(2)}</td><td>v=${a.mean_speed.toFixed(2)}</td></tr>`);
  });
  wrap.innerHTML = `<table class="data-table"><thead><tr><th>Entity</th><th>Size</th><th>Count</th><th>Flow / ρ</th><th>Jₛ / v̄</th></tr></thead><tbody>${rows.join('')}</tbody></table>`;
}

function draw(state) {
  displayFrame = state;
  updateGaitPhases(state);
  renderCADScene(byId('room'), state, { camera });
  drawColorbar();
}

function updateTelemetryUI(state) {
  const m = state.metrics || {};
  const total = state.config?.n_agents ?? (state.evacuated + (state.positions?.length || 0));
  const maxVor = state.voronoi_density?.length ? Math.max(...state.voronoi_density) : (m.peak_density ?? 0);
  const los = maxVor < 0.31 ? 'A' : maxVor < 0.43 ? 'B' : maxVor < 0.72 ? 'C' : maxVor < 1.08 ? 'D' : maxVor < 2.17 ? 'E' : 'F';

  byId('m-time').textContent = state.time.toFixed(2);
  byId('m-evacuated').textContent = `${state.evacuated}/${total}`;
  byId('m-pressure').textContent = Math.round(state.peak_pressure ?? 0).toLocaleString('en-US');
  byId('m-flow').textContent = (state.flow ?? 0).toFixed(2);
  byId('m-t50').textContent = `${m.t50 != null ? m.t50.toFixed(1) : '—'}/${m.t90 != null ? m.t90.toFixed(1) : '—'}`;
  const losEl = byId('m-los'); losEl.textContent = los; losEl.className = `los-${los}`;
  byId('m-density').textContent = maxVor.toFixed(2);
  byId('m-arch').textContent = state.arch_active ? 'LOCK' : 'CLR';
  byId('m-arch').style.color = state.arch_active ? 'var(--amber)' : 'var(--green)';
  byId('arch-badge').hidden = !state.arch_active;

  byId('dt-badge').textContent = `Δt ${((state.config?.dt ?? 0.0015) * 1000).toFixed(2)} ms · ${state.config?.method ?? 'euler'}`;
  byId('run-state').textContent = state.done ? (state.completion_reason === 'evacuated' ? 'DONE' : 'CENSORED') : replayMode ? `REPLAY t=${state.time.toFixed(2)}s` : state.playing ? 'RUNNING' : 'PAUSED';
  byId('studio-live-status').textContent = `${state.playing ? 'RUN' : 'IDLE'} | t=${state.time.toFixed(2)}s | ${state.evacuated}/${total} exited | seed=${state.config.seed} | P_max=${Math.round(state.peak_pressure)} N/m | LoS ${los}`;
  byId('design').textContent = `${state.room.width}×${state.room.height} m · ${state.room.spawn_distribution || 'lattice'} · ${state.design_label}`;
  if (byId('population-status')) byId('population-status').textContent = `Waiting: ${state.waiting ?? 0} · Exit width: ${(m.total_exit_width ?? 1.2).toFixed(2)} m`;

  byId('run-report').textContent =
    `Run ID: ${state.run_id?.slice(0, 8)} | Seed: ${state.config.seed} | Model: ${state.config.movement_model} | λ=${state.config.physics?.anisotropy_lambda ?? 1.0}\n` +
    `Peak Pair Load: ${(m.peak_pressure ?? 0).toFixed(1)} N/m | Boundary Peak: ${(m.peak_boundary_inclusive_pressure ?? 0).toFixed(1)} N/m\n` +
    `Max Overlap: ${(m.max_pair_overlap ?? 0).toFixed(4)} m | Clamped Updates: ${m.velocity_clamp_count ?? 0}\n` +
    `T50: ${m.t50 ?? '—'} s | T90: ${m.t90 ?? '—'} s | T95: ${m.t95 ?? '—'} s | RMET: ${(m.restricted_mean_evacuation_time ?? 0).toFixed(2)} s | Censored: ${m.censored}`;

  if (selectedAgentId !== null && state.ids?.includes(selectedAgentId)) {
    const idx = state.ids.indexOf(selectedAgentId);
    agentHistory.push({ t: state.time, p: state.pressure?.[idx] ?? 0, v: Math.hypot(...(state.velocities?.[idx] || [0, 0])) });
    if (agentHistory.length > 160) agentHistory.shift();
  }

  rebuildModelTree(state);
  updateGatesTable(state);
  drawLineChart('pressure-chart', [
    { color: '#ef4444', data: history.map(r => ({ t: r.time, y: r.peak_pressure ?? 0 })) },
    { color: '#f59e0b', width: 1.2, data: history.map(r => ({ t: r.time, y: r.metrics?.mean_pressure ?? 0 })) },
  ], { refLine: { value: state.config?.physics?.risk_threshold ?? 1600, color: 'rgba(239,68,68,0.4)' } });
  drawLineChart('flow-chart', [
    { color: '#10b981', data: history.map(r => ({ t: r.time, y: r.flow ?? 0 })) },
    { color: '#3b82f6', width: 1.2, data: history.map(r => ({ t: r.time, y: r.metrics?.mean_flow_rate ?? 0 })) },
  ]);
  drawLineChart('survival-chart', [
    { color: '#a78bfa', data: history.map(r => ({ t: r.time, y: total ? (100 * r.positions.length) / total : 0 })) },
  ], { yMax: 100, refLine: { value: 10, color: 'rgba(167,139,250,0.45)' } });
  drawFundamentalDiagrams(state);
}

function receive(event) {
  let state;
  try { state = JSON.parse(event.data); } catch { return; }
  if (state.error) {
    byId('error').textContent = state.error;
    if (byId('workspace-error')) byId('workspace-error').textContent = state.error;
    notify(state.error);
    return;
  }
  byId('error').textContent = '';
  if (byId('workspace-error')) byId('workspace-error').textContent = '';

  const isNewRun = state.run_id && state.run_id !== currentRunId;
  if (isNewRun) {
    currentRunId = state.run_id; history = []; recorded = []; lastTime = -1; replayMode = false;
    agentHistory = []; gaitMap.clear(); prevPosMap.clear();
    if (state.controls) applyControlsToDOM(state.controls);
  }
  lastState = state;
  if (state.time < lastTime) history = [];
  if (state.time !== lastTime) {
    history.push({ time: state.time, peak_pressure: state.peak_pressure, flow: state.flow, positions: state.positions, metrics: state.metrics });
    if (history.length > 320) history.shift();
  }
  lastTime = state.time;

  if (!replayMode) { draw(state); updateTelemetryUI(state); }
  updateButtons(state);
  for (const fn of receiveHandlers) fn(state, isNewRun);
}

function updateZoomReadout() {
  const el = byId('zoom-readout'); if (el) el.textContent = `${Math.round(camera.zoom * 100)}%`;
}

function setProjection(mode) {
  camera.mode = mode;
  byId('proj-2d').classList.toggle('active', mode === '2d');
  byId('proj-iso').classList.toggle('active', mode === 'iso');
  byId('proj-readout').textContent = mode === 'iso' ? '2.5D ISO (Alt+Drag)' : '2D PLAN';
  if (displayFrame) renderCADScene(byId('room'), displayFrame, { camera });
}

function pickAgentAt(clientX, clientY) {
  if (!displayFrame?.positions?.length || camera.mode !== '2d') return null;
  const c = byId('room'), rect = c.getBoundingClientRect();
  const { inv, scale } = roomTransform2D(rect.width, rect.height, displayFrame.room, camera);
  const [wx, wy] = inv(clientX - rect.left, clientY - rect.top);
  let best = null, bestD = Infinity;
  for (let i = 0; i < displayFrame.positions.length; i++) {
    const p = displayFrame.positions[i];
    const r = Math.max(displayFrame.radii[i] ?? 0.3, 10 / Math.max(scale, 10));
    const d = Math.hypot(wx - p[0], wy - p[1]);
    if (d <= r * 1.2 && d < bestD) { bestD = d; best = displayFrame.ids[i]; }
  }
  return best;
}

function setupViewportInteractions() {
  const c = byId('room'); if (!c) return;
  c.addEventListener('contextmenu', e => e.preventDefault());
  c.addEventListener('wheel', e => {
    e.preventDefault();
    camera.zoom = Math.max(0.45, Math.min(5.0, camera.zoom * (e.deltaY < 0 ? 1.15 : 0.87)));
    updateZoomReadout();
    if (displayFrame) renderCADScene(c, displayFrame, { camera });
  }, { passive: false });

  c.addEventListener('pointerdown', e => {
    camera.dragging = true; camera.moved = false;
    camera.orbiting = (camera.mode === 'iso' && (e.altKey || e.button === 2));
    camera.startX = e.clientX; camera.startY = e.clientY;
    c.setPointerCapture(e.pointerId);
  });

  c.addEventListener('pointermove', e => {
    const rect = c.getBoundingClientRect();
    if (displayFrame && camera.mode === '2d') {
      const { inv } = roomTransform2D(rect.width, rect.height, displayFrame.room, camera);
      const [wx, wy] = inv(e.clientX - rect.left, e.clientY - rect.top);
      byId('cursor-coords').textContent = `X:${wx.toFixed(2)} Y:${wy.toFixed(2)} m`;
    }
    if (camera.dragging) {
      const dx = e.clientX - camera.startX, dy = e.clientY - camera.startY;
      if (Math.hypot(dx, dy) > 2) camera.moved = true;
      if (camera.orbiting) {
        camera.yaw += dx * 0.008;
        camera.pitch = Math.max(0.22, Math.min(1.25, camera.pitch + dy * 0.006));
      } else {
        camera.panX += dx; camera.panY += dy;
      }
      camera.startX = e.clientX; camera.startY = e.clientY;
      if (displayFrame) renderCADScene(c, displayFrame, { camera });
    } else if (camera.mode === '2d') {
      const hit = pickAgentAt(e.clientX, e.clientY);
      if (hit !== hoveredAgentId) {
        hoveredAgentId = hit; c.style.cursor = hit !== null ? 'pointer' : 'grab';
        if (displayFrame) renderCADScene(c, displayFrame, { camera });
      }
    }
  });

  c.addEventListener('pointerup', e => {
    camera.dragging = false; camera.orbiting = false;
    if (!camera.moved && camera.mode === '2d') {
      const hit = pickAgentAt(e.clientX, e.clientY);
      if (hit !== null) {
        selectedAgentId = hit; agentHistory = [];
        byId('agent-probe').value = String(hit);
        if (typeof window.updateAgentInspector === 'function') window.updateAgentInspector();
        if (typeof window.selectTab === 'function') window.selectTab('inspector', 'inspect');
        if (displayFrame) renderCADScene(c, displayFrame, { camera });
      }
    }
  });

  byId('proj-2d').onclick = () => setProjection('2d');
  byId('proj-iso').onclick = () => setProjection('iso');
  byId('zoom-in').onclick = () => { camera.zoom = Math.min(5, camera.zoom * 1.25); updateZoomReadout(); if (displayFrame) renderCADScene(c, displayFrame, { camera }); };
  byId('zoom-out').onclick = () => { camera.zoom = Math.max(0.45, camera.zoom / 1.25); updateZoomReadout(); if (displayFrame) renderCADScene(c, displayFrame, { camera }); };
  byId('zoom-fit').onclick = () => { camera.zoom = 1; camera.panX = 0; camera.panY = 0; camera.yaw = 0.62; camera.pitch = 0.58; updateZoomReadout(); if (displayFrame) renderCADScene(c, displayFrame, { camera }); };
  byId('export-png').onclick = () => { const a = document.createElement('a'); a.download = `crowdsafe-t${(displayFrame?.time ?? 0).toFixed(2)}s.png`; a.href = c.toDataURL('image/png'); a.click(); };
  byId('export-svg-btn').onclick = () => exportCAD('svg', lastState?.room, lastState);
  byId('export-dxf-btn').onclick = () => exportCAD('dxf', lastState?.room, null);

  const paletteEl = byId('color-palette');
  if (paletteEl) {
    try {
      const savedPalette = localStorage.getItem('crowdsafe.palette');
      if (savedPalette && ['standard', 'viridis', 'cividis'].includes(savedPalette)) {
        paletteEl.value = savedPalette;
      }
    } catch {}
  }

  for (const id of ['render-style', 'color-metric', 'color-palette', 'layer-forces', 'layer-voronoi', 'layer-density', 'layer-velocity', 'layer-paths', 'layer-gates']) {
    byId(id)?.addEventListener('change', () => {
      if (id === 'color-palette' && paletteEl) {
        try { localStorage.setItem('crowdsafe.palette', paletteEl.value); } catch {}
      }
      if (id === 'layer-voronoi' || id === 'render-style') {
        send('view_options', { voronoi: true });
      }
      drawColorbar();
      if (displayFrame) renderCADScene(c, displayFrame, { camera });
    });
  }
}

async function exportCAD(format, room, state = null) {
  try {
    const res = await fetch('/api/export-cad', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ format, room: room ?? null, state }),
    });
    const data = await res.json();
    if (!res.ok) throw Error(data.detail || 'Export failed');
    downloadText(data.filename, data.content, data.mime);
    notify(`Exported ${data.filename}`);
  } catch (err) { notify(err.message); }
}

function setupCoreControls() {
  for (const id of ['speed', 'crowd', 'exit']) byId(id).addEventListener('change', () => send('configure'));
  byId('pillar').addEventListener('change', () => send('configure'));
  byId('spawn-dist').addEventListener('change', () => send('reset'));
  byId('play').onclick = () => send('play');
  byId('pause').onclick = () => send('pause');
  byId('step-btn').onclick = () => send('step');
  byId('reset').onclick = () => send('reset');
  byId('sim-speed').addEventListener('change', () => send('speed', { steps_per_tick: +byId('sim-speed').value }));
  byId('random-seed-btn').onclick = () => { byId('seed').value = Math.floor(Math.random() * 90000 + 1); send('reset'); };
  byId('apply-run').onclick = () => send('reset');
  byId('apply-behavior').onclick = () => send('reset');
  byId('default-room').onclick = () => { customRoom = null; byId('pillar').checked = false; byId('spawn-dist').value = 'lattice'; send('reset'); };
  byId('header-preset').addEventListener('change', e => {
    const id = e.target.value;
    if (!id) return;
    loadScenarioPreset(id);
    if (document.body.dataset.workspace === 'scenario' && typeof window.loadPresetIntoEditor === 'function') {
      window.loadPresetIntoEditor(id);
    } else if (document.body.dataset.workspace !== 'simulation' && typeof window.navigate === 'function') {
      window.navigate('simulation');
    }
    e.target.value = '';
  });
  byId('physics-preset').addEventListener('change', e => {
    const p = presetsCache.physics.find(x => x.id === e.target.value); if (!p) return;
    applyControlsToDOM(p.controls); send('reset'); notify(`Physics: ${p.title}`);
  });
  byId('export-run').onclick = () => { if (lastState) downloadJSON('crowdsafe-snapshot.json', { schema_version: 3, exported_at: new Date().toISOString(), state: lastState }); };
  byId('export-csv-btn').onclick = () => {
    if (!history.length) return;
    const hdr = 'time_s,remaining,peak_pressure_Nm,mean_pressure_Nm,flow_ped_s,mean_flow_ped_s\n';
    const rows = history.map(r => `${r.time.toFixed(4)},${r.positions.length},${(r.peak_pressure ?? 0).toFixed(2)},${(r.metrics?.mean_pressure ?? 0).toFixed(2)},${(r.flow ?? 0).toFixed(4)},${(r.metrics?.mean_flow_rate ?? 0).toFixed(4)}`).join('\n');
    downloadText('crowdsafe-telemetry.csv', hdr + rows);
  };
  byId('export-scenario').onclick = () => downloadJSON('crowdsafe-scenario.json', { schema_version: 3, controls: controls() });
  byId('import-scenario').onchange = async e => {
    try {
      const f = e.target.files[0]; if (!f) return;
      const data = JSON.parse(await f.text());
      if (!data.controls) throw Error('Expected scenario JSON with controls.');
      applyControlsToDOM(data.controls); send('reset'); notify('Scenario imported.');
    } catch (err) { notify(err.message); } finally { e.target.value = ''; }
  };
  window.addEventListener('resize', () => {
    drawColorbar();
    if (displayFrame) { renderCADScene(byId('room'), displayFrame, { camera }); drawFundamentalDiagrams(displayFrame); }
  });
}

setupViewportInteractions();
setupCoreControls();
loadPresets();
connect();
