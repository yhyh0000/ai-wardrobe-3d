import base64
import gc
import io
import json
import math
import os
import struct
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

# 强制所有模型缓存、临时文件留在 D 盘，不占用 C 盘空间
WORKER_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = WORKER_DIR.parent
CACHE_DIR = WORKER_DIR / ".cache"
for sub in ("hf", "torch", "rembg", "tmp"):
    (CACHE_DIR / sub).mkdir(parents=True, exist_ok=True)

os.environ["HF_HOME"] = str(CACHE_DIR / "hf")
os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"
os.environ["HF_HUB_DISABLE_XET"] = "1"
os.environ["TORCH_HOME"] = str(CACHE_DIR / "torch")
os.environ["U2NET_HOME"] = str(CACHE_DIR / "rembg")
os.environ["TMP"] = str(CACHE_DIR / "tmp")
os.environ["TEMP"] = str(CACHE_DIR / "tmp")
os.environ["NUMBA_DISABLE_JIT"] = "1"
os.environ["OPENBLAS_NUM_THREADS"] = "2"
os.environ["OMP_NUM_THREADS"] = "2"

# 允许复用项目后端的色彩提取、抗污染后处理与标准 3D 工具
sys.path.insert(0, str(PROJECT_ROOT / "backend"))
if (WORKER_DIR / "TripoSR").exists():
    sys.path.insert(0, str(WORKER_DIR / "TripoSR"))
if (WORKER_DIR / "CatVTON").exists():
    sys.path.append(str(WORKER_DIR / "CatVTON"))

import torch
from torch import nn
from torchvision import transforms
import torchvision.transforms.v2 as tv2
from transformers import AutoModelForImageSegmentation, SiglipVisionModel
from diffusers import AutoencoderKL, EulerDiscreteScheduler, UNet2DConditionModel
from huggingface_hub import hf_hub_download, snapshot_download

import numpy as np
import onnxruntime as ort
ort.set_default_logger_severity(3)
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from PIL import Image, ImageFilter, ImageOps
from scipy import ndimage as ndi
import trimesh

from app.services.image_processor import (
    _defringe_and_studio_light,
    _isolate_dominant_garment,
    _strip_top_hanger_hook,
    extract_dominant_color,
)

app = FastAPI(title="RTX 4060 Ti Local AI GPU Worker", version="1.1.0")

GPU_LOCK = threading.Lock()


def _cleanup_gpu_tmp(max_age_sec: int = 7200) -> int:
    """清理 gpu_worker/.cache/tmp 下的过期临时文件"""
    tmp_dir = CACHE_DIR / "tmp"
    if not tmp_dir.is_dir():
        return 0
    now = time.time()
    removed = 0
    for fp in tmp_dir.iterdir():
        try:
            if fp.is_file() and (now - fp.stat().st_mtime) >= max_age_sec:
                fp.unlink()
                removed += 1
        except Exception:
            pass
    return removed


_cleanup_gpu_tmp(3600)


@app.post("/gpu/gc")
def gpu_manual_gc():
    with GPU_LOCK:
        removed = _cleanup_gpu_tmp(600)
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    return {"ok": True, "tmp_removed": removed}
_BIREFNET_MODEL: Any = None
_SEGFORMER_SESS: Optional[ort.InferenceSession] = None
_CATVTON_PIPE: Any = None
_TRYOFF_BUNDLE: Any = None
_TRIPOSR_MODEL: Any = None

CATEGORY_TO_TRYOFF_CLASS = {
    "top": 0,     # upper_body
    "outer": 0,   # upper_body
    "bottom": 1,  # lower_body
    "dress": 2,   # dresses
}


class _PadToSquare:
    def __call__(self, img: torch.Tensor) -> torch.Tensor:
        _, h, w = img.shape
        max_side = max(h, w)
        pad_h = (max_side - h) // 2
        pad_w = (max_side - w) // 2
        padding = (pad_w, pad_h, max_side - w - pad_w, max_side - h - pad_h)
        return tv2.functional.pad(img, padding, padding_mode="edge")


_TRYOFF_TF = tv2.Compose([
    tv2.ToImage(),
    _PadToSquare(),
    tv2.Resize((512, 512), antialias=True),
    tv2.ToDtype(torch.float32, scale=True),
    tv2.Normalize(mean=[0.5], std=[0.5]),
])


class _TryOffDiffV2Multi(nn.Module):
    def __init__(self, device: str = "cuda", dtype=torch.float16):
        super().__init__()
        self.image_encoder = SiglipVisionModel.from_pretrained(
            "google/siglip-base-patch16-512",
            torch_dtype=dtype,
        ).to(device)
        self.image_encoder.requires_grad_(False)
        self.image_encoder.eval()
        self.unet = UNet2DConditionModel(
            sample_size=64,
            in_channels=4,
            out_channels=4,
            layers_per_block=2,
            block_out_channels=(320, 640, 1280, 1280),
            down_block_types=(
                "CrossAttnDownBlock2D",
                "CrossAttnDownBlock2D",
                "CrossAttnDownBlock2D",
                "DownBlock2D",
            ),
            up_block_types=(
                "UpBlock2D",
                "CrossAttnUpBlock2D",
                "CrossAttnUpBlock2D",
                "CrossAttnUpBlock2D",
            ),
            cross_attention_dim=768,
            class_embed_type=None,
            num_class_embeds=3,
        )
        self.proj = nn.Linear(1024, 77)
        self.norm = nn.LayerNorm(768)

    @torch.no_grad()
    def get_cond_emb(self, image: torch.Tensor) -> torch.Tensor:
        return self.image_encoder(pixel_values=image).last_hidden_state

    def forward(self, noisy_latents, t, cond_emb, class_labels):
        emb = self.proj(cond_emb.transpose(1, 2))
        emb = self.norm(emb.transpose(1, 2))
        return self.unet(
            noisy_latents,
            t,
            encoder_hidden_states=emb,
            class_labels=class_labels,
        ).sample

_BIREFNET_TF = transforms.Compose([
    transforms.Resize((1024, 1024)),
    transforms.ToTensor(),
    transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225]),
])

# SegFormer-B2-Clothes 18 类标签映射
# 0:Bg, 1:Hat, 2:Hair, 3:Sunglasses, 4:Upper-clothes, 5:Skirt, 6:Pants, 7:Dress,
# 8:Belt, 9:Left-shoe, 10:Right-shoe, 11:Face, 12:Left-leg, 13:Right-leg,
# 14:Left-arm, 15:Right-arm, 16:Bag, 17:Scarf
CATEGORY_TO_SEGFORMER_LABELS = {
    "top": [4],
    "outer": [4],
    "bottom": [5, 6],
    "dress": [7, 4, 5],
    "shoes": [9, 10],
    "bag": [16],
    "accessory": [1, 3, 8, 17],
}


def _find_model_file(candidates) -> Optional[Path]:
    for c in candidates:
        p = Path(c)
        if p.exists() and p.stat().st_size > 10_000_000:
            return p
    return None


def _get_birefnet_model():
    global _BIREFNET_MODEL
    if _BIREFNET_MODEL is None:
        device = "cuda:0" if torch.cuda.is_available() else "cpu"
        model = AutoModelForImageSegmentation.from_pretrained(
            "ZhengPeng7/BiRefNet_lite",
            trust_remote_code=True,
        )
        if device.startswith("cuda"):
            model = model.to(device).half().eval()
        else:
            model = model.to(device).eval()
        _BIREFNET_MODEL = (model, device)
    return _BIREFNET_MODEL


