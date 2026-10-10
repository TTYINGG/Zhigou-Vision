"""Verified integer supply model. CP-SAT is the mature OR-Tools solver, not our invention."""
from ortools.sat.python import cp_model
from time import monotonic


def compatible(requirement, rule):
    return (rule.get("verified") is True and rule.get("units_supplied", 0) > 0
            and requirement["key"] == rule["requirement_key"]
            and requirement["unit_code"] == rule["unit_code"]
            and (not requirement.get("accepted_product_ids") or rule["product_id"] in requirement["accepted_product_ids"])
            and (requirement.get("locked_product_id") is None or requirement["locked_product_id"] == rule["product_id"]))


def _variables(model, requirements, products, rules, bounds):
    x = {p["id"]: model.new_int_var(0, bounds.get(p["id"], 0), f"buy_{p['id']}") for p in products}
    allocations = []
    for r in requirements:
        for rule in rules:
            pid = rule["product_id"]
            if pid not in x or not compatible(r, rule):
                continue
            # No irrelevant optional overbuy, and each package assigned at most once.
            bound = min(bounds.get(pid, 0), (r["required_quantity"] + rule["units_supplied"] - 1)//rule["units_supplied"])
            z = model.new_int_var(0, bound, f"assign_{r['key']}_{pid}")
            allocations.append((r, rule, z))
    for pid, var in x.items():
        model.add(sum(z for _, rule, z in allocations if rule["product_id"] == pid) <= var)
    return x, allocations


def _run(model, objectives, max_seconds=3):
    solver, incumbent = cp_model.CpSolver(), None
    status = cp_model.UNKNOWN
    deadline = monotonic() + max_seconds
    for objective, maximize in objectives:
        remaining = deadline - monotonic()
        if remaining <= 0:
            return (incumbent, "FEASIBLE") if incumbent is not None else (solver, "UNKNOWN")
        # A later UNKNOWN response must not overwrite a previous verified solution.
        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = remaining
        solver.parameters.num_search_workers = 1
        solver.parameters.random_seed = 0
        if maximize:
            model.maximize(objective)
        else:
            model.minimize(objective)
        status = solver.solve(model)
        if status in {cp_model.OPTIMAL, cp_model.FEASIBLE}:
            incumbent = solver
        elif status == cp_model.UNKNOWN and incumbent is not None:
            return incumbent, "FEASIBLE"
        if status != cp_model.OPTIMAL:
            break
        model.add(objective == solver.value(objective))
    return solver, "UNKNOWN" if status == cp_model.MODEL_INVALID else solver.status_name(status)


def _allocations(solver, variables):
    return [{"requirement_key": r["key"], "product_id": rule["product_id"], "sales_quantity": solver.value(z),
             "supplied_quantity": solver.value(z)*rule["units_supplied"], "rule_id": rule["id"]}
            for r, rule, z in variables if solver.value(z)]


def solve(requirements, products, rules, budget=None, excluded=(), fixed=None, objective="save_money", previous=None, counterfactual=True, max_seconds=3):
    fixed = fixed or {}
    model = cp_model.CpModel()
    bounds = {p["id"]: min(p["stock_quantity"], 10000) if p["active"] and p["id"] not in excluded else 0 for p in products}
    x, allocations = _variables(model, requirements, products, rules, bounds)
    for pid, qty in fixed.items():
        if pid not in x:
            model.add(False)
        else:
            model.add(x[pid] >= qty)
    optional_coverage = []
    for r in requirements:
        supply = sum(rule["units_supplied"]*z for req, rule, z in allocations if req["key"] == r["key"])
        if r.get("mandatory", True):
            model.add(supply >= r["required_quantity"])
        else:
            covered = model.new_int_var(0, r["required_quantity"], "optional_"+r["key"])
            model.add_min_equality(covered, [supply, r["required_quantity"]])
            optional_coverage.append(covered)
    cost = sum(p["price_cents"]*x[p["id"]] for p in products)
    if budget is not None:
        model.add(cost <= budget)
    objectives = []
    if previous is not None:
        differences = []
        for pid, variable in x.items():
            diff = model.new_int_var(0, max(10000, previous.get(pid, 0)), "change_"+str(pid))
            model.add_abs_equality(diff, variable-previous.get(pid, 0))
            differences.append(diff)
        objectives.append((sum(differences), False))
    if objective == "preference":
        disliked = sum(z for r, rule, z in allocations
                       if r.get("preferred_product_ids") and rule["product_id"] not in r["preferred_product_ids"])
        objectives.append((disliked, False))
    # Optional goals are soft and explicitly secondary to the primary price objective.
    objectives.append((cost, False))
    if optional_coverage:
        objectives.append((sum(optional_coverage), True))
    objectives.append((sum(x.values()), False))
    solver, status = _run(model, objectives, max_seconds=max_seconds)
    result = {"solver_status": status, "objective": objective, "items": [], "allocations": [], "total_cents": None,
              "explanations": [], "diagnostics": [], "budget_counterfactual": None,
              "changes": [], "fixed_quantities": [{"product_id": pid, "quantity": qty} for pid, qty in sorted(fixed.items())],
              "objective_priority": (["minimize_plan_changes"] if previous is not None else []) + (["minimize_nonpreferred_allocations"] if objective == "preference" else [])
                  + ["minimize_total_cents", "maximize_optional_coverage_at_tie", "minimize_sales_units"], "objective_values": None}
    if status in {"OPTIMAL", "FEASIBLE"}:
        result["items"] = [{"product_id": p["id"], "name": p["name"], "quantity": solver.value(x[p["id"]]),
                            "price_cents": p["price_cents"]} for p in products if solver.value(x[p["id"]])]
        result["total_cents"] = sum(i["quantity"]*i["price_cents"] for i in result["items"])
        result["allocations"] = _allocations(solver, allocations)
        used_rules = {a["rule_id"] for a in result["allocations"]}
        chosen = {i["product_id"]: i["quantity"] for i in result["items"]}
        if previous is not None:
            result["changes"] = [{"product_id": pid, "before_quantity": previous.get(pid, 0), "after_quantity": chosen.get(pid, 0),
                                  "quantity_delta": chosen.get(pid, 0)-previous.get(pid, 0)}
                                 for pid in sorted(set(previous)|set(chosen)) if chosen.get(pid, 0) != previous.get(pid, 0)]
        req_by_key, products_by_id = {r["key"]: r for r in requirements}, {p["id"]: p for p in products}
        result["objective_values"] = {"total_cents": result["total_cents"], "plan_change_quantity": sum(abs(c["quantity_delta"]) for c in result["changes"]),
            "nonpreferred_sales_quantity": sum(a["sales_quantity"] for a in result["allocations"] if req_by_key[a["requirement_key"]].get("preferred_product_ids") and a["product_id"] not in req_by_key[a["requirement_key"]]["preferred_product_ids"])}
        result["explanations"] = [{"rule_id": r["id"], "product_ids": [r["product_id"]], "outcome": "核实供给关系",
            "rule_type": r.get("rule_type", "supply"), "evidence_refs": [r.get("verification_source")],
            "input_refs": ["requirement:"+r["requirement_key"], "rule:"+str(r["id"])], "unit_code": r["unit_code"], "units_supplied": r["units_supplied"],
            "sales_quantity": sum(a["sales_quantity"] for a in result["allocations"] if a["rule_id"] == r["id"]),
            "supplied_quantity": sum(a["supplied_quantity"] for a in result["allocations"] if a["rule_id"] == r["id"]),
            "price_cents": products_by_id[r["product_id"]]["price_cents"], "stock_quantity": products_by_id[r["product_id"]]["stock_quantity"]}
            for r in rules if r["id"] in used_rules]
    elif status == "INFEASIBLE":
        for r in requirements:
            compatible_rules = [rule for rule in rules if compatible(r, rule)]
            if not compatible_rules:
                result["diagnostics"].append({"code": "NO_VERIFIED_SUPPLY", "requirement_key": r["key"]})
            elif not any(bounds.get(rule["product_id"], 0) for rule in compatible_rules):
                result["diagnostics"].append({"code": "NO_AVAILABLE_SUPPLY", "requirement_key": r["key"]})
        if budget is not None and counterfactual:
            alternative = solve(requirements, products, rules, None, excluded, fixed, "save_money", None, False)
            if alternative["solver_status"] in {"OPTIMAL", "FEASIBLE"}:
                result["budget_counterfactual"] = {"solver_status": alternative["solver_status"],
                    "required_budget_cents": alternative["total_cents"], "verified_feasible": True}
                result["diagnostics"].append({"code": "BUDGET_CONFLICT"})
        if not result["diagnostics"]:
            result["diagnostics"].append({"code": "CONSTRAINT_CONFLICT", "detail": "共享供给、锁定或库存约束无法共同满足"})
    else:
        result["diagnostics"].append({"code": "SOLVER_LIMIT", "detail": "求解未得到结论"})
    return result


def allocate(requirements, products, rules, quantities, max_seconds=3):
    """Allocate actual cart units once; maximize mandatory coverage then optional coverage."""
    model = cp_model.CpModel()
    x, variables = _variables(model, requirements, products, rules, quantities)
    for pid, var in x.items():
        model.add(var == quantities.get(pid, 0))
    coverage = {}
    for r in requirements:
        supply = sum(rule["units_supplied"]*z for req, rule, z in variables if req["key"] == r["key"])
        value = model.new_int_var(0, r["required_quantity"], "covered_"+r["key"])
        model.add_min_equality(value, [supply, r["required_quantity"]])
        coverage[r["key"]] = value
    solver, status = _run(model, [(sum(coverage[r["key"]] for r in requirements if r.get("mandatory", True)), True),
                                 (sum(coverage.values()), True), (sum(z for _, _, z in variables), False)], max_seconds=max_seconds)
    successful = status in {"OPTIMAL", "FEASIBLE"}
    allocations = _allocations(solver, variables) if successful else []
    needs = [{"key": r["key"], "required_quantity": r["required_quantity"], "covered_quantity": solver.value(coverage[r["key"]]) if successful else 0,
              "mandatory": r.get("mandatory", True)} for r in requirements]
    for r in needs:
        r["missing_quantity"] = r["required_quantity"]-r["covered_quantity"]
    consumed = {pid: sum(a["sales_quantity"] for a in allocations if a["product_id"] == pid) for pid in quantities}
    return {"solver_status": status, "requirements": needs, "allocations": allocations,
            "complete": successful and all(not r["missing_quantity"] for r in needs if r["mandatory"]),
            "extras": [{"product_id": pid, "quantity": qty-consumed[pid]} for pid, qty in quantities.items() if qty > consumed[pid]]}
