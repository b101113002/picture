# Food Poster Studio

本 repository 管理「食物名稱 → AI 海報文案 → 原始照片風格轉換 → 海報合成」的完整作品流程。

## AI Agent 工作順序

1. 使用者提供食物名稱。
2. AI Agent 生成海報文案並保存。
3. 使用者提供該餐點的照片；AI Agent 將照片轉換成已確認的固定風格。
4. AI Agent 將風格化圖片與文案排版合成，輸出 PNG 海報。

固定視覺風格目前尚待使用者確認；在確認前不應假裝已完成正式風格轉換。

## Repository 結構

- `agent.md`：Agent 執行規格、Graph、節點檢查與品質要求。
- `index.html`：並列檢視原圖、文案、風格化圖片及最終海報。
- `works.json`：作品索引，將同一作品 ID 的素材串連。
- `original_photos/`：保存使用者提供的原始照片。
- `poster_copy/`：保存海報文案 Markdown。
- `styled_images/`：保存轉換風格後的中間圖片。
- `final_posters/`：保存最終 PNG 海報。

## 新增作品

1. 先依 agent.md 的規則建立唯一作品 ID，例如 P0001。
2. 根據食物名稱生成文案，存入 `poster_copy/{ID}_copy_v01.md`。
3. 收到原始照片後，原樣存入 `original_photos/{ID}_original.{ext}`。
4. 固定風格確認後，轉換照片並存入 `styled_images/{ID}_styled_v01.png`。
5. 將風格化圖片與確認文案排版合成，輸出 `final_posters/{ID}_poster_v01.png`。
6. 在 works.json 新增或更新該作品的四項素材路徑及狀態。
7. 開啟 index.html，確認四項素材出現在同一張作品卡。

## 本機預覽

建議在 repository 根目錄執行：

```bash
python -m http.server 8000
```

接著開啟 `http://localhost:8000`。也可以使用 VS Code Live Server。直接以 file:// 開啟時，瀏覽器可能會限制讀取 works.json。
