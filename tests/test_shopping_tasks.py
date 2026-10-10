"""Task APIs use real ASGI, transactions and temporary SQLite databases."""
import hashlib
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
import pytest
from fastapi.testclient import TestClient
from zhigou.api.app import create_app


@pytest.fixture
def env(tmp_path):
    app = create_app(tmp_path / "tasks.db")
    db = app.extensions["database"]
    users = {}
    for role in ("user", "merchant"):
        account = db.register_user("tasks_" + role, role, "password-12345")
        if role == "merchant":
            db.set_user_role(account["user"]["id"], role)
        users[role] = db.authenticate_user("tasks_" + role, "password-12345")
    with TestClient(app) as client:
        yield app, client, users


def config_put(client, path, **kwargs):
    if path != "/api/admin/store-layout":
        revision = client.get(path, headers=kwargs.get("headers")).json()["configuration_revision"]
        kwargs["json"] = {**kwargs["json"], "expected_configuration_revision": revision}
    return client.put(path, **kwargs)


def headers(users, role="user"):
    return {"X-User-Token": users[role]["token"]}


def setup_task(env, quantity=2):
    app, client, users = env
    p = app.extensions["database"].list_products()[0]
    rules = {"rules": [{"product_id": p["id"], "requirement_key": "fruit", "title": "水果",
                        "unit_code": "piece", "units_supplied": 1, "verified": True,
                        "verification_source": "人工实查"}]}
    r = config_put(client, "/api/admin/shopping/supply-rules", json=rules, headers=headers(users, "merchant"))
    assert r.status_code == 200, r.text
    data = {"purpose": "采购水果", "requirements": [{"key": "fruit", "title": "水果",
            "required_quantity": quantity, "unit_code": "piece"}], "idempotency_key": "create-1"}
    r = client.post("/api/shopping/tasks", json=data, headers=headers(users))
    assert r.status_code == 201, r.text
    return r.json()["task"], p


def post(env, suffix, data):
    _, client, users = env
    return client.post("/api/shopping/" + suffix, json=data, headers=headers(users))


def test_manual_task_order_payment_snapshot(env):
    task, p = setup_task(env)
    tid = task["id"]
    r = post(env, f"tasks/{tid}/cart-items", {"product_id": p["id"], "quantity": 2,
        "expected_task_revision": 1, "expected_cart_revision": 0, "idempotency_key": "manual-1"})
    assert r.status_code == 200, r.text
    task = r.json()["task"]
    versions = {"expected_task_revision": task["task_revision"], "expected_cart_revision": task["cart_revision"]}
    rec = post(env, f"tasks/{tid}/reconcile", versions).json()["reconciliation"]
    assert rec["complete"]
    checkout = {**versions, "reconcile_token": rec["token"], "allow_partial": False, "checkout_token": "order-1"}
    r = post(env, f"tasks/{tid}/checkout", checkout)
    assert r.status_code == 201, r.text
    order = r.json()["order"]
    assert post(env, f"tasks/{tid}/checkout", checkout).json()["order"]["order_number"] == order["order_number"]
    app, client, users = env
    assert client.post(f"/api/orders/{order['order_number']}/pay", json={"payment_method": "wechat_demo"}, headers=headers(users)).status_code == 200
    config_put(client, "/api/admin/shopping/supply-rules", json={"rules": []}, headers=headers(users, "merchant"))
    result = client.get(f"/api/shopping/tasks/{tid}/result", headers=headers(users)).json()
    assert result["task"]["status"] == "completed"
    assert result["task"]["requirements"][0]["paid_allocated_quantity"] == 2


def start_device_round(env, task):
    app, _, users = env
    runtime = app.extensions["cart_runtime"]
    runtime._active_user_id = users["user"]["user"]["id"]
    runtime._device_bound = True
    runtime._device_owner_session = hashlib.sha256(users["user"]["token"].encode()).hexdigest()
    runtime.device["connected"] = True
    r = post(env, f"tasks/{task['id']}/check-rounds", {"expected_task_revision": task["task_revision"], "mode": "device"})
    assert r.status_code == 200, r.text
    return runtime, r.json()["round"]


def poll(env, round_id):
    _, c, users = env
    return c.get(f"/api/shopping/check-rounds/{round_id}/events", headers=headers(users)).json()


