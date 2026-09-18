"""
Administrator Routes Blueprint
Contains customer management, billing management, overdue bill handling,
organization settings, team management, service/parts catalog, and inventory
"""
from flask import Blueprint, render_template, request, flash, redirect, url_for, jsonify, session, g
from datetime import date, timedelta
import logging
from app.services.customer_service import CustomerService
from app.services.job_service import JobService
from app.services.billing_service import BillingService
from app.utils.decorators import (
    handle_database_errors, log_function_call, validate_pagination,
    permission_required,
)
from app.utils.validators import sanitize_input, validate_positive_integer, validate_service_data, validate_part_data

# Create blueprint
administrator_bp = Blueprint('administrator', __name__)
logger = logging.getLogger(__name__)

# Initialize services
customer_service = CustomerService()
job_service = JobService()
billing_service = BillingService()



@administrator_bp.route('/dashboard')
@permission_required('manage_users')
@handle_database_errors
@log_function_call
def dashboard():

    """Administrator dashboard"""

    try:
        # Get system statistics
        job_stats = job_service.get_job_statistics()
        billing_stats = billing_service.get_billing_statistics()

        # Get customer statistics
        total_customers = len(customer_service.get_all_customers())
        customers_with_unpaid = customer_service.get_customers_with_filter(has_unpaid=True)
        customers_with_overdue = customer_service.get_customers_with_filter(has_overdue=True)

        # Get recent activities
        recent_jobs, _, _ = job_service.get_current_jobs(page=1, per_page=5)
        overdue_bills = billing_service.get_overdue_bills()[:5]

        return render_template('administrator/dashboard.html',
                             job_stats=job_stats,
                             billing_stats=billing_stats,
                             total_customers=total_customers,
                             customers_with_unpaid=len(customers_with_unpaid),
                             customers_with_overdue=len(customers_with_overdue),
                             recent_jobs=recent_jobs,
                             overdue_bills=overdue_bills,
                             current_date=date.today())

    except Exception as e:
        logger.error(f"Administrator dashboard loading failed: {e}")
        flash('Não foi possível carregar o painel administrativo', 'error')
        return render_template('administrator/dashboard.html',
                             job_stats={},
                             billing_stats={},
                             total_customers=0,
                             customers_with_unpaid=0,
                             customers_with_overdue=0,
                             recent_jobs=[],
                             overdue_bills=[],
                             current_date=date.today())


@administrator_bp.route('/customers')
@permission_required('manage_customers')
@validate_pagination
@handle_database_errors
@log_function_call
def customer_list(page=1, per_page=20):

    """Customer management page"""

    try:
        # Get filter parameters
        filter_type = sanitize_input(request.args.get('filter', 'all'))
        search_query = sanitize_input(request.args.get('search', ''))

        # Get customers based on filter
        if filter_type == 'unpaid':
            customers = customer_service.get_customers_with_filter(has_unpaid=True)
        elif filter_type == 'overdue':
            customers = customer_service.get_customers_with_filter(has_overdue=True)
        elif search_query:
            customers_obj = customer_service.search_customers(search_query)
            customers = [c.to_dict() for c in customers_obj]
            # Add statistics info
            for customer in customers:
                customer['total_unpaid'] = customer_service.get_customer_by_id(customer['customer_id']).get_total_unpaid_amount()
                customer['has_overdue'] = customer_service.get_customer_by_id(customer['customer_id']).has_overdue_bills()
        else:
            customers_obj = customer_service.get_all_customers()
            customers = []
            for c in customers_obj:
                customer_data = c.to_dict()
                customer_data['total_unpaid'] = c.get_total_unpaid_amount()
                customer_data['has_overdue'] = c.has_overdue_bills()
                customers.append(customer_data)

        # Simple pagination
        total = len(customers)
        start = (page - 1) * per_page
        end = start + per_page
        customers_page = customers[start:end]
        total_pages = (total + per_page - 1) // per_page

        return render_template('administrator/customer_list.html',
                             customers=customers_page,
                             page=page,
                             per_page=per_page,
                             total=total,
                             total_pages=total_pages,
                             filter_type=filter_type,
                             search_query=search_query)

    except Exception as e:
        logger.error(f"Customer management page loading failed: {e}")
        flash('Não foi possível carregar a lista de clientes', 'error')
        return render_template('administrator/customer_list.html',
                             customers=[],
                             page=1,
                             per_page=per_page,
                             total=0,
                             total_pages=0,
                             filter_type='all',
                             search_query='')


