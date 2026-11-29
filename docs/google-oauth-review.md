# Google OAuth 送審與公開上線

更新：2026-11-02（公開文件去識別）。專案：lslabs-seo-pulse；主機：ga4-mcp-506714 / asia-east1 / seo-pulse。以下雲端與審查狀態最後查核於 2026-10-22，本次未重新查詢或變更。

## 已完成與尚待完成

2026-10-22 已完成品牌自動驗證並發布，Google 顯示「品牌已完成驗證，並向使用者顯示」。名稱 SEO Pulse，首頁、隱私權、服務條款均在 lslabs.tw/seo-pulse/ 下。當時未新增 logo；核准品牌不含 logo，日後新增須重走品牌驗證。

GA4 analytics.readonly 已於 2026-10-22 由使用者手動提交範圍審查；驗證中心顯示「正在審核應用程式的資料存取權」，尚未核准。不要把提交當作通過。

- 示範影片已用英文配音與字幕提交審查，以 ffmpeg gfxcapture 錄製瀏覽器視窗的實際操作，未以截圖合成。送審影片與產製檔不作為公開文件附件。
- 已知限制：錄影帳號先前已授權過，同意頁只顯示「SEO Pulse already has some access」，未逐項列出範圍；若被要求補件，使用專用測試帳號重新走授權，錄製前確認選帳號頁沒有其他私人帳號。英文隱私權政策 /seo-pulse/privacy/en/ 已備妥，官網發布仍需另外驗收。
- 實際送出的用途說明與其他資訊見下兩節（已依送出版本更新）。審查人員若寄信到 me@lslabs.tw 要求存取，需把其 Google 帳號加入 SEO_PULSE_ALLOWED_EMAILS。

2026-10-22 查核時 SEO Pulse 為邀請制，revision seo-pulse-measurement-031-20261022 未設定 SEO_PULSE_OPEN_SIGNUP，有 email allowlist。本次未執行公開切換；0.3.2 程式與文件的 Git 提交不等於官網或服務部署。公開模式的官網、隱私權（含英文版）與套件仍須依「通過後公開上線步驟」另行發布、驗收。

## 範圍用途（已送出版本，994 字元）

SEO Pulse produces weekly traffic reports that compare sessions and key events week over week, so it must read the user's own GA4 data. It is a read-only service used through an MCP client such as Claude. Users authorize their own Google account and select a GA4 property. We use analytics.readonly with Analytics Admin API accountSummaries.list to list accessible properties and Analytics Data API properties.runReport to retrieve sessions and key events by date, hostname, channel and source. Results are returned only to the user's connected AI client. We do not edit Analytics settings. This is the least-privileged scope accepted by both methods; basic identity scopes cannot read Analytics data. Google grants are encrypted inside client-held credentials; server memory caches access tokens for up to 1 hour and results for up to 15 minutes. We do not sell Google data or use it for advertising, model training or unrelated research. Users can revoke access in Google Account connections.

## 其他資訊（已送出版本，709 字元）

SEO Pulse is operated by LS-Labs at https://lslabs.tw/seo-pulse/. Its remote MCP endpoint is https://pulse.lslabs.tw/mcp. Users install the Claude web plugin, connect SEO Pulse, authorize their own Google account, choose their own Search Console site and GA4 property, and request read-only reports. Google API data is returned to that user's connected AI client. The service is invite-only while verification is pending, so a reviewer's Google account must be added to the allowlist before it can sign in. For reviewer access, email me@lslabs.tw with the reviewer account address and we will add it; no shared credentials are needed. Privacy and revocation instructions: https://lslabs.tw/seo-pulse/privacy/.

## 英文影片分鏡與旁白

使用有權展示的自有測試資料，避免錄入其他客戶網站清單、密碼、MFA、client secret、token 或無關分頁。瀏覽器與 Google 授權流程使用英文；保留應用名稱及 OAuth client ID 可辨識畫面。影片需是實際操作，不以舊截圖代替。上傳 YouTube 時選 Unlisted，不是 Private。

1. 開啟產品首頁與 privacy 頁，展示產品名稱及政策入口。旁白："SEO Pulse is a read-only Search Console and Google Analytics reporting service operated by LS-Labs. Users connect their own Google accounts and request reports through an AI client."
2. 展示 Claude 已安裝 SEO Pulse、內含遠端連接器；從 Connect 開始走 Google 授權。由使用者本人完成帳號選擇與同意；不要撤銷既有帳號的所有授權來強迫重演。旁白："The plugin provides the server URL. Each user grants access to their own Google account. The Google consent screen identifies SEO Pulse and requests identity, Search Console read-only and Analytics read-only permissions." 錄下真實警告畫面，不能剪掉或宣稱已完成敏感範圍審查。
3. 回到 Claude 顯示 Connected，呼叫 list_sites、list_ga4_properties，選自有網站與 GA4 property。旁白："The Admin API lists properties accessible to this user. The user chooses which property to query. SEO Pulse does not grant access to other users' accounts."
4. 呼叫 gsc_query 與 ga4_report(include_metadata=true)，展開工具請求和回傳 rows；使用有權展示的自有測試網站與 GA4 資源，明確指定日期範圍及 production_hosts。旁白："The Analytics Data API returns sessions and key events by date, hostname, channel and source. These results are shown to the user in the connected AI client. Quality warnings remain visible. No Analytics settings are changed." 若示範週報，先確認期間／資源，保留品質限制，不宣稱未測試成功的功能。
5. 展示隱私權撤銷說明與 Google Account connections 入口，不必真的撤銷。旁白："LS-Labs does not persist report data to its database. Results may be cached in server memory for up to fifteen minutes. Encrypted connection credentials are held by the user's AI client. Users can remove the connection and revoke Google access."

