"""将缺失的跟团线路和对应的向量写入 Milvus，保留已有记录。"""

import json
from datetime import date, timedelta
import os
import sys
import requests
from pymilvus import connections, Collection, CollectionSchema, FieldSchema, DataType, utility

# 将项目根目录加入 Python 路径，以便导入配置
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

# ==================== Qwen Embedding API ====================
# 使用 DashScope 的 text-embedding-v3 模型生成向量
# 返回 1024 维向量
from config import Config
conf = Config()


def get_embedding(text: str) -> list:
    """
    调用 Qwen Embedding API 生成文本向量

    参数：
        text (str): 需要生成向量的文本

    返回值：
        list: 1024 维向量
    """
    headers = {
        "Authorization": f"Bearer {conf.embedding_api_key}",
        "Content-Type": "application/json"
    }
    payload = {
        "model": "text-embedding-v3",
        "input": [text],
        "dimensions": conf.embedding_dim
    }
    response = requests.post(conf.embedding_url, headers=headers, json=payload, timeout=30)
    response.raise_for_status()
    vector = response.json()["data"][0]["embedding"]
    if len(vector) != conf.embedding_dim:
        raise ValueError("向量维度与配置不一致")
    return vector


# ==================== 旅游团数据 ====================
TOUR_GROUPS = [
    # ========== 云南 ==========
    {
        "tour_id": "YN005",
        "tour_name": "梅里雪山日出摄影4日游",
        "city": "丽江",
        "days": 4,
        "price": 2299.00,
        "total_seats": 14,
        "remaining_seats": 6,
        "agency": "滇西行旅",
        "rating": 4.8,
        "highlights": "丽江出发，经香格里拉前往飞来寺观景台，清晨看雪山日出，拍摄日照金山，观景效果视天气而定"
    },
    {
        "tour_id": "YN001",
        "tour_name": "云南丽江大理双飞6日游",
        "city": "丽江",
        "days": 6,
        "price": 3280.00,
        "total_seats": 30,
        "remaining_seats": 12,
        "agency": "云南青旅",
        "rating": 4.8,
        "highlights": "含往返机票，全程四星酒店，玉龙雪山+大理古城+洱海环湖+束河古镇，纯玩无购物，赠送丽江千古情演出"
    },
    {
        "tour_id": "YN002",
        "tour_name": "香格里拉秘境5日游",
        "city": "丽江",
        "days": 5,
        "price": 2680.00,
        "total_seats": 25,
        "remaining_seats": 8,
        "agency": "携程旅游",
        "rating": 4.7,
        "highlights": "虎跳峡徒步+普达措国家公园+松赞林寺+梅里雪山日照金山，藏式特色餐食，含氧气瓶和高原保险"
    },
    {
        "tour_id": "YN003",
        "tour_name": "西双版纳热带雨林4日游",
        "city": "西双版纳",
        "days": 4,
        "price": 2180.00,
        "total_seats": 35,
        "remaining_seats": 20,
        "agency": "途牛旅游",
        "rating": 4.6,
        "highlights": "中科院热带植物园+野象谷+曼听公园+傣族园泼水节，住热带雨林主题酒店，含傣族特色餐"
    },
    {
        "tour_id": "YN004",
        "tour_name": "昆明石林+抚仙湖3日游",
        "city": "昆明",
        "days": 3,
        "price": 1280.00,
        "total_seats": 40,
        "remaining_seats": 25,
        "agency": "中国国旅",
        "rating": 4.5,
        "highlights": "世界自然遗产石林+抚仙湖环湖+滇池喂海鸥，含昆明市区接送，品尝过桥米线"
    },

    # ========== 四川 ==========
    {
        "tour_id": "SC001",
        "tour_name": "九寨沟黄龙双飞5日游",
        "city": "成都",
        "days": 5,
        "price": 2980.00,
        "total_seats": 30,
        "remaining_seats": 10,
        "agency": "四川青旅",
        "rating": 4.9,
        "highlights": "含往返机票，九寨沟全天游览+黄龙五彩池+藏羌风情晚会，全程四星酒店，赠送氧气瓶和高原保险"
    },
    {
        "tour_id": "SC002",
        "tour_name": "稻城亚丁深度7日游",
        "city": "成都",
        "days": 7,
        "price": 3880.00,
        "total_seats": 20,
        "remaining_seats": 6,
        "agency": "马蜂窝旅行",
        "rating": 4.9,
        "highlights": "蓝色星球最后一片净土，稻城亚丁三神山+牛奶海+五色海+新都桥摄影天堂，越野车出行，含专业高山向导"
    },
    {
        "tour_id": "SC003",
        "tour_name": "成都美食文化3日游",
        "city": "成都",
        "days": 3,
        "price": 980.00,
        "total_seats": 45,
        "remaining_seats": 30,
        "agency": "春秋旅游",
        "rating": 4.7,
        "highlights": "宽窄巷子+锦里+大熊猫基地+都江堰+青城山，全程美食打卡（火锅、串串、担担面、龙抄手），含市区接送"
    },
    {
        "tour_id": "SC004",
        "tour_name": "峨眉山乐山2日游",
        "city": "成都",
        "days": 2,
        "price": 680.00,
        "total_seats": 50,
        "remaining_seats": 35,
        "agency": "携程旅游",
        "rating": 4.6,
        "highlights": "金顶云海+乐山大佛+峨眉山猴区，含索道票，住山顶酒店可看日出，品尝峨眉山素斋"
    },

    # ========== 北京 ==========
    {
        "tour_id": "BJ001",
        "tour_name": "北京经典5日游",
        "city": "北京",
        "days": 5,
        "price": 2580.00,
        "total_seats": 35,
        "remaining_seats": 15,
        "agency": "北京国旅",
        "rating": 4.8,
        "highlights": "故宫+天安门+长城+颐和园+天坛+鸟巢水立方，含故宫讲解器，登长城，住三环内四星酒店，含全聚德烤鸭"
    },
    {
        "tour_id": "BJ002",
        "tour_name": "北京环球影城+故宫4日游",
        "city": "北京",
        "days": 4,
        "price": 3180.00,
        "total_seats": 25,
        "remaining_seats": 8,
        "agency": "中青旅",
        "rating": 4.9,
        "highlights": "环球影城全天通票+故宫深度讲解+恭王府+什刹海，适合亲子游，含环球影城快速通行证"
    },
    {
        "tour_id": "BJ003",
        "tour_name": "北京胡同文化体验2日游",
        "city": "北京",
        "days": 2,
        "price": 780.00,
        "total_seats": 30,
        "remaining_seats": 18,
        "agency": "马蜂窝旅行",
        "rating": 4.7,
        "highlights": "南锣鼓巷+胡同自行车游+老北京炸酱面制作体验+京剧欣赏+三里屯夜游，住胡同四合院客栈"
    },

    # ========== 上海 ==========
    {
        "tour_id": "SH001",
        "tour_name": "上海迪士尼+外滩3日游",
        "city": "上海",
        "days": 3,
        "price": 2280.00,
        "total_seats": 30,
        "remaining_seats": 10,
        "agency": "上海青旅",
        "rating": 4.8,
        "highlights": "迪士尼全天畅玩含快速票+外滩夜景+豫园+东方明珠+田子坊，住迪士尼主题酒店一晚"
    },
    {
        "tour_id": "SH002",
        "tour_name": "上海+苏州+杭州5日游",
        "city": "上海",
        "days": 5,
        "price": 2980.00,
        "total_seats": 30,
        "remaining_seats": 12,
        "agency": "春秋旅游",
        "rating": 4.7,
        "highlights": "外滩+苏州园林+拙政园+杭州西湖+灵隐寺+乌镇水乡，含高铁票，全程四星酒店，品西湖醋鱼和松鼠桂鱼"
    },

    # ========== 海南 ==========
    {
        "tour_id": "HN001",
        "tour_name": "三亚亚龙湾5日度假游",
        "city": "三亚",
        "days": 5,
        "price": 4280.00,
        "total_seats": 25,
        "remaining_seats": 8,
        "agency": "携程旅游",
        "rating": 4.9,
        "highlights": "含往返机票，亚龙湾五星级海景酒店，蜈支洲岛潜水+天涯海角+南山寺+热带天堂森林公园，海鲜大餐"
    },
    {
        "tour_id": "HN002",
        "tour_name": "海口+文昌+琼海4日游",
        "city": "海口",
        "days": 4,
        "price": 1980.00,
        "total_seats": 35,
        "remaining_seats": 22,
        "agency": "海南青旅",
        "rating": 4.5,
        "highlights": "骑楼老街+东郊椰林+博鳌亚洲论坛+万泉河漂流，品尝文昌鸡和海南粉，住海边民宿"
    },

    # ========== 西藏 ==========
    {
        "tour_id": "XZ001",
        "tour_name": "拉萨布达拉宫+纳木错7日游",
        "city": "拉萨",
        "days": 7,
        "price": 5280.00,
        "total_seats": 20,
        "remaining_seats": 5,
        "agency": "西藏青旅",
        "rating": 4.9,
        "highlights": "含往返机票，布达拉宫+大昭寺+八廓街+纳木错+羊卓雍措，全程供氧酒店，含高原反应保险和专业导游"
    },
    {
        "tour_id": "XZ002",
        "tour_name": "珠峰大本营10日探险游",
        "city": "拉萨",
        "days": 10,
        "price": 7880.00,
        "total_seats": 15,
        "remaining_seats": 3,
        "agency": "马蜂窝旅行",
        "rating": 5.0,
        "highlights": "珠峰大本营+绒布寺+珠峰日出+岗巴拉山口+扎什伦布寺，越野车全程，含氧气装备和高山向导，极限挑战"
    },

    # ========== 桂林 ==========
    {
        "tour_id": "GL001",
        "tour_name": "桂林阳朔漓江4日游",
        "city": "桂林",
        "days": 4,
        "price": 1680.00,
        "total_seats": 40,
        "remaining_seats": 25,
        "agency": "桂林国旅",
        "rating": 4.8,
        "highlights": "漓江竹筏漂流+阳朔西街+十里画廊骑行+龙脊梯田+象鼻山，含阳朔啤酒鱼，住江边民宿"
    },
    {
        "tour_id": "GL002",
        "tour_name": "桂林山水精华3日游",
        "city": "桂林",
        "days": 3,
        "price": 1180.00,
        "total_seats": 45,
        "remaining_seats": 30,
        "agency": "携程旅游",
        "rating": 4.6,
        "highlights": "漓江游船+银子岩溶洞+两江四湖夜游+独秀峰，含桂林米粉和啤酒鱼，适合短途出行"
    },

    # ========== 西安 ==========
    {
        "tour_id": "XA001",
        "tour_name": "西安兵马俑+华清池3日游",
        "city": "西安",
        "days": 3,
        "price": 1380.00,
        "total_seats": 40,
        "remaining_seats": 22,
        "agency": "陕西青旅",
        "rating": 4.7,
        "highlights": "兵马俑+华清池+大雁塔+回民街+古城墙骑行+陕西历史博物馆，含肉夹馍和羊肉泡馍美食体验"
    },
    {
        "tour_id": "XA002",
        "tour_name": "西安+华山4日深度游",
        "city": "西安",
        "days": 4,
        "price": 1880.00,
        "total_seats": 30,
        "remaining_seats": 15,
        "agency": "中国国旅",
        "rating": 4.8,
        "highlights": "兵马俑+华山长空栈道+大雁塔北广场音乐喷泉+钟鼓楼，含华山索道和门票，住古城内特色客栈"
    },
    {
        "tour_id": "BJ004",
        "tour_name": "北京科技馆与动物园亲子2日游",
        "city": "北京",
        "days": 2,
        "price": 798,
        "total_seats": 20,
        "remaining_seats": 6,
        "agency": "京华假日",
        "rating": 4.8,
        "highlights": "周末亲子短途旅行，中国科技馆互动实验、北京动物园看大熊猫，含儿童讲解和家庭房"
    },
    {
        "tour_id": "SC005",
        "tour_name": "成都熊猫基地与非遗亲子2日游",
        "city": "成都",
        "days": 2,
        "price": 699,
        "total_seats": 18,
        "remaining_seats": 8,
        "agency": "蜀道旅行",
        "rating": 4.9,
        "highlights": "适合带孩子的短途研学，观察大熊猫，体验蜀绣，逛宽窄巷子，含亲子手工课"
    },
    {
        "tour_id": "CQ001",
        "tour_name": "重庆山城火锅美食3日游",
        "city": "重庆",
        "days": 3,
        "price": 1080,
        "total_seats": 24,
        "remaining_seats": 12,
        "agency": "山城假日",
        "rating": 4.7,
        "highlights": "解放碑小面、磁器口特色小吃、地道重庆火锅，乘长江索道，夜游洪崖洞"
    },
    {
        "tour_id": "HZ001",
        "tour_name": "杭州西湖龙井茶乡2日游",
        "city": "杭州",
        "days": 2,
        "price": 860,
        "total_seats": 16,
        "remaining_seats": 5,
        "agency": "江南慢游",
        "rating": 4.8,
        "highlights": "西湖游船、苏堤漫步、龙井村品茶，轻松慢游，适合长辈"
    },
    {
        "tour_id": "HEB001",
        "tour_name": "哈尔滨冰雪大世界与滑雪4日游",
        "city": "哈尔滨",
        "days": 4,
        "price": 2590,
        "total_seats": 28,
        "remaining_seats": 9,
        "agency": "松江假日",
        "rating": 4.7,
        "highlights": "冬季冰雕夜景、太阳岛雪雕、中央大街俄式建筑、滑雪初体验，含雪具"
    },
    {
        "tour_id": "XM001",
        "tour_name": "厦门鼓浪屿海滨3日游",
        "city": "厦门",
        "days": 3,
        "price": 1199,
        "total_seats": 22,
        "remaining_seats": 7,
        "agency": "鹭岛旅行",
        "rating": 4.6,
        "highlights": "鼓浪屿建筑摄影、环岛路骑行、沙坡尾散步，品尝沙茶面和海鲜"
    },
    {
        "tour_id": "GZ001",
        "tour_name": "广州早茶与岭南文化2日游",
        "city": "广州",
        "days": 2,
        "price": 780,
        "total_seats": 20,
        "remaining_seats": 11,
        "agency": "南粤假日",
        "rating": 4.8,
        "highlights": "老字号广式早茶、陈家祠木雕、沙面老街、珠江夜游，适合周末美食之旅"
    },
    {
        "tour_id": "NJ001",
        "tour_name": "南京六朝古都历史3日游",
        "city": "南京",
        "days": 3,
        "price": 1260,
        "total_seats": 25,
        "remaining_seats": 13,
        "agency": "金陵行旅",
        "rating": 4.7,
        "highlights": "南京博物院、明城墙、中山陵、夫子庙秦淮河夜景，含历史讲解"
    },
    {
        "tour_id": "DL001",
        "tour_name": "大理洱海苍山摄影3日游",
        "city": "大理",
        "days": 3,
        "price": 1499,
        "total_seats": 12,
        "remaining_seats": 4,
        "agency": "风花旅行",
        "rating": 4.9,
        "highlights": "洱海日出、苍山雪景、喜洲白族民居、双廊日落，摄影小团，含旅拍"
    },
]


