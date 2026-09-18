"""
Main Routes Blueprint
Contains home page, login, public functionality routes
"""
from flask import Blueprint, render_template, request, flash, redirect, url_for, jsonify, session, send_file, current_app
from datetime import date
import logging
import os
from app.services.customer_service import CustomerService
from app.services.job_service import JobService
from app.services.billing_service import BillingService
from app.utils.decorators import (
    handle_database_errors,
    log_function_call,
    permission_required,
    login_required,
)
from app.utils.validators import validate_customer_data, validate_vehicle_data, sanitize_input
from app.utils.security import InputSanitizer, SQLInjectionProtection
from app.utils.error_handler import ValidationError, BusinessLogicError

# Create blueprint
main_bp = Blueprint('main', __name__)
logger = logging.getLogger(__name__)

# Initialize services
customer_service = CustomerService()
job_service = JobService()
billing_service = BillingService()


@main_bp.route('/')
@handle_database_errors
@log_function_call
def index():
    """Home page - Display system overview and quick statistics"""
    try:
        # Get system statistics
        job_stats = job_service.get_job_statistics()
        billing_stats = billing_service.get_billing_statistics()
        
        # Get recent work orders
        recent_jobs, _, _ = job_service.get_current_jobs(page=1, per_page=5)
        
        # Get overdue bills
        overdue_bills = billing_service.get_overdue_bills()[:5]
        
        return render_template('index.html',
                             job_stats=job_stats,
                             billing_stats=billing_stats,
                             recent_jobs=recent_jobs,
                             overdue_bills=overdue_bills,
                             current_date=date.today())
        
    except Exception as e:
        logger.error(f"Home page loading failed: {e}")
        flash('Sistema temporariamente indisponível. Por favor, tente novamente mais tarde.', 'error')
        return render_template('index.html',
                             job_stats={},
                             billing_stats={},
                             recent_jobs=[],
                             overdue_bills=[],
                             current_date=date.today())


@main_bp.route('/apresentacao')
def presentation():
    """Standalone sales presentation for workshop meetings."""
    path = os.path.abspath(os.path.join(current_app.root_path, '..', 'apresentacao-oficina.html'))
    return send_file(path)


@main_bp.route('/login')
def login():
    """Redirect to auth login page"""
    return redirect(url_for('auth.login'))


@main_bp.route('/logout', methods=['GET'])
def logout():
    """GET /logout must not mutate session — use POST /auth/logout with CSRF."""
    flash('Para sair, use o botão Sair (POST com proteção CSRF).', 'warning')
    if session.get('logged_in'):
        return redirect(url_for('main.dashboard'))
    return redirect(url_for('main.index'))


@main_bp.route('/dashboard')
@login_required
@handle_database_errors
@log_function_call
def dashboard():
    """Dashboard - System overview"""
    try:
        user_type = session.get('current_role', 'technician')

        # Select template based on role
        if user_type in ('owner', 'admin'):
            template = 'administrator/dashboard.html'
        else:
            template = 'technician/dashboard.html'

        # Get statistics
        job_stats = job_service.get_job_statistics()
        billing_stats = billing_service.get_billing_statistics()

        # Get recent activities
        recent_jobs, _, _ = job_service.get_current_jobs(page=1, per_page=10)
        overdue_bills = billing_service.get_overdue_bills()

        return render_template(template,
                             user_type=user_type,
                             job_stats=job_stats,
                             billing_stats=billing_stats,
                             recent_jobs=recent_jobs,
                             overdue_bills=overdue_bills)

    except Exception as e:
        logger.error(f"Dashboard loading failed: {e}")
        flash('Failed to load dashboard', 'error')
        return render_template('technician/dashboard.html',
                             user_type='technician',
                             job_stats={},
                             billing_stats={},
                             recent_jobs=[],
                             overdue_bills=[])


