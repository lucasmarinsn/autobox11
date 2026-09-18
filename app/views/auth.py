"""
Authentication Routes Blueprint
Handles Neon Auth callbacks, email verification, session management, and tenant selection
"""
from flask import (
    Blueprint, request, redirect, url_for, jsonify,
    session, current_app, flash, render_template
)
import logging
import requests as http_requests
from app.services.auth_service import AuthService, neon_auth
from app.utils.security import csrf_protect

auth_bp = Blueprint('auth', __name__)
logger = logging.getLogger(__name__)


# =============================================================================
# LOGIN PAGE
# =============================================================================

@auth_bp.route('/login', methods=['GET', 'POST'])
@csrf_protect
def login():
    """Autentique um usuário local ou exiba o formulário de entrada."""
    if session.get('logged_in'):
        return redirect(url_for('main.dashboard'))
    if request.method == 'GET':
        return render_template('auth/login.html')

    auth_service = AuthService()
    authenticated = auth_service.authenticate_local(
        request.form.get('email', ''),
        request.form.get('password', ''),
    )
    if not authenticated:
        return (
            render_template(
                'auth/login.html',
                error_message='E-mail ou senha inválidos',
                email=(request.form.get('email') or '').strip().lower(),
            ),
            401,
        )

    user, membership, tenant = authenticated
    auth_service.establish_local_session(user, membership, tenant)
    return redirect(url_for('main.dashboard'))


# =============================================================================
# NEON AUTH CALLBACK ROUTES
# =============================================================================

@auth_bp.route('/callback')
def callback():
    """Conclua autenticação externa usando somente token em cookie."""
    if not current_app.config.get('NEON_AUTH_ENABLED', False):
        return render_template(
            'auth/login.html',
            error_message='Autenticação externa indisponível',
        ), 401

    try:
        session_token = request.cookies.get('better-auth.session_token')
        if not session_token:
            return render_template(
                'auth/login.html',
                error_message='Não foi possível validar a autenticação externa',
            ), 401

        auth_service = AuthService()
        authenticated = auth_service.authenticate_external(session_token)
        if not authenticated:
            return render_template(
                'auth/login.html',
                error_message='Não foi possível validar a autenticação externa',
            ), 401

        user, membership, tenant = authenticated
        auth_service.establish_external_session(user, membership, tenant)
        return redirect(url_for('main.dashboard'))

    except Exception as e:
        logger.error(f"OAuth callback error: {e}")
        return render_template(
            'auth/login.html',
            error_message='Não foi possível concluir a autenticação externa',
        ), 500


@auth_bp.route('/neon-callback', methods=['POST'])
def neon_callback():
    """Conclua autenticação externa com JWT no corpo ou cookie seguro."""
    session.clear()
    if not current_app.config.get('NEON_AUTH_ENABLED', False):
        return jsonify({'error': 'Autenticação externa indisponível'}), 401

    try:
        session_token = None
        body = request.get_json(silent=True) or {}

        if body.get('token'):
            session_token = body['token']

        if not session_token:
            session_token = request.cookies.get('better-auth.session_token')

        if not session_token:
            return jsonify({'error': 'Token de sessão ausente'}), 401

        auth_service = AuthService()
        authenticated = auth_service.authenticate_external(session_token)
        if authenticated:
            user, membership, tenant = authenticated
            auth_service.establish_external_session(user, membership, tenant)
            return jsonify({
                'success': True,
                'user': user.to_dict(),
                'redirect': url_for('main.dashboard'),
            })

        logger.warning("neon-callback: authentication failed")
        return jsonify({'error': 'Sessão externa inválida'}), 401

    except Exception as e:
        logger.error(f"Neon callback error: {e}")
        session.clear()
        return jsonify({'error': 'Não foi possível concluir a autenticação'}), 500


# =============================================================================
# EMAIL VERIFICATION
# =============================================================================

