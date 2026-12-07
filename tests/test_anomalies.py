from copy import deepcopy
import json
import pytest
from seo_pulse_mcp.anomalies import detect_anomalies, aggregate


def row(clicks=30, impressions=200, position=5, **kw):
    return dict(query='查詢',page='https://example.com/',clicks=clicks,impressions=impressions,position=position,**kw)


def ga(sessions=40, events=10, source='google', **kw):
    return dict(hostName='example.com',sessions=sessions,keyEvents=events,
                sessionDefaultChannelGroup='Organic Search',sessionSource=source,**kw)


def sync_controls(snapshot):
    # Existing rule fixtures intentionally give controls the same values as their details.
    # Regression fixtures below supply these independently to test the source boundary.
    snapshot['gsc_site'] = [{k: v for k, v in r.items() if k not in ('query', 'page')}
                            for r in snapshot.get('gsc', [])]
    return snapshot


def snapshot(g=None,a=None):
    return sync_controls(dict(gsc=g or [],ga4=a or [],
                              data_quality={'ga4_evaluable': True, 'time_zone': 'Asia/Taipei'}))


def _gsc_case(rule, now, old):
    if rule=='A1': now['gsc'][0]['clicks']=21
    if rule=='A2': now['gsc'][0]['impressions']=140
    if rule=='A3': now['gsc'][0]['clicks']=15
    if rule=='A4': now['gsc'][0]['position']=10.01
    if rule=='A5': now['gsc'][0]['clicks']=3
    if rule=='A6': now['gsc'][0]['position']=11
    if rule=='A7': now['gsc']=[]
    if rule=='A8': old['gsc']=[]; now['baseline']['gsc']=[]
    if rule=='A9': now['gsc'][0]['page']='http://www.example.com/'
    if rule=='A14': now['gsc']=[row(date='2026-10-01'),row(date='2026-10-03')]


def _ga4_case(rule, now, old):
    if rule=='A10': now['ga4'][0]['sessions']=28
    if rule=='A11': now['ga4'][0]['keyEvents']=6
    if rule=='A12': old['ga4']=[ga(10,source='chatgpt.com')]; now['ga4']=[ga(15,source='chatgpt.com')]
    if rule=='A13': now['ga4'][0]['sessions']=46;now['cross_source_comparable']=True


def case(rule):
    old=snapshot([row()], [ga()]); now=deepcopy(old)
    now['baseline']=deepcopy(old)
    _gsc_case(rule, now, old)
    _ga4_case(rule, now, old)
    sync_controls(now);sync_controls(old);sync_controls(now['baseline'])
    return now,old


@pytest.mark.parametrize('rule',[f'A{i}' for i in range(1,15)])
def test_each_trigger(rule):
    now,old=case(rule)
    assert rule in {a['rule'] for a in detect_anomalies(now,old)}


@pytest.mark.parametrize('rule',[f'A{i}' for i in range(1,15)])
def test_each_nontrigger(rule):
    old=snapshot([row()], [ga()]); now=deepcopy(old); now['baseline']=deepcopy(old)
    if rule=='A13': now['cross_source_comparable']=True
    assert rule not in {a['rule'] for a in detect_anomalies(now,old)}


@pytest.mark.parametrize('rule',[f'A{i}' for i in range(1,14)])
def test_each_minimum(rule):
    now,old=case(rule)
    assert rule not in {a['rule'] for a in detect_anomalies(now,old,{'minimums':{rule:10000}})}


@pytest.mark.parametrize('rule,field,value',[
 ('A1','clicks',21.001),('A2','impressions',140.001),('A3','clicks',15.001),
 ('A4','position',10),('A5','clicks',4),('A6','position',20.01)])
def test_gsc_boundaries(rule,field,value):
    now,old=case(rule);now['gsc'][0][field]=value
    sync_controls(now)
    assert rule not in {a['rule'] for a in detect_anomalies(now,old)}


@pytest.mark.parametrize('rule,field,value',[
 ('A10','sessions',28.001),('A11','keyEvents',6.001),('A12','sessions',14.999),('A13','sessions',45)])
def test_ga_boundaries(rule,field,value):
    now,old=case(rule);now['ga4'][0][field]=value
    assert rule not in {a['rule'] for a in detect_anomalies(now,old)}


