# 網頁實測（模擬資料）

1. `python3 -I gen_demo.py /tmp/demo`（先建立 /tmp/demo/config、data/raw/twse、data/raw/tpex、data/tdcc、data/inst，並把 site/ 複製到 /tmp/demo/site、config/watchlist.json 複製到 /tmp/demo/config）
2. `WATCHLIST_ROOT=/tmp/demo python3 -I ../scanner/build.py --offline --no-notify`
3. 在 /tmp/demo/site 開 `python3 -m http.server 8765`
4. `npm install @sparticuz/chromium@138 playwright-core@1.63.0`，再 `node ui.mjs <截圖資料夾>`

2026/12/25 結果：28 項全部通過（桌機 1440×900 可見 13 檔；手機 390 寬不溢出）。
