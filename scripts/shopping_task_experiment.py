"""Offline structured-input evidence; no DB, credentials, devices or claimed user savings.

The oracle enumerates product-unit assignments independently of CP-SAT. It compares
minimum price only; it does not prove route, preference or user-experience effects.
"""
import argparse
import hashlib
import itertools
import json
import math
import platform
import statistics
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter

import ortools
from zhigou.domain import task_inputs, task_planner
from zhigou.domain.task_inputs import integer, boolean, unit, text, requirements
from zhigou.domain.task_planner import solve


def normalize(data):
    if not isinstance(data, dict):
        raise ValueError("Each case must be an object")
    req = requirements(data.get("requirements"))
    products, rules, seen, relations = [], [], set(), set()
    if not isinstance(data.get("products"), list) or len(data["products"]) > 100:
        raise ValueError("products must contain at most 100 entries")
    for p in data["products"]:
        pid = integer(p.get("id"), "product_id", 1, 2**31-1)
        if pid in seen:
            raise ValueError("Duplicate product_id")
        seen.add(pid)
        products.append({"id": pid, "name": text(p.get("name"), "name"),
                         "stock_quantity": integer(p.get("stock_quantity"), "stock_quantity"),
                         "price_cents": integer(p.get("price_cents"), "price_cents", 0, 10**9),
                         "active": boolean(p.get("active"), "active")})
    if not isinstance(data.get("rules"), list) or len(data["rules"]) > 1000:
        raise ValueError("rules must contain at most 1000 entries")
    for index, r in enumerate(data["rules"], 1):
        pid = integer(r.get("product_id"), "product_id", 1, 2**31-1)
        key, code = text(r.get("requirement_key"), "requirement_key", 64), unit(r.get("unit_code"))
        relation = pid, key, code
        if pid not in seen or relation in relations:
            raise ValueError("Rule references absent product or duplicate relation")
        relations.add(relation)
        verified = boolean(r.get("verified"), "verified")
        rules.append({"id": index, "product_id": pid, "requirement_key": key, "unit_code": code,
                      "units_supplied": integer(r.get("units_supplied"), "units_supplied", 1),
                      "verified": verified,
                      "verification_source": text(r.get("verification_source"), "verification_source", 500, not verified)})
    excluded = data.get("excluded_product_ids", [])
    if not isinstance(excluded, list):
        raise ValueError("excluded_product_ids must be a list")
    excluded = [integer(pid, "excluded_product_id", 1, 2**31-1) for pid in excluded]
    fixed = {}
    fixed_input = data.get("fixed_quantities", {})
    if not isinstance(fixed_input, dict):
        raise ValueError("fixed_quantities must be an object")
    for key, qty in fixed_input.items():
        if not isinstance(key, str) or not key.isdecimal():
            raise ValueError("Fixed quantity keys must be decimal product IDs")
        pid = integer(int(key), "fixed_product_id", 1, 2**31-1)
        if str(pid) != key:
            raise ValueError("Fixed quantity keys must be canonical decimal product IDs")
        fixed[pid] = integer(qty, "fixed_quantity")
    budget = data.get("budget_cents")
    if budget is not None:
        budget = integer(budget, "budget_cents", 0, 10**9)
    return {"id": text(data.get("id"), "id", 100), "requirements": req, "products": products,
            "rules": rules, "budget_cents": budget, "excluded_product_ids": excluded, "fixed_quantities": fixed}


def _oracle(case, limit):
    req, products, rules = case["requirements"], case["products"], case["rules"]
    fixed = case["fixed_quantities"]
    product_ids = {p["id"] for p in products}
    if any(pid not in product_ids for pid in fixed):
        return {"status": "INFEASIBLE", "minimum_cents": None, "examined": 0}
    dimensions, choices, estimate = [], [], 1
    for p in products:
        pid = p["id"]
        stock = p["stock_quantity"] if p["active"] and pid not in case["excluded_product_ids"] else 0
        if fixed.get(pid, 0) > stock:
            return {"status": "INFEASIBLE", "minimum_cents": None, "examined": 0}
        edges = []
        for i, r in enumerate(req):
            if r["accepted_product_ids"] and pid not in r["accepted_product_ids"]:
                continue
            if r["locked_product_id"] is not None and r["locked_product_id"] != pid:
                continue
            for rule in rules:
                if (rule["verified"] and rule["product_id"] == pid and rule["requirement_key"] == r["key"]
                        and rule["unit_code"] == r["unit_code"]):
                    edges.append((i, rule["units_supplied"]))
        # Conservative preflight upper bound, before any large list is allocated.
        estimate *= math.comb(stock + len(edges), len(edges))
        if estimate > limit:
            return {"status": "SKIPPED_LIMIT", "minimum_cents": None, "examined": 0}
        dimensions.append((p, edges))
        choices.append(list(_distributions(stock, len(edges))))
    best, examined = None, 0
    for selection in itertools.product(*choices):
        examined += 1
        coverage, cost = [0] * len(req), 0
        for (p, edges), quantities in zip(dimensions, selection):
            sales = max(sum(quantities), fixed.get(p["id"], 0))
            cost += sales * p["price_cents"]
            for (index, supplied), quantity in zip(edges, quantities):
                coverage[index] += supplied * quantity
        if case["budget_cents"] is not None and cost > case["budget_cents"]:
            continue
        if any(r["mandatory"] and coverage[i] < r["required_quantity"] for i, r in enumerate(req)):
            continue
        if best is None or cost < best:
            best = cost
    return {"status": "OPTIMAL" if best is not None else "INFEASIBLE", "minimum_cents": best, "examined": examined}


