from copy import deepcopy

import pytest

from bakeryrelay.flow import run_search
from bakeryrelay.settings import case_records, source_records
from bakeryrelay.surplus_descriptor.service import parse
from bakeryrelay.surplus_descriptor.contracts import RequestError
from bakeryrelay.dispatch_quota.allocation import choose, combined_value
from bakeryrelay.dispatch_quota.service import gate, build_ticket, QUOTA_EXHAUSTED


def quota_request(quota, case='primary'):
    payload = deepcopy(case_records()[{'primary': 0, 'secondary': 1, 'exception': 2}[case]]['request'])
    payload['criteria']['clearance_quota'] = quota
    return payload


def test_knapsack_balances_relevance_against_box_yield():
    # 名额只够两个站点：高对口小容量与低对口大容量共存时，不能只按相关性截断。
    candidates = (('topical_a', 0.95, 2), ('topical_b', 0.90, 2), ('broad', 0.40, 12))
    chosen, plan = choose(candidates, 2, 12)
    assert chosen == {'broad', 'topical_a'}
    assert plan['deliverable_boxes'] == 14


def test_knapsack_prefers_more_boxes_on_equal_value():
    candidates = (('a', 0.80, 4), ('b', 0.80, 9))
    chosen, _ = choose(candidates, 1, 12)
    assert chosen == {'b'}


def test_knapsack_is_deterministic_and_order_invariant():
    candidates = (('a', 0.70, 5), ('b', 0.70, 5), ('c', 0.70, 5))
    first, plan_first = choose(candidates, 2, 12)
    second, plan_second = choose(tuple(reversed(candidates)), 2, 12)
    assert first == second
    assert plan_first == plan_second


def test_combined_value_is_bounded_and_scaled():
    value, evidence = combined_value(1.0, 12, 12)
    assert evidence['combined_value'] == value
    assert 0 <= value <= 1_000_000


def test_capacity_limits_admissions_and_records_refusals():
    flow = run_search(quota_request(2), source_records())
    assert len(flow.quota.admitted) == 2
    assert {row.key for row in flow.quota.refused} == {'D-32', 'D-41'}
    assert all(row.reason == QUOTA_EXHAUSTED for row in flow.quota.refused)
    assert flow.quota.ledger_after.as_receipt() == {'ticket_id': flow.quota.ticket_id, 'capacity': 2,
                                                     'occupied': ['D-11', 'D-15'], 'used': 2, 'remaining': 0}


def test_hard_rule_rejected_sites_never_reach_dispatch():
    events = source_records()
    flow = run_search(quota_request(1), events)
    # 重新跑无名额流程，取得完整的收货硬约束拒绝集。
    hard_blocked = {row.key for row in run_search(deepcopy(case_records()[0]['request']), events).eligibility.rejected}
    dispatched = {row.key for row in flow.quota.admitted} | {row.key for row in flow.selection.ordered}
    assert hard_blocked.isdisjoint(dispatched)
    assert {'D-24', 'D-63', 'D-57', 'D-45'} <= hard_blocked


def test_retry_does_not_double_charge_verified_sites():
    events = source_records()
    payload = quota_request(2)
    first = run_search(payload, events)
    occupied_first = first.quota.ledger_after.occupied
    second = run_search(payload, events, ledgers=(first.quota.ledger_after,))
    assert second.quota.ticket_id == first.quota.ticket_id
    assert {row.key for row in second.quota.admitted if row.evidence['reused_quota']} == set(occupied_first)
    assert second.quota.ledger_after.occupied == occupied_first
    assert all(not row.evidence['reused_quota'] for row in second.quota.refused)


def test_retry_with_remaining_slots_fills_only_new_sites():
    events = source_records()
    first = run_search(quota_request(3), events)
    # 手工构造一个只登记了单站点的台账，模拟部分核过的批单重试。
    from bakeryrelay.dispatch_quota.contracts import QuotaLedger
    ticket = build_ticket(first.request)
    partial = QuotaLedger(ticket, 3, ('D-11',))
    second = run_search(quota_request(3), events, ledgers=(partial,))
    keys = {row.key: row.evidence['reused_quota'] for row in second.quota.admitted}
    assert keys['D-11'] is True
    assert sum(1 for reused in keys.values() if not reused) == 2
    assert len(second.quota.ledger_after.occupied) == 3


def test_capacity_larger_than_pool_admits_everyone():
    flow = run_search(quota_request(30), source_records())
    assert flow.quota.refused == ()
    assert len(flow.quota.admitted) == 4
    assert flow.quota.ledger_after.as_receipt()['remaining'] == 26


def test_quota_conserves_funnel_counts():
    flow = run_search(quota_request(2), source_records())
    counts = flow.receipt()['audit']['counts']
    hard_rejected = len(flow.eligibility.rejected)
    assert counts['recalled'] == counts['admitted'] + counts['quota_refused'] + hard_rejected
    assert counts['quota_refused'] == 2
    assert flow.receipt()['audit']['status'] == '可复核'


def test_request_without_quota_keeps_original_path():
    payload = deepcopy(case_records()[0]['request'])
    flow = run_search(payload, source_records())
    assert flow.quota is None
    assert flow.stage('quota') == {'enabled': False}
    assert 'quota' not in flow.receipt()


def test_ticket_stable_for_same_batch_and_distinct_across_batches():
    order = parse(quota_request(2))
    same = parse(quota_request(2))
    other_payload = quota_request(2, 'secondary')
    assert build_ticket(order) == build_ticket(same)
    assert build_ticket(order) != build_ticket(parse(other_payload))


def test_invalid_quota_is_request_error():
    for bad_value in (0, 31):
        payload = quota_request(bad_value)
        with pytest.raises(RequestError) as info:
            parse(payload)
        assert 'clearance_quota' in info.value.errors


def test_quota_receipt_exposes_value_evidence():
    flow = run_search(quota_request(2), source_records())
    for row in flow.quota.admitted:
        evidence = row.evidence['value_evidence']
        assert 0 <= evidence['box_share'] <= 1
        assert evidence['combined_value'] > 0
