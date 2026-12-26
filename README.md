# LS-Labs SEO Pulse

**把 SEO Pulse 接到你的 AI，直接問「這週 Google 搜尋帶來的點擊變少了嗎？」** AI 會查詢你授權的網站，告訴你哪些變化可以確認、依據是什麼，以及接下來先查哪裡。想看完整週報，在同一段對話接著問就好。

SEO Pulse 是開源、可自建的唯讀 MCP 伺服器。它向 AI 提供 Google Search Console（GSC）和 Google Analytics 4（GA4）工具、[14 條判讀規則](docs/rules.md)與回覆指引。安裝 MCP 即可使用，不必另裝 Skill 或開啟網站。資料查詢與計算在伺服器完成，AI 負責按問題整理答案。

**Ask your AI about search clicks, traffic sources or key events.** This self-hosted, read-only MCP server checks the evidence and returns an answer with dates, metrics, limits and a next step. Ask for a full weekly report in the same conversation. Start with the offline sample, then connect a site you control.

## 裝好後可以直接問什麼

> **你**　用示範資料看一下，Google 搜尋點擊有變少嗎？
>
> **AI**　【示範資料】Google 搜尋點擊比前一週減少 60%。
>
> Search Console 顯示，example.com 在 2026-09-28 至 10-04 有 70 次點擊，10-05 至 10-11 有 28 次。先比對兩週的頁面和搜尋詞，找出哪些頁面曝光減少，哪些曝光仍在但點擊變少。

如果接著問「改查截至 10 月 12 日的那一週呢？」，這次只回傳 6 天。AI 應說明兩週分別觀測到 64、24 次，10 月 12 日沒有回傳資料，暫時無法判斷整週跌幅。

也可以直接問「哪個管道的造訪次數變動最大？」、「重要事件變少，能判斷訂單也變少嗎？」或「請給我截至 10 月 11 日的繁中週報，列出下週最該查的事」。範例數字來自內建合成資料，實際措辭由 AI 決定。

## 0.5.0 如何決定先查哪裡

AI 收到站主的單一問題時，優先呼叫 `website_checkup`，把使用者指定的最後一天原樣傳入 `end_date`。例如「這週可以報點擊下降嗎？」只需查 `search`。就算提問提到週報，只想拿到一句話也走這個流程。

| 想確認的事 | 先查什麼 | 判斷依據 |
|---|---|---|
| 點擊跌幅能放進週報嗎？ | `search` | 先對照兩期日期。缺日先查回傳範圍，保留原截止日 |
| 兩期都完整，點擊掉在哪裡？ | `search` | 點擊與曝光都下降，先找曝光減少的頁面並核對排名。曝光沒少，先查點閱率。全站指標本身不能證明起因 |
| Google 自然流量下降，訂單也變少嗎？ | `google_outcomes` | 只看 GA4 正式主機的 Google 自然搜尋來源。核對關鍵事件、每百次工作階段事件數，再查購買定義與後台訂單 |
| 各管道或全部重要動作如何變化？ | `traffic` 或 `actions` | 查 GA4 的工作階段或關鍵事件，留意正式主機與資料品質 |

`decision` 提供 `priority`、`end_date`、`days_per_period` 與 `can_compare`。AI 須核對工具的截止日與問題一致，再依 `answer` 和 `next_step` 回覆。每百次工作階段的事件數可以超過 100，同一次造訪也可能發生多次事件。這個數字無法單獨證明訂單數或因果關係。

## 安裝本機 MCP

