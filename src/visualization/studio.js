/* CAE Desktop Router, Dock Toggles, Theme Switcher & Command Finder */
'use strict';

(() => {
  function selectTab(ns, key) {
    document.querySelectorAll(`[role="tab"][data-ns="${ns}"]`).forEach(btn => {
      const active = btn.dataset.key === key;
      btn.setAttribute('aria-selected', String(active));
      btn.tabIndex = active ? 0 : -1;
    });
    document.querySelectorAll(`.studio-tabpanel[data-ns="${ns}"]`).forEach(p => {
      p.hidden = p.dataset.key !== key;
    });
    if (ns === 'bottom' && key === 'fd' && displayFrame) {
      requestAnimationFrame(() => drawFundamentalDiagrams(displayFrame));
    }
    if (ns === 'bottom' && key === 'plots' && displayFrame) {
      requestAnimationFrame(() => updateTelemetryUI(displayFrame));
    }
  }
  window.selectTab = selectTab;

  function navigate(viewId, tabKey) {
    const valid = ['simulation', 'scenario', 'analysis', 'experiments', 'evidence', 'building'];
    const id = valid.includes(viewId) ? viewId : 'simulation';
    const hash = '#' + id + (tabKey ? '/' + tabKey : '');
    if (location.hash === hash) applyRoute(); else location.hash = hash;
  }
  window.navigate = navigate;

  function applyRoute() {
    const [raw, tabKey] = location.hash.slice(1).split('/');
    const valid = ['simulation', 'scenario', 'analysis', 'experiments', 'evidence', 'building'];
    const id = valid.includes(raw) ? raw : 'simulation';
    document.body.dataset.workspace = id;
    document.querySelectorAll('.studio-view').forEach(v => { v.hidden = v.dataset.workspace !== id; });
    document.querySelectorAll('a.mode-tab').forEach(a => {
      if (a.dataset.view === id) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
    });
    if (tabKey) selectTab(id, tabKey);
    if (id === 'simulation' && displayFrame) requestAnimationFrame(() => { draw(displayFrame); updateTelemetryUI(displayFrame); });
    if (id === 'scenario' && typeof paintDraft === 'function') requestAnimationFrame(paintDraft);
    if (id === 'analysis') requestAnimationFrame(() => {
      if (typeof window.updateAnalysisView === 'function') window.updateAnalysisView();
      else if (displayFrame) compareFrames(displayFrame.time);
    });
    if (id === 'evidence') requestAnimationFrame(() => {
      if (typeof window.redrawEvidenceCharts === 'function') window.redrawEvidenceCharts();
      else if (evidenceData) { drawCausalChart(evidenceData); drawMacroChart(evidenceData); }
    });
    if (id === 'building') requestAnimationFrame(() => {
      drawBuildingSchematic(buildingResult, bldTimeIdx);
      drawBuildingChart(buildingResult);
    });
    if (id === 'experiments' && typeof window.redrawActiveStudy === 'function') {
      requestAnimationFrame(window.redrawActiveStudy);
    }
  }

  function syncDockButtons() {
    const t = byId('toggle-tree'), b = byId('toggle-bottom'), p = byId('toggle-props');
    if (t) t.classList.toggle('active', !document.body.classList.contains('tree-collapsed'));
    if (b) b.classList.toggle('active', !document.body.classList.contains('bottom-collapsed'));
    if (p) p.classList.toggle('active', !document.body.classList.contains('prop-collapsed'));
  }

  function applyTheme(theme) {
    document.documentElement.setAttribute('data-theme', theme);
    byId('theme-toggle').textContent = theme === 'graphite' ? 'Paper' : 'Graphite';
    try { localStorage.setItem('crowdsafe.theme', theme); } catch {}
    if (displayFrame) { draw(displayFrame); updateTelemetryUI(displayFrame); }
    if (typeof paintDraft === 'function') paintDraft();
    if (typeof window.redrawEvidenceCharts === 'function') window.redrawEvidenceCharts();
    else if (typeof evidenceData !== 'undefined' && evidenceData) { drawCausalChart(evidenceData); drawMacroChart(evidenceData); }
    if (typeof drawBuildingSchematic === 'function') drawBuildingSchematic(buildingResult, bldTimeIdx);
    if (typeof drawBuildingChart === 'function') drawBuildingChart(buildingResult);
    if (typeof window.redrawActiveStudy === 'function') window.redrawActiveStudy();
    if (typeof window.updateAnalysisView === 'function') window.updateAnalysisView();
  }

  // Dock toggles
  byId('toggle-tree').onclick = () => {
    document.body.classList.toggle('tree-collapsed');
    syncDockButtons();
    requestAnimationFrame(() => { if (displayFrame) { draw(displayFrame); updateTelemetryUI(displayFrame); } });
  };
  byId('toggle-bottom').onclick = () => {
    document.body.classList.toggle('bottom-collapsed');
    syncDockButtons();
    requestAnimationFrame(() => { if (displayFrame) { draw(displayFrame); updateTelemetryUI(displayFrame); } });
  };
  byId('toggle-props').onclick = () => {
    document.body.classList.toggle('prop-collapsed');
    syncDockButtons();
    requestAnimationFrame(() => { if (displayFrame) draw(displayFrame); });
  };
  byId('close-inspector').onclick = () => {
    document.body.classList.add('prop-collapsed');
    syncDockButtons();
    requestAnimationFrame(() => { if (displayFrame) draw(displayFrame); });
  };
  byId('btn-edit-cad').onclick = () => {
    if (typeof window.syncDraftIfClean === 'function') window.syncDraftIfClean();
    navigate('scenario');
  };
  byId('studio-job-status').onclick = () => navigate('experiments', 'results');
  byId('theme-toggle').onclick = () => applyTheme(document.documentElement.getAttribute('data-theme') === 'graphite' ? 'light' : 'graphite');

  // Command finder
  const finder = byId('finder-dialog'), fIn = byId('finder-input'), fList = byId('finder-results');
  function fillFinder() {
    const q = fIn.value.toLowerCase().trim();
    const items = [
      ['Model & Sim (3-Pane CAE Workbench)', 'Mode', () => navigate('simulation')],
      ['CAD Topology Editor', 'Mode', () => navigate('scenario')],
      ['Post-Processor (Replay & A/B)', 'Mode', () => navigate('analysis')],
      ['Parametric Studies — Compare & Sweep', 'Study', () => navigate('experiments', 'compare')],
      ['Parametric Studies — Sobol Sensitivity', 'Study', () => navigate('experiments', 'sensitivity')],
      ['Parametric Studies — Differential Evolution', 'Study', () => navigate('experiments', 'geometry')],
      ['HERMES Empirical Validation', 'Data', () => navigate('evidence', 'report')],
      ['Network Solver (Multi-Floor)', 'Model', () => navigate('building')],
      ['View: 2.5D Isometric 3D Extruded', 'Render', () => { navigate('simulation'); setProjection('iso'); }],
      ['View: 2D Architectural Plan', 'Render', () => { navigate('simulation'); setProjection('2d'); }],
      ['View: Voronoi + DEM Personal Space', 'Render', () => { navigate('simulation'); byId('render-style').value = 'voronoi_dem'; send('view_options', { voronoi: true }); if (displayFrame) draw(displayFrame); }],
      ['Export AutoCAD R12 DXF', 'CAD', () => exportCAD('dxf', lastState?.room)],
      ['Export Vector SVG', 'CAD', () => exportCAD('svg', lastState?.room, lastState)],
      ...presetsCache.scenarios.map(s => [`Preset: ${s.title}`, s.category, () => { loadScenarioPreset(s.id); navigate('simulation'); }]),
      ...(presetsCache.buildings || []).map(b => [`Building: ${b.title}`, 'Network', () => { navigate('building'); if (typeof window.loadBuildingPresetById === 'function') window.loadBuildingPresetById(b.id); }]),
    ].filter(x => x[0].toLowerCase().includes(q) || x[1].toLowerCase().includes(q));
    const safe = typeof escHtml === 'function' ? escHtml : (s => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;'));
    fList.replaceChildren(...items.map(([lbl, tag, fn]) => {
      const b = document.createElement('button'); b.type = 'button'; b.className = 'finder-result';
      b.innerHTML = `<span>${safe(lbl)}</span><small>${safe(tag)}</small>`;
      b.onclick = () => { finder.close(); fn(); };
      return b;
    }));
  }
  byId('finder-button').onclick = () => { fIn.value = ''; fillFinder(); finder.showModal(); fIn.focus(); };
  byId('finder-close').onclick = () => finder.close();
  fIn.addEventListener('input', fillFinder);
  fIn.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); fList.querySelector('button')?.click(); } });
  byId('toast-close').onclick = () => { byId('studio-toast').hidden = true; };

  function bindArrowNav(elements, activate) {
    elements.forEach((el, idx) => {
      el.addEventListener('keydown', e => {
        if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(e.key)) return;
        e.preventDefault();
        const nextIdx = e.key === 'Home' ? 0
          : e.key === 'End' ? elements.length - 1
          : (idx + (e.key === 'ArrowRight' ? 1 : -1) + elements.length) % elements.length;
        const target = elements[nextIdx];
        target.focus();
        activate(target);
      });
    });
  }

  const tabsByNs = new Map();
  document.querySelectorAll('[role="tab"][data-ns]').forEach(btn => {
    btn.addEventListener('click', () => selectTab(btn.dataset.ns, btn.dataset.key));
    const list = tabsByNs.get(btn.dataset.ns) || [];
    list.push(btn);
    tabsByNs.set(btn.dataset.ns, list);
  });
  tabsByNs.forEach(list => bindArrowNav(list, el => selectTab(el.dataset.ns, el.dataset.key)));

  const modeTabs = Array.from(document.querySelectorAll('a.mode-tab'));
  modeTabs.forEach(a => {
    a.addEventListener('click', e => { e.preventDefault(); navigate(a.dataset.view); });
  });
  bindArrowNav(modeTabs, el => navigate(el.dataset.view));
  window.addEventListener('hashchange', applyRoute);
  document.addEventListener('keydown', e => {
    const tag = document.activeElement?.tagName;
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
      e.preventDefault(); if (!finder.open) { fIn.value = ''; fillFinder(); finder.showModal(); fIn.focus(); }
    } else if (e.code === 'Space' && !['INPUT', 'TEXTAREA', 'SELECT', 'BUTTON'].includes(tag)) {
      if (document.body.dataset.workspace === 'simulation' && lastState && !lastState.done) {
        e.preventDefault(); send(lastState.playing ? 'pause' : 'play');
      }
    }
  });

  syncDockButtons();
  try {
    const saved = localStorage.getItem('crowdsafe.theme');
    applyTheme(saved === 'light' ? 'light' : 'graphite');
  } catch { applyTheme('graphite'); }
  applyRoute();
})();
