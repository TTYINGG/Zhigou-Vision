"""Map text locations onto a validated, explicitly authored store layout."""

import json
import math
from pathlib import Path
import re


LAYOUT_PATH = Path(__file__).resolve().parents[1] / "resources" / "store_layout.json"


def load_layout(path=LAYOUT_PATH):
    return validate_layout(json.loads(Path(path).read_text(encoding="utf-8")))


def validate_layout(value, *, allow_modules=True):
    import copy
    layout = copy.deepcopy(value)
    def number(value, minimum=0.1, maximum=200):
        return type(value) in (int, float) and math.isfinite(value) and minimum <= value <= maximum
    def text(value, limit=80):
        return isinstance(value, str) and 0 < len(value.strip()) <= limit
    if not isinstance(layout, dict) or not all(number(layout.get(key), 3) for key in ("width", "depth")):
        raise ValueError("超市尺寸须为3至200米")
    if not text(layout.get("name")) or type(layout.get("is_demo")) is not bool:
        raise ValueError("地图名称或演示标识无效")
    layout.setdefault("floors", [{"id": "floor-1", "name": "1楼", "width": layout["width"], "depth": layout["depth"]}])
    if not isinstance(layout["floors"], list) or not 1 <= len(layout["floors"]) <= 20:
        raise ValueError("请保留1至20个楼层")
    floors = {}
    for floor in layout["floors"]:
        if not isinstance(floor, dict) or not all(text(floor.get(key)) for key in ("id", "name")):
            raise ValueError("楼层编号和名称不能为空")
        if floor["id"] in floors:
            raise ValueError("楼层编号不能重复")
        for key in ("width", "depth"):
            floor.setdefault(key, layout[key])
            if not number(floor[key], 3): raise ValueError("楼层尺寸须为3至200米")
        floors[floor["id"]] = floor
    entrance = layout.get("entrance")
    if not isinstance(entrance, dict): raise ValueError("入口配置无效")
    entrance.setdefault("floor_id", layout["floors"][0]["id"])
    if entrance["floor_id"] not in floors: raise ValueError("入口所在楼层不存在")
    for key, dimension in (("x", "width"), ("z", "depth")):
        if not number(entrance.get(key), 0, floors[entrance["floor_id"]][dimension]):
            raise ValueError("入口超出了楼层边界")
    layout.setdefault("walls", [])
    layout.setdefault("fixtures", [])
    if not isinstance(layout.get("shelves"), list) or len(layout["shelves"]) > 200 or not isinstance(layout["walls"], list) or len(layout["walls"]) > 300 or not isinstance(layout["fixtures"], list) or len(layout["fixtures"]) > 150:
        raise ValueError("最多放置200组货架、300段墙体和150个设施")
    ids, labels = set(), set()
    for kind, objects in (("shelf", layout["shelves"]), ("wall", layout["walls"]), ("fixture", layout["fixtures"])):
        for obj in objects:
            if not isinstance(obj, dict) or not all(text(obj.get(key)) for key in ("id", "name")):
                raise ValueError("物体编号和名称不能为空")
            if obj["id"] in ids: raise ValueError("物体编号不能重复")
            ids.add(obj["id"])
            obj.setdefault("floor_id", layout["floors"][0]["id"])
            if obj["floor_id"] not in floors: raise ValueError("物体所在楼层不存在")
            if not all(number(obj.get(key), 0.1) for key in ("width", "depth")) or not number(obj.get("height"), 0.3, 10):
                raise ValueError("物体尺寸无效，高度须为0.3至10米")
            if kind == "shelf":
                obj.setdefault("kind", "standard")
                if obj["kind"] not in {"standard", "double", "fridge", "display"}: raise ValueError("货架类型无效")
                if min(obj["width"], obj["depth"]) < 0.6: raise ValueError("货架长宽至少0.6米")
                if not text(obj.get("zone"), 60) or not text(obj.get("name"), 60): raise ValueError("区域和货架名称须为1至60字")
                label = (obj["zone"].strip(), obj["name"].strip())
                if label in labels: raise ValueError("请使用全店唯一的区域与货架名称组合，方便商品关联")
                labels.add(label)
                if type(obj.get("levels")) is not int or not 1 <= obj["levels"] <= 10: raise ValueError("货架层数必须为1至10")
            if kind == "fixture" and obj.get("kind") not in {"checkout", "service", "basket", "pillar", "freezer", "produce"}:
                raise ValueError("设施类型无效")
            if not all(number(obj.get(k), -200, 200) for k in ("x", "z")): raise ValueError("位置坐标无效")
            obj.setdefault("rotation", 0)
            if not number(obj["rotation"], -36000, 36000): raise ValueError("朝向必须为有效角度")
            obj["rotation"] %= 360
            angle = math.radians(obj["rotation"])
            span_x = abs(obj["width"] * math.cos(angle)) + abs(obj["depth"] * math.sin(angle))
            span_z = abs(obj["width"] * math.sin(angle)) + abs(obj["depth"] * math.cos(angle))
            floor = floors[obj["floor_id"]]
            cx, cz = obj["x"] + obj["width"] / 2, obj["z"] + obj["depth"] / 2
            if cx - span_x/2 < -0.000001 or cz - span_z/2 < -0.000001 or cx + span_x/2 > floor["width"] + .000001 or cz + span_z/2 > floor["depth"] + .000001:
                raise ValueError(f"{obj['name']}旋转后的边缘超出了楼层边界")
            for key, dimension in (("x", "width"), ("z", "depth")):
                if not number(obj.get(key), -200, 200):
                    raise ValueError(f"{obj['name']}超出了{floor['name']}的边界")
            if not isinstance(obj.get("color"), str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", obj["color"]): raise ValueError("物体颜色无效")
    modules = layout.setdefault("modules", [])
    if not isinstance(modules, list) or len(modules) > 20: raise ValueError("模块库最多20个模块")
    if not allow_modules and modules: raise ValueError("模块不能嵌套")
    module_ids = set()
    for module in modules:
        if not isinstance(module, dict) or not text(module.get("id")) or not text(module.get("name")) or module["id"] in module_ids:
            raise ValueError("模块名称、编号无效或重复")
        module_ids.add(module["id"])
        normalized = validate_layout({"name": module["name"], "is_demo": True, "width": module.get("width"), "depth": module.get("depth"), "entrance": {"x": 0, "z": 0}, "shelves": module.get("shelves"), "walls": module.get("walls", []), "fixtures": module.get("fixtures", []), "modules": []}, allow_modules=False)
        if not normalized["shelves"] and not normalized["walls"] and not normalized["fixtures"]: raise ValueError("不能保存空模块")
        module["shelves"], module["walls"], module["fixtures"] = normalized["shelves"], normalized["walls"], normalized["fixtures"]
    layout["version"] = 4
    return layout


class LayoutConflict(ValueError):
    pass


def initialize_layout_store(database):
    with database._connect() as connection:
        connection.execute("CREATE TABLE IF NOT EXISTS store_layout_state (id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL, layout_json TEXT NOT NULL)")
        row = connection.execute("SELECT layout_json FROM store_layout_state WHERE id=1").fetchone()
        layout = validate_layout(json.loads(row["layout_json"])) if row else load_layout()
        _sync_shelves(connection, layout)
        connection.execute("""INSERT OR IGNORE INTO product_shelf_assignments(product_id,shelf_id)
            SELECT p.id,s.id FROM products p JOIN store_shelves s
            ON p.zone=s.zone AND p.shelf=s.name
            WHERE p.zone<>'' AND p.shelf<>''
              AND NOT EXISTS(SELECT 1 FROM product_location_holds h WHERE h.product_id=p.id)""")


def _sync_shelves(connection, layout):
    for shelf in layout["shelves"]:
        connection.execute("""INSERT INTO store_shelves(id,floor_id,zone,name,levels) VALUES(?,?,?,?,?)
            ON CONFLICT(id) DO UPDATE SET floor_id=excluded.floor_id,zone=excluded.zone,
            name=excluded.name,levels=excluded.levels""",
            (shelf["id"], shelf["floor_id"], shelf["zone"], shelf["name"], shelf["levels"]),
        )
    ids = {shelf["id"] for shelf in layout["shelves"]}
    for row in connection.execute("SELECT id FROM store_shelves").fetchall():
        if row["id"] not in ids:
            connection.execute("DELETE FROM store_shelves WHERE id=?", (row["id"],))


def get_saved_layout(database):
    with database._connect() as connection:
        row = connection.execute("SELECT revision, layout_json FROM store_layout_state WHERE id=1").fetchone()
    return (validate_layout(json.loads(row["layout_json"])), row["revision"]) if row else (load_layout(), 0)


def save_layout(database, payload, revision):
    layout = validate_layout(payload)
    if type(revision) is not int or revision < 0: raise ValueError("缺少有效的布局版本，请刷新后重试")
    with database._connect() as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute("SELECT revision, layout_json FROM store_layout_state WHERE id=1").fetchone()
        current_revision = row["revision"] if row else 0
        if current_revision != revision: raise LayoutConflict("布局已被其他窗口修改，请先重新载入，避免覆盖对方的修改")
        old = validate_layout(json.loads(row["layout_json"])) if row else load_layout()
        old_by_label = {(s["zone"].strip(), s["name"].strip()): s for s in old["shelves"]}
        new_by_id = {s["id"]: s for s in layout["shelves"]}
        products = connection.execute("""SELECT p.id,p.name,p.zone,p.shelf,p.level,a.shelf_id
            FROM products p LEFT JOIN product_shelf_assignments a ON a.product_id=p.id""").fetchall()
        updates = []
        for product in products:
            previous = next((s for s in old["shelves"] if s["id"] == product["shelf_id"]), None) if product["shelf_id"] else old_by_label.get((product["zone"].strip(), product["shelf"].strip()))
            if previous is None: continue
            updated = new_by_id.get(previous["id"])
            if updated is None: raise ValueError(f"{previous['name']}仍关联商品“{product['name']}”，请先在商品管理中迁移商品，再删除货架或楼层")
            position = locate_product(dict(product), old)
            if position["map_level"] and position["map_level"] > updated["levels"]:
                raise ValueError(f"{product['name']}在第{position['map_level']}层，不能将该货架减少为{updated['levels']}层")
            updates.append((updated["zone"], updated["name"], product["id"]))
        connection.executemany("UPDATE products SET zone=?, shelf=? WHERE id=?", updates)
        _sync_shelves(connection, layout)
        new_revision = current_revision + 1
        connection.execute("INSERT INTO store_layout_state(id,revision,layout_json) VALUES(1,?,?) ON CONFLICT(id) DO UPDATE SET revision=excluded.revision, layout_json=excluded.layout_json", (new_revision, json.dumps(layout, ensure_ascii=False)))
    return layout, new_revision


def locate_product(product, layout):
    shelf_id = product.get("shelf_id")
    matches = [shelf for shelf in layout["shelves"] if shelf["id"] == shelf_id] if shelf_id else [shelf for shelf in layout["shelves"] if
               shelf["zone"].strip() == product.get("zone", "").strip() and
               shelf["name"].strip() == product.get("shelf", "").strip()]
    if len(matches) != 1:
        return {"map_floor_id": None, "map_floor_name": None, "map_shelf_id": None, "map_level": None, "map_status": "unmapped", "map_message": "该商品尚未关联地图货架，请在商品管理中选择位置。"}
    shelf = matches[0]
    floor_id = shelf.get("floor_id", "floor-1")
    floor_name = next((floor["name"] for floor in layout.get("floors", []) if floor["id"] == floor_id), "1楼")
    raw_level = product.get("level", "").strip()
    match = re.fullmatch(r"(?:第)?([0-9]+|[一二三四五六七八九十])(?:层)?", raw_level)
    number = None
    if match:
        token = match.group(1)
        number = int(token) if token.isdigit() else "一二三四五六七八九十".index(token) + 1
    if number is None or not 1 <= number <= shelf["levels"]:
        return {"map_floor_id": floor_id, "map_floor_name": floor_name, "map_shelf_id": shelf["id"], "map_level": None, "map_status": "shelf_only", "map_message": "已定位货架，商品层数待商家核对。"}
    return {"map_floor_id": floor_id, "map_floor_name": floor_name, "map_shelf_id": shelf["id"], "map_level": number, "map_status": "located", "map_message": f"{floor_name} · {shelf['zone']} · {shelf['name']} · 第{number}层（从下往上）"}


def build_store_map(products, layout=None):
    layout = layout if layout is not None else load_layout()
    return {"layout": layout, "products": [{**product, **locate_product(product, layout)} for product in products if product["active"]]}
