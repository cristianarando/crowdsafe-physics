r"""Bounded Voronoi personal-space density (Steffen & Seyfried 2010) and CAD exporters.

Voronoi cells are reflected across room boundaries and clipped against both
the rectangular domain ``[0, W] x [0, H]`` and an individual bounding octagon
of radius ``max_radius`` (so isolated pedestrians never receive zero density).
Fallback to clipped kernel density handles ``N < 4`` or degenerate collinear
configurations without raising ``QhullError``.
"""
from __future__ import annotations

import math
import numpy as np
from scipy.spatial import QhullError, Voronoi

from src.analytics.telemetry import local_crowd_densities
from src.config import Room
from src.physics.geometry import wall_segments


def _clip_polygon_halfplane(poly: list[tuple[float, float]], nx: float, ny: float, c: float) -> list[tuple[float, float]]:
    r"""Sutherland–Hodgman clip keeping points satisfying ``nx*x + ny*y <= c``."""
    if not poly:
        return []
    out: list[tuple[float, float]] = []
    n = len(poly)
    for i in range(n):
        a = poly[i]
        b = poly[(i + 1) % n]
        da = nx * a[0] + ny * a[1] - c
        db = nx * b[0] + ny * b[1] - c
        a_in = da <= 1e-12
        b_in = db <= 1e-12
        if a_in and b_in:
            out.append(b)
        elif a_in and not b_in:
            denom = da - db
            t = max(0.0, min(1.0, da / denom)) if abs(denom) > 1e-15 else 0.0
            out.append((a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])))
        elif not a_in and b_in:
            denom = da - db
            t = max(0.0, min(1.0, da / denom)) if abs(denom) > 1e-15 else 0.0
            out.append((a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])))
            out.append(b)
    return out


def _polygon_area(poly: list[tuple[float, float]]) -> float:
    if len(poly) < 3:
        return 0.0
    s = 0.0
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        s += x1 * y2 - x2 * y1
    return 0.5 * abs(s)


def _octagonal_cap(cx: float, cy: float, radius: float, w: float, h: float) -> list[tuple[float, float]]:
    poly = [
        (cx + radius * math.cos(k * math.pi / 4.0), cy + radius * math.sin(k * math.pi / 4.0))
        for k in range(8)
    ]
    poly = _clip_polygon_halfplane(poly, -1.0, 0.0, 0.0)
    poly = _clip_polygon_halfplane(poly, 1.0, 0.0, w)
    poly = _clip_polygon_halfplane(poly, 0.0, -1.0, 0.0)
    poly = _clip_polygon_halfplane(poly, 0.0, 1.0, h)
    return poly


