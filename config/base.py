"""
Configuration Management System
Supports DATABASE_URL for cloud databases (Neon, Heroku)
Includes Neon Auth configuration for JWT authentication
"""
import os
from datetime import timedelta
from urllib.parse import urlparse


def _is_https_url(value: str) -> bool:
    parsed = urlparse(value)
    return parsed.scheme == 'https' and bool(parsed.hostname)


class ConfigurationError(Exception):
    """Configuration error exception"""
    pass


class BaseConfig:
    """Base configuration class"""

    # Security configuration
    SECRET_KEY = os.environ.get('SECRET_KEY')

    @classmethod
    def validate_config(cls):
        """Validate required configuration items"""
        pass

    # Database configuration
    DATABASE_URL = os.environ.get('DATABASE_URL')

    # Individual database variables (fallback)
    DB_HOST = os.environ.get('DB_HOST', 'localhost')
    DB_PORT = int(os.environ.get('DB_PORT', 5432))
    DB_USER = os.environ.get('DB_USER', 'postgres')
    DB_PASSWORD = os.environ.get('DB_PASSWORD', '')
    DB_NAME = os.environ.get('DB_NAME', 'spb')

    # SSL mode for cloud databases
    DB_SSLMODE = os.environ.get('DB_SSLMODE', 'require')
    DB_CONNECT_TIMEOUT = os.environ.get('DB_CONNECT_TIMEOUT', '5')

    # Neon Auth configuration (powered by Better Auth)
    # Auth URL format: https://ep-xxx.neonauth.xxx.aws.neon.tech/dbname/auth
    NEON_AUTH_ENABLED = (
        os.environ.get('NEON_AUTH_ENABLED', 'false').strip().lower() == 'true'
    )
    NEON_AUTH_URL = os.environ.get('NEON_AUTH_URL', '').strip() or None
    NEON_AUTH_JWKS_URL = os.environ.get('NEON_AUTH_JWKS_URL', '').strip() or None
    NEON_AUTH_ISSUER = os.environ.get('NEON_AUTH_ISSUER', '').strip() or None
    NEON_AUTH_AUDIENCE = os.environ.get('NEON_AUTH_AUDIENCE', '').strip() or None

    # Flask configuration
    PERMANENT_SESSION_LIFETIME = timedelta(hours=2)
    JSON_AS_ASCII = False

    # Public base URL used for same-origin redirect allowlisting
    APP_BASE_URL = os.environ.get('APP_BASE_URL', 'http://127.0.0.1:5000')

    # Honor X-Forwarded-* only when true (see ProxyFix in create_app)
    TRUST_PROXY = os.environ.get('TRUST_PROXY', 'false').strip().lower() in {
        '1', 'true', 'yes', 'on',
    }

    # Session security
    SESSION_COOKIE_SECURE = False
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'

    # Pagination
    ITEMS_PER_PAGE = 10

    # Logging
    LOG_LEVEL = os.environ.get('LOG_LEVEL', 'INFO')
    LOG_TO_STDOUT = os.environ.get('LOG_TO_STDOUT', 'false').lower() == 'true'

    @staticmethod
    def init_app(app):
        """Initialize application configuration"""
        pass


class DevelopmentConfig(BaseConfig):
    """Development environment configuration"""
    DEBUG = True
    TESTING = False
    ENV = 'development'

    SECRET_KEY = os.environ.get('SECRET_KEY') or 'dev-only-secret-key-not-for-production'
    DB_SSLMODE = os.environ.get('DB_SSLMODE', 'prefer')
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL', 'sqlite:///turnfy_oficina_dev.sqlite3')

    @classmethod
    def validate_config(cls):
        """Development configuration validation"""
        import logging
        if not os.environ.get('SECRET_KEY'):
            logging.warning(
                "WARNING: SECRET_KEY not set. Using development default. "
                "DO NOT use in production!"
            )