@administrator_bp.route('/billing')
@permission_required('manage_billing')
@handle_database_errors
@log_function_call
def billing_management():

    """Billing management page"""

    try:
        # Get filter parameters
        filter_type = sanitize_input(request.args.get('filter', 'unpaid'))
        customer_name = sanitize_input(request.args.get('customer', ''))

        # Get billing data
        if filter_type == 'overdue':
            bills = billing_service.get_overdue_bills()
        elif filter_type == 'all':
            bills = billing_service.get_all_bills_with_status()
        else:  # unpaid
            bills = billing_service.get_unpaid_bills(customer_name if customer_name != 'Choose...' else None)

        # Get customer name list for dropdown
        customers = customer_service.get_all_customers()
        customer_names = [f"{c.first_name} {c.family_name}".strip() for c in customers]
        customer_names = list(set(customer_names))  # Remove duplicates
        customer_names.sort()

        # Get billing statistics
        billing_stats = billing_service.get_billing_statistics()

        return render_template('administrator/billing.html',
                             bills=bills,
                             filter_type=filter_type,
                             customer_name=customer_name,
                             customer_names=customer_names,
                             billing_stats=billing_stats)

    except Exception as e:
        logger.error(f"Billing management page loading failed: {e}")
        flash('Não foi possível carregar a página de gerenciamento de cobrança', 'error')
        return render_template('administrator/billing.html',
                             bills=[],
                             filter_type='unpaid',
                             customer_name='',
                             customer_names=[],
                             billing_stats={})


@administrator_bp.route('/overdue-bills')
@permission_required('manage_billing')
@handle_database_errors
@log_function_call
def overdue_bills():

    """Overdue bills page"""

    try:
        # Get overdue days threshold
        days_threshold = request.args.get('days', 14, type=int)
        if days_threshold < 1:
            days_threshold = 14

        # Get overdue bills
        overdue_bills_list = billing_service.get_overdue_bills(days_threshold)

        # Calculate total amount
        total_overdue_amount = sum(float(bill.get('total_cost', 0)) for bill in overdue_bills_list)

        return render_template('administrator/overdue_bills.html',
                             overdue_bills=overdue_bills_list,
                             total_overdue_amount=total_overdue_amount,
                             days_threshold=days_threshold,
                             total_count=len(overdue_bills_list))

    except Exception as e:
        logger.error(f"Overdue bills page loading failed: {e}")
        flash('Não foi possível carregar a página de faturas vencidas', 'error')
        return render_template('administrator/overdue_bills.html',
                             overdue_bills=[],
                             total_overdue_amount=0,
                             days_threshold=14,
                             total_count=0)


@administrator_bp.route('/pay-bills')
@permission_required('manage_billing')
@handle_database_errors
@log_function_call
def pay_bills():

    """Payment processing page"""

    try:
        # Get customer name filter parameter
        customer_name = sanitize_input(request.args.get('customer', ''))

        # Get unpaid bills
        unpaid_bills = billing_service.get_unpaid_bills(customer_name if customer_name != 'Choose...' else None)

        # Get customer name list
        customers = customer_service.get_all_customers()
        customer_names = [f"{c.first_name} {c.family_name}".strip() for c in customers]
        customer_names = list(set(customer_names))
        customer_names.sort()

        return render_template('administrator/pay_bills.html',
                             unpaid_bills=unpaid_bills,
                             customer_name=customer_name,
                             customer_names=customer_names)

    except Exception as e:
        logger.error(f"Payment processing page loading failed: {e}")
        flash('Não foi possível carregar a página de processamento de pagamentos', 'error')
        return render_template('administrator/pay_bills.html',
                             unpaid_bills=[],
                             customer_name='',
                             customer_names=[])


