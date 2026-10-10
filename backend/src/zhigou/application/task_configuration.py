"""Merchant-maintained, sourced supply/identity/navigation data; never infer unknown units."""
import json
import math
from zhigou.domain.task_inputs import TaskError, canonical, integer, text, boolean, unit, DEVICE_LABELS
from zhigou.domain.task_navigation import NavigationModel
from zhigou.domain.store_map import get_saved_layout, locate_product


class TaskConfigurationService:
    def __init__(self, database):
        self.db = database

    @staticmethod
    def begin_configuration(c, data):
        if data is None:
            c.execute("BEGIN")  # Return configuration contents and their revision from one snapshot.
        if data is not None:
            c.execute("BEGIN IMMEDIATE")
            expected = integer(data.get("expected_configuration_revision"), "expected_configuration_revision", 0, 2**53-1)
            actual = c.execute("SELECT revision FROM task_configuration_revision WHERE id=1").fetchone()[0]
            if expected != actual:
                raise TaskError("配置已由其他会话更新，请重新读取并合并草稿", "STALE_CONFIGURATION", 409)

    @staticmethod
    def configuration_result(c, data, result):
        if data is not None:
            c.execute("UPDATE task_configuration_revision SET revision=revision+1 WHERE id=1")
        result["configuration_revision"] = c.execute("SELECT revision FROM task_configuration_revision WHERE id=1").fetchone()[0]
        return result

    @staticmethod
    def product(c, pid):
        row = c.execute("SELECT p.*,a.shelf_id FROM products p LEFT JOIN product_shelf_assignments a ON a.product_id=p.id WHERE p.id=?", (pid,)).fetchone()
        if row is None:
            raise TaskError("商品不存在", "PRODUCT_NOT_FOUND", 404)
        return dict(row)

    @staticmethod
    def verification(data):
        verified = boolean(data.get("verified", False), "verified")
        source = text(data.get("verification_source"), "verification_source", 500, not verified)
        return {"verified": verified, "verification_source": source}

    def profile(self, pid, data=None):
        with self.db._connect() as c:
            self.begin_configuration(c, data)
            self.product(c, pid)
            if data is not None:
                p = data.get("profile")
                if not isinstance(p, dict):
                    raise TaskError("profile 必须为对象")
                profile = {"brand": text(p.get("brand"), "brand", 100, True), "specification": text(p.get("specification"), "specification", 200, True),
                    "package_quantity": None if p.get("package_quantity") is None else integer(p["package_quantity"], "package_quantity", 1),
                    "unit_code": None if p.get("unit_code") is None else unit(p["unit_code"]), **self.verification(p)}
                if profile["package_quantity"] is not None and profile["unit_code"] is None:
                    raise TaskError("已知包装量必须有单位", "UNKNOWN_UNIT")
                c.execute("INSERT INTO product_purchase_profiles VALUES(?,?) ON CONFLICT(product_id) DO UPDATE SET payload=excluded.payload", (pid, canonical(profile)))
            row = c.execute("SELECT payload FROM product_purchase_profiles WHERE product_id=?", (pid,)).fetchone()
            return self.configuration_result(c, data, {"profile": json.loads(row[0]) if row else None})

    def bindings(self, pid, data=None):
        with self.db._connect() as c:
            self.begin_configuration(c, data)
            self.product(c, pid)
            if data is not None:
                bindings = data.get("bindings")
                if not isinstance(bindings, list) or len(bindings) > len(DEVICE_LABELS):
                    raise TaskError("bindings 必须为类别关系数组")
                normalized = []
                for b in bindings:
                    if not isinstance(b, dict) or b.get("class_label") not in DEVICE_LABELS:
                        raise TaskError("类别不在既有固件购物类别中")
                    normalized.append((b["class_label"], pid, boolean(b.get("active", True), "active")))
                if len({b[0] for b in normalized}) != len(normalized):
                    raise TaskError("类别重复")
                c.execute("DELETE FROM product_recognition_bindings WHERE product_id=?", (pid,))
                c.executemany("INSERT INTO product_recognition_bindings VALUES(?,?,?)", normalized)
            return self.configuration_result(c, data, {"bindings": [{"class_label": r["class_label"], "active": bool(r["active"])} for r in c.execute("SELECT * FROM product_recognition_bindings WHERE product_id=? ORDER BY class_label", (pid,))]})

    def rules(self, kind, data=None):
        table = "requirement_supply_rules" if kind == "supply" else "product_substitution_rules"
        with self.db._connect() as c:
            self.begin_configuration(c, data)
            if data is not None:
                values = data.get("rules")
                if not isinstance(values, list) or len(values) > 1000:
                    raise TaskError("rules 必须为至多1000项数组")
                normalized, unique = [], set()
                for v in values:
                    if not isinstance(v, dict):
                        raise TaskError("供给/替代规则必须为对象")
                    item = {"requirement_key": text(v.get("requirement_key"), "requirement_key", 64), "unit_code": unit(v.get("unit_code")),
                            "units_supplied": integer(v.get("units_supplied"), "units_supplied", 1), **self.verification(v)}
                    if kind == "supply":
                        pid = integer(v.get("product_id"), "product_id", 1, 2**31-1)
                        self.product(c, pid)
                        item.update(product_id=pid, title=text(v.get("title", item["requirement_key"]), "title", 100))
                        key = pid, item["requirement_key"], item["unit_code"]
                    else:
                        source = integer(v.get("source_product_id"), "source_product_id", 1, 2**31-1)
                        target = integer(v.get("target_product_id"), "target_product_id", 1, 2**31-1)
                        self.product(c, source)
                        self.product(c, target)
                        if source == target:
                            raise TaskError("替代 SKU 不能与原 SKU 相同")
                        item.update(source_product_id=source, target_product_id=target)
                        key = source, target, item["requirement_key"], item["unit_code"]
                    if key in unique:
                        raise TaskError("规则重复")
                    unique.add(key)
                    normalized.append(item)
                c.execute(f"DELETE FROM {table}")
                for item in normalized:
                    if kind == "supply":
                        c.execute("INSERT INTO requirement_supply_rules(product_id,requirement_key,unit_code,payload) VALUES(?,?,?,?)", (item["product_id"], item["requirement_key"], item["unit_code"], canonical(item)))
                    else:
                        c.execute("INSERT INTO product_substitution_rules(source_product_id,target_product_id,payload) VALUES(?,?,?)", (item["source_product_id"], item["target_product_id"], canonical(item)))
            return self.configuration_result(c, data, {"rules": [{**json.loads(r["payload"]), "id": r["id"]} for r in c.execute(f"SELECT id,payload FROM {table} ORDER BY id")]})

    @staticmethod
    def number(value, name, minimum, maximum):
        if type(value) not in {float, int} or not math.isfinite(value) or not minimum <= value <= maximum:
            raise TaskError(f"{name} 必须为 {minimum}..{maximum} 有限数值")
        return float(value)

    def point(self, p):
        if not isinstance(p, dict):
            raise TaskError("位置必须为 floor_id/x/z 对象")
        return {"floor_id": text(p.get("floor_id"), "floor_id", 100), "x": self.number(p.get("x"), "x", 0, 200), "z": self.number(p.get("z"), "z", 0, 200)}

    def navigation(self, data=None):
        with self.db._connect() as c:
            self.begin_configuration(c, data)
            if data is not None:
                nav = data.get("navigation")
                if not isinstance(nav, dict):
                    raise TaskError("navigation 必须为对象")
                try:
                    layout, revision = get_saved_layout(self.db)
                except (OSError, ValueError):
                    raise TaskError("地图不可用，请先修复门店布局", "NAVIGATION_UNAVAILABLE", 503)
                if integer(nav.get("layout_revision"), "layout_revision", 0, 2**53-1) != revision:
                    raise TaskError("地图版本已变化", "STALE_LAYOUT", 409)
                config = {"layout_revision": revision, **self.verification(nav),
                    "clearance_m": self.number(nav.get("clearance_m", .2), "clearance_m", .05, 2),
                    "grid_size_m": self.number(nav.get("grid_size_m", .25), "grid_size_m", .1, 1),
                    "fixture_rules": [], "pickup_points": [], "connections": []}
                for fid in config:
                    if fid in {"fixture_rules", "pickup_points", "connections"} and (not isinstance(nav.get(fid, []), list) or len(nav.get(fid, [])) > 200):
                        raise TaskError(f"{fid} 必须为至多200项数组")
                fixture_ids = {f["id"] for f in layout.get("fixtures", [])}
                used = set()
                for rule in nav.get("fixture_rules", []):
                    if not isinstance(rule, dict) or rule.get("id") not in fixture_ids or rule["id"] in used:
                        raise TaskError("设施通行配置不存在或重复")
                    used.add(rule["id"])
                    config["fixture_rules"].append({"id": rule["id"], "blocking": boolean(rule.get("blocking"), "blocking")})
                model = NavigationModel(layout, config)
                for floor in layout["floors"]:
                    if math.ceil(floor["width"]/config["grid_size_m"])*math.ceil(floor["depth"]/config["grid_size_m"]) > 100000:
                        raise TaskError("导航网格过密，请增大 grid_size_m（每层最多100000节点）")
                used = set()
                for pickup in nav.get("pickup_points", []):
                    p = self.point(pickup)
                    pid = integer(pickup.get("product_id"), "product_id", 1, 2**31-1)
                    shelf = text(pickup.get("shelf_id"), "shelf_id", 100)
                    product = self.product(c, pid)
                    location = locate_product(product, layout)
                    if pid in used or location["map_shelf_id"] != shelf or location["map_floor_id"] != p["floor_id"]:
                        raise TaskError("取货点须关联商品实际货架、楼层，且商品不得重复")
                    used.add(pid)
                    if not model.valid_point(p):
                        raise TaskError("取货点在阻挡物内部或不足净距")
                    config["pickup_points"].append({**p, "product_id": pid, "shelf_id": shelf})
                used = set()
                for connection in nav.get("connections", []):
                    if not isinstance(connection, dict):
                        raise TaskError("楼层连接必须为对象")
                    identity = text(connection.get("id"), "connection.id", 100)
                    if identity in used:
                        raise TaskError("连接编号重复")
                    used.add(identity)
                    a, b = self.point(connection.get("from")), self.point(connection.get("to"))
                    if not model.valid_point(a) or not model.valid_point(b):
                        raise TaskError("连接端点不是可通行位置")
                    if a["floor_id"] == b["floor_id"]:
                        raise TaskError("楼层连接只允许不同楼层，不能绕过同层障碍")
                    config["connections"].append({"id": identity, "from": a, "to": b, "distance_m": self.number(connection.get("distance_m"), "distance_m", 0, 1000)})
                c.execute("INSERT INTO store_navigation_state VALUES(1,1,?) ON CONFLICT(id) DO UPDATE SET revision=revision+1,payload=excluded.payload", (canonical(config),))
            row = c.execute("SELECT * FROM store_navigation_state WHERE id=1").fetchone()
            return self.configuration_result(c, data, {"navigation": json.loads(row["payload"]) if row else None, "navigation_revision": row["revision"] if row else 0})

    def task_route(self, tasks, uid, tid, data):
        start = self.point(data.get("start"))
        try:
            layout, revision = get_saved_layout(self.db)
        except (OSError, ValueError):
            tasks.detail(uid, tid)
            return {"route": {"status": "unavailable", "floor_id": start["floor_id"], "start_source": "user", "points": [],
                "pickup_points": [], "distance_m": 0., "distance_unit": "m", "unreachable": [], "layout_revision": None,
                "navigation_revision": self.navigation()["navigation_revision"], "warnings": ["地图缺失或校验失败，请手动找货；任务和购物车仍可继续"]}}
        if integer(data.get("expected_layout_revision"), "expected_layout_revision", 0, 2**53-1) != revision:
            raise TaskError("地图版本已变化", "STALE_LAYOUT", 409)
        with self.db._connect() as c:
            task = tasks.get_task(c, tid, uid)
            if "product_ids" in data:
                from zhigou.domain.task_inputs import ids
                product_ids = ids(data["product_ids"], "product_ids")
            else:
                product_ids = [i["product_id"] for i in (task["plan"] or {}).get("items", []) if task["picked"].get(str(i["product_id"]), 0) < i["quantity"]]
            products = {pid: self.product(c, pid) for pid in product_ids}
        nav = self.navigation()
        config = nav["navigation"]
        base = {"floor_id": start["floor_id"], "start_source": "user", "layout_revision": revision, "navigation_revision": nav["navigation_revision"], "distance_unit": "m"}
        if config is None or not config["verified"] or config["layout_revision"] != revision:
            return {"route": {**base, "status": "unavailable", "points": [], "pickup_points": [], "distance_m": 0.,
                              "unreachable": [{"product_id": pid, "reason": "no_verified_navigation"} for pid in product_ids], "warnings": ["通行配置缺失、未核实或布局已变；请按商品货架信息手动找货"]}}
        pickups, missing = [], []
        for pid, product in products.items():
            location = locate_product(product, layout)
            pickup = next((p for p in config["pickup_points"] if p["product_id"] == pid and p["shelf_id"] == location["map_shelf_id"] and p["floor_id"] == location["map_floor_id"]), None)
            if pickup is None:
                missing.append({"product_id": pid, "reason": "no_verified_pickup_point"})
            else:
                pickups.append(pickup)
        result = NavigationModel(layout, config).route(start, pickups)
        result["unreachable"].extend(missing)
        if missing:
            result["status"] = "partial" if result["pickup_points"] else "unavailable"
        if layout.get("is_demo"):
            result["warnings"].append("当前为演示布局，不代表实测门店路径")
        return {"route": {**result, **base}}