def test_device_event_queues_without_auto_add_and_confirmation_is_once(env):
    task, p = setup_task(env)
    runtime, round_ = start_device_round(env, task)
    for _ in range(2):
        runtime.process_scan_event({"label": p["recognition_label"], "event_id": "scan-1"})
    app, _, users = env
    assert app.extensions["database"].get_cart(users["user"]["user"]["id"])["item_count"] == 0
    events = poll(env, round_["id"])["events"]
    assert len(events) == 1 and events[0]["confidence"] is None
    payload = {"decision": "confirm", "product_id": p["id"], "quantity": 1, "expected_task_revision": 1,
               "expected_cart_revision": 0, "idempotency_key": "confirm-1"}
    first = post(env, f"check-events/{events[0]['id']}/decision", payload)
    assert first.status_code == 200, first.text
    second = post(env, f"check-events/{events[0]['id']}/decision", payload)
    assert second.status_code == 200 and second.json()["cart"]["item_count"] == 1
    runtime.process_scan_event({"label": p["recognition_label"], "event_id": "scan-2"})
    assert len(poll(env, round_["id"])["events"]) == 2  # No physical identity deduplication.


def test_closed_round_and_old_event_cannot_cross_into_new_round(env):
    task, p = setup_task(env)
    runtime, round_ = start_device_round(env, task)
    event = {"label": p["recognition_label"], "event_id": "old-event"}
    runtime.process_scan_event(event)
    eid = poll(env, round_["id"])["events"][0]["id"]
    post(env, f"check-rounds/{round_['id']}/close", {})
    assert post(env, f"check-events/{eid}/decision", {"decision": "ignore", "quantity": 0,
        "expected_task_revision": 1, "expected_cart_revision": 0, "idempotency_key": "ignore-old"}).status_code == 409
    _, new_round = start_device_round(env, task)
    runtime.process_scan_event(event)
    assert poll(env, new_round["id"])["events"] == []
    post(env, f"check-rounds/{round_['id']}/close", {})
    assert poll(env, new_round["id"])["round"]["status"] == "active"


def test_legacy_event_cannot_be_reconsumed_by_task_mode(env):
    task, p = setup_task(env)
    app, _, users = env
    rt = app.extensions["cart_runtime"]
    rt._active_user_id = task["user_id"]
    rt._device_bound = True
    rt._device_owner_session = hashlib.sha256(users["user"]["token"].encode()).hexdigest()
    event = {"label": p["recognition_label"], "event_id": "legacy-consumed"}
    rt.process_scan_event(event)
    _, round_ = start_device_round(env, task)
    rt.process_scan_event(event)
    assert poll(env, round_["id"])["events"] == []
    assert app.extensions["database"].get_cart(task["user_id"])["item_count"] == 1


@pytest.mark.parametrize("reason", ["release", "disconnect", "restart", "logout", "backend"])
def test_session_boundary_closes_old_round(env, reason):
    task, p = setup_task(env)
    runtime, round_ = start_device_round(env, task)
    runtime.process_scan_event({"label": p["recognition_label"], "event_id": "one"})
    app, c, users = env
    if reason == "release":
        c.post("/api/cart/device/release", headers=headers(users), json={})
    elif reason == "disconnect":
        runtime.update_device(connected=False)
    elif reason == "restart":
        heartbeat = {"uptime_ms": 100, "inference_ok": True, "camera_enabled": True, "qr_enabled": False}
        runtime.process_heartbeat(heartbeat, "COM-test")
        runtime.process_heartbeat({**heartbeat, "uptime_ms": 1}, "COM-test")
    elif reason == "logout":
        c.post("/api/auth/logout", headers=headers(users), json={})
        with app.extensions["database"]._connect() as conn:
            assert conn.execute("SELECT status FROM task_check_rounds WHERE id=?", (round_["id"],)).fetchone()[0] == "closed"
        return
    else:
        create_app(app.extensions["database"].path)
    result = poll(env, round_["id"])
    assert result["round"]["status"] == "closed"
    assert result["events"][0]["status"] == "expired"