@administrator_bp.route('/customers/<int:customer_id>/pay', methods=['POST'])
@permission_required('manage_billing')
@handle_database_errors
def pay_customer_bills(customer_id):

    """Mark all bills for a customer as paid"""

    try:
        success, errors, count = billing_service.mark_customer_bills_as_paid(customer_id)

        if success:
            flash(f'{count} fatura(s) marcada(s) como paga(s) com sucesso!', 'success')
        else:
            for error in errors:
                flash(error, 'error')

        return redirect(url_for('administrator.customer_list'))

    except Exception as e:
        logger.error(f"Failed to mark customer bills as paid: {e}")
        flash('Não foi possível registrar o pagamento. Tente novamente mais tarde.', 'error')
        return redirect(url_for('administrator.customer_list'))


@administrator_bp.route('/jobs/<int:job_id>/pay', methods=['POST'])
@permission_required('manage_billing')
@handle_database_errors
def pay_single_bill(job_id):

    """Mark single work order as paid"""

    try:
        success, errors = billing_service.mark_job_as_paid(job_id)

        if success:
            flash('Fatura marcada como paga com sucesso!', 'success')
        else:
            for error in errors:
                flash(error, 'error')

        # Redirect based on source page
        return_page = sanitize_input(request.form.get('return_page', 'pay_bills'))
        if return_page == 'overdue_bills':
            return redirect(url_for('administrator.overdue_bills'))
        else:
            return redirect(url_for('administrator.pay_bills'))

    except Exception as e:
        logger.error(f"Failed to mark bill as paid: {e}")
        flash('Não foi possível registrar o pagamento. Tente novamente mais tarde.', 'error')
        return redirect(url_for('administrator.pay_bills'))


@administrator_bp.route('/reports')
@permission_required('view_reports')
@handle_database_errors
@log_function_call
def reports():

    """Reports page"""

    try:
        # Get various statistics
        job_stats = job_service.get_job_statistics()
        billing_stats = billing_service.get_billing_statistics()

        # Get customer statistics
        total_customers = len(customer_service.get_all_customers())
        customers_with_unpaid = customer_service.get_customers_with_filter(has_unpaid=True)
        customers_with_overdue = customer_service.get_customers_with_filter(has_overdue=True)

        # Calculate current month vs last month comparison data
        today = date.today()
        current_month_start = today.replace(day=1)
        last_month_end = current_month_start - timedelta(days=1)
        last_month_start = last_month_end.replace(day=1)

        report_data = {
            'job_stats': job_stats,
            'billing_stats': billing_stats,
            'customer_stats': {
                'total_customers': total_customers,
                'customers_with_unpaid': len(customers_with_unpaid),
                'customers_with_overdue': len(customers_with_overdue),
                'customer_payment_rate': ((total_customers - len(customers_with_unpaid)) / total_customers * 100) if total_customers > 0 else 0
            },
            'period_info': {
                'current_month': current_month_start.strftime('%B %Y'),
                'last_month': last_month_start.strftime('%B %Y'),
                'generated_date': today.strftime('%Y-%m-%d')
            }
        }

        return render_template('administrator/reports.html',
                             report_data=report_data)

    except Exception as e:
        logger.error(f"Reports page loading failed: {e}")
        flash('Não foi possível carregar os relatórios', 'error')
        return render_template('administrator/reports.html',
                             report_data={})


# API endpoints
@administrator_bp.route('/api/customers/<int:customer_id>/billing-summary')
@permission_required('manage_billing')
@handle_database_errors
def api_customer_billing_summary(customer_id):

    """API: Get customer billing summary"""
    try:
        summary = billing_service.get_customer_billing_summary(customer_id)
        return jsonify(summary)

    except Exception as e:
        logger.error(f"Failed to get customer billing summary: {e}")
        return jsonify({'error': 'Failed to get billing summary'}), 500


