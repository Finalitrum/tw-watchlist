"use strict";
// 臺股觀察清單：純前端，讀 data/*.json；清單、筆記、標記存在瀏覽器 localStorage。
const LS = {list: "twwl.list", notes: "twwl.notes", marks: "twwl.marks", layout: "twwl.layout", tab: "twwl.tab"};
const LABELS = ["進場區", "等待", "出場", "尚未正序"];
const LABEL_CLASS = {"進場區": "entry", "等待": "wait", "出場": "exit", "尚未正序": "na"};
const S = {market: null, signals: null, paper: null, config: [], list: [], notes: {}, marks: {}, tab: "watch", filter: null,
  sort: {key: null, dir: 1}, scanSort: {key: "val", dir: -1}, scanChase: true, scanValue: false, q: "",
  open: new Set(), undo: null, layout: "auto"};

const $ = (s, el = document) => el.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const load = (k, d) => { try { const v = JSON.parse(localStorage.getItem(k)); return v ?? d; } catch { return d; } };
const save = (k, v) => localStorage.setItem(k, JSON.stringify(v));
const fmt = (x, d = 2) => x == null ? "未提供" : Number(x).toLocaleString("zh-TW", {minimumFractionDigits: d, maximumFractionDigits: d});
const fpct = x => x == null ? "未提供" : (x > 0 ? "+" : "") + x.toFixed(2) + "%";
const cls = x => x == null ? "" : x > 0 ? "up" : x < 0 ? "down" : "";
const ymd = s => s ? `${s.slice(0, 4)}/${+s.slice(4, 6)}/${+s.slice(6)}` : "未提供";

async function getJSON(url) {
  const r = await fetch(url + "?t=" + Date.now());
  if (!r.ok) throw new Error(url + " " + r.status);
  return r.json();
}

async function init() {
  S.layout = load(LS.layout, "auto");
  S.tab = load(LS.tab, "watch");
  applyLayout();
  window.addEventListener("resize", applyLayout);
  try {
    [S.market, S.signals, S.config] = await Promise.all([
      getJSON("data/market.json"), getJSON("data/signals.json").catch(() => null),
      getJSON("data/watchlist.json").then(j => j.codes).catch(() => [])]);
    S.paper = await getJSON("data/paper.json").catch(() => null);
  } catch (e) {
    $("#main").innerHTML = `<div class="empty">資料還沒產生或讀取失敗（${esc(e.message)}）。第一次部署後，要等排程跑完一次才有資料。</div>`;
    return;
  }
  S.list = load(LS.list, null) || [...S.config];
  S.notes = load(LS.notes, {});
  S.marks = load(LS.marks, {});
  bind();
  render();
}

function applyLayout() {
  const mobile = S.layout === "mobile" || (S.layout === "auto" && window.innerWidth < 820);
  document.body.classList.toggle("mobile", mobile);
  document.body.classList.toggle("desktop", !mobile);
  $("#layoutBtn").textContent = mobile ? "桌機版" : "手機版";
}

function bind() {
  document.querySelectorAll(".tab[data-tab]").forEach(b => b.onclick = () => { S.tab = b.dataset.tab; save(LS.tab, S.tab); render(); });
  document.querySelector(".bottom-nav [data-act=help]").onclick = showHelp;
  $("#helpBtn").onclick = showHelp;
  $("#layoutBtn").onclick = () => {
    const mobileNow = document.body.classList.contains("mobile");
    S.layout = mobileNow ? "desktop" : "mobile"; save(LS.layout, S.layout); applyLayout(); render();
  };
  $("#search").oninput = e => { S.q = e.target.value.trim(); render(); };
  document.addEventListener("keydown", e => { if (e.key === "Escape") { closeDrawer(); closeModal(); } });
}

// ---------- 共用 ----------
function stock(code) { return S.market.stocks[code]; }
function labelOf(s) { return s && s.lb ? s.lb : null; }
function matchQ(code, s) {
  if (!S.q) return true;
  return code.includes(S.q) || (s && s.n.includes(S.q));
}

function renderDatebar() {
  const m = S.market;
  const days = (Date.now() - new Date(`${m.data_date.slice(0, 4)}-${m.data_date.slice(4, 6)}-${m.data_date.slice(6)}T00:00:00+08:00`)) / 864e5;
  const stale = days > 4.5;
  const gen = m.generated_at ? m.generated_at.replace("T", " ").slice(0, 16) : "未提供";
  const t = m.taiex || {};
  const light = t.aligned == null ? "大盤燈號：未提供" :
    `大盤：加權指數 ${fmt(t.close)}，${t.aligned ? "正序" : "未正序"}${t.above20 ? "、站上20MA" : "、在20MA下"}`;
  $("#datebar").innerHTML = `<span>資料日期 ${ymd(m.data_date)}（收盤）</span><span>產生時間 ${esc(gen)}</span>` +
    (stale ? `<span class="warn">資料已過期，最近幾天的排程可能沒有成功</span>` : "") + `<span>${esc(light)}</span>`;
}

