"""Evidence runner must independently check shared supply and retain failures."""
import importlib.util
from pathlib import Path


def runner():
    spec = importlib.util.spec_from_file_location("task_experiment", Path(__file__).parents[1] / "scripts/shopping_task_experiment.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def scenario():
    return {"id": "shared", "requirements": [
        {"key": key, "title": key, "unit_code": "piece", "required_quantity": 1,
         "mandatory": True, "accepted_product_ids": [], "preferred_product_ids": [], "locked_product_id": None}
        for key in ("fruit", "snack")],
        "products": [{"id": 1, "name": "fixture", "stock_quantity": 1, "active": True, "price_cents": 100}],
        "rules": [{"id": i, "product_id": 1, "requirement_key": key, "unit_code": "piece",
                   "units_supplied": 1, "verified": True, "verification_source": "synthetic test input"}
                  for i, key in enumerate(("fruit", "snack"), 1)], "budget_cents": None}


def test_independent_oracle_does_not_double_consume_a_package():
    answer = runner().exhaustive_cost(scenario(), 100)
    assert answer == {"status": "INFEASIBLE", "minimum_cents": None, "examined": 3}


def test_runner_reports_actual_solver_and_oracle_without_user_benefit_claims():
    report = runner().experiment([scenario()], repeat=2, max_combinations=100)
    case = report["cases"][0]
    assert report["data_source"] == "supplied_structured_inputs_not_field_measurements"
    assert report["field_acceptance_complete"] is False
    assert case["oracle_agreement"] is True
    assert case["solver_statuses"] == ["INFEASIBLE", "INFEASIBLE"]
    assert len(case["elapsed_ms"]) == 2 and all(t >= 0 for t in case["elapsed_ms"])
    assert "time_saved_percent" not in report
    assert isinstance(report["working_tree_dirty"], bool)
    assert set(report["source_fingerprints"]) == {"runner", "task_planner", "task_inputs"}
    assert all(len(value) == 64 for value in report["source_fingerprints"].values())
    assert len(report["input_fingerprint"]) == 64


def test_unknown_conversion_and_budget_use_actual_constraints():
    m = runner()
    data = scenario()
    data["products"][0]["stock_quantity"] = 2
    data["budget_cents"] = 150
    assert m.exhaustive_cost(data, 100)["status"] == "INFEASIBLE"
    data["budget_cents"] = 200
    assert m.exhaustive_cost(data, 100)["minimum_cents"] == 200
    data["rules"][1]["unit_code"] = "kg"
    assert m.exhaustive_cost(data, 100)["status"] == "INFEASIBLE"


def test_exponential_oracle_is_bounded_before_materializing_large_assignments():
    data = scenario()
    data["products"][0]["stock_quantity"] = 10000
    answer = runner().exhaustive_cost(data, 20)
    assert answer["status"] == "SKIPPED_LIMIT" and answer["examined"] == 0


def test_nonoptimal_solver_must_not_claim_oracle_agreement(monkeypatch):
    m = runner()
    monkeypatch.setattr(m, "solve", lambda *a, **kw: {"solver_status": "UNKNOWN", "total_cents": None,
                      "items": [], "allocations": []})
    case = m.experiment([scenario()], repeat=1, max_combinations=100)["cases"][0]
    assert case["oracle_agreement"] is None
    assert case["solver_statuses"] == ["UNKNOWN"]


def test_fixed_units_exclusion_and_unverified_rules_are_not_ignored_by_oracle():
    m = runner()
    data = scenario()
    data["products"][0]["stock_quantity"] = 3
    data["fixed_quantities"] = {"1": 3}
    assert m.exhaustive_cost(data, 100)["minimum_cents"] == 300
    data["excluded_product_ids"] = [1]
    assert m.exhaustive_cost(data, 100)["status"] == "INFEASIBLE"
    data.pop("excluded_product_ids")
    data["rules"][0]["verified"] = False
    assert m.exhaustive_cost(data, 100)["status"] == "INFEASIBLE"


def test_actual_minimum_price_matches_packaged_fixture_inputs():
    import json
    data = json.loads((Path(__file__).parent / "fixtures/shopping-task-experiment.json").read_text(encoding="utf-8"))
    report = runner().experiment(data["cases"], repeat=1, max_combinations=200000)
    assert len(report["cases"]) == 9
    assert all(case["oracle_agreement"] is True for case in report["cases"])


def test_verified_relation_cannot_claim_an_absent_source():
    import pytest
    data = scenario()
    data["rules"][0]["verification_source"] = None
    with pytest.raises(ValueError, match="verification_source"):
        runner().exhaustive_cost(data, 100)


def test_fixed_reference_to_absent_product_matches_solver_even_when_zero():
    data = scenario()
    data["requirements"] = data["requirements"][:1]
    data["fixed_quantities"] = {"999": 0}
    result = runner().experiment([data], repeat=1, max_combinations=100)["cases"][0]
    assert result["oracle"]["status"] == "INFEASIBLE"
    assert result["oracle_agreement"] is True


def test_fixed_id_aliases_cannot_silently_erase_confirmed_quantity():
    import pytest
    data = scenario()
    data["products"][0]["stock_quantity"] = 3
    data["fixed_quantities"] = {"1": 3, "01": 0}
    with pytest.raises(ValueError, match="canonical"):
        runner().exhaustive_cost(data, 100)
