# SEO Pulse 異常規則 A1–A14

本檔是 A1–A14 的現行說明正本，依 `seo_pulse_mcp/anomalies.py` 與 `seo_pulse_mcp/rules.py` 的實作整理。最初的來源 `growth/weekly-report-template.md` v0.1（2026-10-16）沒有收進此 repo；兩者不一致時以程式為準，並同步更新本檔。`tests/test_render.py` 會檢查下表的名稱與最低量和程式相同。

## 規則

「本週／上週」指 `weekly_report` 的兩個連續 7 天區間；「前四週平均」指本週之前四週（含上週）的每週平均。最低量未達時不列出該發現。「全站」數值只來自獨立 `gsc_site` 控制查詢，不由 query／page 明細加總代替。

| ID | 名稱 | 觸發條件 | 最低量 | 最低量計算對象 | 嚴重度 |
|---|---|---|---|---|---|
| A1 | 全站點擊下滑 | 全站 GSC 點擊比上週少 ≥30%，且比前四週平均少 ≥20%；任一期控制資料或 baseline 缺少時不評估 | 20 | 上週點擊 | high |
| A2 | 全站曝光下滑 | 全站 GSC 曝光比上週少 ≥30%，且比前四週平均少 ≥20%；任一期控制資料或 baseline 缺少時不評估 | 200 | 上週曝光 | high |
| A3 | 頁面點擊下滑 | 兩期均回傳同一頁面時，其明細點擊比上週少 ≥50% | 10 | 上週點擊 | medium |
| A4 | 查詢掉出前 10 名 | 查詢上週平均排名在前 10，本週大於 10 | 20 | 上週曝光 | medium |
| A5 | 前 10 名 CTR 偏低 | 本週排名在前 10，CTR 低於預期 CTR 的 50%（預期值見 `config/ctr_benchmarks.json`） | 100 | 本週曝光 | medium |
| A6 | 排名 11–20 的機會查詢 | 本週平均排名介於 11 與 20 | 50 | 本週曝光 | low |
| A7 | 查詢本期未回傳 | 上週有回傳的查詢本週未回傳；本期值與變化率未知，不代表曝光歸零 | 30 | 上週曝光 | medium |
| A8 | 本期新觀察查詢 | 本週回傳、上週與前四週明細皆未回傳；前期值未知，不代表首次獲得曝光；沒有 baseline 時不評估 | 20 | 本週曝光 | info |
| A9 | 非正式網址出現在搜尋結果 | GSC 網址的 scheme 或主機與 `SEO_PULSE_CANONICAL_ORIGIN` 不同（含 www 變體） | 1 | 該網址本週曝光 | medium |
| A10 | 自然搜尋 sessions 下滑 | GA4 Organic Search sessions 比上週少 ≥30% | 30 | 上週 sessions | high |
| A11 | 關鍵事件下滑 | GA4 關鍵事件比上週少 ≥40% | 5 | 上週關鍵事件 | high |
| A12 | AI 來源流量變化 | 兩期皆有 GA4 回傳資料時，AI 來源（chatgpt.com、perplexity.ai 等）sessions 從 0 出現，或增減 ≥50%；整期無 rows 不推定為 0 | 5 | 本週與上週較大者 | info |
| A13 | GSC 點擊與 GA4 自然搜尋落差 | 呼叫端明確設 `cross_source_comparable=True`、兩期控制資料存在，且 \|GSC 控制點擊 − GA4 Google 自然搜尋 sessions\| ÷ GSC 控制點擊 > 50%，兩者都需 ≥20；週報尚未核對範圍時不評估 | 20 | 兩者較小者 | low |
| A14 | 日期無回傳或零值（待查） | 本週某天 GSC 控制曝光或 GA4 sessions 未回傳或為 0，但前後一天均大於 0；只提示待查，不能判定資料缺漏或追蹤故障，區間頭尾不推定 | 0 | — | info |

門檻集中在 `rules.py` 的 `minimums` 與 `thresholds`，可用 `detect_anomalies(rules=...)` 覆寫。

## 排序與優先序

