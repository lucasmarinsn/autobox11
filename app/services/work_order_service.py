"""
Work Order Service — conversão de orçamento, estados e checklist.
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import List, Optional

from flask import g, has_request_context, session
from sqlalchemy import and_

from app.extensions import db
from app.models.estimate import Estimate, EstimateItem
from app.models.work_order import (
    WorkOrder,
    WorkOrderChecklist,
    WorkOrderItem,
    WorkOrderStatusHistory,
)
from app.utils.database import ValidationError


logger = logging.getLogger(__name__)


class WorkOrderService:
    """Business logic for work orders."""

    def __init__(self):
        self.logger = logging.getLogger(__name__)

    def list_work_orders(self) -> List[WorkOrder]:
        return WorkOrder.find_all(order_by="work_order_id DESC")

    def get_work_order(self, work_order_id: int) -> Optional[WorkOrder]:
        return WorkOrder.find_by_id(work_order_id)

    def convert_from_estimate(self, estimate_id: int) -> WorkOrder:
        estimate = Estimate.find_by_id(estimate_id)
        if estimate is None:
            raise ValidationError("Orçamento não encontrado")
        if estimate.status == Estimate.STATUS_CONVERTED:
            existing = db.session.execute(
                db.select(WorkOrder).where(
                    and_(
                        WorkOrder.tenant_id == Estimate.current_tenant_id(),
                        WorkOrder.estimate_id == estimate.estimate_id,
                    )
                )
            ).scalar_one_or_none()
            if existing is not None:
                return existing
            raise ValidationError("Orçamento já convertido sem OS vinculada")
        if estimate.status != Estimate.STATUS_APPROVED:
            raise ValidationError("Somente orçamentos aprovados podem virar OS")

        approved_items = [
            item
            for item in estimate.items
            if item.approval_status == EstimateItem.APPROVAL_APPROVED
        ]
        if not approved_items:
            raise ValidationError("Não há itens aprovados para converter")

        work_order = WorkOrder(
            tenant_id=WorkOrder.current_tenant_id(),
            customer_id=estimate.customer_id,
            vehicle_id=estimate.vehicle_id,
            estimate_id=estimate.estimate_id,
            status=WorkOrder.STATUS_APPROVED,
            complaint=estimate.complaint,
            diagnosis=estimate.diagnosis,
            mechanic_user_id=estimate.responsible_user_id,
        )
        work_order._validate_related_tenant_scope()
        db.session.add(work_order)
        db.session.flush()

        for item in approved_items:
            wo_item = WorkOrderItem(
                tenant_id=work_order.tenant_id,
                work_order_id=work_order.work_order_id,
                estimate_item_id=item.estimate_item_id,
                item_type=item.item_type,
                description=item.description,
                quantity=item.quantity,
                unit_price=item.unit_price,
                discount=item.discount,
            )
            db.session.add(wo_item)
            work_order.items.append(wo_item)

        self._record_status(
            work_order,
            from_status=None,
            to_status=WorkOrder.STATUS_APPROVED,
            note="Convertido do orçamento",
        )
        estimate.status = Estimate.STATUS_CONVERTED
        db.session.commit()
        self.logger.info(
            "OS criada work_order_id=%s a partir de estimate_id=%s",
            work_order.work_order_id,
            estimate.estimate_id,
        )
        return work_order

    def transition_status(
        self,
        work_order_id: int,
        to_status: str,
        *,
        note: str = "",
    ) -> WorkOrder:
        work_order = WorkOrder.find_by_id(work_order_id)
        if work_order is None:
            raise ValidationError("Ordem de serviço não encontrada")
        to_status = (to_status or "").strip()
        if to_status not in WorkOrder.VALID_STATUSES:
            raise ValidationError("Status inválido")
        allowed = WorkOrder.ALLOWED_TRANSITIONS.get(work_order.status, set())
        if to_status not in allowed:
            raise ValidationError(
                f"Não é possível ir de «{work_order.status_label}» para "
                f"«{WorkOrder.STATUS_LABELS.get(to_status, to_status)}»"
            )
        from_status = work_order.status
        work_order.status = to_status
        self._record_status(
            work_order,
            from_status=from_status,
            to_status=to_status,
            note=(note or "").strip()[:255] or None,
        )
        db.session.commit()
        return work_order

    def save_checklist(
        self,
        work_order_id: int,
        *,
        phase: str,
        mileage: Optional[int] = None,
        fuel_level: str = "",
        damages_notes: str = "",
        belongings_notes: str = "",
    ) -> WorkOrderChecklist:
        work_order = WorkOrder.find_by_id(work_order_id)
        if work_order is None:
            raise ValidationError("Ordem de serviço não encontrada")
        phase = (phase or "").strip().lower()
        if phase not in (
            WorkOrderChecklist.PHASE_ENTRY,
            WorkOrderChecklist.PHASE_EXIT,
        ):
            raise ValidationError("Fase do checklist inválida")

        existing = next((c for c in work_order.checklists if c.phase == phase), None)
        user_id = session.get("user_id") if has_request_context() else None
        if existing is None:
            existing = WorkOrderChecklist(
                tenant_id=work_order.tenant_id,
                work_order_id=work_order.work_order_id,
                phase=phase,
            )
            db.session.add(existing)
            work_order.checklists.append(existing)

        existing.mileage = mileage
        existing.fuel_level = (fuel_level or "").strip()[:32] or None
        existing.damages_notes = (damages_notes or "").strip() or None
        existing.belongings_notes = (belongings_notes or "").strip() or None
        existing.recorded_at = datetime.utcnow()
        existing.recorded_by_user_id = user_id
        db.session.commit()
        return existing

    def work_orders_for_customer(self, customer_id: int) -> List[WorkOrder]:
        tenant_id = WorkOrder.current_tenant_id()
        return list(
            db.session.execute(
                db.select(WorkOrder)
                .where(
                    and_(
                        WorkOrder.tenant_id == tenant_id,
                        WorkOrder.customer_id == customer_id,
                    )
                )
                .order_by(WorkOrder.work_order_id.desc())
            ).scalars()
        )

    def work_orders_for_vehicle(self, vehicle_id: int) -> List[WorkOrder]:
        tenant_id = WorkOrder.current_tenant_id()
        return list(
            db.session.execute(
                db.select(WorkOrder)
                .where(
                    and_(
                        WorkOrder.tenant_id == tenant_id,
                        WorkOrder.vehicle_id == vehicle_id,
                    )
                )
                .order_by(WorkOrder.work_order_id.desc())
            ).scalars()
        )

    def _record_status(
        self,
        work_order: WorkOrder,
        *,
        from_status: Optional[str],
        to_status: str,
        note: Optional[str] = None,
    ) -> WorkOrderStatusHistory:
        user_id = None
        if has_request_context():
            user_id = session.get("user_id")
            if getattr(g, "current_tenant_id", None) is not None:
                if int(work_order.tenant_id) != int(g.current_tenant_id):
                    raise ValidationError("Ordem de serviço não encontrada")
        history = WorkOrderStatusHistory(
            tenant_id=work_order.tenant_id,
            work_order_id=work_order.work_order_id,
            from_status=from_status,
            to_status=to_status,
            changed_at=datetime.utcnow(),
            changed_by_user_id=user_id,
            note=note,
        )
        db.session.add(history)
        work_order.status_history.append(history)
        return history
