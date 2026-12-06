#!/usr/bin/env python3
"""海報合成 LAYOUT-01 — Food Poster Studio 參考實作。

讀取 works.json 中某件作品的紀錄，將「轉正後的風格化圖片」與「已確認的文案」排版成
1200 x 1800 PNG。所有中文字一律在這裡以 Noto CJK TC 字型獨立繪製，
圖片本身不得含任何文字。

用法：
  python tools/compose_poster.py --work P0001 [--works works.json] [--update-works]

works.json 需要的欄位（缺少任何一項即停止，不猜測）：
  food_name, source_number, copy_file, styled_image, poster_file,
  straighten.circle_center_styled / circle_diameter_styled   (圓形餐具)
  straighten.content_center_styled                           (分格餐盤)
  layout.window_shape = "circle" | "rounded", layout.accent = "#RRGGBB"

版面（皆為像素，畫布 1200x1800）：
  外框 → 光環 → 點狀環 → 照片視窗 → 名牌色帶(餐點名稱) → 副標 → 分隔線 → 短文 → 頁尾
  編號章位於左上。裝飾元素不得壓到照片視窗（名牌色帶只能蓋住視窗底緣）。

退出碼：QA 全部通過 → 0；有任何失敗 → 2（仍會輸出 PNG 供檢視，但不得標記 poster_ready）。
"""
import argparse
import json
import math
import re
import sys
from pathlib import Path

import cv2
import numpy as np
from fontTools.ttLib import TTCollection
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1200, 1800
SS = 2  # 超取樣倍率，最後縮回 W x H 以取得平滑邊緣
FONT_DIR = Path("/usr/share/fonts/opentype/noto")
TC_INDEX = 3  # 各 Noto CJK .ttc 內的「TC」字面索引
FONTS = {
    "title": FONT_DIR / "NotoSerifCJK-Black.ttc",
    "subtitle": FONT_DIR / "NotoSerifCJK-SemiBold.ttc",
    "body": FONT_DIR / "NotoSansCJK-Regular.ttc",
    "seal": FONT_DIR / "NotoSerifCJK-Bold.ttc",
}

PAPER = (244, 230, 198)
INK = (38, 34, 28)
SEAL_RED = (176, 64, 45)
CREAM_TEXT = (253, 246, 226)

NO_START = set("，。、；：！？）」』》〉．,.;:!?)]}")
NO_END = set("（「『《〈([{")

WINDOW_CIRCLE_D = 940
WINDOW_RECT = (780, 960)  # 分格餐盤視窗 (w, h)
WINDOW_CENTER_Y = 600
RIBBON_OVERLAP = 26  # 名牌色帶蓋住視窗底緣的像素


