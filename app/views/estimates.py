"""
Estimate routes — internal CRUD and public approval.
"""
from flask import (
    Blueprint,
    abort,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
import logging

from app.services.customer_service import CustomerService
from app.services.estimate_service import EstimateService
from app.services.work_order_service import WorkOrderService
from app.utils.database import ValidationError
from app.utils.decorators import (
    handle_database_errors,
    login_required,
    permission_required,
)

estimates_bp = Blueprint("estimates", __name__)
logger = logging.getLogger(__name__)

estimate_service = EstimateService()
customer_service = CustomerService()
work_order_service = WorkOrderService()


def _pop_issued_token(estimate_id: int):
    key = f"estimate_public_token_{estimate_id}"
    return session.pop(key, None)


def _store_issued_token(estimate_id: int, raw_token: str) -> None:
    session[f"estimate_public_token_{estimate_id}"] = raw_token


@estimates_bp.route("/estimates")
@permission_required("manage_jobs")
@handle_database_errors
def list_estimates():
    estimates = estimate_service.list_estimates()
    return render_template("estimates/list.html", estimates=estimates)


@estimates_bp.route("/estimates/new")
@permission_required("manage_jobs")
@handle_database_errors
def new_estimate():
    customers = customer_service.get_all_customers()
    customer_id = request.args.get("customer_id", type=int)
    vehicle_id = request.args.get("vehicle_id", type=int)
    vehicles = []
    if customer_id:
        customer = customer_service.get_customer_by_id(customer_id)
        if customer:
            vehicles = list(customer.vehicles)
    return render_template(
        "estimates/form.html",
        customers=customers,
        vehicles=vehicles,
        selected_customer_id=customer_id,
        selected_vehicle_id=vehicle_id,
        estimate=None,
    )


@estimates_bp.route("/estimates", methods=["POST"])
@permission_required("manage_jobs")
@handle_database_errors
def create_estimate():
    customers = customer_service.get_all_customers()
    try:
        customer_id = int(request.form.get("customer_id") or 0)
        vehicle_id = int(request.form.get("vehicle_id") or 0)
    except (TypeError, ValueError):
        flash("Selecione cliente e veículo válidos.", "warning")
        return render_template(
            "estimates/form.html",
            customers=customers,
            vehicles=[],
            selected_customer_id=None,
            selected_vehicle_id=None,
            estimate=None,
        ), 400

    items = estimate_service.parse_items_from_form(request.form)
    try:
        estimate = estimate_service.create_estimate(
            customer_id=customer_id,
            vehicle_id=vehicle_id,
            complaint=request.form.get("complaint", ""),
            diagnosis=request.form.get("diagnosis", ""),
            valid_days=request.form.get("valid_days", 7),
            items=items,
            responsible_user_id=session.get("user_id"),
        )
    except ValidationError as exc:
        flash(str(exc), "warning")
        customer = customer_service.get_customer_by_id(customer_id)
        vehicles = list(customer.vehicles) if customer else []
        return render_template(
            "estimates/form.html",
            customers=customers,
            vehicles=vehicles,
            selected_customer_id=customer_id,
            selected_vehicle_id=vehicle_id,
            estimate=None,
        ), 400

    flash("Orçamento criado com sucesso.", "success")
    return redirect(url_for("estimates.estimate_detail", estimate_id=estimate.estimate_id))


@estimates_bp.route("/estimates/<int:estimate_id>")
@permission_required("manage_jobs")
@handle_database_errors
def estimate_detail(estimate_id: int):
    estimate = estimate_service.get_estimate(estimate_id)
    if estimate is None:
        flash("Orçamento não encontrado.", "warning")
        return redirect(url_for("estimates.list_estimates"))

    raw_token = session.get(f"estimate_public_token_{estimate_id}")
    public_path = (
        estimate_service.public_url_path(raw_token) if raw_token else None
    )
    whatsapp_url = None
    if raw_token:
        try:
            whatsapp_url = estimate_service.build_whatsapp_url(
                estimate, raw_token=raw_token
            )
        except ValidationError:
            whatsapp_url = None

    return render_template(
        "estimates/detail.html",
        estimate=estimate,
        public_path=public_path,
        public_absolute_url=(
            estimate_service.public_absolute_url(raw_token) if raw_token else None
        ),
        whatsapp_url=whatsapp_url,
    )


@estimates_bp.route("/estimates/<int:estimate_id>/publish", methods=["POST"])
@permission_required("manage_jobs")
@handle_database_errors
def publish_estimate(estimate_id: int):
    estimate = estimate_service.get_estimate(estimate_id)
    if estimate is None:
        flash("Orçamento não encontrado.", "warning")
        return redirect(url_for("estimates.list_estimates"))
    try:
        raw = estimate_service.issue_public_token(estimate)
    except ValidationError as exc:
        flash(str(exc), "warning")
        return redirect(url_for("estimates.estimate_detail", estimate_id=estimate_id))

    _store_issued_token(estimate_id, raw)
    flash(
        "Link público gerado. Envie ao cliente pelo WhatsApp ou copie a URL.",
        "success",
    )
    return redirect(url_for("estimates.estimate_detail", estimate_id=estimate_id))


@estimates_bp.route("/estimates/<int:estimate_id>/imprimir")
@permission_required("manage_jobs")
@handle_database_errors
def print_estimate_internal(estimate_id: int):
    estimate = estimate_service.get_estimate(estimate_id)
    if estimate is None:
        abort(404)
    return render_template(
        "estimates/print.html",
        estimate=estimate,
        public_mode=False,
    )


@estimates_bp.route("/estimates/<int:estimate_id>/converter-os", methods=["POST"])
@permission_required("manage_jobs")
@handle_database_errors
def convert_estimate_to_work_order(estimate_id: int):
    try:
        work_order = work_order_service.convert_from_estimate(estimate_id)
    except ValidationError as exc:
        flash(str(exc), "warning")
        return redirect(url_for("estimates.estimate_detail", estimate_id=estimate_id))
    flash("Orçamento convertido em ordem de serviço.", "success")
    return redirect(
        url_for("work_orders.detail_work_order", work_order_id=work_order.work_order_id)
    )


# --- Public approval (no login; token is the capability) ---


@estimates_bp.route("/orcamento/<token>")
@handle_database_errors
def public_estimate(token: str):
    estimate = estimate_service.find_by_public_token(token)
    if estimate is None:
        abort(404)
    # Establish CSRF session for the public POST without exposing tenant context.
    from app.utils.security import CSRFProtection

    CSRFProtection.generate_token()
    decided = estimate.has_decision
    return render_template(
        "estimates/public.html",
        estimate=estimate,
        token=token,
        decided=decided,
        whatsapp_url=None,
    )


@estimates_bp.route("/orcamento/<token>", methods=["POST"])
@handle_database_errors
def public_estimate_decide(token: str):
    estimate = estimate_service.find_by_public_token(token)
    # Allow idempotent POST after revoke: resolve by hash even if revoked, if decision exists
    if estimate is None:
        from app.services.estimate_service import hash_public_token
        from app.models.estimate import Estimate
        from app.extensions import db

        token_hash = hash_public_token(token)
        estimate = db.session.execute(
            db.select(Estimate).where(Estimate.public_token_hash == token_hash)
        ).scalar_one_or_none()
        if estimate is None or not estimate.has_decision:
            abort(404)

    decisions = {}
    for item in estimate.items:
        key = f"decision_{item.estimate_item_id}"
        if key in request.form:
            decisions[item.estimate_item_id] = request.form.get(key)

    try:
        remote_addr = request.headers.get("X-Forwarded-For", request.remote_addr)
        if remote_addr and "," in remote_addr:
            remote_addr = remote_addr.split(",", 1)[0].strip()
        estimate, created = estimate_service.apply_public_decision(
            estimate,
            decisions,
            remote_addr=remote_addr,
            user_agent=request.headers.get("User-Agent"),
        )
    except ValidationError as exc:
        if estimate.has_decision:
            created = False
        else:
            flash(str(exc), "warning")
            from app.utils.security import CSRFProtection

            CSRFProtection.generate_token()
            return render_template(
                "estimates/public.html",
                estimate=estimate,
                token=token,
                decided=False,
                whatsapp_url=None,
            ), 400

    if created:
        flash("Sua decisão foi registrada. Obrigado!", "success")
    else:
        flash("Esta decisão já havia sido registrada.", "info")

    return render_template(
        "estimates/public.html",
        estimate=estimate,
        token=token,
        decided=True,
        whatsapp_url=None,
    )


@estimates_bp.route("/orcamento/<token>/imprimir")
@handle_database_errors
def public_estimate_print(token: str):
    estimate = estimate_service.find_by_public_token(token)
    if estimate is None:
        # Allow print after decision while token still matches hash
        from app.services.estimate_service import hash_public_token
        from app.models.estimate import Estimate
        from app.extensions import db

        token_hash = hash_public_token(token)
        estimate = db.session.execute(
            db.select(Estimate).where(Estimate.public_token_hash == token_hash)
        ).scalar_one_or_none()
        if estimate is None or not estimate.has_decision:
            abort(404)
    return render_template(
        "estimates/print.html",
        estimate=estimate,
        public_mode=True,
    )
