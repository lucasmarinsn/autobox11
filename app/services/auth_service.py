"""
Authentication Service
Autenticação local principal e integração Neon Auth opcional.
"""
from typing import Optional, Dict, Any, Tuple, List
from datetime import datetime, timedelta, timezone
import logging
from urllib.parse import urlparse

import jwt
import requests
from flask import request, current_app, g, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash
from app.models.user import User
from app.models.tenant import Tenant
from app.models.tenant_membership import TenantMembership
from app.extensions import db

logger = logging.getLogger(__name__)
ALLOWED_JWT_ALGORITHMS = ("RS256",)
JWKS_CACHE_TTL = timedelta(hours=1)
JWKS_MAX_STALE_AGE = timedelta(hours=2)
DUMMY_PASSWORD_HASH = generate_password_hash(
    "senha-inexistente-segura",
    method="scrypt",
)


class NeonAuthService:
    """Integração JWT Neon Auth estritamente opt-in."""

    def __init__(self, app=None):
        self.app = app
        self._jwks = None
        self._jwks_fetched_at = None

    def init_app(self, app):
        """Initialize with Flask app"""
        self.app = app

    @property
    def auth_url(self) -> Optional[str]:
        """Get Neon Auth URL from config"""
        return current_app.config.get('NEON_AUTH_URL')

    @property
    def jwks_url(self) -> str:
        """Get JWKS URL for Neon Auth"""
        auth_url = self.auth_url
        if not auth_url:
            raise ValueError("NEON_AUTH_URL not configured")
        auth_url = auth_url.rstrip('/')
        return f"{auth_url}/.well-known/jwks.json"

    def get_jwks(self, *, force_refresh: bool = False) -> Dict[str, Any]:
        """Busque JWKS com cache limitado e falha fechada."""
        jwks_url = current_app.config.get('NEON_AUTH_JWKS_URL') or self.jwks_url
        parsed_url = urlparse(jwks_url)
        if parsed_url.scheme != 'https' or not parsed_url.hostname:
            raise ValueError("A URL JWKS deve usar HTTPS")

        now = datetime.now(timezone.utc)
        cache_age = None
        if self._jwks_fetched_at:
            cache_age = now - self._jwks_fetched_at

        if self._jwks and cache_age is not None:
            if not force_refresh and cache_age < JWKS_CACHE_TTL:
                return self._jwks

        try:
            response = requests.get(jwks_url, timeout=10, allow_redirects=False)
            response.raise_for_status()
            self._jwks = response.json()
            self._jwks_fetched_at = now
            return self._jwks
        except Exception as e:
            logger.error(f"Failed to fetch JWKS: {e}")
            if (
                self._jwks
                and cache_age is not None
                and cache_age <= JWKS_MAX_STALE_AGE
            ):
                return self._jwks
            raise

    def verify_token(self, token: str) -> Optional[Dict[str, Any]]:
        """Valide JWT com política definida exclusivamente pelo servidor."""
        if not current_app.config.get('NEON_AUTH_ENABLED', False):
            return None

        issuer = current_app.config.get('NEON_AUTH_ISSUER')
        audience = current_app.config.get('NEON_AUTH_AUDIENCE')
        if not issuer or not audience:
            logger.error("Neon Auth habilitado sem issuer e audience")
            return None

        try:
            unverified_header = jwt.get_unverified_header(token)
            kid = unverified_header.get('kid')
            if (
                not kid
                or unverified_header.get('alg') not in ALLOWED_JWT_ALGORITHMS
            ):
                logger.warning("Cabeçalho JWT externo não permitido")
                return None

            def resolve_key(jwks):
                for key in jwks.get('keys', []):
                    if (
                        key.get('kid') == kid
                        and key.get('alg', 'RS256') in ALLOWED_JWT_ALGORITHMS
                    ):
                        return jwt.algorithms.RSAAlgorithm.from_jwk(key)
                return None

            rsa_key = resolve_key(self.get_jwks())
            if not rsa_key:
                rsa_key = resolve_key(self.get_jwks(force_refresh=True))

            if not rsa_key:
                logger.warning("Nenhuma chave JWT externa corresponde ao kid")
                return None

            payload = jwt.decode(
                token,
                rsa_key,
                algorithms=list(ALLOWED_JWT_ALGORITHMS),
                issuer=issuer,
                audience=audience,
                options={
                    'verify_exp': True,
                    'require': [
                        'exp',
                        'iss',
                        'aud',
                        'sub',
                        'email',
                        'email_verified',
                    ],
                },
            )
            if payload.get('email_verified') is not True:
                logger.warning("Identidade externa sem e-mail verificado")
                return None
            return payload

        except jwt.ExpiredSignatureError:
            logger.warning("Token has expired")
            return None
        except jwt.InvalidTokenError as e:
            logger.warning(f"Invalid token: {e}")
            return None
        except Exception as e:
            logger.error(f"Token verification error: {e}")
            return None

    def get_user_from_token(self, token: str) -> Optional[User]:
        """Obtenha somente usuário local ativo previamente provisionado."""
        payload = self.verify_token(token)
        if not payload:
            return None
        return User.authenticate_with_jwt(payload)


