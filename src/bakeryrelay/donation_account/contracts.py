from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class SurplusFunnel:
    available: int
    recalled: int
    admitted: int
    shown: int
    isolated: int
    quota_refused: int = 0

    def verify(self):
        if self.isolated<0 or self.quota_refused<0:
            raise ValueError('候选量守恒校验失败')
        if not self.available>=self.recalled>=self.admitted>=self.shown>=0:
            raise ValueError('候选量守恒校验失败')

    @property
    def status(self):
        if self.shown:
            return '可复核'
        if not self.available:
            return '快照为空'
        if not self.recalled:
            return '未召回候选'
        if self.admitted<=0:
            return '候选均未放行'
        return '核验名额已用尽'


@dataclass(frozen=True, slots=True)
class Judgment:
    graded: dict[str,int]
    label: str

    @property
    def positives(self):
        return frozenset(key for key,grade in self.graded.items() if grade>0)
