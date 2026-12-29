# agy-metals — 黃金與白銀雙機制宏觀與實物結構分析專項（Google Antigravity Native）

> 獨立於個股 DCF（`f43d/agy-zhangstock`、`f43d/agy-usstock`）與 ETF 載體適配度（`f43d/agy-etf`）之外，專為 **黃金（XAU）、白銀（XAG）及金銀比（GSR）聯動對比** 設計的零幻覺、嚴格 PIT、$0 免費一手數據分析框架（**Option C 雙機制架構**）。

---

## 核心特色

- **三種一句話觸發模式**：支援單獨深挖黃金（`分析黃金` / `分析 XAU`）、單獨深挖白銀（`分析白銀` / `分析 XAG`），以及黃金 vs 白銀＋金銀比聯動對決（`對比黃金白銀` / `黃金 vs 白銀`）。
- **WGC GRAM × 中文宏觀三元框架 × 2022 後雙機制自動偵測**：自動量測黃金與 10Y TIPS 實質利率 / DXY 滾動相關性，結合央行購金節奏、上海金（SGE Au99.99）溢價與 GLD 噸位流向，自動辨識市場處於「西方金融定價」、「主權／實物定價」或「雙機制過渡」。
- **純 stdlib 100 分「宏觀與結構順風指數」（零幻覺、零心算、禁測目標價）**：`scripts/verify_metals_metrics.py` 採用黃金／白銀差異化權重覆蓋五大支柱；嚴禁預測目標金價／銀價；COT 3Y 或 5Y 分位 `≥ 90%` 自動觸發擁擠硬警告與倉位支柱上限 `≤ 35`。
- **嚴格 PIT 與零補零鐵律**：
  - CFTC Disaggregated（`72hh-3qpy`，金 `088691`／銀 `084691`）嚴格區分週二統計日（`report_date`）與週五美東 15:30 發布日（`published_at`），並將週變動拆解為 `ΔLong` 與 `ΔShort`（借鏡 `ydsgangge-ux/gold-cot-lab`）。
  - 上海 SGE `Au99.99`／`Ag(T+D)` vs COMEX 價差強制**同日同步 USD/CNY 配對**（借鏡 `vladbondarenko97/market-terminal`），白銀同時呈報含稅價差與扣除中國 13% 增值稅後的實質價差。
  - 缺失或未對齊數據一律寫為 `null` ＋ `invalid_reason`，絕不補 `0`。
- **7 子代理協作 ＋ 芝加哥盲測 ＋ 兩層獨立審計**：經 `blind_metals_metrics.py` 盲測去偏、`check_metals_numbers.py` 確定性數值與禁測目標價閘門，以及嚴格唯讀 `metals-auditor` 複核。
- **繁體中文 4 格式交付（含 Google NotebookLM 專用 `.md`）**：沿用 v1.1 `theme.css` 與離線 `echarts.min.js`，產出 A4 機構級 PDF、自包含 ECharts HTML、Google NotebookLM 結構化 Markdown，以及 Git 追蹤的 `metals/<ASSET>/stance.md`。

---

## 快速上手（雲端或本地皆可跑）

### 方式 A：Antigravity 雲端（Remote Agents，推薦）

1. 在 Antigravity App（或瀏覽器打開 `antigravity.google.com`）掛載 `f43d/agy-metals`。
2. 雲端容器自動執行 `.agents/environment.json`（`scripts/setup_cloud_env.sh`），安裝 `uv`、`Noto Sans CJK TC` 字體、Chromium 與數據擷取套件。
3. **完全 $0 免金鑰即可執行**（FRED CSV、CFTC Public Socrata API、CME COMEX、SPDR GLD、iShares SLV、AkShare SGE、`yfinance`、`gold-api.com` 均免付費）；如持有免費 `FRED_API_KEY`，可選擇性在環境變數中設定以加速 FRED 查詢。

### 方式 B：一句話觸發全流程

- **單獨深挖黃金（Antigravity 全自動 Phase 0–5）**：
  > **分析黃金** 或 **分析 XAU**
- **單獨深挖白銀（Antigravity 全自動 Phase 0–5）**：
  > **分析白銀** 或 **分析 XAG**
- **黃金 vs 白銀 ＋ 金銀比（GSR）聯動對比**：
  > **對比黃金白銀** 或 **黃金 vs 白銀**
- **省額度雙環境拆分模式（Gemini Tasks ＋ Antigravity）**：
  1. 在 Gemini Tasks 輸入 **`Draft Metal XAU`**（或 `XAG` / `XAU_vs_XAG`）→ 執行 `DRAFT_SOP.md`（Phase 0–3 並推上 `draft/<SLUG>` 分支）。
  2. 回 Antigravity 輸入 **`Finalize Metal XAU`** → 執行 Phase 4 獨立審計與 Phase 5 四格式交付與 Google Drive 歸檔。

---

## 常用驗證與開發指令

```bash
# 1. 執行完整離線單元測試與整合測試
python3 -m unittest discover -s tests -v

# 2. 檢查 AI 規則同步
python3 scripts/check_rules_sync.py

# 3. 確定性 100 分順風引擎離線冒煙測試（黃金 / 白銀 / 金銀聯動）
python3 scripts/verify_metals_metrics.py --asset XAU --macro tests/fixtures/sample_macro.json --cot tests/fixtures/sample_cot_xau.json --physical tests/fixtures/sample_physical_xau.json --output /tmp/xau_verified.json
python3 scripts/verify_metals_metrics.py --asset XAG --macro tests/fixtures/sample_macro.json --cot tests/fixtures/sample_cot_xag.json --physical tests/fixtures/sample_physical_xag.json --output /tmp/xag_verified.json
python3 scripts/verify_metals_metrics.py --asset XAU_vs_XAG --macro tests/fixtures/sample_macro.json --cot tests/fixtures/sample_cot_xau.json --cot-silver tests/fixtures/sample_cot_xag.json --physical tests/fixtures/sample_physical_xau.json --physical-silver tests/fixtures/sample_physical_xag.json --output /tmp/pair_verified.json

# 4. 單資產數值閘門與 4 格式交付物渲染
python3 scripts/check_metals_numbers.py --asset XAU
python3 scripts/build_metals_report.py --asset XAU
```

---

## 免責聲明

本專項僅供宏觀經濟與商品微觀結構之教育研究用途，不構成任何投資建議、目標價預測或交易要約。
