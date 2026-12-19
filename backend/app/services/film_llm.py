"""One JSON call to the free planning model(s). Never falls back to the agent's own (paid) model."""
from __future__ import annotations

import httpx
from sqlalchemy.orm import Session

from app.core.errors import ExternalServiceError, ProviderBusyError, ValidationError
from app.models.business import Business
from app.services.content_factory import ContentFactory


class UnreadableReplyError(ValidationError):
    """The model answered, but not with a JSON object."""


def free_json_call(db: Session, business: Business, *, system: str, prompt: str, max_tokens: int) -> dict:
    factory = ContentFactory(db)
    planners = factory._visual_planners()
    if not planners or not planners[0]:
        raise ValidationError("Model gratis (VISUAL_PLANNING_PROVIDER) belum diatur.")
    busy: ExternalServiceError | None = None
    for planner in planners:
        try:
            result, _ = factory._run_llm(
                business=business,
                role_key="scriptwriter",
                system=system,
                prompt=prompt,
                task_type="script",
                max_tokens=max_tokens,
                provider=planner["provider"],
                model=planner["model"],
            )
        except ProviderBusyError as exc:  # full or out of quota: try the next free backup
            busy = busy or exc
            continue
        except ExternalServiceError as exc:  # a timed-out call: the next free backup may be faster
            if not isinstance(exc.__cause__, httpx.TimeoutException):
                raise
            busy = busy or exc
            continue
        data = result.try_json()
        if not isinstance(data, dict):
            raise UnreadableReplyError("Balasan model tidak bisa dibaca.")
        return data
    assert busy is not None
    raise busy
