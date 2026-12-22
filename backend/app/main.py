import base64
import gc
import hashlib
import hmac
import io
import json
import os
import random
import secrets
import shutil
import threading
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

os.environ.setdefault("NUMBA_DISABLE_JIT", "1")

from fastapi import BackgroundTasks, Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import (
    AI_TRYON_API_BASE,
    AI_TRYON_API_KEY,
    AI_TRYON_MODEL,
    ALLOWED_IMAGE_EXTS,
    BASE_DIR,
    CATEGORIES,
    CUTOUT_DIR,
    GC_INTERVAL_SECONDS,
    HUNYUAN_3D_API_URL,
    LOCAL_GPU_WORKER_URL,
    MANNEQUIN_SLOT_SPECS,
    MAX_UPLOAD_MB,
    MODEL_DIR,
    OCCASIONS,
    ORIGINAL_DIR,
    ORPHAN_FILE_GRACE_SECONDS,
    SAVED_OUTFIT_DIR,
    SEASONS,
    TENCENT_SECRET_ID,
    TENCENT_SECRET_KEY,
    TRIPO_API_KEY,
    TRYON_TMP_TTL_HOURS,
    UPLOAD_DIR,
)
from app.database import db_session, init_db
from app.schemas import (
    AIProviderCreate,
    AIProviderProbeRequest,
    AIProviderUpdate,
    GarmentUpdate,
    OutfitCreate,
    OutfitUpdate,
    TryOnRequest,
    UserProfileUpdate,
    WearLogCreate,
    WebAdminLoginRequest,
)
from app.services.demo_seeder import seed_demo_data_if_empty
from app.services.image_processor import HAS_REMBG, remove_background_and_center, save_cutout_png
from app.services.model_3d import generate_local_sculpted_glb, run_cloud_or_hd_3d_job

import numpy as np
from PIL import Image

AVATAR_DIR = UPLOAD_DIR / "avatars"
AVATAR_DIR.mkdir(parents=True, exist_ok=True)
TRYON_MODEL_DIR = UPLOAD_DIR / "tryon_models"
TRYON_MODEL_DIR.mkdir(parents=True, exist_ok=True)
TRYON_OUT_DIR = UPLOAD_DIR / "tryon"
TRYON_OUT_DIR.mkdir(parents=True, exist_ok=True)
WEAR_LAYER_DIR = UPLOAD_DIR / "wear_layers"
WEAR_LAYER_DIR.mkdir(parents=True, exist_ok=True)

_HANG_TOP_CACHE: Dict[str, tuple] = {}


def _measure_hang_top_ratio(cutout_url: str) -> float:
    """精确测量抠图 PNG 中衣领/肩线在画布中的纵向占比 (0~0.42)，用于衣柜挂衣严丝合缝贴合衣架。"""
    if not cutout_url:
        return 0.10
    fname = Path(cutout_url).name
    fpath = CUTOUT_DIR / fname
    if not fpath.is_file():
        return 0.10
    try:
        mtime = fpath.stat().st_mtime_ns
        cached = _HANG_TOP_CACHE.get(fname)
        if cached and cached[0] == mtime:
            return cached[1]
        with Image.open(fpath) as im:
            rgba = im.convert("RGBA")
            # 缩小到 128x128 测量即可，耗时 < 0.8ms
            small = rgba.resize((128, 128), Image.Resampling.BILINEAR)
            alpha = np.asarray(small, dtype=np.uint8)[:, :, 3]
        h, w = alpha.shape
        mask = alpha > 48
        # 1. 中央领肩区域 (30%~70%) 首个有效不透明行（衣领顶缘）
        center = mask[:, int(w * 0.30) : int(w * 0.70)]
        center_hits = np.where(center.sum(axis=1) >= max(3, int(center.shape[1] * 0.06)))[0]
        if len(center_hits) == 0:
            any_hits = np.where(mask.any(axis=1))[0]
            ratio = float(any_hits[0]) / h if len(any_hits) else 0.10
        else:
            y_collar = float(center_hits[0]) / h
            # 2. 实际双肩展开行（单行不透明像素占画布宽 >= 24%，避免连帽衫帽子或立领拉高过多）
            shoulder_hits = np.where(mask.sum(axis=1) >= int(w * 0.24))[0]
            y_shoulder = float(shoulder_hits[0]) / h if len(shoulder_hits) else y_collar
            # 限制肩线与领口差值不超过 0.08，兼顾立领/帽衫与圆领T恤
            y_shoulder = min(y_shoulder, y_collar + 0.08)
            ratio = 0.55 * y_collar + 0.45 * y_shoulder
        ratio = round(max(0.02, min(0.42, ratio)), 4)
        _HANG_TOP_CACHE[fname] = (mtime, ratio)
        return ratio
    except Exception:
        return 0.10

PROXY_SECRET = os.getenv("WARDROBE_PROXY_SECRET", "").strip()
OWNER_OPENID = os.getenv("WARDROBE_OWNER_OPENID", "").strip()

_UPLOAD_ROOT_RESOLVED = UPLOAD_DIR.resolve()
_TRYON_MODEL_RESOLVED = TRYON_MODEL_DIR.resolve()
_GC_STOP_EVENT = threading.Event()
_GC_LOCK = threading.Lock()


def _resolve_upload_rel(rel_url: str) -> Optional[Path]:
    """安全解析 /uploads/... 相对路径为 UPLOAD_DIR 内的绝对路径，杜绝路径穿越。"""
    if not rel_url or not isinstance(rel_url, str):
        return None
    clean = rel_url.split("?")[0].strip()
    if not clean.startswith("/uploads/"):
        return None
    sub = clean[len("/uploads/"):].lstrip("/")
    if not sub:
        return None
    try:
        target = (_UPLOAD_ROOT_RESOLVED / sub).resolve()
        target.relative_to(_UPLOAD_ROOT_RESOLVED)
        return target
    except Exception:
        return None


def _is_protected_upload(path: Path) -> bool:
    """预设无脸模特底图目录与 demo_* 示例素材永久保护，绝不删除。"""
    try:
        res = path.resolve()
        if res == _TRYON_MODEL_RESOLVED or _TRYON_MODEL_RESOLVED in res.parents:
            return True
    except Exception:
        return True
    if path.name.startswith("demo_"):
        return True
    return False


def _collect_referenced_upload_paths(conn) -> Set[Path]:
    """从数据库汇总所有仍被引用的文件白名单（衣物、已保存穿搭封面、用户头像、现存衣物穿戴层）。"""
    refs: Set[Path] = set()
    for row in conn.execute(
        "SELECT id, original_url, cutout_url, back_original_url, back_cutout_url, model_3d_url FROM garments"
    ).fetchall():
        for col in ("original_url", "cutout_url", "back_original_url", "back_cutout_url", "model_3d_url"):
            p = _resolve_upload_rel(row[col])
            if p:
                refs.add(p)
        gid = row["id"]
        for mtype in ("male", "female"):
            refs.add((WEAR_LAYER_DIR / f"g{gid}_{mtype}.png").resolve())

    for row in conn.execute("SELECT cover_url FROM outfits WHERE cover_url IS NOT NULL AND cover_url != ''").fetchall():
        p = _resolve_upload_rel(row["cover_url"])
        if p:
            refs.add(p)

    for row in conn.execute("SELECT avatar_url FROM users WHERE avatar_url IS NOT NULL AND avatar_url != ''").fetchall():
        p = _resolve_upload_rel(row["avatar_url"])
        if p:
            refs.add(p)
    return refs


def _safe_unlink_urls(urls: List[str], extra_paths: Optional[List[Path]] = None) -> int:
    """在数据库确认无任何引用后，安全删除旧文件并清理尺寸缓存。"""
    candidates: List[Path] = []
    for u in urls:
        p = _resolve_upload_rel(u)
        if p:
            candidates.append(p)
    if extra_paths:
        for p in extra_paths:
            try:
                rp = p.resolve()
                rp.relative_to(_UPLOAD_ROOT_RESOLVED)
                candidates.append(rp)
            except Exception:
                continue
    if not candidates:
        return 0
    with db_session() as conn:
        refs = _collect_referenced_upload_paths(conn)
    deleted = 0
    for p in set(candidates):
        if p in refs or _is_protected_upload(p):
            continue
        try:
            if p.is_file():
                p.unlink()
                deleted += 1
                _HANG_TOP_CACHE.pop(p.name, None)
        except Exception:
            pass
    return deleted


def _archive_outfit_cover(cover_url: str) -> str:
    """将临时试穿图（/uploads/tryon/...）原子归档到永久目录（/uploads/outfits/...），避免被 24 小时临时图清理。"""
    clean = (cover_url or "").split("?")[0].strip()
    if not clean or not clean.startswith("/uploads/"):
        return ""
    if clean.startswith("/uploads/outfits/"):
        src = _resolve_upload_rel(clean)
        return clean if (src and src.is_file()) else ""
    src = _resolve_upload_rel(clean)
    if not src or not src.is_file():
        return ""
    if clean.startswith("/uploads/tryon/"):
        ext = src.suffix.lower() if src.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp") else ".jpg"
        dst_name = f"outfit_{uuid.uuid4().hex[:12]}{ext}"
        dst_path = SAVED_OUTFIT_DIR / dst_name
        tmp_path = SAVED_OUTFIT_DIR / f".tmp_{dst_name}"
        try:
            shutil.copy2(src, tmp_path)
            os.replace(tmp_path, dst_path)
            return f"/uploads/outfits/{dst_name}"
        except Exception:
            try:
                if tmp_path.exists():
                    tmp_path.unlink()
            except Exception:
                pass
            return clean
    return clean


def _migrate_saved_outfit_covers() -> int:
    """启动时将历史已保存穿搭里仍指向 /uploads/tryon/ 的封面平滑迁移到永久目录 /uploads/outfits/。"""
    migrated = 0
    with db_session() as conn:
        rows = conn.execute(
            "SELECT id, cover_url FROM outfits WHERE cover_url LIKE '/uploads/tryon/%'"
        ).fetchall()
        for row in rows:
            archived = _archive_outfit_cover(row["cover_url"])
            if archived and archived.startswith("/uploads/outfits/"):
                conn.execute("UPDATE outfits SET cover_url = ? WHERE id = ?", (archived, row["id"]))
                migrated += 1
    return migrated


def _prune_job_dict(store: Dict[str, Dict[str, Any]], now_ts: float, done_ttl: int = 1800, running_ttl: int = 5400) -> int:
    stale_keys = []
    for k, v in list(store.items()):
        ts = float(v.get("created_at") or 0)
        status = v.get("status")
        age = now_ts - ts if ts > 0 else running_ttl + 1
        if status in ("done", "error", "ready") and age > done_ttl:
            stale_keys.append(k)
        elif age > running_ttl:
            stale_keys.append(k)
    for k in stale_keys:
        store.pop(k, None)
    return len(stale_keys)


def run_storage_and_memory_gc(orphan_grace_seconds: Optional[int] = None) -> Dict[str, Any]:
    """统一执行内存任务回收 + 超过 24 小时未保存试穿临时图清理 + 孤儿僵尸文件清理（绝不碰已保存数据）。"""
    with _GC_LOCK:
        now_ts = time.time()
        jobs_pruned = 0
        for store_name in ("_UPLOAD_JOBS", "_IRON_JOBS", "_TRYON_JOBS", "_BAKE_JOBS"):
            store = globals().get(store_name)
            if isinstance(store, dict):
                jobs_pruned += _prune_job_dict(store, now_ts)

        if len(_HANG_TOP_CACHE) > 500:
            for k in list(_HANG_TOP_CACHE.keys())[:-350]:
                _HANG_TOP_CACHE.pop(k, None)

        with db_session() as conn:
            refs = _collect_referenced_upload_paths(conn)

        tryon_ttl_sec = TRYON_TMP_TTL_HOURS * 3600
        grace_sec = ORPHAN_FILE_GRACE_SECONDS if orphan_grace_seconds is None else max(60, int(orphan_grace_seconds))

        tryon_deleted = 0
        orphans_deleted = 0
        freed_bytes = 0

        # 1) 清理超过 24 小时且未被任何穿搭保存引用的临时 AI 生成试穿图
        if TRYON_OUT_DIR.is_dir():
            for fp in TRYON_OUT_DIR.iterdir():
                if not fp.is_file() or fp.name.startswith("."):
                    continue
                rp = fp.resolve()
                if rp in refs or _is_protected_upload(rp):
                    continue
                try:
                    st = fp.stat()
                    if (now_ts - st.st_mtime) >= tryon_ttl_sec:
                        size = st.st_size
                        fp.unlink()
                        tryon_deleted += 1
                        freed_bytes += size
                except Exception:
                    pass

        # 2) 清理已被删除/替换但残留在磁盘上的孤儿文件（保留 2 小时宽限，绝不误删正在处理中的任务）
        for scan_dir in (ORIGINAL_DIR, CUTOUT_DIR, MODEL_DIR, AVATAR_DIR, SAVED_OUTFIT_DIR, WEAR_LAYER_DIR):
            if not scan_dir.is_dir():
                continue
            for fp in scan_dir.iterdir():
                if not fp.is_file():
                    continue
                rp = fp.resolve()
                if rp in refs or _is_protected_upload(rp):
                    continue
                try:
                    st = fp.stat()
                    if (now_ts - st.st_mtime) >= grace_sec:
                        size = st.st_size
                        fp.unlink()
                        orphans_deleted += 1
                        freed_bytes += size
                        _HANG_TOP_CACHE.pop(fp.name, None)
                except Exception:
                    pass

        gc.collect()
        return {
            "tryon_ttl_hours": TRYON_TMP_TTL_HOURS,
            "tryon_deleted": tryon_deleted,
            "orphans_deleted": orphans_deleted,
            "jobs_pruned": jobs_pruned,
            "freed_bytes": freed_bytes,
            "freed_mb": round(freed_bytes / (1024 * 1024), 2),
        }


def _gc_background_loop():
    if _GC_STOP_EVENT.wait(45):
        return
    while not _GC_STOP_EVENT.is_set():
        try:
            res = run_storage_and_memory_gc()
            if res["tryon_deleted"] or res["orphans_deleted"] or res["jobs_pruned"]:
                print(f"[GC] cleaned: {res}", flush=True)
        except Exception as exc:
            print(f"[GC] sweep error: {exc}", flush=True)
        if _GC_STOP_EVENT.wait(GC_INTERVAL_SECONDS):
            break


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    seed_demo_data_if_empty()
    try:
        migrated = _migrate_saved_outfit_covers()
        if migrated:
            print(f"[GC] archived {migrated} saved outfit cover(s) to permanent storage", flush=True)
    except Exception as exc:
        print(f"[GC] cover migration warning: {exc}", flush=True)
    _GC_STOP_EVENT.clear()
    threading.Thread(target=_gc_background_loop, name="wardrobe-gc", daemon=True).start()
    try:
        yield
    finally:
        _GC_STOP_EVENT.set()


