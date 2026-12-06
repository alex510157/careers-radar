# Taiwan Tech Careers Radar — 備用版

這是 Claude 版「Taiwan Tech Careers Radar」的備用版本，放在 GitHub 免費執行，不需要 Claude 訂閱。

- 網頁：https://alex510157.github.io/careers-radar/
- 每週五早上 06:17（台灣時間）自動更新一次，也可以到 **Actions → Weekly refresh → Run workflow** 手動執行。
- 主要版本仍然是 Claude 版；這裡只在 Claude 版不能用時備用。

## 會自動更新的公司
AMD、NVIDIA、Intel、HP、HPE、Broadcom、Microsoft、Micron、Qualcomm、Amazon、Tesla、Arm、Dell（對外職缺）。

Google、Meta、Apple、Lenovo、Cisco 的官網沒有適合用程式直接抓的公開資料，這裡沿用 Claude 版最後一次的資料，頁面會顯示「超過 8 天未更新」。

抓失敗的公司會保留上一週的資料；每次執行的結果寫在 `data/last_run.json`。

## 不包含
- Dell 內部職缺、Hiring manager（需要公司登入）
- 追蹤、Applied 等設定只存在你用的瀏覽器，不會跨裝置同步
- 關鍵字推播通知

## 檔案
- `scraper/update.py`：抓資料與合併
- `data/arrays.json`：職缺清單（產生 `site/data.js`）
- `site/`：網頁本體（`index.html` 來自 Claude 版，用 `tools/make_site.py` 轉出）
