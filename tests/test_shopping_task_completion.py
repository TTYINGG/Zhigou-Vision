"""v1.0.2 contracts verified against ASGI and disposable SQLite only."""
import sqlite3
import json
import pytest
from tests.test_shopping_tasks import env, headers, setup_task, post, start_device_round, poll


def maintain(env, path, payload):
    _, client, users = env
    h = headers(users, "merchant")
    revision = client.get(path, headers=h).json().get("configuration_revision", 0)
    return client.put(path, json={**payload, "expected_configuration_revision": revision}, headers=h)


def test_catalog_exposes_verified_units_and_customer_profile_only(env):
    task, product = setup_task(env)
    profile = {"brand": "实查品牌", "specification": "包装", "package_quantity": None,
               "unit_code": None, "verified": True, "verification_source": "现场实查"}
    assert maintain(env, f"/api/admin/products/{product['id']}/purchase-profile", {"profile": profile}).status_code == 200
    response = env[1].get("/api/shopping/task-catalog", headers=headers(env[2]))
    assert response.status_code == 200
    data = response.json()
    assert data["api_version"] == "1.0.2"
    assert data["requirements"][0]["unit_code"] == "piece"
    sku = next(p for p in data["products"] if p["product_id"] == product["id"])
    assert sku["purchase_profile"] == profile
    assert "owner_session" not in str(data) and "recognition_label" not in sku
    assert maintain(env, f"/api/admin/products/{product['id']}/purchase-profile", {"profile": {**profile, "package_quantity": 1}}).json()["error_code"] == "UNKNOWN_UNIT"


def test_configuration_cas_conflict_missing_revision_and_rollback(env):
    app, client, users = env
    path = "/api/admin/shopping/supply-rules"
    h = headers(users, "merchant")
    initial = client.get(path, headers=h).json()
    assert initial["configuration_revision"] == 0
    assert client.put(path, json={"rules": []}, headers=h).status_code == 400
    assert client.put(path, json={"rules": [], "expected_configuration_revision": 0}, headers=h).status_code == 200
    assert client.put(path, json={"rules": [], "expected_configuration_revision": 0}, headers=h).json()["error_code"] == "STALE_CONFIGURATION"
    product = app.extensions["database"].list_products()[0]
    saved = {"product_id": product["id"], "requirement_key": "fruit", "title": "水果", "unit_code": "piece", "units_supplied": 1, "verified": True, "verification_source": "实查"}
    assert client.put(path, json={"rules": [saved], "expected_configuration_revision": 1}, headers=h).status_code == 200
    with app.extensions["database"]._connect() as c:
        c.execute("CREATE TRIGGER fail_configuration BEFORE UPDATE ON task_configuration_revision BEGIN SELECT RAISE(ABORT,'configuration failed'); END")
    with pytest.raises(sqlite3.IntegrityError, match="configuration failed"):
        client.put(path, json={"rules": [], "expected_configuration_revision": 2}, headers=h)
    restored = client.get(path, headers=h).json()
    assert restored["configuration_revision"] == 2 and len(restored["rules"]) == 1


def test_candidate_snapshots_and_state_update_history_are_owned(env):
    task, product = setup_task(env)
    runtime, round_ = start_device_round(env, task)
    runtime.process_scan_event({"label": product["recognition_label"], "event_id": "delta-1"})
    client, h = env[1], headers(env[2])
    path = f"/api/shopping/check-rounds/{round_['id']}/events"
    first = client.get(path, params={"update_cursor": 0}, headers=h).json()
    event = first["events"][0]
    candidate = event["candidates"][0]
    assert candidate["purchase_profile"] is None
    assert candidate["match_explanations"][0]["requirement_key"] == "fruit"
    assert "人工" in candidate["identity_notice"]
    assert maintain(env, f"/api/admin/products/{product['id']}/purchase-profile", {"profile": {"brand": "后来的资料"}}).status_code == 200
    assert poll(env, round_["id"])["events"][0]["candidates"][0]["purchase_profile"] is None
    post(env, f"check-rounds/{round_['id']}/close", {"reason": "结束"})
    second = client.get(path, params={"update_cursor": first["next_update_cursor"]}, headers=h).json()
    assert second["events"][0]["status"] == "expired"
    assert second["events"][0]["event_revision"] > event["event_revision"]
    rounds_path = f"/api/shopping/tasks/{task['id']}/check-rounds"
    assert client.get(rounds_path, headers=h).json()["rounds"][0]["status"] == "closed"
    assert client.get(rounds_path, headers=headers(env[2], "merchant")).status_code == 404


