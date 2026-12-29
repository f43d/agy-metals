# 黃金與白銀深度研究報告藍圖與 NotebookLM 規範（`metals-report-blueprint.md`）

> 每一份 `workspace/<SLUG>/report_zh_v1.md` 均須遵循以下 8 章標準架構（`XAU_vs_XAG` 聯動對比模式於各章以並排對比表＋金銀比 GSR 專節展開），嚴禁目標價預測，確保讀者與 Google NotebookLM 可跨期、跨品種無縫對照。

---

## 一、標準 8 章結構（`report_zh_v1.md`）

### Front Matter + 核心結論區
- 完整 Front Matter（見 `metals-style-standard.md`）
- `> [!VERDICT]`：100 分順風總分與狀態等級、後 2022 雙機制判定、任何觸發的硬警告（特別是 `COT_CROWDING_GE_90` 與倉位支柱上限 `≤ 35`）、以及明確聲明「本報告嚴禁預測目標金價／銀價」。
- `[[kpi]]` 6 格儀表板：① 宏觀與結構順風總分（`/100`）、② 現貨參考價與 60D 波動率、③ 10Y TIPS 實質利率與 60D 相關性、④ CFTC COT 3Y/5Y 分位（PIT）、⑤ 上海 SGE 同日稅後價差與 COMEX 紙實物倍數、⑥ 金銀比 GSR 與現價／AISC P90 倍數。

### 第 1 章｜後 2022 雙機制偵測與三元宏觀歸因
- `> [!TLDR]` 本章一句話定位（市場此刻由「西方金融定價」還是「主權央行／上海實物定價」掌握邊際定價權）。
- 完整雙機制診斷表：`corr_60d(XAU, DFII10)`、`corr_120d(XAU, DFII10)`、`corr_60d(XAU, DXY)`、WGC 央行年購金噸數、上海 SGE 同日溢價、GLD/SLV 60D 噸位流向。
- **WGC GRAM 四因子 × 中文三元框架**（貨幣屬性／金融屬性／商品屬性）歸因對照表。

### 第 2 章｜宏觀機會成本：實質利率、美元與信用風險溢價（支柱一）
- 拆解 10Y TIPS 實質利率（`DFII10`）水位與 60D 變動、10Y 通膨預期（`T10YIE`）、聯邦基金利率（`DFF`）、美元指數（`DXY`）、`VIX` 與高收益債利差（`HY OAS`）。
- 若為白銀模式（`XAG`），特別區分「溫和風險避險」vs「極端 VIX 工業衰退衝擊」的雙面刃效應。
- `[[fig:fig1]]`（`height: 240`）：五大支柱順風得分對比圖（呈現各支柱得分、權重與 COT 硬上限標記）。

### 第 3 章｜主權央行需求與白銀工業結構赤字（支柱二）
- **黃金（XAU）**：拆解 WGC 央行淨購金節奏（對比 2022 前十年均值 ~473 噸）、主權儲備去美元化動能與礦產／再生金供給彈性（必註明 `structural_cache.json` 數據季度）。
- **白銀（XAG）**：拆解 Silver Institute 連續結構赤字（Moz）、工業總需求佔比（~59%）、光伏太陽能與 AI 數據中心用銀剛需、以及銅價（`HG=F`）工業脈衝驗證。
- **聯動模式（`XAU_vs_XAG`）**：並排對照「央行主權剛需」vs「光伏／工業結構赤字」的週期敏感度差異。

### 第 4 章｜嚴格 PIT CFTC Disaggregated COT 倉位與擁擠度分析（支柱三）
- 若觸發 `COT_CROWDING_GE_90`，**必須以 `> [!NEG]` 置頂呈現擁擠硬警告與支柱三上限 `≤ 35`**。
- 嚴格揭露 **週二統計日（`report_date`）→ 週五美東 15:30 發布日（`published_at`）** PIT 檢核狀態。
- **核心拆解表（借鏡 `gold-cot-lab`）**：Managed Money 淨倉、淨倉佔 OI 比例（`net_oi_pct`）、本週 `ΔNet` 拆解為 **`ΔLong` 與 `ΔShort`**、驅動類型判定（新增多頭 vs 空頭回補 vs 多頭獲利了結）、連續增減週數、3Y/5Y 滾動分位、26W/52W COT Index，以及嚴格 PIT 價格對齊的四象限背離判定。
- `[[fig:fig2]]`（`height: 240`）：COT 淨倉分位與 `ΔLong`／`ΔShort` 結構拆解圖。

