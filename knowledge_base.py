"""Persistent local knowledge with Chinese character/bigram BM25 retrieval."""
import math
import re
from collections import Counter

SEEDS = [
    ("赶早八的早餐方案", "早八、赶课、通勤、来不及做饭时，可以考虑便携的三明治搭配香蕉。根据人数选择份数，价格和库存以本店当前商品信息为准。", "演示采购手册 / 早餐"),
    ("草地下午茶与野餐", "草地下午茶、郊游、野餐、露营：可准备三明治作为简餐、苹果和香蕉作为水果、瓶装饮料用于分享。外出前确认人数，注意食品标签和储存要求。", "演示采购手册 / 户外"),
    ("生日与庆祝聚会", "生日、庆生、庆功、朋友聚会时，可选蛋糕作为庆祝甜点，披萨作为主食，再搭配饮料和苹果。按参加人数自行调整份数。", "演示采购手册 / 聚会"),
    ("商品定位与购买须知", "商品位置按楼层、区域、货架、货架层数展示，货架层数从下往上计数。价格和库存来自实时商品目录；知识资料中的旧价格不能作为成交价。没有在售库存的商品不列入推荐。", "演示门店说明"),
]

EXTRA_SEEDS = [
    ("宿舍开学与学习用品", "开学、返校、宿舍报到、准备自习时，可按需要选择书本、中性笔、双肩包和时钟。整理资料可以考虑剪刀，日常洗漱可以考虑牙刷。先列出已有用品，避免重复购买。", "演示采购手册 / 校园"),
    ("出差旅行行李清单", "出差、旅行、短途出游时，可准备行李箱或双肩包收纳物品，雨伞应对下雨，牙刷用于洗漱，纸巾用于日常清理，矿泉水用于途中补水。按行程长短选购，不需要同时购买所有箱包。", "演示采购手册 / 出行"),
    ("办公桌与电脑外设", "办公、居家办公、远程会议、整理工位时，可检查鼠标、键盘、笔记本电脑是否缺少，再考虑书本、中性笔和时钟。购买外设前核对接口与设备兼容性，本店不预设具体型号的兼容承诺。", "演示采购手册 / 办公"),
    ("厨房餐具补充", "搬家、布置厨房、添置餐具时，可按就餐人数选择碗、勺子、叉子和餐刀。聚餐需要杯具时可考虑红酒杯。餐具是否适用于微波炉或洗碗机，应以商品包装说明为准。", "演示采购手册 / 厨房"),
    ("家常晚餐的蔬菜搭配", "准备晚餐、下厨、做饭时，可考虑西兰花与胡萝卜作为蔬菜，再根据家里已有食材补齐主食和其他配菜。清单只推荐本店实际在售的商品，不保证涵盖一餐所需的所有食材。", "演示采购手册 / 晚餐"),
    ("观影零食与朋友分享", "追剧、看电影、观影、朋友一起看球赛时，可以考虑袋装薯片、披萨、杯装饮料或瓶装饮料。准备纸巾便于清理，先确认人数与个人口味。", "演示采购手册 / 休闲"),
    ("运动与户外活动", "体育课、球类运动、户外活动时，可按项目选择运动球，使用双肩包收纳物品，准备矿泉水和纸巾。请核对球类规格是否适合活动场地。", "演示采购手册 / 文体"),
    ("雨天通勤随身用品", "雨天、下雨、梅雨季出门通勤时，可选择雨伞，准备纸巾，使用双肩包或手提包装随身物品。箱包是否防水应查看具体商品说明。", "演示采购手册 / 雨天"),
    ("拜访朋友与小礼物", "拜访朋友、探访同学、准备小礼物时，可以考虑玩具熊、书本或蛋糕。先了解收礼人的喜好；食品请核对配料与保存说明。", "演示采购手册 / 礼物"),
    ("下午加餐与便携简餐", "下午加餐、课间休息、临时垫肚子时，可以考虑热狗、甜甜圈或三明治，再按个人需要搭配杯装饮料。请查看食品标签和保质期。", "演示采购手册 / 加餐"),
    ("预算与采购清单规则", "预算有限时先购买必需品，再考虑可选用品。导购清单默认每种商品一个销售单位，显示当前数据库价格的合计，不代表按人数计算的最终采购量。结算以购物车实际数量和金额为准。", "演示门店说明 / 预算"),
    ("食品标签与储存核对", "购买食品时核对包装上的配料、保质期、储存条件和过敏原信息。知识库没有逐个商品的完整标签，不能据此判断无糖、无乳糖或过敏安全性。需要相关条件时请现场核对标签。", "演示门店说明 / 标签"),
    ("地图与库存异常处理", "商品地图可按名称搜索，点击商品查看楼层、区域、货架和层数。未关联位置的商品需由商家配置，不能把推测坐标当作实际位置。缺货或下架商品不应进入采购推荐，库存会随成交更新。", "演示门店说明 / 位置与库存"),
    ("模拟购物与订单流程", "无硬件演示可在购物工作台使用商品模拟器，确认购物车后下单，再点击模拟支付成功，查看订单记录。演示支付不会产生真实扣款；模拟器不代表真实摄像头识别结果。", "演示操作手册 / 结算"),
    ("清洁采购与缺货说明", "打扫宿舍、居家清洁时可先检查纸巾是否充足。洗洁精、拖把、垃圾袋等用品只有在本店目录中实际在售时才可推荐；目录未收录时请询问商家，不应生成不存在的商品。", "演示采购手册 / 清洁"),
    ("积分与订单核验", "演示购物完成支付后，可在订单记录核验支付状态，并在会员页面查看积分流水。积分兑换以当前礼品所需积分和库存为准，余额不足或缺货时不能兑换。", "演示操作手册 / 会员"),
]

