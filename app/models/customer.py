"""
Customer Model - SQLAlchemy ORM
Multi-tenant customer management (PF/PJ)
"""
from __future__ import annotations

from typing import TYPE_CHECKING, List, Optional

from sqlalchemy import String, Integer, ForeignKey, UniqueConstraint, and_
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.base import TenantScopedMixin

if TYPE_CHECKING:
    from app.models.job import Job
    from app.models.tenant import Tenant
    from app.models.vehicle import Vehicle


class Customer(TenantScopedMixin, db.Model):
    """Customer model class"""

    __tablename__ = "customer"
    __table_args__ = (
        UniqueConstraint("tenant_id", "email", name="uq_customer_tenant_email"),
        UniqueConstraint(
            "tenant_id", "customer_id", name="uq_customer_tenant_customer_id"
        ),
        UniqueConstraint("tenant_id", "document", name="uq_customer_tenant_document"),
    )

    customer_id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("tenant.tenant_id"), nullable=False, index=True
    )
    person_type: Mapped[str] = mapped_column(String(2), nullable=False, default="pf")
    first_name: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    family_name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    phone: Mapped[str] = mapped_column(String(11), nullable=False)
    whatsapp: Mapped[Optional[str]] = mapped_column(String(11), nullable=True)
    document: Mapped[Optional[str]] = mapped_column(String(14), nullable=True)

    jobs: Mapped[List["Job"]] = relationship(
        "Job", back_populates="customer_rel", lazy="dynamic"
    )
    vehicles: Mapped[List["Vehicle"]] = relationship(
        "Vehicle",
        back_populates="customer",
        lazy="dynamic",
        primaryjoin=(
            "and_(Customer.customer_id==Vehicle.customer_id, "
            "Customer.tenant_id==Vehicle.tenant_id)"
        ),
        foreign_keys="[Vehicle.customer_id, Vehicle.tenant_id]",
    )
    tenant: Mapped[Optional["Tenant"]] = relationship("Tenant", backref="customers")

    @property
    def full_name(self) -> str:
        """Display name (PF nome+sobrenome or PJ fantasia/razão)."""
        if self.person_type == "pj":
            trade = (self.first_name or "").strip()
            legal = (self.family_name or "").strip()
            if trade and legal and trade != legal:
                return f"{trade} ({legal})"
            return trade or legal
        first = self.first_name or ""
        family = self.family_name or ""
        return f"{first} {family}".strip()

    def has_overdue_bills(self) -> bool:
        """Check if customer has any overdue (unpaid > 14 days) bills"""
        from datetime import date, timedelta

        from app.models.job import Job

        tenant_id = self._assert_tenant_scope()
        threshold_date = date.today() - timedelta(days=14)
        count = db.session.execute(
            db.select(db.func.count())
            .select_from(Job)
            .where(
                and_(
                    Job.tenant_id == tenant_id,
                    Job.customer == self.customer_id,
                    Job.paid == False,  # noqa: E712
                    Job.job_date < threshold_date,
                )
            )
        ).scalar()
        return (count or 0) > 0

    @classmethod
    def search_by_name(cls, search_term: str, search_type: str = "both") -> List["Customer"]:
        """Search customers by name, scoped to current tenant"""
        search_pattern = f"%{search_term}%"
        tenant_id = cls.current_tenant_id()
        query = db.select(cls).where(cls.tenant_id == tenant_id)

        if search_type == "first_name":
            query = query.where(cls.first_name.ilike(search_pattern))
        elif search_type == "family_name":
            query = query.where(cls.family_name.ilike(search_pattern))
        else:
            query = query.where(
                db.or_(
                    cls.first_name.ilike(search_pattern),
                    cls.family_name.ilike(search_pattern),
                    cls.document.ilike(search_pattern),
                    cls.phone.ilike(search_pattern),
                    cls.whatsapp.ilike(search_pattern),
                    cls.email.ilike(search_pattern),
                )
            )

        query = query.order_by(cls.family_name, cls.first_name)
        return list(db.session.execute(query).scalars())

    @classmethod
    def get_all_sorted(cls) -> List["Customer"]:
        """Get all customers sorted by name, scoped to current tenant"""
        tenant_id = cls.current_tenant_id()
        query = (
            db.select(cls)
            .where(cls.tenant_id == tenant_id)
            .order_by(cls.family_name, cls.first_name)
        )
        return list(db.session.execute(query).scalars())

    def get_jobs(self, completed_only: bool = False) -> List["Job"]:
        """Get customer's work orders"""
        from app.models.job import Job

        self._assert_tenant_scope()
        query = self.jobs
        if completed_only:
            query = query.filter(Job.completed == True)  # noqa: E712
        return query.order_by(Job.job_date.desc()).all()

    def get_vehicles(self) -> List["Vehicle"]:
        """Get customer's vehicles in the current tenant."""
        from app.models.vehicle import Vehicle

        self._assert_tenant_scope()
        return self.vehicles.order_by(Vehicle.plate.asc()).all()

    def get_unpaid_jobs(self) -> List["Job"]:
        """Get customer's unpaid orders"""
        from app.models.job import Job

        self._assert_tenant_scope()
        return self.jobs.filter(Job.paid == False).order_by(Job.job_date.asc()).all()  # noqa: E712

    def get_total_unpaid_amount(self) -> float:
        """Get customer's total unpaid amount"""
        from app.models.job import Job

        tenant_id = self._assert_tenant_scope()
        result = db.session.execute(
            db.select(db.func.coalesce(db.func.sum(Job.total_cost), 0)).where(
                and_(
                    Job.tenant_id == tenant_id,
                    Job.customer == self.customer_id,
                    Job.paid == False,  # noqa: E712
                )
            )
        ).scalar()
        return float(result or 0)

    def get_total_revenue(self) -> float:
        """Sum of paid job totals for this customer."""
        from app.models.job import Job

        tenant_id = self._assert_tenant_scope()
        result = db.session.execute(
            db.select(db.func.coalesce(db.func.sum(Job.total_cost), 0)).where(
                and_(
                    Job.tenant_id == tenant_id,
                    Job.customer == self.customer_id,
                    Job.paid == True,  # noqa: E712
                )
            )
        ).scalar()
        return float(result or 0)

    def validate(self) -> List[str]:
        """Validate customer data; legacy rows without document stay soft."""
        from app.utils.validators import validate_customer_data

        payload = {
            "first_name": self.first_name or "",
            "family_name": self.family_name or "",
            "email": self.email or "",
            "phone": self.phone or "",
            "whatsapp": self.whatsapp or "",
        }
        if self.document:
            payload["person_type"] = self.person_type or "pf"
            payload["document"] = self.document
        return validate_customer_data(payload).get_errors()

    def to_dict(self):
        """Convert to dictionary with computed fields"""
        data = super().to_dict()
        data["full_name"] = self.full_name
        return data
