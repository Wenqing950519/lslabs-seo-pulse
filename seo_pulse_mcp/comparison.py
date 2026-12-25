"""Shared evidence requirements for property totals and analytics comparisons."""
from datetime import timedelta

from .connectors.fixture import FixtureGA4Connector


def missing_dates(rows, start, days):
    returned = {row["date"] for row in rows}
    expected = ((start + timedelta(days=i)).isoformat() for i in range(days))
    return [day for day in expected if day not in returned]


def search_scope(older, newer, current_start, days):
    """Count actual dates, never query/page rows or the number of result records."""
    missing = {"previous": missing_dates(older, current_start - timedelta(days=days), days),
               "current": missing_dates(newer, current_start, days)}
    counts = {key: days - len(dates) for key, dates in missing.items()}
    status = "comparable"
    if not min(counts.values()):
        status = "insufficient_data"
    elif any(missing.values()):
        status = "limited"
    return {"returned_days": counts, "missing_dates": missing, "status": status}


def sample_dates(ga4, settings):
    if settings.connector == "fixture" and isinstance(ga4, FixtureGA4Connector):
        dates = [row["date"] for row in ga4.data["ga4"]]
        if dates:
            return {"start": min(dates), "end": max(dates)}
    return None


def outside_sample(sample, start, end):
    return bool(sample and (start < sample["start"] or end > sample["end"]))


def sample_limit(sample):
    return (f'GA4 示範資料僅涵蓋 {sample["start"]} 至 {sample["end"]}，'
            '超出樣本日期的資料未知。')


def analytics_status(older, newer):
    """GA4 can legitimately have no events on a day. Use report quality, not row counts."""
    before, old_quality = older
    after, quality = newer
    if not before or not after:
        return "insufficient_data"
    if not (old_quality["ga4_evaluable"] and quality["ga4_evaluable"]
            and old_quality["time_zone"] and old_quality["time_zone"] == quality["time_zone"]):
        return "limited"
    return "comparable"