@main_bp.route('/api/search/customers')
@permission_required('manage_customers')
@handle_database_errors
def api_search_customers():
    """API: Search customers"""
    query = InputSanitizer.sanitize_string(request.args.get('q', ''))
    search_type = InputSanitizer.sanitize_string(request.args.get('type', 'both'))
    
    # Check for SQL injection
    if SQLInjectionProtection.scan_sql_injection(query):
        raise ValidationError("Search criteria contains illegal characters")
    
    if not query:
        return jsonify([])
    
    try:
        customers = customer_service.search_customers(query, search_type)
        return jsonify([{
            'customer_id': c.customer_id,
            'full_name': c.full_name,
            'email': c.email,
            'phone': c.phone
        } for c in customers])
        
    except Exception as e:
        logger.error(f"Customer search failed: {e}")
        return jsonify({'error': 'Search failed'}), 500


@main_bp.route('/api/customers/<int:customer_id>')
@permission_required('manage_customers')
@handle_database_errors
def api_get_customer(customer_id):
    """API: Get customer details"""
    try:
        customer = customer_service.get_customer_by_id(customer_id)
        if not customer:
            return jsonify({'error': 'Customer not found'}), 404
        
        stats = customer_service.get_customer_statistics(customer_id)
        return jsonify(stats)
        
    except Exception as e:
        logger.error(f"Get customer details failed: {e}")
        return jsonify({'error': 'Failed to get customer information'}), 500


@main_bp.route('/customers')
@permission_required('manage_customers')
@handle_database_errors
@log_function_call
def customers():
    """Customer list page"""
    try:
        search_query = sanitize_input(request.args.get('search', ''))
        search_type = sanitize_input(request.args.get('search_type', 'both'))

        if search_query:
            customers = customer_service.search_customers(search_query, search_type)
        else:
            customers = customer_service.get_all_customers()

        return render_template('customers/list.html',
                             customers=customers,
                             search_query=search_query,
                             search_type=search_type)

    except Exception as e:
        logger.error(f"Customer list loading failed: {e}")
        flash('Não foi possível carregar a lista de clientes', 'error')
        return render_template('customers/list.html',
                             customers=[],
                             search_query='',
                             search_type='both')


@main_bp.route('/customers/new')
@permission_required('manage_customers')
def new_customer():
    """New customer page"""
    return render_template('customers/form.html',
                         customer=None,
                         action='create')


def _customer_form_payload():
    return {
        'person_type': sanitize_input(request.form.get('person_type', 'pf')).lower(),
        'first_name': sanitize_input(request.form.get('first_name', '')),
        'family_name': sanitize_input(request.form.get('family_name', '')),
        'email': sanitize_input(request.form.get('email', '')),
        'phone': sanitize_input(request.form.get('phone', '')),
        'whatsapp': sanitize_input(request.form.get('whatsapp', '')),
        'document': sanitize_input(request.form.get('document', '')),
    }


def _vehicle_form_payload():
    return {
        'plate': sanitize_input(request.form.get('plate', '')),
        'make': sanitize_input(request.form.get('make', '')),
        'model': sanitize_input(request.form.get('model', '')),
        'year': sanitize_input(request.form.get('year', '')),
        'color': sanitize_input(request.form.get('color', '')),
        'mileage': sanitize_input(request.form.get('mileage', '')),
        'notes': sanitize_input(request.form.get('notes', '')),
    }


@main_bp.route('/customers', methods=['POST'])
@permission_required('manage_customers')
@handle_database_errors
def create_customer():
    """Create new customer"""
    customer_data = _customer_form_payload()

    try:
        validation_result = validate_customer_data(customer_data)
        if not validation_result.is_valid:
            for error in validation_result.get_errors():
                flash(error, 'error')
            return render_template('customers/form.html',
                                 customer=customer_data,
                                 action='create')

        success, errors, customer = customer_service.create_customer(customer_data)

        if success:
            flash(f'Cliente {customer.full_name} cadastrado com sucesso!', 'success')
            return redirect(url_for('main.customer_detail', customer_id=customer.customer_id))
        for error in errors:
            flash(error, 'error')
        return render_template('customers/form.html',
                             customer=customer_data,
                             action='create')

    except Exception as e:
        logger.error(f"Failed to create customer: {e}")
        flash('Não foi possível cadastrar o cliente. Tente novamente.', 'error')
        return render_template('customers/form.html',
                             customer=customer_data,
                             action='create')


