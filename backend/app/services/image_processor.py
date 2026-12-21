import base64
import io
import math
import os
from collections import deque
from pathlib import Path
from typing import Dict, Tuple

import httpx
from app.config import LOCAL_GPU_WORKER_URL

# 避免 Windows 下 pymatting/numba 触发 LLVM 内存段分配冲突（我们不使用 alpha_matting）
os.environ.setdefault("NUMBA_DISABLE_JIT", "1")

import numpy as np
from PIL import Image, ImageFilter, ImageOps

try:
    from scipy import ndimage as ndi  # type: ignore
except Exception:
    ndi = None

try:
    from rembg import new_session as rembg_new_session, remove as rembg_remove  # type: ignore
    HAS_REMBG = True
except Exception:
    rembg_remove = None
    rembg_new_session = None
    HAS_REMBG = False

_REMBG_SESSION = None


def _get_rembg_session():
    global _REMBG_SESSION
    if _REMBG_SESSION is None and rembg_new_session is not None:
        preferred = os.getenv("REMBG_MODEL", "").strip()
        candidates = (
            [preferred] if preferred else []
        ) + ["birefnet-general-lite", "isnet-general-use", "silueta", "u2net"]
        seen = set()
        for model_name in candidates:
            if not model_name or model_name in seen:
                continue
            seen.add(model_name)
            try:
                _REMBG_SESSION = (rembg_new_session(model_name), model_name)
                return _REMBG_SESSION
            except Exception:
                continue
    return _REMBG_SESSION or (None, "local")


# 常见穿搭色彩库（用于自动识别衣物主色）
COLOR_PALETTE = [
    ("象牙白", (245, 243, 238)),
    ("纯白", (252, 252, 252)),
    ("燕麦米", (226, 214, 195)),
    ("浅灰", (195, 198, 202)),
    ("高级灰", (130, 134, 140)),
    ("炭黑", (46, 48, 54)),
    ("曜石黑", (22, 22, 25)),
    ("卡其棕", (184, 152, 114)),
    ("焦糖棕", (152, 92, 54)),
    ("深咖色", (88, 58, 42)),
    ("雾霾蓝", (118, 146, 174)),
    ("牛仔蓝", (78, 108, 148)),
    ("藏青蓝", (38, 52, 82)),
    ("浅天蓝", (166, 202, 232)),
    ("鼠尾草绿", (138, 162, 140)),
    ("军绿色", (88, 102, 74)),
    ("奶油黄", (242, 224, 158)),
    ("酒红色", (128, 38, 48)),
    ("砖红色", (184, 78, 62)),
    ("樱花粉", (236, 186, 196)),
    ("香芋紫", (176, 156, 204)),
]


def _closest_color_name(rgb: Tuple[int, int, int]) -> Tuple[str, str]:
    r, g, b = rgb
    best_name = "燕麦米"
    best_dist = float("inf")
    for name, (pr, pg, pb) in COLOR_PALETTE:
        dist = math.sqrt((r - pr) ** 2 * 2 + (g - pg) ** 2 * 4 + (b - pb) ** 2 * 3)
        if dist < best_dist:
            best_dist = dist
            best_name = name
    hex_code = f"#{r:02X}{g:02X}{b:02X}"
    return best_name, hex_code


def _fill_small_holes(fg_mask: np.ndarray, max_hole_rel: float = 0.015) -> np.ndarray:
    """回填衣物内部误扣的细小孔洞（例如反光金属纽扣、印花/Logo），同时保留大面积镂空"""
    bg = ~fg_mask
    h, w = bg.shape
    fg_area = max(1, int(np.sum(fg_mask)))
    labels = np.zeros((h, w), dtype=np.int32)
    cur_label = 0
    out = fg_mask.copy()

    for y in range(h):
        for x in range(w):
            if bg[y, x] and labels[y, x] == 0:
                cur_label += 1
                q = deque([(y, x)])
                labels[y, x] = cur_label
                pts = []
                touches_border = False
                while q:
                    cy, cx = q.popleft()
                    pts.append((cy, cx))
                    if cy == 0 or cy == h - 1 or cx == 0 or cx == w - 1:
                        touches_border = True
                    for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                        ny, nx = cy + dy, cx + dx
                        if 0 <= ny < h and 0 <= nx < w and bg[ny, nx] and labels[ny, nx] == 0:
                            labels[ny, nx] = cur_label
                            q.append((ny, nx))
                if not touches_border and len(pts) <= fg_area * max_hole_rel:
                    for py, px in pts:
                        out[py, px] = True
    return out