def test_changed_requirements_keep_accepted_baseline_and_confirmed_quantity(env):
    task, product = setup_task(env)
    plan = post(env, f"tasks/{task['id']}/plans", {"expected_task_revision": 1}).json()["plan"]
    assert plan["inventory_snapshot_at"] and plan["created_at"]
    assert plan["stock_snapshot"][0]["stock_quantity"] >= 0
    task = post(env, f"tasks/{task['id']}/plans/{plan['id']}/accept", {"expected_task_revision": 1, "expected_cart_revision": 0}).json()["task"]
    assert not task["needs_replan"]
    task = post(env, f"tasks/{task['id']}/cart-items", {"expected_task_revision": task["task_revision"], "expected_cart_revision": task["cart_revision"], "product_id": product["id"], "quantity": 1, "idempotency_key": "fixed"}).json()["task"]
    task = env[1].patch(f"/api/shopping/tasks/{task['id']}", json={"expected_task_revision": task["task_revision"], "requirements": [{"key": "fruit", "title": "水果", "required_quantity": 3, "unit_code": "piece"}]}, headers=headers(env[2])).json()["task"]
    assert task["accepted_plan_id"] == plan["id"] and task["needs_replan"]
    updated = post(env, f"tasks/{task['id']}/replan", {"expected_task_revision": task["task_revision"], "reason": "需求修改"}).json()["plan"]
    assert updated["changes"] == [{"product_id": product["id"], "before_quantity": 2, "after_quantity": 3, "quantity_delta": 1, "reason": "需求修改；根据当前已核实供给、库存、预算与锁定约束重新求解"}]
    assert updated["fixed_quantities"] == [{"product_id": product["id"], "quantity": 1}]
    assert env[0].extensions["database"].get_cart(task["user_id"])["item_count"] == 1


def test_less_walking_without_navigation_is_unknown_not_fake_distance(env):
    task, _ = setup_task(env)
    layout = env[1].get("/api/store-map").json()
    response = post(env, f"tasks/{task['id']}/plans", {"expected_task_revision": 1, "objective": "less_walking", "expected_layout_revision": layout["revision"], "start": {"floor_id": "floor-1", "x": 1, "z": 1}})
    assert response.status_code == 200
    plan = response.json()["plan"]
    assert plan["solver_status"] == "UNKNOWN" and plan["items"] == []
    assert plan["walking_route"] is None
    assert plan["diagnostics"][0]["code"] == "NAVIGATION_UNAVAILABLE"


def test_walking_choice_uses_passable_detour_and_matches_independent_enumeration():
    from itertools import product as combinations
    from zhigou.domain.task_navigation import NavigationModel
    from zhigou.domain.task_inputs import requirements
    from zhigou.application.task_walking import search_walking
    req = requirements([{"key": "fruit", "title": "水果", "unit_code": "piece", "required_quantity": 2}])
    products = [{"id": pid, "name": str(pid), "active": True, "price_cents": price, "stock_quantity": 2} for pid, price in [(1, 100), (2, 200)]]
    rules = [{"id": pid, "product_id": pid, "requirement_key": "fruit", "unit_code": "piece", "units_supplied": 1, "verified": True, "verification_source": "实查"} for pid in (1, 2)]
    layout = {"floors": [{"id": "f", "width": 10, "depth": 10}], "walls": [{"floor_id": "f", "x": 2, "z": 0, "width": .5, "depth": 8}], "shelves": [], "fixtures": []}
    model = NavigationModel(layout, {"clearance_m": .2, "grid_size_m": .25})
    start = {"floor_id": "f", "x": 1, "z": 1}
    pickups = {1: {"product_id": 1, "floor_id": "f", "x": 3, "z": 1}, 2: {"product_id": 2, "floor_id": "f", "x": 1, "z": 6}}
    assert model.path(start, pickups[1])[1] > model.path(start, pickups[2])[1]
    result = search_walking(req, products, rules, 1000, [], {}, None, model, start, pickups)
    oracle = []
    for a, b in combinations(range(3), repeat=2):
        if a+b < 2:
            continue
        route = model.route(start, [pickups[i] for i, qty in ((1, a), (2, b)) if qty])
        oracle.append((route["distance_m"], a*100+b*200, a, b))
    best = min(oracle)
    assert {i["product_id"]: i["quantity"] for i in result["items"]} == {2: 2}
    assert result["walking_route"]["distance_m"] == best[0]
    assert result["solver_status"] == "FEASIBLE"
    assert result["walking_search"]["search_complete"] and not result["walking_search"]["global_optimality_proven"]
    capped = search_walking(req, products, rules, 1000, [], {}, None, model, start, pickups, combination_limit=1)
    assert capped["solver_status"] == "FEASIBLE" and not capped["walking_search"]["search_complete"]
    assert capped["walking_search"]["termination_reason"] == "combination_limit"
    tiny = search_walking(req, products, rules, 1000, [], {}, None, model, start, pickups, time_limit_ms=0)
    assert tiny["solver_status"] == "UNKNOWN" and tiny["walking_search"]["termination_reason"] == "time_limit"


