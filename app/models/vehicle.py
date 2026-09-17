"""
Vehicle Model - SQLAlchemy ORM
Tenant-scoped vehicles belonging to a customer
"""
from __future__ import annotations

from typing import TYPE_CHECKING, List, Optional

from sqlalchemy import (
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.base import TenantContextError, TenantScopedMixin

if TYPE_CHECKING:
    from app.models.customer import Customer
    from app.models.tenant import Tenant


class Vehicle(TenantScopedMixin, db.Model):
    """Vehicle registered to a workshop customer."""

    __tablename__ = "vehicle"
    __table_args__ = (
        UniqueConstraint("tenant_id", "plate", name="uq_vehicle_tenant_plate"),
        UniqueConstraint(
            "tenant_id", "vehicle_id", name="uq_vehicle_tenant_vehicle_id"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customer.tenant_id", "customer.customer_id"],
            onupdate="CASCADE",
            name="fk_vehicle_customer_tenant",
        ),
    )

    vehicle_id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenant.tenant_id"), nullable=False, index=True
    )
    customer_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    plate: Mapped[str] = mapped_column(String(8), nullable=False)
    make: Mapped[str] = mapped_column(String(50), nullable=False)
    model: Mapped[str] = mapped_column(String(50), nullable=False)
    year: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    color: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    mileage: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    customer: Mapped["Customer"] = relationship(
        "Customer",
        back_populates="vehicles",
        primaryjoin=(
            "and_(Vehicle.customer_id==Customer.customer_id, "
            "Vehicle.tenant_id==Customer.tenant_id)"
        ),
        foreign_keys="[Vehicle.customer_id, Vehicle.tenant_id]",
    )
    tenant: Mapped[Optional["Tenant"]] = relationship(
        "Tenant",
        backref=db.backref("vehicles", overlaps="customer,vehicles"),
        overlaps="customer,vehicles",
    )

    def _validate_related_tenant_scope(self) -> None:
        """Reject vehicles whose customer belongs to another tenant."""
        from app.models.customer import Customer

        tenant_id = self._resolve_scope_tenant_id()
        with db.session.no_autoflush:
            customer_tenant_id = db.session.execute(
                db.select(Customer.tenant_id).where(
                    Customer.customer_id == self.customer_id
                )
            ).scalar_one_or_none()
        if customer_tenant_id != tenant_id:
            raise TenantContextError("Registro relacionado pertence a outra oficina")

    def display_label(self) -> str:
        """Short label for lists and history placeholders."""
        return f"{self.plate} — {self.make} {self.model}".strip()

    def validate(self) -> List[str]:
        """Validate vehicle fields; returns pt-BR messages."""
        from app.utils.validators import validate_vehicle_data

        result = validate_vehicle_data(
            {
                "plate": self.plate,
                "make": self.make,
                "model": self.model,
                "year": self.year,
                "color": self.color or "",
                "mileage": self.mileage,
                "notes": self.notes or "",
            }
        )
        return result.get_errors()

    def to_dict(self):
        data = super().to_dict()
        data["display_label"] = self.display_label()
        return data
