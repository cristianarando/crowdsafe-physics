/* Post-Processor Replay Buffer, Synchronized A/B Comparison & Dense Agent Probe Table */
'use strict';

let replayIndex = 0;
let replayTimer = null;
let runA = null;
let runB = null;

function sampledExposure(id, time) {
  let value = 0;
  for (let j = 1; j < recorded.length && recorded[j].time <= time; j++) {
    const before = recorded[j - 1];
    const i = before.ids.indexOf(id);
    if (i >= 0 && (before.pressure[i] ?? 0) > (before.config?.physics?.risk_threshold ?? 1600)) {
      value += recorded[j].time - before.time;
    }
  }
  return value;
}

function updateAgentInspector() {
  const probeEl = byId('agent-probe'), infoEl = byId('agent-info'), sparkWrap = byId('agent-spark-wrap');
  if (!displayFrame || !probeEl || !infoEl) return;
  const ids = displayFrame.ids || [];
  const prev = selectedAgentId !== null ? String(selectedAgentId) : probeEl.value;
  probeEl.replaceChildren(new Option('Click agent…', ''), ...ids.map(id => new Option(`#${id}`, String(id))));
  if (ids.includes(+prev)) { probeEl.value = prev; selectedAgentId = +prev; }
  const idx = ids.indexOf(selectedAgentId);
  if (idx < 0) {
    infoEl.innerHTML = '<p class="prop-note">Click any pedestrian in 2D Plan viewport to inspect kinematics.</p>';
    if (sparkWrap) sparkWrap.hidden = true;
    return;
  }
  const pos = displayFrame.positions[idx], vel = displayFrame.velocities?.[idx] || [0, 0];
  const spd = Math.hypot(vel[0], vel[1]), v0 = displayFrame.desired_speeds?.[idx] ?? 0;
  const load = displayFrame.pressure?.[idx] ?? 0, vd = displayFrame.voronoi_density?.[idx] ?? 0;
  const los = vd < 0.31 ? 'A' : vd < 0.43 ? 'B' : vd < 0.72 ? 'C' : vd < 1.08 ? 'D' : vd < 2.17 ? 'E' : 'F';
  const exp = sampledExposure(selectedAgentId, displayFrame.time);
  const st = displayFrame.arch_members?.includes(selectedAgentId) ? 'ARCH' : displayFrame.time < (displayFrame.start_times?.[idx] ?? 0) ? 'WAIT' : 'MOVE';
  infoEl.innerHTML = `<table class="prop-grid">
    <tr><td class="p-lbl">State</td><td class="p-val">${st}</td><td class="p-unit">—</td></tr>
    <tr><td class="p-lbl">Position</td><td class="p-val">${pos[0].toFixed(2)}, ${pos[1].toFixed(2)}</td><td class="p-unit">m</td></tr>
    <tr><td class="p-lbl">Radius rᵢ</td><td class="p-val">${(displayFrame.radii[idx] ?? 0.3).toFixed(3)}</td><td class="p-unit">m</td></tr>
    <tr><td class="p-lbl">Speed / v₀</td><td class="p-val">${spd.toFixed(2)} / ${v0.toFixed(2)}</td><td class="p-unit">m/s</td></tr>
    <tr><td class="p-lbl">Radial Load</td><td class="p-val">${load.toFixed(1)}</td><td class="p-unit">N/m</td></tr>
    <tr><td class="p-lbl">Voronoi ρᵢ</td><td class="p-val">${vd.toFixed(2)} (LoS ${los})</td><td class="p-unit">p/m²</td></tr>
    <tr><td class="p-lbl">Exposure</td><td class="p-val">${exp.toFixed(2)}</td><td class="p-unit">s</td></tr>
    <tr><td class="p-lbl">Target Exit</td><td class="p-val">E${(displayFrame.exit_assignments?.[idx] ?? 0) + 1}</td><td class="p-unit">—</td></tr>
  </table>`;
  if (sparkWrap && agentHistory.length >= 2) {
    sparkWrap.hidden = false;
    const c = byId('agent-spark'), { w, h, dpr } = fitCanvasDPI(c), ctx = c.getContext('2d');
    ctx.save(); ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.fillStyle = themeToken('--chart-bg'); ctx.fillRect(0, 0, w, h);
    const t0 = agentHistory[0].t, span = Math.max(0.5, agentHistory.at(-1).t - t0);
    const pMax = Math.max(1600, ...agentHistory.map(a => a.p)), vMax = Math.max(1, ...agentHistory.map(a => a.v));
    ctx.strokeStyle = '#ef4444'; ctx.lineWidth = 1.4; ctx.beginPath();
    agentHistory.forEach((a, i) => { const x = 2 + ((a.t - t0) / span) * (w - 4), y = h - 4 - (a.p / pMax) * (h - 8); if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y); });
    ctx.stroke();
    ctx.strokeStyle = '#06b6d4'; ctx.lineWidth = 1.3; ctx.beginPath();
    agentHistory.forEach((a, i) => { const x = 2 + ((a.t - t0) / span) * (w - 4), y = h - 4 - (a.v / vMax) * (h - 8); if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y); });
    ctx.stroke(); ctx.restore();
  }
}
window.updateAgentInspector = updateAgentInspector;

