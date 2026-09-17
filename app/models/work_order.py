"""
Work Order models — OS, itens, histórico de status e checklist.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Dict, List, Optional, Set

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
    from app.models.estimate import Estimate
    from app.models.payment import Payment
    from app.models.tenant import Tenant
    from app.models.user import User
    from app.models.vehicle import Vehicle


class WorkOrder(TenantScopedMixin, TimestampMixin, db.Model):
    """Ordem de serviço operacional."""

    __tablename__ = "work_order"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "work_order_id", name="uq_work_order_tenant_work_order_id"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customer.tenant_id", "customer.customer_id"],
            onupdate="CASCADE",
            name="fk_work_order_customer_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "vehicle_id"],
            ["vehicle.tenant_id", "vehicle.vehicle_id"],
            onupdate="CASCADE",
            name="fk_work_order_vehicle_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "estimate_id"],
            ["estimate.tenant_id", "estimate.estimate_id"],
            onupdate="CASCADE",
            name="fk_work_order_estimate_tenant",
        ),
    )

    STATUS_AWAITING_ASSESSMENT = "awaiting_assessment"
    STATUS_AWAITING_APPROVAL = "awaiting_approval"
    STATUS_APPROVED = "approved"
    STATUS_IN_PROGRESS = "in_progress"
    STATUS_AWAITING_PARTS = "awaiting_parts"
    STATUS_COMPLETED = "completed"  # veículo pronto
    STATUS_DELIVERED = "delivered"
    STATUS_CANCELLED = "cancelled"

    STATUS_LABELS = {
        STATUS_AWAITING_ASSESSMENT: "Aguardando avaliação",
        STATUS_AWAITING_APPROVAL: "Aguardando aprovação",
        STATUS_APPROVED: "Aprovado",
        STATUS_IN_PROGRESS: "Em execução",
        STATUS_AWAITING_PARTS: "Aguardando peça",
        STATUS_COMPLETED: "Veículo pronto",
        STATUS_DELIVERED: "Entregue",
        STATUS_CANCELLED: "Cancelado",
    }

    VALID_STATUSES = frozenset(STATUS_LABELS.keys())

    ALLOWED_TRANSITIONS: Dict[str, Set[str]] = {
        STATUS_AWAITING_ASSESSMENT: {
            STATUS_AWAITING_APPROVAL,
            STATUS_APPROVED,
            STATUS_CANCELLED,
        },
        STATUS_AWAITING_APPROVAL: {STATUS_APPROVED, STATUS_CANCELLED},
        STATUS_APPROVED: {
            STATUS_IN_PROGRESS,
            STATUS_AWAITING_PARTS,
            STATUS_CANCELLED,
        },
        STATUS_IN_PROGRESS: {
            STATUS_AWAITING_PARTS,
            STATUS_COMPLETED,
            STATUS_CANCELLED,
        },
        STATUS_AWAITING_PARTS: {
            STATUS_IN_PROGRESS,
            STATUS_COMPLETED,
            STATUS_CANCELLED,
        },
        STATUS_COMPLETED: {STATUS_DELIVERED, STATUS_CANCELLED},
        STATUS_DELIVERED: set(),
        STATUS_CANCELLED: set(),
    }

    work_order_id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenant.tenant_id"), nullable=False, index=True
    )
    customer_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    vehicle_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    estimate_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    mechanic_user_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("user.user_id"), nullable=True
    )
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=STATUS_APPROVED, index=True
    )
    complaint: Mapped[str] = mapped_column(Text, nullable=False)
    diagnosis: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    internal_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    customer_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    promised_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    customer: Mapped["Customer"] = relationship(
        "Customer",
        primaryjoin=(
            "and_(WorkOrder.customer_id==Customer.customer_id, "
            "WorkOrder.tenant_id==Customer.tenant_id)"
        ),
        foreign_keys="[WorkOrder.customer_id, WorkOrder.tenant_id]",
        viewonly=True,
    )
    vehicle: Mapped["Vehicle"] = relationship(
        "Vehicle",
        primaryjoin=(
            "and_(WorkOrder.vehicle_id==Vehicle.vehicle_id, "
            "WorkOrder.tenant_id==Vehicle.tenant_id)"
        ),
        foreign_keys="[WorkOrder.vehicle_id, WorkOrder.tenant_id]",
        viewonly=True,
    )
    estimate: Mapped[Optional["Estimate"]] = relationship(
        "Estimate",
        primaryjoin=(
            "and_(WorkOrder.estimate_id==Estimate.estimate_id, "
            "WorkOrder.tenant_id==Estimate.tenant_id)"
        ),
        foreign_keys="[WorkOrder.estimate_id, WorkOrder.tenant_id]",
        viewonly=True,
    )
    mechanic: Mapped[Optional["User"]] = relationship(
        "User", foreign_keys=[mechanic_user_id]
    )
    tenant: Mapped[Optional["Tenant"]] = relationship("Tenant", backref="work_orders")
    items: Mapped[List["WorkOrderItem"]] = relationship(
        "WorkOrderItem",
        back_populates="work_order",
        cascade="all, delete-orphan",
        order_by="WorkOrderItem.work_order_item_id",
        primaryjoin=(
            "and_(WorkOrder.work_order_id==WorkOrderItem.work_order_id, "
            "WorkOrder.tenant_id==WorkOrderItem.tenant_id)"
        ),
        foreign_keys="[WorkOrderItem.work_order_id, WorkOrderItem.tenant_id]",
    )
    status_history: Mapped[List["WorkOrderStatusHistory"]] = relationship(
        "WorkOrderStatusHistory",
        back_populates="work_order",
        cascade="all, delete-orphan",
        order_by="WorkOrderStatusHistory.changed_at",
        primaryjoin=(
            "and_(WorkOrder.work_order_id==WorkOrderStatusHistory.work_order_id, "
            "WorkOrder.tenant_id==WorkOrderStatusHistory.tenant_id)"
        ),
        foreign_keys="[WorkOrderStatusHistory.work_order_id, WorkOrderStatusHistory.tenant_id]",
    )
    checklists: Mapped[List["WorkOrderChecklist"]] = relationship(
        "WorkOrderChecklist",
        back_populates="work_order",
        cascade="all, delete-orphan",
        order_by="WorkOrderChecklist.checklist_id",
        primaryjoin=(
            "and_(WorkOrder.work_order_id==WorkOrderChecklist.work_order_id, "
            "WorkOrder.tenant_id==WorkOrderChecklist.tenant_id)"
        ),
        foreign_keys="[WorkOrderChecklist.work_order_id, WorkOrderChecklist.tenant_id]",
    )
    payments: Mapped[List["Payment"]] = relationship(
        "Payment",
        back_populates="work_order",
        cascade="all, delete-orphan",
        order_by="Payment.paid_at",
        primaryjoin=(
            "and_(WorkOrder.work_order_id==Payment.work_order_id, "
            "WorkOrder.tenant_id==Payment.tenant_id)"
        ),
        foreign_keys="[Payment.work_order_id, Payment.tenant_id]",
    )

    def _validate_related_tenant_scope(self) -> None:
        from app.models.customer import Customer
        from app.models.estimate import Estimate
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
            estimate_tenant = None
            if self.estimate_id is not None:
                estimate_tenant = db.session.execute(
                    db.select(Estimate.tenant_id).where(
                        Estimate.estimate_id == self.estimate_id
                    )
                ).scalar_one_or_none()
        if customer_tenant != tenant_id:
            raise TenantContextError("Registro relacionado pertence a outra oficina")
        if vehicle_row is None or vehicle_row[0] != tenant_id:
            raise TenantContextError("Registro relacionado pertence a outra oficina")
        if vehicle_row[1] != self.customer_id:
            raise TenantContextError("Veículo não pertence ao cliente da OS")
        if self.estimate_id is not None and estimate_tenant != tenant_id:
            raise TenantContextError("Orçamento relacionado pertence a outra oficina")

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
    def amount_paid(self) -> Decimal:
        total = Decimal("0.00")
        for payment in self.payments:
            if payment.status == "confirmed":
                total += Decimal(str(payment.amount or 0))
        return total.quantize(Decimal("0.01"))

    @property
    def balance_due(self) -> Decimal:
        balance = self.total_amount - self.amount_paid
        if balance < 0:
            return Decimal("0.00")
        return balance.quantize(Decimal("0.01"))

    def allowed_next_statuses(self) -> List[str]:
        return sorted(self.ALLOWED_TRANSITIONS.get(self.status, set()))


class WorkOrderItem(TenantScopedMixin, db.Model):
    """Item aplicado na OS (preço histórico)."""

    __tablename__ = "work_order_item"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "work_order_id"],
            ["work_order.tenant_id", "work_order.work_order_id"],
            onupdate="CASCADE",
            name="fk_work_order_item_work_order_tenant",
        ),
    )

    TYPE_PART = "part"
    TYPE_LABOR = "labor"
    TYPE_LABELS = {TYPE_PART: "Peça", TYPE_LABOR: "Mão de obra"}

    work_order_item_id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    work_order_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    estimate_item_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    item_type: Mapped[str] = mapped_column(String(16), nullable=False)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default=Decimal("1")
    )
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    discount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default=Decimal("0.00")
    )

    work_order: Mapped["WorkOrder"] = relationship(
        "WorkOrder",
        back_populates="items",
        primaryjoin=(
            "and_(WorkOrderItem.work_order_id==WorkOrder.work_order_id, "
            "WorkOrderItem.tenant_id==WorkOrder.tenant_id)"
        ),
        foreign_keys="[WorkOrderItem.work_order_id, WorkOrderItem.tenant_id]",
    )

    def _validate_related_tenant_scope(self) -> None:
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


class WorkOrderStatusHistory(TenantScopedMixin, db.Model):
    """Histórico de transição de status da OS."""

    __tablename__ = "work_order_status_history"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "work_order_id"],
            ["work_order.tenant_id", "work_order.work_order_id"],
            onupdate="CASCADE",
            name="fk_wo_status_history_work_order_tenant",
        ),
    )

    history_id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    work_order_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    from_status: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    to_status: Mapped[str] = mapped_column(String(32), nullable=False)
    changed_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow
    )
    changed_by_user_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("user.user_id"), nullable=True
    )
    note: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    work_order: Mapped["WorkOrder"] = relationship(
        "WorkOrder",
        back_populates="status_history",
        primaryjoin=(
            "and_(WorkOrderStatusHistory.work_order_id==WorkOrder.work_order_id, "
            "WorkOrderStatusHistory.tenant_id==WorkOrder.tenant_id)"
        ),
        foreign_keys="[WorkOrderStatusHistory.work_order_id, WorkOrderStatusHistory.tenant_id]",
    )

    def _validate_related_tenant_scope(self) -> None:
        tenant_id = self._resolve_scope_tenant_id()
        with db.session.no_autoflush:
            parent_tenant = db.session.execute(
                db.select(WorkOrder.tenant_id).where(
                    WorkOrder.work_order_id == self.work_order_id
                )
            ).scalar_one_or_none()
        if parent_tenant != tenant_id:
            raise TenantContextError("Registro relacionado pertence a outra oficina")


class WorkOrderChecklist(TenantScopedMixin, db.Model):
    """Checklist mínimo de entrada/saída do veículo."""

    __tablename__ = "work_order_checklist"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "work_order_id"],
            ["work_order.tenant_id", "work_order.work_order_id"],
            onupdate="CASCADE",
            name="fk_wo_checklist_work_order_tenant",
        ),
        UniqueConstraint(
            "tenant_id",
            "work_order_id",
            "phase",
            name="uq_work_order_checklist_phase",
        ),
    )

    PHASE_ENTRY = "entry"
    PHASE_EXIT = "exit"
    PHASE_LABELS = {PHASE_ENTRY: "Entrada", PHASE_EXIT: "Saída"}

    checklist_id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    work_order_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    phase: Mapped[str] = mapped_column(String(16), nullable=False)
    mileage: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    fuel_level: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    damages_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    belongings_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow
    )
    recorded_by_user_id: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey("user.user_id"), nullable=True
    )

    work_order: Mapped["WorkOrder"] = relationship(
        "WorkOrder",
        back_populates="checklists",
        primaryjoin=(
            "and_(WorkOrderChecklist.work_order_id==WorkOrder.work_order_id, "
            "WorkOrderChecklist.tenant_id==WorkOrder.tenant_id)"
        ),
        foreign_keys="[WorkOrderChecklist.work_order_id, WorkOrderChecklist.tenant_id]",
    )

    def _validate_related_tenant_scope(self) -> None:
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
    def phase_label(self) -> str:
        return self.PHASE_LABELS.get(self.phase, self.phase)