def compute_voronoi_cells(
    positions: np.ndarray,
    room_width: float,
    room_height: float,
    max_radius: float = 1.2,
    include_polygons: bool = False,
) -> tuple[np.ndarray, np.ndarray, list[list[list[float]]]]:
    r"""Return ``(densities, areas, polygons)`` for active pedestrian positions.

    ``densities`` are in ``ped/m²``, ``areas`` in ``m²`` (clamped below at
    ``pi * 0.15²``), and ``polygons`` contains rounded ``[[x, y], ...]`` lists
    when ``include_polygons=True`` (otherwise an empty list).
    """
    pos = np.asarray(positions, dtype=float)
    n = len(pos)
    if n == 0:
        return np.zeros(0, dtype=float), np.zeros(0, dtype=float), []

    min_area = math.pi * 0.15 * 0.15

    def fallback() -> tuple[np.ndarray, np.ndarray, list[list[list[float]]]]:
        cap_r = min(max_radius, 0.75)
        areas = np.zeros(n, dtype=float)
        polys: list[list[list[float]]] = []
        for idx, (cx, cy) in enumerate(pos):
            cap = _octagonal_cap(float(cx), float(cy), cap_r, room_width, room_height)
            area = _polygon_area(cap)
            if area < min_area:
                # Mid-exit point outside room: use an unclipped octagon cap.
                cap = [
                    (float(cx) + cap_r * math.cos(k * math.pi / 4.0), float(cy) + cap_r * math.sin(k * math.pi / 4.0))
                    for k in range(8)
                ]
                area = max(_polygon_area(cap), min_area)
            areas[idx] = area
            if include_polygons:
                polys.append([[round(px, 3), round(py, 3)] for px, py in cap])
        dens = 1.0 / np.maximum(areas, min_area)
        return dens, areas, polys

    inside_mask = (
        (pos[:, 0] > 1e-6) & (pos[:, 0] < room_width - 1e-6)
        & (pos[:, 1] > 1e-6) & (pos[:, 1] < room_height - 1e-6)
    )
    interior_indices = np.flatnonzero(inside_mask)
    outside_indices = np.flatnonzero(~inside_mask)
    n_in = len(interior_indices)

    if n_in < 4:
        return fallback()

    # Mirror ONLY interior sites across all 4 walls so mid-exit agents outside
    # [0, W] x [0, H] never create ghost mirrors inside the room.
    pos_in = pos[interior_indices]
    mirrored = np.vstack([
        pos_in,
        np.column_stack([-pos_in[:, 0], pos_in[:, 1]]),
        np.column_stack([2.0 * room_width - pos_in[:, 0], pos_in[:, 1]]),
        np.column_stack([pos_in[:, 0], -pos_in[:, 1]]),
        np.column_stack([pos_in[:, 0], 2.0 * room_height - pos_in[:, 1]]),
    ])

    try:
        vor = Voronoi(mirrored)
    except QhullError:
        return fallback()

    areas = np.zeros(n, dtype=float)
    polys_map: dict[int, list[list[float]]] = {}
    half_planes_oct = [
        (math.cos(k * math.pi / 4.0), math.sin(k * math.pi / 4.0)) for k in range(8)
    ]
    cap_dist = max_radius * math.cos(math.pi / 8.0)

    for local_i, orig_i in enumerate(interior_indices):
        reg_idx = vor.point_region[local_i]
        verts_idx = vor.regions[reg_idx] if reg_idx >= 0 else []
        cx, cy = float(pos[orig_i, 0]), float(pos[orig_i, 1])
        if not verts_idx or -1 in verts_idx:
            poly = _octagonal_cap(cx, cy, max_radius, room_width, room_height)
        else:
            poly = [(float(vor.vertices[v, 0]), float(vor.vertices[v, 1])) for v in verts_idx]
            poly = _clip_polygon_halfplane(poly, -1.0, 0.0, 0.0)
            poly = _clip_polygon_halfplane(poly, 1.0, 0.0, room_width)
            poly = _clip_polygon_halfplane(poly, 0.0, -1.0, 0.0)
            poly = _clip_polygon_halfplane(poly, 0.0, 1.0, room_height)
            for nx, ny in half_planes_oct:
                poly = _clip_polygon_halfplane(poly, nx, ny, nx * cx + ny * cy + cap_dist)
        area = max(_polygon_area(poly), min_area)
        areas[orig_i] = area
        if include_polygons:
            polys_map[int(orig_i)] = [[round(px, 3), round(py, 3)] for px, py in poly]

    # Mid-exit / on-boundary agents receive an unclipped local octagon cap so
    # exiting agents never suffer a spurious 14+ ped/m² clipped-cell spike.
    out_r = min(max_radius, 0.75)
    for orig_i in outside_indices:
        cx, cy = float(pos[orig_i, 0]), float(pos[orig_i, 1])
        poly = [
            (cx + out_r * math.cos(k * math.pi / 4.0), cy + out_r * math.sin(k * math.pi / 4.0))
            for k in range(8)
        ]
        areas[orig_i] = max(_polygon_area(poly), min_area)
        if include_polygons:
            polys_map[int(orig_i)] = [[round(px, 3), round(py, 3)] for px, py in poly]

    polys = [polys_map[i] for i in range(n)] if include_polygons else []
    densities = 1.0 / np.maximum(areas, min_area)
    return densities, areas, polys


def _exit_segment(e, room: Room) -> tuple[tuple[float, float], tuple[float, float]]:
    lo = e.center - e.width / 2.0
    hi = e.center + e.width / 2.0
    if e.side == "left":
        return (0.0, lo), (0.0, hi)
    if e.side == "right":
        return (room.width, lo), (room.width, hi)
    if e.side == "top":
        return (lo, room.height), (hi, room.height)
    return (lo, 0.0), (hi, 0.0)


def export_room_dxf(room: Room) -> str:
    r"""Export room geometry as clean AutoCAD R12 ASCII DXF with SI meter units."""
    lines = ["0", "SECTION", "2", "HEADER", "9", "$INSUNITS", "70", "6", "0", "ENDSEC"]
    lines += ["0", "SECTION", "2", "ENTITIES"]

    def add_line(layer: str, x1: float, y1: float, x2: float, y2: float) -> None:
        lines.extend([
            "0", "LINE", "8", layer,
            "10", f"{x1:.4f}", "20", f"{y1:.4f}", "30", "0.0",
            "11", f"{x2:.4f}", "21", f"{y2:.4f}", "31", "0.0",
        ])

    def add_rect(layer: str, x: float, y: float, w: float, h: float) -> None:
        add_line(layer, x, y, x + w, y)
        add_line(layer, x + w, y, x + w, y + h)
        add_line(layer, x + w, y + h, x, y + h)
        add_line(layer, x, y + h, x, y)

    for seg in wall_segments(room):
        add_line("WALLS", float(seg[0, 0]), float(seg[0, 1]), float(seg[1, 0]), float(seg[1, 1]))
    for p in room.pillars:
        lines.extend([
            "0", "CIRCLE", "8", "PILLARS",
            "10", f"{p.x:.4f}", "20", f"{p.y:.4f}", "30", "0.0",
            "40", f"{p.radius:.4f}",
        ])
    for e in room.openings:
        a, b = _exit_segment(e, room)
        add_line("EXITS", a[0], a[1], b[0], b[1])
    if room.spawn_zones:
        for z in room.spawn_zones:
            add_rect("SPAWN", z.x, z.y, z.width, z.height)
    elif room.spawn is not None:
        add_rect("SPAWN", *room.spawn)
    for ml in room.measurement_lines:
        add_line("GATES", ml.x1, ml.y1, ml.x2, ml.y2)
    for ma in room.measurement_areas:
        add_rect("AREAS", ma.x, ma.y, ma.width, ma.height)

    lines += ["0", "ENDSEC", "0", "EOF"]
    return "\n".join(lines) + "\n"


