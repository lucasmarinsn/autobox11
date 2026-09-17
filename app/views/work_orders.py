"""
Work order and daily report routes.
"""
from flask import (
    Blueprint,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
import logging

from app.models.payment import Payment
from app.models.work_order import WorkOrder, WorkOrderChecklist
from app.services.payment_service import PaymentService
from app.services.report_service import ReportService
from app.services.work_order_service import WorkOrderService
from app.utils.database import ValidationError
from app.utils.decorators import (
    handle_database_errors,
    permission_required,
)

work_orders_bp = Blueprint("work_orders", __name__)
logger = logging.getLogger(__name__)

work_order_service = WorkOrderService()
payment_service = PaymentService()
report_service = ReportService()


@work_orders_bp.route("/ordens")
@permission_required("manage_jobs")
@handle_database_errors
def list_work_orders():
    orders = work_order_service.list_work_orders()
    return render_template("work_orders/list.html", work_orders=orders)


@work_orders_bp.route("/ordens/<int:work_order_id>")
@permission_required("manage_jobs")
@handle_database_errors
def detail_work_order(work_order_id: int):
    work_order = work_order_service.get_work_order(work_order_id)
    if work_order is None:
        flash("Ordem de serviço não encontrada.", "warning")
        return redirect(url_for("work_orders.list_work_orders"))
    return render_template(
        "work_orders/detail.html",
        work_order=work_order,
        payment_methods=Payment.METHOD_LABELS,
        next_statuses=[
            (code, WorkOrder.STATUS_LABELS[code])
            for code in work_order.allowed_next_statuses()
        ],
    )


@work_orders_bp.route("/ordens/<int:work_order_id>/status", methods=["POST"])
@permission_required("manage_jobs")
@handle_database_errors
def update_status(work_order_id: int):
    try:
        work_order_service.transition_status(
            work_order_id,
            request.form.get("status", ""),
            note=request.form.get("note", ""),
        )
        flash("Status da OS atualizado.", "success")
    except ValidationError as exc:
        flash(str(exc), "warning")
    return redirect(url_for("work_orders.detail_work_order", work_order_id=work_order_id))


@work_orders_bp.route("/ordens/<int:work_order_id>/pagamentos", methods=["POST"])
@permission_required("manage_billing")
@handle_database_errors
def register_payment(work_order_id: int):
    try:
        payment = payment_service.register_payment(
            work_order_id=work_order_id,
            amount=request.form.get("amount"),
            method=request.form.get("method", Payment.METHOD_PIX),
            notes=request.form.get("notes", ""),
        )
        flash(
            f"Pagamento {payment.method_label} de R$ "
            f"{payment.amount:.2f}".replace(".", ",") + " registrado.",
            "success",
        )
    except ValidationError as exc:
        flash(str(exc), "warning")
    return redirect(url_for("work_orders.detail_work_order", work_order_id=work_order_id))


@work_orders_bp.route("/ordens/<int:work_order_id>/checklist", methods=["POST"])
@permission_required("manage_jobs")
@handle_database_errors
def save_checklist(work_order_id: int):
    mileage_raw = (request.form.get("mileage") or "").strip()
    mileage = None
    if mileage_raw:
        try:
            mileage = int(mileage_raw)
        except ValueError:
            flash("Quilometragem inválida.", "warning")
            return redirect(
                url_for("work_orders.detail_work_order", work_order_id=work_order_id)
            )
    try:
        work_order_service.save_checklist(
            work_order_id,
            phase=request.form.get("phase", WorkOrderChecklist.PHASE_ENTRY),
            mileage=mileage,
            fuel_level=request.form.get("fuel_level", ""),
            damages_notes=request.form.get("damages_notes", ""),
            belongings_notes=request.form.get("belongings_notes", ""),
        )
        flash("Checklist salvo.", "success")
    except ValidationError as exc:
        flash(str(exc), "warning")
    return redirect(url_for("work_orders.detail_work_order", work_order_id=work_order_id))


@work_orders_bp.route("/ordens/<int:work_order_id>/imprimir")
@permission_required("manage_jobs")
@handle_database_errors
def print_work_order(work_order_id: int):
    work_order = work_order_service.get_work_order(work_order_id)
    if work_order is None:
        flash("Ordem de serviço não encontrada.", "warning")
        return redirect(url_for("work_orders.list_work_orders"))
    return render_template("work_orders/print.html", work_order=work_order)


@work_orders_bp.route("/relatorios/dia")
@permission_required("view_reports")
@handle_database_errors
def daily_report():
    report = report_service.daily_cash_report()
    return render_template("reports/daily.html", report=report)
