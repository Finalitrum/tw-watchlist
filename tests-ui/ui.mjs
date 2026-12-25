import chromium from "@sparticuz/chromium";
import { chromium as pw } from "playwright-core";
const base = "http://127.0.0.1:8765/";
const out = process.argv[2];
const results = [];
const clickC = async (page, sel) => { if (sel.startsWith("[data-")) sel = "table.wl " + sel; await page.$eval(sel, el => el.click()); await page.waitForTimeout(50); };
const check = (name, ok, info = "") => { results.push([ok ? "PASS" : "FAIL", name, info]); };
const launch = async () => pw.launch({ executablePath: await chromium.executablePath(), args: chromium.args, headless: true });
let browser = await launch();

// ---- 桌機 ----
let ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: "zh-TW" });
let page = await ctx.newPage();
const errors = []; page.on("pageerror", e => errors.push(e.message));
await page.goto(base); await page.waitForSelector("table.wl");
await page.screenshot({ path: `${out}/desktop-1440x900.png` });
const visible = await page.$$eval("table.wl tr.row", rs => rs.filter(r => { const b = r.getBoundingClientRect(); return b.bottom <= innerHeight && b.top >= 0; }).length);
check("1440×900 不捲動可見檔數 ≥ 8", visible >= 8, `${visible} 檔`);
check("桌機不出現底部導覽", !(await page.isVisible(".bottom-nav")));
const sums = await page.$$eval(".sum", bs => bs.map(b => [b.textContent.replace(/\d+/, ""), +b.querySelector("b").textContent]));
const total = await page.$$eval("table.wl tr.row", rs => rs.length);
check("彙總四數字加總＝清單檔數", sums.reduce((a, s) => a + s[1], 0) === total, JSON.stringify(sums) + ` / ${total}`);
for (const [lb, n] of sums) {
  await page.click(`.sum[data-filter="${lb}"]`);
  const rows = await page.$$eval("table.wl tr.row", rs => rs.length).catch(() => 0);
  const badges = await page.$$eval("table.wl tr.row .badge", bs => bs.map(b => b.textContent));
  check(`篩選「${lb}」計數一致`, (n === 0 && rows === 0) || (rows === n && badges.every(b => b === lb)), `${rows} vs ${n}`);
  await page.click(`.sum[data-filter="${lb}"]`);
}
// 表頭不斷行
const wrapped = await page.$$eval("th, .badge, .sum", els => els.filter(e => e.getBoundingClientRect().height > 46 && e.tagName !== "BUTTON").length);
check("表頭與標籤不換行", wrapped === 0, `${wrapped}`);
// 排序
await page.click('th[data-sort="d20"]');
const d20 = await page.$$eval("table.wl tr.row td:nth-child(7)", tds => tds.map(t => parseFloat(t.textContent)).filter(x => !isNaN(x)));
check("距20MA 可排序", d20.every((x, i) => i === 0 || d20[i - 1] <= x), d20.slice(0, 5).join(","));
// 重複新增
const before = await page.$$eval("table.wl tr.row", rs => rs.length);
await page.fill("#addCode", "2330"); await page.click("#addBtn");
const toast1 = await page.textContent("#toast");
check("重複新增被擋下並提示", toast1.includes("已在清單中") && (await page.$$eval("table.wl tr.row", rs => rs.length)) === before, toast1);
// 新增
await page.fill("#addCode", "1201"); await page.click("#addBtn");
check("新增 1201", (await page.$$eval("table.wl tr.row", rs => rs.length)) === before + 1);
await page.fill("#addCode", "9999"); await page.click("#addBtn");
check("查無代號會提示", (await page.textContent("#toast")).includes("查無"));
check("清單與通知清單不同時顯示提示", await page.isVisible(".hint"));
// 筆記、標記、刪除、復原
await clickC(page, 'tr.row[data-code="2610"] [data-more="2610"]');
await page.fill('textarea[data-note="2610"]', "測試筆記");
await clickC(page, '[data-star="2610"]');
const idx = await page.$$eval("table.wl tr.row", rs => rs.findIndex(r => r.dataset.code === "2610"));
await clickC(page, '[data-del="2610"]');
check("刪除後消失", !(await page.$('tr.row[data-code="2610"]')));
await page.click("#toastAct");
const idx2 = await page.$$eval("table.wl tr.row", rs => rs.findIndex(r => r.dataset.code === "2610"));
await clickC(page, '[data-more="2610"]').catch(() => {});
const note = await page.inputValue('table.wl textarea[data-note="2610"]').catch(() => "");
const star = await page.getAttribute('table.wl [data-star="2610"]', "class");
check("復原回到原位置並帶回筆記與標記", idx === idx2 && note === "測試筆記" && star.includes("on"), `${idx}->${idx2} ${note} ${star}`);
// 持久化
await page.reload(); await page.waitForSelector("table.wl");
const persisted = await page.$$eval("table.wl tr.row", rs => rs.map(r => r.dataset.code));
await clickC(page, '[data-more="2610"]');
check("重新整理後清單、筆記仍在", persisted.includes("1201") && (await page.inputValue('table.wl textarea[data-note="2610"]')) === "測試筆記");
// 非正序不顯示可追價
const naCode = await page.$$eval("table.wl tr.row", rs => { const r = rs.find(r => r.querySelector(".badge")?.textContent === "尚未正序" || r.querySelector(".badge")?.textContent === "出場"); return r?.dataset.code; });
if (naCode) {
  await clickC(page, `[data-more="${naCode}"]`);
  const det = await page.textContent(`tr.row[data-code="${naCode}"] + tr.detail`);
  const aligned = await page.textContent(`tr.row[data-code="${naCode}"] td:nth-child(9)`);
  check("非正序顯示「尚未正序，禁止進場」且無可追價", aligned.trim() === "是" || (det.includes("尚未正序，禁止進場") && !det.includes("＝20MA×1.08")), naCode);
}
// K 線
await clickC(page, `[data-kline="2610"]`);
await page.waitForSelector("#drawer svg");
await page.screenshot({ path: `${out}/desktop-kline.png` });
check("K線抽屜顯示", true);
await page.click("#drawer .close");
// 說明
await page.click("#helpBtn"); check("說明視窗", await page.isVisible("#modal .box")); await page.click("#closeHelp");
// 全市場
await page.click('.top .tab[data-tab="scan"]');
await page.waitForSelector("table.scan, .empty");
await page.screenshot({ path: `${out}/desktop-scan.png` });
const scanD20 = await page.$$eval("table.scan tbody tr td:nth-child(5)", tds => tds.map(t => parseFloat(t.textContent)));
check("全市場預設只顯示乖離 ≤ 8%", scanD20.every(x => x <= 8), scanD20.join(","));
await page.click("#fChase");
const all = await page.$$eval("table.scan tbody tr", r => r.length);
await page.click("#fValue");
const vals = await page.$$eval("table.scan tbody tr td:nth-child(7)", tds => tds.map(t => parseFloat(t.textContent.replace(/,/g, ""))));
check("成交值 ≥ 1 億篩選", vals.every(v => v >= 1), `${all} -> ${vals.length}`);
const addBtn = await page.$("table.scan [data-add]");
if (addBtn) { const c = await addBtn.getAttribute("data-add"); await addBtn.evaluate(el => el.click()); check("全市場一鍵加入", (await page.$(`table.scan [data-goto="${c}"]`)) !== null, c); }
check("沒有 JS 錯誤", errors.length === 0, errors.join(" | "));
await browser.close(); browser = await launch();

// ---- 手機 ----
ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true, locale: "zh-TW" });
page = await ctx.newPage(); page.on("pageerror", e => errors.push(e.message));
await page.goto(base); await page.waitForSelector(".cards .card");
await page.screenshot({ path: `${out}/mobile-390.png` });
const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
check("手機寬度不溢出", overflow <= 0, `${overflow}px`);
check("手機有底部導覽、沒有桌機表格", (await page.isVisible(".bottom-nav")) && !(await page.isVisible("table.wl")));
const badgeWrap = await page.$$eval(".badge, .sum", els => els.filter(e => e.getBoundingClientRect().height > (e.classList.contains("sum") ? 72 : 30)).length);
check("手機標籤不斷字", badgeWrap === 0);
await page.click('.bottom-nav [data-tab="scan"]');
await page.screenshot({ path: `${out}/mobile-scan.png` });
const overflow2 = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
check("手機全市場不溢出", overflow2 <= 0, `${overflow2}px`);
await page.click("#layoutBtn");
check("手動切換到桌機版", await page.evaluate(() => document.body.classList.contains("desktop")));
await browser.close();
for (const r of results) console.log(r.join("\t"));
console.log(results.filter(r => r[0] === "FAIL").length ? "SOME FAILED" : "ALL PASSED");