@administrator_bp.route('/api/billing/statistics')
@permission_required('manage_billing')
@handle_database_errors
def api_billing_statistics():

    """API: Get billing statistics"""
    try:
        stats = billing_service.get_billing_statistics()
        return jsonify(stats)

    except Exception as e:
        logger.error(f"Failed to get billing statistics: {e}")
        return jsonify({'error': 'Failed to get statistics'}), 500


@administrator_bp.route('/api/dashboard/summary')
@permission_required('manage_users')
@handle_database_errors
def api_dashboard_summary():

    """API: Get dashboard summary"""
    try:
        job_stats = job_service.get_job_statistics()
        billing_stats = billing_service.get_billing_statistics()

        # Customer statistics
        total_customers = len(customer_service.get_all_customers())
        customers_with_unpaid = customer_service.get_customers_with_filter(has_unpaid=True)
        customers_with_overdue = customer_service.get_customers_with_filter(has_overdue=True)

        summary = {
            'jobs': job_stats,
            'billing': billing_stats,
            'customers': {
                'total': total_customers,
                'with_unpaid': len(customers_with_unpaid),
                'with_overdue': len(customers_with_overdue)
            },
            'alerts': {
                'overdue_bills': len(billing_service.get_overdue_bills()),
                'pending_jobs': job_stats.get('pending_jobs', 0)
            }
        }

        return jsonify(summary)

    except Exception as e:
        logger.error(f"Failed to get dashboard summary: {e}")
        return jsonify({'error': 'Failed to get summary'}), 500


@administrator_bp.route('/api/export/customers')
@permission_required('manage_customers')
@handle_database_errors
def api_export_customers():

    """API: Export customer data"""
    try:
        customers = customer_service.get_all_customers()
        customer_data = []

        for c in customers:
            customer_info = c.to_dict()
            customer_info['total_unpaid'] = c.get_total_unpaid_amount()
            customer_info['has_overdue'] = c.has_overdue_bills()
            customer_data.append(customer_info)

        return jsonify({
            'data': customer_data,
            'export_date': date.today().isoformat(),
            'total_count': len(customer_data)
        })

    except Exception as e:
        logger.error(f"Failed to export customer data: {e}")
        return jsonify({'error': 'Failed to export data'}), 500


@administrator_bp.route('/api/customers/<int:customer_id>/summary')
@permission_required('manage_customers')
@handle_database_errors
def api_customer_summary(customer_id):

    """API: Get customer summary"""
    try:
        customer = customer_service.get_customer_by_id(customer_id)
        if not customer:
            return jsonify({'error': 'Customer not found'}), 404

        stats = customer_service.get_customer_statistics(customer_id)
        return jsonify(stats)

    except Exception as e:
        logger.error(f"Failed to get customer summary: {e}")
        return jsonify({'error': 'Failed to get customer information'}), 500


# =============================================================================
# ORGANIZATION SETTINGS
# =============================================================================