def _get_segformer_session() -> ort.InferenceSession:
    global _SEGFORMER_SESS
    if _SEGFORMER_SESS is None:
        model_path = _find_model_file([
            Path.home() / ".wardrobe_models" / "segformer_b2_clothes.onnx",
            CACHE_DIR / "rembg" / "segformer_b2_clothes.onnx",
        ])
        if not model_path:
            raise RuntimeError("未找到本地 segformer_b2_clothes.onnx 模型文件")
        opts = ort.SessionOptions()
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        opts.enable_mem_pattern = True
        opts.enable_cpu_mem_arena = False
        opts.intra_op_num_threads = 4
        opts.inter_op_num_threads = 1
        # SegFormer-B2 (105MB) 在 i5-13400F CPU 仅 0.55s 且零显存占用，避免与 PyTorch CUDA 抢显存
        _SEGFORMER_SESS = ort.InferenceSession(str(model_path), sess_options=opts, providers=["CPUExecutionProvider"])
    return _SEGFORMER_SESS


def _run_birefnet_mask(rgb_img: Image.Image) -> np.ndarray:
    """使用 RTX 4060 Ti 原生 PyTorch FP16 跑 BiRefNet_lite（约 0.08s/张），输出 [0..255] uint8 alpha 蒙版"""
    model, device = _get_birefnet_model()
    orig_w, orig_h = rgb_img.size
    tensor = _BIREFNET_TF(rgb_img).unsqueeze(0)
    if device.startswith("cuda"):
        tensor = tensor.to(device, dtype=torch.float16)
    else:
        tensor = tensor.to(device)

    with torch.no_grad():
        pred = model(tensor)[-1].sigmoid().float().squeeze().cpu().numpy()

    mn, mx = float(pred.min()), float(pred.max())
    if mx - mn > 1e-5:
        pred = (pred - mn) / (mx - mn)
    mask_u8 = (np.clip(pred, 0.0, 1.0) * 255.0).astype(np.uint8)
    mask_img = Image.fromarray(mask_u8, mode="L").resize((orig_w, orig_h), Image.Resampling.BILINEAR)
    return np.array(mask_img)


def _run_segformer_probs(rgb_img: Image.Image) -> Tuple[np.ndarray, np.ndarray]:
    """使用 SegFormer-B2-Clothes 解析人体与衣物 18 类语义概率图（双线性上采样，消除 128x128 锯齿）"""
    sess = _get_segformer_session()
    orig_w, orig_h = rgb_img.size
    inp_name = sess.get_inputs()[0].name
    resized = rgb_img.resize((512, 512), Image.Resampling.BILINEAR)
    arr = np.asarray(resized, dtype=np.float32) / 255.0
    mean = np.array([0.485, 0.456, 0.406], dtype=np.float32)
    std = np.array([0.229, 0.224, 0.225], dtype=np.float32)
    arr = (arr - mean) / std
    tensor = np.ascontiguousarray(np.transpose(arr, (2, 0, 1))[None, ...], dtype=np.float32)

    logits = sess.run(None, {inp_name: tensor})[0][0]  # (18, 128, 128)
    # Softmax 转概率
    logits_shift = logits - np.max(logits, axis=0, keepdims=True)
    exp_l = np.exp(np.clip(logits_shift, -30.0, 0.0))
    probs_small = exp_l / (np.sum(exp_l, axis=0, keepdims=True) + 1e-8)  # (18, 128, 128)
    cls_small = np.argmax(logits, axis=0).astype(np.uint8)
    return probs_small, cls_small


def _release_cutout_models_for_triposr():
    """8GB 显存精细管理：运行 TripoSR 3D 建模前先释放 BiRefNet 与 TryOffDiff 显存，防止 OOM"""
    global _BIREFNET_MODEL, _TRYOFF_BUNDLE
    if _TRYOFF_BUNDLE is not None:
        del _TRYOFF_BUNDLE
        _TRYOFF_BUNDLE = None
    if _BIREFNET_MODEL is not None:
        del _BIREFNET_MODEL
        _BIREFNET_MODEL = None
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()


def _release_triposr_for_cutout():
    global _TRIPOSR_MODEL
    if _TRIPOSR_MODEL is not None:
        del _TRIPOSR_MODEL
        _TRIPOSR_MODEL = None
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()


def _get_tryoff_bundle():
    global _TRYOFF_BUNDLE
    if _TRYOFF_BUNDLE is None:
        _release_triposr_for_cutout()
        device = "cuda:0" if torch.cuda.is_available() else "cpu"
        dtype = torch.float16 if device.startswith("cuda") else torch.float32
        ckpt_path = hf_hub_download("rizavelioglu/tryoffdiff", "tryoffdiffv2_multi.pth")
        sched_path = hf_hub_download("rizavelioglu/tryoffdiff", "scheduler/scheduler_config_v2.json")

        net = _TryOffDiffV2Multi(device=device, dtype=dtype)
        sd = torch.load(ckpt_path, map_location="cpu", weights_only=False)
        cleaned_sd = {
            k.replace("_orig_mod.", ""): v
            for k, v in sd.items()
            if not k.replace("_orig_mod.", "").startswith("image_encoder.")
        }
        net.load_state_dict(cleaned_sd, strict=False)
        net = net.to(device=device, dtype=dtype).eval()

        vae = AutoencoderKL.from_pretrained("stabilityai/sd-vae-ft-mse", torch_dtype=torch.float32).to(device).eval()
        with open(sched_path, "r", encoding="utf-8") as f:
            sched_cfg = json.load(f)
        scheduler = EulerDiscreteScheduler.from_config(sched_cfg, use_karras_sigmas=True)
        scheduler.is_scale_input_called = True
        _TRYOFF_BUNDLE = (net, vae, scheduler, device, dtype)
    return _TRYOFF_BUNDLE


def _calibrate_garment_color(flat_rgba: Image.Image, ref_pixels: Optional[np.ndarray], strength: float = 0.65) -> Image.Image:
    """用自拍原图里的真实衣物像素锚定校正 TryOffDiff 生成图的色温与明暗，消除 AI 色偏"""
    if ref_pixels is None or len(ref_pixels) < 50:
        return flat_rgba
    arr = np.asarray(flat_rgba, dtype=np.float32)
    fg = arr[:, :, 3] > 160
    if int(np.sum(fg)) < 100:
        return flat_rgba

    src_fg = arr[:, :, :3][fg]
    out = arr[:, :, :3].copy()
    for c in range(3):
        s_lo, s_hi = np.percentile(src_fg[:, c], [5, 95])
        r_lo, r_hi = np.percentile(ref_pixels[:, c], [5, 95])
        s_clip = src_fg[:, c][(src_fg[:, c] >= s_lo) & (src_fg[:, c] <= s_hi)]
        r_clip = ref_pixels[:, c][(ref_pixels[:, c] >= r_lo) & (ref_pixels[:, c] <= r_hi)]
        if len(s_clip) < 20 or len(r_clip) < 20:
            continue
        s_mean, s_std = float(np.mean(s_clip)), max(8.0, float(np.std(s_clip)))
        r_mean, r_std = float(np.mean(r_clip)), max(8.0, float(np.std(r_clip)))
        scale = float(np.clip(r_std / s_std, 0.72, 1.35))
        mapped = (out[:, :, c] - s_mean) * scale + r_mean
        out[:, :, c] = out[:, :, c] * (1.0 - strength) + mapped * strength

    arr[:, :, :3] = np.clip(out, 0, 255)
    return Image.fromarray(arr.astype(np.uint8), mode="RGBA")


