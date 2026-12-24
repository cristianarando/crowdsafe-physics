/* Interactive CAD Topology Editor v0.3 — Multi-Zone Spawn, Gates, ROI Areas, Poisson Preview & DXF/SVG Export */
'use strict';

let draft = {
  width: 8, height: 8, exit_width: 1.2,
  pillars: [], interior_segments: [],
  exits: [{ side: 'right', center: 4, width: 1.2 }],
  spawn: null,
  spawn_zones: [{ x: 0.2, y: 0.2, width: 4.6, height: 7.6, label: 'Z1' }],
  spawn_distribution: 'poisson',
  measurement_lines: [],
  measurement_areas: [],
};
let edTool = 'select';
let edSelected = null;
let edAnchor = null;
let edHover = null;
let edDragStart = null;
let edMeasure = null;
let edRouteField = null;
let edPreviewAgents = null;
let undoStack = [];
let redoStack = [];
let draftDirty = false;
const editCanvas = byId('editor-canvas');

function syncObjectJson() {
  const el = byId('object-json');
  if (el) el.value = JSON.stringify(draft, null, 2);
}

function saveDraftState() {
  undoStack.push(JSON.stringify(draft));
  if (undoStack.length > 50) undoStack.shift();
  redoStack = [];
  draftDirty = true;
}

function normalizeDraft(r) {
  const out = structuredClone(r);
  out.pillars = out.pillars || [];
  out.interior_segments = out.interior_segments || [];
  out.exits = out.exits?.length ? out.exits : [{ side: 'right', center: out.height / 2, width: out.exit_width }];
  out.spawn_zones = out.spawn_zones || [];
  if (!out.spawn_zones.length && out.spawn) {
    out.spawn_zones = [{ x: out.spawn[0], y: out.spawn[1], width: out.spawn[2], height: out.spawn[3], label: 'Z1' }];
    out.spawn = null;
  }
  out.spawn_distribution = out.spawn_distribution || 'lattice';
  out.measurement_lines = out.measurement_lines || [];
  out.measurement_areas = out.measurement_areas || [];
  return out;
}

function edSnap(v) {
  const step = +byId('edit-snap')?.value || 0.1;
  return Math.round(v / step) * step;
}

function edTransform(w, h, room = draft) {
  const padL = 70, padR = 70, padT = 30, padB = 34;
  const availW = Math.max(40, w - padL - padR), availH = Math.max(40, h - padT - padB);
  const scale = Math.min(availW / room.width, availH / room.height);
  const ox = padL + (availW - room.width * scale) / 2;
  const oy = padT + (availH + room.height * scale) / 2;
  return { scale, point: (x, y) => [ox + x * scale, oy - y * scale], inv: (px, py) => [(px - ox) / scale, (oy - py) / scale] };
}

function edPointerWorld(e, snap = true) {
  const rect = editCanvas.getBoundingClientRect();
  const [wx, wy] = edTransform(rect.width, rect.height, draft).inv(e.clientX - rect.left, e.clientY - rect.top);
  return snap ? [Number(edSnap(wx).toFixed(3)), Number(edSnap(wy).toFixed(3))] : [wx, wy];
}

function edNearest(p) {
  let best = null, d = 0.55;
  const check = (kind, index, q) => { const dist = Math.hypot(p[0] - q[0], p[1] - q[1]); if (dist < d) { d = dist; best = { kind, index }; } };
  draft.pillars.forEach((o, i) => check('pillars', i, [o.x, o.y]));
  draft.interior_segments.forEach((s, i) => {
    const [a, b] = s, dx = b[0] - a[0], dy = b[1] - a[1], l2 = dx * dx + dy * dy || 1;
    const t = Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2));
    check('interior_segments', i, [a[0] + t * dx, a[1] + t * dy]);
  });
  draft.measurement_lines.forEach((m, i) => {
    const dx = m.x2 - m.x1, dy = m.y2 - m.y1, l2 = dx * dx + dy * dy || 1;
    const t = Math.max(0, Math.min(1, ((p[0] - m.x1) * dx + (p[1] - m.y1) * dy) / l2));
    check('measurement_lines', i, [m.x1 + t * dx, m.y1 + t * dy]);
  });
  draft.exits.forEach((e, i) => {
    const [a, b] = exitEndpoints(e, draft), vert = e.side === 'left' || e.side === 'right';
    check('exits', i, vert ? [a[0], Math.max(a[1], Math.min(b[1], p[1]))] : [Math.max(a[0], Math.min(b[0], p[0])), a[1]]);
  });
  if (!best) draft.measurement_areas.forEach((a, i) => { if (p[0] >= a.x && p[0] <= a.x + a.width && p[1] >= a.y && p[1] <= a.y + a.height) best = { kind: 'measurement_areas', index: i }; });
  if (!best) draft.spawn_zones.forEach((z, i) => { if (p[0] >= z.x && p[0] <= z.x + z.width && p[1] >= z.y && p[1] <= z.y + z.height) best = { kind: 'spawn_zones', index: i }; });
  return best;
}

