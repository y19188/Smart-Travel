"""项目配置。系统环境变量优先于项目目录下的 .env。"""

import os
from pathlib import Path

from dotenv import dotenv_values

APP_NAME = "Smart-Travel"

config_dir = Path(__file__).resolve().parent
project_root = config_dir.parent
_local = dotenv_values(config_dir / ".env", interpolate=False)


def _get(key, default=""):
    return os.environ.get(key, _local.get(key) or default)


class Config:
    def __init__(self):
        self.base_url = _get("SV_BASE_URL")
        self.api_key = _get("SV_API_KEY")
        self.model_name = _get("SV_MODEL_NAME")

        self.host = _get("SV_MYSQL_HOST", "127.0.0.1")
        self.user = _get("SV_MYSQL_USER")
        self.password = _get("SV_MYSQL_PASSWORD")
        self.database = _get("SV_MYSQL_DATABASE", "travel_rag")

        self.weather_source = _get("SV_WEATHER_SOURCE", "database")
        self.weather_api_host = _get("SV_WEATHER_API_HOST")
        self.weather_base_url = _get("SV_WEATHER_BASE_URL")
        self.weather_api_key = _get("SV_WEATHER_API_KEY")

        self.milvus_host = _get("SV_MILVUS_HOST", "127.0.0.1")
        self.milvus_port = int(_get("SV_MILVUS_PORT", "19530"))
        self.embedding_url = _get("SV_EMBEDDING_URL")
        self.embedding_api_key = _get("SV_EMBEDDING_API_KEY") or self.api_key

        self.log_file = os.path.join(project_root, "logs", "logs/app.log")
        # 路由：意图和对应的Agent的对应关系
        self.intent = {
            "weather": "WeatherQueryAssistant",
            "flight": "TicketAssistant",
            "train": "TicketAssistant",
            "concert": "TicketAssistant",
            "order": "TicketAssistant",
            "car_rental": "TripAssistant",
            "tour_group": "TripAssistant",
            "insurance": "TripAssistant",
            "trip_order": "TripAssistant",
        }

        self.temperature = 0.1
        self.weather_timezone = "Asia/Shanghai"

        # 天气监控城市列表（城市名 -> 城市代码）
        self.weather_city_codes = {
            "北京": "101010100",
            "成都": "101270101"
        }

        # 天气定时更新调度时间（北京时间）
        self.weather_schedule_time = "01:00"
        self.tour_group_collection = "tour_groups"
        self.embedding_dim = 1024