function badge(lb) {
  if (!lb) return `<span class="badge b-none">資料不足</span>`;
  return `<span class="badge b-${lb}">${lb}</span>`;
}

function render() {
  document.querySelectorAll(".tab[data-tab]").forEach(b => b.classList.toggle("on", b.dataset.tab === S.tab));
  renderDatebar();
  if (S.tab === "scan") renderScan(); else if (S.tab === "paper") renderPaper(); else renderWatch();
}

// ---------- 觀察清單 ----------
function watchRows() {
  let rows = S.list.map(code => ({code, s: stock(code)}));
  rows = rows.filter(r => matchQ(r.code, r.s));
  if (S.filter) rows = rows.filter(r => labelOf(r.s) === S.filter);
  const k = S.sort.key;
  if (k) {
    const val = r => {
      const s = r.s || {};
      return {code: r.code, n: s.n, c: s.c, chg: s.chg, lb: LABELS.indexOf(s.lb), d20: s.d20, d50: s.d50, al: s.al ? 1 : 0}[k];
    };
    rows.sort((a, b) => {
      const x = val(a), y = val(b);
      if (x == null) return 1; if (y == null) return -1;
      return (x > y ? 1 : x < y ? -1 : 0) * S.sort.dir;
    });
  }
  return rows;
}

function counts() {
  const c = {"進場區": 0, "等待": 0, "出場": 0, "尚未正序": 0};
  S.list.forEach(code => { const lb = labelOf(stock(code)); if (lb in c) c[lb]++; });
  return c;
}

function sameList(a, b) { return a.length === b.length && a.every((x, i) => x === b[i]); }

function renderWatch() {
  const c = counts();
  const rows = watchRows();
  const missing = S.list.filter(code => !stock(code));
  const th = (key, label, l) => {
    const on = S.sort.key === key;
    return `<th class="${l ? "l" : ""}" data-sort="${key}">${label}${on ? `<span class="arrow">${S.sort.dir > 0 ? "▲" : "▼"}</span>` : ""}</th>`;
  };
  let html = `<div class="summary">` + LABELS.map(lb =>
    `<button class="sum ${LABEL_CLASS[lb]} ${S.filter === lb ? "on" : ""}" data-filter="${lb}"><b>${c[lb]}</b>${lb}</button>`).join("") +
    (S.filter ? `<button class="sum" data-filter=""><b>${S.list.length}</b>全部</button>` : "") + `</div>`;
  html += `<div class="toolbar"><input id="addCode" inputmode="numeric" maxlength="6" placeholder="輸入代號新增"><button id="addBtn" class="btn primary">新增</button>` +
    `<button id="exportBtn" class="btn">匯出清單</button>` +
    (!sameList(S.list, S.config) ? `<span class="hint">畫面清單和通知清單不同，通知仍只看原本的 ${S.config.length} 檔；要同步請按「匯出清單」</span>` : "") +
    (missing.length ? `<span class="hint">查無資料：${missing.map(esc).join("、")}</span>` : "") + `</div>`;
  if (!rows.length) {
    html += `<div class="empty">${S.filter ? `目前沒有「${S.filter}」的股票。` : "清單是空的，輸入代號新增。"}</div>`;
  } else {
    html += `<table class="wl"><thead><tr><th class="l"></th>${th("code", "代號", 1)}${th("n", "名稱", 1)}${th("c", "收盤")}${th("chg", "漲跌幅")}${th("lb", "訊號", 1)}${th("d20", "距20MA")}${th("d50", "距50MA")}${th("al", "正序", 1)}<th></th></tr></thead><tbody>` +
      rows.map(r => rowHTML(r.code, r.s)).join("") + `</tbody></table>`;
    html += `<div class="cards">` + rows.map(r => cardHTML(r.code, r.s)).join("") + `</div>`;
  }
  $("#main").innerHTML = html;
  bindWatch();
}