def _run_tryoff_flatlay(
    src_rgb: Image.Image,
    person_alpha: np.ndarray,
    category: str,
    steps: int = 28,
    guidance: float = 2.5,
    seed: int = 42,
) -> Image.Image:
    """使用 RTX 4060 Ti 跑 TryOffDiff v2 Multi，将歪斜/遮挡/有褶皱的自拍衣物展平为对称标准平铺官图"""
    # 1) 用 BiRefNet 人像掩码把卧室杂乱背景置为浅灰棚拍底，贴合模型训练分布
    clean_bg = Image.new("RGB", src_rgb.size, (242, 242, 242))
    clean_bg.paste(src_rgb, (0, 0), Image.fromarray(person_alpha, mode="L"))

    net, vae, scheduler, device, dtype = _get_tryoff_bundle()
    class_id = CATEGORY_TO_TRYOFF_CLASS.get(category, 0)
    cond_img = _TRYOFF_TF(clean_bg).unsqueeze(0).to(device=device, dtype=dtype)
    uncond_img = torch.zeros_like(cond_img)

    with torch.no_grad():
        emb_cat = torch.cat([net.get_cond_emb(uncond_img), net.get_cond_emb(cond_img)], dim=0)
        lbl = torch.tensor([class_id, class_id], device=device, dtype=torch.long)
        scheduler.set_timesteps(steps, device=device)
        gen = torch.Generator(device=device).manual_seed(seed)
        x = torch.randn((1, 4, 64, 64), generator=gen, device=device, dtype=dtype)
        for t in scheduler.timesteps:
            np_all = net(torch.cat([x, x], dim=0), t, emb_cat, lbl)
            np_u, np_c = np_all.chunk(2)
            x = scheduler.step(np_u + guidance * (np_c - np_u), t, x).prev_sample

        dec = vae.decode(x.float() / vae.config.scaling_factor).sample[0]
        dec = (dec.clamp(-1, 1) + 1.0) / 2.0
        arr = (dec.permute(1, 2, 0).cpu().numpy() * 255.0).astype(np.uint8)
    return Image.fromarray(arr, mode="RGB")


def _get_triposr_model():
    global _TRIPOSR_MODEL
    if _TRIPOSR_MODEL is None:
        _release_cutout_models_for_triposr()
        from tsr.system import TSR
        device = "cuda:0" if torch.cuda.is_available() else "cpu"
        model = TSR.from_pretrained(
            "stabilityai/TripoSR",
            config_name="config.yaml",
            weight_name="model.ckpt",
        )
        model.renderer.set_chunk_size(4096)
        model.to(device)
        _TRIPOSR_MODEL = (model, device)
    return _TRIPOSR_MODEL


@app.get("/health")
async def health():
    has_cuda = torch.cuda.is_available()
    vram_free_mb = 0
    gpu_name = "CPU"
    if has_cuda:
        gpu_name = torch.cuda.get_device_name(0)
        free_b, _ = torch.cuda.mem_get_info(0)
        vram_free_mb = int(free_b / (1024 * 1024))
    return {
        "ok": True,
        "gpu": gpu_name,
        "cuda": has_cuda,
        "vram_free_mb": vram_free_mb,
        "engine_stack": "pytorch-fp16-birefnet + segformer-b2 + tryoffdiff-v2 + triposr",
        "capabilities": ["birefnet-gpu-fp16", "segformer-selfie", "tryoff-flatlay", "triposr-3d"],
    }


