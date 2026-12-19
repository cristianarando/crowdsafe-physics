r"""Detect slow, compressive paths connecting both doorway jambs.

A graph edge denotes elastic pair load k*overlap above a threshold in Newtons.
A connected component touching both jambs is an arch *candidate*. Requiring
low mean speed and upstream location rejects many moving contact networks.
Graph connectivity does not establish static force balance or self-locking.
"""
from dataclasses import dataclass
import numpy as np
from src.config import Room


def detect_arch(positions, velocities, radii, compression, room: Room,
                force_threshold=100.0, speed_threshold=0.35):
    r"""Return arch existence, component indices and strong contact edges.

    Generalized across all openings in ``room.openings`` (left, right, top,
    bottom). adjacency[i,j] = (k*h_ij >= threshold). In LaTeX
    $G_{ij}=\mathbf{1}[kh_{ij}\geq F_{min}]$. The boolean (N,N) matrix
    is traversed by depth-first search. Endpoints must touch circular disks
    around both jambs within radius+0.025 m; all graph vertices must be within
    1.8 m upstream or 0.35 m downstream of the exit plane.
    """
    n = len(positions)
    if n < 2:
        return False, [], []
    openings = room.openings
    multi = len(openings) > 1
    any_active = False
    arch_members = set()
    edge_set = set()
    for opening in openings:
        axis = 0 if opening.side in ("left", "right") else 1
        sign = 1 if opening.side in ("right", "top") else -1
        boundary = (room.width if axis == 0 else room.height) if sign == 1 else 0.0
        rel_out = sign * (positions[:, axis] - boundary)
        near = (rel_out > -1.8) & (rel_out < 0.35)
        if multi:
            near = near & (np.abs(positions[:, 1 - axis] - opening.center) <= opening.width / 2.0 + 1.5)
        adjacency = (compression >= force_threshold) & near[:, None] & near[None, :]
        np.fill_diagonal(adjacency, False)
        for i, j in np.argwhere(np.triu(adjacency, 1)).tolist():
            edge_set.add((int(i), int(j)))
        lo = opening.center - opening.width / 2.0
        hi = opening.center + opening.width / 2.0
        jamb_lo = [boundary, lo] if axis == 0 else [lo, boundary]
        jamb_hi = [boundary, hi] if axis == 0 else [hi, boundary]
        lower = np.linalg.norm(positions - jamb_lo, axis=1) <= radii + 0.025
        upper = np.linalg.norm(positions - jamb_hi, axis=1) <= radii + 0.025
        seen = np.zeros(n, dtype=bool)
        for root in np.flatnonzero(near):
            if seen[root]:
                continue
            stack, component = [int(root)], []
            seen[root] = True
            while stack:
                node = stack.pop()
                component.append(node)
                neighbors = np.flatnonzero(adjacency[node] & ~seen)
                seen[neighbors] = True
                stack.extend(neighbors.tolist())
            members = np.asarray(component)
            if lower[members].any() and upper[members].any() and len(members) >= 2:
                if np.mean(np.linalg.norm(velocities[members], axis=1)) < speed_threshold:
                    any_active = True
                    arch_members.update(component)
                    break
    return any_active, sorted(arch_members), [list(e) for e in sorted(edge_set)]


@dataclass
class ArchTracker:
    r"""Accumulate sampled arch durations in seconds with left-interval timing."""
    duration: float = 0.0
    longest: float = 0.0
    episodes: int = 0
    current: float = 0.0
    previous_time: float = 0.0
    previous_active: bool = False

    def update(self, time, active):
        r"""Assign [previous_time,time) to the previous sampled graph state.

        The estimated integral is sum(I_arch*delta_t), or
        $T_{arch}\approx\sum I_{arch}(t_n)\Delta t_n$. Sampling uncertainty
        is at least one recording interval per transition; this is documented.
        """
        if self.previous_active:
            interval = time - self.previous_time
            self.duration += interval
            self.current += interval
            self.longest = max(self.longest, self.current)
        if active and not self.previous_active:
            self.episodes += 1
            self.current = 0.0
        if not active:
            self.current = 0.0
        self.previous_active, self.previous_time = bool(active), float(time)
