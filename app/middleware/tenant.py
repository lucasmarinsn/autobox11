"""Fail-closed tenant context middleware."""
import logging
from flask import abort, g, jsonify, redirect, request, session, url_for
from app.extensions import db

logger = logging.getLogger(__name__)

# Prefixes that never need tenant context (no broad /auth/ exemption).
TENANT_EXEMPT_PREFIXES = (
    '/health/',
    '/static/',
    '/login',
    '/logout',
    '/register',
    '/favicon',
    '/about',
    '/help',
    '/billing/webhook',
    '/orcamento/',
)

# Truly public endpoints — no session reload required.
TENANT_EXEMPT_ENDPOINTS = {
    'main.index',
    'main.login',
    'main.login_post',
    'main.logout',
    'main.about',
    'main.help_page',
    'static',
    'auth.login',
    'auth.callback',
    'auth.neon_callback',
    'auth.verify_email',
    'auth.forgot_password',
    'auth.logout',
    'auth.verify_token',
    'auth.status',
    'auth.get_session',
}

# Authenticated auth flows that need an active user but not a selected tenant.
AUTH_USER_ONLY_ENDPOINTS = {
    'auth.no_organization',
    'auth.invitations',
    'auth.accept_invitation',
    'auth.decline_invitation',
    'auth.select_tenant',
    'auth.switch_tenant',
    'auth.register_organization',
}

TENANT_SESSION_KEYS = (
    'current_tenant_id',
    'current_tenant_slug',
    'current_tenant_name',
    'current_role',
    'membership_id',
)


def clear_tenant_session():
    """Remove stale tenant authorization while preserving authentication."""
    for key in TENANT_SESSION_KEYS:
        session.pop(key, None)


def wants_json_response():
    """Return whether an authentication failure should use JSON."""
    return (
        request.is_json
        or request.path.startswith('/api/')
        or '/api/' in request.path
        or request.accept_mimetypes.best == 'application/json'
    )


def _authentication_required_response():
    if wants_json_response():
        return jsonify({'error': 'Autenticação necessária'}), 401
    return redirect(url_for('auth.login'))


def _load_active_user():
    """Reload the authenticated user from storage."""
    g.current_user = None
    if not session.get('logged_in'):
        return None
    try:
        user_id = int(session.get('user_id'))
    except (TypeError, ValueError):
        session.clear()
        return None

    from app.models.user import User
    user = db.session.get(User, user_id)
    if user is None or not user.is_active:
        session.clear()
        return None
    g.current_user = user
    return user


def _load_active_tenant_membership(user, tenant):
    """Authorize a selected active/trial tenant using an active membership."""
    from app.models.tenant import Tenant
    from app.models.tenant_membership import TenantMembership

    if tenant is None or tenant.status not in Tenant.OPERATIONAL_STATUSES:
        clear_tenant_session()
        return None

    membership = db.session.execute(
        db.select(TenantMembership).where(
            db.and_(
                TenantMembership.user_id == user.user_id,
                TenantMembership.tenant_id == tenant.tenant_id,
                TenantMembership.status == TenantMembership.STATUS_ACTIVE,
            )
        )
    ).scalar_one_or_none()
    if membership is None:
        clear_tenant_session()
        return None

    g.current_tenant_id = tenant.tenant_id
    g.current_tenant = tenant
    g.current_membership = membership
    session['current_tenant_id'] = tenant.tenant_id
    session['current_tenant_slug'] = tenant.slug
    session['current_tenant_name'] = tenant.name
    session['current_role'] = membership.role
    session['membership_id'] = membership.id
    return membership


def reload_authorization_context(require_tenant=False):
    """Reload persisted authorization state and return whether it is valid."""
    g.current_user = None
    if require_tenant:
        g.current_tenant_id = None
        g.current_tenant = None
        g.current_membership = None

    user = _load_active_user()
    if user is None:
        g.current_tenant_id = None
        g.current_tenant = None
        g.current_membership = None
        return False
    if not require_tenant:
        return True

    tenant_id = session.get('current_tenant_id')
    try:
        tenant_id = int(tenant_id)
    except (TypeError, ValueError):
        clear_tenant_session()
        return False
    tenant = _resolve_tenant_by_id(tenant_id)
    return _load_active_tenant_membership(user, tenant) is not None


