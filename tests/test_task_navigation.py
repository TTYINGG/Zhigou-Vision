import math


def layout(walls=()):
    return {"width": 8, "depth": 8, "floors": [{"id": "f", "width": 8, "depth": 8}],
            "walls": list(walls), "shelves": [], "fixtures": []}


def test_route_respects_rotated_obstacle_and_clearance():
    from zhigou.domain.task_navigation import NavigationModel
    wall = {"id": "wall", "floor_id": "f", "x": 3, "z": 2, "width": 1, "depth": 4, "rotation": 25}
    model = NavigationModel(layout([wall]), {"clearance_m": .2, "grid_size_m": .25})
    route = model.route({"floor_id": "f", "x": 1, "z": 4}, [{"product_id": 1, "floor_id": "f", "x": 7, "z": 4}])
    assert route["status"] == "available"
    # Independent local rotated rectangle inclusion; no reliance on path's collision routine.
    theta = math.radians(25)
    for a, b in zip(route["points"], route["points"][1:]):
        for step in range(101):
            x = a["x"] + (b["x"]-a["x"]) * step/100 - 3.5
            z = a["z"] + (b["z"]-a["z"]) * step/100 - 4
            u, v = x*math.cos(theta)+z*math.sin(theta), -x*math.sin(theta)+z*math.cos(theta)
            assert not (abs(u) <= .7 and abs(v) <= 2.2)


def test_sealed_wall_is_unreachable():
    from zhigou.domain.task_navigation import NavigationModel
    wall = {"id": "wall", "floor_id": "f", "x": 3.5, "z": 0, "width": 1, "depth": 8, "rotation": 0}
    result = NavigationModel(layout([wall]), {"clearance_m": .1}).route(
        {"floor_id": "f", "x": 1, "z": 1}, [{"product_id": 1, "floor_id": "f", "x": 7, "z": 1}])
    assert result["status"] == "unavailable" and result["unreachable"]


def test_cross_floor_requires_authored_connections_and_cannot_teleport():
    from zhigou.domain.task_navigation import NavigationModel
    scene = layout()
    scene["floors"].append({"id": "g", "width": 8, "depth": 8})
    start = {"floor_id": "f", "x": 1, "z": 1}
    stop = {"floor_id": "g", "x": 7, "z": 1, "product_id": 1}
    assert NavigationModel(scene, {}).route(start, [stop])["status"] == "unavailable"
    connection = {"id": "stairs", "from": {"floor_id": "f", "x": 2, "z": 1}, "to": {"floor_id": "g", "x": 2, "z": 1}, "distance_m": 4}
    model = NavigationModel(scene, {"connections": [connection]})
    result = model.route(start, [stop])
    assert result["status"] == "available" and result["distance_m"] == 10
    changes = [(a, b) for a, b in zip(result["points"], result["points"][1:]) if a["floor_id"] != b["floor_id"]]
    assert len(changes) == 1 and changes[0] == (connection["from"], connection["to"])
