# config.py
import os
from dotenv import load_dotenv
from neo4j import GraphDatabase
from redis import Redis
from redis.connection import ConnectionPool

load_dotenv()


class Config:
    # 应用基础信息
    APP_TITLE = "噬清森AI精准抗感染平台"
    APP_VERSION = "0.8.0-EXP"

    # Neo4j 配置
    NEO4J_URI = os.getenv("NEO4J_URI", "bolt://localhost:7687")
    NEO4J_USER = os.getenv("NEO4J_USER", "neo4j")
    NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD", "")
    NEO4J_DATABASE = os.getenv("NEO4J_DATABASE", "neo4j")

    # DeepSeek 配置（注意：变量名是 DS_*，不是 DEEPSEEK_*）
    DS_API_KEY = os.getenv("DS_API_KEY")
    DS_MODEL = os.getenv("DS_MODEL", "deepseek-chat")
    DS_TEMPERATURE = float(os.getenv("DS_TEMPERATURE", "0.3"))
    DS_MAX_TOKENS = int(os.getenv("DS_MAX_TOKENS", "4096"))
    DS_BASE_URL = os.getenv("DS_BASE_URL", "https://api.deepseek.com/v1")

    # ★ 模型能力判断：deepseek-chat（V3 非思考模式）不支持 thinking 参数；
    #   deepseek-flash / deepseek-reasoner 等支持。统一在 Config 层判断，避免散落各处。
    DS_MODEL_SUPPORTS_THINKING = "chat" not in (os.getenv("DS_MODEL", "deepseek-chat") or "").lower()

    # Redis 配置（v0.8 修正：host 不再叫 REDIS_URL，端口与 README 的 6379 对齐）
    REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
    REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))
    REDIS_PASSWORD = os.getenv("REDIS_PASSWORD")
    REDIS_KEY_PREFIX = os.getenv("REDIS_KEY_PREFIX", "localhost_lyx")
    REDIS_MAXIDLE = int(os.getenv("REDIS_MAXIDLE", "30"))
    REDIS_MINIDLE = int(os.getenv("REDIS_MINIDLE", "10"))
    REDIS_MAXTOTAL = int(os.getenv("REDIS_MAXTOTAL", "5000"))

    # 数据路径
    DATA_DIR = "data"
    CASES_CSV = f"{DATA_DIR}/cases.csv"
    PHAGE_CSV = f"{DATA_DIR}/phage_interactions.csv"

    # ============================================================
    # Schema 与迁移配置
    # ============================================================
    CURRENT_SCHEMA_VERSION = "0.8.0"
    # 生产建议: SCHEMA_AUTO_MIGRATE=false, 手动执行 python migrate.py up
    SCHEMA_AUTO_MIGRATE = os.getenv("SCHEMA_AUTO_MIGRATE", "false").lower() == "true"

    # ============================================================
    # 沙箱标志
    # ============================================================
    SANDBOX_MODE = os.getenv("SANDBOX_MODE", "true").lower() == "true"
    SANDBOX_MOCK_DATA = os.getenv("SANDBOX_MOCK_DATA", "true").lower() == "true"

    # ============================================================
    # Agent 验证开关（v0.8-Agent 批次）
    # ============================================================
    AGENT_VALIDATION_ENABLED = (
        os.getenv("AGENT_VALIDATION_ENABLED", "false").lower() == "true"
    )
    AGENT_TEST_MODEL_ENABLED = (
        os.getenv("AGENT_TEST_MODEL_ENABLED", "false").lower() == "true"
    )
    AGENT_MAX_RETRIES = int(os.getenv("AGENT_MAX_RETRIES", "1"))

    # ============================================================
    # 文件存储预置（v0.8 仍预留，不实现）
    # ============================================================
    FILE_STORAGE_BACKEND = os.getenv("FILE_STORAGE_BACKEND", "local")
    FILE_STORAGE_PATH = os.getenv("FILE_STORAGE_PATH", "./uploads")

    # ============================================================
    # 皮肤 / 外观配置（集中开关：改这里即可换全站默认皮肤）
    #   · SKIN_DEFAULT 也可由环境变量覆盖： APP_SKIN=dark python app.py
    #   · SKINS 增删一项，状态栏的切换按钮会自动同步（id / 名称 / 图标 / 代表色 / 说明）；
    #     每套皮肤的具体配色写在 assets/theme.css 末尾「皮肤包」章节里。
    #   · SKIN_USER_SWITCH=False 时隐藏界面切换器，全站锁定为 SKIN_DEFAULT。
    #   · 用户在界面上的选择保存在浏览器 localStorage，刷新后保持。
    # ============================================================
    SKINS = (
        ("frost",   "晨光磨砂", "bi-sun",           "#E7C9A0", "暖调虚化背景 · 半透明乳白玻璃（默认）"),
        ("crystal", "通透水晶", "bi-droplet",       "#9BD2DC", "冷调雾蓝 · 更高通透度与背景模糊"),
        ("dark",    "深夜玻璃", "bi-moon-stars",    "#1B3440", "深色背景 · 半透明暗玻璃 · 翡翠高亮"),
        ("paper",   "极简素白", "bi-file-earmark",  "#F2F5F4", "浅灰实底 · 近乎实色白卡 · 低模糊，适合投屏与长时阅读"),
    )
    SKIN_IDS = tuple([row[0] for row in SKINS])
    _skin_env = (os.getenv("APP_SKIN") or "frost").strip().lower()
    SKIN_DEFAULT = _skin_env if _skin_env in SKIN_IDS else "frost"
    SKIN_USER_SWITCH = os.getenv("SKIN_USER_SWITCH", "true").lower() == "true"

    # 应用设置
    DEBUG_MODE = os.getenv("DEBUG", "false").lower() == "true"
    PORT = int(os.getenv("PORT", "8501"))
    HOST = os.getenv("HOST", "0.0.0.0")


# ============================================================
# 全局单例：Neo4j 驱动
# ============================================================
_driver = None


def get_driver():
    """获取 Neo4j 驱动（全局单例复用，避免并发打满连接池）"""
    global _driver
    if _driver is None:
        _driver = GraphDatabase.driver(
            Config.NEO4J_URI,
            auth=(Config.NEO4J_USER, Config.NEO4J_PASSWORD)
        )
    return _driver


# ============================================================
# 全局单例：Redis 连接池
# ============================================================
_redis_pool = None


def get_redis_client() -> Redis:
    """获取 Redis 客户端（连接池复用）"""
    global _redis_pool
    if _redis_pool is None:
        _redis_pool = ConnectionPool(
            host=Config.REDIS_HOST,
            port=Config.REDIS_PORT,
            password=Config.REDIS_PASSWORD,
            max_connections=Config.REDIS_MAXTOTAL,
        )
    return Redis(connection_pool=_redis_pool)


config = Config()