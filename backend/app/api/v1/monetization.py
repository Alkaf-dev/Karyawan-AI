from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Query, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select

from app.core.config import settings
from app.core.deps import CurrentUser, DB, PaginationDep, require_business_access
from app.core.errors import ConflictError, NotFoundError, ValidationError
from app.models.business import Business
from app.models.monetization import (
    AffiliateClick,
    AffiliateConversion,
    AffiliateLink,
    AffiliatePartner,
    DigitalProduct,
    ExpenseRecord,
    MonetizationModel,
    ProductSale,
    RevenueRecord,
    Sponsorship,
)
from app.models.user import Notification
from app.models.workflow import ApprovalRequest
from app.schemas.monetization import (
    ConversionCreate,
    ConversionOut,
    ExpenseCreate,
    ExpenseOut,
    FinancialSummary,
    LinkCreate,
    LinkOut,
    PartnerCreate,
    PartnerOut,
    ProductCreate,
    ProductOut,
    RevenueCreate,
    RevenueOut,
    SaleCreate,
    SaleOut,
    SponsorshipCreate,
    SponsorshipOut,
)
from app.services.audit import record_audit
from app.services.finance import FinanceService

router = APIRouter(tags=["monetization"])


@router.get("/monetization/models", response_model=list[dict])
def list_monetization_models(db: DB, user: CurrentUser):
    rows = db.scalars(select(MonetizationModel).order_by(MonetizationModel.name.asc())).all()
    return [
        {
            "key": row.key,
            "name": row.name,
            "description": row.description,
            "enabled": row.enabled,
        }
        for row in rows
    ]


@router.get("/businesses/{business_id}/monetization/partners", response_model=list[PartnerOut])
def list_partners(business_id: uuid.UUID, db: DB, user: CurrentUser):
    require_business_access(db, user, business_id)
    return db.scalars(
        select(AffiliatePartner)
        .where(AffiliatePartner.business_id == business_id)
        .order_by(AffiliatePartner.created_at.desc())
    ).all()


@router.post("/businesses/{business_id}/monetization/partners", response_model=PartnerOut, status_code=201)
def create_partner(business_id: uuid.UUID, payload: PartnerCreate, db: DB, user: CurrentUser):
    require_business_access(db, user, business_id, minimum_role="manager")
    partner = AffiliatePartner(business_id=business_id, **payload.model_dump())
    db.add(partner)
    db.commit()
    db.refresh(partner)
    return partner


@router.get("/businesses/{business_id}/monetization/links", response_model=list[LinkOut])
def list_links(business_id: uuid.UUID, db: DB, user: CurrentUser):
    require_business_access(db, user, business_id)
    return db.scalars(
        select(AffiliateLink)
        .where(AffiliateLink.business_id == business_id)
        .order_by(AffiliateLink.created_at.desc())
    ).all()


@router.post("/businesses/{business_id}/monetization/links", response_model=LinkOut, status_code=201)
def create_link(business_id: uuid.UUID, payload: LinkCreate, db: DB, user: CurrentUser):
    require_business_access(db, user, business_id, minimum_role="manager")
    partner = db.get(AffiliatePartner, payload.partner_id)
    if not partner or partner.business_id != business_id:
        raise NotFoundError("Affiliate partner not found for this business")
    token = uuid.uuid4().hex
    link = AffiliateLink(
        business_id=business_id,
        partner_id=partner.id,
        label=payload.label,
        destination_url=payload.destination_url,
        tracking_url=f"{settings.app_base_url.rstrip('/')}/api/v1/r/{token}",
        platform=payload.platform,
        content_project_id=payload.content_project_id,
    )
    db.add(link)
    db.commit()
    db.refresh(link)
    return link


@router.get("/r/{token}", include_in_schema=False)
def track_affiliate_click(token: str, request: Request, db: DB):
    link = db.scalar(select(AffiliateLink).where(AffiliateLink.tracking_url.like(f"%/r/{token}")))
    if not link:
        raise NotFoundError("Tracking link not found")
    visitor = request.client.host if request.client else "unknown"
    ip_hash = hashlib.sha256(f"{settings.app_secret_key}:{visitor}".encode()).hexdigest()[:64]
    db.add(
        AffiliateClick(
            link_id=link.id,
            clicked_at=datetime.now(timezone.utc),
            ip_hash=ip_hash,
            user_agent=request.headers.get("user-agent", "")[:500],
            referrer=request.headers.get("referer", "")[:1000],
        )
    )
    db.commit()
    return RedirectResponse(link.destination_url, status_code=302)


