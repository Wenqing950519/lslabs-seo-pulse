"""壞味道守門：本機跑 pytest 就會擋下壞味道，規則見 README「壞味道守門」。

前兩個測試對這個 repo 執行 `ruff check --ignore-noqa` 與 `scripts/smell_gate.py`；
其餘測試用一個臨時的小 repo 確認守門本身真的會擋。
"""
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
WIDE = "def wide{n}(a, b, c, d, e, f):\n    return a, b, c, d, e, f\n\n\n"


def _load_gate():
    spec = importlib.util.spec_from_file_location("smell_gate", ROOT / "scripts" / "smell_gate.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


gate = _load_gate()


def _python(*arguments):
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    return subprocess.run([sys.executable, *arguments], cwd=ROOT, env=env, capture_output=True, text=True,
                          encoding="utf-8")


def test_repository_has_no_code_smells():
    result = _python("-m", "ruff", "check", "--ignore-noqa", ".")
    assert result.returncode == 0, result.stdout + result.stderr


def test_gate_is_wired_and_matches_the_budget():
    result = _python("scripts/smell_gate.py")
    assert result.returncode == 0, result.stdout + result.stderr


# --- the gate itself, on a throwaway repository ---------------------------------


def _git(repo, *arguments):
    subprocess.run(["git", "-c", "user.name=gate", "-c", "user.email=gate@example.com",
                    "-c", "commit.gpgsign=false", *arguments], cwd=repo, check=True, capture_output=True)


def _pyproject(per_file='"wide.py" = ["PLR0913"]', lint="", top=""):
    rules = ", ".join(f'"{rule}"' for rule in gate.REQUIRED_RULES)
    return (f'[project]\nname = "sample"\n\n[project.optional-dependencies]\ntest = ["ruff==0.17.6"]\n\n'
            f'{top}[tool.ruff.lint]\nselect = [\n    {rules},  # trailing comma and comment\n]\n{lint}\n'
            f'[tool.ruff.lint.pylint]\nmax-args = 5\n\n[tool.ruff.lint.per-file-ignores]\n{per_file}\n')


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    (root / ".github" / "workflows").mkdir(parents=True)
    (root / "tests").mkdir()
    (root / ".github" / "workflows" / "ci.yml").write_text(
        "- run: ruff check --ignore-noqa .\n- run: python scripts/smell_gate.py --base origin/master\n",
        encoding="utf-8")
    (root / "tests" / "test_smell_gate.py").write_text("# runs --ignore-noqa and smell_gate.py\n", encoding="utf-8")
    (root / "pyproject.toml").write_text(_pyproject(), encoding="utf-8")
    (root / "wide.py").write_text(WIDE.format(n=1), encoding="utf-8")
    _git(root, "init", "-q")
    assert gate.main(["--write"], root) == 0
    return root


def _budget(root):
    return json.loads((root / "smell-budget.json").read_text(encoding="utf-8"))


def _fails_with(root, capsys, *expected, arguments=()):
    capsys.readouterr()
    assert gate.main(list(arguments), root) == 1
    message = capsys.readouterr().err
    assert all(text in message for text in expected), message


def test_new_violation_in_a_listed_file_fails_and_write_refuses_to_raise(repo, capsys):
    assert gate.main([], repo) == 0
    assert _budget(repo)["suppressions"] == {"PLR0913": 1}
    (repo / "wide.py").write_text(WIDE.format(n=1) + WIDE.format(n=2), encoding="utf-8")
    _fails_with(repo, capsys, "基準「PLR0913」從 1 變成 2")
    _fails_with(repo, capsys, "基準「PLR0913」從 1 變成 2", arguments=["--write"])
    assert _budget(repo)["suppressions"] == {"PLR0913": 1}


def test_fixed_items_must_be_pruned_and_write_only_lowers(repo, capsys):
    (repo / "wide.py").write_text(WIDE.format(n=1) + WIDE.format(n=2), encoding="utf-8")
    budget = _budget(repo)
    budget["suppressions"]["PLR0913"] = 2
    (repo / "smell-budget.json").write_text(json.dumps(budget), encoding="utf-8")
    assert gate.main([], repo) == 0
    (repo / "wide.py").write_text(WIDE.format(n=1), encoding="utf-8")
    _fails_with(repo, capsys, "已降到 1", "--write")
    assert gate.main(["--write"], repo) == 0 and _budget(repo)["suppressions"] == {"PLR0913": 1}
    (repo / "wide.py").write_text("def narrow(a):\n    return a\n", encoding="utf-8")
    _fails_with(repo, capsys, "wide.py 已經沒有 PLR0913")
    (repo / "pyproject.toml").write_text(_pyproject(per_file=""), encoding="utf-8")
    assert gate.main(["--write"], repo) == 0 and _budget(repo)["suppressions"] == {}
    assert gate.main([], repo) == 0


@pytest.mark.parametrize("change,expected", [
    ({"lint": 'ignore = ["T201"]\n'}, "豁免「ruff-ignore」從 0 變成 1"),
    ({"top": '[tool.ruff]\nexclude = ["wide.py"]\n\n'}, "豁免「ruff-exclude」從 0 變成 1"),
    ({"per_file": '"wide.py" = ["PLR0913"]\n"*.py" = ["T201"]'}, "豁免「ruff-per-file-rules-off」從 0 變成 1"),
    ({"per_file": '"wide.py" = ["PLR0913"]\n"gone.py" = ["C901"]'}, "「gone.py」不是存在的檔案"),
    ({"lint": 'dummy-variable-rgx = ".*"\n'}, "守門不認得 [tool.ruff.lint] 的「dummy-variable-rgx」"),
    ({"lint": "[tool.ruff.lint.mccabe]\nmax-complexity = 21\n"}, "max-complexity 設成 21"),
])
def test_loosening_the_configuration_fails(repo, capsys, change, expected):
    (repo / "pyproject.toml").write_text(_pyproject(**change), encoding="utf-8")
    _fails_with(repo, capsys, expected)


def test_dropping_a_rule_or_unpinning_ruff_fails(repo, capsys):
    text = _pyproject()
    (repo / "pyproject.toml").write_text(text.replace('"T20", ', ""), encoding="utf-8")
    _fails_with(repo, capsys, "select 少了 T20")
    (repo / "pyproject.toml").write_text(text.replace("ruff==0.17.6", "ruff"), encoding="utf-8")
    _fails_with(repo, capsys, "必須釘死 ruff 的版本")


def test_unwired_gate_and_second_config_fail(repo, capsys):
    (repo / ".github" / "workflows" / "ci.yml").write_text("- run: pytest -q\n", encoding="utf-8")
    (repo / "tests" / "test_smell_gate.py").unlink()
    (repo / "tests" / "ruff.toml").write_text("[lint]\nselect = []\n", encoding="utf-8")
    _fails_with(repo, capsys, "CI 必須執行 ruff check --ignore-noqa", "smell_gate.py --base",
                "tests/test_smell_gate.py 必須執行", "tests/ruff.toml 會蓋過根目錄的 ruff 設定")


def test_budget_may_not_be_looser_than_the_base_commit(repo, capsys):
    _fails_with(repo, capsys, "找不到基準提交 HEAD", arguments=["--base", "HEAD"])
    _git(repo, "add", "-A", ":!smell-budget.json")
    _git(repo, "commit", "-q", "-m", "before the gate")
    assert gate.main(["--base", "HEAD"], repo) == 0, "a base commit without a budget is skipped"
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    assert gate.main(["--base", "HEAD"], repo) == 0
    (repo / "wide.py").write_text(WIDE.format(n=1) + WIDE.format(n=2), encoding="utf-8")
    budget = _budget(repo)
    budget["suppressions"]["PLR0913"] = 2
    budget["tools"] = []
    (repo / "smell-budget.json").write_text(json.dumps(budget), encoding="utf-8")
    assert gate.main([], repo) == 0, "a hand-raised budget matches the code, so only the base check can object"
    _fails_with(repo, capsys, "相對 HEAD 的基準「PLR0913」從 1 變成 2", "守門工具 ruff 被移除了",
                arguments=["--base", "HEAD"])


def test_fallback_parser_reads_the_ruff_tables_like_tomllib(monkeypatch):
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    parsed = gate.parse_ruff_tables(text)
    assert "T20" in parsed["lint"]["select"] and parsed["lint"]["mccabe"]["max-complexity"] == 20
    assert parsed["lint"]["per-file-ignores"]["scripts/*.py"] == ["T201"]
    if gate.tomllib is not None:
        assert parsed == gate.tomllib.loads(text)["tool"]["ruff"]
    monkeypatch.setattr(gate, "tomllib", None)
    assert gate.load_ruff_config(ROOT) == parsed


def test_fallback_parser_handles_comments_and_refuses_what_it_cannot_read():
    parsed = gate.parse_ruff_tables(
        '[project]\ndependencies = [\n  "a",\n]\n[[tool.uv.index]]\nname = "x"\n'
        '[tool.ruff]  # top\nexclude = ["a#b.py"]  # not part of the value\n'
        '[tool.ruff.lint.per-file-ignores]\n"tests/[ab]*.py" = [\n  "ARG",  # reason\n  "T201",\n]\n'
        '[tool.other]\nvalue = {inline = "table"}\n')
    assert parsed == {"exclude": ["a#b.py"], "lint": {"per-file-ignores": {"tests/[ab]*.py": ["ARG", "T201"]}}}
    with pytest.raises(ValueError, match="後備解析看不懂"):
        gate.parse_ruff_tables('[tool.ruff.lint]\nper-file-ignores = { "a.py" = ["T201"] }\n')
