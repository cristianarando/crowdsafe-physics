/* Evidence (HERMES Dual Protocol), Calibration & Visual Multi-Floor Building Network */
'use strict';

let evidenceData = null;
let lastCalibrationResult = null;
let buildingResult = null;
let bldZoom = 1.0;
let bldTimeIdx = null;
let bldDrag = null;
let bldModel = {
  nodes: [{ id: 'upper', kind: 'room', floor: 1 }, { id: 'lobby', kind: 'room', floor: 0 }, { id: 'outside', kind: 'safe', floor: 0 }],
  links: [{ from: 'upper', to: 'lobby', kind: 'stair', length: 12, capacity: 1 }, { from: 'lobby', to: 'outside', kind: 'corridor', length: 5, capacity: 1.5 }],
  populations: [{ node: 'upper', count: 30 }, { node: 'lobby', count: 10 }],
  speed: 1.3, stair_factor: 0.65, pre_movement_max: 5, duration: 180, dt: 0.1, seed: 7, visibility: [],
};

// ================= EVIDENCE (HERMES) =================
function drawEmptyEvidenceCanvas(c, msg) {
  if (!c) return;
  const { w, h, dpr } = fitCanvasDPI(c);
  const ctx = c.getContext('2d');
  ctx.save(); ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  const light = typeof isLightTheme === 'function' ? isLightTheme() : false;
  ctx.fillStyle = light ? '#ffffff' : '#12151a'; ctx.fillRect(0, 0, w, h);
  ctx.strokeStyle = light ? 'rgba(100,116,139,0.22)' : 'rgba(148,163,184,0.16)';
  ctx.setLineDash([4, 4]); ctx.strokeRect(12, 12, Math.max(0, w - 24), Math.max(0, h - 24)); ctx.setLineDash([]);
  ctx.fillStyle = light ? '#475569' : '#8e9bab'; ctx.font = '11.5px ui-monospace, Consolas, monospace'; ctx.textAlign = 'center';
  ctx.fillText(msg, w / 2, h / 2 + 4);
  ctx.restore();
}

function drawCausalChart(data) {
  const c = byId('evidence-causal-chart');
  if (!c || !data) return;
  const { w, h, dpr } = fitCanvasDPI(c);
  const ctx = c.getContext('2d');
  ctx.save(); ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  const light = typeof isLightTheme === 'function' ? isLightTheme() : false;
  ctx.fillStyle = light ? '#ffffff' : '#12151a'; ctx.fillRect(0, 0, w, h);
  const rows = data.causal_validation || data.validation || [];
  if (!rows.length) { ctx.restore(); return; }
  const series = [
    { key: 'rmse_m', label: 'Calib. SFM', color: '#10b981' },
    { key: 'uncalibrated_panic_rmse_m', label: 'Uncalib. HFV', color: '#ef4444' },
    { key: 'constant_velocity_rmse_m', label: 'Const. Vel.', color: '#3b82f6' },
    { key: 'stationary_rmse_m', label: 'Stationary', color: '#94a3b8' },
  ].filter(s => s.key in rows[0]);

  const maxV = Math.max(0.1, ...rows.flatMap(r => series.map(s => r[s.key] ?? 0))) * 1.18;
  const padL = 50, padR = 16, padT = 32, padB = 54;
  const pw = Math.max(60, w - padL - padR), ph = Math.max(60, h - padT - padB);
  const groupW = pw / rows.length;
  const barW = Math.min(34, (groupW * 0.72) / series.length);

  ctx.strokeStyle = light ? '#e2e8f0' : 'rgba(148,163,184,0.16)'; ctx.lineWidth = 1;
  for (let i = 0; i <= 4; i++) {
    const gy = padT + (ph * i) / 4;
    ctx.beginPath(); ctx.moveTo(padL, gy); ctx.lineTo(w - padR, gy); ctx.stroke();
    ctx.fillStyle = light ? '#64748b' : '#94a3b8'; ctx.font = '10px ui-monospace, Consolas, monospace'; ctx.textAlign = 'right';
    ctx.fillText((maxV * (1 - i / 4)).toFixed(2), padL - 6, gy + 3);
  }
  ctx.fillStyle = light ? '#1e293b' : '#e2e7ee'; ctx.font = 'bold 11.5px system-ui'; ctx.textAlign = 'left';
  ctx.fillText('0.5 s Position RMSE (m) — Held-Out Widths', padL, 18);

  rows.forEach((r, gi) => {
    const cx = padL + gi * groupW + groupW / 2;
    const totalW = barW * series.length;
    series.forEach((s, si) => {
      const val = r[s.key] ?? 0;
      const bh = (val / maxV) * ph;
      const bx = cx - totalW / 2 + si * barW;
      ctx.fillStyle = s.color;
      ctx.fillRect(bx + 1, padT + ph - bh, Math.max(2, barW - 2), bh);
      ctx.fillStyle = light ? '#334155' : '#cbd5e1'; ctx.font = '9px ui-monospace, Consolas, monospace'; ctx.textAlign = 'center';
      ctx.fillText(val.toFixed(2), bx + barW / 2, padT + ph - bh - 3);
    });
    ctx.fillStyle = light ? '#0f172a' : '#e2e7ee'; ctx.font = 'bold 10.5px ui-monospace, Consolas, monospace'; ctx.textAlign = 'center';
    ctx.fillText(`${r.run} (${r.width_m ?? ''}m)`, cx, h - 32);
  });

  // Wrapping legend to prevent right-edge clipping
  let lx = padL, ly = h - 14;
  ctx.font = '9.5px system-ui';
  series.forEach(s => {
    const itemW = ctx.measureText(s.label).width + 24;
    if (lx + itemW > w - 10) { lx = padL; ly += 13; }
    ctx.fillStyle = s.color; ctx.fillRect(lx, ly - 7, 9, 8);
    ctx.fillStyle = light ? '#334155' : '#cbd5e1'; ctx.textAlign = 'left';
    ctx.fillText(s.label, lx + 12, ly);
    lx += itemW;
  });
  ctx.restore();
}