@auth_bp.route('/verify-email', methods=['POST'])
def verify_email():
    """Proxy email OTP verification to Neon Auth"""
    if not current_app.config.get('NEON_AUTH_ENABLED', False):
        return jsonify({'error': 'Autenticação externa indisponível'}), 404

    try:
        data = request.get_json()
        email = data.get('email')
        otp = data.get('otp')

        if not email or not otp:
            return jsonify({'error': 'Email and verification code are required'}), 400

        neon_auth_url = current_app.config.get('NEON_AUTH_URL', '').rstrip('/')
        if not neon_auth_url:
            return jsonify({'error': 'Auth service not configured'}), 500

        response = http_requests.post(
            f"{neon_auth_url}/email-otp/verify-email",
            json={'email': email, 'otp': otp},
            timeout=10
        )

        if response.ok:
            return jsonify({'success': True})

        error_data = response.json() if response.headers.get('content-type', '').startswith('application/json') else {}
        return jsonify({
            'error': error_data.get('message', 'Verification failed')
        }), response.status_code

    except Exception as e:
        logger.error(f"Email verification error: {e}")
        return jsonify({'error': 'Não foi possível verificar o e-mail'}), 500


@auth_bp.route('/verify-email')
def verify_email_page():
    """Standalone email verification page for users who navigated away"""
    if not current_app.config.get('NEON_AUTH_ENABLED', False):
        return render_template('auth/login.html'), 404
    return render_template('auth/verify_email.html')


# =============================================================================
# FORGOT PASSWORD PROXY
# =============================================================================

@auth_bp.route('/forgot-password', methods=['POST'])
def forgot_password():
    """Proxy forgot-password requests to Neon Auth to avoid cross-origin issues"""
    if not current_app.config.get('NEON_AUTH_ENABLED', False):
        return jsonify({'error': 'Autenticação externa indisponível'}), 404

    try:
        data = request.get_json(silent=True) or {}
        email = data.get('email')

        if not email:
            return jsonify({'error': 'Email is required'}), 400

        neon_auth_url = current_app.config.get('NEON_AUTH_URL', '').rstrip('/')
        if not neon_auth_url:
            return jsonify({'error': 'Auth service not configured'}), 500

        response = http_requests.post(
            f"{neon_auth_url}/forget-password/email",
            json={'email': email},
            timeout=10
        )

        if response.ok:
            return jsonify({'success': True})

        error_data = {}
        if response.headers.get('content-type', '').startswith('application/json'):
            error_data = response.json()
        return jsonify({
            'error': error_data.get('message', 'Could not send reset email')
        }), response.status_code

    except Exception as e:
        logger.error(f"Forgot password error: {e}")
        return jsonify({'error': 'Não foi possível enviar a recuperação de senha'}), 500


# =============================================================================
# SESSION & API ROUTES
# =============================================================================

@auth_bp.route('/session')
def get_session():
    """Get current session info for the frontend"""
    from app.middleware.tenant import reload_authorization_context

    if not reload_authorization_context(require_tenant=False):
        return jsonify({'authenticated': False})

    payload = {
        'authenticated': True,
        'user_id': session.get('user_id'),
        'username': session.get('username'),
        'role': session.get('current_role'),
        'tenant_id': session.get('current_tenant_id'),
        'auth_method': session.get('auth_method', 'neon_auth'),
    }
    if session.get('current_tenant_id') is not None:
        if not reload_authorization_context(require_tenant=True):
            payload['role'] = None
            payload['tenant_id'] = None
    return jsonify(payload)


@auth_bp.route('/logout', methods=['POST'])
@csrf_protect
def logout():
    """Encerrar sessão — HTML redireciona; JSON devolve status."""
    from app.middleware.tenant import wants_json_response

    try:
        session.clear()

        if wants_json_response() or request.is_json or (
            request.accept_mimetypes.best == 'application/json'
        ):
            response_data = {
                'success': True,
                'message': 'Sessão encerrada com sucesso',
            }
            neon_auth_url = current_app.config.get('NEON_AUTH_URL', '')
            if neon_auth_url:
                response_data['neon_signout_url'] = (
                    f"{neon_auth_url.rstrip('/')}/sign-out"
                )
            return jsonify(response_data)

        flash('Você saiu com sucesso', 'info')
        return redirect(url_for('main.index'))

    except Exception as e:
        logger.error(f"Logout error: {e}")
        if wants_json_response() or request.is_json:
            return jsonify({'error': 'Não foi possível encerrar a sessão'}), 500
        flash('Não foi possível encerrar a sessão', 'error')
        return redirect(url_for('main.index'))


