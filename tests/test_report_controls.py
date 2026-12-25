from threading import Event

import pytest

from seo_pulse_mcp.report import build_weekly_report
from test_weekly_report import FakeGA4, FakeGSC, gsc_row, settings, with_explicit_zero_days


def test_one_property_read_preserves_rolling_baseline_and_week_boundaries():
    gsc = FakeGSC(with_explicit_zero_days([gsc_row(day, clicks=count) for day, count in [
        ("2026-09-06", 99), ("2026-09-07", 4), ("2026-09-28", 2), ("2026-10-04", 1),
        ("2026-10-05", 3), ("2026-10-11", 7), ("2026-10-12", 88)]]))
    report = build_weekly_report(gsc, FakeGA4([]), settings(), end_date="2026-10-11")
    totals = report["totals"]["gsc"]
    assert [totals[key]["clicks"] for key in ("current", "previous", "baseline_weekly_avg")] == [10, 3, 1.75]
    assert [(start, end) for start, end, dims in gsc.calls if dims == ["date"]] == [
        ("2026-09-07", "2026-10-11")]
    assert len([dims for _, _, dims in gsc.calls if "query" in dims]) == 3



def test_sources_overlap_after_the_first_successful_search_read():
    analytics_started = Event()

    class Search(FakeGSC):
        def query(self, start_date, end_date, dimensions, filters=None):
            if self.calls:
                assert analytics_started.wait(2), "GA4 stayed queued behind all GSC calls"
            return super().query(start_date, end_date, dimensions, filters)

    class Analytics(FakeGA4):
        def report(self, start_date, end_date):
            analytics_started.set()
            return super().report(start_date, end_date)

    build_weekly_report(Search([]), Analytics([]), settings(), end_date="2026-10-11")


def test_inaccessible_site_stops_before_querying_analytics():
    class Unavailable(FakeGSC):
        def query(self, start_date, end_date, dimensions, filters=None):
            raise PermissionError("site unavailable")

    class Analytics(FakeGA4):
        def report(self, start_date, end_date):
            pytest.fail("GA4 ran before the chosen GSC site was verified")

    with pytest.raises(PermissionError, match="site unavailable"):
        build_weekly_report(Unavailable([]), Analytics([]), settings(), end_date="2026-10-11")


def test_failed_search_stops_the_next_analytics_period():
    calls = []

    class Search(FakeGSC):
        def query(self, start_date, end_date, dimensions, filters=None):
            if self.calls:
                raise PermissionError("lost search access")
            return super().query(start_date, end_date, dimensions, filters)

    class Analytics(FakeGA4):
        def report(self, start_date, end_date):
            calls.append(start_date)
            return []

    with pytest.raises(PermissionError, match="lost search access"):
        build_weekly_report(Search([]), Analytics([]), settings(), end_date="2026-10-11")
    assert calls == ["2026-10-05"]


def test_failed_analytics_stops_later_search_reads():
    gsc = FakeGSC([])

    class Analytics(FakeGA4):
        def report(self, start_date, end_date):
            raise PermissionError("lost analytics access")

    with pytest.raises(PermissionError, match="lost analytics access"):
        build_weekly_report(gsc, Analytics([]), settings(), end_date="2026-10-11")
    assert [dims for _, _, dims in gsc.calls] == [["date", "query", "page"]] * 2