def _distributions(remaining, dimensions):
    if dimensions == 0:
        yield ()
        return
    for quantity in range(remaining + 1):
        for rest in _distributions(remaining - quantity, dimensions - 1):
            yield (quantity,) + rest


def exhaustive_cost(data, max_combinations=200000):
    integer(max_combinations, "max_combinations", 1, 1000000)
    return _oracle(normalize(data), max_combinations)


def experiment(inputs, repeat=3, max_combinations=200000):
    integer(repeat, "repeat", 1, 20)
    integer(max_combinations, "max_combinations", 1, 1000000)
    if not isinstance(inputs, list) or not 1 <= len(inputs) <= 100:
        raise ValueError("Provide 1..100 cases")
    cases = []
    for raw in inputs:
        case = normalize(raw)
        oracle = _oracle(case, max_combinations)
        timings, answers = [], []
        for _ in range(repeat):
            start = perf_counter()
            answers.append(solve(case["requirements"], case["products"], case["rules"], case["budget_cents"],
                                 case["excluded_product_ids"], case["fixed_quantities"]))
            timings.append(round((perf_counter() - start) * 1000, 4))
        checks = []
        for answer in answers:
            status = answer["solver_status"]
            if status == "OPTIMAL" and oracle["status"] == "OPTIMAL":
                checks.append(answer["total_cents"] == oracle["minimum_cents"])
            elif status == "INFEASIBLE" and oracle["status"] in {"INFEASIBLE", "OPTIMAL"}:
                checks.append(oracle["status"] == "INFEASIBLE")
            elif status == "OPTIMAL" and oracle["status"] == "INFEASIBLE":
                checks.append(False)
            else:
                checks.append(None)
        agreement = False if False in checks else True if all(v is True for v in checks) else None
        cases.append({"id": case["id"], "oracle": oracle, "oracle_agreement": agreement,
                      "solver_statuses": [a["solver_status"] for a in answers],
                      "total_cents": [a["total_cents"] for a in answers], "elapsed_ms": timings,
                      "median_elapsed_ms": statistics.median(timings), "last_result": answers[-1]})
    try:
        revision = subprocess.run(["git", "rev-parse", "HEAD"], cwd=Path(__file__).resolve().parents[1],
                                  capture_output=True, text=True, check=True).stdout.strip()
        dirty = bool(subprocess.run(["git", "status", "--porcelain"], cwd=Path(__file__).resolve().parents[1],
                                   capture_output=True, text=True, check=True).stdout.strip())
    except (OSError, subprocess.CalledProcessError):
        revision, dirty = None, None
    fingerprints = {name: hashlib.sha256(Path(path).read_bytes()).hexdigest() for name, path in
                    {"runner": __file__, "task_planner": task_planner.__file__, "task_inputs": task_inputs.__file__}.items()}
    return {"schema_version": "1.0", "captured_at": datetime.now(timezone.utc).isoformat(),
            "source_commit": revision, "working_tree_dirty": dirty, "source_fingerprints": fingerprints,
            "input_fingerprint": hashlib.sha256(json.dumps(inputs, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
            "python_version": platform.python_version(), "ortools_version": ortools.__version__,
            "data_source": "supplied_structured_inputs_not_field_measurements", "field_acceptance_complete": False,
            "oracle_scope": "minimum_price_shared_sales_unit_assignment_only", "cases": cases}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--max-combinations", type=int, default=200000)
    args = parser.parse_args()
    if args.input.resolve() == args.output.resolve():
        parser.error("Input and output must differ")
    data = json.loads(args.input.read_text(encoding="utf-8"))
    report = experiment(data["cases"], args.repeat, args.max_combinations)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{len(report['cases'])} cases; report: {args.output}")
    return 1 if any(c["oracle_agreement"] is False for c in report["cases"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
