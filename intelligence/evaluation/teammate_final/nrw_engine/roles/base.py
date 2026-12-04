"""Common output contract for every intelligence role."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from ..utils import jsonable

ROLE_NAMES = ("temporal", "hydraulic", "reports", "impact")


@dataclass
class Evidence:
    code: str                 # machine-readable, e.g. "night_flow_uplift"
    text: str                 # operator-readable, built only from stored values
    value: Any = None
    fields: list[str] = field(default_factory=list)   # stored fields this evidence cites
    direction: str = "+"      # "+" supports suspected loss, "-" argues against, "0" context


@dataclass
class RoleOutput:
    role: str
    dma_id: str
    score: float              # role's probability-like estimate (0..1); impact role: impact level
    confidence: float         # trust in this reading (data quality, freshness, coverage)
    status: str = "ok"        # ok | degraded | missing | error | disabled
    patterns: list[str] = field(default_factory=list)
    evidence: list[Evidence] = field(default_factory=list)
    details: dict = field(default_factory=dict)
    version: str = ""

    def as_dict(self) -> dict:
        return jsonable(asdict(self))

    @property
    def usable(self) -> bool:
        return self.status in ("ok", "degraded") and self.confidence > 0