function drawEmptyCanvas(canvas, msg) {
  if (!canvas) return;
  const { w, h, dpr } = fitCanvasDPI(canvas);
  const ctx = canvas.getContext('2d');
  ctx.save(); ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  const light = typeof isLightTheme === 'function' ? isLightTheme() : false;
  ctx.fillStyle = light ? '#eef1f6' : '#0c0f13'; ctx.fillRect(0, 0, w, h);
  ctx.strokeStyle = light ? 'rgba(100,116,139,0.22)' : 'rgba(148,163,184,0.16)';
  ctx.setLineDash([4, 4]); ctx.strokeRect(12, 12, Math.max(0, w - 24), Math.max(0, h - 24)); ctx.setLineDash([]);
  ctx.fillStyle = light ? '#475569' : '#8e9bab';
  ctx.font = '11.5px ui-monospace, Consolas, monospace';
  ctx.textAlign = 'center';
  ctx.fillText(msg, w / 2, h / 2 + 4);
  ctx.restore();
}

function renderReplayCanvas(state) {
  const c = byId('replay-canvas');
  const kpi = byId('replay-kpi-strip');
  if (!c) return;
  if (!state || !state.room) {
    drawEmptyCanvas(c, 'Run a simulation in Model & Sim to populate replay frames.');
    if (kpi) kpi.textContent = 't=— | Evac — | P=— N/m | Q=— /s | Arch —';
    return;
  }
  const total = state.config?.n_agents ?? (state.evacuated + (state.positions?.length || 0));
  if (kpi) {
    kpi.textContent = `t=${state.time.toFixed(2)}s | Evac ${state.evacuated}/${total} | P=${Math.round(state.peak_pressure ?? 0)} N/m | Q=${(state.flow ?? 0).toFixed(2)} /s | Arch ${state.arch_active ? 'LOCK' : 'CLR'}`;
  }
  renderCADScene(c, state, {
    camera: { mode: '2d', zoom: 1.0, panX: 0, panY: 0 },
    forces: byId('rep-forces')?.checked ?? true,
    voronoi: byId('rep-voronoi')?.checked ?? false,
    paths: byId('rep-trails')?.checked ?? true,
    velocity: byId('rep-vectors')?.checked ?? false,
    gates: byId('rep-gates')?.checked ?? true,
    density: false,
  });
}

function displayAnalysis(state) {
  if (!state) return;
  draw(state);
  updateTelemetryUI(state);
  updateAgentInspector();
  renderReplayCanvas(state);
}

function compareFrames(time) {
  const specs = [['compare-a', 'compare-label-a', 'Run A', runA], ['compare-b', 'compare-label-b', 'Run B', runB]];
  const summary = [];
  for (const [cid, lid, label, run] of specs) {
    const lbl = byId(lid), canvas = byId(cid);
    if (!run?.length) {
      if (lbl) lbl.textContent = `${label} · not captured`;
      drawEmptyCanvas(canvas, `${label} empty — click "Capture current → ${label.slice(-1)}"`);
      summary.push(`${label}: —`);
      continue;
    }
    const frame = run.reduce((best, f) => Math.abs(f.time - time) < Math.abs(best.time - time) ? f : best, run[0]);
    renderCADScene(canvas, frame, { isCompare: true });
    if (lbl) lbl.textContent = `${label} | t=${frame.time.toFixed(2)}s | ${frame.evacuated}/${frame.config.n_agents} exited | P=${Math.round(frame.peak_pressure)} N/m`;
    summary.push(`${label}: t=${frame.time.toFixed(2)}s`);
  }
  byId('compare-info').textContent = summary.join(' | ');
}