app = FastAPI(
    title="3D 智能电子衣柜 API (AI Wardrobe 3D)",
    version="2.1.0",
    description="微信多用户独立 3D 衣柜：AI 精抠 + 双面衣物/双脚鞋履 3D 标准化建模 + 自由穿搭",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/uploads", StaticFiles(directory=str(UPLOAD_DIR)), name="uploads")

PREVIEW_DIR = BASE_DIR / "static" / "preview"
PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/preview-static", StaticFiles(directory=str(PREVIEW_DIR)), name="preview-static")


def _ensure_user(openid: str) -> str:
    """自动注册/刷新微信用户档案；配置的 OWNER 或首位注册/登录的用户自动成为管理员并承接 legacy_owner 示例数据"""
    with db_session() as conn:
        row = conn.execute("SELECT openid FROM users WHERE openid = ?", (openid,)).fetchone()
        if not row:
            if OWNER_OPENID:
                is_owner = 1 if openid == OWNER_OPENID else 0
            else:
                has_owner = conn.execute("SELECT 1 FROM users WHERE is_owner = 1 LIMIT 1").fetchone()
                is_owner = 0 if has_owner else 1
            conn.execute(
                "INSERT INTO users (openid, nickname, is_owner) VALUES (?, ?, ?)",
                (openid, "衣柜主人" if is_owner else "微信用户", is_owner),
            )
            # 管理员首次建立时自动承接系统初始化的 legacy_owner 示例数据
            if is_owner and openid != "legacy_owner":
                conn.execute("UPDATE garments SET user_id = ? WHERE user_id = 'legacy_owner'", (openid,))
                conn.execute("UPDATE outfits SET user_id = ? WHERE user_id = 'legacy_owner'", (openid,))
                conn.execute("UPDATE wear_logs SET user_id = ? WHERE user_id = 'legacy_owner'", (openid,))
        else:
            conn.execute(
                "UPDATE users SET last_seen_at = datetime('now', 'localtime') WHERE openid = ?",
                (openid,),
            )
    return openid


def get_current_user_id(request: Request) -> str:
    """从微信云函数代理注入的可信 X-WeChat-OpenID 解析当前用户 ID；开启 PROXY_SECRET 后强制验签防越权"""
    wx_openid = (request.headers.get("X-WeChat-OpenID") or "").strip()
    req_secret = (request.headers.get("X-Wardrobe-Proxy-Secret") or "").strip()

    if PROXY_SECRET:
        if not req_secret or not hmac.compare_digest(req_secret, PROXY_SECRET):
            raise HTTPException(status_code=403, detail="非法的代理身份凭证")
        if not wx_openid:
            raise HTTPException(status_code=401, detail="缺少用户身份标识")
        return _ensure_user(wx_openid)

    if wx_openid:
        return _ensure_user(wx_openid)

    # 仅在未启用 PROXY_SECRET 的本地/单用户直连模式下回落到 OWNER_OPENID 或 legacy_owner
    fallback = OWNER_OPENID or "legacy_owner"
    return _ensure_user(fallback)


def _ensure_default_ai_provider() -> None:
    """若 ai_providers 表为空且环境变量已配置默认生图接口，自动初始化为第 1 条生效供应商"""
    if not AI_TRYON_API_BASE or not AI_TRYON_API_KEY:
        return
    with db_session() as conn:
        cnt = conn.execute("SELECT COUNT(*) FROM ai_providers").fetchone()[0]
        if cnt == 0:
            conn.execute(
                """
                INSERT INTO ai_providers (name, api_base, api_key, model, is_active)
                VALUES (?, ?, ?, ?, 1)
                """,
                ("SUHM 主力生图", AI_TRYON_API_BASE.rstrip("/"), AI_TRYON_API_KEY, AI_TRYON_MODEL or "gpt-image-1.5"),
            )


def _get_active_ai_config() -> tuple:
    """热读取当前生效的云端生图配置 (api_base, api_key, model, provider_name)，0 秒生效无需重启"""
    _ensure_default_ai_provider()
    try:
        with db_session() as conn:
            row = conn.execute(
                "SELECT * FROM ai_providers WHERE is_active = 1 ORDER BY id DESC LIMIT 1"
            ).fetchone()
            if not row:
                row = conn.execute("SELECT * FROM ai_providers ORDER BY id DESC LIMIT 1").fetchone()
            if row:
                return (
                    (row["api_base"] or "").rstrip("/"),
                    (row["api_key"] or "").strip(),
                    (row["model"] or "gpt-image-1.5").strip(),
                    row["name"] or "默认供应商",
                )
    except Exception:
        pass
    return (
        (AI_TRYON_API_BASE or "").rstrip("/"),
        (AI_TRYON_API_KEY or "").strip(),
        (AI_TRYON_MODEL or "gpt-image-1.5").strip(),
        "环境变量默认",
    )


def _mask_key(key: str) -> str:
    k = (key or "").strip()
    if len(k) <= 10:
        return "••••••••"
    return f"{k[:6]}••••{k[-4:]}"


def _require_owner(user_id: str) -> None:
    if OWNER_OPENID and user_id == OWNER_OPENID:
        return
    with db_session() as conn:
        u = conn.execute("SELECT is_owner FROM users WHERE openid = ?", (user_id,)).fetchone()
    if u and u["is_owner"]:
        return
    raise HTTPException(status_code=403, detail="仅服务管理员可访问此配置")


def _row_to_garment(row) -> Dict[str, Any]:
    d = dict(row)
    d["is_favorite"] = bool(d["is_favorite"])
    d["tags_list"] = [t.strip() for t in (d.get("tags") or "").split(",") if t.strip()]
    raw_meta = d.pop("model_3d_meta_json", None) or "{}"
    try:
        meta = json.loads(raw_meta)
    except Exception:
        meta = {}
    spec = MANNEQUIN_SLOT_SPECS.get(d.get("category", "top"), MANNEQUIN_SLOT_SPECS["top"])
    meta.setdefault("mannequin_slot", spec["slot"])
    meta.setdefault("slot_label", spec["slot_label"])
    meta.setdefault("anchor_name", spec["anchor_name"])
    meta.setdefault("facing", spec["facing"])
    meta.setdefault("ready_for_mannequin", True)
    meta.setdefault("has_real_back", bool(d.get("back_cutout_url")))
    meta.setdefault("shoe_pair", d.get("category") == "shoes")
    d["model_3d_meta"] = meta
    d["hang_top_ratio"] = _measure_hang_top_ratio(d.get("cutout_url") or "")
    gid = d.get("id")
    if gid is not None:
        male_p = WEAR_LAYER_DIR / f"g{gid}_male.png"
        female_p = WEAR_LAYER_DIR / f"g{gid}_female.png"
        d["wear_layer_male_url"] = f"/uploads/wear_layers/g{gid}_male.png" if male_p.is_file() else ""
        d["wear_layer_female_url"] = f"/uploads/wear_layers/g{gid}_female.png" if female_p.is_file() else ""
    return d


def _hydrate_outfit(conn, row, user_id: str) -> Dict[str, Any]:
    d = dict(row)
    raw_items = json.loads(d.pop("items_json") or "[]")
    d.pop("avatar_json", None)
    garment_ids = [item["garment_id"] for item in raw_items if "garment_id" in item]
    garment_map: Dict[int, Dict[str, Any]] = {}
    if garment_ids:
        placeholders = ",".join("?" for _ in garment_ids)
        rows = conn.execute(
            f"SELECT * FROM garments WHERE user_id = ? AND id IN ({placeholders})",
            [user_id, *garment_ids],
        ).fetchall()
        garment_map = {r["id"]: _row_to_garment(r) for r in rows}

    hydrated = []
    for item in raw_items:
        g = garment_map.get(item.get("garment_id"))
        if g:
            hydrated.append({**item, "garment": g})
    d["items"] = hydrated
    d["cover_url"] = d.get("cover_url") or ""
    return d


def _validate_image_upload(file: UploadFile, raw_bytes: bytes) -> str:
    ext = Path(file.filename or "photo.png").suffix.lower() or ".jpg"
    if ext not in ALLOWED_IMAGE_EXTS:
        raise HTTPException(status_code=400, detail="仅支持 JPG / PNG / WebP / BMP 图片")
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="上传图片为空")
    if len(raw_bytes) > MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(status_code=400, detail=f"图片不能超过 {MAX_UPLOAD_MB}MB")
    return ext


def _short_uid(openid: str) -> str:
    return hashlib.sha1(openid.encode("utf-8")).hexdigest()[:6].upper()


@app.get("/", include_in_schema=False)
async def preview_home():
    index_file = PREVIEW_DIR / "index.html"
    if index_file.exists():
        return FileResponse(str(index_file))
    return {"message": "AI Wardrobe 3D API is running", "docs": "/docs"}


@app.get("/health")
async def health_check():
    return {
        "status": "ok",
        "version": app.version,
        "cutout_engine": os.getenv("REMBG_MODEL", "birefnet-general-lite") if HAS_REMBG else "local-smart-cutout",
    }


# ======================= 微信多用户档案与示例初始化 =======================

@app.get("/api/me")
async def get_my_profile(user_id: str = Depends(get_current_user_id)):
    with db_session() as conn:
        u = conn.execute("SELECT * FROM users WHERE openid = ?", (user_id,)).fetchone()
        garment_count = conn.execute("SELECT COUNT(*) FROM garments WHERE user_id = ?", (user_id,)).fetchone()[0]
        outfit_count = conn.execute("SELECT COUNT(*) FROM outfits WHERE user_id = ?", (user_id,)).fetchone()[0]
        wear_count = conn.execute("SELECT COUNT(*) FROM wear_logs WHERE user_id = ?", (user_id,)).fetchone()[0]
    d = dict(u) if u else {"openid": user_id, "nickname": "微信用户", "avatar_url": "", "gender": "unisex", "height_cm": 170, "body_type": "standard", "is_owner": 0}
    return {
        "uid_tag": _short_uid(user_id),
        "nickname": d["nickname"],
        "avatar_url": d["avatar_url"],
        "gender": d["gender"],
        "height_cm": d["height_cm"],
        "body_type": d["body_type"],
        "is_owner": bool(d.get("is_owner")),
        "is_registered": bool(d.get("is_registered")),
        "stats": {
            "garment_count": garment_count,
            "outfit_count": outfit_count,
            "wear_log_count": wear_count,
        },
    }


@app.put("/api/me")
async def update_my_profile(payload: UserProfileUpdate, user_id: str = Depends(get_current_user_id)):
    updates: Dict[str, Any] = {}
    if payload.nickname is not None and payload.nickname.strip():
        updates["nickname"] = payload.nickname.strip()[:40]
    if payload.gender in ("male", "female", "unisex"):
        updates["gender"] = payload.gender
    if payload.height_cm is not None:
        updates["height_cm"] = payload.height_cm
    if payload.body_type in ("slim", "standard", "athletic", "relaxed"):
        updates["body_type"] = payload.body_type
    if payload.is_registered is not None:
        updates["is_registered"] = 1 if payload.is_registered else 0

    if payload.avatar_base64:
        try:
            raw = base64.b64decode(payload.avatar_base64, validate=True)
            if len(raw) > 2 * 1024 * 1024:
                raise HTTPException(status_code=400, detail="头像图片过大")
            with Image.open(io.BytesIO(raw)) as im:
                im.load()
                rgb = im.convert("RGB")
                rgb.thumbnail((512, 512), Image.Resampling.LANCZOS)
                fname = f"u_{_short_uid(user_id).lower()}_{uuid.uuid4().hex[:6]}.jpg"
                rgb.save(AVATAR_DIR / fname, format="JPEG", quality=88)
            updates["avatar_url"] = f"/uploads/avatars/{fname}"
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(status_code=400, detail="头像图片格式无效")
    elif payload.avatar_url is not None:
        av = payload.avatar_url.strip()
        if av and not av.startswith(("https://", "http://", "/uploads/avatars/")):
            raise HTTPException(status_code=400, detail="非法的头像地址")
        updates["avatar_url"] = av

    old_avatar_url = ""
    if updates:
        set_sql = ", ".join(f"{k} = ?" for k in updates.keys())
        vals = list(updates.values()) + [user_id]
        with db_session() as conn:
            if "avatar_url" in updates:
                prev = conn.execute("SELECT avatar_url FROM users WHERE openid = ?", (user_id,)).fetchone()
                if prev and prev["avatar_url"] and prev["avatar_url"] != updates["avatar_url"]:
                    old_avatar_url = prev["avatar_url"]
            conn.execute(f"UPDATE users SET {set_sql} WHERE openid = ?", vals)
        if old_avatar_url:
            _safe_unlink_urls([old_avatar_url])

    return await get_my_profile(user_id)


@app.post("/api/me/seed-demo")
async def seed_demo_for_current_user(user_id: str = Depends(get_current_user_id)):
    """给新用户的独立衣柜一键导入 4 件经典示例 3D 单品 + 1 套示例穿搭（复用已生成的示例模型，毫秒完成）"""
    with db_session() as conn:
        existing = conn.execute("SELECT COUNT(*) FROM garments WHERE user_id = ?", (user_id,)).fetchone()[0]
        if existing >= 4:
            return {"seeded": False, "message": "你的衣柜已有单品，无需重复导入"}

        demo_specs = [
            ("极简重磅连帽卫衣", "top", "春秋", "象牙白", "#F3F1EC", "COS", "百搭,极简", "demo_1_top"),
            ("法式双排扣长风衣", "outer", "春秋", "卡其棕", "#B89872", "Massimo Dutti", "通勤,复古", "demo_2_outer"),
            ("复古水洗直筒牛仔裤", "bottom", "四季", "牛仔蓝", "#4E6C94", "Levi's", "经典,出街", "demo_3_bottom"),
            ("德训复古小白鞋", "shoes", "四季", "纯白", "#F7F7F5", "Maison Style", "百搭,轻便", "demo_5_shoes"),
        ]
        created_ids = []
        for name, cat, season, cname, chex, brand, tags, prefix in demo_specs:
            cut_file = CUTOUT_DIR / f"{prefix}.png"
            glb_file = MODEL_DIR / f"{prefix}.glb"
            orig_file = ORIGINAL_DIR / f"{prefix}.png"
            if not cut_file.exists() or not glb_file.exists():
                continue
            cur = conn.execute(
                """
                INSERT INTO garments (
                    user_id, name, category, season, color_name, color_hex, brand, tags, notes,
                    original_url, cutout_url, model_3d_url, model_3d_engine,
                    model_3d_status, model_3d_progress, model_3d_message, is_favorite
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ready', 100, '示例 3D 模型已就绪', 1)
                """,
                (
                    user_id,
                    name,
                    cat,
                    season,
                    cname,
                    chex,
                    brand,
                    tags,
                    "新手体验示例单品，可随时删除",
                    f"/uploads/original/{orig_file.name}" if orig_file.exists() else f"/uploads/cutout/{cut_file.name}",
                    f"/uploads/cutout/{cut_file.name}",
                    f"/uploads/models/{glb_file.name}",
                    "local-sculpt",
                ),
            )
            created_ids.append(cur.lastrowid)

        if len(created_ids) >= 3:
            outfit_items = [
                {"garment_id": created_ids[0], "x": 40, "y": 28, "scale": 0.96, "rotation": -2, "z_index": 2},
                {"garment_id": created_ids[1], "x": 66, "y": 34, "scale": 1.02, "rotation": 4, "z_index": 3},
                {"garment_id": created_ids[2], "x": 45, "y": 66, "scale": 1.02, "rotation": 1, "z_index": 1},
            ]
            if len(created_ids) >= 4:
                outfit_items.append({"garment_id": created_ids[3], "x": 68, "y": 81, "scale": 0.78, "rotation": -5, "z_index": 4})
            conn.execute(
                """
                INSERT INTO outfits (user_id, name, occasion, season, bg_style, items_json, notes)
                VALUES (?, '初见极简风衣穿搭', '日常通勤', '春秋', 'studio-cool', ?, '新手体验示例方案')
                """,
                (user_id, json.dumps(outfit_items, ensure_ascii=False)),
            )

    return {"seeded": True, "count": len(created_ids), "message": f"已为你导入 {len(created_ids)} 件 3D 示例单品"}


@app.get("/api/meta")
async def get_meta(user_id: str = Depends(get_current_user_id)):
    with db_session() as conn:
        garment_count = conn.execute("SELECT COUNT(*) FROM garments WHERE user_id = ?", (user_id,)).fetchone()[0]
        outfit_count = conn.execute("SELECT COUNT(*) FROM outfits WHERE user_id = ?", (user_id,)).fetchone()[0]
        wear_count = conn.execute("SELECT COUNT(*) FROM wear_logs WHERE user_id = ?", (user_id,)).fetchone()[0]
        cat_rows = conn.execute(
            "SELECT category, COUNT(*) AS cnt FROM garments WHERE user_id = ? GROUP BY category",
            (user_id,),
        ).fetchall()
    return {
        "categories": CATEGORIES,
        "seasons": SEASONS,
        "occasions": OCCASIONS,
        "mannequin_specs": MANNEQUIN_SLOT_SPECS,
        "user_uid": _short_uid(user_id),
        "capabilities": {
            "cutout_engine": os.getenv("REMBG_MODEL", "birefnet-general-lite") if HAS_REMBG else "local-smart-cutout",
            "local_3d_glb": True,
            "dual_sided_3d": True,
            "shoe_mirror_pair_3d": True,
            "hunyuan_3d_configured": bool((TENCENT_SECRET_ID and TENCENT_SECRET_KEY) or HUNYUAN_3D_API_URL),
            "tripo_3d_configured": bool(TRIPO_API_KEY),
            "xr_frame_ready": True,
            "multi_user": True,
        },
        "stats": {
            "garment_count": garment_count,
            "outfit_count": outfit_count,
            "wear_log_count": wear_count,
            "by_category": {r["category"]: r["cnt"] for r in cat_rows},
        },
    }


@app.get("/api/garments")
async def list_garments(
    category: Optional[str] = Query(default=None),
    season: Optional[str] = Query(default=None),
    keyword: Optional[str] = Query(default=None),
    favorite_only: bool = Query(default=False),
    user_id: str = Depends(get_current_user_id),
):
    clauses = ["user_id = ?"]
    params: List[Any] = [user_id]
    if category and category != "all":
        clauses.append("category = ?")
        params.append(category)
    if season and season != "全部":
        clauses.append("(season = ? OR season = '四季')")
        params.append(season)
    if favorite_only:
        clauses.append("is_favorite = 1")
    if keyword and keyword.strip():
        kw = f"%{keyword.strip()}%"
        clauses.append("(name LIKE ? OR brand LIKE ? OR tags LIKE ? OR color_name LIKE ?)")
        params.extend([kw, kw, kw, kw])

    sql = f"SELECT * FROM garments WHERE {' AND '.join(clauses)} ORDER BY is_favorite DESC, id DESC"
    with db_session() as conn:
        rows = conn.execute(sql, params).fetchall()
    return {"items": [_row_to_garment(r) for r in rows]}


@app.get("/api/garments/{garment_id}")
async def get_garment(garment_id: int, user_id: str = Depends(get_current_user_id)):
    with db_session() as conn:
        row = conn.execute(
            "SELECT * FROM garments WHERE id = ? AND user_id = ?", (garment_id, user_id)
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="衣物不存在")
    return _row_to_garment(row)


