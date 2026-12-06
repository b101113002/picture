#!/usr/bin/env python3
"""AI Agent 流程模擬器：依 agent.md 第 5 節 Graph（節點 B→P）逐件處理資料庫。

預設 dry-run：只讀取、驗證與呼叫海報合成工具（輸出寫到暫存資料夾），不改動任何檔案。
加 --apply 才會寫回 works.json 與 final_posters/。

用法：
  python tools/run_agent.py                # 模擬，輸出報告到 stdout
  python tools/run_agent.py --report agent_runs/run_YYYYMMDD.md
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
EXTS = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP"}
MAGIC = {"JPEG": b"\xff\xd8\xff", "PNG": b"\x89PNG\r\n\x1a\n", "WEBP": b"RIFF"}


class Log:
    def __init__(self):
        self.lines = []

    def add(self, node, ok, msg):
        mark = "PASS" if ok is True else ("FAIL" if ok is False else "INFO")
        self.lines.append((node, mark, msg))
        print(f"  [{node:<3}] {mark:<4} {msg}")


def parse_name(fname):
    """節點 B/C：第一個底線分隔；只回傳解析結果，不猜測。"""
    stem = Path(fname).stem
    ext = Path(fname).suffix.lower()
    m = re.match(r"^(\d+)_(.+)$", stem)
    if not m or ext not in EXTS:
        return None
    num, name = int(m.group(1)), m.group(2).strip()
    if num < 1 or not name:
        return None
    return {"source_number": num, "food_name": name, "work_id": f"P{num:04d}", "ext": ext}


def parse_copy(path):
    t = Path(path).read_text(encoding="utf-8")
    sec = lambda n: (re.search(rf"^## {n}\s*\n(.*?)(?=^## |\Z)", t, re.M | re.S) or [None, ""])[1].strip()
    st = re.search(r"^- 狀態：(.+)$", t, re.M)
    return {"status": st.group(1).strip() if st else "", "title": sec("主標題"), "sub": sec("副標題"), "body": sec("海報短文")}


def alpha_stats(path):
    im = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if im is None:
        return None
    a = im[:, :, 3] if im.ndim == 3 and im.shape[2] == 4 else np.full(im.shape[:2], 255, np.uint8)
    return im.shape[1], im.shape[0], float((a < 250).mean())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="實際寫回 works.json 與 final_posters/")
    ap.add_argument("--report", help="另存 Markdown 報告")
    args = ap.parse_args()

    works_path = ROOT / "works.json"
    data = json.loads(works_path.read_text(encoding="utf-8"))
    by_id = {w["id"]: w for w in data["works"]}
    tmp = Path(tempfile.mkdtemp(prefix="agent_sim_"))
    summary = []
    seen_numbers = {}

    photos = sorted(p for p in (ROOT / "original_photos").iterdir() if p.is_file() and not p.name.startswith("."))
    print(f"Food Poster Agent 模擬｜{datetime.now():%Y-%m-%d %H:%M}｜模式：{'APPLY' if args.apply else 'DRY-RUN'}")
    print(f"掃描 original_photos/：{len(photos)} 張\n")

    for photo in photos:
        print(f"▶ {photo.name}")
        log = Log()
        info = parse_name(photo.name)
        # B/C 解析與格式檢查
        if not info:
            log.add("C", False, "檔名不符 {編號}_{食物名稱}.{副檔名} → needs_review，停止，不猜測")
            summary.append((photo.name, "needs_review", log))
            continue
        log.add("B", True, f"解析：編號 {info['source_number']}｜名稱「{info['food_name']}」｜ID {info['work_id']}")
        real = next((k for k, v in MAGIC.items() if photo.read_bytes()[:len(v)] == v), None)
        log.add("C", real == EXTS[info["ext"]], f"實際格式 {real}，副檔名 {info['ext']}")
        # D 衝突
        n = info["source_number"]
        if n in seen_numbers:
            log.add("D", False, f"編號 {n} 與 {seen_numbers[n]} 衝突 → 停止匯入")
            summary.append((photo.name, "needs_review", log))
            continue
        seen_numbers[n] = photo.name
        w = by_id.get(info["work_id"])
        if not w:
            log.add("D", False, f"works.json 無 {info['work_id']} → 需建立作品紀錄（本模擬不自動新增）")
            summary.append((photo.name, "needs_review", log))
            continue
        same = w["food_name"] == info["food_name"] and w["source_filename"] == photo.name
        log.add("D", same, "編號無衝突，與既有作品紀錄一致" if same else "編號相同但名稱／檔名不同 → 停止，請使用者確認")
        if not same:
            summary.append((photo.name, "needs_review", log))
            continue
        # F-H 文案
        cp = ROOT / w["copy_file"]
        if not cp.exists():
            log.add("H", False, f"找不到文案 {w['copy_file']}")
            summary.append((photo.name, "needs_review", log))
            continue
        c = parse_copy(cp)
        log.add("G", c["status"] == "已確認" and c["title"] == w["food_name"],
                f"文案狀態「{c['status']}」；主標「{c['title']}」{'＝' if c['title'] == w['food_name'] else '≠'}餐點名稱")
        # H2 轉正
        sp = ROOT / w.get("straightened_photo", "")
        st = alpha_stats(sp) if w.get("straightened_photo") and sp.exists() else None
        if not st:
            log.add("H2", False, "缺少轉正照片 → 應回到轉正節點執行 straighten_photo.py")
            summary.append((photo.name, "needs_review", log))
            continue
        sw = w.get("straighten", {})
        log.add("H2", True, f"轉正照片 {st[0]}×{st[1]}，透明邊角 {st[2]*100:.1f}%；方法 {sw.get('method')}；"
                            f"{'橢圓率 %.3f→圓' % sw['ellipse_ratio_before'] if 'ellipse_ratio_before' in sw else '旋轉 %s° ccw' % sw.get('rotation_ccw_deg')}；"
                            f"食材像素未改動={sw.get('pixel_content_changed') is False}")
        # I/J/K 風格化圖片
        sty = ROOT / w["styled_image"]
        sa = alpha_stats(sty) if sty.exists() else None
        log.add("K", bool(sa) and w.get("style_id", "") != "", f"風格化圖片 {w['styled_image']}"
                + (f"（{sa[0]}×{sa[1]}）" if sa else "（不存在）") + f"｜style_id {w.get('style_id')}")
        if not sa:
            summary.append((photo.name, "needs_review", log))
            continue
        # L/M 海報合成（寫到暫存或正式位置）
        tw = json.loads(json.dumps(data))
        tmp_works = tmp / "works.json"
        for k in ("original_photos", "poster_copy", "styled_images", "straightened_photos"):
            if not (tmp / k).exists():
                (tmp / k).symlink_to(ROOT / k, target_is_directory=True)
        if not args.apply:
            for x in tw["works"]:
                if x["id"] == w["id"]:
                    x["poster_file"] = f"final_posters_sim/{Path(x['poster_file']).name}"
        tmp_works.write_text(json.dumps(tw, ensure_ascii=False), encoding="utf-8")
        target = ROOT / "works.json" if args.apply else tmp_works
        cmd = [sys.executable, str(ROOT / "tools" / "compose_poster.py"), "--work", w["id"], "--works", str(target)]
        if args.apply:
            cmd.append("--update-works")
        r = subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT)
        try:
            qa = json.loads(r.stdout)
        except Exception:
            log.add("L", False, f"合成工具失敗：{r.stderr.strip()[-200:]}")
            summary.append((photo.name, "needs_review", log))
            continue
        out_rel = Path(w["poster_file"]) if args.apply else Path("final_posters_sim") / Path(w["poster_file"]).name
        out_abs = (ROOT if args.apply else tmp) / out_rel
        log.add("L", True, f"合成完成：版面 {w.get('layout_id')}｜主標字級 {qa['layout_metrics']['title_px']}px｜"
                           f"短文 {qa['layout_metrics']['body_lines']} 行｜視窗 {qa['window_source'].get('shape')}")
        log.add("M", out_abs.exists() and out_abs.read_bytes()[:8] == MAGIC["PNG"], f"PNG 輸出 {out_rel}")
        # N 品質檢查
        passed = [k for k, v in qa["checks"].items() if v["pass"]]
        failed = qa["failures"]
        log.add("N", not failed, f"自動 QA {len(passed)}/{len(qa['checks'])} 通過" + (f"；失敗：{failed}" if failed else ""))
        status = "poster_ready_pending_visual" if not failed else "needs_review"
        summary.append((photo.name, status, log))
        print()
    # O/P 索引與頁面
    print("▶ 節點 O/P：works.json 與 index.html 驗收")
    glog = Log()
    try:
        json.loads(works_path.read_text(encoding="utf-8"))
        glog.add("O", True, "works.json 可解析")
    except Exception as e:
        glog.add("O", False, str(e))
    missing = []
    for w in data["works"]:
        for k in ("original_photo", "copy_file", "straightened_photo", "styled_image", "poster_file"):
            if w.get(k) and not (ROOT / w[k]).exists():
                missing.append(f"{w['id']}.{k}")
    glog.add("O", not missing, "所有路徑存在" if not missing else f"缺少：{missing}")
    html = (ROOT / "index.html").read_text(encoding="utf-8")
    uses = [k for k in ("original_photo", "copy_file", "styled_image", "poster_file") if k in html]
    unused = [k for k in ("straightened_photo",) if k not in html]
    glog.add("P", len(uses) == 4, f"index.html 讀取欄位：{uses}")
    glog.add("P", None, f"index.html 尚未顯示：{unused}（見報告建議）" if unused else "index.html 已顯示轉正照片")
    summary.append(("index/works", "checked", glog))

    print("\n══════ 總結 ══════")
    for name, status, _ in summary:
        print(f"  {name:<28} {status}")
    lines = [f"# Agent 模擬報告 {datetime.now():%Y-%m-%d %H:%M}", "", f"模式：{'APPLY' if args.apply else 'DRY-RUN'}", ""]
    for name, status, log in summary:
        lines += [f"## {name} → {status}", ""] + [f"- `{n}` **{m}** {s}" for n, m, s in log.lines] + [""]
    if args.report:
        rp = ROOT / args.report
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text("\n".join(lines), encoding="utf-8")
        print(f"報告已存：{args.report}")
    if not args.apply:
        shutil.rmtree(tmp, ignore_errors=True)
    bad = [s for s in summary if s[1] == "needs_review"]
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
