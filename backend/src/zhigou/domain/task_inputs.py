"""Strict task/configuration input boundaries shared by the HTTP and transaction services."""
import json
import re

API_VERSION = "1.0.2"
DEVICE_LABELS = frozenset({"apple", "banana", "orange", "bottle", "cup", "sandwich", "pizza", "donut", "cake", "wine glass", "bowl",
    "broccoli", "carrot", "hot dog", "toothbrush", "book", "cell phone", "laptop", "mouse", "keyboard", "remote", "backpack",
    "handbag", "umbrella", "suitcase", "fork", "knife", "spoon", "scissors", "clock", "sports ball", "teddy bear"})


class TaskError(ValueError):
    def __init__(self, message, code="INVALID_REQUEST", status=400):
        super().__init__(message)
        self.code, self.status = code, status


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def integer(value, name, minimum=0, maximum=10000):
    if type(value) is not int or not minimum <= value <= maximum:
        raise TaskError(f"{name} 必须为 {minimum}..{maximum} 整数")
    return value


def text(value, name, maximum=200, nullable=False):
    if nullable and value is None:
        return None
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= maximum:
        raise TaskError(f"{name} 必须为 1..{maximum} 字符")
    return value.strip()


def boolean(value, name):
    if type(value) is not bool:
        raise TaskError(f"{name} 必须为布尔值")
    return value


def unit(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,31}", value):
        raise TaskError("unit_code 必须为明确的单位代码", "UNKNOWN_UNIT")
    return value


def ids(value, name):
    if not isinstance(value, list) or len(value) > 200:
        raise TaskError(f"{name} 必须为至多200项商品ID数组")
    return sorted(set(integer(v, name, 1, 2**31-1) for v in value))


def requirements(value):
    if not isinstance(value, list) or not 1 <= len(value) <= 24:
        raise TaskError("requirements 必须含1..24项已确认需求")
    result, keys = [], set()
    for r in value:
        if not isinstance(r, dict):
            raise TaskError("需求必须为对象")
        key = text(r.get("key"), "key", 64)
        if key in keys:
            raise TaskError("需求 key 不能重复")
        keys.add(key)
        result.append({"key": key, "title": text(r.get("title", key), "title", 100),
            "required_quantity": integer(r.get("required_quantity"), "required_quantity", 1), "unit_code": unit(r.get("unit_code")),
            "mandatory": boolean(r.get("mandatory", True), "mandatory"), "accepted_product_ids": ids(r.get("accepted_product_ids", []), "accepted_product_ids"),
            "preferred_product_ids": ids(r.get("preferred_product_ids", []), "preferred_product_ids"),
            "locked_product_id": None if r.get("locked_product_id") is None else integer(r["locked_product_id"], "locked_product_id", 1, 2**31-1)})
    return result


def task_input(data):
    budget = data.get("budget_cents")
    return {"purpose": text(data.get("purpose"), "purpose", 500), "budget_cents": None if budget is None else integer(budget, "budget_cents", 0, 10**9),
            "requirements": requirements(data.get("requirements")), "excluded_product_ids": ids(data.get("excluded_product_ids", []), "excluded_product_ids")}
