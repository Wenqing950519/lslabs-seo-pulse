"""Deterministic A1–A14 evaluation. gsc holds diagnostic rows; gsc_site controls totals.
current.baseline is the preceding four-week average snapshot (not their sum).
Without a baseline, A1/A2/A8 are skipped rather than inventing evidence.
A13 requires an explicit cross_source_comparable flag and property controls.
"""
import json
import math
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlsplit
from .ga4_metrics import ai_sessions, key_events, organic_sessions
from .hosts import clean_hosts
from .rules import RULES
from .settings import load_settings


def canonical_page(value, origin):
    url = urlsplit(value)
    host = (url.hostname or '').removeprefix('www.')
    canonical = urlsplit(origin)
    if host == canonical.hostname:
        return origin.rstrip('/') + (url.path.rstrip('/') or '/') + (('?' + url.query) if url.query else '')
    return value.rstrip('/')


def aggregate(rows, dimension=None, origin='https://example.com'):
    groups = {}
    for row in rows:
        if dimension and dimension not in row:
            continue
        key = canonical_page(row[dimension], origin) if dimension == 'page' else row.get(dimension, 'site')
        item = groups.setdefault(key, dict(clicks=0, impressions=0, position=0))
        item['clicks'] += row.get('clicks', 0)
        item['impressions'] += row.get('impressions', 0)
        item['position'] += row.get('position', 0) * row.get('impressions', 0)
    for item in groups.values():
        item['position'] = item['position'] / item['impressions'] if item['impressions'] else 0
        item['ctr'] = item['clicks'] / item['impressions'] if item['impressions'] else 0
    return groups


@dataclass
class _Evidence:
    """What one rule observed: the two values it compares, the volume held against the
    rule's minimum, and the per-period stats that size the traffic impact."""
    now: float | None
    old: float | None
    volume: float
    new_stats: dict | None = None
    old_stats: dict | None = None
    scope: str | None = None
    note: str | None = None
    observation: bool = False


@dataclass
class _Periods:
    """Both periods as the site-level rules read them: property totals and host-cleaned GA4 rows."""
    site: dict
    old_site: dict
    ga: list
    old_ga: list
    ga_evaluable: bool


class _Evaluation:
    """Rule settings resolved for one run, and the findings collected so far."""

    def __init__(self, cfg, mins, thresholds, benchmarks):
        self.cfg, self.mins, self.thresholds, self.benchmarks = cfg, mins, thresholds, benchmarks
        self.findings = []
        self.severity = {a: ('high' if a in ('A1','A2','A10','A11') else
                             'low' if a in ('A6','A13') else 'info' if a in ('A8','A12','A14') else 'medium')
                         for a in mins}

    def emit(self, rule, entity, evidence):
        mins, severity, findings = self.mins, self.severity, self.findings
        now, old, volume = evidence.now, evidence.old, evidence.volume
        if volume < mins[rule]:
            return
        comparable = now is not None and old is not None and not evidence.observation
        impact_known = comparable and bool(evidence.new_stats) and bool(evidence.old_stats)
        new_stats, old_stats = evidence.new_stats or {}, evidence.old_stats or {}
        # Click difference; if neither period has clicks, use impressions / 10.
        delta = abs(new_stats.get('clicks', 0) - old_stats.get('clicks', 0)) if impact_known else 0
        if impact_known and not (new_stats.get('clicks', 0) or old_stats.get('clicks', 0)):
            delta = abs(new_stats.get('impressions', 0) - old_stats.get('impressions', 0)) / 10
        minimum = mins[rule]
        confidence = 1.0 if volume >= minimum * 3 else .8 if volume >= minimum * 1.5 else .6
        weight = {'high': 3, 'medium': 2, 'low': 1, 'info': .5}[severity[rule]]
        findings.append(dict(rule=rule, entity=entity, severity=severity[rule], current=now,
                             previous=old, change_pct=(now / old - 1) * 100 if comparable and old else None,
                             traffic_impact=delta, confidence=confidence,
                             score=weight * (math.log10(1 + delta) + 1) * confidence if impact_known else 0,
                             scope=evidence.scope or ('returned_details' if rule in ('A3','A4','A5','A6','A7','A8','A9')
                                                      else 'property_control' if rule in ('A1','A2') else 'filtered_ga4'),
                             possible_cause='需人工確認內容、搜尋需求或追蹤設定',
                             recommendation='檢查對應頁面／查詢及資料來源後提出修正建議'))
        if evidence.note:
            findings[-1]['evidence_note'] = evidence.note


def _control_rows(snapshot):
    controls = (snapshot or {}).get('gsc_site') or []
    # A caller must not relabel query/page detail as a property control.
    return controls if all('page' not in r and 'query' not in r for r in controls) else []


