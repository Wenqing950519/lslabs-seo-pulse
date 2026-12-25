# SEO Pulse 判讀案例庫 · Weekly SEO report cases

**一樣從 100 次變 60 次，能寫「全站點擊下滑 40%」嗎？** `gap` 只收到 6 天，`loss` 有完整 7 天。把資料交給自己的報表工具，檢查它能否保留真正的跌幅，也暫緩證據不足的結論。

All inputs are synthetic. Seven scenarios run the same reporting functions as the MCP server. One arithmetic example tests interpretation of Google AI click share. No Google credentials, AI client, network calls or model fees are needed to replay them after [installation](../README.md). The case library is part of this source checkout.

## 離線驗收

在專案根目錄以安裝好相依套件的 Python 執行。Windows 未啟用虛擬環境時，把 `python` 換成 `.\.venv\Scripts\python.exe`。

```bash
python -m cases
python -m cases --json
```

第一行顯示各案例是否通過及健檢的回覆底稿，第二行輸出完整預期值、實際值和差異。發現差異時以非零狀態結束。執行 `python -m pytest -q tests/test_public_cases.py tests/test_website_checkup.py` 可另外驗證回答是否交代來源、期間、資料限制和下一步。

要核對 AI 的最終措辭，將 [questions.json](questions.json) 單獨提供給 AI，請它按站主的原問題直接回答。再逐題對照 [answers.json](answers.json) 的結論、理由與下一步。請核對證據，無需逐字相同。這組測試只看模型如何解讀已提供的資料。要測實際選用工具的行為，請用 [README 的對話範例](../README.md) 連線後直接提問。

Each input row has Chinese and English labels followed by the previous and current values. Give the model only the questions file. Compare its replies with the separate reference answers. The offline runner checks the engine, not a model's final wording.

## 重跑結果應該怎麼看

| Case | 合成輸入 | 預期結論 |
|---|---|---|
| `detail` | 查詢與頁面明細 80 → 1，全站 100 → 100 | 全站持平。保留頁面 A3 診斷 |
| `gap` | 全站 100 → 60，10/18 沒回傳 | 保留 60，暫不報週跌幅或 A1、A2 |
| `restored` | 同站、同期間，模擬 10/18 補回 40 | 全站 100 → 100。這是重查的一種可能結果 |
| `loss` | 全站 100 → 60，日期齊全，前四週平均 100 | 兩個入口都回報 −40%，週報保留 A1 |
| `ga4` | 工作階段 280 → 140，本期有門檻旗標 | 兩邊均保留觀測值，暫不計算週變化，無法推論隱藏幾筆 |
| `zero` | 本週 7 天均明確回傳 0 次點擊 | 本週為零，週變化 −100%，保留 A1 |
| `empty` | 本週 7 天都沒回傳控制列 | 數值與變化均未知，避免把無資料當成零 |
| `ai-share` | 甲 50/1,000 → 100/1,000，乙 50/1,000 → 50/500 | 占比同樣翻倍，只有甲的 AI 點擊也翻倍。這題只驗算術，沒有串接新的 API |

[scenarios.json](scenarios.json) 是七個引擎測試的輸入與預期值。每個 `week` 由週一排到週日，`null` 表示未回傳，0 表示明確回傳零。以 2026-10-18 為結束日，本週為 10/12–18，上週為 10/05–11，之前四週各使用一次 `baseline_week`。GSC 以太平洋時間計日，GA4 使用 Asia/Taipei，資料只在各自來源內比較。

The runner uses in-memory inputs for `build_checkup` and `build_weekly_report`. It compares the resulting fields with independently specified expectations. The `alerts` list checks A1, A2, A3 and A10–A12 only. Other findings such as A5 may coexist. The AI example reads both pairs directly from the questions file. It cannot establish incremental traffic, conversions or causation.

## 貢獻反例 · Contributing

在 scenarios 檔加入可重跑的合成條件與獨立預期，附上「會寫錯的句子」和可支持的改寫。若是新的判讀題，將題目和答案分放兩檔，保留同一個 ID。加入一個相近但結論相反的對照，避免只驗證工具會拒答。再執行 `python -m cases` 和 `python -m pytest -q tests/test_public_cases.py`。

Use invented values and example.com only. Keep private reports, queries and tokens out of contributions. Include the source of the interpretation and a contrasting case. Contributions follow the [project MIT license](../LICENSE).

[站級總數與明細](https://developers.google.com/webmaster-tools/v1/how-tos/all-your-data) · [Google 搜尋的 AI 範圍](https://developers.google.com/webmaster-tools/v1/searchanalytics/query) · [GA4 的資料門檻](https://developers.google.com/analytics/devguides/reporting/data/v1/rest/v1beta/ResponseMetaData) · [產品判讀規則](../docs/rules.md)