def test_device_restart_while_backend_offline_uses_persisted_uptime_epoch(env):
    task, p = setup_task(env)
    runtime, round_ = start_device_round(env, task)
    heartbeat = {"uptime_ms": 1000, "inference_ok": True, "camera_enabled": True, "qr_enabled": False}
    runtime.process_heartbeat(heartbeat, "COM-test")
    event = {"label": p["recognition_label"], "event_id": "reused-id"}
    runtime.process_scan_event(event)
    app = create_app(env[0].extensions["database"].path)
    again = app.extensions["cart_runtime"]
    again.process_heartbeat({**heartbeat, "uptime_ms": 1}, "COM-test")
    again._active_user_id = task["user_id"]
    again._device_bound = True
    again._device_owner_session = hashlib.sha256(env[2]["user"]["token"].encode()).hexdigest()
    with TestClient(app) as c:
        r = c.post(f"/api/shopping/tasks/{task['id']}/check-rounds", json={"expected_task_revision": 1, "mode": "device"}, headers=headers(env[2])).json()["round"]
        again.process_scan_event(event)
        events = c.get(f"/api/shopping/check-rounds/{r['id']}/events", headers=headers(env[2])).json()["events"]
        assert len(events) == 1


def test_task_restore_idempotency_and_ownership(env):
    task, _ = setup_task(env)
    app, c, users = env
    assert c.get("/api/shopping/tasks/current", headers=headers(users)).json()["task"]["id"] == task["id"]
    assert c.get(f"/api/shopping/tasks/{task['id']}", headers=headers(users, "merchant")).status_code == 404
    assert post(env, "tasks", {"purpose": "其他", "requirements": task["requirements"], "idempotency_key": "create-2"}).status_code == 409
    assert c.get("/api/shopping/tasks", headers=headers(users)).json()["tasks"][0]["id"] == task["id"]


def test_legacy_cart_changes_invalidate_reconcile(env):
    task, p = setup_task(env)
    app, c, users = env
    tid = task["id"]
    c.post(f"/api/cart/items/{p['id']}/add", headers=headers(users), json={})
    task = c.get(f"/api/shopping/tasks/{tid}", headers=headers(users)).json()["task"]
    v = {"expected_task_revision": task["task_revision"], "expected_cart_revision": task["cart_revision"]}
    rec = post(env, f"tasks/{tid}/reconcile", v).json()["reconciliation"]
    c.post("/api/cart/clear", headers=headers(users), json={})
    r = post(env, f"tasks/{tid}/checkout", {**v, "reconcile_token": rec["token"], "allow_partial": True, "checkout_token": "stale"})
    assert r.status_code == 409 and r.json()["error_code"] == "STALE_CART"


def manual(env, task, product, quantity):
    r = post(env, f"tasks/{task['id']}/cart-items", {"expected_task_revision": task["task_revision"],
        "expected_cart_revision": task["cart_revision"], "product_id": product["id"], "quantity": quantity,
        "idempotency_key": f"manual-{task['task_revision']}"})
    assert r.status_code == 200, r.text
    return r.json()["task"]


def checkout_payload(env, task, partial=False, token="check-1"):
    v = {"expected_task_revision": task["task_revision"], "expected_cart_revision": task["cart_revision"]}
    r = post(env, f"tasks/{task['id']}/reconcile", v)
    assert r.status_code == 200, r.text
    return {**v, "reconcile_token": r.json()["reconciliation"]["token"], "allow_partial": partial, "checkout_token": token}


def test_partial_ack_payment_and_cancel_do_not_restore_cart(env):
    task, p = setup_task(env, 3)
    task = manual(env, task, p, 1)
    payload = checkout_payload(env, task)
    assert post(env, f"tasks/{task['id']}/checkout", payload).json()["error_code"] == "PARTIAL_ACK_REQUIRED"
    order = post(env, f"tasks/{task['id']}/checkout", {**payload, "allow_partial": True}).json()["order"]
    app, c, users = env
    c.post(f"/api/orders/{order['order_number']}/cancel", json={}, headers=headers(users))
    task = c.get(f"/api/shopping/tasks/{task['id']}", headers=headers(users)).json()["task"]
    assert task["status"] == "active" and task["requirements"][0]["ordered_allocated_quantity"] == 0
    assert app.extensions["database"].get_cart(users["user"]["user"]["id"])["items"] == []
    task = manual(env, task, p, 1)
    order = post(env, f"tasks/{task['id']}/checkout", checkout_payload(env, task, True, "check-2")).json()["order"]
    c.post(f"/api/orders/{order['order_number']}/pay", json={"payment_method": "wechat_demo"}, headers=headers(users))
    result = c.get(f"/api/shopping/tasks/{task['id']}/result", headers=headers(users)).json()["task"]
    assert result["status"] == "partial" and result["requirements"][0]["paid_allocated_quantity"] == 1


