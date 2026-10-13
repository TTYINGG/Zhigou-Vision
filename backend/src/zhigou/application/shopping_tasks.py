"""Persistent shopping task orchestration over the existing shared cart and order database."""
import hashlib
import json
import re
from datetime import datetime, timezone
from uuid import uuid4

from zhigou.domain.task_inputs import TaskError, canonical, integer, text, boolean, requirements, task_input, DEVICE_LABELS
from zhigou.domain.task_planner import solve, allocate
from zhigou.infrastructure.task_schema import initialize_task_schema
from zhigou.application.task_completion import customer_product, candidate, historical_candidate, historical_plan, comparable_plan_coverage, ACTIVITIES, stable_plan


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class ShoppingTaskService:
    def __init__(self, database, runtime):
        self.db, self.runtime = database, runtime
        initialize_task_schema(database)
        self.close_rounds("backend_restart")
        # Seed only legacy valid visual relations; still require human confirmation.
        with self.db._connect() as c:
            if not c.execute("SELECT 1 FROM task_feature_flags WHERE key='legacy_bindings_seeded'").fetchone():
                for row in c.execute("SELECT id,recognition_label FROM products WHERE recognition_mode='vision'").fetchall():
                    if row["recognition_label"] in DEVICE_LABELS:
                        c.execute("INSERT OR IGNORE INTO product_recognition_bindings VALUES(?,?,1)", (row["recognition_label"], row["id"]))
                c.execute("INSERT INTO task_feature_flags VALUES('legacy_bindings_seeded','true')")

    @staticmethod
    def cart_revision(c, uid):
        row = c.execute("SELECT revision FROM cart_revision_state WHERE user_id=?", (uid,)).fetchone()
        return row[0] if row else 0

    def catalog(self, c):
        products = [dict(row) for row in c.execute("SELECT p.id,p.name,p.price_cents,p.stock_quantity,p.active,p.recognition_mode,p.zone,p.shelf,p.level,a.shelf_id FROM products p LEFT JOIN product_shelf_assignments a ON a.product_id=p.id ORDER BY p.id")]
        rules = [{**json.loads(row["payload"]), "id": row["id"]} for row in c.execute("SELECT id,payload FROM requirement_supply_rules ORDER BY id")]
        substitutes = [{**json.loads(row["payload"]), "id": row["id"]} for row in c.execute("SELECT id,payload FROM product_substitution_rules ORDER BY id")]
        profiles = [dict(row) for row in c.execute("SELECT * FROM product_purchase_profiles ORDER BY product_id")]
        fingerprint = hashlib.sha256(canonical([products, rules, substitutes, profiles]).encode()).hexdigest()
        return products, rules, substitutes, fingerprint

    def customer_catalog(self, uid):
        from zhigou.application.task_configuration import TaskConfigurationService
        from zhigou.domain.store_map import get_saved_layout
        with self.db._connect() as c:
            products, rules, _, fingerprint = self.catalog(c)
            active = {p["id"] for p in products if p["active"]}
            groups = {}
            for rule in rules:
                if not rule["verified"] or rule["product_id"] not in active:
                    continue
                key = rule["requirement_key"], rule["unit_code"]
                group = groups.setdefault(key, {"key": key[0], "title": rule.get("title", key[0]), "unit_code": key[1], "supplies": []})
                group["supplies"].append({"product_id": rule["product_id"], "rule_id": rule["id"], "units_supplied": rule["units_supplied"], "verification_source": rule["verification_source"]})
            result = {"catalog_fingerprint": fingerprint, "inventory_snapshot_at": now(), "requirements": list(groups.values()),
                "products": [customer_product(c, p) for p in products if p["active"]]}
        nav = TaskConfigurationService(self.db).navigation()
        try:
            _, revision = get_saved_layout(self.db)
        except (OSError, ValueError):
            revision = None
        config = nav["navigation"]
        result.update(layout_revision=revision, navigation_revision=nav["navigation_revision"],
            navigation_available=bool(config and config["verified"] and revision is not None and config["layout_revision"] == revision))
        return result

    def round_history(self, uid, tid, cursor, limit):
        with self.db._connect() as c:
            self._row(c, tid, uid)
            rows = c.execute("SELECT * FROM task_check_rounds WHERE task_id=? AND (?=0 OR id<?) ORDER BY id DESC LIMIT ?", (tid, cursor, cursor, limit+1)).fetchall()
            return {"rounds": [self._round_dict(r) for r in rows[:limit]], "next_cursor": rows[limit-1]["id"] if len(rows) > limit else None}

    @staticmethod
    def effective_rules(req, rules, substitutes):
        """A sourced substitute relation is supply only after explicit target authorization."""
        result = list(rules)
        supplied = {(r["product_id"], r["requirement_key"], r["unit_code"]) for r in rules if r["verified"]}
        for s in substitutes:
            pair = s["target_product_id"], s["requirement_key"], s["unit_code"]
            if s["verified"] and pair not in supplied and any(r["key"] == s["requirement_key"] and r["unit_code"] == s["unit_code"] and s["target_product_id"] in r["accepted_product_ids"] for r in req):
                result.append({"id": -s["id"], "product_id": s["target_product_id"], "requirement_key": s["requirement_key"],
                    "unit_code": s["unit_code"], "units_supplied": s["units_supplied"], "verified": True,
                    "verification_source": s["verification_source"], "rule_type": "substitution", "source_product_id": s["source_product_id"]})
                supplied.add(pair)
        return result

    def _row(self, c, tid, uid):
        self._sweep(c, uid)
        row = c.execute("SELECT * FROM shopping_tasks WHERE id=? AND user_id=?", (tid, uid)).fetchone()
        if row is None:
            raise TaskError("任务不存在", "TASK_NOT_FOUND", 404)
        self._sync_order(c, row)
        return dict(c.execute("SELECT * FROM shopping_tasks WHERE id=?", (tid,)).fetchone())

    def _sweep(self, c, uid):
        """Expire abandoned rounds without tying ownership to the current reading client's token."""
        for r in c.execute("SELECT r.* FROM task_check_rounds r JOIN shopping_tasks t ON t.id=r.task_id WHERE t.user_id=? AND r.status='active'", (uid,)).fetchall():
            invalid = not self.db.is_valid_session_digest(uid, r["owner_session"])
            if r["mode"] == "device":
                invalid = invalid or not self.runtime._device_bound or self.runtime._active_user_id != uid or self.runtime._device_owner_session != r["owner_session"] or not self.runtime.device["connected"]
            if invalid:
                self._close_for_task(c, r["task_id"], "session_or_binding_invalid")

    def _sync_order(self, c, row):
        if row["status"] != "awaiting_payment":
            return
        link = c.execute("SELECT * FROM task_order_links WHERE task_id=? ORDER BY id DESC LIMIT 1", (row["id"],)).fetchone()
        if link is None:
            return
        order = self.db._get_order(c, link["order_id"])
        status = None
        if order["order_status"] == "cancelled":
            status = "active"
        elif order["payment_status"] == "paid":
            status = "completed" if json.loads(link["snapshot_json"])["reconciliation"]["complete"] else "partial"
        if status:
            changed = c.execute("UPDATE shopping_tasks SET status=? WHERE id=? AND status='awaiting_payment'", (status, row["id"])).rowcount
            if changed:
                self._bump(c, row["id"], "order_"+status, {"order_id": link["order_id"], "cart_restored": False})

    def _bump(self, c, tid, kind, payload):
        c.execute("UPDATE shopping_tasks SET revision=revision+1,updated_at=? WHERE id=?", (now(), tid))
        rev = c.execute("SELECT revision FROM shopping_tasks WHERE id=?", (tid,)).fetchone()[0]
        c.execute("INSERT INTO task_activity(task_id,kind,payload,revision_after,created_at) VALUES(?,?,?,?,?)", (tid, kind, canonical(payload), rev, now()))

    def _versions(self, c, row, data, cart=False):
        if integer(data.get("expected_task_revision"), "expected_task_revision", 1, 2**53-1) != row["revision"]:
            raise TaskError("任务已变化，请刷新", "STALE_TASK", 409)
        if cart and integer(data.get("expected_cart_revision"), "expected_cart_revision", 0, 2**53-1) != self.cart_revision(c, row["user_id"]):
            raise TaskError("购物车已变化，请重新核对", "STALE_CART", 409)
        if row["status"] != "active":
            raise TaskError("任务当前不可修改", "INVALID_STATE", 409)

    def _replayed(self, c, uid, scope, key, data):
        text(key, "idempotency_key", 128)
        row = c.execute("SELECT * FROM task_idempotency WHERE user_id=? AND scope=? AND key=?", (uid, scope, key)).fetchone()
        if row:
            if row["request_json"] != canonical(data):
                raise TaskError("幂等键已用于不同请求", "IDEMPOTENCY_CONFLICT", 409)
            return json.loads(row["result_json"])
        return None

    @staticmethod
    def _save_replay(c, uid, scope, key, data, result):
        c.execute("INSERT INTO task_idempotency VALUES(?,?,?,?,?)", (uid, scope, key, canonical(data), canonical(result)))

    def preview(self, data):
        purpose = text(data.get("purpose"), "purpose", 500)
        warnings, draft = ["草稿仅为建议，请确认具体需求、单位与数量"], []
        if "requirements" in data:
            draft = requirements(data["requirements"])
        else:
            with self.db._connect() as c:
                _, rules, _, _ = self.catalog(c)
            units_by_key = {}
            for rule in rules:
                if rule["verified"]:
                    units_by_key.setdefault(rule["requirement_key"], set()).add(rule["unit_code"])
            seen = set()
            for rule in rules:
                title = rule.get("title", rule["requirement_key"])
                key = rule["requirement_key"], rule["unit_code"]
                if title in purpose and rule["verified"] and key not in seen:
                    seen.add(key)
                    if len(units_by_key[key[0]]) > 1:
                        warning = f"{title} 有多个核实单位，请手动选择需求单位与数量"
                        if warning not in warnings:
                            warnings.append(warning)
                        continue
                    number = re.search(r"(\d+)\s*(?:个|份|件|瓶|包)?\s*"+re.escape(title), purpose)
                    quantity = int(number[1]) if number else data.get("people", 1)
                    if quantity is None:
                        quantity = 1
                    draft.append({"key": key[0], "title": title, "required_quantity": integer(quantity, "建议数量", 1), "unit_code": key[1]})
            if draft:
                draft = requirements(draft)
        return {"draft": {"purpose": purpose, "budget_cents": None, "requirements": draft, "excluded_product_ids": []},
                "needs_confirmation": True, "warnings": warnings, "source": "local_rules"}

    def create(self, uid, data):
        values = task_input(data)
        key = data.get("idempotency_key")
        with self.runtime.lock, self.db._connect() as c:
            c.execute("BEGIN IMMEDIATE")
            existing = self._replayed(c, uid, "create", key, values)
            if existing:
                return {"task": self.get_task(c, existing["id"], uid)}, 200
            tid = self.create_in_transaction(c, uid, values)
            self._save_replay(c, uid, "create", key, values, {"id": tid})
            return {"task": self.get_task(c, tid, uid)}, 201

    def create_in_transaction(self, c, uid, values):
        self._sync_user(c, uid)
        if c.execute("SELECT 1 FROM shopping_tasks WHERE user_id=? AND status IN ('active','awaiting_payment')", (uid,)).fetchone():
            raise TaskError("已有活动或待支付任务", "ACTIVE_TASK_EXISTS", 409)
        timestamp = now()
        return c.execute("INSERT INTO shopping_tasks(user_id,purpose,budget_cents,requirements_json,excluded_json,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
            (uid, values["purpose"], values["budget_cents"], canonical(values["requirements"]), canonical(values["excluded_product_ids"]), timestamp, timestamp)).lastrowid

    def _sync_user(self, c, uid):
        for row in c.execute("SELECT * FROM shopping_tasks WHERE user_id=? AND status='awaiting_payment'", (uid,)).fetchall():
            self._sync_order(c, row)

    def current(self, uid):
        with self.db._connect() as c:
            self._sync_user(c, uid)
            row = c.execute("SELECT id FROM shopping_tasks WHERE user_id=? AND status IN ('active','awaiting_payment')", (uid,)).fetchone()
            return {"task": self.get_task(c, row[0], uid) if row else None}

    def detail(self, uid, tid, result=False):
        with self.db._connect() as c:
            task = self.get_task(c, tid, uid)
            response = {"task": task}
            if result:
                link = c.execute("SELECT * FROM task_order_links WHERE task_id=? ORDER BY id DESC LIMIT 1", (tid,)).fetchone()
                response.update(order=task["order"], allocation_snapshot=json.loads(link["snapshot_json"]) if link else None)
            return response

    def page(self, uid, cursor, limit, tid=None):
        with self.db._connect() as c:
            self._sync_user(c, uid)
            if tid is not None:
                self._row(c, tid, uid)
                rows = c.execute("SELECT id,payload FROM task_plan_versions WHERE task_id=? AND (?=0 OR id<?) ORDER BY id DESC LIMIT ?", (tid, cursor, cursor, limit+1)).fetchall()
                values = [historical_plan(json.loads(r["payload"])) for r in rows[:limit]]
            else:
                rows = c.execute("SELECT id FROM shopping_tasks WHERE user_id=? AND (?=0 OR id<?) ORDER BY id DESC LIMIT ?", (uid, cursor, cursor, limit+1)).fetchall()
                values = [self.get_task(c, r["id"], uid) for r in rows[:limit]]
            return {"plans" if tid is not None else "tasks": values, "next_cursor": rows[limit-1]["id"] if len(rows) > limit else None}

    def get_task(self, c, tid, uid):
        row = self._row(c, tid, uid)
        knowledge = c.execute("SELECT payload FROM task_knowledge_snapshots WHERE task_id=?", (tid,)).fetchone()
        req = json.loads(row["requirements_json"])
        products, rules, substitutes, fingerprint = self.catalog(c)
        rules = self.effective_rules(req, rules, substitutes)
        task_input_snapshot = canonical([req, row["budget_cents"], json.loads(row["excluded_json"])])
        cart = self.db._get_cart(c, uid)
        confirmed = allocate(req, products, rules, {i["product_id"]: i["quantity"] for i in cart["items"]})
        picked = json.loads(row["picked_json"])
        picked_alloc = allocate(req, products, rules, {int(pid): qty for pid, qty in picked.items()})
        plan = None
        if row["accepted_plan_id"]:
            plan = historical_plan(json.loads(c.execute("SELECT payload FROM task_plan_versions WHERE id=?", (row["accepted_plan_id"],)).fetchone()[0]))
        link = c.execute("SELECT * FROM task_order_links WHERE task_id=? ORDER BY id DESC LIMIT 1", (tid,)).fetchone()
        order, ordered = None, {}
        if link:
            order = self.db._get_order(c, link["order_id"])
            if order["order_status"] != "cancelled":
                snapshot = json.loads(link["snapshot_json"])
                snapshot_units = {r["key"]: r["unit_code"] for r in snapshot["requirements"]}
                ordered = {(r["key"], snapshot_units.get(r["key"])): r["covered_quantity"] for r in snapshot["reconciliation"]["requirements"]}
        confirmed_qty = {r["key"]: r["covered_quantity"] for r in confirmed["requirements"]}
        picked_qty = {r["key"]: r["covered_quantity"] for r in picked_alloc["requirements"]}
        planned_qty, plan_units_stale = comparable_plan_coverage(plan, req)
        for r in req:
            r.update(planned_quantity=min(r["required_quantity"], planned_qty.get(r["key"], 0)),
                user_picked_quantity=picked_qty.get(r["key"], 0), confirmed_allocated_quantity=confirmed_qty.get(r["key"], 0),
                ordered_allocated_quantity=ordered.get((r["key"], r["unit_code"]), 0), paid_allocated_quantity=ordered.get((r["key"], r["unit_code"]), 0) if order and order["payment_status"] == "paid" else 0)
        active_round = c.execute("SELECT * FROM task_check_rounds WHERE task_id=? AND status='active'", (tid,)).fetchone()
        activities = [{"id": a["id"], "kind": a["kind"], "payload": json.loads(a["payload"]), "revision_after": a["revision_after"], "created_at": a["created_at"], "summary": ACTIVITIES.get(a["kind"], "任务操作记录")}
                      for a in c.execute("SELECT * FROM task_activity WHERE task_id=? ORDER BY id DESC LIMIT 100", (tid,))]
        legacy_input_stale = bool(plan and "task_input_snapshot" not in plan and c.execute("SELECT 1 FROM task_activity WHERE task_id=? AND kind='patch' AND revision_after>? LIMIT 1", (tid, plan["task_revision"])).fetchone())
        stale = bool(plan and (plan["catalog_fingerprint"] != fingerprint or plan["cart_revision"] != self.cart_revision(c, uid) or plan.get("task_input_snapshot", task_input_snapshot) != task_input_snapshot or legacy_input_stale or plan_units_stale or not self.navigation_fresh(c, plan)))
        return {"id": tid, "user_id": uid, "purpose": row["purpose"], "status": row["status"], "budget_cents": row["budget_cents"], "knowledge_context": json.loads(knowledge[0]) if knowledge else None,
            "task_revision": row["revision"], "cart_revision": self.cart_revision(c, uid), "requirements": req, "excluded_product_ids": json.loads(row["excluded_json"]),
            "picked": picked, "accepted_plan_id": row["accepted_plan_id"], "plan": plan, "order": order,
            "catalog_fingerprint": fingerprint, "plan_stale": stale,
            "needs_replan": stale, "replan_basis_plan_id": row["accepted_plan_id"],
            "active_round": self._round_dict(active_round) if active_round else None, "activities": activities, "created_at": row["created_at"], "updated_at": row["updated_at"]}

    @staticmethod
    def navigation_fresh(c, plan):
        if plan.get("objective") != "less_walking" or plan.get("walking_route") is None:
            return True
        nav = c.execute("SELECT revision FROM store_navigation_state WHERE id=1").fetchone()
        layout = c.execute("SELECT revision FROM store_layout_state WHERE id=1").fetchone()
        return bool(nav and nav[0] == plan.get("navigation_revision") and (layout[0] if layout else 0) == plan.get("layout_revision"))

    def change(self, uid, tid, data, action="patch"):
        with self.runtime.lock, self.db._connect() as c:
            c.execute("BEGIN IMMEDIATE")
            row = self._row(c, tid, uid)
            if action == "archive":
                if row["revision"] != data.get("expected_task_revision"):
                    raise TaskError("任务已变化", "STALE_TASK", 409)
                if row["status"] not in {"completed", "partial", "cancelled"}:
                    raise TaskError("仅已结束任务可归档", "INVALID_STATE", 409)
                c.execute("UPDATE shopping_tasks SET status='archived' WHERE id=?", (tid,))
            else:
                self._versions(c, row, data)
                if action == "cancel":
                    c.execute("UPDATE shopping_tasks SET status='cancelled' WHERE id=?", (tid,))
                    self._close_for_task(c, tid, "task_cancelled")
                else:
                    base = {"purpose": row["purpose"], "budget_cents": row["budget_cents"], "requirements": json.loads(row["requirements_json"]), "excluded_product_ids": json.loads(row["excluded_json"])}
                    values = task_input({**base, **{k: v for k, v in data.items() if k in base}})
                    c.execute("UPDATE shopping_tasks SET purpose=?,budget_cents=?,requirements_json=?,excluded_json=? WHERE id=?",
                        (values["purpose"], values["budget_cents"], canonical(values["requirements"]), canonical(values["excluded_product_ids"]), tid))
            self._bump(c, tid, action, {"source": "user"})
            return {"task": self.get_task(c, tid, uid)}

    def plan(self, uid, tid, data, replan=False):
        reason = text(data.get("reason"), "reason", 500, True)
        # Database transaction is closed while expensive CP-SAT executes.
        with self.db._connect() as c:
            row = self._row(c, tid, uid)
            self._versions(c, row, data)
            products, rules, substitutions, fingerprint = self.catalog(c)
            cart = self.db._get_cart(c, uid)
            cart_rev = self.cart_revision(c, uid)
            snapshot_at = now()
            previous = None
            if replan and row["accepted_plan_id"]:
                saved = json.loads(c.execute("SELECT payload FROM task_plan_versions WHERE id=?", (row["accepted_plan_id"],)).fetchone()[0])
                previous = {i["product_id"]: i["quantity"] for i in saved["items"]}
        objective = data.get("objective", "save_money")
        if objective not in {"save_money", "preference", "less_walking"}:
            raise TaskError("objective 必须为 save_money、preference 或 less_walking")
        req = json.loads(row["requirements_json"])
        rules = self.effective_rules(req, rules, substitutions)
        if objective == "less_walking":
            from zhigou.application.task_walking import walking_plan
            result = walking_plan(self.db, req, products, rules, row["budget_cents"], json.loads(row["excluded_json"]),
                {i["product_id"]: i["quantity"] for i in cart["items"]}, previous, data)
        else:
            result = solve(req, products, rules, row["budget_cents"], json.loads(row["excluded_json"]),
                {i["product_id"]: i["quantity"] for i in cart["items"]}, objective, previous)
        stable_plan(result, snapshot_at, products, reason)
        result["task_input_snapshot"] = canonical([req, row["budget_cents"], json.loads(row["excluded_json"])])
        result.update(task_id=tid, task_revision=row["revision"], cart_revision=cart_rev, catalog_fingerprint=fingerprint,
                      reason=reason)
        for explanation in result["explanations"]:
            explanation["source_revision"] = fingerprint
        allowed = {pid for r in json.loads(row["requirements_json"]) for pid in r["accepted_product_ids"]}
        result["substitution_suggestions"] = [s for s in substitutions if s["verified"] and s["source_product_id"] in allowed and s["target_product_id"] not in allowed]
        with self.runtime.lock, self.db._connect() as c:
            c.execute("BEGIN IMMEDIATE")
            fresh = self._row(c, tid, uid)
            if fresh["revision"] != row["revision"] or self.cart_revision(c, uid) != cart_rev or self.catalog(c)[3] != fingerprint or not self.navigation_fresh(c, result):
                raise TaskError("求解期间输入已变化，请重试", "STALE_PLAN", 409)
            cursor = c.execute("INSERT INTO task_plan_versions(task_id,payload) VALUES(?,?)", (tid, "{}"))
            result["id"] = cursor.lastrowid
            c.execute("UPDATE task_plan_versions SET payload=? WHERE id=?", (canonical(result), result["id"]))
        return {"plan": result}

    def accept(self, uid, tid, pid, data):
        with self.runtime.lock, self.db._connect() as c:
            c.execute("BEGIN IMMEDIATE")
            row = self._row(c, tid, uid)
            self._versions(c, row, data, True)
            plan_row = c.execute("SELECT payload FROM task_plan_versions WHERE id=? AND task_id=?", (pid, tid)).fetchone()
            if plan_row is None:
                raise TaskError("方案不存在", "STALE_PLAN", 409)
            plan = json.loads(plan_row[0])
            if plan["solver_status"] not in {"OPTIMAL", "FEASIBLE"} or plan["task_revision"] != row["revision"] or plan["cart_revision"] != self.cart_revision(c, uid) or plan["catalog_fingerprint"] != self.catalog(c)[3] or not self.navigation_fresh(c, plan):
                raise TaskError("方案不可接受或已过期", "STALE_PLAN", 409)
            c.execute("UPDATE shopping_tasks SET accepted_plan_id=? WHERE id=?", (pid, tid))
            self._bump(c, tid, "accept_plan", {"plan_id": pid})
            return {"task": self.get_task(c, tid, uid)}

    def picked(self, uid, tid, data):
        pid, qty = integer(data.get("product_id"), "product_id", 1, 2**31-1), integer(data.get("quantity"), "quantity")
        with self.runtime.lock, self.db._connect() as c:
            c.execute("BEGIN IMMEDIATE")
            row = self._row(c, tid, uid)
            self._versions(c, row, data)
            self._product(c, pid)
            picked = json.loads(row["picked_json"])
            picked[str(pid)] = qty
            c.execute("UPDATE shopping_tasks SET picked_json=? WHERE id=?", (canonical(picked), tid))
            self._bump(c, tid, "picked", {"product_id": pid, "quantity": qty, "source": "self_report"})
            return {"task": self.get_task(c, tid, uid)}

    @staticmethod
    def _product(c, pid):
        p = c.execute("SELECT * FROM products WHERE id=?", (pid,)).fetchone()
        if p is None:
            raise TaskError("商品不存在", "PRODUCT_NOT_FOUND", 404)
        return p

    def _set_quantity(self, c, row, pid, qty):
        p = self._product(c, pid)
        if qty and (not p["active"] or pid in json.loads(row["excluded_json"])):
            raise TaskError("商品已下架或被任务排除", "STOCK_CONFLICT", 409)
        if qty > p["stock_quantity"]:
            raise TaskError("数量超过有效库存", "STOCK_CONFLICT", 409)
        uid = row["user_id"]
        if qty == 0:
            c.execute("DELETE FROM cart_items WHERE user_id=? AND product_id=?", (uid, pid))
        else:
            # Human product_id choice is a SKU fact. Keep the legacy quantity columns compatible.
            v, q = (0, qty) if p["recognition_mode"] == "qr" else (qty, 0)
            c.execute("INSERT INTO cart_items(user_id,product_id,vision_quantity,qr_quantity) VALUES(?,?,?,?) ON CONFLICT(user_id,product_id) DO UPDATE SET vision_quantity=excluded.vision_quantity,qr_quantity=excluded.qr_quantity", (uid, pid, v, q))

    def cart_items(self, uid, tid, data):
        pid, qty = integer(data.get("product_id"), "product_id", 1, 2**31-1), integer(data.get("quantity"), "quantity")
        reason = text(data.get("reason", "人工数量修正"), "reason", 500)
        with self.runtime.lock, self.db._connect() as c:
            c.execute("BEGIN IMMEDIATE")
            row = self._row(c, tid, uid)
            key = data.get("idempotency_key")
            replay = self._replayed(c, uid, f"cart:{tid}", key, data)
            if not replay:
                self._versions(c, row, data, True)
                old = c.execute("SELECT vision_quantity+qr_quantity FROM cart_items WHERE user_id=? AND product_id=?", (uid, pid)).fetchone()
                self._set_quantity(c, row, pid, qty)
                self._bump(c, tid, "manual_quantity", {"product_id": pid, "quantity_delta": qty-(old[0] if old else 0), "reason": reason})
                self._save_replay(c, uid, f"cart:{tid}", key, data, {"done": True})
            return {"task": self.get_task(c, tid, uid), "cart": self.db._get_cart(c, uid)}

    def _reconcile(self, c, row):
        products, rules, substitutes, fingerprint = self.catalog(c)
        cart = self.db._get_cart(c, row["user_id"])
        quantities = {i["product_id"]: i["quantity"] for i in cart["items"]}
        req = json.loads(row["requirements_json"])
        result = allocate(req, products, self.effective_rules(req, rules, substitutes), quantities)
        result.update(total_cents=cart["total_cents"], over_budget=row["budget_cents"] is not None and cart["total_cents"] > row["budget_cents"],
            task_revision=row["revision"], cart_revision=self.cart_revision(c, row["user_id"]), catalog_fingerprint=fingerprint,
            excluded_product_ids=sorted(set(quantities)&set(json.loads(row["excluded_json"]))),
            stock_conflicts=[{"product_id": p["id"], "quantity": quantities[p["id"]], "stock_quantity": p["stock_quantity"], "active": bool(p["active"])}
                             for p in products if p["id"] in quantities and (not p["active"] or quantities[p["id"]] > p["stock_quantity"])],
            pending_event_count=c.execute("SELECT COUNT(*) FROM task_check_events e JOIN task_check_rounds r ON r.id=e.round_id WHERE r.task_id=? AND r.status='active' AND e.status='pending'", (row["id"],)).fetchone()[0])
        by_key = {r["key"]: r for r in req}
        for r in result["requirements"]:
            r.update(title=by_key[r["key"]]["title"], unit_code=by_key[r["key"]]["unit_code"],
                surplus_quantity=max(0, sum(a["supplied_quantity"] for a in result["allocations"] if a["requirement_key"] == r["key"])-r["required_quantity"]))
        saved = c.execute("SELECT payload FROM task_plan_versions WHERE id=?", (row["accepted_plan_id"],)).fetchone() if row["accepted_plan_id"] else None
        baseline = json.loads(saved[0]) if saved else None
        previous = {i["product_id"]: i["quantity"] for i in baseline["items"]} if baseline else {}
        result["budget_difference_cents"] = cart["total_cents"]-baseline["total_cents"] if baseline and baseline["total_cents"] is not None else None
        result["plan_quantity_changes"] = [{"product_id": pid, "before_quantity": previous.get(pid, 0), "after_quantity": quantities.get(pid, 0), "quantity_delta": quantities.get(pid, 0)-previous.get(pid, 0)} for pid in sorted(set(previous)|set(quantities)) if previous.get(pid, 0) != quantities.get(pid, 0)] if baseline else []
        for conflict in result["stock_conflicts"]:
            conflict["reason"] = "商品已下架" if not conflict["active"] else "购物数量超过当前库存"
        return result

    def reconcile(self, uid, tid, data):
        with self.runtime.lock, self.db._connect() as c:
            c.execute("BEGIN IMMEDIATE")
            row = self._row(c, tid, uid)
            self._versions(c, row, data, True)
            result = self._reconcile(c, row)
            result["token"] = uuid4().hex
            c.execute("DELETE FROM task_reconciliations WHERE task_id=?", (tid,))
            c.execute("INSERT INTO task_reconciliations VALUES(?,?,?)", (result["token"], tid, canonical(result)))
            return {"reconciliation": result}

    def checkout(self, uid, tid, data):
        token = text(data.get("checkout_token"), "checkout_token", 128)
        reconcile_token = text(data.get("reconcile_token"), "reconcile_token", 128)
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", token):
            raise TaskError("checkout_token 格式无效")
        partial = boolean(data.get("allow_partial", False), "allow_partial")
        with self.runtime.lock, self.db._connect() as c:
            c.execute("BEGIN IMMEDIATE")
            row = self._row(c, tid, uid)
            previous = c.execute("SELECT * FROM task_order_links WHERE task_id=? AND checkout_token=?", (tid, token)).fetchone()
            if previous:
                if previous["request_json"] != canonical(data):
                    raise TaskError("结算幂等键请求不同", "IDEMPOTENCY_CONFLICT", 409)
                return {"task": self.get_task(c, tid, uid), "order": self.db._get_order(c, previous["order_id"])}, 200
            self._versions(c, row, data, True)
            saved = c.execute("SELECT payload FROM task_reconciliations WHERE token=? AND task_id=?", (reconcile_token, tid)).fetchone()
            rec = self._reconcile(c, row)
            if saved is None or any(json.loads(saved[0])[k] != rec[k] for k in ("task_revision", "cart_revision", "catalog_fingerprint")):
                raise TaskError("请对当前购物车重新核对", "RECONCILE_REQUIRED", 409)
            if rec["pending_event_count"]:
                raise TaskError("仍有未处理核验事件", "PENDING_EVENTS", 409)
            if rec["solver_status"] not in {"OPTIMAL", "FEASIBLE"}:
                raise TaskError("核对未得到可靠结论", "RECONCILE_REQUIRED", 409)
            if rec["over_budget"]:
                raise TaskError("超出任务预算，请修改条件或购物车", "BUDGET_EXCEEDED", 409)
            if rec["stock_conflicts"] or rec["excluded_product_ids"]:
                raise TaskError("有缺库存、下架或排除商品", "STOCK_CONFLICT", 409)
            if not rec["complete"] and not partial:
                raise TaskError("有未满足必需需求，需明确同意继续", "PARTIAL_ACK_REQUIRED", 409)
            if not self.db._get_cart(c, uid)["items"]:
                raise TaskError("购物车为空", "INVALID_STATE", 409)
            if c.execute("SELECT 1 FROM orders WHERE user_id=? AND checkout_token=?", (uid, token)).fetchone():
                raise TaskError("结算键已用于其他订单", "IDEMPOTENCY_CONFLICT", 409)
            snapshot = {"requirements": json.loads(row["requirements_json"]), "budget_cents": row["budget_cents"],
                        "reconciliation": rec, "cart": self.db._get_cart(c, uid), "allow_partial": partial}
            order = self.db.checkout(token, user_id=uid, connection=c)
            order_id = c.execute("SELECT id FROM orders WHERE order_number=?", (order["order_number"],)).fetchone()[0]
            c.execute("INSERT INTO task_order_links(task_id,order_id,task_revision,snapshot_json,checkout_token,request_json) VALUES(?,?,?,?,?,?)",
                (tid, order_id, row["revision"], canonical(snapshot), token, canonical(data)))
            c.execute("UPDATE shopping_tasks SET status='awaiting_payment' WHERE id=?", (tid,))
            self._close_for_task(c, tid, "checkout")
            self._bump(c, tid, "checkout", {"order_id": order_id, "allow_partial": partial})
            return {"task": self.get_task(c, tid, uid), "order": order}, 201

    @staticmethod
    def _round_dict(row):
        return {k: row[k] for k in ("id", "task_id", "mode", "status", "started_at", "closed_at", "close_reason")}

    def _round(self, c, rid, uid):
        self._sweep(c, uid)
        row = c.execute("SELECT r.* FROM task_check_rounds r JOIN shopping_tasks t ON t.id=r.task_id WHERE r.id=? AND t.user_id=?", (rid, uid)).fetchone()
        if row is None:
            raise TaskError("轮次不存在", "ROUND_NOT_FOUND", 404)
        return row

    def start_round(self, uid, tid, session, data):
        mode = data.get("mode", "device")
        if mode not in {"device", "manual"}:
            raise TaskError("mode 必须为 device/manual")
        if not session:
            raise TaskError("需要有效登录会话", "DEVICE_BUSY", 409)
        with self.runtime.lock, self.db._connect() as c:
            c.execute("BEGIN IMMEDIATE")
            row = self._row(c, tid, uid)
            self._versions(c, row, data)
            if mode == "device":
                if self.runtime.device_binding_for(uid, session) != "mine":
                    raise TaskError("请在当前会话绑定固定设备", "DEVICE_BUSY", 409)
                if not self.runtime.device["connected"]:
                    raise TaskError("设备尚未连接", "DEVICE_UNAVAILABLE", 409)
            active = c.execute("SELECT * FROM task_check_rounds WHERE task_id=? AND status='active'", (tid,)).fetchone()
            if active:
                if active["owner_session"] == session and active["mode"] == mode:
                    return {"round": self._round_dict(active)}
                raise TaskError("已有其他会话轮次", "DEVICE_BUSY", 409)
            rid = c.execute("INSERT INTO task_check_rounds(task_id,owner_session,mode,started_at) VALUES(?,?,?,?)", (tid, session, mode, now())).lastrowid
            return {"round": self._round_dict(self._round(c, rid, uid))}

    def _close_for_task(self, c, tid, reason):
        timestamp = now()
        c.execute("UPDATE task_check_events SET status='expired' WHERE status='pending' AND round_id IN (SELECT id FROM task_check_rounds WHERE task_id=? AND status='active')", (tid,))
        c.execute("UPDATE task_check_rounds SET status='closed',closed_at=?,close_reason=? WHERE task_id=? AND status='active'", (timestamp, reason, tid))

    def close_rounds(self, reason, uid=None, session=None, device_only=False):
        with self.db._connect() as c:
            query, params = "SELECT r.task_id FROM task_check_rounds r JOIN shopping_tasks t ON r.task_id=t.id WHERE r.status='active'", []
            if uid is not None:
                query += " AND t.user_id=?"
                params.append(uid)
            if session is not None:
                query += " AND r.owner_session=?"
                params.append(session)
            if device_only:
                query += " AND r.mode='device'"
            for r in c.execute(query, params).fetchall():
                self._close_for_task(c, r[0], reason)

    def close_round(self, uid, rid, session, data):
        with self.runtime.lock, self.db._connect() as c:
            c.execute("BEGIN IMMEDIATE")
            row = self._round(c, rid, uid)
            if row["owner_session"] != session:
                raise TaskError("只能关闭本会话轮次", "DEVICE_BUSY", 409)
            if row["status"] == "active":
                self._close_for_task(c, row["task_id"], text(data.get("reason", "user_close"), "reason", 200))
            return {"round": self._round_dict(self._round(c, rid, uid))}

    def has_device_round(self, uid):
        with self.db._connect() as c:
            return bool(c.execute("SELECT 1 FROM task_check_rounds r JOIN shopping_tasks t ON t.id=r.task_id WHERE t.user_id=? AND r.status='active' AND r.mode='device'", (uid,)).fetchone())

    def capture(self, uid, session, event):
        """Serial hot path: candidate query and single insertion, no solver/LLM/image processing."""
        with self.db._connect() as c:
            epoch = c.execute("SELECT epoch FROM task_device_epoch WHERE id=1").fetchone()[0]
            if c.execute("SELECT 1 FROM task_device_receipts WHERE epoch=? AND event_id=?", (epoch, event["event_id"])).fetchone():
                return True
            row = c.execute("SELECT r.*,t.excluded_json,t.requirements_json FROM task_check_rounds r JOIN shopping_tasks t ON t.id=r.task_id WHERE t.user_id=? AND r.status='active' AND r.mode='device' AND t.status='active'", (uid,)).fetchone()
            if row is None:
                return False
            if row["owner_session"] != session:
                self._close_for_task(c, row["task_id"], "session_changed")
                return True  # Suppress this old event, never send it down a second path.
            c.execute("INSERT INTO task_device_receipts VALUES(?,?)", (epoch, event["event_id"]))
            excluded = json.loads(row["excluded_json"])
            req = json.loads(row["requirements_json"])
            _, supply, substitutes, _ = self.catalog(c)
            timestamp = now()
            rules = self.effective_rules(req, supply, substitutes)
            candidates = [candidate(c, p, req, rules, excluded, timestamp)
                          for p in c.execute("SELECT p.* FROM products p JOIN product_recognition_bindings b ON b.product_id=p.id WHERE b.class_label=? AND b.active=1 AND p.active=1 ORDER BY p.id", (event["label"],))]
            c.execute("INSERT OR IGNORE INTO task_check_events(round_id,device_event_id,class_label,source,received_at,candidates_json) VALUES(?,?,?,'serial',?,?)",
                (row["id"], event["event_id"], event["label"], now(), canonical(candidates)))
            return True

    def observe_heartbeat(self, uptime_ms):
        """Persist observed uptime so a rollback during backend downtime can still be noticed."""
        with self.db._connect() as c:
            c.execute("BEGIN IMMEDIATE")
            previous = c.execute("SELECT value FROM task_feature_flags WHERE key='device_uptime_ms'").fetchone()
            restarted = previous is not None and uptime_ms < int(previous[0])
            if restarted:
                for r in c.execute("SELECT task_id FROM task_check_rounds WHERE status='active' AND mode='device'").fetchall():
                    self._close_for_task(c, r[0], "device_restart")
                c.execute("UPDATE task_device_epoch SET epoch=epoch+1 WHERE id=1")
            c.execute("INSERT INTO task_feature_flags VALUES('device_uptime_ms',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (str(uptime_ms),))
            return restarted

    def legacy_scan(self, uid, event):
        """Legacy scan and consumed receipt commit together, so it cannot later enter a check round."""
        with self.db._connect() as c:
            c.execute("BEGIN IMMEDIATE")
            epoch = c.execute("SELECT epoch FROM task_device_epoch WHERE id=1").fetchone()[0]
            inserted = c.execute("INSERT OR IGNORE INTO task_device_receipts VALUES(?,?)", (epoch, event["event_id"])).rowcount
            if not inserted:
                return None
            return self.db.add_vision_item(event["label"], user_id=uid, connection=c)

    @staticmethod
    def _event_dict(row):
        return {"id": row["id"], "round_id": row["round_id"], "device_event_id": row["device_event_id"], "class_label": row["class_label"],
            "source": row["source"], "received_at": row["received_at"], "status": row["status"], "candidates": [historical_candidate(v, row["received_at"]) for v in json.loads(row["candidates_json"])],
            "decision": json.loads(row["decision_json"]) if row["decision_json"] else None, "confidence": None, "image_alignment": "unavailable"}

    def events(self, uid, rid, cursor, limit, update_cursor=None):
        with self.db._connect() as c:
            row = self._round(c, rid, uid)
            if update_cursor is not None:
                changes = c.execute("SELECT ch.id AS event_revision,e.* FROM task_event_changes ch JOIN task_check_events e ON e.id=ch.event_id WHERE e.round_id=? AND ch.id>? ORDER BY ch.id LIMIT ?", (rid, update_cursor, limit)).fetchall()
                return {"round": self._round_dict(row), "events": [{**self._event_dict(e), "event_revision": e["event_revision"]} for e in changes],
                    "next_cursor": max([cursor]+[e["id"] for e in changes]), "next_update_cursor": changes[-1]["event_revision"] if changes else update_cursor}
            events = c.execute("SELECT * FROM task_check_events WHERE round_id=? AND id>? ORDER BY id LIMIT ?", (rid, cursor, limit)).fetchall()
            return {"round": self._round_dict(row), "events": [self._event_dict(e) for e in events], "next_cursor": events[-1]["id"] if events else cursor}

    def decision(self, uid, eid, session, data):
        choice = data.get("decision")
        key = text(data.get("idempotency_key"), "idempotency_key", 128)
        if choice not in {"confirm", "ignore"}:
            raise TaskError("decision 必须为 confirm/ignore")
        quantity = integer(data.get("quantity", 0), "quantity", 1 if choice == "confirm" else 0, 10000 if choice == "confirm" else 0)
        pid = integer(data.get("product_id"), "product_id", 1, 2**31-1) if choice == "confirm" else None
        if choice == "ignore" and data.get("product_id") is not None:
            raise TaskError("ignore 不携带 product_id")
        with self.runtime.lock, self.db._connect() as c:
            c.execute("BEGIN IMMEDIATE")
            e = c.execute("SELECT e.* FROM task_check_events e JOIN task_check_rounds r ON r.id=e.round_id JOIN shopping_tasks t ON t.id=r.task_id WHERE e.id=? AND t.user_id=?", (eid, uid)).fetchone()
            if e is None:
                raise TaskError("事件不存在", "EVENT_NOT_FOUND", 404)
            round_row = self._round(c, e["round_id"], uid)
            if round_row["owner_session"] != session:
                raise TaskError("本会话不拥有核验确认权", "DEVICE_BUSY", 409)
            tid = round_row["task_id"]
            replay = self._replayed(c, uid, f"decision:{eid}", key, data)
            if not replay:
                if round_row["status"] != "active":
                    raise TaskError("轮次已关闭", "ROUND_CLOSED", 409)
                if round_row["mode"] == "device" and (not self.runtime._device_bound or self.runtime._active_user_id != uid or self.runtime._device_owner_session != session or not self.runtime.device["connected"]):
                    raise TaskError("设备绑定已变化", "DEVICE_BUSY", 409)
                if e["status"] != "pending":
                    raise TaskError("事件已有决策", "EVENT_DECIDED", 409)
                row = self._row(c, tid, uid)
                self._versions(c, row, data, True)
                if choice == "confirm":
                    if pid not in {p["product_id"] for p in json.loads(e["candidates_json"])} or not c.execute("SELECT 1 FROM product_recognition_bindings WHERE class_label=? AND product_id=? AND active=1", (e["class_label"], pid)).fetchone():
                        raise TaskError("所选 SKU 不在有效类别候选中")
                    old = c.execute("SELECT vision_quantity+qr_quantity FROM cart_items WHERE user_id=? AND product_id=?", (uid, pid)).fetchone()
                    total = (old[0] if old else 0)+quantity
                    if total > 10000:
                        raise TaskError("购物数量超出上限")
                    self._set_quantity(c, row, pid, total)
                decision = {"decision": choice, "product_id": pid, "quantity": quantity, "idempotency_key": key}
                c.execute("UPDATE task_check_events SET status=?,decision_json=? WHERE id=?", ("confirmed" if choice == "confirm" else "ignored", canonical(decision), eid))
                self._bump(c, tid, "event_"+choice, {**decision, "event_id": eid, "physical_identity_verified": False})
                self._save_replay(c, uid, f"decision:{eid}", key, data, {"done": True})
            e = c.execute("SELECT * FROM task_check_events WHERE id=?", (eid,)).fetchone()
            return {"event": self._event_dict(e), "task": self.get_task(c, tid, uid), "cart": self.db._get_cart(c, uid)}
