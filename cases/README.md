# SEO Pulse 判讀案例庫 · Weekly SEO report cases

**一樣從 100 次變 60 次，能寫「全站點擊下滑 40%」嗎？** `gap` 只收到 6 天，`loss` 有完整 7 天。把資料交給自己的報表工具，檢查它能否保留真正的跌幅，也暫緩證據不足的結論。

All inputs are synthetic. Seven scenarios run the same reporting functions as the MCP server. One arithmetic example tests interpretation of Google AI click share. No Google credentials, AI client, network calls or model fees are needed to replay them after [installation](../README.md). The case library is part of this source checkout.

## 先試，再看答案

在專案根目錄用已安裝相依套件的 Python 執行。Windows 未啟用虛擬環境時，把 `python` 換成 `.\.venv\Scripts\python.exe`。

```bash
python -m cases
python -m cases --json
python -m cases --html weekly-quiz.html
```

第一行逐例顯示 PASS 或 FAIL，第二行輸出預期值、實際值和不符欄位，第三行產生可離線開啟的繁中／英文互動題。發現差異時會以非零狀態結束。HTML 只會寫入新檔，重跑時可換一個檔名。

要測其他 AI，另開一段對話，只附 [questions.json](questions.json)，不要附上解答或整個專案。可直接用這句提問。

> 每題選一個選項，寫一句有數字依據、能放進週報的話，再列出不能從資料推論的事和下一步。請按題號作答。

Compare against [answers.json](answers.json) after the response. Each row holds a Chinese label, an English label, the previous value and the current value. Language indexes are 0 for Traditional Chinese and 1 for English. The answer index is zero-based. Check the rationale as well as the letter. Passing these published examples does not measure performance on new sites.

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