@app.post("/api/garments/upload")
async def upload_garment(
    file: UploadFile = File(...),
    back_file: Optional[UploadFile] = File(default=None),
    name: str = Form(default=""),
    category: str = Form(default="top"),
    season: str = Form(default="四季"),
    brand: str = Form(default=""),
    tags: str = Form(default=""),
    notes: str = Form(default=""),
    clean_mode: str = Form(default="smart"),
    enhance_light: str = Form(default="true"),
    user_id: str = Depends(get_current_user_id),
):
    raw_bytes = await file.read()
    ext = _validate_image_upload(file, raw_bytes)
    do_light = str(enhance_light).lower() not in ("false", "0", "no")

    uid = uuid.uuid4().hex[:12]
    orig_filename = f"{uid}{ext}"
    cutout_filename = f"{uid}.png"
    model_filename = f"{uid}.glb"

    orig_path = ORIGINAL_DIR / orig_filename
    cutout_path = CUTOUT_DIR / cutout_filename
    model_path = MODEL_DIR / model_filename
    orig_path.write_bytes(raw_bytes)

    cutout_src = raw_bytes
    eff_clean = clean_mode
    eff_light = do_light
    if category in ("top", "outer", "bottom", "dress") and clean_mode in ("smart_iron", "selfie_flatlay", "iron"):
        ironed = _cloud_iron_flatlay(raw_bytes, category)
        if ironed:
            cutout_src = ironed
            eff_clean = "smart"
            eff_light = False

    cutout_img, info = remove_background_and_center(
        cutout_src, canvas_size=768, category=category, clean_mode=eff_clean, enhance_light=eff_light
    )
    save_cutout_png(cutout_img, cutout_path)

    back_orig_url = ""
    back_cutout_url = ""
    back_cutout_path: Optional[Path] = None
    if back_file is not None and back_file.filename:
        back_bytes = await back_file.read()
        if back_bytes:
            b_ext = _validate_image_upload(back_file, back_bytes)
            b_orig_name = f"{uid}_back{b_ext}"
            b_cut_name = f"{uid}_back.png"
            (ORIGINAL_DIR / b_orig_name).write_bytes(back_bytes)
            back_cut_img, _ = remove_background_and_center(
                back_bytes, canvas_size=768, category=category, clean_mode=clean_mode, enhance_light=do_light
            )
            back_cutout_path = CUTOUT_DIR / b_cut_name
            save_cutout_png(back_cut_img, back_cutout_path)
            back_orig_url = f"/uploads/original/{b_orig_name}"
            back_cutout_url = f"/uploads/cutout/{b_cut_name}"

    mesh_info = generate_local_sculpted_glb(
        cutout_path,
        model_path,
        grid_res=84,
        back_cutout_png_path=back_cutout_path,
        category=category,
    )

    cat_label = next((c["label"] for c in CATEGORIES if c["id"] == category), "单品")
    final_name = name.strip() or f"{info['color_name']}{cat_label}"

    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO garments (
                user_id, name, category, season, color_name, color_hex, brand, tags, notes,
                original_url, cutout_url, back_original_url, back_cutout_url,
                model_3d_url, model_3d_engine, model_3d_status, model_3d_progress,
                model_3d_message, model_3d_meta_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                final_name,
                category,
                season,
                info["color_name"],
                info["color_hex"],
                brand.strip(),
                tags.strip(),
                notes.strip(),
                f"/uploads/original/{orig_filename}",
                f"/uploads/cutout/{cutout_filename}",
                back_orig_url,
                back_cutout_url,
                f"/uploads/models/{model_filename}",
                mesh_info["engine"],
                "ready",
                100,
                "3D 模型已按模特标准归一化就绪",
                json.dumps(mesh_info, ensure_ascii=False),
            ),
        )
        row = conn.execute("SELECT * FROM garments WHERE id = ?", (cur.lastrowid,)).fetchone()

    result = _row_to_garment(row)
    result["processing"] = {**info, **mesh_info}
    # 入库完成后自动在后台静默烘焙奇迹暖暖式 0ms 穿戴图层
    if category in ("top", "outer", "bottom", "dress") and LOCAL_GPU_WORKER_URL:
        threading.Thread(
            target=_trigger_auto_bake_bg,
            args=(result["id"], result["cutout_url"], category),
            daemon=True,
        ).start()
    return result


_UPLOAD_JOBS: Dict[str, Dict[str, Any]] = {}


def _run_upload_job(
    job_id: str,
    user_id: str,
    raw_bytes: bytes,
    ext: str,
    name: str,
    category: str,
    season: str,
    brand: str,
    tags: str,
    notes: str,
    clean_mode: str = "smart",
    enhance_light: bool = True,
):
    try:
        _UPLOAD_JOBS[job_id]["message"] = "正在 AI 精抠去背与去杂物..."
        uid = uuid.uuid4().hex[:12]
        orig_filename = f"{uid}{ext}"
        cutout_filename = f"{uid}.png"
        model_filename = f"{uid}.glb"

        orig_path = ORIGINAL_DIR / orig_filename
        cutout_path = CUTOUT_DIR / cutout_filename
        model_path = MODEL_DIR / model_filename
        orig_path.write_bytes(raw_bytes)

        cutout_src = raw_bytes
        eff_clean = clean_mode
        eff_light = enhance_light
        if category in ("top", "outer", "bottom", "dress") and clean_mode in ("smart_iron", "selfie_flatlay", "iron"):
            _UPLOAD_JOBS[job_id]["message"] = "AI 正在智能熨平摆正衣物..."
            ironed = _cloud_iron_flatlay(raw_bytes, category)
            if ironed:
                cutout_src = ironed
                eff_clean = "smart"
                eff_light = False
                _UPLOAD_JOBS[job_id]["message"] = "熨平完成，正在高精度去背..."

        cutout_img, info = remove_background_and_center(
            cutout_src, canvas_size=768, category=category, clean_mode=eff_clean, enhance_light=eff_light
        )
        save_cutout_png(cutout_img, cutout_path)

        _UPLOAD_JOBS[job_id]["message"] = "正在构建标准 3D 模型..."
        mesh_info = generate_local_sculpted_glb(
            cutout_path,
            model_path,
            grid_res=84,
            back_cutout_png_path=None,
            category=category,
        )

        cat_label = next((c["label"] for c in CATEGORIES if c["id"] == category), "单品")
        final_name = name.strip() or f"{info['color_name']}{cat_label}"

        with db_session() as conn:
            cur = conn.execute(
                """
                INSERT INTO garments (
                    user_id, name, category, season, color_name, color_hex, brand, tags, notes,
                    original_url, cutout_url, back_original_url, back_cutout_url,
                    model_3d_url, model_3d_engine, model_3d_status, model_3d_progress,
                    model_3d_message, model_3d_meta_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    final_name,
                    category,
                    season,
                    info["color_name"],
                    info["color_hex"],
                    brand.strip(),
                    tags.strip(),
                    notes.strip(),
                    f"/uploads/original/{orig_filename}",
                    f"/uploads/cutout/{cutout_filename}",
                    "",
                    "",
                    f"/uploads/models/{model_filename}",
                    mesh_info["engine"],
                    "ready",
                    100,
                    "3D 模型已按模特标准归一化就绪",
                    json.dumps(mesh_info, ensure_ascii=False),
                ),
            )
            row = conn.execute("SELECT * FROM garments WHERE id = ?", (cur.lastrowid,)).fetchone()

        result = _row_to_garment(row)
        result["processing"] = {**info, **mesh_info}
        _UPLOAD_JOBS[job_id] = {"user_id": user_id, "created_at": time.time(), "status": "done", "message": "处理完成", "garment": result}
    except Exception as exc:
        _UPLOAD_JOBS[job_id] = {"user_id": user_id, "created_at": time.time(), "status": "error", "message": str(exc)}


@app.post("/api/garments/upload-async")
async def upload_garment_async(
    file: UploadFile = File(...),
    name: str = Form(default=""),
    category: str = Form(default="top"),
    season: str = Form(default="四季"),
    brand: str = Form(default=""),
    tags: str = Form(default=""),
    notes: str = Form(default=""),
    clean_mode: str = Form(default="smart"),
    enhance_light: str = Form(default="true"),
    user_id: str = Depends(get_current_user_id),
):
    raw_bytes = await file.read()
    ext = _validate_image_upload(file, raw_bytes)
    do_light = str(enhance_light).lower() not in ("false", "0", "no")
    job_id = uuid.uuid4().hex[:16]
    _UPLOAD_JOBS[job_id] = {"user_id": user_id, "created_at": time.time(), "status": "processing", "message": "已收到原图，开始智能去背..."}
    t = threading.Thread(
        target=_run_upload_job,
        args=(job_id, user_id, raw_bytes, ext, name, category, season, brand, tags, notes, clean_mode, do_light),
        daemon=True,
    )
    t.start()
    return {"job_id": job_id, "status": "processing"}


def _run_back_photo_job(job_id: str, user_id: str, garment_id: int, back_bytes: bytes, b_ext: str):
    try:
        with db_session() as conn:
            row = conn.execute(
                "SELECT * FROM garments WHERE id = ? AND user_id = ?", (garment_id, user_id)
            ).fetchone()
        if not row:
            _UPLOAD_JOBS[job_id] = {"user_id": user_id, "created_at": time.time(), "status": "error", "message": "衣物不存在"}
            return
        g = _row_to_garment(row)
        old_urls = [row["back_original_url"], row["back_cutout_url"], row["model_3d_url"]]
        uid = uuid.uuid4().hex[:12]
        b_orig_name = f"{uid}_back{b_ext}"
        b_cut_name = f"{uid}_back.png"
        (ORIGINAL_DIR / b_orig_name).write_bytes(back_bytes)
        back_cut_img, _ = remove_background_and_center(
            back_bytes, canvas_size=768, category=g["category"], clean_mode="smart", enhance_light=True
        )
        back_cutout_path = CUTOUT_DIR / b_cut_name
        save_cutout_png(back_cut_img, back_cutout_path)

        front_cutout_path = CUTOUT_DIR / Path(g["cutout_url"]).name
        new_model_name = f"{uid}_dual.glb"
        new_model_path = MODEL_DIR / new_model_name
        mesh_info = generate_local_sculpted_glb(
            front_cutout_path,
            new_model_path,
            grid_res=84,
            back_cutout_png_path=back_cutout_path,
            category=g["category"],
        )
        with db_session() as conn:
            conn.execute(
                """
                UPDATE garments SET
                  back_original_url = ?, back_cutout_url = ?,
                  model_3d_url = ?, model_3d_engine = ?,
                  model_3d_status = 'ready', model_3d_progress = 100,
                  model_3d_message = '双面纹理 3D 已融合完成',
                  model_3d_meta_json = ?
                WHERE id = ? AND user_id = ?
                """,
                (
                    f"/uploads/original/{b_orig_name}",
                    f"/uploads/cutout/{b_cut_name}",
                    f"/uploads/models/{new_model_name}",
                    mesh_info["engine"],
                    json.dumps(mesh_info, ensure_ascii=False),
                    garment_id,
                    user_id,
                ),
            )
            updated = conn.execute(
                "SELECT * FROM garments WHERE id = ? AND user_id = ?", (garment_id, user_id)
            ).fetchone()
        _safe_unlink_urls(old_urls)
        _UPLOAD_JOBS[job_id] = {
            "user_id": user_id,
            "created_at": time.time(),
            "status": "done",
            "message": "双面 3D 融合完成",
            "garment": _row_to_garment(updated),
        }
    except Exception as exc:
        _UPLOAD_JOBS[job_id] = {"user_id": user_id, "created_at": time.time(), "status": "error", "message": str(exc)}


@app.post("/api/garments/{garment_id}/back-photo-async")
async def upload_garment_back_photo_async(
    garment_id: int,
    file: UploadFile = File(...),
    user_id: str = Depends(get_current_user_id),
):
    back_bytes = await file.read()
    b_ext = _validate_image_upload(file, back_bytes)
    job_id = uuid.uuid4().hex[:16]
    _UPLOAD_JOBS[job_id] = {"user_id": user_id, "created_at": time.time(), "status": "processing", "message": "正在融合双面 3D..."}
    t = threading.Thread(
        target=_run_back_photo_job,
        args=(job_id, user_id, garment_id, back_bytes, b_ext),
        daemon=True,
    )
    t.start()
    return {"job_id": job_id, "status": "processing"}


@app.get("/api/upload-jobs/{job_id}")
async def get_upload_job(job_id: str, user_id: str = Depends(get_current_user_id)):
    job = _UPLOAD_JOBS.get(job_id)
    if not job or job.get("user_id") != user_id:
        raise HTTPException(status_code=404, detail="上传任务不存在")
    return {k: v for k, v in job.items() if k != "user_id"}


@app.post("/api/garments/{garment_id}/back-photo")
async def upload_garment_back_photo(
    garment_id: int,
    file: UploadFile = File(...),
    user_id: str = Depends(get_current_user_id),
):
    with db_session() as conn:
        row = conn.execute(
            "SELECT * FROM garments WHERE id = ? AND user_id = ?", (garment_id, user_id)
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="衣物不存在")

    back_bytes = await file.read()
    b_ext = _validate_image_upload(file, back_bytes)

    front_rel = row["cutout_url"].lstrip("/").replace("uploads/", "", 1)
    front_path = UPLOAD_DIR / front_rel
    if not front_path.exists():
        raise HTTPException(status_code=404, detail="找不到单品正面去背图")

    uid = f"b{garment_id}_{uuid.uuid4().hex[:8]}"
    b_orig_name = f"{uid}{b_ext}"
    b_cut_name = f"{uid}.png"
    new_glb_name = f"dual_{uid}.glb"

    (ORIGINAL_DIR / b_orig_name).write_bytes(back_bytes)
    back_cut_img, _ = remove_background_and_center(
        back_bytes, canvas_size=768, category=row["category"], clean_mode="smart", enhance_light=True
    )
    back_cut_path = CUTOUT_DIR / b_cut_name
    save_cutout_png(back_cut_img, back_cut_path)

    new_glb_path = MODEL_DIR / new_glb_name
    mesh_info = generate_local_sculpted_glb(
        front_path,
        new_glb_path,
        grid_res=88,
        back_cutout_png_path=back_cut_path,
        category=row["category"],
    )

    with db_session() as conn:
        conn.execute(
            """
            UPDATE garments
            SET back_original_url = ?, back_cutout_url = ?,
                model_3d_url = ?, model_3d_engine = ?, model_3d_status = 'ready',
                model_3d_progress = 100, model_3d_message = '已融合真实背面图完成双面 3D 重建',
                model_3d_meta_json = ?, updated_at = datetime('now', 'localtime')
            WHERE id = ? AND user_id = ?
            """,
            (
                f"/uploads/original/{b_orig_name}",
                f"/uploads/cutout/{b_cut_name}",
                f"/uploads/models/{new_glb_name}",
                mesh_info["engine"],
                json.dumps(mesh_info, ensure_ascii=False),
                garment_id,
                user_id,
            ),
        )
        updated = conn.execute(
            "SELECT * FROM garments WHERE id = ? AND user_id = ?", (garment_id, user_id)
        ).fetchone()
    _safe_unlink_urls([row["back_original_url"], row["back_cutout_url"], row["model_3d_url"]])

    return {
        "message": "背面图已融合，双面 3D 模型重建完成",
        "garment": _row_to_garment(updated),
    }


@app.put("/api/garments/{garment_id}")
async def update_garment(
    garment_id: int,
    payload: GarmentUpdate,
    user_id: str = Depends(get_current_user_id),
):
    updates = payload.model_dump(exclude_none=True)
    if not updates:
        return await get_garment(garment_id, user_id)
    if "is_favorite" in updates:
        updates["is_favorite"] = 1 if updates["is_favorite"] else 0

    set_sql = ", ".join(f"{k} = ?" for k in updates.keys()) + ", updated_at = datetime('now', 'localtime')"
    values = list(updates.values()) + [garment_id, user_id]
    with db_session() as conn:
        cur = conn.execute(f"UPDATE garments SET {set_sql} WHERE id = ? AND user_id = ?", values)
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="衣物不存在")
        row = conn.execute(
            "SELECT * FROM garments WHERE id = ? AND user_id = ?", (garment_id, user_id)
        ).fetchone()
    return _row_to_garment(row)


@app.post("/api/garments/{garment_id}/wear")
async def increment_wear_count(garment_id: int, user_id: str = Depends(get_current_user_id)):
    with db_session() as conn:
        cur = conn.execute(
            "UPDATE garments SET wear_count = wear_count + 1, updated_at = datetime('now', 'localtime') WHERE id = ? AND user_id = ?",
            (garment_id, user_id),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="衣物不存在")
        row = conn.execute(
            "SELECT * FROM garments WHERE id = ? AND user_id = ?", (garment_id, user_id)
        ).fetchone()
    return _row_to_garment(row)


async def _execute_async_3d_upgrade(
    garment_id: int,
    user_id: str,
    front_path: Path,
    back_path: Optional[Path],
    category: str,
    preferred_engine: str,
):
    new_model_name = f"hd_{garment_id}_{uuid.uuid4().hex[:6]}.glb"
    new_model_path = MODEL_DIR / new_model_name

    def update_progress(pct: int, msg: str):
        with db_session() as conn:
            conn.execute(
                "UPDATE garments SET model_3d_status = 'processing', model_3d_progress = ?, model_3d_message = ? WHERE id = ? AND user_id = ?",
                (pct, msg, garment_id, user_id),
            )

    try:
        used_cloud, engine, message, meta = await run_cloud_or_hd_3d_job(
            front_cutout_path=front_path,
            output_glb_path=new_model_path,
            category=category,
            back_cutout_path=back_path,
            preferred_engine=preferred_engine,
            progress_cb=update_progress,
        )
        with db_session() as conn:
            old_row = conn.execute(
                "SELECT model_3d_url FROM garments WHERE id = ? AND user_id = ?", (garment_id, user_id)
            ).fetchone()
            old_model_url = old_row["model_3d_url"] if old_row else ""
            conn.execute(
                """
                UPDATE garments
                SET model_3d_url = ?, model_3d_engine = ?, model_3d_status = 'ready',
                    model_3d_progress = 100, model_3d_message = ?, model_3d_meta_json = ?,
                    updated_at = datetime('now', 'localtime')
                WHERE id = ? AND user_id = ?
                """,
                (
                    f"/uploads/models/{new_model_name}",
                    engine,
                    message,
                    json.dumps(meta, ensure_ascii=False),
                    garment_id,
                    user_id,
                ),
            )
        if old_model_url:
            _safe_unlink_urls([old_model_url])
    except Exception as e:
        try:
            if new_model_path.exists():
                new_model_path.unlink()
        except Exception:
            pass
        with db_session() as conn:
            conn.execute(
                "UPDATE garments SET model_3d_status = 'error', model_3d_message = ? WHERE id = ? AND user_id = ?",
                (f"3D 重建失败: {e}", garment_id, user_id),
            )


@app.post("/api/garments/{garment_id}/upgrade-3d")
async def upgrade_garment_3d(
    garment_id: int,
    background_tasks: BackgroundTasks,
    engine: str = Query(default="auto", description="auto / hunyuan / tripo / local"),
    async_mode: bool = Query(default=True),
    user_id: str = Depends(get_current_user_id),
):
    with db_session() as conn:
        row = conn.execute(
            "SELECT * FROM garments WHERE id = ? AND user_id = ?", (garment_id, user_id)
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="衣物不存在")

    cutout_rel = row["cutout_url"].lstrip("/").replace("uploads/", "", 1)
    front_path = UPLOAD_DIR / cutout_rel
    if not front_path.exists():
        raise HTTPException(status_code=404, detail="找不到单品去背图片")

    back_path: Optional[Path] = None
    if row["back_cutout_url"]:
        b_rel = row["back_cutout_url"].lstrip("/").replace("uploads/", "", 1)
        cand = UPLOAD_DIR / b_rel
        if cand.exists():
            back_path = cand

    if async_mode:
        with db_session() as conn:
            conn.execute(
                "UPDATE garments SET model_3d_status = 'processing', model_3d_progress = 10, model_3d_message = '任务已提交，正在初始化 3D 引擎...' WHERE id = ? AND user_id = ?",
                (garment_id, user_id),
            )
        background_tasks.add_task(
            _execute_async_3d_upgrade, garment_id, user_id, front_path, back_path, row["category"], engine
        )
        return {
            "status": "processing",
            "progress": 10,
            "message": "3D 重建任务已启动，正在后台处理...",
        }

    await _execute_async_3d_upgrade(garment_id, user_id, front_path, back_path, row["category"], engine)
    updated = await get_garment(garment_id, user_id)
    return {
        "status": updated["model_3d_status"],
        "progress": updated["model_3d_progress"],
        "engine": updated["model_3d_engine"],
        "message": updated["model_3d_message"],
        "garment": updated,
    }


@app.get("/api/garments/{garment_id}/3d-status")
async def get_garment_3d_status(garment_id: int, user_id: str = Depends(get_current_user_id)):
    g = await get_garment(garment_id, user_id)
    return {
        "id": g["id"],
        "status": g["model_3d_status"],
        "progress": g["model_3d_progress"],
        "engine": g["model_3d_engine"],
        "message": g["model_3d_message"],
        "garment": g,
    }


@app.delete("/api/garments/{garment_id}")
async def delete_garment(garment_id: int, user_id: str = Depends(get_current_user_id)):
    with db_session() as conn:
        row = conn.execute(
            "SELECT original_url, cutout_url, back_original_url, back_cutout_url, model_3d_url FROM garments WHERE id = ? AND user_id = ?",
            (garment_id, user_id),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="衣物不存在")
        old_urls = [row[c] for c in ("original_url", "cutout_url", "back_original_url", "back_cutout_url", "model_3d_url")]
        conn.execute("DELETE FROM garments WHERE id = ? AND user_id = ?", (garment_id, user_id))
    _safe_unlink_urls(
        old_urls,
        extra_paths=[WEAR_LAYER_DIR / f"g{garment_id}_male.png", WEAR_LAYER_DIR / f"g{garment_id}_female.png"],
    )
    return {"deleted": True, "id": garment_id}


# ======================= 穿搭方案 & 灵感随机搭 =======================

@app.get("/api/outfits")
async def list_outfits(
    occasion: Optional[str] = Query(default=None),
    user_id: str = Depends(get_current_user_id),
):
    with db_session() as conn:
        if occasion and occasion != "全部":
            rows = conn.execute(
                "SELECT * FROM outfits WHERE user_id = ? AND occasion = ? ORDER BY id DESC",
                (user_id, occasion),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM outfits WHERE user_id = ? ORDER BY id DESC", (user_id,)
            ).fetchall()
        items = [_hydrate_outfit(conn, r, user_id) for r in rows]
    return {"items": items}


@app.post("/api/outfits")
async def create_outfit(payload: OutfitCreate, user_id: str = Depends(get_current_user_id)):
    if not payload.items:
        raise HTTPException(status_code=400, detail="请至少选择一件衣物放入穿搭画布")
    items_json = json.dumps([item.model_dump() for item in payload.items], ensure_ascii=False)
    cover_url = _archive_outfit_cover(payload.cover_url or "")
    with db_session() as conn:
        cur = conn.execute(
            """
            INSERT INTO outfits (user_id, name, occasion, season, bg_style, items_json, cover_url, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (user_id, payload.name, payload.occasion, payload.season, payload.bg_style, items_json, cover_url, payload.notes),
        )
        row = conn.execute("SELECT * FROM outfits WHERE id = ?", (cur.lastrowid,)).fetchone()
        return _hydrate_outfit(conn, row, user_id)


@app.put("/api/outfits/{outfit_id}")
async def update_outfit(
    outfit_id: int,
    payload: OutfitUpdate,
    user_id: str = Depends(get_current_user_id),
):
    updates = payload.model_dump(exclude_none=True)
    if "items" in updates:
        updates["items_json"] = json.dumps(updates.pop("items"), ensure_ascii=False)
    if "cover_url" in updates:
        updates["cover_url"] = _archive_outfit_cover(updates["cover_url"])
    updates.pop("avatar", None)
    if not updates:
        raise HTTPException(status_code=400, detail="无更新字段")

    set_sql = ", ".join(f"{k} = ?" for k in updates.keys()) + ", updated_at = datetime('now', 'localtime')"
    values = list(updates.values()) + [outfit_id, user_id]
    old_cover_url = ""
    with db_session() as conn:
        if "cover_url" in updates:
            prev = conn.execute(
                "SELECT cover_url FROM outfits WHERE id = ? AND user_id = ?", (outfit_id, user_id)
            ).fetchone()
            if prev and prev["cover_url"] and prev["cover_url"] != updates["cover_url"]:
                old_cover_url = prev["cover_url"]
        cur = conn.execute(f"UPDATE outfits SET {set_sql} WHERE id = ? AND user_id = ?", values)
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="穿搭方案不存在")
        row = conn.execute("SELECT * FROM outfits WHERE id = ? AND user_id = ?", (outfit_id, user_id)).fetchone()
        hydrated = _hydrate_outfit(conn, row, user_id)
    if old_cover_url:
        _safe_unlink_urls([old_cover_url])
    return hydrated