@router.get("/businesses/{business_id}/monetization/conversions", response_model=list[ConversionOut])
def list_conversions(
    business_id: uuid.UUID,
    db: DB,
    user: CurrentUser,
    pagination: PaginationDep,
):
    require_business_access(db, user, business_id)
    link_ids = select(AffiliateLink.id).where(AffiliateLink.business_id == business_id)
    return db.scalars(
        select(AffiliateConversion)
        .where(AffiliateConversion.link_id.in_(link_ids))
        .order_by(AffiliateConversion.converted_at.desc())
        .offset(pagination.offset)
        .limit(pagination.limit)
    ).all()


@router.post("/monetization/links/{link_id}/conversions", response_model=ConversionOut, status_code=201)
def create_conversion(link_id: uuid.UUID, payload: ConversionCreate, db: DB, user: CurrentUser):
    link = db.get(AffiliateLink, link_id)
    if not link:
        raise NotFoundError("Affiliate link not found")
    require_business_access(db, user, link.business_id, minimum_role="manager")
    conversion = AffiliateConversion(link_id=link.id, **payload.model_dump())
    db.add(conversion)
    db.commit()
    db.refresh(conversion)
    return conversion


@router.get("/businesses/{business_id}/sponsorships", response_model=list[SponsorshipOut])
def list_sponsorships(business_id: uuid.UUID, db: DB, user: CurrentUser):
    require_business_access(db, user, business_id)
    return db.scalars(
        select(Sponsorship)
        .where(Sponsorship.business_id == business_id)
        .order_by(Sponsorship.created_at.desc())
    ).all()


@router.post("/businesses/{business_id}/sponsorships", response_model=SponsorshipOut, status_code=201)
def create_sponsorship(business_id: uuid.UUID, payload: SponsorshipCreate, db: DB, user: CurrentUser):
    require_business_access(db, user, business_id, minimum_role="manager")
    sponsorship = Sponsorship(business_id=business_id, **payload.model_dump())
    db.add(sponsorship)
    db.commit()
    db.refresh(sponsorship)
    return sponsorship


@router.post("/sponsorships/{sponsorship_id}/request-outreach", response_model=SponsorshipOut)
def request_sponsorship_outreach(sponsorship_id: uuid.UUID, db: DB, user: CurrentUser):
    sponsorship = db.get(Sponsorship, sponsorship_id)
    if not sponsorship:
        raise NotFoundError("Sponsorship not found")
    business = require_business_access(db, user, sponsorship.business_id, minimum_role="manager")
    existing = db.scalar(
        select(ApprovalRequest).where(
            ApprovalRequest.business_id == business.id,
            ApprovalRequest.action_type == "sponsorship_outreach",
            ApprovalRequest.status == "pending",
            ApprovalRequest.payload["sponsorship_id"].as_string() == str(sponsorship.id),
        )
    )
    if existing:
        raise ConflictError("An outreach approval is already pending for this sponsorship")
    db.add(
        ApprovalRequest(
            business_id=business.id,
            action_type="sponsorship_outreach",
            risk_level="high",
            title=f"Approve sponsorship outreach: {sponsorship.sponsor_name}"[:300],
            description=(
                "Approval marks the proposal as ready. This build has no email integration, so no "
                "external message will be sent automatically."
            ),
            payload={"sponsorship_id": str(sponsorship.id)},
        )
    )
    sponsorship.status = "awaiting_approval"
    sponsorship.proposal_status = "approval_requested"
    db.add(sponsorship)
    db.add(
        Notification(
            business_id=business.id,
            severity="info",
            title=f"Sponsorship approval requested: {sponsorship.sponsor_name}",
            message="Review and approve the outreach in the Approvals queue.",
            meta={"sponsorship_id": str(sponsorship.id)},
            created_at=datetime.now(timezone.utc),
        )
    )
    record_audit(
        db,
        action="sponsorship.outreach_requested",
        user_id=user.id,
        business_id=business.id,
        entity_type="sponsorship",
        entity_id=str(sponsorship.id),
    )
    db.commit()
    db.refresh(sponsorship)
    return sponsorship


@router.get("/businesses/{business_id}/monetization/products", response_model=list[ProductOut])
def list_products(business_id: uuid.UUID, db: DB, user: CurrentUser):
    require_business_access(db, user, business_id)
    return db.scalars(
        select(DigitalProduct)
        .where(DigitalProduct.business_id == business_id)
        .order_by(DigitalProduct.created_at.desc())
    ).all()


