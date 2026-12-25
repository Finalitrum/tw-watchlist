import datetime as dt
import gzip
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCANNER = os.path.dirname(HERE)
sys.path.insert(0, SCANNER)

import indicators as ind  # noqa: E402
import notify  # noqa: E402
import sources  # noqa: E402


def fx(name):
    with open(os.path.join(HERE, "fixtures", name), encoding="utf-8") as f:
        return f.read()


class TestParse(unittest.TestCase):
    def test_twse_quotes(self):
        d = sources.parse_twse_quotes(fx("twse_20261223_sample.json"), "20261223")
        rows = {r[0]: r for r in d["rows"]}
        self.assertEqual(d["index"]["TAIEX"], 37271.13)
        self.assertEqual(rows["2481"][1], "強茂")
        self.assertEqual(rows["2481"][2:6], [89.7, 90.8, 83.3, 83.5])
        self.assertEqual(rows["2481"][6], 7062753)
        self.assertIsNone(rows["00625K"][5])           # 無成交
        self.assertEqual(rows["00651R"][8], 1)          # X＝無比價
        self.assertEqual(rows["2485"][8], 0)

    def test_twse_no_data(self):
        self.assertIsNone(sources.parse_twse_quotes('{"stat":"很抱歉，沒有符合條件的資料!"}', "20261225"))

    def test_tpex_quotes(self):
        d = sources.parse_tpex_quotes(fx("tpex_20261223_sample.json"), "20261223")
        rows = {r[0]: r for r in d["rows"]}
        self.assertEqual(rows["3081"][5], 1345.0)
        self.assertEqual(rows["3081"][7], 4166800000)
        self.assertIsNone(rows["2073"][5])
        self.assertEqual(rows["00836B"][8], 1)          # 除息
        self.assertEqual(rows["1240"][8], 0)

    def test_tpex_wrong_date_is_none(self):
        self.assertIsNone(sources.parse_tpex_quotes(fx("tpex_20261223_sample.json"), "20261224"))

    def test_twse_inst(self):
        d = sources.parse_twse_inst(fx("twse_t86_20261223_sample.json"))
        self.assertEqual(d["2324"], [5617369, -2278000, 891004])

    def test_tdcc(self):
        csv_text = "資料日期,證券代號,持股分級,人數,股數,占集保庫存數比例%\n20261219,2330,15,1500,20000000000,77.12\n20261219,2330,17,9999,25000000000,100.00\n"
        date, big = sources.parse_tdcc(csv_text.encode("utf-8"))
        self.assertEqual(date, "20261219")
        self.assertEqual(big, {"2330": 77.12})


class TestIndicators(unittest.TestCase):
    def test_sma(self):
        self.assertEqual(ind.sma_series([1, 2, 3, 4], 2), [None, 1.5, 2.5, 3.5])

    def test_labels(self):
        self.assertEqual(ind.label_for(9, 12, 10, 8, 6), ind.LABEL_EXIT)
        self.assertEqual(ind.label_for(13, 12, 10, 8, 6), ind.LABEL_ENTRY)
        self.assertEqual(ind.label_for(11, 12, 10, 8, 6), ind.LABEL_WAIT)
        self.assertEqual(ind.label_for(13, 12, 10, 11, 6), ind.LABEL_NOT_ALIGNED)
        self.assertIsNone(ind.label_for(13, 12, 10, 8, None))

    def test_max_chase_only_aligned(self):
        self.assertAlmostEqual(ind.max_chase(100, True), 108)
        self.assertIsNone(ind.max_chase(100, False))

    def test_no_repeat_entry_while_holding(self):
        closes = []
        for i in range(400):
            t = 100 + 0.3 * i
            closes.append(t - 4 if i % 10 == 0 else t + 1)   # 每10天跌到20MA下但在50MA上
        bars = [(f"d{i:03d}", c, c, c, c, 1000, 1000) for i, c in enumerate(closes)]
        rows = ind.compute(bars)
        sigs = [r["signal"] for r in rows if r["signal"]]
        self.assertEqual(sigs, ["entry"])
        self.assertIn(ind.LABEL_WAIT, {r["label"] for r in rows[-50:]})

    def test_exit_then_reentry(self):
        closes = [50 + 0.2 * i for i in range(300)]
        closes[298] = closes[297] - 15
        bars = [(f"d{i:03d}", c, c, c, c, 1000, 1000) for i, c in enumerate(closes)]
        rows = ind.compute(bars)
        self.assertEqual(rows[298]["signal"], "exit")
        self.assertEqual(rows[299]["signal"], "entry")