function rowHTML(code, s) {
  const open = S.open.has(code);
  if (!s) return `<tr class="row" data-code="${code}"><td class="l"></td><td class="l">${esc(code)}</td><td class="l" colspan="7">未提供（查無行情或不是普通股）</td><td><button class="del" data-del="${code}" title="刪除">✕</button></td></tr>`;
  const mark = S.marks[code];
  const extra = s.lb === "進場區" && s.d20 > 8 ? `<span class="sub">等回測</span>` : "";
  let h = `<tr class="row" data-code="${code}"><td class="l"><button class="star ${mark ? "on" : ""}" data-star="${code}" title="標記">★</button></td>` +
    `<td class="l">${esc(code)}</td><td class="l">${esc(s.n)}${s.stale ? `<span class="sub">停牌／無成交</span>` : ""}</td>` +
    `<td>${fmt(s.c)}</td><td class="${cls(s.chg)}">${fpct(s.chg)}</td><td class="l">${badge(s.lb)}${extra}</td>` +
    `<td class="${cls(s.d20)}">${fpct(s.d20)}</td><td class="${cls(s.d50)}">${fpct(s.d50)}</td><td class="l">${s.al ? "是" : "否"}</td>` +
    `<td><button class="more" data-more="${code}" title="展開">${open ? "▾" : "▸"}</button><button class="del" data-del="${code}" title="刪除">✕</button></td></tr>`;
  if (open) h += `<tr class="detail"><td colspan="10">${detailHTML(code, s)}</td></tr>`;
  return h;
}

function lightsHTML(s) {
  const m = s.ma || [];
  const ok = [s.c > m[0], m[0] > m[1], m[1] > m[2], m[2] > m[3]];
  const names = ["收盤>20MA", "20>50", "50>100", "100>200"];
  return `<div class="lights">` + ok.map((o, i) => `<span class="light ${o ? "ok" : ""}" title="${names[i]}"></span>`).join("") + `</div>`;
}

function detailHTML(code, s) {
  const m = s.ma || [];
  const big = s.big ? `${s.big[0].toFixed(2)}%（週變化 ${s.big[1] == null ? "未提供" : (s.big[1] > 0 ? "+" : "") + s.big[1].toFixed(2) + " 個百分點"}）` : "未提供";
  const chase = s.al ? `${fmt(s.mc)}<span class="sub">＝20MA×1.08</span>` : `<span class="forbid">尚未正序，禁止進場</span>`;
  return `<div class="detail-grid">
    <div><div class="k">100MA</div><div class="v">${fmt(m[2])}</div></div>
    <div><div class="k">200MA</div><div class="v">${fmt(m[3])}</div></div>
    <div><div class="k">20MA／50MA</div><div class="v">${fmt(m[0])}／${fmt(m[1])}</div></div>
    <div><div class="k">排列燈號（收盤>20、20>50、50>100、100>200）</div>${lightsHTML(s)}</div>
    <div><div class="k">最高可追價</div><div class="v">${chase}</div></div>
    <div><div class="k">策略狀態（不代表實際持股）</div><div class="v">${s.h ? "持有中" : "空手"}</div></div>
    <div><div class="k">大戶持股（1,000張以上）</div><div class="v">${big}</div></div>
    <div><div class="k">近200日除權息／無比價</div><div class="v">${s.ex ? "有，均線可能失真" : "無"}</div></div>
  </div>
  <textarea class="note" data-note="${code}" placeholder="筆記（只存在這台裝置的瀏覽器）">${esc(S.notes[code] || "")}</textarea>
  <div class="toolbar" style="margin-top:8px"><button class="btn" data-kline="${code}">看K線</button></div>`;
}

function cardHTML(code, s) {
  if (!s) return `<div class="card"><div class="r1"><span class="name">${esc(code)} 未提供</span><button class="del" data-del="${code}">✕</button></div></div>`;
  const open = S.open.has(code);
  return `<div class="card" data-code="${code}"><div class="r1"><button class="star ${S.marks[code] ? "on" : ""}" data-star="${code}">★</button>` +
    `<span class="name">${esc(s.n)} ${esc(code)}</span>${badge(s.lb)}</div>` +
    `<div class="r2"><span>收盤 <b>${fmt(s.c)}</b></span><span class="${cls(s.chg)}">${fpct(s.chg)}</span>` +
    `<span>距20MA <b class="${cls(s.d20)}">${fpct(s.d20)}</b></span><span>距50MA <b class="${cls(s.d50)}">${fpct(s.d50)}</b></span>` +
    `<span>${s.al ? "正序" : "未正序"}</span>${s.lb === "進場區" && s.d20 > 8 ? "<span>等回測</span>" : ""}</div>` +
    (open ? `<div style="margin-top:10px">${detailHTML(code, s)}</div>` : "") +
    `<div class="acts"><button class="btn" data-more="${code}">${open ? "收起" : "細節"}</button><button class="del" data-del="${code}" title="刪除">✕</button></div></div>`;
}

