/* Replicated Experiments, Sobol Sensitivity, Differential Evolution & Study Archive */
'use strict';

let candidateA = null;
let candidateB = null;
let activeJob = null;
let activeJobMode = null;
let studyResult = null;
let pollTimer = null;

function numberList(id) {
  const text = byId(id).value.trim();
  if (!text) return [];
  const values = text.split(',').map(x => Number(x.trim()));
  if (values.some(v => !Number.isFinite(v))) throw Error('Enter comma-separated finite numbers.');
  return values;
}

function summarizeCandidate(c) {
  if (!c) return 'Not saved';
  const r = c.room;
  const geom = r ? `${r.width}×${r.height}m (${r.pillars?.length ?? 0}p, ${r.exits?.length ?? 0}e)` : `8×8m (w=${c.exit_width}m, p=${c.pillar ? 1 : 0})`;
  return `N=${c.crowd} · v₀=${c.speed} m/s · λ=${c.anisotropy_lambda} · ${geom}`;
}

function renderCandidateDiff() {
  const box = byId('cand-diff');
  if (!box) return;
  if (!candidateA || !candidateB) { box.textContent = ''; return; }
  const diffs = [];
  for (const k of ['speed', 'crowd', 'exit_width', 'pillar', 'duration', 'dt', 'method', 'tau', 'A', 'B', 'anisotropy_lambda', 'speed_spread', 'pre_movement_max', 'radius', 'group_size', 'cohesion', 'congestion_weight']) {
    if (candidateA[k] !== candidateB[k]) diffs.push(`${k}: ${candidateA[k]} → ${candidateB[k]}`);
  }
  if (JSON.stringify(candidateA.room) !== JSON.stringify(candidateB.room)) diffs.push('room geometry changed');
  box.textContent = diffs.length ? 'Diff (A → B): ' + diffs.join(' · ') : 'A and B currently have identical settings.';
}

async function launchStudy(request) {
  try {
    const res = await fetch('/api/studies', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(request),
    });
    const data = await res.json();
    if (!res.ok) throw Error(typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail));
    activeJob = data.id; activeJobMode = request.mode || 'study'; studyResult = null;
    byId('study-results').replaceChildren();
    byId('studio-empty-results').hidden = true;
    byId('study-progress').textContent = `Running ${activeJobMode}…`;
    if (activeJobMode === 'calibration') {
      const calSum = byId('calibration-summary');
      if (calSum) calSum.textContent = 'Running calibration…';
    } else if (typeof window.navigate === 'function') {
      window.navigate('experiments', 'results');
    }
    clearTimeout(pollTimer);
    pollStudy();
  } catch (err) {
    byId('study-progress').textContent = err.message;
    if (request.mode === 'calibration' && byId('calibration-summary')) byId('calibration-summary').textContent = err.message;
    notify(err.message);
  }
}

async function pollStudy() {
  if (!activeJob) return;
  try {
    const res = await fetch('/api/studies/' + activeJob);
    if (!res.ok) throw Error('Study unavailable.');
    const job = await res.json();
    const statusTxt = `${job.status}: ${job.completed}/${job.total} completed` + (job.error ? ` · ${job.error}` : '');
    byId('study-progress').textContent = statusTxt;
    byId('studio-job-status').textContent = statusTxt;
    if (activeJobMode === 'calibration' && byId('calibration-summary')) {
      byId('calibration-summary').textContent = `Calibration ${statusTxt}`;
    }
    if (job.status === 'running') {
      pollTimer = setTimeout(pollStudy, 1000);
    } else {
      studyResult = job.result;
      renderStudy(job.result);
      refreshArchive();
      if (job.status === 'complete' && activeJobMode !== 'calibration' && document.body.dataset.workspace !== 'experiments') {
        notify('Study complete! Open Parametric Studies → Results & Archive.');
      }
      if (job.status === 'complete' && activeJobMode === 'calibration') {
        notify('RMET calibration complete!');
      }
    }
  } catch (err) {
    byId('study-progress').textContent = err.message;
  }
}