## 資料處理說明依據

`analytics.readonly` 同時用於 Analytics Admin API accountSummaries.list 與 Data API properties.runReport；不要求 analytics.edit。`webmasters.readonly` 在控制台列為非敏感。openid/email 用於身分、使用資格及配額識別。

Google refresh token 與 email 位於加密的 client-held token 中，請求時才在伺服器記憶體解密。Firestore 保存 HMAC 計數與防重放紀錄，不保存報表；AI client 會收到報表。不可聲稱所有第三方 AI 平台都不保存資料或不訓練：LS-Labs 自身不作模型訓練，外部平台的資料控制須在上線導引中清楚揭露並確認符合 Limited Use。

## 通過後公開上線步驟（尚未執行）

2026-10-22 已備妥官網、隱私權（含英文版）、條款與 0.3.2 Claude 安裝包；2026-11-02 整理 seo-pulse 程式與文件供 Git 提交，未推送、部署或變更 Cloud Run 設定，也未納入 home repo 的工作。後續仍須開 flag、發布官網與驗收；每一步依使用者當次授權處理，Google 通過審核或程式提交都不會自動觸發。

### 現況紀錄（2026-10-22）

| 項目 | 值 |
|---|---|
| 正式 revision | `seo-pulse-measurement-031-20261022`，100% 流量，**流量固定指定這個 revision**，不是「最新版」 |
| 映像 | `sha256:064275bd916c58f0a13abffe9f044f4e96d7afc6cd76ef3cd211c1b6b19b1cd5`（伺服器 0.3.1） |
| 准入 | 有 `SEO_PULSE_ALLOWED_EMAILS`，未設 `SEO_PULSE_OPEN_SIGNUP`，未設 domain allowlist |
| 較舊的安全回滾版本 | `seo-pulse-00007-hiy`（口徑修復前，只在 031 本身有問題時才用） |
| 官網待發布檔案（home） | `seo-pulse/index.html`、`seo-pulse/privacy/index.html`、新增 `seo-pulse/privacy/en/index.html`、`seo-pulse/terms/index.html`、新增 `seo-pulse/download/seo-pulse-claude-web-0.3.2.zip`、`sitemap.xml`、`index.html`、`server.js`、`tests/test-seo-pulse-pages.js` |
| 套件（seo-pulse） | 0.3.2，`dist/seo-pulse-claude-web-0.3.2.zip`，MCP URL 不變；已安裝的 0.3.1 不受影響，使用者需重新下載上傳才會換新 Skill 文字 |

因為流量固定在 031，`gcloud run services update` 只會建立新 revision、不會把流量移過去；單跑原本那行 `--update-env-vars` 不會開放任何帳號。以下改為「建無流量 revision → 核對 → 切流量」，回滾就是把流量切回 031。

### 前置條件

1. 驗證中心顯示資料存取權已通過，核准範圍包含 `analytics.readonly`；品牌仍為已發布。
2. 上線範圍與兩個 repo 的變更已由使用者審閱。本節只描述在已驗證 0.3.1 映像上切換公開註冊；不部署後續提交的伺服器變更。若需發布新程式，另行審閱、測試並部署明確 commit，不能以此處的開 flag 指令代替。
3. 重跑測試：home `npm.cmd test`；seo-pulse `.venv\Scripts\python.exe -m pytest tests/test_claude_web_package.py tests/test_hosted_auth.py tests/test_shared_admission.py tests/test_runtime_limits.py tests/test_distribution.py tests/test_server.py -q`。
4. 記錄當下狀態（只印名稱，不印 secret 或 email 值），確認仍與上表一致：

```powershell
gcloud run services describe seo-pulse --region asia-east1 --project ga4-mcp-506714 --format="yaml(status.latestReadyRevisionName,status.traffic)"
gcloud run revisions describe seo-pulse-measurement-031-20261022 --region asia-east1 --project ga4-mcp-506714 --format="value(spec.containers[0].image,spec.containers[0].env[].name)"
```

### 上線（依序；`<YYYYMMDD>` 換成當天日期）

1. **建立開放註冊的 revision，不接流量。**只加一個環境變數，保留 email allowlist、secret 與其他設定；映像不變。

