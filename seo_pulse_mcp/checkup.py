"""Small, source-specific answers to questions asked by a site owner."""
from collections import defaultdict
from datetime import date, timedelta

from . import comparison
from .connectors.fixture import FixtureGSCConnector
from .render import render_checkup
from .report import _change, _gsc_totals, read_ga4_report


QUESTIONS = {
    "traffic": "最近是哪個管道帶來的流量變了？",
    "search": "Google 搜尋帶來的點擊變少了嗎？",
    "actions": "訪客在網站上完成的重要動作變少了嗎？",
    "google_outcomes": "Google 自然搜尋的造訪和關鍵事件如何變化，能確認訂單變化嗎？",
}
METRIC_NOTES = {
    "search": "曝光、點擊與點閱率描述 Google 搜尋結果；變化原因需要再查。",
    "traffic": "一次造訪以一個工作階段計。管道比較只涵蓋兩期都有回傳的管道。",
    "actions": "關鍵事件合計涵蓋此資源設定的所有重要動作。實際詢問或訂單數仍需核對事件名稱和業務紀錄。",
    "google_outcomes": "每百次工作階段的關鍵事件數可以超過 100，無法據此判定訂單、流量品質或因果。",
}


def _channels(rows):
    counts = defaultdict(int)
    for row in rows:
        counts[row["sessionDefaultChannelGroup"]] += row["sessions"]
    return counts


def _search_checkup(result, gsc, settings, days):
    previous, current = result["periods"]["previous"], result["periods"]["current"]
    # No query/page dimension: this is the property control, including anonymized queries.
    rows = gsc.query(previous["start"], current["end"], ["date"])
    older = [row for row in rows if row["date"] < current["start"]]
    newer = [row for row in rows if row["date"] >= current["start"]]
    before, after = _gsc_totals(older), _gsc_totals(newer)
    coverage = comparison.search_scope(older, newer, date.fromisoformat(current["start"]), days)
    counts = coverage["returned_days"]
    result.update(source="Google Search Console", site=settings.gsc_site_url or settings.canonical_origin,
                  scope={"time_zone": "America/Los_Angeles", "aggregation": "byProperty", "returned_days": counts},
                  status=coverage["status"])
    if result["status"] != "comparable":
        missing = coverage["missing_dates"]
        result["scope"]["missing_dates"] = missing
        result["limits"].append(f'每期 {days} 天，前期回傳 {counts["previous"]} 天、本期 {counts["current"]} 天。'
                                f'{"、".join(missing["previous"] + missing["current"])} 未回傳資料。')
    return ("clicks", "impressions", "ctr", "position"), before, after


def _ga4_scope(result, ga4, settings, sample_dates):
    """Read both periods and record what they cover and how far they can be compared."""
    previous, current = result["periods"]["previous"], result["periods"]["current"]
    older, old_quality = read_ga4_report(ga4, previous["start"], previous["end"], settings)
    newer, new_quality = read_ga4_report(ga4, current["start"], current["end"], settings)
    zones = [old_quality["time_zone"], new_quality["time_zone"]]
    status = comparison.analytics_status((older, old_quality), (newer, new_quality))
    hosts = list(settings.production_hosts)
    result.update(source="Google Analytics 4", site=settings.canonical_origin if result["fixture"] else ", ".join(hosts),
                  scope={"production_hosts": hosts, "previous_timezone": zones[0], "current_timezone": zones[1],
                         "excluded_sessions": {"previous": old_quality["excluded_sessions"],
                                               "current": new_quality["excluded_sessions"]}}, status=status)
    result["limits"].extend(dict.fromkeys(old_quality["ga4_warnings"] + new_quality["ga4_warnings"]))
    if sample_dates:
        result["scope"]["sample_dates"] = sample_dates
    if zones[0] != zones[1]:
        result["limits"].append("兩期的 GA4 時區不一致。")
    if old_quality["excluded_sessions"] or new_quality["excluded_sessions"]:
        result["limits"].append(f'已排除所選網域以外的造訪，前期 {old_quality["excluded_sessions"]} 次、本期 '
                                f'{new_quality["excluded_sessions"]} 次。請確認要計入的正式網域。')
    return older, newer


def _ga4_metrics(result, question, older, newer):
    if question == "google_outcomes":
        return _google_outcomes(result, older, newer)
    key, column = ("sessions", "sessions") if question == "traffic" else ("key_events", "keyEvents")
    keys = (key,)
    before = {key: sum(row[column] for row in older) if older else None}
    after = {key: sum(row[column] for row in newer) if newer else None}
    if question == "traffic":
        old, new = _channels(older), _channels(newer)
        paired = sorted(old.keys() & new.keys())
        if result["status"] == "comparable" and paired:
            channel = max(paired, key=lambda name: abs(new[name] - old[name]))
            if new[channel] != old[channel]:
                result["channel_change"] = {"channel": channel, "previous": old[channel], "current": new[channel]}
    return keys, before, after


