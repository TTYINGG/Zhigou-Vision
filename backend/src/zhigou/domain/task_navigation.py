"""Conservative rotated-rectangle clearance, four-neighbour A*, authored inter-floor graph."""
import heapq
import math


def distance(a, b):
    return math.hypot(a["x"]-b["x"], a["z"]-b["z"])


class NavigationModel:
    def __init__(self, layout, config):
        self.floors = {f["id"]: f for f in layout["floors"]}
        self.clearance = config.get("clearance_m", .2)
        self.grid = config.get("grid_size_m", .25)
        self.connections = config.get("connections", [])
        self.obstacles = {fid: [] for fid in self.floors}
        fixtures = {rule["id"]: rule["blocking"] for rule in config.get("fixture_rules", [])}
        for kind in ("walls", "shelves", "fixtures"):
            for obj in layout.get(kind, []):
                if kind == "fixtures" and fixtures.get(obj["id"]) is False:
                    continue
                self.obstacles[obj["floor_id"]].append(obj)
        self.cache = {}

    def expired(self):
        available = getattr(self, "budget_available", None)
        return available is not None and not available()

    @staticmethod
    def _local(point, obj):
        dx = point["x"]-obj["x"]-obj["width"]/2
        dz = point["z"]-obj["z"]-obj["depth"]/2
        a = math.radians(obj.get("rotation", 0))
        return dx*math.cos(a)+dz*math.sin(a), -dx*math.sin(a)+dz*math.cos(a)

    def segment_free(self, a, b):
        """Slab intersection against inflated local rectangles, including segment interiors."""
        fid = a["floor_id"]
        if fid != b["floor_id"] or fid not in self.floors:
            return False
        floor = self.floors[fid]
        for p in (a, b):
            if not (self.clearance <= p["x"] <= floor["width"]-self.clearance
                    and self.clearance <= p["z"] <= floor["depth"]-self.clearance):
                return False
        for obj in self.obstacles[fid]:
            u, v = self._local(a, obj)
            end_u, end_v = self._local(b, obj)
            low, high = 0., 1.
            collision = True
            for start, end, half in ((u, end_u, obj["width"]/2+self.clearance), (v, end_v, obj["depth"]/2+self.clearance)):
                delta = end-start
                if abs(delta) < 1e-12:
                    if abs(start) > half:
                        collision = False
                        break
                else:
                    t1, t2 = (-half-start)/delta, (half-start)/delta
                    low, high = max(low, min(t1, t2)), min(high, max(t1, t2))
                    if low > high:
                        collision = False
                        break
            if collision:
                return False
        return True

    def valid_point(self, point):
        return self.segment_free(point, point)

    @staticmethod
    def _key(p):
        return p["floor_id"], round(p["x"], 7), round(p["z"], 7)

    def _same_floor(self, start, goal):
        if self.expired():
            return None
        key = (self._key(start), self._key(goal))
        if key in self.cache:
            return self.cache[key]
        if not self.valid_point(start) or not self.valid_point(goal):
            return None
        fid = start["floor_id"]
        floor = self.floors[fid]
        if math.ceil(floor["width"]/self.grid)*math.ceil(floor["depth"]/self.grid) > 100000:
            return None
        if self.segment_free(start, goal):
            # A straight line is valid only after independent full segment collision checking.
            result = ([dict(start), dict(goal)], distance(start, goal))
            self.cache[key] = result
            return result
        def point(node):
            return {"floor_id": fid, "x": node[0]*self.grid, "z": node[1]*self.grid}
        def attached(p):
            ix, iz = int(round(p["x"]/self.grid)), int(round(p["z"]/self.grid))
            return [(x, z) for x in range(ix-1, ix+2) for z in range(iz-1, iz+2) if self.segment_free(p, point((x, z)))]
        starts, goals = attached(start), set(attached(goal))
        costs, parents, queue = {}, {}, []
        for node in starts:
            cost = distance(start, point(node))
            costs[node] = cost
            parents[node] = None
            heapq.heappush(queue, (cost+distance(point(node), goal), cost, node))
        while queue:
            if self.expired():
                return None
            _, cost, node = heapq.heappop(queue)
            if cost != costs[node]:
                continue
            if node in goals:
                path = [dict(goal)]
                current = node
                while current is not None:
                    path.append(point(current))
                    current = parents[current]
                path.append(dict(start))
                path.reverse()
                # No unvalidated curve smoothing. Drop only identical coordinates.
                path = [p for i, p in enumerate(path) if not i or self._key(p) != self._key(path[i-1])]
                result = (path, sum(distance(a, b) for a, b in zip(path, path[1:])))
                self.cache[key] = result
                return result
            for dx, dz in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                other = node[0]+dx, node[1]+dz
                new_cost = cost+self.grid
                if new_cost < costs.get(other, math.inf) and self.segment_free(point(node), point(other)):
                    costs[other], parents[other] = new_cost, node
                    heapq.heappush(queue, (new_cost+distance(point(other), goal), new_cost, other))
        self.cache[key] = None
        return None

    def path(self, start, goal):
        if self.expired():
            return None
        # Endpoint graph: reachable same-floor segments and only explicitly configured transitions.
        nodes = [start, goal]
        transitions = {}
        for connection in self.connections:
            i = len(nodes)
            nodes.extend([connection["from"], connection["to"]])
            transitions[i, i+1] = transitions[i+1, i] = connection["distance_m"]
        if len(nodes) == 2:
            return self._same_floor(start, goal) if start["floor_id"] == goal["floor_id"] else None
        costs, parents, queue = {0: 0.}, {}, [(0., 0)]
        while queue:
            if self.expired():
                return None
            cost, index = heapq.heappop(queue)
            if cost != costs[index]:
                continue
            if index == 1:
                segments = []
                while index:
                    previous, path = parents[index]
                    segments.append(path)
                    index = previous
                points = []
                for segment in reversed(segments):
                    points.extend(segment if not points else segment[1:])
                return points, cost
            for other, node in enumerate(nodes):
                if other == index:
                    continue
                if (index, other) in transitions:
                    segment = ([dict(nodes[index]), dict(node)], transitions[index, other])
                elif nodes[index]["floor_id"] == node["floor_id"]:
                    segment = self._same_floor(nodes[index], node)
                else:
                    segment = None
                if segment is None:
                    continue
                new_cost = cost+segment[1]
                if new_cost < costs.get(other, math.inf):
                    costs[other] = new_cost
                    parents[other] = index, segment[0]
                    heapq.heappush(queue, (new_cost, other))
        return None

    def route(self, start, pickups):
        result = {"status": "unavailable", "floor_id": start["floor_id"], "start_source": "user", "points": [],
                  "pickup_points": [], "distance_m": 0., "distance_unit": "m", "unreachable": [], "warnings": []}
        if not self.valid_point(start):
            result["warnings"] = ["用户起点不在有清距的通行区域"]
            result["unreachable"] = [{"product_id": p["product_id"], "reason": "invalid_start"} for p in pickups]
            return result
        reachable = []
        for pickup in pickups:
            if self.expired():
                result["warnings"].append("导航计算达到资源时间上限，未完成路线验证")
                return result
            if self.path(start, pickup) is None:
                result["unreachable"].append({"product_id": pickup["product_id"], "reason": "no_passable_path_or_connection"})
            else:
                reachable.append(pickup)
        # Exact visit order for <=8 stops by subset DP, otherwise explicit nearest-neighbour heuristic.
        order = []
        if len(reachable) <= 8 and reachable:
            paths = {(i, j): self.path(a, b) for i, a in enumerate([start]+reachable)
                     for j, b in enumerate([start]+reachable) if i != j}
            if self.expired():
                result["warnings"].append("导航计算达到资源时间上限，未完成路线验证")
                return result
            dp = {}
            for i in range(len(reachable)):
                dp[1 << i, i] = paths[0, i+1][1], [i]
            for count in range(1, len(reachable)):
                if self.expired():
                    return result
                for (mask, last), (cost, visited) in list(dp.items()):
                    if mask.bit_count() != count:
                        continue
                    for j in range(len(reachable)):
                        segment = paths[last+1, j+1] if last != j else None
                        if mask & (1 << j) or segment is None:
                            continue
                        state = mask | (1 << j), j
                        value = cost+segment[1]
                        if value < dp.get(state, (math.inf, []))[0]:
                            dp[state] = value, visited+[j]
            full = (1 << len(reachable))-1
            choices = [value for (mask, _), value in dp.items() if mask == full]
            order = [reachable[i] for i in min(choices)[1]] if choices else []
        elif reachable:
            result["warnings"].append("超过8个取货点，取货顺序使用最近邻启发式，不保证全局最优")
            remaining, current = list(reachable), start
            while remaining:
                if self.expired():
                    return result
                choices = []
                for index, pickup in enumerate(remaining):
                    segment = self.path(current, pickup)
                    if segment is None:
                        result["warnings"].append("导航计算达到资源时间上限，未完成路线验证")
                        return result
                    choices.append((segment[1], index, pickup))
                best = min(choices, key=lambda value: (value[0], value[1]))[2]
                order.append(best)
                remaining.remove(best)
                current = best
        current, result["points"] = start, [dict(start)]
        for pickup in order:
            path = self.path(current, pickup)
            if path is None:
                result["warnings"].append("导航计算未完成，请重试")
                return result
            segment, length = path
            result["points"].extend(segment[1:])
            result["distance_m"] += length
            result["pickup_points"].append(pickup)
            current = pickup
        result["distance_m"] = round(result["distance_m"], 4)
        result["status"] = "partial" if order and result["unreachable"] else "available" if order or not pickups else "unavailable"
        return result
