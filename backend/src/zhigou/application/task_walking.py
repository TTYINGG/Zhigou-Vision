"""Bounded, deadline-controlled procurement enumeration over actual passable paths."""
import itertools
import math
from time import monotonic
from zhigou.domain.task_planner import solve, allocate, compatible
from zhigou.domain.task_navigation import NavigationModel
from zhigou.domain.task_inputs import integer, TaskError
from zhigou.domain.store_map import get_saved_layout, locate_product
from zhigou.application.task_configuration import TaskConfigurationService


def search_walking(requirements, products, rules, budget, excluded, fixed, previous, model, start, pickups, combination_limit=512, time_limit_ms=5000):
    started = monotonic()
    deadline = started + time_limit_ms/1000
    by_id = {p["id"]: p for p in products}
    ranges = {}
    for p in products:
        pid = p["id"]
        cap = sum(math.ceil(r["required_quantity"]/rule["units_supplied"]) for r in requirements for rule in rules if rule["product_id"] == pid and compatible(r, rule))
        cap = max(cap, fixed.get(pid, 0), (previous or {}).get(pid, 0))
        upper = min(10000, p["stock_quantity"], cap) if p["active"] and pid not in excluded else 0
        if upper or fixed.get(pid, 0) or (previous or {}).get(pid, 0):
            ranges[pid] = range(fixed.get(pid, 0), upper+1)
    search = {"candidate_product_ids": sorted(ranges), "combination_limit": combination_limit, "evaluated_combinations": 0,
              "feasible_combinations": 0, "search_complete": False, "global_optimality_proven": False,
              "time_limit_ms": time_limit_ms, "elapsed_ms": 0, "termination_reason": "completed", "seed_feasible": False,
              "distance_model": "maintained_obstacles_clearance_grid_paths; exact_stop_order_up_to_8_else_nearest_neighbor"}
    base = solve(requirements, products, rules, budget, excluded, fixed, "save_money", previous,
                 counterfactual=False, max_seconds=max(0, min(2., deadline-monotonic())))
    base.update(objective="less_walking", walking_route=None, walking_search=search)
    previous_checker = getattr(model, "budget_available", None)
    model.budget_available = lambda: monotonic() < deadline

    def finish(value, reason):
        search["termination_reason"] = reason
        search["elapsed_ms"] = max(0, round((monotonic()-started)*1000))
        model.budget_available = previous_checker
        return value

    if base["solver_status"] not in {"OPTIMAL", "FEASIBLE"}:
        search["search_complete"] = base["solver_status"] == "INFEASIBLE"
        return finish(base, "procurement_infeasible" if search["search_complete"] else "time_limit" if monotonic() >= deadline else "solver_limit")
    best, navigation_interrupted = None, False
    def consider(quantities, allocation):
        nonlocal best, navigation_interrupted
        remaining = [pid for pid, q in quantities.items() if q > fixed.get(pid, 0)]
        if any(pid not in pickups for pid in remaining):
            return
        route = model.route(start, [pickups[pid] for pid in remaining])
        if route["status"] != "available":
            navigation_interrupted = navigation_interrupted or monotonic() >= deadline
            return
        cost = sum(by_id[pid]["price_cents"]*q for pid, q in quantities.items())
        change = sum(abs(quantities.get(pid, 0)-(previous or {}).get(pid, 0)) for pid in set(quantities)|set(previous or {}))
        rank = ((change,) if previous is not None else ()) + (route["distance_m"], cost, sum(quantities.values()), tuple(sorted(quantities.items())))
        if best is None or rank < best[0]:
            best = rank, quantities, allocation, route

    if monotonic() < deadline:
        consider({i["product_id"]: i["quantity"] for i in base["items"]}, base)
        search["seed_feasible"] = best is not None
    reason, uncertain = "completed", False
    ids = sorted(ranges)
    for index, values in enumerate(itertools.product(*(ranges[pid] for pid in ids))):
        if monotonic() >= deadline:
            reason = "time_limit"
            break
        if index >= combination_limit:
            reason = "combination_limit"
            break
        search["evaluated_combinations"] += 1
        quantities = {pid: q for pid, q in zip(ids, values) if q}
        cost = sum(by_id[pid]["price_cents"]*q for pid, q in quantities.items())
        if budget is not None and cost > budget:
            continue
        allocation = allocate(requirements, products, rules, quantities, max_seconds=max(0, min(.15, deadline-monotonic())))
        if allocation["solver_status"] != "OPTIMAL" and not allocation["complete"]:
            uncertain = True
        if not allocation["complete"]:
            continue
        search["feasible_combinations"] += 1
        consider(quantities, allocation)
    else:
        deadline_reached = monotonic() >= deadline or navigation_interrupted
        search["search_complete"] = not uncertain and not deadline_reached
        reason = "time_limit" if deadline_reached else "solver_limit" if uncertain else "completed"
    if best is None:
        base.update(solver_status="UNKNOWN", items=[], allocations=[], total_cents=None, explanations=[], objective_values=None, changes=[],
            diagnostics=[{"code": "NAVIGATION_UNAVAILABLE" if search["search_complete"] else "WALKING_SEARCH_LIMIT", "detail": "未在有界范围内找到具备完整可通行取货路线的组合"}])
        return finish(base, "navigation_unavailable" if search["search_complete"] else reason)
    _, quantities, allocation, route = best
    # Allocation already verifies exactly these actual quantities. Build evidence directly:
    # no second optimization can discard a verified incumbent when the deadline expires.
    base.update(solver_status="FEASIBLE", items=[{"product_id": p["id"], "name": p["name"], "price_cents": p["price_cents"], "quantity": quantities[p["id"]]} for p in products if quantities.get(p["id"], 0)],
        allocations=allocation["allocations"], total_cents=sum(by_id[pid]["price_cents"]*q for pid, q in quantities.items()), diagnostics=[], walking_route=route,
        objective_priority=(["minimize_plan_changes"] if previous is not None else [])+["minimize_passable_distance_in_bounded_range", "minimize_total_cents", "minimize_sales_units"])
    base["changes"] = [{"product_id": pid, "before_quantity": previous.get(pid, 0), "after_quantity": quantities.get(pid, 0), "quantity_delta": quantities.get(pid, 0)-previous.get(pid, 0)} for pid in sorted(set(previous)|set(quantities)) if previous.get(pid, 0) != quantities.get(pid, 0)] if previous is not None else []
    req_by_key = {r["key"]: r for r in requirements}
    base["objective_values"] = {"total_cents": base["total_cents"], "plan_change_quantity": sum(abs(v["quantity_delta"]) for v in base["changes"]),
        "nonpreferred_sales_quantity": sum(a["sales_quantity"] for a in base["allocations"] if req_by_key[a["requirement_key"]]["preferred_product_ids"] and a["product_id"] not in req_by_key[a["requirement_key"]]["preferred_product_ids"])}
    used = {a["rule_id"] for a in base["allocations"]}
    base["explanations"] = [{"rule_id": r["id"], "product_ids": [r["product_id"]], "outcome": "核实供给关系", "rule_type": r.get("rule_type", "supply"),
        "evidence_refs": [r["verification_source"]], "input_refs": ["requirement:"+r["requirement_key"], "rule:"+str(r["id"])], "unit_code": r["unit_code"], "units_supplied": r["units_supplied"],
        "sales_quantity": sum(a["sales_quantity"] for a in base["allocations"] if a["rule_id"] == r["id"]), "supplied_quantity": sum(a["supplied_quantity"] for a in base["allocations"] if a["rule_id"] == r["id"]),
        "price_cents": by_id[r["product_id"]]["price_cents"], "stock_quantity": by_id[r["product_id"]]["stock_quantity"]} for r in rules if r["id"] in used]
    return finish(base, reason)