function drawMacroChart(data) {
  const c = byId('evidence-macro-chart');
  if (!c || !data) return;
  const { w, h, dpr } = fitCanvasDPI(c);
  const ctx = c.getContext('2d');
  ctx.save(); ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  const light = typeof isLightTheme === 'function' ? isLightTheme() : false;
  ctx.fillStyle = light ? '#ffffff' : '#12151a'; ctx.fillRect(0, 0, w, h);
  const runs = data.macroscopic_flow?.runs || [];
  if (!runs.length) {
    ctx.fillStyle = light ? '#64748b' : '#8e9bab'; ctx.font = '11.5px system-ui'; ctx.textAlign = 'center';
    ctx.fillText('Run `python -m src.empirical` to populate macroscopic flow data.', w / 2, h / 2);
    ctx.restore(); return;
  }
  const padL = 50, padR = 20, padT = 32, padB = 50;
  const pw = Math.max(60, w - padL - padR), ph = Math.max(60, h - padT - padB);
  const ws = runs.map(r => r.width_m);
  const wMin = Math.min(...ws) - 0.3, wMax = Math.max(...ws) + 0.3;
  const qMax = Math.max(...runs.flatMap(r => [r.observed_flow_ped_s, r.simulated_flow_ped_s])) * 1.15;
  const xAt = v => padL + ((v - wMin) / Math.max(0.1, wMax - wMin)) * pw;
  const yAt = v => padT + ph * (1 - v / Math.max(1, qMax));

  ctx.strokeStyle = light ? '#e2e8f0' : 'rgba(148,163,184,0.16)'; ctx.lineWidth = 1;
  for (let i = 0; i <= 4; i++) {
    const gy = padT + (ph * i) / 4;
    ctx.beginPath(); ctx.moveTo(padL, gy); ctx.lineTo(w - padR, gy); ctx.stroke();
    ctx.fillStyle = light ? '#64748b' : '#94a3b8'; ctx.font = '10px ui-monospace, Consolas, monospace'; ctx.textAlign = 'right';
    ctx.fillText((qMax * (1 - i / 4)).toFixed(1), padL - 6, gy + 3);
  }
  ctx.fillStyle = light ? '#1e293b' : '#e2e7ee'; ctx.font = 'bold 11.5px system-ui'; ctx.textAlign = 'left';
  ctx.fillText(`Steady-State Flow Q(b) (ped/s) · MAPE ${data.macroscopic_flow.mean_abs_pct_error.toFixed(1)}%`, padL, 18);

  const drawSeries = (key, color, dashed) => {
    ctx.strokeStyle = color; ctx.lineWidth = 2.2; ctx.setLineDash(dashed ? [6, 4] : []);
    ctx.beginPath();
    runs.forEach((r, i) => { if (i === 0) ctx.moveTo(xAt(r.width_m), yAt(r[key])); else ctx.lineTo(xAt(r.width_m), yAt(r[key])); });
    ctx.stroke(); ctx.setLineDash([]);
    runs.forEach(r => {
      ctx.fillStyle = color; ctx.beginPath(); ctx.arc(xAt(r.width_m), yAt(r[key]), 4.5, 0, Math.PI * 2); ctx.fill();
    });
  };
  drawSeries('observed_flow_ped_s', '#3b82f6', false);
  drawSeries('simulated_flow_ped_s', '#10b981', true);

  runs.forEach(r => {
    ctx.fillStyle = light ? '#334155' : '#cbd5e1'; ctx.font = '10px ui-monospace, Consolas, monospace'; ctx.textAlign = 'center';
    ctx.fillText(r.width_m.toFixed(1) + 'm', xAt(r.width_m), h - 30);
  });
  ctx.font = '9.5px system-ui'; ctx.textAlign = 'left';
  ctx.fillStyle = '#3b82f6'; ctx.fillRect(padL, h - 14, 14, 3);
  ctx.fillStyle = light ? '#334155' : '#cbd5e1'; ctx.fillText('HERMES observed (q20–q80)', padL + 18, h - 9);
  const legX = Math.min(w - 170, padL + 175);
  ctx.fillStyle = '#10b981'; ctx.fillRect(legX, h - 14, 14, 3);
  ctx.fillStyle = light ? '#334155' : '#cbd5e1'; ctx.fillText('Simulated SFM (aniso.)', legX + 18, h - 9);
  ctx.restore();
}

async function loadEvidence() {
  try {
    const res = await fetch('/api/empirical');
    if (!res.ok) throw Error('Run `python -m src.empirical` to generate HERMES report.');
    const data = await res.json();
    evidenceData = data;
    const cv = data.causal_validation || data.validation || [];
    const avgSfm = cv.reduce((a, r) => a + r.rmse_m, 0) / Math.max(1, cv.length);
    const avgCv = cv.reduce((a, r) => a + r.constant_velocity_rmse_m, 0) / Math.max(1, cv.length);
    const mape = data.macroscopic_flow?.mean_abs_pct_error;
    const cal = data.causal_calibration || data.selected || {};

    byId('evidence-kpis').innerHTML =
      `<div class="cae-kpi"><span>DATASET</span><strong>5 HERMES Runs</strong><small>2.4–5.0 m · 16 Hz</small></div>` +
      `<div class="cae-kpi"><span>CAUSAL SFM RMSE</span><strong>${avgSfm.toFixed(3)} m</strong><small>vs CV ${avgCv.toFixed(3)} m (0.5 s)</small></div>` +
      `<div class="cae-kpi"><span>MACROSCOPIC MAPE</span><strong>${mape !== undefined ? mape.toFixed(1) + '%' : '—'}</strong><small>Q(b) steady-state q20–q80</small></div>` +
      `<div class="cae-kpi"><span>CALIBRATED PARAMS</span><strong>v₀=${cal.speed ?? '—'} τ=${cal.tau ?? '—'}</strong><small>A=${cal.A ?? '—'} λ=${cal.anisotropy_lambda ?? '—'}</small></div>`;

    drawCausalChart(data);
    drawMacroChart(data);

    const macroByRun = Object.fromEntries((data.macroscopic_flow?.runs || []).map(r => [r.run, r]));
    const rowsHtml = data.summaries.map(s => {
      const m = macroByRun[s.run];
      return `<tr><td>${s.run}</td><td>${s.split}</td><td>${s.width_m.toFixed(1)}</td><td>${s.observed_crossings}</td><td>${m ? m.observed_flow_ped_s.toFixed(2) : (s.observed_span_flow_per_s?.toFixed(2) ?? '—')}</td><td>${m ? m.simulated_flow_ped_s.toFixed(2) : '—'}</td><td>${m ? m.relative_error_pct.toFixed(1) + '%' : '—'}</td></tr>`;
    }).join('');
    byId('evidence-table-wrap').innerHTML =
      `<table class="data-table"><thead><tr><th>Run</th><th>Split</th><th>Width (m)</th><th>Crossings</th><th>Obs Q (ped/s)</th><th>Sim Q (ped/s)</th><th>Rel. Error</th></tr></thead><tbody>${rowsHtml}</tbody></table>`;

    byId('evidence-limitations').innerHTML =
      `<strong>Transparent Scientific Limitations</strong><ul>${(data.limitations || []).map(l => `<li>${l}</li>`).join('')}</ul>`;
  } catch (err) {
    byId('evidence-table-wrap').textContent = err.message;
  }
}