function bindWatch() {
  const main = $("#main");
  main.querySelectorAll("[data-filter]").forEach(b => b.onclick = () => { const f = b.dataset.filter || null; S.filter = S.filter === f ? null : f; render(); });
  main.querySelectorAll("th[data-sort]").forEach(t => t.onclick = () => {
    const k = t.dataset.sort; S.sort = S.sort.key === k ? {key: k, dir: -S.sort.dir} : {key: k, dir: 1}; render(); });
  main.querySelectorAll("tr.row").forEach(tr => tr.onclick = e => { if (e.target.closest("button")) return; toggleOpen(tr.dataset.code); });
  main.querySelectorAll("[data-more]").forEach(b => b.onclick = () => toggleOpen(b.dataset.more));
  main.querySelectorAll("[data-del]").forEach(b => b.onclick = () => removeCode(b.dataset.del));
  main.querySelectorAll("[data-star]").forEach(b => b.onclick = () => { const c = b.dataset.star; S.marks[c] = !S.marks[c]; if (!S.marks[c]) delete S.marks[c]; save(LS.marks, S.marks); render(); });
  main.querySelectorAll("[data-note]").forEach(t => t.oninput = () => { const c = t.dataset.note; if (t.value) S.notes[c] = t.value; else delete S.notes[c]; save(LS.notes, S.notes); });
  main.querySelectorAll("[data-kline]").forEach(b => b.onclick = () => openKline(b.dataset.kline));
  const add = $("#addBtn"), inp = $("#addCode");
  if (add) { add.onclick = () => addCode(inp.value); inp.onkeydown = e => { if (e.key === "Enter") addCode(inp.value); }; }
  const ex = $("#exportBtn"); if (ex) ex.onclick = exportList;
}

function toggleOpen(code) { S.open.has(code) ? S.open.delete(code) : S.open.add(code); render(); }

function flash(code) {
  requestAnimationFrame(() => {
    const el = document.querySelector(`body.mobile .card[data-code="${code}"]`) || document.querySelector(`tr.row[data-code="${code}"]`);
    if (!el) return;
    el.scrollIntoView({block: "center", behavior: "smooth"});
    el.classList.remove("flash"); void el.offsetWidth; el.classList.add("flash");
  });
}

function addCode(raw, fromScan) {
  const code = String(raw || "").trim();
  if (!code) return;
  if (S.list.includes(code)) {
    if (fromScan) { S.tab = "watch"; save(LS.tab, S.tab); }
    S.filter = null; S.q = ""; $("#search").value = ""; render();
    toast(`${code} 已在清單中`); flash(code); return;
  }
  if (!stock(code)) { toast(`查無 ${code} 的行情（只收上市、上櫃普通股）`); return; }
  S.list.push(code); save(LS.list, S.list);
  if (!fromScan) { S.filter = null; }
  render(); toast(`已加入 ${stock(code).n}(${code})`);
  if (!fromScan) flash(code);
}

function removeCode(code) {
  const idx = S.list.indexOf(code);
  if (idx < 0) return;
  S.undo = {code, idx, note: S.notes[code], mark: S.marks[code]};
  S.list.splice(idx, 1); delete S.notes[code]; delete S.marks[code]; S.open.delete(code);
  save(LS.list, S.list); save(LS.notes, S.notes); save(LS.marks, S.marks);
  render();
  const name = stock(code) ? stock(code).n : code;
  toast(`已刪除 ${name}(${code})`, "復原", undoRemove);
}

function undoRemove() {
  const u = S.undo; if (!u) return;
  if (!S.list.includes(u.code)) S.list.splice(Math.min(u.idx, S.list.length), 0, u.code);
  if (u.note) S.notes[u.code] = u.note;
  if (u.mark) S.marks[u.code] = u.mark;
  save(LS.list, S.list); save(LS.notes, S.notes); save(LS.marks, S.marks);
  S.undo = null; render(); toast("已復原"); flash(u.code);
}

function exportList() {
  const text = JSON.stringify({note: "通知用的觀察清單。", codes: S.list}, null, 2);
  const blob = new Blob([text + "\n"], {type: "application/json"});
  const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = "watchlist.json"; a.click();
  if (navigator.clipboard) navigator.clipboard.writeText(text).catch(() => {});
  toast("已下載 watchlist.json，換掉 repo 裡的 config/watchlist.json 後，通知就會跟著改");
}