### 第 5 章｜實物微觀結構：COMEX 庫存、GLD/SLV 噸位與上海 SGE 同日價差（支柱四）
- `[[cards]]` 紅黃綠燈檢核卡：COMEX Registered 庫存與佔比、紙實物覆蓋倍數（黃金 100 oz/口；白銀 5,000 oz/口）、GLD/SLV 30D/60D 噸位淨流向、上海 SGE 同日配對價差。
- **嚴格同日配對揭露（借鏡 `market-terminal`）**：明示 SGE（`Au99.99` 0% 增值稅；`Ag(T+D)` 同時呈報含稅與扣除中國 13% 增值稅後的實質價差）、COMEX 與 `CNY=X` 的共同配對日期與 20 日均值；若無同日配對，必寫「未核實（`unpaired_same_day_fx`）」，絕不補 0。
- `[[fig:fig3]]`（`height: 240`）：上海 SGE 同日稅後溢價／COMEX 實物結構圖。

### 第 6 章｜跨資產比值、金銀比（GSR）與 AISC 成本底線（支柱五）
- **金銀比（GSR）深度解析**：現行 GSR、3Y 均值、3Y 分位與 Z-Score；區分「均值回歸機遇」vs「工業衰退導致的高 GSR 陷阱」。
- 跨資產比值表：金銅比、金油比、金標普比、銀銅比。
- **AISC 成本曲線安全邊際**：現價 vs 全球中位 AISC 與 P90 AISC 倍數與緩衝百分比；白銀必附「全球約 72% 為銅／鉛／鋅／金礦伴生礦，原生銀礦 AISC 屬較軟底線」之關鍵提醒。
- `[[fig:fig4]]`（`height: 240`）：現價與 AISC 成本底線／跨資產比值結構圖。

### 第 7 章｜芝加哥盲測覆核與兩輪多空結構辯論
- **盲測 vs 最終對照**：對照 Phase 2A 遮蔽品種前的純數字初判（`blinded_verdict.md`）與讀完宏觀／實物微觀報告後的差異，檢驗是否存在敘事光環或情緒偏誤。
- **兩輪多空辯論精華**：正方（順風與結構支撐）vs 反方（COT 擁擠、實質利率反彈、工業衰退或伴生供給風險）與獨立風險經理裁決。

### 第 8 章｜配置角色定位與量化論點失效條件（Thesis Invalidation）
- 資產組合角色定位（防禦底倉 vs 彈性衛星；`XAU_vs_XAG` 模式附波動率調整相對傾斜建議，**零目標價**）。
- **3–5 條可量化論點失效條件**（例如：央行年度購金跌破 600 噸、上海金連續 20 日轉為負折價、COT 3Y 分位跌破或突破 90%、COMEX 註冊倉單大幅回補、白銀光伏銀耗技術替代加速導致結構赤字收斂至 `< 50 Moz`）。
- 下次覆核觸發清單（每週五 CFTC COT、季度 WGC *Gold Demand Trends*、年度 Silver Institute *World Silver Survey*、FOMC 利率決議）。

### 技術與審計附錄（`---` 分隔線後）
- $0 一手數據源、PIT 口徑與 `structural_cache.json` 數據季度清單（詳列任何 `null` 欄位與 `invalid_reason`）。
- **兩層審計降級聲明**：明示本報告採用「`check_metals_numbers.py` 確定性數值與禁測目標價閘門（容差 0.015）＋ 同廠異變體嚴格唯讀 `metals-auditor`（主編 Pro vs 審計 Flash，全新隔離 Context）」，非跨廠家交叉審計。
- 教育研究免責聲明（非投資建議，不構成目標價預測）。

---

## 二、Google NotebookLM 專用 Markdown 優化規範（由 `build_metals_report.py` 自動產出）

`output/<SLUG>_<簡稱>_<YYYY-MM>_<rating>_<score>分.md` 針對 **Google NotebookLM 跨期／跨品種提問與語音導讀（Audio Overview）** 自動套用：
1. **頂部結構化索引卡**：壓縮雙機制代碼、100 分順風總分、10Y TIPS 相關性、PIT COT 3Y/5Y 分位與 `ΔLong`/`ΔShort`、上海 SGE 同日稅後價差、COMEX 紙實物倍數、GSR、AISC P90 與硬警告。
2. **剝離排版指令並展開圖表純文字摘要**：移除 `[[kpi]]`、`[[cards]]`、`[[fig:figN]]`，將 `charts_zh_v1.json` 內所有數據轉為純文字摘要，讓 NotebookLM 精準讀取每張圖背後的數字。
3. **語義標題轉譯**：將呼叫框轉為清晰的繁體中文標題（`【本章重點】`、`【核心順風與機制結論】`、`【結構與擁擠紅燈警告】`）。
