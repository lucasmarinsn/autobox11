"""
Estimate models — orçamento, itens e decisão pública (tenant-scoped).
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, List, Optional

from sqlalchemy import (
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.base import TenantContextError, TenantScopedMixin, TimestampMixin

if TYPE_CHECKING:
    from app.models.customer import Customer
    from app.models.tenant import Tenant
    from app.models.user import User
    from app.models.vehicle import Vehicle


class Estimate(TenantScopedMixin, TimestampMixin, db.Model):
    """Workshop estimate / orçamento."""

    __tablename__ = "estimate"
    __table_args__ = (
        UniqueConstraint("tenant_id", "estimate_id", name="uq_estimate_tenant_estimate_id"),
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customer.tenant_id", "customer.customer_id"],
            onupdate="CASCADE",
            name="fk_estimate_customer_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "vehicle_id"],
            ["vehicle.tenant_id", "vehicle.vehicle_id"],
            onupdate="CASCADE",
            name="fk_estimate_vehicle_tenant",
        ),
    )

    STATUS_AWAITING_ASSESSMENT = "awaiting_assessment"
    STATUS_AWAITING_APPROVAL = "awaiting_approval"
    STATUS_APPROVED = "approved"
    STATUS_REJECTED = "rejected"
    STATUS_EXPIRED = "expired"
    STATUS_CONVERTED = "converted"

    STATUS_LABELS = {
        STATUS_AWAITING_ASSESSMENT: "Aguardando avaliação",
        STATUS_AWAITING_APPROVAL: "Aguardando aprovação",
        STATUS_APPROVED: "Aprovado",
        STATUS_REJECTED: "Recusado",
        STATUS_EXPIRED: "Expirado",
        STATUS_CONVERTED: "Convertido",
    }

    VALID_STATUSES = frozenset(STATUS_LABELS.keys())

    estimate_id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenant.tenant_id"), nullable=False, index=True
    )
    customer_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    vehicle_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    complaint: Mapped[str] = mapped_column(Text, nullable=False)
    diagnosis: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    valid_until: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    responsible_user_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("user.user_id"), nullable=True
    )
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=STATUS_AWAITING_ASSESSMENT, index=True
    )
    public_token_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    public_token_expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    public_token_revoked_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    customer: Mapped["Customer"] = relationship(
        "Customer",
        primaryjoin=(
            "and_(Estimate.customer_id==Customer.customer_id, "
            "Estimate.tenant_id==Customer.tenant_id)"
        ),
        foreign_keys="[Estimate.customer_id, Estimate.tenant_id]",
        viewonly=True,
    )
    vehicle: Mapped["Vehicle"] = relationship(
        "Vehicle",
        primaryjoin=(
            "and_(Estimate.vehicle_id==Vehicle.vehicle_id, "
            "Estimate.tenant_id==Vehicle.tenant_id)"
        ),
        foreign_keys="[Estimate.vehicle_id, Estimate.tenant_id]",
        viewonly=True,
    )
    responsible: Mapped[Optional["User"]] = relationship(
        "User", foreign_keys=[responsible_user_id]
    )
    tenant: Mapped[Optional["Tenant"]] = relationship("Tenant", backref="estimates")
    items: Mapped[List["EstimateItem"]] = relationship(
        "EstimateItem",
        back_populates="estimate",
        cascade="all, delete-orphan",
        order_by="EstimateItem.estimate_item_id",
        primaryjoin=(
            "and_(Estimate.estimate_id==EstimateItem.estimate_id, "
            "Estimate.tenant_id==EstimateItem.tenant_id)"
        ),
        foreign_keys="[EstimateItem.estimate_id, EstimateItem.tenant_id]",
    )
    decisions: Mapped[List["EstimateDecision"]] = relationship(
        "EstimateDecision",
        back_populates="estimate",
        cascade="all, delete-orphan",
        order_by="EstimateDecision.decided_at",
        primaryjoin=(
            "and_(Estimate.estimate_id==EstimateDecision.estimate_id, "
            "Estimate.tenant_id==EstimateDecision.tenant_id)"
        ),
        foreign_keys="[EstimateDecision.estimate_id, EstimateDecision.tenant_id]",
    )

    def _validate_related_tenant_scope(self) -> None:
        from app.models.customer import Customer
        from app.models.vehicle import Vehicle

        tenant_id = self._resolve_scope_tenant_id()
        with db.session.no_autoflush:
            customer_tenant = db.session.execute(
                db.select(Customer.tenant_id).where(
                    Customer.customer_id == self.customer_id
                )
            ).scalar_one_or_none()
            vehicle_row = db.session.execute(
                db.select(Vehicle.tenant_id, Vehicle.customer_id).where(
                    Vehicle.vehicle_id == self.vehicle_id
                )
            ).one_or_none()
        if customer_tenant != tenant_id:
            raise TenantContextError("Registro relacionado pertence a outra oficina")
        if vehicle_row is None or vehicle_row[0] != tenant_id:
            raise TenantContextError("Registro relacionado pertence a outra oficina")
        if vehicle_row[1] != self.customer_id:
            raise TenantContextError("Veículo não pertence ao cliente do orçamento")

    @property
    def status_label(self) -> str:
        return self.STATUS_LABELS.get(self.status, self.status)

    @property
    def total_amount(self) -> Decimal:
        total = Decimal("0.00")
        for item in self.items:
            total += item.line_total
        return total.quantize(Decimal("0.01"))

    @property
    def is_public_token_active(self) -> bool:
        if not self.public_token_hash:
            return False
        if self.public_token_revoked_at is not None:
            return False
        if self.public_token_expires_at and self.public_token_expires_at <= datetime.utcnow():
            return False
        return True

    @property
    def has_decision(self) -> bool:
        return bool(self.decisions)


class EstimateItem(TenantScopedMixin, db.Model):
    """Line item on an estimate (part or labor)."""

    __tablename__ = "estimate_item"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "estimate_id"],
            ["estimate.tenant_id", "estimate.estimate_id"],
            onupdate="CASCADE",
            name="fk_estimate_item_estimate_tenant",
        ),
    )

    TYPE_PART = "part"
    TYPE_LABOR = "labor"
    TYPE_LABELS = {TYPE_PART: "Peça", TYPE_LABOR: "Mão de obra"}

    APPROVAL_PENDING = "pending"
    APPROVAL_APPROVED = "approved"
    APPROVAL_REJECTED = "rejected"
    APPROVAL_LABELS = {
        APPROVAL_PENDING: "Pendente",
        APPROVAL_APPROVED: "Aprovado",
        APPROVAL_REJECTED: "Recusado",
    }

    estimate_item_id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    estimate_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    item_type: Mapped[str] = mapped_column(String(16), nullable=False)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("1"))
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    discount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default=Decimal("0.00")
    )
    estimated_cost: Mapped[Optional[Decimal]] = mapped_column(Numeric(12, 2), nullable=True)
    approval_status: Mapped[str] = mapped_column(
        String(16), nullable=False, default=APPROVAL_PENDING
    )

    estimate: Mapped["Estimate"] = relationship(
        "Estimate",
        back_populates="items",
        primaryjoin=(
            "and_(EstimateItem.estimate_id==Estimate.estimate_id, "
            "EstimateItem.tenant_id==Estimate.tenant_id)"
        ),
        foreign_keys="[EstimateItem.estimate_id, EstimateItem.tenant_id]",
    )

    def _validate_related_tenant_scope(self) -> None:
        tenant_id = self._resolve_scope_tenant_id()
        with db.session.no_autoflush:
            parent_tenant = db.session.execute(
                db.select(Estimate.tenant_id).where(
                    Estimate.estimate_id == self.estimate_id
                )
            ).scalar_one_or_none()
        if parent_tenant != tenant_id:
            raise TenantContextError("Registro relacionado pertence a outra oficina")

    @property
    def line_total(self) -> Decimal:
        qty = Decimal(str(self.quantity or 0))
        price = Decimal(str(self.unit_price or 0))
        discount = Decimal(str(self.discount or 0))
        total = (qty * price) - discount
        if total < 0:
            total = Decimal("0.00")
        return total.quantize(Decimal("0.01"))

    @property
    def item_type_label(self) -> str:
        return self.TYPE_LABELS.get(self.item_type, self.item_type)

    @property
    def approval_label(self) -> str:
        return self.APPROVAL_LABELS.get(self.approval_status, self.approval_status)


class EstimateDecision(TenantScopedMixin, db.Model):
    """Audited public (or staff) decision on an estimate."""

    __tablename__ = "estimate_decision"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "estimate_id"],
            ["estimate.tenant_id", "estimate.estimate_id"],
            onupdate="CASCADE",
            name="fk_estimate_decision_estimate_tenant",
        ),
    )

    decision_id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    estimate_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    decided_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow
    )
    ip_truncated: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    summary: Mapped[str] = mapped_column(Text, nullable=False)

    estimate: Mapped["Estimate"] = relationship(
        "Estimate",
        back_populates="decisions",
        primaryjoin=(
            "and_(EstimateDecision.estimate_id==Estimate.estimate_id, "
            "EstimateDecision.tenant_id==Estimate.tenant_id)"
        ),
        foreign_keys="[EstimateDecision.estimate_id, EstimateDecision.tenant_id]",
    )

    def _validate_related_tenant_scope(self) -> None:
        tenant_id = self._resolve_scope_tenant_id()
        with db.session.no_autoflush:
            parent_tenant = db.session.execute(
                db.select(Estimate.tenant_id).where(
                    Estimate.estimate_id == self.estimate_id
                )
            ).scalar_one_or_none()
        if parent_tenant != tenant_id:
            raise TenantContextError("Registro relacionado pertence a outra oficina")