// ---------- 全市場進場區 ----------
function renderScan() {
  const all = Object.entries(S.market.stocks).filter(([, s]) => s.lb === "進場區" && !s.stale);
  let rows = all.filter(([c, s]) => matchQ(c, s));
  if (S.scanChase) rows = rows.filter(([, s]) => s.d20 != null && s.d20 <= 8);
  if (S.scanValue) rows = rows.filter(([, s]) => s.val >= 1e8);
  const k = S.scanSort.key;
  rows.sort((a, b) => {
    const x = k === "code" ? a[0] : k === "n" ? a[1].n : a[1][k], y = k === "code" ? b[0] : k === "n" ? b[1].n : b[1][k];
    if (x == null) return 1; if (y == null) return -1;
    return (x > y ? 1 : x < y ? -1 : 0) * S.scanSort.dir;
  });
  const cov = S.market.coverage || {};
  const th = (key, label, l) => `<th class="${l ? "l" : ""}" data-ssort="${key}">${label}${S.scanSort.key === key ? `<span class="arrow">${S.scanSort.dir > 0 ? "▲" : "▼"}</span>` : ""}</th>`;
  let html = `<div class="toolbar"><button class="chip ${S.scanChase ? "on" : ""}" id="fChase">乖離 ≤ 8%（可追）</button>` +
    `<button class="chip ${S.scanValue ? "on" : ""}" id="fValue">成交值 ≥ 1 億</button>` +
    `<span class="sub">進場區共 ${all.length} 檔，目前顯示 ${rows.length} 檔｜資料涵蓋率 ${fmt(cov.with200, 0)}／${fmt(cov.common, 0)}（${cov.pct ?? "未提供"}%）</span></div>`;
  if (!rows.length) html += `<div class="empty">目前沒有符合條件的股票。大盤修正時進場區 0 檔是正常的。</div>`;
  else {
    html += `<table class="scan"><thead><tr>${th("code", "代號", 1)}${th("n", "名稱", 1)}${th("c", "收盤")}${th("chg", "漲跌幅")}${th("d20", "距20MA")}${th("vol", "成交量(張)")}${th("val", "成交值(億)")}<th></th></tr></thead><tbody>` +
      rows.map(([c, s]) => `<tr><td class="l">${c}</td><td class="l">${esc(s.n)}${s.d20 > 8 ? `<span class="sub">乖離過大，等回測</span>` : ""}</td><td>${fmt(s.c)}</td>` +
        `<td class="${cls(s.chg)}">${fpct(s.chg)}</td><td class="${cls(s.d20)}">${fpct(s.d20)}</td><td>${fmt(s.vol, 0)}</td><td>${fmt(s.val / 1e8, 2)}</td>` +
        `<td>${S.list.includes(c) ? `<button class="btn" data-goto="${c}">已在清單</button>` : `<button class="btn" data-add="${c}">加入觀察</button>`}</td></tr>`).join("") + `</tbody></table>`;
    html += `<div class="cards">` + rows.map(([c, s]) => `<div class="card"><div class="r1"><span class="name">${esc(s.n)} ${c}</span>${badge(s.lb)}</div>` +
      `<div class="r2"><span>收盤 <b>${fmt(s.c)}</b></span><span class="${cls(s.chg)}">${fpct(s.chg)}</span><span>距20MA <b>${fpct(s.d20)}</b></span><span>成交值 <b>${fmt(s.val / 1e8, 2)} 億</b></span>${s.d20 > 8 ? "<span>乖離過大，等回測</span>" : ""}</div>` +
      `<div class="acts">${S.list.includes(c) ? `<button class="btn" data-goto="${c}">已在清單</button>` : `<button class="btn primary" data-add="${c}">加入觀察</button>`}</div></div>`).join("") + `</div>`;
  }
  $("#main").innerHTML = html;
  $("#fChase").onclick = () => { S.scanChase = !S.scanChase; render(); };
  $("#fValue").onclick = () => { S.scanValue = !S.scanValue; render(); };
  document.querySelectorAll("th[data-ssort]").forEach(t => t.onclick = () => {
    const k2 = t.dataset.ssort; S.scanSort = S.scanSort.key === k2 ? {key: k2, dir: -S.scanSort.dir} : {key: k2, dir: k2 === "code" || k2 === "n" ? 1 : -1}; render(); });
  document.querySelectorAll("[data-add]").forEach(b => b.onclick = () => addCode(b.dataset.add, true));
  document.querySelectorAll("[data-goto]").forEach(b => b.onclick = () => addCode(b.dataset.goto, true));
}