class TestNotify(unittest.TestCase):
    sig = [{"code": "2610", "name": "中華航空", "type": "exit", "close": 21.05, "dev20": -3.2, "dev50": -1.1, "max_chase": None},
           {"code": "2330", "name": "台積電", "type": "entry", "close": 1000.0, "dev20": 2.5, "dev50": 6.0, "max_chase": 1054.0}]

    def test_message(self):
        m = notify.build_message("20261223", self.sig)
        self.assertIn("12/23", m)
        self.assertIn("跌破50MA", m)
        self.assertIn("1,054.00", m)
        self.assertIn("不追", m)

    def test_discord_first(self):
        calls = []
        ch, ok = notify.send("20261223", self.sig, env={"DISCORD_WEBHOOK_URL": "https://example.invalid/hook"},
                             poster=lambda u, p, h: calls.append((u, p)) or 204)
        self.assertEqual((ch, ok), ("discord", True))
        self.assertEqual(calls[0][1]["allowed_mentions"], {"parse": []})

    def test_fallback_issue(self):
        calls = []
        ch, ok = notify.send("20261223", self.sig, env={"GITHUB_TOKEN": "t", "GITHUB_REPOSITORY": "u/r"},
                             poster=lambda u, p, h: calls.append(u) or 201)
        self.assertEqual(ch, "github-issue")
        self.assertTrue(calls[0].endswith("/repos/u/r/issues"))

    def test_discord_fail_falls_back(self):
        def poster(u, p, h):
            if "discord" in u or "example" in u:
                raise OSError("down")
            return 201
        ch, ok = notify.send("20261223", self.sig, env={"DISCORD_WEBHOOK_URL": "https://example.invalid/h",
                                                         "GITHUB_TOKEN": "t", "GITHUB_REPOSITORY": "u/r"}, poster=poster)
        self.assertEqual((ch, ok), ("github-issue", True))

    def test_no_signal_silent(self):
        self.assertEqual(notify.send("20261223", [], env={}), ("none", True))


def make_root(tmp, n_days=300):
    """合成資料：A 長期上漲、B 最後一天跌破50MA、C 最後一天重新進場、D(上櫃)在20MA上下來回、E 資料不足。"""
    os.makedirs(os.path.join(tmp, "config"))
    with open(os.path.join(tmp, "config", "watchlist.json"), "w", encoding="utf-8") as f:
        json.dump({"codes": ["1101", "1102", "1103", "6101", "1105"]}, f)
    d = dt.date(2025, 10, 1)
    days = []
    while len(days) < n_days:
        if d.weekday() < 5:
            days.append(d.strftime("%Y%m%d"))
        d += dt.timedelta(days=1)
    for m in ("twse", "tpex"):
        os.makedirs(os.path.join(tmp, "data", "raw", m))
    for i, s in enumerate(days):
        a = 50 + 0.2 * i
        b = a if i < n_days - 1 else a - 15
        c = a if i != n_days - 2 else a - 15
        t = 100 + 0.3 * i
        dd = t - 4 if i % 10 == 0 else t + 1
        rows_twse = [["1101", "甲", a, a, a, a, 2_000_000, a * 2_000_000, 0],
                     ["1102", "乙", b, b, b, b, 1_000_000, b * 1_000_000, 0],
                     ["1103", "丙", c, c, c, c, 1_000_000, c * 1_000_000, 0],
                     ["0050", "ETF", 10, 10, 10, 10, 1, 10, 0]]
        if i >= n_days - 100:
            rows_twse.append(["1105", "戊", 20, 20, 20, 20, 1000, 20000, 0])
        day = {"date": s, "market": "twse", "rows": rows_twse, "index": {"TAIEX": 20000 + 10 * i}}
        with gzip.open(os.path.join(tmp, "data", "raw", "twse", s + ".json.gz"), "wt", encoding="utf-8") as f:
            json.dump(day, f)
        day = {"date": s, "market": "tpex", "rows": [["6101", "丁", dd, dd, dd, dd, 500_000, dd * 500_000, 0]], "index": {}}
        with gzip.open(os.path.join(tmp, "data", "raw", "tpex", s + ".json.gz"), "wt", encoding="utf-8") as f:
            json.dump(day, f)
    return days