def test_walking_deadline_keeps_seed_and_returns_unknown_without_seed(monkeypatch):
    from zhigou.application import task_walking
    from zhigou.domain.task_inputs import requirements
    from zhigou.domain.task_navigation import NavigationModel
    req = requirements([{"key": "f", "title": "f", "unit_code": "piece", "required_quantity": 1}])
    products = [{"id": 1, "name": "p", "active": True, "price_cents": 10, "stock_quantity": 1}]
    rules = [{"id": 1, "product_id": 1, "requirement_key": "f", "unit_code": "piece", "units_supplied": 1, "verified": True, "verification_source": "checked"}]
    model = NavigationModel({"floors": [{"id": "f", "width": 10, "depth": 10}]}, {"clearance_m": .2})
    start = {"floor_id": "f", "x": 1, "z": 1}
    pickup = {"product_id": 1, "floor_id": "f", "x": 2, "z": 1}
    clock = {"time": 0.0}
    original_solve = task_walking.solve
    def consume_budget(*args, **kwargs):
        result = original_solve(*args, **kwargs)
        clock["time"] = .099
        return result
    original_route = model.route
    def finish_budget(*args, **kwargs):
        result = original_route(*args, **kwargs)
        clock["time"] = .101
        return result
    monkeypatch.setattr(task_walking, "monotonic", lambda: clock["time"])
    monkeypatch.setattr(task_walking, "solve", consume_budget)
    monkeypatch.setattr(model, "route", finish_budget)
    result = task_walking.search_walking(req, products, rules, None, [], {}, None, model, start, {1: pickup}, time_limit_ms=100)
    assert result["solver_status"] == "FEASIBLE" and result["items"][0]["quantity"] == 1
    assert not result["walking_search"]["search_complete"] and result["walking_search"]["termination_reason"] == "time_limit"


def test_real_walking_api_rejects_changed_navigation_before_accept(env):
    task, product = setup_task(env)
    app, client, users = env
    app.extensions["database"].update_product(product["id"], shelf_id="fruit-a01", level="1")
    layout = client.get("/api/store-map").json()
    nav = {"layout_revision": layout["revision"], "verified": True, "verification_source": "演示实查",
        "pickup_points": [{"product_id": product["id"], "shelf_id": "fruit-a01", "floor_id": "floor-1", "x": 3, "z": 2.4}]}
    assert maintain(env, "/api/admin/store-navigation", {"navigation": nav}).status_code == 200
    data = {"expected_task_revision": 1, "objective": "less_walking", "expected_layout_revision": layout["revision"], "start": {"floor_id": "floor-1", "x": 10, "z": 15.6}}
    response = post(env, f"tasks/{task['id']}/plans", data)
    assert response.status_code == 200, response.text
    plan = response.json()["plan"]
    assert plan["solver_status"] == "FEASIBLE" and plan["walking_route"]["distance_m"] > 0
    assert maintain(env, "/api/admin/store-navigation", {"navigation": {**nav, "verification_source": "再次实查"}}).status_code == 200
    response = post(env, f"tasks/{task['id']}/plans/{plan['id']}/accept", {"expected_task_revision": 1, "expected_cart_revision": 0})
    assert response.json()["error_code"] == "STALE_PLAN"