def test_baseline_required_and_new_baseline_query():
    now,old=case('A1');now.pop('baseline')
    assert 'A1' not in {a['rule'] for a in detect_anomalies(now,old)}
    now,old=case('A8');now['baseline']=deepcopy(now);now['baseline'].pop('baseline',None)
    assert 'A8' not in {a['rule'] for a in detect_anomalies(now,old)}


def test_normalization_weighted_position():
    rows=[row(10,100,5),row(20,200,8)]
    rows[1]['page']='http://www.example.com/'
    result=aggregate(rows,'page')['https://example.com/']
    assert result==dict(clicks=30,impressions=300,position=7,ctr=.1)


def test_ctr_override(tmp_path,monkeypatch):
    p=tmp_path/'ctr.json';p.write_text(json.dumps({'expected_ctr_by_position':{'1':0,'2-3':0,'4-10':0}}))
    monkeypatch.setenv('SEO_PULSE_CTR_BENCHMARKS_PATH',str(p))
    assert 'A5' not in {a['rule'] for a in detect_anomalies(*case('A5'))}


def test_priorities_score_and_determinism():
    now,old=case('A1');now['gsc'][0]['page']='http://example.com/'
    now['ga4'][0]['sessions']=10
    result=detect_anomalies(now,old)
    assert result==detect_anomalies(now,old)
    assert result[0]['rule']=='A9' and result[0]['priority']=='P0'
    for item in result:
        assert item['priority'] in {'P0','P1','P2'}
        assert item['confidence'] in {.6,.8,1}
    assert [a['score'] for a in result[1:]]==sorted([a['score'] for a in result[1:]],reverse=True)


def test_a14_zero_and_no_edge_inference():
    now,old=case('A14');now['gsc_site'].insert(1,control(0,0,'2026-10-02'))
    assert 'A14' in {a['rule'] for a in detect_anomalies(now,old)}
    now['gsc_site']=now['gsc_site'][:2]
    assert 'A14' not in {a['rule'] for a in detect_anomalies(now,old)}


@pytest.mark.parametrize('rule,volume',[
 ('A1',20),('A2',200),('A3',10),('A4',20),('A5',100),('A6',50),
 ('A7',30),('A8',20),('A9',1),('A10',30),('A11',5),('A12',5),('A13',20)])
def test_actual_minimum_boundary(rule,volume):
    def build(v):
        now,old=case(rule)
        n=now['gsc'][0] if now['gsc'] else None
        o=old['gsc'][0] if old['gsc'] else None
        if rule=='A1': o['clicks']=v;n['clicks']=v*.7
        elif rule=='A2': o['impressions']=v;n['impressions']=v*.7
        elif rule=='A3': o['clicks']=v;n['clicks']=v*.5
        elif rule=='A4': o['impressions']=v
        elif rule=='A5': n['impressions']=v;n['clicks']=0
        elif rule=='A6': n['impressions']=v
        elif rule=='A7': o['impressions']=v
        elif rule in ('A8','A9'): n['impressions']=v
        elif rule=='A10': old['ga4'][0]['sessions']=v;now['ga4'][0]['sessions']=v*.7
        elif rule=='A11': old['ga4'][0]['keyEvents']=v;now['ga4'][0]['keyEvents']=v*.6
        elif rule=='A12': old['ga4'][0]['sessions']=v/1.5;now['ga4'][0]['sessions']=v
        elif rule=='A13': n['clicks']=v;now['ga4'][0]['sessions']=v*2
        sync_controls(now);sync_controls(old)
        return now,old
    assert rule in {a['rule'] for a in detect_anomalies(*build(volume))}
    assert rule not in {a['rule'] for a in detect_anomalies(*build(volume-.001))}


def test_a12_zero_baseline_and_decline():
    now,old=case('A12');old['ga4'][0]['sessions']=0;now['ga4'][0]['sessions']=5
    item=next(a for a in detect_anomalies(now,old) if a['rule']=='A12')
    assert item['change_pct'] is None and item['priority']=='P2'
    old['ga4'][0]['sessions']=10
    assert 'A12' in {a['rule'] for a in detect_anomalies(now,old)}


def test_a14_ga4_missing_day_after_host_cleaning():
    old=snapshot()
    now=snapshot(a=[ga(date='2026-10-01'),ga(date='2026-10-03'),
                    {**ga(date='2026-10-02'),'hostName':'localhost'}])
    assert any(a['entity']=='ga4:2026-10-02' for a in detect_anomalies(now,old))