def init_tenant_middleware(app):
    """Register tenant middleware with Flask app"""

    @app.url_value_preprocessor
    def consume_tenant_slug(endpoint, values):
        """
        Pop /org/<tenant_slug>/... before views see kwargs.

        Preserves the slug on g for before_request authorization so view
        functions do not need a tenant_slug parameter.
        """
        g.route_tenant_slug = None
        if values is not None and 'tenant_slug' in values:
            g.route_tenant_slug = values.pop('tenant_slug')

    @app.before_request
    def set_tenant_context():
        """Set g.current_tenant_id before each request"""
        g.current_tenant_id = None
        g.current_tenant = None
        g.current_membership = None
        g.current_user = None
        if not hasattr(g, 'route_tenant_slug'):
            g.route_tenant_slug = None

        path = request.path
        for prefix in TENANT_EXEMPT_PREFIXES:
            if path.startswith(prefix):
                return None

        endpoint = request.endpoint
        if endpoint in TENANT_EXEMPT_ENDPOINTS:
            return None

        # Auth flows that require an active user (not a selected tenant).
        if endpoint in AUTH_USER_ONLY_ENDPOINTS:
            if not session.get('logged_in'):
                return None
            user = _load_active_user()
            if user is None:
                return _authentication_required_response()
            # Stale tenant selection must be cleared, but these pages stay usable.
            tenant_id = session.get('current_tenant_id')
            if tenant_id is not None:
                tenant = _resolve_tenant_by_id(tenant_id)
                _load_active_tenant_membership(user, tenant)
            return None

        if not session.get('logged_in'):
            return None

        user = _load_active_user()
        if user is None:
            return _authentication_required_response()

        # Prefer the slug captured by the url preprocessor; fall back to path.
        route_slug = getattr(g, 'route_tenant_slug', None)
        if route_slug or path.startswith('/org/'):
            slug = route_slug
            if not slug:
                parts = path.split('/')
                if len(parts) >= 3:
                    slug = parts[2]
            if not slug:
                return None
            tenant = _resolve_tenant_by_slug(slug)
            if tenant is None:
                abort(404)
            if _load_active_tenant_membership(user, tenant) is None:
                abort(403)
            return None

        # Generic authenticated pages use only the explicitly selected session tenant.
        tenant_id = session.get('current_tenant_id')
        if tenant_id is not None:
            tenant = _resolve_tenant_by_id(tenant_id)
            if _load_active_tenant_membership(user, tenant) is None:
                abort(403)

        # X-Tenant-ID is deliberately ignored for session-authenticated pages.
        return None

    @app.context_processor
    def inject_tenant_context():
        """Make tenant context available in all templates"""
        user_tenants = None
        user_id = session.get('user_id')
        if user_id and session.get('logged_in'):
            try:
                from app.services.tenant_service import TenantService
                tenant_service = TenantService()
                user_tenants = tenant_service.get_user_tenants(user_id)
            except Exception:
                user_tenants = None

        return {
            'current_tenant': getattr(g, 'current_tenant', None),
            'current_tenant_id': getattr(g, 'current_tenant_id', None),
            'current_membership': getattr(g, 'current_membership', None),
            'user_tenants': user_tenants,
        }


def _resolve_tenant_by_slug(slug):
    """Look up tenant by slug"""
    from app.models.tenant import Tenant
    return Tenant.find_by_slug(slug)


def _resolve_tenant_by_id(tenant_id):
    """Look up tenant by ID"""
    from app.models.tenant import Tenant
    try:
        return db.session.get(Tenant, int(tenant_id))
    except (TypeError, ValueError):
        return None