def _ga4_comparable(current, previous):
    qualities = [(snapshot.get('data_quality') or {}) for snapshot in (current, previous)]
    current_zone, previous_zone = (quality.get('time_zone') for quality in qualities)
    matching_zones = bool(current_zone) and current_zone == previous_zone
    metadata_verified = matching_zones and all(quality.get('ga4_evaluable') is True for quality in qualities)
    caller_verified = all(snapshot.get('ga4_evaluable') is True for snapshot in (current, previous))
    ga_evaluable = (metadata_verified or caller_verified) and all(
        snapshot.get('ga4_evaluable') is not False and quality.get('ga4_evaluable') is not False
        for snapshot, quality in zip((current, previous), qualities, strict=True))
    # Explicit caller verification cannot override known metadata limitations.
    if any('time_zone' in quality for quality in qualities):
        ga_evaluable = ga_evaluable and matching_zones
    return ga_evaluable


def _drop(now, old, amount):
    return old > 0 and now <= old * (1 - amount) + 1e-12


def _site_rules(run, periods, base_site):
    site, old_site, thresholds = periods.site, periods.old_site, run.thresholds
    for rule, metric in [('A1','clicks'), ('A2','impressions')]:
        n, o, base = site.get(metric), old_site.get(metric), base_site.get(metric)
        if None not in (n, o, base) and _drop(n, o, thresholds[rule]) and _drop(n, base, thresholds['baseline_drop']):
            run.emit(rule, 'site', _Evidence(n, o, o, site, old_site))


def _detail_rules(run, current, previous, origin):
    rows, old_rows = current.get('gsc', []), previous.get('gsc', [])
    baseline = current.get('baseline')
    thresholds, benchmarks = run.thresholds, run.benchmarks
    for dimension in ('page', 'query'):
        new, old = aggregate(rows, dimension, origin), aggregate(old_rows, dimension, origin)
        base = aggregate(baseline.get('gsc', []), dimension, origin) if baseline is not None else {}
        for entity in sorted(new.keys() | old.keys()):
            n, o = new.get(entity, {}), old.get(entity, {})
            # Keep one-period observations (including A7/A8), not paired deltas from partial weeks.
            if n and current.get('gsc_comparable') is False:
                o = {}
            nc, oc = n.get('clicks', 0), o.get('clicks', 0)
            ni, oi = n.get('impressions', 0), o.get('impressions', 0)
            if dimension == 'page':
                if n and o and _drop(nc, oc, thresholds['A3']): run.emit('A3', entity, _Evidence(nc, oc, oc, n, o))
                continue
            if 0 < o.get('position', 0) <= 10 and n.get('position', 0) > 10:
                run.emit('A4', entity, _Evidence(n['position'], o['position'], oi, n, o))
            pos = n.get('position', 0)
            expected = benchmarks['1'] if pos <= 1 else benchmarks['2-3'] if pos <= 3 else benchmarks['4-10']
            if 0 < pos <= 10 and n['ctr'] < expected * thresholds['A5']:
                run.emit('A5', entity, _Evidence(n['ctr'], o.get('ctr'), ni, n, o))
            if 11 <= pos <= 20: run.emit('A6', entity, _Evidence(pos, o.get('position'), ni, n, o))
            if not n and o:
                run.emit('A7', entity, _Evidence(None, oi, oi, n, o,
                                                 note='本期查詢明細未回傳；不能據此認定曝光歸零。'))
            if n and baseline is not None and entity not in old and entity not in base:
                run.emit('A8', entity, _Evidence(ni, None, ni, n, o,
                                                 note='本期明細觀察到此查詢，前期與 baseline 未回傳；不代表首次獲得曝光。'))


def _noncanonical_rule(run, rows, origin):
    canonical = urlsplit(origin)
    bad = {}
    for row in rows:
        page = row.get('page')
        if page:
            url = urlsplit(page)
            if url.scheme != canonical.scheme or url.netloc != canonical.netloc:
                bad.setdefault(page, []).append(row)
    for page, values in sorted(bad.items()):
        n = aggregate(values)['site']
        run.emit('A9', page, _Evidence(n['impressions'], None, n['impressions'], n,
                                       note='本期回傳明細中觀察到非正式網址，未建立跨期比較。'))


def _ga4_rules(run, periods):
    ga, old_ga, thresholds = periods.ga, periods.old_ga, run.thresholds
    for rule, count in [('A10', organic_sessions), ('A11', key_events),
                        ('A12', lambda rows: ai_sessions(rows, run.cfg['ai_sources']))]:
        if not periods.ga_evaluable or not ga or not old_ga:
            continue
        n, o = count(ga), count(old_ga)
        trigger = _drop(n, o, thresholds[rule]) if rule != 'A12' else (o == 0 and n > 0 or o > 0 and abs(n-o) + 1e-12 >= o * thresholds[rule])
        if trigger: run.emit(rule, 'site', _Evidence(n, o, max(n,o) if rule == 'A12' else o, periods.site, periods.old_site))


