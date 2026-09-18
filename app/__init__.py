"""
AutoBox 11
Flask Application Factory and Initialization
"""
from flask import Flask
from werkzeug.middleware.proxy_fix import ProxyFix
from config.base import get_config
from app.extensions import db
from app.utils.error_handler import ErrorHandler, LoggerConfig
from app.utils.security import SecurityConfig, CSRFProtection
import os


def _env_flag(name: str, default: bool = False) -> bool:
    """Parse a boolean environment flag (true/1/yes)."""
    raw = os.environ.get(name)
    if raw is None:
        return bool(default)
    return raw.strip().lower() in {'1', 'true', 'yes', 'on'}


def create_app(config_name=None):
    """Application Factory Function"""
    app = Flask(__name__)

    # Load configuration
    if config_name is None:
        config_name = os.environ.get('FLASK_ENV', 'development')

    config = get_config(config_name)
    app.config.from_object(config)

    # ProxyFix only when explicitly trusted — never honor X-Forwarded-* by default.
    trust_proxy = _env_flag('TRUST_PROXY', getattr(config, 'TRUST_PROXY', False))
    app.config['TRUST_PROXY'] = trust_proxy
    if trust_proxy:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)

    # Validate configuration
    if hasattr(config, 'validate_config'):
        config.validate_config()

    # Ensure secret key is set
    if not app.config.get('SECRET_KEY'):
        if config_name == 'production':
            raise ValueError("SECRET_KEY must be set in production environment")
        app.config['SECRET_KEY'] = getattr(config, 'SECRET_KEY', None)
        if not app.config['SECRET_KEY']:
            raise ValueError("SECRET_KEY is required")

    # Configure SQLAlchemy database URI
    _configure_database(app, config)

    # Initialize extensions
    init_extensions(app)

    # Register blueprints
    register_blueprints(app)

    # Register CLI commands
    from app.commands import register_commands
    register_commands(app)

    # Register error handlers
    register_error_handlers(app)

    # Register security middleware
    register_security_middleware(app)

    # Register tenant middleware
    from app.middleware.tenant import init_tenant_middleware
    init_tenant_middleware(app)

    app.logger.info("Application initialization complete")

    return app


def _bounded_connect_timeout(value=5):
    """Return a safe libpq connection timeout between 1 and 30 seconds."""
    try:
        timeout = int(value)
    except (TypeError, ValueError):
        timeout = 5
    return max(1, min(timeout, 30))


def _configure_database(app, config):
    """Configure SQLAlchemy database URI"""
    database_url = os.environ.get('DATABASE_URL')

    if database_url:
        if database_url.startswith('postgres://'):
            database_url = database_url.replace('postgres://', 'postgresql://', 1)
        app.config['SQLALCHEMY_DATABASE_URI'] = database_url
    elif app.config.get('SQLALCHEMY_DATABASE_URI'):
        # Config class already set a URI (e.g. TestingConfig uses sqlite)
        pass
    else:
        db_user = config.DB_USER
        db_password = config.DB_PASSWORD
        db_host = config.DB_HOST
        db_port = config.DB_PORT
        db_name = config.DB_NAME
        app.config['SQLALCHEMY_DATABASE_URI'] = (
            f"postgresql://{db_user}:{db_password}@{db_host}:{db_port}/{db_name}"
        )

    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    # SQL statements and bound values may contain credentials from operational
    # commands. Keep query logging disabled and redact parameters defensively.
    app.config['SQLALCHEMY_ECHO'] = False

    db_uri = app.config.get('SQLALCHEMY_DATABASE_URI', '')
    sslmode = getattr(config, 'DB_SSLMODE', 'require')
    if db_uri.startswith('postgresql'):
        connect_args = {
            'connect_timeout': _bounded_connect_timeout(
                getattr(config, 'DB_CONNECT_TIMEOUT', 5)
            )
        }
        if sslmode and sslmode != 'disable':
            connect_args['sslmode'] = sslmode
        app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {
            'connect_args': connect_args,
            'pool_pre_ping': True,
            'pool_size': 5,
            'max_overflow': 10,
            'pool_recycle': 300,
            'hide_parameters': True,
        }


