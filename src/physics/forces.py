r"""Helbing-Farkas-Vicsek social, elastic and dissipative contact forces.

For d_ij=|x_i-x_j|, n_ij=(x_i-x_j)/d_ij, t_ij=(-n_y,n_x), and
h=max(r_i+r_j-d_ij,0), f_ij=[A exp((r_i+r_j-d_ij)/B)+k h] n_ij
+ kappa h ((v_j-v_i) dot t_ij) t_ij. In LaTeX:
$f_{ij}=[Ae^{(r_{ij}-d_{ij})/B}+kg(r_{ij}-d_{ij})]n_{ij}
+\kappa g(r_{ij}-d_{ij})\Delta v_{ji}^t t_{ij}$.
Normal magnitudes are retained separately: vector cancellation must never
hide compressive load when computing radial pressure in N/m.
"""
from dataclasses import dataclass
import math
import numpy as np
from src.config import Physics, Room
from src.physics.geometry import desired_directions, neighbor_pairs, segment_distances, wall_segments


@dataclass
class ForceResult:
    r"""SI force tensors and overlap diagnostics for one instantaneous state."""
    total: np.ndarray
    pair_normal: np.ndarray
    compression: np.ndarray
    boundary_normal: np.ndarray
    overlap: np.ndarray


def desired_force(velocities, directions, desired_speed, physics: Physics):
    r"""Compute m*(v0*e-v)/tau in Newtons for arrays of shape (N,2).

    In LaTeX $f_i^0=m(v_0e_i^0-v_i)/\tau$. A 0.5 s relaxation time
    expresses finite biomechanical acceleration. Scalars broadcast over both
    the pedestrian axis and the two Cartesian components.
    """
    speed = np.asarray(desired_speed)
    if speed.ndim == 1:
        speed = speed[:, None]
    return physics.mass * (speed * directions - velocities) / physics.tau


def pair_forces(positions, velocities, radii, physics: Physics, directions=None, *, spatial=None):
    r"""Return pair forces (N,N,2), normal load, compression and overlap (N,N).

    Axis 0 is the receiving body i, axis 1 the source j. The relative velocity
    v_j-v_i makes friction dissipative: summed mechanical friction power is
    nonpositive. Diagonals are explicitly zero, since a body cannot push itself.
    Coincident distinct centers get antisymmetric horizontal normals so even
    the singular fallback respects Newton's third law.

    When ``directions`` is provided and ``physics.anisotropy_lambda < 1.0``,
    the psychological exponential social repulsion is weighted by the
    Johansson–Helbing–Shukla (2007) angular vision factor
    ``lambda + (1 - lambda) * (1 + cos(phi_ij)) / 2``, while elastic
    compression and tangential friction remain strictly reciprocal.

    Positions (N,2) and radii (N,) are in meters, velocities (N,2) in m/s.
    Forces and loads are in Newtons, overlaps in meters. At N >= 256 the
    automatic path can omit distant social forces totaling at most 1e-8 N
    per receiver. Set spatial=False for all pairs or True to force the tree.
    """
    n = len(positions)
    # Beyond 2*r_max + tail, each social term is at most 1e-8/(n-1) N.
    # The vision weight is at most one and no contact can be omitted.
    tail = physics.B * math.log(max(1.0, physics.A * (n - 1) / 1e-8))
    pairs = neighbor_pairs(positions, 2 * radii.max(initial=0.0) + tail, spatial)
    directional = directions is not None and physics.anisotropy_lambda < 1.0 and n > 0
    if pairs is None:
        # Broadcast views with receiver and source axes (N,1) and (1,N).
        i, j = np.s_[:, None], np.s_[None, :]
        indices = np.arange(n)
        orientation = np.sign(indices[:, None] - indices[None, :])
    else:
        # Only the angular weight needs both directions evaluated separately.
        if directional:
            pairs = np.concatenate((pairs, pairs[:, ::-1]))
        i, j = pairs.T
        orientation = np.sign(i - j)
    delta = positions[i] - positions[j]
    distance = np.linalg.norm(delta, axis=-1)
    normal = delta / np.maximum(distance[..., None], 1e-12)
    normal[..., 0] = np.where(distance < 1e-12, orientation, normal[..., 0])
    normal[..., 1] = np.where(distance < 1e-12, 0.0, normal[..., 1])
    tangent = np.stack((-normal[..., 1], normal[..., 0]), axis=-1)
    signed_overlap = radii[i] + radii[j] - distance
    overlap = np.maximum(signed_overlap, 0.0)
    if pairs is None:
        np.fill_diagonal(overlap, 0.0)
    compression = physics.k * overlap
    # Clipping at 50 only guards pathological input overflow; normal runs are
    # far below it. Negative exponents underflow harmlessly at long distances.
    social = physics.A * np.exp(np.clip(signed_overlap / physics.B, -745, 50))
    if directional:
        # Unit vector from receiver i toward source j is -normal[i, j].
        dir_arr = np.asarray(directions, dtype=float)
        dir_norm = np.linalg.norm(dir_arr, axis=1, keepdims=True)
        unit_dir = np.where(dir_norm > 1e-12, dir_arr / np.maximum(dir_norm, 1e-12), 0.0)
        cos_phi = np.clip(-np.sum(normal * unit_dir[i], axis=-1), -1.0, 1.0)
        lam = physics.anisotropy_lambda
        vision_weight = lam + (1.0 - lam) * 0.5 * (1.0 + cos_phi)
        social = social * vision_weight
    normal_load = social + compression
    if pairs is None:
        np.fill_diagonal(normal_load, 0.0)
    relative_velocity = velocities[j] - velocities[i]
    sliding = np.sum(relative_velocity * tangent, axis=-1)
    friction = physics.kappa * overlap * sliding
    forces = normal_load[..., None] * normal + friction[..., None] * tangent
    if pairs is None:
        return forces, normal_load, compression, overlap

    # Preserve the public tensor shapes and the original reduction order.
    def expand(values, *, antisymmetric=False):
        matrix = np.zeros((n, n, *values.shape[1:]), dtype=values.dtype)
        matrix[i, j] = values
        if not directional:
            matrix[j, i] = -values if antisymmetric else values
        return matrix

    return expand(forces, antisymmetric=True), expand(normal_load), expand(compression), expand(overlap)