使用 Python 3.10 以上版本，在專案根目錄執行。首次安裝需下載相依套件。預設使用 example.com 示範資料，不需要 Google 帳號。要查真實成效，請完成[網站授權](#使用自己的網站)。

**macOS / Linux**

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e .
```

**Windows PowerShell**

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
```

## 連接本機 MCP

讓 Claude Code、Codex、Cursor 或 Claude Desktop 以 stdio 啟動專案虛擬環境的 Python，參數為 `-m seo_pulse_mcp.server`。預設使用 `SEO_PULSE_CONNECTOR=fixture`，只讀取內建的 `example.com` 合成資料。SEO Pulse 本身不呼叫模型 API。

連線後，直接在 AI 對話中試用上面的問題。要查自己的網站請完成[唯讀授權](#使用自己的網站)。

### Codex CLI 與 Claude Code

選擇你使用的用戶端，把 Python 路徑換成虛擬環境的絕對路徑。Windows 可用 `C:\path\to\seo-pulse\.venv\Scripts\python.exe`。

```bash
# Codex CLI
codex mcp add seo-pulse --env SEO_PULSE_CONNECTOR=fixture -- "/path/to/seo-pulse/.venv/bin/python" -m seo_pulse_mcp.server

# Claude Code
claude mcp add seo-pulse -e SEO_PULSE_CONNECTOR=fixture -- "/path/to/seo-pulse/.venv/bin/python" -m seo_pulse_mcp.server
```

### Claude Desktop

編輯設定檔（Windows 為 `%APPDATA%\Claude\claude_desktop_config.json`，macOS 為 `~/Library/Application Support/Claude/claude_desktop_config.json`），把路徑換成此 repo 的絕對路徑後重新啟動 Claude。Windows 範例：

```json
{
  "mcpServers": {
    "seo-pulse": {
      "command": "C:\\path\\to\\seo-pulse\\.venv\\Scripts\\python.exe",
      "args": ["-m", "seo_pulse_mcp.server"],
      "env": {
        "SEO_PULSE_CONNECTOR": "fixture",
        "SEO_PULSE_PRODUCTION_HOSTS": "example.com",
        "SEO_PULSE_EXCLUDE_HOSTS": "staging.example.com"
      }
    }
  }
}
```

macOS／Linux 的 `command` 改為 `/path/to/seo-pulse/.venv/bin/python`。套件以 `pip install -e .` 安裝，不需另設 `PYTHONPATH` 或 `cwd`。

## 驗證回答與判讀規則

伺服器初始化時會提供回覆指引。[站主問答指引](skills/seo-pulse/SKILL.md)可供需要額外指引的 AI 用戶端參考。單題的 `answer` 可直接用作回覆底稿，`metrics`、`periods`、`limits` 供 AI 核對。完整週報由 AI 填寫摘要與建議，直接在對話中呈現。

內建 MCP 示範涵蓋 2026-09-28 至 2026-10-11。可用以下兩次呼叫核對週報是否與上方對話一致。

| MCP 呼叫 | GSC 站級點擊（上週 → 本週） | 週報可以怎麼寫 |
|---|---:|---|
| `weekly_report(end_date="2026-10-12")` | 64 → 24 | 本週只回傳 6 天，保留兩期觀測值，暫緩計算週變化。 |
| `weekly_report(end_date="2026-10-11")` | 70 → 28 | 兩週各有 7 天，本週點擊比上週少 60%。 |

只要任一週的 GSC 站級資料少於 7 天，週報就暫緩比較，也不發出全站點擊下滑（A1）或曝光下滑（A2）警報。即使兩週都完整，A1、A2 還需要本週之前完整的 28 天。上面兩例的基準期都不足，`baseline_weekly_avg` 為 `null`，兩項警報均未評估。GA4 實站資料另依報表品質與時區判斷能否比較。

要核對哪些日期缺資料，可在 JSON 的 `data_scope.gsc` 查看 `returned_days`、`missing_dates` 與 `baseline_days`。若要把週報接進其他流程，請一併讀取 `not_evaluated`，避免把「未評估」當作「檢查正常」。

維護者可在專案根目錄使用安裝好相依套件的 Python 執行 `python -m cases`。這組[離線案例](cases/README.md)有獨立的合成資料，7 組跑健檢與週報，1 組驗算 AI 點擊占比。執行測試不是使用者提問的前置步驟。

## 工具

完整週報用 `weekly_report(end_date=None, top_n=20, format="json")`。`format="markdown"` 時回傳排好版的繁中週報：標題、期間、關鍵數字、資料品質、依 P0/P1/P2 分組的發現、熱門頁面與查詢都由程式產生，AI 只替換「本週摘要」與「下週建議」兩段的佔位文字，數字不經 AI 轉抄。JSON 模式由伺服器端抓取本週、上週與前四週 baseline，保留來源口徑與 GA4 品質資訊，套用符合資料條件的 A1–A14 後回傳：`periods`、`totals`、`data_scope`、`data_quality`、`top_pages`／`top_queries`、依優先序排序的 `findings`（最多 `top_n` 筆，`findings_total` 為總數）、`priority_counts`、`not_evaluated` 與 `warnings`。

省略 `end_date` 時，內建樣本預設以 2026-10-11 結束。查自己的網站時，則以 `SEO_PULSE_TIMEZONE` 的今天減 `SEO_PULSE_GSC_LAG_DAYS` 天選定日期。這個設定不會轉換來源資料的日界線：GSC 使用美國太平洋時區（`America/Los_Angeles`），GA4 使用各資源的 `time_zone`；兩者另列在 `data_scope`。baseline 是本週之前 28 天（含上週）的點擊／曝光總數除以 4；CTR 以該期間點擊除以曝光計算，平均排名以曝光加權，兩者不取每週或每日比率的算術平均。

單題健檢：`website_checkup(question, days=7, end_date=None, site_url=None, property_id=None, production_hosts=None)`。`question` 為 `search`（Google 搜尋的曝光與點擊，需要 `site_url`）、`traffic`（流量來源的變化）、`actions`（重要事件）或 `google_outcomes`（Google 自然搜尋工作階段與關鍵事件）。後三者需要 `property_id`，並以 `site_url` 或 `production_hosts` 指定正式網域。比較相鄰的 7 或 28 天，回傳觀察、證據與一個下一步。要完整週報時改用 `weekly_report`。

追查用工具：`list_sites`、`list_ga4_properties`、`gsc_query(start_date,end_date,dimensions,filters,site_url)`、`gsc_compare_weeks(end_date,dimensions,filters,site_url)`、`ga4_report(start_date,end_date,property_id,production_hosts,site_url,include_metadata)`、`ga4_compare_weeks(end_date,property_id,production_hosts,site_url)`、`detect_anomalies(current,previous,rules)`。`list_ga4_properties` 透過 Google Analytics Admin API 列出可讀的 GA4 資源，GCP 專案需啟用該 API。日期為 ISO 格式且包含起訖日；比較工具取結束日起 7 天及前 7 天。GSC 維度支援 date/query/page、filters 為等值字典。`ga4_report` 預設保留原本的 rows 清單介面，判讀前請使用 `include_metadata=True` 取得 rows 與 `data_quality`；`ga4_compare_weeks` 會保留兩期品質資訊。資料量大或需要完整週報時請用 `weekly_report`。

### 數據口徑與未知值

- **GSC 全站與明細分開查。** 本週、上週、baseline 的全站數字都使用無篩選、只有 `date` 維度的控制查詢，設定 `aggregationType=byProperty`、`type=web`、`dataState=final`。query／page 明細可能省略匿名或其他資料，只供診斷；不能加總成全站，也不能拿明細除以控制總數當成可信覆蓋率。[Google 說明](https://developers.google.com/webmaster-tools/v1/how-tos/all-your-data)
- **空列不等於零。** 未回傳控制列、正式主機列或某個查詢時，不推定零流量或 −100% 跌幅；未知值回傳 `null`，Markdown 顯示「—」或「無法計算」。明確回傳的零點擊／零曝光仍可顯示為 0，但曝光為 0 時 CTR 與平均排名未定義。回傳日期不足 7／28 天會提示確認，不能單憑無列日期斷定缺漏或追蹤故障。
- **GA4 品質限制跟著資料走。** 保存所有分頁的取樣、資料門檻、`(other)`、截斷、空報表原因與時區資訊。品質資訊缺失、出現上述限制或跨期時區不同時，保留受限觀測值與說明，不計算週對週變化，也不把它當成已完整評估。`subject_to_thresholding=true` 表示報表受門檻限制，不證明本次一定有資料被隱藏；其他旗標亦須依其含義解讀。[GA4 metadata](https://developers.google.com/analytics/devguides/reporting/data/v1/rest/v1beta/ResponseMetaData)
- **明細規則只陳述觀察。** A7 是本期查詢未回傳，不能寫成曝光消失；A8 是本期新觀察到，不能寫成首次獲得曝光；A14 是前後有觀測的日期中斷或零值，不能直接判為資料故障。
- **A13 在週報中預設未評估。** 尚未確認 GSC 屬性範圍、GA4 正式主機與來源時區是否一致，不直接對帳。即使另行確認可比較，GSC clicks 與 GA4 sessions 仍是不同指標，差值本身不證明追蹤錯誤。

### 指定網站與 GA4 資源（選填參數）

需要用同一個 MCP 伺服器服務多個網站／資源時，可以在呼叫工具時直接傳入，不用改環境變數或重啟伺服器：

| 參數 | 哪些工具 | 格式 | 沒傳時的退回順序 |
|---|---|---|---|
| `site_url` | `gsc_query`、`gsc_compare_weeks`、`weekly_report` | `sc-domain:example.com`（網域屬性）或 `https://example.com/`（URL-prefix 屬性） | 環境變數 `SEO_PULSE_GSC_SITE_URL` |
| `property_id` | `ga4_report`、`ga4_compare_weeks`、`weekly_report` | 純數字字串，例如 `"123456789"`（不是 `G-` 開頭的評估 ID） | 環境變數 `SEO_PULSE_GA4_PROPERTY_ID` |
| `production_hosts` | `ga4_report`、`ga4_compare_weeks`、`weekly_report` | `list[str]` 或逗號分隔字串，例如 `"example.com,www.example.com"` | 若有傳 `site_url`，從其網域推導（見下）；推導不出來才退回環境變數 `SEO_PULSE_PRODUCTION_HOSTS` |
| `site_url`（GA4 工具） | `ga4_report`、`ga4_compare_weeks` | 同上 | 只用來推導正式網域與同網域子網域 |

**優先順序一律是「工具參數 > 環境變數」**：

- 環境變數只當作本機預設值，兩者都設定時以工具參數為準；雲端版不讀這些環境變數。
- 格式錯誤時會回傳清楚的錯誤訊息，例如 `property_id` 不是純數字、`site_url` 不是 `sc-domain:` 或 `http(s)://` 開頭、或沒有主機名稱（`sc-domain:` 後面是空的也算）。

`production_hosts` 的推導規則：沒有直接傳 `production_hosts`、但傳了 `site_url` 時，會依屬性類型推導正式網域：

- **網域屬性**：`sc-domain:example.com` 推導出 `example.com` 與 `www.example.com`。同一個網域屬性常同時涵蓋這兩種主機，只納入其中一個，另一邊的 GA4 流量會被誤判為污染而排除。
- **URL-prefix 屬性**：只涵蓋一個 origin，所以只取該主機，例如 `https://blog.example.com/` 推導出 `blog.example.com`。
- `site_url` 沒傳或推導不出網域時，才退回環境變數的設定。

網域屬性在 Search Console 裡也涵蓋其他子網域（例如 `blog.example.com`），但推導時不會自動納入。資料品質會把這些 sessions 另列為 `subdomain_sessions`／`subdomain_hosts`：

- 不算進污染比例（`pollution_ratio`），所以不會觸發污染警告；
- 週報會提示：若這些子網域也是正式站，請傳 `production_hosts`。

本機只設 `SEO_PULSE_GSC_SITE_URL=sc-domain:…` 時，也採用同樣的分類。

週報會為每次呼叫建立獨立設定，讓 GA4 清理與異常判定使用相同的正式網域清單，不會改動後續呼叫的預設值。傳入 `site_url` 時，週報網站名稱與 A9 正式網址判定也跟著切換：URL-prefix 使用該網址的 scheme 與 host（含 port，不含 path）；網域屬性若涵蓋目前設定的正式網址，就保留該網址，否則以 `https://網域` 為預設。網域屬性本身無法證明實際 canonical，使用不同正式子網域或 HTTP 的網站可傳入對應的 URL-prefix 屬性。

設定集中於 `seo_pulse_mcp/settings.py`，全部由環境變數讀取：


| 變數 | 預設 | 用途 |
|---|---|---|
| `SEO_PULSE_CONNECTOR` | `fixture` | `fixture` 或 `google` |
| `SEO_PULSE_PRODUCTION_HOSTS` | `example.com` | GA4 正式網域白名單，逗號分隔；Google 模式必須設定 |
| `SEO_PULSE_EXCLUDE_HOSTS` | 空 | 額外排除的主機 |
| `SEO_PULSE_CANONICAL_ORIGIN` | `https://` + 第一個正式主機 | A9 正式網址 |
| `SEO_PULSE_TIMEZONE` | `Asia/Taipei` | 用來選定預設結束日的時區，不改變 GSC／GA4 的來源日界線 |
| `SEO_PULSE_GSC_LAG_DAYS` | `3` | GSC 資料延遲天數 |
| `SEO_PULSE_CTR_BENCHMARKS_PATH` | 內建 JSON | A5 預期 CTR |

`SEO_PULSE_CONNECTOR=fixture|google` 切換連接器。Google 連接器為自行撰寫的薄層，僅使用 GSC `https://www.googleapis.com/auth/webmasters.readonly` 與 GA4 `https://www.googleapis.com/auth/analytics.readonly`，各自授權與快取。

## 使用自己的網站

本機版使用你自己建立的 Google OAuth 憑證，token 留在本機，查詢直接送往 Google。MCP 用戶端會收到工具回傳的資料，使用前請確認你選用的 AI 服務如何處理對話。

以下指令適用於 macOS／Linux。Windows PowerShell 請用 `.\.venv\Scripts\python.exe` 取代 `.venv/bin/python`、`.\.venv\Scripts\seo-pulse.exe` 取代 `.venv/bin/seo-pulse`，並以 `$env:變數名稱 = "值"` 設定環境變數。

1. 建立自己的 Google Cloud (GCP) 專案，啟用 **Search Console API** 及 **Google Analytics Data API**。若要使用 `list_ga4_properties`，另啟用 **Google Analytics Admin API**。
2. 設定 OAuth 同意畫面；外部應用在測試階段先加入自己的 Google 帳號為測試使用者。
3. 建立 OAuth 用戶端，應用程式類型選 **Desktop app／電腦版應用程式**。下載 client_secret JSON 至 repo 外，例如 `~/.config/seo-pulse/client_secret.json`。
4. 安裝 Google 選用依賴：`.venv/bin/python -m pip install -e '.[google]'`，設定以下環境變數。
5. 執行 `.venv/bin/seo-pulse auth`（或 `.venv/bin/python -m seo_pulse_mcp.server auth`），依序完成 GSC、GA4 瀏覽器授權。工具不會自行開啟登入流程；授權失效會提示重新執行 auth。
6. 將 OAuth 應用發布狀態切換為 **「正式版 / In production」**，避免外部應用 Testing 模式下 refresh token 7 天到期。個人自用且尚未通過 Google 驗證的應用可能顯示「未經驗證的應用程式」警告；確認是自己建立的專案與唯讀權限後才繼續。

```bash
export SEO_PULSE_GOOGLE_CLIENT_SECRET="$HOME/.config/seo-pulse/client_secret.json"
export SEO_PULSE_TOKEN_DIR="$HOME/.config/seo-pulse/tokens"
export SEO_PULSE_GSC_SITE_URL="sc-domain:example.com"  # 或 Search Console 中完整 URL-prefix
export SEO_PULSE_PRODUCTION_HOSTS="example.com,www.example.com"  # 改成你的正式主機名稱
export SEO_PULSE_GA4_PROPERTY_ID="123456789"  # 數字資源 ID，不是 G- 開頭的評估 ID
export SEO_PULSE_CONNECTOR="google"
.venv/bin/seo-pulse auth
```

MCP 設定中的 env 也須填入以上變數（使用絕對路徑），並將 `SEO_PULSE_CONNECTOR` 改為 `google`。帳號須已有對應 GSC 屬性及 GA4 資源的讀取權限。token 預設放在 repo 外的 `~/.config/seo-pulse/tokens/`，檔案僅擁有者可讀寫；`SEO_PULSE_TOKEN_DIR` 可覆寫位置。勿將憑證或 token 放入 repo；`.gitignore` 已排除 `tokens/` 與 `client_secret*.json`。有效 token 自動沿用，過期且可刷新時自動更新。

GA4 先依 `SEO_PULSE_PRODUCTION_HOSTS`（逗號分隔，預設 example.com）白名單清理；localhost、127.0.0.1 與 `SEO_PULSE_EXCLUDE_HOSTS` 永遠排除。其他主機（含預覽站）一律排除。`clean_hosts` 回傳排除 sessions、比例及 >20% 污染警告；分析結果亦附此資料。正式主機採完整名稱匹配，不接受萬用字元，逗號後的空白會忽略。

A9 以 `SEO_PULSE_CANONICAL_ORIGIN`（例如 `https://lslabs.tw`）判定正式網址；未設定時取 `https://` 加第一個正式主機。scheme 或主機不同的 GSC 網址（含 www 變體）才列為 A9。

## 自訂異常規則

異常規則 A1–A14 與 P0/P1/P2 的定義見 [`docs/rules.md`](docs/rules.md)。`rules.py` 集中門檻，`rules` 參數可覆寫 minimums、thresholds 等設定。輸入格式如下（數字為示意）：

```python
current = {
    "gsc": [{"date": "2026-10-11", "query": "範例", "page": "https://example.com/",
             "clicks": 10, "impressions": 100, "position": 8}],
    "gsc_site": [{"date": "2026-10-11", "clicks": 20, "impressions": 200, "position": 6}],
    "ga4": [{"date": "2026-10-11", "hostName": "example.com", "sessions": 20,
             "keyEvents": 1, "sessionDefaultChannelGroup": "Organic Search",
             "sessionSource": "google"}],
    "baseline": None  # 尚未取得；空陣列也不能表示已知無曝光
}
```

`gsc` 放同一層級的 query／page 診斷明細，`gsc_site` 放獨立 date-only 控制列，兩者不能混用。取得 baseline 後，以前 28 天的資料建立同樣的 `gsc`／`gsc_site` 結構，點擊與曝光除以 4；缺少 baseline 時 A1／A2／A8 不評估，全站控制不足時也不評估 A1／A2。

使用 `ga4_compare_weeks` 的已清理 rows 時，把 `data_quality.current` 與 `data_quality.previous` 分別放進兩個 snapshot 的 `data_quality`，保留原始主機排除比例、來源時區與品質限制。未確認品質與跨期可比較性時，不根據 GA4 變化提出異常結論。A13 只有在呼叫端另行核對範圍與時區、明確傳入 `cross_source_comparable=True` 時才可評估；差異公式為 abs(GSC clicks − Google Organic sessions) / GSC clicks，不代表兩個指標應相等。規則優先序與限制以 `docs/rules.md` 為準，未評估不可寫成已檢查無異常。

CTR 暫定值位於 `seo_pulse_mcp/config/ctr_benchmarks.json`，可用 `SEO_PULSE_CTR_BENCHMARKS_PATH` 或 `rules.ctr_benchmarks_path` 指向同格式 JSON，也可傳 `rules.expected_ctr_by_position`。這些值不是產業引用，累積 **4 週真實資料後須替換**為本站歷史中位數。

`skill/SKILL.md` 與 `skills/seo-pulse/SKILL.md` 是繁中週報流程；AI 建議的依據只限週報表格裡的數字與 `docs/rules.md` 的規則定義，不引用外部研究或產業數據。2026-10-21 已用 LS-Labs 自有網站的真實 GSC／GA4 資料與 Desktop OAuth 驗證過 `weekly_report`。程式不修改網站。

## 本機 HTTP 測試

> ⚠️ **這個模式沒有任何認證**。任何能連到這個位址與埠號的人都能呼叫全部工具，讀到你設定的 GSC／GA4 資料。
> - 只能在你自己的電腦上做短暫測試，**不可對外開放、不可長期執行、不可綁定公開可連到的位址**。
> - 要給 ChatGPT 等網頁版 AI 使用，請參考[雲端 OAuth 設定](docs/hosting.md)。

macOS／Linux 使用以下任一種方式。啟動參數優先於環境變數。

```bash
export SEO_PULSE_CONNECTOR=fixture
# 啟動參數
.venv/bin/seo-pulse serve --transport http --host 127.0.0.1 --port 8000
# 或
.venv/bin/python -m seo_pulse_mcp.server --transport http --host 127.0.0.1 --port 8000

# 環境變數
export SEO_PULSE_TRANSPORT=http
export SEO_PULSE_HTTP_HOST=127.0.0.1
export SEO_PULSE_HTTP_PORT=8000
.venv/bin/seo-pulse
```

伺服器會在 `http://127.0.0.1:8000/mcp` 提供 streamable HTTP 端點（`stateless_http=True`，每個請求各自處理，不保留跨請求的 session 狀態，方便之後水平擴充）。預設只會綁定本機（`127.0.0.1`／`localhost`／`::1`），並保留 SDK 內建的 DNS rebinding 保護。

在 Windows PowerShell 可用以下指令啟動合成資料模式：

```powershell
$env:SEO_PULSE_CONNECTOR = 'fixture'
.\.venv\Scripts\python.exe -m seo_pulse_mcp.server serve --transport http --host 127.0.0.1 --port 8000
```

將 AI 用戶端連到本機 MCP 端點後，直接在對話中要求使用示範資料查詢搜尋、流量或重要動作。

若要綁定非本機位址（例如 `0.0.0.0`，讓同一網段的其他機器也能連上）：

- 必須額外加上 `--allow-unauthenticated-remote` 旗標，伺服器會在 stderr 印出警告；沒加旗標會直接拒絕啟動。
- 這個旗標不會加上任何認證，只是提醒你知道自己在做什麼。
- 綁定非本機位址時，SDK 預設的 DNS rebinding 保護不會啟用。

本機網頁工具需要呼叫時，可用 `SEO_PULSE_ALLOWED_ORIGINS` 加入允許的 Origin。

## 版本與更新

不自動更新；工具描述有任何改變都會換新版本號，指紋見 tool-contract.json。

- 要確認是否有新版，請開啟 GitHub master 上的 [`tool-contract.json`](https://github.com/Wenqing950519/lslabs-seo-pulse/blob/master/tool-contract.json)，比對 `version` 與 `fingerprint` 和你本機的副本。
- 若不同，請先看變更紀錄。以 `pip install -e .` 安裝且追蹤遠端主分支的使用者，確認工作樹乾淨後可執行 `git pull --ff-only`。升級到 0.5.0 請重跑原安裝指令，讓套件版本與工具定義一致。更新後重新啟動 MCP，讓用戶端重新載入工具。舊的 /demo 展示頁已移除，原有 JSON 樣本仍可取得。
- 升級 `mcp` 或 `pydantic` 之後，若 `tool-contract.json` 的指紋改變，也算一次版本變更，要換新版本號。
- `.venv/bin/python scripts/generate_tool_contract.py --check` 可驗證本機伺服器是否與自己的合約一致。

## 開發與測試

若已依照「離線重跑」建立虛擬環境，從安裝測試套件那一行開始。

macOS／Linux：

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[test,google]'
.venv/bin/python -m pytest -q
```

Windows（PowerShell）：

```powershell
py -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[test,google]"
.venv\Scripts\python.exe -m pytest -q
```

只用假資料試用時可改裝 `.[test]`；Google 相關測試會自動跳過。Windows 會一併安裝 `tzdata`，讓 `Asia/Taipei` 等時區可用。

### 壞味道守門

`pytest` 會一併執行 `ruff check --ignore-noqa .` 與 `scripts/smell_gate.py`（寫在 `tests/test_smell_gate.py`），CI 也會跑，沒過就不能交付。它檢查兩件事：ruff（沒用到的程式、吞掉錯誤的 except、遺留的 TODO 與 print、過於複雜或過長的函式）、`scripts/smell_gate.py`（守門仍接在測試與 CI 上，豁免沒有變多）。單獨執行時用 `.venv/bin/python -m ruff check --ignore-noqa .` 與 `.venv/bin/python scripts/smell_gate.py`，Windows 把 `.venv/bin/python` 換成 `.venv\Scripts\python.exe`。

守門沒過時，修掉壞味道本身：刪掉不用的程式、把重複的部分抽成共用函式、把過大的函式拆開、在 except 裡處理錯誤或寫下為什麼可以略過。不要用這些方式讓它變綠：加 `# noqa` 註解（`--ignore-noqa` 已讓它無效）、把檔案加進任何 ignore 清單、關掉規則或調鬆門檻、在 `pyproject.toml` 的 `per-file-ignores` 或 `smell-budget.json` 增加項目、拿掉 ruff 的測試或 CI 步驟。確實需要豁免時先問李昇，同意後才改，並在設定檔寫下原因。

`pyproject.toml` 的 `[tool.ruff.lint.per-file-ignores]` 裡指定單一檔案的項目，記的是守門上線前就存在的問題，只能減少。改到名單上的函式時順手拆小，再刪掉該檔案對應的規則代碼並執行 `.venv/bin/python scripts/smell_gate.py --write`。完整標準見 LS-Labs 工作區的 `docs/code-smell-gate.md`。

## 既有外掛與雲端相容說明

### Claude Code 外掛

原有外掛仍可沿用。先安裝 [uv](https://docs.astral.sh/uv/)：macOS／Linux 執行 `curl -LsSf https://astral.sh/uv/install.sh | sh`，Windows 執行 `winget install astral-sh.uv`。Python 與套件由 uv 依 `uv.lock` 建在 plugin 自己的隔離環境，不碰你系統的 Python，也不用手動 pip install。

```bash
claude plugin marketplace add Wenqing950519/lslabs-seo-pulse
claude plugin install seo-pulse@lslabs-seo-pulse
```

也可以先 clone 再用本機路徑：`claude plugin marketplace add /absolute/path/to/lslabs-seo-pulse`。第一次啟動會下載依賴，約需數十秒。Windows、macOS、Linux 走同一套設定，Windows 11 已實測連線成功。

另附 Codex（`.codex-plugin/plugin.json`）與 Cursor（`.cursor-plugin/plugin.json`）manifest，啟動方式相同。

若從 GitHub 加入 marketplace，先執行 `claude plugin marketplace update lslabs-seo-pulse`，再執行 `claude plugin update seo-pulse@lslabs-seo-pulse`。

### 雲端 OAuth

網頁版 AI 可透過已部署的 MCP 伺服器使用工具。除兩個 Google 唯讀權限外，雲端版另申請 `openid` 和 `email`，詳見[隱私權政策](https://lslabs.tw/seo-pulse/privacy/)。

設定 `SEO_PULSE_PUBLIC_URL` 等變數後，`seo-pulse serve --transport http` 會變成需要登入的雲端伺服器：

- SEO Pulse 自己提供 OAuth 2.1 授權端（DCR、PKCE S256、protected resource metadata），使用者以 Google 帳號登入；
- Google 授權與報表不落地；Firestore 只保存 HMAC 使用量與授權碼防重放紀錄，跨重啟共用限制；
- 可設定邀請名單，以及每人、每日、全站的呼叫上限，並快取重複查詢；
- 雲端版沒有預設網站：先 `list_sites`、`list_ga4_properties`，再帶 `site_url`、`property_id`。

設定、部署到 Cloud Run、Google 同意畫面與費用上限見 [docs/hosting.md](docs/hosting.md)；上架 ChatGPT／Codex 插件目錄的 ZIP 由 `scripts/build_openai_plugin.py` 產生。

顯示名稱與週報頁尾以 `seo_pulse_mcp/branding.py` 為準；頁尾連到產品頁 [lslabs.tw/seo-pulse](https://lslabs.tw/seo-pulse/)。

---
免費、開源（MIT）。由 LS-Labs 製作。