function renderCalibrationResult(result) {
  const c = byId('calibration-chart');
  if (!c) return;
  if (!result?.validation?.predictions) {
    drawEmptyEvidenceCanvas(c, 'Click "Fit & Validate" to populate RMET parity plot.');
    return;
  }
  lastCalibrationResult = result;
  const { w, h, dpr } = fitCanvasDPI(c);
  const ctx = c.getContext('2d');
  ctx.save(); ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  const light = typeof isLightTheme === 'function' ? isLightTheme() : false;
  ctx.fillStyle = light ? '#ffffff' : '#12151a'; ctx.fillRect(0, 0, w, h);
  const preds = result.validation.predictions;
  const vals = preds.flatMap(p => [p.observed, p.predicted]);
  const lo = Math.max(0, Math.min(...vals) * 0.85), hi = Math.max(...vals, 1) * 1.15;
  const padL = 54, padR = 24, padT = 30, padB = 40;
  const pw = Math.max(60, w - padL - padR), ph = Math.max(60, h - padT - padB);
  const tx = v => padL + ((v - lo) / Math.max(0.1, hi - lo)) * pw;
  const ty = v => padT + ph * (1 - (v - lo) / Math.max(0.1, hi - lo));

  ctx.strokeStyle = light ? '#e2e8f0' : 'rgba(148,163,184,0.14)'; ctx.lineWidth = 1;
  for (let i = 0; i <= 4; i++) {
    const f = i / 4, val = lo + f * (hi - lo);
    ctx.beginPath(); ctx.moveTo(padL, ty(val)); ctx.lineTo(w - padR, ty(val)); ctx.stroke();
    ctx.fillStyle = light ? '#64748b' : '#94a3b8'; ctx.font = '10px ui-monospace, Consolas, monospace'; ctx.textAlign = 'right';
    ctx.fillText(val.toFixed(1), padL - 6, ty(val) + 3);
    ctx.textAlign = 'center'; ctx.fillText(val.toFixed(1), tx(val), h - padB + 14);
  }
  ctx.strokeStyle = light ? '#94a3b8' : '#64748b'; ctx.setLineDash([4, 4]);
  ctx.beginPath(); ctx.moveTo(tx(lo), ty(lo)); ctx.lineTo(tx(hi), ty(hi)); ctx.stroke(); ctx.setLineDash([]);
  preds.forEach(p => {
    ctx.fillStyle = '#10b981'; ctx.beginPath(); ctx.arc(tx(p.observed), ty(p.predicted), 6, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = light ? '#0f172a' : '#e2e7ee'; ctx.font = '10px ui-monospace, Consolas, monospace'; ctx.textAlign = 'left';
    ctx.fillText(`s=${p.seed}`, tx(p.observed) + 8, ty(p.predicted) + 3);
  });
  ctx.strokeStyle = light ? '#334155' : '#64748b'; ctx.lineWidth = 1.2;
  ctx.beginPath(); ctx.moveTo(padL, padT); ctx.lineTo(padL, h - padB); ctx.lineTo(w - padR, h - padB); ctx.stroke();
  ctx.fillStyle = light ? '#1e293b' : '#e2e7ee'; ctx.font = 'bold 11.5px system-ui'; ctx.textAlign = 'left';
  ctx.fillText(`Selected v₀ = ${result.selected_speed} m/s · Holdout RMSE = ${result.validation.rmse.toFixed(3)} s`, padL, 18);
  ctx.textAlign = 'center'; ctx.font = '10px system-ui';
  ctx.fillText('Observed RMET (s)', padL + pw / 2, h - 8);
  ctx.restore();
  byId('calibration-summary').innerHTML = `Fitted desired speed <strong>${result.selected_speed} m/s</strong> on training seeds. Held-out RMSE: <strong>${result.validation.rmse.toFixed(3)} s</strong>.`;
}
window.renderCalibrationResult = renderCalibrationResult;

window.redrawEvidenceCharts = () => {
  if (evidenceData) { drawCausalChart(evidenceData); drawMacroChart(evidenceData); }
  renderCalibrationResult(lastCalibrationResult);
};

// ================= BUILDING MULTI-FLOOR NETWORK =================
function syncBuildingFromInputs() {
  bldModel.speed = +byId('bld-speed').value || 1.3;
  bldModel.stair_factor = +byId('bld-stair').value || 0.65;
  bldModel.pre_movement_max = +byId('bld-delay').value || 0;
  bldModel.duration = +byId('bld-duration').value || 180;
  byId('building-json').value = JSON.stringify(bldModel, null, 2);
}

function activeVisibilityAt(time) {
  const vis = Object.fromEntries(bldModel.nodes.map(n => [n.id, Infinity]));
  const events = [...(bldModel.visibility || [])].sort((a, b) => Number(a.time) - Number(b.time));
  for (const ev of events) {
    if (Number(ev.time) <= time && ev.node in vis) vis[ev.node] = Number(ev.meters);
  }
  return vis;
}

function markBuildingDirty() {
  buildingResult = null;
  bldTimeIdx = null;
  const bar = byId('bld-scrubber-bar'); if (bar) bar.hidden = true;
  const lbl = byId('building-time-label'); if (lbl) lbl.textContent = 'Modified';
  const resEl = byId('building-result'); if (resEl) resEl.textContent = 'Topology modified — click Solve Network to update curves.';
  drawBuildingSchematic(null, null);
  drawBuildingChart(null);
}

function _safeEsc(value) {
  if (typeof escHtml === 'function') return escHtml(value);
  return String(value ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

function renderBuildingTables() {
  byId('bld-speed').value = bldModel.speed;
  byId('bld-stair').value = bldModel.stair_factor;
  byId('bld-delay').value = bldModel.pre_movement_max;
  byId('bld-duration').value = bldModel.duration;
  byId('building-json').value = JSON.stringify(bldModel, null, 2);

  // Nodes
  const nWrap = byId('bld-nodes-table');
  nWrap.innerHTML = `<table class="data-table"><thead><tr><th>ID</th><th>Kind</th><th>Floor</th><th></th></tr></thead><tbody>` +
    bldModel.nodes.map((n, i) => `<tr>
      <td><input data-t="node" data-i="${i}" data-k="id" value="${_safeEsc(n.id)}"></td>
      <td><select data-t="node" data-i="${i}" data-k="kind"><option ${n.kind === 'room' ? 'selected' : ''}>room</option><option ${n.kind === 'stair' ? 'selected' : ''}>stair</option><option ${n.kind === 'safe' ? 'selected' : ''}>safe</option></select></td>
      <td><input type="number" data-t="node" data-i="${i}" data-k="floor" value="${_safeEsc(n.floor)}"></td>
      <td><button type="button" class="mini-btn" data-del="nodes" data-i="${i}" aria-label="Delete node">×</button></td>
    </tr>`).join('') + `</tbody></table>`;

  // Links
  const lWrap = byId('bld-links-table');
  lWrap.innerHTML = `<table class="data-table"><thead><tr><th>From</th><th>To</th><th>Kind</th><th>Len (m)</th><th>Cap (/s)</th><th></th></tr></thead><tbody>` +
    bldModel.links.map((l, i) => `<tr>
      <td><input data-t="link" data-i="${i}" data-k="from" value="${_safeEsc(l.from)}"></td>
      <td><input data-t="link" data-i="${i}" data-k="to" value="${_safeEsc(l.to)}"></td>
      <td><select data-t="link" data-i="${i}" data-k="kind"><option ${l.kind === 'corridor' ? 'selected' : ''}>corridor</option><option ${l.kind === 'stair' ? 'selected' : ''}>stair</option></select></td>
      <td><input type="number" step="0.5" data-t="link" data-i="${i}" data-k="length" value="${_safeEsc(l.length)}"></td>
      <td><input type="number" step="0.1" data-t="link" data-i="${i}" data-k="capacity" value="${_safeEsc(l.capacity)}"></td>
      <td><button type="button" class="mini-btn" data-del="links" data-i="${i}" aria-label="Delete link">×</button></td>
    </tr>`).join('') + `</tbody></table>`;

  // Populations
  const pWrap = byId('bld-pops-table');
  pWrap.innerHTML = `<table class="data-table"><thead><tr><th>Node</th><th>Count</th><th></th></tr></thead><tbody>` +
    bldModel.populations.map((p, i) => `<tr>
      <td><input data-t="pop" data-i="${i}" data-k="node" value="${_safeEsc(p.node)}"></td>
      <td><input type="number" min="0" step="1" data-t="pop" data-i="${i}" data-k="count" value="${_safeEsc(p.count)}"></td>
      <td><button type="button" class="mini-btn" data-del="populations" data-i="${i}" aria-label="Delete population">×</button></td>
    </tr>`).join('') + `</tbody></table>`;

  // Visibility events
  const vWrap = byId('bld-vis-table');
  vWrap.innerHTML = `<table class="data-table"><thead><tr><th>Node</th><th>Time (s)</th><th>Vis (m)</th><th></th></tr></thead><tbody>` +
    (bldModel.visibility || []).map((v, i) => `<tr>
      <td><input data-t="vis" data-i="${i}" data-k="node" value="${_safeEsc(v.node)}"></td>
      <td><input type="number" min="0" data-t="vis" data-i="${i}" data-k="time" value="${_safeEsc(v.time)}"></td>
      <td><input type="number" step="0.5" min="0" data-t="vis" data-i="${i}" data-k="meters" value="${_safeEsc(v.meters)}"></td>
      <td><button type="button" class="mini-btn" data-del="visibility" data-i="${i}" aria-label="Delete visibility event">×</button></td>
    </tr>`).join('') + `</tbody></table>`;

  document.querySelectorAll('#view-building input[data-t], #view-building select[data-t]').forEach(el => {
    el.onchange = () => {
      const i = +el.dataset.i, k = el.dataset.k, t = el.dataset.t;
      const arr = t === 'node' ? bldModel.nodes : t === 'link' ? bldModel.links : t === 'pop' ? bldModel.populations : bldModel.visibility;
      if (t === 'pop' && k === 'count') {
        arr[i][k] = Math.max(0, Math.round(Number(el.value) || 0));
        el.value = arr[i][k];
      } else {
        arr[i][k] = el.type === 'number' ? Number(el.value) : el.value;
      }
      byId('building-json').value = JSON.stringify(bldModel, null, 2);
      markBuildingDirty();
    };
  });
  document.querySelectorAll('#view-building button[data-del]').forEach(btn => {
    btn.onclick = () => {
      bldModel[btn.dataset.del].splice(+btn.dataset.i, 1);
      renderBuildingTables();
      markBuildingDirty();
    };
  });
  drawBuildingSchematic(buildingResult, bldTimeIdx);
}

function updateBldZoomReadout() {
  const el = byId('bld-zoom-readout');
  if (el) el.textContent = `${Math.round(bldZoom * 100)}%`;
}

function clipRectEdge(cx, cy, halfW, halfH, dx, dy) {
  if (Math.abs(dx) < 1e-6 && Math.abs(dy) < 1e-6) return [cx, cy];
  const tx = Math.abs(dx) > 1e-6 ? halfW / Math.abs(dx) : Infinity;
  const ty = Math.abs(dy) > 1e-6 ? halfH / Math.abs(dy) : Infinity;
  const t = Math.min(tx, ty);
  return [cx + dx * t, cy + dy * t];
}

function drawBuildingSchematic(result = null, frameIdx = null) {
  const c = byId('building-schematic');
  const wrap = byId('building-schematic-wrap');
  if (!c) return;
  const light = typeof isLightTheme === 'function' ? isLightTheme() : false;
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  const rect = wrap ? wrap.getBoundingClientRect() : c.getBoundingClientRect();
  const wrapW = Math.max(540, Math.round((rect.width || 640) - 2));
  const wrapH = Math.max(336, Math.round((rect.height || 360) - 2));
  const ctx = c.getContext('2d');

  // Empty state
  if (!bldModel.nodes.length) {
    c.style.width = wrapW + 'px'; c.style.height = wrapH + 'px';
    c.width = Math.round(wrapW * dpr); c.height = Math.round(wrapH * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.fillStyle = light ? '#eef1f6' : '#0c0f13'; ctx.fillRect(0, 0, wrapW, wrapH);
    ctx.fillStyle = light ? '#475569' : '#8e9bab'; ctx.font = '12px ui-monospace, Consolas, monospace'; ctx.textAlign = 'center';
    ctx.fillText('No nodes defined. Click + Node or load a building preset.', wrapW / 2, wrapH / 2);
    return;
  }

  // Pre-measure node widths at crisp 12.5px monospace font
  ctx.font = 'bold 12.5px ui-monospace, Consolas, monospace';
  const nodeDims = {};
  let maxNw = 132;
  for (const n of bldModel.nodes) {
    const nw = Math.max(132, Math.ceil(ctx.measureText(String(n.id)).width) + 28);
    nodeDims[n.id] = { w: nw, h: 48 };
    if (nw > maxNw) maxNw = nw;
  }

  const floors = [...new Set(bldModel.nodes.map(n => Number(n.floor)))].sort((a, b) => b - a);
  const maxPerFloor = Math.max(1, ...floors.map(fl => bldModel.nodes.filter(n => Number(n.floor) === fl).length));
  const leftRail = 76, padX = 48, padY = 38;
  const minColStep = Math.max(224, maxNw + 88);
  const rowStep = 104;
  const worldW = Math.max(wrapW, leftRail + maxPerFloor * minColStep + padX);
  const worldH = Math.max(wrapH, floors.length * rowStep + padY * 2);
  c.dataset.worldW = String(worldW);
  c.dataset.worldH = String(worldH);

  const cssW = Math.round(worldW * bldZoom), cssH = Math.round(worldH * bldZoom);
  const bw = Math.max(1, Math.round(cssW * dpr)), bh = Math.max(1, Math.round(cssH * dpr));
  c.style.width = cssW + 'px'; c.style.height = cssH + 'px';
  if (c.width !== bw || c.height !== bh) { c.width = bw; c.height = bh; }

  ctx.save();
  ctx.setTransform(dpr * bldZoom, 0, 0, dpr * bldZoom, 0, 0);

  const bg = light ? '#eef1f6' : '#0c0f13';
  const bandAlt = light ? 'rgba(100,116,139,0.06)' : 'rgba(148,163,184,0.04)';
  const railInk = light ? '#334155' : '#94a3b8';
  const gridCol = light ? 'rgba(100,116,139,0.22)' : 'rgba(148,163,184,0.16)';
  ctx.fillStyle = bg; ctx.fillRect(0, 0, worldW, worldH);

  // Subtle floor bands + positions
  const pos = {};
  const floorH = (worldH - padY * 2) / Math.max(1, floors.length);
  floors.forEach((fl, fi) => {
    const topY = padY + fi * floorH;
    const cy = topY + floorH / 2;
    if (fi % 2 === 1) { ctx.fillStyle = bandAlt; ctx.fillRect(0, topY, worldW, floorH); }
    ctx.strokeStyle = gridCol; ctx.setLineDash([5, 5]); ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(12, topY + floorH); ctx.lineTo(worldW - 12, topY + floorH); ctx.stroke(); ctx.setLineDash([]);
    // Floor badge on left rail
    ctx.fillStyle = light ? '#dce2ea' : '#1d2430';
    ctx.strokeStyle = light ? '#94a3b8' : '#3b4657';
    ctx.lineWidth = 1;
    ctx.beginPath(); ctx.roundRect(12, cy - 13, 48, 26, 3); ctx.fill(); ctx.stroke();
    ctx.fillStyle = railInk; ctx.font = 'bold 11.5px ui-monospace, Consolas, monospace'; ctx.textAlign = 'center';
    ctx.fillText(`FL ${fl}`, 36, cy + 4);

    const fNodes = bldModel.nodes.filter(n => Number(n.floor) === fl);
    fNodes.forEach((n, ni) => {
      const span = worldW - leftRail - padX;
      pos[n.id] = [leftRail + (span * (ni + 0.5)) / fNodes.length, cy];
    });
  });

  // Determine active telemetry snapshot & smoke visibility
  const telem = result?.telemetry || [];
  const hasScrub = telem.length > 0;
  const idx = hasScrub ? Math.max(0, Math.min(telem.length - 1, frameIdx ?? telem.length - 1)) : null;
  const snap = idx !== null ? telem[idx] : null;
  const curTime = snap ? snap.time : 0;
  const curVis = activeVisibilityAt(curTime);

  // Pair maps for bidirectional / parallel / same-floor skip curvature
  const edgeKeys = new Set(bldModel.links.map(l => `${l.from}->${l.to}`));
  const seenPairs = {};
  const deps = result?.link_departures || [];
  const labelQueue = [];
  let skipCount = 0;

  bldModel.links.forEach((l, i) => {
    const a = pos[l.from], b = pos[l.to];
    if (!a || !b) return;
    const isBidi = edgeKeys.has(`${l.to}->${l.from}`);
    const pairKey = `${l.from}->${l.to}`;
    const dupIdx = seenPairs[pairKey] || 0;
    seenPairs[pairKey] = dupIdx + 1;

    const dx = b[0] - a[0], dy = b[1] - a[1], dist = Math.hypot(dx, dy) || 1;
    let nx = -dy / dist, ny = dx / dist;
    let curveOffset = (isBidi ? 28 : 0) + dupIdx * 20;
    // Detect horizontal same-floor skip edge passing over intervening node boxes
    const sameFloor = Math.abs(dy) < 4;
    if (sameFloor) {
      const loX = Math.min(a[0], b[0]) + 10, hiX = Math.max(a[0], b[0]) - 10;
      const blocked = bldModel.nodes.some(n => {
        if (n.id === l.from || n.id === l.to) return false;
        const np = pos[n.id];
        return np && Math.abs(np[1] - a[1]) < 4 && np[0] > loX && np[0] < hiX;
      });
      if (blocked) {
        nx = 0; ny = 1; // route cleanly underneath floor row away from upper stair edges
        curveOffset = 58 + skipCount * 28;
        skipCount += 1;
      }
    }
    const mx = (a[0] + b[0]) / 2 + nx * curveOffset;
    const my = (a[1] + b[1]) / 2 + ny * curveOffset;

    const visMin = Math.min(curVis[l.from] ?? Infinity, curVis[l.to] ?? Infinity);
    const closedBySmoke = snap && visMin < 1.0;

    // Clip endpoints cleanly to node boxes along tangent
    const dB = nodeDims[l.to] || { w: 132, h: 48 };
    const dA = nodeDims[l.from] || { w: 132, h: 48 };
    const startPt = clipRectEdge(a[0], a[1], dA.w / 2, dA.h / 2, mx - a[0], my - a[1]);
    const endDirX = mx - b[0], endDirY = my - b[1];
    const endPt = clipRectEdge(b[0], b[1], dB.w / 2 + 2, dB.h / 2 + 2, endDirX, endDirY);

    ctx.strokeStyle = closedBySmoke ? '#ef4444' : (l.kind === 'stair' ? '#f59e0b' : (light ? '#0284c7' : '#38bdf8'));
    ctx.lineWidth = Math.min(4.5, 1.8 + Number(l.capacity || 1) * 0.7);
    if (closedBySmoke) ctx.setLineDash([6, 4]);
    ctx.beginPath();
    ctx.moveTo(startPt[0], startPt[1]);
    ctx.quadraticCurveTo(mx, my, endPt[0], endPt[1]);
    ctx.stroke();
    ctx.setLineDash([]);

    // Arrowhead pointing into destination node boundary
    const ang = Math.atan2(endPt[1] - my, endPt[0] - mx);
    const ah = 9;
    ctx.fillStyle = ctx.strokeStyle;
    ctx.beginPath();
    ctx.moveTo(endPt[0], endPt[1]);
    ctx.lineTo(endPt[0] - ah * Math.cos(ang - 0.42), endPt[1] - ah * Math.sin(ang - 0.42));
    ctx.lineTo(endPt[0] - ah * Math.cos(ang + 0.42), endPt[1] - ah * Math.sin(ang + 0.42));
    ctx.closePath(); ctx.fill();

    // Queue label midpoint on quadratic curve (t = 0.5) to render above nodes
    const lx = 0.25 * startPt[0] + 0.5 * mx + 0.25 * endPt[0];
    const ly = 0.25 * startPt[1] + 0.5 * my + 0.25 * endPt[1];
    const label = closedBySmoke
      ? 'CLOSED'
      : (deps[i] !== undefined ? `${deps[i]} ped · ${l.capacity}/s` : `${l.length}m · ${l.capacity}/s`);
    labelQueue.push({ lx, ly, label, closedBySmoke });
  });

  // Nodes
  const occ = snap?.occupants || {};
  const initPop = Object.fromEntries(bldModel.populations.map(p => [p.node, p.count]));
  const smokeEver = new Set((bldModel.visibility || []).filter(v => Number(v.meters) < 1.0).map(v => v.node));

  bldModel.nodes.forEach(n => {
    const p = pos[n.id]; if (!p) return;
    const { w: nw, h: nh } = nodeDims[n.id];
    const x0 = p[0] - nw / 2, y0 = p[1] - nh / 2;
    const isSmokeNow = snap && (curVis[n.id] ?? Infinity) < 1.0;
    const isSmokeWarn = !snap && smokeEver.has(n.id);
    const accent = isSmokeNow || isSmokeWarn ? '#ef4444' : (n.kind === 'safe' ? '#10b981' : n.kind === 'stair' ? '#f59e0b' : '#3b82f6');
    const cardFill = light ? '#ffffff' : (n.kind === 'safe' ? '#0b261f' : n.kind === 'stair' ? '#271a0a' : '#182230');

    // Subtle shadow
    ctx.fillStyle = light ? 'rgba(15,23,42,0.08)' : 'rgba(0,0,0,0.45)';
    ctx.beginPath(); ctx.roundRect(x0 + 2, y0 + 2, nw, nh, 4); ctx.fill();

    // Box fill & stroke
    ctx.fillStyle = cardFill;
    ctx.strokeStyle = isSmokeNow || isSmokeWarn ? '#ef4444' : (light ? '#94a3b8' : accent);
    ctx.lineWidth = isSmokeNow ? 2.2 : 1.4;
    ctx.beginPath(); ctx.roundRect(x0, y0, nw, nh, 4); ctx.fill(); ctx.stroke();

    // Color-coded left bar
    ctx.fillStyle = accent;
    ctx.fillRect(x0, y0 + 1, 5, nh - 2);

    // Line 1: bold crisp node ID
    ctx.fillStyle = light ? '#0f172a' : '#f1f5f9';
    ctx.font = 'bold 12.5px ui-monospace, Consolas, monospace';
    ctx.textAlign = 'center';
    ctx.fillText(String(n.id), p[0] + 2, p[1] - 4);

    // Line 2: kind + live/initial occupancy
    const sub = snap
      ? (n.kind === 'safe' ? `safe · Arr ${occ[n.id] ?? 0}` : `${n.kind} · Occ ${occ[n.id] ?? 0}`)
      : `${n.kind} · Init ${initPop[n.id] ?? 0}`;
    ctx.fillStyle = light ? '#475569' : '#9fb0c4';
    ctx.font = '10.5px ui-monospace, Consolas, monospace';
    ctx.fillText(sub, p[0] + 2, p[1] + 13);

    // Smoke tag
    if (isSmokeNow || isSmokeWarn) {
      ctx.fillStyle = '#ef4444';
      ctx.beginPath(); ctx.roundRect(x0 + nw - 44, y0 - 9, 44, 15, 2); ctx.fill();
      ctx.fillStyle = '#ffffff'; ctx.font = 'bold 8.5px ui-monospace, Consolas, monospace';
      ctx.fillText('SMOKE', x0 + nw - 22, y0 + 1.5);
    }
  });

  // Pass 3: Render link label pills ABOVE nodes so text is never occluded
  ctx.font = 'bold 10px ui-monospace, Consolas, monospace';
  ctx.textAlign = 'center';
  for (const { lx, ly, label, closedBySmoke } of labelQueue) {
    const tw = ctx.measureText(label).width + 10;
    ctx.fillStyle = light ? 'rgba(255,255,255,0.96)' : 'rgba(15,20,28,0.96)';
    ctx.strokeStyle = closedBySmoke ? '#ef4444' : (light ? '#cbd5e1' : '#334155');
    ctx.lineWidth = 1;
    ctx.beginPath(); ctx.roundRect(lx - tw / 2, ly - 8.5, tw, 16, 3); ctx.fill(); ctx.stroke();
    ctx.fillStyle = closedBySmoke ? '#ef4444' : (light ? '#0f172a' : '#e2e8f0');
    ctx.fillText(label, lx, ly + 3);
  }
  ctx.restore();
}

function drawBuildingChart(result) {
  const c = byId('building-chart');
  if (!c) return;
  const { w, h, dpr } = fitCanvasDPI(c);
  const ctx = c.getContext('2d');
  ctx.save(); ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  const light = typeof isLightTheme === 'function' ? isLightTheme() : false;
  ctx.fillStyle = light ? '#ffffff' : '#12151a'; ctx.fillRect(0, 0, w, h);

  if (!result?.telemetry?.length) {
    ctx.strokeStyle = light ? 'rgba(100,116,139,0.22)' : 'rgba(148,163,184,0.16)';
    ctx.setLineDash([4, 4]); ctx.strokeRect(12, 12, Math.max(0, w - 24), Math.max(0, h - 24)); ctx.setLineDash([]);
    ctx.fillStyle = light ? '#475569' : '#8e9bab';
    ctx.font = '11.5px ui-monospace, Consolas, monospace'; ctx.textAlign = 'center';
    ctx.fillText('Click "Solve Network" to compute evacuation curves.', w / 2, h / 2 + 4);
    ctx.restore(); return;
  }

  const rows = result.telemetry;
  const tMax = Math.max(1, rows.at(-1).time);
  const nMax = Math.max(1, result.agents);
  const padL = 50, padR = 20, padT = 32, padB = 46;
  const pw = Math.max(60, w - padL - padR), ph = Math.max(60, h - padT - padB);
  const xAt = t => padL + (t / tMax) * pw;
  const yAt = v => padT + ph * (1 - v / nMax);

  ctx.strokeStyle = light ? '#e2e8f0' : 'rgba(148,163,184,0.16)'; ctx.lineWidth = 1;
  for (let i = 0; i <= 4; i++) {
    const gy = padT + (ph * i) / 4;
    ctx.beginPath(); ctx.moveTo(padL, gy); ctx.lineTo(w - padR, gy); ctx.stroke();
    ctx.fillStyle = light ? '#64748b' : '#94a3b8'; ctx.font = '10px ui-monospace, Consolas, monospace'; ctx.textAlign = 'right';
    ctx.fillText(Math.round(nMax * (1 - i / 4)), padL - 6, gy + 3);
  }
  // X-axis ticks
  ctx.textAlign = 'center';
  for (let i = 0; i <= 4; i++) {
    const tv = (tMax * i) / 4;
    ctx.fillStyle = light ? '#64748b' : '#94a3b8';
    ctx.fillText(`${Math.round(tv)}s`, xAt(tv), h - padB + 15);
  }
  // Axes
  ctx.strokeStyle = light ? '#334155' : '#64748b'; ctx.lineWidth = 1.2;
  ctx.beginPath(); ctx.moveTo(padL, padT); ctx.lineTo(padL, h - padB); ctx.lineTo(w - padR, h - padB); ctx.stroke();

  const plot = (key, color) => {
    ctx.strokeStyle = color; ctx.lineWidth = 2.2; ctx.beginPath();
    rows.forEach((r, i) => { if (i === 0) ctx.moveTo(xAt(r.time), yAt(r[key])); else ctx.lineTo(xAt(r.time), yAt(r[key])); });
    ctx.stroke();
  };
  plot('evacuated', '#10b981');
  plot('remaining', '#ef4444');

  // Vertical marker at scrubbed time
  if (bldTimeIdx !== null && rows[bldTimeIdx]) {
    const mx = xAt(rows[bldTimeIdx].time);
    ctx.strokeStyle = light ? '#1d4ed8' : '#60a5fa'; ctx.lineWidth = 1.3; ctx.setLineDash([4, 3]);
    ctx.beginPath(); ctx.moveTo(mx, padT); ctx.lineTo(mx, h - padB); ctx.stroke(); ctx.setLineDash([]);
  }

  ctx.fillStyle = light ? '#1e293b' : '#e2e7ee'; ctx.font = 'bold 11.5px system-ui'; ctx.textAlign = 'left';
  ctx.fillText(`Network Evacuation · ${result.evacuated}/${result.agents} exited`, padL, 19);
  ctx.font = '10px system-ui';
  ctx.fillStyle = '#10b981'; ctx.fillRect(padL, h - 14, 12, 3);
  ctx.fillStyle = light ? '#334155' : '#cbd5e1'; ctx.fillText('Evacuated', padL + 16, h - 9);
  ctx.fillStyle = '#ef4444'; ctx.fillRect(padL + 95, h - 14, 12, 3);
  ctx.fillStyle = light ? '#334155' : '#cbd5e1'; ctx.fillText('Remaining', padL + 111, h - 9);
  ctx.restore();
}

async function runBuildingSim(opts = {}) {
  syncBuildingFromInputs();
  byId('building-result').textContent = 'Running multi-floor network…';
  try {
    const res = await fetch('/api/building', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(bldModel) });
    const data = await res.json();
    if (!res.ok) throw Error(typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail));
    buildingResult = data;
    bldTimeIdx = Math.max(0, (data.telemetry?.length || 1) - 1);
    const bar = byId('bld-scrubber-bar'), sl = byId('bld-time-slider'), ro = byId('bld-time-readout');
    if (bar && sl && data.telemetry?.length) {
      bar.hidden = false;
      sl.max = Math.max(0, data.telemetry.length - 1);
      sl.value = bldTimeIdx;
      if (ro) ro.textContent = `t=${data.telemetry[bldTimeIdx].time.toFixed(1)} s`;
    }
    byId('building-time-label').textContent = `t=${data.time.toFixed(1)} s`;
    byId('building-kpis').innerHTML =
      `<div class="cae-kpi"><span>EVACUATED</span><strong>${data.evacuated}/${data.agents}</strong></div>` +
      `<div class="cae-kpi"><span>COMPLETION</span><strong>${data.completion_time ? data.completion_time.toFixed(1) + ' s' : 'Censored'}</strong></div>` +
      `<div class="cae-kpi"><span>NODES</span><strong>${bldModel.nodes.length}</strong></div>` +
      `<div class="cae-kpi"><span>SMOKE EVENTS</span><strong>${(bldModel.visibility || []).length}</strong></div>`;
    byId('building-result').textContent = data.assumptions;
    drawBuildingSchematic(data, bldTimeIdx);
    drawBuildingChart(data);
  } catch (err) {
    byId('building-result').textContent = err.message;
    if (!opts.silent) notify(err.message);
  }
}

window.onPresetsLoaded = presets => {
  const bp = byId('building-preset');
  if (bp && presets.buildings) {
    bp.replaceChildren(new Option('Load building preset…', ''));
    for (const b of presets.buildings) bp.append(new Option(b.title, b.id));
  }
};

function setupSchematicPanZoom() {
  const wrap = byId('building-schematic-wrap');
  if (!wrap) return;
  wrap.addEventListener('pointerdown', e => {
    if (e.button !== 0) return;
    bldDrag = { x: e.clientX, y: e.clientY, sl: wrap.scrollLeft, st: wrap.scrollTop };
    wrap.setPointerCapture(e.pointerId);
  });
  wrap.addEventListener('pointermove', e => {
    if (!bldDrag) return;
    wrap.scrollLeft = bldDrag.sl - (e.clientX - bldDrag.x);
    wrap.scrollTop = bldDrag.st - (e.clientY - bldDrag.y);
  });
  wrap.addEventListener('pointerup', () => { bldDrag = null; });
  wrap.addEventListener('wheel', e => {
    if (e.ctrlKey || e.metaKey) {
      e.preventDefault();
      bldZoom = Math.max(0.45, Math.min(2.5, Number((bldZoom * (e.deltaY < 0 ? 1.15 : 0.87)).toFixed(2))));
      updateBldZoomReadout();
      drawBuildingSchematic(buildingResult, bldTimeIdx);
    }
  }, { passive: false });
  byId('bld-zoom-in').onclick = () => { bldZoom = Math.min(2.5, Number((bldZoom * 1.2).toFixed(2))); updateBldZoomReadout(); drawBuildingSchematic(buildingResult, bldTimeIdx); };
  byId('bld-zoom-out').onclick = () => { bldZoom = Math.max(0.45, Number((bldZoom / 1.2).toFixed(2))); updateBldZoomReadout(); drawBuildingSchematic(buildingResult, bldTimeIdx); };
  byId('bld-zoom-fit').onclick = () => {
    const c = byId('building-schematic');
    const r = wrap.getBoundingClientRect();
    const ww = Number(c?.dataset.worldW) || r.width || 640;
    const wh = Number(c?.dataset.worldH) || r.height || 360;
    bldZoom = Math.max(0.45, Math.min(1.0, Math.min(((r.width || 640) - 4) / ww, ((r.height || 360) - 4) / wh)));
    bldZoom = Number(bldZoom.toFixed(2));
    wrap.scrollLeft = 0; wrap.scrollTop = 0;
    updateBldZoomReadout();
    drawBuildingSchematic(buildingResult, bldTimeIdx);
  };
  byId('bld-time-slider').oninput = e => {
    bldTimeIdx = +e.target.value;
    const snap = buildingResult?.telemetry?.[bldTimeIdx];
    if (snap) {
      if (byId('bld-time-readout')) byId('bld-time-readout').textContent = `t=${snap.time.toFixed(1)} s`;
      if (byId('building-time-label')) byId('building-time-label').textContent = `t=${snap.time.toFixed(1)} s`;
    }
    drawBuildingSchematic(buildingResult, bldTimeIdx);
    drawBuildingChart(buildingResult);
  };
}

function setupExtensions() {
  byId('load-evidence').onclick = loadEvidence;
  byId('export-evidence').onclick = () => {
    if (evidenceData) downloadJSON('hermes-report.json', evidenceData);
    else notify('HERMES report not loaded yet.');
  };
  const calSample = [
    { seed: 7, split: 'train', rmet: 14.2 },
    { seed: 11, split: 'train', rmet: 13.8 },
    { seed: 19, split: 'validation', rmet: 14.0 },
  ];
  byId('calibration-json').value = JSON.stringify(calSample, null, 2);
  drawEmptyEvidenceCanvas(byId('calibration-chart'), 'Click "Fit & Validate" to populate RMET parity plot.');
  byId('cal-sample-btn').onclick = () => {
    byId('calibration-json').value = JSON.stringify(calSample, null, 2);
  };
  byId('calibration-file').onchange = async e => {
    const f = e.target.files[0]; if (!f) return;
    byId('calibration-json').value = await f.text();
  };
  byId('start-calibration').onclick = () => {
    try {
      const obs = JSON.parse(byId('calibration-json').value);
      launchStudy({ mode: 'calibration', controls: controls(), speeds: numberList('calibration-speeds'), observations: obs });
    } catch (err) { notify(err.message); }
  };

  byId('building-preset').onchange = e => {
    const b = (presetsCache.buildings || []).find(x => x.id === e.target.value);
    if (!b) return;
    bldModel = structuredClone(b.network); buildingResult = null; bldTimeIdx = null;
    const wrap = byId('building-schematic-wrap'); if (wrap) { wrap.scrollLeft = 0; wrap.scrollTop = 0; }
    renderBuildingTables();
    byId('bld-zoom-fit')?.click();
    runBuildingSim();
    e.target.value = '';
  };
  window.loadBuildingPresetById = id => {
    const b = (presetsCache.buildings || []).find(x => x.id === id);
    if (!b) return;
    bldModel = structuredClone(b.network); buildingResult = null; bldTimeIdx = null;
    const wrap = byId('building-schematic-wrap'); if (wrap) { wrap.scrollLeft = 0; wrap.scrollTop = 0; }
    renderBuildingTables();
    byId('bld-zoom-fit')?.click();
    runBuildingSim();
  };
  byId('run-building').onclick = () => runBuildingSim();
  byId('export-building').onclick = () => {
    downloadJSON('building-network.json', buildingResult ?? { model: bldModel, status: 'unsolved' });
    notify(buildingResult ? 'Exported building simulation results.' : 'Exported unsolved building network model.');
  };
  byId('bld-add-node').onclick = () => { bldModel.nodes.push({ id: `n${bldModel.nodes.length + 1}`, kind: 'room', floor: 0 }); renderBuildingTables(); markBuildingDirty(); };
  byId('bld-add-link').onclick = () => { if (bldModel.nodes.length >= 2) { bldModel.links.push({ from: bldModel.nodes[0].id, to: bldModel.nodes[1].id, kind: 'corridor', length: 6, capacity: 1.5 }); renderBuildingTables(); markBuildingDirty(); } };
  byId('bld-add-pop').onclick = () => { if (bldModel.nodes.length) { bldModel.populations.push({ node: bldModel.nodes[0].id, count: 10 }); renderBuildingTables(); markBuildingDirty(); } };
  byId('bld-add-vis').onclick = () => { if (bldModel.nodes.length) { bldModel.visibility = bldModel.visibility || []; bldModel.visibility.push({ node: bldModel.nodes[0].id, time: 30, meters: 3.0 }); renderBuildingTables(); markBuildingDirty(); } };
  byId('bld-apply-json').onclick = () => {
    try { bldModel = JSON.parse(byId('building-json').value); renderBuildingTables(); markBuildingDirty(); notify('Synced building model from JSON.'); }
    catch (err) { notify(err.message); }
  };
  ['bld-speed', 'bld-stair', 'bld-delay', 'bld-duration'].forEach(id => byId(id).onchange = () => { syncBuildingFromInputs(); markBuildingDirty(); });
  window.addEventListener('resize', () => {
    if (document.body.dataset.workspace === 'evidence') window.redrawEvidenceCharts();
    if (document.body.dataset.workspace === 'building') { drawBuildingSchematic(buildingResult, bldTimeIdx); drawBuildingChart(buildingResult); }
  });

  setupSchematicPanZoom();
  renderBuildingTables();
  runBuildingSim({ silent: true });
  loadEvidence();
}

setupExtensions();
