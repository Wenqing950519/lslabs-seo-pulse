"""Reports must not turn truncated diagnostics or absent API rows into facts."""
from copy import deepcopy

import pytest

from seo_pulse_mcp import server
from seo_pulse_mcp.report import build_weekly_report
from seo_pulse_mcp.render import render_markdown
from seo_pulse_mcp.settings import load_settings
from test_weekly_report import with_explicit_zero_days


def row(day, clicks, impressions, **extra):
    return dict(date=day, clicks=clicks, impressions=impressions, position=4, **extra)


class ScopedGSC:
    def __init__(self, controls, details):
        self.controls, self.details, self.calls = controls, details, []

    def query(self, start, end, dimensions, filters=None):
        self.calls.append((start, end, dimensions))
        rows = self.controls if dimensions == ['date'] else self.details
        return [dict(r) for r in rows if start <= r['date'] <= end]


def _observed_controls(rows):
    return [{k: r[k] for k in ("date", "clicks", "impressions", "position")}
            for r in with_explicit_zero_days(rows, "2026-10-18")]


class QualityGA4:
    def __init__(self, current=None, previous=None, metadata=None):
        self.current, self.previous = current or [], previous or []
        self.metadata = metadata or {'available': True, 'pages': [{
            'time_zone': 'Asia/Taipei', 'subject_to_thresholding': False,
            'data_loss_from_other_row': False, 'sampling_metadatas': []}]}

    def report(self, start, end):
        return self.current if end == '2026-10-18' else self.previous

    def report_with_metadata(self, start, end):
        return {'rows': self.report(start, end), 'metadata': deepcopy(self.metadata)}


def ga(day, sessions):
    return dict(date=day, hostName='example.com', sessions=sessions, keyEvents=1,
                sessionDefaultChannelGroup='Organic Search', sessionSource='google')


def test_report_totals_and_findings_share_filtered_channel_and_event_counts():
    def rows(day, google, other_search, ai):
        return [
            ga(day, google),
            {**ga(day, other_search), 'sessionSource': 'bing', 'keyEvents': other_search},
            {**ga(day, ai), 'sessionSource': 'custom-ai', 'sessionDefaultChannelGroup': 'Referral'},
            {**ga(day, 100), 'sessionDefaultChannelGroup': 'Paid Search'},
            {**ga(day, 500), 'hostName': 'localhost'},
        ]

    report = build_weekly_report(
        ScopedGSC([], []),
        QualityGA4(rows('2026-10-12', 10, 5, 20), rows('2026-10-05', 40, 15, 5)),
        load_settings({'SEO_PULSE_PRODUCTION_HOSTS': 'example.com'}),
        end_date='2026-10-18', rules={'ai_sources': ['custom-ai']},
    )
    totals = report['totals']['ga4']
    assert totals['current'] == dict(sessions=135, organic_sessions=15,
                                     google_organic_sessions=10, ai_sessions=20, key_events=8)
    findings = {finding['rule']: finding for finding in report['findings']}
    for rule, metric in [('A10', 'organic_sessions'), ('A11', 'key_events'), ('A12', 'ai_sessions')]:
        assert findings[rule]['current'] == totals['current'][metric]
        assert findings[rule]['previous'] == totals['previous'][metric]


def build(gsc, ga4=None):
    settings = load_settings({'SEO_PULSE_PRODUCTION_HOSTS': 'example.com',
                              'SEO_PULSE_GSC_SITE_URL': 'sc-domain:example.com'})
    return build_weekly_report(gsc, ga4 or QualityGA4(), settings, end_date='2026-10-18')


