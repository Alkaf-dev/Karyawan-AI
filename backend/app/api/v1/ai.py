from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal

from fastapi import APIRouter
from sqlalchemy import func, select

from app.core.config import settings
from app.core.crypto import token_cipher
from app.core.deps import CurrentUser, DB, PaginationDep, require_business_access, require_superuser
from app.core.errors import NotFoundError, ProviderNotConfiguredError, ValidationError
from app.models.ai import AIModel, AIProvider, AIUsageLog, APIIntegration
from app.models.workflow import Task
from app.schemas.ai import (
    CommandRequest,
    CommandResponse,
    IntegrationOut,
    ModelOut,
    ProviderKeyUpdate,
    ProviderOut,
    ProviderTestRequest,
    UsageOut,
)
from app.services.ai import LLMService, provider_is_configured, resolve_api_key
from app.services.audit import record_audit
from app.services.autonomy import AutonomyService
from app.services.command_center import CommandCenter

router = APIRouter(tags=["ai"])


@router.get("/ai/providers", response_model=list[ProviderOut])
def list_providers(db: DB, user: CurrentUser):
    return db.scalars(select(AIProvider).order_by(AIProvider.priority.asc())).all()


@router.get("/ai/providers/status")
def provider_status(db: DB, user: CurrentUser):
    rows = db.scalars(select(AIProvider).order_by(AIProvider.priority.asc())).all()
    default_provider = settings.default_llm_provider
    return [
        {
            "key": row.key,
            "name": row.name,
            "configured": bool(resolve_api_key(db, row.key)),
            "env_key_present": bool(settings.provider_credentials(row.key)),
            "db_key_present": bool(row.api_key_encrypted),
            "enabled": row.is_enabled,
            "is_default": row.key == default_provider,
        }
        for row in rows
    ]


@router.get("/ai/models", response_model=list[ModelOut])
def list_models(db: DB, user: CurrentUser):
    return db.scalars(select(AIModel).order_by(AIModel.name.asc())).all()


@router.put("/ai/providers/{provider_key}/key")
def set_provider_key(
    provider_key: str, payload: ProviderKeyUpdate, db: DB, user: CurrentUser
):
    require_superuser(user)
    provider = db.scalar(select(AIProvider).where(AIProvider.key == provider_key))
    if not provider:
        raise NotFoundError("AI provider not found")
    provider.api_key_encrypted = token_cipher.encrypt(payload.api_key.strip())
    provider.is_enabled = True
    db.add(provider)
    record_audit(
        db,
        action="ai.provider_key_updated",
        user_id=user.id,
        entity_type="ai_provider",
        entity_id=str(provider.id),
        details={"provider": provider_key},
    )
    db.commit()
    return {"provider": provider_key, "configured": True, "note": "Key stored encrypted at rest."}


@router.delete("/ai/providers/{provider_key}/key")
def clear_provider_key(provider_key: str, db: DB, user: CurrentUser):
    require_superuser(user)
    provider = db.scalar(select(AIProvider).where(AIProvider.key == provider_key))
    if not provider:
        raise NotFoundError("AI provider not found")
    provider.api_key_encrypted = ""
    provider.is_enabled = bool(settings.provider_credentials(provider_key))
    db.add(provider)
    record_audit(
        db,
        action="ai.provider_key_cleared",
        user_id=user.id,
        entity_type="ai_provider",
        entity_id=str(provider.id),
    )
    db.commit()
    return {"provider": provider_key, "configured": provider.is_enabled}


@router.post("/ai/providers/test")
def test_provider(payload: ProviderTestRequest, db: DB, user: CurrentUser):
    require_superuser(user)
    provider = payload.provider.strip() or settings.default_llm_provider
    model = payload.model.strip() or settings.default_llm_model
    if not provider_is_configured(db, provider):
        raise ProviderNotConfiguredError(
            f"Provider '{provider}' has no API key configured.",
            details={"status": "awaiting_credentials"},
        )
    result = LLMService(db).complete(
        [{"role": "user", "content": payload.prompt}],
        provider=provider,
        model=model,
        max_tokens=30,
        request_type="connectivity_test",
    )
    return {
        "provider": result.provider,
        "model": result.model,
        "response": result.text[:500],
        "estimated_cost_usd": str(result.cost_usd),
        "note": "Connectivity test only. Cost figure is an estimate from the local reference table.",
    }


