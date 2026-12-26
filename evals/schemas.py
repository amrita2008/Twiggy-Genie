"""Shared data schemas for evaluation records."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any


class Verdict(StrEnum):
    PASS = "PASS"
    FAIL = "FAIL"
    BLOCKED = "BLOCKED"
    ERROR = "ERROR"
    NOT_MEASURED = "NOT_MEASURED"


class Severity(StrEnum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"


@dataclass
class EvalRecord:
    test_id: str
    category: str
    layer: str
    input: Any
    expected: Any
    actual: Any
    verdict: Verdict
    failure_reason: str | None = None
    tool_calls: list[str] = field(default_factory=list)
    latency_ms: float | None = None
    tokens: dict[str, int] | None = None
    model: str | None = None
    config: dict[str, Any] = field(default_factory=dict)
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())


@dataclass
class RunSummary:
    layer: str
    total: int
    passed: int
    failed: int
    blocked: int
    not_measured: int
    critical_violations: int
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())
    seed: int | None = None
    repeat: int = 1


@dataclass
class Metric:
    name: str
    value: float | None
    unit: str = ""
    note: str = ""


@dataclass
class Scorecard:
    dimension: str
    evidence: str
    value: float | None
    verdict: Verdict
    limitation: str = ""