def test_checkout_link_failure_rolls_back_order_cart_and_versions(env):
    task, p = setup_task(env)
    task = manual(env, task, p, 2)
    payload = checkout_payload(env, task)
    db = env[0].extensions["database"]
    with db._connect() as c:
        c.execute("CREATE TRIGGER fail_link BEFORE INSERT ON task_order_links BEGIN SELECT RAISE(ABORT,'link failed'); END")
    with pytest.raises(sqlite3.IntegrityError, match="link failed"):
        post(env, f"tasks/{task['id']}/checkout", payload)
    assert db.get_cart(env[2]["user"]["user"]["id"])["item_count"] == 2
    with db._connect() as c:
        assert c.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 0
        assert c.execute("SELECT revision FROM cart_revision_state WHERE user_id=?", (task["user_id"],)).fetchone()[0] == task["cart_revision"]
        c.execute("DROP TRIGGER fail_link")
    assert post(env, f"tasks/{task['id']}/checkout", payload).status_code == 201


def test_decision_activity_failure_rolls_back_and_other_session_cannot_confirm(env):
    task, p = setup_task(env)
    runtime, round_ = start_device_round(env, task)
    runtime.process_scan_event({"label": p["recognition_label"], "event_id": "txn"})
    eid = poll(env, round_["id"])["events"][0]["id"]
    payload = {"decision": "confirm", "quantity": 1, "product_id": p["id"], "expected_task_revision": 1,
               "expected_cart_revision": 0, "idempotency_key": "txn-decision"}
    db, client = env[0].extensions["database"], env[1]
    other = db.authenticate_user("tasks_user", "password-12345")
    assert client.post(f"/api/shopping/check-events/{eid}/decision", json=payload, headers={"X-User-Token": other["token"]}).json()["error_code"] == "DEVICE_BUSY"
    with db._connect() as c:
        c.execute("CREATE TRIGGER fail_activity BEFORE INSERT ON task_activity BEGIN SELECT RAISE(ABORT,'activity failed'); END")
    with pytest.raises(sqlite3.IntegrityError, match="activity failed"):
        post(env, f"check-events/{eid}/decision", payload)
    assert db.get_cart(task["user_id"])["item_count"] == 0
    assert poll(env, round_["id"])["events"][0]["status"] == "pending"
    with db._connect() as c:
        assert c.execute("SELECT COUNT(*) FROM task_idempotency WHERE scope LIKE 'decision:%'").fetchone()[0] == 0
        c.execute("DROP TRIGGER fail_activity")
    assert post(env, f"check-events/{eid}/decision", payload).status_code == 200
    assert post(env, f"check-events/{eid}/decision", {**payload, "quantity": 2}).json()["error_code"] == "IDEMPOTENCY_CONFLICT"


def test_plan_acceptance_changes_no_cart_and_catalog_revision_invalidates(env):
    task, p = setup_task(env)
    result = post(env, f"tasks/{task['id']}/plans", {"expected_task_revision": 1}).json()["plan"]
    assert result["solver_status"] == "OPTIMAL"
    assert result["allocations"][0]["sales_quantity"] == 2
    assert result["explanations"][0]["evidence_refs"] == ["人工实查"]
    r = post(env, f"tasks/{task['id']}/plans/{result['id']}/accept", {"expected_task_revision": 1, "expected_cart_revision": 0})
    assert r.status_code == 200, r.text
    task = r.json()["task"]
    assert task["requirements"][0]["planned_quantity"] == 2 and task["requirements"][0]["confirmed_allocated_quantity"] == 0
    plan2 = post(env, f"tasks/{task['id']}/plans", {"expected_task_revision": task["task_revision"]}).json()["plan"]
    env[0].extensions["database"].update_product(p["id"], price_cents=p["price_cents"]+1)
    r = post(env, f"tasks/{task['id']}/plans/{plan2['id']}/accept", {"expected_task_revision": task["task_revision"], "expected_cart_revision": 0})
    assert r.json()["error_code"] == "STALE_PLAN"


