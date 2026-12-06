# Taiwan Tech Careers Radar — 備用版

這是 Claude 版「Taiwan Tech Careers Radar」的備用版本，放在 GitHub 免費執行，不需要 Claude 訂閱。

- 網頁：https://alex510157.github.io/careers-radar/
- 每週四 Claude 版更新完後，會把全部 18 家的資料與最新網頁同步到這裡（`tools/make_site.py --sync`），推上來後自動部署。
- 每週五早上 06:17（台灣時間）GitHub 再自己補抓 7 家（萬一週四沒同步也有基本更新），也可以到 **Actions → Weekly refresh → Run workflow** 手動執行。
- 主要版本仍然是 Claude 版；這裡只在 Claude 版不能用時備用。

## 會自動更新的公司（7 家，2026-12-06 實測）
AMD、Microsoft、Micron、Qualcomm、Amazon、Tesla、Dell（對外職缺）。

其他公司沿用 Claude 版最後一次的資料，頁面會顯示「超過 8 天未更新」：
- NVIDIA、Intel、HP、HPE、Broadcom（Workday 系統）：會擋 GitHub 的伺服器（回應 429／驗證頁）。
- Arm：搜尋頁無法用程式翻頁，會誤判下架。
- Google、Meta、Apple、Lenovo、Cisco：沒有適合用程式直接抓的公開資料。

抓失敗的公司會保留上一週的資料；每次執行的結果寫在 `data/last_run.json`。

## 不包含
- Dell 內部職缺、Hiring manager（需要公司登入）
- 追蹤、Applied 等設定只存在你用的瀏覽器，不會跨裝置同步
- 關鍵字推播通知

## 檔案
- `scraper/update.py`：抓資料與合併
- `data/arrays.json`：職缺清單（產生 `site/data.js`）
- `site/`：網頁本體（`index.html` 來自 Claude 版，用 `tools/make_site.py` 轉出）