# Global instance
neon_auth = NeonAuthService()


class AuthService:
    """Serviço central para autenticação local e externa."""

    def __init__(self):
        self.logger = logging.getLogger(__name__)

    def authenticate_local(
        self, email: str, password: str
    ) -> Optional[Tuple[User, TenantMembership, Tenant]]:
        """Valide credenciais locais e o vínculo padrão ativo."""
        normalized_email = (email or "").strip().lower()
        if not normalized_email or not password:
            return None

        user = db.session.execute(
            db.select(User).where(
                User.email == normalized_email,
            )
        ).scalar_one_or_none()
        if not user or not user.is_active or not user.password_hash:
            check_password_hash(DUMMY_PASSWORD_HASH, password)
            return None
        if not user.check_password(password):
            return None

        membership = db.session.execute(
            db.select(TenantMembership)
            .join(Tenant, Tenant.tenant_id == TenantMembership.tenant_id)
            .where(
                TenantMembership.user_id == user.user_id,
                TenantMembership.status == TenantMembership.STATUS_ACTIVE,
                TenantMembership.is_default.is_(True),
                Tenant.status.in_(Tenant.OPERATIONAL_STATUSES),
            )
            .order_by(TenantMembership.id)
        ).scalars().first()
        if not membership:
            return None

        return user, membership, membership.tenant

    def establish_local_session(
        self, user: User, membership: TenantMembership, tenant: Tenant
    ) -> None:
        """Rotacione a sessão e grave somente identidades persistidas."""
        self._establish_authenticated_session(
            user,
            membership,
            tenant,
            auth_method="local",
        )

    def authenticate_external(
        self, token: str
    ) -> Optional[Tuple[User, TenantMembership, Tenant]]:
        """Valide identidade externa e seu contexto local ativo."""
        if not current_app.config.get('NEON_AUTH_ENABLED', False):
            return None

        user = neon_auth.get_user_from_token(token)
        if not user or not user.is_active:
            return None

        membership = db.session.execute(
            db.select(TenantMembership)
            .join(Tenant, Tenant.tenant_id == TenantMembership.tenant_id)
            .where(
                TenantMembership.user_id == user.user_id,
                TenantMembership.status == TenantMembership.STATUS_ACTIVE,
                TenantMembership.is_default.is_(True),
                Tenant.status.in_(Tenant.OPERATIONAL_STATUSES),
            )
            .order_by(TenantMembership.id)
        ).scalars().first()
        if not membership:
            return None

        return user, membership, membership.tenant

    def establish_external_session(
        self, user: User, membership: TenantMembership, tenant: Tenant
    ) -> None:
        """Estabeleça sessão externa somente após validar o contexto local."""
        self._establish_authenticated_session(
            user,
            membership,
            tenant,
            auth_method="neon_auth",
        )

    def _establish_authenticated_session(
        self,
        user: User,
        membership: TenantMembership,
        tenant: Tenant,
        *,
        auth_method: str,
    ) -> None:
        """Rotacione e preencha uma sessão com identidades persistidas."""
        user.last_login = datetime.now(timezone.utc).replace(tzinfo=None)
        db.session.commit()

        session.clear()
        session["user_id"] = user.user_id
        session["username"] = user.username
        session["logged_in"] = True
        session["auth_method"] = auth_method
        session["membership_id"] = membership.id
        session["current_tenant_id"] = tenant.tenant_id
        session["current_tenant_slug"] = tenant.slug
        session["current_tenant_name"] = tenant.name
        session["current_role"] = membership.role

    def _get_user_memberships(self, user_id: int) -> List[Dict[str, Any]]:
        """Get active tenant memberships for a user"""
        try:
            rows = db.session.execute(
                db.select(TenantMembership).where(
                    TenantMembership.user_id == user_id,
                    TenantMembership.status == TenantMembership.STATUS_ACTIVE,
                )
            ).scalars().all()

            return [
                {
                    'tenant_id': m.tenant_id,
                    'role': m.role,
                    'is_default': m.is_default,
                }
                for m in rows
            ]
        except Exception as e:
            self.logger.error(f"Failed to get memberships: {e}")
            return []

    def authenticate_jwt(self, token: str) -> Optional[User]:
        """Authenticate with Neon Auth JWT"""
        try:
            return neon_auth.get_user_from_token(token)
        except Exception as e:
            self.logger.error(f"JWT authentication error: {e}")
            return None

    def get_current_user(self) -> Optional[User]:
        """Get current authenticated user from request context"""
        if hasattr(g, 'current_user') and g.current_user is not None:
            return g.current_user

        # Try JWT authentication (Authorization header)
        auth_header = request.headers.get('Authorization', '')
        if auth_header.startswith('Bearer '):
            token = auth_header[7:]
            user = self.authenticate_jwt(token)
            if user:
                g.current_user = user
                return user

        # Check for token in cookie (Neon Auth web flow)
        token = request.cookies.get('better-auth.session_token')
        if token:
            user = self.authenticate_jwt(token)
            if user:
                g.current_user = user
                return user

        # Fall back to session-based authentication
        user_id = session.get('user_id')
        if user_id:
            user = User.find_by_id(user_id)
            if user and user.is_active:
                g.current_user = user
                return user

        g.current_user = None
        return None

    def establish_tenant_session(self, user_id: int, tenant_id: int) -> bool:
        """Set tenant context in session from TenantMembership"""
        try:
            from app.models.tenant import Tenant
            membership = db.session.execute(
                db.select(TenantMembership)
                .join(Tenant, Tenant.tenant_id == TenantMembership.tenant_id)
                .where(
                    TenantMembership.user_id == user_id,
                    TenantMembership.tenant_id == tenant_id,
                    TenantMembership.status == TenantMembership.STATUS_ACTIVE,
                    Tenant.status.in_(Tenant.OPERATIONAL_STATUSES),
                )
            ).scalar_one_or_none()

            if not membership:
                return False

            tenant = Tenant.find_by_id(tenant_id)
            if not tenant or tenant.status not in Tenant.OPERATIONAL_STATUSES:
                return False

            session['current_tenant_id'] = tenant_id
            session['current_tenant_slug'] = tenant.slug
            session['current_tenant_name'] = tenant.name
            session['current_role'] = membership.role
            session['membership_id'] = membership.id
            return True

        except Exception as e:
            self.logger.error(f"Failed to establish tenant session: {e}")
            return False

    def _has_pending_invitations(self, user_id: int) -> bool:
        """Check if user has any pending invitations"""
        try:
            count = db.session.execute(
                db.select(db.func.count()).select_from(TenantMembership).where(
                    TenantMembership.user_id == user_id,
                    TenantMembership.status == TenantMembership.STATUS_PENDING,
                )
            ).scalar()
            return (count or 0) > 0
        except Exception as e:
            self.logger.error(f"Failed to check pending invitations: {e}")
            return False

    def resolve_post_auth_redirect(self, user_id: int) -> str:
        """Determine where to redirect after authentication based on memberships"""
        memberships = self._get_user_memberships(user_id)

        if not memberships:
            # No active memberships — check for pending invitations
            if self._has_pending_invitations(user_id):
                return url_for('auth.invitations')
            return url_for('auth.no_organization')

        if len(memberships) == 1:
            # Auto-select the single tenant
            self.establish_tenant_session(user_id, memberships[0]['tenant_id'])
            return url_for('main.dashboard')

        # Multiple memberships - try default first
        default = next((m for m in memberships if m['is_default']), None)
        if default:
            self.establish_tenant_session(user_id, default['tenant_id'])
            return url_for('main.dashboard')

        return url_for('auth.select_tenant')

    def switch_tenant(self, user_id: int, tenant_id: int) -> Tuple[bool, Optional[str]]:
        """Switch the active tenant for the current session."""
        success = self.establish_tenant_session(user_id, tenant_id)
        if success:
            return True, None
        return False, "You do not have access to this organization"

    def logout_user(self) -> None:
        """Clear user from session"""
        session.clear()
        if hasattr(g, 'current_user'):
            g.current_user = None