# ───────────────────────── helpers ─────────────────────────
def hex_to_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def lum(c):
    def ch(v):
        v /= 255.0
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = c
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def contrast(a, b):
    la, lb = lum(a), lum(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def mix(c1, c2, t):
    return tuple(int(round(c1[i] * (1 - t) + c2[i] * t)) for i in range(3))


def font(kind, size):
    return ImageFont.truetype(str(FONTS[kind]), int(size * SS), index=TC_INDEX)


def cmap_for(kind):
    return TTCollection(str(FONTS[kind])).fonts[TC_INDEX].getBestCmap()


def parse_copy(path):
    text = Path(path).read_text(encoding="utf-8")
    status = re.search(r"^- 狀態：(.+)$", text, re.M)

    def section(name):
        m = re.search(rf"^## {name}\s*\n(.*?)(?=^## |\Z)", text, re.M | re.S)
        return m.group(1).strip() if m else ""

    return {
        "status": status.group(1).strip() if status else "",
        "title": section("主標題"),
        "subtitle": section("副標題"),
        "body": section("海報短文"),
    }


def text_w(f, s, tracking=0):
    return sum(f.getlength(c) for c in s) + tracking * SS * max(len(s) - 1, 0)


def draw_text_tracked(d, xy, s, f, fill, tracking=0, anchor="ls"):
    """逐字繪製以支援字距。xy 為基線左端 (SS 座標)；回傳 (x0, x1)。"""
    x, y = xy
    x0 = x
    for c in s:
        d.text((x, y), c, font=f, fill=fill, anchor=anchor)
        x += f.getlength(c) + tracking * SS
    return x0, x - tracking * SS


def wrap_cjk(s, f, max_w):
    lines, cur = [], ""
    for c in s:
        if c == "\n":
            lines.append(cur)
            cur = ""
            continue
        if text_w(f, cur + c) <= max_w or not cur:
            cur += c
            continue
        if c in NO_START:  # 標點不可行首：掛在行尾
            cur += c
            lines.append(cur)
            cur = ""
        elif cur[-1] in NO_END:  # 開括號不可行尾：帶到下一行
            lines.append(cur[:-1])
            cur = cur[-1] + c
        else:
            lines.append(cur)
            cur = c
    if cur:
        lines.append(cur)
    return lines


def wrap_by_clause(s, f, max_w):
    """以子句（，。、；！？ 結尾）為單位貪婪換行，避免在詞中間斷行。
    單一子句本身就超過寬度時，才退回逐字換行。"""
    clauses = [c for c in re.findall(r"[^，。、；！？]+[，。、；！？]?|[，。、；！？]", s.replace("\n", "")) if c]
    lines, cur = [], ""
    for c in clauses:
        if text_w(f, cur + c) <= max_w:
            cur += c
            continue
        if cur:
            lines.append(cur)
            cur = ""
        if text_w(f, c) <= max_w:
            cur = c
        else:  # 單一子句過長：逐字換行，最後一段留在 cur
            parts = wrap_cjk(c, f, max_w)
            lines.extend(parts[:-1])
            cur = parts[-1]
    if cur:
        lines.append(cur)
    return lines


def rounded_rect_points(x0, y0, x1, y1, r, spacing):
    """沿圓角矩形周長等距取點（SS 座標）。"""
    segs = []
    segs.append(("line", (x0 + r, y0), (x1 - r, y0)))
    segs.append(("arc", (x1 - r, y0 + r), -90, 0))
    segs.append(("line", (x1, y0 + r), (x1, y1 - r)))
    segs.append(("arc", (x1 - r, y1 - r), 0, 90))
    segs.append(("line", (x1 - r, y1), (x0 + r, y1)))
    segs.append(("arc", (x0 + r, y1 - r), 90, 180))
    segs.append(("line", (x0, y1 - r), (x0, y0 + r)))
    segs.append(("arc", (x0 + r, y0 + r), 180, 270))
    pts = []
    for s in segs:
        if s[0] == "line":
            (ax, ay), (bx, by) = s[1], s[2]
            n = max(int(math.hypot(bx - ax, by - ay) / spacing), 1)
            pts += [(ax + (bx - ax) * i / n, ay + (by - ay) * i / n) for i in range(n)]
        else:
            (cx, cy), a0, a1 = s[1], s[2], s[3]
            n = max(int(math.radians(a1 - a0) * r / spacing), 1)
            pts += [(cx + r * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
                     cy + r * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n)]
    return pts


def circle_points(cx, cy, r, spacing):
    n = int(2 * math.pi * r / spacing)
    return [(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n)) for i in range(n)]


def make_paper(seed):
    rng = np.random.default_rng(seed)
    base = np.ones((H * SS, W * SS, 3), np.float32) * np.array(PAPER, np.float32)
    # 低頻紙漿雲紋
    low = rng.normal(0, 1, (18, 12)).astype(np.float32)
    low = cv2.resize(low, (W * SS, H * SS), interpolation=cv2.INTER_CUBIC)
    base += low[..., None] * np.array([3.2, 3.2, 3.6], np.float32)
    # 暈角
    yy, xx = np.mgrid[0:H * SS, 0:W * SS].astype(np.float32)
    d = np.sqrt(((xx - W * SS / 2) / (W * SS / 2)) ** 2 + ((yy - H * SS / 2) / (H * SS / 2)) ** 2)
    base *= (1 - 0.055 * np.clip(d - 0.55, 0, 1) ** 1.4)[..., None]
    # 細顆粒
    grain = cv2.GaussianBlur(rng.normal(0, 1, (H * SS, W * SS)).astype(np.float32), (0, 0), 0.7)
    base += grain[..., None] * 3.0
    return Image.fromarray(np.clip(base, 0, 255).astype(np.uint8)).convert("RGBA")