@auth_bp.route('/verify-token', methods=['POST'])
def verify_token():
    """Verify a Neon Auth JWT token"""
    if not current_app.config.get('NEON_AUTH_ENABLED', False):
        return jsonify({'valid': False, 'error': 'Autenticação externa indisponível'}), 404

    try:
        data = request.get_json()
        token = data.get('token')

        if not token:
            return jsonify({'valid': False, 'error': 'No token provided'}), 400

        payload = neon_auth.verify_token(token)

        if payload:
            return jsonify({
                'valid': True,
                'payload': {
                    'sub': payload.get('sub'),
                    'email': payload.get('email'),
                    'name': payload.get('name')
                }
            })

        return jsonify({'valid': False, 'error': 'Invalid token'}), 401

    except Exception as e:
        logger.error(f"Token verification error: {e}")
        return jsonify({'valid': False, 'error': 'Não foi possível verificar o token'}), 500


@auth_bp.route('/status')
def auth_status():
    """Check auth provider configuration status"""
    return jsonify({
        'neon_auth_configured': bool(
            current_app.config.get('NEON_AUTH_ENABLED')
            and current_app.config.get('NEON_AUTH_URL')
            and current_app.config.get('NEON_AUTH_ISSUER')
            and current_app.config.get('NEON_AUTH_AUDIENCE')
        )
    })


# =============================================================================
# NO ORGANIZATION PAGE
# =============================================================================

@auth_bp.route('/no-organization')
def no_organization():
    """Page shown when authenticated user has no tenant memberships"""
    from app.middleware.tenant import reload_authorization_context

    if not reload_authorization_context(require_tenant=False):
        return redirect(url_for('auth.login'))

    # Check for pending invitations before showing "no org" page
    from app.services.tenant_service import TenantService
    tenant_service = TenantService()
    user_id = session.get('user_id')
    pending = tenant_service.get_pending_invitations(user_id)
    if pending:
        return redirect(url_for('auth.invitations'))

    return render_template('auth/no_organization.html')


@auth_bp.route('/invitations')
def invitations():
    """Show pending invitations for the current user"""
    from app.middleware.tenant import reload_authorization_context

    if not reload_authorization_context(require_tenant=False):
        flash('Por favor, faça login primeiro', 'warning')
        return redirect(url_for('auth.login'))

    from app.services.tenant_service import TenantService
    tenant_service = TenantService()
    user_id = session.get('user_id')

    pending = tenant_service.get_pending_invitations(user_id)
    active_tenants = tenant_service.get_user_tenants(user_id)

    return render_template(
        'auth/invitations.html',
        invitations=pending,
        has_active_tenants=len(active_tenants) > 0,
    )


@auth_bp.route('/invitations/<int:membership_id>/accept', methods=['POST'])
@csrf_protect
def accept_invitation(membership_id):
    """Accept a pending invitation"""
    from app.middleware.tenant import reload_authorization_context

    if not reload_authorization_context(require_tenant=False):
        return redirect(url_for('auth.login'))

    from app.services.tenant_service import TenantService
    from app.services.auth_service import AuthService

    tenant_service = TenantService()
    auth_service = AuthService()
    user_id = session.get('user_id')

    success, errors = tenant_service.accept_invitation(membership_id, user_id)

    if success:
        # Get the membership to establish tenant session
        from app.models.tenant_membership import TenantMembership
        membership = TenantMembership.find_by_id(membership_id)
        if membership:
            auth_service.establish_tenant_session(user_id, membership.tenant_id)
        flash('Convite aceito! Bem-vindo(a) à equipe.', 'success')
        return redirect(url_for('main.dashboard'))
    else:
        for error in errors:
            flash(error, 'error')
        return redirect(url_for('auth.invitations'))


@auth_bp.route('/invitations/<int:membership_id>/decline', methods=['POST'])
@csrf_protect
def decline_invitation(membership_id):
    """Decline a pending invitation"""
    from app.middleware.tenant import reload_authorization_context

    if not reload_authorization_context(require_tenant=False):
        return redirect(url_for('auth.login'))

    from app.services.tenant_service import TenantService

    tenant_service = TenantService()
    user_id = session.get('user_id')

    success, errors = tenant_service.decline_invitation(membership_id, user_id)

    if success:
        flash('Convite recusado.', 'info')
    else:
        for error in errors:
            flash(error, 'error')

    return redirect(url_for('auth.invitations'))


# =============================================================================
# MULTI-TENANT ROUTES
# =============================================================================