1. 有跨期可比較數值及 GSC 資料時，分數 = 權重 ×（log10(1 + 影響量) + 1）× 信心。權重：high 3、medium 2、low 1、info 0.5。缺少比較值或 GSC 資料時，分數為 0。
2. `traffic_impact` 是 GSC 點擊差的絕對值；兩週都沒有點擊時改用曝光差的絕對值 ÷ 10。頁面／查詢規則取對應明細，站級與 GA4 規則取控制資料。GA4 規則沿用此值作排序代理，不代表 GA4 影響量或歸因。缺少比較用 GSC 資料時以 0 排序，不代表實際影響為零。
3. `confidence` 依最低量計算對象：≥ 3 倍最低量為 1.0，≥ 1.5 倍為 0.8，其餘 0.6。這是流量門檻啟發值，不是統計信賴程度或因果確信。
4. 排序時 A9 一律置頂，其餘依分數由高到低。A7、A8、A9 與 A14 無跨期差值，分數為 0；A9 仍依規則置頂。
5. 優先序：A9，以及排名前 2 且嚴重度為 high 者為 **P0**；A5、A6、A8、A12、A14 與嚴重度 low 者為 **P2**；其餘為 **P1**。A14 永遠是待查觀察，不自動升為技術故障。

## 資料前提

- `weekly_report` 與 `website_checkup` 對相同期間的全站資料使用同一標準。GSC 依選定日期逐天核對獨立控制列。任一期完全無列為 `insufficient_data`，兩期有值但日期不足為 `limited`。兩者都保留觀測值，暫停全站變化率與 A1–A4 的跨期判斷。A5、A6 只列本期觀察，A14 仍可提示日期中斷。未回傳日不推定為零。
- 兩週各有完整 7 天時可比較兩期，基期為零的指標仍不算變化率。若前 28 天控制列未齊，週報的 `baseline_weekly_avg` 為 `null`，A1、A2 列入未評估。查看 `data_scope.gsc` 的 `returned_days`、`missing_dates` 與 `baseline_days` 可核對涵蓋範圍。單獨使用 `detect_anomalies` 時由呼叫端確認期間是否完整。
- 兩個入口都依 GA4 有效主機列、品質與時區判斷能否比較，真站不要求每天都有事件。內建 GA4 示範若超出樣本日期，僅列觀測值。週報可從 `data_scope.ga4.status` 與 `periods_comparable` 判讀。
- `gsc` 只放同一層級的每日 query／page 診斷明細；`gsc_site` 放獨立按日取得、無 query／page 欄位的 property 控制列，不可混放。`baseline.gsc_site` 為前四週每週平均。明細可能因匿名查詢或回傳限制而少於控制值，不能冒稱全站總量。[GSC 全量資料限制](https://developers.google.com/webmaster-tools/v1/how-tos/all-your-data)
- 沒有回傳列保留未知值，不補為 0。A7 的本期與 A8 的前期為 `None`，變化率也為 `None`；A14 區分明確回傳 0 與未回傳的 `None`。明細發現標示 `scope=returned_details`，不能由少列推論整站故障。[Search Analytics 查詢說明](https://developers.google.com/webmaster-tools/v1/searchanalytics/query)
- GA4 先依 `SEO_PULSE_PRODUCTION_HOSTS` 白名單清理，localhost、127.0.0.1 與 `SEO_PULSE_EXCLUDE_HOSTS` 一律排除。A10–A13 與 GA4 A14 需兩期 `data_quality.ga4_evaluable=True` 且 `time_zone` 均已知相同，或由呼叫端以兩期頂層 `ga4_evaluable=True` 明確確認可評估；完全未提供品質資料視為未知。任何頂層／內層 false，或已提供但未知／不一致的時區，都會停止評估，不能用頂層 true 覆蓋。A10–A12 另要求兩期均有清理後 rows。時區、抽樣、閾值等品質依 API metadata 判讀。[GA4 ResponseMetaData](https://developers.google.com/analytics/devguides/reporting/data/v1/rest/v1beta/ResponseMetaData)
- A13 的明確 opt-in 表示呼叫端已核對期間、時區、網站範圍；GSC 點擊與 GA4 sessions 仍是不同指標，差異不是資料錯誤或因果結論。週報未完成此核對時列為未評估。
- 缺少資料或品質限制的規則列在 `weekly_report` 的 `not_evaluated`，週報不可宣稱已檢查。
