# Food Poster Studio

本 repository 管理「照片檔名自動解析 → AI 海報文案 → 照片轉正 → 風格轉換 → 海報合成（餐點名稱＋設計元素）」的完整作品流程。

## 上傳檔案命名

將照片上傳至 `original_photos/`，檔名使用：

```text
{編號}_{食物名稱}.{副檔名}
```

例如：

- `1_銷魂鴨肉飯.jpg`
- `2_滷肉飯便當.jpg`
- `3_炸雞腿飯.png`

AI Agent 會自動擷取編號與食物名稱。編號 1 會對應內部作品 ID `P0001`。使用者不需要再次手動輸入食物名稱。

## AI Agent 工作順序

1. 讀取上傳照片檔名，自動擷取編號及食物名稱。
2. 驗證檔名、圖片格式及作品編號是否重複。
3. 依食物名稱生成海報文案，保存至 `poster_copy/`。
4. 將原始照片轉正（修正歪斜、碗盤壓扁），保存至 `straightened_photos/`。
5. 將原始照片轉換成使用者確認的固定風格（套用同一組轉正參數），保存至 `styled_images/`。
6. 以 `tools/compose_poster.py` 將風格化圖片、**餐點名稱**、確認文案與設計元素合成海報，輸出 PNG 至 `final_posters/`。

固定視覺風格目前尚待使用者確認；在確認前不得假裝已完成正式風格轉換。

## Repository 結構

- `agent.md`：Agent 執行規格、檔名解析規則、Graph 與品質檢查。
- `index.html`：並列檢視原圖、文案、風格化圖片及最終海報。
- `works.json`：作品索引，將同一作品編號的素材串連。
- `original_photos/`：保存使用者提供的原始照片。
- `poster_copy/`：保存海報文案 Markdown。
- `straightened_photos/`：保存轉正後的照片。
- `styled_images/`：保存轉換風格後的中間圖片。
- `tools/`：`straighten_photo.py`（轉正）與 `compose_poster.py`（海報合成＋自動 QA）。
- `final_posters/`：保存最終 PNG 海報。

## 本機預覽

在 repository 根目錄執行：

```bash
python -m http.server 8000
```

接著開啟 `http://localhost:8000`。也可以使用 VS Code Live Server。

## 固定風格與試驗稿管理

- `STYLE-01`：高寫實手繪美食插畫風格草案，尚待確認。
- `style_tests/STYLE-01/`：保存風格測試稿，僅供比較，不是最終海報。
- `styled_images/`：保存通過風格確認後的正式風格化中間圖片。
- `final_posters/`：只保存已完成排版及檢查的正式 PNG 海報。

未獲使用者明確確認前，不得將 STYLE-01 標記為正式核准，也不得將測試圖當成最終作品。


## 繁體中文字品質保證

圖片生成模型只負責產生無文字插畫底圖。海報中的繁體中文必須從已確認的 Markdown 文案檔讀取，再透過獨立排版工具加入；不得直接讓圖片生成模型繪製中文字。PNG 匯出前必須確認字型支援繁體中文，並逐字核對實際渲染結果。未通過檢查不得標記為完成。

## 工具用法

```bash
# 轉正（圓形餐具）
python tools/straighten_photo.py original_photos/3_炸雞腿飯.jpg straightened_photos/3_炸雞腿飯_straight_v01.png \
  --mode bowl --ellipse 619.5 817.8 1017.6 1294.7 8.4
# 轉正（分格餐盤）
python tools/straighten_photo.py original_photos/2_滷肉飯便當.jpg straightened_photos/2_滷肉飯便當_straight_v01.png --mode rotate --angle 4.5
# 合成海報並寫回 QA 結果
python tools/compose_poster.py --work P0001 --update-works
```