def test_site_totals_and_baseline_do_not_sum_incomplete_diagnostics():
    controls = [row('2026-10-12', 100, 1000), row('2026-10-05', 100, 1000),
                row('2026-09-28', 100, 1000), row('2026-09-21', 100, 1000),
                row('2026-09-14', 100, 1000)]
    details = [row('2026-10-12', 1, 10, query='visible', page='https://example.com/a'),
               row('2026-10-05', 80, 800, query='visible', page='https://example.com/a')]
    report = build(ScopedGSC(_observed_controls(controls), details))
    gsc = report['totals']['gsc']
    assert gsc['current']['clicks'] == gsc['previous']['clicks'] == 100
    assert gsc['current']['ctr'] == .1
    assert gsc['baseline_weekly_avg']['clicks'] == 100
    assert gsc['change_pct']['clicks'] == 0
    assert not {'A1', 'A2'} & {f['rule'] for f in report['findings']}
    assert report['top_queries'][0]['clicks'] == 1
    assert report['data_scope']['gsc']['aggregation'] == 'byProperty'


def test_control_rows_work_without_any_query_page_rows():
    report = build(ScopedGSC([row('2026-10-12', 12, 120)], []))
    assert report['totals']['gsc']['current']['clicks'] == 12
    assert report['top_queries'] == report['top_pages'] == []
    assert report['totals']['gsc']['previous']['clicks'] is None
    assert report['totals']['gsc']['change_pct']['clicks'] is None


def test_empty_rows_are_unknown_in_json_and_markdown_not_zero_or_negative_100():
    report = build(ScopedGSC([row('2026-10-05', 100, 1000)], []))
    assert set(report['totals']['gsc']['current'].values()) == {None}
    assert set(report['totals']['ga4']['current'].values()) == {None}
    assert report['data_scope']['ga4']['periods_comparable'] is False
    skipped = ' '.join(item['rules'] for item in report['not_evaluated'])
    assert 'A14（GSC）' in skipped and 'A14（GA4）' in skipped
    md = render_markdown(report)
    assert '| 點擊 | — | 100 | 無法計算 |' in md
    assert '-100.0%' not in md


def test_explicit_zero_counts_have_undefined_ctr_and_position():
    report = build(ScopedGSC([row('2026-10-12', 0, 0)], []))
    current = report['totals']['gsc']['current']
    assert current == {'clicks': 0, 'impressions': 0, 'ctr': None, 'position': None}
    assert '| CTR | — |' in render_markdown(report)


def test_visible_query_date_gap_does_not_override_complete_property_dates():
    controls = [row(f'2026-10-{d}', 10, 100) for d in range(12, 19)]
    details = [row('2026-10-12', 5, 50, query='q', page='https://example.com/a'),
               row('2026-10-14', 5, 50, query='q', page='https://example.com/a')]
    report = build(ScopedGSC(controls, details))
    assert not any(f['entity'] == 'gsc:2026-10-13' for f in report['findings'])
    assert not any('只有 2/7 天' in w for w in report['warnings'])


def test_ga4_thresholded_empty_response_keeps_reason_and_does_not_report_drop():
    metadata = {'available': True, 'pages': [{'subject_to_thresholding': True,
                 'empty_reason': 'THRESHOLDED', 'time_zone': 'Asia/Taipei'}]}
    report = build(ScopedGSC([], []), QualityGA4(previous=[ga('2026-10-05', 100)], metadata=metadata))
    assert report['data_quality']['current']['ga4_metadata'] == metadata
    assert report['totals']['ga4']['current']['sessions'] is None
    assert not {'A10', 'A11', 'A12', 'A13'} & {f['rule'] for f in report['findings']}
    assert any('THRESHOLDED' in w for w in report['warnings'])
    assert any('門檻' in w for w in report['warnings'])


def test_ga4_metadata_unknown_is_not_a_clean_quality_result():
    report = build(ScopedGSC([], []), QualityGA4(metadata={'available': False, 'pages': []}))
    assert any('GA4' in w and '未取得' in w for w in report['warnings'])
    assert '未發現資料品質問題' not in render_markdown(report)


def test_comparison_requires_verified_scope_and_labels_each_source_timezone():
    report = build(ScopedGSC([row('2026-10-12', 100, 1000)], []),
                   QualityGA4([ga('2026-10-12', 200)], [ga('2026-10-05', 200)]))
    assert 'A13' not in {f['rule'] for f in report['findings']}
    assert any(i['rules'] == 'A13' for i in report['not_evaluated'])
    md = render_markdown(report)
    assert 'America/Los_Angeles' in md and 'Asia/Taipei' in md
    assert '日期選擇時區' in md


