# Food Poster Studio

本 repository 管理「照片檔名自動解析 → AI 海報文案 → 原始照片風格轉換 → 海報合成」的完整作品流程。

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
4. 將原始照片轉換成使用者確認的固定風格，保存至 `styled_images/`。
5. 將風格化圖片與確認文案排版合成，輸出 PNG 至 `final_posters/`。

固定視覺風格目前尚待使用者確認；在確認前不得假裝已完成正式風格轉換。

## Repository 結構

- `agent.md`：Agent 執行規格、檔名解析規則、Graph 與品質檢查。
- `index.html`：並列檢視原圖、文案、風格化圖片及最終海報。
- `works.json`：作品索引，將同一作品編號的素材串連。
- `original_photos/`：保存使用者提供的原始照片。
- `poster_copy/`：保存海報文案 Markdown。
- `styled_images/`：保存轉換風格後的中間圖片。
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
