"""
Payment Service — pagamentos parciais e recibo AutoBox 11.
"""
from __future__ import annotations

import logging
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Optional
from zoneinfo import ZoneInfo

from flask import session, has_request_context

from app.extensions import db
from app.models.payment import Payment, Receipt
from app.models.work_order import WorkOrder
from app.services.estimate_service import parse_brl_money
from app.utils.database import ValidationError


logger = logging.getLogger(__name__)
TZ_SP = ZoneInfo("America/Sao_Paulo")


class PaymentService:
    """Register confirmed operational payments against a work order."""

    def __init__(self):
        self.logger = logging.getLogger(__name__)

    def register_payment(
        self,
        *,
        work_order_id: int,
        amount: Any,
        method: str,
        notes: str = "",
    ) -> Payment:
        work_order = WorkOrder.find_by_id(work_order_id)
        if work_order is None:
            raise ValidationError("Ordem de serviço não encontrada")
        if work_order.status == WorkOrder.STATUS_CANCELLED:
            raise ValidationError("Não é possível pagar uma OS cancelada")

        method = (method or "").strip().lower()
        if method not in Payment.VALID_METHODS:
            raise ValidationError("Forma de pagamento inválida")

        try:
            if isinstance(amount, Decimal):
                value = amount.quantize(Decimal("0.01"))
            else:
                value = parse_brl_money(amount)
        except (InvalidOperation, ValueError) as exc:
            raise ValidationError("Valor de pagamento inválido") from exc

        if value <= 0:
            raise ValidationError("Valor deve ser maior que zero")

        balance = work_order.balance_due
        if value > balance:
            raise ValidationError(
                f"Valor excede o saldo pendente de R$ {balance:.2f}".replace(".", ",")
            )

        user_id = session.get("user_id") if has_request_context() else None
        payment = Payment(
            tenant_id=work_order.tenant_id,
            work_order_id=work_order.work_order_id,
            amount=value,
            method=method,
            status=Payment.STATUS_CONFIRMED,
            paid_at=datetime.utcnow(),
            notes=(notes or "").strip()[:255] or None,
            recorded_by_user_id=user_id,
        )
        db.session.add(payment)
        db.session.flush()

        receipt = self._build_receipt(payment, work_order)
        db.session.add(receipt)
        payment.receipt = receipt
        work_order.payments.append(payment)
        db.session.commit()
        self.logger.info(
            "Pagamento registrado payment_id=%s work_order_id=%s method=%s amount=%s",
            payment.payment_id,
            work_order.work_order_id,
            method,
            value,
        )
        return payment

    def _build_receipt(self, payment: Payment, work_order: WorkOrder) -> Receipt:
        number = f"AB11-{payment.tenant_id}-{payment.payment_id:06d}"
        paid_local = payment.paid_at.replace(tzinfo=ZoneInfo("UTC")).astimezone(TZ_SP)
        amount_br = f"{payment.amount:.2f}".replace(".", ",")
        balance_br = f"{work_order.balance_due - payment.amount:.2f}".replace(".", ",")
        # balance_due still includes this payment until refresh; compute remaining after
        remaining = (work_order.total_amount - work_order.amount_paid - payment.amount)
        if remaining < 0:
            remaining = Decimal("0.00")
        balance_br = f"{remaining.quantize(Decimal('0.01')):.2f}".replace(".", ",")
        customer_name = (
            work_order.customer.full_name if work_order.customer else "Cliente"
        )
        plate = work_order.vehicle.plate if work_order.vehicle else "—"
        body = (
            f"Recibo AutoBox 11 nº {number}\n"
            f"Data: {paid_local.strftime('%d/%m/%Y %H:%M')} (America/Sao_Paulo)\n"
            f"Cliente: {customer_name}\n"
            f"Veículo: {plate}\n"
            f"OS #{work_order.work_order_id}\n"
            f"Forma: {payment.method_label}\n"
            f"Valor: R$ {amount_br}\n"
            f"Saldo restante: R$ {balance_br}\n"
            f"\n"
            f"Este recibo é operacional e não substitui documento fiscal "
            f"nem contabilidade.\n"
            f"Powered by Turnfy"
        )
        return Receipt(
            tenant_id=payment.tenant_id,
            payment_id=payment.payment_id,
            receipt_number=number,
            body_text=body,
            issued_at=datetime.utcnow(),
        )
