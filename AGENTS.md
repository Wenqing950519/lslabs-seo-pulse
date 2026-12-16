# SEO Pulse 開發入口

先看 `git status --short --branch`、[套件版本](pyproject.toml) 和[目前的 CI](.github/workflows/ci.yml)，保留未提交工作。從 `git worktree list --porcelain` 第一筆 `worktree` 的上層找 LS-Labs。只有該層同時有 `AGENTS.md` 和 `WORKSPACE.md` 才讀兩份入口，修改程式再讀該層的 `docs/code-smell-gate.md`。找不到工作區時依本 repo 獨立工作。

- 開發與版本依 [README](README.md)。[外掛指引](skills/seo-pulse/SKILL.md) 和[本機週報](skill/SKILL.md) 給工具使用者。修改週報先以 fixture 核對 [JSON](seo_pulse_mcp/report.py) 與 [Markdown](seo_pulse_mcp/render.py) 實際輸出，兼查[雲端打包](scripts/build_claude_plugin.py)。
- GSC、GA4 只讀取使用者授權的資源，授權與部署見 [hosting](docs/hosting.md)。憑證留在 repo 外。離線測試設 `SEO_PULSE_CONNECTOR=fixture`，不設 `SEO_PULSE_TEST_FIRESTORE_PROJECT`。實帳、付費、推送與部署依當次授權。
- 改工具名稱、描述或 schema 時，同步提版 `pyproject.toml`、各外掛 manifest 與發行設定，用 `python scripts/generate_tool_contract.py` 重建合約，依 [合約測試](tests/test_tool_contract.py) 核對。
- 用本 repo 虛擬環境依 CI 驗收。跑 `ruff check --ignore-noqa .`、`python scripts/smell_gate.py --base origin/master`、`python scripts/generate_tool_contract.py --check`、`python -m pytest -q`、`python -m scripts.benchmark_tools --repeats 5 --verify`。若 checkout 缺守門腳本或設定，先比對基底並明列未驗證項目。修正問題本身，不能關規則、加忽略或放寬基準。
