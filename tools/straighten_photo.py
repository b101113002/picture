#!/usr/bin/env python3
"""照片轉正 (geometric straightening) — Food Poster Studio 參考實作。

只做幾何變換（旋轉／沿橢圓短軸拉伸），不重繪任何像素內容，
因此不會增加、刪除或改變食材。變換後超出原照片範圍的區域以透明 (alpha=0) 輸出，
海報合成階段必須確認「視窗」完全落在不透明區域內。

兩種模式：

  bowl    圓形餐具（碗、圓盤）。給定橢圓 (cv2.fitEllipse 慣例)，
          沿短軸拉伸使餐具外緣變成正圓，消除斜拍造成的壓扁。
          --ellipse CX CY D1 D2 ANGLE
              (CX,CY) 橢圓中心；D1 為沿 ANGLE 方向的軸長（順時針、影像座標）；
              D2 為與其垂直的軸長。

  rotate  分格餐盤等非圓形餐具。以影像中心旋轉，使餐盤長軸垂直。
          --angle DEG   正值＝逆時針旋轉影像內容。

範例：
  python tools/straighten_photo.py original_photos/3_炸雞腿飯.jpg \
      straightened_photos/3_炸雞腿飯_straight_v01.png \
      --mode bowl --ellipse 619.5 817.8 1017.6 1294.7 8.4

  python tools/straighten_photo.py original_photos/2_滷肉飯便當.jpg \
      straightened_photos/2_滷肉飯便當_straight_v01.png --mode rotate --angle 5.5

--scale 可把以「原照片座標」量到的參數套用在不同解析度的風格化圖片上
（例如 864 寬的 styled 圖片相對 1108 寬的原圖，--scale 0.7798）。
結果以 JSON 印在 stdout：轉正後圓心、等效半徑、輸出尺寸，供 works.json 記錄。
"""
import argparse
import json
import math
import sys

import cv2
import numpy as np


def _bowl_matrix(cx, cy, d1, d2, angle_deg):
    """回傳 2x3 仿射矩陣，把橢圓 (d1,d2,angle) 轉成直徑為 max(d1,d2) 的正圓。"""
    target = max(d1, d2)
    s1, s2 = target / d1, target / d2
    phi = math.radians(angle_deg)
    u1 = np.array([math.cos(phi), math.sin(phi)])
    u2 = np.array([-math.sin(phi), math.cos(phi)])
    a = np.eye(2) + (s1 - 1) * np.outer(u1, u1) + (s2 - 1) * np.outer(u2, u2)
    c = np.array([cx, cy], dtype=float)
    b = c - a @ c
    return np.hstack([a, b.reshape(2, 1)]), target


def _rotate_matrix(w, h, angle_deg):
    return cv2.getRotationMatrix2D((w / 2.0, h / 2.0), angle_deg, 1.0)


def _warp_expand(img_bgra, m):
    """套用 2x3 矩陣並擴張畫布，使整張照片都保留。回傳 (輸出圖, 平移後的矩陣)。"""
    h, w = img_bgra.shape[:2]
    corners = np.array([[0, 0, 1], [w, 0, 1], [w, h, 1], [0, h, 1]], dtype=float).T
    moved = m @ corners
    x0, y0 = moved.min(axis=1)
    x1, y1 = moved.max(axis=1)
    shift = np.array([[1, 0, -x0], [0, 1, -y0]], dtype=float)
    m2 = shift @ np.vstack([m, [0, 0, 1]])
    out_w, out_h = int(math.ceil(x1 - x0)), int(math.ceil(y1 - y0))
    out = cv2.warpAffine(
        img_bgra, m2, (out_w, out_h), flags=cv2.INTER_LANCZOS4,
        borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0),
    )
    return out, m2


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input")
    ap.add_argument("output", help="輸出 PNG（含 alpha）")
    ap.add_argument("--mode", choices=["bowl", "rotate"], required=True)
    ap.add_argument("--ellipse", nargs=5, type=float, metavar=("CX", "CY", "D1", "D2", "ANGLE"))
    ap.add_argument("--angle", type=float, default=0.0)
    ap.add_argument("--scale", type=float, default=1.0, help="參數座標 → 本圖座標的縮放比")
    args = ap.parse_args()

    img = cv2.imread(args.input, cv2.IMREAD_UNCHANGED)
    if img is None:
        sys.exit(f"無法讀取：{args.input}")
    if img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGRA)
    elif img.shape[2] == 3:
        img = cv2.cvtColor(img, cv2.COLOR_BGR2BGRA)
    h, w = img.shape[:2]
    s = args.scale

    info = {"mode": args.mode, "input_size": [w, h]}
    if args.mode == "bowl":
        if not args.ellipse:
            sys.exit("--mode bowl 需要 --ellipse")
        cx, cy, d1, d2, ang = args.ellipse
        cx, cy, d1, d2 = cx * s, cy * s, d1 * s, d2 * s
        m, diameter = _bowl_matrix(cx, cy, d1, d2, ang)
        out, m2 = _warp_expand(img, m)
        ncx, ncy = (m2 @ np.array([cx, cy, 1.0]))
        info.update(
            ellipse_ratio_before=round(min(d1, d2) / max(d1, d2), 4),
            circle_center=[round(float(ncx), 1), round(float(ncy), 1)],
            circle_diameter=round(float(diameter), 1),
        )
    else:
        m = _rotate_matrix(w, h, args.angle)
        out, m2 = _warp_expand(img, m)
        ncx, ncy = (m2 @ np.array([w / 2.0, h / 2.0, 1.0]))
        info.update(rotation_ccw_deg=args.angle, content_center=[round(float(ncx), 1), round(float(ncy), 1)])

    info["output_size"] = [out.shape[1], out.shape[0]]
    cv2.imwrite(args.output, out)
    print(json.dumps(info, ensure_ascii=False))


if __name__ == "__main__":
    main()
