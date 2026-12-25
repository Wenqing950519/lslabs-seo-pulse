"""Small, source-specific answers to questions asked by a site owner."""
from collections import defaultdict
from datetime import date, timedelta

from . import comparison
from .connectors.fixture import FixtureGSCConnector
from .report import _change, _gsc_totals, read_ga4_report


QUESTIONS = {
    "traffic": "最近是哪個管道帶來的流量變了？",
    "search": "Google 搜尋帶來的點擊變少了嗎？",
    "actions": "訪客在網站上完成的重要動作變少了嗎？",
}
METRICS = {"sessions": "造訪次數", "clicks": "搜尋點擊", "impressions": "搜尋曝光",
           "ctr": "搜尋結果點閱率", "key_events": "記錄到的關鍵事件"}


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
                                f'未回傳日期維持未知：{"、".join(missing["previous"] + missing["current"])}。')
    keys = ("clicks", "impressions", "ctr")
    result["limits"].append("曝光、點擊與點閱率描述 Google 搜尋結果；變化原因需要再查。")
    next_step = "比較兩期的頁面和搜尋詞，先看哪些頁面少了曝光，或曝光仍在但點擊變少。"
    return keys, before, after, next_step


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
        result["limits"].append("一次造訪以一個工作階段計。管道比較只涵蓋兩期都有回傳的管道。")
        next_step = "查看變動管道的來源與活動記錄，核對宣傳時間或流量標記是否改變。"
    else:
        result["limits"].append("關鍵事件合計涵蓋此資源設定的所有重要動作。實際詢問或訂單數仍需核對事件名稱和業務紀錄。")
        next_step = "請網站管理者確認送出表單或完成購買時記錄的事件名稱，再與同期間的表單或訂單明細核對。"
    return keys, before, after, next_step


def build_checkup(question, gsc, ga4, settings, end_date=None, days=7):
    if question not in QUESTIONS or days not in (7, 28):
        raise ValueError("請選 search、traffic 或 actions，期間為 7 或 28 天。")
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
        keys, before, after, next_step = _search_checkup(result, gsc, settings, days)
    else:
        older, newer = _ga4_scope(result, ga4, settings, sample_dates)
        keys, before, after, next_step = _ga4_metrics(result, question, older, newer)
    result["metrics"] = {key: {"previous": before[key], "current": after[key],
                               "change_pct": _change(after[key], before[key]) if result["status"] == "comparable" else None}
                         for key in keys}
    if result["status"] == "insufficient_data":
        next_step = "至少一期沒有回傳資料。先核對所選網站與日期，或改看較長期間。"
    elif outside_sample:
        next_step = "請選擇兩期皆落在示範資料涵蓋日期內的區間，再比較變化。"
    elif result["status"] == "limited":
        next_step = ("在 Search Console 對照相同網站與日期的成效報表，確認兩期涵蓋的日期。"
                     if question == "search" else "先核對 GA4 的資料品質提示和資源時區，本次僅列出已觀測的數字。")
    result["next_step"] = next_step
    return result