@administrator_bp.route('/settings', methods=['GET', 'POST'])
@permission_required('manage_org')
@handle_database_errors
@log_function_call
def org_settings():

    """Organization settings page"""

    from app.models.tenant import Tenant
    from app.extensions import db

    tenant_id = session.get('current_tenant_id') or getattr(g, 'current_tenant_id', None)
    if not tenant_id:
        flash('Nenhuma organização selecionada', 'error')
        return redirect(url_for('main.dashboard'))

    tenant = Tenant.find_by_id(tenant_id)
    if not tenant:
        flash('Organização não encontrada', 'error')
        return redirect(url_for('main.dashboard'))

    if request.method == 'POST':
        try:
            tenant.name = sanitize_input(request.form.get('name', tenant.name))
            tenant.email = sanitize_input(request.form.get('email', '')) or tenant.email
            tenant.phone = sanitize_input(request.form.get('phone', '')) or tenant.phone
            tenant.address = sanitize_input(request.form.get('address', '')) or tenant.address

            settings = tenant.settings or {}
            tax_rate = request.form.get('tax_rate')
            if tax_rate:
                try:
                    settings['tax_rate'] = float(tax_rate)
                except ValueError:
                    pass
            settings['currency'] = sanitize_input(request.form.get('currency', 'BRL'))
            tenant.settings = settings

            session['current_tenant_name'] = tenant.name
            db.session.commit()
            flash('Configurações da organização atualizadas com sucesso!', 'success')
        except Exception as e:
            logger.error(f"Failed to update org settings: {e}")
            db.session.rollback()
            flash('Falha ao atualizar configurações', 'error')

    return render_template('administrator/org_settings.html', tenant=tenant)


# =============================================================================
# TEAM MANAGEMENT
# =============================================================================

@administrator_bp.route('/team')
@permission_required('manage_users')
@handle_database_errors
@log_function_call
def team_members():

    """Team member management page"""

    from app.models.tenant_membership import TenantMembership
    from app.models.user import User
    from app.extensions import db

    tenant_id = session.get('current_tenant_id') or getattr(g, 'current_tenant_id', None)
    if not tenant_id:
        flash('Nenhuma organização selecionada', 'error')
        return redirect(url_for('main.dashboard'))

    try:
        memberships = db.session.execute(
            db.select(TenantMembership).where(
                TenantMembership.tenant_id == tenant_id
            ).order_by(TenantMembership.role, TenantMembership.created_at)
        ).scalars().all()

        members = []
        for m in memberships:
            user = User.find_by_id(m.user_id)
            if user:
                members.append({
                    'membership_id': m.id,
                    'user_id': m.user_id,
                    'username': user.username,
                    'email': user.email,
                    'role': m.role,
                    'status': m.status,
                    'is_default': m.is_default,
                    'accepted_at': m.accepted_at,
                    'invited_at': m.invited_at,
                })

        return render_template('administrator/team_members.html',
                             members=members,
                             available_roles=TenantMembership.VALID_ROLES)

    except Exception as e:
        logger.error(f"Failed to load team members: {e}")
        flash('Não foi possível carregar os membros da equipe', 'error')
        return render_template('administrator/team_members.html',
                             members=[],
                             available_roles=[])


@administrator_bp.route('/team/invite', methods=['POST'])
@permission_required('manage_users')
@handle_database_errors
def invite_team_member():

    """Invite a new team member"""

    from app.services.tenant_service import TenantService

    tenant_id = session.get('current_tenant_id') or getattr(g, 'current_tenant_id', None)
    if not tenant_id:
        flash('Nenhuma organização selecionada', 'error')
        return redirect(url_for('main.dashboard'))

    email = sanitize_input(request.form.get('email', ''))
    role = sanitize_input(request.form.get('role', 'viewer'))
    user_id = session.get('user_id')

    if not email:
        flash('O e-mail é obrigatório', 'error')
        return redirect(url_for('administrator.team_members'))

    tenant_service = TenantService()
    success, errors, membership = tenant_service.invite_member(
        tenant_id=tenant_id,
        email=email,
        role=role,
        invited_by_user_id=user_id,
    )

    if success:
        flash(f'Convite enviado com sucesso para {email}!', 'success')
    else:
        for error in errors:
            flash(error, 'error')

    return redirect(url_for('administrator.team_members'))


# =============================================================================
# SERVICE CATALOG
# =============================================================================