def boundary_forces(positions, velocities, radii, room: Room, physics: Physics):
    r"""Compute exact wall/circle forces and individual normal loads in Newtons.

    For a circle, surface distance is |x-c|-R (negative inside). For a wall,
    it is the shortest segment distance. Stationary boundary friction is
    -kappa*g(r-d)*(v dot t)*t, or $-\kappa g(r-d)(v\cdot t)t$.
    Distances broadcast (N,W) against radii[:,None]; summing axis 1 yields
    the (N,2) resultant, while retaining loads enables boundary pressure.
    """
    distance, normal, closest = segment_distances(positions, wall_segments(room))
    n_agents, n_segs = distance.shape
    # Avoid double-counting repulsion/elastic/friction when two segments meet at
    # the exact same vertex endpoint (e.g. L/T-junctions of interior baffles).
    if n_agents > 0 and n_segs > 1:
        diff2 = np.sum((closest[:, :, None, :] - closest[:, None, :, :]) ** 2, axis=3)
        earlier = np.tril(np.ones((n_segs, n_segs), dtype=bool), k=-1)
        dup_mask = np.any((diff2 < 1e-18) & earlier[None, :, :], axis=2) & (distance > 1e-12)
    else:
        dup_mask = np.zeros((n_agents, n_segs), dtype=bool)
    for pillar in room.pillars:
        delta = positions - np.array([pillar.x, pillar.y])
        norm = np.linalg.norm(delta, axis=1)
        direction = delta / np.maximum(norm[:, None], 1e-12)
        direction[norm < 1e-12] = [1.0, 0.0]
        distance = np.concatenate((distance, (norm - pillar.radius)[:, None]), axis=1)
        normal = np.concatenate((normal, direction[:, None, :]), axis=1)
        dup_mask = np.concatenate((dup_mask, np.zeros((n_agents, 1), dtype=bool)), axis=1)
    tangent = np.stack((-normal[..., 1], normal[..., 0]), axis=2)
    signed_overlap = radii[:, None] - distance
    overlap = np.maximum(signed_overlap, 0.0)
    load = physics.A * np.exp(np.clip(signed_overlap / physics.B, -745, 50)) + physics.k * overlap
    load = np.where(dup_mask, 0.0, load)
    overlap = np.where(dup_mask, 0.0, overlap)
    sliding = np.sum(velocities[:, None, :] * tangent, axis=2)
    force = load[..., None] * normal - (physics.kappa * overlap * sliding)[..., None] * tangent
    return force.sum(axis=1), load


def total_forces(positions, velocities, radii, room: Room, physics: Physics, desired_speed, directions=None, *, spatial=None):
    r"""Assemble m*dv/dt = f_desired + sum_j f_ij + sum_W f_iW.

    Pair tensor reduction over axis 1 adds neighbors, not Cartesian axes.
    The keyword spatial selects dense (False), tree (True) or automatic
    (None) neighbor evaluation for pair forces only.
    All outputs are Newtons except the diagnostic overlap matrix (meters).
    """
    eff_directions = desired_directions(positions, radii, room) if directions is None else directions
    pair, normal, compression, overlap = pair_forces(
        positions, velocities, radii, physics, directions=eff_directions, spatial=spatial
    )
    boundary, boundary_load = boundary_forces(positions, velocities, radii, room, physics)
    drive = desired_force(velocities, eff_directions, desired_speed, physics)
    return ForceResult(drive + pair.sum(axis=1) + boundary, normal, compression, boundary_load, overlap)