# ==================== Milvus 初始化 ====================
MILVUS_HOST = conf.milvus_host
MILVUS_PORT = conf.milvus_port
COLLECTION_NAME = conf.tour_group_collection
DIMENSION = conf.embedding_dim


def create_tour_group_collection():
    """创建或复用旅游团集合，保留已有数据。"""
    connections.connect(host=MILVUS_HOST, port=MILVUS_PORT, timeout=10)
    if utility.has_collection(COLLECTION_NAME):
        collection = Collection(COLLECTION_NAME)
        collection.load()
        return collection

    fields = [
        FieldSchema(name="tour_id", dtype=DataType.VARCHAR, max_length=20, is_primary=True),
        FieldSchema(name="tour_name", dtype=DataType.VARCHAR, max_length=200),
        FieldSchema(name="city", dtype=DataType.VARCHAR, max_length=50),
        FieldSchema(name="days", dtype=DataType.INT64),
        FieldSchema(name="price", dtype=DataType.FLOAT),
        FieldSchema(name="total_seats", dtype=DataType.INT64),
        FieldSchema(name="remaining_seats", dtype=DataType.INT64),
        FieldSchema(name="agency", dtype=DataType.VARCHAR, max_length=100),
        FieldSchema(name="rating", dtype=DataType.FLOAT),
        FieldSchema(name="departure_dates", dtype=DataType.VARCHAR, max_length=200),
        FieldSchema(name="highlights", dtype=DataType.VARCHAR, max_length=1000),
        FieldSchema(name="embedding", dtype=DataType.FLOAT_VECTOR, dim=DIMENSION),
    ]

    schema = CollectionSchema(fields, description="旅游团信息表（RAG 向量检索）")
    collection = Collection(COLLECTION_NAME, schema)
    print(f"集合 {COLLECTION_NAME} 创建成功")

    # 创建向量索引
    index_params = {
        "index_type": "IVF_FLAT",
        "metric_type": "COSINE",
        "params": {"nlist": 64}
    }
    collection.create_index(field_name="embedding", index_params=index_params)
    print("向量索引创建成功 (IVF_FLAT, COSINE)")

    return collection