// ---------- 紙上交易 ----------
function curveSVG(h) {
  if (!h || h.length < 2) return "";
  const W = 640, H = 180, P = 8, ys = h.flatMap(x => [x.equity, x.b0050].filter(v => v != null));
  const lo = Math.min(...ys), hi = Math.max(...ys), sx = i => P + i * (W - 2 * P) / (h.length - 1), sy = v => H - P - (v - lo) / ((hi - lo) || 1) * (H - 2 * P);
  const line = k => h.map((x, i) => x[k] == null ? "" : `${i ? "L" : "M"}${sx(i).toFixed(1)},${sy(x[k]).toFixed(1)}`).join("");
  return `<svg class="curve" viewBox="0 0 ${W} ${H}" role="img" aria-label="紙上交易資產曲線與0050"><path d="${line("b0050")}" class="c-bench"/><path d="${line("equity")}" class="c-main"/></svg>` +
    `<div class="sub">實線：策略｜淡線：0050（未含息）</div>`;
}

function renderPaper() {
  const P = S.paper && S.paper.main;
  if (!P) { $("#main").innerHTML = `<div class="empty">紙上交易還沒有資料，等下一次收盤掃描。</div>`; return; }
  const A = S.paper.alt20 || {};
  const name = x => `${esc(x.name)}(${x.code})`;
  let html = `<div class="paper-head"><div><b>策略：</b>${esc(P.rule)}｜${ymd(P.start)}起，資料到 ${ymd(P.data_date)}</div>` +
    `<div class="kpis"><span>策略 <b class="${cls(P.ret)}">${fpct(P.ret)}</b></span><span>同期0050 <b class="${cls(P.ret_0050)}">${fpct(P.ret_0050)}</b></span>` +
    `<span>對照帳20檔 <b class="${cls(A.ret)}">${fpct(A.ret)}</b></span><span>已平倉 <b>${P.closed}</b> 筆${P.win != null ? `，勝率 <b>${P.win}%</b>` : ""}</span></div></div>`;
  html += curveSVG(P.history);
  const n1 = v => v == null ? "" : (v > 0 ? "+" : "") + v.toFixed(1) + "%";
  const rev = r => !r || r.yoy == null ? "月營收年增 未提供" : `${r.ym && /\d\d$/.test(r.ym) ? +r.ym.slice(-2) + "月" : ""}營收年增 ${n1(r.yoy)}`;
  const top = P.top || [];
  html += `<h3>最推薦${top.length ? `（${P.candidates} 檔符合，挑前 ${top.length}）` : ""}</h3>` + (top.length
    ? `<ol class="why">${top.map(x => `<li>${name(x)} ${fmt(x.close)}｜60日${n1(x.r60)}｜${rev(x.rev)}${x.bought ? "" : "（帳上沒空位，未買）"}</li>`).join("")}</ol>` +
      `<div class="sub">勝出原因：創一年新高、站上50MA的股票裡，60日漲幅越小排越前（回測驗證過的排序）；營收只供參考，沒進回測。</div>`
    : `<div class="sub">今天沒有股票符合條件，不硬推。</div>`);
  const buyL = P.next_buy.map(x => `<li>買 ${name(x)} ${fmt(x.close)}｜60日${n1(x.r60)}｜距50MA${n1(x.d50)}</li>`);
  const sellL = P.next_sell.map(x => `<li>賣 ${name(x)} ${x.ma50 != null ? `${fmt(x.close)}｜跌破50MA ${fmt(x.ma50)}（${n1(x.d50)}）` : esc(x.note || "")}</li>`);
  html += `<h3>下個交易日開盤（買 ${P.next_buy.length}、賣 ${P.next_sell.length}）</h3>` +
    (buyL.length || sellL.length ? `<ul class="why">${buyL.join("")}${sellL.join("")}</ul>` : `<div class="sub">沒有買賣。</div>`) +
    (P.next_buy.length ? `<div class="sub">原因：${P.candidates} 檔創一年新高、站上50MA、成交值夠；60日漲幅小的先買${P.candidates > P.next_buy.length ? `，${P.candidates - P.next_buy.length} 檔沒空位` : ""}。</div>` : "");
  html += `<h3>目前持有（${P.positions.length}／${P.slots} 檔）</h3>`;
  html += P.positions.length ? `<table class="scan"><thead><tr><th class="l">股票</th><th>買進日</th><th>買價</th><th>收盤</th><th>報酬</th></tr></thead><tbody>` +
    P.positions.map(x => `<tr><td class="l">${name(x)}</td><td>${ymd(x.buy_date)}</td><td>${fmt(x.buy)}</td><td>${fmt(x.close)}</td><td class="${cls(x.ret)}">${fpct(x.ret)}</td></tr>`).join("") + `</tbody></table>` : `<div class="empty">目前空手。</div>`;
  const T = (P.recent_trades || []).slice().reverse();
  if (T.length) html += `<h3>最近平倉</h3><table class="scan"><thead><tr><th class="l">股票</th><th>買進</th><th>賣出</th><th>報酬(含成本)</th></tr></thead><tbody>` +
    T.map(t => `<tr><td class="l">${t.code}</td><td>${ymd(t.buy_date)} ${fmt(t.buy)}</td><td>${ymd(t.sell_date)} ${fmt(t.sell)}</td><td class="${cls(t.ret)}">${fpct(t.ret)}</td></tr>`).join("") + `</tbody></table>`;
  html += `<div class="sub note">紙上記帳、不下單，非投資建議。成交價用隔天開盤價，已扣手續費與證交稅；官方股價未還原，除息日會少算股息。</div>`;
  $("#main").innerHTML = html;
}

