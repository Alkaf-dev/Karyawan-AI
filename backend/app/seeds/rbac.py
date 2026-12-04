from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.user import Permission, Role, User, role_permissions, user_roles

PERMISSIONS: list[dict] = [
    {"code": "business.read", "description": "View businesses and their data."},
    {"code": "business.write", "description": "Create and update businesses, goals, brands and budgets."},
    {"code": "business.delete", "description": "Delete or archive businesses."},
    {"code": "agents.read", "description": "View the AI workforce, executions and performance."},
    {"code": "agents.write", "description": "Create, configure and assign AI employees."},
    {"code": "tasks.read", "description": "View tasks, runs, approvals and schedules."},
    {"code": "tasks.write", "description": "Create, retry and cancel tasks."},
    {"code": "tasks.execute", "description": "Execute tasks through AI employees."},
    {"code": "workflows.read", "description": "View workflows and runs."},
    {"code": "workflows.write", "description": "Create and edit workflows."},
    {"code": "workflows.run", "description": "Run workflows."},
    {"code": "approvals.decide", "description": "Approve or reject gated actions."},
    {"code": "research.read", "description": "View research projects, reports and intelligence."},
    {"code": "research.write", "description": "Create and run research."},
    {"code": "content.read", "description": "View content projects, ideas, scripts and assets."},
    {"code": "content.write", "description": "Create and edit content projects and calendars."},
    {"code": "content.generate", "description": "Generate ideas, scripts, SEO, media and QA."},
    {"code": "social.read", "description": "View connected social accounts, posts and analytics."},
    {"code": "social.write", "description": "Create posts and manage connections."},
    {"code": "social.publish", "description": "Publish approved social content."},
    {"code": "youtube.read", "description": "View YouTube channels, videos and monetization readiness."},
    {"code": "youtube.write", "description": "Sync YouTube data and upload videos."},
    {"code": "monetization.read", "description": "View affiliate, sponsorship and product data."},
    {"code": "monetization.write", "description": "Manage monetization partners, links and offers."},
    {"code": "finance.read", "description": "View revenue, expenses and financial summaries."},
    {"code": "finance.write", "description": "Record revenue and expenses."},
    {"code": "users.read", "description": "View user accounts."},
    {"code": "users.write", "description": "Manage user accounts and roles."},
    {"code": "integrations.manage", "description": "Configure and inspect integrations."},
    {"code": "ai.manage", "description": "Configure AI providers, models and usage controls."},
    {"code": "settings.manage", "description": "Manage global system settings."},
    {"code": "autonomy.manage", "description": "Run or configure autonomous operations."},
    {"code": "audit.read", "description": "View audit logs and notifications."},
]

READ_ONLY = [
    "business.read",
    "agents.read",
    "tasks.read",
    "workflows.read",
    "research.read",
    "content.read",
    "social.read",
    "youtube.read",
    "monetization.read",
    "finance.read",
]
_EDITOR = READ_ONLY + [
    "tasks.write",
    "tasks.execute",
    "workflows.run",
    "content.write",
    "content.generate",
    "social.write",
]
_MANAGER = _EDITOR + [
    "business.write",
    "agents.write",
    "workflows.write",
    "approvals.decide",
    "research.write",
    "social.publish",
    "youtube.write",
    "monetization.write",
    "finance.write",
]
ROLE_DEFINITIONS: dict[str, dict] = {
    "owner": {"description": "Full control of the workspace.", "permissions": [p["code"] for p in PERMISSIONS]},
    "admin": {
        "description": "Administers operations but not global settings.",
        "permissions": [p["code"] for p in PERMISSIONS if p["code"] != "settings.manage"],
    },
    "manager": {"description": "Runs business operations with approval rights.", "permissions": _MANAGER},
    "editor": {"description": "Creates and executes content and tasks.", "permissions": _EDITOR},
    "viewer": {"description": "Read-only access.", "permissions": READ_ONLY},
}


def ensure_rbac(db: Session) -> dict[str, Role]:
    permissions: dict[str, Permission] = {}
    created = False
    for spec in PERMISSIONS:
        permission = db.scalar(select(Permission).where(Permission.code == spec["code"]))
        if not permission:
            permission = Permission(code=spec["code"], description=spec["description"])
            db.add(permission)
            created = True
        permissions[spec["code"]] = permission
    if created:
        db.commit()
        for permission in permissions.values():
            db.refresh(permission)

    roles: dict[str, Role] = {}
    for name, spec in ROLE_DEFINITIONS.items():
        role = db.scalar(select(Role).where(Role.name == name))
        if not role:
            role = Role(name=name, description=spec["description"], is_system=True)
            db.add(role)
            db.flush()
        existing_codes = {p.code for p in role.permissions}
        for code in spec["permissions"]:
            if code not in existing_codes:
                db.execute(
                    role_permissions.insert().values(role_id=role.id, permission_id=permissions[code].id)
                )
        roles[name] = role
    db.commit()
    for role in roles.values():
        db.refresh(role)
    return roles


def ensure_owner(db: Session, roles: dict[str, Role]) -> User:
    from app.core.config import settings
    from app.core.security import hash_password

    email = settings.first_owner_email.strip().lower()
    user = db.scalar(select(User).where(User.email == email))
    if not user:
        user = User(
            email=email,
            password_hash=hash_password(settings.first_owner_password),
            full_name=settings.first_owner_name,
            is_active=True,
            is_superuser=True,
        )
        db.add(user)
        db.flush()
    if not user.roles:
        db.execute(
            user_roles.insert().values(
                user_id=user.id, role_id=roles["owner"].id, assigned_at=datetime.now(timezone.utc)
            )
        )
    db.commit()
    db.refresh(user)
    return user
