from __future__ import annotations

import logging
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import select

from app.services.billing import ensure_plans
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.ai import AIModel, AIProvider, APIIntegration
from app.models.business import Business, BusinessBudget, BusinessGoal
from app.models.monetization import MonetizationModel
from app.seeds.rbac import ensure_owner, ensure_rbac
from app.services.agent_registry import ensure_departments, ensure_global_agents
from app.services.business_setup import initialize_business
from app.services.social import PLATFORM_REGISTRY, ensure_platforms

logger = logging.getLogger("karyawan.seed")

MONETIZATION_MODELS = [
    ("advertising", "Advertising", "Platform ad revenue (requires platform programs and approvals)."),
    ("affiliate", "Affiliate Marketing", "Commission from tracked affiliate links and conversions."),
    ("digital_product", "Digital Products", "Sales of ebooks, templates, courses or other digital goods."),
    ("sponsorship", "Sponsorships", "Brand deals and sponsored content agreements."),
    ("services", "Services", "Productized services delivered by or coordinated with the business."),
]

PROVIDER_CATALOG = [
    ("openai", "OpenAI", "https://api.openai.com/v1", 10),
    ("anthropic", "Anthropic", "https://api.anthropic.com/v1", 20),
    ("gemini", "Google Gemini", "https://generativelanguage.googleapis.com/v1beta", 30),
]

MODEL_CATALOG = {
    "openai": [
        ("gpt-4o-mini", "GPT-4o mini", ["text", "json"], "0.00015", "0.0006", 128000, True),
        ("gpt-4o", "GPT-4o", ["text", "json", "vision"], "0.0025", "0.01", 128000, False),
    ],
    "anthropic": [
        ("claude-3-5-haiku-latest", "Claude 3.5 Haiku", ["text", "json"], "0.0008", "0.004", 200000, True),
        ("claude-3-7-sonnet-latest", "Claude 3.7 Sonnet", ["text", "json"], "0.003", "0.015", 200000, False),
    ],
    "gemini": [
        ("gemini-1.5-flash", "Gemini 1.5 Flash", ["text", "json"], "0.000075", "0.0003", 1000000, True),
        ("gemini-1.5-pro", "Gemini 1.5 Pro", ["text", "json", "vision"], "0.00125", "0.005", 2000000, False),
    ],
}


def _integration_status(setting_flags: list[bool]) -> str:
    return "configured" if all(setting_flags) else "awaiting_credentials"


def ensure_integrations(db: Session) -> None:
    specs = [
        (
            "youtube",
            "YouTube Data + Analytics",
            "social",
            [bool(settings.youtube_client_id), bool(settings.youtube_client_secret)],
            "OAuth client + YouTube Data API + YouTube Analytics API scopes required.",
        ),
        (
            "meta",
            "Meta Graph (Facebook Pages / Instagram)",
            "social",
            [bool(settings.meta_app_id), bool(settings.meta_app_secret)],
            "Meta app review required for production scopes and permissions.",
        ),
        (
            "tiktok",
            "TikTok Content Posting",
            "social",
            [bool(settings.tiktok_client_key), bool(settings.tiktok_client_secret)],
            "Public video posting requires TikTok app audit/approval.",
        ),
        (
            "x",
            "X API v2",
            "social",
            [bool(settings.x_client_id), bool(settings.x_client_secret)],
            "OAuth 2.0 PKCE; API tier determines endpoint availability.",
        ),
        (
            "pinterest",
            "Pinterest API v5",
            "social",
            [bool(settings.pinterest_client_id), bool(settings.pinterest_client_secret)],
            "Analytics may require additional Ads/Analytics access.",
        ),
        (
            "web_search",
            "Web Search Provider",
            "search",
            [bool(settings.web_search_provider), bool(settings.web_search_api_key)],
            "Optional: enables live source retrieval for research (Tavily/Serper).",
        ),
        (
            "openai",
            "OpenAI",
            "ai",
            [bool(settings.openai_api_key)],
            "LLM, image and TTS provider.",
        ),
        (
            "anthropic",
            "Anthropic",
            "ai",
            [bool(settings.anthropic_api_key)],
            "LLM provider.",
        ),
        (
            "gemini",
            "Google Gemini",
            "ai",
            [bool(settings.google_gemini_api_key)],
            "LLM provider.",
        ),
    ]
    for key, name, category, flags, notes in specs:
        row = db.scalar(select(APIIntegration).where(APIIntegration.key == key))
        status = _integration_status(flags)
        if not row:
            row = APIIntegration(
                key=key,
                name=name,
                category=category,
                status=status,
                config={"configured_flags": flags},
                notes=notes,
                last_checked_at=datetime.now(timezone.utc),
            )
            db.add(row)
        else:
            row.name = name
            row.category = category
            row.status = status
            row.config = {"configured_flags": flags}
            row.notes = notes
            row.last_checked_at = datetime.now(timezone.utc)
    db.commit()