function paintDraft() {
  if (!editCanvas) return;
  const { w, h, dpr } = fitCanvasDPI(editCanvas);
  const ctx = editCanvas.getContext('2d');
  ctx.save(); ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  const light = isLightTheme();
  const { scale, point } = edTransform(w, h, draft);

  ctx.fillStyle = light ? '#eef1f6' : '#0c0f13'; ctx.fillRect(0, 0, w, h);
  const [rx, ry] = point(0, draft.height);
  ctx.fillStyle = light ? '#ffffff' : '#14181f'; ctx.fillRect(rx, ry, draft.width * scale, draft.height * scale);

  // Grid
  ctx.strokeStyle = light ? 'rgba(100,116,139,0.16)' : 'rgba(148,163,184,0.10)'; ctx.lineWidth = 0.8;
  for (let x = 0; x <= draft.width + 1e-6; x += 1) { const [px] = point(x, 0); ctx.beginPath(); ctx.moveTo(px, ry); ctx.lineTo(px, ry + draft.height * scale); ctx.stroke(); }
  for (let y = 0; y <= draft.height + 1e-6; y += 1) { const [, py] = point(0, y); ctx.beginPath(); ctx.moveTo(rx, py); ctx.lineTo(rx + draft.width * scale, py); ctx.stroke(); }
  const step = Math.max(1, Math.ceil(draft.width / 12));
  ctx.fillStyle = light ? '#5a6573' : '#6f7c8c'; ctx.font = '9.5px ui-monospace, Consolas, monospace'; ctx.textAlign = 'center';
  for (let x = 0; x <= draft.width + 1e-6; x += step) { const [px, py] = point(x, 0); ctx.fillText(`${Math.round(x)}m`, px, py + 14); }
  ctx.textAlign = 'right';
  for (let y = 0; y <= draft.height + 1e-6; y += step) { const [px, py] = point(0, y); ctx.fillText(`${Math.round(y)}m`, px - 6, py + 3); }

  // Dijkstra Routing Vector Field
  if (edRouteField?.length && byId('toggle-route-overlay')?.checked) {
    ctx.strokeStyle = light ? 'rgba(5,150,105,0.45)' : 'rgba(16,185,129,0.42)';
    ctx.fillStyle = light ? '#047857' : '#34d399';
    ctx.lineWidth = 1.2;
    const len = Math.max(7, Math.min(18, scale * 0.34));
    for (const v of edRouteField) {
      const [px, py] = point(v.x, v.y), ex = px + v.dx * len, ey = py - v.dy * len;
      ctx.beginPath(); ctx.moveTo(px, py); ctx.lineTo(ex, ey); ctx.stroke();
      ctx.beginPath(); ctx.arc(ex, ey, 1.8, 0, Math.PI * 2); ctx.fill();
    }
  }

  // Spawn Zones
  draft.spawn_zones.forEach((z, i) => {
    const isSel = edSelected?.kind === 'spawn_zones' && edSelected.index === i;
    ctx.fillStyle = isSel ? 'rgba(59,130,246,0.18)' : 'rgba(59,130,246,0.08)';
    ctx.strokeStyle = isSel ? '#f59e0b' : '#3b82f6';
    ctx.lineWidth = isSel ? 2.2 : 1.3; ctx.setLineDash([5, 3]);
    ctx.fillRect(...point(z.x, z.y + z.height), z.width * scale, z.height * scale);
    ctx.strokeRect(...point(z.x, z.y + z.height), z.width * scale, z.height * scale);
    ctx.setLineDash([]);
    const [lx, ly] = point(z.x + 0.12, z.y + z.height - 0.12);
    ctx.fillStyle = light ? '#1d4ed8' : '#60a5fa'; ctx.font = 'bold 9.5px ui-monospace, Consolas, monospace'; ctx.textAlign = 'left';
    ctx.fillText(`${z.label || 'Z' + (i + 1)} (${z.width.toFixed(1)}×${z.height.toFixed(1)}m)`, lx, ly + 10);
  });

  // Measurement ROI Areas
  draft.measurement_areas.forEach((a, i) => {
    const isSel = edSelected?.kind === 'measurement_areas' && edSelected.index === i;
    ctx.fillStyle = isSel ? 'rgba(217,119,6,0.18)' : 'rgba(217,119,6,0.07)';
    ctx.strokeStyle = '#d97706'; ctx.lineWidth = isSel ? 2.2 : 1.3; ctx.setLineDash([4, 3]);
    ctx.fillRect(...point(a.x, a.y + a.height), a.width * scale, a.height * scale);
    ctx.strokeRect(...point(a.x, a.y + a.height), a.width * scale, a.height * scale);
    ctx.setLineDash([]);
    const [lx, ly] = point(a.x + 0.12, a.y + a.height - 0.12);
    ctx.fillStyle = '#d97706'; ctx.font = 'bold 9.5px ui-monospace, Consolas, monospace'; ctx.textAlign = 'left';
    ctx.fillText(`ROI: ${a.label || 'A' + (i + 1)}`, lx, ly + 10);
  });

  // Live Seeded Initial Agent Preview (Poisson vs Lattice!)
  if (edPreviewAgents?.positions?.length) {
    edPreviewAgents.positions.forEach((p, i) => {
      const [px, py] = point(p[0], p[1]);
      const rPx = Math.max(2.5, (edPreviewAgents.radii[i] ?? 0.28) * scale);
      ctx.fillStyle = 'rgba(59,130,246,0.48)'; ctx.strokeStyle = light ? '#1e3a8a' : '#bfdbfe'; ctx.lineWidth = 0.8;
      ctx.beginPath(); ctx.arc(px, py, rPx, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
    });
  }

  // Outer Perimeter & Interior Walls
  const outer = [[[0, 0], [draft.width, 0]], [[0, draft.height], [draft.width, draft.height]], [[0, 0], [0, draft.height]], [[draft.width, 0], [draft.width, draft.height]]];
  ctx.strokeStyle = light ? '#1e293b' : '#c6cfdb'; ctx.lineWidth = 3.2; ctx.lineCap = 'square';
  for (const s of outer) { ctx.beginPath(); ctx.moveTo(...point(...s[0])); ctx.lineTo(...point(...s[1])); ctx.stroke(); }
  draft.interior_segments.forEach((s, i) => {
    const isSel = edSelected?.kind === 'interior_segments' && edSelected.index === i;
    ctx.strokeStyle = isSel ? '#f59e0b' : (light ? '#334155' : '#94a3b8'); ctx.lineWidth = isSel ? 5 : 3.5;
    const [ax, ay] = point(...s[0]), [bx, by] = point(...s[1]);
    ctx.beginPath(); ctx.moveTo(ax, ay); ctx.lineTo(bx, by); ctx.stroke();
    const lenTxt = `${Math.hypot(s[1][0] - s[0][0], s[1][1] - s[0][1]).toFixed(1)}m`;
    ctx.fillStyle = light ? '#475569' : '#9aa6b5'; ctx.font = '9px ui-monospace, Consolas, monospace';
    if (Math.abs(bx - ax) < Math.abs(by - ay)) {
      const roomMidX = rx + (draft.width * scale) / 2;
      const side = (ax + bx) / 2 < roomMidX ? -1 : 1;
      ctx.textAlign = side < 0 ? 'right' : 'left';
      ctx.fillText(lenTxt, (ax + bx) / 2 + side * 6, (ay + by) / 2 + 3);
    } else {
      ctx.textAlign = 'center';
      ctx.fillText(lenTxt, (ax + bx) / 2, (ay + by) / 2 - 5);
    }
  });

  // Measurement Gates
  draft.measurement_lines.forEach((m, i) => {
    const isSel = edSelected?.kind === 'measurement_lines' && edSelected.index === i;
    const [ax, ay] = point(m.x1, m.y1), [bx, by] = point(m.x2, m.y2);
    ctx.strokeStyle = isSel ? '#f59e0b' : '#06b6d4'; ctx.lineWidth = 2.4; ctx.setLineDash([5, 3]);
    ctx.beginPath(); ctx.moveTo(ax, ay); ctx.lineTo(bx, by); ctx.stroke(); ctx.setLineDash([]);
    ctx.fillStyle = '#06b6d4'; ctx.font = 'bold 9.5px ui-monospace, Consolas, monospace';
    if (Math.abs(bx - ax) < Math.abs(by - ay)) {
      ctx.textAlign = 'left';
      ctx.fillText(m.label || `G${i + 1}`, (ax + bx) / 2 + 6, (ay + by) / 2 + 3);
    } else {
      ctx.textAlign = 'center';
      ctx.fillText(m.label || `G${i + 1}`, (ax + bx) / 2, (ay + by) / 2 - 5);
    }
  });

  // Exits
  draft.exits.forEach((e, i) => {
    const isSel = edSelected?.kind === 'exits' && edSelected.index === i;
    const [a, b] = exitEndpoints(e, draft);
    const [ax, ay] = point(...a), [bx, by] = point(...b);
    ctx.strokeStyle = isSel ? '#f59e0b' : '#10b981'; ctx.lineWidth = isSel ? 7 : 5.5; ctx.lineCap = 'butt';
    ctx.beginPath(); ctx.moveTo(ax, ay); ctx.lineTo(bx, by); ctx.stroke();
    const outX = e.side === 'right' ? 1 : e.side === 'left' ? -1 : 0, outY = e.side === 'top' ? -1 : e.side === 'bottom' ? 1 : 0;
    ctx.fillStyle = isSel ? '#f59e0b' : '#10b981'; ctx.font = 'bold 10px ui-monospace, Consolas, monospace';
    ctx.textAlign = outX > 0 ? 'left' : outX < 0 ? 'right' : 'center';
    const labelY = (ay + by) / 2 + (outY > 0 ? 25 : outY < 0 ? -11 : 3);
    ctx.fillText(`E${i + 1} ${e.width.toFixed(1)}m`, (ax + bx) / 2 + outX * 8, labelY);
  });

  // Pillars
  draft.pillars.forEach((p, i) => {
    const isSel = edSelected?.kind === 'pillars' && edSelected.index === i;
    const [px, py] = point(p.x, p.y);
    ctx.fillStyle = isSel ? 'rgba(217,119,6,0.35)' : (light ? '#94a3b8' : '#2a323e');
    ctx.strokeStyle = isSel ? '#f59e0b' : (light ? '#1e293b' : '#cbd5e1'); ctx.lineWidth = 1.8;
    ctx.beginPath(); ctx.arc(px, py, p.radius * scale, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
    ctx.fillStyle = light ? '#0f172a' : '#e2e8f0'; ctx.font = '9px ui-monospace, Consolas, monospace'; ctx.textAlign = 'center';
    ctx.fillText(`R${p.radius.toFixed(2)}`, px, py + 3);
  });

  // Ghost Preview
  if (edHover) {
    if (edTool === 'pillar') {
      const r = Math.max(0.1, +byId('edit-size').value || 0.4);
      ctx.strokeStyle = '#3b82f6'; ctx.setLineDash([4, 3]); ctx.lineWidth = 1.6;
      ctx.beginPath(); ctx.arc(...point(...edHover), r * scale, 0, Math.PI * 2); ctx.stroke(); ctx.setLineDash([]);
    } else if ((edTool === 'wall' || edTool === 'gate' || edTool === 'measure') && (edAnchor || (edTool === 'measure' && edMeasure))) {
      const a = edAnchor || edMeasure[0], b = edAnchor ? edHover : edMeasure[1];
      const [ax, ay] = point(...a), [bx, by] = point(...b);
      ctx.strokeStyle = edTool === 'gate' ? '#06b6d4' : edTool === 'measure' ? '#ef4444' : '#3b82f6';
      ctx.lineWidth = 2; ctx.setLineDash([4, 3]); ctx.beginPath(); ctx.moveTo(ax, ay); ctx.lineTo(bx, by); ctx.stroke(); ctx.setLineDash([]);
      ctx.fillStyle = ctx.strokeStyle; ctx.font = 'bold 10px ui-monospace, Consolas, monospace';
      ctx.fillText(`${Math.hypot(b[0] - a[0], b[1] - a[1]).toFixed(2)} m`, (ax + bx) / 2, (ay + by) / 2 - 6);
    } else if ((edTool === 'spawn_zone' || edTool === 'area') && edAnchor) {
      const x = Math.min(edAnchor[0], edHover[0]), y = Math.min(edAnchor[1], edHover[1]);
      const sw = Math.abs(edHover[0] - edAnchor[0]), sh = Math.abs(edHover[1] - edAnchor[1]);
      ctx.strokeStyle = edTool === 'area' ? '#d97706' : '#3b82f6'; ctx.lineWidth = 1.8; ctx.setLineDash([4, 3]);
      ctx.strokeRect(...point(x, y + sh), sw * scale, sh * scale); ctx.setLineDash([]);
    }
  }

  byId('draft-w').value = draft.width;
  byId('draft-h').value = draft.height;
  byId('editor-spawn-dist').value = draft.spawn_distribution;
  byId('edit-info').textContent = `${draft.width}×${draft.height}m · ${draft.exits.length}E · ${draft.pillars.length}P · ${draft.interior_segments.length}W · ${draft.spawn_zones.length}Z · ${draft.measurement_lines.length}G · ${draft.measurement_areas.length}ROI` + (edPreviewAgents ? ` · Preview:${edPreviewAgents.count}` : '');
  ctx.restore();
}

function renderPropertyForm() {
  const empty = byId('prop-empty'), form = byId('prop-form');
  if (!edSelected) { empty.hidden = false; form.hidden = true; return; }
  empty.hidden = true; form.hidden = false; form.replaceChildren();
  const tbl = document.createElement('table'); tbl.className = 'prop-grid';
  const addRow = (lbl, el, unit = '') => {
    const tr = tbl.insertRow();
    tr.innerHTML = `<td class="p-lbl">${lbl}</td>`;
    const td = tr.insertCell(); td.className = 'p-val'; td.append(el);
    const tu = tr.insertCell(); tu.className = 'p-unit'; tu.textContent = unit;
  };
  const mkNum = (val, step, cb) => {
    const inp = document.createElement('input'); inp.type = 'number'; inp.step = String(step); inp.value = String(val);
    inp.onchange = () => { cb(+inp.value); edPreviewAgents = null; paintDraft(); }; return inp;
  };
  const mkTxt = (val, cb) => {
    const inp = document.createElement('input'); inp.type = 'text'; inp.value = val || '';
    inp.onchange = () => { cb(inp.value); paintDraft(); }; return inp;
  };

  const { kind, index } = edSelected;
  if (kind === 'exits') {
    const e = draft.exits[index]; if (!e) return;
    const sel = document.createElement('select'); ['left', 'right', 'top', 'bottom'].forEach(s => sel.append(new Option(s, s))); sel.value = e.side;
    sel.onchange = () => { try { const r = exitGeometry.update(draft, draft.exits, index, { ...e, side: sel.value }); saveDraftState(); draft.exits = r.exits; paintDraft(); } catch (err) { notify(err.message); } };
    addRow('Side', sel);
    addRow('Center', mkNum(e.center, 0.1, v => { try { const r = exitGeometry.update(draft, draft.exits, index, { ...e, center: v }); saveDraftState(); draft.exits = r.exits; } catch (err) { notify(err.message); } }), 'm');
    addRow('Width', mkNum(e.width, 0.1, v => { try { const r = exitGeometry.update(draft, draft.exits, index, { ...e, width: v }); saveDraftState(); draft.exits = r.exits; } catch (err) { notify(err.message); } }), 'm');
  } else if (kind === 'pillars') {
    const p = draft.pillars[index]; if (!p) return;
    addRow('Center X', mkNum(p.x, 0.1, v => { saveDraftState(); p.x = v; }), 'm');
    addRow('Center Y', mkNum(p.y, 0.1, v => { saveDraftState(); p.y = v; }), 'm');
    addRow('Radius R', mkNum(p.radius, 0.05, v => { saveDraftState(); p.radius = Math.max(0.05, v); }), 'm');
  } else if (kind === 'interior_segments') {
    const s = draft.interior_segments[index]; if (!s) return;
    addRow('X1', mkNum(s[0][0], 0.1, v => { saveDraftState(); s[0][0] = v; }), 'm');
    addRow('Y1', mkNum(s[0][1], 0.1, v => { saveDraftState(); s[0][1] = v; }), 'm');
    addRow('X2', mkNum(s[1][0], 0.1, v => { saveDraftState(); s[1][0] = v; }), 'm');
    addRow('Y2', mkNum(s[1][1], 0.1, v => { saveDraftState(); s[1][1] = v; }), 'm');
  } else if (kind === 'spawn_zones') {
    const z = draft.spawn_zones[index]; if (!z) return;
    addRow('Label', mkTxt(z.label, v => { z.label = v; }));
    addRow('X', mkNum(z.x, 0.1, v => { saveDraftState(); z.x = v; }), 'm');
    addRow('Y', mkNum(z.y, 0.1, v => { saveDraftState(); z.y = v; }), 'm');
    addRow('Width', mkNum(z.width, 0.1, v => { saveDraftState(); z.width = Math.max(0.5, v); }), 'm');
    addRow('Height', mkNum(z.height, 0.1, v => { saveDraftState(); z.height = Math.max(0.5, v); }), 'm');
    addRow('Fixed count', mkNum(z.count ?? '', 1, v => { saveDraftState(); z.count = v > 0 ? Math.round(v) : null; }), 'ped');
  } else if (kind === 'measurement_lines') {
    const m = draft.measurement_lines[index]; if (!m) return;
    addRow('Label', mkTxt(m.label, v => { m.label = v; }));
    addRow('X1', mkNum(m.x1, 0.1, v => { saveDraftState(); m.x1 = v; }), 'm');
    addRow('Y1', mkNum(m.y1, 0.1, v => { saveDraftState(); m.y1 = v; }), 'm');
    addRow('X2', mkNum(m.x2, 0.1, v => { saveDraftState(); m.x2 = v; }), 'm');
    addRow('Y2', mkNum(m.y2, 0.1, v => { saveDraftState(); m.y2 = v; }), 'm');
  } else if (kind === 'measurement_areas') {
    const a = draft.measurement_areas[index]; if (!a) return;
    addRow('Label', mkTxt(a.label, v => { a.label = v; }));
    addRow('X', mkNum(a.x, 0.1, v => { saveDraftState(); a.x = v; }), 'm');
    addRow('Y', mkNum(a.y, 0.1, v => { saveDraftState(); a.y = v; }), 'm');
    addRow('Width', mkNum(a.width, 0.1, v => { saveDraftState(); a.width = Math.max(0.5, v); }), 'm');
    addRow('Height', mkNum(a.height, 0.1, v => { saveDraftState(); a.height = Math.max(0.5, v); }), 'm');
  }
  form.append(tbl);
}

async function validateDraft() {
  const b = byId('validation-banner'); b.hidden = false; b.className = 'cad-validation'; b.textContent = 'Validating topology & routing field…';
  try {
    const res = await fetch('/api/validate-scenario', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ controls: { ...controls(), room: draft } }) });
    const data = await res.json();
    if (!res.ok) throw Error(typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail));
    edRouteField = data.routing_field || [];
    b.className = 'cad-validation' + (data.valid ? '' : ' invalid');
    const safe = typeof escHtml === 'function' ? escHtml : (s => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;'));
    b.innerHTML = `<span><b>${data.valid ? 'VALID' : 'ISSUES'}</b> · Cap=${safe(data.max_capacity)} ped (N=${safe(data.crowd)}) · ΣExit=${safe(data.total_exit_width)}m · MaxDist=${safe(data.max_route_distance_m)}m · SFPE≈${safe(data.sfpe_reference_s)}s</span>` + (data.warnings?.length ? `<span>⚠ ${data.warnings.map(safe).join(' | ')}</span>` : '');
    paintDraft();
  } catch (err) { edRouteField = null; b.className = 'cad-validation invalid'; b.textContent = err.message; }
}

