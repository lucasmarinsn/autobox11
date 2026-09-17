"""
Job Model - SQLAlchemy ORM
Work orders with services and parts, multi-tenant scoped
"""
from typing import List, Optional, Tuple
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import (
    String,
    Date,
    Numeric,
    Boolean,
    Integer,
    ForeignKey,
    ForeignKeyConstraint,
    UniqueConstraint,
    and_,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.ext.hybrid import hybrid_property
from app.extensions import db
from app.models.base import TenantContextError, TenantScopedMixin


class JobService(db.Model):
    """Junction table for Job-Service relationship (tenant-scoped)."""

    __tablename__ = 'job_service'
    __table_args__ = (
        ForeignKeyConstraint(
            ['tenant_id', 'job_id'],
            ['job.tenant_id', 'job.job_id'],
            onupdate='CASCADE',
            name='fk_job_service_job_tenant',
        ),
        ForeignKeyConstraint(
            ['tenant_id', 'service_id'],
            ['service.tenant_id', 'service.service_id'],
            onupdate='CASCADE',
            name='fk_job_service_service_tenant',
        ),
    )

    tenant_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    job_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    service_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    qty: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    job: Mapped["Job"] = relationship(
        "Job",
        back_populates="job_services",
        primaryjoin="and_(JobService.job_id==Job.job_id, JobService.tenant_id==Job.tenant_id)",
        foreign_keys="[JobService.job_id, JobService.tenant_id]",
        overlaps="job_services,service",
    )
    service: Mapped["Service"] = relationship(
        "Service",
        back_populates="job_services",
        primaryjoin=(
            "and_(JobService.service_id==Service.service_id, "
            "JobService.tenant_id==Service.tenant_id)"
        ),
        foreign_keys="[JobService.service_id, JobService.tenant_id]",
        overlaps="job,job_services",
    )

    def validate_tenant_consistency(self) -> None:
        """Reject junction rows that disagree with job/service tenants."""
        from app.models.service import Service

        job = db.session.get(Job, self.job_id)
        service = db.session.get(Service, self.service_id)
        if (
            job is None
            or service is None
            or job.tenant_id != self.tenant_id
            or service.tenant_id != self.tenant_id
        ):
            raise TenantContextError("Registro relacionado pertence a outra oficina")

    @property
    def total_cost(self) -> Decimal:
        """Calculate total cost for this service entry"""
        return self.service.cost * Decimal(str(self.qty))


class JobPart(db.Model):
    """Junction table for Job-Part relationship (tenant-scoped)."""

    __tablename__ = 'job_part'
    __table_args__ = (
        ForeignKeyConstraint(
            ['tenant_id', 'job_id'],
            ['job.tenant_id', 'job.job_id'],
            onupdate='CASCADE',
            name='fk_job_part_job_tenant',
        ),
        ForeignKeyConstraint(
            ['tenant_id', 'part_id'],
            ['part.tenant_id', 'part.part_id'],
            onupdate='CASCADE',
            name='fk_job_part_part_tenant',
        ),
    )

    tenant_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    job_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    part_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    qty: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    job: Mapped["Job"] = relationship(
        "Job",
        back_populates="job_parts",
        primaryjoin="and_(JobPart.job_id==Job.job_id, JobPart.tenant_id==Job.tenant_id)",
        foreign_keys="[JobPart.job_id, JobPart.tenant_id]",
        overlaps="job_parts,part",
    )
    part: Mapped["Part"] = relationship(
        "Part",
        back_populates="job_parts",
        primaryjoin="and_(JobPart.part_id==Part.part_id, JobPart.tenant_id==Part.tenant_id)",
        foreign_keys="[JobPart.part_id, JobPart.tenant_id]",
        overlaps="job,job_parts",
    )

    def validate_tenant_consistency(self) -> None:
        """Reject junction rows that disagree with job/part tenants."""
        from app.models.part import Part

        job = db.session.get(Job, self.job_id)
        part = db.session.get(Part, self.part_id)
        if (
            job is None
            or part is None
            or job.tenant_id != self.tenant_id
            or part.tenant_id != self.tenant_id
        ):
            raise TenantContextError("Registro relacionado pertence a outra oficina")

    @property
    def total_cost(self) -> Decimal:
        """Calculate total cost for this part entry"""
        return self.part.cost * Decimal(str(self.qty))


class Job(TenantScopedMixin, db.Model):
    """Job (Work Order) model class.

    Note (documented limitation, no new migration this round):
    ``customer`` and ``assigned_to`` still use single-column FKs from the
    legacy schema. Cross-tenant parental integrity is enforced fail-closed
    in the ORM (``_validate_related_tenant_scope`` + Session ``before_flush``).
    Junction tables ``job_service`` / ``job_part`` already use composite
    tenant FKs via migration 006.
    """

    __tablename__ = 'job'
    __table_args__ = (
        UniqueConstraint('tenant_id', 'job_id', name='uq_job_tenant_job_id'),
    )

    job_id: Mapped[int] = mapped_column(primary_key=True)
    tenant_id: Mapped[int] = mapped_column(
        Integer, ForeignKey('tenant.tenant_id'), nullable=False, index=True
    )
    job_date: Mapped[date] = mapped_column(Date, nullable=False)
    customer: Mapped[int] = mapped_column(
        ForeignKey('customer.customer_id', onupdate='CASCADE'), nullable=False
    )
    total_cost: Mapped[Optional[Decimal]] = mapped_column(Numeric(6, 2), nullable=True)
    completed: Mapped[bool] = mapped_column(Boolean, default=False)
    paid: Mapped[bool] = mapped_column(Boolean, default=False)
    assigned_to: Mapped[Optional[int]] = mapped_column(
        Integer, ForeignKey('user.user_id'), nullable=True
    )

    customer_rel: Mapped["Customer"] = relationship("Customer", back_populates="jobs")
    job_services: Mapped[List["JobService"]] = relationship(
        "JobService",
        back_populates="job",
        cascade="all, delete-orphan",
        primaryjoin="and_(Job.job_id==JobService.job_id, Job.tenant_id==JobService.tenant_id)",
        foreign_keys="[JobService.job_id, JobService.tenant_id]",
        overlaps="service,job_services",
    )
    job_parts: Mapped[List["JobPart"]] = relationship(
        "JobPart",
        back_populates="job",
        cascade="all, delete-orphan",
        primaryjoin="and_(Job.job_id==JobPart.job_id, Job.tenant_id==JobPart.tenant_id)",
        foreign_keys="[JobPart.job_id, JobPart.tenant_id]",
        overlaps="part,job_parts",
    )
    assignee: Mapped[Optional["User"]] = relationship("User", foreign_keys=[assigned_to])
    tenant: Mapped[Optional["Tenant"]] = relationship("Tenant", backref="jobs")

    def _validate_related_tenant_scope(self) -> None:
        """Reject jobs whose customer belongs to another tenant."""
        from app.models.customer import Customer

        tenant_id = self._resolve_scope_tenant_id()
        with db.session.no_autoflush:
            customer_tenant_id = db.session.execute(
                db.select(Customer.tenant_id).where(
                    Customer.customer_id == self.customer
                )
            ).scalar_one_or_none()
        if customer_tenant_id != tenant_id:
            raise TenantContextError("Registro relacionado pertence a outra oficina")

    def save(self) -> 'Job':
        """Save only when the customer belongs to the selected tenant."""
        return super().save()

    @classmethod
    def get_current_jobs(cls, page: int = 1, per_page: int = 10) -> Tuple[List['Job'], int]:
        """Get current incomplete jobs with pagination, scoped to tenant"""
        from app.models.customer import Customer

        base_filter = [cls.completed == False]
        tenant_id = cls.current_tenant_id()
        base_filter.append(cls.tenant_id == tenant_id)

        total = db.session.execute(
            db.select(db.func.count()).select_from(cls).where(and_(*base_filter))
        ).scalar() or 0

        offset = (page - 1) * per_page
        query = (
            db.select(cls)
            .where(and_(*base_filter))
            .join(
                Customer,
                and_(
                    cls.customer == Customer.customer_id,
                    Customer.tenant_id == tenant_id,
                ),
            )
            .order_by(Customer.first_name, Customer.family_name, cls.job_date.desc())
            .offset(offset)
            .limit(per_page)
        )

        jobs = list(db.session.execute(query).scalars())
        return jobs, total

    @classmethod
    def get_all_with_customer_info(cls) -> List['Job']:
        """Get all jobs with customer information loaded, scoped to tenant"""
        from app.models.customer import Customer
        tenant_id = cls.current_tenant_id()
        query = db.select(cls).join(
            Customer,
            and_(
                cls.customer == Customer.customer_id,
                Customer.tenant_id == tenant_id,
            ),
        )
        query = query.where(cls.tenant_id == tenant_id)
        query = query.order_by(cls.job_date.desc())
        return list(db.session.execute(query).scalars())

    @classmethod
    def get_unpaid_jobs(cls, customer_name: Optional[str] = None) -> List['Job']:
        """Get unpaid jobs, optionally filtered by customer name"""
        from app.models.customer import Customer

        filters = [cls.paid == False]
        tenant_id = cls.current_tenant_id()
        filters.append(cls.tenant_id == tenant_id)

        query = db.select(cls).join(
            Customer,
            and_(
                cls.customer == Customer.customer_id,
                Customer.tenant_id == tenant_id,
            ),
        ).where(and_(*filters))

        if customer_name and customer_name != 'Choose...':
            full_name_expr = db.func.concat(
                db.func.coalesce(Customer.first_name, ''), ' ', Customer.family_name
            )
            query = query.where(full_name_expr == customer_name)

        query = query.order_by(Customer.family_name, Customer.first_name, cls.job_date)
        return list(db.session.execute(query).scalars())

    @classmethod
    def get_overdue_jobs(cls, days_threshold: int = 14) -> List['Job']:
        """Get overdue jobs (unpaid and past threshold)"""
        from app.models.customer import Customer
        import datetime as dt

        threshold_date = date.today() - dt.timedelta(days=days_threshold)
        filters = [cls.paid == False, cls.job_date < threshold_date]
        tenant_id = cls.current_tenant_id()
        filters.append(cls.tenant_id == tenant_id)

        query = (
            db.select(cls)
            .join(
                Customer,
                and_(
                    cls.customer == Customer.customer_id,
                    Customer.tenant_id == tenant_id,
                ),
            )
            .where(and_(*filters))
            .order_by(cls.job_date.asc())
        )

        return list(db.session.execute(query).scalars())

    def get_services(self) -> List[dict]:
        """Get services for this job"""
        self._assert_tenant_scope()
        return [
            {
                'service_name': js.service.service_name,
                'qty': js.qty,
                'cost': float(js.service.cost),
                'total_cost': float(js.total_cost)
            }
            for js in self.job_services
        ]

    def get_parts(self) -> List[dict]:
        """Get parts for this job"""
        self._assert_tenant_scope()
        return [
            {
                'part_name': jp.part.part_name,
                'qty': jp.qty,
                'cost': float(jp.part.cost),
                'total_cost': float(jp.total_cost)
            }
            for jp in self.job_parts
        ]

    def add_service(self, service_id: int, quantity: int) -> bool:
        """Add a service to this job"""
        tenant_id = self._assert_tenant_scope()
        if self.completed:
            raise ValueError("Cannot modify a completed job")

        from app.models.service import Service
        service = Service.find_by_id(service_id)
        if not service:
            raise ValueError(f"Service {service_id} not found")

        job_service = JobService(
            tenant_id=tenant_id,
            job_id=self.job_id,
            service_id=service_id,
            qty=quantity,
        )
        job_service.validate_tenant_consistency()
        db.session.add(job_service)
        self._update_total_cost()
        db.session.commit()
        return True

    def add_part(self, part_id: int, quantity: int) -> bool:
        """Add a part to this job"""
        tenant_id = self._assert_tenant_scope()
        if self.completed:
            raise ValueError("Cannot modify a completed job")

        from app.models.part import Part
        part = Part.find_by_id(part_id)
        if not part:
            raise ValueError(f"Part {part_id} not found")

        job_part = JobPart(
            tenant_id=tenant_id,
            job_id=self.job_id,
            part_id=part_id,
            qty=quantity,
        )
        job_part.validate_tenant_consistency()
        db.session.add(job_part)
        self._update_total_cost()
        db.session.commit()
        return True

    def mark_as_completed(self) -> bool:
        """Mark job as completed"""
        self._assert_tenant_scope()
        self.completed = True
        db.session.commit()
        return True

    def mark_as_paid(self) -> bool:
        """Mark job as paid"""
        self._assert_tenant_scope()
        self.paid = True
        db.session.commit()
        return True

    def _update_total_cost(self) -> None:
        """Recalculate and update total cost"""
        service_total = sum(js.total_cost for js in self.job_services)
        part_total = sum(jp.total_cost for jp in self.job_parts)
        self.total_cost = service_total + part_total

    @hybrid_property
    def is_overdue(self) -> bool:
        """Check if job is overdue (14 days threshold)"""
        if self.paid or not self.job_date:
            return False
        days_diff = (date.today() - self.job_date).days
        return days_diff > 14

    @property
    def status_text(self) -> str:
        """Get status text"""
        if self.completed and self.paid:
            return "Completed & Paid"
        elif self.completed:
            return "Completed - Unpaid"
        else:
            return "In Progress"

    @property
    def days_since_job(self) -> int:
        """Days since job was created"""
        if not self.job_date:
            return 0
        return (date.today() - self.job_date).days

    def to_dict(self) -> dict:
        """Convert to dictionary with computed fields"""
        data = super().to_dict()
        data['is_overdue'] = self.is_overdue
        data['status_text'] = self.status_text
        data['days_since_job'] = self.days_since_job
        if self.total_cost:
            data['total_cost'] = float(self.total_cost)
        if self.customer_rel:
            data['first_name'] = self.customer_rel.first_name
            data['family_name'] = self.customer_rel.family_name
            data['customer_id'] = self.customer_rel.customer_id
        return data


from sqlalchemy import event as sa_event
from sqlalchemy.orm import Session

from app.models.customer import Customer
from app.models.service import Service
from app.models.part import Part


@sa_event.listens_for(Session, "before_flush")
def _validate_tenant_scoped_relationships(session, flush_context, instances):
    """Fail closed on direct inserts/updates that cross tenant boundaries."""
    from app.models.inventory import Inventory, InventoryTransaction

    for obj in list(session.new) + list(session.dirty):
        if isinstance(obj, (JobService, JobPart)):
            obj.validate_tenant_consistency()
        elif isinstance(obj, Job):
            obj.validate_parent_tenant_consistency()
        elif isinstance(obj, Inventory):
            obj.validate_parent_tenant_consistency()
        elif isinstance(obj, InventoryTransaction):
            obj.validate_parent_tenant_consistency()
