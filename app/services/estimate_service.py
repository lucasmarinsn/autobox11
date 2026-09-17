"""
Estimate Service — orçamentos, token público e WhatsApp.
"""
from __future__ import annotations

import hashlib
import json
import logging
import secrets
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

from flask import current_app, g, has_request_context
from sqlalchemy import and_

from app.extensions import db
from app.models.customer import Customer
from app.models.estimate import Estimate, EstimateDecision, EstimateItem
from app.models.vehicle import Vehicle
from app.utils.database import ValidationError


logger = logging.getLogger(__name__)

TOKEN_BYTES = 32
TOKEN_TTL_DAYS = 14
UA_MAX_LEN = 120


def parse_brl_money(value: Any) -> Decimal:
    """Parse BR-style money strings (1.234,56 or 1234.56) into Decimal."""
    if value is None or value == "":
        raise InvalidOperation("empty")
    if isinstance(value, Decimal):
        return value
    if isinstance(value, (int, float)):
        return Decimal(str(value))
    text = str(value).strip().replace("R$", "").replace(" ", "")
    if "," in text and "." in text:
        text = text.replace(".", "").replace(",", ".")
    elif "," in text:
        text = text.replace(",", ".")
    return Decimal(text).quantize(Decimal("0.01"))


def truncate_ip(remote_addr: Optional[str]) -> Optional[str]:
    """Truncate IPv4 to /24 and keep a short IPv6 prefix."""
    if not remote_addr:
        return None
    addr = remote_addr.strip()
    if "." in addr and addr.count(".") == 3:
        parts = addr.split(".")
        return f"{parts[0]}.{parts[1]}.{parts[2]}.0"
    if ":" in addr:
        parts = addr.split(":")
        return ":".join(parts[:4]) + "::"
    return addr[:64]


def truncate_ua(user_agent: Optional[str]) -> Optional[str]:
    if not user_agent:
        return None
    text = user_agent.strip()
    if len(text) > UA_MAX_LEN:
        return text[: UA_MAX_LEN - 1] + "…"
    return text


def hash_public_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


