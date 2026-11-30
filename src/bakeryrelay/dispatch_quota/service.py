from hashlib import sha256
import json

from .allocation import choose
from .contracts import QuotaDecision, QuotaLedger, QuotaReview

QUOTA_EXHAUSTED = '核验名额已满'


def build_ticket(order):
    """同一批单（业务条件与快照时点）生成稳定票据号，重试据此命中同一台账。"""
    payload = json.dumps({'as_of': order.as_of.isoformat(), 'text': order.text,
                          'criteria': order.surplus_lot}, sort_keys=True, ensure_ascii=False,
                         separators=(',', ':'), default=str)
    return sha256(payload.encode('utf-8')).hexdigest()[:16]


def _empty_ledger(ticket_id, capacity):
    return QuotaLedger(ticket_id, capacity, ())


def _ledger_for(ticket_id, capacity, history):
    """从历史台账里取本批单票据；票据不同或容量被调整时视为新台账。"""
    for ledger in history or ():
        if ledger.ticket_id == ticket_id and ledger.capacity == capacity:
            known = set(ledger.occupied)
            if len(known) != len(ledger.occupied):
                raise ValueError('台账内站点重复登记')
            return ledger
    return _empty_ledger(ticket_id, capacity)


def gate(eligibility, order, ledgers=()):
    """对通过收货硬约束的站点再做名额核验。

    未通过收货核验的站点不进入本环节，也不会出现在派送结果里。同一批单重试时，
    已核站点直接放行且不重复占用名额；剩余名额用背包在匹配度与可送箱数间平衡。
    """
    capacity = order.surplus_lot['clearance_quota']
    ticket_id = build_ticket(order)
    ledger = _ledger_for(ticket_id, capacity, ledgers)
    already = frozenset(ledger.occupied)
    pool = {decision.key: decision for decision in eligibility.admitted}
    unknown = already - frozenset(pool)
    if unknown:
        raise ValueError(f'台账站点不在本批单准入集：{sorted(unknown)}')

    fresh = tuple(decision for decision in eligibility.admitted if decision.key not in already)
    open_slots = capacity - len(already)
    if open_slots < 0:
        raise ValueError('台账占用超过批单核验容量')
    candidates = tuple((decision.key, decision.relevance, decision.evidence['fit_boxes'])
                       for decision in fresh)
    chosen, plan = choose(candidates, open_slots, order.surplus_lot['boxes'])

    admitted = []
    refused = []
    for decision in eligibility.admitted:
        key = decision.key
        reused = key in already
        allowed = reused or key in chosen
        evidence = dict(decision.evidence)
        evidence['quota_ticket'] = ticket_id
        evidence['reused_quota'] = reused
        if not reused:
            evidence['value_evidence'] = plan['value_table'][key]
        verdict = QuotaDecision(key, decision.title, decision.revision, decision.group, allowed,
                                None if allowed else QUOTA_EXHAUSTED, decision.relevance,
                                decision.evidence['fit_boxes'], ticket_id, evidence)
        (admitted if allowed else refused).append(verdict)

    occupied = tuple(sorted(already | frozenset(decision.key for decision in admitted
                                                if not decision.evidence['reused_quota'])))
    updated = QuotaLedger(ticket_id, capacity, occupied)
    return QuotaReview(tuple(admitted), tuple(refused), capacity, ticket_id, ledger, updated)


def quota_receipt(review):
    payload = review.as_receipt()
    payload['summary'] = {'capacity': review.capacity, 'admitted': len(review.admitted),
                          'refused': len(review.refused),
                          'reused': sum(1 for row in review.admitted if row.evidence['reused_quota']),
                          'deliverable_boxes': sum(row.fit_boxes for row in review.admitted)}
    return payload