@router.get("/businesses/{business_id}/ai/usage", response_model=list[UsageOut])
def business_usage(
    business_id: uuid.UUID,
    db: DB,
    user: CurrentUser,
    pagination: PaginationDep,
):
    require_business_access(db, user, business_id, minimum_role="manager")
    return db.scalars(
        select(AIUsageLog)
        .where(AIUsageLog.business_id == business_id)
        .order_by(AIUsageLog.created_at.desc())
        .offset(pagination.offset)
        .limit(pagination.limit)
    ).all()


@router.get("/businesses/{business_id}/ai/usage/summary")
def business_usage_summary(business_id: uuid.UUID, db: DB, user: CurrentUser):
    require_business_access(db, user, business_id, minimum_role="manager")
    month = datetime.now(timezone.utc).strftime("%Y-%m")
    rows = db.execute(
        select(
            AIUsageLog.provider,
            AIUsageLog.model,
            func.count(AIUsageLog.id),
            func.coalesce(func.sum(AIUsageLog.input_tokens), 0),
            func.coalesce(func.sum(AIUsageLog.output_tokens), 0),
            func.coalesce(func.sum(AIUsageLog.cost_usd), 0),
        )
        .where(AIUsageLog.business_id == business_id)
        .group_by(AIUsageLog.provider, AIUsageLog.model)
    ).all()
    total = sum((Decimal(str(row[5])) for row in rows), Decimal("0"))
    return {
        "month": month,
        "total_estimated_cost_usd": str(total.quantize(Decimal("0.000001"))),
        "by_model": [
            {
                "provider": provider,
                "model": model,
                "requests": count,
                "input_tokens": int(tokens_in),
                "output_tokens": int(tokens_out),
                "cost_usd": str(Decimal(str(cost))),
            }
            for provider, model, count, tokens_in, tokens_out, cost in rows
        ],
    }


@router.get("/integrations", response_model=list[IntegrationOut])
def list_integrations(db: DB, user: CurrentUser):
    return db.scalars(select(APIIntegration).order_by(APIIntegration.category.asc(), APIIntegration.name.asc())).all()


@router.post("/integrations/{integration_key}/check")
def check_integration(integration_key: str, db: DB, user: CurrentUser):
    require_superuser(user)
    row = db.scalar(select(APIIntegration).where(APIIntegration.key == integration_key))
    if not row:
        raise NotFoundError("Integration not found")
    from app.seeds.bootstrap import ensure_integrations

    ensure_integrations(db)
    db.refresh(row)
    return {
        "key": row.key,
        "status": row.status,
        "notes": row.notes,
        "last_checked_at": row.last_checked_at,
    }


@router.post("/command", response_model=CommandResponse)
def command_center(payload: CommandRequest, db: DB, user: CurrentUser):
    if payload.business_id:
        require_business_access(db, user, payload.business_id, minimum_role="manager")
    result = CommandCenter(db, user).handle(
        payload.command,
        business_id=payload.business_id,
        auto_execute=payload.auto_execute,
    )
    record_audit(
        db,
        action="command_center.command",
        user_id=user.id,
        business_id=payload.business_id,
        entity_type="command",
        entity_id=str(result["command_id"]),
        details={"interpreted_type": result["interpreted_type"], "status": result["status"]},
        commit=True,
    )
    return result


@router.post("/businesses/{business_id}/autonomy/daily-tick")
def daily_tick(business_id: uuid.UUID, db: DB, user: CurrentUser):
    require_business_access(db, user, business_id, minimum_role="admin")
    if not settings.autonomy_enabled:
        return {
            "status": "disabled",
            "reason": "AUTONOMY_ENABLED is false. Set it to true to allow scheduled autonomous operations.",
        }
    results = [r for r in AutonomyService(db).daily_operations_tick() if r.get("business_id") == str(business_id)]
    record_audit(
        db,
        action="autonomy.daily_tick",
        user_id=user.id,
        business_id=business_id,
        details={"results": results},
        commit=True,
    )
    return {"status": "completed", "results": results}


@router.post("/businesses/{business_id}/autonomy/weekly-report")
def weekly_report(business_id: uuid.UUID, db: DB, user: CurrentUser):
    require_business_access(db, user, business_id, minimum_role="admin")
    if not settings.autonomy_enabled:
        return {
            "status": "disabled",
            "reason": "AUTONOMY_ENABLED is false. Set it to true to allow scheduled autonomous operations.",
        }
    results = [r for r in AutonomyService(db).weekly_executive_reports() if r.get("business_id") == str(business_id)]
    return {"status": "completed", "results": results}