@router.post("/businesses/{business_id}/monetization/products", response_model=ProductOut, status_code=201)
def create_product(business_id: uuid.UUID, payload: ProductCreate, db: DB, user: CurrentUser):
    require_business_access(db, user, business_id, minimum_role="manager")
    product = DigitalProduct(business_id=business_id, **payload.model_dump())
    db.add(product)
    db.commit()
    db.refresh(product)
    return product


@router.get("/businesses/{business_id}/monetization/sales", response_model=list[SaleOut])
def list_sales(business_id: uuid.UUID, db: DB, user: CurrentUser, pagination: PaginationDep):
    require_business_access(db, user, business_id)
    return db.scalars(
        select(ProductSale)
        .where(ProductSale.business_id == business_id)
        .order_by(ProductSale.sold_at.desc())
        .offset(pagination.offset)
        .limit(pagination.limit)
    ).all()


@router.post("/monetization/products/{product_id}/sales", response_model=SaleOut, status_code=201)
def create_sale(product_id: uuid.UUID, payload: SaleCreate, db: DB, user: CurrentUser):
    product = db.get(DigitalProduct, product_id)
    if not product:
        raise NotFoundError("Digital product not found")
    require_business_access(db, user, product.business_id, minimum_role="manager")
    sale = ProductSale(
        digital_product_id=product.id, business_id=product.business_id, **payload.model_dump()
    )
    db.add(sale)
    db.commit()
    db.refresh(sale)
    return sale


@router.get("/businesses/{business_id}/finance/revenue", response_model=list[RevenueOut])
def list_revenue(
    business_id: uuid.UUID,
    db: DB,
    user: CurrentUser,
    pagination: PaginationDep,
    month: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
):
    require_business_access(db, user, business_id)
    query = select(RevenueRecord).where(RevenueRecord.business_id == business_id)
    if month:
        query = query.where(RevenueRecord.period == month)
    return db.scalars(
        query.order_by(RevenueRecord.created_at.desc()).offset(pagination.offset).limit(pagination.limit)
    ).all()


@router.post("/businesses/{business_id}/finance/revenue", response_model=RevenueOut, status_code=201)
def create_revenue(business_id: uuid.UUID, payload: RevenueCreate, db: DB, user: CurrentUser):
    business = require_business_access(db, user, business_id, minimum_role="manager")
    record = RevenueRecord(
        business_id=business_id,
        source_type=payload.source_type,
        source_id=payload.source_id,
        description=payload.description,
        amount=payload.amount,
        currency=payload.currency or business.currency,
        status=payload.status,
        recognized_at=payload.recognized_at or datetime.now(timezone.utc),
        period=payload.period,
        meta=payload.meta,
    )
    return FinanceService(db).record_revenue(record)


@router.get("/businesses/{business_id}/finance/expenses", response_model=list[ExpenseOut])
def list_expenses(
    business_id: uuid.UUID,
    db: DB,
    user: CurrentUser,
    pagination: PaginationDep,
    month: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
):
    require_business_access(db, user, business_id)
    query = select(ExpenseRecord).where(ExpenseRecord.business_id == business_id)
    if month:
        query = query.where(ExpenseRecord.period == month)
    return db.scalars(
        query.order_by(ExpenseRecord.incurred_at.desc()).offset(pagination.offset).limit(pagination.limit)
    ).all()


@router.post("/businesses/{business_id}/finance/expenses", response_model=ExpenseOut, status_code=201)
def create_expense(business_id: uuid.UUID, payload: ExpenseCreate, db: DB, user: CurrentUser):
    business = require_business_access(db, user, business_id, minimum_role="manager")
    record = ExpenseRecord(
        business_id=business_id,
        category=payload.category,
        description=payload.description,
        amount=payload.amount,
        currency=payload.currency or business.currency,
        status=payload.status,
        incurred_at=payload.incurred_at or datetime.now(timezone.utc),
        period=payload.period,
        meta=payload.meta,
    )
    return FinanceService(db).record_expense(record)


@router.get("/businesses/{business_id}/finance/summary", response_model=FinancialSummary)
def finance_summary(
    business_id: uuid.UUID,
    db: DB,
    user: CurrentUser,
    month: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
):
    require_business_access(db, user, business_id)
    month = month or datetime.now(timezone.utc).strftime("%Y-%m")
    return FinanceService(db).summary([business_id], month)


@router.get("/businesses/{business_id}/finance/trend")
def finance_trend(
    business_id: uuid.UUID,
    db: DB,
    user: CurrentUser,
    months: int = Query(default=12, ge=1, le=36),
):
    require_business_access(db, user, business_id)
    return FinanceService(db).trend([business_id], months)