def _keep_main_components(fg_mask: np.ndarray, min_rel_area: float = 0.06) -> np.ndarray:
    """过滤背景里孤立的细小噪点/木纹结巴，同时保留鞋子等双主体衣物"""
    h, w = fg_mask.shape
    labels = np.zeros((h, w), dtype=np.int32)
    areas = {}
    cur_label = 0

    for y in range(h):
        for x in range(w):
            if fg_mask[y, x] and labels[y, x] == 0:
                cur_label += 1
                q = deque([(y, x)])
                labels[y, x] = cur_label
                cnt = 0
                while q:
                    cy, cx = q.popleft()
                    cnt += 1
                    for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                        ny, nx = cy + dy, cx + dx
                        if 0 <= ny < h and 0 <= nx < w and fg_mask[ny, nx] and labels[ny, nx] == 0:
                            labels[ny, nx] = cur_label
                            q.append((ny, nx))
                areas[cur_label] = cnt

    if not areas:
        return fg_mask
    max_area = max(areas.values())
    keep_ids = {k for k, v in areas.items() if v >= max_area * min_rel_area}
    out = np.zeros_like(fg_mask, dtype=np.bool_)
    for k in keep_ids:
        out |= labels == k
    return out


def _smart_local_remove_bg(img: Image.Image) -> Image.Image:
    """
    阴影鲁棒本地抠图算法（当未安装 rembg 时自动启用）：
    1. 若原图已带有效透明通道，直接保留。
    2. 结合 RGB 颜色距离 + 阴影不变色度距离（Chromaticity，能精准识别衣服投在桌面/地板上的阴影），
       配合边框泛洪 + 腋下/袖间封闭背景识别 + 最大连通域去噪，让实拍照片也能干干净净去背。
    """
    rgba = img.convert("RGBA")
    arr = np.array(rgba)
    h, w, _ = arr.shape

    alpha = arr[:, :, 3]
    if np.mean(alpha < 20) > 0.08:
        return rgba

    work_max = 360
    scale = min(1.0, work_max / max(h, w))
    sw, sh = max(32, int(w * scale)), max(32, int(h * scale))
    small = rgba.resize((sw, sh), Image.Resampling.BILINEAR)
    s_rgb = np.array(small)[:, :, :3].astype(np.float32)

    # 亮度与归一化色度（阴影几乎不改变 R/L, G/L, B/L 的比值）
    s_lum = np.mean(s_rgb, axis=2, keepdims=True)
    s_chroma = s_rgb / (s_lum + 18.0)

    # 采样四条 6px 宽边框像素作为背景统计基准
    bw = max(3, min(8, sw // 30))
    bh = max(3, min(8, sh // 30))
    border_rgb = np.concatenate(
        [
            s_rgb[:bh, :, :].reshape(-1, 3),
            s_rgb[-bh:, :, :].reshape(-1, 3),
            s_rgb[:, :bw, :].reshape(-1, 3),
            s_rgb[:, -bw:, :].reshape(-1, 3),
        ],
        axis=0,
    )
    border_lum = np.mean(border_rgb, axis=1, keepdims=True)
    border_chroma = border_rgb / (border_lum + 18.0)

    bg_rgb_med = np.median(border_rgb, axis=0)
    bg_lum_med = float(np.median(border_lum))
    bg_chroma_med = np.median(border_chroma, axis=0)
    bg_rgb_std = float(np.clip(np.mean(np.std(border_rgb, axis=0)), 10.0, 38.0))
    bg_chroma_std = float(np.clip(np.mean(np.std(border_chroma, axis=0)), 0.025, 0.09))

    dist_rgb = np.linalg.norm(s_rgb - bg_rgb_med, axis=2)
    dist_chroma = np.linalg.norm(s_chroma - bg_chroma_med, axis=2)
    lum_ratio = s_lum[:, :, 0] / max(1.0, bg_lum_med)

    # 背景判定条件：
    # A) 颜色直接接近背景；或
    # B) 属于背景投射阴影（色度高度一致，亮度在背景的 35%~115% 之间）
    is_bg_like = (dist_rgb < max(36.0, bg_rgb_std * 2.4)) | (
        (dist_chroma < max(0.085, bg_chroma_std * 2.6)) & (lum_ratio > 0.35) & (lum_ratio < 1.18)
    )

    # 采样画面中心区域估算前景衣物参考色，防止误删与背景同色系的衣物本体
    cy0, cy1 = int(sh * 0.35), int(sh * 0.65)
    cx0, cx1 = int(sw * 0.35), int(sw * 0.65)
    center_rgb = s_rgb[cy0:cy1, cx0:cx1, :].reshape(-1, 3)
    center_chroma = s_chroma[cy0:cy1, cx0:cx1, :].reshape(-1, 3)
    fg_rgb_med = np.median(center_rgb, axis=0)
    fg_chroma_med = np.median(center_chroma, axis=0)
    fg_bg_sep = float(np.linalg.norm(fg_chroma_med - bg_chroma_med))

    # 1) 边框泛洪填充去除外围背景 + 阴影
    is_bg = np.zeros((sh, sw), dtype=np.bool_)
    visited = np.zeros((sh, sw), dtype=np.bool_)
    q = deque()
    for x in range(sw):
        for y in (0, sh - 1):
            if is_bg_like[y, x]:
                visited[y, x] = True
                is_bg[y, x] = True
                q.append((y, x))
    for y in range(sh):
        for x in (0, sw - 1):
            if not visited[y, x] and is_bg_like[y, x]:
                visited[y, x] = True
                is_bg[y, x] = True
                q.append((y, x))

    step_thresh = max(22.0, bg_rgb_std * 1.25)
    while q:
        cy, cx = q.popleft()
        c_pix = s_rgb[cy, cx]
        for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            ny, nx = cy + dy, cx + dx
            if 0 <= ny < sh and 0 <= nx < sw and not visited[ny, nx]:
                if is_bg_like[ny, nx]:
                    visited[ny, nx] = True
                    is_bg[ny, nx] = True
                    q.append((ny, nx))
                elif dist_chroma[ny, nx] < max(0.11, bg_chroma_std * 3.1) and float(np.linalg.norm(s_rgb[ny, nx] - c_pix)) < step_thresh:
                    visited[ny, nx] = True
                    is_bg[ny, nx] = True
                    q.append((ny, nx))

    # 2) 如果衣物主色与背景色度有明显区分，同时清理袖子与衣身夹缝里的封闭背景阴影
    if fg_bg_sep > 0.12:
        dist_to_fg_chroma = np.linalg.norm(s_chroma - fg_chroma_med, axis=2)
        dist_to_fg_rgb = np.linalg.norm(s_rgb - fg_rgb_med, axis=2)
        enclosed_bg = (
            is_bg_like
            & (dist_chroma < dist_to_fg_chroma * 0.65)
            & (dist_to_fg_rgb > 42.0)
        )
        is_bg |= enclosed_bg

    # 3) 前景去噪：保留主要连通块，去掉背景边角残留的小木结/杂点
    fg_bool = ~is_bg
    if float(np.mean(fg_bool)) < 0.06:
        yy, xx = np.ogrid[:sh, :sw]
        ellip = ((yy - sh / 2.0) / (sh * 0.44)) ** 2 + ((xx - sw / 2.0) / (sw * 0.44)) ** 2
        fg_mask = np.clip(1.0 - (ellip - 0.85) * 3.0, 0.0, 1.0)
    else:
        fg_bool = _keep_main_components(fg_bool, min_rel_area=0.06)
        fg_bool = _fill_small_holes(fg_bool, max_hole_rel=0.015)
        # 轻微向内收缩 1px 消除极细的木色溢边，再柔和羽化
        eroded = fg_bool.copy()
        eroded[1:-1, 1:-1] = (
            fg_bool[1:-1, 1:-1]
            & fg_bool[:-2, 1:-1]
            & fg_bool[2:, 1:-1]
            & fg_bool[1:-1, :-2]
            & fg_bool[1:-1, 2:]
        )
        fg_mask = eroded.astype(np.float32)

    mask_img = Image.fromarray((fg_mask * 255).astype(np.uint8), mode="L")
    mask_img = mask_img.filter(ImageFilter.MedianFilter(size=3))
    mask_img = mask_img.filter(ImageFilter.GaussianBlur(radius=1.0))
    mask_full = mask_img.resize((w, h), Image.Resampling.BILINEAR)

    arr[:, :, 3] = np.array(mask_full)
    return Image.fromarray(arr, mode="RGBA")


def _repair_rembg_garment_mask(src_rgba: Image.Image, cutout_rgba: Image.Image) -> Image.Image:
    """
    修复深度抠图在“浅色条纹 / 白底白衣”场景下把浅色条纹误判成透明的问题：
    - 当某区域被深色衣身在垂直方向（或 45° 袖口斜向）夹在中间，且与四边背景色存在可分辨差异时，
      自动恢复为实体衣物前景，同时保持腋下/裤腿等外露开放空隙的透明状态。
    """
    orig = np.array(src_rgba.convert("RGBA"))
    cut = np.array(cutout_rgba.convert("RGBA"))
    h, w = orig.shape[:2]
    a_raw = cut[:, :, 3]
    mask = a_raw > 110

    if not np.any(mask):
        return cutout_rgba

    # 1) 垂直方向夹心区域（上/下均有实体衣物，完美覆盖横条纹衣身）
    has_above = np.maximum.accumulate(mask, axis=0)
    has_below = np.maximum.accumulate(mask[::-1, :], axis=0)[::-1, :]
    vert_bracket = has_above & has_below

    # 2) 水平方向夹心区域
    has_left = np.maximum.accumulate(mask, axis=1)
    has_right = np.maximum.accumulate(mask[:, ::-1], axis=1)[:, ::-1]
    horiz_bracket = has_left & has_right

    # 3) 45° 对角线夹心区域（专门覆盖斜向短袖/长袖上的白色条纹）
    diag_bracket = np.zeros((h, w), dtype=np.bool_)
    if ndi is not None:
        # 用 25°~60° 对角双向闭运算桥接斜袖上的浅色条纹，再限制在边框背景色差内
        k_size = max(15, min(55, int(min(h, w) * 0.085)))
        k_diag1 = np.eye(k_size, dtype=np.bool_)
        k_diag2 = k_diag1[:, ::-1]
        c1 = ndi.binary_closing(mask, structure=k_diag1)
        c2 = ndi.binary_closing(mask, structure=k_diag2)
        diag_bracket = (c1 | c2) & (~mask)

    rgb = orig[:, :, :3].astype(np.float32)
    bw = max(4, min(8, w // 40))
    bh = max(4, min(8, h // 40))
    border = np.concatenate(
        [
            rgb[:bh, :, :].reshape(-1, 3),
            rgb[-bh:, :, :].reshape(-1, 3),
            rgb[:, :bw, :].reshape(-1, 3),
            rgb[:, -bw:, :].reshape(-1, 3),
        ],
        axis=0,
    )
    bg_med = np.median(border, axis=0)
    bg_std = float(np.mean(np.std(border, axis=0)))

    # 仅在「纯色棚拍背景（四周颜色方差极低）」时启用条纹夹心拓扑修复；
    # 普通居家复杂背景（床单/木桌/地毯/杂物，方差高）直接信任深度模型原始边缘，防止腋下/帽侧把床单误填进来！
    if bg_std > 16.0:
        repaired = mask
        if ndi is not None:
            # 仅填补衣物内部极小封闭孔洞（如扣眼/高光点），不改变外轮廓
            filled = ndi.binary_fill_holes(repaired)
            holes = filled & (~repaired)
            if np.sum(holes) < mask.size * 0.015:
                repaired = filled
        a_boosted = np.clip((a_raw.astype(np.float32) - 24.0) * 1.45, 0.0, 255.0).astype(np.uint8)
        new_alpha = np.where(repaired, np.maximum(a_boosted, 255), a_boosted)
        alpha_img = Image.fromarray(new_alpha, mode="L").filter(ImageFilter.GaussianBlur(radius=0.5))
        out = orig.copy()
        out[:, :, 3] = np.array(alpha_img)
        return Image.fromarray(out, mode="RGBA")

    dist_bg = np.linalg.norm(rgb - bg_med, axis=2)

    # 仅恢复夹心区域内与纯背景有色差/亮度差的衣物浅色条纹或内衬
    stripe_fill = ((vert_bracket & (~mask)) & ((dist_bg > 6.5) | (horiz_bracket & (dist_bg > 3.5)))) | (
        diag_bracket & (dist_bg > 6.5)
    )
    repaired = mask | stripe_fill
    if ndi is not None:
        repaired = ndi.binary_fill_holes(repaired)
    else:
        repaired = _fill_small_holes(repaired, max_hole_rel=0.05)

    # 组合平滑后的实体 alpha：原图强前景 + 修复回来的条纹区统一拉满不透明度，边缘保留柔和过渡
    a_boosted = np.clip((a_raw.astype(np.float32) - 28.0) * 1.55, 0.0, 255.0).astype(np.uint8)
    new_alpha = np.where(repaired, np.maximum(a_boosted, 255), a_boosted)
    # 轻微平滑修复边缘避免硬锯齿
    alpha_img = Image.fromarray(new_alpha, mode="L").filter(ImageFilter.GaussianBlur(radius=0.6))
    out = orig.copy()
    out[:, :, 3] = np.array(alpha_img)
    return Image.fromarray(out, mode="RGBA")


def _isolate_dominant_garment(
    cutout_rgba: Image.Image, category: str = "top", strict: bool = True
) -> Image.Image:
    """
    抗背景污染核心算法（中心主角锁定 + 边缘杂物剥离）：
    - 普通人居家随手拍常见污染：床边枕头、充电线、手机、桌面水杯、衣柜旁边的其他衣服、地板拖鞋。
    - 对所有前景连通块计算「面积 × 中心贴近度 × 边缘污染惩罚」综合分，
      锁定中心主角衣物并剔除边缘孤立杂物（保留与主角极近的领带/鞋带/抽绳等微小附属块）。
    """
    arr = np.array(cutout_rgba.convert("RGBA"))
    h, w = arr.shape[:2]
    alpha = arr[:, :, 3]
    fg = alpha > 90
    if np.sum(fg) < 80:
        return cutout_rgba

    if ndi is not None:
        labeled, num = ndi.label(fg)
    else:
        return cutout_rgba

    if num <= 1:
        return cutout_rgba

    total_px = float(h * w)
    border_margin = max(3, int(min(h, w) * 0.012))
    border_mask = np.zeros((h, w), dtype=np.bool_)
    border_mask[:border_margin, :] = True
    border_mask[-border_margin:, :] = True
    border_mask[:, :border_margin] = True
    border_mask[:, -border_margin:] = True

    objs = ndi.find_objects(labeled)
    candidates = []
    for idx, sl in enumerate(objs, start=1):
        if sl is None:
            continue
        ys, xs = sl
        comp_sub = labeled[ys, xs] == idx
        area = int(np.sum(comp_sub))
        if area < 40:
            continue
        area_ratio = area / total_px

        # 质心与画面中心 (0.5, 0.5) 距离
        yy, xx = np.nonzero(comp_sub)
        cy = (ys.start + float(np.mean(yy))) / h
        cx = (xs.start + float(np.mean(xx))) / w
        dist_center = math.hypot(cx - 0.5, cy - 0.5)  # 0 ~ 0.707

        # 判断是否贴边严重（枕头/桌面/床头柜/旁边衣角常贴在画框四周边缘）
        border_hits = int(np.sum(comp_sub & border_mask[ys, xs]))
        perim_est = max(1.0, 2.0 * ((ys.stop - ys.start) + (xs.stop - xs.start)))
        border_ratio = border_hits / perim_est

        # 中心贴近权重 + 贴边惩罚（但主体本身很大占 >25% 时不过度惩罚）
        center_weight = max(0.25, 1.45 - 1.35 * dist_center)
        edge_penalty = 0.32 if (border_ratio > 0.14 and area_ratio < 0.22) else (0.65 if border_ratio > 0.24 else 1.0)
        score = area_ratio * center_weight * edge_penalty

        candidates.append(
            {
                "id": idx,
                "area": area,
                "area_ratio": area_ratio,
                "bbox": (xs.start, ys.start, xs.stop, ys.stop),
                "cx": cx,
                "cy": cy,
                "border_ratio": border_ratio,
                "score": score,
            }
        )

    if not candidates:
        return cutout_rgba

    candidates.sort(key=lambda c: c["score"], reverse=True)
    main = candidates[0]
    mx0, my0, mx1, my1 = main["bbox"]
    pad_x = max(12, int((mx1 - mx0) * 0.08))
    pad_y = max(12, int((my1 - my0) * 0.08))

    keep_ids = {main["id"]}
    for c in candidates[1:]:
        if not strict:
            # 宽松模式：保留未贴边且面积 >= 主体 18% 的次级块
            if c["area"] >= main["area"] * 0.18 and c["border_ratio"] < 0.12:
                keep_ids.add(c["id"])
            continue

        # 严格抗污染模式：
        # 1) 贴在画面边缘的孤立物体（枕头/线材/水杯/另一只鞋边缘）一律丢弃
        if c["border_ratio"] > 0.06:
            continue
        # 2) 仅保留紧贴主角包围盒内部/极近距离的小附属件（如帽子抽绳、鞋带头、分离纽扣）
        x0, y0, x1, y1 = c["bbox"]
        near_main = (
            x1 >= mx0 - pad_x
            and x0 <= mx1 + pad_x
            and y1 >= my0 - pad_y
            and y0 <= my1 + pad_y
        )
        if near_main and c["area"] <= main["area"] * 0.25:
            keep_ids.add(c["id"])

    keep_mask = np.isin(labeled, list(keep_ids))
    # 轻微膨胀 1px 保留原始抗锯齿羽化边缘
    keep_soft = ndi.binary_dilation(keep_mask, iterations=2)
    out = arr.copy()
    out[:, :, 3] = np.where(keep_soft, alpha, 0)
    return Image.fromarray(out, mode="RGBA")


def _strip_top_hanger_hook(cutout_rgba: Image.Image, category: str = "top") -> Image.Image:
    """
    挂拍衣物自动剥离顶部细长衣架挂钩：
    检测前景外接框最顶部 16% 区域，如果存在明显细于衣宽 13% 的孤立竖杆/挂钩，自动平滑裁去而不伤领口。
    """
    if category not in ("top", "outer", "dress"):
        return cutout_rgba

    arr = np.array(cutout_rgba.convert("RGBA"))
    alpha = arr[:, :, 3]
    fg = alpha > 110
    ys, xs = np.nonzero(fg)
    if len(ys) < 200:
        return cutout_rgba

    y_min, y_max = int(ys.min()), int(ys.max())
    x_min, x_max = int(xs.min()), int(xs.max())
    gh = y_max - y_min + 1
    gw = x_max - x_min + 1
    if gh < 60 or gw < 60:
        return cutout_rgba

    scan_rows = max(6, int(gh * 0.14))
    cut_until = None
    narrow_streak = 0
    for dy in range(scan_rows):
        row_xs = np.nonzero(fg[y_min + dy, x_min : x_max + 1])[0]
        if len(row_xs) == 0:
            continue
        span = int(row_xs.max() - row_xs.min() + 1)
        # 仅剥离真正细长的金属/塑料衣架挂钩（跨度极窄 < 6.5% 衣宽且非实心宽帽顶）
        if span < gw * 0.065 and len(row_xs) < gw * 0.045:
            narrow_streak += 1
            cut_until = y_min + dy
        else:
            if narrow_streak >= max(5, int(gh * 0.03)):
                break
            else:
                cut_until = None
                break

    if cut_until is not None and narrow_streak >= max(5, int(gh * 0.03)):
        out = arr.copy()
        out[: cut_until + 1, :, 3] = 0
        return Image.fromarray(out, mode="RGBA")
    return cutout_rgba


def _defringe_and_studio_light(
    cutout_rgba: Image.Image, enhance_light: bool = True
) -> Image.Image:
    """
    边缘去杂色溢边 + 柔和棚拍光影校正：
    1) 对半透明最外 1px 边缘柔和收敛 alpha，去除杂乱背景（如黄床单/绿草地）染到衣物边缘的色边；
    2) 仅对前景像素做克制的白平衡纠偏（修正卧室偏黄/偏暗灯）+ 轻提亮 + 微锐化，不改变衣物本色。
    """
    arr = np.array(cutout_rgba.convert("RGBA"))
    alpha = arr[:, :, 3]
    fg_core = alpha > 170
    if np.sum(fg_core) < 120:
        return cutout_rgba

    # 1) 边缘轻微去溢边（拉紧极弱残影 alpha < 22 -> 0）
    a_clean = np.where(alpha < 22, 0, alpha).astype(np.uint8)
    arr[:, :, 3] = a_clean

    if not enhance_light:
        return Image.fromarray(arr, mode="RGBA")

    rgb = arr[:, :, :3].astype(np.float32)
    core_px = rgb[fg_core]

    # 2) 克制白平衡：仅当高光区出现明显暖黄/冷蓝偏色时修正 35%，避免把真黄色/蓝色衣服洗灰
    lum = 0.299 * core_px[:, 0] + 0.587 * core_px[:, 1] + 0.114 * core_px[:, 2]
    p85 = float(np.percentile(lum, 85))
    hi_px = core_px[lum >= p85]
    if len(hi_px) >= 30:
        hi_mean = np.mean(hi_px, axis=0)
        hi_sat = (float(hi_mean.max()) - float(hi_mean.min())) / max(1.0, float(hi_mean.max()))
        # 仅对“近似中性高光但略偏色”的场景柔和纠偏（强纯色高饱和衣物跳过）
        if hi_sat < 0.24 and float(hi_mean.mean()) > 90.0:
            target = float(np.mean(hi_mean))
            gains = np.clip(target / np.maximum(hi_mean, 1.0), 0.88, 1.14)
            blended_gains = 1.0 + (gains - 1.0) * 0.42
            rgb *= blended_gains.reshape(1, 1, 3)

    # 3) 暗光照片柔和提亮（如果平均亮度偏低 < 115，轻微提亮暗部，不过曝高光）
    mean_lum = float(np.mean(lum))
    if mean_lum < 118.0:
        gamma = max(0.76, min(0.95, 0.78 + (mean_lum / 118.0) * 0.17))
        rgb_norm = np.clip(rgb / 255.0, 0.0, 1.0)
        rgb = (np.power(rgb_norm, gamma) * 255.0)

    # 4) 轻度局部对比度增强（仅前景）
    rgb = np.clip((rgb - 128.0) * 1.04 + 128.0, 0.0, 255.0).astype(np.uint8)
    out_img = Image.fromarray(np.dstack([rgb, a_clean]), mode="RGBA")
    # 轻微锐化面料纹理，保持 alpha 通道不变
    sharp_rgb = out_img.convert("RGB").filter(ImageFilter.UnsharpMask(radius=1.1, percent=65, threshold=4))
    r_arr = np.array(sharp_rgb)
    return Image.fromarray(np.dstack([r_arr, a_clean]), mode="RGBA")


def remove_background_and_center(
    image_bytes: bytes,
    canvas_size: int = 768,
    category: str = "top",
    clean_mode: str = "smart",
    enhance_light: bool = True,
) -> Tuple[Image.Image, Dict[str, str]]:
    """
    输入原始照片字节 -> 若本地 RTX 4060 Ti GPU 节点在线则优先走 BiRefNet-GPU / SegFormer 自拍抠衣 ->
    离线时自动无感回落到云端 ISNet + 抗背景污染主角锁定 -> 挂拍衣架剥离 -> 棚拍光影校正 -> 居中标准化。
    """
    if LOCAL_GPU_WORKER_URL:
        try:
            read_timeout = 65.0 if clean_mode == "selfie_flatlay" else 35.0
            with httpx.Client(timeout=httpx.Timeout(read_timeout, connect=1.5)) as client:
                r = client.post(
                    f"{LOCAL_GPU_WORKER_URL}/gpu/cutout",
                    files={"file": ("garment.jpg", image_bytes, "image/jpeg")},
                    data={
                        "category": category,
                        "clean_mode": clean_mode,
                        "enhance_light": "true" if enhance_light else "false",
                        "canvas_size": str(canvas_size),
                    },
                )
                if r.status_code == 200:
                    payload = r.json()
                    if payload.get("ok") and payload.get("png_base64"):
                        png_bytes = base64.b64decode(payload["png_base64"])
                        img = Image.open(io.BytesIO(png_bytes)).convert("RGBA")
                        return img, {
                            "cutout_engine": payload.get("engine", "rtx4060ti-gpu"),
                            "clean_mode": clean_mode,
                            "enhance_light": str(bool(enhance_light)),
                            "color_name": payload.get("color_name", "燕麦米"),
                            "color_hex": payload.get("color_hex", "#E2D6C3"),
                        }
        except Exception:
            # 本地 GPU 节点未开机或未连隧道时，无感降级到云端 CPU 引擎
            pass

    src = Image.open(io.BytesIO(image_bytes))
    src = ImageOps.exif_transpose(src)

    # 限制过大原图，兼顾清晰度与处理速度
    src.thumbnail((1280, 1280), Image.Resampling.LANCZOS)

    engine = "local-smart-cutout"
    if HAS_REMBG and rembg_remove is not None:
        try:
            sess, model_name = _get_rembg_session()
            cutout = rembg_remove(src, session=sess) if sess is not None else rembg_remove(src)
            if not isinstance(cutout, Image.Image):
                cutout = Image.open(io.BytesIO(cutout))
            if model_name.startswith("birefnet"):
                cutout = cutout.convert("RGBA")
            else:
                cutout = _repair_rembg_garment_mask(src, cutout)
            engine = f"rembg-{model_name}"
        except Exception:
            cutout = _smart_local_remove_bg(src)
    else:
        cutout = _smart_local_remove_bg(src)

    # 1) 抗杂物污染：锁定画面中心主角，剔除边缘床单/枕头/线材/水杯/旁衣等杂物
    cutout = _isolate_dominant_garment(cutout, category=category, strict=(clean_mode != "keep_all"))

    # 2) 挂拍上衣/外套/裙装自动剥离顶部细长衣架挂钩
    if clean_mode != "keep_all":
        cutout = _strip_top_hanger_hook(cutout, category=category)

    # 3) 边缘去背景色溢出 + 柔和棚拍白平衡提亮
    cutout = _defringe_and_studio_light(cutout, enhance_light=enhance_light)

    # 提取主色（在白平衡校正后的纯前景上提取，卧室黄光下识别更准）
    color_name, color_hex = extract_dominant_color(cutout)

    # 裁切到前景最小外接框并居中放到正方形画布中（四周留白 10%）
    alpha = cutout.split()[-1]
    bbox = alpha.getbbox()
    if bbox:
        cropped = cutout.crop(bbox)
    else:
        cropped = cutout

    cw, ch = cropped.size
    inner_max = int(canvas_size * 0.82)
    ratio = min(inner_max / max(1, cw), inner_max / max(1, ch))
    nw, nh = max(1, int(cw * ratio)), max(1, int(ch * ratio))
    resized = cropped.resize((nw, nh), Image.Resampling.LANCZOS)

    canvas = Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
    offset_x = (canvas_size - nw) // 2
    offset_y = (canvas_size - nh) // 2
    canvas.paste(resized, (offset_x, offset_y), resized)

    return canvas, {
        "cutout_engine": engine,
        "clean_mode": clean_mode,
        "enhance_light": str(bool(enhance_light)),
        "color_name": color_name,
        "color_hex": color_hex,
    }


def extract_dominant_color(rgba_img: Image.Image) -> Tuple[str, str]:
    small = rgba_img.copy()
    small.thumbnail((120, 120), Image.Resampling.BILINEAR)
    arr = np.array(small)
    mask = arr[:, :, 3] > 180
    if np.sum(mask) < 10:
        return "燕麦米", "#E2D6C3"

    pixels = arr[:, :, :3][mask].astype(np.float32)
    # 过滤极端过曝高光和纯黑阴影后取中位数更贴近人眼所见颜色
    lum = 0.299 * pixels[:, 0] + 0.587 * pixels[:, 1] + 0.114 * pixels[:, 2]
    mid = pixels[(lum > 18) & (lum < 248)]
    if len(mid) < 20:
        mid = pixels
    rgb = tuple(int(v) for v in np.median(mid, axis=0))
    return _closest_color_name(rgb)


def save_cutout_png(img: Image.Image, output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(output_path), format="PNG", optimize=True)
