import asyncio
import base64
import datetime
import hashlib
import hmac
import io
import json
import struct
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import httpx
import numpy as np
from PIL import Image, ImageOps

from app.config import (
    HUNYUAN_3D_API_KEY,
    HUNYUAN_3D_API_URL,
    LOCAL_GPU_WORKER_URL,
    MANNEQUIN_SLOT_SPECS,
    TENCENT_HUNYUAN_REGION,
    TENCENT_SECRET_ID,
    TENCENT_SECRET_KEY,
    TRIPO_API_KEY,
)


def _dilate_rgb_into_transparent(rgba: np.ndarray, steps: int = 10) -> np.ndarray:
    """将前景边缘颜色向外扩散进透明区，彻底消除 3D 贴图采样边缘黑边"""
    rgb = rgba[:, :, :3].astype(np.float32).copy()
    valid = rgba[:, :, 3] > 60
    if not np.any(valid):
        return rgba[:, :, :3]

    for _ in range(steps):
        if np.all(valid):
            break
        acc = np.zeros_like(rgb)
        cnt = np.zeros(valid.shape, dtype=np.float32)
        for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            shifted_v = np.roll(np.roll(valid, dy, axis=0), dx, axis=1)
            shifted_c = np.roll(np.roll(rgb, dy, axis=0), dx, axis=1)
            acc += shifted_c * shifted_v[:, :, None]
            cnt += shifted_v.astype(np.float32)
        fill = (~valid) & (cnt > 0)
        rgb[fill] = acc[fill] / cnt[fill, None]
        valid[fill] = True

    return np.clip(rgb, 0, 255).astype(np.uint8)


def _compute_pillow_heightfield(
    mask: np.ndarray,
    max_depth: float = 0.125,
    min_depth: float = 0.018,
    flat_bottom_rows: int = 0,
) -> np.ndarray:
    """计算自然饱满的 3D 立体曲面高度场（支持鞋底平直厚实处理）"""
    h, w = mask.shape
    dist = mask.astype(np.float32)
    cur = mask.copy()
    for _ in range(1, 26):
        eroded = cur.copy()
        eroded[1:-1, 1:-1] = (
            cur[1:-1, 1:-1]
            & cur[:-2, 1:-1]
            & cur[2:, 1:-1]
            & cur[1:-1, :-2]
            & cur[1:-1, 2:]
        )
        eroded[0, :] = False
        eroded[-1, :] = False
        eroded[:, 0] = False
        eroded[:, -1] = False
        if not np.any(eroded):
            break
        dist += eroded.astype(np.float32)
        cur = eroded

    max_d = float(np.max(dist))
    if max_d <= 0:
        return np.zeros((h, w), dtype=np.float32)

    norm = dist / max_d
    z = np.sqrt(np.clip(norm, 0.0, 1.0)) * max_depth

    # 针对鞋子：底部鞋底区域保持饱满宽厚，不会向鞋底削尖
    if flat_bottom_rows > 0:
        ys, _ = np.where(mask)
        if len(ys):
            y_bot = int(ys.max())
            sole_start = max(0, y_bot - flat_bottom_rows)
            sole_zone = np.zeros_like(mask)
            sole_zone[sole_start : y_bot + 1, :] = True
            z = np.where(mask & sole_zone, np.maximum(z, max_depth * 0.78), z)

    for _ in range(3):
        padded = np.pad(z, 1, mode="edge")
        z_blur = (
            padded[:-2, :-2]
            + padded[:-2, 1:-1]
            + padded[:-2, 2:]
            + padded[1:-1, :-2]
            + padded[1:-1, 1:-1] * 2.0
            + padded[1:-1, 2:]
            + padded[2:, :-2]
            + padded[2:, 1:-1]
            + padded[2:, 2:]
        ) / 10.0
        z = np.where(mask, z_blur, 0.0)

    z = np.where(mask, np.maximum(z, min_depth), 0.0)
    return z.astype(np.float32)


