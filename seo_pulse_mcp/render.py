"""Chat-ready checkups and Markdown weekly reports based on the computed metrics."""
from .branding import DISPLAY_NAME, footer
from .caller import current_caller
from .rules import RULE_LABELS

POSITION_RULES = {"A4", "A6"}
RATE_RULES = {"A5"}
ENTITY_LABELS = {"site": "全站", "Google organic vs GSC": "GA4 Google 自然搜尋 vs GSC 點擊"}
SUMMARY_PLACEHOLDER = "> 由 AI 依下方數字撰寫 3 句內摘要。"
ADVICE_PLACEHOLDER = "> 由 AI 依「異常與機會」撰寫最多 5 條建議：頁面／查詢、本週／上週／變化%、可能原因（假設）、動作、規則 ID。"


def _cell(value):
    return str(value).replace("|", "\\|").replace("\n", " ")


def _number(value):
    if value is None:
        return "—"
    if isinstance(value, float) and not value.is_integer():
        return f"{value:,.1f}"
    return f"{int(value):,}"


def _percent(value):
    return "—" if value is None else f"{value * 100:.2f}%"


def _position(value):
    return "—" if value is None else f"{value:.1f}"


def _change(value):
    return "無法計算" if value is None else f"{value:+.1f}%".replace("+-", "-")


def _verdict(metric, values, status):
    if status != "comparable":
        return f"{metric}是否增減，目前無法判斷。"
    pct = values["change_pct"]
    if pct is None:
        return f"{metric}前期為零，無法計算變化百分比。"
    if pct == 0:
        return f"{metric}與前期持平。"
    direction = "減少" if pct < 0 else "增加"
    amount = f"{abs(pct):.1f}%" if abs(pct) >= 0.05 else "不到 0.1%"
    return f"{metric}比前期{direction} {amount}。"


def _checkup_evidence(result):
    metrics = result["metrics"]
    if result["question"] == "google_outcomes":
        events, rate = metrics["key_events"], metrics["events_per_100_sessions"]
        values = f'關鍵事件前期 {_number(events["previous"])} 次，本期 {_number(events["current"])} 次。'
        if rate["previous"] is not None and rate["current"] is not None:
            values += f'每百次工作階段分別有 {_number(rate["previous"])} 和 {_number(rate["current"])} 次關鍵事件。'
        return values + "事件合計無法證明訂單變化或因果關係。"
    if result["question"] != "search" or not result["decision"]["can_compare"]:
        return ""
    labels = (("impressions", "曝光", _number), ("position", "平均排名", _position), ("ctr", "點閱率", _percent))
    changes = []
    for key, label, fmt in labels:
        pair = metrics[key]
        if pair["previous"] is not None and pair["current"] is not None:
            changes.append(f'{label} {fmt(pair["previous"])} → {fmt(pair["current"])}')
    return "，".join(changes) + "。" if changes else ""


def render_checkup(result):
    """Use only the selected source. Never calculate a missing change from raw counts."""
    key, label = {"search": ("clicks", "Google 搜尋點擊"), "traffic": ("sessions", "工作階段"),
                  "actions": ("key_events", "GA4 記錄的關鍵事件"),
                  "google_outcomes": ("sessions", "Google 自然搜尋工作階段")}[result["question"]]
    values = result["metrics"][key]
    marker = "【示範資料】" if result["fixture"] else ""
    parts = [marker + _verdict(label, values, result["status"])]
    observations = []
    for period in ("previous", "current"):
        dates = result["periods"][period]
        count = "次數未知" if values[period] is None else f"記錄到 {_number(values[period])} 次"
        observations.append(f'{dates["start"]} 至 {dates["end"]} {count}')
    parts.append(f'依據 {result["source"]} 的 {result["site"]} 資料，' + "，".join(observations) + "。")
    parts.append(_checkup_evidence(result))
    channel = result["channel_change"]
    if channel:
        name = "自然搜尋" if channel["channel"] == "Organic Search" else channel["channel"]
        parts.append(f'兩期都有資料的管道中，{name}變動最大，從 {_number(channel["previous"])} 次變為 '
                     f'{_number(channel["current"])} 次。')
    if result["status"] != "comparable":
        parts.extend(result["limits"])
    if key == "key_events":
        parts.append("關鍵事件包含多種動作，無法直接推算訂單或詢問量。")
    parts.append(result["next_step"])
    return "\n\n".join((parts[0], "".join(parts[1:-1]), parts[-1]))


def _table(header, rows):
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(_cell(c) for c in row) + " |" for row in rows]
    return lines


def _finding_value(rule, value):
    if rule in RATE_RULES:
        return _percent(value)
    if rule in POSITION_RULES:
        return _position(value)
    return _number(value)


