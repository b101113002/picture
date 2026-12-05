# Food Poster Studio

這個 repository 用來管理「食物照片 → 海報文案 → 寫實手繪插畫風格 PNG 海報」的完整作品流程。

## 目前資料夾

- `original_photos/`：保存使用者上傳的原始照片。
- `poster_copy/`：保存每張海報的文案 Markdown。
- `final_posters/`：保存最終 PNG 海報。
- `works.json`：作品清單，連結每件作品的三種素材。
- `agent.md`：AI Agent 專案目標、流程圖、檔案規則與品質檢查標準。
- `index.html`：並列檢視原始照片、文案及最終海報。

## 如何新增作品

1. 先查看 `agent.md`，依規則分配新的作品 ID（例如 `P0001`）。
2. 將原始照片放入 `original_photos/`。
3. 將文案存為 `poster_copy/{ID}_copy_v01.md`。
4. 將最終 PNG 放入 `final_posters/{ID}_poster_v01.png`。
5. 在 `works.json` 的 `works` 陣列新增一筆紀錄，路徑使用相對於 repository 根目錄的路徑。
6. 開啟 `index.html` 或 GitHub Pages 網站檢查三項素材是否出現在同一張作品卡。

固定海報視覺風格目前尚未確認；正式產生海報前，請先與使用者確認風格，再更新 `agent.md` 的風格規格。

## 本機預覽

直接雙擊 `index.html` 可能會被瀏覽器的本機檔案安全限制阻擋 `works.json` 的讀取。建議使用 VS Code Live Server，或在 repository 根目錄執行：

```bash
python -m http.server 8000
```

接著開啟 `http://localhost:8000`。
