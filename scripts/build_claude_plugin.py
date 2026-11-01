#!/usr/bin/env python3
"""Build a remote-only Claude web plugin without credentials or local runtime.

Usage: python scripts/build_claude_plugin.py [--out dist]
Canonical skill and rule sources are transformed only in the generated archive.
"""
import argparse
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read_project_version():
    return next(line.split('"')[1] for line in (ROOT / "pyproject.toml").read_text(encoding="utf-8").splitlines()
                if line.startswith("version = "))


def build(out_dir):
    manifest = json.loads((ROOT / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))
    manifest["version"] = read_project_version()
    manifest["description"] = "雲端版：連接自己的 Google Search Console／GA4，產出唯讀繁體中文搜尋流量週報。"
    manifest["homepage"] = "https://lslabs.tw/seo-pulse/"
    skill = (ROOT / "skills/seo-pulse/SKILL.md").read_text(encoding="utf-8")
    start = skill.index("## 開始前：唯讀驗證")
    end = skill.index("需要指定特定網站", start)
    skill = skill[:start] + """## 開始前：雲端唯讀驗證
本套件連接 SEO Pulse 雲端服務。使用者先完成 Google 授權，並同時同意 Search Console 與 Google Analytics 唯讀權限。若登入頁顯示帳號未開放或缺少權限，照實轉述並請使用者寫信到 me@lslabs.tw；不要求貼上 token 或密碼，也不要改走本機伺服器。
先呼叫 `list_sites` 與 `list_ga4_properties`，列出可用資源。由使用者確認 `site_url`、`property_id` 與正式網域，不能依清單順序猜測配對。尚未選定時不要呼叫週報。選定後，每次 `weekly_report` 都帶入該 `site_url`、`property_id`，並依需要帶 `production_hosts`；確認回傳的 `periods` 本週、上週與 baseline 日期範圍。

""" + skill[end:]
    skill = skill.replace("seo_pulse_mcp/config/ctr_benchmarks.json", "references/ctr_benchmarks.json")
    skill = skill.replace("docs/rules.md", "references/rules.md")
    files = {
        ".claude-plugin/plugin.json": json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        ".mcp.json": json.dumps({"mcpServers": {"seo-pulse": {"type": "http", "url": "https://pulse.lslabs.tw/mcp"}}}, indent=2) + "\n",
        "skills/seo-pulse/SKILL.md": skill,
        "skills/seo-pulse/references/rules.md": (ROOT / "docs/rules.md").read_text(encoding="utf-8"),
        "skills/seo-pulse/references/ctr_benchmarks.json": (ROOT / "seo_pulse_mcp/config/ctr_benchmarks.json").read_text(encoding="utf-8"),
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"seo-pulse-claude-web-{manifest['version']}.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content.encode("utf-8"))
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "dist")
    print(build(parser.parse_args().out))