def _cross_source_rule(run, periods, current):
    site, old_site, ga = periods.site, periods.old_site, periods.ga
    mins, thresholds = run.mins, run.thresholds
    clicks, sessions = site.get('clicks', 0), organic_sessions(ga, source='google')
    if (periods.ga_evaluable and ga and site and old_site and current.get('cross_source_comparable') is True
            and clicks >= mins['A13'] and sessions >= mins['A13'] and abs(clicks-sessions) > clicks * thresholds['A13']):
        run.emit('A13', 'Google organic vs GSC', _Evidence(
            sessions, clicks, min(clicks,sessions), site, old_site,
            scope='explicit_cross_source_comparison',
            note='呼叫端明確確認期間、時區與網站範圍可比較；點擊與 sessions 仍是不同指標。'))


def _daily_gap_rule(run, site_rows, ga_rows):
    for source, data, metric in [('gsc', site_rows, 'impressions'), ('ga4', ga_rows, 'sessions')]:
        daily = {}
        for row in data:
            if 'date' in row:
                day = date.fromisoformat(row['date'])
                daily[day] = daily.get(day, 0) + row.get(metric, 0)
        for day in sorted(daily):
            middle = day + timedelta(days=1)
            if daily[day] > 0 and daily.get(day + timedelta(days=2), 0) > 0 and daily.get(middle, 0) == 0:
                run.emit('A14', f'{source}:{middle}', _Evidence(
                    daily.get(middle), daily[day], 0,
                    scope='property_control' if source == 'gsc' else 'filtered_ga4', observation=True,
                    note='此日無回傳或為零，前後日有觀測；不能據此判定資料缺漏或追蹤故障。'))


def _ranked(findings, quality):
    findings.sort(key=lambda a: (a['rule'] != 'A9', -a['score'], a['rule'], a['entity']))
    for rank, item in enumerate(findings, 1):
        item['rank'] = rank
        item['priority'] = ('P0' if item['rule'] == 'A9' or rank <= 2 and item['severity'] == 'high'
                            else 'P2' if item['rule'] in ('A5','A6','A8','A12','A14') or item['severity'] == 'low' else 'P1')
        item['data_quality'] = quality
    return findings


def detect_anomalies(current, previous, rules=None, settings=None):
    settings = settings or load_settings()
    cfg = {**RULES, **(rules or {})}
    mins = {**RULES['minimums'], **cfg['minimums']}
    thresholds = {**RULES['thresholds'], **cfg['thresholds']}
    path = cfg.get('ctr_benchmarks_path') or settings.ctr_benchmarks_path
    benchmarks = json.loads(Path(path or Path(__file__).parent / 'config/ctr_benchmarks.json').read_text(encoding='utf-8'))['expected_ctr_by_position']
    benchmarks = cfg.get('expected_ctr_by_position', benchmarks)
    origin = rules['canonical_origin'] if rules and 'canonical_origin' in rules else settings.canonical_origin
    hosts = cfg['production_hosts'] if rules and 'production_hosts' in rules else None
    ga, quality = clean_hosts(current.get('ga4', []), hosts, settings)
    # Rows from ga4_compare_weeks are already cleaned; keep the quality measured on the raw rows.
    quality = current.get('data_quality') or quality
    old_ga, _ = clean_hosts(previous.get('ga4', []), hosts, settings)
    baseline = current.get('baseline')
    site_rows, old_site_rows = _control_rows(current), _control_rows(previous)
    site = aggregate(site_rows).get('site', {})
    old_site = aggregate(old_site_rows).get('site', {})
    if current.get('gsc_comparable') is False:
        # Keep raw dates for A14, but don't use partial totals for A1/A2 or GA4 ranking.
        site, old_site = {}, {}
    base_site = aggregate(_control_rows(baseline)).get('site', {})
    periods = _Periods(site, old_site, ga, old_ga, _ga4_comparable(current, previous))
    run = _Evaluation(cfg, mins, thresholds, benchmarks)
    _site_rules(run, periods, base_site)
    _detail_rules(run, current, previous, origin)
    _noncanonical_rule(run, current.get('gsc', []), origin)
    _ga4_rules(run, periods)
    _cross_source_rule(run, periods, current)
    _daily_gap_rule(run, site_rows, ga if periods.ga_evaluable else [])
    return _ranked(run.findings, quality)
