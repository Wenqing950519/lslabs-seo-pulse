#!/usr/bin/env python3
"""壞味道守門的自我檢查：守門仍接在 pytest 與 CI 上，而且豁免沒有變多。

規則見 README「壞味道守門」，標準正本是 LS-Labs 工作區的 docs/code-smell-gate.md。

    python scripts/smell_gate.py                 比對現況與 smell-budget.json
    python scripts/smell_gate.py --base <ref>    另外確認預算沒有比 <ref> 寬鬆
    python scripts/smell_gate.py --write         現況比預算少時，把預算下修到現況

只用標準函式庫。清點既有項目時會呼叫同一個環境裡的 ruff（python -m ruff）。
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10
    tomllib = None

ROOT = Path(__file__).resolve().parent.parent
BUDGET_FILE = "smell-budget.json"
DEFAULT_TOOLS = ["ruff"]
PYTEST_WIRING = "tests/test_smell_gate.py"

# 標準規定的規則集與門檻。pyproject.toml 可以更嚴，不能更鬆。
REQUIRED_RULES = ("F", "E9", "B", "C90", "SIM", "ERA", "T20", "ARG", "S110", "S112", "BLE", "FIX", "PIE", "RET",
                  "PERF", "RUF100", "PLR0911", "PLR0912", "PLR0913", "PLR0915")
LIMITS = {("mccabe", "max-complexity"): 20, ("pylint", "max-args"): 5, ("pylint", "max-branches"): 12,
          ("pylint", "max-returns"): 6, ("pylint", "max-statements"): 50}
# 守門只認得這些 ruff 設定。其他設定（extend-exclude、dummy-variable-rgx 等）可能放寬檢查，出現就算沒過。
KNOWN_KEYS = {
    "": {"lint", "exclude"},
    ".lint": {"select", "ignore", "per-file-ignores", "mccabe", "pylint"},
    ".lint.mccabe": {"max-complexity"},
    ".lint.pylint": {"max-args", "max-branches", "max-returns", "max-statements"},
}
GLOB_CHARS = set("*?[{!")

_TABLE = re.compile(r"\[([A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*)\]")
_ASSIGNMENT = re.compile(r'("(?:[^"\\]|\\.)*"|[A-Za-z0-9_-]+)\s*=\s*(.+)')


def _without_comment(line):
    quoted = escaped = False
    for index, char in enumerate(line):
        if escaped:
            escaped = False
        elif quoted and char == "\\":
            escaped = True
        elif char == '"':
            quoted = not quoted
        elif char == "#" and not quoted:
            return line[:index]
    return line


def _assign(table, statement):
    match = _ASSIGNMENT.fullmatch(statement)
    try:
        key = json.loads(match.group(1)) if match.group(1).startswith('"') else match.group(1)
        table[key] = json.loads(re.sub(r",\s*\]", "]", match.group(2)))
    except (AttributeError, ValueError):
        raise ValueError(f"smell_gate.py 的後備解析看不懂 pyproject.toml 的 ruff 設定：{statement}") from None


def parse_ruff_tables(text):
    """Python 3.10 沒有 tomllib 時的後備解析，只讀 [tool.ruff…] 各表。

    支援這裡實際用到的寫法：雙引號字串、整數、可跨行的字串陣列。看不懂就丟 ValueError，不猜。
    """
    config, table, pending = {}, None, ""
    for raw in text.splitlines():
        line = _without_comment(raw).strip()
        header = None if pending else _TABLE.fullmatch(line)
        if header or (not pending and line.startswith("[[")):
            names = header.group(1).split(".") if header else []
            table = config if names[:2] == ["tool", "ruff"] else None
            for name in names[2:] if table is not None else ():
                table = table.setdefault(name, {})
        elif line and table is not None:
            pending += line
            if pending.count("[") == pending.count("]"):
                _assign(table, pending)
                pending = ""
    return config


def load_ruff_config(root):
    text = (root / "pyproject.toml").read_text(encoding="utf-8")
    if tomllib is not None:
        return tomllib.loads(text).get("tool", {}).get("ruff", {})
    return parse_ruff_tables(text)


def check_config(ruff, failures):
    lint = ruff.get("lint")
    if not isinstance(lint, dict):
        failures.append("pyproject.toml 必須有 [tool.ruff.lint] 設定。")
        return {}
    tables = {"": ruff, ".lint": lint, ".lint.mccabe": lint.get("mccabe", {}), ".lint.pylint": lint.get("pylint", {})}
    for name, table in tables.items():
        failures.extend(
            f"守門不認得 [tool.ruff{name}] 的「{key}」，無法確認它沒有放寬檢查。"
            "確實需要時先問李昇，同意後把它加進 scripts/smell_gate.py 的 KNOWN_KEYS。"
            for key in sorted(set(table) - KNOWN_KEYS[name]))
    selected = lint.get("select", [])
    missing = [rule for rule in REQUIRED_RULES
               if "ALL" not in selected and not any(rule.startswith(code) for code in selected)]
    if missing:
        failures.append(f"[tool.ruff.lint] 的 select 少了 {', '.join(missing)}：不得關掉規則。")
    for (table, key), limit in LIMITS.items():
        value = lint.get(table, {}).get(key, 0)
        if value > limit:
            failures.append(f"{key} 設成 {value}，標準上限是 {limit}：不得調鬆門檻。")
    return lint


def check_single_config(root, failures):
    """ruff 採用離檔案最近的設定檔，所以整個 repo 只能有根目錄 pyproject.toml 這一份 ruff 設定。"""
    listing = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard"],
                             cwd=root, capture_output=True, text=True, encoding="utf-8", check=False)
    for name in listing.stdout.splitlines() if listing.returncode == 0 else ():
        path = root / name
        nested = (path.name == "pyproject.toml" and name != "pyproject.toml" and path.is_file()
                  and "[tool.ruff" in path.read_text(encoding="utf-8"))
        if path.name in ("ruff.toml", ".ruff.toml") or nested:
            failures.append(f"{name} 會蓋過根目錄的 ruff 設定：規則只能寫在根目錄的 pyproject.toml。")


def run_ruff(root, codes, paths, failures):
    """不套用 per-file-ignores 與行內 noqa，回報指定檔案裡這些規則的每一筆。"""
    command = [sys.executable, "-m", "ruff", "check", "--ignore-noqa", "--no-cache", "--exit-zero",
               "--select", ",".join(codes), "--config", "lint.per-file-ignores = {}",
               "--output-format", "json", *paths]
    result = subprocess.run(command, cwd=root, capture_output=True, text=True, encoding="utf-8", check=False)
    try:
        return json.loads(result.stdout)
    except ValueError:
        detail = (result.stderr or result.stdout).strip().splitlines()[-1:] or ["沒有輸出"]
        failures.append(f"無法執行 ruff（{detail[0]}）。請先安裝測試相依套件，例如 uv sync --all-extras。")
        return None


def _relative(root, filename):
    try:
        return Path(filename).resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return filename


def count_listed(root, listed, failures):
    """指定單一檔案的 per-file-ignores 是既有項目的基準：實際清點筆數，檔案或項目不在了就要刪。"""
    present = [(path, code) for path, code in listed if (root / path).is_file()]
    failures.extend(f"per-file-ignores 的「{path}」不是存在的檔案，請刪掉這一筆。"
                    for path in sorted({path for path, _ in listed} - {path for path, _ in present}))
    found = run_ruff(root, sorted({code for _, code in present}), sorted({path for path, _ in present}),
                     failures) if present else []
    if found is None:
        return {}
    totals, used = {}, set()
    for item in found:
        path, rule = _relative(root, item["filename"]), item.get("code") or ""
        entry = next((entry for entry in present if entry[0] == path and rule.startswith(entry[1])), None)
        if entry:
            totals[rule] = totals.get(rule, 0) + 1
            used.add(entry)
    failures.extend(f"{path} 已經沒有 {code}：請刪掉 per-file-ignores 裡這一筆，再執行 "
                    "python scripts/smell_gate.py --write。"
                    for path, code in present if (path, code) not in used)
    return dict(sorted(totals.items()))


def measure(root, failures):
    ruff = load_ruff_config(root)
    lint = check_config(ruff, failures)
    pairs = [(pattern, code) for pattern, codes in lint.get("per-file-ignores", {}).items() for code in codes]
    scoped = [pair for pair in pairs if GLOB_CHARS & set(pair[0])]
    listed = [pair for pair in pairs if not GLOB_CHARS & set(pair[0])]
    return {
        "suppressions": count_listed(root, listed, failures),
        "exemptions": {
            "ruff-exclude": len(ruff.get("exclude", [])),
            "ruff-ignore": len(lint.get("ignore", [])),
            "ruff-per-file-rules-off": len(scoped),
        },
    }


def check_wiring(root, tools, failures):
    workflows = root / ".github" / "workflows"
    ci = "\n".join(path.read_text(encoding="utf-8") for path in sorted(workflows.glob("*.y*ml")))
    pyproject = (root / "pyproject.toml").read_text(encoding="utf-8")
    for tool in tools:
        if f"{tool} check --ignore-noqa" not in ci:
            failures.append(f"CI 必須執行 {tool} check --ignore-noqa。")
        if not re.search(rf'"{re.escape(tool)}==[0-9][^"]*"', pyproject):
            failures.append(f"pyproject.toml 必須釘死 {tool} 的版本（{tool}==x.y.z）。")
    # 比對預設分支而不是前一個提交：一次推多個提交時，放寬藏在前面的提交也查得到。
    if not re.search(r"smell_gate\.py --base origin/[\w./-]+", ci):
        failures.append("CI 必須執行 python scripts/smell_gate.py --base origin/<預設分支>。")
    wiring = root / PYTEST_WIRING
    test = wiring.read_text(encoding="utf-8") if wiring.is_file() else ""
    if "--ignore-noqa" not in test or "smell_gate.py" not in test:
        failures.append(f"{PYTEST_WIRING} 必須執行 ruff check --ignore-noqa 與 scripts/smell_gate.py，"
                        "這樣本機跑 pytest 就會擋下壞味道。")


def compare(label, actual, budget, exact, failures):
    for key in sorted(set(actual) | set(budget)):
        now, allowed = actual.get(key, 0), budget.get(key, 0)
        if now > allowed:
            failures.append(f"{label}「{key}」從 {allowed} 變成 {now}：不得新增豁免，請修掉壞味道本身。")
        elif exact and now < allowed:
            failures.append(f"{label}「{key}」已降到 {now}，請執行 python scripts/smell_gate.py --write "
                            f"下修預算（原為 {allowed}）。")


def compare_all(label, current, reference, exact, failures):
    compare(f"{label}基準", current["suppressions"], reference["suppressions"], exact, failures)
    compare(f"{label}豁免", current["exemptions"], reference["exemptions"], exact, failures)


def write_budget(path, actual, failures):
    previous = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
    if previous:
        compare_all("", actual, previous, False, failures)
    if failures:
        return
    budget = {"tools": previous["tools"] if previous else DEFAULT_TOOLS, **actual}
    path.write_text(json.dumps(budget, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"已寫入 {BUDGET_FILE}")


def read_base_budget(root, ref, failures):
    def git(*arguments):
        return subprocess.run(["git", *arguments], cwd=root, capture_output=True, text=True, encoding="utf-8",
                              check=False)

    # 基準提交讀不到時不能當成「沒有舊預算」放行：只有提交存在、裡面確實沒有預算檔，才略過比較。
    if git("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}").returncode != 0:
        failures.append(f"找不到基準提交 {ref}，無法確認預算沒有放寬（CI 的 checkout 要設 fetch-depth: 0 才拿得到預設分支）。")
        return None
    # 用目錄清單判斷基準提交有沒有預算檔；有檔卻讀不到內容時不能當成沒有。
    listed = git("ls-tree", "--name-only", ref, "--", BUDGET_FILE)
    shown = git("show", f"{ref}:{BUDGET_FILE}")
    if listed.stdout.strip() and shown.returncode != 0:
        failures.append(f"{ref} 有 {BUDGET_FILE} 但讀不到內容，無法確認預算沒有放寬。")
        return None
    if shown.returncode != 0:
        print(f"{ref} 還沒有 {BUDGET_FILE}，略過與基準提交的比較。")
        return None
    return json.loads(shown.stdout)


def check_against_base(root, budget, ref, failures):
    base = read_base_budget(root, ref, failures)
    if base is None:
        return
    compare_all(f"相對 {ref} 的", budget, base, False, failures)
    failures.extend(f"守門工具 {tool} 被移除了。" for tool in base["tools"] if tool not in budget["tools"])


def main(argv=None, root=ROOT):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", metavar="REF", help="另外確認預算沒有比這個提交寬鬆")
    parser.add_argument("--write", action="store_true", help="現況比預算少時，把預算下修到現況")
    args = parser.parse_args(argv)
    failures = []
    check_single_config(root, failures)
    actual = measure(root, failures)
    budget_path = root / BUDGET_FILE
    if args.write:
        write_budget(budget_path, actual, failures)
    elif not budget_path.is_file():
        failures.append(f"找不到 {BUDGET_FILE}，請執行 python scripts/smell_gate.py --write 建立。")
    else:
        budget = json.loads(budget_path.read_text(encoding="utf-8"))
        check_wiring(root, budget["tools"], failures)
        compare_all("", actual, budget, True, failures)
        if args.base:
            check_against_base(root, budget, args.base, failures)
    if failures:
        print("壞味道守門沒過：\n" + "\n".join(f"  - {line}" for line in failures), file=sys.stderr)
        return 1
    print("壞味道守門：通過。")
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="backslashreplace")  # 終端機編碼印不出中文時也不要中斷
    sys.exit(main())
