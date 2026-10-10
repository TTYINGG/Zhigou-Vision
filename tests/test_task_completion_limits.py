"""Actual CP-SAT and resource-clock regressions from final review."""
from ortools.sat.python import cp_model


def test_later_unknown_phase_preserves_real_cp_incumbent(monkeypatch):
    from zhigou.domain import task_planner
    clock = iter([0.0, 0.0, 2.999999999])
    monkeypatch.setattr(task_planner, "monotonic", lambda: next(clock))
    model = cp_model.CpModel()
    x = model.new_int_var(1, 2, "x")
    solver, status = task_planner._run(model, [(x, False), (x, False)], max_seconds=3)
    assert status == "FEASIBLE"
    assert solver.value(x) == 1


def test_lexicographic_fixed_objective_preserves_exact_integer_cents():
    from zhigou.domain.task_planner import _run
    model = cp_model.CpModel()
    x = model.new_int_var(1, 1, "one")
    exact = (2**53 + 1)*x
    solver, status = _run(model, [(exact, False), (x, False)])
    assert status == "OPTIMAL"
    assert solver.value(exact) == 2**53 + 1


def test_last_combination_route_deadline_never_claims_complete(monkeypatch):
    from zhigou.application import task_walking
    from zhigou.domain.task_inputs import requirements
    from zhigou.domain.task_navigation import NavigationModel
    req = requirements([{"key": "f", "title": "f", "unit_code": "piece", "required_quantity": 1}])
    products = [{"id": 1, "name": "p", "active": True, "price_cents": 10, "stock_quantity": 1}]
    rules = [{"id": 1, "product_id": 1, "requirement_key": "f", "unit_code": "piece", "units_supplied": 1, "verified": True, "verification_source": "checked"}]
    model = NavigationModel({"floors": [{"id": "f", "width": 10, "depth": 10}]}, {"clearance_m": .2})
    start = {"floor_id": "f", "x": 1, "z": 1}
    pickup = {"product_id": 1, "floor_id": "f", "x": 2, "z": 1}
    clock, calls = {"time": 0.0}, {"routes": 0}
    monkeypatch.setattr(task_walking, "monotonic", lambda: clock["time"])
    original_route = model.route
    def route(*args, **kwargs):
        calls["routes"] += 1
        if calls["routes"] == 1:
            return original_route(*args, **kwargs)  # A fully validated seed must survive.
        clock["time"] = .101
        return {"status": "unavailable", "points": [], "pickup_points": [], "warnings": ["resource limit"]}
    monkeypatch.setattr(model, "route", route)
    result = task_walking.search_walking(req, products, rules, None, [], {}, None, model, start, {1: pickup}, time_limit_ms=100)
    assert result["solver_status"] == "FEASIBLE" and result["walking_search"]["seed_feasible"]
    assert result["walking_search"]["elapsed_ms"] == 101
    assert not result["walking_search"]["search_complete"]
    assert result["walking_search"]["termination_reason"] == "time_limit"