// ---------- K 線抽屜 ----------
async function openKline(code) {
  const d = $("#drawer"); d.hidden = false;
  d.innerHTML = `<button class="icon-btn close" aria-label="關閉">✕</button><p>載入中…</p>`;
  $(".close", d).onclick = closeDrawer;
  let h;
  try { h = await getJSON(`data/hist/${code}.json`); }
  catch { d.innerHTML = `<button class="icon-btn close">✕</button><h3>${esc(code)}</h3><p>這檔還沒有K線資料。K線只產生給通知清單裡的股票和當天進場區的股票；剛加入的股票要等下一次排程。</p>`; $(".close", d).onclick = closeDrawer; return; }
  d.innerHTML = `<button class="icon-btn close" aria-label="關閉">✕</button><h3>${esc(h.name)} ${esc(code)}</h3>` +
    `<div class="sub" style="margin:0 0 8px">近 ${Math.min(h.bars.length, 120)} 個交易日｜灰20MA、藍50MA、橘100MA、紫200MA｜▲進場 ▼出場</div>${klineSVG(h)}` +
    `<h3 style="margin-top:16px;font-size:15px">三大法人買賣超（張）</h3>${instHTML(h)}`;
  $(".close", d).onclick = closeDrawer;
}

function klineSVG(h) {
  const n = Math.min(h.bars.length, 120), bars = h.bars.slice(-n), ma = h.ma.slice(-n);
  const W = 680, H = 300, P = 40;
  const vals = bars.flatMap(b => [b[2], b[3]]).concat(ma.flat()).filter(v => v != null);
  const lo = Math.min(...vals), hi = Math.max(...vals);
  const x = i => P + (i + 0.5) * (W - P - 8) / n, y = v => 8 + (hi - v) / (hi - lo || 1) * (H - 30);
  const bw = Math.max(1.5, (W - P - 8) / n * 0.6);
  let s = `<svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="K線圖">`;
  for (let k = 0; k <= 4; k++) { const v = lo + (hi - lo) * k / 4; s += `<line x1="${P}" x2="${W}" y1="${y(v)}" y2="${y(v)}" stroke="#eee"/><text x="2" y="${y(v) + 3}">${v.toFixed(1)}</text>`; }
  bars.forEach((b, i) => {
    const [, o, hh, l, c] = b, up = c >= (o ?? c), col = up ? "#d6262b" : "#139a43";
    s += `<line x1="${x(i)}" x2="${x(i)}" y1="${y(hh ?? c)}" y2="${y(l ?? c)}" stroke="${col}"/>`;
    const top = y(Math.max(o ?? c, c)), bot = y(Math.min(o ?? c, c));
    s += `<rect x="${x(i) - bw / 2}" y="${top}" width="${bw}" height="${Math.max(1, bot - top)}" fill="${col}"/>`;
  });
  ["#9a9a9a", "#1f5fd1", "#e08a00", "#7a3fd1"].forEach((col, j) => {
    const pts = ma.map((m, i) => m[j] == null ? null : `${x(i)},${y(m[j])}`).filter(Boolean).join(" ");
    if (pts) s += `<polyline points="${pts}" fill="none" stroke="${col}" stroke-width="1.3"/>`;
  });
  const idx = Object.fromEntries(bars.map((b, i) => [b[0], i]));
  (h.sig || []).forEach(([d, t]) => { if (!(d in idx)) return; const i = idx[d], b = bars[i];
    s += t === "entry" ? `<text x="${x(i) - 4}" y="${y(b[3] ?? b[4]) + 14}" style="fill:#d6262b;font-size:12px">▲</text>` : `<text x="${x(i) - 4}" y="${y(b[2] ?? b[4]) - 4}" style="fill:#139a43;font-size:12px">▼</text>`; });
  s += `<text x="${P}" y="${H - 4}">${ymd(bars[0][0])}</text><text x="${W - 70}" y="${H - 4}">${ymd(bars[n - 1][0])}</text></svg>`;
  return s;
}

