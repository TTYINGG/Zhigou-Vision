"""Persistent local knowledge with Chinese character/bigram BM25 retrieval."""
import math
import re
import hashlib
import json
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
    ("购物与订单流程", "从商品目录选择实际 SKU，核对销售单位与数量后加入购物车。采购任务在结算前重新核对需求覆盖与预算，再创建订单并演示支付。演示支付不会产生真实扣款；支付后仍缺必需需求时任务为部分完成。", "演示操作手册 / 结算"),
    ("清洁采购与缺货说明", "打扫宿舍、居家清洁时可先检查纸巾是否充足。洗洁精、拖把、垃圾袋等用品只有在本店目录中实际在售时才可推荐；目录未收录时请询问商家，不应生成不存在的商品。", "演示采购手册 / 清洁"),
    ("积分与订单核验", "演示购物完成支付后，可在订单记录核验支付状态，并在会员页面查看积分流水。积分兑换以当前礼品所需积分和库存为准，余额不足或缺货时不能兑换。", "演示操作手册 / 会员"),
]

FOOD_SEEDS = [
    ('番茄炒蛋食材清单', '番茄炒蛋、西红柿炒鸡蛋、炒蛋配番茄：基础食材是番茄和鸡蛋。家里没有调味品时再补食用油和食盐；是否放生抽由个人口味决定。先查看已有调味品，不必每次都买整瓶。', '演示食材采购手册 / 家常菜'),
    ('青椒土豆丝与酸辣土豆丝', '土豆丝、酸辣土豆丝、青椒炒土豆：可买土豆和青椒。调味按家中已有食用油、食盐、陈醋补充。需要辣味时自行核对配料；名称相似不代表相同包装与规格。', '演示食材采购手册 / 家常菜'),
    ('番茄鸡蛋汤面', '想吃面条、做番茄鸡蛋面、下班煮一碗汤面：可选择面条、番茄、鸡蛋，喜欢配蔬菜可加菠菜。先确认有适用的锅具，再按照实际人数确认销售数量。', '演示食材采购手册 / 面食'),
    ('蛋炒饭与虾仁炒饭', '蛋炒饭、炒饭、想做虾仁炒饭：可按已有食材补鸡蛋、胡萝卜、洋葱；需要虾仁口味可另选虾仁。家里没有米时补大米，已有米饭不必再买。调味品从已有食用油、生抽中核对。', '演示食材采购手册 / 米饭'),
    ('火锅荤素食材', '涮火锅、朋友吃火锅、火锅食材采购：主食和配菜可选择牛肉片、白菜、生菜、香菇、金针菇、豆腐与火锅底料。按口味选择，不要求全部购买；价格、库存和数量以确认后的实际购物车为准。', '演示食材采购手册 / 火锅'),
    ('蔬菜菌菇火锅搭配', '想准备蔬菜火锅、菌菇火锅、不想选肉类：可以考虑白菜、生菜、香菇、金针菇、豆腐，按需要搭配面条。火锅底料的动物成分和过敏原要看具体标签，不能凭名称保证素食或过敏安全。', '演示食材采购手册 / 火锅'),
    ('蔬菜沙拉备料', '蔬菜沙拉、买沙拉用的菜、清爽口味的蔬菜搭配：可选择生菜、黄瓜、番茄。是否适合生食、如何清洗处理及调味品配料须现场核对；商品清单不是食品安全或营养保证。', '演示食材采购手册 / 蔬菜'),
    ('凉拌黄瓜采购', '凉拌黄瓜、拍黄瓜、想买黄瓜配菜：黄瓜是主要食材，陈醋和食盐按家中存量补充。不要因为资料提到调味品就重复买整瓶；如有明确排除项，以用户要求为准。', '演示食材采购手册 / 蔬菜'),
    ('菌菇豆腐汤', '菌菇汤、香菇豆腐汤、想煮一锅简单的汤：可选择香菇、金针菇和豆腐，根据口味补菠菜。食盐等调味品先检查家中是否已有。份数和包装数量必须由用户确认。', '演示食材采购手册 / 汤品'),
    ('玉米莲藕汤', '玉米汤、莲藕汤、煲汤食材、周末炖一锅汤：可选择玉米、莲藕和胡萝卜。不同销售包装不能按名称自动换算，数量应按实际烹饪安排和商家规格确认。', '演示食材采购手册 / 汤品'),
    ('南瓜粥与燕麦早餐', '南瓜粥、煮粥、燕麦早餐：可按需要选南瓜、大米或燕麦片。若已有主食不必全部补购，可根据口味搭配盒装牛奶或豆浆。配料与储存条件以包装说明为准。', '演示食材采购手册 / 早餐'),
    ('早餐面包与蛋奶组合', '想吃早饭、早餐买什么、早上方便准备：全麦面包、鸡蛋、盒装牛奶、豆浆或酸奶可作为不同备选，水果可选择香蕉。选择自己的组合，不自动认定一份足够一个人。', '演示食材采购手册 / 早餐'),
    ('宿舍没有锅的便携食品', '宿舍没有锅、没有炉灶、不开火、想买便携食物：先看全麦面包、三明治、饼干、酸奶与香蕉的具体包装和食用说明。需按说明烹饪的商品不能当作即食选项。', '演示食材采购手册 / 便携'),
    ('一人食下班简餐', '一个人下班吃饭、一人食、工作日简单晚饭：可从番茄鸡蛋面、速冻饺子或鸡肉饭中选一种方向。需要汤面可补面条、番茄和鸡蛋；有主食时按需要选鸡胸肉、西兰花。用户确认数量与预算。', '演示食材采购手册 / 简餐'),
    ('周末买菜与家庭备料', '周末买菜、买一周的菜、家庭采购：先列计划做的菜，再核对已有大米、食用油、调味品。蔬菜可从土豆、番茄、白菜、胡萝卜和西葫芦中按需要选，不给所有家庭固定数量或储存天数。', '演示食材采购手册 / 买菜'),
    ('鸡肉饭与上班便当', '上班带饭、便当、鸡肉饭：可按已有主食补鸡胸肉、西兰花、胡萝卜和大米。盒饭容器与食品的保存要求分别查看说明，不凭食材名称保证保存时间或营养达标。', '演示食材采购手册 / 便当'),
    ('蒸煮食材选择', '想蒸点食物、简单蒸煮、蒸玉米或南瓜：可考虑玉米、南瓜，也可按实际做法选择鸡蛋。确认现有锅具适用，食用方式与处理方法以具体商品说明为准。', '演示食材采购手册 / 蒸煮'),
    ('烧烤与烤蔬菜备料', '烧烤、烤蔬菜、露营准备烧烤食材：可选择玉米、茄子、金针菇、青椒，按需要选牛肉片或鸡胸肉。肉类与其他食材的处理和储存要求须另外核对，数量按参加者确认。', '演示食材采购手册 / 户外'),
    ('水果拼盘与下午茶', '水果拼盘、水果沙拉、办公室下午茶：可在苹果、香蕉、橙子、葡萄、草莓、梨和桃子中按口味选。不是每次都要买全部水果；按当前库存选在售 SKU，并核对实际包装。', '演示食材采购手册 / 水果'),
    ('观影与看球分享零食', '看电影吃什么、追剧零食、看球准备吃的：可以选择袋装薯片、饼干、海苔或混合坚果，配瓶装饮料。预算有限时先选一两种，具体过敏原和口味看包装标签。', '演示食材采购手册 / 零食'),
    ('郊游便携食物补充', '短途郊游、外出准备吃的、路上不方便烹饪：可从三明治、全麦面包、饼干、苹果或香蕉中挑选，按需要补矿泉水。食品是否适合行程温度与时长由包装储存要求决定。', '演示食材采购手册 / 出行'),
    ('聚餐主食与配菜', '朋友聚餐、准备一桌饭、家常聚餐：先确认主食是大米、面条还是速冻饺子，再选番茄、鸡蛋、土豆、西兰花、豆腐等配菜。清单数量并不自动对应就餐人数，请用户确认。', '演示食材采购手册 / 聚餐'),
    ('元宵与汤圆采购', '元宵节、想吃汤圆、购买节日甜食：可查看汤圆的馅料、销售包装与食用说明，饮品按需要选择豆浆或盒装牛奶。不根据名称推测无糖、无麸质或无过敏原。', '演示食材采购手册 / 节日'),
    ('调味品补货清单', '厨房调味品不够、补油盐酱醋、炒菜缺调料：可以分别检查食用油、食盐、生抽、陈醋，火锅另看火锅底料。先查看已有存量与具体用途，再决定要买的 SKU，避免把整套调料当必需项。', '演示食材采购手册 / 调味'),
    ('已有主食只补蔬菜', '家里有米、有面条、只买配菜、不买主食：可考虑番茄、西兰花、胡萝卜、青椒、香菇或豆腐。尊重已有主食与明确排除，不因为场景资料提到主食就添加它们。', '演示食材采购手册 / 补购'),
    ('少量买菜与避免重复采购', '只买一点菜、家里还有食材、减少重复采购：按计划菜式先核对番茄、鸡蛋、土豆、调味品的已有存量。不同商品包装大小未知时，不自动判断整包能做几餐。', '演示食材采购手册 / 补购'),
    ('临时加餐的不同选择', '下午饿了、加餐买什么、课间买点吃的：可从酸奶、香蕉、全麦面包、饼干或混合坚果中按口味挑选。没有逐 SKU 标签时不能保证低糖、低脂或特定营养目标。', '演示食材采购手册 / 加餐'),
    ('不同饮品的选购核对', '早餐喝什么、想换饮品、豆浆还是牛奶：可查询豆浆、盒装牛奶、酸奶和矿泉水的当前目录。含糖量、乳糖与其他配料不能由名称推断，需查看具体包装。', '演示食材采购手册 / 饮品'),
    ('食材缺货后的重新选择', '想做菜但一种食材没货：先查看番茄、鸡蛋、土豆、豆腐等实际库存。相似名称不证明可以等量替换；任务采购需要经核实供给/替代规则和用户接受，导购只提供备选。', '演示食材采购手册 / 缺货'),
    ('预算有限先确认采购目标', '十元做饭、低预算晚餐、便宜一点买菜：先明确要做的菜和必需需求，查看大米、面条、番茄、鸡蛋、土豆的当前售价。要证明预算可行应进入智购任务助手确认数量与单位，不用知识库文字保证金额。', '演示食材采购手册 / 预算'),
    ('蔬菜与冷藏食品的标签信息', '买来的菜怎么保存、食材放哪里、冷藏食品采购：购买生菜、菠菜、豆腐、鸡胸肉、酸奶等商品时，核对包装的储存和食用说明。知识库不提供没有标签依据的固定保质期或温度保证。', '演示食材采购手册 / 标签'),
    ('需求说法与食材名称', '西红柿指常见采购名称番茄，做番茄炒蛋可查看番茄与鸡蛋；蛋炒饭可查看大米、鸡蛋、胡萝卜；菌菇汤可查看香菇、金针菇与豆腐。销售单位与包装仍以具体 SKU 的核实资料为准。', '演示食材采购手册 / 说法'),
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
        if not conn.execute("SELECT 1 FROM knowledge_seed_versions WHERE version=3").fetchone():
            for title, content, source in FOOD_SEEDS:
                if not conn.execute("SELECT 1 FROM knowledge_documents WHERE title=?", (title,)).fetchone():
                    if conn.execute("SELECT count(*) FROM knowledge_documents").fetchone()[0] >= 200:
                        break
                    conn.execute("INSERT INTO knowledge_documents(title,content,source) VALUES(?,?,?)", (title, content, source))
            conn.execute("INSERT INTO knowledge_seed_versions VALUES(3)")
        if not conn.execute("SELECT 1 FROM knowledge_seed_versions WHERE version=4").fetchone():
            # Only replace the untouched retired operation guide; merchant edits and deleted docs stay intact.
            original="无硬件演示可在购物工作台使用商品模拟器，确认购物车后下单，再点击模拟支付成功，查看订单记录。演示支付不会产生真实扣款；模拟器不代表真实摄像头识别结果。"
            replacement=next(d for d in EXTRA_SEEDS if d[0]=='购物与订单流程')
            conn.execute('UPDATE knowledge_documents SET title=?,content=? WHERE title=? AND content=? AND source=?',
                         (replacement[0],replacement[1],'模拟购物与订单流程',original,replacement[2]))
            conn.execute('INSERT INTO knowledge_seed_versions VALUES(4)')

class KnowledgeError(ValueError):
    def __init__(self,message,code,status=409):
        super().__init__(message)
        self.code,self.status=code,status


def document_revision(document):
    return hashlib.sha256(json.dumps({key:document[key] for key in ('title','content','source')},ensure_ascii=False,sort_keys=True).encode()).hexdigest()


def linked_scenarios(connection,document_id):
    if not connection.execute("SELECT 1 FROM sqlite_master WHERE name='knowledge_scenario_configuration'").fetchone():return []
    row=connection.execute('SELECT payload FROM knowledge_scenario_configuration WHERE id=1').fetchone()
    if not row:return []
    return [{k:s[k] for k in ('id','title','active')} for s in json.loads(row['payload']) if document_id in s.get('document_ids',[])]


def check_document_revision(document,expected):
    if expected is not None and expected!=document_revision(document):
        raise KnowledgeError('资料已由另一端修改，请重新读取并合并草稿','STALE_DOCUMENT')


def list_documents(database):
    with database._connect() as conn:
        return [{**dict(row),'revision':document_revision(row),'linked_scenarios':linked_scenarios(conn,row['id'])} for row in conn.execute("SELECT * FROM knowledge_documents ORDER BY id")]

def save_document(database, payload, document_id=None):
    if not isinstance(payload, dict): raise ValueError("请提交资料标题、正文和来源")
    data = {}
    for field, limit in (("title", 120), ("content", 20000), ("source", 200)):
        value = payload.get(field, "本店资料" if field == "source" else "")
        if not isinstance(value, str) or not value.strip() or len(value) > limit:
            raise ValueError(f"{field}不能为空，且最多{limit}字")
        data[field] = value.strip()
    with database._connect() as conn:
        conn.execute('BEGIN IMMEDIATE')
        if document_id is None:
            if conn.execute("SELECT count(*) FROM knowledge_documents").fetchone()[0] >= 200: raise ValueError("演示资料库最多200篇文档")
            document_id = conn.execute("INSERT INTO knowledge_documents(title,content,source) VALUES(:title,:content,:source)", data).lastrowid
        else:
            previous=conn.execute('SELECT * FROM knowledge_documents WHERE id=?',(document_id,)).fetchone()
            if previous is None:raise ValueError('资料不存在，请刷新后重试')
            check_document_revision(previous,payload.get('expected_revision'))
            changed = conn.execute("UPDATE knowledge_documents SET title=:title,content=:content,source=:source,updated_at=CURRENT_TIMESTAMP WHERE id=:id", {**data, "id": document_id}).rowcount
            if not changed: raise ValueError("资料不存在，请刷新后重试")
    return document_id

def delete_document(database, document_id, expected_revision=None):
    with database._connect() as conn:
        conn.execute('BEGIN IMMEDIATE')
        previous=conn.execute('SELECT * FROM knowledge_documents WHERE id=?',(document_id,)).fetchone()
        if previous is None:return False
        check_document_revision(previous,expected_revision)
        links=linked_scenarios(conn,document_id)
        if links:raise KnowledgeError('资料仍关联场景：'+ '、'.join(s['title'] for s in links)+'；请先显式解除关联','DOCUMENT_IN_USE')
        return conn.execute("DELETE FROM knowledge_documents WHERE id=?", (document_id,)).rowcount > 0

def tokens(text):
    result = re.findall(r"[a-z0-9]+", text.lower())
    for word in re.findall(r"[\u4e00-\u9fff]+", text):
        result.extend(word[i:i+2] for i in range(len(word)-1))
    # Generic shopping verbs alone are not evidence that a scenario is relevant.
    noise = {"准备", "采购", "购买", "商品", "食材", "想要", "需要", "用品", "本次", "什么", "哪些", "东西", "可以", "考虑", "选择", "超市", "买点", "一些", "一点", "本店", "推荐"}
    return [token for token in result if token not in noise]

def retrieve(query, documents, limit=5):
    chunks = []
    for doc in documents:
        revision = hashlib.sha256(json.dumps({key: doc[key] for key in ('title', 'content', 'source')}, ensure_ascii=False, sort_keys=True).encode('utf-8')).hexdigest()
        # Fixed character windows with overlap retain nearby qualifiers.
        for start in range(0, len(doc["content"]), 420):
            content = doc["content"][start:start+500]
            chunks.append({"id": f"kb-{doc['id']}-{revision[:12]}-{start//420+1}", "document_id": doc["id"], "title": doc["title"], "source": doc["source"], "text": content,
                           "content_hash": hashlib.sha256(content.encode('utf-8')).hexdigest(), "source_revision": revision,
                           "start_offset": start, "end_offset": start + len(content)})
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
