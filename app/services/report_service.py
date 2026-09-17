"""
Report Service — relatório operacional do dia.
"""
from __future__ import annotations

from datetime import datetime, time, timedelta
from decimal import Decimal
from typing import Any, Dict, List
from zoneinfo import ZoneInfo

from sqlalchemy import and_

from app.extensions import db
from app.models.payment import Payment


TZ_SP = ZoneInfo("America/Sao_Paulo")
DISCLAIMER = (
    "Este relatório resume entradas operacionais da oficina e não substitui "
    "contabilidade nem documento fiscal."
)


class ReportService:
    """Simple cash/day reports scoped to the current tenant."""

    def daily_cash_report(
        self, *, reference: datetime | None = None
    ) -> Dict[str, Any]:
        tenant_id = Payment.current_tenant_id()
        if reference is None:
            local_now = datetime.now(TZ_SP)
        elif reference.tzinfo is None:
            local_now = reference.replace(tzinfo=TZ_SP)
        else:
            local_now = reference.astimezone(TZ_SP)

        day_start_local = datetime.combine(local_now.date(), time.min, tzinfo=TZ_SP)
        day_end_local = day_start_local + timedelta(days=1)
        start_utc = day_start_local.astimezone(ZoneInfo("UTC")).replace(tzinfo=None)
        end_utc = day_end_local.astimezone(ZoneInfo("UTC")).replace(tzinfo=None)

        payments: List[Payment] = list(
            db.session.execute(
                db.select(Payment)
                .where(
                    and_(
                        Payment.tenant_id == tenant_id,
                        Payment.status == Payment.STATUS_CONFIRMED,
                        Payment.paid_at >= start_utc,
                        Payment.paid_at < end_utc,
                    )
                )
                .order_by(Payment.paid_at.asc())
            ).scalars()
        )

        by_method = {method: Decimal("0.00") for method in Payment.VALID_METHODS}
        total = Decimal("0.00")
        rows = []
        for payment in payments:
            amount = Decimal(str(payment.amount or 0)).quantize(Decimal("0.01"))
            total += amount
            by_method[payment.method] = (
                by_method.get(payment.method, Decimal("0.00")) + amount
            ).quantize(Decimal("0.01"))
            paid_local = payment.paid_at.replace(tzinfo=ZoneInfo("UTC")).astimezone(
                TZ_SP
            )
            rows.append(
                {
                    "payment_id": payment.payment_id,
                    "work_order_id": payment.work_order_id,
                    "method": payment.method,
                    "method_label": payment.method_label,
                    "amount": amount,
                    "paid_at_local": paid_local.strftime("%d/%m/%Y %H:%M"),
                    "notes": payment.notes,
                }
            )

        return {
            "date_label": local_now.strftime("%d/%m/%Y"),
            "timezone": "America/Sao_Paulo",
            "total_received": total.quantize(Decimal("0.01")),
            "by_method": by_method,
            "payments": rows,
            "count": len(rows),
            "disclaimer": DISCLAIMER,
        }