function instHTML(h) {
  if (!h.inst || !h.inst.length) return `<p class="sub">未提供</p>`;
  return `<table><thead><tr><th class="l">日期</th><th>外資</th><th>投信</th><th>自營商</th><th>合計</th></tr></thead><tbody>` +
    h.inst.slice(-10).reverse().map(r => { const t = r[1] + r[2] + r[3];
      return `<tr><td class="l">${ymd(r[0])}</td><td class="${cls(r[1])}">${fmt(r[1], 0)}</td><td class="${cls(r[2])}">${fmt(r[2], 0)}</td><td class="${cls(r[3])}">${fmt(r[3], 0)}</td><td class="${cls(t)}">${fmt(t, 0)}</td></tr>`; }).join("") + `</tbody></table>`;
}

function closeDrawer() { const d = $("#drawer"); d.hidden = true; d.innerHTML = ""; }

// ---------- 說明、提示 ----------
function showHelp() {
  const m = S.market || {};
  const sig = S.signals && S.signals.recent && S.signals.recent.length ?
    S.signals.recent.slice(-8).reverse().map(x => `<li>${ymd(x.date)}　${esc(x.name)}(${esc(x.code)})　${x.type === "entry" ? "新進場" : "新出場"}　收盤 ${fmt(x.close)}</li>`).join("") : "<li>還沒有紀錄</li>";
  const md = $("#modal"); md.hidden = false;
  md.innerHTML = `<div class="box" role="dialog" aria-label="說明"><h2>說明</h2>
  <h3>正序波段策略</h3><ul><li>正序：20MA > 50MA > 100MA > 200MA（收盤價簡單移動平均）。</li><li>進場：正序且收盤站上20MA；出場：收盤跌破50MA。</li><li>訊號用收盤確認，隔天開盤執行。開盤高於最高可追價（訊號日20MA×1.08）就跳過，等回測。</li><li>不抄底、不放空。工具不會下單。</li></ul>
  <h3>標籤</h3><ul><li>出場：收盤 < 50MA。</li><li>進場區：正序且收盤 > 20MA；乖離 > 8% 會加註「等回測」。</li><li>等待：正序，收盤介於50MA與20MA之間。</li><li>尚未正序：其他情況，禁止進場。</li></ul>
  <h3>通知</h3><p>每天收盤後排程跑一次，只有通知清單出現「新進場」或「新出場」才通知。新進場的定義是策略上空手時第一次符合條件；之後到跌破50MA前，收盤在20MA上下來回都不會再通知。出場訊號只在有持有時才需要執行。</p>
  <h3>最近訊號</h3><ul>${sig}</ul>
  <h3>資料來源</h3><ul><li>臺灣證券交易所、證券櫃檯買賣中心每日收盤行情與三大法人買賣超；集保結算所股權分散表（每週，第一週未提供週變化）。</li><li>價格不還原權息，近200日有除權息的股票會加註均線可能失真。</li><li>資料日期 ${ymd(m.data_date)}；涵蓋率 ${m.coverage ? `${m.coverage.with200}／${m.coverage.common}（${m.coverage.pct}%）` : "未提供"}。</li></ul>
  <p class="sub">風險提醒：此策略沒有停損，最大虧損是進場到跌破50MA的距離，跳空時更大；清單多為電子股，訊號常同時出現。以上非投資建議。</p>
  <div style="text-align:right;margin-top:12px"><button class="btn" id="closeHelp">關閉</button></div></div>`;
  $("#closeHelp").onclick = closeModal;
  md.onclick = e => { if (e.target === md) closeModal(); };
}
function closeModal() { const md = $("#modal"); md.hidden = true; md.innerHTML = ""; }

let toastTimer;
function toast(msg, actLabel, act) {
  const t = $("#toast"); t.hidden = false;
  t.innerHTML = `<span>${esc(msg)}</span>` + (actLabel ? `<button id="toastAct">${esc(actLabel)}</button>` : "");
  if (actLabel) $("#toastAct").onclick = () => { t.hidden = true; act(); };
  clearTimeout(toastTimer); toastTimer = setTimeout(() => { t.hidden = true; }, actLabel ? 8000 : 3500);
}

init();
