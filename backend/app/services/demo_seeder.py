import json
from datetime import date
from pathlib import Path
from typing import Tuple

from PIL import Image, ImageDraw, ImageFilter

from app.config import CUTOUT_DIR, MODEL_DIR, ORIGINAL_DIR
from app.database import db_session
from app.services.model_3d import generate_local_sculpted_glb


def _shade_layer(img: Image.Image) -> Image.Image:
    """给插画单品增加轻微布料立体光影，让 2D 卡片和 3D 贴图都更有质感"""
    w, h = img.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    for x in range(0, w, 4):
        t = abs((x - w * 0.45) / (w * 0.55))
        dark = int(min(48, t * 44))
        od.line([(x, 0), (x, h)], fill=(18, 20, 28, dark), width=4)
    overlay = overlay.filter(ImageFilter.GaussianBlur(radius=12))
    out = Image.alpha_composite(img, overlay)
    # 恢复原透明区域
    out.putalpha(img.split()[-1])
    return out


def _draw_hoodie() -> Image.Image:
    img = Image.new("RGBA", (768, 768), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    base = (242, 239, 233, 255)
    trim = (218, 214, 206, 255)
    line = (182, 178, 170, 255)
    # 左右袖子
    d.polygon([(210, 195), (90, 495), (165, 525), (255, 310)], fill=base, outline=line)
    d.polygon([(558, 195), (678, 495), (603, 525), (513, 310)], fill=base, outline=line)
    # 衣服主体
    d.rounded_rectangle([(208, 185), (560, 620)], radius=38, fill=base, outline=line, width=4)
    # 帽子
    d.ellipse([(278, 110), (490, 255)], fill=(232, 228, 220, 255), outline=line, width=4)
    d.ellipse([(318, 152), (450, 232)], fill=(205, 200, 192, 255))
    # 抽绳
    d.line([(352, 230), (348, 335)], fill=(150, 146, 138, 255), width=6)
    d.line([(416, 230), (420, 335)], fill=(150, 146, 138, 255), width=6)
    # 袋鼠兜
    d.polygon([(282, 445), (486, 445), (512, 558), (256, 558)], fill=trim, outline=line)
    # 下摆罗纹
    d.rounded_rectangle([(212, 588), (556, 636)], radius=12, fill=trim, outline=line, width=3)
    # 胸前极简印花
    d.rounded_rectangle([(324, 305), (444, 345)], radius=8, fill=(52, 58, 70, 255))
    d.line([(345, 325), (423, 325)], fill=(242, 239, 233, 255), width=5)
    return _shade_layer(img)


def _draw_trench_coat() -> Image.Image:
    img = Image.new("RGBA", (768, 768), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    base = (194, 162, 122, 255)
    dark = (164, 132, 95, 255)
    line = (128, 100, 70, 255)
    # 袖子
    d.polygon([(225, 145), (105, 485), (175, 505), (260, 260)], fill=base, outline=line)
    d.polygon([(543, 145), (663, 485), (593, 505), (508, 260)], fill=base, outline=line)
    # 长款衣身
    d.polygon([(225, 135), (543, 135), (585, 675), (183, 675)], fill=base, outline=line)
    # 大翻领
    d.polygon([(310, 135), (384, 290), (260, 245)], fill=dark, outline=line)
    d.polygon([(458, 135), (384, 290), (508, 245)], fill=dark, outline=line)
    # 中缝与双排扣
    d.line([(384, 285), (384, 675)], fill=line, width=4)
    for y in (320, 395, 470, 545):
        d.ellipse([(338, y - 10), (358, y + 10)], fill=(74, 52, 36, 255))
        d.ellipse([(410, y - 10), (430, y + 10)], fill=(74, 52, 36, 255))
    # 腰带
    d.rounded_rectangle([(202, 412), (566, 444)], radius=8, fill=dark, outline=line, width=3)
    d.rounded_rectangle([(356, 408), (412, 448)], radius=6, fill=(84, 60, 42, 255))
    return _shade_layer(img)


def _draw_jeans() -> Image.Image:
    img = Image.new("RGBA", (768, 768), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    base = (86, 118, 158, 255)
    wash = (112, 144, 184, 255)
    line = (58, 82, 115, 255)
    # 裤腰与双腿
    d.polygon(
        [
            (238, 115),
            (530, 115),
            (565, 665),
            (422, 665),
            (384, 330),
            (346, 665),
            (203, 665),
        ],
        fill=base,
        outline=line,
    )
    # 复古水洗高光
    d.ellipse([(250, 260), (336, 480)], fill=wash)
    d.ellipse([(432, 260), (518, 480)], fill=wash)
    # 腰头与纽扣
    d.rectangle([(238, 115), (530, 162)], fill=(72, 102, 140, 255), outline=line, width=4)
    d.ellipse([(374, 128), (396, 150)], fill=(198, 162, 92, 255))
    # 门襟与口袋缝线
    d.line([(384, 162), (384, 280)], fill=line, width=4)
    d.arc([(238, 160), (332, 250)], start=0, end=120, fill=(214, 178, 112, 255), width=4)
    d.arc([(436, 160), (530, 250)], start=60, end=180, fill=(214, 178, 112, 255), width=4)
    return _shade_layer(img)


def _draw_cardigan() -> Image.Image:
    img = Image.new("RGBA", (768, 768), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    base = (52, 56, 64, 255)
    rib = (38, 42, 48, 255)
    line = (26, 28, 34, 255)
    # 袖子
    d.polygon([(220, 180), (102, 505), (176, 528), (262, 300)], fill=base, outline=line)
    d.polygon([(548, 180), (666, 505), (592, 528), (506, 300)], fill=base, outline=line)
    # 针织主体
    d.rounded_rectangle([(214, 168), (554, 622)], radius=28, fill=base, outline=line, width=4)
    # V 领挖空效果
    d.polygon([(315, 168), (453, 168), (384, 330)], fill=(0, 0, 0, 0))
    # 针织竖纹质感
    for x in range(236, 540, 20):
        d.line([(x, 190), (x, 600)], fill=(66, 70, 80, 180), width=3)
    d.line([(384, 325), (384, 622)], fill=rib, width=10)
    for y in (360, 428, 496, 564):
        d.ellipse([(374, y - 9), (394, y + 9)], fill=(210, 198, 175, 255))
    # 两侧口袋
    d.rounded_rectangle([(245, 455), (340, 555)], radius=12, fill=rib, outline=line, width=3)
    d.rounded_rectangle([(428, 455), (523, 555)], radius=12, fill=rib, outline=line, width=3)
    return _shade_layer(img)


def _draw_sneakers() -> Image.Image:
    img = Image.new("RGBA", (768, 768), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    white = (248, 248, 246, 255)
    sole = (232, 228, 218, 255)
    accent = (74, 108, 148, 255)
    line = (182, 184, 188, 255)
    # 后鞋（稍微偏上）
    d.rounded_rectangle([(125, 250), (475, 415)], radius=55, fill=(236, 236, 234, 255), outline=line, width=4)
    d.rounded_rectangle([(120, 372), (482, 426)], radius=20, fill=sole, outline=line, width=3)
    # 主鞋
    d.polygon([(235, 360), (355, 340), (490, 440), (630, 465), (638, 535), (218, 535)], fill=white, outline=line)
    d.rounded_rectangle([(212, 515), (645, 578)], radius=24, fill=sole, outline=line, width=4)
    # 尾标和侧面撞色条
    d.polygon([(225, 370), (275, 362), (288, 435), (235, 445)], fill=accent)
    d.polygon([(345, 465), (495, 450), (475, 488), (332, 495)], fill=accent)
    # 鞋带
    for i in range(4):
        x = 370 + i * 28
        y = 375 + i * 16
        d.line([(x, y), (x + 32, y + 18)], fill=(195, 198, 205, 255), width=7)
    return _shade_layer(img)


def _draw_tote_bag() -> Image.Image:
    img = Image.new("RGBA", (768, 768), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    leather = (158, 96, 56, 255)
    dark = (122, 70, 38, 255)
    gold = (224, 192, 118, 255)
    # 双提手
    d.arc([(275, 115), (493, 355)], start=180, end=360, fill=dark, width=22)
    # 包身梯形
    d.polygon([(178, 278), (590, 278), (548, 636), (220, 636)], fill=leather, outline=dark)
    # 车线与金属扣
    d.line([(205, 310), (563, 310)], fill=(196, 134, 92, 255), width=4)
    d.rounded_rectangle([(350, 340), (418, 386)], radius=10, fill=gold, outline=dark, width=3)
    d.rounded_rectangle([(245, 595), (523, 636)], radius=8, fill=dark)
    return _shade_layer(img)


DEMO_ITEMS = [
    ("极简重磅连帽卫衣", "top", "秋", "象牙白", "#F2EFE9", "COS", "百搭,宽松,纯棉", _draw_hoodie),
    ("法式双排扣长风衣", "outer", "春秋", "卡其棕", "#C2A27A", "Massimo Dutti", "通勤,防风,气质", _draw_trench_coat),
    ("复古水洗直筒牛仔裤", "bottom", "四季", "牛仔蓝", "#56769E", "Levi's", "显瘦,复古,日常", _draw_jeans),
    ("炭黑羊毛针织开衫", "outer", "秋冬", "炭黑", "#343840", "UNIQLO", "温柔,叠穿,保暖", _draw_cardigan),
    ("极简蓝尾德训小白鞋", "shoes", "四季", "纯白", "#F8F8F6", "Adidas", "舒适,百搭,出街", _draw_sneakers),
    ("焦糖牛皮通勤托特包", "bag", "四季", "焦糖棕", "#9E6038", "Songmont", "大容量,通勤,质感", _draw_tote_bag),
]


def seed_demo_data_if_empty() -> None:
    with db_session() as conn:
        count = conn.execute("SELECT COUNT(*) FROM garments").fetchone()[0]
        if count > 0:
            return

        ids = []
        for idx, (name, category, season, color_name, color_hex, brand, tags, draw_fn) in enumerate(DEMO_ITEMS, start=1):
            slug = f"demo_{idx}_{category}"
            orig_path = ORIGINAL_DIR / f"{slug}.png"
            cutout_path = CUTOUT_DIR / f"{slug}.png"
            model_path = MODEL_DIR / f"{slug}.glb"

            img = draw_fn()
            img.save(str(orig_path), format="PNG")
            img.save(str(cutout_path), format="PNG")
            mesh_info = generate_local_sculpted_glb(cutout_path, model_path, grid_res=84, category=category)

            cur = conn.execute(
                """
                INSERT INTO garments (
                    name, category, season, color_name, color_hex, brand, tags, notes,
                    original_url, cutout_url, model_3d_url, model_3d_engine, model_3d_status,
                    model_3d_progress, model_3d_meta_json, wear_count, is_favorite
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    name,
                    category,
                    season if season in ("春", "夏", "秋", "冬", "四季") else "秋",
                    color_name,
                    color_hex,
                    brand,
                    tags,
                    "系统内置示范单品，已完成 3D 模特标准归一化",
                    f"/uploads/original/{slug}.png",
                    f"/uploads/cutout/{slug}.png",
                    f"/uploads/models/{slug}.glb",
                    mesh_info["engine"],
                    "ready",
                    100,
                    json.dumps(mesh_info, ensure_ascii=False),
                    idx % 4 + 1,
                    1 if idx <= 3 else 0,
                ),
            )
            ids.append(cur.lastrowid)

        # 创建两套预设穿搭方案
        outfit1_items = [
            {"garment_id": ids[0], "x": 38, "y": 28, "scale": 1.0, "rotation": -3, "z_index": 2},
            {"garment_id": ids[1], "x": 66, "y": 32, "scale": 1.08, "rotation": 4, "z_index": 3},
            {"garment_id": ids[2], "x": 45, "y": 66, "scale": 1.05, "rotation": -1, "z_index": 1},
            {"garment_id": ids[4], "x": 72, "y": 80, "scale": 0.78, "rotation": 6, "z_index": 4},
            {"garment_id": ids[5], "x": 22, "y": 54, "scale": 0.75, "rotation": -5, "z_index": 5},
        ]
        outfit2_items = [
            {"garment_id": ids[0], "x": 42, "y": 27, "scale": 0.96, "rotation": 0, "z_index": 2},
            {"garment_id": ids[3], "x": 67, "y": 32, "scale": 1.0, "rotation": 5, "z_index": 3},
            {"garment_id": ids[2], "x": 48, "y": 65, "scale": 1.04, "rotation": 0, "z_index": 1},
            {"garment_id": ids[4], "x": 68, "y": 82, "scale": 0.8, "rotation": -4, "z_index": 4},
        ]

        c1 = conn.execute(
            """
            INSERT INTO outfits (name, occasion, season, bg_style, items_json, notes, wear_count)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "秋日松弛风衣通勤",
                "日常通勤",
                "秋",
                "studio-warm",
                json.dumps(outfit1_items, ensure_ascii=False),
                "卫衣叠穿长风衣 + 复古牛仔，早晚温差刚刚好",
                3,
            ),
        )
        conn.execute(
            """
            INSERT INTO outfits (name, occasion, season, bg_style, items_json, notes, wear_count)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "周末咖啡馆黑白简约",
                "休闲出街",
                "四季",
                "studio-cool",
                json.dumps(outfit2_items, ensure_ascii=False),
                "炭黑开衫配纯白内搭，舒服又显质感",
                2,
            ),
        )

        # 写入今天的示范穿衣日历记录
        today = date.today().isoformat()
        conn.execute(
            """
            INSERT OR IGNORE INTO wear_logs (wear_date, outfit_id, mood, weather, note)
            VALUES (?, ?, ?, ?, ?)
            """,
            (today, c1.lastrowid, "松弛感拉满", "多云 20°C", "试穿风衣叠穿，同事都说好看"),
        )