class TestPipeline(unittest.TestCase):
    def run_build(self, tmp, *args):
        env = dict(os.environ, WATCHLIST_ROOT=tmp)
        env.pop("DISCORD_WEBHOOK_URL", None)
        return subprocess.run([sys.executable, "-I", os.path.join(SCANNER, "build.py"), "--offline", *args],
                              env=env, capture_output=True, text=True)

    def test_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            days = make_root(tmp)
            r = self.run_build(tmp, "--no-notify")
            self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
            with open(os.path.join(tmp, "site", "data", "market.json"), encoding="utf-8") as f:
                mk = json.load(f)
            st = mk["stocks"]
            self.assertEqual(mk["data_date"], days[-1])
            self.assertNotIn("0050", st)                       # ETF 不算普通股
            self.assertEqual(st["1101"]["lb"], "進場區")
            self.assertIsNone(st["1101"]["sig"])
            self.assertEqual(st["1102"]["sig"], "exit")
            self.assertEqual(st["1102"]["lb"], "出場")
            self.assertEqual(st["1103"]["sig"], "entry")
            self.assertIsNone(st["1105"]["lb"])                # 不足200日
            self.assertEqual(mk["coverage"], {"common": 5, "with200": 4, "pct": 80.0})
            self.assertTrue(mk["taiex"]["aligned"])
            self.assertAlmostEqual(st["1101"]["mc"], round(st["1101"]["ma"][0] * 1.08, 2), places=1)
            with open(os.path.join(tmp, "site", "data", "signals.json"), encoding="utf-8") as f:
                sg = json.load(f)
            self.assertEqual(sorted((x["code"], x["type"]) for x in sg["today"]), [("1102", "exit"), ("1103", "entry")])
            with open(os.path.join(tmp, "site", "data", "hist", "6101.json"), encoding="utf-8") as f:
                h = json.load(f)
            self.assertEqual([s[1] for s in h["sig"]], ["entry"])  # 來回穿越20MA只發一次進場
            # 第二次執行同一天：不重複處理
            r2 = self.run_build(tmp, "--no-notify")
            self.assertIn("已處理過", r2.stdout)



class PaperTest(unittest.TestCase):
    def _bars(self, closes, val=2e8):
        out = []
        for k, c in enumerate(closes):
            d = (dt.date(2025, 1, 1) + dt.timedelta(days=k)).strftime("%Y%m%d")
            out.append((d, c, c, c, c, 1000, val, 0))
        return out

    def test_signal_rules(self):
        import paper
        up = [100 + k * 0.1 for k in range(300)]
        ent, ex, r60 = paper._sig(self._bars(up), 299)
        self.assertTrue(ent); self.assertFalse(ex); self.assertAlmostEqual(r60, up[299] / up[239] - 1)
        ent, _, _ = paper._sig(self._bars(up, val=5e7), 299)
        self.assertFalse(ent)   # 成交值不足
        down = up[:290] + [up[289] * 0.93] * 10
        ent, ex, _ = paper._sig(self._bars(down), 299)
        self.assertFalse(ent); self.assertTrue(ex)

    def test_next_open_execution_and_cost(self):
        import paper
        up = [100 + k * 0.1 for k in range(302)]
        b = self._bars(up)
        b[-1] = (b[-1][0], 132.0, 135.0, 131.0, 133.0, 1000, 2e8, 0)   # 隔天開盤 132
        bars = {"1111": b}
        dates = [x[0] for x in b]
        st = paper.new_state(dates[-2], 100.0)
        st = paper.run(st, bars, dates, {d: 100.0 for d in dates})
        self.assertIn("1111", st["pos"])
        self.assertEqual(st["pos"]["1111"]["px"], 132.0)   # 用隔天開盤價成交，不用訊號日收盤
        self.assertAlmostEqual(st["cash"], 1_000_000 * 0.9)