class EstimateService:
    """Business logic for estimates and public approval."""

    def __init__(self):
        self.logger = logging.getLogger(__name__)

    def list_estimates(self) -> List[Estimate]:
        return Estimate.find_all(order_by="estimate_id DESC")

    def get_estimate(self, estimate_id: int) -> Optional[Estimate]:
        return Estimate.find_by_id(estimate_id)

    def create_estimate(
        self,
        *,
        customer_id: int,
        vehicle_id: int,
        complaint: str,
        diagnosis: str = "",
        valid_days: int = 7,
        items: Optional[List[Dict[str, Any]]] = None,
        responsible_user_id: Optional[int] = None,
    ) -> Estimate:
        complaint = (complaint or "").strip()
        if not complaint:
            raise ValidationError("Informe a reclamação do cliente")
        if not customer_id or not vehicle_id:
            raise ValidationError("Selecione cliente e veículo")

        customer = Customer.find_by_id(customer_id)
        vehicle = Vehicle.find_by_id(vehicle_id)
        if customer is None or vehicle is None:
            raise ValidationError("Cliente ou veículo não encontrado")
        if vehicle.customer_id != customer.customer_id:
            raise ValidationError("Veículo não pertence ao cliente selecionado")

        try:
            days = int(valid_days)
        except (TypeError, ValueError):
            days = 7
        if days < 1 or days > 90:
            days = 7

        estimate = Estimate(
            tenant_id=Estimate.current_tenant_id(),
            customer_id=customer.customer_id,
            vehicle_id=vehicle.vehicle_id,
            complaint=complaint,
            diagnosis=(diagnosis or "").strip() or None,
            valid_until=datetime.utcnow() + timedelta(days=days),
            responsible_user_id=responsible_user_id,
            status=Estimate.STATUS_AWAITING_ASSESSMENT,
        )
        estimate._validate_related_tenant_scope()
        db.session.add(estimate)
        db.session.flush()

        for raw in items or []:
            self._add_item_to_estimate(estimate, raw)

        if not estimate.items:
            db.session.rollback()
            raise ValidationError("Inclua ao menos um item no orçamento")

        db.session.commit()
        self.logger.info(
            "Orçamento criado estimate_id=%s tenant_id=%s items=%s",
            estimate.estimate_id,
            estimate.tenant_id,
            len(estimate.items),
        )
        return estimate

    def _add_item_to_estimate(self, estimate: Estimate, raw: Dict[str, Any]) -> EstimateItem:
        description = (raw.get("description") or "").strip()
        if not description:
            raise ValidationError("Descrição do item é obrigatória")
        item_type = (raw.get("item_type") or EstimateItem.TYPE_LABOR).strip().lower()
        if item_type not in (EstimateItem.TYPE_PART, EstimateItem.TYPE_LABOR):
            raise ValidationError("Tipo de item inválido")
        try:
            quantity = parse_brl_money(raw.get("quantity", "1"))
            unit_price = parse_brl_money(raw.get("unit_price", "0"))
            discount = parse_brl_money(raw.get("discount") or "0")
        except (InvalidOperation, ValueError) as exc:
            raise ValidationError("Valores monetários inválidos") from exc
        if quantity <= 0:
            raise ValidationError("Quantidade deve ser maior que zero")
        if unit_price < 0 or discount < 0:
            raise ValidationError("Preço e desconto não podem ser negativos")

        estimated_cost = None
        if raw.get("estimated_cost") not in (None, ""):
            try:
                estimated_cost = parse_brl_money(raw.get("estimated_cost"))
            except (InvalidOperation, ValueError) as exc:
                raise ValidationError("Custo estimado inválido") from exc

        item = EstimateItem(
            tenant_id=estimate.tenant_id,
            estimate_id=estimate.estimate_id,
            item_type=item_type,
            description=description[:255],
            quantity=quantity,
            unit_price=unit_price,
            discount=discount,
            estimated_cost=estimated_cost,
            approval_status=EstimateItem.APPROVAL_PENDING,
        )
        db.session.add(item)
        estimate.items.append(item)
        return item

    def issue_public_token(
        self, estimate: Estimate, *, ttl_days: int = TOKEN_TTL_DAYS
    ) -> str:
        """Issue a new public token; stores only SHA-256 hash."""
        if has_request_context() and getattr(g, "current_tenant_id", None) is not None:
            if int(estimate.tenant_id) != int(g.current_tenant_id):
                raise ValidationError("Orçamento não encontrado")

        raw = secrets.token_urlsafe(TOKEN_BYTES)
        estimate.public_token_hash = hash_public_token(raw)
        estimate.public_token_expires_at = datetime.utcnow() + timedelta(days=ttl_days)
        estimate.public_token_revoked_at = None
        estimate.status = Estimate.STATUS_AWAITING_APPROVAL
        for item in estimate.items:
            if item.approval_status not in (
                EstimateItem.APPROVAL_APPROVED,
                EstimateItem.APPROVAL_REJECTED,
            ):
                item.approval_status = EstimateItem.APPROVAL_PENDING
        db.session.commit()
        return raw

    def revoke_public_token(self, estimate: Estimate) -> None:
        estimate.public_token_revoked_at = datetime.utcnow()
        db.session.commit()

    def find_by_public_token(self, raw_token: str) -> Optional[Estimate]:
        """Resolve an active public token without requiring tenant session."""
        if not raw_token or len(raw_token) < 20 or len(raw_token) > 128:
            return None
        token_hash = hash_public_token(raw_token)
        estimate = db.session.execute(
            db.select(Estimate).where(Estimate.public_token_hash == token_hash)
        ).scalar_one_or_none()
        if estimate is None or not estimate.is_public_token_active:
            return None
        return estimate

    def public_url_path(self, raw_token: str) -> str:
        return f"/orcamento/{raw_token}"

    def public_absolute_url(self, raw_token: str) -> str:
        base = (current_app.config.get("APP_BASE_URL") or "http://127.0.0.1:5000").rstrip(
            "/"
        )
        return f"{base}{self.public_url_path(raw_token)}"

    def build_whatsapp_url(self, estimate: Estimate, *, raw_token: str) -> str:
        customer = estimate.customer
        phone = (customer.whatsapp or customer.phone or "").strip()
        if not phone:
            raise ValidationError("Cliente sem WhatsApp ou telefone cadastrado")
        link = self.public_absolute_url(raw_token)
        vehicle = estimate.vehicle
        plate = vehicle.plate if vehicle else ""
        total = f"{estimate.total_amount:.2f}".replace(".", ",")
        message = (
            f"Olá! Segue o orçamento AutoBox 11 referente ao veículo {plate}. "
            f"Total: R$ {total}. "
            f"Abra o link para aprovar ou recusar os itens: {link}"
        )
        return f"https://wa.me/{phone}?text={quote(message)}"

    def apply_public_decision(
        self,
        estimate: Estimate,
        decisions: Dict[int, str],
        *,
        remote_addr: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> Tuple[Estimate, bool]:
        """
        Apply item decisions. Returns (estimate, created_new).

        Idempotent: if a decision already exists, returns without mutating.
        """
        if estimate.has_decision:
            return estimate, False

        if not estimate.is_public_token_active:
            raise ValidationError("Link de orçamento inválido ou expirado")

        if not decisions:
            raise ValidationError("Selecione a aprovação de cada item")

        item_map = {item.estimate_item_id: item for item in estimate.items}
        if set(decisions.keys()) != set(item_map.keys()):
            raise ValidationError("Decisão incompleta: informe todos os itens")

        summary_rows = []
        approved_count = 0
        for item_id, choice in decisions.items():
            choice = (choice or "").strip().lower()
            if choice not in (
                EstimateItem.APPROVAL_APPROVED,
                EstimateItem.APPROVAL_REJECTED,
            ):
                raise ValidationError("Decisão de item inválida")
            item = item_map[item_id]
            item.approval_status = choice
            if choice == EstimateItem.APPROVAL_APPROVED:
                approved_count += 1
            summary_rows.append(
                {
                    "estimate_item_id": item_id,
                    "description": item.description,
                    "decision": choice,
                    "line_total": str(item.line_total),
                }
            )

        estimate.status = (
            Estimate.STATUS_APPROVED
            if approved_count > 0
            else Estimate.STATUS_REJECTED
        )
        # One-shot token after decision
        estimate.public_token_revoked_at = datetime.utcnow()

        decision = EstimateDecision(
            tenant_id=estimate.tenant_id,
            estimate_id=estimate.estimate_id,
            decided_at=datetime.utcnow(),
            ip_truncated=truncate_ip(remote_addr),
            user_agent=truncate_ua(user_agent),
            summary=json.dumps(summary_rows, ensure_ascii=False),
        )
        db.session.add(decision)
        db.session.commit()
        self.logger.info(
            "Decisão pública registrada estimate_id=%s approved_items=%s",
            estimate.estimate_id,
            approved_count,
        )
        return estimate, True

    def parse_items_from_form(self, form) -> List[Dict[str, Any]]:
        """Parse multi-value item fields from a Flask request form."""
        types = form.getlist("item_type")
        descriptions = form.getlist("item_description")
        quantities = form.getlist("item_quantity")
        prices = form.getlist("item_unit_price")
        discounts = form.getlist("item_discount")
        costs = form.getlist("item_estimated_cost")
        items: List[Dict[str, Any]] = []
        count = max(
            len(types),
            len(descriptions),
            len(quantities),
            len(prices),
            len(discounts),
            len(costs),
            0,
        )
        for i in range(count):
            desc = descriptions[i] if i < len(descriptions) else ""
            if not str(desc).strip():
                continue
            items.append(
                {
                    "item_type": types[i] if i < len(types) else EstimateItem.TYPE_LABOR,
                    "description": desc,
                    "quantity": quantities[i] if i < len(quantities) else "1",
                    "unit_price": prices[i] if i < len(prices) else "0",
                    "discount": discounts[i] if i < len(discounts) else "0",
                    "estimated_cost": costs[i] if i < len(costs) else "",
                }
            )
        return items

    def estimates_for_customer(self, customer_id: int) -> List[Estimate]:
        tenant_id = Estimate.current_tenant_id()
        return list(
            db.session.execute(
                db.select(Estimate)
                .where(
                    and_(
                        Estimate.tenant_id == tenant_id,
                        Estimate.customer_id == customer_id,
                    )
                )
                .order_by(Estimate.estimate_id.desc())
            ).scalars()
        )