def init_extensions(app):
    """Initialize Flask extensions"""
    LoggerConfig.setup_logging(app)

    db.init_app(app)

    from app.models import (
        Customer, Vehicle, Estimate, EstimateItem, EstimateDecision,
        WorkOrder, WorkOrderItem, WorkOrderStatusHistory, WorkOrderChecklist,
        Payment, Receipt,
        Job, JobService, JobPart, Service, Part, User,
        Tenant, TenantMembership, Inventory, InventoryTransaction, Subscription
    )

    # Initialize Neon Auth service
    from app.services.auth_service import neon_auth
    neon_auth.init_app(app)

    ErrorHandler(app)


def register_blueprints(app):
    """Register blueprints"""
    from app.views.main import main_bp
    from app.views.technician import technician_bp
    from app.views.administrator import administrator_bp
    from app.views.health import health_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(technician_bp, url_prefix='/technician')
    app.register_blueprint(administrator_bp, url_prefix='/administrator')
    app.register_blueprint(health_bp, url_prefix='/health')

    try:
        from app.views.estimates import estimates_bp
        app.register_blueprint(estimates_bp)
        app.register_blueprint(
            estimates_bp,
            url_prefix='/org/<tenant_slug>',
            name='tenant_estimates',
        )
        from app.views.work_orders import work_orders_bp
        app.register_blueprint(work_orders_bp)
        app.register_blueprint(
            work_orders_bp,
            url_prefix='/org/<tenant_slug>',
            name='tenant_work_orders',
        )
    except ImportError:
        pass

    # Also register tenant-scoped versions
    app.register_blueprint(technician_bp, url_prefix='/org/<tenant_slug>/technician',
                          name='tenant_technician')
    app.register_blueprint(administrator_bp, url_prefix='/org/<tenant_slug>/administrator',
                          name='tenant_administrator')

    # Register auth blueprint
    try:
        from app.views.auth import auth_bp
        app.register_blueprint(auth_bp, url_prefix='/auth')
    except ImportError:
        pass

    # Register billing blueprint
    try:
        from app.views.billing import billing_bp
        app.register_blueprint(billing_bp, url_prefix='/billing')
        app.register_blueprint(billing_bp, url_prefix='/org/<tenant_slug>/billing',
                              name='tenant_billing')
    except ImportError:
        pass

    # Register onboarding blueprint
    try:
        from app.views.onboarding import onboarding_bp
        app.register_blueprint(onboarding_bp, url_prefix='/onboarding')
    except ImportError:
        pass

    # Register inspection blueprint
    try:
        from app.views.inspection import inspection_bp
        app.register_blueprint(inspection_bp, url_prefix='/technician')
        app.register_blueprint(inspection_bp, url_prefix='/org/<tenant_slug>/technician',
                              name='tenant_inspection')
    except ImportError:
        pass


def register_error_handlers(app):
    """Register error handlers"""
    pass


def register_security_middleware(app):
    """Register security middleware"""

    @app.before_request
    def enforce_csrf_protection():
        CSRFProtection.protect_request()

    @app.after_request
    def apply_security_headers(response):
        return SecurityConfig.apply_security_headers(response)

    @app.context_processor
    def inject_csrf_token():
        return {'csrf_token': CSRFProtection.generate_token}

    @app.context_processor
    def inject_notifications():
        """Inject notification counts for the navbar"""
        from flask import session
        notification_data = {
            'notification_count': 0,
            'overdue_bills_count': 0,
            'unpaid_bills_count': 0,
        }
        if not session.get('logged_in'):
            return notification_data
        try:
            from app.services.billing_service import BillingService
            billing_service = BillingService()
            overdue = billing_service.get_overdue_bills()
            unpaid = billing_service.get_unpaid_bills()
            overdue_count = len(overdue) if overdue else 0
            unpaid_count = len(unpaid) if unpaid else 0
            notification_data['overdue_bills_count'] = overdue_count
            notification_data['unpaid_bills_count'] = unpaid_count
            notification_data['notification_count'] = overdue_count + unpaid_count
        except Exception:
            pass
        return notification_data
