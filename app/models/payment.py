"""
Payment and Receipt models — pagamentos operacionais da OS.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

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
    from app.models.tenant import Tenant
    from app.models.user import User
    from app.models.work_order import WorkOrder


class Payment(TenantScopedMixin, TimestampMixin, db.Model):
    """Pagamento parcial ou total vinculado a uma OS."""

    __tablename__ = "payment"
    __table_args__ = (
        UniqueConstraint("tenant_id", "payment_id", name="uq_payment_tenant_payment_id"),
        ForeignKeyConstraint(
            ["tenant_id", "work_order_id"],
            ["work_order.tenant_id", "work_order.work_order_id"],
            onupdate="CASCADE",
            name="fk_payment_work_order_tenant",
        ),
    )

    METHOD_PIX = "pix"
    METHOD_CASH = "cash"
    METHOD_CARD = "card"
    METHOD_OTHER = "other"
    METHOD_LABELS = {
        METHOD_PIX: "Pix",
        METHOD_CASH: "Dinheiro",
        METHOD_CARD: "Cartão",
        METHOD_OTHER: "Outros",
    }
    VALID_METHODS = frozenset(METHOD_LABELS.keys())

    STATUS_CONFIRMED = "confirmed"
    STATUS_CANCELLED = "cancelled"

    payment_id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenant.tenant_id"), nullable=False, index=True
    )
    work_order_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    method: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default=STATUS_CONFIRMED
    )
    paid_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow, index=True
    )
    notes: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    recorded_by_user_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("user.user_id"), nullable=True
    )

    work_order: Mapped["WorkOrder"] = relationship(
        "WorkOrder",
        back_populates="payments",
        primaryjoin=(
            "and_(Payment.work_order_id==WorkOrder.work_order_id, "
            "Payment.tenant_id==WorkOrder.tenant_id)"
        ),
        foreign_keys="[Payment.work_order_id, Payment.tenant_id]",
    )
    recorded_by: Mapped[Optional["User"]] = relationship(
        "User", foreign_keys=[recorded_by_user_id]
    )
    tenant: Mapped[Optional["Tenant"]] = relationship(
        "Tenant", backref=db.backref("payments", overlaps="payments,work_order"), overlaps="payments,work_order"
    )
    receipt: Mapped[Optional["Receipt"]] = relationship(
        "Receipt",
        back_populates="payment",
        uselist=False,
        cascade="all, delete-orphan",
        primaryjoin=(
            "and_(Payment.payment_id==Receipt.payment_id, "
            "Payment.tenant_id==Receipt.tenant_id)"
        ),
        foreign_keys="[Receipt.payment_id, Receipt.tenant_id]",
    )

    def _validate_related_tenant_scope(self) -> None:
        from app.models.work_order import WorkOrder

        tenant_id = self._resolve_scope_tenant_id()
        with db.session.no_autoflush:
            parent_tenant = db.session.execute(
                db.select(WorkOrder.tenant_id).where(
                    WorkOrder.work_order_id == self.work_order_id
                )
            ).scalar_one_or_none()
        if parent_tenant != tenant_id:
            raise TenantContextError("Registro relacionado pertence a outra oficina")

    @property
    def method_label(self) -> str:
        return self.METHOD_LABELS.get(self.method, self.method)


class Receipt(TenantScopedMixin, TimestampMixin, db.Model):
    """Recibo simples AutoBox 11 (não fiscal)."""

    __tablename__ = "receipt"
    __table_args__ = (
        UniqueConstraint("tenant_id", "receipt_id", name="uq_receipt_tenant_receipt_id"),
        UniqueConstraint(
            "tenant_id", "payment_id", name="uq_receipt_tenant_payment_id"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "payment_id"],
            ["payment.tenant_id", "payment.payment_id"],
            onupdate="CASCADE",
            name="fk_receipt_payment_tenant",
        ),
    )

    receipt_id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenant.tenant_id"), nullable=False, index=True
    )
    payment_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    receipt_number: Mapped[str] = mapped_column(String(32), nullable=False)
    body_text: Mapped[str] = mapped_column(Text, nullable=False)
    issued_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow
    )

    payment: Mapped["Payment"] = relationship(
        "Payment",
        back_populates="receipt",
        primaryjoin=(
            "and_(Receipt.payment_id==Payment.payment_id, "
            "Receipt.tenant_id==Payment.tenant_id)"
        ),
        foreign_keys="[Receipt.payment_id, Receipt.tenant_id]",
    )
    tenant: Mapped[Optional["Tenant"]] = relationship(
        "Tenant", backref=db.backref("receipts", overlaps="payment,receipt"), overlaps="payment,receipt"
    )

    def _validate_related_tenant_scope(self) -> None:
        tenant_id = self._resolve_scope_tenant_id()
        with db.session.no_autoflush:
            parent_tenant = db.session.execute(
                db.select(Payment.tenant_id).where(Payment.payment_id == self.payment_id)
            ).scalar_one_or_none()
        if parent_tenant != tenant_id:
            raise TenantContextError("Registro relacionado pertence a outra oficina")