def _totals(report):
    gsc, ga4 = report["totals"]["gsc"], report["totals"]["ga4"]
    base = gsc.get("baseline_weekly_avg") or {}
    gsc_rows = []
    for key, label, fmt in [("clicks", "點擊", _number), ("impressions", "曝光", _number),
                            ("ctr", "CTR", _percent), ("position", "平均排名", _position)]:
        gsc_rows.append([label, fmt(gsc["current"][key]), fmt(gsc["previous"][key]),
                         _change(gsc["change_pct"][key]), fmt(base[key]) if key in base else "—"])
    ga4_rows = [[label, _number(ga4["current"][key]), _number(ga4["previous"][key]), _change(ga4["change_pct"][key])]
                for key, label in [("sessions", "Sessions"), ("organic_sessions", "自然搜尋 sessions"),
                                   ("google_organic_sessions", "Google 自然搜尋 sessions"),
                                   ("ai_sessions", "AI 來源 sessions"), ("key_events", "關鍵事件")]]
    return (["### Google Search Console", ""] + _table(["指標", "本週", "上週", "變化", "前四週平均"], gsc_rows)
            + ["", "### GA4（已排除測試主機）", ""] + _table(["指標", "本週", "上週", "變化"], ga4_rows))


def _quality(report):
    lines = [f"- {w}" for w in report["warnings"]]
    lines += [f"- 未評估 {item['rules']}：{item['reason']}" for item in report["not_evaluated"]]
    if not lines:
        lines.append("- 未列出品質警示；不代表所有資料均已驗證。")
    scope = report.get("data_scope", {})
    if scope:
        gsc, ga4 = scope["gsc"], scope["ga4"]
        lines.append(f"- GSC 日期時區：{gsc['timezone']}；全站總數來自不含 query／page 的屬性控制查詢。")
        lines.append(f"- GA4 資源時區：本週 {ga4['current_timezone'] or '未知'}、上週 {ga4['previous_timezone'] or '未知'}；"
                     f"僅含正式主機：{'、'.join(ga4['production_hosts'])}。")
        lines.append("- — 表示未知或不適用；無法計算包括缺少比較資料與零基期，並非負 100%。")
    q_now, q_old = report["data_quality"]["current"], report["data_quality"]["previous"]
    lines.append(f"- GA4 排除 sessions：本週 {_number(q_now['excluded_sessions'])}（{q_now['excluded_ratio']:.1%}），"
                 f"上週 {_number(q_old['excluded_sessions'])}（{q_old['excluded_ratio']:.1%}）。")
    return lines


def _findings(report):
    findings = report["findings"]
    if not findings:
        return ["本週沒有觸發任何規則。"]
    lines = []
    for priority in ("P0", "P1", "P2"):
        group = [f for f in findings if f["priority"] == priority]
        if not group:
            continue
        rows = [[f["rank"], f"{f['rule']} {RULE_LABELS.get(f['rule'], '')}".strip(), ENTITY_LABELS.get(f["entity"], f["entity"]),
                 _finding_value(f["rule"], f["current"]), _finding_value(f["rule"], f["previous"]),
                 _change(f["change_pct"]), f"{f['confidence']:.1f}"] for f in group]
        lines += [f"### {priority}", ""] + _table(["#", "規則", "對象", "本週", "上週", "變化", "信心"], rows) + [""]
        lines += [f"- {f['rule']} {f['entity']}：{f['evidence_note']}" for f in group if f.get('evidence_note')]
    if len(findings) < report["findings_total"]:
        lines.append(f"僅列出前 {len(findings)} 筆，共 {report['findings_total']} 筆。")
    return lines


def _movers(items, label):
    if not items:
        return ["本週沒有資料。"]
    rows = [[i["entity"], _number(i["clicks"]), _number(i["previous_clicks"]), _number(i["impressions"]),
             _position(i['position'])] for i in items]
    return _table([label, "點擊", "上週點擊", "曝光", "平均排名"], rows)


def render_markdown(report):
    periods = report["periods"]
    span = lambda p: f"{p['start']} – {p['end']}"
    lines = [f"# {DISPLAY_NAME}", ""]
    if report.get("fixture"):
        lines += ["> 以下為假資料示範。", ""]
    lines += [f"網站：{report['site']}｜本週 {span(periods['current'])}｜上週 {span(periods['previous'])}｜日期選擇時區 {report['timezone']}", ""]
    sections = [("本週摘要", [SUMMARY_PLACEHOLDER]), ("關鍵數字", _totals(report)), ("資料品質", _quality(report)),
                ("異常與機會", _findings(report)), ("熱門頁面", _movers(report["top_pages"], "頁面")),
                ("熱門查詢", _movers(report["top_queries"], "查詢")), ("下週建議", [ADVICE_PLACEHOLDER])]
    for title, body in sections:
        while body and body[-1] == "":
            body = body[:-1]
        lines += [f"## {title}", ""] + body + [""]
    edition = "cloud" if current_caller() is not None else "local"
    return "\n".join(lines + ["---", "", footer(edition)]) + "\n"