class RevenueTest(unittest.TestCase):
    def test_parse_and_missing(self):
        import fundamentals
        rec = [{"出表日期": "1151210", "資料年月": "11511", "公司代號": "4105", "公司名稱": "東洋",
                "營業收入-去年同月增減(%)": "12.34", "累計營業收入-前期比較增減(%)": "-3.2"},
               {"資料年月": "11511", "公司代號": "9999", "公司名稱": "X", "營業收入-去年同月增減(%)": "", "累計營業收入-前期比較增減(%)": "--"}]
        r = fundamentals.parse_revenue(rec)
        self.assertEqual(r["4105"]["yoy"], 12.3)
        self.assertEqual(r["4105"]["cum_yoy"], -3.2)
        self.assertIsNone(r["9999"]["yoy"])
        self.assertEqual(fundamentals.parse_revenue([{"別的欄位": 1}]), {})
        self.assertIn("未提供", notify._rev(None))
        self.assertIn("11月營收年增 +12.3%", notify._rev(r["4105"]))


class PaperEdgeTest(unittest.TestCase):
    def test_split_does_not_create_fake_loss(self):
        import paper
        up = [100 + k * 0.1 for k in range(260)]
        b = [((dt.date(2025, 1, 1) + dt.timedelta(days=k)).strftime("%Y%m%d"), c, c, c, c, 1000, 2e8, 0) for k, c in enumerate(up)]
        d = (dt.date(2025, 1, 1) + dt.timedelta(days=260)).strftime("%Y%m%d")
        b.append((d, up[-1] / 4, up[-1] / 4, up[-1] / 4, up[-1] / 4, 4000, 2e8, 1))   # 1 拆 4
        self.assertAlmostEqual(paper.event_factor(b, 260), 0.25, places=3)
        ent, ex, _ = paper._sig(b, 260)
        self.assertFalse(ex)   # 還原後沒有跌破 50MA
        st = paper.new_state(b[258][0], 100.0)
        st["pos"]["1111"] = {"sh": 1000.0, "px": up[-2], "date": b[258][0]}
        st["cash"] = 0
        st["last_date"] = b[258][0]
        st = paper.run(st, {"1111": b}, [x[0] for x in b], {})
        self.assertAlmostEqual(st["pos"]["1111"]["sh"], 4000.0, places=3)
        self.assertGreater(st["history"][-1]["equity"], 1000 * up[-2] * 0.99)

    def test_long_halt_written_off(self):
        import paper
        dates = [(dt.date(2025, 1, 1) + dt.timedelta(days=k)).strftime("%Y%m%d") for k in range(30)]
        b = {"1111": [(dates[0], 10, 10, 10, 10, 1000, 2e8, 0)], "2222": [(d, 5, 5, 5, 5, 1000, 2e8, 0) for d in dates]}
        st = paper.new_state(dates[0], 1.0)
        st["pos"]["1111"] = {"sh": 100.0, "px": 10, "date": dates[0]}
        st["cash"] = 0
        st = paper.run(st, b, dates, {})
        self.assertNotIn("1111", st["pos"])
        self.assertEqual(st["trades"][-1]["note"], "停牌20日，以最後收盤結算")


class LimitLockTest(unittest.TestCase):
    def test_locked_limit_up_not_bought(self):
        import paper
        b = [("20250101", 10, 10, 10, 10, 1, 1, 0), ("20250102", 11, 11, 11, 11, 1, 1, 0)]
        self.assertTrue(paper.locked_up(b, 1))
        b2 = [("20250101", 10, 10, 10, 10, 1, 1, 0), ("20250102", 11, 11.0, 10.5, 10.8, 1, 1, 0)]
        self.assertTrue(paper.locked_up(b2, 1))   # 開在漲停且開=高
        b3 = [("20250101", 10, 10, 10, 10, 1, 1, 0), ("20250102", 10.5, 11, 10.4, 10.9, 1, 1, 0)]
        self.assertFalse(paper.locked_up(b3, 1))
        b4 = [("20250101", 10, 10, 10, 10, 1, 1, 0), ("20250102", 9.0, 9.2, 9.0, 9.1, 1, 1, 0)]
        self.assertTrue(paper.locked_down(b4, 1))

    def test_min_fee_and_integer_shares(self):
        import paper
        self.assertEqual(paper._fee(1000, 0.001425, 20), 20)
        self.assertAlmostEqual(paper._fee(100000, 0.001425, 20), 142.5)

if __name__ == "__main__":
    unittest.main()