def export_room_svg(room: Room, state: dict | None = None) -> str:
    r"""Export room topology (and optional live agents) as crisp vector SVG."""
    scale = 60.0
    pad = 40.0
    svg_w = room.width * scale + 2 * pad
    svg_h = room.height * scale + 2 * pad

    def pt(x: float, y: float) -> tuple[float, float]:
        return pad + x * scale, svg_h - pad - y * scale

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {svg_w:.1f} {svg_h:.1f}" '
        f'width="{svg_w:.0f}" height="{svg_h:.0f}" style="background:#0d1014;font-family:monospace">',
    ]
    # Grid
    for gx in range(int(math.floor(room.width)) + 1):
        x1, y1 = pt(gx, 0)
        x2, y2 = pt(gx, room.height)
        parts.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="#1c222b" stroke-width="1"/>')
    for gy in range(int(math.floor(room.height)) + 1):
        x1, y1 = pt(0, gy)
        x2, y2 = pt(room.width, gy)
        parts.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="#1c222b" stroke-width="1"/>')
    # Measurement Areas
    for ma in room.measurement_areas:
        px, py = pt(ma.x, ma.y + ma.height)
        parts.append(
            f'<rect x="{px:.1f}" y="{py:.1f}" width="{ma.width*scale:.1f}" height="{ma.height*scale:.1f}" '
            f'fill="rgba(217,119,6,0.08)" stroke="#d97706" stroke-dasharray="5,3" stroke-width="1.4"/>'
        )
    # Spawn Zones
    zones = room.spawn_zones if room.spawn_zones else (() if room.spawn is None else (room.spawn,))
    for z in zones:
        zx, zy, zw, zh = (z.x, z.y, z.width, z.height) if hasattr(z, "x") else z
        px, py = pt(zx, zy + zh)
        parts.append(
            f'<rect x="{px:.1f}" y="{py:.1f}" width="{zw*scale:.1f}" height="{zh*scale:.1f}" '
            f'fill="rgba(59,130,246,0.08)" stroke="#3b82f6" stroke-dasharray="6,4" stroke-width="1.4"/>'
        )
    # Measurement Lines (Gates)
    for ml in room.measurement_lines:
        x1, y1 = pt(ml.x1, ml.y1)
        x2, y2 = pt(ml.x2, ml.y2)
        parts.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="#06b6d4" stroke-dasharray="4,2" stroke-width="2"/>')
    # Walls
    for seg in wall_segments(room):
        x1, y1 = pt(float(seg[0, 0]), float(seg[0, 1]))
        x2, y2 = pt(float(seg[1, 0]), float(seg[1, 1]))
        parts.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="#d6dde6" stroke-width="4" stroke-linecap="square"/>')
    # Exits
    for idx, e in enumerate(room.openings):
        a, b = _exit_segment(e, room)
        x1, y1 = pt(*a)
        x2, y2 = pt(*b)
        parts.append(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="#10b981" stroke-width="5"/>')
        mx, my = (x1 + x2) / 2.0, (y1 + y2) / 2.0
        parts.append(f'<text x="{mx+6:.1f}" y="{my+4:.1f}" fill="#6ee7b7" font-size="11">E{idx+1} {e.width:.1f}m</text>')
    # Pillars
    for p in room.pillars:
        cx, cy = pt(p.x, p.y)
        parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{p.radius*scale:.1f}" fill="#2b3340" stroke="#cbd5e1" stroke-width="1.8"/>')
    # Optional live agents
    if state and state.get("positions"):
        for pos, rad in zip(state["positions"], state.get("radii", [])):
            cx, cy = pt(float(pos[0]), float(pos[1]))
            parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{max(3.0, float(rad)*scale):.1f}" fill="#3b82f6" fill-opacity="0.85" stroke="#0d1014" stroke-width="1.2"/>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"
