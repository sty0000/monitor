from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from .state_machine import EvaluationResult


@dataclass(frozen=True)
class EvaluationOutcome:
    result: EvaluationResult
    events: tuple[dict[str, Any], ...] = ()
    notification: dict[str, Any] | None = None


class AlertEvaluator:
    def __init__(self, evaluate: Callable[..., EvaluationResult]) -> None:
        self._evaluate = evaluate

    def evaluate(self, *args: Any, **kwargs: Any) -> EvaluationOutcome:
        result = self._evaluate(*args, **kwargs)
        events = ({"kind": "alert_evaluated", "state": result.state_name, "alert_key": result.alert_key, "reason": result.reason},)
        notification = None
        if result.alert_key:
            notification = {"alert_key": result.alert_key, "reason": result.reason}
        return EvaluationOutcome(result=result, events=events, notification=notification)
