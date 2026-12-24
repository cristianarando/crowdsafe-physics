# Navigating the research studio

The application is organized by task. All controls and existing calculations
remain available; navigation reuses the same DOM nodes and WebSocket session.

| Mode | Tools |
| --- | --- |
| Model & Sim | 3-pane CAE workbench (Graphite Dark default / Paper Light toggle): hierarchical Model Explorer tree, 2D Plan & orbitable 2.5D Isometric 3D viewport (`Alt+Drag`), anatomical / Voronoi+DEM / DEM / Minimal avatar modes, vertical colorbar, bottom Post-Processor (Transient Plots, Fundamental Diagram vs Weidmann 1993, Exits & Gates table, Solver Log), dense Property Sheet |
| CAD Topology | Multi-zone `spawn_zones`, `poisson` blue-noise & `lattice` positioning with live `Preview Agents`, virtual `Gate` measurement lines & `ROI Area` boxes, Dijkstra route validation, `.DXF` and `.SVG` export |
| Post-Processor | Frame replay scrubber, synchronized A/B frame comparison, Replay JSON export |
| Parametric Studies | Compare & Sweep, Sobol Sensitivity, Differential Evolution & Pareto Optimization, Monte Carlo, Results & Archive |
| HERMES Validation | Dual-protocol HERMES benchmark (causal RMSE + macroscopic Q(b) flow), RMET calibration with parity plot |
| Network Solver | Multi-floor schematic diagram, editable Node/Link/Population/Visibility tables, building presets, evacuation curves |

The top bar houses mode tabs and **Run** (`Play`), **Pause**, **Step**, and
**Reset** transport controls. The bottom status bar shows live run state and
background study progress even when another workspace is open. Switching mode
tabs does not pause, restart, or reconfigure a simulation. Apply buttons still
explicitly reset their respective run settings or geometry.

Dock toggle buttons (`Tree`, `Plots`, `Props`) collapse or restore the left
Model Explorer tree, bottom transient plot dock, and right Properties panel.
**Paper** toggles Paper Light vs. Graphite Dark themes. On narrower screens, the
layout adapts cleanly to a single-column scroll view for the CAD editor and
secondary study panels.

**Cmd** (`Ctrl+K`, or `Command+K` on macOS) searches modes, presets, and tools.
Left/Right/Home/End arrow keys navigate both top mode tabs and nested tab
lists. Escape closes the finder dialog. Direct hash links such as `#scenario`,
`#experiments`, `#evidence`, and `#building` work with browser history.

The scalar toolbar offers **Standard**, **Viridis**, and **Cividis**
colorblind-safe colormaps (persisted in local browser storage).

Methods, assumptions and verbose numerical output are disclosed on demand.
Completing a background study does not pull the user away from another task.
Open Experiments → Results & archive, or click the study status in the bottom
bar, to review it. Complete JSON output remains downloadable.

Navigation preserves draft geometry, input values, recorded frames, captured
runs and in-memory results. Reloading still creates a new WebSocket simulation;
export scenarios/recordings first. Archived study results remain on disk.

## Verification of this interface revision

- Live run continued across workspace navigation and paused with advancing time.
- Only the selected workspace was visible; DOM IDs remained unique.
- Edited parameter values, evidence results and selected tabs survived navigation.
- Replay capture and paired A/B study completed from the relocated controls.
- Results table remained visible and detailed numerical output was collapsible.
- Tool finder opened the nested calibration view.
- At 390 px width the navigation drawer closed after selection and the scenario
  workspace had no horizontal overflow; normal viewport was restored afterward.
- Building network completed with 40/40 occupants evacuated.

Design references:
- https://www.nngroup.com/articles/complex-application-design/
- https://carbondesignsystem.com/patterns/global-header/