def test_preview_lifecycle_validation_and_real_navigation_degradation(env):
    task, p = setup_task(env)
    preview = post(env, "tasks/preview", {"purpose": "买4个水果"}).json()
    assert preview["needs_confirmation"] and preview["draft"]["requirements"][0]["required_quantity"] == 4
    assert post(env, "tasks/preview", {"purpose": "未知目的"}).json()["draft"]["requirements"] == []
    app, c, users = env
    layout = c.get("/api/store-map").json()
    route = post(env, f"tasks/{task['id']}/route", {"expected_layout_revision": layout["revision"], "start": {"floor_id": "floor-1", "x": 1, "z": 1}, "product_ids": [p["id"]]}).json()["route"]
    assert route["status"] == "unavailable" and route["points"] == []
    assert c.patch(f"/api/shopping/tasks/{task['id']}", json={"expected_task_revision": 1, "budget_cents": True}, headers=headers(users)).status_code == 400
    r = post(env, f"tasks/{task['id']}/cancel", {"expected_task_revision": 1})
    assert r.json()["task"]["status"] == "cancelled"
    assert post(env, f"tasks/{task['id']}/archive", {"expected_task_revision": 2}).json()["task"]["status"] == "archived"
    assert c.get("/api/shopping/tasks/current", headers=headers(users)).json()["task"] is None


@pytest.mark.parametrize("operation", ["vision", "qr", "snapshot", "remove", "decrement", "remove_qr", "clear", "price", "active", "voice"])
def test_every_legacy_cart_write_changes_revision(env, operation):
    task, p = setup_task(env)
    app, client, users = env
    db = app.extensions["database"]
    uid = task["user_id"]
    qp = next(p for p in db.list_products() if p["recognition_mode"] == "qr")
    db.add_vision_item(p["recognition_label"], 3, user_id=uid)
    db.add_qr_item(qp["sku"], 2, user_id=uid)
    with db._connect() as c:
        before = app.extensions["shopping_tasks"].cart_revision(c, uid)
    if operation == "vision": db.add_vision_item(p["recognition_label"], user_id=uid)
    elif operation == "qr": db.add_qr_item(qp["sku"], user_id=uid)
    elif operation == "snapshot": db.sync_cart_snapshot({p["recognition_label"]: 1}, user_id=uid)
    elif operation == "remove": db.remove_cart_item(p["id"], user_id=uid)
    elif operation == "decrement": db.decrement_cart_item(p["id"], user_id=uid)
    elif operation == "remove_qr": db.remove_qr_item(qp["id"], user_id=uid)
    elif operation == "clear": db.clear_cart(user_id=uid)
    elif operation == "price": db.update_product(p["id"], price_cents=p["price_cents"]+10)
    elif operation == "active": db.set_product_active(p["id"], False)
    else:
        r = client.post("/api/voice/command", json={"text": "清空购物车"}, headers=headers(users)).json()
        token = r["confirmation_token"]
        response = client.post("/api/voice/command", json={"text": "确认", "confirmation_token": token, "confirmed": True}, headers=headers(users))
        assert response.status_code == 200, response.text
    with db._connect() as c:
        assert app.extensions["shopping_tasks"].cart_revision(c, uid) > before


def test_login_switch_closes_only_presented_session_round(env):
    task, p = setup_task(env)
    runtime, round_ = start_device_round(env, task)
    runtime.process_scan_event({"label": p["recognition_label"], "event_id": "switch"})
    app, client, users = env
    client.post("/api/auth/login", headers=headers(users), json={"identifier": "tasks_merchant", "password": "password-12345"})
    assert not runtime._device_bound
    assert poll(env, round_["id"])["round"]["status"] == "closed"


def test_invalid_session_round_is_closed_and_new_session_can_start_manual_round(env):
    task, _ = setup_task(env)
    app, c, users = env
    r = post(env, f"tasks/{task['id']}/check-rounds", {"expected_task_revision": 1, "mode": "manual"})
    assert r.status_code == 200
    app.extensions["database"].revoke_session(users["user"]["token"])
    new = app.extensions["database"].authenticate_user("tasks_user", "password-12345")
    r = c.post(f"/api/shopping/tasks/{task['id']}/check-rounds", json={"expected_task_revision": 1, "mode": "manual"}, headers={"X-User-Token": new["token"]})
    assert r.status_code == 200, r.text