def walking_plan(db, requirements, products, rules, budget, excluded, fixed, previous, data):
    configs = TaskConfigurationService(db)
    start = configs.point(data.get("start"))
    expected = integer(data.get("expected_layout_revision"), "expected_layout_revision", 0, 2**53-1)
    nav = configs.navigation()
    try:
        layout, revision = get_saved_layout(db)
    except (OSError, ValueError):
        layout, revision = None, None
    if revision is not None and expected != revision:
        raise TaskError("地图版本已变化", "STALE_LAYOUT", 409)
    config = nav["navigation"]
    if layout is None or config is None or not config["verified"] or config["layout_revision"] != revision:
        return {"solver_status": "UNKNOWN", "objective": "less_walking", "items": [], "allocations": [], "total_cents": None,
            "explanations": [], "diagnostics": [{"code": "NAVIGATION_UNAVAILABLE", "detail": "缺少当前布局经核实的通行配置；可继续省钱/偏好规划与人工购物"}],
            "budget_counterfactual": None, "changes": [], "fixed_quantities": [{"product_id": pid, "quantity": q} for pid, q in sorted(fixed.items())],
            "objective_priority": [], "objective_values": None, "walking_route": None, "walking_search": None}
    model = NavigationModel(layout, config)
    pickups = {}
    with db._connect() as c:
        for p in products:
            location = locate_product(configs.product(c, p["id"]), layout)
            pickup = next((v for v in config["pickup_points"] if v["product_id"] == p["id"] and v["shelf_id"] == location["map_shelf_id"] and v["floor_id"] == location["map_floor_id"]), None)
            if pickup is not None:
                pickups[p["id"]] = pickup
    result = search_walking(requirements, products, rules, budget, excluded, fixed, previous, model, start, pickups)
    result["navigation_revision"] = nav["navigation_revision"]
    result["layout_revision"] = revision
    if result["walking_route"] is not None:
        result["walking_route"].update(layout_revision=revision, navigation_revision=nav["navigation_revision"])
        if layout.get("is_demo"):
            result["walking_route"]["warnings"].append("当前为演示布局，不代表实测门店路径")
    return result