def ensure_ai_catalog(db: Session) -> None:
    for key, name, base_url, priority in PROVIDER_CATALOG:
        provider = db.scalar(select(AIProvider).where(AIProvider.key == key))
        enabled = bool(settings.provider_credentials(key))
        if not provider:
            provider = AIProvider(
                key=key, name=name, base_url=base_url, is_enabled=enabled, priority=priority
            )
            db.add(provider)
            db.flush()
        else:
            provider.name = name
            provider.base_url = base_url
            provider.is_enabled = enabled or bool(provider.api_key_encrypted)
        for model_name, display, capabilities, inp, out, context, is_default in MODEL_CATALOG.get(key, []):
            model = db.scalar(
                select(AIModel).where(AIModel.provider_id == provider.id, AIModel.name == model_name)
            )
            if not model:
                model = AIModel(provider_id=provider.id, name=model_name)
                db.add(model)
            model.display_name = display
            model.capabilities = capabilities
            model.input_cost_per_1k = Decimal(inp)
            model.output_cost_per_1k = Decimal(out)
            model.context_window = context
            model.is_default = is_default
            model.enabled = True
    db.commit()


def ensure_reference_data(db: Session) -> dict:
    ensure_platforms(db)
    for key, name, description in MONETIZATION_MODELS:
        model = db.scalar(select(MonetizationModel).where(MonetizationModel.key == key))
        if not model:
            db.add(MonetizationModel(key=key, name=name, description=description, enabled=True))
    ensure_integrations(db)
    ensure_ai_catalog(db)
    db.commit()

    ensure_plans(db)
    roles = ensure_rbac(db)
    owner = ensure_owner(db, roles)
    departments = ensure_departments(db)
    agents = ensure_global_agents(db, departments)
    return {
        "owner_email": owner.email,
        "departments": len(departments),
        "agents": len(agents),
    }


def seed_demo_business(db: Session, owner) -> Business:
    slug = "demo-ai-content-lab"
    existing = db.scalar(select(Business).where(Business.slug == slug))
    if existing:
        return existing
    business = Business(
        name="Demo AI Content Lab",
        slug=slug,
        description=(
            "Development demo business. Starts in draft; add a monthly budget and AI provider keys "
            "before delegating real work. No revenue or analytics are pre-populated."
        ),
        niche="Practical AI productivity",
        status="draft",
        currency="USD",
        timezone="UTC",
        owner_id=owner.id,
        policy={
            "autonomy": {
                "enabled": False,
                "publishing_enabled": False,
                "require_approval_platforms": ["tiktok", "x", "pinterest"],
            },
            "max_cost_per_item": "0.10",
        },
    )
    db.add(business)
    db.flush()
    db.add(
        BusinessGoal(
            business_id=business.id,
            title="Validate first content offer",
            description="Complete research and produce a first publishable content batch.",
            goal_type="validation",
            period="monthly",
            unit="milestone",
        )
    )
    month = datetime.now(timezone.utc).strftime("%Y-%m")
    db.add(
        BusinessBudget(
            business_id=business.id,
            month=month,
            currency="USD",
            total_amount=Decimal("50"),
            ai_budget=Decimal("20"),
            content_budget=Decimal("20"),
            ads_budget=Decimal("10"),
        )
    )
    db.commit()
    initialize_business(db, business.id)
    db.refresh(business)
    return business


def bootstrap(db: Session, *, with_demo: bool = False) -> dict:
    result = ensure_reference_data(db)
    if with_demo:
        from app.models.user import User

        owner_user = db.scalar(select(User).where(User.email == settings.first_owner_email.lower()))
        if owner_user:
            business = seed_demo_business(db, owner_user)
            result["demo_business"] = business.slug
    result["platforms"] = len(PLATFORM_REGISTRY)
    return result


if __name__ == "__main__":
    import sys

    from app.core.database import SessionLocal
    from app.models import Base
    from app.core.database import engine

    Base.metadata.create_all(bind=engine)
    session = SessionLocal()
    try:
        summary = bootstrap(session, with_demo="--demo" in sys.argv)
        print(summary)
    finally:
        session.close()
