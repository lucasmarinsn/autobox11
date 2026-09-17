"""
Base Model Mixins
Provides common functionality for SQLAlchemy models
"""
from datetime import datetime
from typing import Dict, Any, List, Optional, Type, TypeVar
from sqlalchemy import inspect, Integer, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column
from flask import g, has_request_context
from app.extensions import db

T = TypeVar('T', bound='BaseModelMixin')


class BaseModelMixin:
    """Mixin providing common model functionality"""

    def save(self) -> 'BaseModelMixin':
        """Save the model instance to database"""
        db.session.add(self)
        db.session.commit()
        return self

    def delete(self) -> bool:
        """Delete the model instance from database"""
        db.session.delete(self)
        db.session.commit()
        return True

    @classmethod
    def find_by_id(cls: Type[T], pk_value: Any) -> Optional[T]:
        """Find a record by primary key"""
        return db.session.get(cls, pk_value)

    @classmethod
    def find_all(cls: Type[T], order_by: Optional[str] = None) -> List[T]:
        """Find all records, optionally ordered"""
        query = db.select(cls)
        if order_by:
            order_parts = [part.strip() for part in order_by.split(',')]
            for part in order_parts:
                if ' DESC' in part.upper():
                    col_name = part.upper().replace(' DESC', '').strip().lower()
                    if hasattr(cls, col_name):
                        query = query.order_by(getattr(cls, col_name).desc())
                else:
                    col_name = part.upper().replace(' ASC', '').strip().lower()
                    if hasattr(cls, col_name):
                        query = query.order_by(getattr(cls, col_name))
        return list(db.session.execute(query).scalars())

    @classmethod
    def count(cls: Type[T], **filters) -> int:
        """Count records matching filters"""
        query = db.select(db.func.count()).select_from(cls)
        for key, value in filters.items():
            if hasattr(cls, key):
                query = query.where(getattr(cls, key) == value)
        result = db.session.execute(query).scalar()
        return result or 0

    def to_dict(self) -> Dict[str, Any]:
        """Convert model to dictionary"""
        result = {}
        for column in inspect(self.__class__).columns:
            value = getattr(self, column.key)
            if isinstance(value, datetime):
                value = value.isoformat()
            result[column.key] = value
        return result

    def update(self, **kwargs) -> 'BaseModelMixin':
        """Update model attributes"""
        for key, value in kwargs.items():
            if hasattr(self, key):
                setattr(self, key, value)
        db.session.commit()
        return self

    def __repr__(self) -> str:
        """String representation"""
        mapper = inspect(self.__class__)
        pk_cols = [col.key for col in mapper.primary_key]
        pk_values = [getattr(self, col) for col in pk_cols]
        pk_str = ', '.join(f"{k}={v}" for k, v in zip(pk_cols, pk_values))
        return f"<{self.__class__.__name__}({pk_str})>"


class TimestampMixin:
    """Mixin for created_at and updated_at timestamps"""
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class TenantContextError(RuntimeError):
    """Raised when operational data is accessed without a valid tenant."""