def initialize_knowledge(database):
    with database._connect() as conn:
        exists = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='knowledge_documents'").fetchone()
        conn.execute("CREATE TABLE IF NOT EXISTS knowledge_documents (id INTEGER PRIMARY KEY, title TEXT NOT NULL, content TEXT NOT NULL, source TEXT NOT NULL, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)")
        if not exists:
            conn.executemany("INSERT INTO knowledge_documents(title,content,source) VALUES(?,?,?)", SEEDS)
        # Version once: upgrades existing libraries without resurrecting deleted docs.
        conn.execute("CREATE TABLE IF NOT EXISTS knowledge_seed_versions (version INTEGER PRIMARY KEY)")
        if not conn.execute("SELECT 1 FROM knowledge_seed_versions WHERE version=2").fetchone():
            for title, content, source in EXTRA_SEEDS:
                if not conn.execute("SELECT 1 FROM knowledge_documents WHERE title=?", (title,)).fetchone():
                    conn.execute("INSERT INTO knowledge_documents(title,content,source) VALUES(?,?,?)", (title, content, source))
            conn.execute("INSERT INTO knowledge_seed_versions VALUES(2)")

def list_documents(database):
    with database._connect() as conn:
        return [dict(row) for row in conn.execute("SELECT * FROM knowledge_documents ORDER BY id")]

def save_document(database, payload, document_id=None):
    if not isinstance(payload, dict): raise ValueError("请提交资料标题、正文和来源")
    data = {}
    for field, limit in (("title", 120), ("content", 20000), ("source", 200)):
        value = payload.get(field, "本店资料" if field == "source" else "")
        if not isinstance(value, str) or not value.strip() or len(value) > limit:
            raise ValueError(f"{field}不能为空，且最多{limit}字")
        data[field] = value.strip()
    with database._connect() as conn:
        if document_id is None:
            if conn.execute("SELECT count(*) FROM knowledge_documents").fetchone()[0] >= 200: raise ValueError("演示资料库最多200篇文档")
            document_id = conn.execute("INSERT INTO knowledge_documents(title,content,source) VALUES(:title,:content,:source)", data).lastrowid
        else:
            changed = conn.execute("UPDATE knowledge_documents SET title=:title,content=:content,source=:source,updated_at=CURRENT_TIMESTAMP WHERE id=:id", {**data, "id": document_id}).rowcount
            if not changed: raise ValueError("资料不存在，请刷新后重试")
    return document_id

def delete_document(database, document_id):
    with database._connect() as conn:
        return conn.execute("DELETE FROM knowledge_documents WHERE id=?", (document_id,)).rowcount > 0

def tokens(text):
    result = re.findall(r"[a-z0-9]+", text.lower())
    for word in re.findall(r"[\u4e00-\u9fff]+", text):
        result.extend(word[i:i+2] for i in range(len(word)-1))
    return result

def retrieve(query, documents, limit=5):
    chunks = []
    for doc in documents:
        # Fixed character windows with overlap retain nearby qualifiers.
        for start in range(0, len(doc["content"]), 420):
            content = doc["content"][start:start+500]
            chunks.append({"id": f"kb-{doc['id']}-{start//420+1}", "document_id": doc["id"], "title": doc["title"], "source": doc["source"], "text": content})
    if not chunks: return []
    bags = [Counter(tokens(c["title"] + " " + c["text"])) for c in chunks]
    lengths = [sum(b.values()) for b in bags]
    avg = sum(lengths) / len(bags) or 1
    query_tokens = set(tokens(query))
    frequency = Counter(term for bag in bags for term in bag)
    hits = []
    for chunk, bag, length in zip(chunks, bags, lengths):
        score = sum(math.log(1+(len(bags)-frequency[t]+.5)/(frequency[t]+.5))*bag[t]*2.2/(bag[t]+1.2*(.25+.75*length/avg)) for t in query_tokens if bag[t])
        if score > 0: hits.append({**chunk, "score": round(score, 4)})
    ranked = sorted(hits, key=lambda hit: (-hit["score"], hit["id"]))
    # Avoid filling all five slots with weak matches such as “准备” or “用品”.
    return [hit for hit in ranked if hit['score'] >= ranked[0]['score'] * .45][:limit] if ranked else []
