import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
UPLOAD_DIR = DATA_DIR / "uploads"
ORIGINAL_DIR = UPLOAD_DIR / "original"
CUTOUT_DIR = UPLOAD_DIR / "cutout"
MODEL_DIR = UPLOAD_DIR / "models"
SAVED_OUTFIT_DIR = UPLOAD_DIR / "outfits"
DB_PATH = DATA_DIR / "wardrobe.db"

for _d in (DATA_DIR, UPLOAD_DIR, ORIGINAL_DIR, CUTOUT_DIR, MODEL_DIR, SAVED_OUTFIT_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# ================= 垃圾回收与临时生成图保留策略 =================
# 未保存到穿搭集的临时 AI 试穿图保留时长（小时，默认 24 小时；已存进穿搭集的永久归档，绝不清理）
TRYON_TMP_TTL_HOURS = max(1, int(os.getenv("TRYON_TMP_TTL_HOURS", "24")))
# 孤儿文件保护宽限期（秒，默认 2 小时，避免误伤正在处理中的上传/建模任务）
ORPHAN_FILE_GRACE_SECONDS = max(600, int(os.getenv("ORPHAN_FILE_GRACE_SECONDS", "7200")))
# 后台定时垃圾回收间隔（秒，默认 30 分钟）
GC_INTERVAL_SECONDS = max(300, int(os.getenv("GC_INTERVAL_SECONDS", "1800")))

# ================= 云端真 3D 建模引擎配置 =================
# 1) 腾讯云 · 混元生 3D (Hunyuan3D 官方 API - TC3-HMAC-SHA256 签名，国内直连)
TENCENT_SECRET_ID = os.getenv("TENCENT_SECRET_ID", "")
TENCENT_SECRET_KEY = os.getenv("TENCENT_SECRET_KEY", "")
TENCENT_HUNYUAN_REGION = os.getenv("TENCENT_HUNYUAN_REGION", "ap-guangzhou")

# 2) Tripo3D 官方 API (v2 OpenAPI，支持单图与多视图)
TRIPO_API_KEY = os.getenv("TRIPO_API_KEY", "")

# 3) 可选自定义混元/第三方 3D HTTP 代理接口
HUNYUAN_3D_API_URL = os.getenv("HUNYUAN_3D_API_URL", "")
HUNYUAN_3D_API_KEY = os.getenv("HUNYUAN_3D_API_KEY", "")

# 4) 本地 RTX 4060 Ti GPU 算力节点（通过内网穿透连到云端时自动优先加速，离线则无感降级）
LOCAL_GPU_WORKER_URL = os.getenv("LOCAL_GPU_WORKER_URL", "").strip().rstrip("/")

# 5) 云端 OpenAI 兼容多图生图模型（如 gpt-image-1.5 / gpt-image-1，支持整套含鞋包一次融合上身，24 小时在线）
AI_TRYON_API_BASE = os.getenv("AI_TRYON_API_BASE", "").strip().rstrip("/")
AI_TRYON_API_KEY = os.getenv("AI_TRYON_API_KEY", "").strip()
AI_TRYON_MODEL = os.getenv("AI_TRYON_MODEL", "gpt-image-1.5").strip() or "gpt-image-1.5"

ALLOWED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
MAX_UPLOAD_MB = 15

CATEGORIES = [
    {"id": "top", "label": "上衣", "slot": "upper_body"},
    {"id": "outer", "label": "外套", "slot": "outer_layer"},
    {"id": "bottom", "label": "下装", "slot": "lower_body"},
    {"id": "dress", "label": "连衣裙", "slot": "full_body"},
    {"id": "shoes", "label": "鞋子", "slot": "feet_pair"},
    {"id": "bag", "label": "包包", "slot": "hand_side"},
    {"id": "accessory", "label": "配饰", "slot": "head_neck"},
]

# 面向“后期 3D 模特换装”的各品类人体标准尺寸与挂点规范（单位：米，面向 +Z，脚底 y=0）
MANNEQUIN_SLOT_SPECS = {
    "top": {
        "slot": "upper_body",
        "slot_label": "上身内搭插槽",
        "target_height": 0.66,
        "target_depth": 0.22,
        "anchor_name": "领口/肩线中心",
        "anchor_offset": [0.0, 1.38, 0.0],
        "facing": "+Z",
    },
    "outer": {
        "slot": "outer_layer",
        "slot_label": "上身外套插槽",
        "target_height": 0.78,
        "target_depth": 0.25,
        "anchor_name": "外套肩线中心",
        "anchor_offset": [0.0, 1.39, 0.01],
        "facing": "+Z",
    },
    "bottom": {
        "slot": "lower_body",
        "slot_label": "下装腰线插槽",
        "target_height": 0.96,
        "target_depth": 0.22,
        "anchor_name": "裤腰中点",
        "anchor_offset": [0.0, 0.96, 0.0],
        "facing": "+Z",
    },
    "dress": {
        "slot": "full_body",
        "slot_label": "全身裙装插槽",
        "target_height": 1.12,
        "target_depth": 0.26,
        "anchor_name": "肩领中点",
        "anchor_offset": [0.0, 1.38, 0.0],
        "facing": "+Z",
    },
    "shoes": {
        "slot": "feet_pair",
        "slot_label": "双脚鞋履插槽（左右自动镜像）",
        "target_length": 0.28,
        "target_width": 0.105,
        "pair_spacing": 0.22,
        "anchor_name": "双脚底中心（y=0贴地）",
        "anchor_offset": [0.0, 0.0, 0.04],
        "facing": "+Z",
    },
    "bag": {
        "slot": "hand_side",
        "slot_label": "侧身包袋挂点",
        "target_height": 0.36,
        "target_depth": 0.14,
        "anchor_name": "手提/肩带挂点",
        "anchor_offset": [0.28, 0.85, 0.02],
        "facing": "+Z",
    },
    "accessory": {
        "slot": "head_neck",
        "slot_label": "头颈配饰插槽",
        "target_height": 0.22,
        "target_depth": 0.20,
        "anchor_name": "头顶/颈部中心",
        "anchor_offset": [0.0, 1.66, 0.0],
        "facing": "+Z",
    },
}

SEASONS = ["春", "夏", "秋", "冬", "四季"]
OCCASIONS = ["日常通勤", "休闲出街", "运动健身", "约会聚会", "居家舒适", "旅行度假"]