class TenantScopedMixin(BaseModelMixin):
    """
    Mixin for models that belong to a tenant.
    Auto-filters queries by g.current_tenant_id and auto-sets tenant_id on save.
    Models using this mixin must define their own tenant_id column.
    """

    @classmethod
    def current_tenant_id(cls) -> int:
        """Return the selected tenant or fail closed."""
        if not has_request_context():
            raise TenantContextError("Contexto da oficina não foi definido")
        tenant_id = getattr(g, 'current_tenant_id', None)
        try:
            tenant_id = int(tenant_id)
        except (TypeError, ValueError):
            raise TenantContextError("Contexto da oficina não foi definido") from None
        if tenant_id <= 0:
            raise TenantContextError("Contexto da oficina não foi definido")
        return tenant_id

    @classmethod
    def _get_current_tenant_id(cls) -> int:
        """Backward-compatible strict tenant lookup for model helpers."""
        return cls.current_tenant_id()

    def _assert_tenant_scope(self) -> int:
        tenant_id = self.current_tenant_id()
        instance_tenant_id = getattr(self, 'tenant_id', None)
        if instance_tenant_id is not None and int(instance_tenant_id) != tenant_id:
            raise TenantContextError("Registro pertence a outra oficina")
        return tenant_id

    def _resolve_scope_tenant_id(self) -> int:
        """Prefer the instance tenant_id, then the request tenant context."""
        instance_tenant_id = getattr(self, 'tenant_id', None)
        if instance_tenant_id is not None:
            return int(instance_tenant_id)
        return self.current_tenant_id()

    def _validate_related_tenant_scope(self) -> None:
        """Hook for subclasses to reject cross-tenant parent FKs."""
        return None

    def validate_parent_tenant_consistency(self) -> None:
        """Validate parental FKs for flush paths that bypass save()/update()."""
        self._validate_related_tenant_scope()

    def save(self) -> 'TenantScopedMixin':
        """Save with automatic tenant_id assignment"""
        tenant_id = self.current_tenant_id()
        if getattr(self, 'tenant_id', None) is None:
            self.tenant_id = tenant_id
        elif int(self.tenant_id) != tenant_id:
            raise TenantContextError("Registro pertence a outra oficina")
        self._validate_related_tenant_scope()
        db.session.add(self)
        db.session.commit()
        return self

    def update(self, **kwargs) -> 'TenantScopedMixin':
        """Update only an instance belonging to the selected tenant."""
        tenant_id = self._assert_tenant_scope()
        if 'tenant_id' in kwargs and int(kwargs['tenant_id']) != tenant_id:
            raise TenantContextError("Registro pertence a outra oficina")
        for key, value in kwargs.items():
            if hasattr(self, key):
                setattr(self, key, value)
        self._validate_related_tenant_scope()
        db.session.commit()
        return self

    def delete(self) -> bool:
        """Delete only an instance belonging to the selected tenant."""
        self._assert_tenant_scope()
        db.session.delete(self)
        db.session.commit()
        return True

    @classmethod
    def find_by_id(cls, pk_value: Any) -> Optional['TenantScopedMixin']:
        """Find by primary key, filtered by current tenant"""
        tenant_id = cls.current_tenant_id()
        primary_key = inspect(cls).primary_key[0]
        return db.session.execute(
            db.select(cls).where(
                cls.tenant_id == tenant_id,
                primary_key == pk_value,
            )
        ).scalar_one_or_none()

    @classmethod
    def find_all(cls, order_by: Optional[str] = None) -> List['TenantScopedMixin']:
        """Find all records for current tenant"""
        query = db.select(cls)
        tenant_id = cls.current_tenant_id()
        query = query.where(cls.tenant_id == tenant_id)
        if order_by:
            order_parts = [part.strip() for part in order_by.split(',')]
            for part in order_parts:
                if ' DESC' in part.upper():
                    col_name = part.upper().replace(' DESC', '').strip().lower()
                    if hasattr(cls, col_name):
                        query = query.order_by(getattr(cls, col_name).desc())
                else:
                    col_name = part.upper().replace(' ASC', '').strip().lower()
                    if hasattr(cls, col_name):
                        query = query.order_by(getattr(cls, col_name))
        return list(db.session.execute(query).scalars())

    @classmethod
    def count(cls, **filters) -> int:
        """Count records for current tenant"""
        query = db.select(db.func.count()).select_from(cls)
        tenant_id = cls.current_tenant_id()
        query = query.where(cls.tenant_id == tenant_id)
        for key, value in filters.items():
            if hasattr(cls, key):
                query = query.where(getattr(cls, key) == value)
        result = db.session.execute(query).scalar()
        return result or 0


# Fail-closed flush guard: direct setattr+commit cannot bypass tenant checks.
from sqlalchemy import event as sa_event
from sqlalchemy.orm import Session


@sa_event.listens_for(Session, "before_flush")
def _validate_tenant_scoped_on_flush(session, flush_context, instances):
    """Validate tenant scope and parental FKs for new/dirty tenant-scoped rows."""
    for obj in list(session.new) + list(session.dirty):
        if not isinstance(obj, TenantScopedMixin):
            continue
        if has_request_context() and getattr(g, 'current_tenant_id', None) is not None:
            instance_tenant_id = getattr(obj, 'tenant_id', None)
            if instance_tenant_id is not None and int(instance_tenant_id) != int(
                g.current_tenant_id
            ):
                raise TenantContextError("Registro pertence a outra oficina")
        if getattr(obj, 'tenant_id', None) is not None:
            obj._validate_related_tenant_scope()