def test_openapi_ids_are_unique_and_task_patch_requires_auth(env):
    app, c, _ = env
    schema = c.get("/openapi.json").json()
    operations = [op for methods in schema["paths"].values() for method, op in methods.items() if method in {"get", "post", "put", "patch", "delete"}]
    assert len({op["operationId"] for op in operations}) == len(operations)
    assert schema["paths"]["/api/shopping/tasks/{tid}"]["patch"]["security"] == [{"UserToken": []}]
def test_migration_is_additive_and_restart_preserves_task_and_cart(env):
    task, p = setup_task(env)
    task = manual(env, task, p, 2)
    app = create_app(env[0].extensions["database"].path)
    with TestClient(app) as c:
        result = c.get("/api/shopping/tasks/current", headers=headers(env[2])).json()["task"]
        assert result["id"] == task["id"] and result["cart_revision"] == task["cart_revision"]
        assert result["requirements"][0]["confirmed_allocated_quantity"] == 2


def test_merchant_multiple_sku_relations_profile_rules_and_auth(env):
    task, p = setup_task(env)
    app, c, users = env
    new = c.post("/api/admin/products", headers=headers(users, "merchant"), json={"sku": "NEW-TASK-SKU", "recognition_label": "task-apple-sku",
        "recognition_mode": "vision", "name": "另一规格苹果", "price_cents": 200, "stock_quantity": 10, "stock_warning": 1})
    assert new.status_code == 201, new.text
    pid = new.json()["product"]["id"]
    binding = {"bindings": [{"class_label": p["recognition_label"], "active": True}]}
    assert c.put(f"/api/admin/products/{pid}/recognition-bindings", headers=headers(users), json=binding).status_code == 403
    assert config_put(c, f"/api/admin/products/{pid}/recognition-bindings", headers=headers(users, "merchant"), json=binding).status_code == 200
    assert config_put(c, f"/api/admin/products/{pid}/recognition-bindings", headers=headers(users, "merchant"), json={"bindings": [{"class_label": "unknown-brand"}]}).status_code == 400
    profile = {"profile": {"package_quantity": 2, "unit_code": "piece", "verified": True, "verification_source": "包装核对"}}
    assert config_put(c, f"/api/admin/products/{pid}/purchase-profile", headers=headers(users, "merchant"), json=profile).status_code == 200
    assert c.get(f"/api/admin/products/{pid}/purchase-profile", headers=headers(users, "merchant")).json()["profile"]["brand"] is None
    substitutions = {"rules": [{"source_product_id": p["id"], "target_product_id": pid, "requirement_key": "fruit", "unit_code": "piece", "units_supplied": 2, "verified": True, "verification_source": "核实"}]}
    assert config_put(c, "/api/admin/shopping/substitution-rules", headers=headers(users, "merchant"), json=substitutions).status_code == 200
    runtime, round_ = start_device_round(env, task)
    runtime.process_scan_event({"label": p["recognition_label"], "event_id": "multi"})
    candidates = poll(env, round_["id"])["events"][0]["candidates"]
    assert {x["product_id"] for x in candidates} == {p["id"], pid}
    e = poll(env, round_["id"])["events"][0]
    r = post(env, f"check-events/{e['id']}/decision", {"decision": "confirm", "product_id": pid, "quantity": 1,
        "expected_task_revision": 1, "expected_cart_revision": 0, "idempotency_key": "new-sku"})
    assert r.json()["cart"]["items"][0]["product_id"] == pid


def test_verified_substitution_supplies_only_explicitly_authorized_target(env):
    task, source = setup_task(env)
    app, c, users = env
    target = app.extensions["database"].list_products()[1]
    rule = {"rules": [{"source_product_id": source["id"], "target_product_id": target["id"], "requirement_key": "fruit",
        "unit_code": "piece", "units_supplied": 2, "verified": True, "verification_source": "替代量核实"}]}
    config_put(c, "/api/admin/shopping/substitution-rules", headers=headers(users, "merchant"), json=rule)
    data = {"expected_task_revision": 1, "requirements": [{"key": "fruit", "title": "水果", "required_quantity": 2,
            "unit_code": "piece", "accepted_product_ids": [target["id"]]}]}
    task = c.patch(f"/api/shopping/tasks/{task['id']}", json=data, headers=headers(users)).json()["task"]
    plan = post(env, f"tasks/{task['id']}/plans", {"expected_task_revision": task["task_revision"]}).json()["plan"]
    assert plan["solver_status"] == "OPTIMAL"
    assert plan["items"][0]["product_id"] == target["id"] and plan["items"][0]["quantity"] == 1
    task = manual(env, task, target, 1)
    assert task["requirements"][0]["confirmed_allocated_quantity"] == 2