def insert_tour_groups(collection):
    """
    将旅游团数据生成向量后插入 Milvus
    """
    ids = [group["tour_id"] for group in TOUR_GROUPS]
    if len(set(ids)) != len(ids):
        raise ValueError("模拟线路编号重复")
    collection.load()
    existing = collection.query(
        expr=f"tour_id in {json.dumps(ids)}", output_fields=["tour_id"],
        consistency_level="Strong",
    )
    existing_ids = {row["tour_id"] for row in existing}
    today = date.today()
    rows = []
    for i, group in enumerate(TOUR_GROUPS):
        if group["tour_id"] in existing_ids:
            continue
        dates = [(today + timedelta(days=3 + i % 7 + 7 * week)).isoformat()
                 for week in range(4)]
        text = f"{group['city']} {group['tour_name']} {group['highlights']}"
        rows.append({
            **group,
            "departure_dates": json.dumps(dates),
            "embedding": get_embedding(text),
        })

    if rows:
        collection.insert(rows)
        collection.flush()
    print(f"新增 {len(rows)} 条，跳过已有线路 {len(existing_ids)} 条")


def test_search(collection):
    """
    测试语义搜索：用自然语言查询旅游团
    """
    # 测试查询
    test_queries = [
        "我想去一个有雪山的地方，最好能看日出",
        "适合亲子游的短途旅行",
        "美食之旅，想吃火锅和特色小吃",
        "海边度假，潜水看珊瑚",
        "文化古迹，想看兵马俑和古城墙",
    ]

    print("\n=== 语义搜索测试 ===")
    for query in test_queries:
        print(f"\n查询: {query}")
        query_embedding = get_embedding(query)

        collection.load()
        results = collection.search(
            data=[query_embedding],
            anns_field="embedding",
            param={"metric_type": "COSINE", "params": {"nprobe": 10}},
            limit=2,
            output_fields=["tour_id", "tour_name", "city", "days", "price", "rating", "agency", "highlights"]
        )

        for hits in results:
            for hit in hits:
                print(f"  [{hit.entity.get('tour_id')}] {hit.entity.get('tour_name')} "
                      f"- {hit.entity.get('city')} {hit.entity.get('days')}天 "
                      f"¥{hit.entity.get('price')} 评分{hit.entity.get('rating')} "
                      f"距离: {hit.distance:.4f}")


if __name__ == '__main__':
    collection = create_tour_group_collection()
    insert_tour_groups(collection)
    test_search(collection)