def largest_rect_in_alpha(alpha, center, aspect):
    """以 center 為中心、寬高比 aspect (w/h) 的最大矩形，且完全落在不透明區 (alpha>=250)。"""
    ok = (alpha >= 250).astype(np.uint8)
    integ = cv2.integral(ok)
    h, w = ok.shape
    cx, cy = center

    def inside(rw):
        rh = rw / aspect
        x0, x1 = int(round(cx - rw / 2)), int(round(cx + rw / 2))
        y0, y1 = int(round(cy - rh / 2)), int(round(cy + rh / 2))
        if x0 < 0 or y0 < 0 or x1 > w or y1 > h:
            return False
        s = integ[y1, x1] - integ[y0, x1] - integ[y1, x0] + integ[y0, x0]
        return s == (x1 - x0) * (y1 - y0)

    lo, hi = 50.0, float(w)
    for _ in range(30):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if inside(mid) else (lo, mid)
    return lo, lo / aspect


# ───────────────────────── main ─────────────────────────
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--work", required=True, help="作品 ID，例如 P0001")
    ap.add_argument("--works", default="works.json")
    ap.add_argument("--update-works", action="store_true", help="把 QA 結果寫回 works.json 的 poster_qa")
    args = ap.parse_args()

    root = Path(args.works).resolve().parent
    data = json.loads(Path(args.works).read_text(encoding="utf-8"))
    work = next((w for w in data["works"] if w["id"] == args.work), None)
    if not work:
        sys.exit(f"works.json 找不到 {args.work}")
    for key in ("food_name", "source_number", "copy_file", "styled_image", "poster_file", "layout"):
        if not work.get(key):
            sys.exit(f"{args.work} 缺少欄位 {key}，停止（不猜測）")

    layout = work["layout"]
    shape, accent = layout["window_shape"], hex_to_rgb(layout["accent"])
    copy = parse_copy(root / work["copy_file"])
    qa = {"work": args.work, "checks": {}, "failures": []}

    def check(name, ok, detail=None):
        qa["checks"][name] = {"pass": bool(ok), **({"detail": detail} if detail is not None else {})}
        if not ok:
            qa["failures"].append(name)

    check("copy_confirmed", copy["status"] == "已確認", copy["status"])
    check("title_equals_food_name", copy["title"] == work["food_name"], [copy["title"], work["food_name"]])
    check("copy_sections_nonempty", all(copy[k] for k in ("title", "subtitle", "body")))

    # ── 風格化圖片與視窗 ──
    styled = Image.open(root / work["styled_image"]).convert("RGBA")
    alpha = np.array(styled)[:, :, 3]
    st = work.get("straighten", {})
    if shape == "circle":
        ccx, ccy = st["circle_center_styled"]
        bowl_r = st["circle_diameter_styled"] / 2
        dist = cv2.distanceTransform((alpha >= 250).astype(np.uint8), cv2.DIST_L2, 5)
        safe_r = float(dist[int(round(ccy)), int(round(ccx))]) - 3
        win_r = min(bowl_r * 0.995, safe_r)
        crop = styled.crop((int(round(ccx - win_r)), int(round(ccy - win_r)),
                            int(round(ccx + win_r)), int(round(ccy + win_r))))
        win_w = win_h = WINDOW_CIRCLE_D
        qa["window_source"] = {"shape": "circle", "radius_px": round(win_r, 1), "bowl_radius_px": round(bowl_r, 1),
                               "bowl_coverage": round(win_r / bowl_r, 3)}
    else:
        asp = WINDOW_RECT[0] / WINDOW_RECT[1]
        rw, rh = largest_rect_in_alpha(alpha, st["content_center_styled"], asp)
        rw, rh = rw - 4, rh - 4 / asp
        ccx, ccy = st["content_center_styled"]
        crop = styled.crop((int(round(ccx - rw / 2)), int(round(ccy - rh / 2)),
                            int(round(ccx + rw / 2)), int(round(ccy + rh / 2))))
        win_w, win_h = WINDOW_RECT
        qa["window_source"] = {"shape": "rounded", "size_px": [round(rw), round(rh)]}
    crop_alpha = np.array(crop)[:, :, 3]
    if shape == "circle":  # 只檢查圓內；方形裁切框的四個角本來就在視窗外
        ch, cw = crop_alpha.shape
        yy0, xx0 = np.mgrid[0:ch, 0:cw]
        inside_circle = (xx0 - (cw - 1) / 2) ** 2 + (yy0 - (ch - 1) / 2) ** 2 <= (min(cw, ch) / 2 - 1) ** 2
        alpha_in_window = crop_alpha[inside_circle]
    else:
        alpha_in_window = crop_alpha
    check("window_inside_opaque_photo", bool((alpha_in_window >= 250).all()),
          f"min alpha inside window = {int(alpha_in_window.min())}")
    upscale = win_w / crop.size[0]
    qa["window_source"]["scale_to_poster"] = round(upscale, 3)
    check("window_upscale_le_1.25", upscale <= 1.25, round(upscale, 3))

    # ── 畫布 ──
    img = make_paper(seed=work["source_number"])
    cx = W * SS // 2
    wcy = WINDOW_CENTER_Y * SS
    wx0, wx1 = cx - win_w * SS // 2, cx + win_w * SS // 2
    wy0, wy1 = wcy - win_h * SS // 2, wcy + win_h * SS // 2
    rad = int(win_w * SS / 2) if shape == "circle" else 64 * SS

    deco = Image.new("L", img.size, 0)  # 裝飾圖層遮罩（用來驗證沒壓到視窗）
    dd = ImageDraw.Draw(deco)

    # 光環 (halo)
    halo = Image.new("RGBA", img.size, (0, 0, 0, 0))
    hd = ImageDraw.Draw(halo)
    pad = 38 * SS
    if shape == "circle":
        hd.ellipse((wx0 - pad, wy0 - pad, wx1 + pad, wy1 + pad), fill=accent + (30,))
    else:
        hd.rounded_rectangle((wx0 - pad, wy0 - pad, wx1 + pad, wy1 + pad), rad + pad, fill=accent + (30,))
    img.alpha_composite(halo)

    # 點狀環
    ring_off = 62 * SS
    if shape == "circle":
        pts = circle_points(cx, wcy, win_w * SS / 2 + ring_off, 24 * SS)
    else:
        pts = rounded_rect_points(wx0 - ring_off, wy0 - ring_off, wx1 + ring_off, wy1 + ring_off, rad + ring_off, 24 * SS)
    dots = Image.new("RGBA", img.size, (0, 0, 0, 0))
    dtd = ImageDraw.Draw(dots)
    for (px, py) in pts:
        dtd.ellipse((px - 3.4 * SS, py - 3.4 * SS, px + 3.4 * SS, py + 3.4 * SS), fill=accent + (150,))
        dd.ellipse((px - 3.4 * SS, py - 3.4 * SS, px + 3.4 * SS, py + 3.4 * SS), fill=255)
    img.alpha_composite(dots)

    # 視窗陰影
    shadow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    off = 16 * SS
    if shape == "circle":
        sd.ellipse((wx0, wy0 + off, wx1, wy1 + off), fill=(40, 28, 10, 95))
    else:
        sd.rounded_rectangle((wx0, wy0 + off, wx1, wy1 + off), rad, fill=(40, 28, 10, 95))
    img.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(20 * SS)))

    # 視窗外框（奶油色 + 品牌色細線）
    ring = Image.new("RGBA", img.size, (0, 0, 0, 0))
    rd = ImageDraw.Draw(ring)
    b1, b2 = 14 * SS, 17 * SS
    if shape == "circle":
        rd.ellipse((wx0 - b1, wy0 - b1, wx1 + b1, wy1 + b1), fill=(251, 243, 220, 255))
        rd.ellipse((wx0 - b2, wy0 - b2, wx1 + b2, wy1 + b2), outline=accent + (255,), width=3 * SS)
    else:
        rd.rounded_rectangle((wx0 - b1, wy0 - b1, wx1 + b1, wy1 + b1), rad + b1, fill=(251, 243, 220, 255))
        rd.rounded_rectangle((wx0 - b2, wy0 - b2, wx1 + b2, wy1 + b2), rad + b2, outline=accent + (255,), width=3 * SS)
    img.alpha_composite(ring)

    # 照片（圓形／圓角遮罩）
    photo = crop.resize((win_w * SS, win_h * SS), Image.LANCZOS).convert("RGBA")
    mask = Image.new("L", photo.size, 0)
    md = ImageDraw.Draw(mask)
    if shape == "circle":
        md.ellipse((0, 0, photo.size[0] - 1, photo.size[1] - 1), fill=255)
    else:
        md.rounded_rectangle((0, 0, photo.size[0] - 1, photo.size[1] - 1), rad, fill=255)
    photo.putalpha(mask)
    img.alpha_composite(photo, (wx0, wy0))
    window_mask = Image.new("L", img.size, 0)
    window_mask.paste(mask, (wx0, wy0))

    # 外框 + 角飾
    d = ImageDraw.Draw(img)
    o1, o2 = 30 * SS, 47 * SS
    d.rectangle((o1, o1, W * SS - o1, H * SS - o1), outline=accent + (255,), width=4 * SS)
    d.rectangle((o2, o2, W * SS - o2, H * SS - o2), outline=accent + (200,), width=2 * SS)
    for (qx, qy, a0) in ((o2, o2, 0), (W * SS - o2, o2, 90), (W * SS - o2, H * SS - o2, 180), (o2, H * SS - o2, 270)):
        for r in (20, 32, 44):
            bb = (qx - r * SS, qy - r * SS, qx + r * SS, qy + r * SS)
            d.arc(bb, a0, a0 + 90, fill=accent + (230,), width=2 * SS)
            dd.arc(bb, a0, a0 + 90, fill=255, width=2 * SS)
        d.ellipse((qx - 5 * SS, qy - 5 * SS, qx + 5 * SS, qy + 5 * SS), fill=accent + (255,))
    dd.rectangle((o1, o1, W * SS - o1, H * SS - o1), outline=255, width=4 * SS)
    dd.rectangle((o2, o2, W * SS - o2, H * SS - o2), outline=255, width=2 * SS)

    # 編號章（左上）
    seal_size = 84 * SS
    sx, sy = 108 * SS, 112 * SS
    seal = Image.new("RGBA", (seal_size * 2, seal_size * 2), (0, 0, 0, 0))
    sdr = ImageDraw.Draw(seal)
    s0 = seal_size // 2
    sdr.rounded_rectangle((s0, s0, s0 + seal_size, s0 + seal_size), 10 * SS, fill=SEAL_RED + (245,))
    sdr.rounded_rectangle((s0 + 6 * SS, s0 + 6 * SS, s0 + seal_size - 6 * SS, s0 + seal_size - 6 * SS), 6 * SS,
                          outline=CREAM_TEXT + (210,), width=2 * SS)
    f_no, f_num = font("body", 17), font("seal", 40)
    sdr.text((s0 + seal_size / 2, s0 + 27 * SS), "NO.", font=f_no, fill=CREAM_TEXT + (255,), anchor="mm")
    sdr.text((s0 + seal_size / 2, s0 + 58 * SS), f"{int(work['source_number']):02d}", font=f_num,
             fill=CREAM_TEXT + (255,), anchor="mm")
    seal = seal.rotate(6, resample=Image.BICUBIC)
    img.alpha_composite(seal, (sx - seal.size[0] // 2, sy - seal.size[1] // 2))
    dd.rectangle((sx - seal_size // 2 - 8 * SS, sy - seal_size // 2 - 8 * SS,
                  sx + seal_size // 2 + 8 * SS, sy + seal_size // 2 + 8 * SS), fill=255)

    # ── 名牌色帶（餐點名稱） ──
    d = ImageDraw.Draw(img)
    title = copy["title"]
    tsize, tracking = 128, 10
    ft = font("title", tsize)
    while text_w(ft, title, tracking) > 700 * SS and tsize > 84:
        tsize -= 4
        ft = font("title", tsize)
    tw = text_w(ft, title, tracking)
    band_h = 176 * SS
    band_w = int(max(tw + 150 * SS, 560 * SS))
    by0 = wy1 - RIBBON_OVERLAP * SS
    bx0, bx1 = cx - band_w // 2, cx + band_w // 2
    dark = mix(accent, (0, 0, 0), 0.32)
    tail = 74 * SS
    for sgn in (-1, 1):  # 兩端燕尾（在主色帶後方、略低）
        ex = bx0 if sgn < 0 else bx1
        px = [(ex + sgn * 22 * SS, by0 + 22 * SS), (ex + sgn * tail, by0 + 22 * SS),
              (ex + sgn * (tail - 26 * SS), by0 + band_h // 2 + 22 * SS),
              (ex + sgn * tail, by0 + band_h + 22 * SS), (ex + sgn * 22 * SS, by0 + band_h + 22 * SS)]
        d.polygon(px, fill=dark + (255,))
        dd.polygon(px, fill=255)
    sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rectangle((bx0, by0 + 10 * SS, bx1, by0 + band_h + 10 * SS), fill=(30, 20, 8, 90))
    img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(9 * SS)))
    d = ImageDraw.Draw(img)
    d.rectangle((bx0, by0, bx1, by0 + band_h), fill=accent + (255,))
    inset = 11 * SS
    for x in range(bx0 + inset, bx1 - inset, 14 * SS):  # 縫線虛線
        d.line((x, by0 + inset, x + 8 * SS, by0 + inset), fill=CREAM_TEXT + (110,), width=2 * SS)
        d.line((x, by0 + band_h - inset, x + 8 * SS, by0 + band_h - inset), fill=CREAM_TEXT + (110,), width=2 * SS)
    ribbon_mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(ribbon_mask).rectangle((bx0, by0, bx1, by0 + band_h), fill=255)
    tx0 = cx - tw / 2
    base_y = by0 + band_h / 2 + tsize * SS * 0.36
    t_x0, t_x1 = draw_text_tracked(d, (tx0, base_y), title, ft, CREAM_TEXT + (255,), tracking)
    title_bbox = d.textbbox((tx0, base_y), title[0], font=ft, anchor="ls")
    ribbon_bottom = by0 + band_h

    # ── 副標 ──
    sub = copy["subtitle"]
    fs = font("subtitle", 52)
    sub_tracking = 6
    sw = text_w(fs, sub, sub_tracking)
    sy_base = ribbon_bottom + 112 * SS
    s_x0, s_x1 = draw_text_tracked(d, (cx - sw / 2, sy_base), sub, fs, accent + (255,), sub_tracking)
    for sgn, ex in ((-1, s_x0 - 34 * SS), (1, s_x1 + 34 * SS)):  # 兩側菱形
        yy = sy_base - 19 * SS
        d.polygon([(ex, yy - 9 * SS), (ex + 9 * SS, yy), (ex, yy + 9 * SS), (ex - 9 * SS, yy)], fill=accent + (255,))
        d.line((ex + sgn * 20 * SS, yy, ex + sgn * 90 * SS, yy), fill=accent + (160,), width=2 * SS)

    # ── 分隔線 ──
    dy = sy_base + 54 * SS
    d.line((cx - 150 * SS, dy, cx - 16 * SS, dy), fill=accent + (130,), width=2 * SS)
    d.line((cx + 16 * SS, dy, cx + 150 * SS, dy), fill=accent + (130,), width=2 * SS)
    d.polygon([(cx, dy - 7 * SS), (cx + 7 * SS, dy), (cx, dy + 7 * SS), (cx - 7 * SS, dy)], fill=accent + (255,))

    # ── 短文 ──
    fb = font("body", 33)
    lines = wrap_by_clause(copy["body"], fb, 940 * SS)
    lh = 63 * SS
    fy = H * SS - 94 * SS  # 頁尾裝飾的 y
    block_h = (len(lines) - 1) * lh + 40 * SS
    avail_top, avail_bot = dy + 36 * SS, fy - 40 * SS
    by_text = avail_top + max(0, (avail_bot - avail_top - block_h) / 2)  # 在分隔線與頁尾間垂直置中
    body_ink = mix(INK, PAPER, 0.12)
    body_boxes = []
    for i, ln in enumerate(lines):
        w_ln = text_w(fb, ln)
        d.text((cx - w_ln / 2, by_text + i * lh + 30 * SS), ln, font=fb, fill=body_ink + (255,), anchor="ls")
        body_boxes.append((cx - w_ln / 2, by_text + i * lh, cx + w_ln / 2, by_text + i * lh + 40 * SS))
    body_bottom = by_text + (len(lines) - 1) * lh + 40 * SS

    # ── 頁尾裝飾 ──
    for k in (-1, 0, 1):
        r = (7 if k == 0 else 4.5) * SS
        d.polygon([(cx + k * 34 * SS, fy - r), (cx + k * 34 * SS + r, fy), (cx + k * 34 * SS, fy + r),
                   (cx + k * 34 * SS - r, fy)], fill=accent + (255 if k == 0 else 170,))

    # ── 輸出 ──
    out = img.resize((W, H), Image.LANCZOS).convert("RGB")
    out_path = root / work["poster_file"]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out.save(out_path, format="PNG", optimize=True)

    # ── QA ──
    sc = lambda v: v / SS
    safe = (o2 + 12 * SS, o2 + 12 * SS, W * SS - o2 - 12 * SS, H * SS - o2 - 12 * SS)
    boxes = {"title": (t_x0, base_y - tsize * SS * 0.9, t_x1, base_y + tsize * SS * 0.12),
             "subtitle": (s_x0, sy_base - 52 * SS, s_x1, sy_base + 10 * SS)}
    for i, b in enumerate(body_boxes):
        boxes[f"body_line_{i + 1}"] = b
    out_of_safe = [k for k, b in boxes.items() if b[0] < safe[0] or b[2] > safe[2] or b[1] < safe[1] or b[3] > safe[3]]
    check("text_inside_safe_area", not out_of_safe, out_of_safe or "all inside inner frame")
    check("canvas_size_1200x1800", out.size == (W, H), out.size)
    check("png_signature", out_path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n")

    needed = {"title": (title, "title"), "subtitle": (sub, "subtitle"), "body": (copy["body"], "body"),
              "seal": ("NO.0123456789", "seal")}
    missing = {}
    for name, (s, kind) in needed.items():
        cm = cmap_for(kind)
        miss = sorted({c for c in s if c not in "\n " and ord(c) not in cm})
        if miss:
            missing[name] = miss
    check("glyph_coverage_noto_cjk_tc", not missing, missing or "no missing glyphs")
    rendered = {"title": title, "subtitle": sub, "body": "".join(lines)}
    check("rendered_text_equals_copy", rendered["title"] == copy["title"] and rendered["subtitle"] == copy["subtitle"]
          and rendered["body"] == copy["body"].replace("\n", ""),
          {"body_lines": len(lines)})
    bad_breaks = [ln for ln in lines if ln[0] in NO_START or ln[-1] in NO_END]
    check("no_line_starts_with_punct_or_ends_with_open_bracket", not bad_breaks, bad_breaks or lines)
    split_words = [(a[-1], b[0]) for a, b in zip(lines, lines[1:]) if a[-1] not in "，。、；！？"]
    check("body_lines_break_at_punctuation", not split_words, split_words or "all breaks at clause ends")

    check("contrast_title_on_band_ge_7", contrast(CREAM_TEXT, accent) >= 7, round(contrast(CREAM_TEXT, accent), 2))
    check("contrast_subtitle_on_paper_ge_4.5", contrast(accent, PAPER) >= 4.5, round(contrast(accent, PAPER), 2))
    check("contrast_body_on_paper_ge_7", contrast(body_ink, PAPER) >= 7, round(contrast(body_ink, PAPER), 2))

    wm = np.array(window_mask) > 0
    dm = np.array(deco) > 0
    overlap_deco = int((wm & dm).sum())
    rb = np.array(ribbon_mask) > 0
    rib_ratio = float((wm & rb).sum()) / float(wm.sum())
    check("ornaments_do_not_touch_photo", overlap_deco == 0, f"{overlap_deco} px")
    check("ribbon_covers_le_3pct_of_photo", rib_ratio <= 0.03, f"{rib_ratio * 100:.2f}%")
    check("title_font_ge_84px", tsize >= 84, tsize)
    check("title_width_ratio_ge_0.45", (tw / SS) / W >= 0.45, round((tw / SS) / W, 3))
    qa["layout_metrics"] = {"title_px": tsize, "title_width_ratio": round((tw / SS) / W, 3), "body_lines": len(lines),
                            "body_bottom_y": round(sc(body_bottom)), "accent": layout["accent"], "window": shape}
    check("body_clears_footer", sc(body_bottom) < sc(fy) - 30, round(sc(body_bottom)))
    qa["passed"] = not qa["failures"]
    print(json.dumps(qa, ensure_ascii=False, indent=2))

    if args.update_works:
        work["poster_qa"] = {"passed": qa["passed"], "failures": qa["failures"], "metrics": qa["layout_metrics"]}
        Path(args.works).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    sys.exit(0 if qa["passed"] else 2)


if __name__ == "__main__":
    main()