@app.delete("/api/outfits/{outfit_id}")
async def delete_outfit(outfit_id: int, user_id: str = Depends(get_current_user_id)):
    with db_session() as conn:
        row = conn.execute(
            "SELECT cover_url FROM outfits WHERE id = ? AND user_id = ?", (outfit_id, user_id)
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="穿搭方案不存在")
        old_cover = row["cover_url"] or ""
        conn.execute("DELETE FROM outfits WHERE id = ? AND user_id = ?", (outfit_id, user_id))
    if old_cover:
        _safe_unlink_urls([old_cover])
    return {"deleted": True, "id": outfit_id}


@app.post("/api/outfits/random")
async def random_outfit_suggestion(
    season: Optional[str] = Query(default=None),
    user_id: str = Depends(get_current_user_id),
):
    with db_session() as conn:
        if season and season != "全部":
            rows = conn.execute(
                "SELECT * FROM garments WHERE user_id = ? AND (season = ? OR season = '四季')",
                (user_id, season),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM garments WHERE user_id = ?", (user_id,)).fetchall()

    by_cat: Dict[str, List[Dict[str, Any]]] = {}
    for r in rows:
        g = _row_to_garment(r)
        by_cat.setdefault(g["category"], []).append(g)

    picked = []
    if by_cat.get("dress") and (not by_cat.get("top") or random.random() < 0.35):
        g = random.choice(by_cat["dress"])
        picked.append({"garment_id": g["id"], "garment": g, "x": 45, "y": 46, "scale": 1.12, "rotation": 0, "z_index": 2})
    else:
        if by_cat.get("top"):
            g = random.choice(by_cat["top"])
            picked.append({"garment_id": g["id"], "garment": g, "x": 40, "y": 28, "scale": 0.98, "rotation": -2, "z_index": 2})
        if by_cat.get("bottom"):
            g = random.choice(by_cat["bottom"])
            picked.append({"garment_id": g["id"], "garment": g, "x": 46, "y": 66, "scale": 1.04, "rotation": 1, "z_index": 1})

    if by_cat.get("outer"):
        g = random.choice(by_cat["outer"])
        picked.append({"garment_id": g["id"], "garment": g, "x": 68, "y": 33, "scale": 1.04, "rotation": 4, "z_index": 3})
    if by_cat.get("shoes"):
        g = random.choice(by_cat["shoes"])
        picked.append({"garment_id": g["id"], "garment": g, "x": 70, "y": 81, "scale": 0.78, "rotation": -5, "z_index": 4})
    if by_cat.get("bag"):
        g = random.choice(by_cat["bag"])
        picked.append({"garment_id": g["id"], "garment": g, "x": 22, "y": 54, "scale": 0.72, "rotation": -4, "z_index": 5})
    if by_cat.get("accessory"):
        g = random.choice(by_cat["accessory"])
        picked.append({"garment_id": g["id"], "garment": g, "x": 24, "y": 22, "scale": 0.65, "rotation": 6, "z_index": 6})

    return {
        "suggested_name": f"{random.choice(['今日灵感', '松弛氛围', '极简出街', '通勤好感'])}穿搭",
        "items": picked,
    }


# ======================= 穿衣日历 OOTD =======================

@app.get("/api/wear-logs")
async def list_wear_logs(
    month: Optional[str] = Query(default=None, description="格式 YYYY-MM"),
    user_id: str = Depends(get_current_user_id),
):
    with db_session() as conn:
        if month:
            rows = conn.execute(
                "SELECT * FROM wear_logs WHERE user_id = ? AND wear_date LIKE ? ORDER BY wear_date DESC",
                (user_id, f"{month}%"),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM wear_logs WHERE user_id = ? ORDER BY wear_date DESC LIMIT 31",
                (user_id,),
            ).fetchall()

        results = []
        for r in rows:
            item = dict(r)
            outfit_row = conn.execute(
                "SELECT * FROM outfits WHERE id = ? AND user_id = ?", (item["outfit_id"], user_id)
            ).fetchone()
            item["outfit"] = _hydrate_outfit(conn, outfit_row, user_id) if outfit_row else None
            results.append(item)
    return {"items": results}


@app.post("/api/wear-logs")
async def upsert_wear_log(payload: WearLogCreate, user_id: str = Depends(get_current_user_id)):
    with db_session() as conn:
        outfit_row = conn.execute(
            "SELECT * FROM outfits WHERE id = ? AND user_id = ?", (payload.outfit_id, user_id)
        ).fetchone()
        if not outfit_row:
            raise HTTPException(status_code=404, detail="穿搭方案不存在")

        conn.execute(
            """
            INSERT INTO wear_logs (user_id, wear_date, outfit_id, mood, weather, note)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id, wear_date) DO UPDATE SET
                outfit_id = excluded.outfit_id,
                mood = excluded.mood,
                weather = excluded.weather,
                note = excluded.note
            """,
            (user_id, payload.wear_date, payload.outfit_id, payload.mood, payload.weather, payload.note),
        )
        conn.execute(
            "UPDATE outfits SET wear_count = wear_count + 1 WHERE id = ? AND user_id = ?",
            (payload.outfit_id, user_id),
        )
        raw_items = json.loads(outfit_row["items_json"] or "[]")
        for it in raw_items:
            gid = it.get("garment_id")
            if gid:
                conn.execute(
                    "UPDATE garments SET wear_count = wear_count + 1 WHERE id = ? AND user_id = ?",
                    (gid, user_id),
                )

        row = conn.execute(
            "SELECT * FROM wear_logs WHERE user_id = ? AND wear_date = ?", (user_id, payload.wear_date)
        ).fetchone()
        res = dict(row)
        res["outfit"] = _hydrate_outfit(conn, outfit_row, user_id)
    return res


# ======================= 云端 AI 智能熨平拉直（把歪斜/褶皱/自拍衣物还原成专柜平铺官图） =======================

_IRON_JOBS: Dict[str, Dict[str, Any]] = {}


def _cloud_iron_flatlay(raw_bytes: bytes, category: str) -> Optional[bytes]:
    """
    调用云端 gpt-image-1.5 将褶皱、歪斜、床上随手拍或上身自拍的衣服/裤子，
    还原成 100% 保留原色/面料/拉链/Logo 的对称、平整、无褶皱专柜平铺官图（纯白 #FFFFFF 底）。
    """
    import io as _io
    import httpx

    api_base, api_key, ai_model, _ = _get_active_ai_config()
    if not api_base or not api_key:
        return None
    if category not in ("top", "outer", "bottom", "dress"):
        return None

    if category == "bottom":
        shape_guide = (
            "Transform the pants, trousers, jeans, or skirt shown in the photo into a completely neat, freshly pressed, "
            "wrinkle-free, perfectly symmetrical straight front-facing e-commerce flat-lay product shot. "
            "Both trouser legs must hang straight, parallel, and evenly aligned side-by-side with a crisp straight horizontal waistband, "
            "zero twists, zero bunching, and zero background clutter."
        )
    elif category == "dress":
        shape_guide = (
            "Transform the dress shown in the photo into a completely neat, freshly steamed, wrinkle-free, "
            "perfectly symmetrical straight front-facing e-commerce flat-lay product shot with clean balanced shoulders, "
            "neatly arranged sleeves (if any), and an evenly draped symmetrical skirt hem."
        )
    else:  # top / outer
        shape_guide = (
            "Transform the top, shirt, sweater, or jacket shown in the photo into a completely neat, freshly steamed, "
            "wrinkle-free, perfectly symmetrical straight front-facing luxury e-commerce flat-lay product shot. "
            "Straighten the collar, shoulders, torso, and bottom hem cleanly; position BOTH sleeves symmetrically angled neatly "
            "slightly downward (~15-18 degrees outward like a neat boutique hanging/flat-lay shot, NOT stretched overly wide horizontally). "
            "Remove all wrinkles, bending, creases, hangers, hands, human body parts, and background clutter."
        )

    prompt = (
        "Professional minimalist luxury fashion e-commerce flat-lay product photography on a pure solid #FFFFFF white background. "
        + shape_guide
        + " CRITICAL FIDELITY: Preserve 100% of the EXACT original garment color, fabric texture, zipper/buttons, pockets, "
        + "ribbed cuffs/hem, stitching, neckline, stripes/patterns, and any logos or prints faithfully. "
        + "Centered neatly inside a 1:1 square frame with clean white padding around all edges (never crop cuffs or hem), "
        + "soft even studio lighting, seamless pure #FFFFFF white background, no mannequin, no hanger, no human body, no text or watermarks."
    )

    try:
        # 压缩到合理分辨率加快云端编辑速度
        im = Image.open(_io.BytesIO(raw_bytes)).convert("RGB")
        if max(im.size) > 1280:
            im.thumbnail((1280, 1280), Image.Resampling.LANCZOS)
        buf = _io.BytesIO()
        im.save(buf, format="JPEG", quality=90)
        send_bytes = buf.getvalue()

        with httpx.Client(timeout=httpx.Timeout(95.0, connect=8.0)) as client:
            r = client.post(
                f"{api_base}/images/edits",
                headers={"Authorization": f"Bearer {api_key}"},
                data={
                    "model": ai_model,
                    "prompt": prompt,
                    "size": "1024x1024",
                    "quality": "medium",
                    "n": "1",
                },
                files=[("image[]", ("garment.jpg", send_bytes, "image/jpeg"))],
            )
            if r.status_code == 200:
                item = (r.json().get("data") or [{}])[0]
                if item.get("b64_json"):
                    raw_out = base64.b64decode(item["b64_json"])
                elif item.get("url"):
                    raw_out = client.get(item["url"], timeout=30.0).content
                else:
                    return None
                if raw_out and len(raw_out) > 5000:
                    return raw_out
    except Exception:
        return None
    return None


@app.post("/api/garments/{garment_id}/iron")
async def start_iron_garment(garment_id: int, user_id: str = Depends(get_current_user_id)):
    """对衣柜中已有衣服/裤子一键 AI 熨平拉直，重新生成高清无褶皱透明抠图与 3D 模型（异步防超时）。"""
    with db_session() as conn:
        row = conn.execute(
            "SELECT * FROM garments WHERE id = ? AND user_id = ?", (garment_id, user_id)
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="衣物不存在")
    g = _row_to_garment(row)
    if g["category"] not in ("top", "outer", "bottom", "dress"):
        raise HTTPException(status_code=400, detail="鞋子和配饰无需熨平，仅支持上衣、外套、下装和连衣裙")
    api_base, api_key, _, _ = _get_active_ai_config()
    if not api_base or not api_key:
        raise HTTPException(status_code=503, detail="未配置云端 AI 生图服务")

    orig_fname = Path(g.get("original_url") or "").name
    orig_path = ORIGINAL_DIR / orig_fname
    if not orig_path.is_file():
        cut_fname = Path(g.get("cutout_url") or "").name
        orig_path = CUTOUT_DIR / cut_fname
    if not orig_path.is_file():
        raise HTTPException(status_code=404, detail="找不到该衣物的原图文件")

    job_id = uuid.uuid4().hex[:14]
    _IRON_JOBS[job_id] = {
        "job_id": job_id,
        "user_id": user_id,
        "created_at": time.time(),
        "status": "running",
        "progress": 18,
        "message": f"正在整理熨平「{g['name']}」...",
        "garment": None,
    }

    def _worker():
        try:
            raw_bytes = orig_path.read_bytes()
            ironed_bytes = _cloud_iron_flatlay(raw_bytes, g["category"])
            if not ironed_bytes:
                _IRON_JOBS[job_id].update({"status": "error", "message": "云端 AI 熨平暂时未返回图像，请稍后再试"})
                return
            _IRON_JOBS[job_id].update({"progress": 72, "message": "熨平完成，正在高精度去背并刷新 3D..."})

            new_uid = uuid.uuid4().hex[:12]
            new_cut_name = f"{new_uid}_iron.png"
            new_glb_name = f"{new_uid}_iron.glb"
            new_cut_path = CUTOUT_DIR / new_cut_name
            new_glb_path = MODEL_DIR / new_glb_name

            cut_img, info = remove_background_and_center(
                ironed_bytes, canvas_size=768, category=g["category"], clean_mode="smart", enhance_light=False
            )
            save_cutout_png(cut_img, new_cut_path)

            back_cut_path = None
            if g.get("back_cutout_url"):
                bp = CUTOUT_DIR / Path(g["back_cutout_url"]).name
                if bp.is_file():
                    back_cut_path = bp

            mesh_info = generate_local_sculpted_glb(
                new_cut_path,
                new_glb_path,
                grid_res=84,
                back_cutout_png_path=back_cut_path,
                category=g["category"],
            )

            old_iron_urls = [g.get("cutout_url") or "", g.get("model_3d_url") or ""]
            with db_session() as conn:
                conn.execute(
                    """
                    UPDATE garments
                    SET cutout_url = ?, model_3d_url = ?, model_3d_engine = ?, model_3d_status = 'ready',
                        model_3d_progress = 100, model_3d_message = '已完成熨平整理与 3D 刷新',
                        model_3d_meta_json = ?, updated_at = datetime('now', 'localtime')
                    WHERE id = ? AND user_id = ?
                    """,
                    (
                        f"/uploads/cutout/{new_cut_name}",
                        f"/uploads/models/{new_glb_name}",
                        mesh_info["engine"],
                        json.dumps(mesh_info, ensure_ascii=False),
                        garment_id,
                        user_id,
                    ),
                )
                updated_row = conn.execute(
                    "SELECT * FROM garments WHERE id = ? AND user_id = ?", (garment_id, user_id)
                ).fetchone()

            _safe_unlink_urls(
                old_iron_urls,
                extra_paths=[WEAR_LAYER_DIR / f"g{garment_id}_male.png", WEAR_LAYER_DIR / f"g{garment_id}_female.png"],
            )
            _IRON_JOBS[job_id].update(
                {
                    "status": "done",
                    "progress": 100,
                    "message": "衣物已熨平拉直",
                    "garment": _row_to_garment(updated_row),
                }
            )
        except Exception as exc:
            _IRON_JOBS[job_id].update({"status": "error", "message": f"熨平失败：{exc}"})

    threading.Thread(target=_worker, daemon=True).start()
    return {k: v for k, v in _IRON_JOBS[job_id].items() if k != "user_id"}


@app.get("/api/iron/{job_id}")
async def get_iron_status(job_id: str, user_id: str = Depends(get_current_user_id)):
    job = _IRON_JOBS.get(job_id)
    if not job or job.get("user_id") != user_id:
        raise HTTPException(status_code=404, detail="熨平任务不存在或已过期")
    return {k: v for k, v in job.items() if k != "user_id"}


# ======================= AI 无脸模特整套试衣（优先云端 GPT 多图生图，失败自动回退 RTX 4060 Ti CatVTON） =======================

_TRYON_JOBS: Dict[str, Dict[str, Any]] = {}

VALID_POSES = {
    "apose", "casual", "side", "walk", "crossleg", "peace", "cheek", "glance", "sit", "arms",
    "mirror", "leg1", "kick", "crouch", "lean", "stride",
}

_CAT_EN_DESC = {
    "top": "inner top / shirt worn on the upper torso",
    "outer": "outer jacket / coat worn naturally layered open or closed over the top",
    "bottom": "trousers / pants / skirt worn cleanly on the waist and legs",
    "dress": "full-body dress worn seamlessly on the torso and legs",
    "shoes": "pair of shoes worn cleanly on both feet",
    "bag": "bag held naturally in hand or worn over the shoulder",
    "accessory": "fashion accessory worn naturally",
}


def _resolve_pose_model_path(mtype: str, pose: str, for_cloud_gpt: bool) -> Path:
    m = "female" if mtype == "female" else "male"
    p = pose if pose in VALID_POSES else "apose"
    if p == "apose":
        primary = TRYON_MODEL_DIR / (f"doll_{m}.jpg" if for_cloud_gpt else f"faceless_{m}.jpg")
        if primary.is_file():
            return primary
    else:
        cand = TRYON_MODEL_DIR / f"pose_{p}_{m}.jpg"
        if cand.is_file():
            return cand
    for fallback_name in (f"faceless_{m}.jpg", f"doll_{m}.jpg", f"model_{m}.jpg"):
        fp = TRYON_MODEL_DIR / fallback_name
        if fp.is_file():
            return fp
    return TRYON_MODEL_DIR / f"faceless_{m}.jpg"


_BG_SCENE_PROMPTS = {
    "studio": "",
    "cafe": "Place the dressed subject naturally outside a sunlit Parisian corner sidewalk cafe with warm limestone facade, minimalist marble bistro table, soft dappled morning sunlight, and realistic natural ground shadows.",
    "beach": "Place the dressed subject naturally on a serene golden-hour sunset sandy beach with gentle ocean waves, warm pastel sunset sky, soft golden rim lighting on the clothes, and natural footprints/shadows on the sand.",
    "bedroom": "Place the dressed subject naturally inside a minimalist Korean cream-aesthetic sunlit apartment room with sheer linen curtains, warm oak flooring, soft afternoon window light, and natural indoor floor shadow.",
    "street_night": "Place the dressed subject naturally on a stylish modern metropolitan street at blue-hour dusk / neon night with soft bokeh city lights, clean pavement reflections, and balanced cinematic street lighting on the outfit.",
    "park": "Place the dressed subject naturally on a tree-lined autumn avenue with golden sycamore leaves, soft overcast daylight, shallow depth of field, and realistic natural shadow on the walkway.",
    "boutique": "Place the dressed subject naturally inside a minimalist luxury fashion boutique showroom with travertine stone walls, warm architectural spotlights, polished concrete floor, and subtle floor reflection.",
}


def _call_gpt_image_tryon(
    person_bytes: bytes,
    all_selected: List[Dict[str, Any]],
    is_custom: bool,
    bg_scene: str = "studio",
    bg_bytes: Optional[bytes] = None,
) -> tuple:
    """
    调用 OpenAI 兼容 /images/edits 多图编辑接口（支持后台管理员动态热切换供应商/模型），
    将无脸姿态模特或真人自拍 + 整套选中的衣/裤/外套/鞋/包 + 可选背景环境图一次性高保真融合生成 3:4 大片。
    返回 (jpeg_bytes | None, error_note | "", used_model | "")。
    """
    import io as _io
    import httpx

    api_base, api_key, ai_model, _ = _get_active_ai_config()
    if not api_base or not api_key:
        return None, "", ""

    files = [("image[]", ("mannequin.jpg", person_bytes, "image/jpeg"))]
    desc_lines = []
    has_bottom_or_dress = any(g["category"] in ("bottom", "dress") for g in all_selected)
    has_shoes = any(g["category"] == "shoes" for g in all_selected)

    img_idx = 2
    for g in all_selected:
        cutout_fname = Path(g["cutout_url"]).name
        g_path = CUTOUT_DIR / cutout_fname
        if not g_path.is_file():
            continue
        files.append(("image[]", (cutout_fname, g_path.read_bytes(), "image/png")))
        cat_desc = _CAT_EN_DESC.get(g["category"], "garment")
        desc_lines.append(f"- Image {img_idx} ({g['name']}): {cat_desc}. Preserve its exact original color, pure brightness (pure white must stay crisp pure white, never beige/brown), fabric texture, patterns, and logos.")
        img_idx += 1

    bg_img_idx = None
    if bg_bytes:
        bg_img_idx = img_idx
        files.append(("image[]", ("background.jpg", bg_bytes, "image/jpeg")))
        img_idx += 1

    if len(files) < 2:
        return None, "未找到可用衣物图片", ""

    scene_key = bg_scene if bg_scene in _BG_SCENE_PROMPTS else ("custom_bg" if bg_bytes else "studio")
    changing_bg = bool(bg_bytes) or (scene_key != "studio" and bool(_BG_SCENE_PROMPTS.get(scene_key)))

    if is_custom:
        if changing_bg:
            subject_rule = (
                "Preserve the EXACT person's face, hair, body proportions, and pose from Image 1. "
                "Realistically dress this person in ALL the clothing and accessories from the reference images below, "
                "and seamlessly replace the original background with the new environment specified below."
            )
        else:
            subject_rule = (
                "Preserve the EXACT person's face, hair, body proportions, pose, and background from Image 1. "
                "Realistically dress this person in ALL the clothing and accessories from the reference images below."
            )
    else:
        bg_keep_note = (
            "seamlessly place this mannequin into the new environment specified below with matching ambient lighting and realistic ground shadow."
            if changing_bg
            else "and the seamless soft light-gray studio backdrop."
        )
        subject_rule = (
            "Preserve the EXACT faceless matte warm-ivory sculptural porcelain mannequin from Image 1 — "
            "strictly keep the completely smooth featureless oval head (NO eyes, NO nose, NO mouth, NO hair, NEVER add a human face), "
            f"the EXACT body pose and arm/leg angles, {bg_keep_note}"
        )

    bg_instruction = ""
    if bg_bytes and bg_img_idx is not None:
        bg_instruction = (
            f"\nENVIRONMENT / BACKGROUND REPLACEMENT: Use Image {bg_img_idx} as the EXACT target background environment. "
            "Composite the dressed subject naturally into that scene with matching perspective scale, directional ambient light on the garments, "
            "and realistic contact shadows on the ground/floor so it looks like a real on-location photograph (not a pasted cutout)."
        )
    elif scene_key in _BG_SCENE_PROMPTS and _BG_SCENE_PROMPTS[scene_key]:
        bg_instruction = f"\nENVIRONMENT / BACKGROUND SCENE: {_BG_SCENE_PROMPTS[scene_key]}"

    extras = []
    if not has_bottom_or_dress:
        if is_custom:
            extras.append(
                "CRITICAL: The user did NOT select any trousers, jeans, or skirt. "
                "Keep the person's exact original lower-body clothing from Image 1 unchanged."
            )
        else:
            extras.append(
                "CRITICAL: The user did NOT select any trousers, jeans, or skirt. "
                "DO NOT invent or add long pants, jeans, or trousers! Strictly KEEP the mannequin's exact original minimalist dove-gray fitted base shorts and bare sculpted legs from Image 1."
            )
    if not has_shoes:
        if is_custom:
            extras.append(
                "The user did NOT select shoes — keep the person's original footwear or framing from Image 1 unchanged."
            )
        else:
            extras.append(
                "The user did NOT select shoes — keep the mannequin's exact original bare sculpted feet or base footwear from Image 1 without adding extra shoes."
            )

    opening_style = (
        "Realistic fashion on-location OOTD photograph, full head-to-toe shot, 3:4 vertical framing. "
        if changing_bg
        else (
            "Realistic virtual try-on photograph preserving the natural lighting, scene, and framing of Image 1, 3:4 vertical output. "
            if is_custom
            else "High-fashion minimalist Xiaohongshu OOTD lookbook studio photograph, full head-to-toe shot, 3:4 vertical framing. "
        )
    )
    prompt = (
        opening_style
        + subject_rule
        + " Dress the subject faithfully in ONLY the items listed below:\n"
        + "\n".join(desc_lines)
        + bg_instruction
        + ("\n" + " ".join(extras) if extras else "")
        + "\nFIT & SILHOUETTE RULE (VERY IMPORTANT): Preserve each garment's TRUE original cut, relaxed/loose/boxy/oversized volume, natural dropped shoulders, sleeve width, and hem length exactly as shown in its reference image. "
        + "NEVER shrink, slim down, or make T-shirts, tops, or jackets skin-tight or bodycon — render effortless relaxed Korean/Xiaohongshu street-style drape with natural air space and soft realistic fabric folds. "
        + "Accurate colors and logos, no distortion, no extra text or watermarks."
    )

    last_err = ""
    models_to_try = [ai_model]
    if ai_model != "gpt-image-1":
        models_to_try.append("gpt-image-1")

    with httpx.Client(timeout=httpx.Timeout(120.0, connect=8.0)) as client:
        for mdl in models_to_try:
            try:
                r = client.post(
                    f"{api_base}/images/edits",
                    headers={"Authorization": f"Bearer {api_key}"},
                    data={
                        "model": mdl,
                        "prompt": prompt,
                        "size": "1024x1536",
                        "quality": "medium",
                        "n": "1",
                    },
                    files=files,
                )
                if r.status_code == 200:
                    payload = r.json()
                    item = (payload.get("data") or [{}])[0]
                    raw_img = None
                    if item.get("b64_json"):
                        raw_img = base64.b64decode(item["b64_json"])
                    elif item.get("url"):
                        raw_img = client.get(item["url"], timeout=30.0).content
                    if raw_img and len(raw_img) > 5000:
                        im = Image.open(_io.BytesIO(raw_img)).convert("RGB")
                        w, h = im.size
                        tr = 3.0 / 4.0
                        if w / h > tr:
                            nw = int(h * tr)
                            x0 = (w - nw) // 2
                            im = im.crop((x0, 0, x0 + nw, h))
                        elif w / h < tr:
                            nh = int(w / tr)
                            y0 = max(0, (h - nh) // 3)
                            im = im.crop((0, y0, w, min(h, y0 + nh)))
                        im = im.resize((768, 1024), Image.Resampling.LANCZOS)
                        buf = _io.BytesIO()
                        im.save(buf, format="JPEG", quality=90, optimize=True)
                        return buf.getvalue(), "", mdl
                else:
                    try:
                        err_msg = r.json().get("error", {}).get("message", r.text[:160])
                    except Exception:
                        err_msg = r.text[:160]
                    last_err = f"{r.status_code}: {err_msg}"
                    if r.status_code in (401, 403):
                        break
            except Exception as exc:
                last_err = f"{type(exc).__name__}: {exc}"
    return None, last_err, ai_model


def _run_tryon_job_bg(
    job_id: str,
    cloud_person_bytes: bytes,
    local_person_bytes: bytes,
    all_selected: List[Dict[str, Any]],
    wear_order: List[Dict[str, Any]],
    out_path: Path,
    out_fname: str,
    steps: int,
    skipped: List[str],
    is_custom: bool,
    bg_scene: str = "studio",
    bg_bytes: Optional[bytes] = None,
):
    import httpx
    import time as _time

    t0 = _time.time()
    cloud_err = ""
    api_base, api_key, ai_model, _ = _get_active_ai_config()

    # 1) 优先走云端多图生图（支持管理员热切换供应商/模型 + 换背景环境）
    if api_base and api_key:
        scene_note = "与实景环境" if (bg_bytes or (bg_scene and bg_scene != "studio")) else ""
        _TRYON_JOBS[job_id].update(
            {
                "progress": 25,
                "message": f"云端 {ai_model} 正在融合整套穿搭{scene_note}...",
            }
        )
        gpt_bytes, cloud_err, used_model = _call_gpt_image_tryon(
            cloud_person_bytes, all_selected, is_custom, bg_scene=bg_scene, bg_bytes=bg_bytes
        )
        if not gpt_bytes:
            print(f"[TRYON] job={job_id} custom={is_custom} bg={bg_scene} items={len(all_selected)} cloud_err={cloud_err}", flush=True)
        if gpt_bytes:
            out_path.write_bytes(gpt_bytes)
            elapsed_ms = int((_time.time() - t0) * 1000)
            _TRYON_JOBS[job_id].update(
                {
                    "status": "done",
                    "progress": 100,
                    "message": "AI 整套大片融合完成",
                    "engine": used_model or ai_model,
                    "tryon_url": f"/uploads/tryon/{out_fname}",
                    "cached": False,
                    "elapsed_ms": elapsed_ms,
                    "worn_names": [g["name"] for g in all_selected],
                    "skipped_names": [],
                }
            )
            return

    # 2) 云端未开通生图权限或异常时，自动回退到本地 RTX 4060 Ti CatVTON（零中断体验）
    if not LOCAL_GPU_WORKER_URL:
        hint = "（请在 AI 网关分组中开启 Image generation 生图权限）" if "403" in cloud_err else ""
        _TRYON_JOBS[job_id].update(
            {
                "status": "error",
                "message": f"云端生图暂不可用：{cloud_err}{hint}",
            }
        )
        return

    if not wear_order:
        _TRYON_JOBS[job_id].update(
            {
                "status": "error",
                "message": f"云端生图未开启({cloud_err})，本地兜底暂仅支持上衣/外套/下装/连衣裙",
            }
        )
        return

    cur_person_bytes = local_person_bytes
    total = max(1, len(wear_order))
    try:
        with httpx.Client(timeout=httpx.Timeout(95.0, connect=2.0)) as client:
            for idx, g in enumerate(wear_order):
                _TRYON_JOBS[job_id].update(
                    {
                        "progress": int(35 + (idx / total) * 58),
                        "message": f"正在为无脸模特穿上「{g['name']}」({idx + 1}/{total})...",
                    }
                )
                cutout_fname = Path(g["cutout_url"]).name
                g_path = CUTOUT_DIR / cutout_fname
                if not g_path.is_file():
                    continue
                r = client.post(
                    f"{LOCAL_GPU_WORKER_URL}/gpu/try-on",
                    files={
                        "person_file": ("person.jpg", cur_person_bytes, "image/jpeg"),
                        "garment_file": (cutout_fname, g_path.read_bytes(), "image/png"),
                    },
                    data={
                        "category": g["category"],
                        "steps": str(steps),
                        "width": "576",
                        "height": "768",
                    },
                )
                if r.status_code != 200 or len(r.content) < 5000:
                    _TRYON_JOBS[job_id].update(
                        {
                            "status": "error",
                            "message": f"显卡节点试穿返回异常 ({r.status_code})",
                        }
                    )
                    return
                cur_person_bytes = r.content

        # 若是因为云端未开生图权限而回退本地显卡，单独落盘到 _fb_ 文件，避免污染云端 GPT 缓存键（开权限后立刻自动出 GPT 大片）
        if "403" in cloud_err:
            fb_fname = out_fname.replace("tryon_", "tryon_fb_", 1)
            (TRYON_OUT_DIR / fb_fname).write_bytes(cur_person_bytes)
            final_url = f"/uploads/tryon/{fb_fname}"
            note = "已用本地显卡完成（在云端 AI 网关开启生图权限后自动升级 GPT 整套融合）"
        else:
            out_path.write_bytes(cur_person_bytes)
            final_url = f"/uploads/tryon/{out_fname}"
            note = ""
        elapsed_ms = int((_time.time() - t0) * 1000)
        _TRYON_JOBS[job_id].update(
            {
                "status": "done",
                "progress": 100,
                "message": "试穿完成",
                "engine": "local-catvton",
                "engine_note": note,
                "tryon_url": final_url,
                "cached": False,
                "elapsed_ms": elapsed_ms,
                "worn_names": [g["name"] for g in wear_order],
                "skipped_names": skipped,
            }
        )
    except Exception as exc:
        _TRYON_JOBS[job_id].update(
            {
                "status": "error",
                "message": f"AI 试穿暂时不可用（云端:{cloud_err or '未配置'}；本地:{type(exc).__name__}）",
            }
        )


@app.post("/api/try-on")
async def start_virtual_try_on(payload: TryOnRequest, user_id: str = Depends(get_current_user_id)):
    """启动异步 AI 试衣任务（支持 4 种无脸模特预设姿势；优先云端 GPT 多图整套融合，自动兜底本地 4060 Ti）。"""
    if not payload.garment_ids:
        raise HTTPException(status_code=400, detail="请至少选择一件衣服进行试穿")

    with db_session() as conn:
        placeholders = ",".join("?" for _ in payload.garment_ids)
        rows = conn.execute(
            f"SELECT * FROM garments WHERE user_id = ? AND id IN ({placeholders})",
            [user_id, *payload.garment_ids],
        ).fetchall()
    garment_map = {r["id"]: _row_to_garment(r) for r in rows}
    selected = [garment_map[gid] for gid in payload.garment_ids if gid in garment_map]
    if not selected:
        raise HTTPException(status_code=404, detail="未找到选中的衣物")

    wearable_cats = {"top", "outer", "bottom", "dress"}
    wear_order = []
    skipped = []
    dress_item = next((g for g in selected if g["category"] == "dress"), None)
    if dress_item:
        wear_order.append(dress_item)
        for g in selected:
            if g["id"] != dress_item["id"] and g["category"] not in wearable_cats:
                skipped.append(g["name"])
    else:
        for cat in ("bottom", "top", "outer"):
            item = next((g for g in selected if g["category"] == cat), None)
            if item:
                wear_order.append(item)
        for g in selected:
            if g["category"] not in wearable_cats:
                skipped.append(g["name"])

    api_base, api_key, ai_model, _ = _get_active_ai_config()
    has_cloud = bool(api_base and api_key)
    if not wear_order and not has_cloud:
        raise HTTPException(status_code=400, detail="请至少选一件上衣、外套、下装或连衣裙")

    pose = payload.pose if payload.pose in VALID_POSES else "apose"
    bg_scene = (payload.bg_scene or "studio").strip()
    bg_bytes = None
    bg_key = bg_scene if bg_scene in _BG_SCENE_PROMPTS else "studio"
    if payload.bg_base64:
        try:
            import io as _io
            from PIL import Image, ImageOps
            raw_bg = base64.b64decode(payload.bg_base64)
            bim = Image.open(_io.BytesIO(raw_bg))
            bim = ImageOps.exif_transpose(bim).convert("RGB")
            if max(bim.size) > 1024:
                scale = 1024.0 / max(bim.size)
                bim = bim.resize((max(1, int(bim.width * scale)), max(1, int(bim.height * scale))), Image.Resampling.LANCZOS)
            bbuf = _io.BytesIO()
            bim.save(bbuf, format="JPEG", quality=88, optimize=True)
            bg_bytes = bbuf.getvalue()
            bg_scene = "custom_bg"
            bg_key = "bg_" + hashlib.sha1(bg_bytes).hexdigest()[:10]
        except Exception as exc:
            print(f"[TRYON] custom bg decode error: {exc}", flush=True)
            raise HTTPException(status_code=400, detail="背景参考图格式无法解析，请重新选择图片")

    is_custom = payload.model_type == "custom" and bool(payload.person_base64)
    if is_custom:
        try:
            import io as _io
            from PIL import Image, ImageOps
            raw_person = base64.b64decode(payload.person_base64)
            im = Image.open(_io.BytesIO(raw_person))
            im = ImageOps.exif_transpose(im).convert("RGB")
            max_side = max(im.size)
            if max_side > 1024:
                scale = 1024.0 / max_side
                im = im.resize((max(1, int(im.width * scale)), max(1, int(im.height * scale))), Image.Resampling.LANCZOS)
            buf = _io.BytesIO()
            im.save(buf, format="JPEG", quality=90, optimize=True)
            cloud_person_bytes = buf.getvalue()
            local_person_bytes = cloud_person_bytes
        except Exception as exc:
            print(f"[TRYON] custom person decode error: {exc}", flush=True)
            raise HTTPException(status_code=400, detail="自拍照片格式无法解析，请重新选择相册图片")
        person_key = hashlib.sha1(cloud_person_bytes).hexdigest()[:10]
    else:
        mtype = "female" if payload.model_type == "female" else "male"
        cloud_path = _resolve_pose_model_path(mtype, pose, for_cloud_gpt=True)
        local_path = _resolve_pose_model_path(mtype, pose, for_cloud_gpt=False)
        if not cloud_path.is_file() or not local_path.is_file():
            raise HTTPException(status_code=500, detail="云端缺少无脸姿势底图")
        cloud_person_bytes = cloud_path.read_bytes()
        local_person_bytes = local_path.read_bytes()
        person_key = f"faceless_{mtype}_{pose}"

    engine_tag = f"gpt_{ai_model}" if has_cloud else "local_catvton"
    cache_items = selected if has_cloud else wear_order
    # 保持默认影棚 v6 缓存键兼容已有高清缓存，换场景/自定义背景走 v7
    ver_prefix = "v6" if bg_key == "studio" else f"v7_{bg_key}"
    sig_str = f"{ver_prefix}_{engine_tag}_{person_key}_" + "_".join(f"{g['id']}_{Path(g['cutout_url']).name}" for g in cache_items)
    cache_hash = hashlib.sha1(sig_str.encode("utf-8")).hexdigest()[:14]
    out_fname = f"tryon_{cache_hash}.jpg"
    out_path = TRYON_OUT_DIR / out_fname
    if out_path.is_file() and out_path.stat().st_size > 5000:
        try:
            os.utime(out_path, None)
        except Exception:
            pass
        return {
            "job_id": cache_hash,
            "status": "done",
            "progress": 100,
            "tryon_url": f"/uploads/tryon/{out_fname}",
            "cached": True,
            "elapsed_ms": 0,
            "engine": ai_model,
            "worn_names": [g["name"] for g in cache_items],
            "skipped_names": [] if has_cloud else skipped,
        }

    if not has_cloud and not LOCAL_GPU_WORKER_URL:
        raise HTTPException(status_code=503, detail="未配置云端生图接口或本地显卡节点，无法进行试穿融合")

    job_id = uuid.uuid4().hex[:12]
    _TRYON_JOBS[job_id] = {
        "job_id": job_id,
        "user_id": user_id,
        "created_at": time.time(),
        "status": "running",
        "progress": 12,
        "message": "正在生成穿搭效果...",
        "tryon_url": "",
        "worn_names": [g["name"] for g in selected],
        "skipped_names": [] if has_cloud else skipped,
    }
    threading.Thread(
        target=_run_tryon_job_bg,
        args=(
            job_id,
            cloud_person_bytes,
            local_person_bytes,
            selected,
            wear_order,
            out_path,
            out_fname,
            payload.steps,
            skipped,
            is_custom,
            bg_scene,
            bg_bytes,
        ),
        daemon=True,
    ).start()
    return {k: v for k, v in _TRYON_JOBS[job_id].items() if k != "user_id"}


@app.get("/api/try-on/{job_id}")
async def get_try_on_status(job_id: str, user_id: str = Depends(get_current_user_id)):
    job = _TRYON_JOBS.get(job_id)
    if not job or job.get("user_id") != user_id:
        raise HTTPException(status_code=404, detail="试穿任务不存在或已过期")
    return {k: v for k, v in job.items() if k != "user_id"}


# ======================= 奇迹暖暖式 0ms 穿戴图层烘焙与自动预穿 =======================

_BAKE_JOBS: Dict[str, Dict[str, Any]] = {}


def _bake_wear_layer_sync(garment_id: int, cutout_url: str, category: str, model_type: str = "male") -> str:
    """调用本地 RTX 4060 Ti 为单件衣服烘焙 1:1 透明穿戴层 PNG，永久缓存供穿搭台 0ms 秒换装。"""
    import httpx

    if category not in ("top", "outer", "bottom", "dress") or not LOCAL_GPU_WORKER_URL:
        return ""
    mtype = "female" if model_type == "female" else "male"
    out_fname = f"g{garment_id}_{mtype}.png"
    out_path = WEAR_LAYER_DIR / out_fname
    model_path = TRYON_MODEL_DIR / f"faceless_{mtype}.jpg"
    cutout_path = CUTOUT_DIR / Path(cutout_url or "").name
    if not model_path.is_file() or not cutout_path.is_file():
        return ""

    with httpx.Client(timeout=httpx.Timeout(95.0, connect=2.0)) as client:
        r = client.post(
            f"{LOCAL_GPU_WORKER_URL}/gpu/bake-wear-layer",
            files={
                "person_file": (model_path.name, model_path.read_bytes(), "image/jpeg"),
                "garment_file": (cutout_path.name, cutout_path.read_bytes(), "image/png"),
            },
            data={"category": category, "steps": "24", "width": "576", "height": "768"},
        )
    if r.status_code == 200 and len(r.content) > 4000 and r.content[:4] == b"\x89PNG":
        out_path.write_bytes(r.content)
        return f"/uploads/wear_layers/{out_fname}"
    return ""


def _trigger_auto_bake_bg(garment_id: int, cutout_url: str, category: str):
    """v2.4+ 穿搭台默认采用 0ms 原图直穿娃娃底模，无需入库后自动后台烘焙穿戴层。"""
    return


@app.post("/api/garments/{garment_id}/bake-wear")
async def start_bake_wear_layer(
    garment_id: int,
    model_type: str = Query(default="male"),
    force: bool = Query(default=False),
    user_id: str = Depends(get_current_user_id),
):
    """按需为指定单品烘焙透明穿戴层（已有直接 0ms 返回；无则后台 9s 烘焙，规避云函数超时）。"""
    mtype = "female" if model_type == "female" else "male"
    with db_session() as conn:
        row = conn.execute(
            "SELECT * FROM garments WHERE id = ? AND user_id = ?", (garment_id, user_id)
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="单品不存在")
    g = _row_to_garment(row)
    if g["category"] not in ("top", "outer", "bottom", "dress"):
        return {"status": "skipped", "wear_layer_url": ""}

    out_fname = f"g{garment_id}_{mtype}.png"
    out_path = WEAR_LAYER_DIR / out_fname
    if not force and out_path.is_file() and out_path.stat().st_size > 4000:
        return {"status": "done", "wear_layer_url": f"/uploads/wear_layers/{out_fname}", "cached": True}

    if not LOCAL_GPU_WORKER_URL:
        raise HTTPException(status_code=503, detail="本地 RTX 4060 Ti 显卡节点未在线，暂时无法烘焙穿戴层")

    job_key = f"{garment_id}_{mtype}"
    existing = _BAKE_JOBS.get(job_key)
    if existing and existing.get("status") == "running" and existing.get("user_id") == user_id:
        return {k: v for k, v in existing.items() if k != "user_id"}

    job = {
        "job_id": job_key,
        "user_id": user_id,
        "created_at": time.time(),
        "status": "running",
        "wear_layer_url": "",
        "message": f"首次穿戴「{g['name']}」，正在生成贴身图层...",
    }
    _BAKE_JOBS[job_key] = job

    def _worker():
        try:
            url = _bake_wear_layer_sync(garment_id, g.get("cutout_url") or "", g["category"], mtype)
            if url:
                _BAKE_JOBS[job_key] = {"job_id": job_key, "user_id": user_id, "created_at": time.time(), "status": "done", "wear_layer_url": url}
            else:
                _BAKE_JOBS[job_key] = {"job_id": job_key, "user_id": user_id, "created_at": time.time(), "status": "error", "message": "穿戴层生成失败"}
        except Exception as exc:
            _BAKE_JOBS[job_key] = {"job_id": job_key, "user_id": user_id, "created_at": time.time(), "status": "error", "message": f"显卡服务离线 ({type(exc).__name__})"}

    threading.Thread(target=_worker, daemon=True).start()
    return {k: v for k, v in job.items() if k != "user_id"}


@app.get("/api/bake-wear/{job_id}")
async def get_bake_wear_status(job_id: str, user_id: str = Depends(get_current_user_id)):
    job = _BAKE_JOBS.get(job_id)
    if not job:
        parts = job_id.split("_")
        if len(parts) == 2 and parts[0].isdigit() and parts[1] in ("male", "female"):
            with db_session() as conn:
                owned = conn.execute(
                    "SELECT 1 FROM garments WHERE id = ? AND user_id = ?",
                    (int(parts[0]), user_id),
                ).fetchone()
            if owned:
                p = WEAR_LAYER_DIR / f"g{parts[0]}_{parts[1]}.png"
                if p.is_file() and p.stat().st_size > 4000:
                    return {"job_id": job_id, "status": "done", "wear_layer_url": f"/uploads/wear_layers/g{parts[0]}_{parts[1]}.png"}
        raise HTTPException(status_code=404, detail="烘焙任务不存在")
    if job.get("user_id") != user_id:
        raise HTTPException(status_code=404, detail="烘焙任务不存在")
    return {k: v for k, v in job.items() if k != "user_id"}


# ======================= 管理员专属：AI 生图供应商与模型探测热切换 =======================

def _format_provider_row(row) -> Dict[str, Any]:
    d = dict(row)
    raw_key = d.pop("api_key", "") or ""
    d["is_active"] = bool(d.get("is_active"))
    d["has_api_key"] = bool(raw_key.strip())
    d["api_key_masked"] = _mask_key(raw_key)
    return d


@app.get("/api/admin/ai-providers")
async def list_ai_providers(user_id: str = Depends(get_current_user_id)):
    _require_owner(user_id)
    _ensure_default_ai_provider()
    with db_session() as conn:
        rows = conn.execute("SELECT * FROM ai_providers ORDER BY is_active DESC, id DESC").fetchall()
    items = [_format_provider_row(r) for r in rows]
    active = next((it for it in items if it["is_active"]), items[0] if items else None)
    return {
        "items": items,
        "active": active,
    }


@app.post("/api/admin/ai-providers")
async def create_ai_provider(payload: AIProviderCreate, user_id: str = Depends(get_current_user_id)):
    _require_owner(user_id)
    api_base = payload.api_base.strip().rstrip("/")
    api_key = payload.api_key.strip()
    model = payload.model.strip()
    name = payload.name.strip()
    with db_session() as conn:
        if payload.set_active:
            conn.execute("UPDATE ai_providers SET is_active = 0")
        cur = conn.execute(
            """
            INSERT INTO ai_providers (name, api_base, api_key, model, is_active)
            VALUES (?, ?, ?, ?, ?)
            """,
            (name, api_base, api_key, model, 1 if payload.set_active else 0),
        )
        row = conn.execute("SELECT * FROM ai_providers WHERE id = ?", (cur.lastrowid,)).fetchone()
    return _format_provider_row(row)


@app.put("/api/admin/ai-providers/{provider_id}")
async def update_ai_provider(
    provider_id: int,
    payload: AIProviderUpdate,
    user_id: str = Depends(get_current_user_id),
):
    _require_owner(user_id)
    updates: Dict[str, Any] = {}
    if payload.name is not None:
        updates["name"] = payload.name.strip()
    if payload.api_base is not None:
        updates["api_base"] = payload.api_base.strip().rstrip("/")
    if payload.api_key is not None and payload.api_key.strip() and "..." not in payload.api_key and "•" not in payload.api_key:
        updates["api_key"] = payload.api_key.strip()
    if payload.model is not None:
        updates["model"] = payload.model.strip()

    with db_session() as conn:
        exists = conn.execute("SELECT * FROM ai_providers WHERE id = ?", (provider_id,)).fetchone()
        if not exists:
            raise HTTPException(status_code=404, detail="供应商配置不存在")
        if payload.set_active:
            conn.execute("UPDATE ai_providers SET is_active = 0")
            updates["is_active"] = 1
        elif payload.set_active is False:
            updates["is_active"] = 0
        if updates:
            set_sql = ", ".join(f"{k} = ?" for k in updates.keys()) + ", updated_at = datetime('now', 'localtime')"
            conn.execute(f"UPDATE ai_providers SET {set_sql} WHERE id = ?", [*updates.values(), provider_id])
        row = conn.execute("SELECT * FROM ai_providers WHERE id = ?", (provider_id,)).fetchone()
    return _format_provider_row(row)


@app.post("/api/admin/ai-providers/{provider_id}/activate")
async def activate_ai_provider(provider_id: int, user_id: str = Depends(get_current_user_id)):
    _require_owner(user_id)
    with db_session() as conn:
        exists = conn.execute("SELECT * FROM ai_providers WHERE id = ?", (provider_id,)).fetchone()
        if not exists:
            raise HTTPException(status_code=404, detail="供应商配置不存在")
        conn.execute("UPDATE ai_providers SET is_active = 0")
        conn.execute(
            "UPDATE ai_providers SET is_active = 1, updated_at = datetime('now', 'localtime') WHERE id = ?",
            (provider_id,),
        )
        row = conn.execute("SELECT * FROM ai_providers WHERE id = ?", (provider_id,)).fetchone()
    return _format_provider_row(row)


@app.delete("/api/admin/ai-providers/{provider_id}")
async def delete_ai_provider(provider_id: int, user_id: str = Depends(get_current_user_id)):
    _require_owner(user_id)
    with db_session() as conn:
        cur = conn.execute("DELETE FROM ai_providers WHERE id = ?", (provider_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="供应商配置不存在")
        # 若删除了当前生效项，自动把最新一条置为生效
        active = conn.execute("SELECT id FROM ai_providers WHERE is_active = 1 LIMIT 1").fetchone()
        if not active:
            latest = conn.execute("SELECT id FROM ai_providers ORDER BY id DESC LIMIT 1").fetchone()
            if latest:
                conn.execute("UPDATE ai_providers SET is_active = 1 WHERE id = ?", (latest["id"],))
    return {"deleted": True, "id": provider_id}


@app.post("/api/admin/ai-providers/probe")
async def probe_ai_provider_models(
    payload: AIProviderProbeRequest,
    user_id: str = Depends(get_current_user_id),
):
    """管理员探测上游 OpenAI 兼容供应商的可用模型列表，优先置顶生图模型"""
    import httpx
    import time as _time

    _require_owner(user_id)
    api_base = payload.api_base.strip().rstrip("/")
    api_key = (payload.api_key or "").strip()
    if (not api_key or "•" in api_key) and payload.provider_id:
        with db_session() as conn:
            row = conn.execute("SELECT api_key FROM ai_providers WHERE id = ?", (payload.provider_id,)).fetchone()
        if row:
            api_key = (row["api_key"] or "").strip()
    if not api_key:
        raise HTTPException(status_code=400, detail="请先填写 API Key")
    if not api_base.startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="API 地址请以 https:// 或 http:// 开头")

    t0 = _time.time()
    try:
        with httpx.Client(timeout=httpx.Timeout(18.0, connect=6.0)) as client:
            r = client.get(
                f"{api_base}/models",
                headers={"Authorization": f"Bearer {api_key}"},
            )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"连接供应商失败：{type(exc).__name__}")

    elapsed_ms = int((_time.time() - t0) * 1000)
    if r.status_code != 200:
        msg = r.text[:160]
        try:
            msg = r.json().get("error", {}).get("message", msg)
        except Exception:
            pass
        raise HTTPException(status_code=400, detail=f"探测失败 ({r.status_code})：{msg}")

    data = r.json()
    raw_list = data.get("data") if isinstance(data, dict) else (data if isinstance(data, list) else [])
    model_ids: List[str] = []
    seen = set()
    for item in raw_list or []:
        mid = item.get("id") if isinstance(item, dict) else (item if isinstance(item, str) else "")
        mid = (mid or "").strip()
        if mid and mid not in seen:
            seen.add(mid)
            model_ids.append(mid)

    img_keywords = ("image", "gpt-image", "dall-e", "flux", "imagen", "banana", "midjourney", "seedream", "ideogram", "recraft", "kolors", "jimeng", "qwen-image")

    def _is_img(m: str) -> bool:
        ml = m.lower()
        return any(k in ml for k in img_keywords)

    image_models = sorted([m for m in model_ids if _is_img(m)])
    other_models = sorted([m for m in model_ids if not _is_img(m)])
    ordered = image_models + other_models
    return {
        "ok": True,
        "elapsed_ms": elapsed_ms,
        "total": len(ordered),
        "image_models": image_models,
        "models": ordered[:120],
    }


@app.get("/api/admin/storage-stats")
async def get_admin_storage_stats(user_id: str = Depends(get_current_user_id)):
    """管理员查看云端存储占用与未保存临时图统计"""
    _require_owner(user_id)
    with db_session() as conn:
        refs = _collect_referenced_upload_paths(conn)

    def _dir_stat(d: Path) -> Dict[str, Any]:
        cnt, total_b = 0, 0
        if d.is_dir():
            for fp in d.iterdir():
                if fp.is_file() and not fp.name.startswith("."):
                    cnt += 1
                    try:
                        total_b += fp.stat().st_size
                    except Exception:
                        pass
        return {"files": cnt, "mb": round(total_b / (1024 * 1024), 2)}

    tryon_unsaved = 0
    if TRYON_OUT_DIR.is_dir():
        for fp in TRYON_OUT_DIR.iterdir():
            if fp.is_file() and not fp.name.startswith(".") and fp.resolve() not in refs:
                tryon_unsaved += 1

    return {
        "tryon_ttl_hours": TRYON_TMP_TTL_HOURS,
        "tryon_unsaved_files": tryon_unsaved,
        "dirs": {
            "original": _dir_stat(ORIGINAL_DIR),
            "cutout": _dir_stat(CUTOUT_DIR),
            "models": _dir_stat(MODEL_DIR),
            "outfits": _dir_stat(SAVED_OUTFIT_DIR),
            "tryon_tmp": _dir_stat(TRYON_OUT_DIR),
            "avatars": _dir_stat(AVATAR_DIR),
            "wear_layers": _dir_stat(WEAR_LAYER_DIR),
        },
        "memory_jobs": {
            "upload": len(_UPLOAD_JOBS),
            "iron": len(_IRON_JOBS),
            "tryon": len(_TRYON_JOBS),
            "bake": len(_BAKE_JOBS),
            "hang_cache": len(_HANG_TOP_CACHE),
        },
    }


@app.post("/api/admin/gc")
async def trigger_admin_gc(user_id: str = Depends(get_current_user_id)):
    """管理员手动立即触发一次垃圾回收"""
    _require_owner(user_id)
    return run_storage_and_memory_gc()


# ======================= 独立 Web 管理后台（零影响小程序，独立口令鉴权，支持全用户衣柜秒切） =======================

ADMIN_STATIC_DIR = BASE_DIR / "static" / "admin"
ADMIN_STATIC_DIR.mkdir(parents=True, exist_ok=True)
WEB_ADMIN_PASSWORD = os.getenv("WARDROBE_ADMIN_PASSWORD", "").strip()
_WEB_ADMIN_SIGN_KEY = (
    os.getenv("WARDROBE_ADMIN_SIGN_KEY", "").strip()
    or PROXY_SECRET
    or WEB_ADMIN_PASSWORD
    or secrets.token_hex(32)
)
_WEB_ADMIN_TOKEN_TTL = 7 * 24 * 3600
_WEB_ADMIN_LOGIN_FAILS: Dict[str, List[float]] = {}


def _get_web_admin_password() -> str:
    return (os.getenv("WARDROBE_ADMIN_PASSWORD", "").strip() or WEB_ADMIN_PASSWORD).strip()


def _sign_web_admin_token(exp_ts: int) -> str:
    payload = f"suhm-admin:{exp_ts}"
    sig = hmac.new(_WEB_ADMIN_SIGN_KEY.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    raw = f"{exp_ts}.{sig}".encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii")


def _verify_web_admin_token(token: str) -> bool:
    if not token:
        return False
    try:
        decoded = base64.urlsafe_b64decode(token.encode("ascii")).decode("utf-8")
        exp_str, sig = decoded.split(".", 1)
        exp_ts = int(exp_str)
        if exp_ts < int(time.time()):
            return False
        payload = f"suhm-admin:{exp_ts}"
        expected = hmac.new(_WEB_ADMIN_SIGN_KEY.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
        return hmac.compare_digest(sig, expected)
    except Exception:
        return False


def _require_web_admin(request: Request) -> None:
    """严格校验网页管理员令牌（绝不回落默认用户，防未授权访问）"""
    auth = (request.headers.get("Authorization") or "").strip()
    token = ""
    if auth.lower().startswith("bearer "):
        token = auth[7:].strip()
    if not token:
        token = (request.headers.get("X-Admin-Token") or "").strip()
    if token and _verify_web_admin_token(token):
        return

    # 兼容可信代理管理员调用（需同时具备正确代理密钥与 OWNER_OPENID）
    wx_openid = (request.headers.get("X-WeChat-OpenID") or "").strip()
    req_secret = (request.headers.get("X-Wardrobe-Proxy-Secret") or "").strip()
    if wx_openid and PROXY_SECRET and hmac.compare_digest(req_secret, PROXY_SECRET):
        _require_owner(wx_openid)
        return

    raise HTTPException(status_code=401, detail="管理员登录已失效，请重新输入管理口令")


def _build_storage_stats_dict() -> Dict[str, Any]:
    with db_session() as conn:
        refs = _collect_referenced_upload_paths(conn)

    def _dir_stat(d: Path) -> Dict[str, Any]:
        cnt, total_b = 0, 0
        if d.is_dir():
            for fp in d.iterdir():
                if fp.is_file() and not fp.name.startswith("."):
                    cnt += 1
                    try:
                        total_b += fp.stat().st_size
                    except Exception:
                        pass
        return {"files": cnt, "bytes": total_b, "mb": round(total_b / (1024 * 1024), 2)}

    tryon_unsaved = 0
    if TRYON_OUT_DIR.is_dir():
        for fp in TRYON_OUT_DIR.iterdir():
            if fp.is_file() and not fp.name.startswith(".") and fp.resolve() not in refs:
                tryon_unsaved += 1

    dirs = {
        "original": _dir_stat(ORIGINAL_DIR),
        "cutout": _dir_stat(CUTOUT_DIR),
        "models": _dir_stat(MODEL_DIR),
        "outfits": _dir_stat(SAVED_OUTFIT_DIR),
        "tryon_tmp": _dir_stat(TRYON_OUT_DIR),
        "avatars": _dir_stat(AVATAR_DIR),
        "wear_layers": _dir_stat(WEAR_LAYER_DIR),
    }
    total_bytes = sum(v["bytes"] for v in dirs.values())
    return {
        "tryon_ttl_hours": TRYON_TMP_TTL_HOURS,
        "tryon_unsaved_files": tryon_unsaved,
        "total_mb": round(total_bytes / (1024 * 1024), 2),
        "dirs": dirs,
        "memory_jobs": {
            "upload": len(_UPLOAD_JOBS),
            "iron": len(_IRON_JOBS),
            "tryon": len(_TRYON_JOBS),
            "bake": len(_BAKE_JOBS),
            "hang_cache": len(_HANG_TOP_CACHE),
        },
    }


@app.get("/admin", include_in_schema=False)
@app.get("/admin/", include_in_schema=False)
async def web_admin_page():
    index_file = ADMIN_STATIC_DIR / "index.html"
    if not index_file.is_file():
        raise HTTPException(status_code=404, detail="管理后台页面尚未部署")
    return FileResponse(str(index_file), headers={"Cache-Control": "no-store"})


@app.post("/api/web-admin/login")
async def web_admin_login(payload: WebAdminLoginRequest, request: Request):
    expected_pw = _get_web_admin_password()
    if not expected_pw:
        raise HTTPException(status_code=503, detail="服务尚未配置 WARDROBE_ADMIN_PASSWORD 管理口令")

    peer_ip = (request.client.host if request.client else "unknown").strip()
    real_ip = (request.headers.get("X-Real-IP") or "").strip()
    client_ip = real_ip if (real_ip and peer_ip in ("127.0.0.1", "::1")) else peer_ip
    now = time.time()
    fails = [t for t in _WEB_ADMIN_LOGIN_FAILS.get(client_ip, []) if now - t < 900]
    if len(fails) >= 10:
        _WEB_ADMIN_LOGIN_FAILS[client_ip] = fails
        raise HTTPException(status_code=429, detail="连续输错次数过多，请 15 分钟后再试")

    if not hmac.compare_digest(payload.password.strip(), expected_pw):
        fails.append(now)
        _WEB_ADMIN_LOGIN_FAILS[client_ip] = fails
        raise HTTPException(status_code=401, detail="管理口令不正确")

    _WEB_ADMIN_LOGIN_FAILS.pop(client_ip, None)
    exp_ts = int(now) + _WEB_ADMIN_TOKEN_TTL
    return {
        "ok": True,
        "token": _sign_web_admin_token(exp_ts),
        "expires_in": _WEB_ADMIN_TOKEN_TTL,
    }


@app.get("/api/web-admin/overview")
async def web_admin_overview(_: None = Depends(_require_web_admin)):
    with db_session() as conn:
        user_cnt = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        garment_cnt = conn.execute("SELECT COUNT(*) FROM garments").fetchone()[0]
        outfit_cnt = conn.execute("SELECT COUNT(*) FROM outfits").fetchone()[0]
        log_cnt = conn.execute("SELECT COUNT(*) FROM wear_logs").fetchone()[0]
    return {
        "stats": {
            "user_count": user_cnt,
            "garment_count": garment_cnt,
            "outfit_count": outfit_cnt,
            "wear_log_count": log_cnt,
        },
        "storage": _build_storage_stats_dict(),
    }


def _compute_presence(last_seen_at: Optional[str]) -> Dict[str, Any]:
    """根据用户最近一次小程序活跃时间计算实时在线状态（3 分钟内=在线，30 分钟内=刚刚活跃）。"""
    if not last_seen_at:
        return {"is_online": False, "presence": "offline", "presence_label": "离线", "last_seen_seconds": None}
    try:
        ts = time.mktime(time.strptime(str(last_seen_at)[:19], "%Y-%m-%d %H:%M:%S"))
        delta = max(0, int(time.time() - ts))
    except Exception:
        return {"is_online": False, "presence": "offline", "presence_label": "离线", "last_seen_seconds": None}
    if delta <= 180:
        return {"is_online": True, "presence": "online", "presence_label": "在线", "last_seen_seconds": delta}
    if delta <= 1800:
        mins = max(1, delta // 60)
        return {"is_online": False, "presence": "recent", "presence_label": f"{mins}分钟前活跃", "last_seen_seconds": delta}
    if delta < 86400:
        hrs = max(1, delta // 3600)
        return {"is_online": False, "presence": "offline", "presence_label": f"{hrs}小时前", "last_seen_seconds": delta}
    days = max(1, delta // 86400)
    return {"is_online": False, "presence": "offline", "presence_label": f"{days}天前", "last_seen_seconds": delta}


@app.get("/api/web-admin/users")
async def web_admin_list_users(
    q: Optional[str] = Query(default=None),
    sort: str = Query(default="active"),
    _: None = Depends(_require_web_admin),
):
    """列出全部用户及其衣柜统计和实时在线状态，供管理后台快速切换"""
    with db_session() as conn:
        rows = conn.execute(
            """
            SELECT
                u.openid, u.nickname, u.avatar_url, u.gender, u.height_cm,
                u.is_owner, u.is_registered, u.created_at, u.last_seen_at,
                (SELECT COUNT(*) FROM garments g WHERE g.user_id = u.openid) AS garment_count,
                (SELECT COUNT(*) FROM outfits o WHERE o.user_id = u.openid) AS outfit_count,
                (SELECT COUNT(*) FROM wear_logs w WHERE w.user_id = u.openid) AS wear_log_count
            FROM users u
            ORDER BY u.last_seen_at DESC, u.created_at DESC
            """
        ).fetchall()

    keyword = (q or "").strip().lower()
    items = []
    online_count = 0
    for r in rows:
        d = dict(r)
        uid_tag = _short_uid(d["openid"])
        d["uid_tag"] = uid_tag
        d["is_owner"] = bool(d.get("is_owner"))
        d["is_registered"] = bool(d.get("is_registered"))
        d.update(_compute_presence(d.get("last_seen_at")))
        if d["is_online"]:
            online_count += 1
        if keyword:
            hay = f"{d.get('nickname') or ''} {uid_tag} {d.get('openid') or ''}".lower()
            if keyword not in hay:
                continue
        items.append(d)

    if sort == "garments":
        items.sort(key=lambda x: (x["garment_count"], x["outfit_count"], x.get("last_seen_at") or ""), reverse=True)
    elif sort == "outfits":
        items.sort(key=lambda x: (x["outfit_count"], x["garment_count"], x.get("last_seen_at") or ""), reverse=True)

    return {"total": len(items), "online_count": online_count, "items": items}


@app.get("/api/web-admin/users/{target_uid}/wardrobe")
async def web_admin_user_wardrobe(
    target_uid: str,
    _: None = Depends(_require_web_admin),
):
    """按 openid 或 uid_tag 快速读取指定用户的完整衣柜、穿搭集与打卡记录"""
    with db_session() as conn:
        u = conn.execute("SELECT * FROM users WHERE openid = ?", (target_uid,)).fetchone()
        if not u:
            all_u = conn.execute("SELECT * FROM users").fetchall()
            target_up = target_uid.strip().upper().lstrip("#")
            for cand in all_u:
                if _short_uid(cand["openid"]) == target_up:
                    u = cand
                    break
        if not u:
            raise HTTPException(status_code=404, detail="未找到该用户")

        openid = u["openid"]
        g_rows = conn.execute(
            "SELECT * FROM garments WHERE user_id = ? ORDER BY is_favorite DESC, id DESC",
            (openid,),
        ).fetchall()
        o_rows = conn.execute(
            "SELECT * FROM outfits WHERE user_id = ? ORDER BY id DESC",
            (openid,),
        ).fetchall()
        w_rows = conn.execute(
            "SELECT * FROM wear_logs WHERE user_id = ? ORDER BY wear_date DESC LIMIT 60",
            (openid,),
        ).fetchall()

        garments = [_row_to_garment(r) for r in g_rows]
        outfits = [_hydrate_outfit(conn, r, openid) for r in o_rows]
        outfit_map = {o["id"]: o for o in outfits}
        wear_logs = []
        for wr in w_rows:
            wd = dict(wr)
            o = outfit_map.get(wd["outfit_id"])
            wd["outfit_name"] = o["name"] if o else "已删除穿搭"
            wd["outfit_cover"] = o.get("cover_url", "") if o else ""
            wear_logs.append(wd)

    ud = dict(u)
    ud["uid_tag"] = _short_uid(openid)
    ud["is_owner"] = bool(ud.get("is_owner"))
    ud["is_registered"] = bool(ud.get("is_registered"))
    ud.update(_compute_presence(ud.get("last_seen_at")))
    return {
        "user": ud,
        "categories": CATEGORIES,
        "garments": garments,
        "outfits": outfits,
        "wear_logs": wear_logs,
    }


@app.delete("/api/web-admin/users/{target_uid}")
async def web_admin_delete_user(
    target_uid: str,
    _: None = Depends(_require_web_admin),
):
    """安全删除普通用户及其名下全部单品、穿搭、打卡记录与关联云端文件（禁止删除管理员账号）"""
    with db_session() as conn:
        u = conn.execute("SELECT * FROM users WHERE openid = ?", (target_uid,)).fetchone()
        if not u:
            all_u = conn.execute("SELECT * FROM users").fetchall()
            target_up = target_uid.strip().upper().lstrip("#")
            for cand in all_u:
                if _short_uid(cand["openid"]) == target_up:
                    u = cand
                    break
        if not u:
            raise HTTPException(status_code=404, detail="未找到该用户")

        openid = u["openid"]
        if bool(u["is_owner"]) or (OWNER_OPENID and openid == OWNER_OPENID):
            raise HTTPException(status_code=403, detail="不能删除管理员本人账号")

        g_rows = conn.execute(
            "SELECT id, original_url, cutout_url, back_original_url, back_cutout_url, model_3d_url FROM garments WHERE user_id = ?",
            (openid,),
        ).fetchall()
        o_rows = conn.execute(
            "SELECT id, cover_url FROM outfits WHERE user_id = ?",
            (openid,),
        ).fetchall()

        old_urls: List[str] = []
        extra_paths: List[Path] = []
        if u["avatar_url"]:
            old_urls.append(u["avatar_url"])
        for gr in g_rows:
            for col in ("original_url", "cutout_url", "back_original_url", "back_cutout_url", "model_3d_url"):
                if gr[col]:
                    old_urls.append(gr[col])
            extra_paths.append(WEAR_LAYER_DIR / f"g{gr['id']}_male.png")
            extra_paths.append(WEAR_LAYER_DIR / f"g{gr['id']}_female.png")
        for orow in o_rows:
            if orow["cover_url"]:
                old_urls.append(orow["cover_url"])

        w_cur = conn.execute("DELETE FROM wear_logs WHERE user_id = ?", (openid,))
        o_cur = conn.execute("DELETE FROM outfits WHERE user_id = ?", (openid,))
        g_cur = conn.execute("DELETE FROM garments WHERE user_id = ?", (openid,))
        conn.execute("DELETE FROM users WHERE openid = ?", (openid,))

    freed_files = _safe_unlink_urls(old_urls, extra_paths=extra_paths)
    return {
        "deleted": True,
        "openid": openid,
        "uid_tag": _short_uid(openid),
        "nickname": u["nickname"] or "微信用户",
        "removed_garments": g_cur.rowcount,
        "removed_outfits": o_cur.rowcount,
        "removed_logs": w_cur.rowcount,
        "freed_files": freed_files,
    }


@app.post("/api/web-admin/gc")
async def web_admin_trigger_gc(_: None = Depends(_require_web_admin)):
    res = run_storage_and_memory_gc()
    return {"gc": res, "storage": _build_storage_stats_dict()}


@app.get("/api/web-admin/ai-providers")
async def web_admin_list_providers(_: None = Depends(_require_web_admin)):
    _ensure_default_ai_provider()
    with db_session() as conn:
        rows = conn.execute("SELECT * FROM ai_providers ORDER BY is_active DESC, id DESC").fetchall()
    items = [_format_provider_row(r) for r in rows]
    active = next((it for it in items if it["is_active"]), items[0] if items else None)
    return {"items": items, "active": active}


@app.post("/api/web-admin/ai-providers")
async def web_admin_create_provider(payload: AIProviderCreate, _: None = Depends(_require_web_admin)):
    with db_session() as conn:
        if payload.set_active:
            conn.execute("UPDATE ai_providers SET is_active = 0")
        cur = conn.execute(
            "INSERT INTO ai_providers (name, api_base, api_key, model, is_active) VALUES (?, ?, ?, ?, ?)",
            (payload.name.strip(), payload.api_base.strip().rstrip("/"), payload.api_key.strip(), payload.model.strip(), 1 if payload.set_active else 0),
        )
        row = conn.execute("SELECT * FROM ai_providers WHERE id = ?", (cur.lastrowid,)).fetchone()
    return _format_provider_row(row)


@app.put("/api/web-admin/ai-providers/{provider_id}")
async def web_admin_update_provider(provider_id: int, payload: AIProviderUpdate, _: None = Depends(_require_web_admin)):
    updates: Dict[str, Any] = {}
    if payload.name is not None:
        updates["name"] = payload.name.strip()
    if payload.api_base is not None:
        updates["api_base"] = payload.api_base.strip().rstrip("/")
    if payload.api_key is not None and payload.api_key.strip() and "..." not in payload.api_key and "•" not in payload.api_key:
        updates["api_key"] = payload.api_key.strip()
    if payload.model is not None:
        updates["model"] = payload.model.strip()
    with db_session() as conn:
        exists = conn.execute("SELECT * FROM ai_providers WHERE id = ?", (provider_id,)).fetchone()
        if not exists:
            raise HTTPException(status_code=404, detail="供应商配置不存在")
        if payload.set_active:
            conn.execute("UPDATE ai_providers SET is_active = 0")
            updates["is_active"] = 1
        elif payload.set_active is False:
            updates["is_active"] = 0
        if updates:
            set_sql = ", ".join(f"{k} = ?" for k in updates.keys()) + ", updated_at = datetime('now', 'localtime')"
            conn.execute(f"UPDATE ai_providers SET {set_sql} WHERE id = ?", [*updates.values(), provider_id])
        row = conn.execute("SELECT * FROM ai_providers WHERE id = ?", (provider_id,)).fetchone()
    return _format_provider_row(row)


@app.post("/api/web-admin/ai-providers/{provider_id}/activate")
async def web_admin_activate_provider(provider_id: int, _: None = Depends(_require_web_admin)):
    with db_session() as conn:
        exists = conn.execute("SELECT * FROM ai_providers WHERE id = ?", (provider_id,)).fetchone()
        if not exists:
            raise HTTPException(status_code=404, detail="供应商配置不存在")
        conn.execute("UPDATE ai_providers SET is_active = 0")
        conn.execute("UPDATE ai_providers SET is_active = 1, updated_at = datetime('now', 'localtime') WHERE id = ?", (provider_id,))
        row = conn.execute("SELECT * FROM ai_providers WHERE id = ?", (provider_id,)).fetchone()
    return _format_provider_row(row)


@app.delete("/api/web-admin/ai-providers/{provider_id}")
async def web_admin_delete_provider(provider_id: int, _: None = Depends(_require_web_admin)):
    with db_session() as conn:
        cur = conn.execute("DELETE FROM ai_providers WHERE id = ?", (provider_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="供应商配置不存在")
        active = conn.execute("SELECT id FROM ai_providers WHERE is_active = 1 LIMIT 1").fetchone()
        if not active:
            latest = conn.execute("SELECT id FROM ai_providers ORDER BY id DESC LIMIT 1").fetchone()
            if latest:
                conn.execute("UPDATE ai_providers SET is_active = 1 WHERE id = ?", (latest["id"],))
    return {"deleted": True, "id": provider_id}


@app.post("/api/web-admin/ai-providers/probe")
async def web_admin_probe_provider(payload: AIProviderProbeRequest, _: None = Depends(_require_web_admin)):
    import httpx
    api_base = payload.api_base.strip().rstrip("/")
    api_key = (payload.api_key or "").strip()
    if (not api_key or "•" in api_key) and payload.provider_id:
        with db_session() as conn:
            row = conn.execute("SELECT api_key FROM ai_providers WHERE id = ?", (payload.provider_id,)).fetchone()
        if row:
            api_key = (row["api_key"] or "").strip()
    if not api_key:
        raise HTTPException(status_code=400, detail="请先填写 API Key")
    if not api_base.startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="API 地址请以 https:// 或 http:// 开头")
    t0 = time.time()
    try:
        with httpx.Client(timeout=httpx.Timeout(18.0, connect=6.0)) as client:
            r = client.get(f"{api_base}/models", headers={"Authorization": f"Bearer {api_key}"})
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"连接供应商失败：{type(exc).__name__}")
    elapsed_ms = int((time.time() - t0) * 1000)
    if r.status_code != 200:
        msg = r.text[:160]
        try:
            msg = r.json().get("error", {}).get("message", msg)
        except Exception:
            pass
        raise HTTPException(status_code=400, detail=f"探测失败 ({r.status_code})：{msg}")
    data = r.json()
    raw_list = data.get("data") if isinstance(data, dict) else (data if isinstance(data, list) else [])
    model_ids, seen = [], set()
    for item in raw_list or []:
        mid = (item.get("id") if isinstance(item, dict) else (item if isinstance(item, str) else "") or "").strip()
        if mid and mid not in seen:
            seen.add(mid)
            model_ids.append(mid)
    img_keywords = ("image", "gpt-image", "dall-e", "flux", "imagen", "banana", "midjourney", "seedream", "ideogram", "recraft", "kolors", "jimeng", "qwen-image")
    is_img = lambda m: any(k in m.lower() for k in img_keywords)
    image_models = sorted([m for m in model_ids if is_img(m)])
    other_models = sorted([m for m in model_ids if not is_img(m)])
    return {"ok": True, "elapsed_ms": elapsed_ms, "total": len(model_ids), "image_models": image_models, "models": (image_models + other_models)[:120]}


_CACHE_IMAGE_BUCKETS = {
    "tryon_tmp": ("tryon", TRYON_OUT_DIR, "24h 临时试穿图"),
    "outfits": ("outfits", SAVED_OUTFIT_DIR, "永久穿搭封面"),
    "cutout": ("cutout", CUTOUT_DIR, "高清去背图"),
    "original": ("original", ORIGINAL_DIR, "衣物原图"),
    "avatars": ("avatars", AVATAR_DIR, "用户头像"),
    "wear_layers": ("wear_layers", WEAR_LAYER_DIR, "穿戴图层"),
}


@app.get("/api/web-admin/cache-images")
async def web_admin_list_cache_images(
    bucket: str = Query(default="tryon_tmp"),
    limit: int = Query(default=120, ge=1, le=300),
    _: None = Depends(_require_web_admin),
):
    """查看云端各目录缓存图片（支持 24h 临时试穿图、永久穿搭封面、去背图、原图等）"""
    if bucket not in _CACHE_IMAGE_BUCKETS:
        raise HTTPException(status_code=400, detail="不支持的图片目录")
    sub_name, target_dir, label = _CACHE_IMAGE_BUCKETS[bucket]
    with db_session() as conn:
        refs = _collect_referenced_upload_paths(conn)

    now_ts = time.time()
    entries = []
    if target_dir.is_dir():
        for fp in target_dir.iterdir():
            if not fp.is_file() or fp.name.startswith("."):
                continue
            if fp.suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp", ".bmp"):
                continue
            try:
                st = fp.stat()
            except Exception:
                continue
            rp = fp.resolve()
            is_ref = rp in refs or _is_protected_upload(rp)
            age_hours = max(0.0, (now_ts - st.st_mtime) / 3600.0)
            expires_in_hours = (
                round(max(0.0, TRYON_TMP_TTL_HOURS - age_hours), 1)
                if (bucket == "tryon_tmp" and not is_ref)
                else None
            )
            entries.append(
                {
                    "name": fp.name,
                    "url": f"/uploads/{sub_name}/{fp.name}",
                    "size_bytes": st.st_size,
                    "size_kb": round(st.st_size / 1024.0, 1),
                    "mtime": st.st_mtime,
                    "modified_at": time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime)),
                    "age_hours": round(age_hours, 1),
                    "expires_in_hours": expires_in_hours,
                    "is_referenced": is_ref,
                    "can_delete": bool(bucket == "tryon_tmp" and not is_ref),
                }
            )
    entries.sort(key=lambda x: x["mtime"], reverse=True)
    for it in entries:
        it.pop("mtime", None)
    return {
        "bucket": bucket,
        "label": label,
        "ttl_hours": TRYON_TMP_TTL_HOURS,
        "total": len(entries),
        "items": entries[:limit],
    }


@app.delete("/api/web-admin/cache-images/{bucket}/{filename}")
async def web_admin_delete_cache_image(
    bucket: str,
    filename: str,
    _: None = Depends(_require_web_admin),
):
    """安全删除单张未被保存引用的临时缓存图（仅允许删除 tryon_tmp 下未引用的临时图，绝不误删已保存资源）"""
    if bucket != "tryon_tmp":
        raise HTTPException(status_code=403, detail="为防止误删已保存衣柜资源，仅允许手动删除临时试穿图")
    if "/" in filename or "\\" in filename or ".." in filename or filename.startswith("."):
        raise HTTPException(status_code=400, detail="非法文件名")
    target = (TRYON_OUT_DIR / filename).resolve()
    try:
        target.relative_to(TRYON_OUT_DIR.resolve())
    except Exception:
        raise HTTPException(status_code=400, detail="非法路径")
    if not target.is_file():
        raise HTTPException(status_code=404, detail="图片不存在或已被清理")
    with db_session() as conn:
        refs = _collect_referenced_upload_paths(conn)
    if target in refs or _is_protected_upload(target):
        raise HTTPException(status_code=409, detail="该图片已被穿搭保存引用，受保护不可删除")
    size = target.stat().st_size
    target.unlink()
    return {
        "deleted": True,
        "name": filename,
        "freed_kb": round(size / 1024.0, 1),
        "storage": _build_storage_stats_dict(),
    }