@auth_bp.route('/select-tenant')
def select_tenant():
    """Tenant selection page - shown when user has multiple organizations"""
    from app.middleware.tenant import reload_authorization_context

    if not reload_authorization_context(require_tenant=False):
        flash('Por favor, faça login primeiro', 'warning')
        return redirect(url_for('auth.login'))

    from app.services.tenant_service import TenantService
    from app.services.auth_service import AuthService
    tenant_service = TenantService()
    auth_service = AuthService()
    user_id = session.get('user_id')
    tenants = tenant_service.get_user_tenants(user_id)

    if not tenants:
        return redirect(url_for('auth.no_organization'))

    if len(tenants) == 1:
        tenant = tenants[0]
        if not auth_service.establish_tenant_session(user_id, tenant['tenant_id']):
            flash('Não foi possível selecionar a organização', 'error')
            return redirect(url_for('auth.no_organization'))
        return redirect(url_for('main.dashboard'))

    return render_template('auth/select_tenant.html', tenants=tenants)


@auth_bp.route('/switch-tenant', methods=['POST'])
@csrf_protect
def switch_tenant():
    """Switch active tenant context"""
    from app.middleware.tenant import reload_authorization_context

    if not reload_authorization_context(require_tenant=False):
        return jsonify({'error': 'Not authenticated'}), 401

    tenant_slug = request.form.get('tenant_slug') or (request.get_json(silent=True) or {}).get('tenant_slug')
    if not tenant_slug:
        flash('Nenhuma organização informada', 'error')
        return redirect(url_for('auth.select_tenant'))

    from app.services.tenant_service import TenantService
    from app.services.auth_service import AuthService
    from app.models.tenant import Tenant

    tenant = Tenant.find_by_slug(tenant_slug)
    if not tenant or tenant.status not in Tenant.OPERATIONAL_STATUSES:
        flash('Organização não encontrada', 'error')
        return redirect(url_for('auth.select_tenant'))

    tenant_service = TenantService()
    auth_service = AuthService()
    user_id = session.get('user_id')
    user_tenants = tenant_service.get_user_tenants(user_id)
    tenant_data = next((t for t in user_tenants if t['slug'] == tenant_slug), None)

    if not tenant_data:
        flash('Você não é membro desta organização', 'error')
        return redirect(url_for('auth.select_tenant'))

    if not auth_service.establish_tenant_session(user_id, tenant_data['tenant_id']):
        flash('Não foi possível alternar de organização', 'error')
        return redirect(url_for('auth.select_tenant'))

    flash(f'Alternado para {tenant_data["name"]}', 'success')
    return redirect(url_for('main.dashboard'))


@auth_bp.route('/register-organization', methods=['GET', 'POST'])
@csrf_protect
def register_organization():
    """Register a new organization (tenant)"""
    from app.middleware.tenant import reload_authorization_context
    from app.services.auth_service import AuthService

    if not reload_authorization_context(require_tenant=False):
        flash('Por favor, faça login primeiro', 'warning')
        return redirect(url_for('auth.login'))

    if request.method == 'GET':
        return render_template('auth/register_organization.html')

    from app.services.tenant_service import TenantService
    from app.utils.validators import sanitize_input

    name = sanitize_input(request.form.get('name', ''))
    business_type = sanitize_input(request.form.get('business_type', 'auto_repair'))
    email = sanitize_input(request.form.get('email', ''))
    phone = sanitize_input(request.form.get('phone', ''))
    address = sanitize_input(request.form.get('address', ''))

    if not name or len(name) < 2:
        flash('O nome da organização deve ter pelo menos 2 caracteres', 'error')
        return render_template('auth/register_organization.html')

    tenant_service = TenantService()
    auth_service = AuthService()
    user_id = session.get('user_id')

    success, errors, tenant = tenant_service.create_tenant(
        name=name,
        owner_user_id=user_id,
        business_type=business_type,
        email=email or None,
        phone=phone or None,
        address=address or None,
    )

    if success:
        if not auth_service.establish_tenant_session(user_id, tenant.tenant_id):
            flash('Organização criada, mas não foi possível iniciar a sessão', 'error')
            return redirect(url_for('auth.select_tenant'))

        flash(f'Organização "{tenant.name}" criada com sucesso!', 'success')
        return redirect(url_for('onboarding.step', step_number=1))
    else:
        for error in errors:
            flash(error, 'error')
        return render_template('auth/register_organization.html')
