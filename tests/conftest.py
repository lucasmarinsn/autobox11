"""
pytest Configuration
Defines test fixtures and global test configuration
"""
import pytest
import sys
import os
from unittest.mock import Mock, patch
from flask import Flask

# Add project root to Python path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app
from app.extensions import db


@pytest.fixture(scope='session')
def app():
    """Create test Flask application instance"""
    # Never let a developer/CI DATABASE_URL redirect destructive fixture
    # cleanup to a shared database.
    with patch.dict(os.environ, {'DATABASE_URL': 'sqlite:///:memory:'}):
        app = create_app('testing')

    app.config.update({
        'TESTING': True,
        'WTF_CSRF_ENABLED': False,
        'SECRET_KEY': 'test-secret-key',
        'DB_NAME': 'spb_test',
        'LOG_LEVEL': 'ERROR',
    })

    return app


@pytest.fixture
def client(app):
    """Create a fresh test client per test"""
    return app.test_client()


@pytest.fixture(autouse=True)
def database_schema(app):
    """Create and remove the SQLite schema explicitly for each test."""
    from sqlalchemy import event

    with app.app_context():
        @event.listens_for(db.engine, "connect")
        def _enable_sqlite_foreign_keys(dbapi_connection, connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        db.create_all()
        yield
        db.session.remove()
        db.drop_all()


@pytest.fixture(scope='session')
def runner(app):
    """Create CLI test runner"""
    return app.test_cli_runner()


@pytest.fixture
def sample_customer_data():
    """Sample customer data"""
    return {
        'first_name': 'John',
        'family_name': 'Smith',
        'email': 'john.smith@example.com',
        'phone': '5551234567',
    }


@pytest.fixture
def sample_job_data():
    """Sample job data"""
    return {
        'job_id': 1,
        'customer_id': 1,
        'job_date': '2024-06-15',
        'completed': False,
        'paid': False,
        'total_cost': 250.00,
    }


@pytest.fixture
def sample_service_data():
    """Sample service data"""
    return {
        'service_id': 1,
        'service_name': 'Oil Change',
        'cost': 49.99,
        'category': 'Maintenance',
        'estimated_duration_minutes': 30,
    }


@pytest.fixture
def sample_part_data():
    """Sample part data"""
    return {
        'part_id': 1,
        'part_name': 'Oil Filter',
        'cost': 12.99,
        'sku': 'OIL-FLT-001',
        'category': 'Filters',
        'supplier': 'AutoZone',
    }


@pytest.fixture
def authenticated_session(app):
    """Authenticated technician session backed by active persisted records."""
    from app.models.tenant import Tenant
    from app.models.tenant_membership import TenantMembership
    from app.models.user import User

    tenant = Tenant(
        name='Test Organization',
        slug='test-org',
        status=Tenant.STATUS_ACTIVE,
    )
    user = User(
        username='test_user',
        email='test_user@example.com',
        is_active=True,
    )
    db.session.add_all([tenant, user])
    db.session.flush()
    db.session.add(TenantMembership(
        user_id=user.user_id,
        tenant_id=tenant.tenant_id,
        role=TenantMembership.ROLE_TECHNICIAN,
        status=TenantMembership.STATUS_ACTIVE,
    ))
    db.session.commit()

    client = app.test_client()
    with client.session_transaction() as sess:
        sess['user_id'] = user.user_id
        sess['username'] = 'test_user'
        sess['logged_in'] = True
        sess['current_tenant_id'] = tenant.tenant_id
        sess['current_tenant_slug'] = tenant.slug
        sess['current_tenant_name'] = tenant.name
        sess['current_role'] = TenantMembership.ROLE_TECHNICIAN
    return client


@pytest.fixture
def admin_session(app):
    """Owner session backed by active persisted records."""
    from app.models.tenant import Tenant
    from app.models.tenant_membership import TenantMembership
    from app.models.user import User

    tenant = Tenant(
        name='Test Organization',
        slug='test-org',
        status=Tenant.STATUS_ACTIVE,
    )
    user = User(
        username='admin_user',
        email='admin_user@example.com',
        is_active=True,
    )
    db.session.add_all([tenant, user])
    db.session.flush()
    db.session.add(TenantMembership(
        user_id=user.user_id,
        tenant_id=tenant.tenant_id,
        role=TenantMembership.ROLE_OWNER,
        status=TenantMembership.STATUS_ACTIVE,
    ))
    db.session.commit()

    client = app.test_client()
    with client.session_transaction() as sess:
        sess['user_id'] = user.user_id
        sess['username'] = 'admin_user'
        sess['logged_in'] = True
        sess['current_tenant_id'] = tenant.tenant_id
        sess['current_tenant_slug'] = tenant.slug
        sess['current_tenant_name'] = tenant.name
        sess['current_role'] = TenantMembership.ROLE_OWNER
    return client


def _persist_role_member(app, *, role, username, email=None, slug=None):
    """Persist User + Tenant + active TenantMembership; return session info."""
    from app.models.tenant import Tenant
    from app.models.tenant_membership import TenantMembership
    from app.models.user import User

    email = email or f"{username}@example.com"
    slug = slug or f"oficina-{username}".replace("_", "-")
    with app.app_context():
        tenant = Tenant(
            name=f"Oficina {username}",
            slug=slug,
            status=Tenant.STATUS_ACTIVE,
        )
        user = User(username=username, email=email, is_active=True)
        db.session.add_all([tenant, user])
        db.session.flush()
        db.session.add(
            TenantMembership(
                user_id=user.user_id,
                tenant_id=tenant.tenant_id,
                role=role,
                status=TenantMembership.STATUS_ACTIVE,
            )
        )
        db.session.commit()
        return {
            "user_id": user.user_id,
            "tenant_id": tenant.tenant_id,
            "slug": tenant.slug,
            "name": tenant.name,
            "role": role,
            "username": username,
        }


def _client_with_membership(app, info):
    """Build a test client whose session uses real persisted IDs."""
    client = app.test_client()
    with client.session_transaction() as sess:
        sess["user_id"] = info["user_id"]
        sess["username"] = info["username"]
        sess["logged_in"] = True
        sess["current_tenant_id"] = info["tenant_id"]
        sess["current_tenant_slug"] = info["slug"]
        sess["current_tenant_name"] = info["name"]
        sess["current_role"] = info["role"]
    assert isinstance(info["user_id"], int)
    assert isinstance(info["tenant_id"], int)
    return client


@pytest.fixture
def admin_client(app):
    """Owner client with real User/Tenant/TenantMembership rows."""
    from app.models.tenant_membership import TenantMembership

    info = _persist_role_member(
        app,
        role=TenantMembership.ROLE_OWNER,
        username="admin_sec",
        email="admin_sec@example.com",
    )
    return _client_with_membership(app, info)


@pytest.fixture
def technician_client(app):
    """Technician client with real User/Tenant/TenantMembership rows."""
    from app.models.tenant_membership import TenantMembership

    info = _persist_role_member(
        app,
        role=TenantMembership.ROLE_TECHNICIAN,
        username="tech_sec",
        email="tech_sec@example.com",
    )
    return _client_with_membership(app, info)


@pytest.fixture
def reception_client(app):
    """Reception client with real User/Tenant/TenantMembership rows."""
    from app.models.tenant_membership import TenantMembership

    info = _persist_role_member(
        app,
        role=TenantMembership.ROLE_RECEPTION,
        username="reception_sec",
        email="reception_sec@example.com",
    )
    return _client_with_membership(app, info)


# Test markers
pytest_plugins = []


def pytest_configure(config):
    """pytest configuration"""
    config.addinivalue_line("markers", "unit: Unit tests")
    config.addinivalue_line("markers", "integration: Integration tests")
    config.addinivalue_line("markers", "security: Security tests")
    config.addinivalue_line("markers", "slow: Slow tests")
