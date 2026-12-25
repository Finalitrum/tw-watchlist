# 臺股觀察清單

正序波段策略的觀察工具：每個交易日收盤後，自動抓證交所與櫃買中心的全市場行情，算 20/50/100/200MA，更新網頁；觀察清單出現「新進場」或「新出場」時送 Discord 通知。工具不會下單。規格見 `2026-12-25-spec-v2.md`。

## 資料夾內容

- `scanner/`：抓資料、算訊號、產生網頁資料、通知（Python 標準函式庫，不用另外安裝套件）
- `site/`：網頁（桌機與手機兩種版面）
- `config/watchlist.json`：通知用的觀察清單（23 檔）
- `data/`：排程自動累積的歷史資料，不用手動改
- `.github/workflows/daily.yml`：每個交易日臺北 15:30 自動執行
- `tests-ui/`：網頁實測腳本

## 部署步驟（第一次，約 15 分鐘）

1. 在 GitHub 建一個新的 **Public** repo（例如 `tw-watchlist`）。私人 repo 的 GitHub Pages 要付費方案。
2. 把這個資料夾裡的所有檔案上傳到 repo 根目錄（包含 `.github` 資料夾）。
3. repo 的 **Settings → Pages → Build and deployment → Source** 選 **GitHub Actions**。
4. **Settings → Secrets and variables → Actions → New repository secret**：名稱填 `DISCORD_WEBHOOK_URL`，值貼 Discord 的 webhook 網址。這個網址等於頻道的發文鑰匙，只放這裡，不要寫進任何檔案。
5. **Actions** 分頁 → 左邊選「每日收盤掃描」→ **Run workflow**。
   - 第一次要補約 270 個交易日的歷史，大約 30–60 分鐘。
   - 手動執行時會先送一則「Discord 通知測試成功」到頻道，確認 webhook 正確。
6. 跑完後，到該次執行的 **Summary** 看「驗收檢查」：
   - 2330、6223、2610 的均線，請跟 TradingView 日線（不還原權息）比對，差異應 ≤ 0.1%。
   - 2026/12/23 應得 2610 新出場、2026/12/24 應無新訊號。
7. 網頁網址在 **Settings → Pages** 最上方（格式像 `https://你的帳號.github.io/tw-watchlist/`）。

## 日常

- 不用做任何事。週一到週五臺北 15:30 自動跑；GitHub 排程常延遲幾分鐘到幾十分鐘，網頁一律以「資料日期」為準。
- 有新訊號才會收到 Discord 訊息；沒有就安靜。
- 網頁上新增／刪除股票、筆記和標記只存在你的瀏覽器，不會跨裝置同步。要讓通知也跟著改，按網頁的「匯出清單」，用下載的檔案換掉 repo 的 `config/watchlist.json`。

## 出問題時

- **排程紅色失敗、訊息是 `git push` 被拒**：Settings → Actions → General → Workflow permissions 改成 **Read and write permissions**。
- **Discord 沒收到**：檢查 Secret 名稱是否完全是 `DISCORD_WEBHOOK_URL`。Discord 送失敗時，程式會改在 repo 開一則 Issue，GitHub 會寄信給你。
- **資料抓取失敗**：證交所或櫃買暫時連不上時，下次執行會自動補抓。執行紀錄最後幾行會寫哪個日期沒抓到。
- **三大法人顯示未提供**：上櫃法人資料的網址在開發時連線逾時，還沒驗證過；抓不到時只影響 K 線抽屜裡的法人表。

## 限制

- 價格不還原權息；近 200 日有除權息或無比價的股票會標「均線可能失真」。
- 大盤燈號只用加權指數，櫃買指數未提供。
- 大戶持股（1,000 張以上）來自集保公開資料，只有最新一週，第一週沒有週變化。
- 訊號是策略上的提示，不代表你的實際持股，也不是投資建議。
