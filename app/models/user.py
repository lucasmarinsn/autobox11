"""
User Model - SQLAlchemy ORM
Authentication and authorization with multi-tenant support
"""
from typing import Optional, List, Dict, Any
from datetime import datetime, timezone
import logging
from sqlalchemy import String, Boolean, DateTime
from sqlalchemy.orm import Mapped, mapped_column, relationship
from werkzeug.security import check_password_hash, generate_password_hash
from app.extensions import db
from app.models.base import BaseModelMixin, TimestampMixin

# Role-permission mapping for the multi-tenant RBAC system.
# Spec MVP roles: administrador (owner/admin), recepção (reception), mecânico (technician).
# `parts_clerk` remains as a documented legacy alias for inventory-focused memberships.
ROLE_PERMISSIONS = {
    'owner': [
        'manage_org', 'manage_users', 'manage_catalog', 'manage_inventory',
        'manage_jobs', 'manage_customers', 'manage_billing', 'view_reports'
    ],
    'admin': [
        'manage_users', 'manage_catalog', 'manage_inventory',
        'manage_jobs', 'manage_customers', 'manage_billing', 'view_reports'
    ],
    'manager': ['manage_jobs', 'manage_customers', 'manage_billing', 'view_reports'],
    'reception': [
        'manage_customers', 'manage_jobs', 'manage_billing', 'view_reports',
    ],
    'technician': ['manage_jobs'],
    # Legacy role kept for existing memberships; prefer `reception` for front-desk invites.
    'parts_clerk': ['manage_catalog', 'manage_inventory', 'view_reports'],
    'viewer': ['view_reports'],
}

# Optional documented aliases accepted on invite/normalize; canonical value is preferred.
LEGACY_ROLE_ALIASES = {
    'receptionist': 'reception',
    'recepcao': 'reception',
}

VALID_ROLES = list(ROLE_PERMISSIONS.keys())


def normalize_role(role: str) -> str:
    """Map documented legacy aliases to the canonical role name."""
    if not isinstance(role, str):
        return role
    return LEGACY_ROLE_ALIASES.get(role.strip().lower(), role.strip().lower())


