r"""Explicit Newtonian timestepping with observable speed safeguards.

Semi-implicit Euler uses v[n+1]=v[n]+dt*a[n], then x[n+1]=x[n]+dt*v[n+1].
Velocity Verlet uses x[n+1]=x[n]+dt*v[n]+dt²*a[n]/2 and the average of old
and new acceleration for velocity. Velocity-dependent HFV damping requires
iterated endpoint evaluation; the resulting method is not symplectic.
"""
import numpy as np


def clamp_velocity(velocity, max_speed):
    r"""Return direction-preserving capped velocities and a count of capped rows.

    Multiplication by min(1,vmax/|v|), or $\min(1,v_{max}/\|v\|)$,
    broadcasts a (N,1) dimensionless scale onto (N,2) velocities in m/s.
    This is a numerical modification; its frequency must be reported.
    """
    norm = np.linalg.norm(velocity, axis=1)
    factor = np.minimum(1.0, max_speed / np.maximum(norm, 1e-12))
    return velocity * factor[:, None], int(np.count_nonzero(norm > max_speed))


def semi_implicit_euler(positions, velocities, force, mass, dt, max_speed):
    r"""Advance one first-order step; return positions, velocities, clamp count.

    Newtons/kg gives m/s². Multiplication by dt gives m/s; the subsequent
    position increment is dt*v_new in meters. The new velocity improves
    elastic stability compared with forward Euler's old-velocity drift.
    """
    next_velocity, count = clamp_velocity(velocities + dt * force / mass, max_speed)
    return positions + dt * next_velocity, next_velocity, count


def velocity_verlet(positions, velocities, force_function, mass, dt, max_speed, initial_force=None):
    r"""Advance generalized Verlet using residual-checked endpoint iteration.

    force_function(x,v) returns (N,2) Newtons. Pass ``initial_force`` when
    already evaluated at ``(positions, velocities)`` to avoid a redundant
    O(N²) kernel call. For velocity-independent force this reduces exactly to
    standard velocity Verlet. With damping, up to five fixed-point iterations
    approximate v_new=v_old+dt*(a_old+a(x_new,v_new))/2 with early stopping
    at residual <= 1e-10 m/s (2nd-order accurate, not symplectic; explicit
    stability still requires dt * gamma <= 2). Velocity clamping only adjusts
    displacement for the specific rows whose speed exceeds max_speed.
    """
    f0 = force_function(positions, velocities) if initial_force is None else initial_force
    acceleration = f0 / mass
    next_position = positions + dt * velocities + 0.5 * dt * dt * acceleration
    estimate = velocities + dt * acceleration
    if len(positions):
        for _ in range(5):
            endpoint = force_function(next_position, estimate) / mass
            next_estimate = velocities + 0.5 * dt * (acceleration + endpoint)
            residual = float(np.max(np.linalg.norm(next_estimate - estimate, axis=1)))
            estimate = next_estimate
            if residual <= 1e-10:
                break
    clamped_mask = np.linalg.norm(estimate, axis=1) > max_speed
    next_velocity, count = clamp_velocity(estimate, max_speed)
    # Only adjust displacement for rows where the speed safeguard actually fired.
    if count:
        bounded_position = positions + 0.5 * dt * (velocities + next_velocity)
        next_position = np.where(clamped_mask[:, None], bounded_position, next_position)
    return next_position, next_velocity, count