def test_ga4_quality_is_available_in_direct_and_comparison_tools(monkeypatch):
    connector = QualityGA4([ga('2026-10-12', 10)], [ga('2026-10-05', 20)])
    monkeypatch.setattr(server, 'get_connectors', lambda *a, **k: (None, connector))
    monkeypatch.setenv('SEO_PULSE_PRODUCTION_HOSTS', 'example.com')
    direct = server.ga4_report('2026-10-12', '2026-10-18', include_metadata=True)
    compared = server.ga4_compare_weeks('2026-10-18')
    assert direct['data_quality']['ga4_metadata'] == connector.metadata
    assert compared['data_quality']['current']['ga4_metadata'] == connector.metadata
    assert compared['data_quality']['previous']['ga4_metadata'] == connector.metadata
    # Preserve the existing default list interface.
    assert isinstance(server.ga4_report('2026-10-12', '2026-10-18'), list)


def test_top_query_without_previous_row_does_not_claim_previous_zero():
    details = [row('2026-10-12', 2, 20, query='q', page='https://example.com/a')]
    report = build(ScopedGSC([row('2026-10-12', 2, 20)], details))
    assert report['top_queries'][0]['previous_clicks'] is None


@pytest.mark.parametrize('pages', [
    [{'time_zone': 'Asia/Taipei'}],
    [{'time_zone': 'Asia/Taipei', 'subject_to_thresholding': True},
     {'time_zone': 'Asia/Taipei', 'subject_to_thresholding': False}],
])
def test_unknown_or_restricted_ga4_quality_preserves_observations_but_not_changes(pages):
    report = build(ScopedGSC([], []), QualityGA4(
        [ga('2026-10-12', 10)], [ga('2026-10-05', 100)],
        metadata={'available': True, 'pages': pages}))
    assert report['totals']['ga4']['current']['sessions'] == 10
    assert report['totals']['ga4']['change_pct']['sessions'] is None
    assert not {'A10', 'A11', 'A12'} & {f['rule'] for f in report['findings']}


def test_ga4_different_period_timezones_disable_comparison():
    class ChangedTimezone(QualityGA4):
        def report_with_metadata(self, start, end):
            result = super().report_with_metadata(start, end)
            if end != '2026-10-18':
                result['metadata']['pages'][0]['time_zone'] = 'America/Los_Angeles'
            return result
    report = build(ScopedGSC([], []), ChangedTimezone(
        [ga('2026-10-12', 10)], [ga('2026-10-05', 100)]))
    assert report['totals']['ga4']['change_pct']['sessions'] is None
    assert not {'A10', 'A11', 'A12'} & {f['rule'] for f in report['findings']}
    assert any('兩期' in w and '時區' in w for w in report['warnings'])


def test_only_excluded_hosts_cannot_establish_zero_production_traffic():
    excluded = {**ga('2026-10-12', 10), 'hostName': 'localhost'}
    report = build(ScopedGSC([], []), QualityGA4(
        [excluded], [ga('2026-10-05', 100)], metadata={'available': True, 'pages': [
            {'time_zone': 'Asia/Taipei', 'subject_to_thresholding': True}]}))
    assert report['totals']['ga4']['current']['sessions'] is None
    assert report['totals']['ga4']['change_pct']['sessions'] is None


def test_property_ctr_and_position_use_exposure_weights_including_baseline():
    controls = [dict(row(day, clicks, impressions), position=position)
                for day in ('2026-10-12', '2026-10-05')
                for clicks, impressions, position in ((50, 100, 2), (50, 900, 10))]
    totals = build(ScopedGSC(_observed_controls(controls), []))['totals']['gsc']
    for period in ('current', 'previous', 'baseline_weekly_avg'):
        assert totals[period]['ctr'] == .1
        assert totals[period]['position'] == 9.2
    assert totals['baseline_weekly_avg']['clicks'] == 25