def test_score_formula_confidence_and_opportunity():
    import math
    now,old=case('A3')
    item=next(a for a in detect_anomalies(now,old) if a['rule']=='A3')
    assert item['confidence']==1
    assert item['score']==2*(math.log10(16)+1)
    now,old=case('A5')
    assert next(a for a in detect_anomalies(now,old) if a['rule']=='A5')['priority']=='P2'


# Regression coverage for property totals versus incomplete diagnostic rows.
def control(clicks=100, impressions=1000, day='2026-10-01'):
    return dict(date=day, clicks=clicks, impressions=impressions, position=5)


def test_site_rules_use_control_rows_instead_of_diagnostic_totals():
    old = {'gsc': [row(100, 1000)], 'gsc_site': [control()]}
    now = {'gsc': [row(10, 100)], 'gsc_site': [control()],
           'baseline': {'gsc': [row(100, 1000)], 'gsc_site': [control()]}}
    assert not {'A1', 'A2'} & {f['rule'] for f in detect_anomalies(now, old)}


@pytest.mark.parametrize('controls', [None, []])
def test_missing_control_rows_do_not_imply_site_zero(controls):
    old = {'gsc': [row()], 'gsc_site': [control()]}
    now = {'gsc': [], 'baseline': {'gsc': [row()], 'gsc_site': [control()]}}
    if controls is not None:
        now['gsc_site'] = controls
    assert not {'A1', 'A2', 'A13'} & {f['rule'] for f in detect_anomalies(now, old)}


def test_missing_detail_row_is_unknown_not_page_drop_or_query_zero():
    old = {'gsc': [row()], 'gsc_site': [control()]}
    now = {'gsc': [], 'gsc_site': [control()],
           'baseline': {'gsc': [row()], 'gsc_site': [control()]}}
    findings = detect_anomalies(now, old)
    assert 'A3' not in {f['rule'] for f in findings}
    missing = next(f for f in findings if f['rule'] == 'A7')
    assert missing['current'] is None and missing['change_pct'] is None
    assert missing['traffic_impact'] == 0 and missing['score'] == 0
    assert missing['scope'] == 'returned_details' and missing['evidence_note']


def test_newly_observed_query_has_unknown_previous_value():
    now = {'gsc': [row()], 'baseline': {'gsc': []}}
    new = next(f for f in detect_anomalies(now, {'gsc': []}) if f['rule'] == 'A8')
    assert new['previous'] is None and new['change_pct'] is None
    assert new['scope'] == 'returned_details'
    assert new['traffic_impact'] == 0 and new['score'] == 0


@pytest.mark.parametrize('explicit_zero', [False, True])
def test_gsc_gap_is_control_based_low_priority_observation(explicit_zero):
    controls = [control(day='2026-10-01'), control(day='2026-10-03')]
    if explicit_zero:
        controls.insert(1, control(0, 0, '2026-10-02'))
    now = {'gsc': [], 'gsc_site': controls}
    item = next(f for f in detect_anomalies(now, {}) if f['rule'] == 'A14')
    assert item['current'] == (0 if explicit_zero else None)
    assert item['severity'] == 'info' and item['priority'] == 'P2'
    assert item['scope'] == 'property_control' and item['evidence_note']
    assert item['change_pct'] is None and item['score'] == 0


def test_detail_gap_cannot_declare_a_site_data_gap():
    now = {'gsc': [row(date='2026-10-01'), row(date='2026-10-03')]}
    assert 'A14' not in {f['rule'] for f in detect_anomalies(now, {})}


def test_a13_requires_explicit_comparability_and_uses_property_clicks():
    old = {'gsc': [row()], 'gsc_site': [control()], 'ga4': [ga(100)],
           'data_quality': {'ga4_evaluable': True, 'time_zone': 'Asia/Taipei'}}
    now = deepcopy(old)
    now['ga4'] = [ga(200)]
    assert 'A13' not in {f['rule'] for f in detect_anomalies(now, old)}
    now['cross_source_comparable'] = True
    item = next(f for f in detect_anomalies(now, old) if f['rule'] == 'A13')
    assert item['previous'] == 100
    now['ga4'] = [ga(100)]
    assert 'A13' not in {f['rule'] for f in detect_anomalies(now, old)}