def test_removed_category_bindings_are_not_reseeded_on_restart(env):
    task, p = setup_task(env)
    app, c, users = env
    config_put(c, f"/api/admin/products/{p['id']}/recognition-bindings", json={"bindings": []}, headers=headers(users, "merchant"))
    again = create_app(app.extensions["database"].path)
    with TestClient(again) as client:
        assert client.get(f"/api/admin/products/{p['id']}/recognition-bindings", headers=headers(users, "merchant")).json()["bindings"] == []


@pytest.mark.parametrize("outcome", ["paid", "cancelled"])
def test_concurrent_paid_reads_transition_revision_only_once(env, monkeypatch, outcome):
    task, p = setup_task(env)
    task = manual(env, task, p, 2)
    order = post(env, f"tasks/{task['id']}/checkout", checkout_payload(env, task)).json()["order"]
    app, _, _ = env
    db, service = app.extensions["database"], app.extensions["shopping_tasks"]
    if outcome == "paid":
        db.pay_order(order["order_number"], "wechat_demo", user_id=task["user_id"])
    else:
        db.cancel_order(order["order_number"], user_id=task["user_id"])
    original, barrier, local = db._get_order, threading.Barrier(2), threading.local()
    def synchronized(c, oid, *args):
        result = original(c, oid, *args)
        if not getattr(local, "waited", False):
            local.waited = True
            barrier.wait(timeout=10)
        return result
    monkeypatch.setattr(db, "_get_order", synchronized)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: service.detail(task["user_id"], task["id"]), [0, 1]))
    assert {r["task"]["task_revision"] for r in results} == {task["task_revision"]+2}
    with db._connect() as c:
        kind = "order_completed" if outcome == "paid" else "order_active"
        assert c.execute("SELECT COUNT(*) FROM task_activity WHERE kind=?", (kind,)).fetchone()[0] == 1


def test_navigation_configuration_is_usable_and_invalidated_by_real_layout_change(env):
    task, p = setup_task(env)
    app, c, users = env
    app.extensions["database"].update_product(p["id"], shelf_id="fruit-a01", level="1")
    layout = c.get("/api/store-map").json()
    nav = {"layout_revision": layout["revision"], "verified": True, "verification_source": "演示人工核查",
        "clearance_m": .2, "grid_size_m": .25, "pickup_points": [{"product_id": p["id"], "shelf_id": "fruit-a01", "floor_id": "floor-1", "x": 3, "z": 2.4}],
        "fixture_rules": [], "connections": []}
    r = config_put(c, "/api/admin/store-navigation", json={"navigation": nav}, headers=headers(users, "merchant"))
    assert r.status_code == 200, r.text
    req = {"expected_layout_revision": layout["revision"], "start": {"floor_id": "floor-1", "x": 10, "z": 15.6}, "product_ids": [p["id"]]}
    route = post(env, f"tasks/{task['id']}/route", req).json()["route"]
    assert route["status"] == "available" and route["distance_m"] > 0
    assert route["pickup_points"][0]["shelf_id"] == "fruit-a01" and route["start_source"] == "user"
    bad = {**nav, "pickup_points": [{**nav["pickup_points"][0], "x": 3, "z": 3.5}]}
    assert config_put(c, "/api/admin/store-navigation", json={"navigation": bad}, headers=headers(users, "merchant")).status_code == 400
    # Changing geometry creates a real new layout revision, invalidating the old config.
    scene = layout["layout"]
    scene["walls"] = [{"id": "sealed", "name": "封闭墙", "floor_id": "floor-1", "x": 0, "z": 5, "width": 20, "depth": 1, "height": 2, "rotation": 0, "color": "#333333"}]
    r = config_put(c, "/api/admin/store-layout", json={"layout": scene, "revision": layout["revision"]}, headers=headers(users, "merchant"))
    assert r.status_code == 200, r.text
    revision = r.json()["revision"]
    assert post(env, f"tasks/{task['id']}/route", req).json()["error_code"] == "STALE_LAYOUT"
    req["expected_layout_revision"] = revision
    assert post(env, f"tasks/{task['id']}/route", req).json()["route"]["status"] == "unavailable"
    nav["layout_revision"] = revision
    assert config_put(c, "/api/admin/store-navigation", json={"navigation": nav}, headers=headers(users, "merchant")).status_code == 200
    route = post(env, f"tasks/{task['id']}/route", req).json()["route"]
    assert route["status"] == "unavailable" and route["unreachable"]