@administrator_bp.route('/services', methods=['GET', 'POST'])
@permission_required('manage_catalog')
@handle_database_errors
@log_function_call
def service_catalog():

    """Service catalog management"""

    from app.models.service import Service
    from app.utils.validators import validate_service_data
    from app.extensions import db

    tenant_id = session.get('current_tenant_id') or getattr(g, 'current_tenant_id', None)

    if request.method == 'POST':
        action = request.form.get('action', 'add')

        if action == 'add':
            data = {
                'service_name': sanitize_input(request.form.get('service_name', '')),
                'cost': request.form.get('cost'),
            }
            validation = validate_service_data(data)
            if not validation.is_valid:
                for error in validation.get_errors():
                    flash(error, 'error')
            else:
                try:
                    service = Service(
                        tenant_id=tenant_id,
                        service_name=data['service_name'],
                        cost=float(data['cost']),
                        category=sanitize_input(request.form.get('category', 'General')),
                        description=sanitize_input(request.form.get('description', '')),
                        estimated_duration_minutes=request.form.get('estimated_duration', type=int),
                        is_active=True,
                    )
                    db.session.add(service)
                    db.session.commit()
                    flash(f'Serviço "{data["service_name"]}" adicionado com sucesso!', 'success')
                except Exception as e:
                    logger.error(f"Failed to add service: {e}")
                    db.session.rollback()
                    flash('Falha ao adicionar serviço', 'error')

        elif action == 'toggle':
            service_id = request.form.get('service_id', type=int)
            if service_id:
                service = Service.find_by_id(service_id)
                if service:
                    service.is_active = not service.is_active
                    db.session.commit()
                    status = 'ativado' if service.is_active else 'desativado'
                    flash(f'Serviço {status} com sucesso!', 'success')

        return redirect(url_for('administrator.service_catalog'))

    # GET - load services
    try:
        g.current_tenant_id = tenant_id
        services = Service.get_all_sorted()
        return render_template('administrator/service_catalog.html', services=services)
    except Exception as e:
        logger.error(f"Failed to load service catalog: {e}")
        flash('Não foi possível carregar o catálogo de serviços', 'error')
        return render_template('administrator/service_catalog.html', services=[])


# =============================================================================
# PARTS CATALOG
# =============================================================================

@administrator_bp.route('/parts', methods=['GET', 'POST'])
@permission_required('manage_catalog')
@handle_database_errors
@log_function_call
def parts_catalog():

    """Parts catalog management"""

    from app.models.part import Part
    from app.extensions import db

    tenant_id = session.get('current_tenant_id') or getattr(g, 'current_tenant_id', None)

    if request.method == 'POST':
        action = request.form.get('action', 'add')

        if action == 'add':
            data = {
                'part_name': sanitize_input(request.form.get('part_name', '')),
                'cost': request.form.get('cost'),
            }
            validation = validate_part_data(data)
            if not validation.is_valid:
                for error in validation.get_errors():
                    flash(error, 'error')
            else:
                try:
                    part = Part(
                        tenant_id=tenant_id,
                        part_name=data['part_name'],
                        cost=float(data['cost']),
                        sku=sanitize_input(request.form.get('sku', '')) or None,
                        category=sanitize_input(request.form.get('category', 'General')),
                        description=sanitize_input(request.form.get('description', '')),
                        supplier=sanitize_input(request.form.get('supplier', '')) or None,
                        is_active=True,
                    )
                    db.session.add(part)
                    db.session.commit()
                    flash(f'Peça "{data["part_name"]}" adicionada com sucesso!', 'success')
                except Exception as e:
                    logger.error(f"Failed to add part: {e}")
                    db.session.rollback()
                    flash('Falha ao adicionar peça', 'error')

        elif action == 'toggle':
            part_id = request.form.get('part_id', type=int)
            if part_id:
                part = Part.find_by_id(part_id)
                if part:
                    part.is_active = not part.is_active
                    db.session.commit()
                    status = 'ativada' if part.is_active else 'desativada'
                    flash(f'Peça {status} com sucesso!', 'success')

        return redirect(url_for('administrator.parts_catalog'))

    # GET - load parts
    try:
        g.current_tenant_id = tenant_id
        parts = Part.get_all_sorted()
        return render_template('administrator/parts_catalog.html', parts=parts)
    except Exception as e:
        logger.error(f"Failed to load parts catalog: {e}")
        flash('Não foi possível carregar o catálogo de peças', 'error')
        return render_template('administrator/parts_catalog.html', parts=[])