```powershell
gcloud run services update seo-pulse --region asia-east1 --project ga4-mcp-506714 --update-env-vars SEO_PULSE_OPEN_SIGNUP=1 --revision-suffix open-031-<YYYYMMDD> --no-traffic
gcloud run revisions describe seo-pulse-open-031-<YYYYMMDD> --region asia-east1 --project ga4-mcp-506714 --format="value(status.conditions[0].status,spec.containers[0].image,spec.containers[0].env[].name)"
```

   核對：Ready 為 True；映像與 031 相同；env 名稱多了 `SEO_PULSE_OPEN_SIGNUP`，`SEO_PULSE_ALLOWED_EMAILS` 仍在；流量仍 100% 在 031。

2. **發布官網。**在 home 提交上表檔案並推送 `main`，由 Cloudflare Pages `ls-labs` 建置。發布後確認 `https://lslabs.tw/seo-pulse/`、`/seo-pulse/privacy/`、`/seo-pulse/privacy/en/`、`/seo-pulse/terms/` 為 200，`/seo-pulse/download/seo-pulse-claude-web-0.3.2.zip` 下載的檔案與 `dist/` 那份 SHA-256 相同。順序上先發布官網再切流量也可以：切流量前，下載的人授權時仍會看到「尚未開放這個帳號」。

3. **切流量。**

```powershell
gcloud run services update-traffic seo-pulse --region asia-east1 --project ga4-mcp-506714 --to-revisions seo-pulse-open-031-<YYYYMMDD>=100
gcloud run services describe seo-pulse --region asia-east1 --project ga4-mcp-506714 --format="yaml(status.traffic)"
curl.exe -s https://pulse.lslabs.tw/health
curl.exe -s -o NUL -w "%{http_code}" -X POST https://pulse.lslabs.tw/mcp
```

   核對：100% 在新 revision；`/health` 回 `ok`；未帶 token 的 `/mcp` 回 401。公開只代表任何 Google 帳號可以授權自己的資料，資料端點仍需 token。每人每分鐘、每人每日、全站每日 2,000 次與併發限制維持原值。

4. **驗收。**用不在邀請名單的 Google 帳號走「官網下載 → Claude 上傳 → 連接 → Google 同意 → `list_sites`／`list_ga4_properties` → 自有網站 `weekly_report`」。確認：
   - 不再出現 Google 未驗證應用程式警告；正常同意畫面與 Claude 的信任提醒仍會出現。
   - 只看得到該帳號有權限的資源；沒有資源的帳號回空清單或清楚錯誤。
   - 完整週報、隔天的 token 更新、Google 第三方連線撤銷後的拒絕行為都要測，不能以一次報表查詢替代。
   - Cloud Logging 的 `sign_in` 事件出現 `signed_in`，沒有新的 `not_invited`。

5. **結案紀錄。**把新 revision、切換時間與驗收結果寫回本節與 `engineering/changelog.md`，更新 home `docs/DECISION_LOG.md` LSL-D-008 的邀請制描述，並更新本文件第一節的准入狀態。

### 回滾

**恢復邀請制（首選，最快）：**流量切回 031。031 沒有 `SEO_PULSE_OPEN_SIGNUP`，原名單直接生效；非受邀帳號已拿到的連線憑證在下一個請求就會被拒（`tests/test_hosted_auth.py::test_go_live_flag_admits_any_account_and_rollback_restores_the_invite_list`）。

```powershell
gcloud run services update-traffic seo-pulse --region asia-east1 --project ga4-mcp-506714 --to-revisions seo-pulse-measurement-031-20261022=100
gcloud run services describe seo-pulse --region asia-east1 --project ga4-mcp-506714 --format="yaml(status.traffic)"
```

確認 100% 回到 031 後，用非受邀帳號驗證會看到「尚未開放這個帳號」。避免新舊 revision 混合流量，否則同一個人的請求時而放行、時而拒絕。

**之後要從新映像重新部署時**，新 revision 會沿用服務目前的環境變數。若當時仍要邀請制，部署前先移除 flag，再確認流量：

```powershell
gcloud run services update seo-pulse --region asia-east1 --project ga4-mcp-506714 --remove-env-vars SEO_PULSE_OPEN_SIGNUP
```

**官網：**在 home 對發布 commit 執行 `git revert` 並推送 `main`。已下載 0.3.2 的使用者被拒時，套件 Skill 會請他們寫信到 me@lslabs.tw，不會要求貼 token 或改走本機。伺服器登入錯誤頁仍寫「目前採邀請制」，回滾後內容正確。

公開上線是條件式後續工作，不因 Google 審核通過而自動執行；目前未設自動監看或部署。

## 來源

- Google 送審與英文示範影片要求：https://developers.google.com/identity/protocols/oauth2/production-readiness/sensitive-scope-verification
- Data API：https://developers.google.com/analytics/devguides/reporting/data/v1/rest/v1beta/properties/runReport
- Admin API：https://developers.google.com/analytics/devguides/config/admin/v1/rest/v1beta/accountSummaries/list
- 現有實測：docs/claude-web-plugin.md；現有安全與保存設計：docs/hosting.md、seo_pulse_mcp/auth.py。
