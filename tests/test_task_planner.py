import itertools


def requirement(key="fruit", qty=2):
    return {"key": key, "required_quantity": qty, "unit_code": "piece", "mandatory": True,
            "accepted_product_ids": [], "preferred_product_ids": [], "locked_product_id": None}


def test_cost_matches_independent_exhaustive_quantities():
    from zhigou.domain.task_planner import solve
    products = [{"id": i, "name": str(i), "price_cents": cost, "stock_quantity": stock, "active": True}
                for i, cost, stock in ((1, 37, 3), (2, 61, 4), (3, 120, 2))]
    rules = [{"id": i, "product_id": i, "requirement_key": "fruit", "unit_code": "piece", "units_supplied": supply,
              "verified": True, "verification_source": "实查"} for i, supply in ((1, 1), (2, 2), (3, 3))]
    for n in range(1, 11):
        result = solve([requirement(qty=n)], products, rules)
        feasible = [sum(q * p["price_cents"] for q, p in zip(qs, products))
                    for qs in itertools.product(*(range(p["stock_quantity"] + 1) for p in products))
                    if sum(q * r["units_supplied"] for q, r in zip(qs, rules)) >= n]
        assert result["solver_status"] == "OPTIMAL"
        assert result["total_cents"] == min(feasible)


def test_shared_supply_is_consumed_once_and_unknown_unit_rejected():
    from zhigou.domain.task_planner import solve, allocate
    ps = [{"id": 1, "name": "a", "price_cents": 100, "stock_quantity": 1, "active": True}]
    rs = [{"id": i, "product_id": 1, "requirement_key": key, "unit_code": "piece", "units_supplied": 1,
           "verified": True} for i, key in enumerate(("fruit", "snack"), 1)]
    req = [requirement("fruit", 1), requirement("snack", 1)]
    assert solve(req, ps, rs)["solver_status"] == "INFEASIBLE"
    allocation = allocate(req, ps, rs, {1: 1})
    assert sum(a["sales_quantity"] for a in allocation["allocations"]) == 1
    req[0]["unit_code"] = "kg"
    assert solve([req[0]], ps, rs)["solver_status"] == "INFEASIBLE"


def test_budget_counterfactual_lock_exclusions_and_preserved_cart():
    from zhigou.domain.task_planner import solve
    products = [{"id": i, "name": str(i), "active": True, "stock_quantity": 5, "price_cents": i*100} for i in (1, 2)]
    rules = [{"id": i, "product_id": i, "requirement_key": "fruit", "unit_code": "piece", "units_supplied": 1, "verified": True} for i in (1, 2)]
    req = requirement(qty=3)
    answer = solve([req], products, rules, budget=250)
    assert answer["solver_status"] == "INFEASIBLE"
    assert answer["budget_counterfactual"] == {"solver_status": "OPTIMAL", "required_budget_cents": 300, "verified_feasible": True}
    req["locked_product_id"] = 2
    assert solve([req], products, rules)["total_cents"] == 600
    assert solve([req], products, rules, excluded=[2])["solver_status"] == "INFEASIBLE"
    req["locked_product_id"] = None
    fixed = solve([req], products, rules, fixed={2: 2})
    assert next(i for i in fixed["items"] if i["product_id"] == 2)["quantity"] >= 2


def test_preference_and_replan_are_explicit_lexicographic_objectives():
    from zhigou.domain.task_planner import solve
    products = [{"id": i, "name": str(i), "active": True, "stock_quantity": 5, "price_cents": i*100} for i in (1, 2)]
    rules = [{"id": i, "product_id": i, "requirement_key": "fruit", "unit_code": "piece", "units_supplied": 1, "verified": True} for i in (1, 2)]
    req = {**requirement(qty=2), "preferred_product_ids": [2]}
    assert solve([req], products, rules)["total_cents"] == 200
    assert solve([req], products, rules, objective="preference")["total_cents"] == 400
    assert solve([req], products, rules, previous={2: 2})["total_cents"] == 400
    assert solve([req], products, rules, budget=250, previous={2: 2})["total_cents"] == 200
    changed = solve([req], products, rules, budget=250, previous={2: 2})
    assert changed["changes"] == [{"product_id": 1, "before_quantity": 0, "after_quantity": 2, "quantity_delta": 2},
                                   {"product_id": 2, "before_quantity": 2, "after_quantity": 0, "quantity_delta": -2}]
    assert changed["objective_values"]["plan_change_quantity"] == 4


def test_unverified_rules_and_optional_goals_are_not_hard_supply():
    from zhigou.domain.task_planner import solve
    p = [{"id": 1, "name": "p", "active": True, "stock_quantity": 5, "price_cents": 100}]
    rule = [{"id": 1, "product_id": 1, "requirement_key": "fruit", "unit_code": "piece", "units_supplied": 1, "verified": False}]
    assert solve([requirement()], p, rule)["solver_status"] == "INFEASIBLE"
    assert solve([{**requirement(), "mandatory": False}], p, rule)["solver_status"] == "OPTIMAL"


def test_unknown_solver_status_is_not_reported_as_infeasible(monkeypatch):
    from ortools.sat.python import cp_model
    from zhigou.domain.task_planner import solve
    monkeypatch.setattr(cp_model.CpSolver, "solve", lambda self, model: cp_model.UNKNOWN)
    answer = solve([requirement()], [], [])
    assert answer["solver_status"] == "UNKNOWN" and answer["total_cents"] is None
    assert answer["budget_counterfactual"] is None
