"""Static clearance-aware grid routing to any reachable exit (SI units).

Eight-neighbor Dijkstra uses checked edges; steering shortcuts are also checked.
The grid is conservative and may reject passages near its resolution limit.
Routes minimize distance, not congestion or predicted travel time.
"""
import heapq
import numpy as np
from src.physics.geometry import wall_segments, segment_distances


class Router:
    def __init__(self, room, clearance, spacing=.25):
        self.room, self.clearance = room, clearance
        self.walls = wall_segments(room)
        self.spacing = spacing
        self.nx = int(np.ceil(room.width/spacing))+1
        self.ny = int(np.ceil(room.height/spacing))+1
        self.points = np.array([(x, y) for x in np.linspace(0, room.width, self.nx)
                                for y in np.linspace(0, room.height, self.ny)])
        self.free = self.clear(self.points)
        self.distance = np.full(len(self.points), np.inf)
        self.next = np.full(len(self.points), -1, dtype=int)
        self.targets = np.zeros_like(self.points)
        heap = []
        for i, p in enumerate(self.points):
            if not self.free[i]:
                continue
            for e in room.openings:
                axis = 0 if e.side in ('left', 'right') else 1
                boundary = (room.width if e.side == 'right' else room.height) if e.side in ('right', 'top') else 0
                if abs(p[axis]-boundary) > spacing*1.1 or abs(p[1-axis]-e.center) > e.width/2-clearance:
                    continue
                target = p.copy()
                target[axis] = boundary + (1 if e.side in ('right', 'top') else -1)
                if self.visible(p, target):
                    self.distance[i] = 0
                    self.targets[i] = target
                    heapq.heappush(heap, (0, i))
                    break
        while heap:
            cost, i = heapq.heappop(heap)
            if cost != self.distance[i]:
                continue
            x, y = divmod(i, self.ny)
            for dx, dy in ((1,0),(-1,0),(0,1),(0,-1),(1,1),(1,-1),(-1,1),(-1,-1)):
                xx, yy = x+dx, y+dy
                if not (0 <= xx < self.nx and 0 <= yy < self.ny):
                    continue
                j = xx*self.ny+yy
                candidate = cost + np.linalg.norm(self.points[j]-self.points[i])
                if self.free[j] and candidate < self.distance[j] and self.visible(self.points[i], self.points[j]):
                    self.distance[j], self.next[j] = candidate, i
                    self.targets[j] = self.targets[i]
                    heapq.heappush(heap, (candidate, j))

    def clear(self, points):
        distance, _, _ = segment_distances(points, self.walls)
        valid = np.all(distance >= self.clearance, axis=1)
        for pillar in self.room.pillars:
            valid &= np.linalg.norm(points-[pillar.x,pillar.y], axis=1) >= pillar.radius+self.clearance
        return valid

    def visible(self, a, b):
        """Return True iff segment a->b stays strictly at least ``clearance`` from all walls and pillars.

        Uses exact analytical 2-D segment-to-segment distance (intersection test
        plus all four endpoint-to-segment projections) and exact point-to-segment
        distance for circular pillars.
        """
        a = np.asarray(a, dtype=float)
        b = np.asarray(b, dtype=float)
        ab = b - a
        ab_len2 = float(np.dot(ab, ab))
        if len(self.walls):
            starts = self.walls[:, 0]
            ends = self.walls[:, 1]
            cd = ends - starts
            # Exact segment-segment intersection test (handles crossing even if clearance == 0).
            if ab_len2 > 1e-24:
                denom = ab[0] * cd[:, 1] - ab[1] * cd[:, 0]
                non_par = np.abs(denom) > 1e-12
                if np.any(non_par):
                    ac = starts[non_par] - a
                    d_np = denom[non_par]
                    cd_np = cd[non_par]
                    t = (ac[:, 0] * cd_np[:, 1] - ac[:, 1] * cd_np[:, 0]) / d_np
                    u = (ac[:, 0] * ab[1] - ac[:, 1] * ab[0]) / d_np
                    if np.any((t >= -1e-12) & (t <= 1.0 + 1e-12) & (u >= -1e-12) & (u <= 1.0 + 1e-12)):
                        return False
            # Endpoints a, b to every wall segment.
            d_ab, _, _ = segment_distances(np.vstack((a, b)), self.walls)
            if np.any(d_ab < self.clearance):
                return False
            # Wall endpoints to segment a->b.
            if ab_len2 > 1e-24:
                wall_pts = np.vstack((starts, ends))
                s = np.clip(((wall_pts - a) @ ab) / ab_len2, 0.0, 1.0)
                closest = a + s[:, None] * ab
                if np.any(np.linalg.norm(wall_pts - closest, axis=1) < self.clearance):
                    return False
        for p in self.room.pillars:
            c = np.array([p.x, p.y], dtype=float)
            s = 0.0 if ab_len2 <= 1e-24 else float(np.clip(np.dot(c - a, ab) / ab_len2, 0.0, 1.0))
            if float(np.linalg.norm(c - (a + s * ab))) < p.radius + self.clearance:
                return False
        return True

    def _clear_line_of_sight(self, a, b):
        """Return True if segment a->b does not cross any wall or enter a pillar.

        Used only as a near-wall recovery check when crowd compression pushes an
        agent closer than full ``clearance`` to a wall, jamb, or pillar so the
        agent keeps steering toward the nearest reachable node instead of
        receiving a zero heading and actively braking.
        """
        if len(self.walls):
            ab = b - a
            ab_len = float(np.linalg.norm(ab))
            if ab_len > 1e-12:
                starts = self.walls[:, 0]
                ends = self.walls[:, 1]
                cd = ends - starts
                denom = ab[0] * cd[:, 1] - ab[1] * cd[:, 0]
                parallel = np.abs(denom) <= 1e-12
                ac = starts - a
                safe_d = np.where(parallel, 1.0, denom)
                t = (ac[:, 0] * cd[:, 1] - ac[:, 1] * cd[:, 0]) / safe_d
                u = (ac[:, 0] * ab[1] - ac[:, 1] * ab[0]) / safe_d
                # Ignore exact contact right at endpoint a when stepping away.
                hits = (~parallel) & (t > 1e-6) & (t < 1.0 - 1e-9) & (u >= -1e-9) & (u <= 1.0 + 1e-9)
                if np.any(hits):
                    return False
        for p in self.room.pillars:
            c = np.array([p.x, p.y])
            ab = b - a
            ab2 = float(np.dot(ab, ab))
            t = 0.0 if ab2 < 1e-12 else float(np.clip(np.dot(c - a, ab) / ab2, 0.0, 1.0))
            closest = a + t * ab
            if float(np.linalg.norm(closest - c)) < p.radius - 1e-6:
                return False
        return True

    def waypoint(self, p):
        p = np.asarray(p, dtype=float)
        distances = np.linalg.norm(self.points-p, axis=1)
        candidates = np.flatnonzero((distances < self.spacing*2.5) & np.isfinite(self.distance))
        candidates = sorted(candidates, key=lambda i: distances[i]+self.distance[i])
        for i in candidates:
            if not self.visible(p, self.points[i]):
                continue
            if self.visible(p, self.targets[i]):
                return self.targets[i]
            target = self.points[i]
            for _ in range(12):
                j = self.next[i]
                if j < 0 or not self.visible(p, self.points[j]):
                    break
                target, i = self.points[j], j
            return target
        # Near-wall recovery: if compression pushed p inside the conservative
        # clearance envelope, steer toward the best reachable node with an
        # unobstructed line of sight (still returning None if walled off).
        for i in candidates:
            if not self._clear_line_of_sight(p, self.points[i]):
                continue
            if self._clear_line_of_sight(p, self.targets[i]):
                return self.targets[i]
            target = self.points[i]
            for _ in range(12):
                j = self.next[i]
                if j < 0 or not self._clear_line_of_sight(p, self.points[j]):
                    break
                target, i = self.points[j], j
            return target
        return None

    def directions(self, positions):
        result = np.zeros_like(positions)
        for i, p in enumerate(positions):
            target = self.waypoint(p)
            if target is not None:
                delta = target-p
                result[i] = delta/max(np.linalg.norm(delta), 1e-12)
        return result

    def cost(self, p):
        distances=np.linalg.norm(self.points-p,axis=1)
        candidates=np.flatnonzero((distances<self.spacing*2.5)&np.isfinite(self.distance))
        for i in sorted(candidates,key=lambda i:distances[i]+self.distance[i]):
            if self.visible(p,self.points[i]):
                return float(distances[i]+self.distance[i])
        return float('inf')
