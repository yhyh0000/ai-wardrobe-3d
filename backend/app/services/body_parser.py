import io
import os
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

os.environ.setdefault("NUMBA_DISABLE_JIT", "1")

import httpx
import numpy as np
import onnxruntime as ort
from PIL import Image, ImageFilter, ImageOps

from app.config import UPLOAD_DIR
from app.services.image_processor import (
    HAS_REMBG,
    _get_rembg_session,
    extract_dominant_color,
    rembg_remove,
    save_cutout_png,
)

PARSE_TMP_DIR = UPLOAD_DIR / "parsed"
AVATAR_DIR = UPLOAD_DIR / "avatars"
MODEL_CACHE_DIR = Path.home() / ".wardrobe_models"
PARSE_TMP_DIR.mkdir(parents=True, exist_ok=True)
AVATAR_DIR.mkdir(parents=True, exist_ok=True)
MODEL_CACHE_DIR.mkdir(parents=True, exist_ok=True)

SEGFORMER_ONNX_PATH = MODEL_CACHE_DIR / "segformer_b2_clothes.onnx"
SEGFORMER_ONNX_URLS = [
    "https://huggingface.co/mattmdjaga/segformer_b2_clothes/resolve/main/onnx/model.onnx",
    "https://hf-mirror.com/mattmdjaga/segformer_b2_clothes/resolve/main/onnx/model.onnx",
]

_SEG_SESSION: Optional[ort.InferenceSession] = None

# mattmdjaga/segformer_b2_clothes 18 类标签映射：
# 0:Background, 1:Hat, 2:Hair, 3:Sunglasses, 4:Upper-clothes, 5:Skirt, 6:Pants, 7:Dress,
# 8:Belt, 9:Left-shoe, 10:Right-shoe, 11:Face, 12:Left-leg, 13:Right-leg, 14:Left-arm, 15:Right-arm, 16:Bag, 17:Scarf


def _ensure_segformer_onnx() -> Path:
    if SEGFORMER_ONNX_PATH.exists() and SEGFORMER_ONNX_PATH.stat().st_size > 50_000_000:
        return SEGFORMER_ONNX_PATH

    tmp_path = SEGFORMER_ONNX_PATH.with_suffix(".onnx.tmp")
    last_err = None
    for url in SEGFORMER_ONNX_URLS:
        try:
            with httpx.stream("GET", url, follow_redirects=True, timeout=120.0) as resp:
                resp.raise_for_status()
                with open(tmp_path, "wb") as f:
                    for chunk in resp.iter_bytes(chunk_size=1024 * 256):
                        f.write(chunk)
            tmp_path.replace(SEGFORMER_ONNX_PATH)
            return SEGFORMER_ONNX_PATH
        except Exception as e:
            last_err = e
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
    raise RuntimeError(f"下载服饰分割模型失败: {last_err}")


def _get_segformer_session() -> ort.InferenceSession:
    global _SEG_SESSION
    if _SEG_SESSION is None:
        model_path = _ensure_segformer_onnx()
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 4
        _SEG_SESSION = ort.InferenceSession(
            str(model_path), sess_options=opts, providers=["CPUExecutionProvider"]
        )
    return _SEG_SESSION


def _run_segformer_onnx(rgb_img: Image.Image) -> np.ndarray:
    """使用纯 ONNXRuntime 运行 SegFormer-B2-Clothes，返回与原图同尺寸的 18 类分割标签矩阵 (H, W)"""
    w, h = rgb_img.size
    resized = rgb_img.resize((512, 512), Image.Resampling.BILINEAR)
    arr = np.asarray(resized, dtype=np.float32) / 255.0
    mean = np.array([0.485, 0.456, 0.406], dtype=np.float32)
    std = np.array([0.229, 0.224, 0.225], dtype=np.float32)
    arr = (arr - mean) / std
    inp = np.transpose(arr, (2, 0, 1))[None, :, :, :].astype(np.float32)

    sess = _get_segformer_session()
    input_name = sess.get_inputs()[0].name
    logits = sess.run(None, {input_name: inp})[0][0]  # shape: (18, 128, 128)
    # 先 argmax 或逐通道双线性插值：用 PIL 对 18 个 logit 通道精确双线性放大后 argmax，边界更顺滑
    num_cls = logits.shape[0]
    up = np.empty((num_cls, h, w), dtype=np.float32)
    for c in range(num_cls):
        ch_img = Image.fromarray(logits[c], mode="F").resize((w, h), Image.Resampling.BILINEAR)
        up[c] = np.asarray(ch_img, dtype=np.float32)
    return np.argmax(up, axis=0).astype(np.uint8)


