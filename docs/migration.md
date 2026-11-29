# SEO Pulse 設定與搬遷契約

此文件處理搬遷清單；架構、既有雲端專案分工、IAM 與部署參數仍以 [hosting.md](hosting.md) 為正本。範本 [hosting.example.env](../hosting.example.env) 不含密鑰，不會被伺服器自動載入；邀請名單留白時應檢查失敗，不能為了啟動就開放註冊。

## 選擇要搬的模式

| 模式 | 程式之外需要什麼 | 不需要搬什麼 |
|---|---|---|
| Cloud Run 換部署電腦 | clone repo、uv.lock、部署身分與既有資源存取權 | 正式服務已在雲端，不依賴電腦的 token 檔或 `.venv` |
| 雲端服務搬到其他 Cloud Run／VPS | Hosted 設定、相同 token keys/HMAC、Google Web OAuth、Firestore/ADC、HTTPS origin、DNS、proxy | 本機 OAuth Desktop client 與個人 GSC/GA4 token |
| 本機 stdio 搬到另一台電腦 | [本機設定範本](../examples/lslabs-tw/config.example.env)、Desktop client JSON、token 目錄或重新授權 | 雲端 Web OAuth secret、Firestore、雲端 token keys |

本機 token 預設在 `~/.config/seo-pulse/tokens/{gsc,ga4}.json`，可用 `SEO_PULSE_TOKEN_DIR` 指定；Desktop client 路徑由 `SEO_PULSE_GOOGLE_CLIENT_SECRET` 指定。這些路徑需在新機重設並檢查檔案存在，不能照抄 Windows 絕對路徑到 Linux；也可以在新機重新執行 `seo-pulse auth`。不要把自己的 token 放進多人雲端服務。`.venv` 應按新機 OS 重建。

## 離線缺項檢查

在 repo 根目錄安裝 locked extras（Windows 使用 `.venv/Scripts/python.exe`；Linux 使用 `.venv/bin/python`）：

```sh
uv sync --frozen --extra google --extra hosted --extra test
uv run --no-sync python scripts/check_deployment.py --env-file /secure/seo-pulse.env
# 或祕密管理服務已注入程序環境：
uv run --no-sync python scripts/check_deployment.py --process-env
```

檔案與程序環境互斥，不偷偷合併本機設定；一行一個 `KEY=value`，支援整行註解及成對引號，不展開 shell 變數、不支援行尾註解。退出碼 0 只表示設定通過離線檢查，1 表示缺項或無效。檢查不啟動 server、不產生金鑰、不刷新 Google token、不呼叫 Firestore；錯誤只顯示名稱／類別，不回顯值或原始例外。

檢查必填欄位、Fernet keys、HMAC/namespace、邀請制、數值上限，以及不應出現在 hosted 模式的本機設定。Dockerfile 內建 `CONNECTOR=google`、`TRANSPORT=http`；在容器外檢查時也要提供（範本已列出）。**未測 ADC 是否有權限、secret 是否與舊環境相同、Firestore 是否可用、Google 是否核准或 DNS 是否生效**，這些要在目標環境逐項驗證。

## 不在 Git 的部署清單

| 項目 | 目前來源與搬遷要求 |
|---|---|
| Google Web client | OAuth 專案 `lslabs-seo-pulse`；保留 client ID 與 Secret Manager 的 `seo-pulse-google-secret`，Google callback 為公開 origin + `/oauth/google/callback` |
| Token 加密 key ring | `seo-pulse-token-keys`；完整保留逗號分隔的順序與舊 keys，不能把「搬機」當作重新 keygen。遺漏會讓客戶端既有授權失效 |
| 狀態 HMAC key | `seo-pulse-state-hmac`；和 namespace／Firestore DB 一起保留。換 key 會改變防重放與配額紀錄 ID，不能悄悄重產 |
| Firestore | 專案 `ga4-mcp-506714`、Native `(default)`、collection `seo_pulse_state`、namespace `seo-pulse`、`expire_at` TTL；含配額與已兌換授權碼，不能當可丟快取 |
| Runtime identity | Cloud Run 的 `seo-pulse-runtime` service account，Firestore `roles/datastore.user` 與三個 secrets 個別讀取權；部署 CLI 使用者權限不等於 runtime IAM |
| 公開與營運設定 | PUBLIC_URL、邀請名單、OPEN_SIGNUP、limits/cache/concurrency、Host/Origin/redirect overrides、verification files 全部保存；值不一定等於範本預設 |
| 主機／網路／CI | hosting.md 的 Cloud Run region、CPU/RAM、instance limits、timeout、image digest、domain mapping、DNS、預算警示、Secret Manager 版本與 CI 權限；不包含在 Git env 檔 |

雲端 Google 授權內含於交給 AI App 保管的加密 token；伺服器沒有一個「全使用者 token 資料夾」可搬。記憶體快取可重建，但 Firestore 防重放／限制紀錄須保留。換公開 origin 會改變 OAuth issuer/resource，需更新 Google 回呼、插件連線並預期使用者重新授權，不能承諾完全無感。

## VPS／其他主機的必要條件

沿用 Dockerfile 建置 Linux image，按 `hosting.example.env` 提供執行環境，HTTP 入口仍為 `seo-pulse serve --transport http --host 0.0.0.0`。以反向代理提供合法 HTTPS，保留 Authorization header 與 MCP 回應，不記錄 OAuth query/token；內部 port 不直接公開。設程序重啟、資源限制與日誌保留；Cloud Run 的 instance/timeout 設定不會自動跟著容器搬走。

Cloud Run 用 metadata 提供 ADC；VPS 沒有這個隱含身分。需另外設定支援的工作負載身分或受控 ADC 憑證掛載（`GOOGLE_APPLICATION_CREDENTIALS`），授予同一 Firestore 所需權限。不要依賴工程師電腦的 `gcloud auth application-default login` 快取。若以 JSON 檔掛載，檔案放 repo 外、只讀、限服務帳號存取；若使用 federated ADC，其引用的外部來源也需可用。不得烘進 image。

## 切換、驗收與回復

1. 記錄來源 revision/image digest、完整非秘密設定、secret 版本參照、runtime 身分、Firestore project/database/namespace 與 domain mapping。密鑰獨立安全備援，不放文件或聊天。
2. 在新主機離線檢查並跑測試。優先沿用同一 Firestore、HMAC、token ring 與公開 origin；如果要換 Firestore，先備份並試還原，安排寫入暫停與最後同步，防止已兌換授權碼在空資料庫被再次使用。
3. 目標以隔離流量啟動，保留邀請名單；唯讀驗證 `/health`、兩個 OAuth metadata、未帶 token 的 `/mcp` 401，再由受邀帳號測 Google 授權與唯讀工具。`/health` 只證明 Firestore 可讀，不能代替完整認證驗收。
4. 切換 DNS／流量前確認同一 state namespace、key ring、HMAC 與資料庫；新舊 revision 若並存，總併發可能變高，不可把每程序上限當全站上限。記錄回復路由／舊 image，觀察授權失敗與用量。
5. 回復時指回舊 revision/image 與原 secrets，不還原過期 Firestore 快照覆蓋新防重放紀錄；若更換 origin 或 keys，另外處理重新授權。確認新環境完整驗收前，保留來源資源與安全備援。

本次未搬 token、未修改 secrets、未開放註冊、未改雲端設定或部署；離線檢查不能保證未來搬遷不需補做上述遠端驗收。