function drawParetoCanvas(canvas, result) {
  const { w, h, dpr } = fitCanvasDPI(canvas);
  const ctx = canvas.getContext('2d');
  ctx.save(); ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  const light = typeof isLightTheme === 'function' ? isLightTheme() : false;
  ctx.fillStyle = light ? '#ffffff' : '#12151a'; ctx.fillRect(0, 0, w, h);
  const pts = result.summaries.map(s => ({
    x: s.metrics.restricted_mean_evacuation_time?.mean ?? 0,
    y: s.metrics.peak_pressure?.mean ?? 0,
    idx: s.candidate,
    pareto: (result.pareto_candidates || []).includes(s.candidate),
  }));
  const xs = pts.map(p => p.x), ys = pts.map(p => p.y);
  const xmin = Math.min(...xs), xmax = Math.max(...xs);
  const ymin = 0, ymax = Math.max(100, ...ys) * 1.12;
  const padL = 62, padR = 24, padT = 30, padB = 42;
  const pw = Math.max(60, w - padL - padR), ph = Math.max(60, h - padT - padB);

  const gridCol = light ? '#e2e8f0' : 'rgba(148,163,184,0.16)';
  const tickCol = light ? '#64748b' : '#94a3b8';
  const axisCol = light ? '#334155' : '#64748b';
  const titleCol = light ? '#1e293b' : '#e2e7ee';
  const lblCol = light ? '#0f172a' : '#f1f5f9';

  ctx.strokeStyle = gridCol; ctx.lineWidth = 1;
  for (let i = 0; i <= 4; i++) {
    const gy = padT + (ph * i) / 4;
    ctx.beginPath(); ctx.moveTo(padL, gy); ctx.lineTo(w - padR, gy); ctx.stroke();
    ctx.fillStyle = tickCol; ctx.font = '10px ui-monospace, Consolas, monospace'; ctx.textAlign = 'right';
    ctx.fillText((ymax * (1 - i / 4)).toFixed(0), padL - 6, gy + 3);
  }
  ctx.strokeStyle = axisCol; ctx.lineWidth = 1.4;
  ctx.beginPath(); ctx.moveTo(padL, padT); ctx.lineTo(padL, h - padB); ctx.lineTo(w - padR, h - padB); ctx.stroke();
  ctx.fillStyle = titleCol; ctx.font = 'bold 11.5px system-ui'; ctx.textAlign = 'center';
  ctx.fillText('Mean RMET (s) — lower is faster', padL + pw / 2, h - 10);
  ctx.textAlign = 'left'; ctx.fillText('Pareto Front: Peak Pair Load (N/m) vs RMET', padL, 18);

  pts.forEach(p => {
    const px = padL + 16 + ((p.x - xmin) / Math.max(0.01, xmax - xmin)) * Math.max(10, pw - 32);
    const py = padT + ph * (1 - (p.y - ymin) / Math.max(1, ymax - ymin));
    ctx.fillStyle = p.pareto ? '#10b981' : (light ? '#94a3b8' : '#64748b');
    ctx.beginPath(); ctx.arc(px, py, p.pareto ? 7 : 5, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = lblCol; ctx.font = 'bold 10px ui-monospace, Consolas, monospace'; ctx.textAlign = 'left';
    ctx.fillText(p.idx === 0 ? 'A (0)' : `C${p.idx}`, px + 10, py + 3);
  });
  ctx.restore();
}

function drawSobolCanvas(canvas, fields, metricIndices) {
  const { w, h, dpr } = fitCanvasDPI(canvas);
  const ctx = canvas.getContext('2d');
  ctx.save(); ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  const light = typeof isLightTheme === 'function' ? isLightTheme() : false;
  ctx.fillStyle = light ? '#ffffff' : '#12151a'; ctx.fillRect(0, 0, w, h);
  const titleCol = light ? '#1e293b' : '#e2e7ee';
  const lblCol = light ? '#334155' : '#cbd5e1';
  const valCol = light ? '#475569' : '#94a3b8';
  if (!metricIndices?.total_order) {
    ctx.fillStyle = valCol; ctx.font = '12px system-ui'; ctx.textAlign = 'left';
    ctx.fillText('Zero output variance — indices undefined.', 24, h / 2);
    ctx.restore(); return;
  }
  const padL = 128, padR = 96, padT = 32, padB = 34;
  const pw = Math.max(60, w - padL - padR), ph = Math.max(60, h - padT - padB);
  const maxVal = Math.max(1.0, ...metricIndices.total_order.map(Math.abs), ...metricIndices.first_order.map(Math.abs));
  const rowH = ph / Math.max(1, fields.length);

  ctx.fillStyle = titleCol; ctx.font = 'bold 11.5px system-ui'; ctx.textAlign = 'left';
  ctx.fillText('Sobol Sensitivity (S₁ First-Order vs Sₜ Total-Order on RMET)', 16, 19);
  fields.forEach((f, i) => {
    const cy = padT + i * rowH + rowH / 2;
    const s1 = metricIndices.first_order[i] ?? 0;
    const st = metricIndices.total_order[i] ?? 0;
    ctx.fillStyle = lblCol; ctx.font = '11px ui-monospace, Consolas, monospace'; ctx.textAlign = 'right';
    ctx.fillText(f, padL - 10, cy + 4);
    ctx.fillStyle = '#10b981';
    ctx.fillRect(padL, cy - 11, Math.max(2, (Math.max(0, s1) / maxVal) * pw), 9);
    ctx.fillStyle = '#3b82f6';
    ctx.fillRect(padL, cy + 1, Math.max(2, (Math.max(0, st) / maxVal) * pw), 9);
    ctx.fillStyle = valCol; ctx.font = '9.5px ui-monospace, Consolas, monospace'; ctx.textAlign = 'left';
    ctx.fillText(`S₁=${s1.toFixed(2)}  Sₜ=${st.toFixed(2)}`, padL + Math.max(2, (Math.max(0, Math.max(s1, st)) / maxVal) * pw) + 6, cy + 4);
  });
  ctx.fillStyle = '#10b981'; ctx.fillRect(padL, h - 18, 10, 8); ctx.fillStyle = lblCol; ctx.font = '10px system-ui'; ctx.fillText('S₁ First-Order', padL + 14, h - 10);
  ctx.fillStyle = '#3b82f6'; ctx.fillRect(padL + 115, h - 18, 10, 8); ctx.fillStyle = lblCol; ctx.fillText('Sₜ Total-Order', padL + 129, h - 10);
  ctx.restore();
}

function drawMonteCarloCanvas(canvas, trace) {
  const { w, h, dpr } = fitCanvasDPI(canvas);
  const ctx = canvas.getContext('2d');
  ctx.save(); ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  const light = typeof isLightTheme === 'function' ? isLightTheme() : false;
  ctx.fillStyle = light ? '#ffffff' : '#12151a'; ctx.fillRect(0, 0, w, h);
  if (!trace?.length) { ctx.restore(); return; }
  const padL = 56, padR = 24, padT = 30, padB = 34;
  const pw = Math.max(60, w - padL - padR), ph = Math.max(60, h - padT - padB);
  const vals = trace.flatMap(t => t.rmet.ci95 ? [t.rmet.ci95[0], t.rmet.ci95[1]] : [t.rmet.mean]);
  const yMin = Math.min(...vals) * 0.96, yMax = Math.max(...vals) * 1.04;
  const xAt = i => padL + (i / Math.max(1, trace.length - 1)) * pw;
  const yAt = v => padT + ph * (1 - (v - yMin) / Math.max(0.01, yMax - yMin));
  const titleCol = light ? '#1e293b' : '#e2e7ee';
  const axisCol = light ? '#334155' : '#64748b';
  const tickCol = light ? '#475569' : '#94a3b8';

  ctx.fillStyle = titleCol; ctx.font = 'bold 11.5px system-ui'; ctx.textAlign = 'left';
  ctx.fillText('Sequential Monte Carlo: Mean RMET ± 95% Student-t CI', padL, 18);
  ctx.fillStyle = 'rgba(16, 185, 129, 0.18)';
  ctx.beginPath();
  trace.forEach((t, i) => { const v = t.rmet.ci95 ? t.rmet.ci95[1] : t.rmet.mean; if (i === 0) ctx.moveTo(xAt(i), yAt(v)); else ctx.lineTo(xAt(i), yAt(v)); });
  for (let i = trace.length - 1; i >= 0; i--) { const v = trace[i].rmet.ci95 ? trace[i].rmet.ci95[0] : trace[i].rmet.mean; ctx.lineTo(xAt(i), yAt(v)); }
  ctx.closePath(); ctx.fill();

  ctx.strokeStyle = '#10b981'; ctx.lineWidth = 2.2; ctx.beginPath();
  trace.forEach((t, i) => { if (i === 0) ctx.moveTo(xAt(i), yAt(t.rmet.mean)); else ctx.lineTo(xAt(i), yAt(t.rmet.mean)); });
  ctx.stroke();

  ctx.strokeStyle = axisCol; ctx.lineWidth = 1.2;
  ctx.beginPath(); ctx.moveTo(padL, padT); ctx.lineTo(padL, h - padB); ctx.lineTo(w - padR, h - padB); ctx.stroke();
  ctx.fillStyle = tickCol; ctx.font = '10px ui-monospace, Consolas, monospace'; ctx.textAlign = 'left';
  ctx.fillText(`n=${trace[0].n}`, padL, h - 14);
  ctx.textAlign = 'right'; ctx.fillText(`n=${trace.at(-1).n}`, w - padR, h - 14);
  ctx.fillText(yMax.toFixed(1) + 's', padL - 6, padT + 6);
  ctx.fillText(yMin.toFixed(1) + 's', padL - 6, h - padB);
  ctx.restore();
}

function buildSummaryTable(result) {
  const wrap = document.createElement('div'); wrap.className = 'table-scroll';
  const tbl = document.createElement('table'); tbl.className = 'data-table';
  const head = tbl.createTHead().insertRow();
  ['Candidate', 'Metric', 'n', 'Mean', 'SD', '95% CI', 'Censored'].forEach(t => {
    const th = document.createElement('th'); th.textContent = t; head.append(th);
  });
  const body = tbl.createTBody();
  for (const s of result.summaries) {
    for (const [k, stat] of Object.entries(s.metrics)) {
      const tr = body.insertRow();
      const cells = [
        s.candidate === 0 ? 'A (0)' : `Candidate ${s.candidate}`,
        k, stat.n,
        stat.mean !== null ? stat.mean.toFixed(3) : 'unobserved',
        stat.sd !== null ? stat.sd.toFixed(3) : '—',
        stat.ci95 ? `[${stat.ci95[0].toFixed(3)}, ${stat.ci95[1].toFixed(3)}]` : '—',
        s.censored,
      ];
      cells.forEach(val => { const td = tr.insertCell(); td.textContent = String(val); });
    }
  }
  wrap.append(tbl);
  return wrap;
}

function renderStudy(result) {
  const target = byId('study-results');
  target.replaceChildren();
  byId('studio-empty-results').hidden = Boolean(result);
  if (!result) return;

  if (result.kind === 'differential_evolution') {
    const banner = document.createElement('div'); banner.className = 'apply-banner';
    const p = result.pillar;
    banner.innerHTML = `<div><strong>Differential Evolution Optimal Pillar:</strong> x=${p.x.toFixed(3)} m, y=${p.y.toFixed(3)} m, R=${p.radius.toFixed(3)} m · Score ${result.score.toFixed(4)} vs baseline ${result.baseline_score.toFixed(4)} (${result.evaluations} evals)</div>`;
    const btn = document.createElement('button'); btn.className = 'primary'; btn.textContent = 'Apply Optimal Pillar to Simulation';
    btn.onclick = () => {
      customRoom = structuredClone(result.recommended_room);
      send('reset', { controls: controls() });
      if (typeof window.navigate === 'function') window.navigate('simulation');
      notify('Applied optimized pillar to live simulation.');
    };
    banner.append(btn); target.append(banner);
    if (result.validation?.summaries) target.append(buildSummaryTable(result.validation));
  } else if (result.kind === 'geometry_search') {
    const note = document.createElement('p'); note.className = 'study-status';
    note.textContent = `Training Pareto candidate indices: ${result.selected_training_candidates.join(', ')}. Below: held-out validation comparison.`;
    target.append(note);
    if (result.validation?.summaries) target.append(buildSummaryTable(result.validation));
  } else if (result.kind === 'sobol') {
    const canvas = document.createElement('canvas');
    canvas.style.cssText = `width:100%;height:${Math.max(220, 90 + result.fields.length * 46)}px;`;
    canvas.className = 'pub-chart';
    target.append(canvas);
    drawSobolCanvas(canvas, result.fields, result.indices.restricted_mean_evacuation_time);
    if (result.summaries) target.append(buildSummaryTable(result));
  } else if (result.kind === 'monte_carlo') {
    const badge = document.createElement('p'); badge.className = 'study-status';
    badge.innerHTML = `Precision reached: <strong>${result.precision_reached ? 'YES' : 'NO'}</strong> · Replicates: ${result.runs.length} · ${result.note}`;
    target.append(badge);
    const canvas = document.createElement('canvas');
    canvas.style.cssText = 'width:100%;height:260px;';
    canvas.className = 'pub-chart';
    target.append(canvas);
    drawMonteCarloCanvas(canvas, result.trace);
  } else if (result.fitted_parameter) {
    if (typeof window.renderCalibrationResult === 'function') window.renderCalibrationResult(result);
    const p = document.createElement('p'); p.className = 'study-status';
    p.innerHTML = `Selected desired speed: <strong>${result.selected_speed} m/s</strong> · Held-out Validation RMSE: <strong>${result.validation.rmse.toFixed(3)} s</strong>`;
    target.append(p);
  } else if (result.summaries) {
    const canvas = document.createElement('canvas');
    canvas.style.cssText = 'width:100%;height:260px;';
    canvas.className = 'pub-chart';
    target.append(canvas);
    drawParetoCanvas(canvas, result);
    target.append(buildSummaryTable(result));
  }

  const det = document.createElement('details'); det.className = 'disclosure'; det.style.marginTop = '10px';
  det.innerHTML = '<summary>Complete Raw Study JSON &amp; Provenance</summary>';
  const pre = document.createElement('pre'); pre.className = 'diag-pre';
  pre.style.cssText = 'max-height:280px;overflow:auto;';
  pre.textContent = JSON.stringify(result, null, 2);
  det.append(pre); target.append(det);
}
window.redrawActiveStudy = () => { if (studyResult) renderStudy(studyResult); };

async function refreshArchive() {
  try {
    const res = await fetch('/api/study-archive');
    if (!res.ok) return;
    const items = await res.json();
    byId('saved-studies').replaceChildren(...items.map(item => new Option(`${item.id.slice(0, 12)}… · ${Math.round(item.bytes / 1024)} KB`, item.id)));
  } catch {}
}

function setupExperiments() {
  byId('study-a').onclick = () => {
    candidateA = structuredClone(controls());
    byId('cand-summary-a').textContent = summarizeCandidate(candidateA);
    renderCandidateDiff(); notify('Saved live settings as Candidate A.');
  };
  byId('study-b').onclick = () => {
    candidateB = structuredClone(controls());
    byId('cand-summary-b').textContent = summarizeCandidate(candidateB);
    renderCandidateDiff(); notify('Saved live settings as Candidate B.');
  };
  byId('start-study').onclick = () => {
    try {
      const seeds = numberList('study-seeds');
      const speeds = numberList('study-speeds');
      const candidates = speeds.length ? speeds.map(speed => ({ ...controls(), speed })) : [candidateA, candidateB].filter(Boolean);
      if (!candidates.length) throw Error('Save A/B candidates or provide comma-separated sweep speeds.');
      launchStudy({ mode: 'study', seeds, candidates });
    } catch (err) { notify(err.message); }
  };
  const SWEEP_DEFAULTS = {
    speed: '1,2,3.5,5,7',
    crowd: '20,40,60',
    dt: '0.0005,0.001,0.0015,0.0025',
    tau: '0.3,0.5,0.8,1.2',
    A: '400,1000,2000,3500',
    anisotropy_lambda: '0.15,0.4,0.7,1.0',
    radius: '0.22,0.26,0.30,0.34',
    pre_movement_max: '0,5,10,20',
  };
  byId('sensitivity-field').onchange = () => {
    const def = SWEEP_DEFAULTS[byId('sensitivity-field').value];
    if (def) byId('sensitivity-values').value = def;
  };
  byId('sensitivity-run').onclick = () => {
    try {
      const field = byId('sensitivity-field').value;
      const values = numberList('sensitivity-values');
      if (!values.length) throw Error('Enter parameter values.');
      launchStudy({ mode: 'study', seeds: numberList('study-seeds'), candidates: values.map(v => ({ ...controls(), [field]: v })) });
    } catch (err) { notify(err.message); }
  };
  byId('run-sobol').onclick = () => {
    try {
      const bounds = {};
      document.querySelectorAll('#sobol-form .sobol-row').forEach(row => {
        const chk = row.querySelector('input[type=checkbox]');
        if (chk.checked) {
          const min = +row.querySelector('[data-bound=min]').value;
          const max = +row.querySelector('[data-bound=max]').value;
          if (!(min < max)) throw Error(`Invalid Sobol bounds for ${chk.dataset.param}.`);
          bounds[chk.dataset.param] = [min, max];
        }
      });
      if (!Object.keys(bounds).length) throw Error('Select at least one parameter for Sobol analysis.');
      launchStudy({
        mode: 'sensitivity', controls: controls(), bounds,
        samples: Math.round(+byId('sobol-samples').value || 6),
        seeds: numberList('study-seeds'), search_seed: 2026,
      });
    } catch (err) { notify(err.message); }
  };
  byId('run-de').onclick = () => {
    try {
      launchStudy({
        mode: 'differential_evolution', controls: controls(),
        seeds: numberList('study-seeds'), validation_seeds: numberList('search-holdout'),
        maxiter: Math.round(+byId('de-maxiter').value || 2),
        popsize: Math.round(+byId('de-popsize').value || 3),
        search_seed: 2026,
      });
    } catch (err) { notify(err.message); }
  };
  byId('run-search').onclick = () => {
    try {
      launchStudy({
        mode: 'geometry_search', controls: controls(),
        seeds: numberList('study-seeds'), validation_seeds: numberList('search-holdout'),
        budget: Math.round(+byId('search-budget').value || 6), search_seed: 2026,
      });
    } catch (err) { notify(err.message); }
  };
  byId('design-add').onclick = () => {
    try {
      const rooms = JSON.parse(byId('design-set').value || '[]');
      const live = customRoom ?? lastState?.room;
      if (!live) throw Error('No live room available yet.');
      rooms.push(structuredClone(live));
      byId('design-set').value = JSON.stringify(rooms, null, 2);
      notify(`Appended live room (${rooms.length} designs total).`);
    } catch (err) { notify(err.message); }
  };
  byId('design-study').onclick = () => {
    try {
      const rooms = JSON.parse(byId('design-set').value);
      if (!Array.isArray(rooms) || rooms.length < 2) throw Error('Provide at least two room JSON objects.');
      launchStudy({ mode: 'study', seeds: numberList('study-seeds'), candidates: rooms.map(room => ({ ...controls(), room })) });
    } catch (err) { notify(err.message); }
  };
  byId('run-mc').onclick = () => {
    try {
      launchStudy({
        mode: 'monte_carlo', controls: controls(),
        seeds: numberList('mc-seeds'), half_width: +byId('mc-precision').value || 0.5, minimum: 4,
      });
    } catch (err) { notify(err.message); }
  };
  byId('cancel-study').onclick = async () => {
    if (!activeJob) { notify('No active study job to cancel.'); return; }
    await fetch(`/api/studies/${activeJob}/cancel`, { method: 'POST' });
    notify('Cancellation requested.');
  };
  byId('export-study').onclick = () => {
    if (!studyResult) { notify('No study loaded to export.'); return; }
    downloadJSON('crowdsafe-study.json', studyResult);
  };
  byId('export-study-csv').onclick = () => {
    if (!studyResult) { notify('No study loaded to export.'); return; }
    const runs = studyResult.runs || studyResult.validation?.runs;
    if (runs?.length) {
      const keys = Object.keys(runs[0].metrics || {}).filter(k => typeof runs[0].metrics[k] !== 'object');
      const hdr = ['candidate', 'seed', ...keys].join(',') + '\n';
      const body = runs.map(r => [r.candidate ?? 0, r.seed ?? '', ...keys.map(k => r.metrics[k] ?? '')].join(',')).join('\n');
      downloadText('crowdsafe-study-runs.csv', hdr + body);
      return;
    }
    if (studyResult.kind === 'sobol' && studyResult.fields?.length) {
      const idx = studyResult.indices?.restricted_mean_evacuation_time || {};
      const hdr = 'parameter,S1_first_order,St_total_order\n';
      const body = studyResult.fields.map((f, i) => `${f},${idx.first_order?.[i] ?? ''},${idx.total_order?.[i] ?? ''}`).join('\n');
      downloadText('crowdsafe-sobol.csv', hdr + body);
      return;
    }
    if (studyResult.validation?.predictions?.length) {
      const hdr = 'seed,observed_rmet_s,predicted_rmet_s\n';
      const body = studyResult.validation.predictions.map(p => `${p.seed},${p.observed},${p.predicted}`).join('\n');
      downloadText('crowdsafe-calibration.csv', hdr + body);
      return;
    }
    notify('Current study result has no tabular CSV rows; use JSON export.');
  };
  byId('export-study-md').onclick = () => {
    if (!studyResult) { notify('No study loaded to export.'); return; }
    const md = `# CrowdSafe Study Report\n\n- Type: \`${studyResult.kind || 'paired_study'}\`\n- Exported: ${new Date().toISOString()}\n- Provenance SHA-256: \`${studyResult.provenance?.request_sha256 || 'n/a'}\`\n\n\`\`\`json\n${JSON.stringify(studyResult.summaries || studyResult.indices || studyResult.pillar || {}, null, 2)}\n\`\`\`\n`;
    downloadText('crowdsafe-study-report.md', md, 'text/markdown');
  };
  byId('refresh-archive').onclick = refreshArchive;
  byId('open-archived-study').onclick = () => {
    const id = byId('saved-studies').value;
    if (id) { activeJob = id; activeJobMode = 'archive'; pollStudy(); }
    else notify('Select an archived study first.');
  };
  window.addEventListener('resize', () => {
    if (document.body.dataset.workspace === 'experiments' && studyResult) renderStudy(studyResult);
  });
  refreshArchive();
}

setupExperiments();