@pytest.mark.parametrize('unusable_period', ['current', 'previous'])
def test_bad_ga4_quality_skips_ga4_comparisons_and_gap(unusable_period):
    old = {'gsc_site': [control()], 'ga4': [ga(100, 50)], 'ga4_evaluable': True}
    now = {'gsc_site': [control()], 'cross_source_comparable': True, 'ga4_evaluable': True,
           'ga4': [ga(10, 1, date='2026-10-01'), ga(10, 1, date='2026-10-03')]}
    (now if unusable_period == 'current' else old)['ga4_evaluable'] = False
    findings = detect_anomalies(now, old)
    assert not {'A10', 'A11', 'A12', 'A13'} & {f['rule'] for f in findings}
    assert not any(f['rule'] == 'A14' and f['entity'].startswith('ga4:') for f in findings)


@pytest.mark.parametrize('empty_period', ['current', 'previous'])
def test_empty_ga4_period_cannot_imply_zero_traffic(empty_period):
    old = {'ga4': [ga(100, 50, source='chatgpt.com')], 'ga4_evaluable': True}
    now = deepcopy(old)
    (now if empty_period == 'current' else old)['ga4'] = []
    assert not {'A10', 'A11', 'A12'} & {f['rule'] for f in detect_anomalies(now, old)}


@pytest.mark.parametrize('unusable_period', ['current', 'previous'])
def test_nested_ga4_quality_cannot_be_overridden_by_top_level_true(unusable_period):
    old = {'gsc_site': [control()], 'ga4': [ga(100, 50)], 'ga4_evaluable': True}
    now = {'gsc_site': [control()], 'cross_source_comparable': True, 'ga4_evaluable': True,
           'ga4': [ga(10, 1, date='2026-10-01'), ga(10, 1, date='2026-10-03')]}
    (now if unusable_period == 'current' else old)['data_quality'] = {'ga4_evaluable': False}
    findings = detect_anomalies(now, old)
    assert not {'A10', 'A11', 'A12', 'A13'} & {f['rule'] for f in findings}
    assert not any(f['rule'] == 'A14' and f['entity'].startswith('ga4:') for f in findings)


@pytest.mark.parametrize('current_tz,previous_tz', [
    ('Asia/Taipei', 'America/Los_Angeles'), (None, 'Asia/Taipei'),
    ('Asia/Taipei', None), (None, None), ('', 'Asia/Taipei')])
def test_ga4_unknown_or_changed_timezone_blocks_comparison(current_tz, previous_tz):
    old = {'gsc_site': [control()], 'ga4': [ga(100, 50)], 'ga4_evaluable': True,
           'data_quality': {'ga4_evaluable': True, 'time_zone': previous_tz}}
    now = {'gsc_site': [control()], 'ga4': [ga(20, 1)], 'ga4_evaluable': True,
           'cross_source_comparable': True, 'data_quality': {'ga4_evaluable': True, 'time_zone': current_tz}}
    assert not {'A10', 'A11', 'A12', 'A13'} & {f['rule'] for f in detect_anomalies(now, old)}


def test_ga4_matching_known_timezone_keeps_valid_comparison():
    now, old = case('A10')
    now['data_quality'] = old['data_quality'] = {'ga4_evaluable': True, 'time_zone': 'Asia/Taipei'}
    assert 'A10' in {f['rule'] for f in detect_anomalies(now, old)}


def test_missing_ga4_quality_cannot_imply_a_clean_comparison():
    old = {'gsc_site': [control()], 'ga4': [ga(100, 50)]}
    now = {'gsc_site': [control()], 'cross_source_comparable': True,
           'ga4': [ga(10, 1, date='2026-10-01'), ga(10, 1, date='2026-10-03')]}
    findings = detect_anomalies(now, old)
    assert not {'A10', 'A11', 'A12', 'A13'} & {f['rule'] for f in findings}
    assert not any(f['rule'] == 'A14' and f['entity'].startswith('ga4:') for f in findings)


@pytest.mark.parametrize('quality', [{}, {'ga4_evaluable': True}, {'time_zone': 'Asia/Taipei'}])
def test_incomplete_ga4_quality_is_not_verified(quality):
    now, old = case('A10')
    now['data_quality'] = deepcopy(quality)
    old['data_quality'] = deepcopy(quality)
    assert 'A10' not in {f['rule'] for f in detect_anomalies(now, old)}


def test_explicit_caller_verification_allows_ga4_comparison_without_metadata():
    now = {'ga4': [ga(20)], 'ga4_evaluable': True}
    old = {'ga4': [ga(100)], 'ga4_evaluable': True}
    assert 'A10' in {f['rule'] for f in detect_anomalies(now, old)}