def test_failed_suggestion_does_not_undo_goal_or_confirmed_cart(env):
    task, product = setup_task(env)
    plan = post(env, f"tasks/{task['id']}/plans", {"expected_task_revision": 1}).json()["plan"]
    task = post(env, f"tasks/{task['id']}/plans/{plan['id']}/accept", {"expected_task_revision": 1, "expected_cart_revision": 0}).json()["task"]
    task = post(env, f"tasks/{task['id']}/cart-items", {"expected_task_revision": task["task_revision"], "expected_cart_revision": 0, "product_id": product["id"], "quantity": 1, "idempotency_key": "real-one"}).json()["task"]
    changed = env[1].patch(f"/api/shopping/tasks/{task['id']}", json={"expected_task_revision": task["task_revision"], "budget_cents": 0}, headers=headers(env[2])).json()["task"]
    suggestion = post(env, f"tasks/{task['id']}/replan", {"expected_task_revision": changed["task_revision"]}).json()["plan"]
    assert suggestion["solver_status"] == "INFEASIBLE"
    restored = env[1].get(f"/api/shopping/tasks/{task['id']}", headers=headers(env[2])).json()["task"]
    assert restored["budget_cents"] == 0 and restored["accepted_plan_id"] == plan["id"]
    assert restored["needs_replan"] and restored["requirements"][0]["confirmed_allocated_quantity"] == 1
    assert restored["activities"][0]["summary"] and suggestion["diagnostics"][0]["detail"]


def test_round_pages_and_confirmed_updates_survive_backend_restart(env):
    from fastapi.testclient import TestClient
    from zhigou.api.app import create_app
    task, product = setup_task(env)
    runtime, round_ = start_device_round(env, task)
    runtime.process_scan_event({"label": product["recognition_label"], "event_id": "confirmed-delta"})
    path = f"/api/shopping/check-rounds/{round_['id']}/events"
    first = env[1].get(path, params={"update_cursor": 0, "limit": 1}, headers=headers(env[2])).json()
    eid = first["events"][0]["id"]
    response = post(env, f"check-events/{eid}/decision", {"decision": "confirm", "product_id": product["id"], "quantity": 1, "expected_task_revision": 1, "expected_cart_revision": 0, "idempotency_key": "confirmed-delta"})
    assert response.status_code == 200
    second = env[1].get(path, params={"update_cursor": first["next_update_cursor"]}, headers=headers(env[2])).json()
    assert second["events"][0]["status"] == "confirmed"
    post(env, f"check-rounds/{round_['id']}/close", {})
    task = response.json()["task"]
    _, next_round = start_device_round(env, task)
    page_path = f"/api/shopping/tasks/{task['id']}/check-rounds"
    first_page = env[1].get(page_path, params={"limit": 1}, headers=headers(env[2])).json()
    assert first_page["rounds"][0]["id"] == next_round["id"]
    assert env[1].get(page_path, params={"cursor": first_page["next_cursor"], "limit": 1}, headers=headers(env[2])).json()["rounds"][0]["id"] == round_["id"]
    restarted = create_app(env[0].extensions["database"].path)
    with TestClient(restarted) as client:
        replay = client.get(path, params={"update_cursor": 0}, headers=headers(env[2])).json()
        assert replay["events"][-1]["status"] == "confirmed"
        assert client.get(page_path, headers=headers(env[2])).json()["rounds"][0]["close_reason"] == "backend_restart"


def test_legacy_plan_snapshot_is_unknown_instead_of_current_inventory(env):
    task, product = setup_task(env)
    plan = post(env, f"tasks/{task['id']}/plans", {"expected_task_revision": 1}).json()["plan"]
    for key in ("created_at", "inventory_snapshot_at", "stock_snapshot", "task_input_snapshot"):
        plan.pop(key)
    with env[0].extensions["database"]._connect() as c:
        c.execute("UPDATE task_plan_versions SET payload=? WHERE id=?", (json.dumps(plan), plan["id"]))
        c.execute("UPDATE products SET stock_quantity=1 WHERE id=?", (product["id"],))
    historical = env[1].get(f"/api/shopping/tasks/{task['id']}/plans", headers=headers(env[2])).json()["plans"][0]
    assert historical["inventory_snapshot_at"] is None and historical["created_at"] is None
    assert historical["stock_snapshot"] == [] and "未记录" in historical["snapshot_notice"]