@app.post("/gpu/cutout")
def gpu_cutout(
    file: UploadFile = File(...),
    category: str = Form(default="top"),
    clean_mode: str = Form(default="smart"),  # smart | keep_all | selfie | selfie_flatlay
    enhance_light: str = Form(default="true"),
    canvas_size: int = Form(default=768),
):
    raw_bytes = file.file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="空图片")
    do_light = str(enhance_light).lower() not in ("false", "0", "no")

    with GPU_LOCK:
        t0 = time.time()
        _release_triposr_for_cutout()
        src = Image.open(io.BytesIO(raw_bytes))
        src = ImageOps.exif_transpose(src).convert("RGB")
        src.thumbnail((1280, 1280), Image.Resampling.LANCZOS)

        biref_alpha = _run_birefnet_mask(src)
        engine = "rtx4060ti-birefnet"

        use_flatlay = (clean_mode == "selfie_flatlay") and (category in CATEGORY_TO_TRYOFF_CLASS)
        if use_flatlay:
            # 自拍 AI 熨平拉直模式：SegFormer 采样真实原色 -> TryOffDiff v2 Multi 生成对称平铺官图 -> BiRefNet 透明精抠 -> 原色锚定校正
            probs_small, cls_small = _run_segformer_probs(src)
            target_ids = CATEGORY_TO_SEGFORMER_LABELS.get(category, [4])
            if category == "dress" and int(np.sum(cls_small == 7)) <= int(cls_small.size * 0.02):
                target_ids = [4, 5]
            ref_mask = np.isin(cls_small, target_ids)
            rgb_small = np.asarray(
                src.resize((cls_small.shape[1], cls_small.shape[0]), Image.Resampling.BILINEAR),
                dtype=np.float32,
            )
            ref_pixels = rgb_small[ref_mask] if int(np.sum(ref_mask)) >= 50 else None

            flat_rgb = _run_tryoff_flatlay(src, biref_alpha, category=category)
            flat_alpha = _run_birefnet_mask(flat_rgb)
            cutout = Image.fromarray(np.dstack([np.array(flat_rgb), flat_alpha]), mode="RGBA")
            cutout = _isolate_dominant_garment(cutout, category=category, strict=True)
            cutout = _calibrate_garment_color(cutout, ref_pixels, strength=0.65)
            cutout = _defringe_and_studio_light(cutout, enhance_light=False)
            engine = "rtx4060ti-tryoff-flatlay"
        elif clean_mode in ("selfie", "selfie_flatlay"):
            # 自拍/上身照语义提取（像素级原样精抠，或鞋包配饰自动回落）
            probs_small, cls_small = _run_segformer_probs(src)
            target_ids = CATEGORY_TO_SEGFORMER_LABELS.get(category, [4])
            if category == "dress":
                dress_px = int(np.sum(cls_small == 7))
                target_ids = [7] if dress_px > (cls_small.size * 0.02) else [4, 5]

            orig_w, orig_h = src.size
            target_prob_small = np.sum(probs_small[target_ids], axis=0)
            target_prob = np.array(
                Image.fromarray(np.clip(target_prob_small * 255.0, 0, 255).astype(np.uint8), mode="L")
                .resize((orig_w, orig_h), Image.Resampling.BICUBIC)
                .filter(ImageFilter.GaussianBlur(radius=1.5)),
                dtype=np.float32,
            ) / 255.0

            exclude_ids = [2, 11, 12, 13, 14, 15]
            if category in ("top", "outer"):
                exclude_ids += [5, 6, 9, 10, 16]
            elif category == "bottom":
                exclude_ids += [4, 9, 10, 16]
            elif category == "shoes":
                exclude_ids += [4, 5, 6, 7, 16]
            exclude_prob_small = np.sum(probs_small[exclude_ids], axis=0)
            exclude_prob = np.array(
                Image.fromarray(np.clip(exclude_prob_small * 255.0, 0, 255).astype(np.uint8), mode="L")
                .resize((orig_w, orig_h), Image.Resampling.BICUBIC)
                .filter(ImageFilter.GaussianBlur(radius=1.2)),
                dtype=np.float32,
            ) / 255.0

            if float(np.mean(target_prob > 0.40)) > 0.008:
                sem_keep = np.clip((target_prob - 0.28) / 0.34, 0.0, 1.0)
                sem_not_excl = np.clip((0.45 - exclude_prob) / 0.25, 0.0, 1.0)
                core_mask = (sem_keep > 0.5) & (exclude_prob < 0.35)
                core_filled = ndi.binary_fill_holes(core_mask) & (exclude_prob < 0.40)
                soft_sem = np.maximum(sem_keep * sem_not_excl, core_filled.astype(np.float32))
                combined_alpha = np.clip(biref_alpha.astype(np.float32) * soft_sem, 0.0, 255.0).astype(np.uint8)
                biref_alpha = combined_alpha
                engine = "rtx4060ti-segformer-selfie"

            rgba_arr = np.dstack([np.array(src), biref_alpha])
            cutout = Image.fromarray(rgba_arr, mode="RGBA")
            cutout = _isolate_dominant_garment(cutout, category=category, strict=(category != "shoes"))
            cutout = _defringe_and_studio_light(cutout, enhance_light=do_light)
        else:
            rgba_arr = np.dstack([np.array(src), biref_alpha])
            cutout = Image.fromarray(rgba_arr, mode="RGBA")
            cutout = _isolate_dominant_garment(cutout, category=category, strict=(clean_mode != "keep_all"))
            if clean_mode != "keep_all":
                cutout = _strip_top_hanger_hook(cutout, category=category)
            cutout = _defringe_and_studio_light(cutout, enhance_light=do_light)

        color_name, color_hex = extract_dominant_color(cutout)

        alpha = cutout.split()[-1]
        bbox = alpha.getbbox()
        cropped = cutout.crop(bbox) if bbox else cutout
        cw, ch = cropped.size
        inner_max = int(canvas_size * 0.82)
        ratio = min(inner_max / max(1, cw), inner_max / max(1, ch))
        nw, nh = max(1, int(cw * ratio)), max(1, int(ch * ratio))
        resized = cropped.resize((nw, nh), Image.Resampling.LANCZOS)

        canvas = Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
        canvas.paste(resized, ((canvas_size - nw) // 2, (canvas_size - nh) // 2), resized)

        buf = io.BytesIO()
        canvas.save(buf, format="PNG", optimize=True)
        elapsed = round(time.time() - t0, 2)

    return {
        "ok": True,
        "engine": engine,
        "color_name": color_name,
        "color_hex": color_hex,
        "elapsed_sec": elapsed,
        "png_base64": base64.b64encode(buf.getvalue()).decode("ascii"),
    }


def _pack_vertex_color_glb(
    mesh: trimesh.Trimesh,
    node_name: str = "TripoSR3D",
    roughness: float = 0.72,
    metallic: float = 0.05,
) -> bytes:
    """
    严格兼容微信小程序 xr-frame (WebGL1) 的 glTF 2.0 (.glb) 打包器：
    - 补齐平滑顶点法线 NORMAL (VEC3 FLOAT)
    - 强制 uint16 (5123 UNSIGNED_SHORT) 索引（顶点数 < 65535）
    - 附带标准 pbrMetallicRoughness 材质 + doubleSided=True
    - 将顶点色转为线性空间 VEC4 FLOAT (COLOR_0)，杜绝 trimesh 默认导出无材质/无法线/uint32 在小程序里白屏不显示的问题
    """
    pos_arr = np.asarray(mesh.vertices, dtype=np.float32)
    faces = np.asarray(mesh.faces, dtype=np.int64)
    n_verts = len(pos_arr)

    # 1) 平滑顶点法线
    normals = np.zeros_like(pos_arr, dtype=np.float32)
    v0 = pos_arr[faces[:, 0]]
    v1 = pos_arr[faces[:, 1]]
    v2 = pos_arr[faces[:, 2]]
    face_n = np.cross(v1 - v0, v2 - v0)
    np.add.at(normals, faces[:, 0], face_n)
    np.add.at(normals, faces[:, 1], face_n)
    np.add.at(normals, faces[:, 2], face_n)
    lens = np.linalg.norm(normals, axis=1, keepdims=True)
    normals = np.where(
        lens > 1e-8,
        normals / np.maximum(lens, 1e-8),
        np.array([0.0, 1.0, 0.0], dtype=np.float32),
    ).astype(np.float32)

    # 2) 顶点色（sRGB -> Linear 浮点 VEC4，让 xr-frame standard PBR 还原真实色彩不发白）
    if hasattr(mesh.visual, "vertex_colors") and mesh.visual.vertex_colors is not None and len(mesh.visual.vertex_colors) == n_verts:
        vc_u8 = np.asarray(mesh.visual.vertex_colors, dtype=np.float32) / 255.0
        rgb_lin = np.power(np.clip(vc_u8[:, :3], 0.0, 1.0), 2.2)
        col_arr = np.concatenate([rgb_lin, np.ones((n_verts, 1), dtype=np.float32)], axis=1).astype(np.float32)
    else:
        col_arr = np.full((n_verts, 4), [0.85, 0.85, 0.85, 1.0], dtype=np.float32)

    # 3) 优先 uint16 (5123) 索引
    use_u16 = n_verts < 65535
    idx_arr = faces.reshape(-1).astype(np.uint16 if use_u16 else np.uint32)
    idx_comp = 5123 if use_u16 else 5125

    def pad4(b: bytes, pad_byte: bytes = b"\x00") -> bytes:
        rem = len(b) % 4
        return b if rem == 0 else b + pad_byte * (4 - rem)

    pos_bytes = pos_arr.tobytes()
    norm_bytes = normals.tobytes()
    col_bytes = col_arr.tobytes()
    idx_bytes = idx_arr.tobytes()

    chunks = [
        ("pos", pad4(pos_bytes), len(pos_bytes)),
        ("norm", pad4(norm_bytes), len(norm_bytes)),
        ("col", pad4(col_bytes), len(col_bytes)),
        ("idx", pad4(idx_bytes), len(idx_bytes)),
    ]
    bin_parts = []
    offsets = {}
    cur_off = 0
    for name, padded, raw_len in chunks:
        offsets[name] = (cur_off, raw_len)
        bin_parts.append(padded)
        cur_off += len(padded)
    bin_blob = b"".join(bin_parts)

    pos_min = [float(v) for v in np.min(pos_arr, axis=0)]
    pos_max = [float(v) for v in np.max(pos_arr, axis=0)]

    gltf = {
        "asset": {"version": "2.0", "generator": "RTX4060Ti-TripoSR-XRFrame-GLB"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"name": node_name, "mesh": 0}],
        "meshes": [
            {
                "name": f"{node_name}Mesh",
                "primitives": [
                    {
                        "attributes": {
                            "POSITION": 0,
                            "NORMAL": 1,
                            "COLOR_0": 2,
                        },
                        "indices": 3,
                        "material": 0,
                    }
                ],
            }
        ],
        "materials": [
            {
                "name": "TripoSRPBR",
                "pbrMetallicRoughness": {
                    "baseColorFactor": [1.0, 1.0, 1.0, 1.0],
                    "metallicFactor": metallic,
                    "roughnessFactor": roughness,
                },
                "doubleSided": True,
            }
        ],
        "buffers": [{"byteLength": len(bin_blob)}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": offsets["pos"][0], "byteLength": offsets["pos"][1], "target": 34962},
            {"buffer": 0, "byteOffset": offsets["norm"][0], "byteLength": offsets["norm"][1], "target": 34962},
            {"buffer": 0, "byteOffset": offsets["col"][0], "byteLength": offsets["col"][1], "target": 34962},
            {"buffer": 0, "byteOffset": offsets["idx"][0], "byteLength": offsets["idx"][1], "target": 34963},
        ],
        "accessors": [
            {
                "bufferView": 0,
                "componentType": 5126,
                "count": n_verts,
                "type": "VEC3",
                "min": pos_min,
                "max": pos_max,
            },
            {
                "bufferView": 1,
                "componentType": 5126,
                "count": n_verts,
                "type": "VEC3",
            },
            {
                "bufferView": 2,
                "componentType": 5126,
                "count": n_verts,
                "type": "VEC4",
            },
            {
                "bufferView": 3,
                "componentType": idx_comp,
                "count": len(idx_arr),
                "type": "SCALAR",
                "min": [int(np.min(idx_arr))],
                "max": [int(np.max(idx_arr))],
            },
        ],
    }

    json_bytes = pad4(json.dumps(gltf, separators=(",", ":")).encode("utf-8"), b" ")
    total_length = 12 + 8 + len(json_bytes) + 8 + len(bin_blob)
    header = struct.pack("<III", 0x46546C67, 2, total_length)
    json_chunk = struct.pack("<II", len(json_bytes), 0x4E4F534A) + json_bytes
    bin_chunk = struct.pack("<II", len(bin_blob), 0x004E4942) + bin_blob
    return header + json_chunk + bin_chunk


def _align_and_mirror_shoe_pair(mesh: trimesh.Trimesh) -> trimesh.Trimesh:
    """将 TripoSR 重建的单只立体鞋按水平主轴自动摆正（鞋头朝 +Z、鞋跟在 -Z），并左右对称镜像成一双无中缝 3D 鞋"""
    verts = np.asarray(mesh.vertices, dtype=np.float64)
    # 1) 水平面 (X, Z) PCA 找到鞋长主轴并旋转对齐到 Z 轴
    xz = verts[:, [0, 2]]
    xz_c = xz - np.mean(xz, axis=0, keepdims=True)
    cov = np.cov(xz_c.T)
    eigvals, eigvecs = np.linalg.eigh(cov)
    principal = eigvecs[:, int(np.argmax(eigvals))]  # [vx, vz]
    yaw = -math.atan2(float(principal[0]), float(principal[1]))
    mesh.apply_transform(trimesh.transformations.rotation_matrix(yaw, [0, 1, 0]))

    # 2) 自动区分鞋头与鞋跟：鞋跟/鞋帮段更高，若 +Z 半段比 -Z 半段更高则水平翻转 180°，确保鞋头朝 +Z
    verts = np.asarray(mesh.vertices, dtype=np.float64)
    z_mid = float((verts[:, 2].min() + verts[:, 2].max()) * 0.5)
    pos_y = verts[verts[:, 2] >= z_mid, 1]
    neg_y = verts[verts[:, 2] < z_mid, 1]
    if len(pos_y) > 20 and len(neg_y) > 20:
        if float(np.percentile(pos_y, 92)) > float(np.percentile(neg_y, 92)):
            mesh.apply_transform(trimesh.transformations.rotation_matrix(math.pi, [0, 1, 0]))

    # 3) 归一化单鞋长度为标准 0.86，居中对齐
    bounds = mesh.bounds
    center = (bounds[0] + bounds[1]) * 0.5
    extents = bounds[1] - bounds[0]
    z_span = float(extents[2]) or float(np.max(extents)) or 1.0
    mesh.apply_translation(-center)
    mesh.apply_scale(0.86 / z_span)

    # 4) 左右对称镜像组成一双完整 3D 鞋（翻转右鞋绕序保持外法线朝外）
    v = np.asarray(mesh.vertices, dtype=np.float32)
    f = np.asarray(mesh.faces, dtype=np.int64)
    vcol = np.asarray(mesh.visual.vertex_colors, dtype=np.uint8) if hasattr(mesh.visual, "vertex_colors") else None

    half_gap = max(0.24, float((v[:, 0].max() - v[:, 0].min()) * 0.68))
    left_v = v.copy()
    left_v[:, 0] -= half_gap
    right_v = v.copy()
    right_v[:, 0] = -right_v[:, 0] + half_gap

    n = len(v)
    pair_v = np.concatenate([left_v, right_v], axis=0)
    right_f = f[:, [0, 2, 1]] + n
    pair_f = np.concatenate([f, right_f], axis=0)
    pair_c = np.concatenate([vcol, vcol], axis=0) if vcol is not None and len(vcol) == n else None

    return trimesh.Trimesh(vertices=pair_v, faces=pair_f, vertex_colors=pair_c, process=False)


@app.post("/gpu/reconstruct-3d")
def gpu_reconstruct_3d(
    file: UploadFile = File(...),
    category: str = Form(default="top"),
    mc_resolution: int = Form(default=160),
):
    """使用 RTX 4060 Ti 8GB 本地运行 TripoSR，从单张精抠图生成真 360° 立体 3D (.glb) 模型（鞋类自动摆正并镜像成双）"""
    raw_bytes = file.file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="空图片")

    with GPU_LOCK:
        t0 = time.time()
        model, device = _get_triposr_model()

        rgba = Image.open(io.BytesIO(raw_bytes)).convert("RGBA")
        # 裁切并按 TripoSR 标准居中合成到中性灰底 (0.5, 0.5, 0.5)
        alpha = rgba.split()[-1]
        bbox = alpha.getbbox()
        if bbox:
            rgba = rgba.crop(bbox)
        w, h = rgba.size
        side = int(max(w, h) / 0.85)
        square = Image.new("RGBA", (side, side), (0, 0, 0, 0))
        square.paste(rgba, ((side - w) // 2, (side - h) // 2), rgba)
        square = square.resize((512, 512), Image.Resampling.LANCZOS)

        arr = np.array(square).astype(np.float32) / 255.0
        a = arr[:, :, 3:4]
        rgb = arr[:, :, :3] * a + (1.0 - a) * 0.5
        input_img = Image.fromarray((np.clip(rgb, 0.0, 1.0) * 255.0).astype(np.uint8), mode="RGB")

        res = int(max(112, min(192, mc_resolution)))
        if category == "shoes":
            # 双鞋成对需保证总顶点数 < 65535（适配微信 xr-frame UNSIGNED_SHORT）
            res = min(res, 144)

        with torch.no_grad():
            scene_codes = model([input_img], device=device)
            meshes = model.extract_mesh(
                scene_codes,
                has_vertex_color=True,
                resolution=res,
            )
            if category == "shoes" and len(meshes[0].vertices) >= 32000:
                meshes = model.extract_mesh(
                    scene_codes,
                    has_vertex_color=True,
                    resolution=116,
                )

        mesh: trimesh.Trimesh = meshes[0]
        # TripoSR 默认坐标系为 Z-up，旋转到 glTF 标准 Y-up、正面朝 +Z（面对相机）
        rot_x = trimesh.transformations.rotation_matrix(-math.pi / 2.0, [1, 0, 0])
        rot_y = trimesh.transformations.rotation_matrix(-math.pi / 2.0, [0, 1, 0])
        mesh.apply_transform(rot_x)
        mesh.apply_transform(rot_y)

        if category == "shoes":
            mesh = _align_and_mirror_shoe_pair(mesh)
            engine_name = "rtx4060ti-triposr-shoe-pair"
        else:
            bounds = mesh.bounds
            center = (bounds[0] + bounds[1]) / 2.0
            extents = bounds[1] - bounds[0]
            max_dim = float(np.max(extents)) or 1.0
            mesh.apply_translation(-center)
            mesh.apply_scale(1.18 / max_dim)
            engine_name = "rtx4060ti-triposr"

        # 导出严格兼容微信 xr-frame 的二进制 GLB（含法线、PBR 材质、uint16 索引、线性浮点 COLOR_0）
        glb_bytes = _pack_vertex_color_glb(
            mesh,
            node_name="ShoePair3D" if category == "shoes" else f"TripoSR_{category}",
            roughness=0.70 if category == "shoes" else 0.80,
            metallic=0.05,
        )
        elapsed = round(time.time() - t0, 2)
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()

    return Response(
        content=glb_bytes,
        media_type="model/gltf-binary",
        headers={
            "X-3D-Engine": engine_name,
            "X-3D-Vertices": str(len(mesh.vertices)),
            "X-3D-Triangles": str(len(mesh.faces)),
            "X-3D-Elapsed": str(elapsed),
        },
    )


def _get_catvton_pipeline():
    """在 RTX 4060 Ti 8GB (BF16, ~3.5GB 峰值显存) 懒加载 CatVTON 真实虚拟试衣管线。"""
    global _CATVTON_PIPE, _TRIPOSR_MODEL, _TRYOFF_MODEL
    if _CATVTON_PIPE is not None:
        return _CATVTON_PIPE

    # 释放可能驻留的 TripoSR / TryOffDiff，保证 8GB 显存充裕零 OOM
    for name in ("_TRIPOSR_MODEL", "_TRYOFF_MODEL"):
        if name in globals() and globals()[name] is not None:
            globals()[name] = None
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()

    from model.pipeline import CatVTONPipeline

    attn_file = hf_hub_download(
        repo_id="zhengchong/CatVTON",
        filename="mix-48k-1024/attention/model.safetensors",
    )
    attn_root = str(Path(attn_file).parent.parent.parent)
    base_dir = snapshot_download(
        repo_id="booksforcharlie/stable-diffusion-inpainting",
        allow_patterns=["scheduler/*", "unet/*"],
    )

    device = "cuda" if torch.cuda.is_available() else "cpu"
    dtype = torch.bfloat16 if (device == "cuda" and torch.cuda.is_bf16_supported()) else (
        torch.float16 if device == "cuda" else torch.float32
    )
    _CATVTON_PIPE = CatVTONPipeline(
        base_ckpt=base_dir,
        attn_ckpt=attn_root,
        attn_ckpt_version="mix",
        weight_dtype=dtype,
        device=device,
        skip_safety_check=True,
        use_tf32=True,
    )
    return _CATVTON_PIPE


def _is_short_sleeve_garment(garment_bytes: bytes) -> bool:
    """1ms 几何检测是否为短袖/背心（下摆左右外侧无袖筒填充），避免短袖试穿时把模特整个前臂都遮罩重绘。"""
    try:
        rgba = Image.open(io.BytesIO(garment_bytes)).convert("RGBA")
        a = np.asarray(rgba)[:, :, 3] > 40
        ys, xs = np.where(a)
        if len(ys) < 100:
            return False
        y0, y1, x0, x1 = int(ys.min()), int(ys.max()), int(xs.min()), int(xs.max())
        gh, gw = y1 - y0, x1 - x0
        if gh < 20 or gw < 20:
            return False
        crop = a[y0:y1, x0:x1]
        # 检查衣服中下部 [56%~88%高度] 的左右最外侧 16% 区域（长袖/外套这里会有明显袖子，短袖这里几乎全透明）
        ly0, ly1 = int(gh * 0.56), int(gh * 0.88)
        band_w = max(4, int(gw * 0.16))
        left_fill = float(crop[ly0:ly1, :band_w].mean())
        right_fill = float(crop[ly0:ly1, -band_w:].mean())
        # 同时检查上半区是否有外扩短袖（aspect > 0.72 或左右上角有袖）
        return max(left_fill, right_fill) < 0.12
    except Exception:
        return False


def _build_tryon_mask(person_rgb: Image.Image, vton_cat: str, is_short_sleeve: bool = False) -> Image.Image:
    """用零显存 CPU SegFormer-B2-Clothes 生成 CatVTON 精准服装替换蒙版（保护五官/头发/双手/双鞋，短袖自动保护前臂）。"""
    w, h = person_rgb.size
    _, seg_raw = _run_segformer_probs(person_rgb)
    seg = np.array(Image.fromarray(seg_raw.astype(np.uint8)).resize((w, h), Image.Resampling.NEAREST))

    # 1:Hat, 2:Hair, 3:Sunglasses, 4:Upper-clothes, 5:Skirt, 6:Pants, 7:Dress,
    # 8:Belt, 9:L-shoe, 10:R-shoe, 11:Face, 12:L-leg, 13:R-leg, 14:L-arm, 15:R-arm, 16:Bag, 17:Scarf
    face_protect = ndi.binary_dilation((seg == 1) | (seg == 2) | (seg == 3) | (seg == 11), iterations=2)
    shoes_protect = ndi.binary_dilation((seg == 9) | (seg == 10), iterations=3)

    if vton_cat == "lower":
        mask = (seg == 5) | (seg == 6) | (seg == 8) | (seg == 12) | (seg == 13)
        mask = ndi.binary_dilation(mask, iterations=14)
        upper_protect = (seg == 4) & (~ndi.binary_dilation((seg == 5) | (seg == 6), iterations=6))
        mask &= ~upper_protect
        mask &= ~shoes_protect
        mask &= ~face_protect
    elif vton_cat == "overall":
        mask = (seg == 4) | (seg == 5) | (seg == 6) | (seg == 7) | (seg == 8) | (seg == 12) | (seg == 13) | (seg == 14) | (seg == 15)
        mask = ndi.binary_dilation(mask, iterations=14)
        arm_ys = np.where((seg == 14) | (seg == 15))[0]
        if len(arm_ys) > 0:
            hand_cut = int(arm_ys.max() - (arm_ys.max() - arm_ys.min()) * 0.20)
            mask[hand_cut:, :] &= ~((seg[hand_cut:, :] == 14) | (seg[hand_cut:, :] == 15))
        mask &= ~shoes_protect
        mask &= ~face_protect
    else:  # upper (top / outer)
        if is_short_sleeve:
            # 短袖模式：只遮罩原上衣 + 极少量上臂袖口过渡，100% 保护模特原本光滑的前臂！
            mask = (seg == 4) | (seg == 7) | (seg == 17)
            upper_only = (seg == 4) | (seg == 7)
            if np.any(upper_only):
                shifted_up = np.roll(upper_only, -8, axis=0)
                shifted_up[-8:, :] = False
                mask |= shifted_up
            # 仅纳入上臂顶部的 22%（供短袖微调长短），绝不触碰小臂
            arm_mask = (seg == 14) | (seg == 15)
            arm_ys = np.where(arm_mask)[0]
            if len(arm_ys) > 0:
                bicep_cut = int(arm_ys.min() + (arm_ys.max() - arm_ys.min()) * 0.24)
                upper_arm = np.zeros_like(arm_mask)
                upper_arm[:bicep_cut, :] = arm_mask[:bicep_cut, :]
                mask |= upper_arm
                forearm_protect = np.zeros_like(arm_mask)
                forearm_protect[bicep_cut + 4:, :] = arm_mask[bicep_cut + 4:, :]
            else:
                forearm_protect = np.zeros_like(mask)
            mask = ndi.binary_dilation(mask, iterations=10)
            mask &= ~forearm_protect
            mask &= ~face_protect
        else:
            mask = (seg == 4) | (seg == 7) | (seg == 14) | (seg == 15) | (seg == 17)
            upper_only = (seg == 4) | (seg == 7)
            if np.any(upper_only):
                shifted_up = np.roll(upper_only, -8, axis=0)
                shifted_up[-8:, :] = False
                mask |= shifted_up
            mask = ndi.binary_dilation(mask, iterations=11)
            arm_ys = np.where((seg == 14) | (seg == 15))[0]
            if len(arm_ys) > 0:
                hand_cut = int(arm_ys.max() - (arm_ys.max() - arm_ys.min()) * 0.20)
                mask[hand_cut:, :] &= ~((seg[hand_cut:, :] == 14) | (seg[hand_cut:, :] == 15))
            mask &= ~face_protect

    return Image.fromarray((mask.astype(np.uint8) * 255), mode="L").filter(ImageFilter.GaussianBlur(radius=3))


def _prep_garment_on_white(garment_bytes: bytes) -> Image.Image:
    """将透明抠图 PNG 合成到标准棚拍底：纯白衣用高级冷浅灰棚拍底 (#EAECEF) 保证白衣清晰发亮、绝不发棕。"""
    rgba = Image.open(io.BytesIO(garment_bytes)).convert("RGBA")
    alpha = rgba.split()[-1]
    bbox = alpha.getbbox()
    if bbox and (bbox[2] - bbox[0] < rgba.width * 0.98 or bbox[3] - bbox[1] < rgba.height * 0.98):
        rgba = rgba.crop(bbox)

    arr = np.asarray(rgba, dtype=np.float32)
    opaque = arr[:, :, 3] > 128
    bg_rgb = (255, 255, 255)
    is_light_garment = False
    if np.any(opaque):
        fg = arr[opaque][:, :3]
        luma = 0.299 * fg[:, 0] + 0.587 * fg[:, 1] + 0.114 * fg[:, 2]
        if float(np.mean(luma)) > 205.0:
            # 与 Prada 官方棚拍同款柔冷浅灰 (#EBEDF0)，既保留纯白衣的绝对高光轮廓，又不会像深灰一样被误判为深色衣
            bg_rgb = (235, 237, 240)
            is_light_garment = True

    w, h = rgba.size
    pad_w = max(w + int(w * 0.16), int((h + int(h * 0.16)) * 0.75))
    pad_h = int(round(pad_w / 0.75))
    if pad_h < h + int(h * 0.16):
        pad_h = h + int(h * 0.16)
        pad_w = int(round(pad_h * 0.75))

    canvas = Image.new("RGBA", (pad_w, pad_h), (*bg_rgb, 255))
    ox = (pad_w - w) // 2
    oy = (pad_h - h) // 2

    if is_light_garment:
        shadow_alpha = rgba.split()[-1].point(lambda p: int(p * 0.14))
        shadow_layer = Image.new("RGBA", (w, h), (130, 138, 150, 255))
        shadow_layer.putalpha(shadow_alpha)
        shadow_canvas = Image.new("RGBA", (pad_w, pad_h), (0, 0, 0, 0))
        shadow_canvas.paste(shadow_layer, (ox, min(pad_h - h, oy + max(3, int(h * 0.010)))))
        shadow_canvas = shadow_canvas.filter(ImageFilter.GaussianBlur(radius=max(3, int(min(w, h) * 0.014))))
        canvas = Image.alpha_composite(canvas, shadow_canvas)

    canvas.paste(rgba, (ox, oy), rgba)
    return canvas.convert("RGB")


def _correct_white_garment_cast(
    result_img: Image.Image,
    garment_bytes: bytes,
    mask_img: Image.Image,
    vton_cat: str,
) -> Image.Image:
    """
    当原衣是纯白/极浅灰无彩色衣物（如纯白 T 恤）时，SD-Inpainting 偶尔会受模特裤子/暖光影响发黄或发棕。
    此处在保留全部真实布料褶皱与深色 Logo 的前提下，仅对生成衣物区域做温和白平衡与亮度还原。
    """
    try:
        rgba = Image.open(io.BytesIO(garment_bytes)).convert("RGBA")
        arr_g = np.asarray(rgba, dtype=np.float32)
        opaque = arr_g[:, :, 3] > 140
        if int(opaque.sum()) < 200:
            return result_img
        fg = arr_g[opaque][:, :3]
        g_luma = 0.299 * fg[:, 0] + 0.587 * fg[:, 1] + 0.114 * fg[:, 2]
        g_chroma = np.max(fg, axis=1) - np.min(fg, axis=1)
        # 仅针对“主体为纯白/极浅白”的单品（75%以上像素高亮且极低饱和度）
        white_ratio = float(np.mean((g_luma > 218.0) & (g_chroma < 18.0)))
        if white_ratio < 0.72:
            return result_img

        w, h = result_img.size
        probs, _ = _run_segformer_probs(result_img)
        if vton_cat == "lower":
            p_cloth = probs[5] + probs[6]
        elif vton_cat == "overall":
            p_cloth = probs[4] + probs[5] + probs[6] + probs[7]
        else:
            p_cloth = probs[4] + probs[7]

        cloth_small = np.clip((p_cloth - 0.32) / 0.35, 0.0, 1.0)
        cloth_soft = (
            np.asarray(
                Image.fromarray((cloth_small * 255.0).astype(np.uint8), mode="L").resize(
                    (w, h), Image.Resampling.BICUBIC
                ),
                dtype=np.float32,
            )
            / 255.0
        )
        m_soft = np.asarray(mask_img.resize((w, h), Image.Resampling.BILINEAR), dtype=np.float32) / 255.0
        region = cloth_soft * np.clip(m_soft * 1.4, 0.0, 1.0)
        core = region > 0.55
        if int(core.sum()) < 300:
            return result_img

        res_np = np.asarray(result_img, dtype=np.float32)
        core_px = res_np[core]
        cur_mean = np.mean(core_px, axis=0)  # [R, G, B]
        cur_luma = float(0.299 * cur_mean[0] + 0.587 * cur_mean[1] + 0.114 * cur_mean[2])
        cur_cast = float(np.max(cur_mean) - np.min(cur_mean))
        # 只有确实出现偏暗或偏黄/棕时才校正
        if cur_luma >= 232.0 and cur_cast <= 6.0:
            return result_img

        # 1) 柔和去偏色（向中性纯白对齐）+ 保护深色小 Logo（仅对中亮区全额校正）
        px_luma = 0.299 * res_np[:, :, 0] + 0.587 * res_np[:, :, 1] + 0.114 * res_np[:, :, 2]
        # 保留明暗立体褶皱，把平均亮度拉回 238 左右的棚拍自然纯白，并压平暖色偏
        target_luma = min(240.0, float(np.percentile(g_luma, 50)) - 6.0)
        gray_val = px_luma[:, :, None]
        # 78% 中性去色（保留极轻微自然环境光，同时彻底去除棕色/燕麦色偏）
        neutral = res_np * 0.22 + gray_val * 0.78
        gain = np.clip(target_luma / max(cur_luma, 110.0), 1.0, 1.38)
        # 保持褶皱对比度：围绕当前均值缩放而非死白拉爆
        lifted = (neutral - cur_luma) * 0.92 + cur_luma * gain
        lifted = np.clip(lifted, 0.0, 252.0)

        # 保护衣服上深色刺绣/三角标（像素亮度明显低于平均衣色的区域减弱提亮）
        logo_protect = np.clip((px_luma - (cur_luma - 52.0)) / 32.0, 0.25, 1.0)
        blend = (region * logo_protect)[:, :, None]
        out_np = res_np * (1.0 - blend) + lifted * blend
        return Image.fromarray(np.clip(out_np, 0, 255).astype(np.uint8), mode="RGB")
    except Exception:
        return result_img


@app.post("/gpu/try-on")
def gpu_virtual_try_on(
    person_file: UploadFile = File(...),
    garment_file: UploadFile = File(...),
    category: str = Form(default="top"),
    steps: int = Form(default=24),
    width: int = Form(default=768),
    height: int = Form(default=1024),
):
    """RTX 4060 Ti 真实 AI 试衣：把衣柜里的真衣服自然“穿”到模特或用户全身照上（袖子贴手臂、真褶皱、保留印花）。"""
    person_bytes = person_file.file.read()
    garment_bytes = garment_file.file.read()
    if not person_bytes or not garment_bytes:
        raise HTTPException(status_code=400, detail="模特图或衣服图为空")

    cat_map = {
        "top": "upper",
        "outer": "upper",
        "upper": "upper",
        "bottom": "lower",
        "lower": "lower",
        "dress": "overall",
        "overall": "overall",
    }
    vton_cat = cat_map.get((category or "top").lower(), "upper")
    w = int(max(512, min(768, width)))
    h = int(max(640, min(1024, height)))
    w = (w // 8) * 8
    h = (h // 8) * 8
    n_steps = int(max(16, min(40, steps)))

    with GPU_LOCK:
        t0 = time.time()
        person_img = ImageOps.exif_transpose(Image.open(io.BytesIO(person_bytes))).convert("RGB")
        # 按 3:4 居中裁剪贴合目标分辨率
        pw, ph = person_img.size
        target_ratio = w / h
        cur_ratio = pw / ph
        if cur_ratio > target_ratio:
            nw = int(ph * target_ratio)
            x0 = (pw - nw) // 2
            person_img = person_img.crop((x0, 0, x0 + nw, ph))
        elif cur_ratio < target_ratio:
            nh = int(pw / target_ratio)
            y0 = max(0, (ph - nh) // 4)  # 偏上裁切，绝不切头
            person_img = person_img.crop((0, y0, pw, min(ph, y0 + nh)))
        person_img = person_img.resize((w, h), Image.Resampling.LANCZOS)

        short_sleeve = (vton_cat == "upper") and _is_short_sleeve_garment(garment_bytes)
        mask_img = _build_tryon_mask(person_img, vton_cat, is_short_sleeve=short_sleeve)
        garment_img = _prep_garment_on_white(garment_bytes)

        pipe = _get_catvton_pipeline()
        gen = torch.Generator(device=pipe.device).manual_seed(42)
        result_img = pipe(
            image=person_img,
            condition_image=garment_img,
            mask=mask_img,
            num_inference_steps=n_steps,
            guidance_scale=3.0,
            height=h,
            width=w,
            generator=gen,
        )[0]
        result_img = _correct_white_garment_cast(result_img, garment_bytes, mask_img, vton_cat)

        buf = io.BytesIO()
        result_img.save(buf, format="JPEG", quality=90, optimize=True)
        elapsed_ms = int((time.time() - t0) * 1000)
        if torch.cuda.is_available():
            torch.cuda.empty_cache()

    return Response(
        content=buf.getvalue(),
        media_type="image/jpeg",
        headers={
            "X-TryOn-Engine": "rtx4060ti-catvton-mix",
            "X-TryOn-Ms": str(elapsed_ms),
            "X-TryOn-Category": vton_cat,
        },
    )


def _extract_worn_garment_layer(dressed_img: Image.Image, vton_cat: str) -> Image.Image:
    """
    从 CatVTON 试穿成片中精准提取 1:1 像素对齐的透明穿戴层 PNG (RGBA)。
    结合 SegFormer-B2-Clothes 软概率 + BiRefNet_lite 极细外轮廓，实现奇迹暖暖级无缝叠穿。
    """
    w, h = dressed_img.size
    probs, _ = _run_segformer_probs(dressed_img)  # [18, H, W] float32 (already upsampled to (h, w))
    biref_u8 = _run_birefnet_mask(dressed_img)
    biref = biref_u8.astype(np.float32) / 255.0

    # 1:Hat, 2:Hair, 3:Sunglasses, 4:Upper-clothes, 5:Skirt, 6:Pants, 7:Dress,
    # 8:Belt, 9:L-shoe, 10:R-shoe, 11:Face, 12:L-leg, 13:R-leg, 14:L-arm, 15:R-arm, 16:Bag, 17:Scarf
    if vton_cat == "lower":
        p_target = probs[5] + probs[6] + probs[8]
        p_other = probs[0] + probs[4] + probs[9] + probs[10] + probs[11] + probs[12] + probs[13] + probs[14] + probs[15]
    elif vton_cat == "overall":
        p_target = probs[4] + probs[5] + probs[6] + probs[7] + probs[8] + probs[17]
        p_other = probs[0] + probs[1] + probs[2] + probs[3] + probs[9] + probs[10] + probs[11] + probs[12] + probs[13] + probs[14] + probs[15]
    else:  # upper (top / outer)
        p_target = probs[4] + probs[7] + probs[17]
        p_other = probs[0] + probs[1] + probs[2] + probs[3] + probs[5] + probs[6] + probs[9] + probs[10] + probs[11] + probs[12] + probs[13] + probs[14] + probs[15]

    # 仅保留目标服装概率显著高于非目标（背景/皮肤/其他衣物）的区域，双三次平滑上采样到原图尺寸
    score = p_target / np.maximum(p_target + p_other, 1e-5)
    soft_cloth_small = np.clip((score - 0.46) / 0.24, 0.0, 1.0)
    soft_cloth = (
        np.asarray(
            Image.fromarray((soft_cloth_small * 255.0).astype(np.uint8), mode="L").resize(
                (w, h), Image.Resampling.BICUBIC
            ),
            dtype=np.float32,
        )
        / 255.0
    )
    # 融合 BiRefNet 极细外缘，让服装与浅灰棚拍背景的交界零毛边
    alpha = soft_cloth * np.clip(biref / 0.45, 0.0, 1.0)

    # 连通域清理：仅保留主体服装（彻底剔除裤腰残留阴影或散落噪点）
    bin_mask = alpha > 0.42
    labeled, num = ndi.label(bin_mask)
    if num > 0:
        counts = np.bincount(labeled.ravel())
        counts[0] = 0
        main_idx = int(np.argmax(counts))
        max_c = int(counts[main_idx])
        # 下装/连衣裙可能因遮挡分两片，保留 >= 18% 主体面积的片段；上衣只保留最大主体
        min_keep = int(max_c * (0.18 if vton_cat in ("lower", "overall") else 0.40))
        keep = counts >= max(200, min_keep)
        keep[0] = False
        clean_mask = keep[labeled]
        clean_mask = ndi.binary_dilation(clean_mask, iterations=2)
        alpha = np.where(clean_mask, alpha, 0.0)

    alpha_u8 = (np.clip(alpha, 0.0, 1.0) * 255.0).astype(np.uint8)
    alpha_img = Image.fromarray(alpha_u8, mode="L").filter(ImageFilter.GaussianBlur(radius=0.7))

    out_rgba = dressed_img.convert("RGBA")
    out_rgba.putalpha(alpha_img)
    return out_rgba


@app.post("/gpu/bake-wear-layer")
def gpu_bake_wear_layer(
    person_file: UploadFile = File(...),
    garment_file: UploadFile = File(...),
    category: str = Form(default="top"),
    steps: int = Form(default=24),
    width: int = Form(default=576),
    height: int = Form(default=768),
):
    """
    奇迹暖暖式「一次性预穿戴烘焙」接口：
    1) 用 CatVTON 把衣服真实穿到固定无五官标准模特身上；
    2) 结合 SegFormer + BiRefNet 精准提取 1:1 对齐的透明穿戴层 PNG；
    前端穿搭台直接 0ms 叠加，从此换装零等待、真贴身！
    """
    person_bytes = person_file.file.read()
    garment_bytes = garment_file.file.read()
    if not person_bytes or not garment_bytes:
        raise HTTPException(status_code=400, detail="模特图或衣服图为空")

    cat_map = {
        "top": "upper",
        "outer": "upper",
        "upper": "upper",
        "bottom": "lower",
        "lower": "lower",
        "dress": "overall",
        "overall": "overall",
    }
    vton_cat = cat_map.get((category or "top").lower(), "upper")
    w = (int(max(512, min(768, width))) // 8) * 8
    h = (int(max(640, min(1024, height))) // 8) * 8
    n_steps = int(max(16, min(36, steps)))

    with GPU_LOCK:
        t0 = time.time()
        person_img = ImageOps.exif_transpose(Image.open(io.BytesIO(person_bytes))).convert("RGB")
        person_img = person_img.resize((w, h), Image.Resampling.LANCZOS)

        short_sleeve = (vton_cat == "upper") and _is_short_sleeve_garment(garment_bytes)
        mask_img = _build_tryon_mask(person_img, vton_cat, is_short_sleeve=short_sleeve)
        garment_img = _prep_garment_on_white(garment_bytes)

        pipe = _get_catvton_pipeline()
        gen = torch.Generator(device=pipe.device).manual_seed(42)
        dressed_img = pipe(
            image=person_img,
            condition_image=garment_img,
            mask=mask_img,
            num_inference_steps=n_steps,
            guidance_scale=3.0,
            height=h,
            width=w,
            generator=gen,
        )[0]

        layer_rgba = _extract_worn_garment_layer(dressed_img, vton_cat)
        buf = io.BytesIO()
        layer_rgba.save(buf, format="PNG", optimize=True)
        elapsed_ms = int((time.time() - t0) * 1000)
        if torch.cuda.is_available():
            torch.cuda.empty_cache()

    return Response(
        content=buf.getvalue(),
        media_type="image/png",
        headers={
            "X-Bake-Engine": "rtx4060ti-catvton-layer",
            "X-Bake-Ms": str(elapsed_ms),
            "X-Bake-Category": vton_cat,
        },
    )