async function previewSpawn() {
  try {
    const res = await fetch('/api/preview-spawn', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ controls: { ...controls(), room: draft } }) });
    const data = await res.json();
    if (!res.ok) throw Error(typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail));
    edPreviewAgents = data;
    notify(`Previewed ${data.count} ${data.spawn_distribution} agents (cap ${data.capacity}).`);
    paintDraft();
  } catch (err) { notify(err.message); }
}

function setupEditor() {
  document.querySelectorAll('.tool-btn').forEach(btn => {
    btn.onclick = () => {
      document.querySelectorAll('.tool-btn').forEach(b => b.classList.remove('active'));
      btn.classList.add('active'); edTool = btn.dataset.tool; edAnchor = null; edMeasure = null;
      const sz = byId('edit-size');
      if (sz) {
        if (edTool === 'pillar' && +sz.value > 0.8) sz.value = '0.45';
        else if (edTool === 'exit' && +sz.value < 0.6) sz.value = '1.2';
      }
      paintDraft();
    };
  });
  editCanvas.addEventListener('pointermove', e => {
    edHover = edPointerWorld(e, true);
    byId('editor-cursor').textContent = `X:${edHover[0].toFixed(2)} Y:${edHover[1].toFixed(2)} m`;
    if (edAnchor || edTool === 'pillar' || edTool === 'measure') paintDraft();
  });
  editCanvas.addEventListener('pointerdown', e => {
    const p = edPointerWorld(e, true), size = Math.max(0.1, +byId('edit-size').value || 1.2);
    if (edTool === 'select') { edSelected = edNearest(p); edDragStart = p; renderPropertyForm(); paintDraft(); return; }
    if (edTool === 'measure') { if (!edAnchor) { edAnchor = p; edMeasure = null; } else { edMeasure = [edAnchor, p]; edAnchor = null; } paintDraft(); return; }
    if (edTool === 'exit') {
      const [side, dist] = [['left', Math.abs(p[0])], ['right', Math.abs(draft.width - p[0])], ['bottom', Math.abs(p[1])], ['top', Math.abs(draft.height - p[1])]].sort((a, b) => a[1] - b[1])[0];
      if (dist > 0.6) { notify('Click within 0.6 m of a wall.'); return; }
      try { const r = exitGeometry.place(draft, draft.exits, side, side === 'left' || side === 'right' ? p[1] : p[0], size); saveDraftState(); draft.exits = r.exits; edSelected = { kind: 'exits', index: r.index }; syncObjectJson(); renderPropertyForm(); paintDraft(); } catch (err) { notify(err.message); }
      return;
    }
    if (edTool === 'pillar') {
      saveDraftState(); draft.pillars.push({ x: p[0], y: p[1], radius: Math.min(2.5, size) });
      edSelected = { kind: 'pillars', index: draft.pillars.length - 1 }; edPreviewAgents = null; syncObjectJson(); renderPropertyForm(); paintDraft(); return;
    }
    if (!edAnchor) { edAnchor = p; paintDraft(); return; }
    if (edAnchor[0] === p[0] && edAnchor[1] === p[1]) return;
    saveDraftState();
    const x = Math.min(edAnchor[0], p[0]), y = Math.min(edAnchor[1], p[1]), sw = Math.abs(edAnchor[0] - p[0]), sh = Math.abs(edAnchor[1] - p[1]);
    if (edTool === 'wall') draft.interior_segments.push([edAnchor, p]);
    else if (edTool === 'gate') draft.measurement_lines.push({ x1: edAnchor[0], y1: edAnchor[1], x2: p[0], y2: p[1], label: `G${draft.measurement_lines.length + 1}` });
    else if (edTool === 'area' && sw > 0.2 && sh > 0.2) draft.measurement_areas.push({ x, y, width: sw, height: sh, label: `A${draft.measurement_areas.length + 1}` });
    else if (edTool === 'spawn_zone' && sw > 0.4 && sh > 0.4) draft.spawn_zones.push({ x, y, width: sw, height: sh, label: `Z${draft.spawn_zones.length + 1}` });
    edAnchor = null; edPreviewAgents = null; edRouteField = null; syncObjectJson(); renderPropertyForm(); paintDraft();
  });
  editCanvas.addEventListener('pointerup', e => {
    if (!edDragStart || !edSelected) return;
    const p = edPointerWorld(e, true), dx = p[0] - edDragStart[0], dy = p[1] - edDragStart[1]; edDragStart = null;
    if (!dx && !dy) return;
    if (edSelected.kind === 'exits') {
      try { const ex = draft.exits[edSelected.index]; const r = exitGeometry.update(draft, draft.exits, edSelected.index, { ...ex, center: ex.center + (ex.side === 'left' || ex.side === 'right' ? dy : dx) }); saveDraftState(); draft.exits = r.exits; syncObjectJson(); renderPropertyForm(); paintDraft(); } catch (err) { notify(err.message); }
      return;
    }
    saveDraftState();
    const o = draft[edSelected.kind][edSelected.index];
    if (edSelected.kind === 'pillars') { o.x = Math.max(o.radius, Math.min(draft.width - o.radius, Number((o.x + dx).toFixed(2)))); o.y = Math.max(o.radius, Math.min(draft.height - o.radius, Number((o.y + dy).toFixed(2)))); }
    else if (edSelected.kind === 'interior_segments') { o.forEach(q => { q[0] = Number((q[0] + dx).toFixed(2)); q[1] = Number((q[1] + dy).toFixed(2)); }); }
    else if (edSelected.kind === 'measurement_lines') { o.x1 += dx; o.x2 += dx; o.y1 += dy; o.y2 += dy; }
    else {
      o.x = Math.max(0, Math.min(Math.max(0, draft.width - o.width), Number((o.x + dx).toFixed(2))));
      o.y = Math.max(0, Math.min(Math.max(0, draft.height - o.height), Number((o.y + dy).toFixed(2))));
    }
    edPreviewAgents = null; edRouteField = null; syncObjectJson(); renderPropertyForm(); paintDraft();
  });

  function loadPresetIntoEditor(presetId) {
    const p = presetsCache.scenarios.find(x => x.id === presetId); if (!p) return;
    saveDraftState();
    applyControlsToDOM(p.controls);
    draft = normalizeDraft(p.controls.room || { width: 8, height: 8, exit_width: p.controls.exit_width, pillars: [], interior_segments: [], exits: [{ side: 'right', center: 4, width: p.controls.exit_width }] });
    draftDirty = false;
    edSelected = null; edRouteField = null; edPreviewAgents = null;
    syncObjectJson(); renderPropertyForm(); paintDraft(); validateDraft();
  }
  window.loadPresetIntoEditor = loadPresetIntoEditor;
  window.syncDraftIfClean = () => {
    if (!draftDirty && lastState?.room) {
      draft = normalizeDraft(lastState.room);
      edSelected = null; edPreviewAgents = null;
      syncObjectJson(); renderPropertyForm(); paintDraft();
    }
  };

  byId('draft-w').onchange = () => { saveDraftState(); draft.width = Math.max(4, Math.min(50, +byId('draft-w').value || 8)); edRouteField = null; syncObjectJson(); paintDraft(); };
  byId('draft-h').onchange = () => { saveDraftState(); draft.height = Math.max(3, Math.min(50, +byId('draft-h').value || 8)); edRouteField = null; syncObjectJson(); paintDraft(); };
  byId('editor-spawn-dist').onchange = () => { draft.spawn_distribution = byId('editor-spawn-dist').value; draftDirty = true; syncObjectJson(); previewSpawn(); };
  byId('edit-delete').onclick = () => {
    if (!edSelected) return;
    if (edSelected.kind === 'exits' && draft.exits.length <= 1) {
      notify('Room must keep at least one exit.');
      return;
    }
    saveDraftState(); draft[edSelected.kind].splice(edSelected.index, 1); edSelected = null; edPreviewAgents = null; syncObjectJson(); renderPropertyForm(); paintDraft();
  };
  byId('edit-undo').onclick = () => { if (!undoStack.length) return; redoStack.push(JSON.stringify(draft)); draft = normalizeDraft(JSON.parse(undoStack.pop())); edSelected = null; syncObjectJson(); renderPropertyForm(); paintDraft(); };
  byId('edit-redo').onclick = () => { if (!redoStack.length) return; undoStack.push(JSON.stringify(draft)); draft = normalizeDraft(JSON.parse(redoStack.pop())); edSelected = null; syncObjectJson(); renderPropertyForm(); paintDraft(); };
  byId('edit-load').onclick = () => { if (!lastState) return; saveDraftState(); draft = normalizeDraft(lastState.room); draftDirty = false; edSelected = null; edPreviewAgents = null; syncObjectJson(); renderPropertyForm(); paintDraft(); };
  byId('editor-preset').onchange = e => { if (e.target.value) { loadPresetIntoEditor(e.target.value); e.target.value = ''; } };
  byId('toggle-route-overlay').onchange = paintDraft;
  byId('editor-validate').onclick = validateDraft;
  byId('editor-preview-spawn').onclick = previewSpawn;
  byId('ed-export-dxf').onclick = () => exportCAD('dxf', draft);
  byId('ed-export-svg').onclick = () => exportCAD('svg', draft);
  byId('edit-apply').onclick = () => {
    if (!draft.exits.length) { notify('Add at least one exit.'); return; }
    try { exitGeometry.validate(draft, draft.exits); } catch (err) { notify(err.message); return; }
    customRoom = structuredClone(draft);
    draftDirty = false;
    byId('spawn-dist').value = draft.spawn_distribution;
    camera.zoom = 1; camera.panX = 0; camera.panY = 0; updateZoomReadout();
    send('reset', { controls: controls() });
    if (typeof window.navigate === 'function') window.navigate('simulation');
    notify('Applied CAD topology to solver.');
  };
  byId('object-read').onclick = syncObjectJson;
  byId('object-apply').onclick = () => {
    try { const v = JSON.parse(byId('object-json').value); saveDraftState(); draft = normalizeDraft(v); renderPropertyForm(); paintDraft(); }
    catch (err) { notify(err.message); }
  };
  const disc = byId('object-json')?.closest('details');
  if (disc) disc.addEventListener('toggle', () => { if (disc.open) syncObjectJson(); });
  window.addEventListener('resize', paintDraft);
  syncObjectJson();
  renderPropertyForm();
  paintDraft();
}

setupEditor();