def test_reconciliation_reports_supplied_surplus_and_actual_plan_cart_differences(env):
    task, product = setup_task(env, quantity=3)
    rule = {"product_id": product["id"], "requirement_key": "fruit", "title": "水果", "unit_code": "piece", "units_supplied": 2, "verified": True, "verification_source": "两件装实查"}
    assert maintain(env, "/api/admin/shopping/supply-rules", {"rules": [rule]}).status_code == 200
    plan = post(env, f"tasks/{task['id']}/plans", {"expected_task_revision": 1}).json()["plan"]
    task = post(env, f"tasks/{task['id']}/plans/{plan['id']}/accept", {"expected_task_revision": 1, "expected_cart_revision": 0}).json()["task"]
    task = post(env, f"tasks/{task['id']}/cart-items", {"expected_task_revision": task["task_revision"], "expected_cart_revision": 0, "product_id": product["id"], "quantity": 3, "idempotency_key": "three-packs"}).json()["task"]
    rec = post(env, f"tasks/{task['id']}/reconcile", {"expected_task_revision": task["task_revision"], "expected_cart_revision": task["cart_revision"]}).json()["reconciliation"]
    assert rec["requirements"][0]["surplus_quantity"] == 1
    assert rec["extras"] == [{"product_id": product["id"], "quantity": 1}]
    assert rec["budget_difference_cents"] == product["price_cents"]
    assert rec["plan_quantity_changes"] == [{"product_id": product["id"], "before_quantity": 2, "after_quantity": 3, "quantity_delta": 1}]


def test_navigation_deadline_during_large_route_returns_unavailable():
    from zhigou.domain.task_navigation import NavigationModel
    model = NavigationModel({"floors": [{"id": "f", "width": 20, "depth": 20}]}, {"clearance_m": .2})
    start = {"floor_id": "f", "x": 1, "z": 1}
    pickups = [{"floor_id": "f", "product_id": i, "x": i+1, "z": 2} for i in range(9)]
    count = {"calls": 0}
    def available():
        count["calls"] += 1
        return count["calls"] < 40
    model.budget_available = available
    route = model.route(start, pickups)
    assert route["status"] == "unavailable" and route["pickup_points"] == []


@pytest.mark.parametrize("value", [True, ["invalid"]])
def test_plan_rejects_malformed_reason_as_contract_error(env, value):
    task, _ = setup_task(env)
    plan = post(env, f"tasks/{task['id']}/plans", {"expected_task_revision": 1}).json()["plan"]
    task = post(env, f"tasks/{task['id']}/plans/{plan['id']}/accept", {"expected_task_revision": 1, "expected_cart_revision": 0}).json()["task"]
    task = env[1].patch(f"/api/shopping/tasks/{task['id']}", json={"expected_task_revision": task["task_revision"], "requirements": [{"key": "fruit", "title": "水果", "unit_code": "piece", "required_quantity": 3}]}, headers=headers(env[2])).json()["task"]
    response = post(env, f"tasks/{task['id']}/replan", {"expected_task_revision": task["task_revision"], "reason": value})
    assert response.status_code == 400 and response.json()["error_code"] == "INVALID_REQUEST"


@pytest.mark.parametrize("path", ["/api/admin/products/1/purchase-profile", "/api/admin/products/1/recognition-bindings", "/api/admin/shopping/substitution-rules", "/api/admin/store-navigation"])
def test_global_revision_prevents_stale_writes_across_all_configuration_groups(env, path):
    assert maintain(env, "/api/admin/shopping/supply-rules", {"rules": []}).status_code == 200
    response = env[1].put(path, json={"expected_configuration_revision": 0}, headers=headers(env[2], "merchant"))
    assert response.status_code == 409 and response.json()["error_code"] == "STALE_CONFIGURATION"


def test_retained_plan_coverage_never_converts_changed_requirement_units(env):
    task, _ = setup_task(env)
    plan = post(env, f"tasks/{task['id']}/plans", {"expected_task_revision": 1}).json()["plan"]
    task = post(env, f"tasks/{task['id']}/plans/{plan['id']}/accept", {"expected_task_revision": 1, "expected_cart_revision": 0}).json()["task"]
    task = env[1].patch(f"/api/shopping/tasks/{task['id']}", json={"expected_task_revision": task["task_revision"], "requirements": [{"key": "fruit", "title": "水果", "unit_code": "kg", "required_quantity": 2}]}, headers=headers(env[2])).json()["task"]
    assert task["accepted_plan_id"] == plan["id"] and task["needs_replan"]
    assert task["requirements"][0]["planned_quantity"] == 0
    assert task["requirements"][0]["confirmed_allocated_quantity"] == 0
