"""The web package must be remote-only and contain its skill references."""
import importlib.util
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_claude_web_package(tmp_path):
    spec = importlib.util.spec_from_file_location("pack", ROOT / "scripts/build_claude_plugin.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    target = module.build(tmp_path)
    with zipfile.ZipFile(target) as archive:
        names = set(archive.namelist())
        assert names == {".claude-plugin/plugin.json", ".mcp.json", "skills/seo-pulse/SKILL.md",
                         "skills/seo-pulse/references/rules.md",
                         "skills/seo-pulse/references/ctr_benchmarks.json"}
        server = json.loads(archive.read(".mcp.json"))["mcpServers"]["seo-pulse"]
        assert server == {"type": "http", "url": "https://pulse.lslabs.tw/mcp"}
        skill = archive.read("skills/seo-pulse/SKILL.md").decode()
        assert "（不帶參數）" not in skill
        assert "references/rules.md" in skill
        assert "references/ctr_benchmarks.json" in skill
        assert 'site_url' in skill and 'property_id' in skill
        manifest = json.loads(archive.read(".claude-plugin/plugin.json"))
        assert manifest["name"] == "seo-pulse"
        assert manifest["version"] == module.read_project_version()
        # Public self-service package: nothing tells users they need an invitation.
        for text in (skill, manifest["description"]):
            assert "邀請" not in text and "試點" not in text
        assert manifest["homepage"] == "https://lslabs.tw/seo-pulse/"
        # A refused sign-in is reported as-is and routed to support, never worked around.
        assert "me@lslabs.tw" in skill and "token" in skill