@main_bp.route('/customers/<int:customer_id>')
@permission_required('manage_customers')
@handle_database_errors
@log_function_call
def customer_detail(customer_id):
    """Customer detail page"""
    try:
        customer = customer_service.get_customer_by_id(customer_id)
        if not customer:
            flash('Cliente não encontrado', 'error')
            return redirect(url_for('main.customers'))

        stats = customer_service.get_customer_statistics(customer_id)

        return render_template('customers/detail.html',
                             customer=customer,
                             stats=stats)

    except Exception as e:
        logger.error(f"Customer detail loading failed: {e}")
        flash('Não foi possível carregar os detalhes do cliente', 'error')
        return redirect(url_for('main.customers'))


@main_bp.route('/customers/<int:customer_id>/edit')
@permission_required('manage_customers')
@handle_database_errors
def edit_customer(customer_id):
    """Edit customer page"""
    try:
        customer = customer_service.get_customer_by_id(customer_id)
        if not customer:
            flash('Cliente não encontrado', 'error')
            return redirect(url_for('main.customers'))

        return render_template('customers/form.html',
                             customer=customer,
                             action='edit')

    except Exception as e:
        logger.error(f"Failed to load customer edit page: {e}")
        flash('Não foi possível abrir a edição do cliente', 'error')
        return redirect(url_for('main.customers'))


@main_bp.route('/customers/<int:customer_id>', methods=['POST'])
@permission_required('manage_customers')
@handle_database_errors
def update_customer(customer_id):
    """Update customer information"""
    customer_data = _customer_form_payload()

    try:
        validation_result = validate_customer_data(customer_data)
        if not validation_result.is_valid:
            for error in validation_result.get_errors():
                flash(error, 'error')
            customer = customer_service.get_customer_by_id(customer_id)
            return render_template('customers/form.html',
                                 customer=customer or customer_data,
                                 action='edit')

        success, errors, customer = customer_service.update_customer(customer_id, customer_data)

        if success:
            flash(f'Cliente {customer.full_name} atualizado com sucesso!', 'success')
            return redirect(url_for('main.customer_detail', customer_id=customer_id))
        for error in errors:
            flash(error, 'error')
        customer = customer_service.get_customer_by_id(customer_id)
        return render_template('customers/form.html',
                             customer=customer or customer_data,
                             action='edit')

    except Exception as e:
        logger.error(f"Failed to update customer: {e}")
        flash('Não foi possível atualizar o cliente. Tente novamente.', 'error')
        customer = customer_service.get_customer_by_id(customer_id)
        return render_template('customers/form.html',
                             customer=customer or customer_data,
                             action='edit')


@main_bp.route('/customers/<int:customer_id>/vehicles/new')
@permission_required('manage_customers')
@handle_database_errors
def new_vehicle(customer_id):
    """New vehicle form for a customer."""
    customer = customer_service.get_customer_by_id(customer_id)
    if not customer:
        flash('Cliente não encontrado', 'error')
        return redirect(url_for('main.customers'))
    return render_template(
        'customers/vehicle_form.html',
        customer=customer,
        vehicle=None,
        action='create',
    )