# =============================================================================
# INVENTORY MANAGEMENT
# =============================================================================

@administrator_bp.route('/inventory')
@permission_required('manage_inventory')
@handle_database_errors
@log_function_call
def inventory():

    """Inventory dashboard"""

    from app.models.inventory import Inventory, InventoryTransaction
    from app.extensions import db

    try:
        inventory_items = Inventory.find_all()

        # Get recent transactions
        tenant_id = InventoryTransaction.current_tenant_id()
        recent_transactions = db.session.execute(
            db.select(InventoryTransaction)
            .where(InventoryTransaction.tenant_id == tenant_id)
            .order_by(InventoryTransaction.created_at.desc())
            .limit(20)
        ).scalars().all()

        # Identify low stock items
        low_stock = [item for item in inventory_items
                     if item.quantity_on_hand <= item.reorder_level]

        return render_template('administrator/inventory.html',
                             inventory_items=inventory_items,
                             recent_transactions=recent_transactions,
                             low_stock=low_stock,
                             total_items=len(inventory_items))

    except Exception as e:
        logger.error(f"Failed to load inventory: {e}")
        flash('Não foi possível carregar o estoque', 'error')
        return render_template('administrator/inventory.html',
                             inventory_items=[],
                             recent_transactions=[],
                             low_stock=[],
                             total_items=0)


@administrator_bp.route('/inventory/adjust', methods=['POST'])
@permission_required('manage_inventory')
@handle_database_errors
def inventory_adjust():

    """Adjust inventory stock level"""

    from app.models.inventory import Inventory, InventoryTransaction
    from app.extensions import db

    inventory_id = request.form.get('inventory_id', type=int)
    adjustment = request.form.get('quantity', type=int)
    transaction_type = sanitize_input(request.form.get('transaction_type', 'adjustment'))
    notes = sanitize_input(request.form.get('notes', ''))

    if not inventory_id or adjustment is None:
        flash('Dados de ajuste inválidos', 'error')
        return redirect(url_for('administrator.inventory'))

    try:
        item = Inventory.find_by_id(inventory_id)
        if not item:
            flash('Item do estoque não encontrado', 'error')
            return redirect(url_for('administrator.inventory'))

        # Update quantity
        item.quantity_on_hand += adjustment

        # Record transaction
        transaction = InventoryTransaction(
            inventory_id=inventory_id,
            transaction_type=transaction_type,
            quantity=adjustment,
            performed_by=session.get('user_id'),
            notes=notes,
        )
        transaction.save()

        flash(f'Estoque ajustado em {adjustment:+d} unidades com sucesso!', 'success')

    except Exception as e:
        logger.error(f"Failed to adjust inventory: {e}")
        db.session.rollback()
        flash('Falha ao ajustar estoque', 'error')

    return redirect(url_for('administrator.inventory'))


# =============================================================================
# SUBSCRIPTION MANAGEMENT
# =============================================================================

@administrator_bp.route('/subscription')
@permission_required('manage_billing')
@handle_database_errors
@log_function_call
def subscription_management():

    """Subscription and plan management page"""

    from app.models.subscription import Subscription
    from app.models.tenant import Tenant
    from app.extensions import db

    try:
        tenant_id = Subscription.current_tenant_id()
        tenant = Tenant.find_by_id(tenant_id)
        subscription = Subscription.find_all()
        subscription = subscription[0] if subscription else None

        return render_template('administrator/subscription.html',
                             tenant=tenant,
                             subscription=subscription)

    except Exception as e:
        logger.error(f"Failed to load subscription info: {e}")
        flash('Não foi possível carregar as informações da assinatura', 'error')
        return render_template('administrator/subscription.html',
                             tenant=None,
                             subscription=None)