def _pack_glb(
    pos_arr: np.ndarray,
    uv_arr: np.ndarray,
    idx_list: List[int],
    png_bytes: bytes,
    node_name: str = "Garment3D",
    roughness: float = 0.82,
    metallic: float = 0.03,
) -> Tuple[bytes, int, int, List[float], List[float]]:
    """通用标准 glTF 2.0 (.glb) 打包器：自动算平滑法线、4字节对齐、优先 uint16 兼容小程序全机型"""
    use_u16 = len(pos_arr) < 65535
    idx_arr = np.array(idx_list, dtype=np.uint16 if use_u16 else np.uint32)
    idx_comp = 5123 if use_u16 else 5125

    # 平滑顶点法线
    normals = np.zeros_like(pos_arr, dtype=np.float32)
    tris = idx_arr.reshape(-1, 3)
    v0 = pos_arr[tris[:, 0]]
    v1 = pos_arr[tris[:, 1]]
    v2 = pos_arr[tris[:, 2]]
    face_n = np.cross(v1 - v0, v2 - v0)
    np.add.at(normals, tris[:, 0], face_n)
    np.add.at(normals, tris[:, 1], face_n)
    np.add.at(normals, tris[:, 2], face_n)
    lens = np.linalg.norm(normals, axis=1, keepdims=True)
    normals = np.where(
        lens > 1e-8,
        normals / np.maximum(lens, 1e-8),
        np.array([0.0, 0.0, 1.0], dtype=np.float32),
    ).astype(np.float32)

    def pad4(b: bytes, pad_byte: bytes = b"\x00") -> bytes:
        rem = len(b) % 4
        return b if rem == 0 else b + pad_byte * (4 - rem)

    pos_bytes = pos_arr.astype(np.float32).tobytes()
    norm_bytes = normals.tobytes()
    uv_bytes = uv_arr.astype(np.float32).tobytes()
    idx_bytes = idx_arr.tobytes()

    chunks = [
        ("pos", pad4(pos_bytes), len(pos_bytes)),
        ("norm", pad4(norm_bytes), len(norm_bytes)),
        ("uv", pad4(uv_bytes), len(uv_bytes)),
        ("idx", pad4(idx_bytes), len(idx_bytes)),
        ("img", pad4(png_bytes), len(png_bytes)),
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
        "asset": {"version": "2.0", "generator": "AI-Wardrobe-3D-Standardizer-v2"},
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
                            "TEXCOORD_0": 2,
                        },
                        "indices": 3,
                        "material": 0,
                    }
                ],
            }
        ],
        "materials": [
            {
                "name": "GarmentPBR",
                "pbrMetallicRoughness": {
                    "baseColorTexture": {"index": 0},
                    "metallicFactor": metallic,
                    "roughnessFactor": roughness,
                },
                "doubleSided": True,
            }
        ],
        "textures": [{"sampler": 0, "source": 0}],
        "samplers": [{"magFilter": 9729, "minFilter": 9729, "wrapS": 33071, "wrapT": 33071}],
        "images": [{"bufferView": 4, "mimeType": "image/png"}],
        "buffers": [{"byteLength": len(bin_blob)}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": offsets["pos"][0], "byteLength": offsets["pos"][1], "target": 34962},
            {"buffer": 0, "byteOffset": offsets["norm"][0], "byteLength": offsets["norm"][1], "target": 34962},
            {"buffer": 0, "byteOffset": offsets["uv"][0], "byteLength": offsets["uv"][1], "target": 34962},
            {"buffer": 0, "byteOffset": offsets["idx"][0], "byteLength": offsets["idx"][1], "target": 34963},
            {"buffer": 0, "byteOffset": offsets["img"][0], "byteLength": offsets["img"][1]},
        ],
        "accessors": [
            {
                "bufferView": 0,
                "componentType": 5126,
                "count": len(pos_arr),
                "type": "VEC3",
                "min": pos_min,
                "max": pos_max,
            },
            {
                "bufferView": 1,
                "componentType": 5126,
                "count": len(normals),
                "type": "VEC3",
            },
            {
                "bufferView": 2,
                "componentType": 5126,
                "count": len(uv_arr),
                "type": "VEC2",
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
    return header + json_chunk + bin_chunk, len(pos_arr), len(idx_arr) // 3, pos_min, pos_max


def _build_double_sided_mesh(
    front_img: Image.Image,
    grid_res: int,
    scale_xy: float,
    max_depth: float,
    back_depth_ratio: float = 0.80,
    min_depth: float = 0.018,
    flat_bottom_rows: int = 0,
) -> Tuple[np.ndarray, np.ndarray, List[int]]:
    """根据前景透明遮罩构建拉普拉斯轮廓平滑的双面封闭立体网格"""
    grid_img = front_img.resize((grid_res, grid_res), Image.Resampling.BILINEAR)
    alpha_grid = np.array(grid_img)[:, :, 3] / 255.0
    v_mask = alpha_grid > 0.30

    cell_active = v_mask[:-1, :-1] & v_mask[1:, :-1] & v_mask[1:, 1:] & v_mask[:-1, 1:]
    if not np.any(cell_active):
        m = grid_res // 4
        cell_active[m : grid_res - m - 1, m : grid_res - m - 1] = True
        v_mask[m : grid_res - m, m : grid_res - m] = True

    z_field = _compute_pillow_heightfield(
        v_mask, max_depth=max_depth, min_depth=min_depth, flat_bottom_rows=flat_bottom_rows
    )

    used_v = np.zeros((grid_res, grid_res), dtype=np.bool_)
    used_v[:-1, :-1] |= cell_active
    used_v[1:, :-1] |= cell_active
    used_v[1:, 1:] |= cell_active
    used_v[:-1, 1:] |= cell_active

    front_idx = np.full((grid_res, grid_res), -1, dtype=np.int32)
    back_idx = np.full((grid_res, grid_res), -1, dtype=np.int32)
    positions: List[Tuple[float, float, float]] = []
    uvs: List[Tuple[float, float]] = []

    ys, xs = np.where(used_v)
    # 正面顶点 (u in [0, 0.5])
    for r, c in zip(ys.tolist(), xs.tolist()):
        u_raw = c / (grid_res - 1)
        v_raw = r / (grid_res - 1)
        x = (u_raw - 0.5) * scale_xy
        y = (0.5 - v_raw) * scale_xy
        z = float(z_field[r, c])
        front_idx[r, c] = len(positions)
        positions.append((x, y, z))
        uvs.append((u_raw * 0.498 + 0.001, v_raw))

    # 背面顶点 (u in [0.5, 1.0])
    for r, c in zip(ys.tolist(), xs.tolist()):
        u_raw = c / (grid_res - 1)
        v_raw = r / (grid_res - 1)
        x = (u_raw - 0.5) * scale_xy
        y = (0.5 - v_raw) * scale_xy
        z = -float(z_field[r, c]) * back_depth_ratio
        back_idx[r, c] = len(positions)
        positions.append((x, y, z))
        uvs.append((0.501 + u_raw * 0.498, v_raw))

    # 轮廓边界拉普拉斯平滑
    boundary_edges = []
    b_adj: Dict[int, List[int]] = {}
    c_ys, c_xs = np.where(cell_active)
    for r, c in zip(c_ys.tolist(), c_xs.tolist()):
        f00, f10 = int(front_idx[r, c]), int(front_idx[r + 1, c])
        f11, f01 = int(front_idx[r + 1, c + 1]), int(front_idx[r, c + 1])
        if r == 0 or not cell_active[r - 1, c]:
            boundary_edges.append((f00, f01))
        if r == grid_res - 2 or not cell_active[r + 1, c]:
            boundary_edges.append((f11, f10))
        if c == 0 or not cell_active[r, c - 1]:
            boundary_edges.append((f10, f00))
        if c == grid_res - 2 or not cell_active[r, c + 1]:
            boundary_edges.append((f01, f11))
    for a, b in boundary_edges:
        b_adj.setdefault(a, []).append(b)
        b_adj.setdefault(b, []).append(a)

    half_n = len(ys)
    pos_arr = np.array(positions, dtype=np.float32)
    uv_arr = np.array(uvs, dtype=np.float32)
    for _ in range(5):
        new_xy = pos_arr[:half_n, :2].copy()
        for v_id, nbs in b_adj.items():
            if len(nbs) >= 2:
                avg = np.mean(pos_arr[nbs, :2], axis=0)
                new_xy[v_id] = pos_arr[v_id, :2] * 0.45 + avg * 0.55
        pos_arr[:half_n, :2] = new_xy
        pos_arr[half_n:, :2] = new_xy

    u_s = np.clip(pos_arr[:half_n, 0] / scale_xy + 0.5, 0.0, 1.0)
    v_s = np.clip(0.5 - pos_arr[:half_n, 1] / scale_xy, 0.0, 1.0)
    uv_arr[:half_n, 0] = u_s * 0.498 + 0.001
    uv_arr[:half_n, 1] = v_s
    uv_arr[half_n:, 0] = 0.501 + u_s * 0.498
    uv_arr[half_n:, 1] = v_s

    # 构建双面主体三角形
    indices: List[int] = []
    ordered_boundary_edges: List[Tuple[int, int]] = []
    for r, c in zip(c_ys.tolist(), c_xs.tolist()):
        f00, f10 = int(front_idx[r, c]), int(front_idx[r + 1, c])
        f11, f01 = int(front_idx[r + 1, c + 1]), int(front_idx[r, c + 1])
        b00, b10 = int(back_idx[r, c]), int(back_idx[r + 1, c])
        b11, b01 = int(back_idx[r + 1, c + 1]), int(back_idx[r, c + 1])

        indices.extend([f00, f10, f11, f00, f11, f01])
        indices.extend([b00, b11, b10, b00, b01, b11])
        if r == 0 or not cell_active[r - 1, c]:
            ordered_boundary_edges.append((f00, f01))
        if r == grid_res - 2 or not cell_active[r + 1, c]:
            ordered_boundary_edges.append((f11, f10))
        if c == 0 or not cell_active[r, c - 1]:
            ordered_boundary_edges.append((f10, f00))
        if c == grid_res - 2 or not cell_active[r, c + 1]:
            ordered_boundary_edges.append((f01, f11))

    # 无缝中线桥接墙：为边界点生成前后共享的中线顶点（严格锁死各自半区 UV，彻底消除跨图集拉花中缝！）
    mid_front_map: Dict[int, int] = {}
    mid_back_map: Dict[int, int] = {}
    extra_pos: List[np.ndarray] = []
    extra_uv: List[np.ndarray] = []
    base_count = len(pos_arr)

    def get_mid_pair(f_v: int) -> Tuple[int, int]:
        if f_v in mid_front_map:
            return mid_front_map[f_v], mid_back_map[f_v]
        b_v = f_v + half_n
        mid_p = (pos_arr[f_v] + pos_arr[b_v]) * 0.5
        mf_id = base_count + len(extra_pos)
        extra_pos.append(mid_p)
        extra_uv.append(uv_arr[f_v].copy())
        mb_id = base_count + len(extra_pos)
        extra_pos.append(mid_p)
        extra_uv.append(uv_arr[b_v].copy())
        mid_front_map[f_v] = mf_id
        mid_back_map[f_v] = mb_id
        return mf_id, mb_id

    for fa, fb in ordered_boundary_edges:
        ba = fa + half_n
        bb = fb + half_n
        mfa, mba = get_mid_pair(fa)
        mfb, mbb = get_mid_pair(fb)
        # 前半墙（全用左半区正面/外侧 UV，绝不跨区）
        indices.extend([fa, fb, mfb, fa, mfb, mfa])
        # 后半墙（全用右半区背面/内侧 UV，绝不跨区）
        indices.extend([mba, mbb, bb, mba, bb, ba])

    if extra_pos:
        pos_arr = np.concatenate([pos_arr, np.asarray(extra_pos, dtype=np.float32)], axis=0)
        uv_arr = np.concatenate([uv_arr, np.asarray(extra_uv, dtype=np.float32)], axis=0)

    return pos_arr, uv_arr, indices


def _detect_shoe_toe_right(rgba_img: Image.Image) -> bool:
    """
    自动判断单只鞋侧面图的鞋头朝向（左 or 右）：
    原理：鞋帮/鞋跟区域（后半段）平均高度明显高于低矮的鞋头（前半段）。
    若右半段比左半段更矮，说明鞋头朝右（True）；否则鞋头朝左（False）。
    """
    alpha = np.array(rgba_img.resize((128, 128), Image.Resampling.BILINEAR))[:, :, 3] > 80
    ys, xs = np.where(alpha)
    if len(xs) < 40:
        return True
    x_min, x_max = int(xs.min()), int(xs.max())
    mid_x = (x_min + x_max) // 2
    left_mask = alpha[:, x_min:mid_x]
    right_mask = alpha[:, mid_x : x_max + 1]

    def avg_col_height(sub):
        col_h = np.sum(sub, axis=0)
        nz = col_h[col_h > 0]
        return float(np.mean(nz)) if len(nz) else 0.0

    # 鞋跟高、鞋头矮 -> 右半段更矮代表鞋头朝右
    return avg_col_height(right_mask) <= avg_col_height(left_mask)


def _align_rgba_to_reference_bbox(src_img: Image.Image, ref_img: Image.Image) -> Image.Image:
    """将内侧鞋图的有效轮廓精确缩放对齐到外侧鞋图的外接框，消除双侧拍摄大小/位置偏差导致的接缝"""
    ref_box = ref_img.split()[-1].getbbox()
    src_box = src_img.split()[-1].getbbox()
    if not ref_box or not src_box:
        return src_img.resize(ref_img.size, Image.Resampling.LANCZOS)
    rw, rh = max(1, ref_box[2] - ref_box[0]), max(1, ref_box[3] - ref_box[1])
    cropped = src_img.crop(src_box).resize((rw, rh), Image.Resampling.LANCZOS)
    aligned = Image.new("RGBA", ref_img.size, (0, 0, 0, 0))
    aligned.paste(cropped, (ref_box[0], ref_box[1]), cropped)
    return aligned


def _blend_seam_border_colors(outer_rgb: np.ndarray, inner_rgb: np.ndarray, outer_alpha: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """沿轮廓最外圈 10px 平滑融合内外侧边缘颜色，让中线过渡肉眼无接缝"""
    fg = outer_alpha > 120
    eroded = fg.copy()
    for _ in range(10):
        nxt = eroded.copy()
        nxt[1:, :] &= eroded[:-1, :]
        nxt[:-1, :] &= eroded[1:, :]
        nxt[:, 1:] &= eroded[:, :-1]
        nxt[:, :-1] &= eroded[:, 1:]
        eroded = nxt
    ring = fg & (~eroded)
    if not np.any(ring):
        return outer_rgb, inner_rgb
    avg = (outer_rgb.astype(np.float32) + inner_rgb.astype(np.float32)) * 0.5
    o_out = outer_rgb.astype(np.float32).copy()
    i_out = inner_rgb.astype(np.float32).copy()
    o_out[ring] = o_out[ring] * 0.45 + avg[ring] * 0.55
    i_out[ring] = i_out[ring] * 0.45 + avg[ring] * 0.55
    return np.clip(o_out, 0, 255).astype(np.uint8), np.clip(i_out, 0, 255).astype(np.uint8)


def generate_shoe_pair_glb(
    outer_side_png: Path,
    output_glb_path: Path,
    inner_side_png: Optional[Path] = None,
    grid_res: int = 76,
    allow_triposr: bool = True,
) -> Dict[str, Any]:
    """
    专属鞋履 3D 建模器：
    1) 本地 RTX 4060 Ti 算力在线时，优先调用 TripoSR 生成真正封闭一体、360° 无中缝的立体双鞋 .glb；
    2) 离线/兜底时，采用无缝中线 UV + 双侧轮廓对齐 + 边缘色融合算法构建零中缝鞋楦并镜像成双。
    """
    spec = MANNEQUIN_SLOT_SPECS["shoes"]
    if allow_triposr and LOCAL_GPU_WORKER_URL:
        try:
            with httpx.Client(timeout=httpx.Timeout(45.0, connect=1.5)) as client:
                r = client.post(
                    f"{LOCAL_GPU_WORKER_URL}/gpu/reconstruct-3d",
                    files={"file": (outer_side_png.name, outer_side_png.read_bytes(), "image/png")},
                    data={"category": "shoes", "mc_resolution": "144"},
                )
                if r.status_code == 200 and len(r.content) > 1000 and r.content[:4] == b"glTF":
                    output_glb_path.parent.mkdir(parents=True, exist_ok=True)
                    output_glb_path.write_bytes(r.content)
                    tris = int(r.headers.get("X-3D-Triangles", "0") or 0)
                    verts = int(r.headers.get("X-3D-Vertices", "0") or 0)
                    return {
                        "engine": "rtx4060ti-triposr-shoe-pair",
                        "vertices": verts,
                        "triangles": tris,
                        "size_kb": round(len(r.content) / 1024, 1),
                        "has_real_back": True,
                        "shoe_pair": True,
                        "facing": "+Z",
                        "mannequin_slot": spec["slot"],
                        "slot_label": spec["slot_label"],
                        "anchor_name": spec["anchor_name"],
                        "anchor_offset": spec["anchor_offset"],
                        "target_length_m": spec["target_length"],
                        "bbox": [0.76, 0.36, 0.88],
                        "ready_for_mannequin": True,
                    }
        except Exception:
            pass

    outer_img = Image.open(str(outer_side_png)).convert("RGBA")
    toe_points_right = _detect_shoe_toe_right(outer_img)
    # 统一先让外侧图处于“鞋头朝右”的标准方向，方便后续旋转到 +Z
    if not toe_points_right:
        outer_img = ImageOps.mirror(outer_img)

    tex_outer = outer_img.resize((512, 512), Image.Resampling.LANCZOS)
    outer_arr = np.array(tex_outer)
    outer_rgb = _dilate_rgb_into_transparent(outer_arr, steps=12)

    has_real_inner = False
    if inner_side_png and inner_side_png.exists():
        inner_img = Image.open(str(inner_side_png)).convert("RGBA")
        # 统一对齐到“鞋头朝右”，再按外侧轮廓外接框精确套准，消除双侧拍摄误差
        if not _detect_shoe_toe_right(inner_img):
            inner_img = ImageOps.mirror(inner_img)
        inner_img = _align_rgba_to_reference_bbox(inner_img, outer_img)
        tex_inner = inner_img.resize((512, 512), Image.Resampling.LANCZOS)
        inner_rgb = _dilate_rgb_into_transparent(np.array(tex_inner), steps=12)
        outer_rgb, inner_rgb = _blend_seam_border_colors(outer_rgb, inner_rgb, outer_arr[:, :, 3])
        has_real_inner = True
    else:
        inner_rgb = np.clip(outer_rgb.astype(np.float32) * 0.94, 0, 255).astype(np.uint8)

    atlas = np.concatenate([outer_rgb, inner_rgb], axis=1)
    tex_buf = io.BytesIO()
    Image.fromarray(atlas, mode="RGB").save(tex_buf, format="PNG", optimize=True)
    png_bytes = tex_buf.getvalue()

    # 构建单只 3D 鞋楦：以侧视图为 XY 平面，沿 Z 轴做真实鞋宽挤出（约鞋长的 36% 宽）
    pos_side, uv_side, idx_side = _build_double_sided_mesh(
        outer_img,
        grid_res=grid_res,
        scale_xy=1.0,
        max_depth=0.175,
        back_depth_ratio=0.95,
        min_depth=0.055,
        flat_bottom_rows=max(4, grid_res // 10),
    )

    # 旋转坐标系：把侧视图的 +X（鞋头）转到标准 3D 模特的 +Z（正前方），鞋宽沿 X 轴！
    # 旋转矩阵 (x', y', z') = (z, y, x) -> 注意行列式 = -1，翻转绕序保持法线朝外
    # 更稳妥的右手系 90° 绕 Y 轴旋转：(x', y', z') = (-z, y, x)（行列式 = +1，保绕序！）
    single_pos = np.empty_like(pos_side)
    single_pos[:, 0] = -pos_side[:, 2]  # 鞋宽 X
    single_pos[:, 1] = pos_side[:, 1]   # 鞋高 Y
    single_pos[:, 2] = pos_side[:, 0]   # 鞋长 Z（+Z = 鞋头朝前！）

    # 归一化单只鞋长度为标准 0.88 单位（展示舞台美观，同时记录真实米制比例 0.28m）
    z_span = float(single_pos[:, 2].max() - single_pos[:, 2].min())
    norm_s = 0.88 / max(0.01, z_span)
    single_pos *= norm_s
    # 中心对齐：Z 居中，Y 居中（同时记录脚底 y_min 方便贴地）
    single_pos[:, 2] -= float((single_pos[:, 2].max() + single_pos[:, 2].min()) * 0.5)
    single_pos[:, 1] -= float((single_pos[:, 1].max() + single_pos[:, 1].min()) * 0.5)

    # 自动左右对称镜像组成一双完整 3D 鞋！
    half_gap = 0.26
    left_pos = single_pos.copy()
    left_pos[:, 0] -= half_gap

    right_pos = single_pos.copy()
    right_pos[:, 0] = -right_pos[:, 0] + half_gap

    n_single = len(single_pos)
    pair_pos = np.concatenate([left_pos, right_pos], axis=0)
    pair_uv = np.concatenate([uv_side, uv_side], axis=0)

    # 右脚做了 X 镜像，三角形绕序翻转 (i0, i2, i1) 保持外法线正确
    right_idx = []
    for k in range(0, len(idx_side), 3):
        right_idx.extend([idx_side[k] + n_single, idx_side[k + 2] + n_single, idx_side[k + 1] + n_single])
    pair_idx = idx_side + right_idx

    glb_bytes, verts, tris, pmin, pmax = _pack_glb(
        pair_pos, pair_uv, pair_idx, png_bytes, node_name="ShoePair3D", roughness=0.68, metallic=0.05
    )
    output_glb_path.parent.mkdir(parents=True, exist_ok=True)
    output_glb_path.write_bytes(glb_bytes)

    spec = MANNEQUIN_SLOT_SPECS["shoes"]
    return {
        "engine": "local-shoe-pair-dual" if has_real_inner else "local-shoe-pair",
        "vertices": verts,
        "triangles": tris,
        "size_kb": round(len(glb_bytes) / 1024, 1),
        "has_real_back": has_real_inner,
        "shoe_pair": True,
        "facing": "+Z",
        "mannequin_slot": spec["slot"],
        "slot_label": spec["slot_label"],
        "anchor_name": spec["anchor_name"],
        "anchor_offset": spec["anchor_offset"],
        "target_length_m": spec["target_length"],
        "bbox": [round(pmax[i] - pmin[i], 3) for i in range(3)],
        "ready_for_mannequin": True,
    }


def generate_local_sculpted_glb(
    cutout_png_path: Path,
    output_glb_path: Path,
    grid_res: int = 84,
    back_cutout_png_path: Optional[Path] = None,
    category: str = "top",
    allow_triposr: bool = True,
) -> Dict[str, Any]:
    """
    统一本地 3D 建模入口：
    - 若品类为 shoes：自动走专属鞋履 3D 建模（单只侧拍 -> 饱满鞋楦 + 自动左右镜像成双）
    - 其他服装/包袋品类：双面立体曲面建模（支持真实正+背双图分别贴合前后两面，并按 3D 模特标准归一化）
    """
    if category == "shoes":
        return generate_shoe_pair_glb(
            outer_side_png=cutout_png_path,
            output_glb_path=output_glb_path,
            inner_side_png=back_cutout_png_path,
            grid_res=min(grid_res, 80),
            allow_triposr=allow_triposr,
        )

    front_img = Image.open(str(cutout_png_path)).convert("RGBA")
    tex_front = front_img.resize((512, 512), Image.Resampling.LANCZOS)
    front_rgb = _dilate_rgb_into_transparent(np.array(tex_front), steps=10)

    has_real_back = False
    if back_cutout_png_path and back_cutout_png_path.exists():
        # 背面实拍图水平镜像后贴在模型 -Z 背面：当你绕到衣服背后看时左右袖与现实完全一致
        back_img = ImageOps.mirror(Image.open(str(back_cutout_png_path)).convert("RGBA"))
        tex_back = back_img.resize((512, 512), Image.Resampling.LANCZOS)
        back_rgb = _dilate_rgb_into_transparent(np.array(tex_back), steps=10)
        has_real_back = True
    else:
        back_rgb = np.clip(front_rgb.astype(np.float32) * 0.87, 0, 255).astype(np.uint8)

    atlas = np.concatenate([front_rgb, back_rgb], axis=1)
    tex_buf = io.BytesIO()
    Image.fromarray(atlas, mode="RGB").save(tex_buf, format="PNG", optimize=True)
    png_bytes = tex_buf.getvalue()

    # 不同品类的真实体积厚度系数
    depth_map = {
        "outer": 0.145,
        "top": 0.125,
        "dress": 0.130,
        "bottom": 0.115,
        "bag": 0.175,
        "accessory": 0.135,
    }
    max_depth = depth_map.get(category, 0.125)
    pos_arr, uv_arr, indices = _build_double_sided_mesh(
        front_img,
        grid_res=grid_res,
        scale_xy=1.18,
        max_depth=max_depth,
        back_depth_ratio=0.82 if has_real_back else 0.72,
    )

    glb_bytes, verts, tris, pmin, pmax = _pack_glb(
        pos_arr, uv_arr, indices, png_bytes, node_name=f"Garment_{category}"
    )
    output_glb_path.parent.mkdir(parents=True, exist_ok=True)
    output_glb_path.write_bytes(glb_bytes)

    spec = MANNEQUIN_SLOT_SPECS.get(category, MANNEQUIN_SLOT_SPECS["top"])
    return {
        "engine": "local-dual-sculpt" if has_real_back else "local-sculpt",
        "vertices": verts,
        "triangles": tris,
        "size_kb": round(len(glb_bytes) / 1024, 1),
        "has_real_back": has_real_back,
        "shoe_pair": False,
        "facing": "+Z",
        "mannequin_slot": spec["slot"],
        "slot_label": spec["slot_label"],
        "anchor_name": spec["anchor_name"],
        "anchor_offset": spec["anchor_offset"],
        "target_height_m": spec.get("target_height", 0.70),
        "bbox": [round(pmax[i] - pmin[i], 3) for i in range(3)],
        "ready_for_mannequin": True,
    }


def normalize_external_glb(glb_path: Path, category: str = "top") -> Dict[str, Any]:
    """
    面向“后期 3D 模特换装”的云端 .glb 标准化后处理：
    读取任意外部 AI（混元3D / Tripo3D）生成的 .glb 包围盒，在根节点注入居中归零与统一缩放变换，
    并提取装配元数据（面数、包围盒、标准模特插槽与挂点）。
    """
    raw = glb_path.read_bytes()
    if len(raw) < 20 or struct.unpack("<I", raw[:4])[0] != 0x46546C67:
        raise ValueError("返回的不是合法的 .glb 二进制文件")

    json_len, json_type = struct.unpack("<II", raw[12:20])
    if json_type != 0x4E4F534A:
        raise ValueError("GLB JSON chunk 损坏")

    gltf = json.loads(raw[20 : 20 + json_len].decode("utf-8"))
    bin_chunk_raw = raw[20 + json_len :]

    # 统计整体顶点数、面数和包围盒
    total_verts = 0
    total_tris = 0
    mins = np.array([1e9, 1e9, 1e9], dtype=np.float64)
    maxs = np.array([-1e9, -1e9, -1e9], dtype=np.float64)
    accessors = gltf.get("accessors", [])

    for mesh in gltf.get("meshes", []):
        for prim in mesh.get("primitives", []):
            pos_idx = prim.get("attributes", {}).get("POSITION")
            if pos_idx is not None and pos_idx < len(accessors):
                acc = accessors[pos_idx]
                total_verts += int(acc.get("count", 0))
                if "min" in acc and "max" in acc:
                    mins = np.minimum(mins, np.array(acc["min"], dtype=np.float64))
                    maxs = np.maximum(maxs, np.array(acc["max"], dtype=np.float64))
            idx_i = prim.get("indices")
            if idx_i is not None and idx_i < len(accessors):
                total_tris += int(accessors[idx_i].get("count", 0)) // 3

    # 注入标准归一化根节点（居中原点 + 统一最大边长 1.15 适配舞台与后期模特换装）
    if np.all(np.isfinite(mins)) and np.all(maxs > mins):
        extent = maxs - mins
        max_dim = float(np.max(extent))
        scale_factor = 1.15 / max(1e-4, max_dim)
        center = (mins + maxs) * 0.5
        translation = (-center * scale_factor).tolist()

        orig_scene_idx = gltf.get("scene", 0)
        scenes = gltf.get("scenes", [{"nodes": []}])
        orig_roots = scenes[orig_scene_idx].get("nodes", [])
        nodes = gltf.setdefault("nodes", [])
        wrapper_idx = len(nodes)
        nodes.append(
            {
                "name": f"Normalized_{category}",
                "children": orig_roots,
                "scale": [round(scale_factor, 6)] * 3,
                "translation": [round(t, 6) for t in translation],
            }
        )
        scenes[orig_scene_idx]["nodes"] = [wrapper_idx]

        new_json = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
        rem = len(new_json) % 4
        if rem:
            new_json += b" " * (4 - rem)
        total_len = 12 + 8 + len(new_json) + len(bin_chunk_raw)
        out_bytes = (
            struct.pack("<III", 0x46546C67, 2, total_len)
            + struct.pack("<II", len(new_json), 0x4E4F534A)
            + new_json
            + bin_chunk_raw
        )
        glb_path.write_bytes(out_bytes)
        norm_bbox = [round(float(extent[i] * scale_factor), 3) for i in range(3)]
    else:
        norm_bbox = [1.0, 1.0, 0.4]

    spec = MANNEQUIN_SLOT_SPECS.get(category, MANNEQUIN_SLOT_SPECS["top"])
    return {
        "vertices": total_verts,
        "triangles": total_tris,
        "size_kb": round(glb_path.stat().st_size / 1024, 1),
        "facing": "+Z",
        "mannequin_slot": spec["slot"],
        "slot_label": spec["slot_label"],
        "anchor_name": spec["anchor_name"],
        "anchor_offset": spec["anchor_offset"],
        "bbox": norm_bbox,
        "ready_for_mannequin": True,
    }


def _tencent_tc3_headers(action: str, payload_str: str, service: str = "hunyuan", host: str = "hunyuan.tencentcloudapi.com", version: str = "2023-09-01") -> Dict[str, str]:
    """腾讯云 TC3-HMAC-SHA256 官方签名（零外部 SDK 依赖）"""
    ts = int(time.time())
    date = datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).strftime("%Y-%m-%d")
    ct = "application/json; charset=utf-8"
    canonical_headers = f"content-type:{ct}\nhost:{host}\nx-tc-action:{action.lower()}\n"
    signed_headers = "content-type;host;x-tc-action"
    hashed_payload = hashlib.sha256(payload_str.encode("utf-8")).hexdigest()
    canonical_request = f"POST\n/\n\n{canonical_headers}\n{signed_headers}\n{hashed_payload}"

    cred_scope = f"{date}/{service}/tc3_request"
    str_to_sign = f"TC3-HMAC-SHA256\n{ts}\n{cred_scope}\n{hashlib.sha256(canonical_request.encode('utf-8')).hexdigest()}"

    def _sign(key: bytes, msg: str) -> bytes:
        return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()

    k_date = _sign(("TC3" + TENCENT_SECRET_KEY).encode("utf-8"), date)
    k_service = _sign(k_date, service)
    k_signing = _sign(k_service, "tc3_request")
    sig = hmac.new(k_signing, str_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()

    auth = f"TC3-HMAC-SHA256 Credential={TENCENT_SECRET_ID}/{cred_scope}, SignedHeaders={signed_headers}, Signature={sig}"
    return {
        "Authorization": auth,
        "Content-Type": ct,
        "Host": host,
        "X-TC-Action": action,
        "X-TC-Timestamp": str(ts),
        "X-TC-Version": version,
        "X-TC-Region": TENCENT_HUNYUAN_REGION,
    }


async def run_cloud_or_hd_3d_job(
    front_cutout_path: Path,
    output_glb_path: Path,
    category: str = "top",
    back_cutout_path: Optional[Path] = None,
    preferred_engine: str = "auto",
    progress_cb: Optional[Callable[[int, str], None]] = None,
) -> Tuple[bool, str, str, Dict[str, Any]]:
    """
    统一异步真 3D 重建管道（支持实时进度回调）：
    1. 腾讯云混元生 3D (TENCENT_SECRET_ID + TENCENT_SECRET_KEY) — 支持单图 & 正背多视图
    2. Tripo3D v2 API (TRIPO_API_KEY) — 支持单图 & 多视图
    3. 自定义混元代理 (HUNYUAN_3D_API_URL)
    4. 未配置密钥时：本地 104x104 高密度精雕（含双面真实贴图 & 鞋履镜像双脚）
    """
    def report(pct: int, msg: str):
        if progress_cb:
            progress_cb(pct, msg)

    # 0) 优先检测本地 RTX 4060 Ti 8GB GPU 算力节点（免费跑 TripoSR 真 360° 立体 3D！）
    if preferred_engine in ("auto", "gpu", "triposr") and LOCAL_GPU_WORKER_URL:
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(90.0, connect=1.5)) as client:
                chk = await client.get(f"{LOCAL_GPU_WORKER_URL}/health")
                if chk.status_code == 200 and chk.json().get("ok"):
                    report(22, "已连接本地 RTX 4060 Ti，正在运行 TripoSR 真 360° 3D 重建...")
                    with open(front_cutout_path, "rb") as f:
                        res = await client.post(
                            f"{LOCAL_GPU_WORKER_URL}/gpu/reconstruct-3d",
                            files={"file": (front_cutout_path.name, f, "image/png")},
                            data={"category": category, "mc_resolution": "144" if category == "shoes" else "160"},
                        )
                    if res.status_code == 200 and len(res.content) > 1024 and res.content[:4] == b"glTF":
                        report(92, "TripoSR 真 3D 网格已生成，正在写入标准模型...")
                        output_glb_path.write_bytes(res.content)
                        spec = MANNEQUIN_SLOT_SPECS.get(category, MANNEQUIN_SLOT_SPECS["top"])
                        eng = res.headers.get("X-3D-Engine") or "rtx4060ti-triposr"
                        verts = int(res.headers.get("X-3D-Vertices", "0") or 0)
                        tris = int(res.headers.get("X-3D-Triangles", "0") or 0)
                        meta = {
                            "engine": eng,
                            "vertices": verts,
                            "triangles": tris,
                            "size_kb": round(len(res.content) / 1024, 1),
                            "has_real_back": True,
                            "shoe_pair": category == "shoes",
                            "facing": "+Z",
                            "mannequin_slot": spec["slot"],
                            "slot_label": spec["slot_label"],
                            "anchor_name": spec["anchor_name"],
                            "anchor_offset": spec["anchor_offset"],
                            "bbox": [0.85, 0.95, 0.50],
                            "ready_for_mannequin": True,
                        }
                        tris = res.headers.get("X-3D-Triangles")
                        if tris and tris.isdigit():
                            meta["triangles"] = int(tris)
                        elapsed = res.headers.get("X-3D-Elapsed", "")
                        report(100, f"RTX 4060 Ti TripoSR 真 360° 3D 重建完成（耗时 {elapsed}s）")
                        return (
                            True,
                            "rtx4060ti-triposr",
                            f"已由本地 RTX 4060 Ti 运行 TripoSR 生成真 360° 立体 3D 模型（耗时 {elapsed}s）",
                            meta,
                        )
        except Exception as e:
            report(40, f"本地 GPU 节点未在线，自动回落至云端/高清重建...")

    # 1) 腾讯云混元生 3D 官方直连
    use_tencent = (preferred_engine in ("auto", "hunyuan")) and TENCENT_SECRET_ID and TENCENT_SECRET_KEY
    if use_tencent:
        try:
            report(15, "正在提交至腾讯云 · 混元生 3D...")
            b64_front = base64.b64encode(front_cutout_path.read_bytes()).decode("ascii")
            body: Dict[str, Any] = {
                "ImageBase64": b64_front,
                "ResultFormat": "GLB",
                "EnablePBR": True,
            }
            if back_cutout_path and back_cutout_path.exists():
                b64_back = base64.b64encode(back_cutout_path.read_bytes()).decode("ascii")
                body["MultiViewImages"] = [{"ViewType": "back", "ViewImageBase64": b64_back}]

            payload_str = json.dumps(body, separators=(",", ":"))
            async with httpx.AsyncClient(timeout=120.0) as client:
                sub = await client.post(
                    "https://hunyuan.tencentcloudapi.com/",
                    headers=_tencent_tc3_headers("SubmitHunyuanTo3DJob", payload_str),
                    content=payload_str,
                )
                sub.raise_for_status()
                resp_data = sub.json().get("Response", {})
                if "Error" in resp_data:
                    raise RuntimeError(resp_data["Error"].get("Message", "混元3D提交失败"))
                job_id = resp_data["JobId"]

                for step in range(45):
                    await asyncio.sleep(3)
                    report(min(88, 22 + step * 2), "腾讯云混元 3D 正在重建真体积网格与贴图...")
                    q_payload = json.dumps({"JobId": job_id}, separators=(",", ":"))
                    q = await client.post(
                        "https://hunyuan.tencentcloudapi.com/",
                        headers=_tencent_tc3_headers("QueryHunyuanTo3DJob", q_payload),
                        content=q_payload,
                    )
                    q.raise_for_status()
                    q_resp = q.json().get("Response", {})
                    status = q_resp.get("Status")
                    if status == "DONE":
                        files = q_resp.get("ResultFile3Ds", [])
                        glb_item = next((f for f in files if str(f.get("Type", "")).upper() == "GLB"), files[0] if files else None)
                        if not glb_item or not glb_item.get("Url"):
                            raise RuntimeError("混元3D未返回 GLB 下载链接")
                        report(92, "正在下载并执行 3D 模特标准归一化...")
                        dl = await client.get(glb_item["Url"])
                        dl.raise_for_status()
                        output_glb_path.write_bytes(dl.content)
                        meta = normalize_external_glb(output_glb_path, category=category)
                        meta["engine"] = "tencent-hunyuan-3d"
                        meta["has_real_back"] = True
                        report(100, "腾讯云混元 3D 真体积模型构建完成")
                        return True, "tencent-hunyuan-3d", "已通过腾讯云混元生 3D 生成真体积模型并完成模特标准归一化", meta
                    if status == "FAIL":
                        raise RuntimeError(q_resp.get("ErrorMessage", "混元3D生成失败"))
            raise TimeoutError("混元 3D 生成超时")
        except Exception as e:
            report(60, f"混元 3D 调用异常({e})，自动切换本地高清重建...")

    # 2) Tripo3D v2 OpenAPI
    use_tripo = (preferred_engine in ("auto", "tripo")) and TRIPO_API_KEY
    if use_tripo:
        try:
            report(15, "正在上传图片至 Tripo3D...")
            headers = {"Authorization": f"Bearer {TRIPO_API_KEY}"}
            async with httpx.AsyncClient(timeout=120.0) as client:
                with open(front_cutout_path, "rb") as f:
                    up = await client.post(
                        "https://api.tripo3d.ai/v2/openapi/upload",
                        headers=headers,
                        files={"file": (front_cutout_path.name, f, "image/png")},
                    )
                up.raise_for_status()
                front_token = up.json()["data"]["image_token"]

                if back_cutout_path and back_cutout_path.exists():
                    with open(back_cutout_path, "rb") as f:
                        up_b = await client.post(
                            "https://api.tripo3d.ai/v2/openapi/upload",
                            headers=headers,
                            files={"file": (back_cutout_path.name, f, "image/png")},
                        )
                    up_b.raise_for_status()
                    back_token = up_b.json()["data"]["image_token"]
                    task_body = {
                        "type": "multiview_to_model",
                        "files": [
                            {"type": "png", "file_token": front_token},
                            {"type": "png", "file_token": back_token},
                        ],
                    }
                else:
                    task_body = {
                        "type": "image_to_model",
                        "file": {"type": "png", "file_token": front_token},
                    }

                task_resp = await client.post(
                    "https://api.tripo3d.ai/v2/openapi/task",
                    headers=headers,
                    json=task_body,
                )
                task_resp.raise_for_status()
                task_id = task_resp.json()["data"]["task_id"]

                for step in range(40):
                    await asyncio.sleep(3)
                    poll = await client.get(f"https://api.tripo3d.ai/v2/openapi/task/{task_id}", headers=headers)
                    poll.raise_for_status()
                    data = poll.json()["data"]
                    pct = int(data.get("progress") or min(85, 20 + step * 2))
                    report(max(20, min(90, pct)), f"Tripo3D 正在重建 3D 网格 ({pct}%)...")
                    if data.get("status") == "success":
                        glb_url = data["output"].get("pbr_model") or data["output"]["model"]
                        report(94, "正在下载并执行 3D 模特标准归一化...")
                        glb_res = await client.get(glb_url)
                        glb_res.raise_for_status()
                        output_glb_path.write_bytes(glb_res.content)
                        meta = normalize_external_glb(output_glb_path, category=category)
                        meta["engine"] = "tripo3d-cloud"
                        meta["has_real_back"] = True
                        report(100, "Tripo3D 云端真体积模型构建完成")
                        return True, "tripo3d-cloud", "已通过 Tripo3D 生成真体积模型并完成模特标准归一化", meta
                    if data.get("status") in ("failed", "cancelled"):
                        raise RuntimeError("Tripo3D 任务失败")
        except Exception as e:
            report(60, f"Tripo3D 调用异常({e})，自动切换本地高清重建...")

    # 3) 自定义混元 3D 代理接口
    if HUNYUAN_3D_API_URL:
        try:
            report(30, "正在调用自定义 3D 建模接口...")
            headers = {"Authorization": f"Bearer {HUNYUAN_3D_API_KEY}"} if HUNYUAN_3D_API_KEY else {}
            async with httpx.AsyncClient(timeout=120.0) as client:
                with open(front_cutout_path, "rb") as f:
                    resp = await client.post(HUNYUAN_3D_API_URL, headers=headers, files={"image": (front_cutout_path.name, f, "image/png")})
                resp.raise_for_status()
                output_glb_path.write_bytes(resp.content)
            meta = normalize_external_glb(output_glb_path, category=category)
            meta["engine"] = "hunyuan3d-proxy"
            meta["has_real_back"] = True
            report(100, "云端 3D 建模完成")
            return True, "hunyuan3d-proxy", "已通过云端 3D 接口重建并完成模特归一化", meta
        except Exception as e:
            report(60, f"代理接口调用异常({e})，自动切换本地高清重建...")

    # 4) 本地高密度精雕兜底（免费离线、零报错）
    report(45, "正在执行本地 104×104 高精度双面贴图 3D 精雕...")
    await asyncio.sleep(0.2)
    meta = generate_local_sculpted_glb(
        front_cutout_path,
        output_glb_path,
        grid_res=104 if category != "shoes" else 88,
        back_cutout_png_path=back_cutout_path,
        category=category,
        allow_triposr=(preferred_engine != "hd"),
    )
    meta["engine"] = meta["engine"] + "-hd"
    report(100, "本地高清 3D 精雕完成")
    msg = (
        f"已完成本地高清 3D 精雕（{meta['triangles']} 面 / {meta['size_kb']}KB，已按「{meta['slot_label']}」标准化）。"
        "如需云端 AI 真体积重建，配置 TENCENT_SECRET_ID/KEY（腾讯云混元3D）或 TRIPO_API_KEY 即可一键直连。"
    )
    return False, meta["engine"], msg, meta
