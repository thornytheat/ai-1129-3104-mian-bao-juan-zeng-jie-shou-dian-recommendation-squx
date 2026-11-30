from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class QuotaDecision:
    """单个站点在本批单名额约束下的核验裁决。"""

    key: str
    title: str
    revision: int
    group: str
    allowed: bool
    reason: str | None
    relevance: float
    fit_boxes: int
    ticket_id: str
    evidence: dict[str, Any]

    def as_receipt(self):
        return {'id': self.key, 'title': self.title, 'revision': self.revision, 'group': self.group,
                'allowed': self.allowed, 'reason': self.reason, 'relevance': round(self.relevance, 6),
                'fit_boxes': self.fit_boxes, 'ticket_id': self.ticket_id, 'evidence': self.evidence}


@dataclass(frozen=True, slots=True)
class QuotaLedger:
    """批单核验台账，按批单票据号记住已占用名额的站点。"""

    ticket_id: str
    capacity: int
    occupied: tuple[str, ...]

    def as_receipt(self):
        return {'ticket_id': self.ticket_id, 'capacity': self.capacity,
                'occupied': list(self.occupied), 'used': len(self.occupied),
                'remaining': max(0, self.capacity-len(self.occupied))}


@dataclass(frozen=True, slots=True)
class QuotaReview:
    """一次核验请求的完整结果，保留放行与拒绝两路。"""

    admitted: tuple[QuotaDecision, ...]
    refused: tuple[QuotaDecision, ...]
    capacity: int
    ticket_id: str
    ledger_before: QuotaLedger
    ledger_after: QuotaLedger

    @property
    def considered(self):
        return len(self.admitted)+len(self.refused)

    def as_receipt(self):
        return {'ticket_id': self.ticket_id, 'capacity': self.capacity,
                'admitted': [row.as_receipt() for row in self.admitted],
                'refused': [row.as_receipt() for row in self.refused],
                'ledger_before': self.ledger_before.as_receipt(),
                'ledger_after': self.ledger_after.as_receipt()}