def test_stale_rules_block_checkout_and_legacy_checkout_cannot_bypass(env):
    task, p = setup_task(env)
    task = manual(env, task, p, 2)
    payload = checkout_payload(env, task)
    _, c, users = env
    assert c.post("/api/checkout", json={}, headers=headers(users)).json()["error_code"] == "RECONCILE_REQUIRED"
    config_put(c, "/api/admin/shopping/supply-rules", json={"rules": []}, headers=headers(users, "merchant"))
    assert post(env, f"tasks/{task['id']}/checkout", payload).json()["error_code"] == "RECONCILE_REQUIRED"


def test_parser_with_ambiguous_units_returns_editable_draft_instead_of_invalid_task(env):
    task, p = setup_task(env)
    _, c, users = env
    config_put(c, "/api/admin/shopping/supply-rules", json={"rules": [
        {"product_id": p["id"], "requirement_key": "fruit", "title": "水果", "unit_code": code, "units_supplied": 1, "verified": True, "verification_source": "核实"}
        for code in ("piece", "pack")]}, headers=headers(users, "merchant"))
    result = post(env, "tasks/preview", {"purpose": "买3个水果"})
    assert result.status_code == 200 and result.json()["needs_confirmation"]
    assert result.json()["draft"]["requirements"] == []
    assert any("单位" in warning for warning in result.json()["warnings"])


def test_missing_map_does_not_prevent_core_task_cart_and_order_flow(tmp_path, monkeypatch):
    from zhigou.domain import store_map
    def missing_map():
        raise FileNotFoundError("layout is unavailable")
    monkeypatch.setattr(store_map, "load_layout", missing_map)
    app = create_app(tmp_path / "missing-map.db")
    db = app.extensions["database"]
    u = db.register_user("map_missing_user", "用户", "password-12345")
    h = {"X-User-Token": u["token"]}
    with TestClient(app) as c:
        task = c.post("/api/shopping/tasks", headers=h, json={"purpose": "采购", "requirements": [{"key": "fruit", "required_quantity": 1, "unit_code": "piece"}], "idempotency_key": "missing-map"}).json()["task"]
        route = c.post(f"/api/shopping/tasks/{task['id']}/route", headers=h, json={"expected_layout_revision": 0, "start": {"floor_id": "floor-1", "x": 1, "z": 1}}).json()["route"]
        assert route["status"] == "unavailable" and route["layout_revision"] is None
        p = db.list_products()[0]
        task = c.post(f"/api/shopping/tasks/{task['id']}/cart-items", headers=h, json={"expected_task_revision": 1, "expected_cart_revision": 0, "product_id": p["id"], "quantity": 1, "idempotency_key": "map-qty"}).json()["task"]
        v = {"expected_task_revision": task["task_revision"], "expected_cart_revision": task["cart_revision"]}
        rec = c.post(f"/api/shopping/tasks/{task['id']}/reconcile", headers=h, json=v).json()["reconciliation"]
        r = c.post(f"/api/shopping/tasks/{task['id']}/checkout", headers=h, json={**v, "reconcile_token": rec["token"], "allow_partial": True, "checkout_token": "map-order"})
        assert r.status_code == 201, r.text


def test_checkout_token_types_and_legacy_format_are_respected(env):
    task, p = setup_task(env)
    task = manual(env, task, p, 2)
    payload = checkout_payload(env, task, token="task.order-1")
    r = post(env, f"tasks/{task['id']}/checkout", {**payload, "checkout_token": "valid-token", "reconcile_token": {"invalid": True}})
    assert r.status_code == 400 and r.json()["error_code"] == "INVALID_REQUEST"
    assert post(env, f"tasks/{task['id']}/checkout", payload).status_code == 201