function updateAnalysisView() {
  const frame = replayMode ? recorded[replayIndex] : (displayFrame || lastState);
  renderReplayCanvas(frame || null);
  compareFrames(frame?.time ?? 0);
}
window.updateAnalysisView = updateAnalysisView;

function seek(index) {
  if (!recorded.length) { notify('No recorded frames yet. Run the simulation first.'); return; }
  replayMode = true; send('pause');
  replayIndex = Math.max(0, Math.min(recorded.length - 1, index));
  byId('replay-time').value = replayIndex;
  displayAnalysis(recorded[replayIndex]);
  compareFrames(recorded[replayIndex].time);
  byId('replay-info').textContent = `REPLAY | t=${recorded[replayIndex].time.toFixed(2)}s | ${replayIndex + 1}/${recorded.length}`;
}

receiveHandlers.push((state, isNewRun) => {
  if (isNewRun) { clearInterval(replayTimer); replayTimer = null; replayMode = false; byId('replay-play').textContent = 'Play Replay'; }
  if (!recorded.length || state.time !== recorded.at(-1).time) {
    recorded.push(structuredClone(state));
    if (recorded.length > 2000) recorded.shift();
  }
  const s = byId('replay-time'); if (s) s.max = Math.max(0, recorded.length - 1);
  if (!replayMode) {
    replayIndex = recorded.length - 1; if (s) s.value = replayIndex;
    byId('replay-info').textContent = `LIVE | ${recorded.length} frames | t=${state.time.toFixed(2)}s`;
    updateAgentInspector();
    if (document.body.dataset.workspace === 'analysis') {
      renderReplayCanvas(state);
      compareFrames(state.time);
    }
  }
});

['rep-forces', 'rep-voronoi', 'rep-trails', 'rep-vectors', 'rep-gates'].forEach(id => {
  byId(id)?.addEventListener('change', () => updateAnalysisView());
});
byId('agent-probe').onchange = () => {
  selectedAgentId = byId('agent-probe').value === '' ? null : +byId('agent-probe').value;
  agentHistory = []; updateAgentInspector();
  if (displayFrame) renderCADScene(byId('room'), displayFrame, { camera });
  if (document.body.dataset.workspace === 'analysis') renderReplayCanvas(displayFrame);
};
byId('replay-time').oninput = e => seek(+e.target.value);
byId('replay-back').onclick = () => seek(replayIndex - 1);
byId('replay-next').onclick = () => seek(replayIndex + 1);
byId('replay-live').onclick = () => { clearInterval(replayTimer); replayTimer = null; replayMode = false; byId('replay-play').textContent = 'Play Replay'; if (lastState) displayAnalysis(lastState); };
byId('replay-play').onclick = () => {
  if (replayTimer) { clearInterval(replayTimer); replayTimer = null; byId('replay-play').textContent = 'Play Replay'; return; }
  if (recorded.length <= 1) { notify('Run the simulation briefly to record frames before playing replay.'); return; }
  if (replayIndex >= recorded.length - 1) replayIndex = 0;
  byId('replay-play').textContent = 'Pause'; seek(replayIndex);
  replayTimer = setInterval(() => {
    if (replayIndex >= recorded.length - 1) { clearInterval(replayTimer); replayTimer = null; byId('replay-play').textContent = 'Play Replay'; }
    else seek(replayIndex + 1);
  }, 70);
};
byId('replay-export').onclick = () => {
  if (!recorded.length) { notify('No recorded frames to export.'); return; }
  downloadJSON('crowdsafe-replay.json', { schema_version: 3, frames: recorded });
};
byId('capture-a').onclick = () => {
  if (!recorded.length) { notify('No frames recorded yet — run simulation first.'); return; }
  runA = structuredClone(recorded); compareFrames(displayFrame?.time ?? 0); notify(`Captured Run A (${runA.length} frames).`);
};
byId('capture-b').onclick = () => {
  if (!recorded.length) { notify('No frames recorded yet — run simulation first.'); return; }
  runB = structuredClone(recorded); compareFrames(displayFrame?.time ?? 0); notify(`Captured Run B (${runB.length} frames).`);
};
window.addEventListener('resize', () => {
  if (document.body.dataset.workspace === 'analysis') updateAnalysisView();
});