@main_bp.route('/customers/<int:customer_id>/vehicles', methods=['POST'])
@permission_required('manage_customers')
@handle_database_errors
def create_vehicle(customer_id):
    """Create vehicle for customer."""
    customer = customer_service.get_customer_by_id(customer_id)
    if not customer:
        flash('Cliente não encontrado', 'error')
        return redirect(url_for('main.customers'))

    vehicle_data = _vehicle_form_payload()
    validation_result = validate_vehicle_data(vehicle_data)
    if not validation_result.is_valid:
        for error in validation_result.get_errors():
            flash(error, 'error')
        return render_template(
            'customers/vehicle_form.html',
            customer=customer,
            vehicle=vehicle_data,
            action='create',
        )

    success, errors, vehicle = customer_service.create_vehicle(customer_id, vehicle_data)
    if success:
        flash(f'Veículo {vehicle.plate} cadastrado com sucesso!', 'success')
        return redirect(url_for('main.customer_detail', customer_id=customer_id))
    for error in errors:
        flash(error, 'error')
    return render_template(
        'customers/vehicle_form.html',
        customer=customer,
        vehicle=vehicle_data,
        action='create',
    )


@main_bp.route('/vehicles/<int:vehicle_id>')
@permission_required('manage_customers')
@handle_database_errors
def vehicle_detail(vehicle_id):
    """Vehicle detail with history placeholder."""
    history = customer_service.get_vehicle_history(vehicle_id)
    vehicle = history.get('vehicle')
    if not vehicle:
        flash('Veículo não encontrado', 'error')
        return redirect(url_for('main.customers'))
    customer = customer_service.get_customer_by_id(vehicle.customer_id)
    return render_template(
        'customers/vehicle_detail.html',
        vehicle=vehicle,
        customer=customer,
        history=history,
    )


@main_bp.route('/vehicles/<int:vehicle_id>/edit')
@permission_required('manage_customers')
@handle_database_errors
def edit_vehicle(vehicle_id):
    """Edit vehicle form."""
    vehicle = customer_service.get_vehicle_by_id(vehicle_id)
    if not vehicle:
        flash('Veículo não encontrado', 'error')
        return redirect(url_for('main.customers'))
    customer = customer_service.get_customer_by_id(vehicle.customer_id)
    return render_template(
        'customers/vehicle_form.html',
        customer=customer,
        vehicle=vehicle,
        action='edit',
    )


@main_bp.route('/vehicles/<int:vehicle_id>', methods=['POST'])
@permission_required('manage_customers')
@handle_database_errors
def update_vehicle(vehicle_id):
    """Update vehicle."""
    vehicle = customer_service.get_vehicle_by_id(vehicle_id)
    if not vehicle:
        flash('Veículo não encontrado', 'error')
        return redirect(url_for('main.customers'))
    customer = customer_service.get_customer_by_id(vehicle.customer_id)
    vehicle_data = _vehicle_form_payload()

    validation_result = validate_vehicle_data(vehicle_data)
    if not validation_result.is_valid:
        for error in validation_result.get_errors():
            flash(error, 'error')
        vehicle_data['vehicle_id'] = vehicle_id
        return render_template(
            'customers/vehicle_form.html',
            customer=customer,
            vehicle=vehicle_data,
            action='edit',
        )

    success, errors, updated = customer_service.update_vehicle(vehicle_id, vehicle_data)
    if success:
        flash(f'Veículo {updated.plate} atualizado com sucesso!', 'success')
        return redirect(url_for('main.vehicle_detail', vehicle_id=vehicle_id))
    for error in errors:
        flash(error, 'error')
    vehicle_data['vehicle_id'] = vehicle_id
    return render_template(
        'customers/vehicle_form.html',
        customer=customer,
        vehicle=vehicle_data,
        action='edit',
    )


@main_bp.route('/about')
def about():
    """About page"""
    return render_template('about.html')


@main_bp.route('/help')
def help_page():
    """Help page"""
    return render_template('help.html')


# Error handling
@main_bp.errorhandler(404)
def not_found_error(error):
    """404 error handler"""
    return render_template('errors/404.html'), 404


@main_bp.errorhandler(500)
def internal_error(error):
    """500 error handler"""
    return render_template('errors/500.html'), 500
