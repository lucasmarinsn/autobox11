"""
Vehicle Inspection Models — Checklist de vistoria de entrada com avarias e fotos.
"""
from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, List, Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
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
    from app.models.vehicle import Vehicle
    from app.models.work_order import WorkOrder


class VehicleInspection(TenantScopedMixin, TimestampMixin, db.Model):
    """Checklist de vistoria de entrada do veículo."""

    __tablename__ = "vehicle_inspection"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "inspection_id",
            name="uq_vehicle_inspection_tenant_inspection_id",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "vehicle_id"],
            ["vehicle.tenant_id", "vehicle.vehicle_id"],
            onupdate="CASCADE",
            name="fk_inspection_vehicle_tenant",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "work_order_id"],
            ["work_order.tenant_id", "work_order.work_order_id"],
            onupdate="CASCADE",
            name="fk_inspection_work_order_tenant",
        ),
    )

    FUEL_LEVELS = ("empty", "reserve", "1/4", "1/2", "3/4", "full")
    FUEL_LABELS = {
        "empty": "Vazio",
        "reserve": "Reserva",
        "1/4": "1/4",
        "1/2": "1/2",
        "3/4": "3/4",
        "full": "Cheio",
    }

    inspection_id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenant.tenant_id"), nullable=False, index=True
    )
    vehicle_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    work_order_id: Mapped[Optional[int]] = mapped_column(
        Integer, nullable=True, index=True
    )
    inspector_user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("user.user_id"), nullable=False, index=True
    )

    current_km: Mapped[int] = mapped_column(Integer, nullable=False)
    fuel_level: Mapped[str] = mapped_column(String(20), nullable=False)
    has_spare_tire: Mapped[bool] = mapped_column(Boolean, default=True)
    has_jack: Mapped[bool] = mapped_column(Boolean, default=True)
    has_wheel_wrench: Mapped[bool] = mapped_column(Boolean, default=True)
    has_triangle: Mapped[bool] = mapped_column(Boolean, default=True)
    belongings_left_in_car: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    damages_diagram: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    vehicle: Mapped["Vehicle"] = relationship(
        "Vehicle",
        primaryjoin=(
            "and_(VehicleInspection.vehicle_id==Vehicle.vehicle_id, "
            "VehicleInspection.tenant_id==Vehicle.tenant_id)"
        ),
        foreign_keys="[VehicleInspection.vehicle_id, VehicleInspection.tenant_id]",
        viewonly=True,
    )
    work_order: Mapped[Optional["WorkOrder"]] = relationship(
        "WorkOrder",
        primaryjoin=(
            "and_(VehicleInspection.work_order_id==WorkOrder.work_order_id, "
            "VehicleInspection.tenant_id==WorkOrder.tenant_id)"
        ),
        foreign_keys="[VehicleInspection.work_order_id, VehicleInspection.tenant_id]",
        viewonly=True,
    )
    inspector: Mapped["User"] = relationship(
        "User",
        foreign_keys="[VehicleInspection.inspector_user_id]",
    )
    photos: Mapped[List["InspectionPhoto"]] = relationship(
        "InspectionPhoto",
        back_populates="inspection",
        cascade="all, delete-orphan",
        order_by="InspectionPhoto.photo_id",
        primaryjoin=(
            "and_(VehicleInspection.inspection_id==InspectionPhoto.inspection_id, "
            "VehicleInspection.tenant_id==InspectionPhoto.tenant_id)"
        ),
        foreign_keys="[InspectionPhoto.inspection_id, InspectionPhoto.tenant_id]",
    )
    tenant: Mapped[Optional["Tenant"]] = relationship(
        "Tenant", backref=db.backref("inspections", overlaps="vehicle,tenant")
    )

    def _validate_related_tenant_scope(self) -> None:
        from app.models.user import User
        from app.models.vehicle import Vehicle
        from app.models.tenant_membership import TenantMembership

        tenant_id = self._resolve_scope_tenant_id()
        with db.session.no_autoflush:
            vehicle_tenant = db.session.execute(
                db.select(Vehicle.tenant_id).where(
                    Vehicle.vehicle_id == self.vehicle_id
                )
            ).scalar_one_or_none()
            inspector_membership = db.session.execute(
                db.select(TenantMembership.tenant_id).where(
                    TenantMembership.user_id == self.inspector_user_id,
                    TenantMembership.tenant_id == tenant_id,
                )
            ).scalar_one_or_none()
        if vehicle_tenant != tenant_id:
            raise TenantContextError("Registro relacionado pertence a outra oficina")
        if inspector_membership is None:
            raise TenantContextError("Inspector não pertence a esta oficina")

    @property
    def fuel_label(self) -> str:
        return self.FUEL_LABELS.get(self.fuel_level, self.fuel_level)

    def to_dict(self):
        data = super().to_dict()
        data["fuel_label"] = self.fuel_label
        data["photos_count"] = len(self.photos)
        return data


class InspectionPhoto(TenantScopedMixin, db.Model):
    """Fotos anexadas à inspeção do veículo."""

    __tablename__ = "inspection_photo"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "photo_id", name="uq_inspection_photo_tenant_photo_id"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "inspection_id"],
            ["vehicle_inspection.tenant_id", "vehicle_inspection.inspection_id"],
            onupdate="CASCADE",
            name="fk_photo_inspection_tenant",
        ),
    )

    photo_id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenant.tenant_id"), nullable=False, index=True
    )
    inspection_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    original_filename: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    caption: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    taken_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow
    )

    inspection: Mapped["VehicleInspection"] = relationship(
        "VehicleInspection",
        back_populates="photos",
        primaryjoin=(
            "and_(VehicleInspection.inspection_id==InspectionPhoto.inspection_id, "
            "VehicleInspection.tenant_id==InspectionPhoto.tenant_id)"
        ),
        foreign_keys="[InspectionPhoto.inspection_id, InspectionPhoto.tenant_id]",
    )

    def _validate_related_tenant_scope(self) -> None:
        tenant_id = self._resolve_scope_tenant_id()
        with db.session.no_autoflush:
            parent_tenant = db.session.execute(
                db.select(VehicleInspection.tenant_id).where(
                    VehicleInspection.inspection_id == self.inspection_id
                )
            ).scalar_one_or_none()
        if parent_tenant != tenant_id:
            raise TenantContextError("Registro relacionado pertence a outra oficina")