def _google_totals(rows):
    google = [row for row in rows if row.get("sessionSource") == "google"
              and row.get("sessionDefaultChannelGroup") == "Organic Search"]
    return {key: sum(row[column] for row in google) if google and all(
        row.get(column) is not None for row in google) else None
        for key, column in (("sessions", "sessions"), ("key_events", "keyEvents"))}


def _google_outcomes(result, older, newer):
    result["scope"].update(session_source="google", channel="Organic Search")
    before, after = _google_totals(older), _google_totals(newer)
    if None in before.values() or None in after.values():
        result["status"] = "insufficient_data"
        result["limits"].append("至少一期缺少 Google 自然搜尋列或必要欄位，未回傳的數字未知。")
    for totals in (before, after):
        sessions = totals["sessions"]
        totals["events_per_100_sessions"] = (100 * totals["key_events"] / sessions
                                             if sessions and result["status"] == "comparable" else None)
    return tuple(before), before, after


def _search_priority(metrics):
    clicks, impressions = metrics["clicks"], metrics["impressions"]
    if clicks["current"] >= clicks["previous"]:
        return "monitor", "按頁面比較點擊與曝光，確認全站趨勢是否掩蓋了個別頁面的下滑。"
    if impressions["current"] < impressions["previous"]:
        return "inspect_visibility", "先找曝光減少最多的頁面，再核對該頁搜尋詞的排名變化。"
    return "inspect_ctr", "先找曝光持平或增加、點閱率卻下降的搜尋詞，核對對應的搜尋結果與排名。"


def _priority(result, outside_sample):
    question = result["question"]
    if result["status"] != "comparable" and question == "search":
        missing = result["scope"]["missing_dates"]
        dates = missing["previous"] + missing["current"]
        target = "、".join(dates) if len(dates) <= 3 else "上述未回傳日期"
        return "check_coverage", f"先到 Search Console 確認 {target} 的全站資料是否已回傳，再按原日期比較。"
    if outside_sample:
        return "check_coverage", "先確認示範資料的日期範圍，保留原截止日，待資料齊全再比較。"
    if result["status"] != "comparable":
        return "check_quality", "先核對 GA4 的正式主機、來源、資料品質提示和資源時區。"
    if question == "search":
        return _search_priority(result["metrics"])
    if question == "traffic":
        return "inspect_channels", "查看變動管道的來源與活動記錄，核對宣傳時間或流量標記是否改變。"
    return "verify_outcomes", "先確認購買或表單事件的定義，再按相同期間及來源與後台訂單或詢問明細核對。"


def build_checkup(question, gsc, ga4, settings, end_date=None, days=7):
    if question not in QUESTIONS or days not in (7, 28):
        raise ValueError("請選 search、traffic、actions 或 google_outcomes，期間為 7 或 28 天。")
    fixture = settings.connector == "fixture"
    sample_dates = comparison.sample_dates(ga4, settings) if question != "search" else None
    if sample_dates:
        end_date = end_date or sample_dates["end"]
    elif fixture and question == "search" and end_date is None and isinstance(gsc, FixtureGSCConnector):
        end_date = max((row["date"] for row in gsc.data["gsc"]), default=None)
    end = date.fromisoformat(end_date) if end_date else settings.default_end_date()
    start = end - timedelta(days=days - 1)
    previous = {"start": (start - timedelta(days=days)).isoformat(), "end": (start - timedelta(days=1)).isoformat()}
    current = {"start": start.isoformat(), "end": end.isoformat()}
    outside_sample = comparison.outside_sample(sample_dates, previous["start"], current["end"])
    result = {"question": question, "fixture": fixture, "periods": {"previous": previous, "current": current},
              "limits": [], "channel_change": None}
    if question == "search":
        keys, before, after = _search_checkup(result, gsc, settings, days)
    else:
        older, newer = _ga4_scope(result, ga4, settings, sample_dates)
        keys, before, after = _ga4_metrics(result, question, older, newer)
    result["metrics"] = {key: {"previous": before[key], "current": after[key],
                               "change_pct": _change(after[key], before[key]) if result["status"] == "comparable" else None}
                         for key in keys}
    priority, next_step = _priority(result, outside_sample)
    result["decision"] = {"priority": priority, "end_date": current["end"],
                          "days_per_period": days, "can_compare": result["status"] == "comparable"}
    result["next_step"] = next_step
    result["answer"] = render_checkup(result)
    result["limits"].append(METRIC_NOTES[question])
    return result
