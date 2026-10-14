"""Customer projections and immutable evidence for the completion contract."""
import json
from zhigou.domain.task_planner import compatible

IDENTITY_NOTICE = "请核对所选商品的 SKU、规格与销售单位；未知资料以门店核实结果为准"


def profile(c, pid):
    row = c.execute("SELECT payload FROM product_purchase_profiles WHERE product_id=?", (pid,)).fetchone()
    return json.loads(row[0]) if row else None


def customer_product(c, product):
    return {"product_id": product["id"], "name": product["name"], "price_cents": product["price_cents"],
            "stock_quantity": product["stock_quantity"], "purchase_profile": profile(c, product["id"]),
            "identity_notice": IDENTITY_NOTICE}


def candidate(c, product, req, rules, excluded, timestamp):
    explanations = []
    for requirement in req:
        for rule in rules:
            if rule["product_id"] != product["id"] or not rule["verified"] or requirement["key"] != rule["requirement_key"] or requirement["unit_code"] != rule["unit_code"]:
                continue
            explanations.append({"requirement_key": requirement["key"], "title": requirement["title"],
                "unit_code": rule["unit_code"], "units_supplied": rule["units_supplied"], "rule_id": rule["id"],
                "verification_source": rule["verification_source"], "preferred": product["id"] in requirement["preferred_product_ids"],
                "locked": requirement["locked_product_id"] == product["id"], "accepted": compatible(requirement, rule) and product["id"] not in excluded})
    return {**customer_product(c, product), "excluded": product["id"] in excluded,
            "match_explanations": explanations, "snapshot_at": timestamp}


def historical_candidate(value, timestamp):
    return {**value, "purchase_profile": value.get("purchase_profile"), "match_explanations": value.get("match_explanations", []),
            "identity_notice": value.get("identity_notice", IDENTITY_NOTICE), "snapshot_at": value.get("snapshot_at", timestamp)}


ACTIVITIES = {"patch": "用户更新采购需求", "cancel": "用户取消任务", "archive": "用户归档任务",
    "accept_plan": "用户接受方案，购物车未自动改变", "picked": "用户自报取货数量", "manual_quantity": "用户人工修正购物车数量",
    "event_confirm": "用户核对类别候选并确认入车", "event_ignore": "用户忽略识别事件", "checkout": "用户核对后创建订单",
    "order_active": "订单取消，任务恢复活动", "order_completed": "支付完成且必需需求完整", "order_partial": "支付完成但存在采购缺项"}


def stable_plan(result, timestamp, products, reason):
    result.update(created_at=timestamp, inventory_snapshot_at=timestamp,
        stock_snapshot=[{"product_id": p["id"], "stock_quantity": p["stock_quantity"], "price_cents": p["price_cents"], "active": bool(p["active"])} for p in products])
    for change in result["changes"]:
        change["reason"] = (reason or "重规划") + "；根据当前已核实供给、库存、预算与锁定约束重新求解"
    for diagnostic in result["diagnostics"]:
        diagnostic.setdefault("requirement_key", None)
        diagnostic.setdefault("detail", {"NO_VERIFIED_SUPPLY": "此需求没有经核实的供给关系", "NO_AVAILABLE_SUPPLY": "核实候选无可用库存或被排除", "BUDGET_CONFLICT": "去预算后的实际求解找到可行采购方案"}.get(diagnostic["code"], "求解约束无法同时满足"))
    result.setdefault("walking_route", None)
    result.setdefault("walking_search", None)


def historical_plan(value):
    if "inventory_snapshot_at" not in value:
        value.update(created_at=None, inventory_snapshot_at=None, stock_snapshot=[], snapshot_notice="旧方案未记录创建时间与库存快照，不能作为当前库存依据")
    value.setdefault("walking_route", None)
    value.setdefault("walking_search", None)
    for diagnostic in value.get("diagnostics", []):
        diagnostic.setdefault("requirement_key", None)
        diagnostic.setdefault("detail", "历史求解诊断，未记录更多细节")
    for change in value.get("changes", []):
        change.setdefault("reason", "历史方案未记录变更原因")
    return value


def comparable_plan_coverage(plan, requirements):
    """Historical quantities remain in historical units; never equate changed units."""
    plan = plan or {}
    snapshot = json.loads(plan["task_input_snapshot"])[0] if plan.get("task_input_snapshot") else []
    units_by_key = {r["key"]: r["unit_code"] for r in snapshot}
    units_by_rule = {e["rule_id"]: e.get("unit_code") for e in plan.get("explanations", [])}
    current_units = {r["key"]: r["unit_code"] for r in requirements}
    coverage, mismatch = {}, False
    for allocation in plan.get("allocations", []):
        key = allocation["requirement_key"]
        old_unit = units_by_key.get(key, units_by_rule.get(allocation["rule_id"]))
        if key in current_units and old_unit == current_units[key]:
            coverage[key] = coverage.get(key, 0) + allocation["supplied_quantity"]
        elif key in current_units:
            mismatch = True
    return coverage, mismatch
