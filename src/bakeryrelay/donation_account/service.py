from collections import defaultdict
from hashlib import sha256
import json
from .contracts import SurplusFunnel
from .metrics import aggregate,judgments,measure


def trace(form,ledger,matches,decisions,listings,quota=None):
    accepted={allocation.key for allocation in decisions.admitted}
    refused={allocation.key for allocation in decisions.rejected}
    returned=[listing.key for listing in listings.ordered]
    held=[listing.key for listing in listings.alternatives]
    recalled={allocation.key for allocation in matches.results}
    quota_refused=frozenset(row.key for row in quota.refused) if quota is not None else frozenset()
    quota_allowed=frozenset(row.key for row in quota.admitted) if quota is not None else frozenset()
    if quota is not None and quota_allowed != accepted:
        raise ValueError('名额放行集与派送准入集不一致')
    if quota is not None and quota_refused & accepted:
        raise ValueError('名额拒绝站点混入派送结果')
    if recalled != (accepted|refused|quota_refused):
        raise ValueError('审核候选未对应召回记录')
    groups={'available':len(ledger.rows),'recalled':len(matches.results),'admitted':len(accepted),
            'shown':len(returned),'isolated':len(ledger.isolated),'quota_refused':len(quota_refused)}
    fan=SurplusFunnel(**groups)
    fan.verify()
    if accepted&refused or len(accepted)+len(refused)+len(quota_refused)!=fan.recalled:
        raise ValueError('漏斗未能对账')
    if set(returned+held)!=accepted or len(returned+held)!=len(accepted):
        raise ValueError('展示集与准入集不相符')
    causes=defaultdict(int)
    for result in decisions.rejected:
        causes[result.reasons[0]]+=1
    if quota is not None:
        causes['核验名额已满']+=len(quota_refused)
    source=json.dumps(form.surplus_lot,sort_keys=True,ensure_ascii=False)
    record=sha256()
    for value in (ledger.stamp,form.as_of.isoformat(),form.text,source,str(form.top_k),
                  json.dumps(returned,ensure_ascii=False),
                  quota.ticket_id if quota is not None else ''):
        raw=value.encode('utf-8')
        record.update(len(raw).to_bytes(4,'big'))
        record.update(raw)
    audit={'donation_dispatch_id':record.hexdigest()[:16],'status':fan.status,'counts':groups,
           'first_causes':dict(causes),'not_recalled':fan.available-fan.recalled,
           'not_shown':len(held),'selection_order':returned,'snapshot_stamp':ledger.stamp}
    if quota is not None:
        audit['quota_ticket']=quota.ticket_id
        audit['quota_ledger']=quota.ledger_after.as_receipt()
    return audit


def evaluate_results(observed,samples,cutoff):
    scorebook={}
    for sample in samples:
        matches=observed[sample['key']]
        expected=judgments(sample['label'],sample['judgments'])
        scorebook[sample['key']]=measure([receiver['id'] for receiver in matches['results']],matches['baseline'],expected,cutoff)
    return aggregate(list(scorebook.values()))
