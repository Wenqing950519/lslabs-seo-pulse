# Claude 網頁版安裝包

本套件連向既有 `https://pulse.lslabs.tw/mcp`，不更動註冊政策或部署設定；是否開放由伺服器的 `SEO_PULSE_OPEN_SIGNUP` 決定。每人仍須授權自己的 Google 帳號。

0.3.2（2026-10-22 備妥）起，套件描述與 Skill 不再寫邀請制，供公開上線使用；伺服器拒絕登入時，Skill 照實轉述並請使用者寫信到 me@lslabs.tw。公開下載網址預定為 `https://lslabs.tw/seo-pulse/download/seo-pulse-claude-web-0.3.2.zip`（home repo 同名檔案，由本 repo 建置後複製），上線步驟見 [Google 送審資料](google-oauth-review.md)。2026-11-02 的程式與文件整理供 Git 提交，未推送、部署或開放公開註冊；官網發布仍是獨立工作。

## 建置與安裝

在 repo 根目錄執行 `python scripts/build_claude_plugin.py`，輸出 `dist/seo-pulse-claude-web-<version>.zip`。版本取自 pyproject.toml，manifest 取自既有 `.claude-plugin/plugin.json`；不改本機版 `.mcp.json`。封裝僅包含遠端連線、Skill 和其規則／CTR 參考檔，不含 Python、憑證或 token。

在 Claude 網頁版的「自訂 → 外掛程式 → 上傳外掛程式」選取 ZIP。安裝後連接 SEO Pulse，經 Google 授權，再以 `list_sites`、`list_ga4_properties` 驗證唯讀資料存取。只有選定網站與 GA4 資源後才產生週報。

後端相容更新不需重裝；套件內 Skill 或連線設定更新須重新建置並更新安裝，不假設獨立上傳的 ZIP 自動同步。

## 實測紀錄（2026-10-22）

- 打包測試與本機啟動回歸：3 passed。
- `claude plugin validate dist/claude-web-validation`：Validation passed。
- 已在 Claude 網頁版確認 ZIP／plugin 上傳入口，手動安裝 SEO Pulse 0.3.1 成功，顯示已啟用，包含 1 個 Skill 與 1 個連接器。
- 點選套件的「連接」後，名稱與 MCP URL 已自動填入且不可編輯；伺服器檢查成功，OAuth 預設為立即登入與自動註冊（DCR），不需輸入密鑰。新增後再按連接，成功轉址至 Google 帳號選擇頁。
- Google 請求範圍為 openid、email、webmasters.readonly、analytics.readonly，callback 為 pulse.lslabs.tw/oauth/google/callback。使用者完成授權後，Claude 回呼顯示 step=success，連接器狀態為「已連接」。
- 實際對話中逐次允許 `list_sites`、`list_ga4_properties`、`gsc_query` 與 `ga4_report`，全部成功；已展開工具回應核對資源清單與查詢結果，不只依賴模型文字。
- `gsc_query` 使用自有測試網站、指定日期範圍、dimensions=["date"]，不加 filters；已確認回傳日期與資料欄位。重測時使用自己有權讀取的資源，不沿用他人的資源 ID 或數值。
- `ga4_report` 使用自有測試資源、相同日期範圍、明確的 `production_hosts` 與 include_metadata=true；已確認正式主機篩選、來源時區與資料品質警告。實際回應未提供資料門檻旗標，因此 ga4_evaluable=false，並保留 pollution_warning=true。這是資料品質限制，不是連線失敗。
- 已驗證安裝、Google 授權回到 Claude、資源清單與實際 GSC/GA4 資料查詢；未測試完整週報或長期 token 更新。未修改公開註冊、邀請名單或部署。

官方格式參考：https://code.claude.com/docs/en/plugins-reference