class ProductionConfig(BaseConfig):
    """Production environment configuration"""
    DEBUG = False
    TESTING = False
    ENV = 'production'

    SESSION_COOKIE_SECURE = True
    PREFERRED_URL_SCHEME = 'https'
    DB_SSLMODE = os.environ.get('DB_SSLMODE', 'require')

    @classmethod
    def validate_config(cls) -> None:
        """Production configuration validation"""
        secret = os.environ.get('SECRET_KEY', '')
        database_url = os.environ.get('DATABASE_URL', '')
        if database_url.startswith('postgres://'):
            database_url = 'postgresql://' + database_url[len('postgres://'):]
            os.environ['DATABASE_URL'] = database_url
        errors = []

        if len(secret) < 32:
            errors.append("SECRET_KEY deve ter pelo menos 32 caracteres")

        if not database_url.startswith(('postgresql://', 'postgresql+psycopg2://')):
            errors.append("DATABASE_URL PostgreSQL é obrigatória em produção")

        neon_enabled = (
            os.environ.get('NEON_AUTH_ENABLED', 'false').strip().lower() == 'true'
        )
        if neon_enabled:
            neon_url = os.environ.get('NEON_AUTH_URL', '').strip()
            jwks_url = os.environ.get('NEON_AUTH_JWKS_URL', '').strip()
            if not neon_url:
                errors.append("NEON_AUTH_URL é obrigatória quando Neon Auth está habilitado")
            elif not _is_https_url(neon_url):
                errors.append("NEON_AUTH_URL deve usar HTTPS")
            if jwks_url and not _is_https_url(jwks_url):
                errors.append("NEON_AUTH_JWKS_URL deve usar HTTPS")
            neon_issuer = os.environ.get('NEON_AUTH_ISSUER', '').strip()
            if not neon_issuer:
                errors.append(
                    "NEON_AUTH_ISSUER é obrigatório quando Neon Auth está habilitado"
                )
            elif not _is_https_url(neon_issuer):
                errors.append("NEON_AUTH_ISSUER deve usar HTTPS")
            if not os.environ.get('NEON_AUTH_AUDIENCE', '').strip():
                errors.append(
                    "NEON_AUTH_AUDIENCE é obrigatória quando Neon Auth está habilitado"
                )

        if errors:
            raise ConfigurationError("; ".join(errors))

    @staticmethod
    def init_app(app):
        BaseConfig.init_app(app)

        import logging

        # Use stdout logging for cloud platforms
        if os.environ.get('LOG_TO_STDOUT'):
            stream_handler = logging.StreamHandler()
            stream_handler.setLevel(logging.INFO)
            app.logger.addHandler(stream_handler)
        else:
            from logging.handlers import RotatingFileHandler

            if not os.path.exists('logs'):
                os.mkdir('logs')

            file_handler = RotatingFileHandler(
                'logs/app.log', maxBytes=10240000, backupCount=10
            )
            file_handler.setFormatter(logging.Formatter(
                '%(asctime)s %(levelname)s: %(message)s [in %(pathname)s:%(lineno)d]'
            ))
            file_handler.setLevel(logging.INFO)
            app.logger.addHandler(file_handler)

        app.logger.setLevel(logging.INFO)
        app.logger.info('Application startup')


class TestingConfig(BaseConfig):
    """Testing environment configuration"""
    TESTING = True
    DEBUG = True
    ENV = 'testing'
    DB_NAME = 'spb_test'
    SECRET_KEY = 'testing-secret-key'
    DB_SSLMODE = os.environ.get('DB_SSLMODE', 'disable')

    # Use SQLite for tests if no DATABASE_URL
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        'DATABASE_URL',
        'sqlite:///:memory:'
    )


# Configuration dictionary
config = {
    'development': DevelopmentConfig,
    'production': ProductionConfig,
    'testing': TestingConfig,
    'default': DevelopmentConfig
}


def get_config(config_name: str) -> type[BaseConfig]:
    """Get configuration class"""
    return config.get(config_name, config['default'])