class User(db.Model, BaseModelMixin, TimestampMixin):
    """User model for authentication"""

    __tablename__ = 'user'

    user_id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, index=True)
    email: Mapped[Optional[str]] = mapped_column(String(320), unique=True, nullable=True, index=True)
    password_hash: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    is_superadmin: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_login: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    email_verified: Mapped[bool] = mapped_column(Boolean, default=False)

    # Legacy role column kept for backward compatibility during migration
    role: Mapped[Optional[str]] = mapped_column(String(20), nullable=True, index=True)

    # Neon Auth integration fields
    neon_auth_user_id: Mapped[Optional[str]] = mapped_column(String(255), unique=True, nullable=True, index=True)

    # Relationships
    memberships: Mapped[List["TenantMembership"]] = relationship(
        "TenantMembership",
        back_populates="user",
        foreign_keys="TenantMembership.user_id",
        lazy="dynamic"
    )

    @property
    def is_admin(self) -> bool:
        """Check if user is a superadmin"""
        return self.is_superadmin

    def set_password(self, password: str) -> None:
        """Defina uma senha local usando o hash seguro do Werkzeug."""
        if not isinstance(password, str) or len(password) < 12:
            raise ValueError("Use uma senha com pelo menos 12 caracteres")
        self.password_hash = generate_password_hash(password, method="scrypt")

    def check_password(self, password: str) -> bool:
        """Valide uma senha local sem expor o hash persistido."""
        return (
            isinstance(password, str)
            and bool(self.password_hash)
            and check_password_hash(self.password_hash, password)
        )

    def get_tenants(self) -> List[Dict[str, Any]]:
        """Get all tenants this user belongs to"""
        from app.models.tenant_membership import TenantMembership
        memberships = db.session.execute(
            db.select(TenantMembership).where(
                db.and_(
                    TenantMembership.user_id == self.user_id,
                    TenantMembership.status == 'active'
                )
            )
        ).scalars().all()
        result = []
        for m in memberships:
            result.append({
                'tenant_id': m.tenant_id,
                'tenant_name': m.tenant.name if m.tenant else None,
                'tenant_slug': m.tenant.slug if m.tenant else None,
                'role': m.role,
                'is_default': m.is_default,
            })
        return result

    def get_role_in_tenant(self, tenant_id: int) -> Optional[str]:
        """Get the active membership role; superadmin is not an operational role."""
        from app.models.tenant_membership import TenantMembership
        membership = db.session.execute(
            db.select(TenantMembership).where(
                db.and_(
                    TenantMembership.user_id == self.user_id,
                    TenantMembership.tenant_id == tenant_id,
                    TenantMembership.status == 'active'
                )
            )
        ).scalar_one_or_none()
        return membership.role if membership else None

    def has_permission(self, tenant_id: int, permission: str) -> bool:
        """Check permission from the user's active membership role."""
        role = self.get_role_in_tenant(tenant_id)
        if not role:
            return False
        role = normalize_role(role)
        return permission in ROLE_PERMISSIONS.get(role, [])

    def get_default_tenant_id(self) -> Optional[int]:
        """Get the user's default tenant ID"""
        from app.models.tenant_membership import TenantMembership
        # First try to find a default membership
        membership = db.session.execute(
            db.select(TenantMembership).where(
                db.and_(
                    TenantMembership.user_id == self.user_id,
                    TenantMembership.status == 'active',
                    TenantMembership.is_default == True
                )
            )
        ).scalar_one_or_none()
        if membership:
            return membership.tenant_id
        # Otherwise return the first active membership
        membership = db.session.execute(
            db.select(TenantMembership).where(
                db.and_(
                    TenantMembership.user_id == self.user_id,
                    TenantMembership.status == 'active'
                )
            ).order_by(TenantMembership.id)
        ).scalars().first()
        return membership.tenant_id if membership else None

    @classmethod
    def find_by_username(cls, username: str) -> Optional['User']:
        """Find user by username"""
        query = db.select(cls).where(cls.username == username)
        return db.session.execute(query).scalar_one_or_none()

    @classmethod
    def find_by_email(cls, email: str) -> Optional['User']:
        """Find user by email"""
        query = db.select(cls).where(cls.email == email)
        return db.session.execute(query).scalar_one_or_none()

    @classmethod
    def find_by_neon_auth_id(cls, neon_auth_user_id: str) -> Optional['User']:
        """Find user by Neon Auth user ID"""
        # Ensure str type — neon_auth DB may return UUID objects which cause
        # "operator does not exist: character varying = uuid" on PostgreSQL
        neon_auth_user_id = str(neon_auth_user_id)
        query = db.select(cls).where(cls.neon_auth_user_id == neon_auth_user_id)
        return db.session.execute(query).scalar_one_or_none()

    @classmethod
    def authenticate_with_jwt(cls, jwt_payload: dict) -> Optional['User']:
        """Autentique somente identidade externa verificada e pré-provisionada."""
        neon_auth_user_id = jwt_payload.get('sub')
        if not neon_auth_user_id or jwt_payload.get('email_verified') is not True:
            return None
        neon_auth_user_id = str(neon_auth_user_id)

        user = cls.find_by_neon_auth_id(neon_auth_user_id)
        return user if user and user.is_active else None

    def update_last_login(self) -> bool:
        """Update the last login timestamp"""
        self.last_login = datetime.now(timezone.utc).replace(tzinfo=None)
        db.session.commit()
        return True

    def deactivate(self) -> bool:
        """Deactivate user account"""
        self.is_active = False
        db.session.commit()
        return True

    def activate(self) -> bool:
        """Activate user account"""
        self.is_active = True
        db.session.commit()
        return True

    @classmethod
    def get_by_role(cls, role: str) -> List['User']:
        """Get all users with a specific legacy role"""
        query = db.select(cls).where(db.and_(cls.role == role, cls.is_active == True))
        return list(db.session.execute(query).scalars())

    def to_dict(self, include_sensitive: bool = False) -> dict:
        """Convert user to dictionary"""
        data = {
            'user_id': self.user_id,
            'username': self.username,
            'email': self.email,
            'is_superadmin': self.is_superadmin,
            'is_active': self.is_active,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'last_login': self.last_login.isoformat() if self.last_login else None
        }

        if include_sensitive:
            data['updated_at'] = self.updated_at.isoformat() if self.updated_at else None
            data['neon_auth_user_id'] = self.neon_auth_user_id

        return data

    def __repr__(self) -> str:
        return f"<User {self.username}>"