def _crop_and_center_rgba(
    rgba_arr: np.ndarray, mask: np.ndarray, canvas_size: int = 768, fill_ratio: float = 0.82
) -> Optional[Image.Image]:
    if not np.any(mask):
        return None

    mask_img = Image.fromarray((mask.astype(np.uint8) * 255), mode="L").filter(
        ImageFilter.GaussianBlur(radius=0.8)
    )
    out = rgba_arr.copy()
    out[:, :, 3] = np.array(mask_img)
    full_img = Image.fromarray(out, mode="RGBA")

    bbox = mask_img.getbbox()
    if not bbox:
        return None
    cropped = full_img.crop(bbox)
    cw, ch = cropped.size
    if cw < 12 or ch < 12:
        return None

    inner_max = int(canvas_size * fill_ratio)
    ratio = min(inner_max / max(1, cw), inner_max / max(1, ch))
    nw, nh = max(1, int(cw * ratio)), max(1, int(ch * ratio))
    resized = cropped.resize((nw, nh), Image.Resampling.LANCZOS)

    canvas = Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
    canvas.paste(resized, ((canvas_size - nw) // 2, (canvas_size - nh) // 2), resized)
    return canvas


def _clean_part_mask(part_mask: np.ndarray, person_mask: np.ndarray, min_pixels: int = 220, fill_holes: bool = True) -> np.ndarray:
    """结合 BiRefNet 精细前景边界与 SegFormer 部位标签，既准确划分部位又保证发丝级平滑边缘"""
    from scipy import ndimage as ndi

    dilated = ndi.binary_dilation(part_mask, iterations=1)
    refined = dilated & person_mask
    if fill_holes:
        refined = ndi.binary_fill_holes(refined)
    if int(np.sum(refined)) < min_pixels:
        return np.zeros_like(part_mask, dtype=np.bool_)
    return refined


def parse_fullbody_outfit(image_bytes: bytes) -> Dict[str, Any]:
    """
    输入全身自拍/穿搭照 ->
      1) BiRefNet 提取精准人物轮廓
      2) SegFormer-B2-Clothes (纯 ONNXRuntime) 做 18 类人体与服饰部位分割
      3) 拆出：人偶头像(head) + 上衣(top) + 裤子/裙子(bottom) + 连衣裙(dress) + 鞋子(shoes) + 包包(bag) + 配饰(accessory)
      4) 返回预览图 URL、建议名称、主色及在人偶换装画布上的推荐坐标
    """
    src = Image.open(io.BytesIO(image_bytes))
    src = ImageOps.exif_transpose(src).convert("RGB")
    src.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
    w, h = src.size

    batch_id = uuid.uuid4().hex[:10]
    orig_rel = f"/uploads/parsed/{batch_id}_orig.jpg"
    src.save(str(PARSE_TMP_DIR / f"{batch_id}_orig.jpg"), format="JPEG", quality=90)

    # 1) BiRefNet 提取精准整体人物前景遮罩
    if HAS_REMBG and rembg_remove is not None:
        sess, _ = _get_rembg_session()
        person_cut = rembg_remove(src, session=sess) if sess is not None else rembg_remove(src)
        if not isinstance(person_cut, Image.Image):
            person_cut = Image.open(io.BytesIO(person_cut))
        person_rgba = np.array(person_cut.convert("RGBA"))
        person_mask = person_rgba[:, :, 3] > 90
    else:
        person_mask = np.ones((h, w), dtype=np.bool_)

    # 2) SegFormer-B2-Clothes ONNX 18 类部位语义分割
    seg = _run_segformer_onnx(src)

    person_area = max(1, int(np.sum(person_mask)))
    orig_rgba = np.array(src.convert("RGBA"))

    # 3) 提取人偶头像（脸 + 头发 + 墨镜 + 帽子）
    head_raw = np.isin(seg, [1, 2, 3, 11])
    head_mask = _clean_part_mask(head_raw, person_mask, min_pixels=max(180, int(person_area * 0.012)))
    head_result = None
    if np.any(head_mask):
        head_img = _crop_and_center_rgba(orig_rgba, head_mask, canvas_size=512, fill_ratio=0.84)
        if head_img is not None:
            head_filename = f"{batch_id}_head.png"
            save_cutout_png(head_img, PARSE_TMP_DIR / head_filename)
            head_result = {
                "temp_file": head_filename,
                "preview_url": f"/uploads/parsed/{head_filename}",
                "name": "我的专属头像",
            }

    # 4) 按部位拆解衣物单品（位置按人偶换装纵向比例自动排布）
    part_specs = [
        ("top", "上衣", [4], 0.025, {"x": 50, "y": 38, "scale": 1.04, "z_index": 3}),
        ("dress", "连衣裙", [7], 0.04, {"x": 50, "y": 50, "scale": 1.15, "z_index": 3}),
        ("bottom", "裤子", [6], 0.025, {"x": 50, "y": 67, "scale": 1.08, "z_index": 2}),
        ("bottom", "半身裙", [5], 0.025, {"x": 50, "y": 60, "scale": 1.02, "z_index": 2}),
        ("shoes", "鞋子", [9, 10], 0.008, {"x": 50, "y": 89, "scale": 0.72, "z_index": 4}),
        ("bag", "包包", [16], 0.008, {"x": 79, "y": 54, "scale": 0.72, "z_index": 5}),
        ("accessory", "帽子", [1], 0.006, {"x": 50, "y": 9, "scale": 0.62, "z_index": 6}),
        ("accessory", "围巾", [17], 0.008, {"x": 50, "y": 24, "scale": 0.68, "z_index": 5}),
    ]

    extracted_parts: List[Dict[str, Any]] = []
    seen_bottom = False

    for category, cn_label, label_ids, min_ratio, layout in part_specs:
        if category == "bottom" and seen_bottom:
            continue
        raw_m = np.isin(seg, label_ids)
        part_m = _clean_part_mask(
            raw_m,
            person_mask,
            min_pixels=max(160, int(person_area * min_ratio)),
            fill_holes=(category != "bag"),
        )
        if not np.any(part_m):
            continue

        part_img = _crop_and_center_rgba(orig_rgba, part_m, canvas_size=768, fill_ratio=0.82)
        if part_img is None:
            continue

        if category == "bottom":
            seen_bottom = True

        color_name, color_hex = extract_dominant_color(part_img)
        part_filename = f"{batch_id}_{category}_{len(extracted_parts)}.png"
        save_cutout_png(part_img, PARSE_TMP_DIR / part_filename)

        extracted_parts.append(
            {
                "key": f"{category}_{len(extracted_parts)}",
                "category": category,
                "category_label": cn_label,
                "name": f"{color_name}{cn_label}",
                "color_name": color_name,
                "color_hex": color_hex,
                "season": "四季",
                "temp_file": part_filename,
                "preview_url": f"/uploads/parsed/{part_filename}",
                "selected": True,
                "layout": layout,
            }
        )

    return {
        "batch_id": batch_id,
        "original_url": orig_rel,
        "head": head_result,
        "parts": extracted_parts,
        "engine": "segformer-b2-clothes-onnx + birefnet",
    }
